---
name: kicad11-routing
description: Autoroute a KiCad board headlessly from start to finish - KiCad 11 writes the DSN, Freerouting routes, KiCad 11 reads the result back, fills the zones and checks it - with no vias under or near pads and no tracks thinner than their net class. Use when a placed board needs routing or finishing, or when somebody says the SES import cannot be done without the GUI or pcbnew.
---

# kicad11-routing

```
sh      ~/.claude/skills/kicad11-cli/scripts/setup.sh                # once: KiCad 11
sh      ~/.claude/skills/kicad-setup/scripts/setup.sh freerouting    # once: Freerouting, hash-pinned
R=~/.claude/skills/kicad11-routing/scripts/route.py
python3 $R board.kicad_pcb                       # route what is open, keep existing tracks
python3 $R board.kicad_pcb --fresh -o try.kicad_pcb     # route everything again into another file
python3 $R board.kicad_pcb --allow U1.49 --keep work/   # thermal pad may have vias; keep DSN, SES, log
python3 $R board.kicad_pcb -- --router.optimizer.enabled=false      # options after -- go to Freerouting
```

Exit 0 means: all connected, no via under a pad or nearer than 0.30 mm to a pad of another net, no track thinner than its
class, no DRC error that was not there before. Anything else is listed under `NOT CLEAN` with exit 1; the board is still written (the old one is
`BOARD.bak`) so that it can be finished by hand. **Report that list; do not call such a board routed.**

## Before routing

1. Placement finished, outline closed, DRC without placement errors.
2. Net classes set in the project: they are all the router knows about widths and clearances. Keep the `.kicad_pro`
   beside the board.
3. Route critical nets (switching nodes, sense lines, pairs, high current) by hand and lock them. Locked tracks stay
   even with `--fresh`.

## Rules it enforces

- **No vias under pads.** Freerouting always gets `via_in_pad=false` and `via_touching_pad=false`: without them it turns
  via-in-pad on by itself when the board already has one such via.
- **No vias near pads of other nets.** The DSN gets a via-to-pad clearance (`--via-pad`, default 0.30 mm, a guess for a
  0.5/0.25 mm via), which KiCad does not write. The rule of the board alone has no effect on a KiCad DSN: every net class
  there has a clearance of its own, which Freerouting then uses for its vias and pads. The script therefore sets it per
  class and between classes. Measured on brdstepper (191 vias, dense 4 layers): 75 vias too near other nets' pads with
  the board rule alone, 0 with the class rules.
- **Vias near pads of their own net** cannot be prevented: Freerouting has no working setting for it (such vias do not
  touch the pad, but can be close). They are counted in a note; `board.py via-pads` lists them. Solder mask between via and
  pad normally suffices; move them by hand where it matters (hand soldering, small caps).
- **No thin tracks.** Freerouting's fallback would finish difficult nets with 0.15 mm tracks whatever the net class
  says, power included. That is switched off: such a connection stays open and is reported. If a thinner track is
  acceptable, say so with `--neck 0.25`; the affected nets are then listed so that their current can be checked.
- **Copper text is an obstacle.** KiCad leaves it out of the DSN and routes would short through it; it is added as
  keepouts. Other copper graphics (logos, shapes) are not; DRC reports a collision.
- Freerouting's telemetry is off (`-da` does not do that in this version).

## When it does not come out clean

- *Connections still open:* more passes (`--passes 60`), a smaller via, `--neck`, or move parts. One GND pad open while
  Freerouting says 0 unrouted: it takes a pour as connecting every pad inside its outline, even where tracks cut the
  fill off; add a track or via there.
- *Dense board:* 0.30 mm around every pad costs room. Lower `--via-pad` before anything else gives way, and say so.
- *Pads that are meant to have vias:* `--allow REF.PAD`.
- *Slow:* the optimizer can take much longer than the routing; `--router.optimizer.enabled=false` for a first look.
- Tuning guide: `~/.cache/freerouting-skill/skills/freerouting/tuning.md` (its section on importing the SES predates
  this skill).

One stage at a time: `kicad-cli pcb export specctra`, Freerouting, `kicad11-api/scripts/board.py import-ses`.

## Checked

Run end to end with KiCad 11.0.0-rc1 and the pinned Freerouting, `--fresh`, optimizer off for brdstepper:

| Board | Result |
|---|---|
| ecc83 demo (2 layers) | clean; also when run on the already routed board |
| pic_programmer demo (2 layers, 19 copper texts) | 1 net and 1 GND pad open, nothing else |
| brdstepper (28 mm, 4 layers, 90 parts, both sides) | 0 vias under pads or near other nets' pads, 21 connections open, one 0.075 mm pad entry reported; opens in KiCad 10.0.8 |

brdstepper with only the board-level via rule left 11 open: on a board this dense the 0.30 mm costs connections. Expect to
finish such a board by hand or to choose a smaller `--via-pad`. Not tested: blind vias, differential pairs, `.kicad_dru`
rules (Freerouting takes them as `-de board.dsn+board.kicad_dru`, which this script does not pass; DRC applies them).
