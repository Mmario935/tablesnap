# Changelog

All notable changes to TableSnap are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/).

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

[0.2.0]: https://github.com/Mmario935/tablesnap/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Mmario935/tablesnap/releases/tag/v0.1.0
