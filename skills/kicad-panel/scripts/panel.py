#!/usr/bin/env python3
"""Cut contours and single-pass laser artwork for rectangular aluminium faceplates."""

import argparse, itertools, json, math
from pathlib import Path
import ezdxf
import cairosvg
from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath
from shapely.geometry import LineString, Polygon, Point, box
from shapely.ops import unary_union


def require(test, reason):
    if not test:
        raise ValueError(reason)


def rounded(x, y, w, h, r):
    # Counterclockwise bulges belong to the start of each quarter circle.
    q = math.tan(math.pi / 8)
    return [
        (x + r, y, 0),
        (x + w - r, y, q),
        (x + w, y + r, 0),
        (x + w, y + h - r, q),
        (x + w - r, y + h, 0),
        (x + r, y + h, q),
        (x, y + h - r, 0),
        (x, y + r, q),
    ]


def lettering(text, x, y, height, slant=0):
    require(text.strip() and height > 0, "Missing text or invalid cap height")
    font = FontProperties(family="DejaVu Sans", weight="bold")
    path = TextPath((0, 0), text, prop=font, size=100)
    bb = path.get_extents()
    scale = height / bb.height

    def warp(u, v):
        a = (u - bb.xmin - bb.width / 2) * scale
        b = (v - bb.ymin - bb.height / 2) * scale
        return (x + a + slant * b, y + b)

    rings = [
        Polygon([warp(u, v) for u, v in ring]).buffer(0) for ring in path.to_polygons()
    ]
    # Preserve letter counters even when text is imported as paths.
    result = Polygon()
    for ring in rings:
        result = result.symmetric_difference(ring)
    return result


def polygons(shape):
    if shape.is_empty:
        return
    if shape.geom_type == "Polygon":
        yield shape
    else:
        for child in shape.geoms:
            yield from polygons(child)


def svgpath(shape, h):
    parts = []
    for poly in polygons(shape):
        for ring in [poly.exterior, *poly.interiors]:
            parts.append(
                "M"
                + "L".join(f"{x:.4f} {h-y:.4f}" for x, y in list(ring.coords)[:-1])
                + "Z"
            )
    return '<path fill-rule="evenodd" d="' + "".join(parts) + '"/>'


