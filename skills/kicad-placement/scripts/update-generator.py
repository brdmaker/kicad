#!/usr/bin/env python3
"""Write the placement of a board into the position table of the Python script that generates it.

  update-generator.py SCRIPT.py TABLE BOARD.kicad_pcb --fields side,rot,x,y [options]

TABLE is a dictionary in the script, {"U1": ("F", 90, 12.5, 30.0), ...}. --fields says what the tuple holds, in order:
x, y (mm), rot (KiCad's degrees), side, or - for an item to leave alone. Items after the last field are kept.
  --origin X,Y | centre | topleft   what x and y count from (default 0,0: KiCad's page; the others: the outline's box)
  --point origin | courtyard        the footprint's origin (default) or the centre of its courtyard box
  --sides F,B                       the words for front and back
  --digits N                        decimals (default 3)
  --add REF,... | all               also add parts that the table lacks (default: only list them)
  --expressions                     also replace values that are expressions, such as HALF - 3.2 (default: only list them)
  --dry-run                         show the changes only

Only the changed tuples are rewritten; comments and layout stay. The result is parsed again and compared before it is
written, and the old script is kept as SCRIPT.py.bak.
"""
import argparse
import ast
import os
import shutil
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import blocks  # noqa: E402  (finds the other skills)
from blocks import Fp, boardlib, kiapi  # noqa: E402


def constant(node):
    try:
        return ast.literal_eval(node), True
    except ValueError:
        return None, False


def table_node(tree, name):
    found = [n for n in ast.walk(tree) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict)
             and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    if len(found) != 1:
        sys.exit("error: %s is assigned a dictionary %d times in the script; need exactly one" % (name, len(found)))
    return found[0].value


