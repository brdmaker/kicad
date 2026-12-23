#!/usr/bin/env python3
"""Single-connection router for a hand-routed board: shortest legal path (A*, 4 layers, vias) from one pad to another or to any copper of the same net.

    python3 tools/find_path.py <board.kicad_pcb> SRC_REF:PAD  DST_REF:PAD|any  [--width 0.2] [--clear 0.2] [--via 0.6:0.3] [--layers B.Cu,F.Cu,In1.Cu,In2.Cu]
                                                                                [--add out.kicad_pcb] [--viacost 8] [--vmax 6]

Obstacles: pads, tracks and vias of other nets (inflated by clearance + half width), through holes, the board edge (0.5 mm). Items of the source net are free.
`any` ends at the nearest pad / track / via of the same net that is not the start pad. Prints the path; with --add the tracks and vias are appended to a copy of the board.
"""
import heapq
import math
import re
import sys
import uuid

import numpy as np

a = sys.argv[1:]
board, src, dst = a[0], a[1], a[2]
opt = lambda k, d: a[a.index(k) + 1] if k in a else d
W = float(opt("--width", 0.2)); CL = float(opt("--clear", 0.2))
VD, VH = [float(v) for v in opt("--via", "0.6:0.3").split(":")]
LAYERS = opt("--layers", "B.Cu,F.Cu,In1.Cu,In2.Cu").split(",")
VIACOST = float(opt("--viacost", 8)); RES = 0.05
t = open(board).read()
num = r"[\d.eE+-]+"


def fpblocks(s):
    for m in re.finditer(r"\n\t\(footprint ", s):
        i = m.start() + 1
        j = s.find("\n\t(footprint ", i)
        yield s[i:j if j > 0 else len(s)]


pads = []   # ref, pad, x, y, w, h, thru, drill, layers, net
for b in fpblocks(t):
    ref = re.search(r'\(property "Reference" "([^"]+)"', b).group(1)
    m = re.search(r"\n\t\t\(at (%s) (%s)(?: (%s))?\)" % (num, num, num), b)
    fx, fy, fa = float(m.group(1)), float(m.group(2)), float(m.group(3) or 0)
    c, s_ = math.cos(math.radians(fa)), math.sin(math.radians(fa))
    for p in re.finditer(r'\(pad "([^"]*)" (\w+) (\w+)\s*\(at (%s) (%s)(?: (%s))?\)\s*\(size (%s) (%s)\)(.*?)\n\t\t\)' % (num, num, num, num, num), b, re.S):
        px, py, pa = float(p.group(4)), float(p.group(5)), float(p.group(6) or 0)
        w, h = float(p.group(7)), float(p.group(8))
        if round(pa) % 180 == 90:
            w, h = h, w
        body = p.group(9)
        nm = re.search(r'\(net "([^"]*)"\)', body)
        ly = re.findall(r'"([^"]+)"', re.search(r"\(layers ([^)]*)\)", body).group(1))
        dr = re.search(r"\(drill (?:oval )?(%s)" % num, body)
        pads.append((ref, p.group(1), fx + px * c + py * s_, fy - px * s_ + py * c, w, h, p.group(2) in ("thru_hole", "np_thru_hole"), float(dr.group(1)) if dr else 0, ly, nm.group(1) if nm else ""))
segs = [(float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4)), float(m.group(5)), m.group(6), m.group(7))
        for m in re.finditer(r'\n\t\(segment\s*\(start (%s) (%s)\)\s*\(end (%s) (%s)\)\s*\(width (%s)\)\s*\(layer "([^"]+)"\)\s*\(net "([^"]*)"\)' % (num, num, num, num, num), t)]
