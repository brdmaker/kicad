"""Read KiCad schematics: netlist (through kicad-cli), symbol positions, field visibility. Standard library only.

Used by the scripts of kicad-project and kicad-placement.
"""
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
CLI = os.path.join(SKILLS, "kicad11-cli", "scripts", "kicad-cli")
TOKEN = re.compile(r'\s*(?:(\()|(\))|("(?:[^"\\]|\\.)*")|([^\s()"]+))')
GROUND = re.compile(r"(^|[/_-])([A-Z]{0,3}GND[A-Z0-9]{0,3}|VSS[A-Z0-9]*|0V|VEE)$", re.I)


def cli(*a, ok=(0,)):
    r = subprocess.run(["sh", CLI, *a], capture_output=True, text=True)
    if r.returncode not in ok:
        sys.exit("error: kicad-cli %s failed (%d)\n%s" % (" ".join(a[:3]), r.returncode, (r.stdout + r.stderr)[-1000:]))
    return r.stdout


# ------------------------------------------------------------ S-expressions with positions in the text

class Node(list):
    """[name, item, ...]; items are str or Node. .start and .end are offsets in the text."""
    start = end = 0

    def all(self, name):
        return [i for i in self[1:] if isinstance(i, Node) and i and i[0] == name]

    def get(self, name):
        for i in self[1:]:
            if isinstance(i, Node) and i and i[0] == name:
                return i
        return None

    def val(self, name, default=None):
        n = self.get(name)
        return n[1] if n is not None and len(n) > 1 else default


def parse(text):
    top, stack, pos = Node(), [], 0
    stack.append(top)
    while True:
        m = TOKEN.match(text, pos)
        if not m:
            break
        pos = m.end()
        if m.group(1):
            n = Node()
            n.start = m.start(1)
            stack[-1].append(n)
            stack.append(n)
        elif m.group(2):
            if len(stack) == 1:
                raise ValueError("unbalanced parentheses")
            stack.pop().end = pos
        elif m.group(3):
            stack[-1].append(re.sub(r"\\(.)", r"\1", m.group(3)[1:-1]))
        else:
            stack[-1].append(m.group(4))
    if len(stack) != 1 or len(top) != 1:
        raise ValueError("not a KiCad file")
    return top[0]


def load(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    try:
        return text, parse(text)
    except ValueError as e:
        sys.exit("error: %s: %s" % (path, e))


# ------------------------------------------------------------ sheets, symbols, fields

def field(node, name):
    for p in node.all("property"):
        if len(p) > 2 and p[1] == name:
            return p
    return None


def sheets(root):
    """[(sheet path of uuids, file, parsed)] in drawing order, the root first. A file used twice appears twice."""
    out, cache = [], {}

    def walk(path, uuids, depth):
        path = os.path.normpath(path)
        if depth > 20:
            sys.exit("error: sheets nest in a circle at %s" % path)
        if path not in cache:
            if not os.path.isfile(path):
                sys.exit("error: sheet file missing: %s" % path)
            cache[path] = load(path)[1]
        node = cache[path]
        out.append((uuids, path, node))
        subs = []
        for s in node.all("sheet"):
            f = field(s, "Sheetfile") or field(s, "Sheet file")
            at = s.get("at")
            subs.append((float(at[2]), float(at[1]), s.val("uuid"), f[2]))
        for _, _, u, f in sorted(subs):
            walk(os.path.join(os.path.dirname(path), f), uuids + [u], depth + 1)
    walk(root, [], 0)
    return out


def placed(node):
    """The symbols placed on a sheet (not the library copies)."""
    return [s for s in node.all("symbol") if s.get("lib_id") is not None]


def positions(root):
    """{(sheet uuid path, symbol uuid): (sheet number, x, y)} with the sheets counted in drawing order."""
    return {("/".join(u), s.val("uuid")): (i, float(s.get("at")[1]), float(s.get("at")[2]))
            for i, (u, _, node) in enumerate(sheets(root)) for s in placed(node)}


def hidden(prop):
    """Whether a field is hidden. KiCad writes it three ways: (hide yes) in the property, in its effects, or a bare word."""
    for n in (prop, prop.get("effects")):
        if n is not None:
            if n.val("hide") is not None:
                return n.val("hide") == "yes"
            if "hide" in [x for x in n[2 if n is prop else 1:] if isinstance(x, str)]:
                return True
    return False


# ------------------------------------------------------------ netlist

class Part:
    """ref, value, footprint, sheet (path of names), spots [(sheet number, x, y) per unit], pins {number: (name, type, net)}"""


def netlist(root):
    """{reference: Part} of the whole design, from KiCad's own netlist."""
    with tempfile.TemporaryDirectory() as t:
        f = os.path.join(t, "n.xml")
        cli("sch", "export", "netlist", "--format", "kicadxml", "-o", f, root)
        x = ET.parse(f).getroot()
    pos, parts = positions(root), {}
    pins = {(p.get("lib"), p.get("part")): {q.get("num"): (q.get("name"), q.get("type")) for q in p.iter("pin")}
            for p in x.iter("libpart")}
    for c in x.iter("comp"):
        p = Part()
        p.ref, p.value, p.footprint = c.get("ref"), c.findtext("value") or "", c.findtext("footprint") or ""
        sp, lib = c.find("sheetpath"), c.find("libsource")
        p.sheet, p.lib = sp.get("names"), (lib.get("lib"), lib.get("part"))
        way = "/".join(u for u in sp.get("tstamps").split("/") if u)
        p.spots = [pos[(way, u)] for u in (c.findtext("tstamps") or "").split() if (way, u) in pos]
        p.pins = {n: (a, b, "") for n, (a, b) in pins.get(p.lib, {}).items()}
        p.fields = {f.get("name"): f.text or "" for f in c.iter("field")}
        p.flags = {q.get("name") for q in c.iter("property")}
        parts[p.ref] = p
    for n in x.iter("net"):
        for q in n.iter("node"):
            p = parts.get(q.get("ref"))
            if p is not None:
                old = p.pins.get(q.get("pin"), ("", "", ""))
                kind = (q.get("pintype") or old[1]).split("+")[0]
                p.pins[q.get("pin")] = (old[0] or q.get("pinfunction") or "", kind, n.get("name"))
    return parts


def is_ground(net):
    return bool(GROUND.search(net or ""))


def farads(value):
    """Capacitance from a value like 100n, 4u7, 10uF/25V, 0.1µF; None if it does not look like one."""
    m = re.match(r"\s*(\d+(?:[.,]\d+)?)\s*([pnuµμm])(\d*)", value or "")
    if not m:
        return None
    n = float(m.group(1).replace(",", ".") + ("." + m.group(3) if m.group(3) else ""))
    return n * {"p": 1e-12, "n": 1e-9, "m": 1e-3}.get(m.group(2), 1e-6)
