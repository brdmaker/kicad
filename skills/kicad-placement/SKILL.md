---
name: kicad-placement
description: Prepare and keep a KiCad board's placement - lay the parts out in blocks outside the board outline, one block per IC following the schematic, with decoupling capacitors at their power pins and supply filters beside them; turn datasheet layout advice into rules and check them; capture the positions after placing by hand and write them back into the script that generates the board. Use when a board has unplaced parts, before and after manual placement, or when asked to group, place, check or record component positions.
---

# kicad-placement

Reserve B.Cu for all fixture test pads, including SWD, rails and returns.
Check the pogo pattern and underside component clearances with
[kicad-probe-map](../kicad-probe-map/SKILL.md) before freezing placement.

The final placement is the designer's work in the KiCad editor. This skill does what comes before and after it. Needs
`kicad11-cli` (`setup.sh`) and the schematic beside the board; the board must be up to date with it
(`kicad11-api`: `board.py update`).

```
P=~/.claude/skills/kicad-placement/scripts; B=~/.claude/skills/kicad11-api/scripts/board.py
python3 $P/blocks.py place board.kicad_pcb --dry-run      # the blocks and what to look at; then without --dry-run
python3 $P/blocks.py check board.kicad_pcb                # after placing by hand
python3 $B positions board.kicad_pcb -o positions.json    # capture;  python3 $B place board.kicad_pcb positions.json  puts them back
python3 $P/update-generator.py gen/board.py FIXED board.kicad_pcb --fields side,rot,x,y --origin centre --dry-run
```

## 1. Read the datasheets first

For every IC, look for "layout guidelines", "PCB layout", "decoupling", "exposed pad" in the datasheet (`kicad-libraries`
has `fetch-datasheet.sh`). Write what can be measured into `NAME.placement.json` beside the board, with the page:

```json
{"near": [{"part": "C5.1", "to": "U6.1", "max": 2.5, "why": "TPS560430 datasheet p.19: boot capacitor close to CB and SW"}],
 "block": {"R21": "U3"},
 "anchors": ["Q1"]}
```
`part` and `to` are REF.PAD, distances between pad centres in mm. What cannot be measured (keep the switch node small, no
copper under the antenna, sense lines apart) goes into `design.md` and into your report. Do not invent limits: a number the
datasheet does not give is marked as a guess in `why`.

## 2. Blocks outside the board

`blocks.py place` touches only parts **outside** the outline (`--all`: all that are not locked), so it is safe on a board
that is partly placed. Tell the user what is in which block.

- One block per IC, connector or module, in schematic order, in rows below the board.
- **Decoupling capacitors** (one pad on ground, the other on a supply): the smallest first, one for each `power_in` pin, at the
  IC they stand beside in the schematic. Bulk capacitors follow behind.
- **Filters** in a supply line (FB, L, FL between two supplies): beside the capacitor they feed.
- Everything else: to the IC it shares signals with, and where its connections are shortest. Each block is improved until
  no part finds a better place. No courtyards overlap (`--gap`, default 0.25 mm).
- `look at U5.14: nearest capacitor ... mm away` means the schematic gives that pin no capacitor of its own, or too few.
  That is a question about the schematic: report it.

The grouping depends on the schematic: symbols without `power_in` pins and capacitors drawn far from their IC are assigned
less well. Correct a wrong one with `"block"`.

**Then stop: the board is left for placing by hand.** The blocks are moved as groups in the editor (select, M). Do not place parts
on the board yourself unless asked.

## 3. After placing by hand

1. `blocks.py check`: rules (exit 1 if one is broken) and supply pins whose capacitor is farther than `--limit` (3 mm, a guess).
2. `kicad-drc`: overlapping courtyards, parts over the edge.
3. Capture with `board.py positions`, and commit that file with the board.
4. **If a script generates the board, write the placement into it now**, or the next run undoes the work: section 4.
5. Compare any time: `kicad11-diff/scripts/review.py board.kicad_pcb`.

## 4. Update the generator

`update-generator.py SCRIPT TABLE BOARD --fields ...` rewrites the numbers of a dictionary such as
`FIXED = {"U1": ("F", 90, 12.5, 30.0), ...}`. Read the script first and settle four things:

| Question | Option |
|---|---|
| Order in the tuple | `--fields side,rot,x,y` (`-` for an item to leave alone) |
| What x and y count from | `--origin 0,0`, `centre`, `topleft` or numbers |
| Origin of the footprint or centre of its courtyard | `--point origin` or `courtyard` |
| Words for the sides | `--sides F,B` |

**Prove them with `--dry-run` on a board the script has made and nobody has touched: it must show no changes.** Only then use it on
the hand-placed board. Expressions (`HALF - 3.2`) are listed and left alone, since they usually mean something; so are parts
missing from the table (`--add all` adds them). Comments and layout of the script stay, the old one is kept as `.bak`. Run the
generator afterwards and compare its board with the hand-placed one (`review.py old new`): no part may have moved.

## Limits

- Parts are placed on the front. Move them to the back in the editor, or with `"side": "back"` in a positions file.
- Distances are straight lines between pad centres; vias, planes and currents are not considered.
- `update-generator.py` handles one dictionary of tuples or lists per call. Other forms: read `positions.json` in the generator.
- Tested on boards of 63, 90, 189 and 405 footprints (17 s for the largest): no overlapping courtyards in KiCad's DRC. `update-generator.py`
  was tried on the tables of three real generators: no change for one that matches its board, and only real differences for the
  others (parts moved since, connectors the script aligns to the edge).
