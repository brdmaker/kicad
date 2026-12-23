---
name: kicad11-api
description: Edit KiCad boards headlessly with KiCad itself, through KiCad 11's API server - import an autorouter's SES, update the board from the schematic, add copper planes, fill zones and save the fills, move and flip parts, delete routing, list vias under or near pads - and write KiCad 10 boards back in KiCad 10 format. Also a small Python client for anything else in the API. Use instead of Python pcbnew or text edits of .kicad_pcb files, whenever a board has to be changed without the GUI.
---

# kicad11-api

KiCad 11 can run without a window as a server that opens a board and changes it with its own code. This skill wraps
that. Run `kicad11-cli/scripts/setup.sh` once first.

```
B=~/.claude/skills/kicad11-api/scripts/board.py
python3 $B info        board.kicad_pcb
python3 $B update      board.kicad_pcb --dry-run          # "Update PCB from Schematic"; finds board.kicad_sch
python3 $B update      board.kicad_pcb
python3 $B positions   board.kicad_pcb -o pos.json        # capture a manual placement
python3 $B place       board.kicad_pcb pos.json           # reference -> x, y, rot, side (any subset)
python3 $B import-ses  board.kicad_pcb board.ses          # router result, then zones are refilled
python3 $B refill      board.kicad_pcb
python3 $B planes      board.kicad_pcb                    # GND pours on F.Cu and B.Cu; --plane NET:LAYER,...  --remove
python3 $B unroute     board.kicad_pcb --net GND          # without --net: everything that is not locked
python3 $B via-pads    board.kicad_pcb --clearance 0.3 --allow U1.49
```

## What it does with your file

- Works in memory; the file is replaced only when everything succeeded, and the old one is kept as `BOARD.bak`.
  `-o OUT` writes elsewhere. Any refusal says "nothing was written".
- **Format:** a board that was in KiCad 10 format or older is written in **KiCad 10** format (one that was older than
  10 needs KiCad 10 from then on). A KiCad 11 board stays 11. `--format 10|11` decides otherwise. If converting to 10
  would lose something, it stops and lists it.
- KiCad rewrites the whole file, so a text diff is large; look at changes with `kicad11-diff`.
- Close the board in the KiCad GUI first (a `~NAME.lck` file makes the tool stop).

## Notes per command

- **update** matches by symbol identity, as KiCad does (`--by-reference` re-links by reference). New footprints are
  parked in a row left of the board and named, to be placed. Footprints without a symbol stay unless
  `--delete-extra`. Run `--dry-run` first and read it. The schematic is not changed.
- **place** uses the footprint origin, mm, KiCad's rotation. Place before routing: tracks do not follow, and vias left
  behind take the net of whatever they touch (it warns).
- **import-ses** deletes unlocked tracks and adds the session's. A session that has parts elsewhere than the board, or
  items it cannot match, belongs to another version and is refused. Parts never move. Sessions without a via library
  (the ones committed in some of our projects) are read as well.
- **refill** stores the fills in the file, so Gerber and STEP export do not need `--check-zones`.
- **planes** belongs after every finished routing (`kicad11-routing` does it itself; its SKILL.md has the rules, isolated
  grounds above all). Running it again replaces the planes it made.
- **via-pads** measures every via against the real shape of every copper pad, **same net included**, which no KiCad
  DRC rule does. Exit 1 if any is under a pad or nearer than the clearance. `--allow` excepts pads meant to have vias.

## Anything else: the Python client

`kiapi.py` needs only the `protobuf` package (installed by setup). `kiapi.py list [WORD]` prints the API's messages,
`kiapi.py show NAME` one message's fields.

```python
import sys; sys.path.insert(0, "<skill>/scripts")
import kiapi
with kiapi.Session("board.kicad_pcb") as k:              # add the .kicad_sch to have both open
    for v in k.items(k.board, "KOT_PCB_VIA"):
        print(v.net.name, v.position.x_nm, v.position.y_nm)
    k.call("board.commands.RefillZones", board=k.board)
    k.save(k.board, "out.kicad_pcb")                     # KiCad 11 format; see write_back() in board.py for 10
```

- Units are nm and degrees. Items are changed with `k.update(k.board, [item])`, deleted with `DeleteItems`, made with
  `CreateItems`.
- **Do not move footprints by changing `.position`:** pads and texts have absolute positions and stay behind. Use
  `move_parts()` from `board.py`.
- `AS_UNIMPLEMENTED` or `AS_UNHANDLED`: that call needs the GUI (selection, `RunAction`, interactive moves).

## Checked

`selftest.py BOARD.kicad_pcb` runs on a copy of a board of yours. On KiCad demos and the brdstepper board: pads after
moves, 37.5 and 45 degree turns and flips against computed positions (562 pads); a Freerouting session imported to
exactly the 1237 tracks and vias of the committed board; update from a changed schematic gives 0 parity issues in KiCad
10.0.8; `via-pads` against KiCad 10.0.8's DRC (all but one of its 126 other-net findings, which was 0.299 against
0.303 mm). Results open in 10.0.8. Not tested: blind and buried vias, very large boards, schematic editing through
the API.
