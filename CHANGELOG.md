# Changelog

All notable changes to TableSnap are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/).

## [0.6.0] - 2026-12-24

Much better on real spreadsheet screenshots: on three that read badly (a sales report with dotted borders and a
two-level coloured header, an employee list with filter buttons, a grade sheet with a title and coloured
columns), correct cells went from 12.8% to 93.4%. On the synthetic benchmark, three random sets went from
95.2%, 94.9% and 95.3% to 94.9%, 97.1% and 96.1% of cells, and numbers from 98.5–98.8% to 98.9–99.9%.

### Changed
- Many more misread cells are marked, in two shades. Yellow, probably misread: besides low OCR confidence and
  lost accents, a cell that does not fit its column (empty where the rest has values, a different format, one
  digit more or less than the other codes, one character away from a value the column repeats like `$62` among
  `$68`, or a stray `|`). Pale yellow, worth a look: OCR was not fully sure (confidence 70–85%). On the three
  real screenshots the marks catch 16 of the 17 remaining mistakes (4 before); on synthetic tables, about 60%
  (30% before). Hovering a cell says why it is marked.
- **Edit → Mark cell as checked** clears a cell's mark without editing it.

### Fixed
- Dotted and dashed grid lines are found and erased (they were read as text and broke the whole table).
- Grid lines are found as thin ridges in the screenshot itself, so the edge of a coloured fill (a header row) is
  no longer taken for a line and erased with its text; borders at the very edge of the screenshot are found too.
- With a full grid, each cell's own fill colour is its background: coloured headers and fills next to white rows
  no longer leave grey bars over the text.
- Columns are also split where their values line up (left-aligned text, right-aligned numbers), when a grid line
  is missing (a coloured column next to a white one) or text cut off by the spreadsheet touches the next column.
- Merged header cells and titles above the grid keep their text in one cell (the first column, like
  spreadsheets) instead of being cut where a grid line would continue; lines are erased only where drawn.
- Filter buttons under or beside spreadsheet headers are no longer read as stray letters.
- A header below a title row is no longer read again as a number.

## [0.5.0] - 2026-12-24

### Added
- The screenshot is shown next to the table (above it when it is wide); a header button hides it.
- Cells that are probably misread are shown in yellow: low OCR confidence, a value guessed by the numeric fixes, or a
  word that appears elsewhere in the table with accents (Tesseract is as sure of a letter that lost its accent as of
  any other, so its confidence alone misses those). On `tools/bench.py`, 64–86% of the marked cells are wrong.
- **Edit** menu (also on a cell's right-click menu): merge with the cell on the right, split at the cursor, insert or
  delete a cell shifting the row, delete a row or column, and **Undo**.
- `tablesnap.read_table()` returns the table and the confidence of every cell.

### Changed
- Faster: Tesseract stays loaded between readings instead of loading the language (~100 ms for Spanish + English) once
  or twice per table, and the app loads it while you select the area. The benchmark runs ~30% faster.
- Text is scaled to 30 px lines before OCR (was 26 px): on three random benchmark sets, 95.2% of cells read right
  instead of 94.7%.

## [0.4.0] - 2026-12-11

### Added
- Windows 10/11 support (experimental): `install.ps1` installs MSYS2 (with winget) and the packages TableSnap needs,
  the app and Start menu entries (optional keyboard shortcut); `uninstall.ps1`. Captures use the Windows snipping overlay.
- **Check for updates…** in the new ☰ menu, and `tablesnap --check-update` / `--update`. Nothing happens without asking:
  the app checks only when you click, installs only after you press Update (the download is verified with its
  SHA-256), and asks before restarting.
- Releases include a `.zip` (for Windows) and `SHA256SUMS`.
- Windows icon (`.ico`).

### Changed
- The installers only install the dependencies that are missing; on Linux, when there is no terminal (update from
  the app), the password is asked with the desktop's dialog.

### Fixed
- The `tablesnap` command could run the code of the current folder instead of the installed copy.

## [0.3.0] - 2026-12-10

Much better recognition of characters and numbers, especially in spreadsheet-style tables.
On a benchmark of 60 unseen synthetic tables, correct cells went from 75.0% to 94.4% and numbers from 89.7% to 96.0%;
on real Excel and Hue screenshots, from 63.9% to 99.6% of cells (with the Spanish language pack).

### Added
- Spanish OCR: the installer adds `tesseract-langpack-spa`, and Spanish + English is the default when installed
  (accents and ñ are read correctly).
- Numbers in numeric columns that look wrong are read again with digits only.
- Lost decimal points and thousands separators are restored from the column's format (78.4 read as 784).
- `tools/bench.py`: accuracy benchmark with synthetic and real screenshots.

### Fixed
- Coloured header rows (white on green, black on orange, two-tone gradients), striped rows and dark mode:
  every pixel is now compared with its own local background instead of one global light/dark decision.
- Tables with only an outer border were read as a single column.
- A header row merged with the first row when the line between them was faint.
- Stray characters (`7`, `|`, `—`, `¡`, `'`, ...) left by cell borders and spreadsheet filter buttons.
- Text upscaling now adapts to the text size (better on HiDPI screenshots).

## [0.2.0] - 2026-12-10

### Added
- App logo and icons (Linux icon theme sizes and macOS `.icns`).
- macOS support (experimental): `./install.sh` installs the dependencies with Homebrew and creates
  `~/Applications/TableSnap.app`. Captures use the macOS `screencapture` tool and the table is copied as tab-separated text.
- `tablesnap --version` and an About dialog.
- GitHub Actions: tests on Linux and macOS for every push, and a GitHub Release for every `v*` tag.
- End-to-end OCR test.

### Changed
- `install.sh` and `uninstall.sh` detect the system (Linux or macOS).

## [0.1.0] - 2026-12-09

### Added
- First release: screenshot a table on Linux (GNOME) and copy it as rows and columns (HTML + TSV).
- Per-user installer with `dnf` dependency check, menu entries and optional GNOME shortcut; uninstaller.

[0.6.0]: https://github.com/Mmario935/tablesnap/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/Mmario935/tablesnap/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/Mmario935/tablesnap/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/Mmario935/tablesnap/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Mmario935/tablesnap/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Mmario935/tablesnap/releases/tag/v0.1.0
