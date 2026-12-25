#!/usr/bin/env python3
"""Read a saved KiCad board. Produce two views, a fixture table and a shared legend."""

import argparse, csv, html, itertools, json, math, re, sys
from pathlib import Path

INK, SUB, SWD, RAIL, CTRL, BUS = (
    "#16324b",
    "#405e73",
    "#6a49a3",
    "#b54a17",
    "#04766e",
    "#1659ad",
)


def parse(text):
    stack = [[]]
    for m in re.finditer(r'"(?:[^"\\]|\\.)*"|[()]|[^"()\s]+', text):
        s = m[0]
        if s == "(":
            stack[-1].append([])
            stack.append(stack[-1][-1])
        elif s == ")":
            if len(stack) == 1:
                raise ValueError("extra closing parenthesis")
            stack.pop()
        else:
            stack[-1].append(json.loads(s) if s.startswith('"') else s)
    if len(stack) != 1 or len(stack[0]) != 1 or stack[0][0][0] != "kicad_pcb":
        raise ValueError("expected one complete kicad_pcb")
    return stack[0][0]


def children(a, k):
    return [v for v in a if isinstance(v, list) and v and v[0] == k]


def first(a, k):
    return next(iter(children(a, k)), [k])


def xy(a, k):
    x, y = first(a, k)[1:3]
    return float(x), float(y)


def outline(board):
    # Centreline bounds. Include cardinal extrema of an arc even when its mid
    # point is not halfway round the sweep.
    pts = []
    for e in board:
        if not isinstance(e, list) or first(e, "layer")[1:] != ["Edge.Cuts"]:
            continue
        if e[0] in ("gr_line", "gr_rect"):
            pts.extend([xy(e, "start"), xy(e, "end")])
        elif e[0] == "gr_poly":
            pts.extend(
                (float(p[1]), float(p[2])) for p in children(first(e, "pts"), "xy")
            )
        elif e[0] in ("gr_circle", "gr_arc"):
            x, y = xy(e, "end")
            if e[0] == "gr_circle":
                a, b = xy(e, "center")
                include = lambda angle: True
            else:
                u, v = xy(e, "start")
                p, q = xy(e, "mid")
                pts.extend([(u, v), (x, y), (p, q)])
                d = 2 * ((p - u) * (y - v) - (q - v) * (x - u))
                if not d:
                    raise ValueError("degenerate arc")
                m = (p - u) ** 2 + (q - v) ** 2
                n = (x - u) ** 2 + (y - v) ** 2
                a = u + (m * (y - v) - n * (q - v)) / d
                b = v + (n * (p - u) - m * (x - u)) / d
                start = math.atan2(v - b, u - a)
                mid = (math.atan2(q - b, p - a) - start) % math.tau
                end = (math.atan2(y - b, x - a) - start) % math.tau

                def include(angle):
                    return ((angle - start) % math.tau <= end) == (mid <= end)

            r = math.hypot(x - a, y - b)
            for i, (dx, dy) in enumerate([(1, 0), (0, 1), (-1, 0), (0, -1)]):
                if include(i * math.pi / 2):
                    pts.append((a + r * dx, b + r * dy))
        else:
            raise ValueError("unsupported outline item " + e[0])
    if not pts:
        raise ValueError("missing board-level Edge.Cuts")
    X, Y = zip(*pts)
    return min(X), min(Y), max(X), max(Y)


