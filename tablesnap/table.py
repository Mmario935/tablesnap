"""Rebuild a table (rows x columns) from OCR word boxes, using the page geometry.

Rows: words grouped by vertical position. Columns: vertical "channels" of empty space shared by the rows.
Works for tables with or without grid lines (e.g. query result grids, dashboards, PDFs).
"""
import html
import re
import unicodedata
from statistics import median

from .ocr import Word

GRID_JUNK = re.compile(r'^[|_\-=~.,:;\'"`]+$')
NUMERIC = re.compile(r'^[-+(]?[$%]?\d[\d,.\s]*%?\)?$')
PLACEHOLDERS = {'-', '\u2013', '\u2014'}              # an empty value shown as a dash is real content
EDGE_JUNK_START = '|\u00a1!\u2018\u2019\'`_\u2014~='   # left behind by cell borders: | ¡ ! ‘ ’ ' ` _ — ~ =
EDGE_JUNK_END = '|\u2018\u2019\'`_\u2014~='


def _clean_words(words):
    if not words:
        return []
    h = median(w.height for w in words if w.text.strip()) if any(w.text.strip() for w in words) else 0
    out = []
    for w in words:
        t = w.text.strip()
        if not t or w.conf < 0:
            continue
        if GRID_JUNK.match(t) and t not in PLACEHOLDERS and w.conf < 80:
            continue          # grid lines / separators read as | or _
        if w.height < 0.65 * h and w.conf < 80 and t not in PLACEHOLDERS:
            continue          # icons (e.g. spreadsheet filter buttons) read as tiny letters
        if w.conf < 30 and not NUMERIC.match(t):
            continue          # noise
        cleaned = t.lstrip(EDGE_JUNK_START).rstrip(EDGE_JUNK_END) if not NUMERIC.match(t) else t
        w.text = cleaned or t
        if not cleaned and w.conf < 80 and t not in PLACEHOLDERS:
            continue
        out.append(w)
    return out


def group_rows(words):
    """Cluster words into text rows by vertical overlap."""
    if not words:
        return []
    h = median(w.height for w in words)
    rows = []
    for w in sorted(words, key=lambda w: w.cy):
        if rows and abs(w.cy - rows[-1]['cy']) <= 0.55 * h:
            r = rows[-1]
            r['words'].append(w)
            r['cy'] = sum(x.cy for x in r['words']) / len(r['words'])
        else:
            rows.append({'cy': w.cy, 'words': [w]})
    return [sorted(r['words'], key=lambda w: w.left) for r in rows]


def _segments(row, gap):
    """Merge words of one row into phrases when they are closer than `gap`."""
    segs = []
    for w in row:
        if segs and w.left - segs[-1]['right'] <= gap:
            s = segs[-1]
            s['words'].append(w)
            s['right'] = max(s['right'], w.right)
        else:
            segs.append({'left': w.left, 'right': w.right, 'words': [w]})
    for s in segs:
        s['text'] = ' '.join(w.text for w in s['words'])
    return segs


def _column_bounds(rows_segs, min_gap, tolerance):
    """Find columns as x-ranges separated by empty vertical channels (crossed by at most `tolerance` rows)."""
    if not rows_segs:
        return []
    x0 = int(min(s['left'] for r in rows_segs for s in r))
    x1 = int(max(s['right'] for r in rows_segs for s in r)) + 1
    cover = [0] * (x1 - x0 + 1)
    for r in rows_segs:
        mark = [False] * len(cover)
        for s in r:
            for x in range(int(s['left']) - x0, int(s['right']) - x0 + 1):
                mark[x] = True
        for i, m in enumerate(mark):
            if m:
                cover[i] += 1
    cols, start, gap_run = [], None, 0
    for i, c in enumerate(cover + [0] * (int(min_gap) + 2)):
        if c > tolerance:
            if start is None:
                start = i
            gap_run = 0
        elif start is not None:
            gap_run += 1
            if gap_run >= min_gap:
                cols.append((start + x0, i - gap_run + x0))
                start, gap_run = None, 0
    return cols


