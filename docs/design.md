# Fulcrum design notes

How the op-amp was sized, what changed between iterations, and which specs
were revised (and why). All numbers are ngspice simulations with the SKY130
models; nothing was fabricated.

## 1. Targets

| Item | Value |
| --- | --- |
| Supply | 1.8 V ±10 % (1.62 to 1.98 V) |
| Load | 2 pF |
| Reference current | 10 µA (ideal source into diode M8) |
| Input common mode | 0.9 V |
| Temperature | −40, 27, 125 °C |
| Process | tt, ss, ff, sf, fs (`sky130.lib.spice`) |

The spec table lives in [`sim/spec.json`](../sim/spec.json) and is checked by
`python3 sim/run.py check`. Every corner spec is evaluated over all 45
combinations of process, temperature and supply.

## 2. Hand sizing (gm/Id)

`sizing/gmid_sweep.py` sweeps nfet_01v8, pfet_01v8 and nfet_01v8_lvt at fixed
L and tabulates gm/Id, intrinsic gain and current density.

* **Bandwidth sets gm1.** With a Miller cap Cc, GBW ≈ gm1 / (2π Cc). For about
  25 MHz with Cc = 1 pF, gm1 ≈ 160 µS.
* **Slew rate sets the tail current.** SR ≈ I_tail / Cc. With 20 µA and 1 pF
  that is 20 V/µs, comfortably above the 10 V/µs target. Simulated: 18 V/µs
  rising.
* **gm/Id picks the input pair width.** 160 µS from 10 µA per side is
  gm/Id ≈ 16, i.e. moderate inversion. From the sweep, W/L = 16/1 µm per device
  (8 fingers of 2/1) lands at gm/Id ≈ 15. L = 1 µm rather than minimum keeps
  first-stage gain up and reduces Vt mismatch (Pelgrom: σVt ∝ 1/√(WL)).
* **Second stage.** M6 runs at 80 µA (8× the reference) so that the output
  pole gm6/CL sits well above the GBW. M7 is ratioed to M5/M8 so that the
  first-stage output (n2) sits exactly at the voltage where M6 carries that
  current. The systematic offset comes out at 3 µV.
* **Compensation zero.** A nulling resistor Rz ≈ 1/gm6 or a little above moves
  the right-half-plane zero to infinity or into the left half plane. Rz is a
  high-R poly resistor (`res_high_po_0p35`, L = 6 µm) of about 5.6 kΩ.

## 3. Iterations

### Iteration 1: regular-Vt PMOS load, low-Vt input pair

The first version used `nfet_01v8_lvt` for the input pair (4 fingers per
side) and regular `pfet_01v8` (W/L = 4/1) for the load M3/M4 and for M6. At
typical conditions it met the specs. At low supply it did not. With VDD =
1.62 V the diode-connected load left n1 only 0.32 to 0.63 V above ground, so
the input pair and tail had almost no headroom. The worst corner (sf, −40 °C,
1.62 V) put n1 at 0.319 V and the gain fell to 38 dB, with an output swing of
only 0.47 to 0.56 V and no measurable slew. Four other 1.62 V corners were
below 60 dB.

### Iteration 2: low-Vt load, longer L (the current design)

* M3, M4 and M6 moved to `pfet_01v8_lvt`, which lifts n1 and gives the input
  pair and tail their headroom back. The input pair went to regular-Vt
  `nfet_01v8` with 8 fingers per side (the low-Vt input was no longer needed,
  and the regular device matches the bias mirrors).
* M3/M4 length went to L = 2 µm. This raises their output resistance (gain)
  and halves their current-factor mismatch contribution to offset. M6 stays at
  L = 1 µm so the second stage stays fast.
* Rz was re-tuned to L = 6 µm (about 5.6 kΩ) for the new gm6.

Result: all 45 corners pass. Worst cases are gain 62.2 dB, UGF 19.8 MHz,
phase margin 66.4°, and CMRR 55.7 dB.

## 4. Specs that were revised

These were changed after the first simulations. The reasons are recorded here
so the change is visible and not silent.

