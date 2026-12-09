#!/usr/bin/env bash
# Install TableSnap for the current user (Linux + GNOME, tested on Fedora/Nobara).
#
#   ./install.sh                                        command + menu entries
#   ./install.sh --shortcut '<Super><Shift>t'           also a GNOME keyboard shortcut (opens the capture tool)
#   ./install.sh --shortcut '<Super><Shift>t' --clipboard
#                                                       the shortcut reads your last screenshot instead
#   ./install.sh --no-deps                              skip the system package check
#
# Files go to ~/.local/share/tablesnap (app), ~/.local/bin/tablesnap (command) and
# ~/.local/share/applications (menu). The cloned folder can be deleted afterwards.
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$HOME/.local/share/tablesnap"
BIN="$HOME/.local/bin"
APPS="$HOME/.local/share/applications"

SHORTCUT=""
CLIPBOARD=0
DEPS=1
while [ $# -gt 0 ]; do
    case "$1" in
        --shortcut) SHORTCUT="${2:?--shortcut needs a key binding, e.g. '<Super><Shift>t'}"; shift 2 ;;
        --clipboard) CLIPBOARD=1; shift ;;
        --no-deps) DEPS=0; shift ;;
        -h|--help) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Unknown option: $1 (see ./install.sh --help)" >&2; exit 1 ;;
    esac
done

# ---------------------------------------------------------------- system dependencies
PACKAGES=(python3 python3-gobject gtk4 python3-pillow python3-numpy tesseract-libs tesseract-langpack-eng)
if [ "$DEPS" = 1 ]; then
    if command -v rpm >/dev/null && command -v dnf >/dev/null; then
        MISSING=()
        for p in "${PACKAGES[@]}"; do rpm -q "$p" >/dev/null 2>&1 || MISSING+=("$p"); done
        if [ ${#MISSING[@]} -gt 0 ]; then
            echo "Installing missing packages: ${MISSING[*]}"
            sudo dnf install -y "${MISSING[@]}"
        else
            echo "System packages: OK"
        fi
    else
        echo "No dnf found: install these (or your distro's equivalents) yourself: ${PACKAGES[*]}"
    fi
fi

if ! /usr/bin/python3 -c "import gi; gi.require_version('Gtk', '4.0'); from gi.repository import Gtk; import PIL, numpy" 2>/dev/null; then
    echo "Warning: python3 cannot load GTK 4, Pillow or numpy. TableSnap will not start until they are installed." >&2
fi

# ---------------------------------------------------------------- app files
mkdir -p "$APP_DIR" "$BIN" "$APPS"
rm -rf "$APP_DIR/tablesnap"
cp -r "$SRC/tablesnap" "$APP_DIR/"
find "$APP_DIR" -name '__pycache__' -type d -prune -exec rm -rf {} +

cat > "$BIN/tablesnap" <<EOF
#!/bin/sh
PYTHONPATH="$APP_DIR\${PYTHONPATH:+:\$PYTHONPATH}" exec /usr/bin/python3 -m tablesnap "\$@"
EOF
chmod +x "$BIN/tablesnap"

write_entry() {  # file name comment exec
    cat > "$APPS/$1" <<EOF
[Desktop Entry]
Type=Application
Name=$2
Comment=$3
Exec=$4
Icon=x-office-spreadsheet
Categories=Utility;Office;
Keywords=table;ocr;screenshot;spreadsheet;
StartupNotify=true
EOF
}
write_entry io.github.tablesnap.desktop "TableSnap" \
    "Screenshot a table and copy it as rows and columns" "$BIN/tablesnap"
write_entry io.github.tablesnap.clipboard.desktop "TableSnap (from last screenshot)" \
    "Read the table from your last screenshot or the clipboard image" "$BIN/tablesnap --clipboard"
update-desktop-database "$APPS" >/dev/null 2>&1 || true
echo "Installed: $BIN/tablesnap and the TableSnap menu entries"

case ":$PATH:" in
    *":$BIN:"*) ;;
    *) echo "Note: $BIN is not in your PATH; the menu entries work, but to run 'tablesnap' from a terminal add it." ;;
esac

# ---------------------------------------------------------------- optional GNOME shortcut
if [ -n "$SHORTCUT" ]; then
    CMD="$BIN/tablesnap"
    [ "$CLIPBOARD" = 1 ] && CMD="$BIN/tablesnap --clipboard"
    /usr/bin/python3 - "$SHORTCUT" "$CMD" <<'PY'
import ast, subprocess, sys
binding, cmd = sys.argv[1], sys.argv[2]
schema = 'org.gnome.settings-daemon.plugins.media-keys'
path = '/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/tablesnap/'
cur = subprocess.run(['gsettings', 'get', schema, 'custom-keybindings'], capture_output=True, text=True).stdout.strip()
paths = [] if cur.startswith('@as') else ast.literal_eval(cur)
if path not in paths:
    paths.append(path)
    subprocess.run(['gsettings', 'set', schema, 'custom-keybindings', str(paths)], check=True)
k = f'{schema}.custom-keybinding:{path}'
for key, val in (('name', 'TableSnap'), ('command', cmd), ('binding', binding)):
    subprocess.run(['gsettings', 'set', k, key, val], check=True)
print(f'Shortcut {binding} -> {cmd}')
PY
fi
