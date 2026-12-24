"""tablesnap: screenshot a table, get it back as rows and columns."""
from PIL import Image

from .ocr import CellReader, ocr_words
from .table import build_table_conf, to_html, to_tsv

__version__ = '0.5.0'


def read_table(img: Image.Image, lang=None):
    """Read the table in `img`: (rows of strings, OCR confidence 0-100 of every cell)."""
    if lang is None:
        from .ocr import default_language
        lang = default_language()
    words, grid = ocr_words(img, lang=lang)
    with CellReader(grid['prepared'], grid['scale'], lang) as reread:
        return build_table_conf(words, grid, reread=reread)


def image_to_table(img: Image.Image, lang=None):
    """Read the table in `img` as rows of strings."""
    return read_table(img, lang)[0]


__all__ = ['image_to_table', 'read_table', 'to_tsv', 'to_html']
