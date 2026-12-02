"""Fulcrum OTA simulation harness (ngspice + SKY130).

Every test builds a small testbench around the `fulcrum_ota` subcircuit, runs
ngspice in batch mode, and parses `wrdata` / `print` output.  The same tests
run on the schematic netlist (spice/fulcrum_ota.spice) and on the
post-layout extracted netlist (layout/out/fulcrum_ota_rcx.spice) so the
pre/post comparison is apples to apples.

Usage:  python3 sim/run.py --help
"""
from __future__ import annotations

import math
import os
import pathlib
import re
import subprocess
import tempfile
from dataclasses import dataclass, field

ROOT = pathlib.Path(__file__).resolve().parents[1]
PDK_ROOT = os.environ.get("PDK_ROOT", "/root/pdk")
LIB = f"{PDK_ROOT}/sky130A/libs.tech/combined/sky130.lib.spice"
NETLISTS = {
    "pre": ROOT / "spice" / "fulcrum_ota.spice",
    "post": ROOT / "layout" / "out" / "fulcrum_ota_rcx.spice",
}

# Test conditions (docs/plan: VDD 1.8 V, CL 2 pF, 10 uA bias, VCM 0.9 V)
VDD = 1.8
CL = 2e-12
IBIAS = 10e-6
VCM = 0.9


@dataclass
class Cond:
    corner: str = "tt"
    temp: float = 27.0
    vdd: float = VDD
    netlist: str = "pre"
    seed: int | None = None      # Monte Carlo seed (corner must be *_mm)
    extra: dict = field(default_factory=dict)

    def header(self) -> str:
        lines = [f"* fulcrum tb corner={self.corner} T={self.temp} VDD={self.vdd}"]
        if self.seed is not None:
            lines.append(f".option seed={self.seed}")
        lines += [
            f".lib {LIB} {self.corner}",
            f".include {NETLISTS[self.netlist]}",
            f".temp {self.temp}",
            ".option savecurrents=0",
            f"Vdd vdd 0 {self.vdd}",
            "Vss vss 0 0",
            f"Ib vdd ib {IBIAS}",
        ]
        return "\n".join(lines) + "\n"


def _run(deck: str, outs: list[str]) -> tuple[str, dict[str, list[list[float]]]]:
    """Run a deck. `outs` are the names used as {name} placeholders in wrdata."""
    with tempfile.TemporaryDirectory() as td:
        paths = {o: f"{td}/{o}.txt" for o in outs}
        text = deck.replace(".control\n", ".control\nset wr_vecnames\n", 1)
        for o, p in paths.items():
            text = text.replace("{" + o + "}", p)
        dp = pathlib.Path(td) / "tb.sp"
        dp.write_text(text)
        r = subprocess.run(["ngspice", "-b", str(dp)], cwd=ROOT / "spice",
                           capture_output=True, text=True, timeout=600)
        data = {}
        for o, p in paths.items():
            if not os.path.exists(p):
                raise RuntimeError(f"ngspice produced no {o}:\n{r.stdout[-3000:]}\n{r.stderr[-2000:]}")
            rows = []
            for ln in open(p).read().splitlines()[1:]:
                f = ln.split()
                if f:
                    rows.append([float(x) for x in f])
            data[o] = rows
        return r.stdout, data


def _interp_cross(xs, ys, target):
    for i in range(1, len(xs)):
        if (ys[i - 1] - target) * (ys[i] - target) <= 0 and ys[i] != ys[i - 1]:
            t = (target - ys[i - 1]) / (ys[i] - ys[i - 1])
            return xs[i - 1] + t * (xs[i] - xs[i - 1])
    return float("nan")


DUT = "X1 vdd vss {p} {n} out ib fulcrum_ota\n"


# ----------------------------------------------------------------------------
def op(c: Cond) -> dict:
    # internal node names only exist in the schematic netlist (RC extraction splits them)
    internal = "v(x1.n1) v(x1.n2) v(x1.tail) v(ib)" if c.netlist == "pre" else "v(out) v(out) v(out) v(ib)"
    deck = c.header() + f"""
Vcm inp 0 {VCM}
{DUT.format(p='inp', n='out')}
CL out 0 {CL}
.control
op
let pwr = -i(Vdd)*{c.vdd}
wrdata {{o}} v(out) {internal} pwr
.endc
.end
"""
    _, d = _run(deck, ["o"])
    r = d["o"][0]
    vals = r[1::2]  # wrdata pairs (scale, value)
    keys = ["vout", "n1", "n2", "tail", "vbias", "power"]
    out = dict(zip(keys, vals))
    out["offset_sys"] = out["vout"] - VCM
    if c.netlist != "pre":
        for k in ("n1", "n2", "tail"):
            out[k] = float("nan")
    return out