def _bands(lines, size, min_width):
    """Grid lines -> cell bands (start, end) between consecutive lines, plus the margins."""
    edges = [0] + [p for l in lines for p in l] + [size]
    bands = []
    cuts = [0] + [(a + b) / 2 for a, b in lines] + [size]
    for a, b in zip(cuts, cuts[1:]):
        if b - a >= min_width:
            bands.append((a, b))
    return bands


def _assign(value, bands):
    for i, (a, b) in enumerate(bands):
        if a <= value < b:
            return i
    return min(range(len(bands)), key=lambda i: abs(value - (bands[i][0] + bands[i][1]) / 2))


def _grid_cells(words, grid, h):
    """Cells (lists of words) from the grid lines; rows and columns that are empty everywhere are dropped."""
    W, H = grid['size']
    cols = _bands(grid['v'], W, min_width=0.8 * h)
    hlines = grid.get('h_sep') or grid['h']
    if len(hlines) >= 2:
        rows_b = _bands(hlines, H, min_width=0.6 * h)
        row_of = lambda w: _assign(w.cy, rows_b)
        nrows = len(rows_b)
    else:
        text_rows = group_rows(words)
        idx = {id(w): i for i, r in enumerate(text_rows) for w in r}
        row_of = lambda w: idx[id(w)]
        nrows = len(text_rows)
    cells = [[[] for _ in cols] for _ in range(nrows)]
    for w in words:
        cells[row_of(w)][_assign(w.left + w.width / 2, cols)].append(w)
    cells = [r for r in cells if any(r)]
    keep = [j for j in range(len(cols)) if any(r[j] for r in cells)]
    return [[r[j] for j in keep] for r in cells]


def _gap_cells(words, h):
    """Cells (lists of words) from the empty vertical gaps shared by the rows."""
    rows = group_rows(words)
    rows_segs = [_segments(r, gap=0.9 * h) for r in rows]
    n = len(rows_segs)
    tolerance = int(0.12 * n) if n >= 8 else 0      # allow a header cell to cross a column gap
    cols = _column_bounds(rows_segs, min_gap=max(2, 0.6 * h), tolerance=tolerance)
    if not cols:
        return [[[w for s in r for w in s['words']]] for r in rows_segs]
    out = []
    for r in rows_segs:
        cells = [[] for _ in cols]
        for s in r:
            overlaps = [min(s['right'], b) - max(s['left'], a) for a, b in cols]
            best = max(range(len(cols)), key=lambda i: overlaps[i])
            if overlaps[best] <= 0:   # outside every column: nearest one
                cx = (s['left'] + s['right']) / 2
                best = min(range(len(cols)), key=lambda i: abs(cx - (cols[i][0] + cols[i][1]) / 2))
            cells[best].extend(s['words'])
        out.append(cells)
    return out


def build_cells(words, grid=None):
    """Rows of cells, each cell the list of its words."""
    words = _clean_words(words)
    if not words:
        return []
    h = median(w.height for w in words)
    if grid and len(grid['v']) >= 2:
        cells = _grid_cells(words, grid, h)
        if cells and max(len(r) for r in cells) >= 2:   # only the outer border: find columns by the gaps instead
            return cells
    return _gap_cells(words, h)


def cell_text(cell):
    return ' '.join(w.text for line in group_rows(cell) for w in line) if cell else ''


LONE_SYMBOL = re.compile(r'^[|\u00a1!\'\u2018\u2019`_~=\u2013\u2014\u2022\u00b7]\s+(?=[^\d\s])|(?<=\w)\s+[|\'\u2018\u2019`_~=\u2013\u2014\u2022\u00b7]$')


def _clean_cell(text):
    """Drop a lone symbol at the start or end of a cell with real content ('\u2014 P\u00e9rez', 'Texto |')."""
    return LONE_SYMBOL.sub('', text).strip() if len(text) > 2 else text


def build_table(words, grid=None, reread=None):
    """Rebuild the table as rows of strings.

    `reread(box, numeric=True) -> (text, conf)` (optional) reads a cell again restricted to number characters;
    it is used for doubtful cells of numeric columns.
    """
    return build_table_conf(words, grid, reread)[0]


FIXED_CONF = 50.0     # confidence given to a value changed by the numeric fixes (shown as doubtful)


