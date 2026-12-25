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
        if len(t) <= 2 and w.height > 1.15 * h and w.conf < 80 and not NUMERIC.match(t):
            continue          # a filter button next to a header, taller than the text, read as 'gg' or 'E'
        if w.conf < 30 and not NUMERIC.match(t):
            continue          # noise
        cleaned = t.lstrip(EDGE_JUNK_START).rstrip(EDGE_JUNK_END) if not NUMERIC.match(t) else t
        w.text = cleaned or t
        if not cleaned and w.conf < 80 and t not in PLACEHOLDERS:
            continue
        out.append(w)
    return _drop_button_rows(out, h)


def _drop_button_rows(words, h):
    """Drop lines made only of tiny marks: the filter buttons under spreadsheet headers, read as 'a', '=)', '—'."""
    junk = lambda w: w.height < 0.8 * h and not re.search(r'[^\W_]{2}', w.text)
    lines = []
    for w in sorted(words, key=lambda w: w.cy):
        if lines and abs(w.cy - lines[-1][-1].cy) <= 0.3 * h:
            lines[-1].append(w)
        else:
            lines.append([w])
    drop = {id(w) for line in lines if len(line) >= 3 and all(map(junk, line)) for w in line}
    return [w for w in words if id(w) not in drop]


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


def _segments(row, gap, cuts=()):
    """Merge words of one row into phrases when they are closer than `gap` and no column cut lies between them."""
    segs = []
    for w in row:
        if segs and w.left - segs[-1]['right'] <= gap and not any(segs[-1]['right'] <= c <= w.left for c in cuts):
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


