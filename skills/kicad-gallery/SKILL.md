---
name: kicad-gallery
description: Build a mobile interactive 3D gallery and an offline HTML copy for every KiCad board review and handoff. Use for phone previews, enclosure and PCB inspection, assemblies, exploded views, probe lookup and downloadable review files. Works with a bare PCB or optional enclosure CAD.
---

# Review a board on a phone

Include this gallery for every project with a saved PCB and a closed outline.
Start with the board. Add assembly solids when available. Regenerate after
layout, probe, enclosure or artwork changes. Keep review output outside fab/.

## Build locally

Use a supported kicad-cli on PATH or set KICAD_CLI to the executable from
[kicad-cli](../kicad-cli/SKILL.md) for the project's file version. Verify
`pcb export stl --help` includes --board-only and --user-origin. This skill
uses the parser beside it in [kicad-probe-map](../kicad-probe-map/SKILL.md).
It does not require the pcbnew Python module.

From the skill folder, use Node 18 or newer, npm, Python 3.10+ and system
Cairo. Install into a separate Python environment. Install cadquery there
only for STEP imports. The pinned JavaScript packages are bundled locally.

```sh
python3 -m venv /tmp/kicad-gallery-env
. /tmp/kicad-gallery-env/bin/activate
python -m pip install Pillow CairoSVG
npm ci
python -m unittest discover -s tests
python scripts/gallery.py /path/to/board.kicad_pcb -o /path/to/review
```

For the optional browser smoke test, install the Python playwright package
and its Chromium browser, or set CHROMIUM to a local Chromium executable.
Run `python tests/mobile.py` to exercise offline rendering, a rotated back
pad, face changes and phone layouts.

Open index.html in a browser with WebGL 2. The board-only version opens
directly on the front and offers both faces and available probes. The
offline gallery-offline.html embeds the viewer, assets and images. Project
downloads and links to other versions belong to the online page only.

## Add an assembly

For a front panel use [kicad-panel](../kicad-panel/SKILL.md). Show the
natural-metal preview on the assembled face, include the flat proof and
offer the DXF and laser mask as a separate panel download.

Keep a gallery.json beside the project inputs. Paths are relative to that
file. Supply only trusted local files and use a dedicated output folder.
Run the same command with `--config /path/to/gallery.json`. Remove missing
entries and replace the example values with measured data.

```json
{
  "title": "Controller",
  "subtitle": "Rev B · fit prototype",
  "notice": "Check plug access on a physical sample.",
  "offset": [0, 0, 12],
  "parts": [
    {"name":"Case","role":"base","file":"Base.step"},
    {"name":"Lid","role":"cover","file":"Cover.step"},
    {"name":"Face","role":"panel","file":"Face.step","color":"#19232f"},
    {"name":"Lid screw · M3 × 8 mm","role":"cover","file":"Fasteners.step",
     "index":0,"fastener":true,"explode":[0,0,12],
     "bounds":[[7.15,7.15,22],[12.85,12.85,31.65]]}
  ],
  "components": {"U1":{"type":"body","size":[8,6,2],"offset":[2,0]}},
  "decals": [
    {"role":"panel","file":"Mark.svg","center":[40,-2.03,15],
     "size":[86,30],"rotation":[1.570796327,0,0]}
  ],
  "images": [
    {"title":"Assembly","file":"front.jpg","link":"Case"},
    {"title":"Fixture","file":"probes.png","link":"Probes","caption":"Back view mirrored."}
  ],
  "files": [
    {"file":"probes.csv","title":"Fixture coordinates"},
    {"file":"project.zip","title":"Project and checks"}
  ]
}
```

- Use millimetres. The board origin is the lower left of the front-view
  outline bounding box on B.Cu. +X goes right, +Y toward the top, +Z toward
  F.Cu. The offset places that origin in assembly space. The viewer reports
  coordinates from the **upper** left with Y down to match the fixture CSV.
  Confirm the exported width, height, thickness and origin against KiCad.
- Use STEP or STL in assembled positions. Print-oriented meshes may have
  been rotated and translated. Use zero-based solid indices for multi-solid
  STEP. Include bounds for indexed parts. The build rejects changes over
  0.05 mm. Confirm identity visually when two parts share the same bounds.
- Assign each part a role of base, cover, panel, pcb, saddle or rail.
  The panel faces −Y, the lid lifts in +Z and the saddle moves in +Y.
  The rail starts hidden. Set fastener true on individual hardware solids,
  name their sizes and assign the parent role they move with. Their optional
  explode vector adds travel to the parent motion. Use actual screw seats,
  washers and nuts from the mechanical assembly. Check bearing areas,
  engagement, tool access and collisions in CAD.
- Make decals transparent SVGs sized to the whole surface. Place them
  slightly outside the surface. Rotations use XYZ radians. The optional
  body proxy uses XYZ size and XY offset from the footprint in assembly
  axes. Use type skip to suppress a proxy. Package guesses and illustrative
  connector shapes in web/model.js need verification. Use [kicad-3d](../kicad-3d/SKILL.md)
  for detailed component models and dimensional review.
- By default a TP followed by digits identifies a probe. Each must have
  one exposed SMD pad, a net and copper and mask on its own side only.
  Set pattern to a full-match regular expression for a different naming
  convention. Check each contact against the fixture CSV. The gallery can
  display front contacts for review. Keep production fixture contacts on B.Cu.
- Include current static assembly, interior, mounting, panel and probe
  images as applicable. They remain readable without WebGL. Use PNG, JPEG
  or WebP. Offer the PCB archive, current schematic, fixture CSV and any CAD
  as separate files. Use the optional as field for download filenames.
  When comparing versions give each a unique page, offline and download
  name and set alternate to an object with page and title. Keep pinout
  changes visible in notice and supply an explicit wiring table.

## Verify and hand off

1. Check both board faces against the current KiCad plots, including
   asymmetric drill and pad locations. Check component side, LED alignment,
   ports, fasteners, rear mount and label orientation. Read back several
   named nets and XY coordinates. Keep the saved board and matching reports
   together. Run ERC, DRC and parity checks separately.
2. Test portrait at 320 and 390 px, landscape, touch rotation, pinch, pan,
   reset, expansion, PCB flip, probe selection and any part toggles and
   exploded travel. Confirm all images load, every link resolves, and the
   offline HTML works with networking disabled. Keep a static view for
   browsers without WebGL. State which browser and hardware were tested.
3. Give the user a direct mobile preview where available and a downloadable
   offline copy. Serve only the reviewed directory, with owner-only access
   by default. Keep private designs off public hosts. Verify access before
   sharing. Explain remaining fit assumptions and any unverified behavior.
