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
  <img src="https://img.shields.io/badge/platform-Linux%20(GNOME)%20%7C%20macOS-6f2dbd" alt="Platforms">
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

## Install

Pick a version on the [Releases](https://github.com/Mmario935/tablesnap/releases) page, or clone the latest code:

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

The installer runs `brew install python gtk4 pygobject3 adwaita-icon-theme tesseract numpy pillow`. The first time, this can take several minutes. For Spanish accents, also run `brew install tesseract-lang` (all languages, large download). It then creates **TableSnap.app** in `~/Applications` and the `tablesnap` command. The first capture asks for **Screen Recording** permission (System Settings → Privacy & Security). On macOS the table is copied as tab-separated text, which Excel, Numbers and Google Sheets split into cells.

After installing, on either system, you can delete the cloned folder.

## Usage

**Linux, quick way (with the shortcut above):**
1. **Super+Shift+S** (or PrtSc): GNOME's normal screenshot tool. Select the table.
2. **Super+Shift+T**: TableSnap reads that screenshot, shows the table and copies it.
3. **Ctrl+V** in your spreadsheet.

**macOS:** open **TableSnap** from Spotlight or the Dock, drag over the table, then press **Cmd+V** in your spreadsheet.

**The window:** you can edit any cell before pasting, then press **Copy table**. **Drop 1st column** removes a row-number column. The header buttons take a new capture, open an image file, read an image from the clipboard or show the version (About).

**Command line:**
- `tablesnap`: take a screenshot of an area and open the table window.
- `tablesnap --clipboard` (alias `--last`): read the last screenshot saved in the last 10 minutes, or else the image in the clipboard.
- `tablesnap --file shot.png`: open an existing image.
- `tablesnap --file shot.png --print`: print the table as TSV in the terminal, without a window.
- `tablesnap --lang eng`: choose the OCR languages. The default is Spanish + English when both are installed. Other languages need their pack, e.g. `sudo dnf install tesseract-langpack-por` (Linux) or `brew install tesseract-lang` (macOS).
- `tablesnap --version`: print the installed version.

On Linux, Google Sheets and LibreOffice paste the HTML version of the table, and Excel and other apps paste the tab-separated text. Either way, every value lands in its own cell.

## Update

```sh
cd tablesnap && git pull && ./install.sh   # or download a newer release and run ./install.sh
```

Changes in each version are listed in [CHANGELOG.md](CHANGELOG.md).

## Uninstall

```sh
./uninstall.sh          # app, command, menu entries / TableSnap.app, icons and shortcut
./uninstall.sh --purge  # also deletes ~/.cache/tablesnap (log and last capture)
```

System packages (Tesseract, GTK…) are kept.

## Troubleshooting

- The log and the last processed image are in `~/.cache/tablesnap/`.
- Linux: if **New capture** does nothing, take the screenshot with PrtSc, then run `tablesnap --clipboard` or use the paste-image button.
- macOS: if the capture comes out empty, allow TableSnap in System Settings → Privacy & Security → Screen Recording, then reopen it.
- "libtesseract not found" or "No tessdata found": run `sudo dnf install tesseract-libs tesseract-langpack-eng` (Linux) or `brew install tesseract` (macOS).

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
- `tablesnap/table.py`: rebuilds rows and columns, and exports TSV and HTML.
- `tablesnap/app.py`: GTK 4 window, screenshots (xdg-desktop-portal on Linux, `screencapture` on macOS) and clipboard.
- `data/icons/`: the logo (`tablesnap.png`) and the icons built from it with `python3 tools/make_icons.py`.

### Releasing a new version

1. Update `__version__` in `tablesnap/__init__.py` and add a section to `CHANGELOG.md`.
2. Commit, then tag and push: `git tag v0.3.0 && git push origin main v0.3.0`.
3. GitHub Actions checks that the tag matches the version and publishes the release, with the CHANGELOG notes and a source archive.

## Limitations

- Merged cells or cells with several lines of text may end up in a neighbouring cell. Fix them in the window before copying.
- Very small text (under about 12 px) can still lose accents or mix up similar characters. Zoom in before taking the screenshot when you can.
- macOS support is new and less tested than Linux. There is no global keyboard shortcut on macOS yet.

## License

[MIT](LICENSE)
