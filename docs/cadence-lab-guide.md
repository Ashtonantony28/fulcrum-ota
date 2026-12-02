# Cadence lab guide (Queen's / CMC Virtuoso)

Everything in this repository runs with open tools.  This guide is the part
that needs a licensed Cadence install: about two lab sessions at a Queen's
machine with Virtuoso (CMC Microsystems licence).  It turns the open-flow
results into Virtuoso screenshots and Spectre numbers for the portfolio.

> SKY130 is not normally installed in the university Cadence setup, so the
> Cadence pass uses the lab's PDK (usually Cadence **gpdk045**, or a CMC kit).
> The SKILL code reads all layers and rules from `skill/fulcrumTech.il`, which
> already has a `gpdk045` entry.  Its rule values are placeholders: open the
> gpdk045 DRM (or your kit's) and correct them before trusting DRC results.

## Session 1: SKILL generators in Layout XL (about 1.5 h)

1. Copy `skill/` to your lab account and start Virtuoso from that directory.
2. In the CIW:

   ```lisp
   load("fulcrumTech.il")
   load("fulcrumGuardRing.il")
   load("fulcrumCcPair.il")
   load("fulcrumMatchReport.il")
   fulcrumCcPairCheck("AABBBBAA/BBAAAABB")      ; => commonCentroid t
   ```

3. Create a scratch library attached to the lab PDK (Library Manager, *File > New > Library*, attach to gpdk045), e.g. `fulcrum`.
4. Compile the PCell into it:

   ```lisp
   fulcrumCcPairDefine("fulcrum")
   ```

5. Open a new layout cellview, *Create > Instance*, pick `fulcrum/fulcrumCcPair/layout`.
   Edit its properties: set `techName` to `"gpdk045"`, `fingerW` 1.0, `fingerL` 0.2,
   try patterns `"AABBBBAA/BBAAAABB"` and `"AABB"`.  Screenshot both.
6. Run the lab DRC (Calibre or PVS) on the instance; note any rule the placeholder
   numbers got wrong, fix `fulcrumTech.il`, reload, re-run until clean.
7. Guard-ring helper: draw (or place) a few PDK transistors, select them, then

   ```lisp
   fulcrumGuardRingSelected("gpdk045" 1.0 "p")
   ```

8. Match report: place a PDK transistor array with instances named `M1_0 … M1_7`,
   `M2_0 … M2_7` in an ABBA pattern, then

   ```lisp
   fulcrumMatchReport(geGetEditCellView() list(list("M1" "M2")) "./match.rpt")
   ```

   and screenshot the report next to the layout.

What to capture: PCell in the layout window with the property form open, the DRC
summary, the guard ring, the match report.  Put the images in `images/cadence/`.

## Session 2: schematic + Spectre corners with OCEAN (about 1.5 h)

1. Draw `fulcrum/fulcrum_ota/schematic` from `images/schematic.png` using the PDK's
   NMOS/PMOS (scale sizes for 45 nm: keep the ratios, e.g. L = 0.3 µm input pair,
   L = 0.6 µm load) and a symbol with pins `vdd vss inp inn out ibias`.
2. Draw `fulcrum/fulcrum_tb/schematic` as described at the top of
   `skill/fulcrumCorners.ocn` (unity-gain AC loop with a 1 TH inductor, 2 pF load,
   ideal 10 µA bias).  Design variables `vdd` and `vcm`.
3. Edit the settings block in `fulcrumCorners.ocn` (model file path, section names
   from the PDK's corner docs), then in the CIW:

   ```lisp
   load("fulcrumCorners.ocn")
   ```

   It writes `fulcrumCorners.csv` with gain, UGF, phase margin and slew rate for
   every corner.
4. Optional, if time allows: lay out the OTA in Layout XL with *Generate from
   Source*, use the CcPair PCell for the input pair, run Calibre LVS and Quantus
   extraction, and re-run the OCEAN script on the extracted view.

## What is claimed where

| Result | Tool | Where it was run |
| --- | --- | --- |
| SKY130 sizing, corners, Monte Carlo, layout, DRC, LVS, RC extraction | ngspice, Magic, netgen | Cloud (this repo, `make all`) |
| SKILL syntax, control flow, geometry of the PCell (SKY130 DRC + LVS) | `tools/skill_interp` + Magic + netgen | Cloud |
| SKILL running in Virtuoso, gpdk045 DRC, Spectre corners | Virtuoso, Calibre/PVS, Spectre | Queen's lab (this guide) |

Keep that split in the README and on the résumé: "SKILL generators verified
offline against SKY130 DRC/LVS; run in Virtuoso on gpdk045" only once Session 1
is done.
