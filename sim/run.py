#!/usr/bin/env python3
"""Fulcrum OTA verification runner.

  python3 sim/run.py typ      [--netlist pre|post]   typical-corner full characterisation
  python3 sim/run.py corners  [--netlist pre|post]   5 process x 3 temp x 3 VDD = 45 points
  python3 sim/run.py mc       [--netlist pre|post] [-n 200]  mismatch Monte Carlo (tt_mm)
  python3 sim/run.py check    [--netlist pre|post]   compare saved results with spec.json (exit 1 on fail)
  python3 sim/run.py plots                           figures into images/

Results go to results/<netlist>_*.json|csv.
"""
from __future__ import annotations

import argparse
import csv
import itertools
import json
import math
import pathlib
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import fulcrum as F  # noqa: E402

ROOT = F.ROOT
RES = ROOT / "results"
IMG = ROOT / "images"
CORNERS = ["tt", "ff", "ss", "sf", "fs"]
TEMPS = [-40, 27, 125]
VDDS = [1.62, 1.8, 1.98]


def _clean(d):
    return {k: v for k, v in d.items() if not k.startswith("_")}


def cmd_typ(netlist):
    r = F.summarize(F.Cond(netlist=netlist))
    RES.mkdir(exist_ok=True)
    (RES / f"{netlist}_typ.json").write_text(json.dumps(r, indent=2))
    for k, v in r.items():
        print(f"  {k:16s} {v:.4g}")
    return r


def _corner_job(args):
    corner, temp, vdd, netlist = args
    c = F.Cond(corner=corner, temp=temp, vdd=vdd, netlist=netlist)
    r = {}
    for attempt in range(3):  # ngspice occasionally dies under parallel load; retry before giving up
        try:
            r = F.summarize(c)
            break
        except Exception as e:  # keep the sweep going, record the failure
            r = {"error": f"attempt {attempt + 1}: {str(e)[:200]}"}
    r.update(corner=corner, temp=temp, vdd=vdd)
    return r