def ac(c: Cond) -> dict:
    """Open-loop differential gain, UGF, PM (DC loop closed with a huge L)."""
    deck = c.header() + f"""
Vcm cm 0 {VCM}
Vin inp cm dc 0 ac 1
Lfb out inn 1e12
Cfb inn cm 1e12
{DUT.format(p='inp', n='inn')}
CL out 0 {CL}
.control
ac dec 40 1 1e10
let mag = vdb(out)
let ph = 180/pi*cph(v(out))
wrdata {{o}} mag ph
.endc
.end
"""
    _, d = _run(deck, ["o"])
    f = [r[0] for r in d["o"]]
    mag = [r[1] for r in d["o"]]
    ph = [r[3] for r in d["o"]]
    a0 = mag[0]
    ugf = _interp_cross(f, mag, 0.0)
    ph_u = _interp_cross([m for m in mag], ph, 0.0) if False else None
    # phase at UGF
    for i in range(1, len(f)):
        if mag[i - 1] >= 0 > mag[i]:
            t = (0 - mag[i - 1]) / (mag[i] - mag[i - 1])
            ph_u = ph[i - 1] + t * (ph[i] - ph[i - 1])
            break
    pm = 180 + ph_u if ph_u is not None else float("nan")
    f3db = _interp_cross(f, mag, a0 - 3.0)
    # gain margin: gain where phase crosses -180
    gm_db = float("nan")
    for i in range(1, len(f)):
        if ph[i - 1] > -180 >= ph[i]:
            t = (-180 - ph[i - 1]) / (ph[i] - ph[i - 1])
            gm_db = -(mag[i - 1] + t * (mag[i] - mag[i - 1]))
            break
    return {"a0_db": a0, "ugf_hz": ugf, "pm_deg": pm, "f3db_hz": f3db, "gm_db": gm_db,
            "_bode": (f, mag, ph)}


def cmrr_psrr(c: Cond) -> dict:
    deck = c.header().replace(f"Vdd vdd 0 {c.vdd}", f"Vdd vdd 0 dc {c.vdd} ac 0") + f"""
Vcm cm0 0 {VCM}
Vac cm cm0 dc 0 ac 1
Lfb out inn 1e12
Cfb inn cm 1e12
{DUT.format(p='cm', n='inn')}
CL out 0 {CL}
.control
ac dec 20 1 1e8
wrdata {{cm}} vdb(out)
alter Vac acmag=0
alter Vdd acmag=1
ac dec 20 1 1e8
wrdata {{ps}} vdb(out)
.endc
.end
"""
    _, d = _run(deck, ["cm", "ps"])
    acm = d["cm"][0][1]
    aps = d["ps"][0][1]
    return {"acm_db": acm, "avdd_db": aps}


def noise(c: Cond) -> dict:
    deck = c.header() + f"""
Vcm cm 0 {VCM}
Vin inp cm dc 0 ac 1
Lfb out inn 1e12
Cfb inn cm 1e12
{DUT.format(p='inp', n='inn')}
CL out 0 {CL}
.control
noise v(out) Vin dec 20 1 1e8
setplot noise1
wrdata {{n}} inoise_spectrum
setplot noise2
wrdata {{t}} inoise_total
.endc
.end
"""
    _, d = _run(deck, ["n", "t"])
    f = [r[0] for r in d["n"]]
    s = [r[1] for r in d["n"]]

    def at(fx):
        for i in range(1, len(f)):
            if f[i] >= fx:
                return s[i - 1] + (s[i] - s[i - 1]) * (fx - f[i - 1]) / (f[i] - f[i - 1])
        return s[-1]

    return {"en_1k": at(1e3), "en_1M": at(1e6), "en_total_1_100M": d["t"][0][1],
            "_spec": (f, s)}


