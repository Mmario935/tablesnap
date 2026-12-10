"""Accuracy benchmark: synthetic screenshots of tables (known content) plus optional real screenshots.

    python3 tools/bench.py                       # 60 synthetic tables (Excel-like, PDF, dark mode, plain...)
    python3 tools/bench.py -n 0 --real cases.json  # real screenshots: [{"image": "a.png", "table": [[...], ...]}]
    python3 tools/bench.py --seed 11 -v          # another random set, showing every wrong cell

Scores: exact cells, numeric cells and tables with the right shape (rows x columns).
"""
import argparse
import json
import random
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tablesnap import image_to_table  # noqa: E402
from tablesnap.table import NUMERIC  # noqa: E402

FONTS = {
    'carlito': ('/usr/share/fonts/google-carlito-fonts/Carlito-Regular.ttf',
                '/usr/share/fonts/google-carlito-fonts/Carlito-Bold.ttf'),
    'dejavu': ('/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf',
               '/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf'),
    'cantarell': ('/usr/share/fonts/abattis-cantarell-fonts/Cantarell-Regular.otf',
                  '/usr/share/fonts/abattis-cantarell-fonts/Cantarell-Bold.otf'),
}
NAMES = ['María', 'José', 'Andrés', 'Lucía', 'Martín', 'Sofía', 'Ramón', 'Inés', 'Tomás', 'Begoña', 'Joaquín',
         'Ana', 'Luis', 'Peña', 'Núñez', 'Ibáñez', 'Gómez', 'Pérez', 'Muñoz', 'Rodríguez', 'Valdés', 'Castro']
CITIES = ['Santiago', 'Valparaíso', 'Concepción', 'Temuco', 'Ñuñoa', 'Viña del Mar', 'Puerto Montt', 'La Serena']
MONTHS = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre']
STYLES = {   # header fill, header text, row stripe, grid line, background, text
    'excel_green': ((112, 173, 71), (255, 255, 255), (226, 239, 218), (212, 212, 212), (255, 255, 255), (0, 0, 0)),
    'excel_orange': ((244, 176, 132), (0, 0, 0), (221, 235, 247), (212, 212, 212), (255, 255, 255), (0, 0, 0)),
    'excel_blue': ((68, 114, 196), (255, 255, 255), (217, 225, 242), (180, 198, 231), (255, 255, 255), (0, 0, 0)),
    'pdf_grid': ((255, 255, 255), (0, 0, 0), None, (0, 0, 0), (255, 255, 255), (0, 0, 0)),
    'plain': ((255, 255, 255), (40, 40, 40), None, None, (255, 255, 255), (40, 40, 40)),
    'zebra': ((245, 245, 245), (30, 30, 30), (240, 240, 240), None, (255, 255, 255), (30, 30, 30)),
    'dark': ((45, 45, 48), (230, 230, 230), (37, 37, 40), (70, 70, 74), (30, 30, 30), (220, 220, 220)),
}


def column(kind, rng, n):
    if kind == 'name':
        return 'Nombre', [f'{rng.choice(NAMES)} {rng.choice(NAMES)}' for _ in range(n)]
    if kind == 'city':
        return 'Ciudad', [rng.choice(CITIES) for _ in range(n)]
    if kind == 'month':
        return 'Mes', [rng.choice(MONTHS) for _ in range(n)]
    if kind == 'int':
        return 'Unidades', [str(rng.randint(0, 10 ** rng.randint(1, 6))) for _ in range(n)]
    if kind == 'thousands':
        return 'Monto', [f'{rng.randint(1000, 9999999):,}'.replace(',', '.') for _ in range(n)]
    if kind == 'money':
        return 'Total', [f'${rng.uniform(1, 99999):,.2f}' for _ in range(n)]
    if kind == 'decimal':
        return 'Promedio', [f'{rng.uniform(0, 100):.1f}' for _ in range(n)]
    if kind == 'percent':
        return '% Var', [f'{rng.uniform(-50, 50):.1f}%' for _ in range(n)]
    if kind == 'date':
        return 'Fecha', [f'{rng.randint(1, 28):02d}-{rng.randint(1, 12):02d}-{rng.randint(2015, 2026)}' for _ in range(n)]
    if kind == 'code':
        return 'Código', [f'{rng.choice("ABCDEFGHJKLMNPRSTUVWXYZ")}{rng.choice("ABCDEFGHJKLMNPRSTUVWXYZ")}-{rng.randint(100, 9999)}'
                          for _ in range(n)]
    raise ValueError(kind)


