"""Draw the Fulcrum OTA schematic (images/schematic.png) with plain matplotlib."""
import pathlib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Polygon

OUT = pathlib.Path(__file__).resolve().parents[2] / "images" / "schematic.png"
fig, ax = plt.subplots(figsize=(11, 7.6))
ax.set_aspect("equal"); ax.axis("off")
LW = 1.6
K = "#111827"
BLUE = "#1d4ed8"


def ln(*pts, c=K, lw=LW):
    xs, ys = zip(*pts)
    ax.plot(xs, ys, color=c, lw=lw, solid_capstyle="round")


def dot(x, y):
    ax.add_patch(Circle((x, y), 0.06, color=K, zorder=5))


def txt(x, y, s, **kw):
    kw.setdefault("fontsize", 10)
    ax.text(x, y, s, color=kw.pop("c", K), **kw)


def mos(x, y, kind, gate, name, size, lab_side=None):
    """Channel centred at (x, y); drain at y+1, source at y-1 (NMOS) or the reverse
    (PMOS: source on top).  gate = 'L' or 'R'."""
    s = -1 if gate == "L" else 1
    bar = x + 0.3 * s
    ln((x, y + 1), (x, y + 0.45), (bar, y + 0.45))
    ln((x, y - 1), (x, y - 0.45), (bar, y - 0.45))
    ln((bar, y - 0.55), (bar, y + 0.55), lw=2.4)
    gbar = bar + 0.14 * s
    ln((gbar, y - 0.45), (gbar, y + 0.45))
    if kind == "p":
        ax.add_patch(Circle((gbar + 0.1 * s, y), 0.1, fill=False, ec=K, lw=LW))
        ln((gbar + 0.2 * s, y), (gbar + 0.55 * s, y))
    else:
        ln((gbar, y), (gbar + 0.55 * s, y))
    # source arrow on NMOS
    ax.annotate("", xy=(x, y - 0.45) if kind == "n" else (bar, y + 0.45),
                xytext=(bar, y - 0.45) if kind == "n" else (x, y + 0.45),
                arrowprops=dict(arrowstyle="-|>", color=K, lw=1.0, mutation_scale=9))
    side = lab_side or ("R" if gate == "L" else "L")
    lx = x + (0.25 if side == "R" else -0.25)
    ha = "left" if side == "R" else "right"
    txt(lx, y + 0.12, name, ha=ha, fontsize=11, fontweight="bold")
    txt(lx, y - 0.32, size, ha=ha, fontsize=8.5, c="#4b5563")
    return dict(g=(gbar + 0.55 * s, y), top=(x, y + 1), bot=(x, y - 1))


VDD, VSS = 8.4, 0.0
ln((-0.3, VDD), (12.6, VDD)); txt(-0.4, VDD, "VDD", ha="right", va="center", fontweight="bold")
ln((-0.3, VSS), (12.6, VSS)); txt(-0.4, VSS, "VSS", ha="right", va="center", fontweight="bold")

# bias
m8 = mos(1.0, 1.2, "n", "R", "M8", "2×(2/1)", lab_side="L")
ln(m8["bot"], (1.0, VSS))
ax.add_patch(Circle((1.0, 6.4), 0.38, fill=False, ec=K, lw=LW))
ax.annotate("", xy=(1.0, 6.1), xytext=(1.0, 6.7), arrowprops=dict(arrowstyle="-|>", color=K, lw=1.2))
txt(1.5, 6.35, "Ibias\n10 µA", fontsize=9, va="center")
ln((1.0, VDD), (1.0, 6.78)); ln((1.0, 6.02), m8["top"])
dot(1.0, 2.6); ln((1.0, 2.6), (1.85, 2.6), (1.85, 1.2))
dot(1.85, 1.2)
txt(0.9, 3.4, "ibias", ha="right", fontsize=9, c=BLUE)

# tail
m5 = mos(5.0, 1.2, "n", "L", "M5", "4×(2/1)")
ln((1.85, 1.2), m5["g"])
ln(m5["bot"], (5.0, VSS))
ln(m5["top"], (5.0, 2.4)); dot(5.0, 2.4); txt(5.1, 2.48, "tail", fontsize=9, c=BLUE)
ln((4.0, 2.6), (4.0, 2.4), (6.0, 2.4), (6.0, 2.6))

