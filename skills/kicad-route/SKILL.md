---
name: kicad-route
description: Autoroute a KiCad 10 board headless with Freerouting and put the result back into the board - DSN export with the rotation fix, SES import, planes added after routing, stitching vias, finishing the last connections, and DRC. The workflow that routed the 8x485 carrier (4 layers, ~400 parts, 290 nets). Use when asked to route or re-route a board, add GND planes or pours, add stitching vias, or when a routing run fails or leaves connections open.
---

# kicad-route

**This or `kicad11-routing`?** For a plain "route this board", start with `kicad11-routing`: it needs only the KiCad 11 build, has no
rotation bug in its DSN (step 2 below), and adds the planes. Use this skill for its **finishing tools** on any routed board (stitching
vias, `find_path.py` for a connection left open, `move_parts_free.py`, `net_split_ripup.py`), for the net class and `.kicad_dru` rules, and
for boards that `kicad11-routing` leaves far from finished: this pipeline takes the zones out before routing and has routed a dense
4-layer board to 0-3 open connections. `stitch_vias.py` needs a `kicad-cli`: `KICAD_CLI=.../kicad11-cli/scripts/kicad-cli` works too.

One script routes a board and checks it; the rest of this page says why each step is there (every item
was a failure on a real board) and how to finish what the router leaves open.

```
SK=~/.claude/skills/kicad-route/scripts          # adjust to where this skill is installed
FRESH=1 PLANES="GND:In1.Cu,In2.Cu;GNDS:F.Cu,B.Cu" STITCH=1 NECK_UM=300 \
    $SK/route.sh board.kicad_pcb /tmp/route       # -> /tmp/route/final.kicad_pcb, the input board is not touched
```

| Variable | Meaning |
|---|---|
| `FRESH=1` | remove all tracks and vias first. Without it the existing copper is **fixed** and only what is missing is routed |
| `PLANES="NET:LAYER,LAYER;..."` | zones added **after** routing; all old zones are replaced |
| `STITCH=1` | stitching vias on free places after the zones |
| `NECK_UM=300` | `--router.neck_width_um`: power tracks do not neck down below this (0 = router default, 0.15 mm) |
| `PASSES`, `TIMEOUT`, `THREADS` | 25, `00:25:00`, 4. **Always keep a timeout**: without it the router keeps trying other strategies for an hour after it stopped improving |
| `FREEROUTING`, `KICAD_BUNDLE`, `KICAD_CLI` | the launcher (`kicad-setup` installs it), the KiCad 10.0.8 bundle with `_pcbnew`, the `kicad-cli` for the DRC |

Needs: the Freerouting launcher (`kicad-setup/scripts/setup.sh freerouting`), the KiCad **10.0.8 bundle** (branch `binaries`
of `brdmaker/kicad`: `git clone --depth 1 --branch binaries https://github.com/brdmaker/kicad kicad-bin; kicad-bin/install.sh ~/kicad-bundle`),
`python3` with `numpy` and `Pillow`. The bundle's Python `_pcbnew` is used for the DSN export and for the **SES import, the one
step `kicad-cli` cannot do**; the script runs the host `python3` through the bundle's own loader (the host's Python must be 3.13,
the bundle's). The board needs its `.kicad_pro` next to it (net classes, minimum track width); a `.kicad_dru` is used when present.
Run the router in the background with `setsid nohup ... &` and poll: runs take 10 to 45 minutes and a restarted worker kills children.

## What `route.sh` does, and why

1. **All zones out** of the routing copy. Pours in the DSN make the router add hundreds of fan-out vias to them and take the inner layers away
   (below); the zones come back after routing.
2. **`pcbtext.py bake-rotation`** makes a routing copy without native footprint rotation. KiCad's DSN export (10.0.8 and 10.99) writes the pads of
   **rotated bottom-side footprints in the wrong place** (the image is rotated and the place line rotates again): on the carrier the router reported 71
   "pre-existing violations" and routed to wrong places. Baked: 28 left (min-gap items, harmless). The copy's silk and 3D models are wrong; only its
   copper and nets are used (step 4). Check any board with `dsn_padcheck.py board.dsn board.kicad_pcb`: it compares every pad.
