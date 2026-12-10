"""tablesnap: screenshot a table, get it back as rows and columns."""
from PIL import Image

from .ocr import CellReader, ocr_words
from .table import build_table, to_html, to_tsv

__version__ = '0.3.0'


def image_to_table(img: Image.Image, lang=None):
    if lang is None:
        from .ocr import default_language
        lang = default_language()
    words, grid = ocr_words(img, lang=lang)
    with CellReader(grid['prepared'], grid['scale'], lang) as reread:
        return build_table(words, grid, reread=reread)


__all__ = ['image_to_table', 'to_tsv', 'to_html']
