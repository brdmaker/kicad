---
name: kicad-probe-map
description: Design bottom-side test points for a single-sided pogo fixture and regenerate a consistent front and mirrored back probe map, PNG and fixture CSV from a KiCad PCB. Use on every board during test planning, placement review, tuning and handoff, including SWD and production test access.
---

# Plan one-sided test access

Use **B.Cu for every fixture contact**, including programming, returns and rail
sense. A single bank of spring pins approaches the underside of the bare assembly.
Keep status LEDs and user controls on the enclosure face the design requires.
Surface-mount assembly preferences are separate from the probe side.

1. Before routing, list the required measurements and programming interface.
   Match each to a schematic net, tolerance, return domain and fixture pin.
   Cover ground, rails, target voltage sense, reset, clocks/data, supervision
   and key analog nodes where electrically appropriate. Avoid loading sensitive
   nodes or creating long stubs. Document intentional omissions.
2. Use unique TP references. Use exposed B.Cu plus B.Mask pads, no paste, no
   component or BOM line. Keep via drills and silk off the contact area. Start
   from the selected pin tip, barrel, travel and fixture tolerances. STMAN uses
   1 mm round pads on at least 2.54 mm centers. Use the actual jig limits.
3. Reserve bottom clearance for probe barrels, connectors, solder tails,
   hardware, tooling pins, clamps, board supports and any fitted components.
   Keep the board from flexing. Locate the fixture from asymmetric landmarks
   or keyed tooling. Check access before enclosure assembly. Preserve all
   isolation distances, including between fixture returns.
4. Use short connections to the existing network. Check signal returns after
   adding vias. Refill and run full DRC, schematic parity and ERC. Inspect the
   actual solder-mask and paste plots. A front-side contact is a fixture
   incompatibility. Move it within the authorized design scope or report it.
   Do not silently relax the requirement.

## Produce the standard map

Run on the actual saved board after placement, after layout changes and in the
final project archive. Use Python 3.10+ and CairoSVG for PNG. SVG and CSV use
only the standard library. Generate in a clean output folder.

```sh
tool=~/.claude/skills/kicad-probe-map/scripts/probe_map.py
python3 "$tool" board.kicad_pcb -o review --png
# With the project's reviewed profile and fixture pitch in mm
python3 "$tool" board.kicad_pcb -o review --config probe-profile.json --pitch 2.54 --png
```

- Deliver **probes.svg**, **probes.png** and **probes.csv** together. The
  standard view shows front on the left, mirrored back on the right, numbered
  leaders at actual pad centers, a grouped net legend with face letters and
  two project-specific handling notes. Use purple for programming, orange for
  rails, teal for supervision, blue for signals and slate for returns.
- Both CSV faces use the same front-view Edge.Cuts bounding-box top left,
  millimeters right and down. Preserve the absolute KiCad coordinates too.
  Only the rear drawing mirrors X. Convert to the jig coordinate system once,
  then verify at least three non-collinear positions and programming order.
  Verify all CSV rows against the actual pads through KiCad. Check the image
  for obscured dots, labels, connector orientation and ground-domain warnings.
- The script rejects any front contacts by default. Use `--allow-front` only
  to document an existing exception for review. It does not qualify a board
  for a single-sided fixture. `--pitch` checks same-face center spacing.
  A nonzero exit means no accepted map. Remove stale exports. For designs with
  no probe access, report that gap instead of reusing another board's map.

## Customize per project

Start without a config. Review the discovered list against the schematic and
fixture plan, then save an explicit `nets` dictionary mapping every reference
to the exact board net. Each subsequent run checks it for additions, removals
and changes. The [STMAN profile](examples/stman.json) is a worked example.
Its notes, pin order, voltage limits and connections apply only to that board.

Optional JSON fields include `pattern` (full reference regex, default TP followed
by digits), `groups` (ordered heading to reference list), `names` (display aliases),
`colors` and `landmarks` (reference to hex color), `markers` (unlabelled landmarks),
`offsets` (reference to callout displacement in screen pixels, after mirroring)
and `notes` (two strings). Unlisted contacts are grouped heuristically. Review
those groups. Use the full net in CSV, especially for similarly named returns.

The reader handles standard saved footprint and single SMD pad records with
numeric or named nets, board-level Edge.Cuts lines, rectangles, polygons,
circles and three-point arcs. It draws outline bounds and approximate pad
context. For unusual syntax, custom or multipad contacts, internal cutouts,
panelized boards or incomplete discovery, verify in KiCad and adapt the reader
before release. The drawing is a guide. Generate tooling from verified
coordinates and mechanical data. Independently check mask expansion, copper
clearance, probe access, loading and fixture safety.

Run `python3 -m unittest discover -s tests` from this skill directory.

## Mobile handoff

Build the [interactive gallery](../kicad-gallery/SKILL.md) for every PCB project.
Compare every selectable probe against the fixture CSV and include the static map.