3. **DSN edits** (`dsntools.py`): a `(via_keepout)` over every SMD pin (no vias under pads), +30 um on every clearance (the router's gaps come out 10-30 um short
   of KiCad's, one clearance error per tight spot otherwise), and with an existing copper `protect` (the wiring block becomes `(type protect)`).
4. **Route** with `-de a.dsn+a.kicad_dru+a.kicad_pro` (neither file is in the DSN), `--router.optimizer.enabled=false` (a first look takes minutes, the optimizer
   hours), the via flags below, `--router.job_timeout`. **Import the SES** into the routing copy with `_pcbnew`, then **transplant** its tracks and vias into the
   real board (`pcbtext.py transplant`): footprints, silk, 3D and everything else of the original stay.
5. **Zones and stitching vias** after routing, then the **DRC** (`kicad-cli pcb drc --refill-zones`).

## Rules learned the hard way

- **Planes after routing, not before.** The same 4-layer carrier: GND planes in the DSN on both inner layers: 174 connections open; one inner plane: 58 open;
  all nets routed as tracks and the zones added afterwards: **3 open**. The zones then fill around the tracks (starved thermals 19 -> 3, no new error).
  The pours do not have to be solid layers. A `(plane ...)` in the DSN also makes the router add ~440 fan-out vias.
- **Never route "only the missing nets" by leaving the others out of the DSN network.** The pads of nets that are not in the network are **not obstacles**:
  the router ran a track over a GND pad (106 shorts, 218 clearance errors). Keep every net in the DSN; fixed copper (`protect`) is how to keep earlier work.
- **Vias under pads.** Freerouting puts a via on a pad of its own net (same-net clearance does not apply), and switches via-in-pad on by itself when the DSN has
  one such via. Use the flags `--router.autorouter.via_in_pad=false --router.autorouter.via_touching_pad=false` (`route.sh` does) **and** the via keepouts;
  verify with the Freerouting skill's `check_via_in_pad.py board.dsn board.ses --touch` (needs "OK: no vias under pads"). On the carrier: 161 of 443 vias under
  pads before, 0 of 479 after.
- **The "pre-existing violations" warning** of the router (hundreds) is about fixed copper of the input at exactly the minimum gap, or pins closer than the class
  clearance. It does not stop routing. Judge by KiCad's DRC.
- **Automatic neck-down** puts 0.15 mm segments into power nets. `NECK_UM=300` cut the narrow HighCurrent / Power segments outside courtyards from 82 to 59 on
  the carrier; the rest stay where the router has no room. Look at the rails' current at thin spots.
- **A first pass on a 4-layer, 400-part board takes 10-40 minutes**, the router ends with a stagnation message and retries other strategies ("continue",
  "direct-first", "fanout-retry"): the best result is kept; `TIMEOUT` ends the job and writes it.
- **Do not put the GND net on tracks plus pours with the old jar** (`freerouting-2.5.0`: first pass never finished on this board); the 2.6.1 build of the
  `binaries` branch routed it in ~12 minutes to 2-6 open connections.

## Net classes and `.kicad_dru` (check these before and after routing)

- Net classes and patterns live in the **`.kicad_pro`** (`net_settings`); KiCad exports them in the DSN (width, clearance per class).
  **KiCad keeps the project file it loaded**: if the file is changed outside, close KiCad first, or it saves its old copy over the change ("undefined netclass" in
  the rules editor is this).
- A `.kicad_dru` must start with **`(version 1)`**, every number needs a **unit** (`0.4mm`; the rules editor refuses `0.4`, `kicad-cli` accepts it silently), and the
  **last matching rule wins**: put general rules first and the exception for pins last.
- Larger clearance for power: **do not raise the class clearance** if any fine-pitch part uses the class (pad gaps of 0.2 mm cannot be enlarged and every such pair
  is flagged). Use track rules instead: `(rule ... (constraint clearance (min 0.3mm)) (condition "A.NetClass == 'HighCurrent' && (A.Type == 'Track' || A.Type == 'Via') && !A.insideCourtyard('*')"))`,
  and a last rule that allows `0.12 mm` tracks / `0.15 mm` clearance inside courtyards (neck-down at pins). Rules that come after the pin rule and apply inside courtyards
  make power nets unroutable on IC legs (found by a user trying to route +5V).
- The interactive router does not neck down by itself; define track-width presets in the board setup (`W` cycles them).
- Check that the file is read at all: a deliberately strict rule must produce errors (`kicad-drc` skill).

## Finishing what is left open

- `find_path.py board SRC DST|any [--width .2 --clear .2 --via .6:.3 --add out]` is an A* router for ONE connection on 4 layers (pads: `REF:PAD`; a loose track
  end: `xy:x,y,layer --net NET`). It keeps vias off same-net SMD pads too. At 0.15 mm clearance it often finds a path that does not exist at 0.2: such a path is
  a design problem (a pin between two signal pins, a sense line across the board), not something to accept.
- `move_parts_free.py board REF,REF` moves 0603-class parts to the nearest copper-free spot (pads and holes are obstacles; route afterwards). Use it when a part is
  under a connector that moved.
- `net_split_ripup.py board OLD NEW` after a net was split in the schematic (GND -> GND + GNDS) and the pad nets updated: removes the OLD tracks that only serve NEW pads.
- `stitch_vias.py board [out] [--pitch 4 --via .6:.3 --clear .3 --edge 1 --corner 6 --nets A,B]`: through vias of every net with zones on two layers, on a grid (nets
  interleaved), only where the fill of the net is on both layers and **no pad, track, via or hole** of any net is near, away from the edge and rounded corners; a DRC of
  the result removes the stitching vias that sit in a violation. A through via cuts a clearance hole in the pours of the other net: that is why the nets are interleaved
  and only free places are used. 533 vias on the carrier, no new violation.
- `dsntools.py gndsplit in out [NET]`: pads of NET that no NET track touches become one-pin nets (a way to take a pour-served net out of the router's work).
- Compare DRC before and after by violation type and item descriptions, not by count: the count hides one error replaced by another.

## Tune a connected board

Use [`kicad-tune`](../kicad-tune/SKILL.md) to improve one circuit block at a time.
Keep the last verified project, compare the affected paths and rerun full-board
checks after each pass. Its report comparison tool flags changed findings even
when the totals stay the same.

## Tools (all standalone Python, `python3 tool -h` style docstrings at the top)

| File | What |
|---|---|
| `route.sh` | the pipeline above |
| `pcbtext.py` | `strip-tracks`, `strip-zones`, `add-zones NET LAYERS`, `four-layer`, `bake-rotation`, `transplant`: text edits of a `.kicad_pcb`, no KiCad needed |
| `dsntools.py` | `via-keepout`, `protect`, `margin`, `gndsplit` on a Specctra DSN |
| `dsn_padcheck.py` | every DSN pad against the board's pad position (finds the rotation bug) |
| `find_path.py`, `move_parts_free.py`, `net_split_ripup.py`, `stitch_vias.py` | as above |

## Verified and not verified

- Verified on the 8x485 carrier (4 layers, 405 footprints, 293 nets): fresh routing with Freerouting 2.6.1 (0 to 3 connections open, no clearance, short or edge error,
  0 vias under pads), planes after routing, stitching vias, track-width and clearance rules; and `route.sh` as packaged on the 2-layer M8 board
  (`FRESH=1 PLANES=GND:F.Cu,B.Cu STITCH=1`: 0 unrouted, 0 open, no clearance error).
- The packaged **protect mode** (no `FRESH`) was used on the carrier (hand routing kept) but not re-run through `route.sh`; the old jar (2.5.0) could not route that board
  at all, so the versions matter.
- Not verified: boards with blind / buried vias, curved tracks (arcs are carried by `transplant` but the finishing tools read segments only), more than 4 layers, other
  Freerouting builds, KiCad versions other than 10.0.x (the `(zone` and `(footprint` text layout is KiCad 10's).
- The Freerouting skill's helper `kicad_dsn.py` is marked "untested" there; the `_pcbnew` DSN export and SES import used here are what it was meant to do and **work** on KiCad 10.0.8.