def cmd_corners(netlist):
    jobs = [(c, t, v, netlist) for c, t, v in itertools.product(CORNERS, TEMPS, VDDS)]
    with ProcessPoolExecutor() as ex:
        rows = list(ex.map(_corner_job, jobs))
    ok = next(r for r in rows if "error" not in r)
    keys = ["corner", "temp", "vdd"] + [k for k in ok if k not in ("corner", "temp", "vdd")] + ["error"]
    with open(RES / f"{netlist}_corners.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    worst = {}
    for k in ("a0_db", "ugf_hz", "pm_deg", "sr_rise", "sr_fall", "cmrr_db", "psrr_db", "power",
              "swing_lo", "swing_hi"):
        vals = [r[k] for r in rows if k in r]
        worst[k] = (min(vals), max(vals))
        print(f"  {k:10s} min {min(vals):.4g}  max {max(vals):.4g}")
    errs = [r for r in rows if "error" in r]
    print(f"  {len(rows)} corners, {len(errs)} failed to simulate")
    return rows


def cmd_fill(netlist):
    """Re-run only the corners that have no result in <netlist>_corners.csv (e.g. after an interrupted sweep)."""
    p = RES / f"{netlist}_corners.csv"
    rows = list(csv.DictReader(open(p)))
    todo = [i for i, r in enumerate(rows) if not r.get("ugf_hz")]
    jobs = [(rows[i]["corner"], int(rows[i]["temp"]), float(rows[i]["vdd"]), netlist) for i in todo]
    with ProcessPoolExecutor() as ex:
        new = list(ex.map(_corner_job, jobs))
    keys = list(rows[0].keys()) + ([] if "error" in rows[0] else ["error"])
    for i, r in zip(todo, new):
        rows[i] = {k: r.get(k, "") for k in keys}
    with open(p, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"  re-ran {len(todo)} corner(s), {sum('error' in r for r in new)} still failing")


def _mc_job(args):
    seed, netlist = args
    c = F.Cond(corner="tt_mm", seed=seed, netlist=netlist)
    o = F.op(c)
    a = F.ac(c)
    return {"seed": seed, "offset_mv": (o["vout"] - F.VCM) * 1e3, "a0_db": a["a0_db"],
            "ugf_hz": a["ugf_hz"], "pm_deg": a["pm_deg"]}


def cmd_mc(netlist, n):
    with ProcessPoolExecutor() as ex:
        rows = list(ex.map(_mc_job, [(s, netlist) for s in range(1, n + 1)]))
    with open(RES / f"{netlist}_mc.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    off = [r["offset_mv"] for r in rows]
    mu, sd = statistics.mean(off), statistics.stdev(off)
    print(f"  offset mean {mu:.3f} mV  sigma {sd:.3f} mV  3sigma {3*sd:.2f} mV  (n={n})")
    if sd < 1e-6:
        print("  WARNING: zero spread, mismatch models not active")
    return rows


def _load(netlist):
    out = {}
    p = RES / f"{netlist}_typ.json"
    if p.exists():
        out["typ"] = json.loads(p.read_text())
    p = RES / f"{netlist}_corners.csv"
    if p.exists():
        out["corners"] = [{k: (float(v) if k not in ("corner", "error") else v) for k, v in r.items() if v != ""}
                          for r in csv.DictReader(open(p))]
    p = RES / f"{netlist}_mc.csv"
    if p.exists():
        out["mc"] = [{k: float(v) for k, v in r.items()} for r in csv.DictReader(open(p))]
    return out


def cmd_check(netlist):
    spec = json.loads((ROOT / "sim" / "spec.json").read_text())
    data = _load(netlist)
    fails = 0
    lines = ["| Spec | Target | Result | Pass |", "| --- | --- | --- | --- |"]
    for s in spec:
        src, key, op_, lim, scale = s["source"], s["key"], s["op"], s["limit"], s.get("scale", 1)
        if src not in data:
            lines.append(f"| {s['name']} | {op_} {lim} {s['unit']} | not run | - |")
            fails += 1
            continue
        if src == "typ":
            val = data["typ"][key] * scale
        elif src == "corners":
            vals = [r[key] * scale for r in data["corners"] if key in r]
            missing = len(data["corners"]) - len(vals)
            if missing:  # a corner that did not simulate is a failure, not a skip
                lines.append(f"| {s['name']} | {op_} {lim} {s['unit']} | {missing} corner(s) missing | NO |")
                fails += 1
                continue
            val = min(vals) if op_ == ">=" else max(vals)
        elif src == "mc":
            vals = [r[key] for r in data["mc"]]
            val = 3 * statistics.stdev(vals) * scale
        ok = val >= lim if op_ == ">=" else val <= lim
        fails += 0 if ok else 1
        lines.append(f"| {s['name']} | {op_} {lim} {s['unit']} | {val:.3g} {s['unit']} | {'yes' if ok else 'NO'} |")
    table = "\n".join(lines)
    (RES / f"{netlist}_check.md").write_text(table + "\n")
    print(table)
    print(f"\n{fails} spec(s) failing")
    return fails


def cmd_plots():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    IMG.mkdir(exist_ok=True)
    plt.rcParams.update({"font.size": 10, "axes.grid": True, "grid.alpha": 0.3,
                         "axes.spines.top": False, "axes.spines.right": False})
    have_post = F.NETLISTS["post"].exists()
    nets = ["pre"] + (["post"] if have_post else [])
    sty = {"pre": dict(color="#2563eb", label="schematic"), "post": dict(color="#dc2626", ls="--", label="post-layout (RC)")}

    # Bode
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7, 5.5), sharex=True)
    for n in nets:
        f, m, p = F.ac(F.Cond(netlist=n))["_bode"]
        a1.semilogx(f, m, **sty[n]); a2.semilogx(f, p, **sty[n])
    a1.axhline(0, color="k", lw=0.6); a1.set_ylabel("Gain (dB)"); a1.legend(frameon=False)
    a2.set_ylabel("Phase (deg)"); a2.set_xlabel("Frequency (Hz)"); a2.axhline(-180, color="k", lw=0.6)
    a1.set_title("Open-loop response, tt 27 °C, CL = 2 pF")
    fig.tight_layout(); fig.savefig(IMG / "bode.png", dpi=160); plt.close(fig)

    # Transient
    fig, ax = plt.subplots(figsize=(7, 3.4))
    for n in nets:
        t, vi, vo = F.tran(F.Cond(netlist=n))["_wave"]
        if n == "pre":
            ax.plot([x * 1e6 for x in t], vi, color="#9ca3af", lw=1, label="input")
        ax.plot([x * 1e6 for x in t], vo, **sty[n])
    ax.set_xlabel("Time (µs)"); ax.set_ylabel("V"); ax.legend(frameon=False)
    ax.set_title("Unity-gain buffer, 0.4 V step, CL = 2 pF")
    fig.tight_layout(); fig.savefig(IMG / "transient.png", dpi=160); plt.close(fig)

    # Noise
    fig, ax = plt.subplots(figsize=(7, 3.4))
    for n in nets:
        f, s = F.noise(F.Cond(netlist=n))["_spec"]
        ax.loglog(f, [x * 1e9 for x in s], **sty[n])
    ax.set_xlabel("Frequency (Hz)"); ax.set_ylabel("nV/√Hz"); ax.legend(frameon=False)
    ax.set_title("Input-referred noise")
    fig.tight_layout(); fig.savefig(IMG / "noise.png", dpi=160); plt.close(fig)

    # Corners: GBW vs PM scatter per process corner
    d = _load("pre")
    if "corners" in d:
        fig, ax = plt.subplots(figsize=(6, 4))
        cols = {"tt": "#111827", "ff": "#dc2626", "ss": "#2563eb", "sf": "#16a34a", "fs": "#d97706"}
        for c in CORNERS:
            rs = [r for r in d["corners"] if r["corner"] == c and "ugf_hz" in r]
            ax.scatter([r["ugf_hz"] / 1e6 for r in rs], [r["pm_deg"] for r in rs], s=28, color=cols[c], label=c)
        if have_post and "corners" in _load("post"):
            rs = [r for r in _load("post")["corners"] if "ugf_hz" in r]
            ax.scatter([r["ugf_hz"] / 1e6 for r in rs], [r["pm_deg"] for r in rs], s=40, facecolors="none",
                       edgecolors="#6b7280", label="post-layout")
        ax.axvline(8, color="#9ca3af", ls=":"); ax.axhline(45, color="#9ca3af", ls=":")
        ax.set_xlabel("Unity-gain frequency (MHz)"); ax.set_ylabel("Phase margin (deg)")
        ax.set_title("45 PVT corners (5 process × 3 temp × 3 VDD)")
        ax.legend(frameon=False, ncol=3, fontsize=8)
        fig.tight_layout(); fig.savefig(IMG / "corners.png", dpi=160); plt.close(fig)
    if "mc" in d:
        off = [r["offset_mv"] for r in d["mc"]]
        fig, ax = plt.subplots(figsize=(6, 3.4))
        ax.hist(off, bins=25, color="#2563eb", alpha=0.8)
        sd = statistics.stdev(off)
        ax.set_title(f"Input offset, {len(off)}-run mismatch Monte Carlo (σ = {sd:.2f} mV)")
        ax.set_xlabel("Offset (mV)"); ax.set_ylabel("Runs")
        fig.tight_layout(); fig.savefig(IMG / "mc_offset.png", dpi=160); plt.close(fig)
    print("plots written to", IMG)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["typ", "corners", "fill", "mc", "check", "plots", "all"])
    ap.add_argument("--netlist", default="pre", choices=["pre", "post"])
    ap.add_argument("-n", type=int, default=200)
    a = ap.parse_args()
    RES.mkdir(exist_ok=True)
    if a.cmd in ("typ", "all"):
        cmd_typ(a.netlist)
    if a.cmd in ("corners", "all"):
        cmd_corners(a.netlist)
    if a.cmd in ("mc", "all"):
        cmd_mc(a.netlist, a.n)
    if a.cmd in ("check", "all"):
        sys.exit(1 if cmd_check(a.netlist) else 0)
    if a.cmd == "fill":
        cmd_fill(a.netlist)
    if a.cmd == "plots":
        cmd_plots()


if __name__ == "__main__":
    main()
