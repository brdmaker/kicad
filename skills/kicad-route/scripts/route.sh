#!/bin/bash
# Route a KiCad 10 board with freerouting and put the result back, the way the 8x485 carrier was done (see ../SKILL.md for why every step is there).
#   route.sh board.kicad_pcb [work-dir]
# Environment (all optional):
#   FREEROUTING   freerouting launcher                          (default ~/.cache/freerouting-skill/bin/freerouting)
#   KICAD_BUNDLE  KiCad 10.0.8 bundle with the Python _pcbnew module: DSN export and SES import   (default ~/kicad-bundle, /opt/kicad-10.0.8)
#   KICAD_CLI     kicad-cli for the DRC at the end              (default $KICAD_BUNDLE/kicad-cli)
#   FRESH=1       remove every track and via first; otherwise the existing copper stays (fixed) and only what is missing is routed
#   PLANES        zones to add AFTER routing, "NET:LAYER,LAYER;NET:LAYER"   e.g. "GND:In1.Cu,In2.Cu;GNDS:F.Cu,B.Cu"   (all old zones are replaced)
#   STITCH=1      stitching vias on free places after the zones (scripts/stitch_vias.py)
#   NECK_UM       --router.neck_width_um (power tracks do not neck below this; 0 = router default)
#   PASSES, TIMEOUT (HH:MM:SS, the router keeps trying other strategies for an hour without it), THREADS   (25, 00:25:00, 4)
# Result: <work-dir>/final.kicad_pcb (+ .kicad_pro / .kicad_dru copies) and the DRC counts. The input board is not touched.
set -euo pipefail
BOARD=$(readlink -f "$1"); W=${2:-$(mktemp -d)}; mkdir -p "$W"; W=$(readlink -f "$W")
HERE=$(cd "$(dirname "$0")" && pwd)
FR=${FREEROUTING:-$HOME/.cache/freerouting-skill/bin/freerouting}
K=${KICAD_BUNDLE:-$( [ -d $HOME/kicad-bundle ] && echo $HOME/kicad-bundle || echo /opt/kicad-10.0.8)}
CLI=${KICAD_CLI:-$K/kicad-cli}
[ -x "$FR" ] || { echo "freerouting launcher not found: $FR (kicad-setup/scripts/setup.sh freerouting)"; exit 2; }
[ -d "$K/usr/lib/python3/dist-packages" ] || { echo "KiCad bundle with _pcbnew not found: $K (git clone --branch binaries brdmaker/kicad; ./install.sh <dir>)"; exit 2; }
B=${BOARD%.kicad_pcb}
pyk() { PYTHONPATH=$K/usr/lib/python3/dist-packages KICAD_CONFIG_HOME=$K/config KICAD10_FOOTPRINT_DIR=$K/usr/share/kicad/footprints KICAD10_SYMBOL_DIR=$K/usr/share/kicad/symbols \
  $K/lib64/ld-linux-x86-64.so.2 --library-path "$K/usr/lib/x86_64-linux-gnu:$K/usr/lib" "$(which python3)" "$@"; }
cp "$BOARD" $W/base.kicad_pcb
for e in kicad_pro kicad_dru; do [ -f $B.$e ] && cp $B.$e $W/base.$e || true; done
[ -f $W/base.kicad_pro ] || { echo "no $B.kicad_pro: net classes and the minimum track width come from it"; exit 2; }
# 1. the board to route: all zones out (they are added back after routing), tracks out if FRESH
python3 $HERE/pcbtext.py strip-zones $W/base.kicad_pcb $W/base.kicad_pcb
[ -n "${FRESH:-}" ] && python3 $HERE/pcbtext.py strip-tracks $W/base.kicad_pcb $W/base.kicad_pcb
# 2. routing copy without native footprint rotation (KiCad's DSN export puts the pads of rotated bottom parts in the wrong place), DSN
python3 $HERE/pcbtext.py bake-rotation $W/base.kicad_pcb $W/a.kicad_pcb
cp $W/base.kicad_pro $W/a.kicad_pro; [ -f $W/base.kicad_dru ] && cp $W/base.kicad_dru $W/a.kicad_dru || true
pyk - $W/a.kicad_pcb $W/a.dsn <<'PY'
import sys, _pcbnew as p
b = p.LoadBoard(sys.argv[1]); print("DSN export:", p.ExportSpecctraDSN(b, sys.argv[2]))
PY
python3 $HERE/dsntools.py via-keepout $W/a.dsn $W/a.dsn
python3 $HERE/dsntools.py margin $W/a.dsn $W/a.dsn 30
[ -z "${FRESH:-}" ] && python3 $HERE/dsntools.py protect $W/a.dsn $W/a.dsn
# 3. route (the .kicad_dru and .kicad_pro are not in the DSN: pass them)
DRU=""; [ -f $W/a.kicad_dru ] && DRU="+a.kicad_dru"
NECK=""; [ -n "${NECK_UM:-}" ] && NECK="--router.neck_width_um=$NECK_UM"
(cd $W && $FR -de a.dsn$DRU+a.kicad_pro -do a.ses -mp ${PASSES:-25} -da --router.optimizer.enabled=false --router.max_threads=${THREADS:-4} \
   --router.job_timeout=${TIMEOUT:-00:25:00} --router.autorouter.via_in_pad=false --router.autorouter.via_touching_pad=false $NECK > run.log 2>&1)
grep -o "pass #[0-9]*.*score [0-9.]* ([0-9]* unrouted[^,]*" $W/run.log | tail -1 | sed "s/on board '[a-f0-9]*'//" || true
# 4. SES into the routing copy (the one step kicad-cli cannot do), its tracks into the real board
cp $W/a.kicad_pcb $W/b.kicad_pcb
pyk - $W/b.kicad_pcb $W/a.ses <<'PY'
import sys, _pcbnew as p
b = p.LoadBoard(sys.argv[1]); print("SES import:", p.ImportSpecctraSES(b, sys.argv[2])); p.SaveBoard(sys.argv[1], b)
PY
python3 $HERE/pcbtext.py transplant $W/base.kicad_pcb $W/b.kicad_pcb $W/final.kicad_pcb
cp $W/base.kicad_pro $W/final.kicad_pro; [ -f $W/base.kicad_dru ] && cp $W/base.kicad_dru $W/final.kicad_dru || true
# 5. planes after routing, stitching vias
if [ -n "${PLANES:-}" ]; then
  IFS=';' read -ra Z <<< "$PLANES"
  for z in "${Z[@]}"; do python3 $HERE/pcbtext.py add-zones $W/final.kicad_pcb $W/final.kicad_pcb "${z%%:*}" "${z##*:}"; done
fi
[ -n "${STITCH:-}" ] && python3 $HERE/stitch_vias.py $W/final.kicad_pcb $W/final.kicad_pcb --kicad-cli "$CLI"
# 6. checks: vias under pads (the router's own checker when installed), then KiCad's DRC
CHK=$(dirname "$(readlink -f "$FR")")/../check_via_in_pad.py
[ -f "$CHK" ] && python3 -I "$CHK" $W/a.dsn $W/a.ses --touch | tail -2 || true
"$CLI" pcb drc --refill-zones --format json -o $W/drc.json $W/final.kicad_pcb > /dev/null 2>&1 || true
python3 - $W/drc.json <<'PY'
import collections, json, sys
d = json.load(open(sys.argv[1]))
c = collections.Counter(v["type"] for v in d["violations"])
print("DRC: %d violations, %d unconnected; %s" % (len(d["violations"]), len(d["unconnected_items"]), dict(c.most_common(8))))
PY
echo "result: $W/final.kicad_pcb"
