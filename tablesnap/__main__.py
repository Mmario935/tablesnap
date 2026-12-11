import argparse
import sys

from . import __version__


def main():
    p = argparse.ArgumentParser(prog='tablesnap',
                                description='Screenshot a table and copy it as rows and columns.')
    p.add_argument('--file', help='read this image instead of taking a screenshot')
    p.add_argument('--print', action='store_true', help='only print the table (TSV) to the terminal, no window')
    p.add_argument('--lang', default=None, help='OCR languages, e.g. eng or spa+eng (default: spa+eng when installed)')
    p.add_argument('--clipboard', '--last', dest='clipboard', action='store_true',
                   help='read the last screenshot (a recent screenshot file, or the image in the clipboard)')
    p.add_argument('--version', action='version', version=f'%(prog)s {__version__}')
    p.add_argument('--keep-screenshot', action='store_true', help='do not delete the temporary screenshot')
    p.add_argument('--check-update', action='store_true', help='check GitHub for a newer version (changes nothing)')
    p.add_argument('--update', action='store_true', help='check for a newer version and install it after asking')
    a = p.parse_args()
    if a.check_update or a.update:
        from .updates import cli
        return cli(update=a.update)
    if a.lang is None:
        from .ocr import default_language
        a.lang = default_language()

    if a.print:
        if not a.file:
            p.error('--print needs --file')
        from PIL import Image
        from . import image_to_table, to_tsv
        print(to_tsv(image_to_table(Image.open(a.file), lang=a.lang)))
        return 0

    from .app import TableSnap
    return TableSnap(image=a.file, lang=a.lang, keep_screenshot=a.keep_screenshot, clipboard=a.clipboard).run([sys.argv[0]])


if __name__ == '__main__':
    sys.exit(main())
