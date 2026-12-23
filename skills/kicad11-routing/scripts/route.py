#!/usr/bin/env python3
"""Autoroute a KiCad board headlessly: KiCad 11 -> Freerouting -> KiCad 11, zones refilled, result checked.

  route.py BOARD [-o OUT] [-- FREEROUTING OPTIONS]
     --fresh          route everything again; without it the existing tracks stay as they are
                      (locked tracks and vias always stay)
     --via-pad MM     via edge to pad edge for the router and the check (default 0.30)
     --allow REF.PAD  this pad may have vias in or near it, e.g. thermal vias (repeatable)
     --neck MM        let tracks shrink to this width where their class width does not fit (default: never)
     --plane NET[:LAYER,...]   copper plane to add after successful routing (repeatable; default GND:F.Cu,B.Cu)
     --no-planes      add none (only when asked for)
     --passes N       routing passes (default 30)
     --format 10|11   file format of the result (default: a KiCad 10 or older board becomes KiCad 10)
     --keep DIR       keep the DSN, SES and router log there

Without --neck a connection that does not fit at its class width stays open. Freerouting on its own would fall back
to 0.15 mm tracks, on power nets too. Vias under pads are not allowed: Freerouting always gets via_in_pad=false and via_touching_pad=false.
Copper planes are always added once the routing has succeeded; the result is then checked again with them. Routing that
lacks only connections of a plane's own net counts as successful: the plane usually makes those.

The board is written in place (previous file: BOARD.bak) or to OUT. Exit 0 only when everything is connected, no via is
under a pad or near one of another net, and DRC has no error that it did not have before; otherwise 1, with the list.
"""
import argparse
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.join(HERE, "..", "..")
CLI = os.path.join(SK, "kicad11-cli", "scripts", "kicad-cli")
BOARD = os.path.join(SK, "kicad11-api", "scripts", "board.py")
sys.path.insert(0, os.path.join(SK, "kicad11-api", "scripts"))
import kiapi  # noqa: E402
import board as boardlib  # noqa: E402


def cli(*a):
    r = subprocess.run(["sh", CLI, *a], capture_output=True, text=True)
    if r.returncode:
        sys.exit("error: kicad-cli %s\n%s%s" % (" ".join(a[:3]), r.stdout, r.stderr))


def board(*a):
    r = subprocess.run([sys.executable, BOARD, *a], capture_output=True, text=True)
    if r.returncode:
        sys.exit((r.stdout + r.stderr).strip())
    return r


def drc(path):
    out = path + ".drc.json"
    cli("pcb", "drc", "--refill-zones", "--severity-error", "--format", "json", "-o", out, path)
    with open(out) as fh:
        d = json.load(fh)
    return d["violations"], d["unconnected_items"]


NAME = r'"[^"]*"|[^\s()"]+'


def via_rules(dsn, mm):
    """Via-to-pad clearances into the DSN: KiCad writes none, so the router would use the plain net clearance.

    The rule of the board alone is not enough. KiCad gives every net class a clearance, and Freerouting then takes the
    class's value for its vias and pads too. So: a class with the board's clearance loses that redundant line, a class
    with its own gets the via rules itself, and class_class rules cover vias of one class beside pads of another.
    """
    with open(dsn, encoding="utf-8") as fh:
        s = fh.read()
    if not re.search(r"\(unit um\)", s):
        sys.exit("error: the DSN is not in micrometres")

    def lines(plain):
        return "".join("(clearance %g (type %s))" % (max(mm * 1000, plain), t) for t in ("smd_via", "pin_via"))

    m = re.search(r"\(structure\b.*?\n\s*\(rule\b[^()]*(?:\(width[^()]*\)\s*)?\(clearance\s+([\d.]+)\)", s, re.S)
    if not m:
        sys.exit("error: the DSN has no board clearance")
    base = float(m.group(1))
    s = s[:m.end()] + "\n      " + lines(base) + s[m.end():]
    classes = {}

    def one(c):
        v = classes[c.group(2)] = float(c.group(3))
        return c.group(1) + ("" if abs(v - base) < 0.01 else " (clearance %g)%s" % (v, lines(v)))

    s = re.sub(r"(\(class\s+(%s)(?:(?!\(class\s)[\s\S])*?\(rule\s*\(width\s+[\d.]+\))\s*\(clearance\s+([\d.]+)\)" % NAME, one, s)
    names, pairs = list(classes), ""
    for i, x in enumerate(names):
        for y in names[i + 1:]:
            v = max(classes[x], classes[y])
            if v - min(classes[x], classes[y], base) > 0.01 or min(classes[x], classes[y]) < base - 0.01:
                pairs += "\n    (class_class (classes %s %s) (rule (clearance %g)%s))" % (
                    x, y, v, (lines(v) + lines(v).replace("smd_via", "via_smd").replace("pin_via", "via_pin")))
    if pairs:
        i = s.rindex(")", 0, s.index("(wiring"))              # the end of (network
        s = s[:i] + pairs + "\n  " + s[i:]
    with open(dsn, "w", encoding="utf-8") as fh:
        fh.write(s)


