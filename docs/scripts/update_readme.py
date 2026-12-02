"""Fill the results block of README.md from results/{pre,post}_check.md and the typ JSONs."""
import json
import pathlib
import re
import statistics
import csv

ROOT = pathlib.Path(__file__).resolve().parents[2]


def table(name):
    p = ROOT / "results" / f"{name}_check.md"
    rows = {}
    if p.exists():
        for ln in p.read_text().splitlines()[2:]:
            cells = [c.strip() for c in ln.strip("|").split("|")]
            if len(cells) == 4:
                rows[cells[0]] = (cells[1], cells[2], cells[3])
    return rows


pre, post = table("pre"), table("post")
lines = ["| Spec | Target | Schematic | Post-layout (RC) | Pass |", "| --- | --- | --- | --- | --- |"]
for k, (tgt, val, ok) in pre.items():
    pv, pok = post.get(k, ("", "not run", "-"))[1:]
    allok = "yes" if ok == "yes" and pok in ("yes", "-") else "**no**"
    lines.append(f"| {k} | {tgt.replace('>=', '≥').replace('<=', '≤')} | {val} | {pv} | {allok} |")
tbl = "\n".join(lines)

extra = []
for n in ("pre", "post"):
    p = ROOT / "results" / f"{n}_mc.csv"
    if p.exists():
        off = [float(r["offset_mv"]) for r in csv.DictReader(open(p))]
        extra.append(f"{'Schematic' if n == 'pre' else 'Post-layout'} Monte Carlo: offset σ = {statistics.stdev(off):.2f} mV over {len(off)} runs.")
tp = ROOT / "results" / "pre_typ.json"
tq = ROOT / "results" / "post_typ.json"
if tp.exists() and tq.exists():
    a, b = json.loads(tp.read_text()), json.loads(tq.read_text())
    extra.append(
        f"Typical corner, schematic → post-layout: UGF {a['ugf_hz']/1e6:.1f} → {b['ugf_hz']/1e6:.1f} MHz "
        f"({(b['ugf_hz']/a['ugf_hz']-1)*100:+.1f} %), phase margin {a['pm_deg']:.1f}° → {b['pm_deg']:.1f}°, "
        f"rising slew {a['sr_rise']/1e6:.1f} → {b['sr_rise']/1e6:.1f} V/µs, power {a['power']*1e6:.0f} → {b['power']*1e6:.0f} µW.")
block = tbl + "\n\n" + "  \n".join(extra)
r = ROOT / "README.md"
s = r.read_text()
s = re.sub(r"<!-- RESULTS -->.*<!-- /RESULTS -->", "<!-- RESULTS -->\n" + block + "\n<!-- /RESULTS -->", s, flags=re.S)
r.write_text(s)
print(block)
