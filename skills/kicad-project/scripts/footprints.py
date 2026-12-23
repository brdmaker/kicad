#!/usr/bin/env python3
"""Check the footprints of a schematic before the board is made: footprints.py SCHEMATIC [--visible-ok]

Every part has one, the library and the footprint exist, every pin with a net has a pad of its number, and the
Footprint fields are hidden on the sheets. Exit 1 if anything is wrong.
"""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import schem  # noqa: E402

HOME11 = os.environ.get("KICAD11_HOME") or os.path.join(
    os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "kicad11-skill")


def bundle():
    """The folder of the KiCad 11 build, which holds the standard libraries and their table."""
    return os.path.dirname(os.path.realpath(os.environ["KICAD11_CLI"])) if os.environ.get("KICAD11_CLI") else os.path.join(HOME11, "kicad")


def tables(project):
    """{library name: folder}: the standard libraries, then the project's own table on top"""
    share, out = os.path.join(bundle(), "usr", "share", "kicad"), {}

    def expand(uri):
        def sub(m):
            n = m.group(1)
            return project if n == "KIPRJMOD" else os.environ.get(n) or (
                os.path.join(share, "footprints") if re.fullmatch(r"KICAD\d*_FOOTPRINT_DIR|KISYSMOD", n) else m.group(0))
        return re.sub(r"\$\{(\w+)\}", sub, uri)

    def read(path, depth=0):
        if os.path.isfile(path) and depth < 5:
            for lib in schem.load(path)[1].all("lib"):
                uri = expand(lib.val("uri", ""))
                if lib.val("type") == "Table":
                    read(uri, depth + 1)
                else:
                    out[lib.val("name")] = uri
    read(os.path.join(bundle(), "config", "11.0", "fp-lib-table"))
    read(os.path.join(project, "fp-lib-table"))
    return out


def problems(root, visible_ok=False):
    libs, cache, out = tables(os.path.dirname(os.path.abspath(root))), {}, []
    for ref, p in sorted(schem.netlist(root).items()):
        if ref.startswith("#") or "exclude_from_board" in p.flags:
            continue
        if not p.footprint:
            out.append("%s (%s): no footprint" % (ref, p.value))
            continue
        lib, _, name = p.footprint.partition(":")
        if lib not in libs:
            out.append("%s: no library %s in the footprint library tables" % (ref, lib))
            continue
        f = os.path.join(libs[lib], name + ".kicad_mod")
        if f not in cache:
            cache[f] = {q[1] for q in schem.load(f)[1].all("pad") if q[1]} if os.path.isfile(f) else None
        if cache[f] is None:
            out.append("%s: %s has no footprint %s" % (ref, lib, name))
        else:
            miss = sorted(n for n, (_, kind, net) in p.pins.items() if net and kind != "no_connect"
                          and not net.startswith("unconnected-") and n not in cache[f])
            if miss:
                out.append("%s: %s has no pad %s" % (ref, p.footprint, " ".join(miss[:10])))
    if not visible_ok:
        seen = set()
        for _, path, node in schem.sheets(root):
            if path not in seen:
                seen.add(path)
                n = sum(1 for s in schem.placed(node) for q in [schem.field(s, "Footprint")] if q is not None and q[2]
                        and not schem.hidden(q) and not schem.field(s, "Reference")[2].startswith("#"))
                if n:
                    out.append("%s: %d Footprint fields are shown; hide-fields.py hides them" % (os.path.basename(path), n))
    return out


def main():
    a = [x for x in sys.argv[1:] if x != "--visible-ok"]
    if len(a) != 1 or not os.path.isfile(a[0]):
        sys.exit(__doc__)
    bad = problems(a[0], "--visible-ok" in sys.argv)
    print("\n".join(bad) if bad else "every part has a footprint that exists and fits its pins")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