def alignment_cuts(words, h, fixed=()):
    """Column boundaries shown by alignment rather than by space or lines: [(x, top, bottom)].

    Where values of many rows start at the same x (left-aligned text) or end at the same x (right-aligned
    numbers), a column starts or ends there, even if its text almost touches the column before it (a value cut
    off by the spreadsheet: "ADMINISTRACI|12768399") or no grid line separates them. The cut goes in the empty
    space next to that edge. It is kept only when
    - at least half the rows (3 or more) and 3 different values line up there (a value repeated in a column,
      such as "Puerto Montt", says nothing about columns),
    - no more than two rows (or one in five) have a phrase across it (a title, a merged header),
    - most rows with content on both sides show a column gap there, not a space between words,
    - both sides keep content in at least half the rows, so a header is never cut away from its values.
    `fixed` are boundaries that already exist (grid lines, gaps). A cut applies between `top` and `bottom`: the
    rows with content on both sides of it, so a title above them is not cut.
    """
    rows = group_rows(words)
    n = len(rows)
    if n < 3:
        return []
    tol = max(1.5, 0.2 * h)
    need = max(3, 0.5 * n)
    candidates = []
    for kind in 'LR':
        edge = (lambda w: w.left) if kind == 'L' else (lambda w: w.right)
        groups, cur = [], []
        for w in sorted(words, key=edge):
            if cur and edge(w) - edge(cur[0]) > 2 * tol:
                groups.append(cur)
                cur = []
            cur.append(w)
        groups.append(cur)
        for g in groups:
            ids = {id(w) for w in g}
            if sum(any(id(w) in ids for w in r) for r in rows) < need or len({w.text for w in g}) < 3:
                continue
            x = median(edge(w) for w in g)
            # phrases of each row, broken where a value lines up: a title is one phrase across the cut
            left, right, crossing = [], [], set()
            for i, r in enumerate(rows):
                segs = []
                for w in r:
                    starts = kind == 'L' and id(w) in ids
                    after_end = kind == 'R' and segs and id(segs[-1][-1]) in ids
                    if segs and w.left - segs[-1][-1].right <= 0.9 * h and not starts and not after_end:
                        segs[-1].append(w)
                    else:
                        segs.append([w])
                for seg in segs:
                    a, b = seg[0].left, max(w.right for w in seg)
                    if b <= x + (tol if kind == 'R' else 0):
                        left.append((i, a, b))
                    elif a >= x - (tol if kind == 'L' else 0):
                        right.append((i, a, b))
                    else:
                        crossing.add(i)
            if not left or not right:
                continue
            lower, upper = max(b for _, _, b in left), min(a for _, a, _ in right)
            if upper <= lower or len(crossing) > max(2, n // 5):
                continue
            # the cut applies to the rows with content on both sides and nothing across (not to a title)
            both = ({i for i, _, _ in left} & {i for i, _, _ in right}) - crossing
            # most of them must show a column gap there, not the space between two words ("Martín Ramón")
            gaps = [min(a for j, a, _ in right if j == i) - max(b for j, _, b in left if j == i) for i in both]
            if not gaps or median(gaps) < 0.9 * h:
                continue
            inside = [w for i in both for w in rows[i]] or g
            candidates.append((upper - lower, (lower + upper) / 2, min(w.top for w in inside) - 0.5 * h,
                               max(w.bottom for w in inside) + 0.5 * h, left, right))
    accepted, out = sorted(fixed), []
    for _, x, top, bottom, left, right in sorted(candidates, key=lambda c: -c[0]):   # widest space first
        if any(abs(x - c) < max(2.0, 0.5 * h) for c in accepted):
            continue                                                    # an existing boundary
        prev = max((c for c in accepted if c < x), default=float('-inf'))
        nxt = min((c for c in accepted if c > x), default=float('inf'))
        rows_left = {i for i, a, b in left if (a + b) / 2 > prev}
        rows_right = {i for i, a, b in right if (a + b) / 2 < nxt}
        if len(rows_left) >= need and len(rows_right) >= need:
            accepted = sorted(accepted + [x])
            out.append((x, top, bottom))
    return sorted(out)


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


def _merged_start(j, y, cols, vlines, drawn, slack=3, cuts=None):
    """First column of the merged cell that column `j` belongs to at height `y`: a grid line that is not drawn
    at that height (a merged header cell, a title above the grid) does not separate the columns there.
    Spreadsheets keep a merged cell's text in its first column. `cuts` maps a column index to the (top, bottom)
    of the alignment cut on its left (see alignment_cuts)."""
    def separates(k):           # is the boundary between columns k-1 and k there at height y?
        if cuts and k in cuts:
            return cuts[k][0] <= y <= cuts[k][1]
        x = cols[k][0]
        line = min(range(len(vlines)), key=lambda i: abs((vlines[i][0] + vlines[i][1]) / 2 - x))
        return any(a - slack <= y <= b + slack for a, b in drawn[line])
    while j > 0 and not separates(j):
        j -= 1
    return j


def _grid_cells(words, grid, h):
    """Cells (lists of words) from the grid lines; rows and columns that are empty everywhere are dropped."""
    W, H = grid['size']
    bands = _bands(grid['v'], W, min_width=0.8 * h)
    # a grid line may be missing (between a coloured and a white column): split bands where values line up
    cols, cuts = [], {}
    drawn = grid.get('v_drawn') if len(grid.get('v_drawn') or []) == len(grid['v']) else None

    def enclosed(w, a, b):      # are the lines on both sides of the band drawn at this word (not a title)?
        for x in (a, b):
            if 0 < x < W and drawn:
                line = min(range(len(grid['v'])), key=lambda i: abs(sum(grid['v'][i]) / 2 - x))
                if not any(top - 3 <= w.cy <= bottom + 3 for top, bottom in drawn[line]):
                    return False
        return True

    for a, b in bands:
        inside = [w for w in words if a <= w.left + w.width / 2 < b and enclosed(w, a, b)]
        found = alignment_cuts(inside, h, fixed=(a, b))
        edges = [a] + [x for x, _, _ in found] + [b]
        for k, (x, top, bottom) in enumerate(found, 1):
            cuts[len(cols) + k] = (top, bottom)
        cols += list(zip(edges, edges[1:]))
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
        j = _assign(w.left + w.width / 2, cols)
        if drawn:
            j = _merged_start(j, w.cy, cols, grid['v'], drawn, cuts=cuts)
        cells[row_of(w)][j].append(w)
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
    cols = [c for c in cols if c[1] - c[0] >= 0.3 * h] or cols     # a 1 px "column" is a stray mark
    if not cols:
        return [[[w for s in r for w in s['words']]] for r in rows_segs]
    gaps = [(a[1] + b[0]) / 2 for a, b in zip(cols, cols[1:])]
    cuts = alignment_cuts(words, h, fixed=gaps)
    if cuts:      # columns that almost touch: split them where their values line up
        bounds = sorted(gaps + [x for x, _, _ in cuts])
        edges = [cols[0][0]] + bounds + [cols[-1][1]]
        cols = list(zip(edges, edges[1:]))
        # every row is cut where a space between two of its words falls on a cut (a header whose words are
        # chained by filter buttons included); a word that crosses a cut stays whole
        rows_segs = [_segments(r, gap=0.9 * h, cuts=[x for x, _, _ in cuts]) for r in rows]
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
        # the lines must make at least two columns with text; an outer border alone does not (gaps then)
        bands = _bands(grid['v'], grid['size'][0], min_width=0.8 * h)
        if sum(any(a <= w.left + w.width / 2 < b for w in words) for a, b in bands) >= 2:
            return _grid_cells(words, grid, h)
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
            if re.search(r'[^\W\d_]{3}', text):
                continue          # a word ("Nota 1", "Total"): a header or a label, not a misread number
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


DOUBT_BELOW = 70     # under this OCR confidence a cell is probably misread (chosen with tools/bench.py)
MAYBE_BELOW = 85     # under this one it is worth a look (OCR misreads are often reported at 70-85%)
SIGNALS = ('conf', 'accent', 'empty', 'symbols', 'shape', 'length', 'near')
LIKELY, MAYBE = 2, 1


def _strip_accents(word):
    return ''.join(ch for ch in unicodedata.normalize('NFD', word) if unicodedata.category(ch) != 'Mn')


def _shape(value):
    """The format of a value: 'N-7687' -> 'a-9', '12:30' -> '9:9', 'Viña del Mar' -> 'a'; any number keeps only
    its currency sign and percent: '-1.234,5' -> 'N', '$68' -> '$N', '42.3%' -> 'N%'."""
    if NUMERIC.match(value):
        return '$' * ('$' in value) + 'N' + '%' * value.endswith('%')
    return re.sub(r'a(?: a)+', 'a', re.sub(r'[^\W\d_]+', 'a', re.sub(r'\d+', '9', value)))


def _one_apart(a, b):
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1


def doubt_levels(table, conf, below=DOUBT_BELOW, maybe_below=MAYBE_BELOW, signals=SIGNALS):
    """(level, reason) for every cell: LIKELY (probably misread), MAYBE (worth a look) or 0, and why.

    Tesseract's confidence alone misses most mistakes (it is as sure of '$62' for '$68', or of a letter that lost
    its accent, as of a right value), so the rest of the table is used too. A cell is doubtful when
    - conf: OCR was unsure (confidence under `below`);
    - accent: one of its words appears elsewhere in the table with accents ("Lucia" next to "Lucía");
    - empty: it is empty in a column where almost every other row has a value (a value was lost);
    - symbols: it has no letter or digit ('|', a mark left by a border);
    - shape: its format differs from the one most of its column shares ('N 7687' among 'N-7690'...);
    - length: it has a different number of digits from almost all the codes of its column (5+ digits);
    - near: it is unique and one character away from a value most of its column repeats ('$62' among
      '$68');
    Those make it LIKELY. A confidence between `below` and `maybe_below` alone makes it MAYBE: OCR misreads
    are often reported there, along with many right values. Measured with tools/bench.py: on real spreadsheet
    screenshots LIKELY marks 71% of the mistakes (3 of every 4 marks right) and with MAYBE 94% (half the marks
    right); on synthetic tables, a third and three fifths.
    Rows with values in fewer than half the columns (titles, merged headers) and a column's first row with
    words (its header) are not compared with their column. A confidence above 100 means the user already
    checked the cell: it is never marked.
    """
    nrows = len(table)
    ncol = max((len(r) for r in table), default=0)
    out = [[(0, '') for _ in r] for r in table]
    words = lambda cell: [w.strip('.,;:()') for w in cell.split()]
    accented = {_strip_accents(w).lower() for r in table for c in r for w in words(c) if _strip_accents(w) != w}
    full_row = [sum(bool(v) for v in r) >= max(2, 0.5 * ncol) for r in table]
    for j in range(ncol):
        rows = [i for i in range(nrows) if j < len(table[i]) and full_row[i]]
        # the header: the first compared row, when it has a word of 3+ letters and the next rows mostly do not
        if rows and re.search(r'[^\W\d_]{3}', table[rows[0]][j]):
            rows = rows[1:]
        vals = [table[i][j] for i in rows if table[i][j]]
        filled = len(vals) / len(rows) if rows else 0
        shapes = [_shape(v) for v in vals]
        top_shape = max(set(shapes), key=shapes.count) if shapes else None
        digits = [len(v) for v in vals if v.isdigit()]
        top_len = max(set(digits), key=digits.count) if digits else None
        counts = {v: vals.count(v) for v in set(vals)}
        frequent = [v for v, c in counts.items() if c >= 3 and c >= 0.7 * len(vals)]
        for i in range(nrows):
            if j >= len(table[i]) or conf[i][j] > 100:
                continue
            v, k, why = table[i][j], conf[i][j], ''
            if not v:
                if 'empty' in signals and i in rows and len(rows) >= 4 and filled >= 0.8:
                    why = 'Empty, but the rest of the column has values: a value may have been lost.'
            elif 'symbols' in signals and not re.search(r'\w', v) and v not in PLACEHOLDERS:
                why = 'No letters or digits: probably a mark left by a border, not a value.'
            elif 'conf' in signals and k < below:
                why = f'OCR was unsure of it (confidence {k:.0f}%).'
            elif 'accent' in signals and any(w and _strip_accents(w) == w and w.lower() in accented for w in words(v)):
                why = 'The same word appears elsewhere with accents: an accent may be missing.'
            elif i in rows and len(vals) >= 4:
                if 'near' in signals and len(v) >= 3 and counts[v] == 1 and any(_one_apart(v, f) for f in frequent):
                    why = f'One character away from "{next(f for f in frequent if _one_apart(v, f))}", which the column repeats.'
                elif 'shape' in signals and shapes.count(top_shape) >= 0.7 * len(vals) and _shape(v) != top_shape:
                    why = 'Its format differs from the rest of the column.'
                elif ('length' in signals and v.isdigit() and len(digits) >= 4 and top_len >= 5 and
                      digits.count(top_len) >= 0.8 * len(digits) and len(v) != top_len):
                    why = f'It has {len(v)} digits; the rest of the column has {top_len}.'
            if why:
                out[i][j] = (LIKELY, why)
            elif v and k < maybe_below:
                out[i][j] = (MAYBE, f'OCR was not fully sure of it (confidence {k:.0f}%).')
    return out


def doubtful_cells(table, conf, below=DOUBT_BELOW, signals=SIGNALS, level=LIKELY):
    """Which cells are misread at least at `level` (LIKELY by default; MAYBE includes the worth-a-look ones)."""
    return [[lv >= level for lv, _ in row] for row in doubt_levels(table, conf, below, signals=signals)]


def to_tsv(table):
    return '\n'.join('\t'.join(c.replace('\t', ' ') for c in r) for r in table)


def to_html(table):
    body = ''.join('<tr>' + ''.join(f'<td>{html.escape(c)}</td>' for c in r) + '</tr>' for r in table)
    return f'<meta charset="utf-8"><table>{body}</table>'