def build(cfg, d):
    d = Path(d)
    w, h = cfg["size"]
    gauge = cfg.get("thickness", 2)
    tool = cfg.get("mill", 2)
    require(min(w, h, gauge, tool) > 0, "Dimensions must be positive")
    stock = box(0, 0, w, h)
    doc = ezdxf.new("R2010", units=4)
    doc.layers.add("CUT", color=7)
    m = doc.modelspace()
    attrs = {"layer": "CUT"}
    m.add_lwpolyline([(0, 0), (w, 0), (w, h), (0, h)], close=True, dxfattribs=attrs)
    cuts = {}
    keep = {}
    notes = [
        f"{cfg['product']}    {w} × {h} × {gauge} mm black anodized aluminium",
        "Operator view. DXF in mm from lower left. Nominal profiles. Apply CAM compensation once.",
        f"Ø{tool} mm end mill. Keep outside corners square. Clear internal profiles before releasing the perimeter.",
        "Panel-mark.svg is one laser pass. Black paths indicate exposed natural aluminium. No ink.",
    ]
    area = w * h
    drills = []
    for f in cfg.get("holes", []):
        name = f["id"]
        require(name not in cuts, "Duplicate " + name)
        x, y = f["center"]
        dia = f["diameter"]
        head = f.get("head", dia)
        require(0 < dia <= head, "Check hole and bearing diameter " + name)
        m.add_circle((x, y), dia / 2, dxfattribs=attrs)
        cuts[name] = Point(x, y).buffer(dia / 2, quad_segs=96)
        keep[name] = Point(x, y).buffer(head / 2, quad_segs=96)
        area -= math.pi * (dia / 2) ** 2
        if dia <= tool:
            drills.append(name)
        notes.append(f"{name}  Ø{dia:g}  center {x:g}, {y:g}  reserved Ø{head:g}")
    for f in cfg.get("windows", []):
        name = f["id"]
        require(name not in cuts, "Duplicate " + name)
        x, y, a, b = f["rect"]
        r = f.get("radius", tool / 2)
        require(
            r >= tool / 2 and min(a, b) > 2 * r,
            "Window needs a machinable inside radius and positive straight runs "
            + name,
        )
        cuts[name] = keep[name] = box(x + r, y + r, x + a - r, y + b - r).buffer(
            r, quad_segs=96
        )
        area -= a * b - (4 - math.pi) * r * r
        m.add_lwpolyline(
            rounded(x, y, a, b, r), format="xyb", close=True, dxfattribs=attrs
        )
        notes.append(f"{name}  origin {x:g}, {y:g}  size {a:g} × {b:g}  R{r:g}")
        if "envelope" in f:
            u, v, dx, dy = f["envelope"]
            plug = box(u, v, u + dx, v + dy)
            require(
                min(dx, dy) > 0 and cuts[name].contains(plug),
                name + " envelope clips opening or corner",
            )
            margin = plug.distance(cuts[name].boundary)
            require(margin > 0, name + " envelope touches edge")
            notes.append(
                f"{name}  minimum projected envelope clearance {margin:.3f} mm. Verify mated plug and stack tolerance."
            )
    if drills:
        notes.append(
            "Drill separately or qualify a matching center-cutting plunge where appropriate. No profiling allowance on "
            + ", ".join(drills)
            + "."
        )
    webs = []
    for name, c in cuts.items():
        require(
            stock.contains(keep[name]), "Hole, head or window outside plate " + name
        )
        webs.append((stock.boundary.distance(c), name + " to edge"))
    for a, b in itertools.combinations(cuts, 2):
        webs.append((cuts[a].distance(cuts[b]), a + " to " + b))
        require(
            keep[a].disjoint(keep[b]), "Overlapping hardware or cuts " + a + " / " + b
        )
    if webs:
        gap, where = min(webs)
        require(gap > 0, "Cuts touch at " + where)
        notes.append(f"Minimum web {gap:.3f} mm at {where}.")
        for gap, where in sorted(webs):
            if gap < cfg.get("review_web", 1.0) - 1e-5:
                notes.append(
                    f"REVIEW thin web {gap:.3f} mm at {where}. Confirm with shop before cutting."
                )
    marks = []

    def add(name, obj):
        require(not obj.is_empty and stock.contains(obj), "Mark outside panel " + name)
        for n, b in [("edge", stock.boundary), *keep.items()]:
            require(
                obj.distance(b) >= clearance and obj.disjoint(b),
                f"{name} too close to {n}",
            )
        for n, b in marks:
            require(obj.disjoint(b), f"Overlapping marks {name} and {n}")
        marks.append((name, obj))

    clearance = cfg.get("mark_clearance", 0.25)
    require(clearance >= 0, "Negative mark clearance")
    title = cfg["title"]
    add("Product", lettering(cfg["product"], *title, slant=0.18))
    for label in cfg.get("labels", []):
        add(label[0], lettering(*label))
    for i, line in enumerate(cfg.get("lines", [])):
        width, *pts = line
        require(width > 0, "Invalid line width")
        add(
            "Trace " + str(i),
            LineString(pts).buffer(width / 2, cap_style="flat", join_style="mitre"),
        )
    for i, coords in enumerate(cfg.get("accents", [])):
        poly = Polygon(coords)
        require(poly.is_valid, "Invalid accent")
        add("Accent " + str(i), poly)
    ink = unary_union([geom for _, geom in marks])
    face = stock.difference(unary_union(list(cuts.values())))
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">'
    mark = svgpath(ink, h)

    def render(color, body=""):
        return svg + body + f'<g fill="{color}">' + mark + "</g></svg>"

    mask = render("#000000")
    preview = render("#d0d1cc", '<g fill="#101214">' + svgpath(face, h) + "</g>")
    d.mkdir(exist_ok=True, parents=True)
    doc.saveas(d / "Panel-cut.dxf")
    read = ezdxf.readfile(d / "Panel-cut.dxf")
    require(read.units == 4 and not read.audit().has_errors, "DXF readback failed")
    shapes = list(read.modelspace())
    require(
        len(shapes) == len(cuts) + 1
        and all(
            e.dxf.layer == "CUT" and (e.dxftype() == "CIRCLE" or e.closed)
            for e in shapes
        ),
        "Expected closed CUT profiles",
    )
    (d / "Panel-mark.svg").write_text(mask)
    (d / "Panel-preview.svg").write_text(render("#d0d1cc"))
    (d / "Panel-proof.svg").write_text(preview)
    cairosvg.svg2png(
        bytestring=preview.encode(),
        write_to=str(d / "Panel-proof.png"),
        output_width=1800,
        background_color="#a3afba",
    )
    notes.append(
        f"Nominal net area {area:.5f} mm². Check solid volume against {area*gauge:.5f} mm³."
    )
    notes.append(
        f"Marking clearance ≥ {clearance:g} mm from cuts, specified heads and edges. Confirm minimum line and text widths on a coupon."
    )
    (d / "Panel-checks.txt").write_text("\n".join(notes) + "\n")
    return area * gauge


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("config", type=Path)
    p.add_argument("-o", "--out", type=Path, required=True)
    args = p.parse_args()
    build(json.loads(args.config.read_text()), args.out)
    print((args.out / "Panel-checks.txt").read_text())
