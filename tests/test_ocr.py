"""End-to-end: read a table image with the system libtesseract and rebuild the table."""
import pathlib
import unittest

from PIL import Image, ImageOps

FIXTURES = pathlib.Path(__file__).parent / 'fixtures'
ROWS = [['Product', 'Units', 'Price'], ['Apples', '120', '3.50'], ['Bananas', '45', '1.25'], ['Cherries', '8', '12.00']]

try:
    from tablesnap.ocr import _api, _tessdata
    _api(), _tessdata()
    OCR = True
except Exception:  # no libtesseract / language data on this machine
    OCR = False


@unittest.skipUnless(OCR, 'libtesseract with English data is not installed')
class OcrTest(unittest.TestCase):
    # a stored image, so every platform reads the same pixels (font rendering differs between systems)
    def load(self):
        return Image.open(FIXTURES / 'prices.png').convert('RGB')

    def test_light_table(self):
        from tablesnap import image_to_table
        self.assertEqual(image_to_table(self.load()), ROWS)

    def test_dark_mode_table(self):
        from tablesnap import image_to_table
        self.assertEqual(image_to_table(ImageOps.invert(self.load())), ROWS)

    def test_simple_fixture(self):
        from tablesnap import image_to_table
        self.assertEqual(image_to_table(Image.open(FIXTURES / 'simple.png')), [['Name', 'Qty'], ['Apple', '3']])


if __name__ == '__main__':
    unittest.main()
