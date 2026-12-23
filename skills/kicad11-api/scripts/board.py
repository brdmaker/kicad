#!/usr/bin/env python3
"""Edit a KiCad board headlessly through KiCad 11's API server.

  board.py info        BOARD                       counts, layers, nets without a track
  board.py update      BOARD [SCHEMATIC] [--dry-run] [--delete-extra] [--by-reference]   "Update PCB from Schematic"
  board.py import-ses  BOARD SESSION.ses [--no-refill]   read an autorouter's result
  board.py refill      BOARD                       fill all zones and save the fills in the file
  board.py planes      BOARD [--plane NET[:LAYER,...]]... [--remove]   copper pours, default GND on F.Cu,B.Cu
  board.py unroute     BOARD [--net NAME]...       delete unlocked tracks and vias (all nets, or these)
  board.py positions   BOARD [-o FILE.json]        reference -> x, y, rotation, side (mm, degrees)
  board.py place       BOARD FILE.json             move footprints to the positions in the file
  board.py via-pads    BOARD [--clearance MM] [--allow REF.PAD]...   vias under or near pads; exit 1 if any

Commands that change the board write it back in place, keeping the previous file as BOARD.bak, or to -o OUT.
The original is replaced only after everything worked. KiCad 11 can only save its own format, so a board that
was in KiCad 10 format or older is written back in KiCad 10 format; --format 11 keeps the new one.
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kiapi  # noqa: E402

LAST_V10 = 20260306          # board format of KiCad 10.0.x
NM = 1e6
HARMLESS = {"Footprint simulation exclusions"}     # KiCad 11 features that a KiCad 10 board does without


def file_version(path):
    with open(path, encoding="utf-8") as fh:
        m = re.search(r"\(version (\d+)\)", fh.read(2000))
    if not m:
        sys.exit("error: %s has no format version; is it a KiCad board?" % path)
    return int(m.group(1))


def write_back(k, a):
    """Save the open board to a temporary copy, convert it when needed, then put it in place."""
    out = os.path.abspath(a.output or a.board)
    old = file_version(a.board)
    tmp = tempfile.mkdtemp(prefix=".kicad11-", dir=os.path.dirname(out))
    try:
        new = os.path.join(tmp, os.path.basename(out))
        k.save(k.board, new)
        fmt = "11"
        if a.format == "10" or (a.format == "keep" and old <= LAST_V10):
            v10 = os.path.join(tmp, "v10.kicad_pcb")
            cmd = [k.cli, "pcb", "downgrade", "--target", "10.0", "-o", v10, new]
            r = subprocess.run(cmd, capture_output=True, text=True)
            lost = re.findall(r"^\s*\[\w+\] ([^:(]+)", r.stdout + r.stderr, re.M)
            if r.returncode and lost and all(x.strip() in HARMLESS for x in lost):
                r = subprocess.run(cmd + ["--force"], capture_output=True, text=True)
                print("note: not in KiCad 10 and left out: " + ", ".join(sorted({x.strip().lower() for x in lost})))
            if r.returncode or not os.path.exists(v10):
                sys.exit("error: the result does not convert to KiCad 10 without loss, nothing was written.\n%s%s"
                         "Use --format 11 to save it for KiCad 11." % (r.stdout, r.stderr))
            new, fmt = v10, "10"
        if os.path.exists(out):
            shutil.copy2(out, out + ".bak")
            shutil.copymode(out, new)
        os.replace(new, out)
        print("wrote %s (KiCad %s format)" % (out, fmt))
        if fmt == "10" and old < 20260101 and out == os.path.abspath(a.board):
            print("note: the file was in the older format %d; it needs KiCad 10 now" % old)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def ref(fp):
    return fp.reference_field.text.text.text


def footprints(k):
    return k.items(k.board, "KOT_PCB_FOOTPRINT")


def copper(k):
    return k.items(k.board, "KOT_PCB_TRACE", "KOT_PCB_ARC", "KOT_PCB_VIA")


def delete(k, items):
    if items:
        h = kiapi.msg("common.types.ItemHeader", document=k.board)
        r = k.call("common.commands.DeleteItems", header=h, item_ids=[i.id for i in items])
        bad = [d for d in r.deleted_items if d.status != kiapi.enum("IDS_OK")]
        if bad:
            sys.exit("error: KiCad refused to delete %d items; nothing was written" % len(bad))


def refill(k):
    k.call("board.commands.RefillZones", board=k.board)


def normalise_session(path, layers):
    """(places, path of a copy KiCad can read). The copy has no placements: an import must not move parts. Some tools
    write vias as (wire (via ...)) and leave out library_out; the copy has the standard form."""
    with open(path, encoding="utf-8") as fh:
        s = fh.read()
    places = session_places(s)
    s, n = re.subn(r"\(wire\s+(\(via\s[^()]*\))\s*\)", r"\1", drop_section(s, "placement"))
    if "(library_out" not in s:
        m = re.search(r"\(routes\b.*?\(resolution\s+um\s+(\d+)\)", s, re.S)
        if not m:
            sys.exit("error: %s has no (routes (resolution um N)); not a Specctra session KiCad can read" % path)
        stacks = []
        for name in sorted(set(re.findall(r'\(via\s+"?(Via\[[^"\s]+)"?\s', s))):
            d = re.search(r"_([\d.]+):", name)
            if not d:
                sys.exit("error: via padstack %s does not state its size" % name)
            c = "".join("(shape (circle %s %g 0 0))" % (l, float(d.group(1)) * int(m.group(1))) for l in layers)
            stacks.append('(padstack "%s" %s (attach off))' % (name, c))
        s = s.replace("(network_out", "(library_out %s)\n(network_out" % " ".join(stacks), 1)
        print("note: the session has no via library and %d nested vias; read it in corrected form" % n)
    fd, p = tempfile.mkstemp(suffix=".ses")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(s)
    return places, p


def move_parts(k, want):
    """Move, turn and flip footprints: {reference: (x mm, y mm, rotation, 'front'|'back')}.

    Changing .position through UpdateItems would leave the pads behind (children have absolute positions). KiCad's
    session import moves parts with its own code, so it gets a session that holds only placements. It also deletes
    unlocked tracks, so those are locked meanwhile.
    """
    refs = [ref(f) for f in footprints(k)]
    twice = sorted({r for r in want if refs.count(r) > 1})
    if twice:
        sys.exit("error: more than one footprint is called %s; nothing was written" % " ".join(twice))
    lock, loose = kiapi.enum("LS_LOCKED"), [i for i in copper(k) if i.locked != kiapi.enum("LS_LOCKED")]
    if loose:
        held = [type(i).FromString(i.SerializeToString()) for i in loose]
        for i in held:
            i.locked = lock
        k.update(k.board, held)
    lines = ['(place "%s" %d %d %s %.6f)' % (r, round(x * NM), -round(y * NM), side,
                                             (rot - (180 if side == "back" else 0)) % 360)
             for r, (x, y, rot, side) in want.items()]
    fd, p = tempfile.mkstemp(suffix=".ses")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("(session move (placement (resolution um 1000) (component all %s))\n"
                     "(routes (resolution um 1000) (library_out) (network_out)))\n" % "\n".join(lines))
        r = k.call("board.commands.ImportSpecctraSession", board=k.board, session_path=p)
    finally:
        os.unlink(p)
    if r.skipped_count:
        sys.exit("error: KiCad did not find %d of the footprints; nothing was written" % r.skipped_count)
    if loose:
        k.update(k.board, loose)


def session_places(s):
    """{reference: (x mm, y mm)} from a session's placement section."""
    i = s.find("(placement")
    j = s.find("(routes")
    if i < 0:
        return {}
    part = s[i:j if j > i else None]
    m = re.search(r"\(resolution\s+um\s+(\d+)\)", part) or re.search(r"\(resolution\s+um\s+(\d+)\)", s)
    if not m:
        sys.exit("error: the session states no resolution in um")
    u = 1000.0 * int(m.group(1))
    return {a or b: (float(x) / u, -float(y) / u) for a, b, x, y in
            re.findall(r'\(place\s+(?:"([^"]*)"|([^\s()"]+))\s+(-?[\d.]+)\s+(-?[\d.]+)', part)}


