import unittest

from tablesnap.ocr import Word
from tablesnap.table import build_table, fix_numeric_columns, to_html, to_tsv


def w(left, top, text, width=None, height=10, conf=95):
    return Word(left, top, width or 7 * len(text), height, conf, text)


class BuildTableTest(unittest.TestCase):
    def test_columns_from_gaps(self):
        words = [w(0, 0, 'Name'), w(100, 0, 'Qty'),
                 w(0, 20, 'Apple'), w(100, 20, '3'),
                 w(0, 40, 'Pear'), w(100, 40, '12')]
        self.assertEqual(build_table(words), [['Name', 'Qty'], ['Apple', '3'], ['Pear', '12']])

    def test_multiword_cell_stays_together(self):
        words = [w(0, 0, 'Full'), w(32, 0, 'name'), w(150, 0, 'Age'),
                 w(0, 20, 'Ana'), w(25, 20, 'Diaz'), w(150, 20, '30')]
        self.assertEqual(build_table(words), [['Full name', 'Age'], ['Ana Diaz', '30']])

    def test_empty(self):
        self.assertEqual(build_table([]), [])


class NumericFixTest(unittest.TestCase):
    def test_letters_in_numeric_column(self):
        table = [['a', '10'], ['b', '2O'], ['c', '7'], ['d', '15']]
        self.assertEqual([r[1] for r in fix_numeric_columns(table)], ['10', '20', '7', '15'])

    def test_lost_decimal_point(self):
        table = [['x'], ['17.5'], ['9.5'], ['784'], ['12.0'], ['44.1%'], ['441%']]
        self.assertEqual([r[0] for r in fix_numeric_columns(table)], ['x', '17.5', '9.5', '78.4', '12.0', '44.1%', '44.1%'])

    def test_lost_thousands_separator(self):
        table = [['1.234.567'], ['8250291'], ['12.345'], ['7.000.001']]
        self.assertEqual(fix_numeric_columns(table)[1][0], '8.250.291')

    def test_integers_untouched(self):
        table = [['10'], ['12'], ['1.5'], ['784'], ['2.5']]
        self.assertEqual(fix_numeric_columns([r[:] for r in table]), table)

    def test_text_column_untouched(self):
        table = [['Oslo'], ['Lima'], ['Bern']]
        self.assertEqual(fix_numeric_columns([r[:] for r in table]), table)


class ExportTest(unittest.TestCase):
    def test_tsv(self):
        self.assertEqual(to_tsv([['a', 'b\tc'], ['1', '2']]), 'a\tb c\n1\t2')

    def test_html_escapes(self):
        self.assertIn('<td>&lt;x&gt;</td>', to_html([['<x>']]))


if __name__ == '__main__':
    unittest.main()
