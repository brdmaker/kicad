#!/usr/bin/env python3
"""Check board.py on a copy of one of your boards: selftest.py BOARD.kicad_pcb   (the original is only read)

Moves, turns and flips parts and compares every pad with its computed place; compares all tracks and vias; checks that
a refused operation leaves the file alone.
"""
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kiapi  # noqa: E402

failed = 0


def check(name, ok, more=""):
    global failed
    failed += not ok
    print(("ok    " if ok else "FAIL  ") + name + (" " + str(more) if more and not ok else ""))


def tool(*a):
    r = subprocess.run([sys.executable, os.path.join(HERE, "board.py"), *a], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def load(path):
    with kiapi.Session(path) as k:
        parts = {}
        for f in k.items(k.board, "KOT_PCB_FOOTPRINT"):
            pads = [p for p in map(kiapi.unpack, f.definition.items) if p.DESCRIPTOR.name == "Pad"]
            parts[f.reference_field.text.text.text] = (f.position.x_nm, f.position.y_nm, f.orientation.value_degrees,
                f.layer == kiapi.enum("BL_B_Cu"), [(p.number, p.position.x_nm, p.position.y_nm) for p in pads])
        cu = sorted((i.id.value, str(getattr(i, "start", "")), str(getattr(i, "end", "")), str(getattr(i, "position", "")), i.locked)
                    for i in k.items(k.board, "KOT_PCB_TRACE", "KOT_PCB_ARC", "KOT_PCB_VIA"))
    return parts, cu


def misplaced(a, b):
    """Pads of b that are not where a's pad, carried along with its footprint, should be (5 nm tolerance)."""
    bad = []
    for r, (x, y, rot, back, pads) in a.items():
        x2, y2, rot2, back2, pads2 = b[r]
        for (n, px, py), (_, qx, qy) in zip(pads, pads2):
            t = math.radians(rot)
            u = (px - x) * math.cos(t) - (py - y) * math.sin(t)
            v = (px - x) * math.sin(t) + (py - y) * math.cos(t)
            v = -v if back != back2 else v
            t = -math.radians(rot2)
            if math.hypot(x2 + u * math.cos(t) - v * math.sin(t) - qx, y2 + u * math.sin(t) + v * math.cos(t) - qy) > 5:
                bad.append("%s.%s" % (r, n))
    return bad


def main():
    if len(sys.argv) != 2 or not sys.argv[1].endswith(".kicad_pcb"):
        sys.exit(__doc__)
    t = tempfile.mkdtemp()
    try:
        b = os.path.join(t, "t.kicad_pcb")
        shutil.copy(sys.argv[1], b)
        pro = os.path.splitext(sys.argv[1])[0] + ".kicad_pro"
        if os.path.exists(pro):
            shutil.copy(pro, os.path.join(t, "t.kicad_pro"))
        shutil.copy(b, os.path.join(t, "old.kicad_pcb"))
        p0, cu0 = load(os.path.join(t, "old.kicad_pcb"))
        refs = [r for r in sorted(p0) if r and p0[r][4] and list(p0).count(r) == 1][:4]
        turn = [(5, 0, 0, False), (0, 3, 37.5, False), (1, 1, 90, True), (0, 0, 180, True)]
        want = {}
        for r, (dx, dy, dr, flip) in zip(refs, turn):
            x, y, rot, back, _ = p0[r]
            want[r] = {"x": x / 1e6 + dx, "y": y / 1e6 + dy, "rot": rot + dr, "side": "back" if back != flip else "front"}
        j = os.path.join(t, "w.json")
        with open(j, "w") as fh:
            json.dump(want, fh)
        rc, out = tool("place", b, j)
        check("place runs", rc == 0, out)
        p1, cu1 = load(b)
        check("parts are where they were sent", all(abs(p1[r][0] / 1e6 - w["x"]) < 1e-5 and abs((p1[r][2] - w["rot"] + 180) % 360 - 180) < 1e-3
              and p1[r][3] == (w["side"] == "back") for r, w in want.items()))
        bad = misplaced(p0, p1)
        check("every pad moved with its part (%d pads)" % sum(len(v[4]) for v in p0.values()), not bad, bad[:5])
        check("tracks and vias untouched (%d)" % len(cu0), cu0 == cu1)
        h = hashlib.sha256(open(b, "rb").read()).hexdigest()
        with open(j, "w") as fh:
            json.dump({"NO_SUCH_PART": {"x": 0, "y": 0}}, fh)
        rc, _ = tool("place", b, j)
        ses = os.path.join(t, "x.ses")
        with open(ses, "w") as fh:
            fh.write('(session x (placement (resolution um 10) (component a (place "%s" 1 1 front 0)))'
                     '(routes (resolution um 10) (library_out) (network_out)))' % refs[0])
        rc2, _ = tool("import-ses", b, ses)
        check("unknown part and foreign session are refused", rc and rc2)
        check("a refusal leaves the file alone", h == hashlib.sha256(open(b, "rb").read()).hexdigest())
        rc, out = tool("refill", b)
        check("refill", rc == 0, out)
        with kiapi.Session(b) as k:
            gnd = "GND" in {n.name for n in k.call("board.commands.GetNets", board=k.board).nets}
        rc, out = tool("planes", b)
        check("planes added" if gnd else "planes refused without a GND net", (rc == 0) == gnd, out)
        if gnd:
            first = open(b).read().count("auto-plane")
            rc, out = tool("planes", b)
            check("a second run replaces them", rc == 0 and open(b).read().count("auto-plane") == first, out)
            rc, out = tool("planes", b, "--remove")
            check("planes removed, routing untouched", rc == 0 and "auto-plane" not in open(b).read() and load(b)[1] == cu1, out)
        check("no leftovers", sorted(os.listdir(t)) == sorted(x for x in os.listdir(t) if not x.startswith(".kicad11")))
    finally:
        shutil.rmtree(t, ignore_errors=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
