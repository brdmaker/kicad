#!/usr/bin/env python3
"""Build a self-contained board gallery with optional assembly solids and review files."""

import argparse, base64, html, io, json, math, mimetypes, os, re, shutil, struct, subprocess, sys, tempfile
from pathlib import Path
import cairosvg
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / "kicad-probe-map/scripts"))
from probe_map import parse, children, first, xy


def encoded(data, mime):
    return "data:" + mime + ";base64," + base64.b64encode(data).decode("ascii")


def triangles(path):
    raw = path.read_bytes()
    if len(raw) >= 84 and len(raw) == 84 + 50 * struct.unpack_from("<I", raw, 80)[0]:
        points = [
            row[i : i + 3]
            for row in struct.iter_unpack("<12fH", raw[84:])
            for i in [3, 6, 9]
        ]
    else:
        points = [
            tuple(map(float, l.split()[1:]))
            for l in raw.splitlines()
            if l.strip().startswith(b"vertex ")
        ]
    if (
        not points
        or len(points) % 3
        or any(len(p) != 3 or not all(map(math.isfinite, p)) for p in points)
    ):
        raise ValueError(f"Invalid triangular mesh in {path}")
    return points


def bounds(points):
    return [[round(f(v), 4) for v in zip(*points)] for f in [min, max]]


def indexed(points):
    ids = {}
    indices = [ids.setdefault(p, len(ids)) for p in points]
    return [[round(a, 5) for p in ids for a in p], indices]


