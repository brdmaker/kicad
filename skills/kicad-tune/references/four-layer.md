# Worked example — four-layer controller

These are observations from one board. Recompute the limits for each project.
The sequence below starts from a connected board with signals on all four
layers. Use the same approach on a single problem block.

## 1. Find the path hidden by the total

A crystal block had three nets. Moving its series resistor and swapping the
locations of two electrically equivalent load capacitors shortened their combined
length. The MCU output leg nevertheless grew to 20.94 mm. Inspecting its
neighbors revealed a supply trace blocking a direct escape.

Move only the interfering power and return copper. Reconnect both sides of any
cut, refill and verify bypass access. The accepted output leg stayed on the
front and measured 6.79 mm with zero vias. Ground beneath that trace was still
incomplete. Keep startup and parasitic checks open.

## 2. Route a pair together

Plot the two layer sequences. Here, one data line ran on the back and the
other crossed two inner layers. Inspect a corridor beside the first line.
Test moving nearby power and boot vias before changing connector placement.
Check the new supply bottlenecks as well as the data pair.

Both lines ended up front → back → front with two vias each. For each line,
intersect its centerline with a buffer around the other line on the same
layer. Sum the covered lengths across layers. A 0.50 mm diagnostic radius
showed about 47 mm of proximity on a 61 mm pair. Inspect the remaining
separated sections at the protection device and MCU. A distance threshold
cannot tell whether the traces are parallel or have the intended impedance.

## 3. Recover useful ground

For a front trace use the adjacent inner layer, and for a back trace use its
own adjacent layer. Select the correct ground domain. For each outer segment
of length L, take ceil(L / 0.05 mm) evenly spaced midpoint samples. Multiply
the fraction inside filled ground by L. Divide the sum by total outer length.
Report inner length separately. Use arc length for arcs. Mark a zero denominator
as unavailable. Inspect the longest gap, copper necks and actual path to a
return via even when the percentage looks good.

On a diagnostic copy, retaining unused islands revealed copper beneath a
readback channel. Locate legal via sites where the island overlaps connected
ground on the other layer. Restore normal island removal, stitch, refill and
check that the intended ground survives and connects. Outer coverage rose
from 17% to 49%. A candidate reroute added vias and length, so the accepted
version kept the analog signal geometry.

## 4. Check power by endpoints

Follow the input through protection and each layer change to the far loads.
For each buck converter, separate the high-current switch-to-inductor path
from the bootstrap branch on the same net. One 0.20 mm switch path crossed
to the back and returned. Rerouting the supply feed allowed a 0.50 mm front
path. Two other regulators benefited from wider local paths. Check the
datasheet layout, feedback clearance, copper area and diode returns.

For an initial DC estimate, sum resistivity × length / (width × copper
thickness) along a simple series path. For a plated barrel use an approximate
cross section of pi × finished hole diameter × plating thickness. Use SI
units. For branches and parallel vias solve a conductance network instead.
Here a copper grid used one square per resistor, conductance equal to copper
thickness divided by resistivity, and via resistors between layers. Inject
1 A at one pad and sink it at the other. Compare the voltage difference at
two mesh sizes with identical contacts. Record assumptions and sensitivity.
This estimates copper loss only. Include return paths, device drops and
simultaneous load currents when budgeting operating voltage.

## Record each pass

Copy this into the project log, with paths relative to the project.

```text
Baseline revision and tool versions
Module, endpoints and reason for selection
Constraints, protected nets and allowed edits
Candidate changes and alternatives rejected
Metric | Before | After | Units | Method or assumption
Whole-board opens, errors, changed warnings and parity
Widths, via clearances, isolation and protected copper checks
Accepted revision or rollback, views and report paths
Remaining risks and next module
```
