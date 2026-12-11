"""Check GitHub for a newer release and install it. Nothing here runs on its own: the app and the command line
call it only when the user asks, and install only after the user confirms.

An update downloads the release's source archive from GitHub, checks its SHA-256 against the one published with
the release, and runs the installer it contains (install.sh on Linux and macOS, install.ps1 on Windows), exactly
as a manual install would.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

from . import __version__

REPO = 'Mmario935/tablesnap'
API = f'https://api.github.com/repos/{REPO}/releases/latest'
USER_AGENT = f'TableSnap/{__version__} (update check)'
WINDOWS = sys.platform == 'win32'
MACOS = sys.platform == 'darwin'


class UpdateError(Exception):
    pass


def parse_version(v):
    """'v1.2.3' -> (1, 2, 3)."""
    nums = re.findall(r'\d+', v or '')
    if not nums:
        raise UpdateError(f'Not a version: {v!r}')
    return tuple(int(n) for n in nums[:3]) + (0,) * (3 - len(nums[:3]))


def is_newer(remote, local=__version__):
    return parse_version(remote) > parse_version(local)


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/vnd.github+json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except OSError as ex:          # URLError, HTTPError, timeouts
        raise UpdateError(f'Could not reach GitHub: {ex}') from ex


def latest_release():
    """The latest published release: {'version', 'tag', 'notes', 'url', 'archive', 'sha256'}."""
    data = json.loads(_get(API))
    tag = data.get('tag_name', '')
    version = tag.lstrip('v')
    assets = {a['name']: a for a in data.get('assets', [])}
    name = f'tablesnap-{version}.tar.gz'
    if name not in assets:
        raise UpdateError(f'The release {tag} has no {name} to install')
    sha = None
    digest = assets[name].get('digest') or ''           # "sha256:..." (GitHub computes it for every asset)
    if digest.startswith('sha256:'):
        sha = digest.split(':', 1)[1]
    elif 'SHA256SUMS' in assets:
        sums = _get(assets['SHA256SUMS']['browser_download_url']).decode()
        for line in sums.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].lstrip('*') == name:
                sha = parts[0]
    return {'version': version, 'tag': tag, 'notes': (data.get('body') or '').strip(), 'url': data.get('html_url', ''),
            'archive': assets[name]['browser_download_url'], 'sha256': sha}


def installed_copy():
    """True when this code runs from the copy made by the installer (not from a cloned folder)."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.normcase(os.path.realpath(here)) == os.path.normcase(os.path.realpath(install_dir()))


def install_dir():
    if WINDOWS:
        return os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'TableSnap')
    if MACOS:
        return os.path.expanduser('~/Library/Application Support/TableSnap')
    return os.path.expanduser('~/.local/share/tablesnap')


def download(release, folder, progress=lambda msg: None):
    """Download and check the release archive, unpack it in `folder`; returns the unpacked source folder."""
    progress(f'Downloading TableSnap {release["version"]}...')
    data = _get(release['archive'], timeout=120)
    if not release.get('sha256'):
        raise UpdateError('The release has no SHA-256 checksum: not installing an unverified download')
    if hashlib.sha256(data).hexdigest() != release['sha256'].lower():
        raise UpdateError('The download is damaged (SHA-256 mismatch): nothing was installed')
    path = os.path.join(folder, 'tablesnap.tar.gz')
    with open(path, 'wb') as f:
        f.write(data)
    with tarfile.open(path) as tar:
        if sys.version_info >= (3, 12):
            tar.extractall(folder, filter='data')
        else:
            for m in tar.getmembers():
                if m.name.startswith(('/', '..')) or '..' in m.name.split('/'):
                    raise UpdateError('Unsafe path in the archive')
            tar.extractall(folder)
    src = os.path.join(folder, f'tablesnap-{release["version"]}')
    if not os.path.isdir(src):
        raise UpdateError('Unexpected archive layout')
    return src


def run_installer(src, progress=lambda msg: None):
    """Run the installer of an unpacked release. Returns its output; raises UpdateError if it fails."""
    progress('Installing...')
    if WINDOWS:
        cmd = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', os.path.join(src, 'install.ps1')]
    else:
        cmd = ['bash', os.path.join(src, 'install.sh')]
    r = subprocess.run(cmd, cwd=src, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    out = (r.stdout or '') + (r.stderr or '')
    if r.returncode != 0:
        raise UpdateError(f'The installer failed (exit code {r.returncode}):\n{out[-1500:]}')
    return out


def install(release, progress=lambda msg: None):
    """Download, verify and install `release`. Returns the installer output."""
    folder = tempfile.mkdtemp(prefix='tablesnap-update-')
    try:
        return run_installer(download(release, folder, progress), progress)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def restart_command():
    """Command that starts the installed TableSnap again."""
    if WINDOWS:
        pyw = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')
        return [pyw if os.path.exists(pyw) else sys.executable, os.path.join(install_dir(), 'run_tablesnap.pyw')]
    if MACOS:
        return ['open', '-n', os.path.expanduser('~/Applications/TableSnap.app')]
    return [os.path.expanduser('~/.local/bin/tablesnap')]


def cli(update=False):
    """`tablesnap --check-update` / `--update`: report, and install only if the user types y."""
    try:
        rel = latest_release()
    except UpdateError as ex:
        print(ex, file=sys.stderr)
        return 1
    if not is_newer(rel['version']):
        print(f'TableSnap {__version__} is up to date.')
        return 0
    print(f'TableSnap {rel["version"]} is available (installed: {__version__}).\n{rel["url"]}\n')
    if rel['notes']:
        print(rel['notes'][:1500] + '\n')
    if not update:
        print('Run "tablesnap --update" to install it.')
        return 0
    if not installed_copy():
        print('This copy runs from a cloned folder: update it with "git pull" and run the installer again.')
        return 1
    if input(f'Install TableSnap {rel["version"]} now? [y/N] ').strip().lower() not in ('y', 'yes', 's', 'si', 'sí'):
        print('Nothing was changed.')
        return 0
    try:
        install(rel, progress=print)
    except UpdateError as ex:
        print(ex, file=sys.stderr)
        return 1
    print(f'Updated to TableSnap {rel["version"]}. Restart TableSnap to use it.')
    return 0
