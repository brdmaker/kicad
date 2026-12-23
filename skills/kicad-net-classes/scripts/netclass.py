#!/usr/bin/env python3
"""Net classes by current: a width calculator and a check of a routed board against the classes of its project.

  netclass.py width AMPS [--dt 10] [--oz 1] [--internal]     IPC-2221 track width for a current
  netclass.py report PROJECT.kicad_pro [BOARD.kicad_pcb]     every net: class, required width, copper widths used (KiCad 7-10)
        --min-amps NET=A ...   also check that the class width carries the current you say a net carries
        --dt 10 --oz 1         assumptions for that check
Exit status 1 when a track is narrower than its class width or a stated current does not fit.
Standard library only; reads the text files, never writes them.
"""
import argparse
import collections
import fnmatch
import json
import re
import sys


def width_mm(amps, dt=10.0, oz=1.0, internal=False):
    """IPC-2221: A[mil^2] = (I / (k dT^0.44))^(1/0.725), k = 0.048 outer, 0.024 inner; thickness 1.378 mil per oz."""
    k = 0.024 if internal else 0.048
    area = (amps / (k * dt ** 0.44)) ** (1 / 0.725)
    return area / (1.378 * oz) * 0.0254


def amps_for(width, dt=10.0, oz=1.0, internal=False):
    k = 0.024 if internal else 0.048
    area = width / 0.0254 * 1.378 * oz
    return k * dt ** 0.44 * area ** 0.725


def load_classes(pro):
    ns = json.load(open(pro)).get("net_settings", {})
    classes = {c["name"]: c for c in ns.get("classes", [])}
    pats = [(p["pattern"], p["netclass"]) for p in ns.get("netclass_patterns", [])]
    pats += [(k, v) for k, v in (ns.get("netclass_assignments") or {}).items() if isinstance(v, str)]
    return classes, pats


def class_of(net, classes, pats):
    for pat, name in pats:
        if fnmatch.fnmatchcase(net, pat) or re.fullmatch(pat.replace("*", ".*"), net):
            return name
    return "Default"


SEG = re.compile(r'\((segment|arc)\s+\(start ([-\d.]+) ([-\d.]+)\)\s+(?:\(mid [-\d.]+ [-\d.]+\)\s+)?\(end ([-\d.]+) ([-\d.]+)\)\s+\(width ([\d.]+)\)\s+\(layer "([^"]+)"\)\s+\(net (?:"([^"]*)"|(\d+))\)')
NETDEF = re.compile(r'\(net (\d+) "([^"]*)"\)')


def board_widths(pcb):
    text = open(pcb).read()
    names = {int(n): s for n, s in NETDEF.findall(text)}
    out = collections.defaultdict(list)       # net -> [(width, length)]
    for m in SEG.finditer(text):
        kind, x0, y0, x1, y1, w, layer, name, num = m.groups()
        net = name if name is not None else names.get(int(num), "")
        length = ((float(x1) - float(x0)) ** 2 + (float(y1) - float(y0)) ** 2) ** 0.5
        out[net].append((float(w), length))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("width")
    w.add_argument("amps", type=float)
    for p in (w,):
        p.add_argument("--dt", type=float, default=10.0)
        p.add_argument("--oz", type=float, default=1.0)
        p.add_argument("--internal", action="store_true")
    r = sub.add_parser("report")
    r.add_argument("project")
    r.add_argument("board", nargs="?")
    r.add_argument("--min-amps", nargs="*", default=[], metavar="NET=A")
    r.add_argument("--dt", type=float, default=10.0)
    r.add_argument("--oz", type=float, default=1.0)
    a = ap.parse_args()
    if a.cmd == "width":
        print("%.2f mm for %g A (%g K rise, %g oz, %s)" % (width_mm(a.amps, a.dt, a.oz, a.internal), a.amps, a.dt, a.oz, "inner" if a.internal else "outer"))
        return 0
    classes, pats = load_classes(a.project)
    board = a.board or a.project[:-len(".kicad_pro")] + ".kicad_pcb"
    used = board_widths(board)
    want = dict(kv.split("=") for kv in a.min_amps)
    bad = 0
    print("%-16s %-8s %7s %9s  %s" % ("net", "class", "class w", "used w", "length mm"))
    for net in sorted(set(used) | {n for n in want}):
        if not net:
            continue
        cls = class_of(net, classes, pats)
        cw = classes.get(cls, {}).get("track_width", 0.0)
        ws = used.get(net, [])
        lo = min((x for x, _ in ws), default=0.0)
        hi = max((x for x, _ in ws), default=0.0)
        ln = sum(l for _, l in ws)
        flag = ""
        narrow = sum(1 for x, _ in ws if x < cw - 1e-6)
        if narrow:
            flag += "  %d segments narrower than the class" % narrow
            bad += 1
        if net in want:
            cap = amps_for(min(cw, lo) if ws else cw, a.dt, a.oz)
            if cap < float(want[net]):
                flag += "  CARRIES ONLY %.1f A of the %s A said (%g K, %g oz)" % (cap, want[net], a.dt, a.oz)
                bad += 1
        if ws or flag:
            print("%-16s %-8s %7.2f %4.2f-%-4.2f %8.0f%s" % (net[:16], cls[:8], cw, lo, hi, ln, flag))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