def build_table_conf(words, grid=None, reread=None):
    """Like build_table, plus the OCR confidence (0-100) of every cell: (table, conf).

    A cell's confidence is that of its least sure word, or of its second reading. A value changed afterwards
    by the numeric fixes gets FIXED_CONF, since it was guessed from the rest of the column. Empty cells: 100.
    """
    cells = build_cells(words, grid)
    # a first or last row made only of dashes or bars is a stray mark at the edge of the screenshot
    dashy = lambda row: all(not c or all(w.text in PLACEHOLDERS or GRID_JUNK.match(w.text) for w in c) for c in row)
    while cells and dashy(cells[0]):
        cells = cells[1:]
    while cells and dashy(cells[-1]):
        cells = cells[:-1]
    table = [[_clean_cell(cell_text(c)) for c in row] for row in cells]
    conf = [[min(w.conf for w in c) if c else 100.0 for c in row] for row in cells]
    if reread:
        _reread_numbers(table, cells, reread, conf)
    before = [list(r) for r in table]
    table = fix_numeric_columns(table)
    for i, row in enumerate(table):
        for j, v in enumerate(row):
            if v != before[i][j]:
                conf[i][j] = min(conf[i][j], FIXED_CONF)
    return table, conf


def _numeric_columns(table):
    ncol = max((len(r) for r in table), default=0)
    for j in range(ncol):
        vals = [r[j] for r in table[1:] if j < len(r) and r[j]]
        if len(vals) >= 3 and sum(bool(NUMERIC.match(v)) for v in vals) >= 0.6 * len(vals):
            yield j


def _reread_numbers(table, cells, reread, confs=None):
    """Read again, with digits only, the cells of numeric columns that do not look like a number or are unsure."""
    for j in _numeric_columns(table):
        for i in range(1, len(table)):      # row 0 is usually the header
            if j >= len(table[i]) or not table[i][j] or j >= len(cells[i]) or not cells[i][j]:
                continue
            text, ws = table[i][j], cells[i][j]
            conf = min(w.conf for w in ws)
            looks_number = bool(NUMERIC.match(text)) and ' ' not in text   # "67 005 0" is a broken number
            if looks_number and conf >= 60:
                continue
            box = (min(w.left for w in ws), min(w.top for w in ws), max(w.right for w in ws), max(w.bottom for w in ws))
            new, new_conf = reread(box)
            new = new.replace(' ', '')
            if not NUMERIC.match(new):
                continue
            if looks_number and new_conf <= conf:
                continue
            if not re.search(r'\d', text) and new_conf < 70:
                continue          # a real word in a numeric column ("Total", "N/A") stays unless clearly a number
            table[i][j] = new
            if confs is not None:
                confs[i][j] = new_conf


_DIGIT_FIX = str.maketrans({'O': '0', 'o': '0', 'D': '0', 'l': '1', 'I': '1', '|': '1', 'S': '5', 'B': '8'})


NUM_PARTS = re.compile(r'^([-+(]?[$]?)([\d.,]+)(%?\)?)$')


def _number_format(v):
    """('dec', sep, k) for 17.5 / 3,25; ('thou', sep) for 1.234.567 / 1,234; ('int',) for 42; None otherwise."""
    m = NUM_PARTS.match(v)
    if not m:
        return None
    body = m.group(2)
    if re.fullmatch(r'\d+', body):
        return ('int',)
    m2 = re.fullmatch(r'\d{1,3}(([.,])\d{3})+', body)
    if m2 and not re.fullmatch(r'\d+[.,]\d{3}', body):   # 1.234.567 (two groups) is surely thousands
        return ('thou', m2.group(2))
    m3 = re.fullmatch(r'\d+([.,])(\d+)', body)
    if m3:
        return ('dec', m3.group(1), len(m3.group(2)))
    m4 = re.fullmatch(r'\d{1,3}(?:([.,])\d{3})+([.,])(\d+)', body)     # 1,234.56
    if m4 and m4.group(1) != m4.group(2):
        return ('thou+dec', m4.group(1), m4.group(2), len(m4.group(3)))
    return None


