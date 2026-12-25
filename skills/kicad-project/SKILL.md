---
name: kicad-project
description: Run a new KiCad board from requirements to fabrication files, headlessly - start the project, go through nine phases with a check at the end of each, and always know what is still open. Also checks the footprints of a schematic and hides the Footprint fields on the sheets. Use to start a KiCad project, to ask what the next step is or whether a board is ready, or when no other kicad skill obviously fits; it says which skill does what.
---

# kicad-project

```
P=~/.claude/skills/kicad-project/scripts                    # needs kicad11-cli: setup.sh
python3 $P/new-project.py psu --size 100x80 --layers 4 --title "Bench supply"
python3 $P/project-status.py psu/psu.kicad_pro              # first unfinished phase; --full: all of them
python3 $P/footprints.py psu/psu.kicad_sch                  # every part has a footprint that exists and fits its pins
python3 $P/hide-fields.py psu/psu.kicad_sch                 # Footprint fields off the sheets
```

`new-project.py` writes KiCad 10 files: empty schematic, board with outline and stackup, design rules, own library tables, a
file for placement rules, `design.md` with the questions to answer. The design rules in it (0.2 mm track and gap, 0.6/0.3 mm via,
0.15 mm minimum) are **guesses** until the fabricator is chosen. `project-status.py` works on any project with these file names.

## The nine phases

Work in this order; `project-status.py` checks the right-hand column. Going back is normal: change the schematic, then run
`board.py update` and check again from there.

| # | Phase | Done with | Finished when |
|---|---|---|---|
| 1 | Requirements | ask the user; `design.md` | no TODO left in `design.md` |
| 2 | Parts and datasheets | `kicad-libraries` | every IC, transistor and relay names a datasheet; local files exist |
| 3 | Schematic | written as text or by a generator; look at it (`sch export png`) | ERC without errors |
| 4 | Footprints | `footprints.py`, `hide-fields.py`, `kicad-libraries` for missing ones | all exist, pads match pins, fields hidden |
| 5 | Net classes | widths by current in the project file (`kicad-net-classes`) | a class besides Default, with nets assigned |
| 6 | Board | `board.py update` (`kicad11-api`) | outline closed, board and schematic agree |
| 7 | Placement | `kicad-placement`: rules, blocks; then **the user places by hand**; capture | all parts on the board, no overlaps, rules kept |
| 8 | Routing and planes | critical nets by hand, `kicad11-routing`; finishing tools and stitching vias in `kicad-route` | nothing open, no DRC error, copper planes in place |
| 9 | Fabrication | `kicad-fab-export`, `kicad-3d` for STEP and renders | outputs in `fab/` newer than the board |

The checks show that a phase is formally complete, not that the design is good. Read datasheets for ratings and pin functions, look
at every sheet and at the board (`sch export png`, `pcb render`), and say what has not been checked. **Ask the user** for
requirements, safety and isolation, the fabricator, and the placement; decide the rest and write it into `design.md`.

## Design for test on every project

Use [kicad-probe-map](../kicad-probe-map/SKILL.md) from schematic planning
through handoff. Put every fixture probe on B.Cu for a single-sided test bed.
Reserve underside access at placement. Regenerate the standard front and mirrored
back map and coordinate CSV after routing and when the board changes. Include
them with the review files. Flag missing access or front contacts explicitly.

## Front panel design

For projects with a faceplate, use [kicad-panel](../kicad-panel/SKILL.md)
during placement and at handoff. Reserve the actual cutter radii, plug access
and fastener clearance. Include the product name on a single natural laser
marking and supply the matching machining DXF and proof.

## Mobile review for every project

Build a [kicad-gallery](../kicad-gallery/SKILL.md) mobile 3D review and
offline HTML as soon as the board outline is closed. Refresh both for
handoff. Include the current probe map and fixture CSV, both PCB faces,
assembly views and a separate download for each available design package.
Keep the review outside the fabrication archive.

## During phase 8

Use [`kicad-tune`](../kicad-tune/SKILL.md) to improve one circuit block at a time.
Keep the last verified project, compare the affected paths and rerun full-board
checks after each pass. Its report comparison tool flags changed findings even
when the totals stay the same.

## Working without the editor

- **Text edits** are fine for schematics (after each: ERC, and `kicad11-diff` to see that only the intended items changed). Change boards
  through `kicad11-api` instead: it uses KiCad's own code and keeps the KiCad 10 format.
- Close a file in KiCad before changing it outside. The editor keeps the project file it loaded and writes it back: change
  `.kicad_pro` only while KiCad is closed.
- Zone fills are saved by `board.py refill`; a DRC without them needs `--refill-zones`.
- If a script generates schematic or board, the script is the source: change it there, and carry hand work on the board back into
  it (`kicad-placement`, section 4).
- Git: commit after each phase. `.gitignore` covers view state, backups and `checks/`.

## Conventions

- **The Footprint field is hidden on schematic sheets**, with Datasheet and Description. New symbols are made that way
  (`kicad-libraries`); `hide-fields.py` corrects existing sheets, `footprints.py` reports them.
- Copper planes are always added after routing; no vias under or near pads (`kicad11-routing`).
- Unconfirmed values are marked *(guess)*.

## Limits

- `footprints.py` reads the project's library table and the standard libraries of the KiCad 11 build, not the tables in your own KiCad
  settings: put libraries a project needs into its own table.
- Datasheet links are not opened; phase 2 only checks that one is named.
- Phase 5 cannot know the currents.
