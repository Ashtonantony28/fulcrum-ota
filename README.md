# Fulcrum: a full-custom two-stage op-amp in SKY130, with SKILL layout generators

Fulcrum is a Miller-compensated two-stage CMOS op-amp taken from hand sizing to
a DRC-clean, LVS-matched, RC-extracted layout in the open SkyWater SKY130
process, plus a set of Cadence SKILL generators (a common-centroid PCell, a
guard-ring tool, a matching audit and an OCEAN corner script) that are checked
offline against the same SKY130 rules.

![layout](images/layout_full.png)

| | |
| --- | --- |
| Process | SkyWater SKY130 (1.8 V devices, MIM cap, high-R poly) |
| Supply / load / bias | 1.8 V ±10 %, 2 pF, 10 µA reference |
| Typical result | 71.5 dB gain, 26.9 MHz UGF, 71° phase margin, 18 V/µs, 197 µW |
| Layout | 2-D common-centroid input pair, interdigitated mirrors, dummies, 3 guard rings |
| Verification | 45 PVT corners, 200-run mismatch Monte Carlo, Magic DRC 0, netgen LVS match, RC extraction |
| Area | about 66 × 44 µm (0.003 mm²), half of it the 1 pF Miller capacitor |

Everything here was simulated and verified; nothing has been fabricated.

## Circuit

![schematic](images/schematic.png)

* **Input pair M1/M2** (nfet_01v8, 8 fingers of 2/1 µm each): sized at gm/Id ≈ 15 for
  ~160 µS of gm at 10 µA per side.
* **Load M3/M4** (pfet_01v8_lvt, 4 × 2/2 µm): low-Vt so the diode drop leaves the
  input pair in saturation at VDD = 1.62 V; L = 2 µm to cut its offset contribution.
* **Second stage M6/M7**: 80 µA, ratioed so the first-stage output sits at the
  balance point (systematic offset < 0.5 mV).
* **Compensation**: 1 pF MIM Miller cap with a 5.6 kΩ high-R poly nulling resistor.

Design notes, the two design iterations and why each spec moved: [docs/design.md](docs/design.md).

## Results

<!-- RESULTS -->
| Spec | Target | Schematic | Post-layout (RC) | Pass |
| --- | --- | --- | --- | --- |
| DC gain (typ) | ≥ 70 dB | 71.5 dB | 71.5 dB | yes |
| DC gain (all corners) | ≥ 60 dB | 62.2 dB | 62.1 dB | yes |
| UGF (typ) | ≥ 15 MHz | 26.9 MHz | 25.4 MHz | yes |
| UGF (all corners) | ≥ 8 MHz | 19.8 MHz | 18.7 MHz | yes |
| Phase margin (typ) | ≥ 60 deg | 71 deg | 69.3 deg | yes |
| Phase margin (all corners) | ≥ 45 deg | 66.4 deg | 65 deg | yes |
| Slew rate rise (typ) | ≥ 10 V/us | 18 V/us | 17.1 V/us | yes |
| Slew rate fall (typ) | ≥ 10 V/us | 16 V/us | 15 V/us | yes |
| Slew rate rise (all corners) | ≥ 5 V/us | 16.6 V/us | 15.7 V/us | yes |
| Slew rate fall (all corners) | ≥ 5 V/us | 13.6 V/us | 12.8 V/us | yes |
| CMRR at DC (typ) | ≥ 60 dB | 65.4 dB | 65.3 dB | yes |
| CMRR at DC (all corners) | ≥ 50 dB | 55.7 dB | 55.6 dB | yes |
| PSRR+ at DC (typ) | ≥ 60 dB | 76.9 dB | 76.9 dB | yes |
| PSRR+ at DC (all corners) | ≥ 50 dB | 66.9 dB | 66.9 dB | yes |
| Power (typ) | ≤ 300 uW | 197 uW | 197 uW | yes |
| Power (all corners) | ≤ 400 uW | 219 uW | 219 uW | yes |
| Offset 3-sigma (Monte Carlo) | ≤ 9 mV | 4.93 mV | 5.07 mV | yes |
| Output swing low (typ) | ≤ 0.3 V | 0.245 V | 0.243 V | yes |
| Output swing high (typ) | ≥ 1.35 V | 1.39 V | 1.38 V | yes |
| Output swing low (all corners) | ≤ 0.35 V | 0.348 V | 0.348 V | yes |
| Output headroom to VDD (all corners) | ≤ 0.5 V | 0.467 V | 0.467 V | yes |

Schematic Monte Carlo: offset σ = 1.64 mV over 200 runs.  
Post-layout Monte Carlo: offset σ = 1.69 mV over 200 runs.  
Typical corner, schematic → post-layout: UGF 26.9 → 25.4 MHz (-5.5 %), phase margin 71.0° → 69.3°, rising slew 18.0 → 17.1 V/µs, power 197 → 197 µW.
<!-- /RESULTS -->

