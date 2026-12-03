#!/usr/bin/env python3
"""Text-level edits of a .kicad_pcb (KiCad 10 format) that routing needs; standalone, no KiCad needed.

    pcbtext.py strip-tracks   IN OUT          remove all tracks, arcs and vias
    pcbtext.py strip-zones    IN OUT          remove all zones
    pcbtext.py add-zones      IN OUT NET LAYER[,LAYER...]   one zone over the board outline per layer (unfilled; KiCad fills on load)
    pcbtext.py four-layer     IN OUT          add In1.Cu / In2.Cu to the layer table (a 2-layer board becomes 4-layer)
    pcbtext.py bake-rotation  IN OUT          routing copy without native footprint rotation (see the skill: KiCad's DSN export gets rotated bottom parts wrong)
    pcbtext.py transplant     TARGET ROUTED OUT   replace the tracks / vias of TARGET by those of ROUTED (footprints, zones, everything else stay)

Python: `import pcbtext` for the same functions on text.
"""
import math
import re
import sys
import uuid

NS = uuid.UUID("6b1e3b0a-3e0e-4a53-9b7d-2f1c9d6a5e11")
TRACKS = r"\n\t\((?:segment|via|arc)\n(?:(?!\n\t\)).)*\n\t\)"


def balanced(t, i):
    d = 0
    for k in range(i, len(t)):
        d += {"(": 1, ")": -1}.get(t[k], 0)
        if d == 0:
            return k + 1
    raise ValueError("unbalanced")


def footprints(t):
    for m in re.finditer(r"\n[ \t]*\(footprint\b", t):
        s = t.index("(", m.start())
        yield s, balanced(t, s)


def edge_bbox(text):
    xs, ys = [], []
    for m in re.finditer(r"\n\t?\s*\((gr_rect|gr_line|gr_arc|gr_circle|gr_poly)\b", text):
        i = text.index("(", m.start())
        blk = text[i:balanced(text, i)]
        if '"Edge.Cuts"' not in blk:
            continue
        for p in re.finditer(r"\((?:start|end|mid|center|xy)\s+([-\d.]+)\s+([-\d.]+)\)", blk):
            xs.append(float(p.group(1)))
            ys.append(float(p.group(2)))
    if not xs:
        raise SystemExit("no Edge.Cuts items")
    return min(xs), min(ys), max(xs), max(ys)


def strip_tracks(t):
    return re.sub(TRACKS, "", t, flags=re.S)


def strip_zones(t):
    while True:
        m = re.search(r"\n\t?\s*\(zone\b", t)
        if not m:
            return t
        i = t.index("(", m.start())
        t = t[:m.start()] + t[balanced(t, i):]


def has_zone(text, layer, net):
    return re.search(r'\n\t\(zone\s+\(net "%s"\)\s+\(layer "%s"\)' % (re.escape(net), re.escape(layer)), text) is not None


def add_zones(text, net, layers):
    x0, y0, x1, y1 = edge_bbox(text)
    out = []
    for layer in layers:
        if has_zone(text, layer, net):
            continue
        out.append(
            '\t(zone\n\t\t(net "%s")\n\t\t(layer "%s")\n\t\t(uuid "%s")\n\t\t(hatch edge 0.5)\n\t\t(connect_pads\n\t\t\t(clearance 0.25)\n\t\t)\n'
            '\t\t(min_thickness 0.2)\n\t\t(filled_areas_thickness no)\n\t\t(fill yes\n\t\t\t(thermal_gap 0.3)\n\t\t\t(thermal_bridge_width 0.4)\n\t\t\t(island_removal_mode 0)\n\t\t)\n'
            '\t\t(polygon\n\t\t\t(pts\n\t\t\t\t(xy %g %g)\n\t\t\t\t(xy %g %g)\n\t\t\t\t(xy %g %g)\n\t\t\t\t(xy %g %g)\n\t\t\t)\n\t\t)\n\t)'
            % (net, layer, uuid.uuid5(NS, "%s-%s-%s" % (net, layer, x0)), x0, y0, x1, y0, x1, y1, x0, y1))
    if not out:
        return text
    end = text.rstrip().rindex(")")
    return text[:end].rstrip("\n") + "\n" + "\n".join(out) + "\n)\n"


def four_layer(t):
    if '"In1.Cu"' not in t:
        t = t.replace('\t\t(2 "B.Cu" signal)\n', '\t\t(4 "In1.Cu" signal)\n\t\t(6 "In2.Cu" signal)\n\t\t(2 "B.Cu" signal)\n', 1)
    return t


def bake_rotation(t):
    """Every rotated footprint gets (at x y) without its angle and its pads' positions rotated into the board frame (pad angles are absolute in the file and stay,
    mod 180). Copper, pad positions and nets are identical; silk, courtyards and 3D models of the copy are wrong: use it for the DSN export only."""
    out, n = [], 0
    for s, e in footprints(t):
        b = t[s:e]
        m = re.search(r"\n(\t+)\(at ([-\d.eE+]+) ([-\d.eE+]+) ([-\d.]+)\)", b)
        if not m or abs(float(m.group(4)) % 360) < 1e-6:
            continue
        th = math.radians(float(m.group(4)))
        c, sn = math.cos(th), math.sin(th)

        def pad_at(pm):
            x, y = float(pm.group(2)), float(pm.group(3))
            ang = (float(pm.group(4)) if pm.group(4) else 0.0) % 180
            return "%s(at %.6g %.6g%s)" % (pm.group(1), x * c + y * sn, -x * sn + y * c, (" %g" % ang) if ang else "")
        head, body = b[:m.start()], b[m.end():]
        body = re.sub(r'(\(pad "[^"]*" [^\n]*\n\s*)\(at ([-\d.eE+]+) ([-\d.eE+]+)((?: [-\d.]+)?)\)', pad_at, body)
        out.append((s, e, head + "\n%s(at %s %s)" % (m.group(1), m.group(2), m.group(3)) + body))
        n += 1
    for s, e, nb in reversed(out):
        t = t[:s] + nb + t[e:]
    return t, n


def transplant(target, routed):
    new = re.findall(TRACKS, routed, re.S)
    t = re.sub(TRACKS, "", target, flags=re.S)
    j = t.rindex(")")
    return t[:j].rstrip("\n") + "".join(new) + "\n)\n", len(new)


def main(a):
    if len(a) < 3:
        sys.exit(__doc__)
    cmd = a[0]
    if cmd == "transplant":
        r, n = transplant(open(a[1]).read(), open(a[2]).read())
        open(a[3], "w").write(r)
        print("tracks and vias:", n)
        return
    t = open(a[1]).read()
    if cmd == "strip-tracks":
        r = strip_tracks(t)
    elif cmd == "strip-zones":
        r = strip_zones(t)
    elif cmd == "add-zones":
        r = add_zones(t, a[3], a[4].split(","))
    elif cmd == "four-layer":
        r = four_layer(t)
    elif cmd == "bake-rotation":
        r, n = bake_rotation(t)
        print("baked", n, "rotated footprints")
    else:
        sys.exit(__doc__)
    open(a[2], "w").write(r)


if __name__ == "__main__":
    main(sys.argv[1:])
