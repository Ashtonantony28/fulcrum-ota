#!/usr/bin/env python3
"""Offline checks for the Fulcrum SKILL code (no Virtuoso needed).

  1. lint every skill/*.il and *.ocn (syntax, unknown functions, undeclared locals)
  2. run fulcrumCcPairCheck on good and bad patterns
  3. run the SKILL PCell (mock database) for SKY130 -> GDS -> Magic DRC + extraction
     -> netgen LVS against tools/skill_interp/ccpair_ref.spice
  4. run fulcrumMatchReport on the *real* Fulcrum layout placement
     (finger positions from layout/out/layout_meta.json)
  5. run the PCell for gpdk045 too (layer names only; no DRC deck available here)

Verify: python3 tools/skill_interp/check_skill.py   (exit 0 = all checks pass)
"""
from __future__ import annotations

import io
import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import skill as S  # noqa: E402

SKILL_DIR = ROOT / "skill"
OUT = ROOT / "results" / "skill"
MAGIC = os.environ.get("MAGIC", str(pathlib.Path.home() / "eda/bin/magic"))
NETGEN = os.environ.get("NETGEN", str(pathlib.Path.home() / "eda/bin/netgen"))
PDK = os.environ.get("PDK_ROOT", "/root/pdk") + "/sky130A"
LOAD_ORDER = ["fulcrumTech.il", "fulcrumGuardRing.il", "fulcrumCcPair.il", "fulcrumMatchReport.il"]

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  -- {detail}" if detail else ""))


def fresh():
    I = S.Interp()
    I.out = io.StringIO()
    for f in LOAD_ORDER:
        I.run((SKILL_DIR / f).read_text(), f)
    return I


def tech_gds_map(I, tech):
    """lpp tuple -> (layer, datatype) from the SKILL tech DPL."""
    dpl = I.run(f'fulcrumTech("{tech}")')
    m = {}
    for k in range(1, len(dpl) - 1, 2):
        key, val = dpl[k].name, dpl[k + 1]
        if isinstance(val, list) and len(val) == 2 and all(isinstance(x, str) for x in val):
            gds = S.Interp().getprop(dpl, key + "Gds")
            if gds:
                m[tuple(val)] = tuple(gds)
    return m


