#!/usr/bin/env python3
"""Move existing footprints to the nearest copper-free spot (pads and holes of the other parts are the obstacles, tracks are ignored: route afterwards).

    python3 tools/move_parts_free.py <board.kicad_pcb> REF,REF,... [--gap 0.35] [--maxd 10]

Two-pad 0603-class parts (pads at (0, +-0.825) in the footprint, 0.8 x 0.95, rotation 0 / 180 or pad angles 90 / 270): only the `(at x y ...)` of the footprint changes. The parts to move are
taken out of the obstacle map first, then placed one after the other (each placed part becomes an obstacle). Prints the old and new positions.
"""
import math
import re
import sys

import numpy as np

RES = 0.05
a = sys.argv[1:]
board, refs = a[0], a[1].split(",")
gap = float(a[a.index("--gap") + 1]) if "--gap" in a else 0.35
maxd = float(a[a.index("--maxd") + 1]) if "--maxd" in a else 10.0
t = open(board).read()
num = r"[\d.eE+-]+"
blocks = {}
for m in re.finditer(r"\n\t\(footprint ", t):
    i = m.start() + 1
    j = t.find("\n\t(footprint ", i)
    b = t[i:j if j > 0 else len(t)]
    blocks[re.search(r'\(property "Reference" "([^"]+)"', b).group(1)] = (i, j if j > 0 else len(t), b)
pads = []
for r, (i, j, b) in blocks.items():
    mm = re.search(r"\n\t\t\(at (%s) (%s)(?: (%s))?\)" % (num, num, num), b)
    fx, fy, fa = float(mm.group(1)), float(mm.group(2)), float(mm.group(3) or 0)
    c, s_ = math.cos(math.radians(fa)), math.sin(math.radians(fa))
    for p in re.finditer(r'\(pad "([^"]*)" (\w+) (\w+)\s*\(at (%s) (%s)(?: (%s))?\)\s*\(size (%s) (%s)\)(.*?)\n\t\t\)' % (num, num, num, num, num), b, re.S):
        px, py, pa = float(p.group(4)), float(p.group(5)), float(p.group(6) or 0)
        w, h = float(p.group(7)), float(p.group(8))
        if round(pa) % 180 == 90:
            w, h = h, w
        dr = re.search(r"\(drill (?:oval )?(%s)" % num, p.group(9))
        pads.append((r, fx + px * c + py * s_, fy - px * s_ + py * c, w, h, float(dr.group(1)) if dr else 0.0))
xs = [float(v) for v in re.findall(r'\(gr_rect\s*\(start (%s) %s\)' % (num, num), t)] + [float(v) for v in re.findall(r'\(gr_rect\s*\(start %s %s\)\s*\(end (%s) %s\)' % (num, num, num, num), t)]
X0, Y0, X1, Y1 = 0, 0, 260, 200
nx, ny = int((X1 - X0) / RES), int((Y1 - Y0) / RES)
occ = np.zeros((ny, nx), bool)


def box(cx, cy, w, h):
    x0, x1 = int((cx - w / 2 - X0) / RES), int((cx + w / 2 - X0) / RES) + 1
    y0, y1 = int((cy - h / 2 - Y0) / RES), int((cy + h / 2 - Y0) / RES) + 1
    occ[max(y0, 0):y1, max(x0, 0):x1] = True


for r, x, y, w, h, d in pads:
    if r in refs:
        continue
    box(x, y, w + 2 * gap, h + 2 * gap)
    if d:
        box(x, y, d + 0.5 + 2 * gap, d + 0.5 + 2 * gap)
edge = re.findall(r'\(gr_(?:line|rect)\s*\(start (%s) (%s)\)\s*\(end (%s) (%s)\)[^\n]*"Edge.Cuts"' % (num, num, num, num), t)
for x0, y0, x1, y1 in edge:
    x0, y0, x1, y1 = map(float, (x0, y0, x1, y1))
    k = max(int(math.hypot(x1 - x0, y1 - y0) / RES), 1)
    for q in range(k + 1):
        box(x0 + (x1 - x0) * q / k, y0 + (y1 - y0) * q / k, 1.6, 1.6)
out = t
for r in refs:
    i, j, b = blocks[r]
    mm = re.search(r"\n\t\t\(at (%s) (%s)((?: %s)?)\)" % (num, num, num), b)
    fx, fy, rest = float(mm.group(1)), float(mm.group(2)), mm.group(3)
    ys_, xs_ = np.mgrid[int((fy - maxd - Y0) / RES):int((fy + maxd - Y0) / RES), int((fx - maxd - X0) / RES):int((fx + maxd - X0) / RES)]
    cand = sorted(zip(ys_.ravel(), xs_.ravel()), key=lambda c: (c[1] * RES + X0 - fx) ** 2 + (c[0] * RES + Y0 - fy) ** 2)
    best = None
    for cy_i, cx_i in cand[::2]:
        cx, cy = cx_i * RES + X0, cy_i * RES + Y0
        ok = True
        for s in (-0.825, 0.825):
            x0, x1 = int((cx - 0.475 - X0) / RES), int((cx + 0.475 - X0) / RES) + 1
            y0, y1 = int((cy + s - 0.4 - Y0) / RES), int((cy + s + 0.4 - Y0) / RES) + 1
            if occ[y0:y1, x0:x1].any():
                ok = False
                break
        if ok:
            best = (cx, cy)
            break
    if not best:
        print(r, "no free spot"); continue
    cx, cy = round(best[0], 3), round(best[1], 3)
    for s in (-0.825, 0.825):
        box(cx, cy + s, 0.95 + 2 * gap, 0.8 + 2 * gap)
    nb = b.replace(mm.group(0), "\n\t\t(at %s %s%s)" % (cx, cy, rest), 1)
    out = out.replace(b, nb, 1)
    print("%s: (%.2f, %.2f) -> (%.2f, %.2f), %.2f mm" % (r, fx, fy, cx, cy, math.hypot(cx - fx, cy - fy)))
open(board, "w").write(out)
