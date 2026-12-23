---
name: kicad11-cli
description: Install and run headless KiCad 11.0.0-rc1 (kicad-cli) with nothing from apt, and use what KiCad 10 does not have - converting KiCad 11 files or whole projects back to KiCad 10 (downgrade), PNG plots, stackup, Gerber compare and info, Eagle/Altium/PADS/EasyEDA import, Specctra DSN export. Use when a task needs KiCad 11, when a file was saved by KiCad 11 and KiCad 10 cannot open it, or before kicad11-api, kicad11-diff or kicad11-routing.
---

# kicad11-cli

```
SK=~/.claude/skills/kicad11-cli/scripts          # adjust to where the skills are installed
sh $SK/setup.sh                                  # once; about 20 s, 160 MB download, 0.9 GB on disk
sh $SK/kicad-cli pcb drc -o board.rpt board.kicad_pcb
```

`setup.sh` fetches the `binaries-11.0.0-rc1` branch of `brdmaker/kicad`, checks its commit and hashes against
`binaries.pins` before running anything, and installs into `~/.cache/kicad11-skill` (`$KICAD11_HOME`). The build
carries its own libraries and glibc: only git, tar, xz, bash and python3 are needed, on Linux x86_64. Symbols and
footprints are the official 10.0.8 ones. `$KICAD11_CLI` selects another kicad-cli 11.

To run the other KiCad skills (`kicad-drc`, `kicad-fab-export`, ...) with it: `export KICAD_CLI=$SK/kicad-cli`.

## Which KiCad for what

KiCad 11 reads KiCad 10 files; **KiCad 10 does not open files saved by 11.** Commands that check or export do not
rewrite the design (DRC may write the `.kicad_prl` view state). Commands that save do: `upgrade`, `import`, the merge
driver and everything through the API. So for a project that lives in KiCad 10:

- check and export with either version;
- change boards with the `kicad11-api` tools, which write a KiCad 10 board back in KiCad 10 format;
- convert anything else saved by 11 with `downgrade`.

```
kicad-cli pcb downgrade --target 10.0 -o board10.kicad_pcb board.kicad_pcb
kicad-cli project downgrade --target 10.0 -o out_dir project.kicad_pro       # schematics: always the whole project
```
It stops when something would be lost and lists it; `--dry-run` only lists, `--force` accepts the losses. Read the
list first.

DRC and ERC totals can differ from 10: 11 has more checks (`copper_outside_board`, `wired_implicit_power`).
Fabrication outputs for a KiCad 10 project are best made with the version it is reviewed in.

## Commands KiCad 10.0 does not have

| Goal | Command |
|---|---|
| PNG of layers, or of schematic sheets, to look at | `pcb export png -l F.Cu,F.Silkscreen,Edge.Cuts --dpi 200 -o dir/ B`, `sch export png -o dir/ S` |
| DSN for an autorouter | `pcb export specctra -o b.dsn B` (whole loop: `kicad11-routing`) |
| Layer stackup | `pcb export stackup -o s.csv B` (`--format json`) |
| Copper area, apertures, size of a Gerber | `gerber info --area F.gtl` |
| Are two Gerbers the same? | `gerber diff --exit-code-only A B` (0 same, 1 different; `--format text` for areas) |
| Foreign design to KiCad 11 project | `import -o name design.brd design.sch`; one file: `pcb import`, `sch import` (`--help` lists the formats) |
| Changes between two versions | `pcb diff`, `sch diff`: use `kicad11-diff` |
| Edit a board: SES import, update from schematic, zone fill, place | `api-server`: use `kicad11-api` |

## Limits

- Release candidate. No Python `pcbnew`: KiCad 11 dropped it; `kicad11-api` replaces it.
- `mergetool` needs the GUI program and does not work here; `kicad11-diff` merges boards without it.
- No 3D models in the build: unpack libraries from the `binaries` branch (its `unpack3d.sh`), or set
  `KICAD11_3DMODEL_DIR`. A board that names `.wrl` files exports without those parts, as in KiCad 10.
- `fp export svg` needs the output folder to exist; it says "Error creating svg file" with exit 0 if not.
- Tested here: everything in the tables above; `import` with one Allegro board only.