def narrow(dsn, ses):
    """{net: (narrowest track, class width)} in mm of nets routed thinner than their net class."""
    with open(dsn, encoding="utf-8") as fh:
        d = fh.read()
    with open(ses, encoding="utf-8") as fh:
        s = fh.read()
    name = NAME
    want, out = {}, {}
    for m in re.finditer(r"\(class\s+(%s)((?:\s+(?:%s))*)\s*(?=\()(.*?)\(rule\s*\(width\s+([\d.]+)" % (name, name), d, re.S):
        for n in re.findall(name, m.group(2)):
            want[n.strip('"')] = float(m.group(4)) / 1000
    routes = s[s.index("(network_out"):]
    unit = float(re.search(r"\(routes\b.*?\(resolution\s+um\s+(\d+)", s, re.S).group(1)) * 1000
    for part in re.split(r"\(net\s+", routes)[1:]:
        n = re.match(name, part).group(0).strip('"')
        ws = [float(x) / unit for x in re.findall(r"\(path\s+(?:%s)\s+([\d.]+)" % name, part)]
        if ws and n in want and min(ws) < want[n] - 1e-4:
            out[n] = (min(ws), want[n])
    return out


def text_keepouts(path, dsn):
    """Copper text is missing from KiCad's DSN, so the router would run tracks through it: add keepouts."""
    out = []
    with kiapi.Session(path) as k:
        cu = {kiapi.enum("BL_F_Cu"): 0, kiapi.enum("BL_B_Cu"): -1}
        cu.update({kiapi.enum("BL_In%d_Cu" % i): i for i in range(1, 31)})
        found = [t for t in k.items(k.board, "KOT_PCB_TEXT", "KOT_PCB_TEXTBOX") if t.layer in cu]
        for f in k.items(k.board, "KOT_PCB_FOOTPRINT"):
            found += [t for t in map(kiapi.unpack, f.definition.items)
                      if t.DESCRIPTOR.name in ("BoardText", "BoardTextBox") and t.layer in cu]
        if found:
            h = kiapi.msg("common.types.ItemHeader", document=k.board)
            r = k.call("common.commands.GetBoundingBox", header=h, items=[t.id for t in found],
                       mode=kiapi.enum("BBM_ITEM_ONLY"))
            layer = {t.id.value: cu[t.layer] for t in found}
            out = [(layer[i.value], b.position.x_nm / 1e3, b.position.y_nm / 1e3, b.size.x_nm / 1e3, b.size.y_nm / 1e3)
                   for i, b in zip(r.items, r.boxes)]
    if not out:
        return
    with open(dsn, encoding="utf-8") as fh:
        s = fh.read()
    names = re.findall(r'\(layer\s+("[^"]*"|[^\s()]+)\s*\(type', s)
    m = re.search(r"\(structure\b.*?\n(\s*)\((?:via|rule)\b", s, re.S)
    add = "".join('(keepout "" (rect %s %.1f %.1f %.1f %.1f))\n%s' % (names[n], x, -y - h, x + w, -y, m.group(1))
                  for n, x, y, w, h in out)
    i = m.end(1)
    with open(dsn, "w", encoding="utf-8") as fh:
        fh.write(s[:i] + add + s[i:])
    print("kept the router out of %d copper texts" % len(out))


