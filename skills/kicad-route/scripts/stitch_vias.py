#!/usr/bin/env python3
"""Stitching vias: add plenty of vias of the pour nets where nothing else is, after the pours were added (planes after routing).

    python3 tools/stitch_vias.py <board.kicad_pcb> [out.kicad_pcb] [--pitch 4] [--via 0.6:0.3] [--clear 0.3] [--edge 1.0] [--nets GND,GNDS] [--kicad-cli path]

For every net that has zones on two or more layers (GND on In1 / In2, GNDS on F.Cu / B.Cu): vias on a grid (pitch mm; the second net is shifted by half a pitch) where
  * the via centre lies in the filled copper of that net on at least two layers (fills from `kicad-cli pcb drc --refill-zones --save-board` on a temporary copy),
  * no pad, track, via or hole of ANY net is nearer than --clear (same-net copper: 0.1) to the via's copper on any of the four layers, and the board edge is --edge away.
A spot is searched within +-pitch/2 of the grid point. Through vias (F.Cu to B.Cu) join the zones of one net and cut a clearance hole in the pours of the other net: that is why only
free places are used and the two nets are interleaved. Prints how many vias each net got.
"""
import math
import os
import re
import subprocess
import sys
import tempfile
import uuid

import numpy as np
from PIL import Image, ImageDraw

a = sys.argv[1:]
board = a[0]
out = a[1] if len(a) > 1 and not a[1].startswith("--") else board
opt = lambda k, d: a[a.index(k) + 1] if k in a else d
PITCH = float(opt("--pitch", 4.0))
VD, VH = [float(v) for v in opt("--via", "0.6:0.3").split(":")]
CL = float(opt("--clear", 0.3))
EDGE = float(opt("--edge", 1.0))
CLI = opt("--kicad-cli", os.environ.get("KICAD_CLI", "kicad-cli"))
RES = 0.1
t = open(board).read()
num = r"[\d.eE+-]+"

# nets with zones on >= 2 layers
zl = {}
for m in re.finditer(r'\n\t\(zone\s*\n?\s*\(net "([^"]*)"\)\s*\(layer "([^"]+)"\)', t):
    zl.setdefault(m.group(1), set()).add(m.group(2))
nets = opt("--nets", None)
nets = nets.split(",") if nets else sorted(n for n, ls in zl.items() if len(ls) >= 2)
if not nets:
    sys.exit("no net with zones on two layers")

# filled copper from a refilled temporary copy
tmpd = tempfile.mkdtemp()
tb = os.path.join(tmpd, "f.kicad_pcb")
open(tb, "w").write(t)
for ext in (".kicad_pro", ".kicad_dru"):
    src = os.path.splitext(board)[0] + ext
    if os.path.exists(src):
        open(os.path.join(tmpd, "f" + ext), "w").write(open(src).read())
subprocess.run([CLI, "pcb", "drc", "--refill-zones", "--save-board", "-o", os.path.join(tmpd, "d.rpt"), tb], capture_output=True)
ft = open(tb).read()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pcbtext as gnd_pour  # noqa: E402
bx0, by0, bx1, by1 = gnd_pour.edge_bbox(t)
ex, ey = [bx0, bx1], [by0, by1]
CORNER = float(opt("--corner", 6.0))      # radius of the outline's rounded corners (the corners are cut off by this much)
X0, X1, Y0, Y1 = min(ex) - 1, max(ex) + 1, min(ey) - 1, max(ey) + 1
nx, ny = int((X1 - X0) / RES) + 1, int((Y1 - Y0) / RES) + 1
LAYERS = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
obst = {n: np.zeros((ny, nx), bool) for n in nets}   # per via net: forbidden centres


def disk(m, cx, cy, r):
    x0, x1 = int((cx - r - X0) / RES), int((cx + r - X0) / RES) + 1
    y0, y1 = int((cy - r - Y0) / RES), int((cy + r - Y0) / RES) + 1
    ya, xa = max(y0, 0), max(x0, 0)
    yy, xx = np.mgrid[ya:min(y1, ny), xa:min(x1, nx)]
    m[ya:min(y1, ny), xa:min(x1, nx)] |= ((xx * RES + X0 - cx) ** 2 + (yy * RES + Y0 - cy) ** 2) <= r * r


