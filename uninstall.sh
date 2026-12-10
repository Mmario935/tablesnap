#!/usr/bin/env bash
# Remove TableSnap for the current user (Linux and macOS): app files, command, menu entries/app bundle, icons
# and the GNOME shortcut. System packages (tesseract, GTK, ...) are left installed.
# Add --purge to also delete the cache (~/.cache/tablesnap: log and last capture).
set -euo pipefail

if [ "$(uname -s)" = "Darwin" ]; then
    rm -rf "$HOME/Library/Application Support/TableSnap" "$HOME/Applications/TableSnap.app"
    if command -v brew >/dev/null; then rm -f "$(brew --prefix)/bin/tablesnap"; fi
else
    APPS="$HOME/.local/share/applications"
    rm -rf "$HOME/.local/share/tablesnap"
    rm -f "$HOME/.local/bin/tablesnap" "$APPS/io.github.tablesnap.desktop" "$APPS/io.github.tablesnap.clipboard.desktop"
    rm -f "$HOME"/.local/share/icons/hicolor/*/apps/io.github.tablesnap.png
    update-desktop-database "$APPS" >/dev/null 2>&1 || true
    gtk-update-icon-cache -q -t -f "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true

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
fi

[ "${1:-}" = "--purge" ] && rm -rf "$HOME/.cache/tablesnap"
echo "TableSnap uninstalled"
