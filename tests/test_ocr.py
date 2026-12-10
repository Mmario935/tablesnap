"""End-to-end: render a table image, read it with the system libtesseract, rebuild the table."""
import unittest

from PIL import Image, ImageDraw, ImageFont

ROWS = [('Product', 'Units', 'Price'), ('Apples', '120', '3.50'), ('Bananas', '45', '1.25'), ('Cherries', '8', '12.00')]

try:
    from tablesnap.ocr import _api, _tessdata
    _api(), _tessdata()
    OCR = True
except Exception:  # no libtesseract / language data on this machine
    OCR = False


def render():
    font = ImageFont.load_default(size=20)
    img = Image.new('RGB', (460, 150), 'white')
    d = ImageDraw.Draw(img)
    for i, row in enumerate(ROWS):
        for j, cell in enumerate(row):
            d.text((15 + 150 * j, 12 + 32 * i), cell, fill='black', font=font)
    return img


@unittest.skipUnless(OCR, 'libtesseract with English data is not installed')
class OcrTest(unittest.TestCase):
    def test_light_table(self):
        from tablesnap import image_to_table
        self.assertEqual(image_to_table(render()), [list(r) for r in ROWS])

    def test_dark_mode_table(self):
        from PIL import ImageOps
        from tablesnap import image_to_table
        self.assertEqual(image_to_table(ImageOps.invert(render())), [list(r) for r in ROWS])


if __name__ == '__main__':
    unittest.main()
