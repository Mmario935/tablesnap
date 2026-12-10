"""tablesnap: screenshot a table, get it back as rows and columns."""
from PIL import Image

from .ocr import ocr_words
from .table import build_table, to_html, to_tsv

__version__ = '0.2.0'


def image_to_table(img: Image.Image, lang='eng'):
    words, grid = ocr_words(img, lang=lang)
    return build_table(words, grid)


__all__ = ['image_to_table', 'to_tsv', 'to_html']
