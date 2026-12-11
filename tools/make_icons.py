"""Build every app icon from data/icons/tablesnap.png (transparent master).

    python3 tools/make_icons.py

Writes data/icons/hicolor/<size>/apps/io.github.tablesnap.png (Linux), data/icons/tablesnap.icns (macOS) and
data/icons/tablesnap.ico (Windows).
"""
import pathlib

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
ICONS = ROOT / 'data' / 'icons'
APP_ID = 'io.github.tablesnap'
SIZES = (16, 24, 32, 48, 64, 128, 256, 512)


def main():
    master = Image.open(ICONS / 'tablesnap.png').convert('RGBA')
    for s in SIZES:
        out = ICONS / 'hicolor' / f'{s}x{s}' / 'apps' / f'{APP_ID}.png'
        out.parent.mkdir(parents=True, exist_ok=True)
        master.resize((s, s), Image.LANCZOS).save(out, optimize=True)
    big = master.resize((1024, 1024), Image.LANCZOS)
    big.save(ICONS / 'tablesnap.icns', sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512),
                                                (1024, 1024)])
    master.resize((256, 256), Image.LANCZOS).save(ICONS / 'tablesnap.ico', sizes=[(16, 16), (24, 24), (32, 32), (48, 48),
                                                                                    (64, 64), (128, 128), (256, 256)])
    print('icons written to', ICONS)


if __name__ == '__main__':
    main()
