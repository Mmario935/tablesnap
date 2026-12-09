#!/usr/bin/env bash
# Remove TableSnap for the current user: app files, command, menu entries and the GNOME shortcut.
# System packages (tesseract, GTK, ...) are left installed. Add --purge to also delete ~/.cache/tablesnap.
set -euo pipefail

APPS="$HOME/.local/share/applications"
rm -rf "$HOME/.local/share/tablesnap"
rm -f "$HOME/.local/bin/tablesnap" "$APPS/io.github.tablesnap.desktop" "$APPS/io.github.tablesnap.clipboard.desktop"
update-desktop-database "$APPS" >/dev/null 2>&1 || true

if command -v gsettings >/dev/null; then
    /usr/bin/python3 - <<'PY'
import ast, subprocess
schema = 'org.gnome.settings-daemon.plugins.media-keys'
path = '/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/tablesnap/'
cur = subprocess.run(['gsettings', 'get', schema, 'custom-keybindings'], capture_output=True, text=True).stdout.strip()
paths = [] if not cur or cur.startswith('@as') else ast.literal_eval(cur)
if path in paths:
    paths.remove(path)
    subprocess.run(['gsettings', 'set', schema, 'custom-keybindings', str(paths)], check=True)
    k = f'{schema}.custom-keybinding:{path}'
    for key in ('name', 'command', 'binding'):
        subprocess.run(['gsettings', 'reset', k, key])
    print('Removed the TableSnap keyboard shortcut')
PY
fi

[ "${1:-}" = "--purge" ] && rm -rf "$HOME/.cache/tablesnap"
echo "TableSnap uninstalled"