def drop_section(s, name):
    i = s.find("(" + name)
    if i < 0:
        return s
    depth, j, q = 0, i, False
    while True:
        c = s[j]
        if c == '"':
            q = not q
        elif not q:
            depth += (c == "(") - (c == ")")
            if depth == 0:
                return s[:i] + s[j + 1:]
        j += 1


def layer_names(k):
    d = kiapi.msg("board.types.Track").DESCRIPTOR.fields_by_name["layer"].enum_type
    r = k.call("board.commands.GetBoardEnabledLayers", board=k.board)
    return [d.values_by_number[l].name[3:].replace("_", ".") for l in r.layers
            if d.values_by_number[l].name.endswith("_Cu")]


# ------------------------------------------------------------------ commands

def c_info(k, a):
    fps, cu, nets = footprints(k), copper(k), k.call("board.commands.GetNets", board=k.board).nets
    vias = [i for i in cu if i.DESCRIPTOR.name == "Via"]
    zones = k.items(k.board, "KOT_PCB_ZONE")
    print("format %d, copper layers %s" % (file_version(a.board), " ".join(layer_names(k))))
    print("%d footprints, %d nets, %d tracks, %d vias, %d zones (%d filled)" % (
        len(fps), len([n for n in nets if n.name]), len(cu) - len(vias), len(vias), len(zones),
        len([z for z in zones if z.filled])))


