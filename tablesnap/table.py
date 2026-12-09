"""Rebuild a table (rows x columns) from OCR word boxes, using the page geometry.

Rows: words grouped by vertical position. Columns: vertical "channels" of empty space shared by the rows.
Works for tables with or without grid lines (e.g. query result grids, dashboards, PDFs).
"""
import html
import re
from statistics import median

from .ocr import Word

GRID_JUNK = re.compile(r'^[|_\-=~.,:;\'"`]+$')
NUMERIC = re.compile(r'^[-+(]?[$%]?\d[\d,.\s]*%?\)?$')


def _clean_words(words):
    out = []
    for w in words:
        t = w.text.strip()
        if not t or GRID_JUNK.match(t) and w.conf < 60:
            continue          # grid lines / separators read as | or _
        if w.conf < 0:
            continue
        w.text = t.strip('|').strip() or t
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


def _grid_table(words, grid, h):
    W, H = grid['size']
    cols = _bands(grid['v'], W, min_width=0.8 * h)
    if len(grid['h']) >= 2:
        rows_b = _bands(grid['h'], H, min_width=0.6 * h)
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
    table = []
    for r in cells:
        if not any(r):
            continue
        out = []
        for c in r:
            lines = group_rows(c) if c else []
            out.append(' '.join(w.text for line in lines for w in line))
        table.append(out)
    # drop columns that are empty in every row (margins)
    keep = [j for j in range(len(cols)) if any(r[j] for r in table)]
    return [[r[j] for j in keep] for r in table]


def build_table(words, grid=None):
    words = _clean_words(words)
    if not words:
        return []
    h = median(w.height for w in words)
    if grid and len(grid['v']) >= 2:
        return fix_numeric_columns(_grid_table(words, grid, h))
    rows = group_rows(words)
    rows_segs = [_segments(r, gap=0.9 * h) for r in rows]
    n = len(rows_segs)
    tolerance = int(0.12 * n) if n >= 8 else 0      # allow a header cell to cross a column gap
    cols = _column_bounds(rows_segs, min_gap=max(2, 0.6 * h), tolerance=tolerance)
    if not cols:
        return [[' '.join(s['text'] for s in r)] for r in rows_segs]
    table = []
    for r in rows_segs:
        cells = [[] for _ in cols]
        for s in r:
            overlaps = [min(s['right'], b) - max(s['left'], a) for a, b in cols]
            best = max(range(len(cols)), key=lambda i: overlaps[i])
            if overlaps[best] <= 0:   # outside every column: nearest one
                cx = (s['left'] + s['right']) / 2
                best = min(range(len(cols)), key=lambda i: abs(cx - (cols[i][0] + cols[i][1]) / 2))
            cells[best].append(s['text'])
        table.append([' '.join(c) for c in cells])
    return fix_numeric_columns(table)


_DIGIT_FIX = str.maketrans({'O': '0', 'o': '0', 'D': '0', 'l': '1', 'I': '1', '|': '1', 'S': '5', 'B': '8'})


def fix_numeric_columns(table):
    """In columns that are mostly numbers, fix typical OCR letter/digit confusions."""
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
    return table


def to_tsv(table):
    return '\n'.join('\t'.join(c.replace('\t', ' ') for c in r) for r in table)


def to_html(table):
    body = ''.join('<tr>' + ''.join(f'<td>{html.escape(c)}</td>' for c in r) + '</tr>' for r in table)
    return f'<meta charset="utf-8"><table>{body}</table>'
