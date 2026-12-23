#!/usr/bin/env python3
"""Lay a board's parts out in blocks, one block per IC, outside the board outline, ready to be placed by hand.

  blocks.py place BOARD [-o OUT] [--all] [--gap MM] [--rules FILE] [--dry-run]
  blocks.py check BOARD [--limit MM] [--rules FILE]
  blocks.py outside BOARD                            the parts that are not on the board yet

place   groups parts by IC following the schematic (NAME.kicad_sch beside the board), puts decoupling capacitors at their
        power pins, supply filters beside them and the rest where its connections are shortest, improves each block a few
        times, and sets the blocks in rows below the board in schematic order. Only parts that lie outside the outline are
        touched (--all: every part that is not locked). Tracks are not moved.
check   measures the board as it is, e.g. after placing by hand: every rule, and for every supply pin of every IC the
        distance to its nearest decoupling capacitor (reported above --limit, default 3 mm, a guess). Exit 1: a rule fails.

Rules come from the datasheets. NAME.placement.json beside the board, all parts optional:
  {"near":    [{"part": "C5.1", "to": "U1.8", "max": 2.0, "why": "TPS5430 datasheet p.17: input capacitor at VIN"}],
   "block":   {"C7": "U3"},        put a part into another block
   "anchors": ["Q1"]}              parts that head a block of their own
"""
import argparse
import json
import math
import os
import re
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "..", "kicad11-api", "scripts"), os.path.join(HERE, "..", "..", "kicad-project", "scripts")]
import kiapi  # noqa: E402
import board as boardlib  # noqa: E402
import schem  # noqa: E402

NM = 1e6
STEP = 0.25                       # mm, search grid
SUPPLY = re.compile(r"(^|/)([+-]\d|\d+V\d*|V(CC|DD|BUS|BAT|IN|REF|AA|M|S)?[A-Z0-9_]*$|P\d+V)", re.I)


def turn(x, y, rot):
    """KiCad's rotation: counterclockwise with y pointing down."""
    t = -math.radians(rot)
    return x * math.cos(t) - y * math.sin(t), x * math.sin(t) + y * math.cos(t)


def points(m, out):
    """Every Vector2 inside a shape message; circles as their bounding points."""
    if m.DESCRIPTOR.name == "Vector2":
        out.append((m.x_nm / NM, m.y_nm / NM))
    elif m.DESCRIPTOR.name == "GraphicCircleAttributes":
        cx, cy, px, py = m.center.x_nm / NM, m.center.y_nm / NM, m.radius_point.x_nm / NM, m.radius_point.y_nm / NM
        r = math.hypot(px - cx, py - cy)
        out += [(cx - r, cy - r), (cx + r, cy + r)]
    else:
        for f, v in m.ListFields():
            if f.message_type:
                for i in (v if hasattr(v, "add") else [v]):
                    points(i, out)


def outline(k):
    """(x0, y0, x1, y1) of the board's edge, mm, measured on the lines' centres; None without an outline."""
    p, cuts = [], kiapi.enum("BL_Edge_Cuts")
    shapes = [s for s in k.items(k.board, "KOT_PCB_SHAPE") if s.layer == cuts]
    for f in boardlib.footprints(k):
        shapes += [i for i in map(kiapi.unpack, f.definition.items) if i.DESCRIPTOR.name == "BoardGraphicShape" and i.layer == cuts]
    for s in shapes:
        points(s.shape, p)
    return (min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p)) if p else None