# input pair
m1 = mos(4.0, 3.6, "n", "L", "M1", "8×(2/1)")
m2 = mos(6.0, 3.6, "n", "R", "M2", "8×(2/1)")
ln(m1["g"], (2.8, 3.6)); txt(2.75, 3.6, "inn", ha="right", va="center", fontsize=11, c=BLUE)
ln(m2["g"], (7.15, 3.6)); txt(7.2, 3.6, "inp", ha="left", va="center", fontsize=11, c=BLUE)
ln(m1["top"], (4.0, 5.0)); dot(4.0, 5.0); txt(3.85, 5.05, "n1", ha="right", fontsize=9, c=BLUE)
ln(m2["top"], (6.0, 5.0)); dot(6.0, 5.0); txt(6.1, 4.75, "n2", fontsize=9, c=BLUE)

# load (PMOS: source on top)
m3 = mos(4.0, 6.4, "p", "R", "M3", "4×(2/2) lvt")
m4 = mos(6.0, 6.4, "p", "L", "M4", "4×(2/2) lvt")
ln((4.0, 5.0), m3["bot"]); ln((6.0, 5.0), m4["bot"])
ln(m3["top"], (4.0, VDD)); ln(m4["top"], (6.0, VDD))
ln(m3["g"], m4["g"]); dot(5.0, 6.4)
ln((5.0, 6.4), (5.0, 5.0), (4.0, 5.0))

# second stage
m6 = mos(10.6, 6.4, "p", "L", "M6", "8×(4/1) lvt")
m7 = mos(10.6, 1.2, "n", "L", "M7", "16×(2/1)")
ln(m6["top"], (10.6, VDD)); ln(m7["bot"], (10.6, VSS))
ln(m6["bot"], m7["top"])
dot(10.6, 3.4); ln((10.6, 3.4), (12.2, 3.4))
ax.add_patch(Circle((12.3, 3.4), 0.1, fill=False, ec=K, lw=LW))
txt(12.45, 3.4, "out", va="center", fontsize=11, c=BLUE, fontweight="bold")
ln((6.0, 5.0), (8.6, 5.0), (8.6, 6.4), m6["g"]); dot(8.6, 5.0)
# M7 gate from the bias line, routed under VSS
ln((2.6, 1.2), (2.6, -0.55), (9.3, -0.55), (9.3, 1.2), m7["g"]); dot(2.6, 1.2)

# compensation Rz (zig-zag) + Cc
x0 = 8.6
ln((x0, 5.0), (x0, 4.75))
zz = [(x0, 4.75)]
for i in range(6):
    zz.append((x0 + (0.18 if i % 2 == 0 else -0.18), 4.65 - i * 0.16))
zz.append((x0, 3.75))
ln(*zz)
txt(x0 + 0.3, 4.3, "Rz ≈ 5.6 kΩ\nhigh-R poly", fontsize=8.5, va="center", c="#4b5563")
ln((x0, 3.75), (x0, 3.4), (9.35, 3.4))
ln((9.35, 3.1), (9.35, 3.7), lw=2.4); ln((9.55, 3.1), (9.55, 3.7), lw=2.4)
ln((9.55, 3.4), (10.6, 3.4))
txt(9.45, 2.85, "Cc ≈ 1 pF\nMIM", fontsize=8.5, ha="center", va="top", c="#4b5563")
txt(9.3, 3.55, "nz", fontsize=8, c=BLUE, ha="right")

# load cap
ln((11.6, 3.4), (11.6, 2.6)); ln((11.3, 2.6), (11.9, 2.6), lw=2.4); ln((11.3, 2.4), (11.9, 2.4), lw=2.4)
ln((11.6, 2.4), (11.6, VSS)); txt(11.95, 2.5, "CL\n2 pF", fontsize=8.5, va="center", c="#4b5563")
dot(11.6, 3.4)

txt(-0.3, -1.25, "Fulcrum OTA — SKY130, 1.8 V.  W/L in µm per finger; n×(W/L) = fingers.  "
    "Dummies, guard rings and pin order: spice/fulcrum_ota.spice", fontsize=9, c="#4b5563")
ax.set_xlim(-1.2, 13.4); ax.set_ylim(-1.5, 8.8)
fig.tight_layout()
fig.savefig(OUT, dpi=170)
print("wrote", OUT)