def _apply_format(v, fmt):
    """Re-insert lost separators in `v` (digits only) following the column format, or None."""
    m = NUM_PARTS.match(v)
    if not m or not re.fullmatch(r'\d+', m.group(2)):
        return None
    pre, digits, post = m.groups()
    if fmt[0] == 'dec' and len(digits) > fmt[2]:
        return f'{pre}{digits[:-fmt[2]]}{fmt[1]}{digits[-fmt[2]:]}{post}'
    if fmt[0] == 'thou' and len(digits) > 3:
        groups = []
        while digits:
            groups.insert(0, digits[-3:])
            digits = digits[:-3]
        return pre + fmt[1].join(groups) + post
    return None


def fix_numeric_columns(table):
    """In columns that are mostly numbers, fix typical OCR letter/digit confusions and lost separators."""
    if not table:
        return table
    ncol = max(len(r) for r in table)
    for j in range(ncol):
        vals = [r[j] for r in table if j < len(r) and r[j]]
        if len(vals) < 3 or sum(bool(NUMERIC.match(v)) for v in vals) < 0.6 * len(vals):
            continue
        for r in table:
            if j < len(r) and r[j] and NUMERIC.match(r[j]) and r[j][-1] in ',.' and r[j].rstrip(',.'):
                r[j] = r[j].rstrip(',.')   # stray trailing separator (e.g. 1.25, -> 1.25)
            if j < len(r) and r[j] and not NUMERIC.match(r[j]):
                fixed = r[j].translate(_DIGIT_FIX).replace(' ', '')
                if NUMERIC.match(fixed):
                    r[j] = fixed
                    continue
                kept = re.sub(r'[^\d,.\-+%()$]', '', fixed)
                if kept and len(fixed) - len(kept) <= 1 and NUMERIC.match(kept):
                    r[j] = kept   # one stray character (e.g. 5s -> 5)
        # a dot or comma the OCR missed (78.4 -> 784): restore it when the rest of the column agrees on a format
        formats = [_number_format(r[j]) for r in table if j < len(r) and r[j]]
        known = [f for f in formats if f and f[0] != 'int']
        if len(known) < 3:
            continue
        ambiguous = lambda f: f[0] == 'dec' and f[2] == 3      # 1.234: a decimal or a thousand
        firm = [f for f in known if not ambiguous(f)]
        if not firm:
            continue
        best = max(set(firm), key=firm.count)
        agree = sum(f == best or (ambiguous(f) and best[0] == 'thou' and best[1] == f[1]) for f in known)
        if agree < 0.8 * len(known) or best[0] not in ('dec', 'thou'):
            continue
        for r in table:
            if j < len(r) and r[j] and _number_format(r[j]) == ('int',):
                fixed = _apply_format(r[j], best)
                if fixed:
                    r[j] = fixed
    return table


DOUBT_BELOW = 70     # cells read with less confidence are shown as doubtful (chosen with tools/bench.py)


def _strip_accents(word):
    return ''.join(ch for ch in unicodedata.normalize('NFD', word) if unicodedata.category(ch) != 'Mn')


def doubtful_cells(table, conf, below=DOUBT_BELOW):
    """Which cells are probably wrong: low OCR confidence, or a word that appears elsewhere in the table with
    accents ("Lucia" next to "Lucía"). Tesseract is just as sure of a letter whose accent it lost as of any
    other, so its confidence cannot catch those.

    On tools/bench.py about 3 of every 4 cells marked are wrong, but not every wrong cell is marked.
    A confidence above 100 means the user already checked the cell: it is never marked.
    """
    words = lambda cell: [w.strip('.,;:()') for w in cell.split()]
    accented = {_strip_accents(w).lower() for r in table for c in r for w in words(c) if _strip_accents(w) != w}
    lost_accent = lambda cell: any(w and _strip_accents(w) == w and w.lower() in accented for w in words(cell))
    return [[bool(v) and k <= 100 and (k < below or lost_accent(v)) for v, k in zip(r, kr)]
            for r, kr in zip(table, conf)]


def to_tsv(table):
    return '\n'.join('\t'.join(c.replace('\t', ' ') for c in r) for r in table)


def to_html(table):
    body = ''.join('<tr>' + ''.join(f'<td>{html.escape(c)}</td>' for c in r) + '</tr>' for r in table)
    return f'<meta charset="utf-8"><table>{body}</table>'
