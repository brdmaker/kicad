# KiCad 11.0.0-rc1, headless (orphan branch `binaries-11.0.0-rc1`)

`kicad-cli` for x86-64 Linux, built from this repo's `master` at `3d84f2c41d58f0342bbc45ad188d1612282b6442`
(no source changes) on Ubuntu 24.04. It brings its own glibc and every shared library, so nothing needs to be
installed on the host. No GUI. This branch shares no history with the source branches; KiCad 10.0.8 stays on
the `binaries` branch.

    git clone --depth 1 --branch binaries-11.0.0-rc1 https://github.com/brdmaker/kicad kicad11-bin
    kicad11-bin/install.sh /opt/kicad-11.0.0-rc1      # checks SHA256SUMS first; about 0.9 GB unpacked
    /opt/kicad-11.0.0-rc1/kicad-cli version

| file | what |
|---|---|
| `kicad-11.0.0-rc1-runtime.tar.xz.part-00`, `-01` | `kicad-cli`, the eeschema, pcbnew, gerbview and cvpcb modules, the 3D plugins, schemas, all shared libraries, the loader (one archive, split for GitHub's file limit) |
| `kicad-10.0.8-data.tar.xz` | the official 10.0.8 libraries, same file as on `binaries`; only symbols, footprints and templates are unpacked |
| `install.sh`, `lib.sh`, `kicad-cli`, `SHA256SUMS` | installer, wrapper, checksums |
| `build.sh` | how it was built and packed, with the apt package list |

## Know before use

- **Release candidate.** Files saved by 11 do not open in KiCad 10. Reading, checking and exporting 10.x files
  leaves the board and schematic alone, but DRC may write the project's `.kicad_prl` (view state) next to it.
- **No Python `pcbnew`.** KiCad 11 has dropped the SWIG module; 10.0.8 on `binaries` still has it.
- **No 3D models here.** Unpack them from `binaries` with its `unpack3d.sh PREFIX LIBRARY...`, using this prefix,
  or set `KICAD11_3DMODEL_DIR`.
- `KICAD10_*_DIR` and `KICAD11_*_DIR` point at the bundled libraries unless already set. Settings and library tables
  are in `PREFIX/config/11.0`; set `KICAD_CONFIG_HOME` to use others.
- `pcb export specctra` (DSN for an autorouter) is included; 10.0.8 does not have it.

## Checked

Installed from these archives and compared with 10.0.8 on the same files:

- ERC, DRC, netlist, PDF, Gerber, drill, DSN, STEP, render, BOM and position export on four KiCad demo projects.
- Planted faults (thin track, shorting pad, changed footprint, removed tracks, removed wires, missing footprint
  library) are found, with the same unconnected counts as 10.0.8.
- Netlist of the `video` demo identical; Gerbers of `StickHub` equal within 50 nm (arc rounding).
- `version`, ERC, DRC, DSN, STEP and render run in a chroot holding nothing but the bundle and the project.

DRC and ERC totals can differ from 10.0.8: 11 adds checks such as `copper_outside_board` and
`wired_implicit_power`, and compares footprints with their library differently (`video` demo: 0 mismatches, 129 in 10.0.8).

Licence: GPLv3 (`LICENSE.GPLv3`; the others are in `usr/share/doc/kicad` of the bundle). Bundled system libraries
are unmodified Ubuntu 24.04 packages apart from stripping.