def main():
    argv, extra = sys.argv[1:], []
    if "--" in argv:
        extra = argv[argv.index("--") + 1:]
        argv = argv[:argv.index("--")]
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("board")
    p.add_argument("-o", "--output")
    p.add_argument("--fresh", action="store_true")
    p.add_argument("--via-pad", type=float, default=0.30)
    p.add_argument("--allow", action="append", default=[])
    p.add_argument("--neck", type=float, default=0)
    p.add_argument("--plane", action="append", default=[])
    p.add_argument("--no-planes", action="store_true")
    p.add_argument("--passes", type=int, default=30)
    p.add_argument("--format", choices=("keep", "10", "11"), default="keep")
    p.add_argument("--keep")
    a = p.parse_args(argv)
    fr = os.environ.get("FREEROUTING") or os.path.join(os.environ.get("FREEROUTING_HOME") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "freerouting-skill"), "bin", "freerouting")
    if not os.access(fr, os.X_OK):
        sys.exit("error: Freerouting not found at %s; run kicad-setup/scripts/setup.sh freerouting" % fr)
    src, out = os.path.abspath(a.board), os.path.abspath(a.output or a.board)
    if not os.path.isfile(src):
        sys.exit("error: no such file: %s" % src)
    if os.path.exists(os.path.join(os.path.dirname(out), "~%s.lck" % os.path.basename(out))):
        sys.exit("error: the board is open in KiCad; close it first")
    stem = os.path.splitext(os.path.basename(src))[0]
    t = a.keep or tempfile.mkdtemp(prefix="route-")
    os.makedirs(t, exist_ok=True)
    try:
        w = os.path.join(t, stem + ".kicad_pcb")
        shutil.copy2(src, w)
        for e in (".kicad_pro", ".kicad_dru"):          # net classes and rules belong to the file name
            if os.path.exists(os.path.splitext(src)[0] + e):
                shutil.copy2(os.path.splitext(src)[0] + e, os.path.join(t, stem + e))
            elif e == ".kicad_pro":
                print("warning: no %s.kicad_pro beside the board: default net class and rules are used" % stem)
        fmt = a.format
        if fmt == "keep":
            fmt = "10" if boardlib.file_version(src) <= boardlib.LAST_V10 else "11"
        planes = []
        with kiapi.Session(w) as k:
            if not a.no_planes:
                planes = boardlib.plane_args(k, a.plane)        # before routing: a missing net stops here, not at the end
            # Planes of an earlier run go first: the router takes every pad under a plane as connected to it.
            if boardlib.remove_planes(k):
                boardlib.refill(k)
                k.save(k.board, os.path.join(t, "bare.kicad_pcb"))
        if os.path.exists(os.path.join(t, "bare.kicad_pcb")):
            os.replace(os.path.join(t, "bare.kicad_pcb"), w)
        before, open0 = drc(w)
        known = collections.Counter(v["type"] for v in before)
        dsn, ses, log = [os.path.join(t, "board" + e) for e in (".dsn", ".ses", ".log")]
        if a.fresh:
            f = os.path.join(t, "fresh", stem + ".kicad_pcb")
            os.makedirs(os.path.dirname(f), exist_ok=True)
            shutil.copy2(w, f)
            if os.path.exists(os.path.join(t, stem + ".kicad_pro")):
                shutil.copy2(os.path.join(t, stem + ".kicad_pro"), os.path.dirname(f))
            print(board("unroute", f, "--format", "11").stdout.splitlines()[0])
            cli("pcb", "export", "specctra", "-o", dsn, f)
        else:
            cli("pcb", "export", "specctra", "-o", dsn, w)
        via_rules(dsn, a.via_pad)
        text_keepouts(w, dsn)
        if os.path.exists(ses):
            os.unlink(ses)
        print("routing (%d connections open%s) ..." % (len(open0), " before clearing" if a.fresh else ""), flush=True)
        with open(log, "w") as fh:
            rc = subprocess.run([fr, "--usage_and_diagnostic_data.basic_telemetry=false", "-de", dsn, "-do", ses, "--router.autorouter.max_passes=%d" % a.passes,
                                 "--router.autorouter.via_in_pad=false", "--router.autorouter.via_touching_pad=false",
                                 # its default list ends in continue-auto-neck: 0.15 mm tracks whatever the net class says
                                 "--router.neck_width_um=%g" % (a.neck * 1000) if a.neck else
                                 "--router.autorouter.fallback_strategies=direct-first,fanout-retry,short-escape,open-escape,no-fanout",
                                 *extra], stdout=fh, stderr=subprocess.STDOUT).returncode
        with open(log, errors="replace") as fh:
            text = fh.read()
        if rc or not os.path.exists(ses) or not os.path.getsize(ses):
            sys.exit("error: Freerouting wrote no result (exit %d)\n%s" % (rc, text[-1500:]))
        if "own vias decide" in text:
            print("warning: Freerouting switched via-in-pad on by itself")
        m = re.findall(r"\((\d+) unrouted and (\d+) violations\)", text)
        if m:
            print("Freerouting: %s unrouted, %s violations by its own count" % m[-1])
        print(board("import-ses", w, ses, "--format", fmt).stdout.strip().splitlines()[0])
        bad = []
        thin = narrow(dsn, ses)
        if thin:
            line = "tracks narrower than their net class: " + ", ".join("%s %.3f of %.3f mm" % (n, *thin[n]) for n in sorted(thin))
            if a.neck:
                print("check the current they carry: " + line)
            else:
                bad.append(line)
        with kiapi.Session(w) as k:
            near = boardlib.via_pads(k, a.via_pad, set(a.allow))
        wrong = [x for x in near if x[0] < 0 or x[3] != x[5]]
        if wrong:
            bad.append("%d vias under a pad or nearer than %.2f mm to one of another net:" % (len(wrong), a.via_pad))
            bad += ["  via %s at %.3f, %.3f: %.3f mm from %s [%s]" % (x[3], x[1], x[2], x[0], x[4], x[5]) for x in wrong[:10]]
        own = len(near) - len(wrong)
        if own:
            print("note: %d vias are beside, not on, a pad of their own net with less than %.2f mm between; Freerouting has "
                  "no setting for that (list: board.py via-pads)" % (own, a.via_pad))
        ok_so_far = not bad

        def compare(with_planes=False):
            """(problems, whether only connections of the planes' nets are missing)"""
            found = []
            after, still = drc(w)
            now = collections.Counter(x["type"] for x in after)
            for kind in sorted(now):
                if with_planes and kind == "starved_thermal" and now[kind] > known[kind]:
                    pads = sorted({"%s.%s" % (m.group(2), m.group(1)) for x in after if x["type"] == kind
                                   for i in x["items"] for m in [re.search(r"[Pp]ad (\S+) \[.*\] of (\S+)", i["description"])] if m})
                    print("note: DRC now lists %d starved_thermal: too little room for two spokes of the plane at %s. They are "
                          "connected by tracks or one spoke; for thermal vias set the pad's connection to solid"
                          % (now[kind] - known[kind], ", ".join(pads)))
                elif now[kind] > known[kind]:
                    found.append("DRC %s: %d, before %d" % (kind, now[kind], known[kind]))
                    found += ["  %s: %s" % (x["description"], " | ".join(i["description"] for i in x["items"][:2]))
                              for x in after if x["type"] == kind][:5]
            drcok = not found
            if still:
                found.append("%d connections still open:" % len(still))
                found += ["  " + " - ".join(i["description"] for i in x["items"][:2]) for x in still[:10]]
            own_net = {n for n, _ in planes}
            return found, drcok and all(set(re.findall(r"\[([^\]]*)\]", x["items"][0]["description"])) & own_net for x in still), len(still)

        found, routed, missing = compare()
        if planes and ok_so_far and routed:
            args = sum((["--plane", "%s:%s" % (n, ",".join(ls))] for n, ls in planes), [])
            for line in board("planes", w, *args, "--format", fmt).stdout.splitlines():
                if not line.startswith(("wrote", "note:")):
                    print(line)
            found, _, now_missing = compare(True)
            if missing:
                print("the planes closed %d of the %d open connections" % (missing - now_missing, missing))
        elif planes:
            found.append("copper planes not added: the routing is not finished. After finishing it by hand: board.py planes")
        bad += found
        if os.path.exists(out):
            shutil.copy2(out, out + ".bak")
        shutil.copyfile(w, out)
        print("wrote " + out)
        if bad:
            print("NOT CLEAN\n" + "\n".join(bad))
            sys.exit(1)
        print("clean: all connected, no via under a pad or within %.2f mm of another net's pad, no new DRC error%s"
              % (a.via_pad, ", planes added" if planes else ""))
    finally:
        if not a.keep:
            shutil.rmtree(t, ignore_errors=True)


if __name__ == "__main__":
    main()
