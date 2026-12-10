"""OCR with the system libtesseract (via ctypes): no tesseract CLI or pip package needed."""
import ctypes
import ctypes.util
import glob
import os
import sys
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps

TESSDATA_DIRS = ['/usr/share/tesseract/tessdata', '/usr/share/tessdata', '/usr/share/tesseract-ocr/5/tessdata',
                 '/usr/share/tesseract-ocr/4.00/tessdata', '/usr/local/share/tessdata',
                 '/opt/homebrew/share/tessdata']                      # macOS (Homebrew)
INSTALL_HINT = 'brew install tesseract' if sys.platform == 'darwin' else 'sudo dnf install tesseract-libs tesseract-langpack-eng'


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
        + sorted(glob.glob('/opt/homebrew/lib/libtesseract*.dylib')) + sorted(glob.glob('/usr/local/lib/libtesseract*.dylib'))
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


def find_grid(gray: Image.Image):
    """Detect table grid lines (vertical and horizontal) in a light-background grayscale image."""
    a = np.asarray(gray, dtype=np.int16)
    bg = int(np.median(a))
    ink = a < bg - 25
    H, W = ink.shape
    v = _group(np.nonzero(_runs(ink) >= max(12, 0.5 * H))[0])
    h = _group(np.nonzero(_runs(ink.T) >= max(12, 0.5 * W))[0])
    return {'v': v, 'h': h, 'bg': bg, 'size': (W, H)}


def prepare(img: Image.Image):
    """Grayscale, dark-mode inversion, grid-line removal and upscaling for OCR."""
    g = ImageOps.grayscale(img.convert('RGB'))
    hist = g.histogram()
    if sum(hist[:96]) > sum(hist[160:]):      # dark theme: make text dark on light
        g = ImageOps.invert(g)
    grid = find_grid(g)
    if grid['v'] or grid['h']:
        a = np.asarray(g).copy()
        for x0, x1 in grid['v']:
            a[:, max(0, x0 - 1):x1 + 2] = grid['bg']
        for y0, y1 in grid['h']:
            a[max(0, y0 - 1):y1 + 2, :] = grid['bg']
        g = Image.fromarray(a)
    g = ImageOps.autocontrast(g, cutoff=1)
    scale = 3 if max(g.size) < 2500 else 2 if max(g.size) < 4000 else 1
    if scale > 1:
        g = g.resize((g.width * scale, g.height * scale), Image.LANCZOS)
    return g, scale, grid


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
    # Tesseract expects the C numeric locale; GTK apps switch to the user locale (e.g. es_CL uses decimal commas)
    import locale
    locale.setlocale(locale.LC_NUMERIC, 'C')
    lib = _api()
    h = lib.TessBaseAPICreate()
    words = []
    try:
        if lib.TessBaseAPIInit3(h, _tessdata().encode(), lang.encode()) != 0:
            raise RuntimeError(f'Could not load OCR language {lang!r}')
        lib.TessBaseAPISetPageSegMode(h, psm)
        lib.TessBaseAPISetVariable(h, b'preserve_interword_spaces', b'1')
        data = g.tobytes()
        lib.TessBaseAPISetImage(h, data, g.width, g.height, 1, g.width)
        lib.TessBaseAPISetSourceResolution(h, 300)
        tsv = _text(lib, lib.TessBaseAPIGetTsvText(h, 0))
        raw = []
        for line in tsv.splitlines():
            f = line.split('\t')
            if len(f) < 12 or f[0] != '5' or not f[11].strip():
                continue
            raw.append(([int(x) for x in f[6:10]], float(f[10].replace(',', '.')), f[11].strip()))
        # second pass on doubtful words
        lib.TessBaseAPISetPageSegMode(h, 8)
        for (l, t, w, hh), conf, text in raw:
            if conf < retry_below:
                pad = max(4, hh // 3)
                lib.TessBaseAPISetRectangle(h, max(0, l - pad), max(0, t - pad), w + 2 * pad, hh + 2 * pad)
                new = _text(lib, lib.TessBaseAPIGetUTF8Text(h)).strip()
                new_conf = float(lib.TessBaseAPIMeanTextConf(h))
                if new and new_conf > conf:
                    text, conf = new, new_conf
            words.append(Word(l / scale, t / scale, w / scale, hh / scale, conf, text))
    finally:
        lib.TessBaseAPIEnd(h)
        lib.TessBaseAPIDelete(h)
    return words, grid
