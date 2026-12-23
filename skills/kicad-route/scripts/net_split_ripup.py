#!/usr/bin/env python3
"""After a net was split in the schematic (GND -> GND + GNDS) and pcb_sync.py gave the pads their new nets: remove the tracks and vias of the OLD net that only serve pads of the NEW net.

    python3 tools/net_split_ripup.py <board.kicad_pcb> GND GNDS [out.kicad_pcb]

Tracks and vias of net OLD form clusters (joined end to end, or at a via). A cluster that touches a pad of net NEW and no pad of net OLD is removed (the pads stay, for the
router); a cluster that touches both is kept and listed; a cluster that touches no pad (a via to a pour) is kept. Prints the numbers.
"""
import math
import re
import sys

board, OLD, NEW = sys.argv[1:4]
out = sys.argv[4] if len(sys.argv) > 4 else board
t = open(board).read()
num = r"[\d.eE+-]+"
pads = []
for m in re.finditer(r"\n\t\(footprint ", t):
    i = m.start() + 1
    j = t.find("\n\t(footprint ", i)
    b = t[i:j if j > 0 else len(t)]
    mm = re.search(r"\n\t\t\(at (%s) (%s)(?: (%s))?\)" % (num, num, num), b)
    fx, fy, fa = float(mm.group(1)), float(mm.group(2)), float(mm.group(3) or 0)
    c, s_ = math.cos(math.radians(fa)), math.sin(math.radians(fa))
    for p in re.finditer(r'\(pad "([^"]*)" (\w+) (\w+)\s*\(at (%s) (%s)(?: (%s))?\)\s*\(size (%s) (%s)\)(.*?)\n\t\t\)' % (num, num, num, num, num), b, re.S):
        nm = re.search(r'\(net "([^"]*)"\)', p.group(9))
        if not nm or nm.group(1) not in (OLD, NEW):
            continue
        px, py, pa = float(p.group(4)), float(p.group(5)), float(p.group(6) or 0)
        w, h = float(p.group(7)), float(p.group(8))
        if round(pa) % 180 == 90:
            w, h = h, w
        pads.append((fx + px * c + py * s_, fy - px * s_ + py * c, w, h, nm.group(1)))
items = []   # (start, end, text span, [points])
for m in re.finditer(r'\n\t\(segment\s*\(start (%s) (%s)\)\s*\(end (%s) (%s)\).*?\(net "([^"]*)"\).*?\n\t\)' % (num, num, num, num), t, re.S):
    if m.group(5) == OLD:
        items.append((m.start(), m.end(), [(float(m.group(1)), float(m.group(2))), (float(m.group(3)), float(m.group(4)))]))
for m in re.finditer(r'\n\t\(via\s*(?:\(blind[^)]*\)\s*)?\(at (%s) (%s)\).*?\(net "([^"]*)"\).*?\n\t\)' % (num, num), t, re.S):
    if m.group(3) == OLD:
        items.append((m.start(), m.end(), [(float(m.group(1)), float(m.group(2)))]))
parent = list(range(len(items)))


def find(a):
    while parent[a] != a:
        parent[a] = parent[parent[a]]
        a = parent[a]
    return a


pts = {}
for k, (_, _, ps) in enumerate(items):
    for p in ps:
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                key = (round(p[0] / 0.02) + dx, round(p[1] / 0.02) + dy)
                for k2 in pts.get(key, []):
                    if any(math.hypot(p[0] - q[0], p[1] - q[1]) < 0.03 for q in items[k2][2]):
                        parent[find(k)] = find(k2)
    for p in ps:
        pts.setdefault((round(p[0] / 0.02), round(p[1] / 0.02)), []).append(k)
touch = {}
for k, (_, _, ps) in enumerate(items):
    r = find(k)
    for p in ps:
        for px, py, w, h, n in pads:
            if abs(p[0] - px) <= w / 2 + 0.02 and abs(p[1] - py) <= h / 2 + 0.02:
                touch.setdefault(r, set()).add(n)
rm = set(); both = 0
for r in set(find(k) for k in range(len(items))):
    n = touch.get(r, set())
    if NEW in n and OLD not in n:
        rm |= {k for k in range(len(items)) if find(k) == r}
    elif NEW in n and OLD in n:
        both += 1
print("clusters:", len(set(find(k) for k in range(len(items)))), "removed items:", len(rm), "mixed clusters kept:", both)
for a, b, _ in sorted((items[k] for k in rm), reverse=True):
    t = t[:a] + t[b:]
open(out, "w").write(t)