def plots(cli, board, tmp, origin, extent):
    x, y = origin
    w, h = extent
    result = {}
    for side in "FB":
        size = tuple(max(1, round(n * 2048 / max(w, h))) for n in (w, h))
        img = Image.new("RGB", size, "#064739")
        for layer, col in [
            ("Cu", "#19775a"),
            ("Mask", "#eaca82"),
            ("Silkscreen", "#fffcea"),
        ]:
            path = tmp / f"{side}.{layer}.svg"
            subprocess.run(
                [
                    cli,
                    "pcb",
                    "export",
                    "svg",
                    str(board),
                    "-l",
                    side + "." + layer,
                    "--mode-single",
                    "--page-size-mode",
                    "1",
                    "--exclude-drawing-sheet",
                    "-o",
                    str(path),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            svg = path.read_text()
            # Page mode 1 retains absolute drawing coordinates. Both images
            # share front-view coordinates. The camera flips the back once.
            svg, n = re.subn(
                r'width="[^"]+mm"\s+height="[^"]+mm"\s+viewBox="[^"]+"',
                f'width="{w}mm" height="{h}mm" viewBox="{x} {y} {w} {h}"',
                svg,
                count=1,
            )
            if n != 1:
                raise ValueError(
                    "Unknown KiCad SVG page format. Verify the plot origin."
                )
            svg = re.sub(
                "#[0-9A-Fa-f]{6}",
                lambda m: "#081f20" if m[0].upper() == "#FFFFFF" else col,
                svg,
            )
            tile = Image.open(
                io.BytesIO(
                    cairosvg.svg2png(
                        bytestring=svg.encode(),
                        output_width=size[0],
                        output_height=size[1],
                    )
                )
            ).convert("RGBA")
            img.paste(tile, mask=tile.getchannel("A"))
        buf = io.BytesIO()
        img.save(buf, format="WEBP", quality=92)
        result[side] = encoded(buf.getvalue(), "image/webp")
    return result


def layout(board, x0, y1, pattern):
    nets = {n[1]: n[2] for n in children(board, "net") if len(n) > 2}
    fp = []
    probes = {}
    for f in children(board, "footprint"):
        props = {
            p[1].lower(): p[2] for k in ["fp_text", "property"] for p in children(f, k)
        }
        r = props.get("reference", "")
        if not r:
            raise ValueError("Missing reference")
        x, y = xy(f, "at")
        at = first(f, "at")
        deg = float(at[3]) if len(at) > 3 and isinstance(at[3], str) else 0.0
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        front = first(f, "layer")[1] == "F.Cu"
        pads = []
        for p in children(f, "pad"):
            u, v = xy(p, "at")
            X, Y = round(x - x0 + c * u + s * v, 5), round(y1 - y + s * u - c * v, 5)
            pa = first(p, "at")
            angle = float(pa[3]) if len(pa) > 3 and isinstance(pa[3], str) else 0.0
            drill = next(
                (
                    float(d)
                    for d in first(p, "drill")[1:]
                    if isinstance(d, str) and d != "oval"
                ),
                0,
            )
            pads.append([p[1], X, Y, *xy(p, "size"), angle, drill])
        if re.fullmatch(pattern, r):
            if len(pads) != 1 or r in probes:
                raise ValueError("Expected one unique pad for " + r)
            p = children(f, "pad")[0]
            net = first(p, "net")[1:]
            if not net:
                raise ValueError("Missing net on " + r)
            face = "F" if front else "B"
            if (
                set(first(p, "layers")[1:]) != {face + ".Cu", face + ".Mask"}
                or p[2] != "smd"
            ):
                raise ValueError(
                    r
                    + " needs exposed single-face copper without paste. Review the probe pattern."
                )
            probes[r] = [
                nets.get(net[0], net[0]) if len(net) == 1 else net[-1],
                *pads[0][1:3],
                front,
            ]
        if r not in probes and (
            "dnp" in first(f, "attr") or first(f, "dnp")[1:] == ["yes"]
        ):
            continue
        fp.append(
            [
                r,
                props.get("value", ""),
                f[1].split(":")[-1],
                round(x - x0, 5),
                round(y1 - y, 5),
                deg,
                front,
                pads,
            ]
        )
    return fp, probes


def extract(board, config):
    cli = os.environ.get("KICAD_CLI", "kicad-cli")
    root = parse(board.read_text())
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        path = tmp / "board.stl"
        subprocess.run(
            [
                cli,
                "pcb",
                "export",
                "stl",
                "--board-only",
                "--user-origin",
                "0x0mm",
                "-o",
                str(path),
                str(board),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        verts = triangles(path)
        # KiCad exports ASCII STL in mm with positive Y towards the top.
        (x0, neg_bottom, z0), (x1, neg_top, z1) = bounds(verts)
        w, h = round(x1 - x0, 4), round(neg_top - neg_bottom, 4)
        if min(w, h, z1 - z0) <= 0:
            raise ValueError("Empty board mesh")
        t = float(first(first(root, "general"), "thickness")[1])
        if t <= 0:
            raise ValueError("Invalid laminate thickness")
        fp, probes = layout(root, x0, -neg_bottom, config.get("pattern", r"TP\d+"))
        mesh = indexed(
            [(x - x0, y - neg_bottom, (z - z0) * t / (z1 - z0)) for x, y, z in verts]
        )
        result = dict(
            size=[w, h, t],
            fp=fp,
            probes=probes,
            mesh=mesh,
            **plots(cli, board, tmp, (x0, -neg_top), (w, h)),
        )
        print(
            "Board",
            result["size"],
            "mm, origin",
            x0,
            -neg_top,
            "mm,",
            len(fp),
            "footprints,",
            len(probes),
            "contacts",
        )
        return result


def mechanical(cfg, folder):
    result = []
    cache = {}
    for part in cfg.get("parts", []):
        path = folder / part["file"]
        if part["role"] not in ["base", "panel", "cover", "saddle", "rail", "pcb"]:
            raise ValueError("Unknown part role")
        if path.suffix.lower() in [".step", ".stp"]:
            import cadquery as cq

            if path not in cache:
                cache[path] = cq.importers.importStep(str(path)).solids().vals()
            solids = cache[path]
            if "index" not in part and len(solids) != 1:
                raise ValueError("Select a STEP solid index for " + str(path))
            solid = solids[part.get("index", 0)]
            vertices, faces = solid.tessellate(0.025, 0.25)
            xyz = [v.toTuple() for v in vertices]
            mesh = [
                [round(a, 5) for p in xyz for a in p],
                [i for tri in faces for i in tri],
            ]
        elif path.suffix.lower() == ".stl":
            xyz = triangles(path)
            mesh = indexed(xyz)
        else:
            raise ValueError("Use STEP or STL in assembled coordinates")
        bb = bounds(xyz)
        if "bounds" in part and any(
            abs(a - b) > 0.05
            for row, exp in zip(bb, part["bounds"], strict=True)
            for a, b in zip(row, exp, strict=True)
        ):
            raise ValueError("Unexpected part extents for " + part["name"] + str(bb))
        result.append(dict(part, file=path.name, mesh=mesh, bounds=bb))
    art = []
    for item in cfg.get("decals", []):
        if item["role"] not in {p["role"] for p in result}:
            raise ValueError("Decal needs a matching part")
        image = cairosvg.svg2png(url=str(folder / item["file"]), output_width=1800)
        art.append(dict(item, file=encoded(image, "image/png")))
    return dict(parts=result, decals=art)


def safe(name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
        raise ValueError("Use a plain file name: " + name)
    return name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("-o", "--out", type=Path, required=True)
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()
    cfg = json.loads(args.config.read_text()) if args.config else {}
    folder = args.config.resolve().parent if args.config else Path.cwd()
    out = args.out.resolve()
    out.mkdir(exist_ok=True, parents=True)
    board = args.board.resolve()
    result = extract(board, cfg)
    result.update(mechanical(cfg, folder))
    for k in ("offset", "components", "colors", "travel"):
        if k in cfg:
            result[k] = cfg[k]
    web = ROOT / "web"
    js = subprocess.check_output(
        [
            str(ROOT / "node_modules/.bin/esbuild"),
            str(web / "viewer.js"),
            "--bundle",
            "--minify",
            "--log-level=warning",
        ]
    ).decode()
    data = json.dumps(result, separators=(",", ":"), allow_nan=False).replace(
        "<", r"\u003c"
    )
    license = (ROOT / "node_modules/three/LICENSE").read_text()
    script = (
        '<script type="application/json" id="design-data">'
        + data
        + "</script><script>"
        + js.replace("</script", "<\\/script")
        + "</script><!-- "
        + license
        + " -->"
    )
    esc = html.escape
    title = esc(cfg.get("title", board.stem.upper()))
    sub = esc(cfg.get("subtitle", "Interactive hardware review"))
    name = safe(cfg.get("page", "index.html"))
    offline = safe(cfg.get("offline", "gallery-offline.html"))
    if name == offline:
        raise ValueError("Choose distinct online and offline pages")
    prefix = (
        (web / "page.html").read_text().replace("@TITLE@", title).replace("@SUB@", sub)
    )
    links = '<a href="#model">3D view</a>'
    peer = ""
    files = {name, offline}
    if "alternate" in cfg:
        other = safe(cfg["alternate"]["page"])
        if other in files:
            raise ValueError("Choose a separate alternate page")
        files.add(other)
        peer = (
            '<a class="variant" href="'
            + safe(cfg["alternate"]["page"])
            + '">'
            + esc(cfg["alternate"]["title"])
            + " &gt;</a>"
        )
    images = ""
    for i, item in enumerate(cfg.get("images", [])):
        src = folder / item["file"]
        mime = mimetypes.guess_type(src.name)[0]
        if mime not in ["image/png", "image/jpeg", "image/webp"]:
            raise ValueError("Use PNG, JPEG or WebP")
        title = esc(item["title"])
        url = encoded(src.read_bytes(), mime)
        images += f'<figure id="view{i}"><img alt="{title}" src="{url}"><figcaption><h2>{title}</h2><p>{esc(item.get("caption",""))}</p></figcaption></figure>'
        if item.get("link"):
            links += f'<a href="#view{i}">{esc(item["link"])}</a>'
    downloads = '<section id="files"><h2>Design files</h2>'
    for item in cfg.get("files", []):
        src = folder / item["file"]
        dest = safe(item.get("as", src.name))
        if dest in files:
            raise ValueError("Repeated output " + dest)
        files.add(dest)
        if src.resolve() != (out / dest):
            shutil.copyfile(src, out / dest)
        downloads += f'<a href="{dest}" download>{esc(item["title"])}</a>'
    downloads += f'<a href="{offline}" download>Offline 3D gallery · HTML</a></section>'
    viewer = (web / "viewer.html").read_text()
    notice = esc(cfg.get("notice", ""))
    for filename, online in [(offline, False), (name, True)]:
        nav = links + ('<a href="#files">Files</a>' if online else "")
        body = (
            prefix.replace("@LINKS@", nav).replace("@VARIANT@", peer if online else "")
            + viewer
        )
        if notice:
            body += f"<aside>{notice}</aside>"
        body += (
            images
            + (downloads if online else "")
            + "</main>"
            + script
            + "</body></html>"
        )
        tmp = out / (filename + ".new")
        tmp.write_text(body, encoding="utf-8")
        tmp.replace(out / filename)
        print(out / filename)


if __name__ == "__main__":
    main()
