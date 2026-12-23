---
name: kicad-net-classes
description: Design the schematic so the board starts with the right track widths - split the nets by the current they carry (heavy return vs signal ground, power vs signal), put the net classes in the project from the schematic, join the grounds at one net tie, and check a routed board against the classes. Use when drawing or generating a schematic for a board that has power or mains-level currents, when a router makes a heavy net thin or a tiny pad gets a fat track, or when asked for track widths, net classes, current capacity, or star ground.
---

# Net classes by current, decided in the schematic

A router only knows what the net classes say. If the bus return and the 3.3 V logic ground are one net,
the net gets one width: either 0.3 mm (the bus burns) or 3 mm (it will not fit the MCU pads). So decide
the current of every net while drawing the schematic, split the nets where the currents differ, and write
the classes into the project before the first track exists.

## 1. Classify every net by current (a table in the schematic's notes)

| Class | Current | Width (1 oz, 10 K rise, outer) | Typical nets |
|---|---|---|---|
| signal | < 50 mA | 0.2-0.3 mm (the pad size decides) | logic, sense, gate drive, LED drives |
| medium | 0.1-1 A | 0.5 mm for 1 A | a 15 V rail, a buck's switching node, relay coils |
| power | 1-5 A | 1-3 mm | the 24 V feed, a motor phase, a brake resistor path |
| heavy | > 5 A | 3.5 mm and up, or a pour | a bus and its return, mains in, a bridge |

`scripts/netclass.py width 6` gives the IPC-2221 width (6 A: 3.56 mm at 1 oz, 10 K rise outer; inner layers need about
2.6 times the width: `--internal`; 2 oz halves it). Use RMS current for the heating, peak for fuses and pulses (a pulse shorter than
about 10 ms heats little). Voltage sets the clearance, not the width: a 400 V net needs its own class for the gaps.

## 2. Split nets where the current differs

- **One ground per job.** The return of the big current (`BUS_N`: capacitors, connectors, bridge diodes, the switch's emitter) and
  the signal ground (`SGND`: controller, ADC dividers, LEDs, comparators, the small supply) are **two nets** in the schematic.
  Join them with one net tie (`Device:NetTie_2`, footprint `NetTie:NetTie-2_SMD_Pad2.0mm`) at the point where the
  signals should reference the heavy return, close to the bus capacitors. No big current flows through the tie.
- **Move the small parts, not the big ones.** Take every part that only carries signal current off the heavy net (a pin on a
  heavy net with a 0603 pad forces a fat track into a small pad).
- A net that changes character (a rail that feeds a switch and a sensor) gets a series element or two names (`V15`,
  `V15_SENSE` through a resistor or a ferrite) so the sensitive part has its own net.
- Sense (Kelvin) connections of a shunt or a resistor are their own nets, not a branch of the current net.
- Put the net tie, PWR_FLAGs for both grounds and the rule in the schematic (a text note), so the next person does not "fix" the split.

## 3. Write the classes into the project, from the schematic

In `.kicad_pro`, `net_settings.classes` (width, clearance, via size per class) and `netclass_patterns` (net name pattern to class).
With a generator (e.g. hardware/kigen) keep the table in the parts file and write both from it, so the schematic, the
project and the router agree:

```python
EXTRA_CLASSES = {"Return": {"clearance": 0.25, "track_width": 1.5},
                 "Medium": {"clearance": 0.25, "track_width": 0.5}}
EXTRA_CLASS_NETS = {"Return": ("BUS_N",), "Medium": ("V15", "SW15")}
NETCLASS_POWER = ("BUS_P", "AC_L", "AC_N")          # the HV / heavy class: wide and with the big clearance
```
KiCad takes the larger clearance of two classes between two nets, so a 1.5 mm class on the HV nets keeps 1.5 mm
to everything, including the return, without making the return's own gaps large.

## 4. Check the result

```
python3 scripts/netclass.py report psu.kicad_pro psu.kicad_pcb --min-amps BUS_N=6 BUS_P=6 V15=0.4
```
prints every net with its class width, the widths actually used, the length, and flags tracks narrower than the class and nets whose
width cannot carry the current you state (exit 1). Fix the schematic classes first, then pour or widen. Also read the DRC (`kicad-drc`).

## Traps

- A pattern list is matched in order; the first hit wins; names are exact or `*` wildcards.
- Freerouting and other routers shrink a track to enter a pad only if the rules allow it: a class wider than the pad needs the rule
  `Neck`/pad-entry allowance, otherwise it fails or violates. Keep heavy nets on big pads (pours, THT, screw terminals) and split small pads off.
- Inner layers carry less than outer ones; a 2-layer board's heavy nets need pours or 2 oz.
- Nets named only by a part pin (`Net-(R1-Pad2)`) get the Default class: name every current-carrying net.