def render(table, style, font, size, rng):
    head_fill, head_text, stripe, line, bg, text = STYLES[style]
    reg, bold = (ImageFont.truetype(f, size) for f in FONTS[font])
    pad_x, row_h = int(size * 0.6), int(size * 1.6)
    widths = [max(int(bold.getlength(c) if i == 0 else reg.getlength(c)) for i, c in enumerate(col)) + 2 * pad_x + 6
              for col in zip(*table)]
    W, H = sum(widths) + 2, row_h * len(table) + 2
    img = Image.new('RGB', (W, H), bg)
    d = ImageDraw.Draw(img)
    numeric = [all(NUMERIC.match(c) or c.endswith('%') for c in col[1:]) for col in zip(*table)]
    for i, row in enumerate(table):
        y = 1 + i * row_h
        fill = head_fill if i == 0 else (stripe if stripe and i % 2 == 0 else bg)
        d.rectangle([0, y, W, y + row_h], fill=fill)
        x = 1
        for j, cell in enumerate(row):
            f = bold if i == 0 else reg
            tw = f.getlength(cell)
            tx = x + widths[j] - pad_x - tw if numeric[j] and i > 0 else x + pad_x
            d.text((tx, y + row_h / 2), cell, fill=head_text if i == 0 else text, font=f, anchor='lm')
            x += widths[j]
    if line:
        x = 0
        for w in widths:
            d.line([x, 0, x, H], fill=line)
            x += w
        d.line([W - 1, 0, W - 1, H], fill=line)
        for i in range(len(table) + 1):
            d.line([0, i * row_h, W, i * row_h], fill=line)
    return img


def synthetic_cases(n=24, seed=7):
    rng = random.Random(seed)
    kinds = ['name', 'city', 'month', 'int', 'thousands', 'money', 'decimal', 'percent', 'date', 'code']
    cases = []
    for k in range(n):
        style = list(STYLES)[k % len(STYLES)]
        font = list(FONTS)[k % len(FONTS)]
        size = rng.choice([12, 13, 14, 15, 16])
        cols = rng.sample(kinds, rng.randint(3, 5))
        nrows = rng.randint(5, 10)
        heads, data = zip(*(column(c, rng, nrows) for c in cols))
        table = [list(heads)] + [list(r) for r in zip(*data)]
        cases.append({'name': f'{style}/{font}/{size}px', 'image': render(table, style, font, size, rng), 'table': table})
    return cases


def score(got, want):
    cells = sum(len(r) for r in want)
    ok = num = num_ok = 0
    wrong = []
    for i, row in enumerate(want):
        for j, cell in enumerate(row):
            g = got[i][j] if i < len(got) and j < len(got[i]) else None
            if g == cell:
                ok += 1
            else:
                wrong.append((cell, g))
            if i and NUMERIC.match(cell):
                num += 1
                num_ok += g == cell
    shape = len(got) == len(want) and all(len(g) == len(w) for g, w in zip(got, want))
    return ok, cells, num_ok, num, shape, wrong


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--real', help='JSON list of {"image": path, "table": [[...]]}')
    p.add_argument('--lang', default=None)
    p.add_argument('-v', action='store_true')
    p.add_argument('-n', type=int, default=60, help='number of synthetic tables (default 60)')
    p.add_argument('--seed', type=int, default=7, help='random seed of the synthetic tables')
    p.add_argument('--save', help='folder to save the synthetic images')
    a = p.parse_args()
    lang = a.lang
    if lang is None:
        from tablesnap.ocr import default_language
        lang = default_language()
    cases = synthetic_cases(a.n, a.seed)
    if a.save:
        Path(a.save).mkdir(parents=True, exist_ok=True)
        for k, c in enumerate(cases):
            c['image'].save(Path(a.save) / f'{k:02d}.png')
    if a.real:
        for c in json.loads(Path(a.real).read_text()):
            cases.append({'name': Path(c['image']).name, 'image': Image.open(c['image']), 'table': c['table']})
    tot = [0] * 5
    t0 = time.time()
    for c in cases:
        got = image_to_table(c['image'], lang=lang)
        ok, cells, num_ok, num, shape, wrong = score(got, c['table'])
        for k, v in enumerate((ok, cells, num_ok, num, shape)):
            tot[k] += v
        print(f'{c["name"]:<32} cells {ok:>3}/{cells:<3} numbers {num_ok:>3}/{num:<3} shape {"ok" if shape else "WRONG"}')
        if a.v and wrong:
            print('      ' + '; '.join(f'{w!r}->{g!r}' for w, g in wrong[:12]))
    print(f'\nTOTAL cells {tot[0]}/{tot[1]} ({100 * tot[0] / tot[1]:.1f}%)  numbers {tot[2]}/{tot[3]} '
          f'({100 * tot[2] / max(1, tot[3]):.1f}%)  shape {tot[4]}/{len(cases)}  lang={lang}  {time.time() - t0:.1f}s')


if __name__ == '__main__':
    main()