def box(m, cx, cy, hw, hh):
    x0, x1 = int((cx - hw - X0) / RES), int((cx + hw - X0) / RES) + 1
    y0, y1 = int((cy - hh - Y0) / RES), int((cy + hh - Y0) / RES) + 1
    m[max(y0, 0):min(y1, ny), max(x0, 0):min(x1, nx)] = True


def add_item(kind, net, geom):
    for n in nets:
        c = 0.1 if net == n else CL
        m = obst[n]
        if kind == "box":
            cx, cy, hw, hh = geom
            box(m, cx, cy, hw + c + VD / 2, hh + c + VD / 2)
        elif kind == "disk":
            cx, cy, r = geom
            disk(m, cx, cy, r + c + VD / 2)
        elif kind == "seg":
            x0, y0, x1, y1, w = geom
            k = max(int(math.hypot(x1 - x0, y1 - y0) / (RES / 2)), 1)
            for i in range(k + 1):
                disk(m, x0 + (x1 - x0) * i / k, y0 + (y1 - y0) * i / k, w / 2 + c + VD / 2)


for m in re.finditer(r"\n\t\(footprint ", t):
    i = m.start() + 1
    j = t.find("\n\t(footprint ", i)
    b = t[i:j if j > 0 else len(t)]
    mm = re.search(r"\n\t\t\(at (%s) (%s)(?: (%s))?\)" % (num, num, num), b)
    fx, fy, fa = float(mm.group(1)), float(mm.group(2)), float(mm.group(3) or 0)
    c_, s_ = math.cos(math.radians(fa)), math.sin(math.radians(fa))
    for p in re.finditer(r'\(pad "([^"]*)" (\w+) (\w+)\s*\(at (%s) (%s)(?: (%s))?\)\s*\(size (%s) (%s)\)(.*?)\n\t\t\)' % (num, num, num, num, num), b, re.S):
        px, py, pa = float(p.group(4)), float(p.group(5)), float(p.group(6) or 0)
        w, h = float(p.group(7)), float(p.group(8))
        if round(pa) % 180 == 90:
            w, h = h, w
        nm = re.search(r'\(net "([^"]*)"\)', p.group(9))
        dr = re.search(r"\(drill (?:oval )?(%s)" % num, p.group(9))
        cx, cy = fx + px * c_ + py * s_, fy - px * s_ + py * c_
        add_item("box", nm.group(1) if nm else "", (cx, cy, w / 2, h / 2))
        if dr:
            add_item("disk", "", (cx, cy, float(dr.group(1)) / 2 + 0.25))
for m in re.finditer(r'\n\t\(segment\s*\(start (%s) (%s)\)\s*\(end (%s) (%s)\)\s*\(width (%s)\)\s*\(layer "[^"]+"\)\s*\(net "([^"]*)"\)' % (num, num, num, num, num), t):
    g = [float(v) for v in m.groups()[:5]]
    add_item("seg", m.group(6), tuple(g))
for m in re.finditer(r'\n\t\(via\s*(?:\(blind[^)]*\)\s*)?\(at (%s) (%s)\)\s*\(size (%s)\).*?\(net "([^"]*)"\)' % (num, num, num), t, re.S):
    add_item("disk", m.group(4), (float(m.group(1)), float(m.group(2)), float(m.group(3)) / 2))
yy, xx = np.mgrid[0:ny, 0:nx]
gx, gy = xx * RES + X0, yy * RES + Y0
edge = (gx < min(ex) + EDGE + VD / 2) | (gx > max(ex) - EDGE - VD / 2) | (gy < min(ey) + EDGE + VD / 2) | (gy > max(ey) - EDGE - VD / 2)
ix0, ix1, iy0, iy1 = min(ex) + EDGE + VD / 2, max(ex) - EDGE - VD / 2, min(ey) + EDGE + VD / 2, max(ey) - EDGE - VD / 2
corner = np.zeros((ny, nx), bool)
for cxc, cyc, sx, sy in ((min(ex) + CORNER, min(ey) + CORNER, -1, -1), (max(ex) - CORNER, min(ey) + CORNER, 1, -1), (min(ex) + CORNER, max(ey) - CORNER, -1, 1), (max(ex) - CORNER, max(ey) - CORNER, 1, 1)):
    outside = ((gx - cxc) * sx > 0) & ((gy - cyc) * sy > 0)
    corner |= outside & (np.hypot(gx - cxc, gy - cyc) > CORNER - EDGE - VD / 2)
