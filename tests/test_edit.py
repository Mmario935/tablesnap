import unittest

from tablesnap import edit

T = [['a', 'b', 'c'], ['1', '2', '3']]
K = [[90, 80, 70], [60, 50, 40]]


class EditTest(unittest.TestCase):
    def test_inputs_are_not_changed(self):
        t, k = [r[:] for r in T], [r[:] for r in K]
        for f in (lambda: edit.delete_row(t, k, 0), lambda: edit.delete_column(t, k, 1),
                  lambda: edit.insert_cell(t, k, 0, 0), lambda: edit.delete_cell(t, k, 0, 0),
                  lambda: edit.merge_right(t, k, 0, 0), lambda: edit.split_cell(t, k, 0, 0)):
            f()
        self.assertEqual((t, k), (T, K))

    def test_delete_row_and_column(self):
        self.assertEqual(edit.delete_row(T, K, 0), ([['1', '2', '3']], [[60, 50, 40]]))
        self.assertEqual(edit.delete_column(T, K, 1), ([['a', 'c'], ['1', '3']], [[90, 70], [60, 40]]))

    def test_shift_cells(self):
        self.assertEqual(edit.insert_cell(T, K, 1, 0)[0], [['a', 'b', 'c'], ['', '1', '2', '3']])
        self.assertEqual(edit.delete_cell(T, K, 1, 0), ([['a', 'b', 'c'], ['2', '3']], [[90, 80, 70], [50, 40]]))

    def test_merge_right(self):
        self.assertEqual(edit.merge_right(T, K, 0, 1), ([['a', 'b c'], ['1', '2', '3']], [[90, 70], [60, 50, 40]]))
        self.assertIsNone(edit.merge_right(T, K, 0, 2))

    def test_split_cell(self):
        t = [['Puerto Montt 6.802.807', 'x']]
        k = [[55, 90]]
        self.assertEqual(edit.split_cell(t, k, 0, 0), ([['Puerto Montt', '6.802.807', 'x']], [[55, 55, 90]]))
        self.assertEqual(edit.split_cell(t, k, 0, 0, at=6)[0], [['Puerto', 'Montt 6.802.807', 'x']])
        self.assertEqual(edit.split_cell(t, k, 0, 0, at=0)[0], [['Puerto Montt', '6.802.807', 'x']])  # at an edge: last space
        self.assertIsNone(edit.split_cell([['word']], [[90]], 0, 0))

    def test_rectangular(self):
        t, k = edit.rectangular([['a', 'b', ''], ['c']], [[1, 2, 3], [4]])
        self.assertEqual((t, k), ([['a', 'b'], ['c', '']], [[1, 2], [4, edit.REVIEWED]]))
        self.assertEqual(edit.rectangular([], []), ([], []))


if __name__ == '__main__':
    unittest.main()
