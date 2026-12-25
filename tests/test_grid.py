"""Grid line detection and column splitting on drawn images and word boxes (no OCR needed)."""
import unittest

import numpy as np

from tablesnap.ocr import Word, find_grid, ridges
from tablesnap.table import alignment_cuts, build_table


def blank(w=200, h=120, colour=(255, 255, 255)):
    return np.full((h, w, 3), colour, np.uint8)


class GridLinesTest(unittest.TestCase):
    def test_dotted_lines_are_found(self):
        img = blank()
        img[::2, 100] = 120                 # a dotted vertical line (1 px on, 1 px off)
        img[60, ::2] = 120                  # a dotted horizontal line
        grid = find_grid(*ridges(img))
        self.assertEqual([int(a) for a, _ in grid['v']], [100])
        self.assertEqual([int(a) for a, _ in grid['h']], [60])

    def test_border_at_the_edge_of_the_image(self):
        img = blank()
        img[:, 0] = 0
        img[:, -1] = 0
        grid = find_grid(*ridges(img))
        self.assertEqual([int(a) for a, _ in grid['v']], [0, 199])

    def test_coloured_fill_is_not_a_line(self):
        img = blank()
        img[:30] = (255, 192, 0)            # an orange header row: an edge, not a line
        grid = find_grid(*ridges(img))
        self.assertEqual(grid['h'], [])


def w(left, top, text, width=None, height=10, conf=95):
    return Word(left, top, width or 7 * len(text), height, conf, text)


class AlignmentTest(unittest.TestCase):
    def test_columns_that_touch_are_split_where_values_line_up(self):
        # the second column's text is cut off by the spreadsheet and touches the third column
        rows = [('REPUESTOS', '11233685'), ('ADMINISTRACI', '12768399'), ('ALMACEN', '8905722'),
                ('MERCADEO', '4078298'), ('ADMINISTRACI', '17028553')]
        words = []
        for i, (dep, ced) in enumerate(rows):
            words += [w(0, 20 * i, dep, width=min(7 * len(dep), 86)), w(88, 20 * i, ced)]
        self.assertEqual(build_table(words), [list(r) for r in rows])

    def test_words_of_names_are_not_split(self):
        names = ['Martín Ramón', 'Martín Luis', 'Tomás Pérez', 'Núñez Luis', 'Gómez Ana']
        words = []
        for i, name in enumerate(names):
            first, last = name.split()
            words += [w(0, 20 * i, first, width=42), w(45, 20 * i, last)]
        self.assertEqual(alignment_cuts(words, 10), [])
        self.assertEqual(build_table(words), [[n] for n in names])


if __name__ == '__main__':
    unittest.main()
