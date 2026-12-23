#!/usr/bin/env python3
"""Hide the Footprint field of every symbol on the sheets (also Datasheet and Description, which KiCad hides anyway).

  hide-fields.py SCHEMATIC [--check]      the root sheet; sub-sheets are followed. --check only lists, exit 1 if any is shown

The footprint is chosen in the schematic, but its long name on the sheet is clutter. Text is changed only where a field
is shown, in the way the file already writes it; the old file is kept as FILE.bak. Close the schematic editor first.
"""
import os
import shutil
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import schem  # noqa: E402

FIELDS = ("Footprint", "Datasheet", "Description")


def shown(node):
    """[(reference, field node)] of the fields that should be hidden and are not"""
    out = []
    for s in schem.placed(node):
        r = schem.field(s, "Reference")
        if r is not None and not r[2].startswith("#"):
            out += [(r[2], p) for p in s.all("property") if p[1] in FIELDS and p[2] and not schem.hidden(p)]
    return out


def hide(text, node):
    """The text with those fields hidden."""
    version, edits = int(node.val("version", "0")), []
    for _, p in shown(node):
        eff = p.get("effects")
        off = p.get("hide") or (eff.get("hide") if eff is not None else None)
        if off is not None:                                             # (hide no)
            edits.append((off.start, off.end, "(hide yes)"))
        elif version >= 20250610:                                       # in the property, before the effects
            at = eff.start if eff is not None else p.end - 1
            line = text[text.rfind("\n", 0, at) + 1:at]
            edits.append((at, at, "(hide yes)" + ("\n" + line if not line.strip() else " ")))
        else:                                                           # in the effects
            word = "(hide yes)" if version >= 20231120 else "hide"
            if eff is None:
                edits.append((p.end - 1, p.end - 1, " (effects %s)" % word))
            else:
                edits.append((eff[-1].end if isinstance(eff[-1], schem.Node) else eff.end - 1,) * 2 + (" " + word,))
    for a, b, new in sorted(edits, reverse=True):
        text = text[:a] + new + text[b:]
    return text


def main():
    a = [x for x in sys.argv[1:] if x != "--check"]
    if len(a) != 1 or a[0].startswith("-"):
        sys.exit(__doc__)
    found, done = 0, set()
    for _, path, node in schem.sheets(a[0]):
        bad = shown(node)
        if path in done or not bad:
            continue
        done.add(path)
        found += len(bad)
        print("%s: %d shown: %s" % (os.path.basename(path), len(bad), " ".join(sorted({"%s.%s" % (r, p[1]) for r, p in bad})[:12])
                                    + (" ..." if len(bad) > 12 else "")))
        if "--check" in sys.argv:
            continue
        lock = os.path.join(os.path.dirname(path), "~%s.lck" % os.path.basename(path))
        if os.path.exists(lock):
            sys.exit("error: %s is open in KiCad" % path)
        text = schem.load(path)[0]
        new = hide(text, node)
        if shown(schem.parse(new)):
            sys.exit("error: internal check failed on %s; not written" % path)
        shutil.copy2(path, path + ".bak")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(new)
    if "--check" in sys.argv:
        print("%d fields shown" % found)
        sys.exit(1 if found else 0)
    print("%d fields hidden" % found)


if __name__ == "__main__":
    main()