def number(v, digits):
    v = round(v, digits) + 0.0
    return str(int(v)) if v == int(v) else repr(v)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("script")
    p.add_argument("table")
    p.add_argument("board")
    p.add_argument("--fields", required=True)
    p.add_argument("--origin", default="0,0")
    p.add_argument("--point", choices=("origin", "courtyard"), default="origin")
    p.add_argument("--sides", default="F,B")
    p.add_argument("--digits", type=int, default=3)
    p.add_argument("--add", default="")
    p.add_argument("--expressions", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    fields, sides = a.fields.split(","), a.sides.split(",")
    if set(fields) - {"x", "y", "rot", "side", "-"} or len(sides) != 2:
        sys.exit("error: --fields takes x, y, rot, side and -; --sides two words")
    with open(a.script, encoding="utf-8") as fh:
        text = fh.read()
    raw = text.encode()
    table = table_node(ast.parse(text), a.table)
    starts = [0]
    for line in raw.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))

    def span(n):
        return starts[n.lineno - 1] + n.col_offset, starts[n.end_lineno - 1] + n.end_col_offset

    with kiapi.Session(a.board) as k:
        fps = {f.ref: f for f in map(Fp, boardlib.footprints(k))}
        edge = blocks.outline(k)
    if a.origin in ("centre", "topleft") and edge is None:
        sys.exit("error: the board has no outline to count from")
    ox, oy = (edge or (0, 0))[:2]
    if a.origin == "centre":
        ox, oy = (edge[0] + edge[2]) / 2, (edge[1] + edge[3]) / 2
    elif a.origin != "topleft":
        ox, oy = [float(v) for v in a.origin.split(",")]

    def values(ref):
        f = fps[ref]
        c = f.area()
        x, y = (f.x, f.y) if a.point == "origin" else ((c[0] + c[2]) / 2, (c[1] + c[3]) / 2)
        return {"x": x - ox, "y": y - oy, "rot": f.rot % 360, "side": sides[f.back]}

    edits, want, notes, seen = [], {}, [], set()
    tol = 0.6 * 10 ** -a.digits
    for key, val in zip(table.keys, table.values):
        ref, ok = constant(key) if key is not None else (None, False)
        if not ok or not isinstance(ref, str):
            continue
        seen.add(ref)
        if ref not in fps:
            notes.append("%s is in the table but not on the board" % ref)
            continue
        if not isinstance(val, (ast.Tuple, ast.List)) or len(val.elts) < len(fields):
            sys.exit("error: %s: the entry is not a tuple of at least %d items" % (ref, len(fields)))
        new = values(ref)
        for f, item in zip(fields, val.elts):
            if f == "-":
                continue
            old, plain = constant(item)
            same = old == new[f] if f == "side" else plain and (
                abs((old - new[f] + 180) % 360 - 180) < 1e-3 if f == "rot" else abs(old - new[f]) < tol)
            if same:
                continue
            src = ast.get_source_segment(text, item)
            if not plain and not a.expressions:
                notes.append("%s: %s is the expression %s, left alone (now %s)" % (
                    ref, f, src, new[f] if f == "side" else number(new[f], a.digits)))
                continue
            if f == "side":
                q = src[0] if plain and src[:1] in "'\"" else '"'
                out = q + new[f] + q
            else:
                out = number(new[f], a.digits)
            edits.append((*span(item), out))
            want.setdefault(ref, []).append("%s %s -> %s" % (f, src, out))
    lacking = sorted(set(fps) - seen)
    add = lacking if a.add == "all" else [r for r in a.add.split(",") if r]
    if set(add) - set(lacking):
        sys.exit("error: --add: not on the board, or already in the table: %s" % " ".join(sorted(set(add) - set(lacking))))
    if add:
        end = span(table)[1] - 1                              # before the closing brace
        head = raw[span(table)[0] + 1:end].decode()
        last = [ln for ln in head.splitlines() if ln.strip()]
        pad = (last[-1][:len(last[-1]) - len(last[-1].lstrip())] if "\n" in head and last else "") or "    "
        body = head.rstrip()
        if table.values:                                      # a comma after the last entry, wherever its comment ends
            v = span(table.values[-1])[1]
            if b"," not in raw[v:end].split(b"#")[0]:
                edits.append((v, v, ","))
        lines = "".join('%s"%s": (%s),\n' % (pad, r, ", ".join(
            "None" if f == "-" else '"%s"' % values(r)[f] if f == "side" else number(values(r)[f], a.digits) for f in fields)) for r in add)
        at = span(table)[0] + 1 + len(body.encode())
        edits.append((at, end, "\n" + lines))
        for r in add:
            want[r] = ["added"]
    elif lacking:
        notes.append("on the board but not in the table: " + " ".join(lacking))
    for r in sorted(want):
        print("  %-6s %s" % (r, ", ".join(want[r])))
    for n in notes:
        print("note: " + n)
    print("%d entries changed%s" % (len(want), " (dry run)" if a.dry_run else ""))
    if not edits or a.dry_run:
        return
    out = raw
    for s, t, new in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        out = out[:s] + new.encode() + out[t:]
    # nothing but the wanted entries may differ
    try:
        after = ast.parse(out.decode())
    except SyntaxError as err:
        sys.exit("error: the edited script would not parse (%s); nothing was written" % err)
    new = table_node(after, a.table)

    def entries(t):
        return {ast.dump(k): ast.dump(v) for k, v in zip(t.keys, t.values) if k is not None}
    b, c = entries(table), entries(new)
    touched = {ast.dump(ast.Constant(r)) for r in want}
    if {x for x in set(b) | set(c) if b.get(x) != c.get(x)} - touched or len(c) != len(b) + len(add):
        sys.exit("error: internal check failed: other entries would change; nothing was written")
    before = ast.parse(text)
    for t in (before, after):
        n = table_node(t, a.table)
        n.keys, n.values = [], []
    if ast.dump(before) != ast.dump(after):
        sys.exit("error: internal check failed: the script outside the table would change; nothing was written")
    shutil.copy2(a.script, a.script + ".bak")
    with open(a.script, "wb") as fh:
        fh.write(out)
    print("wrote " + a.script)


if __name__ == "__main__":
    main()
