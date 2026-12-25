<p align="center">
  <img src="data/icons/hicolor/256x256/apps/io.github.tablesnap.png" width="128" alt="TableSnap logo">
</p>

<h1 align="center">TableSnap</h1>

<p align="center">
  Screenshot any table on your screen and paste it as <b>real rows and columns</b> into Google Sheets, LibreOffice, Excel or Numbers.
</p>

<p align="center">
  <a href="https://github.com/Mmario935/tablesnap/releases/latest"><img src="https://img.shields.io/github/v/release/Mmario935/tablesnap?label=version" alt="Latest version"></a>
  <a href="https://github.com/Mmario935/tablesnap/actions/workflows/ci.yml"><img src="https://github.com/Mmario935/tablesnap/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/platform-Linux%20(GNOME)%20%7C%20macOS%20%7C%20Windows-6f2dbd" alt="Platforms">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT license"></a>
</p>

Useful when an app, PDF or image shows a table you can't select or copy. TableSnap reads the screenshot with local OCR (Tesseract, nothing leaves your computer) and rebuilds the cells from the position of each word:

- **Tables without lines** (query result grids, reports, dashboards): columns are found from the empty vertical gaps shared by the rows.
- **Tables with grid lines** (Excel, PDFs): the lines are detected, even faint ones, removed before OCR and used as cell borders.
- **Any colours**: coloured header rows (white on green, black on orange, gradients), striped rows and dark mode. Every pixel is compared with its own local background.
- **Numeric columns**: doubtful cells are read again with digits only, lost decimal points or thousands separators are restored from the column's format, and typical mix-ups are fixed (O→0, l→1).
- **Spanish and English** text, including accents and ñ.

| Platform | Status |
| --- | --- |
| Linux with GNOME (Fedora / Nobara, Wayland and X11) | Supported |
| macOS 11+ (Apple Silicon and Intel, with Homebrew) | Experimental |
| Windows 10 / 11 (with MSYS2) | Experimental |

## Install