class Fp:
    """A footprint: pads [(number, x, y, net)] and courtyard box in its own frame (rotation 0, seen from its side)."""
    def __init__(self, f):
        self.ref = boardlib.ref(f)
        self.value = f.value_field.text.text.text
        self.x, self.y, self.rot = f.position.x_nm / NM, f.position.y_nm / NM, f.orientation.value_degrees
        self.back = f.layer == kiapi.enum("BL_B_Cu")
        self.locked = f.locked == kiapi.enum("LS_LOCKED")
        self.pads, court, rough = [], [], []
        yards = {kiapi.enum("BL_F_CrtYd"), kiapi.enum("BL_B_CrtYd")}
        copper = {kiapi.enum("BL_F_Cu"), kiapi.enum("BL_B_Cu")}
        for i in map(kiapi.unpack, f.definition.items):
            if i.DESCRIPTOR.name == "Pad":
                x, y = self.inward(i.position.x_nm / NM, i.position.y_nm / NM)
                if copper & set(i.pad_stack.layers):
                    self.pads.append((i.number, x, y, i.net.name))
                r = max([max(c.size.x_nm, c.size.y_nm) for c in i.pad_stack.copper_layers] or [0]) / 2 / NM
                rough += [(x - r, y - r), (x + r, y + r)]
            elif i.DESCRIPTOR.name == "BoardGraphicShape" and i.layer in yards:
                p = []
                points(i.shape, p)
                court += [self.inward(*q) for q in p]
        p = court or [(x + dx, y + dy) for x, y in rough for dx, dy in ((-.25, -.25), (.25, .25))] or [(-1, -1), (1, 1)]
        self.box = min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p)

    def inward(self, x, y):
        u, v = turn(x - self.x, y - self.y, -self.rot)
        return u, (-v if self.back else v)

    def pad_at(self, pose=None):
        """[(number, x, y, net)] at a pose (x, y, rotation), by default where the part is."""
        x, y, rot = pose or (self.x, self.y, self.rot)
        s = -1 if self.back and pose is None else 1
        return [(n, x + turn(u, v * s, rot)[0], y + turn(u, v * s, rot)[1], net) for n, u, v, net in self.pads]

    def area(self, pose=None):
        x, y, rot = pose or (self.x, self.y, self.rot)
        s = -1 if self.back and pose is None else 1
        c = [turn(a, b * s, rot) for a in (self.box[0], self.box[2]) for b in (self.box[1], self.box[3])]
        return x + min(p[0] for p in c), y + min(p[1] for p in c), x + max(p[0] for p in c), y + max(p[1] for p in c)


class Design:
    def __init__(self, k, path, rules):
        root = os.path.splitext(path)[0] + ".kicad_sch"
        if not os.path.isfile(root):
            sys.exit("error: no schematic %s beside the board; the blocks follow the schematic" % root)
        self.sch = schem.netlist(root)
        self.fps = {}
        for f in boardlib.footprints(k):
            p = Fp(f)
            if p.ref in self.fps:
                sys.exit("error: two footprints are called %s" % p.ref)
            self.fps[p.ref] = p
        self.rules = rules
        self.users = {}                                       # net -> set of parts
        for p in self.fps.values():
            for _, _, _, net in p.pads:
                self.users.setdefault(net, set()).add(p.ref)
        powered = {net for s in self.sch.values() for _, kind, net in s.pins.values() if kind in ("power_in", "power_out")}
        self.supply = {n for n in self.users if n and not schem.is_ground(n)
                       and (self.strip(n) in {self.strip(x) for x in powered} or SUPPLY.search(n)) and len(self.users[n]) > 1}
        self.where = {r: s.spots for r, s in self.sch.items()}
        for kind, refs in (("near", [x[s].split(".")[0] for x in rules.get("near", []) for s in ("part", "to")]),
                           ("block", [r for kv in rules.get("block", {}).items() for r in kv]), ("anchors", rules.get("anchors", []))):
            miss = sorted(set(refs) - set(self.fps))
            if miss:
                sys.exit("error: placement rules, %s: not on the board: %s" % (kind, " ".join(miss)))

    @staticmethod
    def strip(net):
        return net.rsplit("/", 1)[-1]

    def order(self, ref):
        s = self.where.get(ref)
        return (min(s)[0], round(min(s)[2] / 40), min(s)[1]) if s else (999, 0, 0)

    def apart(self, a, b):
        """Distance in the schematic, mm; parts on different sheets are far apart."""
        d = [math.hypot(p[1] - q[1], p[2] - q[2]) + (0 if p[0] == q[0] else 5000)
             for p in self.where.get(a, []) for q in self.where.get(b, [])]
        return min(d) if d else 9000

    def anchor(self, ref):
        p = self.fps[ref]
        return ref in self.rules.get("anchors", []) or (
            len(p.pads) > 2 and re.match(r"(U|IC|J|P|K|CN|X|A|M|MOD|PS)\d", ref) is not None) or len({q[3] for q in p.pads}) >= 6

    def two(self, ref):
        """The two nets of a two-pad part, else None."""
        n = [q[3] for q in self.fps[ref].pads]
        return n if len(n) == 2 and all(n) else None

    def decouples(self, ref):
        """The supply net a capacitor decouples to ground, else None."""
        n = self.two(ref)
        if not n or not re.match(r"C\d", ref):
            return None
        g = [schem.is_ground(x) for x in n]
        s = n[1] if g[0] else n[0]
        return s if any(g) and not all(g) and s in self.supply else None

    def filters(self, ref):
        """Both nets of a ferrite or choke in a supply line, else None."""
        n = self.two(ref)
        return n if n and re.match(r"(FB|L|EMI|FL)\d", ref) and all(x in self.supply for x in n) else None

    def power_pads(self, ref, net):
        """Pads of an IC on this supply that are supply pins by the schematic; all its pads on the net if it states none."""
        pins = self.sch[ref].pins if ref in self.sch else {}
        on = [q for q in self.fps[ref].pads if q[3] == net]
        return [q for q in on if pins.get(q[0], ("", ""))[1] == "power_in"] or on


