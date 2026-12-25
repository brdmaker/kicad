---
name: kicad-tune
description: Optimize a placed or routed KiCad PCB one circuit block at a time. Use for layout review, finishing routes, reducing vias, improving oscillator, USB, ADC/DAC and power routing, restoring ground returns, or continuing an earlier tuning pass. Compare candidates with the last verified project.
---

# Tune a PCB by circuit block

Keep a working board throughout the job. Improve one current path or signal group,
then recheck the complete board. Use the project's KiCad version, stackup, process
limits and datasheets. The [worked example](references/four-layer.md) illustrates the
measurements and decisions on a four-layer board. Its dimensions and limits are
specific to that design.

## Establish a baseline

1. Locate the authoritative schematic, board and generator, if any. Record the
   branch, revision, tool versions and existing edits. Work in a separate project
   copy with the same filenames, project rules, library tables, relative paths
   and custom footprints. A lone renamed PCB may load default rules.
2. Follow `kicad-project` for upstream work. Trace each block from the schematic
   to actual pad numbers, net names and power domains. Check ERC, footprint
   mapping, schematic parity, current-based net classes and the loaded stackup.
   Resolve ambiguous pin mappings before changing the affected circuit.
3. Save a filled-board DRC report, layer views and a per-net table of track
   length by layer, width by segment and via count. Record the outline, holes,
   keepouts, net assignments, placement and locked copper. Identify protected
   nets and any existing warnings. Keep this baseline for final comparison.

## Get connected before polishing

For an already connected board, start at the next section. For a stalled board:

- Check the mechanical envelope, connector access, mounting hardware, isolation
  and courtyards. Follow `kicad-placement`. Put bypass capacitors by their power
  pins with short returns. Leave space for IC escapes and probe access. Move
  parts only within the approved mechanical and assembly constraints.
- Test blocked connections individually on a scratch copy. Inspect wrong pad
  rotations, impossible clearances and trapped pins. Individual paths can compete
  for the same space. Route critical MCU escapes, local analog and switching
  loops first. Preserve those paths when routing the remaining nets.
- Use `kicad-route` or `kicad11-routing` for the board version. If fills obstruct
  Freerouting, try DSN export without pours on the scratch copy. Preserve rule
  areas and isolation barriers. A trial using all four layers for signals can
  expose placement bottlenecks where the stackup permits. Restore the intended
  planes and check return paths before accepting any result.
- Import the SES into a copy. Check missing nets, opens and rule violations.
  Finish by block, moving the smallest set of blockers. Retain the best partial
  result separately until every intended connection is present.

## Work one block at a time

Choose the next block by risk. Fix unsafe isolation, incorrect connections and
undersized supplies before cosmetic improvements. For each pass:

1. **Define the test.** Name the endpoints, allowed changes, nearby protected
   nets and success metric. Draw both outgoing and return paths. Capture a
   close-up of every involved layer.
2. **Try alternatives from the same baseline.** Start with a local reroute.
   Then try a different escape, shifted via or nearby passive. Check pin
   functions, assembly access and other layers before moving anything.
   Use `kicad11-api` where compatible. Keep changes reproducible if generated.
3. **Refill and measure.** Save all intended zones, reopen the project and run
   the checks below. Compare exact copper on protected nets with `kicad11-diff`
   or the project's board API. Compare fill geometry too. Unchanged tracks can
   lose their reference plane when a neighboring via moves.
4. **Select or revert.** Reject new opens, shorts, isolation violations, rule
   relaxations and unintended edits. Weigh electrical gains against area, via
   count, supply margin and return continuity. Preserve the previous candidate
   when a gain in one metric causes an unacceptable regression elsewhere.
5. **Checkpoint.** Record the accepted revision, before/after numbers, changed
   neighbors and unresolved risks. Start the next pass from this revision.
   On “continue”, read that record and verify the revision before editing.

## What to measure

| Block | Local work and acceptance checks |
|---|---|
| MCU and oscillator | Follow the crystal and MCU layout notes. Check each oscillator pin, series resistor and load capacitor separately. Keep the loop compact, away from clocks and switch nodes. Review guard, reference, stray capacitance and startup margin. |
| USB and differential signals | Trace connector through protection to receiver. Keep pair geometry consistent through bends and transitions, provide nearby return vias and minimize stubs. Record lengths, layer order, via count, same-layer spacing and uncoupled runs. Use the real stackup for impedance and delay. |
| Ground and isolation | Inspect both sides of each gap in the return copper. Place same-domain vias near return pins, capacitors and transitions. Check every layer, hole, pad, anti-pad, edge and hardware clearance. Refill and verify electrical contact on the intended regions. Keep isolated domains separate. |
| ADC, DAC and references | Trace the source, divider, filter, reference and return to the converter. Preserve matched channels, avoid noisy neighbors and check settling, input range and output headroom. For circuit changes rerun the relevant model and calibration checks. |
| Regulators and distribution | Trace input protection to the far loads. Check high di/dt loops, input bypass, switch pin to inductor, bootstrap branch, feedback and return separately. Keep switching copper compact. Size traces and via barrels for load and heat. Measure point-to-point drop and check the worst remaining bottleneck. |

## Verify and hand off

Run `kicad-drc` and the project's width, via-to-pad and mechanical checks.
For a CLI supporting these options, run the following in each filled project,
using different report paths. Confirm the parity option actually ran.

```sh
kicad-cli pcb drc --all-track-errors --schematic-parity --format json -o "$REPORT" "$BOARD"
```

Compare full reports with the same KiCad version, units, rules, libraries and
severity settings. Keep warnings in both reports.

```sh
python3 ~/.claude/skills/kicad-tune/scripts/compare-drc.py before.json after.json
```

Exit 0 permits unchanged warnings. Exit 1 flags candidate errors, opens or
new findings for review. Exit 2 indicates unusable input. An empty parity list
can also mean the check was omitted. The script cannot verify command flags,
waivers, rules or electrical behavior.

Preserve B.Cu access for the single-sided fixture. Regenerate and verify the
[probe map and CSV](../kicad-probe-map/SKILL.md) on the final board. Compare
coordinates, net assignments, contact spacing and bottom access with the baseline.

Deliver before/after views, per-net data, full reports and assumptions. For a
project archive, extract it into a fresh directory, reopen and rerun checks
there. Report remaining warnings separately from errors. Keep fabrication
pending unresolved safety, schematic, thermal and signal-integrity checks.

## Mobile handoff

Build the [interactive gallery](../kicad-gallery/SKILL.md) for every PCB project.
Refresh the viewer and static images from the final verified board.
