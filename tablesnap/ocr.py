"""OCR with the system libtesseract (via ctypes): no tesseract CLI or pip package needed."""
import ctypes
import ctypes.util
import glob
import os
import sys
import threading
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageFilter, ImageOps

TESSDATA_DIRS = ['/usr/share/tesseract/tessdata', '/usr/share/tessdata', '/usr/share/tesseract-ocr/5/tessdata',
                 '/usr/share/tesseract-ocr/4.00/tessdata', '/usr/local/share/tessdata',
                 '/opt/homebrew/share/tessdata',                      # macOS (Homebrew)
                 os.path.join(sys.prefix, 'share', 'tessdata')]       # Windows (MSYS2: next to its Python)
INSTALL_HINT = ('brew install tesseract' if sys.platform == 'darwin'
                else 'run install.ps1 again' if sys.platform == 'win32'
                else 'sudo dnf install tesseract-libs tesseract-langpack-eng')


@dataclass
class Word:
    left: float
    top: float
    width: float
    height: float
    conf: float
    text: str

    @property
    def right(self):
        return self.left + self.width

    @property
    def bottom(self):
        return self.top + self.height

    @property
    def cy(self):
        return self.top + self.height / 2


def _load_lib():
    names = [ctypes.util.find_library('tesseract')] + sorted(glob.glob('/usr/lib64/libtesseract.so*')) \
        + sorted(glob.glob('/usr/lib/libtesseract.so*')) + sorted(glob.glob('/usr/lib/*/libtesseract.so*')) \
        + sorted(glob.glob('/opt/homebrew/lib/libtesseract*.dylib')) + sorted(glob.glob('/usr/local/lib/libtesseract*.dylib')) \
        + sorted(glob.glob(os.path.join(sys.prefix, 'bin', 'libtesseract*.dll')))          # Windows (MSYS2)
    for n in names:
        if n:
            try:
                return ctypes.CDLL(n)
            except OSError:
                pass
    raise RuntimeError(f'libtesseract not found. Install it with: {INSTALL_HINT}')


_lib = None


def _api():
    global _lib
    if _lib is None:
        lib = _load_lib()
        lib.TessBaseAPICreate.restype = ctypes.c_void_p
        lib.TessBaseAPIInit3.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
        lib.TessBaseAPIInit3.restype = ctypes.c_int
        lib.TessBaseAPISetPageSegMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.TessBaseAPISetVariable.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
        lib.TessBaseAPISetImage.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_int,
                                            ctypes.c_int, ctypes.c_int]
        lib.TessBaseAPISetSourceResolution.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.TessBaseAPISetRectangle.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        lib.TessBaseAPIGetUTF8Text.argtypes = [ctypes.c_void_p]
        lib.TessBaseAPIGetUTF8Text.restype = ctypes.c_void_p
        lib.TessBaseAPIMeanTextConf.argtypes = [ctypes.c_void_p]
        lib.TessBaseAPIMeanTextConf.restype = ctypes.c_int
        lib.TessBaseAPIGetTsvText.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.TessBaseAPIGetTsvText.restype = ctypes.c_void_p
        lib.TessDeleteText.argtypes = [ctypes.c_void_p]
        lib.TessBaseAPIEnd.argtypes = [ctypes.c_void_p]
        lib.TessBaseAPIDelete.argtypes = [ctypes.c_void_p]
        _lib = lib
    return _lib


def _tessdata():
    env = os.environ.get('TESSDATA_PREFIX')
    for d in ([env] if env else []) + TESSDATA_DIRS:
        if d and glob.glob(os.path.join(d, '*.traineddata')):
            return d
    raise RuntimeError(f'No tessdata found. Install a language pack with: {INSTALL_HINT}')


def available_languages():
    return sorted(os.path.basename(p)[:-12] for p in glob.glob(os.path.join(_tessdata(), '*.traineddata')))


def default_language():
    """Spanish + English (or whichever of them is installed), plus Arabic when its language pack is installed."""
    langs = available_languages()
    order = [l for l in ('spa', 'eng', 'ara') if l in langs] or langs[:1]   # spa+eng reads best (tools/bench.py)
    return '+'.join(order)


def _runs(ink):
    """Longest run of True along axis 0, for every column."""
    run = np.zeros(ink.shape[1], dtype=np.int32)
    best = np.zeros(ink.shape[1], dtype=np.int32)
    for row in ink:
        run = (run + 1) * row
        np.maximum(best, run, out=best)
    return best