def group(d, refs):
    """({anchor: [members]}, {capacitor: (anchor, pad number)}): who belongs to whom."""
    anchors = sorted((r for r in refs if d.anchor(r)), key=d.order)
    home = {a: a for a in anchors}
    forced = {r: a for r, a in d.rules.get("block", {}).items() if r in refs}
    for x in d.rules.get("near", []):
        r, a = x["part"].split(".")[0], x["to"].split(".")[0]
        if r in refs and a in anchors and r not in anchors:
            forced.setdefault(r, a)
    for r, a in forced.items():
        if a not in anchors:
            sys.exit("error: placement rules: %s heads no block" % a)
        home[r] = a
    # decoupling capacitors, small ones first: one per supply pin of the IC they stand beside in the schematic
    free = {(a, net): [q[0] for q in d.power_pads(a, net)] for a in anchors for net in {q[3] for q in d.fps[a].pads} & d.supply}
    pin = {}
    for c in sorted((r for r in refs if d.decouples(r)), key=lambda r: (schem.farads(d.fps[r].value) or 1, d.order(r))):
        net = d.decouples(c)
        who = [home[c]] if c in home and (home[c], net) in free else [] if c in home else [a for a in anchors if (a, net) in free]
        if who:
            real = [a for a in who if not re.match(r"(J|P|CN|X)\d", a)] or who          # an IC rather than a connector
            a = min(real, key=lambda a: (d.apart(c, a) + (0 if free[(a, net)] else 60), d.order(a)))
            home[c] = a
            pads = free[(a, net)]
            grounds = [q for q in d.fps[a].pads if schem.is_ground(q[3])]
            if pads:
                at = {q[0]: q for q in d.fps[a].pads}
                n = min(pads, key=lambda n: min([math.hypot(at[n][1] - g[1], at[n][2] - g[2]) for g in grounds] or [0]))
                pads.remove(n)
                pin[c] = (a, n)
            else:
                pin[c] = (a, d.power_pads(a, net)[0][0])
    # everything else goes where its signal connections are, spreading outwards from the ICs
    rest = [r for r in refs if r not in home]
    while rest:
        best = None
        for r in rest:
            score = {}
            for net in {q[3] for q in d.fps[r].pads}:
                if net and net not in d.supply and not schem.is_ground(net):
                    for o in d.users[net] - {r}:
                        if o in home:
                            score[home[o]] = score.get(home[o], 0) + 1.0 / max(1, len(d.users[net]) - 1)
            for net in d.filters(r) or []:
                for a in anchors:
                    if any(q[3] == net for q in d.fps[a].pads) and d.apart(r, a) < 5000:
                        score[a] = score.get(a, 0) + 0.3
            for a, s in score.items():
                key = (s - d.apart(r, a) / 1e4, a, r)
                if best is None or key > best:
                    best = key
        if best is None:
            break
        home[best[2]] = best[1]
        rest.remove(best[2])
    for r in rest:                                            # no signal in common: the nearest in the schematic
        a = min(anchors, key=lambda a: (d.apart(r, a), d.order(a)), default=None)
        home[r] = a if a is not None and d.apart(r, a) < 150 else "sheet %d" % (d.order(r)[0] + 1)
    blocks = {}
    for r in sorted(refs, key=d.order):
        blocks.setdefault(home[r], []).append(r)
    return blocks, pin