for n in nets:
    obst[n] |= edge | corner


def fills(net):
    res = {}
    for m in re.finditer(r'\(zone\b.*?\n\t\)\n', ft, re.S):
        z = m.group(0)
        if re.search(r'\(net "%s"\)' % re.escape(net), z) is None:
            continue
        for f in re.finditer(r'\(filled_polygon\s*\(layer "([^"]+)"\)\s*\(pts(.*?)\)\s*\)', z, re.S):
            pts = [(float(x), float(y)) for x, y in re.findall(r"\(xy (%s) (%s)\)" % (num, num), f.group(2))]
            res.setdefault(f.group(1), []).append(pts)
    return res


added = []
for k, n in enumerate(nets):
    fl = fills(n)
    layers = [l for l in LAYERS if l in fl]
    if len(layers) < 2:
        print(n, "has fill on", layers, ": skipped")
        continue
    masks = []
    for l in layers:
        im = Image.new("1", (nx, ny), 0)
        d = ImageDraw.Draw(im)
        for pts in fl[l]:
            if len(pts) >= 3:
                d.polygon([((x - X0) / RES, (y - Y0) / RES) for x, y in pts], fill=1)
        masks.append(np.array(im, bool))
    ok = ~obst[n]
    for mk in masks:
        ok &= mk
    bad = ~ok
    cnt = 0
    off = PITCH / 2 * k
    gxs = np.arange(min(ex) + PITCH / 2 + off % PITCH, max(ex), PITCH)
    gys = np.arange(min(ey) + PITCH / 2 + off % PITCH, max(ey), PITCH)
    for gxc in gxs:
        for gyc in gys:
            best = None
            r = int(PITCH / 2 / RES)
            ix, iy = int((gxc - X0) / RES), int((gyc - Y0) / RES)
            sub = ~bad[max(iy - r, 0):iy + r + 1, max(ix - r, 0):ix + r + 1]
            if not sub.any():
                continue
            ys_, xs_ = np.nonzero(sub)
            d2 = (ys_ + max(iy - r, 0) - iy) ** 2 + (xs_ + max(ix - r, 0) - ix) ** 2
            q = int(np.argmin(d2))
            cy = (ys_[q] + max(iy - r, 0)) * RES + Y0
            cx = (xs_[q] + max(ix - r, 0)) * RES + X0
            added.append((n, round(cx, 3), round(cy, 3)))
            disk(bad, cx, cy, VD + CL)                   # keep the next via of this net away from it
            for n2 in nets:
                if n2 != n:
                    disk(obst[n2], cx, cy, VD / 2 + CL + VD / 2)
            cnt += 1
    print("%s: %d stitching vias on %s" % (n, cnt, "/".join(layers)))
uu = {}
for n, x, y in added:
    uu[str(uuid.uuid4())] = (n, x, y)
add = "".join('\n\t(via\n\t\t(at %s %s)\n\t\t(size %g)\n\t\t(drill %g)\n\t\t(layers "F.Cu" "B.Cu")\n\t\t(net "%s")\n\t\t(uuid "%s")\n\t)' % (x, y, VD, VH, n, u) for u, (n, x, y) in uu.items())
j = t.rindex(")")
text = t[:j].rstrip("\n") + add + "\n)\n"
# DRC of the result: a stitching via that takes part in a clearance / hole / dangling / short violation is removed again (up to 3 rounds)
import json
BAD = {"via_dangling", "clearance", "hole_clearance", "hole_to_hole", "copper_edge_clearance", "shorting_items", "solder_mask_bridge", "annular_width"}
for rnd in range(3):
    open(tb, "w").write(text)
    subprocess.run([CLI, "pcb", "drc", "--refill-zones", "--format", "json", "-o", os.path.join(tmpd, "d.json"), tb], capture_output=True)
    d = json.load(open(os.path.join(tmpd, "d.json")))
    drop = {i["uuid"] for v in d["violations"] if v["type"] in BAD for i in v["items"] if i["uuid"] in uu}
    print("round", rnd, "stitching vias in violations:", len(drop))
    if not drop:
        break
    for u in drop:
        text = re.sub(r'\n\t\(via\n(?:(?!\n\t\)).)*?\(uuid "%s"\)\n\t\)' % u, "", text, count=1, flags=re.S)
        uu.pop(u)
open(out, "w").write(text)
print("total", len(uu), "->", out)