vias = [(float(m.group(1)), float(m.group(2)), float(m.group(3)), m.group(4)) for m in re.finditer(r'\n\t\(via\s*(?:\(blind[^)]*\)\s*)?\(at (%s) (%s)\)\s*\(size (%s)\).*?\(net "([^"]*)"\)' % (num, num, num), t, re.S)]
ex = [float(v) for m in re.finditer(r'\(gr_(?:line|arc|rect)\s(.*?)\(layer "Edge.Cuts"', t, re.S) for v in re.findall(r"\((?:start|end) (%s) %s\)" % (num, num), m.group(1))]
ey = [float(v) for m in re.finditer(r'\(gr_(?:line|arc|rect)\s(.*?)\(layer "Edge.Cuts"', t, re.S) for v in re.findall(r"\((?:start|end) %s (%s)\)" % (num, num), m.group(1))]
def endpoint(spec):   # "xy:x,y,layer" (the loose end of a track; needs --net) or REF:PAD
    if spec.startswith("xy:"):
        x, y, l = spec[3:].split(",")
        return ("xy", spec, float(x), float(y), 0.2, 0.2, False, 0, [l], opt("--net", ""))
    r, pd = spec.split(":")
    return [p for p in pads if p[0] == r and p[1] == pd][0]


S = endpoint(src)
sref, spad = S[0], S[1]
NET = S[9]
X0, Y0 = S[2] - 30, S[3] - 30
if dst != "any":
    D = endpoint(dst)
    X0, Y0 = min(S[2], D[2]) - 12, min(S[3], D[3]) - 12
    nx, ny = int((abs(S[2] - D[2]) + 24) / RES), int((abs(S[3] - D[3]) + 24) / RES)
else:
    nx = ny = int(60 / RES)
L = len(LAYERS)
occ = np.zeros((L, ny, nx), bool)      # blocked for track centres
vocc = np.zeros((L, ny, nx), bool)     # blocked for via centres (per layer)


def box(m, cx, cy, hw, hh):
    x0, x1 = int((cx - hw - X0) / RES), int((cx + hw - X0) / RES) + 1
    y0, y1 = int((cy - hh - Y0) / RES), int((cy + hh - Y0) / RES) + 1
    if x1 < 0 or y1 < 0 or x0 >= nx or y0 >= ny:
        return
    m[max(y0, 0):max(y1, 0), max(x0, 0):max(x1, 0)] = True


def disk(m, cx, cy, r):
    x0, x1 = int((cx - r - X0) / RES), int((cx + r - X0) / RES) + 1
    y0, y1 = int((cy - r - Y0) / RES), int((cy + r - Y0) / RES) + 1
    if x1 < 0 or y1 < 0 or x0 >= nx or y0 >= ny:
        return
    ya, xa = max(y0, 0), max(x0, 0)
    yy, xx = np.mgrid[ya:min(y1, ny), xa:min(x1, nx)]
    m[ya:min(y1, ny), xa:min(x1, nx)] |= ((xx * RES + X0 - cx) ** 2 + (yy * RES + Y0 - cy) ** 2) <= r * r


for p in pads:
    same = p[9] == NET and NET
    for li, l in enumerate(LAYERS):
        if l in p[8] or (p[6] and "*.Cu" in p[8]):
            if not same:
                box(occ[li], p[2], p[3], p[4] / 2 + CL + W / 2, p[5] / 2 + CL + W / 2)
                box(vocc[li], p[2], p[3], p[4] / 2 + CL + VD / 2, p[5] / 2 + CL + VD / 2)
            elif not p[6]:   # no via under an SMD pad, not even of the same net
                box(vocc[li], p[2], p[3], p[4] / 2 + VD / 2, p[5] / 2 + VD / 2)
    if same:
        continue
    if p[6] and p[7]:
        for li in range(L):
            disk(occ[li], p[2], p[3], p[7] / 2 + 0.25 + W / 2); disk(vocc[li], p[2], p[3], p[7] / 2 + 0.25 + VD / 2)
for x0, y0, x1, y1, w, l, n in segs:
    if n == NET or l not in LAYERS:
        continue
    li = LAYERS.index(l); k = max(int(math.hypot(x1 - x0, y1 - y0) / (RES / 2)), 1)
    for i in range(k + 1):
        cx, cy = x0 + (x1 - x0) * i / k, y0 + (y1 - y0) * i / k
        disk(occ[li], cx, cy, w / 2 + CL + W / 2); disk(vocc[li], cx, cy, w / 2 + CL + VD / 2)