| Open-loop response | Unity-gain step |
| --- | --- |
| ![bode](images/bode.png) | ![step](images/transient.png) |
| **45 PVT corners** | **Offset Monte Carlo** |
| ![corners](images/corners.png) | ![mc](images/mc_offset.png) |

## Layout

![input pair](images/layout_input_pair.png)

The layout is written as code in [`layout/gen_layout.py`](layout/gen_layout.py):
every finger, contact, route and ring is placed explicitly (no auto-place or
auto-route), and Magic paints it.

* **Input pair:** two rows `AABBBBAA` / `BBAAAABB` sharing diffusion; both devices
  have the same centroid in x and y, so linear process gradients cancel. The
  middle poly bus is shared by M1 in both rows; M2's buses sit outside.
* **Load and bias mirrors:** interdigitated `AABBBBAA` (M3/M4) and `5 5 8 8 5 5`
  (M5/M8) rows; one dummy finger at each row end.
* **Guard rings:** P+ substrate-tap rings around the bias block and the input
  pair, an N+ tap ring in the n-well around the PMOS block.
* **Routing:** met1 on every source/drain, a met2 track per net over each row,
  met3 trunks in two channels mirrored about the symmetry axis (n1 on the left,
  n2 on the right), MIM cap on met3/met4 with its bottom plate on the output.

| Check | Command | Result |
| --- | --- | --- |
| DRC (Magic, full SKY130 deck) | `make drc` | 0 errors |
| LVS (netgen vs `spice/fulcrum_ota.spice`) | `make lvs` | Circuits match uniquely |
| RC extraction | `make rcx` | 316 R, 201 C into `layout/out/fulcrum_ota_rcx.spice` |
| Post-layout sims | `make sim-post` | table above |

## SKILL generators

![SKILL PCell output](images/skill_ccpair.png)

*The SKILL PCell's output (default parameters), run in the offline interpreter,
streamed to GDS and rendered. It is Magic-DRC clean and LVS-matches its
reference netlist.*

| File | What it does in Virtuoso |
| --- | --- |
| [`skill/fulcrumTech.il`](skill/fulcrumTech.il) | Layer/rule tables (SKY130, gpdk045) and grid-snapped drawing helpers |
| [`skill/fulcrumCcPair.il`](skill/fulcrumCcPair.il) | `pcDefinePCell` common-centroid pair: pattern string, finger W/L, dummies, ring; derives the S/D sequence and rejects patterns that short drains |
| [`skill/fulcrumGuardRing.il`](skill/fulcrumGuardRing.il) | Tap guard ring around a box or the current Layout XL selection |
| [`skill/fulcrumMatchReport.il`](skill/fulcrumMatchReport.il) | Centroid / orientation audit of matched device groups, written to a report |
| [`skill/fulcrumCorners.ocn`](skill/fulcrumCorners.ocn) | OCEAN corner sweep in Spectre, writes a CSV |

SKILL only runs inside Virtuoso, so [`tools/skill_interp`](tools/skill_interp) is
a small SKILL interpreter (C-style and Lisp syntax, infix precedence, `->`/`~>`,
`let`/`prog`/`foreach`, `@optional`/`@key`) with a mock database layer. `make
skill-check` lints every file, runs the generators, writes the PCell's shapes to
GDS, and puts that GDS through Magic DRC and netgen LVS. It also runs the match
report on the real Fulcrum placement: M1/M2, M3/M4 and M5/M8 all come back with
0.000 µm centroid offset.

What the offline check proves: the syntax, control flow and geometry are right.
What it does not: that every Virtuoso API call matches the installed IC release.
That is confirmed in the lab: [docs/cadence-lab-guide.md](docs/cadence-lab-guide.md).

## Reproduce

```bash
make check-tools        # ngspice, Magic >= 8.3.4xx, netgen, SKY130 PDK
make layout drc lvs rcx # build, DRC, LVS, extract
make sim-all sim-post   # corners + Monte Carlo, schematic and post-layout
make skill-check        # SKILL lint + interpreter + DRC/LVS of the PCell
make plots              # figures in images/
```

Tool versions used: ngspice 42, Magic 8.3.709, netgen 1.5.334, KLayout 0.28,
SKY130 PDK (open_pdks build 0fe599b).

## Repository map

```
spice/      sized netlist (per-finger, with dummies) - simulation and LVS reference
sizing/     gm/Id characterisation sweep
sim/        ngspice harness, spec table, corner / Monte Carlo runner
layout/     full-custom layout generator; out/ holds .mag/.gds and extracted netlists
verif/      Magic DRC / extraction scripts
skill/      SKILL generators and OCEAN script for Virtuoso
tools/      offline SKILL interpreter + checks
docs/       design notes, Cadence lab guide, figure scripts
results/    corner / MC CSVs, spec checks, SKILL check outputs
```