def write_gds(I, cv, tech, path, cellname):
    import gdstk
    lib = gdstk.Library(unit=1e-6, precision=5e-9)
    cell = lib.new_cell(cellname)
    gmap = tech_gds_map(I, tech)
    for sh in cv.shapes:
        if sh.objType == "rect":
            (x1, y1), (x2, y2) = sh.bBox
            ly, dt = gmap[tuple(sh.lpp)]
            cell.add(gdstk.rectangle((x1, y1), (x2, y2), layer=ly, datatype=dt))
        elif sh.objType == "label":
            ly, dt = gmap[tuple(sh.lpp)]
            cell.add(gdstk.Label(sh.theLabel, tuple(sh.xy), layer=ly, texttype=dt))
    lib.write_gds(str(path))
    return len(cell.polygons)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    # ------------------------------------------------------------ 1. lint
    files = {p.name: p.read_text() for p in sorted(SKILL_DIR.glob("*.il"))}
    files.update({p.name: p.read_text() for p in sorted(SKILL_DIR.glob("*.ocn"))})
    msgs = S.lint(files)
    (OUT / "lint.txt").write_text("\n".join(str(m) for m in msgs) + ("\n" if msgs else "no findings\n"))
    errs = [m for m in msgs if m.level == "error"]
    warns = [m for m in msgs if m.level == "warning"]
    for m in msgs:
        print("   ", m)
    check(f"lint {len(files)} files: 0 errors", not errs, f"{len(errs)} errors, {len(warns)} warnings")
    check("lint: no undeclared locals", not warns, f"{len(warns)} warnings")

    # ------------------------------------------------------------ 2. pattern checks
    I = fresh()
    r = I.run('fulcrumCcPairCheck("AABBBBAA/BBAAAABB")')
    check("AABBBBAA/BBAAAABB is common-centroid", I.getprop(r, "commonCentroid") is True,
          f"dx={I.getprop(r, 'dx')} dy={I.getprop(r, 'dy')}")
    r = I.run('fulcrumCcPairCheck("AABB")')
    check("AABB is flagged as NOT common-centroid", I.getprop(r, "commonCentroid") is None,
          f"dx={I.getprop(r, 'dx')}")
    try:
        I.run('fulcrumSdNets(parseString("ABAB" "") "S" "DA" "DB")')
        check("ABAB rejected (would short drains)", False)
    except S.SkillError as e:
        check("ABAB rejected (would short drains)", "share a drain" in str(e), str(e)[:80])

    # ------------------------------------------------------------ 3. PCell -> GDS -> Magic
    I = fresh()
    I.run('fulcrumCcPairDefine("fulcrumLib")')
    cv = I.pcells["fulcrumCcPair"]["cv"]
    nrect = len([s for s in cv.shapes if s.objType == "rect"])
    check("PCell evaluates with default parameters", nrect > 100, f"{nrect} rectangles, {len(cv.terminals)} terminals")
    gds = OUT / "fulcrumCcPair_sky130.gds"
    write_gds(I, cv, "sky130", gds, "fulcrumCcPair")
    tcl = OUT / "ccpair_check.tcl"
    tcl.write_text(f"""
gds read {gds}
load fulcrumCcPair
select top cell
drc style drc(full)
drc check
drc catchup
set n [drc listall count total]
puts "SKILL_DRC $n"
set f [open {OUT}/ccpair_drc.txt w]
foreach {{why boxes}} [drc listall why] {{ puts $f "$why : [llength $boxes]" }}
close $f
extract all
ext2spice lvs
ext2spice -o {OUT}/ccpair_ext.spice
quit -noprompt
""")
    rc = subprocess.run([MAGIC, "-dnull", "-noconsole", "-rcfile",
                         f"{PDK}/libs.tech/magic/sky130A.magicrc", str(tcl)],
                        cwd=OUT, capture_output=True, text=True, timeout=600)
    drc_n = None
    for ln in rc.stdout.splitlines():
        if ln.startswith("SKILL_DRC"):
            drc_n = int(ln.split()[1])
    detail = (OUT / "ccpair_drc.txt").read_text().strip().replace("\n", "; ")[:300] if (OUT / "ccpair_drc.txt").exists() else rc.stdout[-300:]
    check("SKILL PCell output (SKY130 GDS) is Magic-DRC clean", drc_n == 0, f"{drc_n} DRC errors {detail if drc_n else ''}")
    ext = (OUT / "ccpair_ext.spice").read_text() if (OUT / "ccpair_ext.spice").exists() else ""
    ndev = sum(1 for ln in ext.splitlines() if ln.startswith("X") and "nfet" in ln)
    check("extracted PCell has 16 active + 4 dummy fingers", ndev == 20, f"{ndev} nfet devices")
    lv = subprocess.run([NETGEN, "-batch", "lvs", f"{OUT}/ccpair_ext.spice fulcrumCcPair",
                         f"{HERE}/ccpair_ref.spice fulcrumCcPair",
                         f"{PDK}/libs.tech/netgen/sky130A_setup.tcl", f"{OUT}/ccpair_lvs.txt"],
                        cwd=OUT, capture_output=True, text=True, timeout=600)
    check("netgen LVS: SKILL PCell matches its reference netlist",
          "Circuits match uniquely" in lv.stdout and "Property errors" not in lv.stdout,
          [l for l in lv.stdout.splitlines() if "match" in l.lower()][-1:] or lv.stdout[-200:])

    # ------------------------------------------------------------ 4. match report on the real layout
    meta = json.loads((ROOT / "layout/out/layout_meta.json").read_text())
    I = fresh()
    cvx = S.new_cellview(I, "fulcrum", "fulcrum_ota", "layout")
    for rname, row in meta["rows"].items():
        x0, y0, W, L = row["x0"], row["y0"], row["W"], row["L"]
        count = {}
        for k, dev in enumerate(row["fingers"]):
            if dev == "DUM":
                continue
            gx = x0 + 0.40 + k * (0.40 + L)
            idx = count.get(dev, 0)
            count[dev] = idx + 1
            cvx.instances.append(S.DbObj(objType="inst", name=f"{dev}_{rname}_{idx}",
                                         bBox=[[gx, y0], [gx + L, y0 + W]], orient="R0"))
    I.g.v["fulcrumLayoutCv"] = cvx
    rpt = OUT / "fulcrum_match.rpt"
    res = I.run(f'fulcrumMatchReport(fulcrumLayoutCv list(list("M1" "M2") list("M3" "M4") list("M5" "M8")) "{rpt}" 0.01)')
    names = ["input pair M1/M2", "mirror load M3/M4", "bias M5/M8"]
    for (gi, ok, dx, dy), nm in zip(res, names):
        check(f"match report on Fulcrum layout: {nm} common-centroid", ok is True, f"dx={dx:.4f} dy={dy:.4f} um")

    # ------------------------------------------------------------ 5. gpdk045 run
    I = fresh()
    I.g.v["__pcell_overrides__"] = {"techName": "gpdk045", "fingerW": 1.0, "fingerL": 0.2}
    I.run('fulcrumCcPairDefine("fulcrumLib")')
    cv45 = I.pcells["fulcrumCcPair"]["cv"]
    layers = sorted({s.lpp[0] for s in cv45.shapes if s.objType == "rect"})
    write_gds(I, cv45, "gpdk045", OUT / "fulcrumCcPair_gpdk045.gds", "fulcrumCcPair")
    check("PCell runs with the gpdk045 table (no li1 layers)", "li1" not in layers and "Metal1" in layers,
          ",".join(layers))

    n_fail = sum(1 for _, ok, _ in results if not ok)
    (OUT / "summary.txt").write_text("\n".join(f"{'PASS' if ok else 'FAIL'}  {n}  {d}" for n, ok, d in results) + "\n")
    print(f"\n{len(results) - n_fail}/{len(results)} checks passed")
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