OFFSETS = sorted(((i * STEP, j * STEP) for i in range(-120, 121) for j in range(-120, 121)), key=lambda p: p[0] ** 2 + p[1] ** 2)


class Block:
    """Parts at poses around an anchor at (0, 0)."""
    def __init__(self, d, members, pin, gap):
        self.d, self.gap, self.pin, self.at = d, gap, pin, {}
        self.todo = list(members)
        self.near = [(x["part"].split("."), x["to"].split(".")) for x in d.rules.get("near", [])]

    def fix(self, ref, pose):
        self.at[ref] = pose
        self._pads = None

    def pads(self, skip=None):
        """net -> [(x, y, part)] of the parts placed so far"""
        out = {}
        for r, pose in self.at.items():
            if r != skip:
                for _, x, y, net in self.d.fps[r].pad_at(pose):
                    out.setdefault(net, []).append((x, y, r))
        return out

    def pulls(self, ref):
        """[(pad index, [points], weight)]: what each pad of a part wants to be near; the strongest first."""
        d, fp, all_, out = self.d, self.d.fps[ref], self.pads(ref), []
        for i, (num, _, _, net) in enumerate(fp.pads):
            for (r, p), (r2, p2) in self.near:
                for me, my, it, its in ((r, p, r2, p2), (r2, p2, r, p)):
                    if me == ref and my == num and it in self.at:
                        out.append((i, [(q[1], q[2]) for q in d.fps[it].pad_at(self.at[it]) if q[0] == its], 50.0))
            spots = all_.get(net)
            if not net or not spots:
                continue
            if ref in self.pin and self.pin[ref][0] in self.at:
                a, want = self.pin[ref]
                own = [q for q in d.fps[a].pad_at(self.at[a]) if (q[0] == want if net == d.decouples(ref) else q[3] == net)]
                if own:
                    out.append((i, [(q[1], q[2]) for q in own], 10.0 if net == d.decouples(ref) else 4.0))
                    continue
            if d.filters(ref):                                # beside the capacitor it feeds
                caps = [s for s in spots if d.decouples(s[2])]
                out.append((i, [s[:2] for s in caps or spots], 8.0 if caps else 2.0))
            else:
                out.append((i, [s[:2] for s in spots], 0.3 if net in d.supply or schem.is_ground(net) else 2.0))
        return sorted(out, key=lambda t: -t[2])

    def cost(self, ref, pose, pulls):
        p = self.d.fps[ref].pad_at(pose)
        return sum(w * min(math.hypot(p[i][1] - x, p[i][2] - y) for x, y in pts) for i, pts, w in pulls if pts)

    def seek(self, ref):
        """The free pose with the lowest cost."""
        fp, pulls = self.d.fps[ref], [p for p in self.pulls(ref) if p[1]]
        walls = [self.d.fps[r].area(pose) for r, pose in self.at.items() if r != ref]
        g, best = self.gap, (1e18, None)
        if not pulls:                                         # nothing to go by: at the right-hand edge
            pulls = [(0, [(max(w[2] for w in walls) + 1, min(w[1] for w in walls))], 0.1)] if walls and fp.pads else []
        if not pulls:
            return 0, ((max([w[2] for w in walls] or [0]) - fp.box[0] + g), 0, 0)
        i, pts, w = pulls[0]
        for tx, ty in pts[:12]:
            for rot in (0, 90, 180, 270):
                u, v = turn(fp.pads[i][1], fp.pads[i][2], rot)
                a = fp.area((0, 0, rot))
                for dx, dy in OFFSETS:
                    if w * math.hypot(dx, dy) >= best[0]:
                        break
                    x, y = round((tx + dx - u) / STEP) * STEP, round((ty + dy - v) / STEP) * STEP
                    if any(a[0] + x < b[2] + g and a[2] + x > b[0] - g and a[1] + y < b[3] + g and a[3] + y > b[1] - g for b in walls):
                        continue
                    c = self.cost(ref, (x, y, rot), pulls)
                    if c < best[0] - 1e-9:
                        best = (c, (x, y, rot))
        return best

    def build(self, anchor, rounds=3):
        d = self.d
        if anchor in self.todo:
            self.todo.remove(anchor)
            self.fix(anchor, (0.0, 0.0, 0.0))
        rank = {}
        for r in self.todo:
            kind = 0 if any(r == p[0] for p, _ in self.near) else 1 if r in self.pin else 2 if d.filters(r) else 3
            rank[r] = (kind, schem.farads(d.fps[r].value) or 1 if kind < 2 else 0)
        while self.todo:                                      # always the part with the strongest pull next
            r = min(self.todo, key=lambda r: rank[r] + (-sum(p[2] for p in self.pulls(r)), d.order(r)))
            self.todo.remove(r)
            self.fix(r, self.seek(r)[1])
        for _ in range(rounds):
            better = False
            for r in list(self.at):
                if r != anchor:
                    now = self.cost(r, self.at[r], self.pulls(r))
                    c, pose = self.seek(r)
                    if pose and c < now - 0.05:
                        self.fix(r, pose)
                        better = True
            if not better:
                break
        return self

    def size(self):
        a = [self.d.fps[r].area(p) for r, p in self.at.items()]
        return min(b[0] for b in a), min(b[1] for b in a), max(b[2] for b in a), max(b[3] for b in a)


