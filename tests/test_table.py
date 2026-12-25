import unittest

from tablesnap.ocr import Word
from tablesnap.table import (FIXED_CONF, LIKELY, MAYBE, build_table, build_table_conf, doubt_levels, doubtful_cells,
                             fix_numeric_columns, to_html, to_tsv)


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


class ConfidenceTest(unittest.TestCase):
    def test_cell_confidence_is_its_least_sure_word(self):
        words = [w(0, 0, 'Name'), w(100, 0, 'Qty'),
                 w(0, 20, 'Ana', conf=91), w(25, 20, 'Diaz', conf=62), w(100, 20, '3', conf=88)]
        table, conf = build_table_conf(words)
        self.assertEqual(table, [['Name', 'Qty'], ['Ana Diaz', '3']])
        self.assertEqual(conf, [[95, 95], [62, 88]])

    def test_value_changed_by_numeric_fixes_is_doubtful(self):
        words = [w(0, 0, 'Qty')] + [w(0, 20 * i, v) for i, v in enumerate(['10', '2O', '7', '15'], 1)]
        table, conf = build_table_conf(words)
        self.assertEqual([r[0] for r in table], ['Qty', '10', '20', '7', '15'])
        self.assertEqual(conf[2][0], FIXED_CONF)
        self.assertEqual(conf[1][0], 95)

    def test_second_reading_sets_the_confidence(self):
        words = [w(0, 0, 'Qty')] + [w(0, 20 * i, v, conf=c) for i, (v, c) in
                                    enumerate([('10', 95), ('12', 95), ('7', 40), ('15', 95)], 1)]
        table, conf = build_table_conf(words, reread=lambda box, numeric=True: ('71', 93.0))
        self.assertEqual((table[3][0], conf[3][0]), ('71', 93.0))

    def test_doubtful_cells(self):
        table = [['Nombre', 'Ciudad'], ['Lucía', 'Lima'], ['Lucia Pérez', 'Lima'], ['', 'Perez']]
        conf = [[95, 95], [95, 40], [95, 95], [100, 95]]
        self.assertEqual(doubtful_cells(table, conf), [[False, False], [False, True], [True, False], [False, True]])
        conf[2][0] = 101                                   # checked by the user: no longer marked
        self.assertFalse(doubtful_cells(table, conf)[2][0])


class DoubtSignalsTest(unittest.TestCase):
    """The rest of the table shows mistakes that OCR confidence misses."""
    def levels(self, table, conf=None):
        conf = conf or [[95] * len(r) for r in table]
        return [[lv for lv, _ in r] for r in doubt_levels(table, conf)]

    SALES = [['Fecha', 'Folio', 'Precio', 'RFC'],
             ['02/08/2023', 'N-7687', '$68', '81274983'],
             ['02/08/2023', 'N-7688', '$68', '74893744'],
             ['03/08/2023', 'N-7689', '$68', '97453725'],
             ['03/08/2023', 'N-7690', '$68', '82346933'],
             ['03/08/2023', 'N-7691', '$68', '67342425'],
             ['03/08/2023', 'N-7692', '$68', '89735432'],
             ['04/08/2023', 'N-7693', '$68', '32524554'],
             ['04/08/2023', 'N-7694', '$68', '24856222']]

    def test_clean_table_has_no_marks(self):
        self.assertEqual(self.levels(self.SALES), [[0] * 4] * 9)

    def test_each_signal(self):
        t = [list(r) for r in self.SALES]
        t[1][0] = ''              # lost value in a full column
        t[2][1] = 'N 7688'        # format differs from the column
        t[3][2] = '$62'           # one character away from the value the column repeats
        t[4][3] = '823469330'     # one digit too many for the column's codes
        t[5][1] = '|'             # a border mark
        got = self.levels(t)
        for i, j in ((1, 0), (2, 1), (3, 2), (4, 3), (5, 1)):
            self.assertEqual(got[i][j], LIKELY, (i, j, t[i][j]))
        self.assertEqual(sum(map(sum, got)), 5 * LIKELY)

    def test_middling_confidence_is_worth_a_look(self):
        conf = [[95] * 4 for _ in self.SALES]
        conf[2][3], conf[3][3] = 80, 60
        got = self.levels(self.SALES, conf)
        self.assertEqual((got[2][3], got[3][3]), (MAYBE, LIKELY))

    def test_titles_headers_and_optional_columns_are_not_compared(self):
        t = [['NOTAS', '', '', ''], ['Nombre', 'Nota 1', 'Nota 2', 'Obs.']] + \
            [[n, a, b, ''] for n, a, b in (('Luis', '10', '12'), ('Ana', '11', '15'), ('Juan', '8', '20'), ('Eva', '9', '17.5'))]
        self.assertEqual(self.levels(t), [[0] * 4] * 6)

    def test_checked_cells_are_never_marked(self):
        t = [list(r) for r in self.SALES]
        t[3][2] = '$62'
        conf = [[95] * 4 for _ in t]
        conf[3][2] = 101
        self.assertEqual(self.levels(t, conf)[3][2], 0)


class ExportTest(unittest.TestCase):
    def test_tsv(self):
        self.assertEqual(to_tsv([['a', 'b\tc'], ['1', '2']]), 'a\tb c\n1\t2')

    def test_html_escapes(self):
        self.assertIn('<td>&lt;x&gt;</td>', to_html([['<x>']]))


if __name__ == '__main__':
    unittest.main()
