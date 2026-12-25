# KiCad skills for Claude Code

Skills that drive KiCad headlessly from Claude Code: the `kicad-*` skills on a bundled
`kicad-cli` (KiCad 10.99 development build), the `kicad11-*` skills on KiCad 11.0.0-rc1
(fetched from the `binaries-11.0.0-rc1` branch). Linux x86_64.

| Skill | What it does |
|---|---|
| `kicad-project` | **Start here**: a board from requirements to fabrication in nine checked phases; says which skill does what |
| `kicad-placement` | Blocks per IC beside the board, datasheet rules, capture of a manual placement, update of generator scripts |
| `kicad-setup` | Install and check everything: kicad-cli, libraries and global tables, SolidCraft CLI, Freerouting (`doctor.sh`, `setup.sh`) |
| `kicad-cli` | The bundled `kicad-cli` with library setup and 3D model fetching |
| `kicad-libraries` | Search the official symbol and footprint libraries; create a missing part (datasheet, symbol, footprint) |
| `kicad-drc` | ERC and DRC with a short summary and an exit code |
| `kicad-fab-export` | Gerbers, drill, placement, BOM and a fabricator zip |
| `kicad-net-classes` | Decide the current of each net in the schematic, split heavy returns from signal grounds (net tie), write net classes with the right widths into the project, check a routed board against them (`netclass.py width`, `netclass.py report`) |
| `kicad-route` | Routing with the KiCad 10.0.8 bundle, and tools for finishing: stitching vias, a path for a single connection, moving parts free, splitting a net, `.kicad_dru` pitfalls |
| [`kicad-panel`](skills/kicad-panel/SKILL.md) | Create black anodized aluminium panels, 2 mm cutter profiles, single-colour laser masks and fit proofs |
| [`kicad-gallery`](skills/kicad-gallery/SKILL.md) | Build a mobile 3D viewer and offline gallery for every project, including assembly layers, probes and downloads |
| [`kicad-probe-map`](skills/kicad-probe-map/SKILL.md) | Plan B.Cu test points for one-sided fixtures and generate front/back probe maps and fixture coordinates |
| [`kicad-tune`](skills/kicad-tune/SKILL.md) | Tune one circuit block at a time, compare electrical paths and DRC reports, and preserve verified routing |
| `kicad-3d` | STEP/GLB export with component models, renders, simple 3D bodies via SolidCraft's CLI |
| `kicad11-cli` | Install and run KiCad 11.0.0-rc1 (self-contained); convert KiCad 11 files and projects back to KiCad 10 |
| `kicad11-api` | Change boards headlessly: SES import, update from schematic, zone fills, copper planes, placement, via-to-pad check |
| `kicad11-routing` | Autoroute from start to finish with Freerouting, add copper planes, and check the result |
| `kicad11-diff` | Item-by-item changes of boards and schematics, with pictures; item merge of boards in git |

## Install

    git clone --depth 1 --branch claude-skills https://github.com/brdmaker/kicad ~/kicad-skills
    ~/kicad-skills/install.sh            # links skills/* into ~/.claude/skills
    ~/.claude/skills/kicad-setup/scripts/setup.sh        # kicad-cli, libraries, SolidCraft CLI, Freerouting (about 940 MB on disk)
    ~/.claude/skills/kicad-setup/scripts/doctor.sh       # check what is set up

The skills find each other as siblings in the skills folder. Runtime packages
(wxWidgets, OpenCascade, Boost and others) must be installed; the wrapper lists
what is missing. The branch is about 75 MB, mostly the compressed binaries.

For mobile reviews, follow the [gallery setup](skills/kicad-gallery/SKILL.md#build-locally)
for npm and Python dependencies. The gallery was tested with KiCad 9.0.2.

## Notes

- Freerouting is hash-pinned (`brdmaker` branch: master `4b889972` + our patches) and unpacked by `kicad-setup`, together with its routing/tuning guide (`~/.cache/freerouting-skill/skills/freerouting/`, from the `binaries` branch of `brdmaker/freerouting`). The pinned build routed a 120-net KiCad 10 board headless with its bundled JRE; `kicad-setup` itself has not run it from this repo, so run `setup-freerouting.sh -V` first.
- Other tools, except the gallery, were run against the bundled build. Generated symbols and
  footprints still need checking against the part's datasheet.
- SolidCraft's CLI is fetched by `kicad-3d/scripts/setup-solidcraft.sh` from the
  prebuilt `bin-cli-*` branch of `brdmaker/solidcraft` (checksum verified), with
  the official release as a fallback. It is not part of this repository.
- Datasheet and release downloads go through the sandbox's network policy. When
  a host is blocked, the scripts print `NETWORK_BLOCKED host=...` and the skills
  tell Claude to ask the user to allow that host.
- KiCad 10 does not open files saved by KiCad 11. The `kicad11-*` tools write a KiCad 10 board back in KiCad 10
  format; see `kicad11-cli` for everything else.
- Importing an autorouter's SES result: `kicad-cli` cannot do it. `kicad11-routing` does it with KiCad 11, `kicad-route`
  with the 10.0.8 bundle's `_pcbnew` module (branch `binaries`; `kicad-setup`'s doctor shows whether it is there).
- KiCad itself is GPLv3 and its libraries are CC-BY-SA 4.0 with an exception for
  use in designs; see the upstream repositories for the exact terms.