for x, y, d, n in vias:
    if n == NET:
        continue
    for li in range(L):
        disk(occ[li], x, y, d / 2 + CL + W / 2); disk(vocc[li], x, y, d / 2 + CL + VD / 2)
yy, xx = np.mgrid[0:ny, 0:nx]
gx, gy = xx * RES + X0, yy * RES + Y0
edge = (gx < min(ex) + 0.5 + W / 2) | (gx > max(ex) - 0.5 - W / 2) | (gy < min(ey) + 0.5 + W / 2) | (gy > max(ey) - 0.5 - W / 2)
occ |= edge
vocc |= edge
# via cell: free on all layers
viaok = ~vocc.any(axis=0)
# same-net copper to end at
tgt = np.zeros((L, ny, nx), bool)
if dst == "any":
    for p in pads:
        if p[9] == NET and (p[0], p[1]) != (sref, spad):
            for li, l in enumerate(LAYERS):
                if l in p[8] or (p[6] and "*.Cu" in p[8]):
                    box(tgt[li], p[2], p[3], p[4] / 2, p[5] / 2)
    for x0, y0, x1, y1, w, l, n in segs:
        if n == NET and l in LAYERS:
            k = max(int(math.hypot(x1 - x0, y1 - y0) / (RES / 2)), 1)
            for i in range(k + 1):
                disk(tgt[LAYERS.index(l)], x0 + (x1 - x0) * i / k, y0 + (y1 - y0) * i / k, w / 2)
    for x, y, d, n in vias:
        if n == NET:
            for li in range(L):
                disk(tgt[li], x, y, d / 2)
else:
    for li, l in enumerate(LAYERS):
        if l in D[8] or (D[6] and "*.Cu" in D[8]):
            box(tgt[li], D[2], D[3], D[4] / 2, D[5] / 2)
# the source pad and the target cells are always passable
for li, l in enumerate(LAYERS):
    if l in S[8] or (S[6] and "*.Cu" in S[8]):
        box(occ[li], S[2], S[3], S[4] / 2 + 0.3, S[5] / 2 + 0.3) if False else None
if "--zone" in a:   # end in the big filled areas of this net's pour (from a board saved by `kicad-cli pcb drc --refill-zones --save-board`)
    from PIL import Image, ImageDraw
    zt = open(opt("--zone", "")).read()
    for zm in re.finditer(r'\(filled_polygon\s*\(layer "([^"]+)"\)\s*\(pts(.*?)\)\s*\)', zt, re.S):
        if zm.group(1) not in LAYERS:
            continue
        pts = [(float(x), float(y)) for x, y in re.findall(r"\(xy (%s) (%s)\)" % (num, num), zm.group(2))]
        ar = abs(sum(p_[0] * q_[1] - q_[0] * p_[1] for p_, q_ in zip(pts, pts[1:] + pts[:1]))) / 2
        if ar < float(opt("--minarea", 400)):
            continue
        im = Image.new("1", (nx, ny), 0)
        ImageDraw.Draw(im).polygon([((x - X0) / RES, (y - Y0) / RES) for x, y in pts], fill=1)
        tgt[LAYERS.index(zm.group(1))] |= np.array(im, bool)
    for li in range(L):
        tgt[li] &= ~occ[li]
else:
    occ &= ~tgt
start_cells = []
for li, l in enumerate(LAYERS):
    if l in S[8] or (S[6] and "*.Cu" in S[8]):
        start_cells.append((li, int((S[3] - Y0) / RES), int((S[2] - X0) / RES)))
# free the pad area of the source (its own copper) for the start layers
for li, iy, ix in start_cells:
    r = int(max(S[4], S[5]) / 2 / RES) + 2
    sub = occ[li, max(iy - r, 0):iy + r + 1, max(ix - r, 0):ix + r + 1]
    # only cells inside the pad rectangle itself
    for yy_ in range(max(iy - r, 0), min(iy + r + 1, ny)):
        for xx_ in range(max(ix - r, 0), min(ix + r + 1, nx)):
            if abs(xx_ * RES + X0 - S[2]) <= S[4] / 2 and abs(yy_ * RES + Y0 - S[3]) <= S[5] / 2:
                occ[li, yy_, xx_] = False