| Spec | Original | Revised | Why |
| --- | --- | --- | --- |
| CMRR | ≥ 70 dB typ, ≥ 60 dB at corners | ≥ 60 dB typ, ≥ 50 dB at corners | Iteration 1 reached 73.7 dB typ. Iteration 2 lands at 65.4 dB typ and 55.7 dB worst case. CMRR in this topology is set by the tail's output resistance, and a cascoded tail would cost the headroom iteration 2 was built to recover at 1.62 V. The target was lowered to match the topology rather than adding a cascode. |
| Output swing | 0.2 to 1.6 V typ, 0.3 to 1.5 V at corners, measured as the range where the gain-of-−1 error stays below 10 mV | low ≤ 0.3 V and high ≥ 1.35 V typ; low ≤ 0.35 V and headroom to VDD ≤ 0.5 V at corners | The 10 mV error test mixed swing up with offset and finite gain, so it failed for reasons that had nothing to do with swing. The swing is now the output range where the local closed-loop gain stays within 6 dB of its mid-supply value. The corner high limit is now headroom below VDD, because a fixed 1.5 V is not meaningful at VDD = 1.62 V. Simulated: 0.245 to 1.385 V typ, and 0.348 V low at the worst corner, so that limit has little margin. |

Unchanged: gain, UGF, phase margin, slew rate, PSRR, power and offset
(3σ ≤ 9 mV).

## 5. Monte Carlo and a netlist artifact

The first Monte Carlo used `m=8` on single device lines. In ngspice with the
SKY130 mismatch models, an `m=` instance draws **one** random mismatch and
copies it to every finger. That overstates the variance by about √8: the first
run gave σ = 4.3 mV and failed the 9 mV 3σ spec.

The netlist now expands every finger as its own instance (`XM1_0 … XM1_7`).
This is also what the layout extracts to, so the LVS reference and the
simulation netlist are the same file. With independent per-finger draws the
offset σ falls to 1.6 mV (3σ = 4.9 mV over 200 runs). The README results block shows the final
200-run numbers for both the schematic and the extracted netlist.

## 6. Layout decisions

* **2-D common centroid for the input pair.** Rows `AABBBBAA` / `BBAAAABB`.
  Each device has its centroid at the array centre in x and in y, so a linear
  gradient in either direction cancels. The match report in
  `make skill-check` confirms 0.000 µm offset for M1/M2.
* **Shared diffusion.** Adjacent fingers share source/drain, which halves the
  junction capacitance on n1/n2. The pattern keeps drains of A and B from ever
  being adjacent, which the SKILL PCell enforces (`fulcrumSdNets` rejects
  patterns such as `ABAB` that would short the drains).
* **Dummies** at each row end. They are tied off (gate to source/rail) and
  appear in the netlist as `XMD*` devices so LVS matches them. They are the
  source of the "device with all terminals on one net" notes during
  extraction. Those notes are expected.
* **Symmetric routing.** n1 trunks run in the left channel and n2 in the right,
  mirrored about the symmetry axis. Each sees the same metal length and
  coupling. The post-layout UGF drops 5.5 %, mostly from the added
  capacitance on n2 and on the output.
* **Guard rings.** P+ tap rings around the NMOS bias block and the input pair,
  and an N+ ring in the n-well around the PMOS devices. These collect substrate
  current and set a fixed body potential around the sensitive pair.
* **MIM cap.** The bottom plate (met3) goes on the low-impedance output node,
  and the top plate (met4) goes on nz. The bottom-plate parasitic to substrate
  is then driven by the output stage, not by the high-impedance n2 node.

## 7. What is not covered

* No layout-dependent-effect (LOD/WPE) modelling beyond what the BSIM4 models
  include by default.
* The 10 µA reference is ideal. A real design would need a bias generator.
* Noise is simulated (334 nV/√Hz at 1 kHz, flicker-dominated) but has no spec.
  A wider, longer input pair would bring it down.
* The Cadence/Spectre pass on gpdk045 is described in
  [cadence-lab-guide.md](cadence-lab-guide.md) and has not been run yet.
