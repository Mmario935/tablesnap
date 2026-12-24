"""Table edits for the editor window: rows and columns, cells shifted, merged or split.

Every function takes the table (rows of strings) and the confidence of every cell (same shape) and returns new
ones; the inputs are not changed. Rows may have different lengths: `rectangular` evens them out for display.
"""

REVIEWED = 101.0    # confidence of a cell the user typed or that an edit created empty (above any OCR value)


def _copy(table, conf):
    return [list(r) for r in table], [list(r) for r in conf]


def rectangular(table, conf):
    """Pad short rows with empty cells and drop columns that are empty at the right end of every row."""
    table, conf = _copy(table, conf)
    ncol = max((len(r) for r in table), default=0)
    while ncol and all(len(r) < ncol or not r[ncol - 1] for r in table):
        ncol -= 1
    for r, k in zip(table, conf):
        del r[ncol:], k[ncol:]
        r.extend([''] * (ncol - len(r)))
        k.extend([REVIEWED] * (ncol - len(k)))
    return table, conf


def delete_row(table, conf, i):
    table, conf = _copy(table, conf)
    del table[i], conf[i]
    return table, conf


def delete_column(table, conf, j):
    table, conf = _copy(table, conf)
    for r, k in zip(table, conf):
        del r[j:j + 1], k[j:j + 1]
    return table, conf


def insert_cell(table, conf, i, j):
    """Insert an empty cell at (i, j): the rest of the row moves one column to the right."""
    table, conf = _copy(table, conf)
    table[i].insert(j, '')
    conf[i].insert(j, REVIEWED)
    return table, conf


def delete_cell(table, conf, i, j):
    """Delete the cell at (i, j): the rest of the row moves one column to the left."""
    table, conf = _copy(table, conf)
    del table[i][j:j + 1], conf[i][j:j + 1]
    return table, conf


def merge_right(table, conf, i, j):
    """Join the cell at (i, j) with the one on its right; the rest of the row moves left. None if there is none."""
    if j + 1 >= len(table[i]):
        return None
    table, conf = _copy(table, conf)
    left, right = table[i][j], table[i].pop(j + 1)
    table[i][j] = f'{left} {right}'.strip()
    conf[i][j] = min(conf[i][j], conf[i].pop(j + 1))
    return table, conf


def split_cell(table, conf, i, j, at=None):
    """Split the cell at (i, j) at character `at` (default: its last space); the second part goes into a new cell
    on the right and the rest of the row moves right. None if there is nothing to split."""
    text = table[i][j]
    if at is None or not 0 < at < len(text):
        at = text.rstrip().rfind(' ')
    first, second = text[:at].rstrip(), text[at:].strip()
    if at <= 0 or not first or not second:
        return None
    table, conf = _copy(table, conf)
    table[i][j:j + 1] = [first, second]
    conf[i][j:j + 1] = [conf[i][j]] * 2
    return table, conf