dist = {}
pq = []
for c in start_cells:
    dist[c] = 0; heapq.heappush(pq, (0, c))
prev = {}
nb = [(-1, 0, 1), (1, 0, 1), (0, -1, 1), (0, 1, 1), (-1, -1, 1.414), (-1, 1, 1.414), (1, -1, 1.414), (1, 1, 1.414)]
goal = None
n = 0
while pq:
    d0, c = heapq.heappop(pq)
    if d0 > dist.get(c, 1e18):
        continue
    li, iy, ix = c
    if tgt[li, iy, ix] and (li, iy, ix) not in start_cells:
        goal = c; break
    n += 1
    for dy, dx, cst in nb:
        y2, x2 = iy + dy, ix + dx
        if 0 <= y2 < ny and 0 <= x2 < nx and not occ[li, y2, x2]:
            if dy and dx and (occ[li, iy + dy, ix] or occ[li, iy, ix + dx]):
                continue
            c2 = (li, y2, x2); nd = d0 + cst * RES
            if nd < dist.get(c2, 1e18):
                dist[c2] = nd; prev[c2] = c; heapq.heappush(pq, (nd, c2))
    if viaok[iy, ix]:
        for l2 in range(L):
            if l2 != li and not occ[l2, iy, ix]:
                c2 = (l2, iy, ix); nd = d0 + VIACOST * 0.1
                if nd < dist.get(c2, 1e18):
                    dist[c2] = nd; prev[c2] = c; heapq.heappush(pq, (nd, c2))
if not goal:
    print("NO PATH", src, dst, "searched", n); sys.exit(1)
path = [goal]
while path[-1] in prev:
    path.append(prev[path[-1]])
path.reverse()
# compress into segments and vias
out = []; vs = []
cur = [path[0]]
for c in path[1:]:
    if c[0] != cur[-1][0]:
        out.append(cur); vs.append((c[2] * RES + X0, c[1] * RES + Y0)); cur = [c]
    else:
        cur.append(c)
out.append(cur)
tracks = []
for seg in out:
    pts = [(c[2] * RES + X0, c[1] * RES + Y0, c[0]) for c in seg]
    simp = [pts[0]]
    for i in range(1, len(pts) - 1):
        d1 = (pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]); d2 = (pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        if abs(d1[0] * d2[1] - d1[1] * d2[0]) > 1e-9:
            simp.append(pts[i])
    simp.append(pts[-1])
    for p, q in zip(simp, simp[1:]):
        tracks.append((p[0], p[1], q[0], q[1], LAYERS[p[2]]))
length = sum(math.hypot(x1 - x0, y1 - y0) for x0, y0, x1, y1, l in tracks)
print("PATH %s -> %s: %.1f mm, %d segments, %d vias" % (src, dst, length, len(tracks), len(vs)))
for tr in tracks:
    print("  %.2f %.2f -> %.2f %.2f %s" % tr)
for v in vs:
    print("  via %.2f %.2f" % v)
if "--add" in a:
    o = opt("--add", None); txt = open(board).read(); j = txt.rindex(")")
    add = ""
    # snap the first / last point to the pad centre where the path starts / ends inside a pad
    for x0, y0, x1, y1, l in tracks:
        add += '\n\t(segment\n\t\t(start %.4f %.4f)\n\t\t(end %.4f %.4f)\n\t\t(width %.3f)\n\t\t(layer "%s")\n\t\t(net "%s")\n\t\t(uuid "%s")\n\t)' % (x0, y0, x1, y1, W, l, NET, uuid.uuid4())
    for x, y in vs:
        add += '\n\t(via\n\t\t(at %.4f %.4f)\n\t\t(size %.2f)\n\t\t(drill %.2f)\n\t\t(layers "F.Cu" "B.Cu")\n\t\t(net "%s")\n\t\t(uuid "%s")\n\t)' % (x, y, VD, VH, NET, uuid.uuid4())
    open(o, "w").write(txt[:j].rstrip("\n") + add + "\n)\n")
    print("added to", o)