def rule_checks(d, pose=None):
    """[(ok, text)] for the 'near' rules at the given poses (default: the board as it is)"""
    out = []
    for x in d.rules.get("near", []):
        (r, p), (r2, p2) = x["part"].split("."), x["to"].split(".")
        a = [q for q in d.fps[r].pad_at((pose or {}).get(r)) if q[0] == p]
        b = [q for q in d.fps[r2].pad_at((pose or {}).get(r2)) if q[0] == p2]
        if not a or not b:
            sys.exit("error: placement rules: no pad %s or %s" % (x["part"], x["to"]))
        dist = min(math.hypot(m[1] - n[1], m[2] - n[2]) for m in a for n in b)
        ok = dist <= float(x.get("max", 1e9))
        out.append((ok, "%s to %s: %.2f mm%s%s" % (x["part"], x["to"], dist, ", allowed %g" % x["max"] if "max" in x else "",
                                                 "  (%s)" % x["why"] if x.get("why") else "")))
    return out


def supply_pins(d, pose=None):
    """[(distance or None, 'U1.8', net, capacitor)] for the supply pins of the ICs, by pad centres"""
    caps = {}
    for r in d.fps:
        net = d.decouples(r)
        if net:
            caps.setdefault(net, []).extend((x, y, r) for _, x, y, n in d.fps[r].pad_at((pose or {}).get(r)) if n == net)
    out = []
    for r, fp in d.fps.items():
        if re.match(r"(U|IC)\d", r) and r in d.sch:
            for net in {q[3] for q in fp.pads} & d.supply:
                pads = {q[0] for q in d.power_pads(r, net) if d.sch[r].pins.get(q[0], ("", ""))[1] == "power_in"}
                for n, x, y, m in fp.pad_at((pose or {}).get(r)):
                    if n in pads and m == net:
                        near = min(((math.hypot(x - a, y - b), c) for a, b, c in caps.get(net, [])), default=(None, None))
                        out.append((near[0], "%s.%s" % (r, n), net, near[1]))
    return sorted(out, key=lambda t: (-(t[0] if t[0] is not None else 1e9), t[1]))


def show_far(pins):
    for t in pins[:12]:
        print("look at %s [%s]: %s" % (t[1], t[2], "no decoupling capacitor on this net" if t[0] is None
                                       else "nearest capacitor %s is %.1f mm away" % (t[3], t[0])))
    if len(pins) > 12:
        print("... and %d more supply pins" % (len(pins) - 12))


