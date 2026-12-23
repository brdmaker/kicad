#!/usr/bin/env python3
"""Start a KiCad project: new-project.py NAME [--dir DIR] [--size WxH] [--layers 2|4] [--title TEXT]

Makes DIR/NAME (DIR defaults to the current folder) with files in KiCad 10 format: an empty schematic, a board with
its outline and stackup, a project file with design rules, own library tables, NAME.placement.json for placement
rules, datasheets/, design.md to fill in, README.md and .gitignore. Refuses to touch an existing folder.
"""
import argparse
import datetime
import json
import os
import re
import sys
import uuid

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import schem  # noqa: E402

DESIGN = """# %(title)s: design notes

Fill in the open items; `project-status.py` lists what is left.

## Requirements
- Purpose: TODO
- Supply (voltage range, current, protection): TODO
- Interfaces and connectors: TODO
- Size, mounting, height limits: TODO
- Environment, isolation, safety: TODO

## Decisions
| Topic | Decision | Why |
|---|---|---|
| Main parts | TODO | |
| Layers | %(layers)d | |
| Fabricator and its limits (track, gap, drill) | TODO | the values in the project file are guesses until then |

## Currents
Every net above 0.5 A, for the net classes: TODO

## Layout notes from the datasheets
Page and rule per IC; what can be measured goes into `%(name)s.placement.json`: TODO

## Conventions
- The Footprint field is hidden on the sheets.
- Copper planes are added after routing. No vias under or near pads.
- Values marked *(guess)* are not confirmed.
"""
README = """# %(title)s

KiCad 10 project. Design notes: [design.md](design.md). State of the work: `project-status.py %(name)s.kicad_pro`.
"""
IGNORE = "*.bak\n*-backups/\n*.kicad_prl\n~*.lck\nfp-info-cache\nchecks/\n__pycache__/\n"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("name")
    p.add_argument("--dir", default=".")
    p.add_argument("--size", default="100x80")
    p.add_argument("--layers", type=int, choices=(2, 4), default=2)
    p.add_argument("--title")
    a = p.parse_args()
    m = re.fullmatch(r"(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)", a.size)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", a.name) or not m:
        sys.exit("error: NAME takes letters, digits, - and _; --size is like 100x80 (mm)")
    w, h = float(m.group(1)), float(m.group(2))
    d = os.path.join(a.dir, a.name)
    if os.path.exists(d):
        sys.exit("error: %s exists; nothing was written" % d)
    v = {"name": a.name, "title": a.title or a.name, "layers": a.layers}
    title = v["title"].replace("\\", "\\\\").replace('"', '\\"')
    block = '\t(title_block\n\t\t(title "%s")\n\t\t(date "%s")\n\t\t(rev "A")\n\t)\n' % (title, datetime.date.today().isoformat())
    sheet = str(uuid.uuid4())
    files = {
        "design.md": DESIGN % v, "README.md": README % v, ".gitignore": IGNORE,
        a.name + ".placement.json": json.dumps({"notes": "rules from the datasheets; see kicad-placement", "near": [], "block": {}, "anchors": []}, indent=1) + "\n",
        "sym-lib-table": "(sym_lib_table\n\t(version 7)\n)\n", "fp-lib-table": "(fp_lib_table\n\t(version 7)\n)\n",
        a.name + ".kicad_sch": '(kicad_sch\n\t(version 20260306)\n\t(generator "eeschema")\n\t(generator_version "10.0")\n\t(uuid "%s")\n'
        '\t(paper "A3")\n%s\t(lib_symbols)\n\t(sheet_instances\n\t\t(path "/"\n\t\t\t(page "1")\n\t\t)\n\t)\n\t(embedded_fonts no)\n)\n' % (sheet, block),
    }
    x, y = 50.0, 50.0
    inner = '\t\t(4 "In1.Cu" signal)\n\t\t(6 "In2.Cu" signal)\n' if a.layers == 4 else ""
    tech = [(9, "F.Adhes", "F.Adhesive"), (11, "B.Adhes", "B.Adhesive"), (13, "F.Paste", ""), (15, "B.Paste", ""), (5, "F.SilkS", "F.Silkscreen"),
            (7, "B.SilkS", "B.Silkscreen"), (1, "F.Mask", ""), (3, "B.Mask", ""), (17, "Dwgs.User", "User.Drawings"), (19, "Cmts.User", "User.Comments"),
            (21, "Eco1.User", "User.Eco1"), (23, "Eco2.User", "User.Eco2"), (25, "Edge.Cuts", ""), (27, "Margin", ""), (31, "F.CrtYd", "F.Courtyard"),
            (29, "B.CrtYd", "B.Courtyard"), (35, "F.Fab", ""), (33, "B.Fab", "")]
    files[a.name + ".kicad_pcb"] = (
        '(kicad_pcb\n\t(version 20260206)\n\t(generator "pcbnew")\n\t(generator_version "10.0")\n\t(general\n\t\t(thickness 1.6)\n\t\t(legacy_teardrops no)\n\t)\n'
        '\t(paper "A3")\n' + block + '\t(layers\n\t\t(0 "F.Cu" signal)\n' + inner + '\t\t(2 "B.Cu" signal)\n'
        + "".join('\t\t(%d "%s" user%s)\n' % (n, c, ' "%s"' % u if u else "") for n, c, u in tech) + "\t)\n\t(setup\n\t\t(pad_to_mask_clearance 0)\n\t)\n"
        + '\t(gr_rect\n\t\t(start %g %g)\n\t\t(end %g %g)\n\t\t(stroke\n\t\t\t(width 0.1)\n\t\t\t(type solid)\n\t\t)\n\t\t(fill no)\n\t\t(layer "Edge.Cuts")\n\t\t(uuid "%s")\n\t)\n'
        % (x, y, x + w, y + h, uuid.uuid4()) + "\t(embedded_fonts no)\n)\n")
    files[a.name + ".kicad_pro"] = json.dumps({
        "board": {"design_settings": {"rules": {
            "min_clearance": 0.15, "min_track_width": 0.15, "min_via_diameter": 0.5, "min_via_annular_width": 0.1, "min_through_hole_diameter": 0.3,
            "min_hole_to_hole": 0.25, "min_hole_clearance": 0.25, "min_copper_edge_clearance": 0.3}}},
        "meta": {"filename": a.name + ".kicad_pro", "version": 3},
        "net_settings": {"classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.2, "via_diameter": 0.6, "via_drill": 0.3,
                                      "diff_pair_gap": 0.25, "diff_pair_width": 0.2, "priority": 2147483647}],
                         "meta": {"version": 4}, "netclass_assignments": None, "netclass_patterns": []},
        "sheets": [[sheet, "Root"]], "text_variables": {}}, indent=2) + "\n"
    os.makedirs(os.path.join(d, "datasheets"))
    for n, t in files.items():
        with open(os.path.join(d, n), "w", encoding="utf-8") as fh:
            fh.write(t)
    for kind, ext in (("sch", "sch"), ("pcb", "pcb")):                  # KiCad must be able to read what was written
        schem.cli(kind, "export", "pdf", *(["-l", "Edge.Cuts"] if kind == "pcb" else []), "-o", os.path.join(d, ".try.pdf"), os.path.join(d, a.name + ".kicad_" + ext))
        os.unlink(os.path.join(d, ".try.pdf"))
    print("made %s: %g x %g mm, %d layers. Next: fill in design.md" % (d, w, h, a.layers))


if __name__ == "__main__":
    main()
