"""GTK4 window: capture an area of the screen, read the table, copy it as rows/columns."""
import os
import random
import string
import subprocess
import sys
import tempfile
import threading
from urllib.parse import unquote, urlparse

import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402
from PIL import Image  # noqa: E402

from . import __version__, image_to_table  # noqa: E402
from .table import to_html, to_tsv  # noqa: E402

APP_ID = 'io.github.tablesnap'
WEBSITE = 'https://github.com/Mmario935/tablesnap'
MACOS = sys.platform == 'darwin'
WINDOWS = sys.platform == 'win32'
# icons: installed next to the package (installer) or in data/icons (running from the repo)
ICON_DIRS = [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), d) for d in ('icons', 'data/icons')]
CACHE = os.path.join(os.path.expanduser('~'), '.cache', 'tablesnap')


def log(msg):
    os.makedirs(CACHE, exist_ok=True)
    with open(os.path.join(CACHE, 'log.txt'), 'a') as f:
        f.write(f'{GLib.DateTime.new_now_local().format("%F %T")} {msg}\n')

CSS = b"""
.cell { min-height: 0; padding: 2px 6px; border-radius: 0; font-family: monospace; }
.header-cell { font-weight: bold; }
.status { padding: 6px 10px; }
"""


def screenshot_dirs():
    if MACOS:   # Cmd+Shift+4 saves to the Desktop unless another folder was chosen in the Screenshot app
        try:
            loc = subprocess.run(['defaults', 'read', 'com.apple.screencapture', 'location'],
                                 capture_output=True, text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            loc = ''
        return [os.path.expanduser(loc)] * bool(loc) + [os.path.expanduser('~/Desktop')]
    pics = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or os.path.expanduser('~/Pictures')
    return [os.path.join(pics, d) for d in ('Capturas de pantalla', 'Screenshots')] + [pics]


def clipboard_image():
    """The image in the clipboard, read with Pillow (Windows and macOS), or None."""
    try:
        from PIL import ImageGrab
        img = ImageGrab.grabclipboard()
    except Exception:  # no image support on this system
        return None
    return img if isinstance(img, Image.Image) else None


def latest_screenshot(max_age=600):
    """Newest image saved by the GNOME screenshot tool (Super+Shift+S / PrtSc) in the last `max_age` seconds."""
    import glob
    import time
    files = [f for d in screenshot_dirs() for f in glob.glob(os.path.join(glob.escape(d), '*.png'))]
    if not files:
        return None
    f = max(files, key=os.path.getmtime)
    return f if time.time() - os.path.getmtime(f) <= max_age else None


def portal_screenshot(callback):
    """Ask the desktop (xdg-desktop-portal) for an interactive screenshot. callback(path or None, error or None)."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    sender = bus.get_unique_name()[1:].replace('.', '_')
    token = 'tablesnap_' + ''.join(random.choices(string.ascii_lowercase, k=8))
    path = f'/org/freedesktop/portal/desktop/request/{sender}/{token}'
    sub = {}

    def on_response(_bus, _sender, _path, _iface, _signal, params):
        bus.signal_unsubscribe(sub['id'])
        code, results = params.unpack()
        uri = results.get('uri') if code == 0 else None
        callback(unquote(urlparse(uri).path) if uri else None, None if code in (0, 1) else f'Screenshot failed (code {code})')

    sub['id'] = bus.signal_subscribe('org.freedesktop.portal.Desktop', 'org.freedesktop.portal.Request', 'Response',
                                     path, None, Gio.DBusSignalFlags.NONE, on_response)
    def on_called(b, res):
        try:
            b.call_finish(res)
        except GLib.Error as ex:
            bus.signal_unsubscribe(sub['id'])
            callback(None, f'Screenshot portal failed: {ex.message}')

    bus.call('org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop', 'org.freedesktop.portal.Screenshot',
             'Screenshot',
             GLib.Variant('(sa{sv})', ('', {'handle_token': GLib.Variant('s', token),
                                           'interactive': GLib.Variant('b', True)})),
             GLib.VariantType('(o)'), Gio.DBusCallFlags.NONE, -1, None, on_called)


def macos_screenshot(callback):
    """Interactive area screenshot with the macOS `screencapture` tool. callback(path or None, error or None)."""
    path = os.path.join(tempfile.gettempdir(), f'tablesnap-{os.getpid()}.png')

    def work():
        if os.path.exists(path):
            os.remove(path)
        try:
            subprocess.run(['screencapture', '-i', '-x', path], check=False)
            ok = os.path.exists(path) and os.path.getsize(path) > 0
            GLib.idle_add(callback, path if ok else None, None)   # no file: the user pressed Esc
        except OSError as ex:
            GLib.idle_add(callback, None, f'Screenshot failed: {ex}')

    threading.Thread(target=work, daemon=True).start()


def windows_screenshot(callback, timeout=90):
    """Open the Windows snipping overlay (same as Win+Shift+S) and wait for the snip to reach the clipboard.

    callback(path or None, error or None). No new image within `timeout` seconds means the snip was cancelled.
    """
    import time

    def fingerprint(img):
        return None if img is None else (img.size, img.tobytes()[:4096])

    def work():
        before = fingerprint(clipboard_image())
        try:
            os.startfile('ms-screenclip:')
        except OSError as ex:
            GLib.idle_add(callback, None, f'Could not open the Windows snipping tool: {ex}')
            return
        end = time.time() + timeout
        while time.time() < end:
            time.sleep(0.3)
            img = clipboard_image()
            if img is not None and fingerprint(img) != before:
                path = os.path.join(tempfile.gettempdir(), f'tablesnap-{os.getpid()}.png')
                img.save(path)
                GLib.idle_add(callback, path, None)
                return
        GLib.idle_add(callback, None, None)

    threading.Thread(target=work, daemon=True).start()


class TableSnap(Gtk.Application):
    def __init__(self, image=None, lang='eng', keep_screenshot=False, clipboard=False):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.first_image = image
        self.lang = lang
        self.keep_screenshot = keep_screenshot
        self.clipboard_mode = clipboard
        self.win = None
        self.entries = []

    # ---------------------------------------------------------------- window
    def _build_window(self):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        for d in ICON_DIRS:
            if os.path.isdir(d):
                theme.add_search_path(d)
        Gtk.Window.set_default_icon_name(APP_ID)
        win = Gtk.ApplicationWindow(application=self, title='TableSnap')
        win.set_default_size(900, 520)
        header = Gtk.HeaderBar()
        win.set_titlebar(header)

        snap = Gtk.Button(label='New capture')
        snap.connect('clicked', lambda *_: self.capture())
        header.pack_start(snap)
        open_btn = Gtk.Button(icon_name='document-open-symbolic', tooltip_text='Open image')
        open_btn.connect('clicked', self._open_file)
        header.pack_start(open_btn)
        paste_btn = Gtk.Button(icon_name='edit-paste-symbolic', tooltip_text='Read image from clipboard')
        paste_btn.connect('clicked', self._from_clipboard)
        header.pack_start(paste_btn)

        for name, handler in (('check-updates', self._check_updates), ('about', self._about)):
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', handler)
            self.add_action(action)
        menu = Gio.Menu()
        menu.append('Check for updates\u2026', 'app.check-updates')
        menu.append('About TableSnap', 'app.about')
        header.pack_end(Gtk.MenuButton(icon_name='open-menu-symbolic', menu_model=menu, tooltip_text='Settings'))
        copy_btn = Gtk.Button(label='Copy table')
        copy_btn.add_css_class('suggested-action')
        copy_btn.connect('clicked', lambda *_: self.copy())
        header.pack_end(copy_btn)
        self.drop_first = Gtk.CheckButton(label='Drop 1st column', tooltip_text='Remove the row-number column')
        self.drop_first.connect('toggled', lambda *_: self.copy())
        header.pack_end(self.drop_first)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        box.append(self.scroll)
        self.status = Gtk.Label(xalign=0)
        self.status.add_css_class('status')
        box.append(self.status)
        win.set_child(box)
        self.win = win

    def _show_table(self, table):
        grid = Gtk.Grid(column_spacing=0, row_spacing=0)
        self.entries = []
        for i, row in enumerate(table):
            line = []
            for j, val in enumerate(row):
                e = Gtk.Entry(text=val, has_frame=True)
                e.add_css_class('cell')
                if i == 0:
                    e.add_css_class('header-cell')
                e.set_width_chars(max(4, min(28, len(val) + 1)))
                grid.attach(e, j, i, 1, 1)
                line.append(e)
            self.entries.append(line)
        self.scroll.set_child(grid)

    def _current_table(self):
        table = [[e.get_text() for e in row] for row in self.entries]
        if self.drop_first.get_active():
            table = [r[1:] for r in table]
        return table

    # ---------------------------------------------------------------- actions
    def copy(self):
        table = self._current_table()
        if not table:
            return
        tsv, html = to_tsv(table), to_html(table)
        if MACOS:   # tab-separated text: Excel, Numbers and Google Sheets split it into cells
            ok = subprocess.run(['pbcopy'], input=tsv.encode(), env={**os.environ, 'LC_CTYPE': 'UTF-8'}).returncode == 0
        else:
            content = Gdk.ContentProvider.new_union([
                Gdk.ContentProvider.new_for_bytes('text/html', GLib.Bytes.new(html.encode())),
                Gdk.ContentProvider.new_for_value(tsv),
            ])
            ok = Gdk.Display.get_default().get_clipboard().set_content(content)
        log(f'copy: {len(table)} rows, set_content={ok}')
        ncol = max(len(r) for r in table)
        self.status.set_text(f'Copied: {len(table)} rows x {ncol} columns. Paste it in your spreadsheet (Ctrl+V). '
                             'You can fix cells and copy again.')

    def capture(self):
        self.hold()                      # keep running while the window is hidden
        if self.win:
            self.win.set_visible(False)
        # small delay so the window is gone before the screenshot UI opens
        grab = macos_screenshot if MACOS else windows_screenshot if WINDOWS else portal_screenshot
        GLib.timeout_add(250, lambda: (grab(self._on_screenshot), False)[1])

    def _on_screenshot(self, path, err=None):
        self.release()
        log(f'screenshot: path={path} err={err}')
        if err:
            self.win.present()
            self.status.set_text(err + '. Alternative: take a screenshot with PrtSc (it goes to the clipboard) '
                                 'and use the paste-image button.')
            return
        if not path:
            if self.entries:
                self.win.present()
            else:
                self.quit()
            return
        # never delete on Linux: the portal saves into the same folder as your own screenshots
        self._process(path, delete=(MACOS or WINDOWS) and not self.keep_screenshot)

    def _process(self, path_or_image, delete=False):
        self.win.present()
        self.status.set_text('Reading table...')

        def work():
            try:
                img = path_or_image if isinstance(path_or_image, Image.Image) else Image.open(path_or_image)
                img.load()
                os.makedirs(CACHE, exist_ok=True)
                img.save(os.path.join(CACHE, 'last.png'))
                table = image_to_table(img, lang=self.lang)
                with open(os.path.join(CACHE, 'last.tsv'), 'w') as f:
                    f.write(to_tsv(table))
                log(f'processed {img.size}: {len(table)} rows')
                err = None
            except Exception as ex:  # shown in the status bar
                import traceback
                log('ERROR ' + traceback.format_exc())
                table, err = [], str(ex)
            if delete and isinstance(path_or_image, str):
                try:
                    os.remove(path_or_image)
                except OSError:
                    pass
            GLib.idle_add(self._done, table, err)

        threading.Thread(target=work, daemon=True).start()

    def _done(self, table, err):
        if err:
            self.status.set_text(f'Error: {err}')
        elif not table:
            self.status.set_text('No text found in the image.')
        else:
            self._show_table(table)
            self.copy()
        return False

    def _open_file(self, *_):
        dlg = Gtk.FileDialog(title='Open image')
        flt = Gtk.FileFilter()
        flt.add_mime_type('image/*')
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(flt)
        dlg.set_filters(store)

        def done(d, res):
            try:
                f = d.open_finish(res)
            except GLib.Error:
                return
            self._process(f.get_path())

        dlg.open(self.win, None, done)

    def _from_clipboard(self, *_):
        if WINDOWS:
            img = clipboard_image()
            if img is None:
                self.status.set_text('The clipboard has no image.')
            else:
                self._process(img)
            return
        cb = Gdk.Display.get_default().get_clipboard()

        def done(c, res):
            try:
                tex = c.read_texture_finish(res)
            except GLib.Error:
                tex = None
            if not tex:
                log('clipboard: no image')
                self.status.set_text('The clipboard has no image.')
                return
            png = tex.save_to_png_bytes().get_data()
            import io
            self._process(Image.open(io.BytesIO(png)))

        cb.read_texture_async(None, done)

    def _about(self, *_):
        Gtk.AboutDialog(transient_for=self.win, modal=True, program_name='TableSnap', version=__version__,
                        logo_icon_name=APP_ID, website=WEBSITE, license_type=Gtk.License.MIT_X11,
                        comments='Screenshot a table and paste it as rows and columns.').present()

    # ---------------------------------------------------------------- updates (only when the user asks)
    def _alert(self, message, detail='', buttons=None, on_choice=None):
        dlg = Gtk.AlertDialog(message=message, detail=detail, modal=True)
        if not buttons:
            dlg.show(self.win)
            return
        dlg.set_buttons(buttons)
        dlg.set_cancel_button(0)
        dlg.set_default_button(0)

        def done(d, res):
            try:
                choice = d.choose_finish(res)
            except GLib.Error:      # closed with Esc
                choice = 0
            if on_choice:
                on_choice(choice)

        dlg.choose(self.win, None, done)

    def _set_updates_enabled(self, enabled):
        self.lookup_action('check-updates').set_enabled(enabled)

    def _check_updates(self, *_):
        from . import updates
        self._set_updates_enabled(False)
        self.status.set_text('Checking for updates...')

        def work():
            try:
                rel, err = updates.latest_release(), None
            except updates.UpdateError as ex:
                rel, err = None, str(ex)
            GLib.idle_add(self._update_checked, rel, err)

        threading.Thread(target=work, daemon=True).start()

    def _update_checked(self, rel, err):
        from . import updates
        self._set_updates_enabled(True)
        self.status.set_text('')
        log(f'update check: {rel and rel["version"]} err={err}')
        if err:
            self._alert('Could not check for updates', err)
        elif not updates.is_newer(rel['version']):
            self._alert('TableSnap is up to date', f'You have the latest version, {__version__}.')
        elif not updates.installed_copy():
            self._alert(f'TableSnap {rel["version"]} is available',
                        'This copy runs from a cloned folder, so it is not updated from here. '
                        'Run "git pull" and the installer again.\n\n' + rel['url'])
        else:
            notes = rel['notes'][:900] + ('...' if len(rel['notes']) > 900 else '')
            self._alert(f'Update to TableSnap {rel["version"]}?',
                        f'You have version {__version__}. Changes:\n\n{notes}\n\n'
                        'TableSnap will download the new version from GitHub, verify it and run its installer. '
                        'If it needs new system packages, your system will ask for your password.',
                        ['Not now', 'Update'], lambda choice: choice == 1 and self._install_update(rel))
        return False

    def _install_update(self, rel):
        from . import updates
        self._set_updates_enabled(False)

        def progress(msg):
            GLib.idle_add(self.status.set_text, msg)

        def work():
            try:
                out, err = updates.install(rel, progress), None
                log('update installed:\n' + out[-2000:])
            except updates.UpdateError as ex:
                err = str(ex)
                log(f'update failed: {err}')
            GLib.idle_add(self._update_installed, rel, err)

        threading.Thread(target=work, daemon=True).start()

    def _update_installed(self, rel, err):
        self._set_updates_enabled(True)
        if err:
            self.status.set_text('The update failed. Nothing else was changed.')
            self._alert('The update failed', err)
            return False
        self.status.set_text(f'TableSnap {rel["version"]} is installed. Restart TableSnap to use it.')
        self._alert(f'TableSnap {rel["version"]} is installed', 'Restart TableSnap now to use the new version?',
                    ['Later', 'Restart'], lambda choice: choice == 1 and self._restart())
        return False

    def _restart(self):
        from .updates import restart_command
        cmd = restart_command()
        log(f'restart: {cmd}')
        if WINDOWS:
            subprocess.Popen(cmd, creationflags=0x00000008)          # DETACHED_PROCESS
        else:   # start after this instance is gone (only one TableSnap window runs at a time)
            subprocess.Popen(['sh', '-c', 'sleep 1; exec "$@"', 'sh', *cmd], start_new_session=True)
        self.quit()

    # ---------------------------------------------------------------- lifecycle
    def do_activate(self):
        log(f'activate clipboard_mode={self.clipboard_mode} image={self.first_image}')
        if self.win is None:
            self._build_window()
            if self.first_image:
                self._process(self.first_image)
                return
        if self.clipboard_mode:
            self.win.present()
            last = latest_screenshot()
            log(f'last screenshot: {last}')
            if last:                      # file saved by Super+Shift+S: most reliable source
                self._process(last)
            else:                         # otherwise the image in the clipboard (needs window focus on Wayland)
                GLib.timeout_add(300, lambda: (self._from_clipboard(), False)[1])
            return
        self.capture()