def extract(board, config):
    bounds = outline(board)
    left, top, right, bottom = bounds
    ids = {n[1]: n[2] for n in children(board, "net") if len(n) > 2}
    contacts = {}
    context = []
    for f in children(board, "footprint"):
        props = {
            p[1].lower(): p[2] for k in ["fp_text", "property"] for p in children(f, k)
        }
        ref = props.get("reference", "")
        if not ref:
            raise ValueError("missing footprint reference")
        if any(
            isinstance(v, list) and first(v, "layer")[1:] == ["Edge.Cuts"] for v in f
        ):
            raise ValueError("verify footprint-defined outline in KiCad first")
        x, y = xy(f, "at")
        at = first(f, "at")
        angle = math.radians(
            float(at[3]) if len(at) > 3 and isinstance(at[3], str) else 0
        )
        test = bool(re.fullmatch(config.get("pattern", r"TP\d+"), ref))
        pads = children(f, "pad")
        if test and (len(pads) != 1 or ref in contacts):
            raise ValueError(ref + " needs a unique reference and one pad")
        for p in pads:
            u, v = xy(p, "at")
            X = round(x + math.cos(angle) * u + math.sin(angle) * v, 6)
            Y = round(y - math.sin(angle) * u + math.cos(angle) * v, 6)
            layers = set(first(p, "layers")[1:])
            w, h = xy(p, "size")
            if not test:
                for side in "FB":
                    if side + ".Cu" in layers or "*.Cu" in layers:
                        context.append((side, X, Y, w, h, ref, p[2] == "np_thru_hole"))
                continue
            faces = [s for s in "FB" if s + ".Cu" in layers]
            if (
                len(faces) != 1
                or layers != {faces[0] + ".Cu", faces[0] + ".Mask"}
                or p[2] != "smd"
            ):
                raise ValueError(
                    ref + " needs one exposed copper face with matching mask, no paste"
                )
            if (
                p[3] not in ("circle", "oval", "rect", "roundrect")
                or first(p, "options")[1:]
            ):
                raise ValueError(ref + " unsupported pad shape")
            if not left <= X <= right or not top <= Y <= bottom:
                raise ValueError(ref + " outside outline bounds")
            net = first(p, "net")[1:]
            name = net[-1] if net else ""
            if len(net) == 1:
                name = ids.get(name, name)
            if not name or name.startswith("unconnected-"):
                raise ValueError(ref + " has no connected net")
            contacts[ref] = (name, faces[0], X, Y, w, h, p[3])
    if not contacts:
        raise ValueError("no matching test pads, check the reference pattern")
    return bounds, contacts, context


def category(n):
    n = n.split("/")[-1].upper()
    if "GND" in n or n in ("0V", "VSS"):
        return "Returns", SUB
    if re.match("SWD|SWCLK|NRST|VTREF|JTAG", n):
        return "Programming", SWD
    if re.match("[+-]|VCC|VDD|VREF|VBAT|[0-9]+V", n):
        return "Supply rails", RAIL
    if re.match("WD|RESET|EN|FAULT|ALERT|RUN", n):
        return "Supervision", CTRL
    return "Signals", BUS


def groups(contacts, cfg):
    grouped = {}
    colors = {}
    for title, refs in cfg.get("groups", {}).items():
        for r in refs:
            if r not in contacts or r in colors:
                raise ValueError("unknown or duplicate contact " + r)
            grouped.setdefault(title, []).append(r)
            colors[r] = category(contacts[r][0])[1]
    for r in sorted(contacts, key=lambda r: re.sub(r"\d+", lambda m: m[0].zfill(9), r)):
        if r not in colors:
            title, colors[r] = category(contacts[r][0])
            grouped.setdefault(title, []).append(r)
    if "nets" in cfg and cfg["nets"] != {r: p[0] for r, p in contacts.items()}:
        raise ValueError("contact list or net changed, review project profile")
    colors.update(cfg.get("colors", {}))
    if any(not re.fullmatch("#[0-9a-fA-F]{6}", c) for c in colors.values()):
        raise ValueError("expected #rrggbb")
    return grouped, colors


