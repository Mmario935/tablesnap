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

from . import __version__, edit, read_table  # noqa: E402
from .table import LIKELY, MAYBE, doubt_levels, to_html, to_tsv  # noqa: E402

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
.cell.doubtful { background-color: alpha(#f5c211, 0.45); }
.cell.maybe { background-color: alpha(#f5c211, 0.16); }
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


EDIT_ACTIONS = [
    ('mark-checked', 'Mark cell as checked'),
    ('merge-right', 'Merge with the cell on the right'),
    ('split-cell', 'Split cell at the cursor (or the last space)'),
    ('insert-cell', 'Insert empty cell (shift the row right)'),
    ('delete-cell', 'Delete cell (shift the row left)'),
    ('delete-row', 'Delete row'),
    ('delete-column', 'Delete column'),
]
EDIT_MENU = [('mark-checked',), ('merge-right', 'split-cell'), ('insert-cell', 'delete-cell'),
             ('delete-row', 'delete-column')]


class TableSnap(Gtk.Application):
    def __init__(self, image=None, lang='eng', keep_screenshot=False, clipboard=False):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.first_image = image
        self.lang = lang
        self.keep_screenshot = keep_screenshot
        self.clipboard_mode = clipboard
        self.win = None
        self.entries = []
        self.table, self.conf = [], []     # what the window shows, kept in step with every typed change
        self.undo_stack = []
        self.cur = (0, 0)                  # cell the edit actions apply to (last focused or right-clicked)
        self.image_size = None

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
        win.set_default_size(1000, 640)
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
        for name, label in EDIT_ACTIONS:
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', lambda _a, _p, n=name: self._edit(n))
            action.set_enabled(False)
            self.add_action(action)
        self.cell_menu = Gio.Menu()      # the same items in the header menu and in a cell's right-click menu
        for group in EDIT_MENU:
            section = Gio.Menu()
            for name in group:
                section.append(dict(EDIT_ACTIONS)[name], f'app.{name}')
            self.cell_menu.append_section(None, section)
        self.undo_btn = Gtk.Button(icon_name='edit-undo-symbolic', tooltip_text='Undo the last table edit',
                                   sensitive=False)
        self.undo_btn.connect('clicked', lambda *_: self._undo())
        header.pack_start(self.undo_btn)
        header.pack_start(Gtk.MenuButton(label='Edit', menu_model=self.cell_menu,
                                         tooltip_text='Edit the table at the selected cell (also with a right click on a cell)'))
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

        self.show_image = Gtk.ToggleButton(icon_name='image-x-generic-symbolic', active=True,
                                           tooltip_text='Show the screenshot next to the table')
        self.show_image.connect('toggled', lambda b: self.picture_frame.set_visible(b.get_active()))
        header.pack_end(self.show_image)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.picture = Gtk.Picture(can_shrink=True)
        if hasattr(self.picture, 'set_content_fit'):                       # GTK 4.8+
            self.picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        self.picture_frame = Gtk.Box(visible=False, margin_top=4, margin_bottom=4, margin_start=4, margin_end=4)
        self.picture.set_hexpand(True)
        self.picture_frame.append(self.picture)
        self.scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        self.paned = Gtk.Paned(start_child=self.picture_frame, end_child=self.scroll, vexpand=True,
                               shrink_start_child=True, shrink_end_child=True)
        box.append(self.paned)
        self.status = Gtk.Label(xalign=0, wrap=True)
        self.status.add_css_class('status')
        box.append(self.status)
        win.set_child(box)
        self.win = win

    def _show_table(self, focus=False):
        """Draw self.table: one entry per cell; probably misread cells in yellow, worth-a-look ones in pale yellow."""
        self.table, self.conf = edit.rectangular(self.table, self.conf)
        levels = doubt_levels(self.table, self.conf)
        grid = Gtk.Grid(column_spacing=0, row_spacing=0)
        self.entries = []
        for i, row in enumerate(self.table):
            line = []
            for j, val in enumerate(row):
                e = Gtk.Entry(text=val, has_frame=True)
                e.add_css_class('cell')
                if i == 0:
                    e.add_css_class('header-cell')
                level, why = levels[i][j]
                if level:
                    e.add_css_class('doubtful' if level == LIKELY else 'maybe')
                    e.set_tooltip_text(('Probably misread: ' if level == LIKELY else 'Worth a look: ') + why +
                                       '\nEditing the cell, or Edit → Mark cell as checked, clears the mark.')
                e.set_width_chars(max(4, min(28, len(val) + 1)))
                e.set_extra_menu(self.cell_menu)
                e.connect('changed', self._cell_changed, i, j)
                fc = Gtk.EventControllerFocus()
                fc.connect('enter', lambda _c, i=i, j=j: self._select(i, j))
                e.add_controller(fc)
                click = Gtk.GestureClick(button=3, propagation_phase=Gtk.PropagationPhase.CAPTURE)
                click.connect('pressed', lambda *_a, i=i, j=j: self._select(i, j))
                e.add_controller(click)
                grid.attach(e, j, i, 1, 1)
                line.append(e)
            self.entries.append(line)
        self.scroll.set_child(grid)
        has_table = bool(self.table and self.table[0])
        for name, _ in EDIT_ACTIONS:
            self.lookup_action(name).set_enabled(has_table)
        self.undo_btn.set_sensitive(bool(self.undo_stack))
        if has_table:
            self._select(min(self.cur[0], len(self.table) - 1), min(self.cur[1], len(self.table[0]) - 1))
            if focus:
                self.entries[self.cur[0]][self.cur[1]].grab_focus_without_selecting()

    def _select(self, i, j):
        self.cur = (i, j)

    def _cell_changed(self, entry, i, j):
        self.table[i][j] = entry.get_text()
        self._mark_checked(i, j)                     # the user looked at it

    def _mark_checked(self, i, j):
        entry = self.entries[i][j]
        if entry.has_css_class('doubtful') or entry.has_css_class('maybe'):
            entry.remove_css_class('doubtful')
            entry.remove_css_class('maybe')
            entry.set_tooltip_text(None)
        self.conf[i][j] = edit.REVIEWED

    def _edit(self, name):
        i, j = self.cur
        if not self.table or i >= len(self.table) or j >= len(self.table[i]):
            return
        if name == 'mark-checked':
            self._mark_checked(i, j)
            return
        if name == 'split-cell':
            result = edit.split_cell(self.table, self.conf, i, j, at=self.entries[i][j].get_position())
        else:
            fn = {'merge-right': edit.merge_right, 'insert-cell': edit.insert_cell, 'delete-cell': edit.delete_cell,
                  'delete-row': lambda t, k, i, j: edit.delete_row(t, k, i),
                  'delete-column': lambda t, k, i, j: edit.delete_column(t, k, j)}[name]
            result = fn(self.table, self.conf, i, j)
        if result is None:
            self.status.set_text({'merge-right': 'There is no cell on the right to merge with.',
                                  'split-cell': 'Nothing to split: put the cursor where the cell should be cut.'}[name])
            return
        self.undo_stack = self.undo_stack[-49:] + [(self.table, self.conf, self.cur)]
        self.table, self.conf = result
        self._show_table(focus=True)
        self.copy()

    def _undo(self):
        if self.undo_stack:
            self.table, self.conf, self.cur = self.undo_stack.pop()
            self._show_table(focus=True)
            self.copy()

    def _current_table(self):
        table = [list(r) for r in self.table]
        if self.drop_first.get_active():
            table = [r[1:] for r in table]
        return table

    def _show_image(self, png):
        """Show the screenshot beside the table (above it when the image is wide)."""
        tex = Gdk.Texture.new_from_bytes(GLib.Bytes.new(png))
        self.picture.set_paintable(tex)
        self.picture_frame.set_visible(self.show_image.get_active())
        w, h = tex.get_width(), tex.get_height()
        win_w, win_h = self.win.get_width() or 1000, self.win.get_height() or 640
        if w / h > 0.8 * win_w / win_h:     # wide image: on top, as tall as it needs (at most 40% of the window)
            self.paned.set_orientation(Gtk.Orientation.VERTICAL)
            self.paned.set_position(int(min(0.4 * win_h, h * min(1.0, win_w / w))) + 12)
        else:
            self.paned.set_orientation(Gtk.Orientation.HORIZONTAL)
            self.paned.set_position(int(min(0.45 * win_w, w * min(1.0, win_h / h))) + 12)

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
        levels = [lv for row in doubt_levels(self.table, self.conf) for lv, _ in row]
        likely, maybe = levels.count(LIKELY), levels.count(MAYBE)
        parts = [f'{likely} in yellow probably misread'] * bool(likely) + [f'{maybe} in pale yellow worth a look'] * bool(maybe)
        check = f' Check the marked cells: {" and ".join(parts)}.' if parts else ''
        self.status.set_text(f'Copied: {len(table)} rows x {ncol} columns. Paste it in your spreadsheet (Ctrl+V).'
                             f'{check} You can fix cells and copy again.')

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
                import io
                buf = io.BytesIO()
                img.save(buf, 'PNG')
                png = buf.getvalue()
                table, conf = read_table(img, lang=self.lang)
                with open(os.path.join(CACHE, 'last.tsv'), 'w') as f:
                    f.write(to_tsv(table))
                log(f'processed {img.size}: {len(table)} rows')
                err = None
            except Exception as ex:  # shown in the status bar
                import traceback
                log('ERROR ' + traceback.format_exc())
                table, conf, png, err = [], [], None, str(ex)
            if delete and isinstance(path_or_image, str):
                try:
                    os.remove(path_or_image)
                except OSError:
                    pass
            GLib.idle_add(self._done, table, conf, png, err)

        threading.Thread(target=work, daemon=True).start()

    def _done(self, table, conf, png, err):
        if png:
            self._show_image(png)
        if err:
            self.status.set_text(f'Error: {err}')
        elif not table:
            self.status.set_text('No text found in the image.')
        else:
            self.table, self.conf, self.undo_stack, self.cur = table, conf, [], (0, 0)
            self._show_table()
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
            # load the OCR language now, while the user selects the area: the first reading is then faster
            from .ocr import warm_up
            threading.Thread(target=warm_up, args=(self.lang,), daemon=True).start()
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