Download the latest version from the [Releases](https://github.com/Mmario935/tablesnap/releases) page (`.zip` for Windows, `.tar.gz` for Linux and macOS) and unpack it, or clone the code:

```sh
git clone https://github.com/Mmario935/tablesnap.git
cd tablesnap
```

### Linux (GNOME)

```sh
./install.sh --shortcut '<Super><Shift>t' --clipboard
```

The installer:
1. installs the missing system packages with `dnf` (asks for your password): `python3-gobject`, `gtk4`, `python3-pillow`, `python3-numpy`, `tesseract-libs`, `tesseract-langpack-eng` and `tesseract-langpack-spa`. No pip needed;
2. copies the app to `~/.local/share/tablesnap` and creates the `tablesnap` command in `~/.local/bin`;
3. adds **TableSnap** and **TableSnap (from last screenshot)** to the app menu, with the app icon;
4. with `--shortcut`, adds a GNOME keyboard shortcut. With `--clipboard`, the shortcut reads your last screenshot. Without it, the shortcut opens the capture tool.

Other options: `./install.sh` (no shortcut), `./install.sh --no-deps` (skip the package check), `./install.sh --help`.

### macOS (experimental)

Needs [Homebrew](https://brew.sh). Then:

```sh
./install.sh
```

The installer runs `brew install` for the missing packages among `pygobject3 gtk4 adwaita-icon-theme tesseract numpy pillow`. The first time, this can take several minutes. For Spanish accents, also run `brew install tesseract-lang` (all languages, large download). It then creates **TableSnap.app** in `~/Applications` and the `tablesnap` command. The first capture asks for **Screen Recording** permission (System Settings → Privacy & Security). On macOS the table is copied as tab-separated text, which Excel, Numbers and Google Sheets split into cells.

### Windows (experimental)

Open PowerShell in the unpacked folder and run:

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1 -Shortcut "Ctrl+Alt+T"
```

TableSnap runs on the GTK 4, Python and Tesseract packages of [MSYS2](https://www.msys2.org). The installer:
1. installs MSYS2 with `winget` if it is missing (in `C:\msys64`), then the MSYS2 packages TableSnap needs, English and Spanish OCR included. The first time, this can take several minutes;
2. copies the app to `%LOCALAPPDATA%\TableSnap` and adds the `tablesnap` command to your user PATH;
3. adds **TableSnap** and **TableSnap (from last screenshot)** to the Start menu;
4. with `-Shortcut`, sets a keyboard shortcut on the Start menu entry. With `-Clipboard`, the shortcut reads your last screenshot instead.

Other options: `-NoDeps` (skip MSYS2 and the packages). To uninstall: `powershell -ExecutionPolicy Bypass -File uninstall.ps1` (add `-Purge` to also delete the cache). MSYS2 is kept.

After installing, on any system, you can delete the unpacked or cloned folder.

## Usage

**Linux, quick way (with the shortcut above):**
1. **Super+Shift+S** (or PrtSc): GNOME's normal screenshot tool. Select the table.
2. **Super+Shift+T**: TableSnap reads that screenshot, shows the table and copies it.
3. **Ctrl+V** in your spreadsheet.

**macOS:** open **TableSnap** from Spotlight or the Dock, drag over the table, then press **Cmd+V** in your spreadsheet.

**Windows:** open **TableSnap** from the Start menu (or press your shortcut), select the table with the snipping overlay, then press **Ctrl+V** in your spreadsheet. If you already took the screenshot with **Win+Shift+S**, use **TableSnap (from last screenshot)**.

**The window:**
- The screenshot is shown next to the table (above it when the image is wide), so you can compare them. The image button hides it.
- **Cells in yellow are probably misread**: OCR was unsure, or the cell does not fit the rest of its column: it is empty where every other row has a value, its format differs (`N 7687` among `N-7690`), it has one digit more or less than the other codes, it is one character away from a value the column repeats (`$62` among `$68`), it has no letter or digit (`|`), or one of its words appears elsewhere with accents (`Lucia` next to `Lucía`).
- **Cells in pale yellow are worth a look**: OCR was not fully sure. Many are right, but a good share of the mistakes are only caught here.
- Hover a marked cell to see why. Editing it, or **Edit → Mark cell as checked**, clears the mark. On real spreadsheet screenshots the two shades together catch about 9 of every 10 mistakes, so a quick look over the rest is still worth it.
- Edit any cell before pasting, then press **Copy table**.
- **Edit** (or right-click a cell) fixes the structure at the selected cell: merge it with the cell on its right, split it at the cursor, insert or delete a cell (the rest of the row moves right or left), delete the row or the column. **Undo** reverts the last of these edits. After each edit the table is copied again.
- **Drop 1st column** removes a row-number column.
- The header buttons take a new capture, open an image file or read an image from the clipboard. The **☰ menu** has **Check for updates…** and **About TableSnap**.

**Command line:**
- `tablesnap`: take a screenshot of an area and open the table window.
- `tablesnap --clipboard` (alias `--last`): read the last screenshot saved in the last 10 minutes, or else the image in the clipboard.
- `tablesnap --file shot.png`: open an existing image.
- `tablesnap --file shot.png --print`: print the table as TSV in the terminal, without a window.
- `tablesnap --lang eng`: choose the OCR languages. The default is Spanish + English when both are installed. Other languages need their pack, e.g. `sudo dnf install tesseract-langpack-por` (Linux) or `brew install tesseract-lang` (macOS).
- `tablesnap --version`: print the installed version.
- `tablesnap --check-update`: check whether a newer version exists (changes nothing).
- `tablesnap --update`: check, and install the newer version if you answer `y`.

On Linux, Google Sheets and LibreOffice paste the HTML version of the table, and Excel and other apps paste the tab-separated text. Either way, every value lands in its own cell.

## Update

In the app: **☰ menu → Check for updates…**. TableSnap never checks or updates on its own; it only acts when you ask:
1. it asks GitHub for the latest release and tells you whether there is a newer version, with its changes;
2. only if you press **Update**, it downloads that release, checks its SHA-256 checksum, and runs the release's installer, the same as a manual install. If new system packages are needed, your system asks for your password;
3. when it finishes, it asks whether to restart TableSnap now.

From a terminal, `tablesnap --update` does the same and asks `[y/N]` before installing. Copies run from a cloned folder are not updated from the app: use `git pull` and run the installer again.

Changes in each version are listed in [CHANGELOG.md](CHANGELOG.md).

## Uninstall

```sh
./uninstall.sh          # app, command, menu entries / TableSnap.app, icons and shortcut
./uninstall.sh --purge  # also deletes ~/.cache/tablesnap (log and last capture)
```

System packages (Tesseract, GTK…) are kept.

## Troubleshooting

- The log and the last processed image are in `~/.cache/tablesnap/` (`%USERPROFILE%\.cache\tablesnap` on Windows).
- Linux: if **New capture** does nothing, take the screenshot with PrtSc, then run `tablesnap --clipboard` or use the paste-image button.
- macOS: if the capture comes out empty, allow TableSnap in System Settings → Privacy & Security → Screen Recording, then reopen it.
- Windows: if nothing happens after the snip, the snip may not have reached the clipboard: take it with **Win+Shift+S** and use **TableSnap (from last screenshot)**.
- "libtesseract not found" or "No tessdata found": run `sudo dnf install tesseract-libs tesseract-langpack-eng` (Linux), `brew install tesseract` (macOS) or the Windows installer again.

## Development

```sh
python3 -m unittest -v                                  # tests (the OCR tests need Tesseract)
python3 -m tablesnap --file tests/fixtures/simple.png --print
python3 tools/bench.py                                  # accuracy on 60 synthetic tables
python3 tools/bench.py -n 0 --real cases.json -v        # accuracy on your own screenshots
```

Run the benchmark before and after any change to the OCR or the table rebuilding: it is how every setting in
`tablesnap/ocr.py` was chosen.

- `tablesnap/ocr.py`: image preprocessing (local-background contrast, row separators, grid-line removal, upscaling to a target text height) and OCR through the system `libtesseract` via ctypes. Low-confidence words and numeric cells are read again on their own.
- `tablesnap/table.py`: rebuilds rows and columns, marks doubtful cells, and exports TSV and HTML.
- `tablesnap/edit.py`: the table edits of the window (merge, split, shift cells, delete rows and columns).
- `tablesnap/app.py`: GTK 4 window, screenshots (xdg-desktop-portal on Linux, `screencapture` on macOS, the snipping overlay on Windows) and clipboard.
- `tablesnap/updates.py`: update check and install, only on request.
- `data/icons/`: the logo (`tablesnap.png`) and the icons built from it (PNG, `.icns`, `.ico`) with `python3 tools/make_icons.py`.

### Releasing a new version

1. Update `__version__` in `tablesnap/__init__.py` and add a section to `CHANGELOG.md`.
2. Commit, then tag and push: `git tag v0.3.0 && git push origin main v0.3.0`.
3. GitHub Actions checks that the tag matches the version and publishes the release, with the CHANGELOG notes and a source archive.

## Limitations

- Merged cells or cells with several lines of text may end up in a neighbouring cell. Fix them in the window before copying (**Edit → Merge** / **Split**).
- Very small text (under about 12 px) can still lose accents or mix up similar characters. Zoom in before taking the screenshot when you can.
- macOS and Windows support is new and less tested than Linux. There is no global keyboard shortcut on macOS yet.

## License

[MIT](LICENSE)
