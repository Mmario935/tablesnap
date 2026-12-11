#!/usr/bin/env bash
# Install TableSnap for the current user. Linux (GNOME) and macOS.
#
#   ./install.sh                                        command + app menu entry
#   ./install.sh --shortcut '<Super><Shift>t'           Linux: also a GNOME keyboard shortcut (opens the capture tool)
#   ./install.sh --shortcut '<Super><Shift>t' --clipboard
#                                                       Linux: the shortcut reads your last screenshot instead
#   ./install.sh --no-deps                              skip installing system packages (dnf / Homebrew)
#
# Linux: app in ~/.local/share/tablesnap, command in ~/.local/bin, menu entries and icons in ~/.local/share.
# macOS: app in ~/Library/Application Support/TableSnap, TableSnap.app in ~/Applications, command in Homebrew's bin.
# The cloned folder can be deleted afterwards.
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
VERSION="$(sed -n "s/^__version__ = '\(.*\)'/\1/p" "$SRC/tablesnap/__init__.py")"
APP_ID="io.github.tablesnap"

SHORTCUT=""
CLIPBOARD=0
DEPS=1
while [ $# -gt 0 ]; do
    case "$1" in
        --shortcut) SHORTCUT="${2:?--shortcut needs a key binding, e.g. '<Super><Shift>t'}"; shift 2 ;;
        --clipboard) CLIPBOARD=1; shift ;;
        --no-deps) DEPS=0; shift ;;
        -h|--help) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Unknown option: $1 (see ./install.sh --help)" >&2; exit 1 ;;
    esac
done

copy_app() {  # destination folder: package + icons
    mkdir -p "$1"
    rm -rf "$1/tablesnap" "$1/icons"
    cp -R "$SRC/tablesnap" "$1/"
    mkdir -p "$1/icons"
    cp -R "$SRC/data/icons/hicolor" "$1/icons/"
    find "$1" -name '__pycache__' -type d -prune -exec rm -rf {} +
    # started as a script, Python looks for the package next to it: never in the current folder
    printf '%s\n' 'import os, sys' \
        'sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))' \
        'from tablesnap.__main__ import main' 'sys.exit(main())' > "$1/run_tablesnap.py"
}

# ====================================================================== macOS
install_macos() {
    if ! command -v brew >/dev/null; then
        echo "Homebrew is required: install it from https://brew.sh and run ./install.sh again." >&2
        exit 1
    fi
    BREW="$(brew --prefix)"
    if [ "$DEPS" = 1 ]; then
        echo "Checking Homebrew packages (installing the missing ones can take a while the first time)..."
        MISSING=""
        for f in pygobject3 gtk4 adwaita-icon-theme tesseract numpy pillow; do   # pygobject3 brings python
            brew list --formula "$f" >/dev/null 2>&1 || MISSING="$MISSING $f"
        done
        if [ -n "$MISSING" ]; then
            # shellcheck disable=SC2086
            brew install $MISSING || echo "Homebrew reported a problem; checking whether the dependencies work anyway..."
        else
            echo "Homebrew packages: OK"
        fi
    fi

    PY=""
    for c in "$BREW/bin/python3" "$BREW"/opt/python@3.*/bin/python3.*[0-9]; do
        if [ -x "$c" ] && "$c" -c "import gi; gi.require_version('Gtk', '4.0'); from gi.repository import Gtk; import PIL, numpy" 2>/dev/null; then
            PY="$c"; break
        fi
    done
    if [ -z "$PY" ]; then
        echo "No Homebrew python3 can load GTK 4, Pillow and numpy. Run: brew install python gtk4 pygobject3 numpy pillow" >&2
        exit 1
    fi

    DATA="$HOME/Library/Application Support/TableSnap"
    copy_app "$DATA"

    LAUNCH="#!/bin/sh
exec \"$PY\" \"$DATA/run_tablesnap.py\" \"\$@\""
    printf '%s\n' "$LAUNCH" > "$BREW/bin/tablesnap"
    chmod +x "$BREW/bin/tablesnap"

    APP="$HOME/Applications/TableSnap.app"
    rm -rf "$APP"
    mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
    printf '%s\n' "$LAUNCH" > "$APP/Contents/MacOS/TableSnap"
    chmod +x "$APP/Contents/MacOS/TableSnap"
    cp "$SRC/data/icons/tablesnap.icns" "$APP/Contents/Resources/tablesnap.icns"
    cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>TableSnap</string>
    <key>CFBundleDisplayName</key><string>TableSnap</string>
    <key>CFBundleIdentifier</key><string>$APP_ID</string>
    <key>CFBundleExecutable</key><string>TableSnap</string>
    <key>CFBundleIconFile</key><string>tablesnap</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>$VERSION</string>
    <key>CFBundleVersion</key><string>$VERSION</string>
    <key>LSMinimumSystemVersion</key><string>11.0</string>
    <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
EOF
    touch "$APP"
    echo "Installed TableSnap $VERSION: $APP and the 'tablesnap' command ($BREW/bin/tablesnap)"
    echo "The first capture asks for Screen Recording permission (System Settings > Privacy & Security)."
    [ -n "$SHORTCUT" ] && echo "Note: --shortcut is GNOME only. On macOS, open TableSnap from Spotlight or the Dock."
    return 0
}