def _group(positions):
    """Consecutive pixel positions -> list of (start, end) lines."""
    lines = []
    for p in positions:
        if lines and p - lines[-1][1] <= 2:
            lines[-1][1] = p
        else:
            lines.append([p, p])
    return [tuple(l) for l in lines]


def _bridge(ink, axis):
    """Fill gaps of up to 2 px along `axis`, so dotted and dashed lines count as continuous."""
    out = ink.copy()
    a, b = [slice(None)] * 2, [slice(None)] * 2
    a[axis], b[axis] = slice(1, None), slice(None, -1)
    out[tuple(a)] |= ink[tuple(b)]          # each pixel also takes its neighbours along the line
    out[tuple(b)] |= ink[tuple(a)]
    return out


def ridges(rgb: np.ndarray, step=25):
    """(horizontal, vertical) maps of thin lines: pixels that differ, in the same direction, from the pixels
    2 or 3 px away on both sides (above and below, or left and right).

    A grid line differs from both sides; the edge of a coloured fill differs from one side only, so fills are
    never mistaken for lines, whatever the colours."""
    # a border at the very edge of the screenshot has nothing beyond it: pad with the background colour
    pad = 3
    bg = np.median(rgb.reshape(-1, 3), axis=0).astype(np.int16)
    px = np.empty((rgb.shape[0] + 2 * pad, rgb.shape[1] + 2 * pad, 3), np.int16)
    px[:] = bg
    px[pad:-pad, pad:-pad] = rgb
    lum = px.sum(axis=2)
    out = []
    for axis in (0, 1):
        found = np.zeros(lum.shape, bool)
        n = lum.shape[axis]
        for k in (2, 3):
            if n <= 2 * k:
                continue
            mid = [slice(None)] * 2
            mid[axis] = slice(k, n - k)
            lo, hi = list(mid), list(mid)
            lo[axis], hi[axis] = slice(0, n - 2 * k), slice(2 * k, n)
            mid, lo, hi = tuple(mid), tuple(lo), tuple(hi)
            d_lo = np.abs(px[mid] - px[lo]).max(axis=2)
            d_hi = np.abs(px[mid] - px[hi]).max(axis=2)
            same_way = np.sign(lum[mid] - lum[lo]) == np.sign(lum[mid] - lum[hi])
            found[mid] |= (np.minimum(d_lo, d_hi) > step) & same_way
        out.append(found[pad:-pad, pad:-pad])
    return out[0], out[1]


def find_grid(ink: np.ndarray, ink_v: np.ndarray = None):
    """Detect table grid lines (solid, dotted or dashed) in a boolean ink map: horizontal lines in `ink` and
    vertical lines in `ink_v` (default: the same map)."""
    H, W = ink.shape
    ink_v = ink if ink_v is None else ink_v
    v = _thin(_group(np.nonzero(_runs(_bridge(ink_v, 0)) >= max(12, 0.5 * H))[0]))
    h = _thin(_group(np.nonzero(_runs(_bridge(ink, 1).T) >= max(12, 0.5 * W))[0]))
    return {'v': v, 'h': h, 'size': (W, H)}


def _extent(drawn, min_len=8, crossings=()):
    """Where a line is drawn, from the pixels found along it: from its first to its last pixel, skipping only the
    breaks of a dotted line and the crossings with other lines, plus 2 px at each end."""
    out = np.zeros(drawn.shape, bool)
    for a, b in _pieces(drawn, min_len, crossings):
        out[max(0, a - 2):b + 3] = True
    return out


def _pieces(drawn, min_len=8, crossings=()):
    """(first, last) positions of the drawn pieces of a line; pieces shorter than `min_len` are text strokes.

    A break of up to 2 px (a dotted line) is skipped, and so is a longer one where another line crosses (the
    crossing hides the line there). Letter strokes are dropped before joining across crossings, so a letter just
    past the end of a line is never taken as part of it."""
    idx = np.nonzero(drawn)[0]
    if not idx.size:
        return []
    cross = np.zeros(drawn.shape[0] + 1, bool)
    for a, b in crossings:
        cross[max(0, a - 2):b + 3] = True
    runs, start = [], idx[0]                  # stretches without breaks over 2 px (dotted lines are one stretch)
    for prev, cur in zip(idx, idx[1:]):
        if cur - prev > 3:
            runs.append([start, prev])
            start = cur
    runs.append([start, idx[-1]])
    pieces = []
    for a, b in runs:
        if b - a < min_len and not (cross[a:b + 1].all() and pieces):
            continue                          # a letter stroke (a stretch inside a crossing is the crossing)
        if pieces and a - pieces[-1][1] <= 8 and cross[pieces[-1][1] + 1:a].all():
            pieces[-1][1] = b                 # the same line, hidden for a moment by a crossing line
        else:
            pieces.append([a, b])
    return [(int(a), int(b)) for a, b in pieces if b - a >= min_len]


