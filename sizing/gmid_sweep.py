"""gm/Id characterisation of SKY130 1.8 V devices (nfet_01v8, pfet_01v8, nfet_01v8_lvt).

Sweeps |Vgs| at |Vds| = 0.9 V for several channel lengths and writes
results/gmid_<dev>.csv with gm/Id, Id/W (current density), gm/gds (intrinsic
gain) and fT proxy. Used for hand sizing (docs/sizing.md).
Verify: python3 sizing/gmid_sweep.py && test -s results/gmid_nfet.csv
"""
import csv, os, subprocess, tempfile, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
PDK = os.environ.get("PDK_ROOT", "/root/pdk") + "/sky130A"
LIB = f"{PDK}/libs.tech/combined/sky130.lib.spice"
W = 5.0
LS = [0.15, 0.5, 1.0, 2.0]
DEVS = {"nfet": "nfet_01v8", "pfet": "pfet_01v8", "nfet_lvt": "nfet_01v8_lvt"}

def run(dev, L):
    pol = 1 if dev.startswith("nfet") else -1
    name = f"sky130_fd_pr__{DEVS[dev]}"
    m = f"@m.xm1.m{name}"
    deck = f"""* gmid {dev} L={L}
.lib {LIB} tt
.param vg=0
XM1 d g s b {name} W={W} L={L} nf=1
Vd d 0 {0.9*pol if pol>0 else 0.9}
Vg g 0 0
Vs s 0 {0 if pol>0 else 1.8}
Vb b 0 {0 if pol>0 else 1.8}
.control
set wr_singlescale
set wr_vecnames
save all {m}[id] {m}[gm] {m}[gds] {m}[cgg] {m}[vth]
dc Vg {0 if pol>0 else 1.8} {1.8 if pol>0 else 0} {0.01 if pol>0 else -0.01}
wrdata {{out}} v(g) {m}[id] {m}[gm] {m}[gds] {m}[cgg]
.endc
.end
"""
    with tempfile.TemporaryDirectory() as td:
        out = f"{td}/o.txt"
        p = pathlib.Path(td) / "d.sp"
        p.write_text(deck.replace("{out}", out))
        subprocess.run(["ngspice", "-b", str(p)], cwd=ROOT / "spice", capture_output=True, check=True)
        rows = []
        lines = open(out).read().split("\n")[1:]
        for ln in lines:
            f = ln.split()
            if len(f) < 6: continue
            vg, idd, gm, gds, cgg = (float(f[1]), float(f[2]), float(f[3]), float(f[4]), float(f[5]))
            vgs = vg if pol > 0 else 1.8 - vg
            idd = abs(idd)
            if idd < 1e-12: continue
            rows.append(dict(L=L, vgs=round(vgs, 3), id=idd, gm_id=gm/idd, id_w=idd/W,
                             gm_gds=gm/max(gds, 1e-15), ft=gm/(2*3.14159*max(abs(cgg), 1e-18))))
        return rows

for dev in DEVS:
    allr = []
    for L in LS:
        allr += run(dev, L)
    with open(ROOT / f"results/gmid_{dev}.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(allr[0].keys())); w.writeheader(); w.writerows(allr)
    print(dev, len(allr), "points")