def c_place(k, d, a):
    edge = outline(k)
    bx0, by0, bx1, by1 = edge or (50, 50, 50, 50)

    def inside(p):
        return edge is not None and bx0 <= p.x <= bx1 and by0 <= p.y <= by1
    refs = [r for r, p in d.fps.items() if not p.locked and p.pads and r in d.sch and (a.all or not inside(p))]
    if not refs:
        sys.exit("nothing to do: every part lies on the board (--all arranges those too)")
    stay = [p.area() for r, p in d.fps.items() if r not in refs]
    x0, y = bx0, max([by1] + [s[3] for s in stay]) + 10
    width = max(150.0, bx1 - bx0)
    blocks, pin = group(d, refs)
    pose, x, high, total = {}, x0, 0, 0
    print("%d parts in %d blocks" % (len(refs), len(blocks)))
    for name in sorted(blocks, key=lambda b: d.order(b) if b in d.fps else (int(b.split()[1]) - 1, 999, 0)):
        b = Block(d, blocks[name], pin, a.gap).build(name if name in d.fps else blocks[name][0])
        s = b.size()
        if x > x0 and x + s[2] - s[0] > x0 + width:
            x, y, high = x0, y + high + 5, 0
        for r, (u, v, rot) in b.at.items():
            pose[r] = (x - s[0] + u, y - s[1] + v, rot)
        total += sum(b.cost(r, b.at[r], [(i, p, 1) for i, p, _ in b.pulls(r)]) for r in b.at)
        x += s[2] - s[0] + 5
        high = max(high, s[3] - s[1])
        caps = ["%s at %s.%s" % (c, pin[c][0], pin[c][1]) for c in blocks[name] if c in pin]
        print("  %-9s %-18s %s" % (name, d.fps[name].value[:18] if name in d.fps else "", " ".join(r for r in blocks[name] if r != name)))
        if caps:
            print("            decoupling: " + ", ".join(caps))
    far = [t for t in supply_pins(d, pose) if t[1].split(".")[0] in refs]
    print("connections inside the blocks: %.0f mm" % total)
    show_far([t for t in far if t[0] is None or t[0] > a.limit])
    for ok, text in rule_checks(d, {**{r: (p.x, p.y, p.rot) for r, p in d.fps.items() if not p.back}, **pose}):
        print("%s %s" % ("rule ok    " if ok else "RULE BROKEN", text))
    if a.dry_run:
        return 0
    boardlib.move_parts(k, {r: (u, v, rot, "front") for r, (u, v, rot) in pose.items()})
    boardlib.write_back(k, a)
    return 0


def c_check(k, d, a):
    bad = 0
    for ok, text in rule_checks(d):
        bad += not ok
        print("%s %s" % ("ok    " if ok else "BROKEN", text))
    pins = supply_pins(d)
    far = [t for t in pins if t[0] is None or t[0] > a.limit]
    show_far(far)
    print("%d rules, %d broken; %d supply pins, %d with the nearest capacitor farther than %g mm" % (
        len(d.rules.get("near", [])), bad, len(pins), len(far), a.limit))
    return 1 if bad else 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=("place", "check", "outside"))
    p.add_argument("board")
    p.add_argument("-o", "--output")
    p.add_argument("--format", choices=("keep", "10", "11"), default="keep")
    p.add_argument("--all", action="store_true")
    p.add_argument("--gap", type=float, default=0.25)
    p.add_argument("--limit", type=float, default=3.0)
    p.add_argument("--rules")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    f = a.rules or os.path.splitext(a.board)[0] + ".placement.json"
    rules = {}
    if os.path.exists(f):
        with open(f, encoding="utf-8") as fh:
            rules = json.load(fh)
        extra = set(rules) - {"near", "block", "anchors", "notes"}
        if extra:
            sys.exit("error: %s: unknown entries %s" % (f, " ".join(sorted(extra))))
    elif a.rules:
        sys.exit("error: no such file: %s" % f)
    try:
        with kiapi.Session(a.board) as k:
            if a.cmd == "outside":
                e = outline(k)
                out = [p.ref for p in map(Fp, boardlib.footprints(k)) if e is None or not (e[0] <= p.x <= e[2] and e[1] <= p.y <= e[3])]
                print(" ".join(sorted(out)))
                sys.exit(0)
            sys.exit((c_place if a.cmd == "place" else c_check)(k, Design(k, a.board, rules), a))
    except (kiapi.ApiError, ConnectionError) as e:
        sys.exit("error: %s; nothing was written" % e)


if __name__ == "__main__":
    main()
