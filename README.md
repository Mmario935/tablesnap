# TableSnap

Screenshot any table on your screen and paste it as **real rows and columns** into Google Sheets, LibreOffice or Excel.

Useful when an app, PDF or image shows a table you can't select or copy. TableSnap reads the screenshot with local OCR (Tesseract, nothing leaves your computer) and rebuilds the cells from the position of each word:

- **Tables without lines** (query result grids, reports, dashboards): columns are found from the empty vertical gaps shared by the rows.
- **Tables with grid lines** (Excel, PDFs): the lines are detected, removed before OCR and used as cell borders.
- **Numeric columns**: typical OCR mix-ups are fixed (O→0, l→1, stray characters).
- **Dark mode** screenshots are handled automatically.

Platform: **Linux with GNOME** (tested on Fedora / Nobara, Wayland and X11).

## Install

```sh
git clone https://github.com/Mmario935/tablesnap.git
cd tablesnap
./install.sh --shortcut '<Super><Shift>t' --clipboard
```

The installer:
1. installs the missing system packages with `dnf` (asks for your password): `python3-gobject`, `gtk4`, `python3-pillow`, `python3-numpy`, `tesseract-libs`, `tesseract-langpack-eng`. No pip needed;
2. copies the app to `~/.local/share/tablesnap` and creates the `tablesnap` command in `~/.local/bin`;
3. adds **TableSnap** and **TableSnap (from last screenshot)** to the app menu;
4. with `--shortcut`, adds a GNOME keyboard shortcut. With `--clipboard`, the shortcut reads your last screenshot. Without it, the shortcut opens the capture tool.

After installing, you can delete the cloned folder. To update, `git pull` and run `./install.sh` again.

Other options: `./install.sh` (no shortcut), `./install.sh --no-deps` (skip the package check), `./install.sh --help`.

## Usage

**Quick way (with the shortcut above):**
1. **Super+Shift+S** (or PrtSc): GNOME's normal screenshot tool. Select the table.
2. **Super+Shift+T**: TableSnap reads that screenshot, shows the table and copies it.
3. **Ctrl+V** in your spreadsheet.

**From the menu or terminal:**
- `tablesnap`: opens the GNOME capture tool. Select the area and a window shows the table, already copied.
  - Edit any cell before pasting, then press **Copy table**.
  - **Drop 1st column** removes a row-number column.
  - The header buttons take a new capture, open an image file or read an image from the clipboard.
- `tablesnap --clipboard` (alias `--last`): reads the last screenshot saved in the last 10 minutes, or else the image in the clipboard. This is the most reliable option if the screenshot portal fails.
- `tablesnap --file shot.png`: opens an existing image.
- `tablesnap --file shot.png --print`: prints the table as TSV in the terminal, without a window.
- `--lang eng+spa`: OCR in several languages. Install the language pack first, e.g. `sudo dnf install tesseract-langpack-spa`.

When pasting, Google Sheets and LibreOffice use the HTML version of the table, and Excel and other apps use the tab-separated text. Either way, every value lands in its own cell.

## Uninstall

```sh
./uninstall.sh          # app, command, menu entries and shortcut
./uninstall.sh --purge  # also deletes ~/.cache/tablesnap (log and last capture)
```

## Troubleshooting

- The log and the last processed image are in `~/.cache/tablesnap/`.
- If **New capture** does nothing, take the screenshot with PrtSc and use `tablesnap --clipboard` or the paste-image button.
- "libtesseract not found" or "No tessdata found": run `sudo dnf install tesseract-libs tesseract-langpack-eng`.

## Project layout

- `tablesnap/ocr.py`: image preprocessing (grayscale, dark mode, grid-line removal, upscaling) and OCR through the system `libtesseract` via ctypes. Low-confidence words are read again on their own.
- `tablesnap/table.py`: rebuilds rows and columns, and exports TSV and HTML.
- `tablesnap/app.py`: GTK 4 window, screenshot through xdg-desktop-portal, and clipboard.
- `tests/`: unit tests for the table reconstruction (`python3 -m unittest`).

## Limitations

- Merged cells or cells with several lines of text may end up in a neighbouring cell. Fix them in the window before copying.
- Only GNOME on Linux is supported for now.

## License

[MIT](LICENSE)
