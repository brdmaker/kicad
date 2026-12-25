---
name: kicad-panel
description: Design and verify black anodized aluminium front panels for KiCad projects. Use whenever a product needs a faceplate, end-milled connector openings, indicator holes, a single natural-metal laser marking, panel CAD, DXF, SVG or a mobile assembly proof. Include the product name.
---

# Create a machined and laser-marked panel

## Process defaults

Use **2 mm black anodized aluminium**. A **2 mm end mill** leaves at least
**R1 mm** on every internal profile corner. Mark the front face in a single
laser operation showing the natural aluminium colour against the black finish.
Use the actual product name prominently. Keep all legends understandable in
monochrome. Check the marking contrast and stroke widths on a material coupon.

## Establish a fit drawing

1. Read the matching PCB, schematic, connector drawings and enclosure CAD.
   Identify the operator's side and the product name. Establish a front-view
   lower-left datum, X right and Y up in mm. Document the transform from board
   to panel. Account for the sheet thickness, seat, standoffs and PCB height.
2. Transfer fastener centers, head or washer diameters, optical axes, switches,
   mating plug envelopes and latch travel. Check labels against actual pin
   positions from the outside, especially for connectors on B.Cu. Preserve
   service access and show the first and last pins of each field connector.
3. Sweep the full plug through the 2 mm thickness and test its corners against
   the actual radiused cut. Budget machining, assembly, board and connector
   tolerances. Increase clearance where needed. Flag provisional heights and
   any unmeasured plug explicitly. Check webs between cuts and at the edge,
   screw bearing, connector shadows, burrs, insulation and panel bonding.
4. Use tangent arcs on the finished profile. Keep square external corners
   where appropriate. Apply cutter compensation once in CAM. Use a drill
   for smaller holes. A hole equal to the cutter diameter has no room for
   circular interpolation. Drill it or qualify a center-cutting plunge.
   Confirm any special relief with the designer before changing a visible opening.

## Draw the face

Aim for a restrained sci-fi instrument style. Give the name a slight forward
slant, use pairs of narrow angular traces and a few diagonal bars, and align
index marks to the connector pitch. Leave quiet space around screws, optical
windows and legends. Prefer functional labels over decorative text. Keep a
consistent baseline and avoid decorative marks that resemble extra indicators.
Check actual-size readability and minimum stroke and gap on a test piece.

## Generate the files

Use the script here for a rectangular blank with round holes and rounded
rectangular windows. For other contours, keep the same drawing convention,
add the shape to the mechanical model and verify its cutter access separately.
Run from the skill folder with Python 3.10+ and system Cairo.

```sh
python3 -m venv /tmp/kicad-panel-env
. /tmp/kicad-panel-env/bin/activate
python -m pip install ezdxf matplotlib 'shapely>=2' CairoSVG
python -m unittest discover -s tests
python scripts/panel.py examples/face.json -o /tmp/panel-demo
```

Generate a project JSON from the same feature dimensions as the enclosure.
See [the working example](examples/face.json). Coordinates are always in the
operator's frame. The SVG writer handles the page Y inversion once.

| Input | Meaning |
|---|---|
| product, size | Required product name and [width, height] |
| title | Product center [x, y, glyph height] |
| thickness, mill | Stock thickness and cutter diameter, each defaulting to 2 mm |
| holes | Each uses id, center [x,y], diameter and optional head diameter for the reserved area |
| windows | Each uses id and rect [left, bottom, width, height]. The radius defaults to half the mill diameter. Optional envelope uses the same rectangle format for the projected plug or body |
| labels | Rows of [text, center X, center Y, glyph height] |
| lines, accents | Each line is [width, point, point, …]. Each accent is a filled polygon of XY points |
| mark_clearance, review_web | Default 0.25 mm mark setback and 1 mm web warning threshold. Adjust for the actual shop |

Run the generator into a fresh output directory. Review Panel-checks.txt for
thin webs, projected clearance, hole process and analytical volume. A warning
threshold is a review aid. The 2D envelope check covers only the supplied
projection. The script does not check tolerances, driver access, cutting
speeds, holding tabs or material strength.

## Check and deliver

- Reopen Panel-cut.dxf in mm. Confirm closed CUT contours and true circular
  arcs. Compare the cut dimensions, hole centers, radii and volume against
  the native CAD and exported STEP. Check the real tool and workholding
  before machining. Cut internal features before freeing the perimeter.
- Send only Panel-mark.svg to the laser process. Its black filled paths
  indicate material to mark. Preserve the full page at 1:1, including empty
  margins. Verify orientation and letter counters after import. A printout
  or coupon should align exactly with the machining datum.
- Keep Panel-proof.png and Panel-proof.svg as illustrations. Use the
  transparent Panel-preview.svg as a decal on the black faceplate in the
  [mobile gallery](../kicad-gallery/SKILL.md). Include the proof as a
  static view. Check the assembled and exploded views and mounting hardware.
- Package the DXF, laser mask, checks, matching STEP and a separate reference
  folder for the source dimensions and proof. Include variant-specific pin
  tables where needed. Link the panel package in the gallery and keep it
  separate from Gerbers. State remaining fit and finish checks before release.
