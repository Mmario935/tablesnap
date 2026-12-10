"""Remove the white tile/background around the TableSnap logo, keep the table, brackets and magnifier.

    python3 tools/cutout_logo.py original.jpeg data/icons/tablesnap.png && python3 tools/make_icons.py
"""
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

src, out = sys.argv[1], sys.argv[2]
im = Image.open(src).convert('RGB')
a = np.asarray(im).astype(np.float32)
L = a @ np.array([0.299, 0.587, 0.114], np.float32)
sat = a.max(2) - a.min(2)
ink = (L < 170) | (sat > 60)

m = Image.fromarray(np.where(ink, 255, 0).astype(np.uint8)).copy()
ImageDraw.floodfill(m, (0, 0), 128, thresh=0)
mm = np.asarray(m)
outside = mm == 128
hard = ~outside                                   # ink + enclosed areas (table cells, lens)

near = np.asarray(Image.fromarray((hard * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))) > 0
BG = 250.0
alpha = np.zeros(L.shape, np.float32)
alpha[hard] = 1.0
edge = near & outside
# soft edges: colour of the stroke next to it, coverage from how far the pixel is from the background
core = np.where(hard[..., None], a, 255.0).astype(np.uint8)
core_rgb = np.dstack([np.asarray(Image.fromarray(core[..., c]).filter(ImageFilter.MinFilter(5))) for c in range(3)]).astype(np.float32)
core_L = core_rgb @ np.array([0.299, 0.587, 0.114], np.float32)
alpha[edge] = np.clip((BG - L[edge]) / np.maximum(BG - core_L[edge], 1.0), 0, 1)
rgb = a.copy()
rgb[edge] = core_rgb[edge]

rgba = np.dstack([rgb, alpha * 255]).astype(np.uint8)
img = Image.fromarray(rgba, 'RGBA')
x0, y0, x1, y1 = img.getbbox()
side = int(max(x1 - x0, y1 - y0) * 1.04)
canvas = Image.new('RGBA', (side, side), (0, 0, 0, 0))
canvas.paste(img.crop((x0, y0, x1, y1)), ((side - (x1 - x0)) // 2, (side - (y1 - y0)) // 2))
canvas.save(out)
print('bbox', (x0, y0, x1, y1), 'size', canvas.size)
