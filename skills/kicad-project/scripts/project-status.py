#!/usr/bin/env python3
"""Where a KiCad project stands: project-status.py PROJECT.kicad_pro [--full]

Goes through the nine phases of the kicad-project skill and stops at the first one that is not finished (--full: all).
Nothing is changed except the checks/ folder with the reports. Exit 0 when every phase is done.
"""
import json
import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import schem  # noqa: E402
import footprints  # noqa: E402

PARITY = {"missing_footprint", "extra_footprint", "net_conflict", "duplicate_footprints", "footprint_type_mismatch"}


class Project:
    def __init__(self, pro):
        self.dir, self.stem = os.path.dirname(os.path.abspath(pro)), os.path.splitext(os.path.basename(pro))[0]
        self.sch, self.pcb = self.path(self.stem + ".kicad_sch"), self.path(self.stem + ".kicad_pcb")
        with open(pro, encoding="utf-8") as fh:
            self.pro = json.load(fh)
        self._drc = self._net = None

    def path(self, *p):
        return os.path.join(self.dir, *p)

    def net(self):
        self._net = self._net or schem.netlist(self.sch)
        return self._net

    def report(self, kind, *args):
        os.makedirs(self.path("checks"), exist_ok=True)
        f = self.path("checks", "%s.json" % kind)
        schem.cli(*args[:-1], "--format", "json", "-o", f, args[-1])
        with open(f, encoding="utf-8") as fh:
            return json.load(fh)

    def drc(self):
        self._drc = self._drc or self.report("drc", "pcb", "drc", "--refill-zones", "--schematic-parity", self.pcb)
        return self._drc

    def drc_of(self, *types, skip=()):
        v = [x for x in self.drc()["violations"] if x["severity"] == "error"
             and (x["type"] in types if types else x["type"] not in skip)]
        return ["%s: %s" % (x["description"], " | ".join(i["description"] for i in x["items"][:2])) for x in v]


def requirements(p):
    if not os.path.isfile(p.path("design.md")):
        return ["no design.md"]
    with open(p.path("design.md"), encoding="utf-8") as fh:
        return ["design.md line %d: %s" % (i, t.strip()[:80]) for i, t in enumerate(fh, 1) if "TODO" in t]


def parts(p):
    out = []
    for r, x in sorted(p.net().items()):
        if re.match(r"(U|IC|Q|K)\d", r):
            sheet = x.fields.get("Datasheet", "").strip()
            if sheet in ("", "~"):
                out.append("%s (%s): no datasheet named" % (r, x.value))
            elif not re.match(r"https?:|www\.", sheet) and not os.path.isfile(p.path(sheet.replace("${KIPRJMOD}/", ""))):
                out.append("%s (%s): datasheet file %s is missing" % (r, x.value, sheet))
    return out if p.net() else ["the schematic has no parts"]


def schematic(p):
    d = p.report("erc", "sch", "erc", p.sch)
    return ["%s: %s" % (v["description"], " | ".join(i["description"] for i in v["items"][:2]))
            for s in d["sheets"] for v in s["violations"] if v["severity"] == "error"]


def feet(p):
    return footprints.problems(p.sch)


def classes(p):
    n = p.pro.get("net_settings") or {}
    if len(n.get("classes") or []) < 2:
        return ["only the Default net class: set widths for the supply and high-current nets"]
    if not n.get("netclass_patterns") and not n.get("netclass_assignments"):
        return ["no net is assigned to a class"]
    return []


def board(p):
    if not os.path.isfile(p.pcb):
        return ["no board"]
    out = p.drc_of("invalid_outline")
    par = [x for x in p.drc().get("schematic_parity", []) if x["type"] in PARITY]
    out += ["%s: %s" % (x["description"], " | ".join(i["description"] for i in x["items"][:1])) for x in par]
    if par:
        out.append("kicad11-api: board.py update brings the board up to the schematic")
    return out


def blocks(*args):
    r = subprocess.run([sys.executable, os.path.join(HERE, "..", "..", "kicad-placement", "scripts", "blocks.py"), *args], capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def placement(p):
    rc, text = blocks("outside", p.pcb)
    if rc:
        return [text]
    if not schem.load(p.pcb)[1].all("footprint"):
        return ["no parts on the board"]
    out = ["outside the outline: " + text] if text else []
    out += p.drc_of("courtyards_overlap", "pth_inside_courtyard", "npth_inside_courtyard")
    rc, text = blocks("check", p.pcb)
    return out + [x for x in text.splitlines() if x.startswith(("BROKEN", "error"))]


def routing(p):
    out = ["%d connections open" % len(p.drc()["unconnected_items"])] if p.drc()["unconnected_items"] else []
    out += p.drc_of(skip=("starved_thermal",))
    node = schem.load(p.pcb)[1]
    if not out and not any(z.get("keepout") is None for z in node.all("zone")):
        out.append("no copper planes (kicad11-api: board.py planes)")
    return out


def fabrication(p):
    new = [os.path.getmtime(os.path.join(d, f)) for d, _, fs in os.walk(p.path("fab")) for f in fs]
    if not new:
        return ["no fab/ folder with the outputs (kicad-fab-export)"]
    return ["the outputs in fab/ are older than the board"] if max(new) < os.path.getmtime(p.pcb) else []


PHASES = [("requirements", requirements), ("parts and datasheets", parts), ("schematic", schematic), ("footprints", feet), ("net classes", classes),
          ("board and parity", board), ("placement", placement), ("routing and planes", routing), ("fabrication", fabrication)]


def main():
    a = [x for x in sys.argv[1:] if x != "--full"]
    if len(a) != 1 or not a[0].endswith(".kicad_pro") or not os.path.isfile(a[0]):
        sys.exit(__doc__)
    p, stop, bad = Project(a[0]), False, False
    for i, (name, fn) in enumerate(PHASES, 1):
        if stop:
            print("%d  -     %s" % (i, name))
            continue
        out = fn(p)
        if name == "fabrication" and bad and not out:
            out = ["fab/ has outputs, but an earlier phase is open: make them again at the end"]
        print("%d  %s  %s" % (i, "open" if out else "done", name))
        for line in out[:6]:
            print("         " + line[:170])
        if len(out) > 6:
            print("         ... and %d more" % (len(out) - 6))
        bad = bad or bool(out)
        stop = bool(out) and "--full" not in sys.argv
        if out and (name == "board and parity" and out == ["no board"]):
            stop = True
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