def _erase_line(a, span, along, axis, dark=170, solid=0.7, reach=4):
    """Erase a line of the text image `a`: the rows (axis 0) or columns (axis 1) in `span`, at the positions
    `along` where it is drawn, plus the neighbouring rows/columns that are solid ink along it (what is left of
    a double or thick border). Text is never solid ink along a whole cell, so it is kept."""
    lo, hi = span
    view = a if axis == 0 else a.T
    if not along.any():
        return
    view[lo:hi, along] = 255
    for direction, start in ((-1, lo - 1), (1, hi)):
        y = start
        while 0 <= y < view.shape[0] and abs(y - start) < reach and (view[y, along] < dark).mean() >= solid:
            view[y, along] = 255
            y += direction


def _thin(lines, max_width=7):
    """Keep lines, not bands: erasing a thick band would erase the text in it (a double border is ~5 px)."""
    return [l for l in lines if l[1] - l[0] < max_width]


def _background_samples(rgb: np.ndarray, window=28):
    """Coarse background map: median colour of pixels sampled every `window // 7` px, over `window` px."""
    h, w, _ = rgb.shape
    f = max(1, window // 7)
    hs, ws = -(-h // f), -(-w // f)
    small = Image.fromarray(rgb).resize((ws, hs), Image.NEAREST)
    bands = [b.filter(ImageFilter.MedianFilter(7)) for b in small.split()]
    return np.asarray(Image.merge('RGB', bands)).astype(np.int16), f


def _band_contrast(rgb: np.ndarray):
    """Contrast of each pixel against the background of one horizontal band (see contrast_map)."""
    h, w, _ = rgb.shape
    px = rgb.astype(np.int16)
    if h < 7:                                    # a thin band: one background colour
        bg = np.median(px.reshape(-1, 3), axis=0)
        return np.abs(px - bg).max(axis=2).astype(np.float32)
    small, f = _background_samples(rgb)
    hs, ws, _ = small.shape
    pad = np.pad(small, ((0, 0), (1, 1), (0, 0)), mode='edge')
    best = None
    for dx in (-1, 0, 1):
        cand = pad[:, 1 + dx:1 + dx + ws]
        up = cand.repeat(f, axis=0).repeat(f, axis=1)[:h, :w]
        d = np.abs(px - up).max(axis=2)
        best = d if best is None else np.minimum(best, d)
    return best.astype(np.float32)


def contrast_map(rgb: np.ndarray, separators=None):
    """How much each pixel differs from its background (0 = background).

    The image is cut into horizontal bands where the background colour changes across the table (header row,
    striped rows) and each band gets its own background estimate, so a white row never bleeds into a coloured
    header next to it. Inside a band, a pixel is compared with the background just left, right and at its
    position, choosing the closest: at a vertical colour edge (a coloured column) this avoids grey halos.
    """
    h = rgb.shape[0]
    if separators is None:
        separators = row_separators(rgb)
    cuts = [0] + [int((a + b) / 2) + 1 for a, b in separators] + [h]
    out = np.zeros(rgb.shape[:2], np.float32)
    for y0, y1 in zip(cuts, cuts[1:]):
        if y1 > y0:
            out[y0:y1] = _band_contrast(rgb[y0:y1])
    return out


def row_separators(rgb: np.ndarray, min_fraction=0.6, step=30):
    """Rows where the background colour changes across most of the width (coloured header, striped rows).

    A change that runs through text (a two-tone header behind its titles) is not a separator: a real one has
    a row free of text on each side.
    """
    a = rgb.astype(np.int16)
    H = a.shape[0]
    if H < 5:
        return []
    diff = np.abs(a[3:] - a[:-3]).max(axis=2) > step          # compares row y-1 with y+2
    candidates = np.nonzero(diff.mean(axis=1) >= min_fraction)[0] + 1
    if not len(candidates):
        return []
    med = np.median(a, axis=1, keepdims=True)
    busy = (np.abs(a - med).max(axis=2) > 40).mean(axis=1)       # share of a row that is not background
    clean = lambda ys: any(busy[y] < 0.03 for y in ys if 0 <= y < H)
    ys = [y for y in candidates if clean(range(y - 4, y - 1)) and clean(range(y + 3, y + 6))]
    return _group(ys)


def _text_image(contrast, floor=30):
    """Contrast map -> dark text on white. Differences below `floor` (background estimation noise) are dropped."""
    text = np.clip(contrast - floor, 0, None)
    ink = text[text > 10]
    strength = max(60.0, float(np.percentile(ink, 90))) if ink.size else 255.0
    g = 255 - np.clip(text * (255 / strength), 0, 255)
    return Image.fromarray(g.astype(np.uint8))


def normalize(img: Image.Image, floor=30):
    """Return (text image, line ink map, row separators): dark text on white whatever the colours.

    Every pixel is compared with its local background, so dark mode, coloured header rows (white on green,
    black on orange...), striped rows and buttons all become black text on white. Differences below `floor`
    (background estimation noise where the background colour changes) are dropped.
    """
    rgb = np.asarray(img.convert('RGB'))
    seps = row_separators(rgb)
    contrast = contrast_map(rgb, seps)
    return _text_image(contrast, floor), contrast > 25, seps


def cell_contrast(rgb: np.ndarray, grid, fallback: np.ndarray, uniform=0.4, second_fill=0.3):
    """Contrast against the background of each grid cell, where the grid has both kinds of lines.

    A spreadsheet cell has one fill colour, so the median colour of its pixels is its exact background: this is
    more reliable than the local estimate of contrast_map next to coloured headers or fills, which can mix two
    colours. Cells that are not mostly one colour, or that hold a second fill (a missing grid line between a
    coloured and a white column), keep `fallback`.
    """
    H, W, _ = rgb.shape
    xs = [0] + [(a + b) // 2 for a, b in grid['v']] + [W]
    px = rgb.astype(np.int16)
    hmap = grid.get('ridges_h')
    out = fallback.copy()
    for x0, x1 in zip(xs, xs[1:]):
        lines = list(grid['h'])
        if hmap is not None and x1 - x0 >= 8:    # lines that cross only this column (merged header cells)
            lines += _group(np.nonzero(_bridge(hmap[:, x0:x1], 1).mean(axis=1) >= 0.7)[0])
        ys = [0] + sorted({(a + b) // 2 for a, b in lines}) + [H]
        for y0, y1 in zip(ys, ys[1:]):
            if y1 - y0 < 3 or x1 - x0 < 3:
                continue
            # the fill colour is measured inside the borders (thick borders would hide it in a small cell)
            my, mx = min(3, (y1 - y0) // 4), min(3, (x1 - x0) // 4)
            inner = px[y0 + my:y1 - my, x0 + mx:x1 - mx].reshape(-1, 3)
            bg = np.median(inner, axis=0)
            near = np.abs(inner - bg).max(axis=1) < 20
            if near.mean() < uniform:
                continue
            rest = inner[~near]                    # text, or a second fill where a grid line is missing
            if rest.size and (np.abs(inner - np.median(rest, axis=0)).max(axis=1) < 20).mean() >= second_fill:
                continue
            out[y0:y1, x0:x1] = np.abs(px[y0:y1, x0:x1] - bg).max(axis=2)
    return out


def prepare(img: Image.Image):
    """Contrast normalisation, grid-line removal and upscaling for OCR."""
    g, _, row_seps = normalize(img)
    rgb = np.asarray(img.convert('RGB'))
    ridges_h, ridges_v = ridges(rgb)
    grid = find_grid(ridges_h, ridges_v)
    grid['ridges_h'] = ridges_h
    if len(grid['v']) >= 2 and len(grid['h']) >= 2:     # a full grid: each cell's own background
        g = _text_image(cell_contrast(rgb, grid, contrast_map(rgb, row_seps)))
    del grid['ridges_h']
    # background colour changes also separate rows (used to split rows, not erased from the image)
    grid['h_sep'] = sorted(set(grid['h']) | set(row_seps))
    if grid['v'] or grid['h']:
        # erase each line only where it is drawn: a title above the grid must not lose a slice where a line
        # would continue
        a = np.asarray(g).copy()
        # a piece of a vertical line is at least about one row tall; shorter ones are letter strokes ("M")
        hs = [p[0] for p in grid['h']]
        cell_h = max(8, int(0.6 * float(np.median(np.diff(hs))))) if len(hs) >= 3 else 8
        grid['v_drawn'] = []
        for x0, x1 in grid['v']:
            x0, x1 = max(0, x0 - 1), x1 + 2
            drawn = ridges_v[:, x0:x1].any(axis=1)
            pieces = _pieces(drawn, cell_h, grid['h'])
            grid['v_drawn'].append(pieces)           # where it separates cells (not across merged ones)
            _erase_line(a, (x0, x1), _extent(drawn, cell_h, grid['h']), axis=1)
        for y0, y1 in grid['h']:
            y0, y1 = max(0, y0 - 1), y1 + 2
            _erase_line(a, (y0, y1), _extent(ridges_h[y0:y1].any(axis=0), crossings=grid['v']), axis=0)
        g = Image.fromarray(a)
    # Tesseract reads best when lines of text are about TARGET_LINE_HEIGHT px tall: scale to that
    h = text_line_height(g)
    scale = min(4.0, max(1.0, TARGET_LINE_HEIGHT / h)) if h else 2.0
    if scale > 1:
        g = g.resize((round(g.width * scale), round(g.height * scale)), Image.LANCZOS)
    return g, scale, grid


TARGET_LINE_HEIGHT = 30   # px; chosen with tools/bench.py on three random sets (26 and 40 px read fewer cells)


def text_line_height(g: Image.Image):
    """Median height of the bands of rows that contain text (0 if none)."""
    rows = (np.asarray(g) < 128).sum(axis=1) > 0
    runs, n = [], 0
    for r in rows:
        if r:
            n += 1
        elif n:
            runs.append(n)
            n = 0
    if n:
        runs.append(n)
    runs = [r for r in runs if r >= 4]
    return float(np.median(runs)) if runs else 0.0


# Loading a language takes ~50 ms (eng) to ~100 ms (spa+eng), so one initialised Tesseract is kept and reused.
# The lock makes sure two readings never share it at the same time (the app reads in worker threads).
_engine_lock = threading.RLock()
_engine = {'lang': None, 'handle': None}


def _engine_handle(lang):
    """The shared Tesseract handle for `lang` (created on first use). Call with _engine_lock held."""
    import locale
    # Tesseract expects the C numeric locale; GTK apps switch to the user locale (e.g. es_CL uses decimal commas)
    locale.setlocale(locale.LC_NUMERIC, 'C')
    lib = _api()
    if _engine['lang'] != lang:
        if _engine['handle']:
            lib.TessBaseAPIEnd(_engine['handle'])
            lib.TessBaseAPIDelete(_engine['handle'])
            _engine.update(lang=None, handle=None)
        h = lib.TessBaseAPICreate()
        if lib.TessBaseAPIInit3(h, _tessdata().encode(), lang.encode()) != 0:
            lib.TessBaseAPIDelete(h)
            raise RuntimeError(f'Could not load OCR language {lang!r}')
        lib.TessBaseAPISetVariable(h, b'debug_file', os.devnull.encode())   # no statistics on the terminal
        _engine.update(lang=lang, handle=h)
    return _engine['handle']


def warm_up(lang):
    """Load the OCR language ahead of time (e.g. while the user selects the screenshot area)."""
    try:
        with _engine_lock:
            _engine_handle(lang)
    except Exception:   # reported later, when the table is read
        pass


def _set_image(lib, h, g):
    lib.TessBaseAPISetImage(h, g.tobytes(), g.width, g.height, 1, g.width)    # Tesseract copies the pixels
    lib.TessBaseAPISetSourceResolution(h, 300)


def _text(lib, ptr):
    txt = ctypes.string_at(ptr).decode('utf-8', 'replace')
    lib.TessDeleteText(ptr)
    return txt


def ocr_words(img: Image.Image, lang='eng', psm=6, retry_below=70):
    """Return word boxes (in original image coordinates) and the detected grid lines.

    psm 6 (uniform block) keeps single characters such as row numbers; words read with low confidence
    are read again alone (psm 8, single word), which fixes most of them.
    """
    g, scale, grid = prepare(img)
    lib = _api()
    words = []
    with _engine_lock:
        h = _engine_handle(lang)
        lib.TessBaseAPISetVariable(h, b'tessedit_char_whitelist', b'')
        lib.TessBaseAPISetVariable(h, b'preserve_interword_spaces', b'1')
        lib.TessBaseAPISetPageSegMode(h, psm)
        _set_image(lib, h, g)
        tsv = _text(lib, lib.TessBaseAPIGetTsvText(h, 0))
        raw = []
        for line in tsv.splitlines():
            f = line.split('\t')
            if len(f) < 12 or f[0] != '5' or not f[11].strip():
                continue
            raw.append(([int(x) for x in f[6:10]], float(f[10].replace(',', '.')), f[11].strip(), tuple(f[1:5])))
        # typical top/bottom of each text line, to trim words that swallowed a stray mark above or below
        by_line = {}
        for (l, t, w, hh), _, _, key in raw:
            by_line.setdefault(key, []).append((t, t + hh, hh))
        line_band = {k: (float(np.median([a for a, _, _ in v])), float(np.median([b for _, b, _ in v])),
                         float(np.median([c for _, _, c in v]))) for k, v in by_line.items()}
        all_h = float(np.median([hh for (_, _, _, hh), _, _, _ in raw])) if raw else 0
        # second pass on doubtful words
        lib.TessBaseAPISetPageSegMode(h, 8)
        for (l, t, w, hh), conf, text, key in raw:
            if conf < retry_below:
                pad = max(4, hh // 3)
                top, bottom = t, t + hh
                lt, lb, lh = line_band[key]
                ref = min(lh, all_h) if all_h else lh
                if ref and hh > 1.3 * ref:        # taller than its line: keep only the line's band
                    band_top, band_bottom = (lt, lb) if lh <= 1.3 * all_h else (bottom - all_h * 1.1, bottom)
                    top, bottom = max(t, int(band_top)), min(t + hh, int(band_bottom))
                    pad = max(4, (bottom - top) // 3)
                lib.TessBaseAPISetRectangle(h, max(0, l - pad), max(0, top - pad), w + 2 * pad, bottom - top + 2 * pad)
                new = _text(lib, lib.TessBaseAPIGetUTF8Text(h)).strip()
                new_conf = float(lib.TessBaseAPIMeanTextConf(h))
                if new and new_conf > conf:
                    text, conf = new, new_conf
                    if (top, bottom) != (t, t + hh):
                        t, hh = top, bottom - top
            words.append(Word(l / scale, t / scale, w / scale, hh / scale, conf, text))
    grid['prepared'], grid['scale'] = g, scale
    return words, grid


NUMBER_CHARS = b'0123456789.,-+%$()\xe2\x82\xac'     # digits, separators, signs, %, $, (), euro


class CellReader:
    """Reads a box of an already prepared image again (for doubtful cells). Use as a context manager: it holds
    the shared Tesseract engine until the block ends."""

    def __init__(self, prepared: Image.Image, scale: float, lang='eng'):
        self.g, self.scale, self.lang, self.h = prepared, scale, lang, None

    def __enter__(self):
        _engine_lock.acquire()
        return self

    def __exit__(self, *_):
        if self.h is not None:
            _api().TessBaseAPISetVariable(self.h, b'tessedit_char_whitelist', b'')
            self.h = None
        _engine_lock.release()

    def _handle(self):
        if self.h is None:
            lib = _api()
            self.h = _engine_handle(self.lang)
            lib.TessBaseAPISetVariable(self.h, b'preserve_interword_spaces', b'0')
            lib.TessBaseAPISetPageSegMode(self.h, 7)        # a single line of text
            _set_image(lib, self.h, self.g)
        return self.h

    def __call__(self, box, numeric=True):
        """box = (left, top, right, bottom) in original image coordinates. Returns (text, confidence)."""
        lib, h = _api(), self._handle()
        lib.TessBaseAPISetVariable(h, b'tessedit_char_whitelist', NUMBER_CHARS if numeric else b'')
        l, t, r, b = (v * self.scale for v in box)
        pad = max(4, (b - t) / 3)
        x0, y0 = max(0, int(l - pad)), max(0, int(t - pad))
        x1, y1 = min(self.g.width, int(r + pad)), min(self.g.height, int(b + pad))
        lib.TessBaseAPISetRectangle(h, x0, y0, x1 - x0, y1 - y0)
        text = _text(lib, lib.TessBaseAPIGetUTF8Text(h)).strip()
        return text, float(lib.TessBaseAPIMeanTextConf(h))