def c_update(k, a):
    st = kiapi.msg("common.commands.ForwardAnnotationSettings", dry_run=a.dry_run, update_fields=True,
                   update_footprints=True, delete_extra_footprints=a.delete_extra,
                   match_mode=kiapi.enum("AMM_REFERENCE" if a.by_reference else "AMM_UUID"))
    before = {f.id.value for f in footprints(k)}
    r = k.call("common.commands.UpdateBoardFromSchematic", board=k.board, schematic=k.schematic, settings=st)
    for line in r.report.splitlines():
        if line.strip() and not line.startswith("Processing symbol"):
            print("  " + line.strip())
    if r.error_count:
        sys.exit("error: %d errors; nothing was written" % r.error_count)
    if a.dry_run:
        return
    new = [f for f in footprints(k) if f.id.value not in before]
    if new:                       # KiCad puts them all on one spot at the origin; lay them in a row left of the board
        have = [f for f in footprints(k) if f.id.value in before]
        x = min([f.position.x_nm for f in have] or [100 * NM]) - 30 * NM
        y = min([f.position.y_nm for f in have] or [100 * NM])
        move_parts(k, {ref(f): ((x - 15 * NM * (i // 10)) / NM, (y + 10 * NM * (i % 10)) / NM, 0, "front")
                       for i, f in enumerate(new)})
        print("new, waiting left of the board to be placed: " + " ".join(sorted(ref(f) for f in new)))
    write_back(k, a)


def c_import(k, a):
    if not os.path.isfile(a.session):
        sys.exit("error: no such file: %s" % a.session)
    places, p = normalise_session(a.session, layer_names(k))
    try:
        have = {ref(f): (f.position.x_nm / NM, f.position.y_nm / NM) for f in footprints(k)}
        for r, (x, y) in places.items():          # a router does not move parts: a difference means a wrong file
            if r in have and max(abs(have[r][0] - x), abs(have[r][1] - y)) > 0.01:
                sys.exit("error: the session has %s at %.3f, %.3f but the board at %.3f, %.3f; it belongs to another "
                         "version of the board; nothing was written" % (r, x, y, *have[r]))
        if places and len(set(places) & set(have)) < len(places) / 2:
            sys.exit("error: most parts of the session are not on this board; nothing was written")
        r = k.call("board.commands.ImportSpecctraSession", board=k.board, session_path=p)
    finally:
        os.unlink(p)
    if r.report.strip():
        print(r.report.strip())
    if r.skipped_count:
        sys.exit("error: %d session items do not fit this board (wrong or changed board?); nothing was written"
                 % r.skipped_count)
    cu = copper(k)
    v = len([i for i in cu if i.DESCRIPTOR.name == "Via"])
    print("board now has %d tracks and %d vias" % (len(cu) - v, v))
    if not a.no_refill:
        refill(k)
    write_back(k, a)


def c_refill(k, a):
    refill(k)
    write_back(k, a)


PLANE = "auto-plane "        # name of the zones made here: planes() replaces them, a router run drops them first
POUR = {"clearance": 0.25, "min": 0.2, "gap": 0.3, "spoke": 0.4}          # mm


def plane_args(k, wanted):
    """[(net, [layer, ...])] from NET[:LAYER,...] strings; checked against the board. Default: GND on both outer layers."""
    names, nets = layer_names(k), {n.name for n in k.call("board.commands.GetNets", board=k.board).nets if n.name}
    out = []
    for w in wanted or ["GND"]:
        net, _, ls = w.partition(":")
        layers = ls.split(",") if ls else ["F.Cu", "B.Cu"]
        if net not in nets:
            near = sorted(n for n in nets if re.search(r"gnd|vss|(^|/)0v", n, re.I))
            sys.exit("error: no net %s for a copper plane; %sname it with --plane NET[:LAYER,...]; nothing was written"
                     % (net, "ground-like nets here: %s; " % " ".join(near) if near else ""))
        if set(layers) - set(names):
            sys.exit("error: no copper layer %s; the board has %s" % (" ".join(sorted(set(layers) - set(names))), " ".join(names)))
        out.append((net, layers))
    if not wanted:
        more = sorted(n for n in nets if n != "GND" and re.search(r"(^|/|[_-])[A-Z]{1,3}GND$|GND[A-Z]$|(^|/)0V", n))
        if more:
            print("warning: other grounds on this board (%s): if one is isolated from GND, keep the GND plane out of its "
                  "area with a rule area, or name the planes with --plane" % " ".join(more))
    return out


def remove_planes(k):
    z = [i for i in k.items(k.board, "KOT_PCB_ZONE") if i.name.startswith(PLANE)]
    delete(k, z)
    return len(z)


def add_planes(k, planes):
    """Pours over the whole board on these layers, below every pour that is already there. KiCad clips them to the board
    edge, keeps clearances and rule areas, and drops pieces that touch no pad or via of the net. Returns the names made."""
    remove_planes(k)
    enum = kiapi.enum
    box = k.call("board.commands.GetBoardBoundingBox", board=k.board, mode=enum("BBBM_BOARD_EDGES_ONLY")).box
    if box.size.x_nm <= 0 or box.size.y_nm <= 0:
        sys.exit("error: the board has no outline on Edge.Cuts; nothing was written")
    x0, y0 = box.position.x_nm, box.position.y_nm
    x1, y1 = x0 + box.size.x_nm, y0 + box.size.y_nm
    zones = [z for z in k.items(k.board, "KOT_PCB_ZONE") if z.type == enum("ZT_COPPER")]
    new, made = [], []
    for net, layers in planes:
        for layer in layers:
            num = enum("BL_" + layer.replace(".", "_"))
            # A pour of the net that is there already has the shape its designer wanted, e.g. ending at an isolation gap.
            if any(z.copper_settings.net.name == net and num in z.layers for z in zones):
                print("%s keeps its own %s pour" % (layer, net))
                continue
            if any(m.endswith(" " + layer) for m in made):
                sys.exit("error: two planes for layer %s; nothing was written" % layer)
            z = kiapi.msg("board.types.Zone", type=enum("ZT_COPPER"), layers=[num], name=PLANE + net + " " + layer, priority=0)
            pg = z.outline.polygons.add().outline
            pg.closed = True
            for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
                pg.nodes.add().point.CopyFrom(kiapi.msg("common.types.Vector2", x_nm=x, y_nm=y))
            c = z.copper_settings
            c.net.name = net
            c.clearance.value_nm, c.min_thickness.value_nm = int(POUR["clearance"] * NM), int(POUR["min"] * NM)
            c.connection.zone_connection = enum("ZCS_THERMAL")
            c.connection.thermal_spokes.width.value_nm = int(POUR["spoke"] * NM)
            c.connection.thermal_spokes.gap.value_nm = int(POUR["gap"] * NM)
            c.island_mode, c.fill_mode = enum("IRM_ALWAYS"), enum("ZFM_SOLID")
            z.border.style, z.border.pitch.value_nm = enum("ZBS_DIAGONAL_EDGE"), int(0.5 * NM)
            new.append(z)
            made.append(net + " " + layer)
    if new:
        busy = {n for z in new for n in z.layers}
        if any(z.priority == 0 and busy & set(z.layers) for z in zones):       # make room below the existing pours
            for z in zones:
                z.priority += 1
            k.update(k.board, zones)
        h = kiapi.msg("common.types.ItemHeader", document=k.board)
        r = k.call("common.commands.CreateItems", header=h, items=[kiapi.pack(z) for z in new])
        bad = [c for c in r.created_items if c.status.code != enum("ISC_OK")]
        if bad or len(r.created_items) != len(new):
            sys.exit("error: KiCad did not accept a plane: %s; nothing was written" % (bad[0].status if bad else "?"))
    refill(k)
    empty = [z.name[len(PLANE):] for z in k.items(k.board, "KOT_PCB_ZONE") if z.name.startswith(PLANE)
             and not any(len(f.shapes.polygons) for f in z.filled_polygons)]
    if empty:
        print("warning: nothing to fill for %s: no pad or via of the net on that layer has room around it" % ", ".join(empty))
    return made


def c_planes(k, a):
    if a.remove:
        print("removed %d planes" % remove_planes(k))
        refill(k)
    else:
        made = add_planes(k, plane_args(k, a.plane))
        print("planes: " + (", ".join(made) or "none needed"))
    write_back(k, a)


def c_unroute(k, a):
    names = set(a.net or [])
    known = {n.name for n in k.call("board.commands.GetNets", board=k.board).nets}
    if names - known:
        sys.exit("error: no such net: %s" % " ".join(sorted(names - known)))
    lock = kiapi.enum("LS_LOCKED")
    d = [i for i in copper(k) if i.locked != lock and (not names or i.net.name in names)]
    delete(k, d)
    print("deleted %d tracks and vias" % len(d))
    write_back(k, a)


def c_positions(k, a):
    b = kiapi.enum("BL_B_Cu")
    out = {ref(f): {"x": f.position.x_nm / NM, "y": f.position.y_nm / NM,
                    "rot": round(f.orientation.value_degrees, 6), "side": "back" if f.layer == b else "front"}
           for f in footprints(k)}
    s = json.dumps(dict(sorted(out.items())), indent=1)
    if a.output:
        with open(a.output, "w") as fh:
            fh.write(s + "\n")
    else:
        print(s)


def c_place(k, a):
    with open(a.file) as fh:
        want = json.load(fh)
    have = {ref(f): f for f in footprints(k)}
    if set(want) - set(have):
        sys.exit("error: not on the board: %s" % " ".join(sorted(set(want) - set(have))))
    back, moves = kiapi.enum("BL_B_Cu"), {}
    for r, p in want.items():
        f = have[r]
        now = (f.position.x_nm / NM, f.position.y_nm / NM, f.orientation.value_degrees, "back" if f.layer == back else "front")
        new = (p["x"], p["y"], p.get("rot", now[2]), p.get("side", now[3]))
        if new[3] not in ("front", "back"):
            sys.exit("error: %s: side is front or back" % r)
        if (abs(new[0] - now[0]) > 1e-6 or abs(new[1] - now[1]) > 1e-6 or new[3] != now[3]
                or abs((new[2] - now[2] + 180) % 360 - 180) > 1e-5):
            moves[r] = new
    print("%d to move" % len(moves))
    if moves:
        nets = {i.id.value: i.net.name for i in copper(k)}
        move_parts(k, moves)
        other = [i for i in copper(k) if i.net.name != nets.get(i.id.value)]
        if other:
            print("warning: %d tracks or vias left behind by moved parts now touch other nets and took them over (%s). "
                  "Unroute those nets, or place before routing."
                  % (len(other), ", ".join(sorted({"%s -> %s" % (nets.get(i.id.value), i.net.name) for i in other}))))
        write_back(k, a)


def _outline(poly):
    """Points of a polygon outline, arcs as short chords."""
    pts = []
    for n in poly.outline.nodes:
        if n.HasField("arc"):
            (x1, y1), (x2, y2), (x3, y3) = [(p.x_nm / NM, p.y_nm / NM) for p in (n.arc.start, n.arc.mid, n.arc.end)]
            d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
            if abs(d) < 1e-12:
                pts += [(x1, y1), (x3, y3)]
                continue
            s1, s2, s3 = x1 * x1 + y1 * y1, x2 * x2 + y2 * y2, x3 * x3 + y3 * y3
            cx = (s1 * (y2 - y3) + s2 * (y3 - y1) + s3 * (y1 - y2)) / d
            cy = (s1 * (x3 - x2) + s2 * (x1 - x3) + s3 * (x2 - x1)) / d
            r, a1 = math.hypot(x1 - cx, y1 - cy), math.atan2(y1 - cy, x1 - cx)
            am, a3 = (math.atan2(y2 - cy, x2 - cx) - a1) % (2 * math.pi), (math.atan2(y3 - cy, x3 - cx) - a1) % (2 * math.pi)
            if am > a3:
                a3 -= 2 * math.pi
            pts += [(cx + r * math.cos(a1 + a3 * i / 32), cy + r * math.sin(a1 + a3 * i / 32)) for i in range(33)]
        else:
            pts.append((n.point.x_nm / NM, n.point.y_nm / NM))
    return pts


def _dist(x, y, pts):
    """Distance from a point to the polygon's edge, negative inside."""
    best, inside = 1e9, False
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        dx, dy = x2 - x1, y2 - y1
        n = dx * dx + dy * dy
        t = 0 if n == 0 else max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / n))
        best = min(best, math.hypot(x - x1 - t * dx, y - y1 - t * dy))
        if (y1 > y) != (y2 > y) and x < dx * (y - y1) / dy + x1:
            inside = not inside
    return -best if inside else best


def via_pads(k, clearance, allow=()):
    """[(gap mm, x, y, via net, 'REF.PAD', pad net)] of vias nearer than clearance to a pad's copper, same net included."""
    pads = {}
    for f in footprints(k):
        for it in f.definition.items:
            if it.type_url.endswith(".Pad"):
                p = kiapi.unpack(it)
                if not {kiapi.enum("BL_F_Cu"), kiapi.enum("BL_B_Cu")} & set(p.pad_stack.layers):
                    continue                        # paste or mask only: no copper
                pads[p.id.value] = ("%s.%s" % (ref(f), p.number), p.net.name, p.id)
    shapes = []
    for layer in ("BL_F_Cu", "BL_B_Cu"):
        r = k.call("board.commands.GetPadShapeAsPolygon", board=k.board, pads=[p[2] for p in pads.values()],
                   layer=kiapi.enum(layer))
        for pid, poly in zip(r.pads, r.polygons):
            pts = _outline(poly)
            if pts:
                xs, ys = [q[0] for q in pts], [q[1] for q in pts]
                shapes.append((pads[pid.value], pts, min(xs), min(ys), max(xs), max(ys)))
    found = {}
    for v in k.items(k.board, "KOT_PCB_VIA"):
        x, y = v.position.x_nm / NM, v.position.y_nm / NM
        rad = max(l.size.x_nm for l in v.pad_stack.copper_layers) / 2 / NM
        reach = rad + clearance
        for (name, net, _), pts, x0, y0, x1, y1 in shapes:
            if name in allow or x < x0 - reach or x > x1 + reach or y < y0 - reach or y > y1 + reach:
                continue
            gap = _dist(x, y, pts) - rad
            key = (x, y, name)
            if gap < clearance - 1e-6 and gap < found.get(key, (9,))[0]:
                found[key] = (gap, x, y, v.net.name, name, net)
    return sorted(found.values())


def c_viapads(k, a):
    bad = via_pads(k, a.clearance, set(a.allow or []))
    for gap, x, y, net, name, pnet in bad:
        print("  via %s at %.3f, %.3f %s %s [%s]%s" % (net, x, y, "is under" if gap < 0 else "is %.3f mm from" % gap,
              name, pnet, "" if net != pnet else " same net"))
    under = len([b for b in bad if b[0] < 0])
    print("%d vias under pads, %d nearer than %.2f mm" % (under, len(bad) - under, a.clearance))
    return 1 if bad else 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, writes, *extra):
        s = sub.add_parser(name)
        s.set_defaults(fn=fn)
        s.add_argument("board")
        for args, kw in extra:
            s.add_argument(*args, **kw)
        if writes:
            s.add_argument("-o", "--output", help="write here instead of in place")
            s.add_argument("--format", choices=("keep", "10", "11"), default="keep")
    flag = {"action": "store_true"}
    add("info", c_info, False)
    add("update", c_update, True, (["schematic"], {"nargs": "?"}), (["--dry-run"], flag), (["--delete-extra"], flag),
        (["--by-reference"], flag))
    add("import-ses", c_import, True, (["session"], {}), (["--no-refill"], flag))
    add("refill", c_refill, True)
    add("planes", c_planes, True, (["--plane"], {"action": "append", "metavar": "NET[:LAYER,...]"}), (["--remove"], flag))
    add("unroute", c_unroute, True, (["--net"], {"action": "append"}))
    add("positions", c_positions, False, (["-o", "--output"], {}))
    add("place", c_place, True, (["file"], {}))
    add("via-pads", c_viapads, False, (["--clearance"], {"type": float, "default": 0.30}),
        (["--allow"], {"action": "append", "metavar": "REF.PAD"}))
    a = p.parse_args()
    files = [a.board]
    if a.cmd == "update":
        files.append(a.schematic or os.path.splitext(a.board)[0] + ".kicad_sch")
    try:
        with kiapi.Session(*files) as k:
            sys.exit(a.fn(k, a))
    except (kiapi.ApiError, ConnectionError) as e:
        sys.exit("error: %s; nothing was written" % e)


if __name__ == "__main__":
    main()