def tran(c: Cond, lo=0.7, hi=1.1) -> dict:
    """Unity-gain buffer, step lo->hi->lo; slew rate (20-80 %), settling (1 %), overshoot."""
    period = 2e-6
    deck = c.header() + f"""
Vin inp 0 pulse({lo} {hi} 0.2u 1n 1n {period/2} {period})
{DUT.format(p='inp', n='out')}
CL out 0 {CL}
.control
tran 0.5n {0.2e-6 + period}
wrdata {{o}} v(out) v(inp)
.endc
.end
"""
    _, d = _run(deck, ["o"])
    t = [r[0] for r in d["o"]]
    vo = [r[1] for r in d["o"]]
    vi = [r[3] for r in d["o"]]
    step = hi - lo
    t0r, t0f = 0.2e-6, 0.2e-6 + period / 2
    def edge(t0, t1, rising):
        idx = [i for i in range(len(t)) if t0 <= t[i] < t1]
        tt_ = [t[i] for i in idx]; vv = [vo[i] for i in idx]
        a, b = (lo + 0.2 * step, lo + 0.8 * step) if rising else (hi - 0.2 * step, hi - 0.8 * step)
        ta, tb = _interp_cross(tt_, vv, a), _interp_cross(tt_, vv, b)
        sr = 0.6 * step / (tb - ta)
        final = hi if rising else lo
        ov = (max(vv) - hi) if rising else (lo - min(vv))
        tol = 0.01 * step
        ts = float("nan")
        for i in range(len(vv) - 1, -1, -1):
            if abs(vv[i] - final) > tol:
                ts = tt_[min(i + 1, len(tt_) - 1)] - t0
                break
        return sr, ov / step * 100, ts
    sr_r, ov_r, ts_r = edge(t0r, t0f, True)
    sr_f, ov_f, ts_f = edge(t0f, t0f + period / 2, False)
    return {"sr_rise": sr_r, "sr_fall": sr_f, "overshoot_pct": max(ov_r, ov_f),
            "settle_1pct_s": max(ts_r, ts_f), "_wave": (t, vi, vo)}


def swing(c: Cond) -> dict:
    """Output swing: inverting gain of -1 (R = 100k, beta = 0.5) swept rail to rail.

    Local open-loop gain is recovered from the closed-loop error slope,
    A(vout) ~ 2 / |d err / d vout|, and the swing is the output range where A
    stays within 6 dB of its value at mid-supply (the usual "gain drops by
    half" definition).
    """
    deck = c.header() + f"""
Vref ref 0 {VCM}
Vin vi 0 1.0
R1 vi inn 100k
R2 inn out 100k
{DUT.format(p='ref', n='inn')}
CL out 0 {CL}
.control
dc Vin 0 {c.vdd} 0.002
let err = v(out) - (2*{VCM} - v(vi))
wrdata {{o}} v(out) err
.endc
.end
"""
    _, d = _run(deck, ["o"])
    vo = [r[1] for r in d["o"]]
    er = [r[3] for r in d["o"]]
    k = 4
    pts = []
    for i in range(k, len(vo) - k):
        dv = vo[i + k] - vo[i - k]
        de = er[i + k] - er[i - k]
        if abs(dv) < 1e-6:
            continue
        slope = abs(de / dv)
        pts.append((vo[i], 2.0 / max(slope, 1e-9)))
    mid = min(pts, key=lambda p: abs(p[0] - c.vdd / 2))[1]
    good = [v for v, a in pts if a >= mid / 2]
    return {"swing_lo": min(good), "swing_hi": max(good), "swing_headroom_hi": c.vdd - max(good)}


def summarize(c: Cond, full=True) -> dict:
    res = {}
    res.update({k: v for k, v in op(c).items()})
    a = ac(c)
    res.update({k: v for k, v in a.items() if not k.startswith("_")})
    if full:
        cp = cmrr_psrr(c)
        res["cmrr_db"] = a["a0_db"] - cp["acm_db"]
        res["psrr_db"] = a["a0_db"] - cp["avdd_db"]
        tr = tran(c)
        res.update({k: v for k, v in tr.items() if not k.startswith("_")})
        res.update(swing(c))
        nz = noise(c)
        res.update({k: v for k, v in nz.items() if not k.startswith("_")})
    return res
