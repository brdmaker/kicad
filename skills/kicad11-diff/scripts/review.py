#!/usr/bin/env python3
"""What changed in a KiCad board or schematic: a list per item, and a picture with the changes boxed.

  review.py FILE [--rev REV]        FILE as it is now against git revision REV (default HEAD)
  review.py OLD NEW                 two files
     -o DIR      also write NAME-pcb-diff.svg or NAME-sch-diff.svg (boards: one; schematics: one per changed sheet)
     --all       also list project settings (DRC severities, net classes, library tables)

Exit 0 when nothing changed, 5 when something did, other values are errors. A schematic is compared one sheet file
at a time: with --rev, giving the root sheet covers its sub-sheets too.
"""
import argparse
import html
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(HERE, "..", "..", "kicad11-cli", "scripts", "kicad-cli")
COLOR = {"added": "#0a0", "removed": "#d00", "modified": "#e80"}


def run(*a, ok=(0,)):
    r = subprocess.run(["sh", CLI, *a], capture_output=True, text=True)
    if r.returncode not in ok:
        sys.exit("error: kicad-cli %s failed (%d)\n%s%s" % (" ".join(a[:2]), r.returncode, r.stdout[-800:], r.stderr[-800:]))
    return r.stdout


def git(cwd, *a):
    r = subprocess.run(["git", "-C", cwd, *a], capture_output=True)
    if r.returncode:
        sys.exit("error: git %s: %s" % (a[0], r.stderr.decode(errors="replace").strip()))
    return r.stdout


def subsheets(path, seen=None):
    seen = seen if seen is not None else []
    path = os.path.normpath(path)
    if path not in seen and os.path.isfile(path):
        seen.append(path)
        with open(path, encoding="utf-8") as fh:
            for f in re.findall(r'\(property "Sheet ?file" "([^"]+)"', fh.read()):
                subsheets(os.path.join(os.path.dirname(path), f), seen)
    return seen


LENGTH = re.compile(r"Position|Size|Width|Height|Length|Clearance|Diameter|Start|End|Thickness|Gap|Radius|Hole|Center|Offset|Margin")


def val(v, name=""):
    x = v.get("v") if isinstance(v, dict) else v
    if isinstance(v, dict) and v.get("type") == "int" and isinstance(x, int) and LENGTH.search(name):
        return "%g" % (x / SCALE) + " mm"
    s = str(x)
    return s if len(s) < 60 else s[:57] + "..."


def show(changes, indent="  "):
    for c in changes:
        name = c.get("refdes") or c["id"].split("/")[-1][:8]
        print("%s%-8s %s %s" % (indent, c["kind"], c.get("typeName", "").lower().replace("_", " "), name))
        for p in c.get("properties", []):
            print("%s    %s: %s -> %s" % (indent, p["name"], val(p.get("before"), p["name"]), val(p.get("after"), p["name"])))
        show(c.get("children", []), indent + "    ")


def picture(kind, new, changes, out):
    with tempfile.TemporaryDirectory() as t:
        if kind == "pcb":
            svg = os.path.join(t, "p.svg")
            run("pcb", "export", "svg", "--mode-single", "--page-size-mode", "0", "--exclude-drawing-sheet",
                "-l", "B.Cu,F.Cu,F.Mask,F.Silkscreen,F.Fab,Edge.Cuts", "-o", svg, new)
        else:                                    # the file is plotted as a root sheet, whatever it is in the design
            run("sch", "export", "svg", "-o", t, new)
            svg = os.path.join(t, os.path.splitext(os.path.basename(new))[0] + ".svg")
        with open(svg, encoding="utf-8") as fh:
            s = fh.read()
    boxes = []
    for c in changes:
        if len(c.get("bbox") or []) != 4 or not any(c["bbox"]):
            continue
        x, y, w, h = [v / SCALE for v in c["bbox"]]
        col = COLOR.get(c["kind"], "#e80")
        boxes.append('<rect x="%g" y="%g" width="%g" height="%g" fill="%s" fill-opacity=".18" stroke="%s" stroke-width=".3"/>'
                     '<text x="%g" y="%g" font-size="2.5" font-family="sans-serif" fill="%s">%s %s</text>'
                     % (x - .5, y - .5, w + 1, h + 1, col, col, x - .5, y - 1, col, c["kind"], html.escape(c.get("refdes") or "")))
    s = s.replace("</svg>", "<g>%s</g>\n</svg>" % "".join(boxes))
    s = re.sub(r'(<svg\b[^>]*>)', r'\1<rect width="100%" height="100%" fill="#fff"/>', s, count=1, flags=re.S)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(s)
    print("  picture: " + out)


def main():
    global SCALE
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file")
    p.add_argument("new", nargs="?")
    p.add_argument("--rev", default="HEAD")
    p.add_argument("-o", "--output")
    p.add_argument("--all", action="store_true")
    a = p.parse_args()
    ext = os.path.splitext(a.file)[1]
    kind = {".kicad_pcb": "pcb", ".kicad_sch": "sch"}.get(ext)
    if not kind:
        sys.exit("error: give a .kicad_pcb or .kicad_sch file")
    SCALE = 1e6 if kind == "pcb" else 1e4                      # internal units per mm
    changed = False
    with tempfile.TemporaryDirectory() as t:
        if a.new:
            pairs = [(a.file, a.new)]
        else:
            f = os.path.realpath(a.file)
            d = os.path.dirname(f)
            top = git(d, "rev-parse", "--show-toplevel").decode().strip()
            rel = os.path.relpath(d, top)
            # the whole folder, so that the old file finds its project, sheets and library tables
            tarfile.open(fileobj=io.BytesIO(git(top, "archive", "--format=tar", a.rev, "--", rel))).extractall(t, filter="data")
            old = os.path.join(t, rel)
            if kind == "pcb":
                names = [os.path.basename(f)]
            else:
                names = [os.path.relpath(x, d) for x in subsheets(f)]
                names += [n for n in (os.path.relpath(x, old) for x in subsheets(os.path.join(old, os.path.basename(f)))) if n not in names]
            pairs = [(os.path.join(old, n), os.path.join(d, n)) for n in names]
        for o, n in pairs:
            if not (os.path.isfile(o) and os.path.isfile(n)):
                print("%s: %s" % (os.path.basename(n), "new file" if os.path.isfile(n) else "file deleted"))
                changed = True
                continue
            ch = json.loads(run(kind, "diff", o, n, ok=(0, 5)))["changes"]
            other = [c for c in ch if c.get("typeName") == "BOARD"]
            if not a.all:
                ch = [c for c in ch if c not in other]
            changed = changed or bool(ch)
            print("%s: %s" % (os.path.basename(n), "%d changed items" % len(ch) if ch else "no change"))
            show(ch)
            if other and not a.all:
                print("  (project settings differ too: --all shows them)")
            if a.output and ch:
                os.makedirs(a.output, exist_ok=True)
                picture(kind, n, ch, os.path.join(a.output, os.path.splitext(os.path.basename(n))[0] + "-%s-diff.svg" % kind))
    sys.exit(5 if changed else 0)


if __name__ == "__main__":
    main()