# ====================================================================== Linux
install_linux() {
    PACKAGES=(python3 python3-gobject gtk4 python3-pillow python3-numpy tesseract-libs tesseract-langpack-eng tesseract-langpack-spa)
    if [ "$DEPS" = 1 ]; then
        if command -v rpm >/dev/null && command -v dnf >/dev/null; then
            MISSING=()
            for p in "${PACKAGES[@]}"; do rpm -q "$p" >/dev/null 2>&1 || MISSING+=("$p"); done
            if [ ${#MISSING[@]} -gt 0 ]; then
                echo "Installing missing packages: ${MISSING[*]}"
                # no terminal (update from the app window): ask for the password with the desktop's dialog
                if [ ! -t 0 ] && command -v pkexec >/dev/null; then
                    pkexec dnf install -y "${MISSING[@]}"
                else
                    sudo dnf install -y "${MISSING[@]}"
                fi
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

    APP_DIR="$HOME/.local/share/tablesnap"
    BIN="$HOME/.local/bin"
    APPS="$HOME/.local/share/applications"
    ICONS="$HOME/.local/share/icons/hicolor"
    copy_app "$APP_DIR"
    mkdir -p "$BIN" "$APPS" "$ICONS"
    cp -R "$SRC/data/icons/hicolor/." "$ICONS/"
    gtk-update-icon-cache -q -t -f "$ICONS" >/dev/null 2>&1 || true

    cat > "$BIN/tablesnap" <<EOF
#!/bin/sh
exec /usr/bin/python3 "$APP_DIR/run_tablesnap.py" "\$@"
EOF
    chmod +x "$BIN/tablesnap"

    write_entry() {  # file name comment exec
        cat > "$APPS/$1" <<EOF
[Desktop Entry]
Type=Application
Name=$2
Comment=$3
Exec=$4
Icon=$APP_ID
Categories=Utility;Office;
Keywords=table;ocr;screenshot;spreadsheet;
StartupNotify=true
X-TableSnap-Version=$VERSION
EOF
    }
    write_entry "$APP_ID.desktop" "TableSnap" \
        "Screenshot a table and copy it as rows and columns" "$BIN/tablesnap"
    write_entry "$APP_ID.clipboard.desktop" "TableSnap (from last screenshot)" \
        "Read the table from your last screenshot or the clipboard image" "$BIN/tablesnap --clipboard"
    update-desktop-database "$APPS" >/dev/null 2>&1 || true
    echo "Installed TableSnap $VERSION: $BIN/tablesnap and the TableSnap menu entries"

    case ":$PATH:" in
        *":$BIN:"*) ;;
        *) echo "Note: $BIN is not in your PATH; the menu entries work, but to run 'tablesnap' from a terminal add it." ;;
    esac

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
}

case "$(uname -s)" in
    Darwin) install_macos ;;
    Linux) install_linux ;;
    *) echo "Unsupported system: $(uname -s)" >&2; exit 1 ;;
esac