def layout(title, bounds, contacts, context, cfg):
    left, top, right, bottom = bounds
    w, h = right - left, bottom - top
    scale = min(700 / w, 560 / h)
    grouped, colors = groups(contacts, cfg)
    columns = [
        (title if i == 0 else title + " …", rs[i : i + 10])
        for title, rs in grouped.items()
        for i in range(0, len(rs), 10)
    ]
    rows = [columns[i : i + 5] for i in range(0, len(columns), 5)]
    footer = 814 + sum(78 + 38 * max(len(v) for t, v in row) for row in rows)
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1570" height="{footer+110}" font-family="DejaVu Sans" viewBox="0 0 1570 {footer+110}"><rect width="100%" height="100%" fill="white"/>'
    ]

    def rect(x, y, a, b, c, r=3):
        svg.append(
            f'<rect x="{x:.2f}" y="{y:.2f}" width="{a:.2f}" height="{b:.2f}" rx="{r}" fill="{c}"/>'
        )

    def dot(x, y, r, c):
        svg.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r}" fill="{c}" stroke="white" stroke-width="1.5"/>'
        )

    def text(x, y, t, z=17, c=INK, mid=False, bold=True, limit=0):
        z = min(z, limit / max(1, 0.72 * len(t))) if limit else z
        svg.append(
            f'<text x="{x:.2f}" y="{y:.2f}" font-size="{z:.2f}" fill="{c}" font-weight="{700 if bold else 400}" text-anchor="{"middle" if mid else "start"}">{html.escape(t)}</text>'
        )

    text(42, 53, title + "    /    Probe map", 34, limit=1480)
    text(
        43,
        87,
        f"{w:g} × {h:g} mm    •    Numbered callouts point to pad centers. Flip the board left to right for the back view.",
        20,
        SUB,
        bold=False,
    )
    for side, x0 in [("F", 42), ("B", 828)]:

        def project(x, y):
            return (
                x0
                + 350
                + scale * (x - (left + right) / 2) * (1 if side == "F" else -1),
                436 + scale * (y - (top + bottom) / 2),
            )

        text(
            x0,
            135,
            "FRONT   /   component view" if side == "F" else "BACK   /   mirrored",
            20,
            SUB,
        )
        rect(
            x0 + 350 - w * scale / 2,
            436 - h * scale / 2,
            w * scale,
            h * scale,
            "#edf3f7",
            9,
        )
        for face, x, y, a, b, ref, hole in context:
            if side != face or not left <= x <= right or not top <= y <= bottom:
                continue
            X, Y = project(x, y)
            if hole:
                dot(X, Y, a * scale / 2, "#b4c9d6")
            else:
                rect(
                    X - a * scale / 2,
                    Y - b * scale / 2,
                    a * scale,
                    b * scale,
                    "#b4c9d6",
                    1,
                )
        for ref, color in cfg.get("landmarks", {}).items():
            pts = [
                project(x, y) for f, x, y, *_, r, _ in context if f == side and r == ref
            ]
            if not pts:
                continue
            if not re.fullmatch("#[0-9A-Fa-f]{6}", color):
                raise ValueError("invalid color")
            X, Y = [sum(z) / len(z) for z in zip(*pts)]
            if ref in cfg.get("markers", []):
                rect(X - 8, Y - 4, 16, 8, color)
                continue
            rect(X - 13, Y - 9, 26, 18, color)
            text(X, Y + 4, ref, 12, "white", True, limit=25)
        points = {
            r: project(x, y) for r, (n, f, x, y, *_) in contacts.items() if f == side
        }
        labels = []
        leaders = []

        def crosses(a, b, c, d):
            def turn(p, q, r):
                return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

            return (
                turn(a, b, c) * turn(a, b, d) < 0 and turn(c, d, a) * turn(c, d, b) < 0
            )

        def density(r):
            return sum(math.dist(points[r], q) < 51 for q in points.values())

        def gap(p, a, b):
            dx, dy = b[0] - a[0], b[1] - a[1]
            t = max(
                0,
                min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)),
            )
            return math.dist(p, (a[0] + t * dx, a[1] + t * dy))

        offsets = cfg.get("offsets", {})
        order = sorted(points, key=lambda r: (r not in offsets, -density(r), r))
        for ref in order:
            X, Y = points[ref]
            c = colors[ref]
            candidates = (
                (
                    X + radius * math.cos(i * math.pi / 12),
                    Y + radius * math.sin(i * math.pi / 12),
                )
                for radius in range(36, 190, 12)
                for i in range(24)
            )
            if ref in offsets:
                dx, dy = offsets[ref]
                candidates = [(X + dx, Y + dy)]
            for x, y in candidates:
                if not x0 + 12 <= x <= x0 + 688 or not 171 <= y <= 703:
                    continue
                if any(math.dist((x, y), p) < 32 for p in labels) or any(
                    math.dist((x, y), p) < 21 for p in points.values()
                ):
                    continue
                if any(crosses((X, Y), (x, y), p, q) for p, q in leaders):
                    continue
                if any(
                    gap(p, (X, Y), (x, y)) < 6
                    for key, p in points.items()
                    if key != ref
                ):
                    continue
                if any(
                    gap(q, (X, Y), (x, y)) < 16 or gap((x, y), p, q) < 16
                    for p, q in leaders
                ):
                    continue
                break
            else:
                raise ValueError("crowded callouts, split the map at " + ref)
            labels.append((x, y))
            leaders.append(((X, Y), (x, y)))
            svg.append(
                f'<path d="M{X:.2f} {Y:.2f}L{x:.2f} {y:.2f}" stroke="{c}" stroke-width="2.1"/>'
            )
        for ref, ((X, Y), (x, y)) in zip(order, leaders):
            dot(X, Y, 4.7, colors[ref])
            dot(x, y, 14, colors[ref])
            text(x, y + 5, ref.removeprefix("TP"), 14, "white", True, limit=25)
    y0 = 768
    for row in rows:
        for i, (label, rs) in enumerate(row):
            x = 42 + i * 305
            text(x, y0, label, 19, limit=270)
            rect(x, y0 + 15, 271, 2, "#c9d7e0")
            for j, r in enumerate(rs):
                y = y0 + 47 + 38 * j
                n, face = contacts[r][:2]
                rect(x, y - 20, 43, 26, colors[r], 6)
                text(x + 21, y - 1, r.removeprefix("TP"), 16, "white", True, limit=41)
                text(x + 57, y, cfg.get("names", {}).get(r, n), 18, limit=184)
                text(x + 249, y, face, 16, SUB)
        y0 += 78 + 38 * max(len(v) for t, v in row)
    rect(42, footer, 1486, 80, "#ebf3f5", 10)
    notes = cfg.get(
        "notes",
        [
            "CSV coordinates use the front-view top-left outline corner. X increases right and Y increases down.",
            "Check probe voltage limits and ground domains before connecting. Outline and component pads show approximate context.",
        ],
    )
    if len(notes) != 2:
        raise ValueError("provide exactly two notes")
    for j, t in enumerate(notes):
        text(
            64,
            footer + 31 + 29 * j,
            t,
            20 if not j else 19,
            INK if not j else SUB,
            bold=not j,
            limit=1430,
        )
    return "\n".join(svg + ["</svg>"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("board", type=Path)
    p.add_argument("-o", "--out", type=Path, required=True)
    p.add_argument("--config", type=Path)
    p.add_argument(
        "--allow-front",
        action="store_true",
        help="document an existing mixed-side design",
    )
    p.add_argument(
        "--pitch", type=float, default=0, help="minimum same-face centre spacing in mm"
    )
    p.add_argument("--png", action="store_true", help="also render with CairoSVG")
    args = p.parse_args()
    cfg = json.loads(args.config.read_text()) if args.config else {}
    bounds, contacts, context = extract(parse(args.board.read_text()), cfg)
    front = [r for r, pad in contacts.items() if pad[1] == "F"]
    if front and not args.allow_front:
        raise ValueError("B.Cu fixture required. Front contacts " + ", ".join(front))
    if not math.isfinite(args.pitch) or args.pitch < 0:
        raise ValueError("invalid pitch")
    for r, t in itertools.combinations(contacts, 2):
        a, b = contacts[r], contacts[t]
        if a[1] == b[1] and math.dist(a[2:4], b[2:4]) + 1e-6 < args.pitch:
            raise ValueError(f"{r} and {t} violate pitch")
    svg = layout(args.board.stem.upper(), bounds, contacts, context, cfg)
    if args.png:
        import cairosvg

        png = cairosvg.svg2png(bytestring=svg.encode())
    d = args.out
    d.mkdir(parents=True, exist_ok=True)
    (d / "probes.svg").write_text(svg, encoding="utf-8")
    if args.png:
        (d / "probes.png").write_bytes(png)
    with (d / "probes.csv").open("w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(
            [
                "Ref",
                "Net",
                "Face",
                "X mm",
                "Y mm",
                "KiCad X mm",
                "KiCad Y mm",
                "Width mm",
                "Height mm",
                "Shape",
            ]
        )
        for r in sorted(contacts, key=lambda v: (len(v), v)):
            n, side, x, y, w, h, shape = contacts[r]
            out.writerow(
                [
                    r,
                    n,
                    side,
                    round(x - bounds[0], 6),
                    round(y - bounds[1], 6),
                    x,
                    y,
                    w,
                    h,
                    shape,
                ]
            )
    print(
        f"{len(contacts)} contacts, {len(front)} front and {len(contacts)-len(front)} back"
    )


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError, TypeError, ImportError) as e:
        sys.exit(str(e))
