"""Figures for the dex-deob draft report. Numbers come from docs/model_comparison.md,
docs/RESULTS.md (sections 3, 9, 10) and the final deck."""
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

OUT = sys.argv[1]
BLUE, ORANGE, GREY, INK, MUTED = "#2B66A8", "#A9521A", "#A7AFB6", "#16212B", "#4A5560"
plt.rcParams.update({"font.family": "Arial", "font.size": 7.5, "axes.edgecolor": "#BFC5CA",
                     "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": INK})


def clean(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


# ---------- Figure 1: pipeline ----------
fig, ax = plt.subplots(figsize=(7.1, 1.75))
ax.set_xlim(0, 100); ax.set_ylim(1, 24); ax.axis("off")
steps = [
    ("Obfuscated\nAPK / DEX", "input", GREY),
    ("1. Decompile\n(JADX)", "Phase 1: skeleton", BLUE),
    ("2. Gather\ncontext", "AST slice, SDK anchors", BLUE),
    ("3. Propose\nnames", "Phase 2: skin (LLM)", ORANGE),
    ("4. Rename via\nsyntax tree", "re-assembly", BLUE),
    ("5. Compile\ncheck", "safety net", BLUE),
]
w, gap = 14.2, 2.8
for i, (label, sub, col) in enumerate(steps):
    x = i * (w + gap) + 0.5
    ax.add_patch(FancyBboxPatch((x, 8), w, 15, boxstyle="round,pad=0.3,rounding_size=1.2",
                                fc=col if col != GREY else "#E3E7EA", ec="none"))
    ax.text(x + w / 2, 15.5, label, ha="center", va="center", fontsize=7,
            color="white" if col != GREY else INK, fontweight="bold")
    ax.text(x + w / 2, 4.5, sub, ha="center", va="center", fontsize=6.3, color=MUTED)
    if i < len(steps) - 1:
        ax.annotate("", xy=(x + w + gap - 0.2, 15.5), xytext=(x + w + 0.5, 15.5),
                    arrowprops=dict(arrowstyle="->", color=MUTED, lw=0.9))

fig.savefig(f"{OUT}/fig1_pipeline.png", dpi=220, bbox_inches="tight"); plt.close(fig)

# ---------- Figure 2: exact match per app, two models ----------
apps = ["Simple Keyboard", "Markor", "Termux", "Taskbar", "Aegis", "Catima",
        "Notally", "TODO", "Material Files", "Fossify Notes"]
old = [5.2, 8.1, 16.5, 12.4, 16.2, 19.1, 22.8, 35.7, 31.7, 41.7]
new = [9.1, 11.0, 16.8, 18.3, 22.4, 33.9, 29.3, 41.3, 41.1, 55.3]
lang = ["Java"] * 5 + ["Mixed"] + ["Kotlin"] * 4
fig, ax = plt.subplots(figsize=(3.45, 3.1))
y = range(len(apps))[::-1]
h = 0.38
ax.barh([v + h / 2 for v in y], old, h, color=GREY, label="qwen2.5-coder:32b")
ax.barh([v - h / 2 for v in y], new, h, color=ORANGE, label="qwen3.6:27b")
for v, o, n in zip(y, old, new):
    ax.text(n + 0.8, v - h / 2, f"{n:.1f}%", va="center", fontsize=6.3, color=INK)
ax.set_yticks(list(y)); ax.set_yticklabels([f"{a} ({l[0]})" for a, l in zip(apps, lang)], fontsize=6.3)
ax.set_xlabel("Names recovered exactly (%)")
ax.set_xlim(0, 62); clean(ax)
ax.legend(loc="lower center", bbox_to_anchor=(0.4, 1.0), ncol=2, frameon=False, fontsize=6.3)
fig.savefig(f"{OUT}/fig2_models.png", dpi=220, bbox_inches="tight"); plt.close(fig)

# ---------- Figure 3: calibration ----------
bins = ["<.70", ".70–.80", ".80–.90", ".90–.95", ".95–<1", "1.0"]
q25 = [0, 3, 4, 10, 18, 28]
q36 = [1, 3, 6, 19, 44, 85]
fig, ax = plt.subplots(figsize=(3.45, 2.2))
x = range(len(bins)); w = 0.38
ax.bar([i - w / 2 for i in x], q25, w, color=GREY, label="qwen2.5-coder:32b")
ax.bar([i + w / 2 for i in x], q36, w, color=ORANGE, label="qwen3.6:27b")
for i, (a, b) in enumerate(zip(q25, q36)):
    ax.text(i + w / 2, b + 1.5, f"{b}%", ha="center", fontsize=6.3, color=INK)
    ax.text(i - w / 2, a + 1.5, f"{a}%", ha="center", fontsize=6.3, color=MUTED)
ax.set_xticks(list(x)); ax.set_xticklabels(bins, fontsize=6.3)
ax.set_xlabel("Stated confidence")
ax.set_ylabel("Exactly right (%)"); ax.set_ylim(0, 95); clean(ax)
ax.legend(loc="upper left", frameon=False, fontsize=6.3)
fig.savefig(f"{OUT}/fig3_confidence.png", dpi=220, bbox_inches="tight"); plt.close(fig)

# ---------- Figure 4: recompilation ----------
capps = ["Termux", "Notally", "TODO", "Markor", "Material Files", "Taskbar", "Catima",
         "Aegis", "Fossify Notes", "My Rings (own app)", "Simple Keyboard"]
raw = [100, 99.1, 86.7, 91.3, 89.5, 87.6, 89.0, 84.4, 86.5, 84.2, 82.4]
net = [100, 100, 95.0, 94.6, 93.2, 91.7, 90.4, 87.4, 86.5, 86.3, 84.9]
fig, ax = plt.subplots(figsize=(3.45, 2.9))
y = list(range(len(capps)))[::-1]
ax.barh(y, raw, 0.62, color=BLUE, label="after renaming")
ax.barh(y, [n - r for n, r in zip(net, raw)], 0.62, left=raw, color=ORANGE,
        label="+ safety net")
for v, n in zip(y, net):
    ax.text(n + 0.8, v, f"{n:.1f}%", va="center", fontsize=6.3, color=INK)
ax.set_yticks(y); ax.set_yticklabels(capps, fontsize=6.3)
ax.set_xlim(0, 112); ax.set_xticks([0, 25, 50, 75, 100])
ax.set_xlabel("Files still compiling after renaming (%)")
clean(ax); ax.legend(loc="lower left", frameon=False, fontsize=6.3, bbox_to_anchor=(0, -0.38), ncol=2)
fig.savefig(f"{OUT}/fig4_compile.png", dpi=220, bbox_inches="tight"); plt.close(fig)

# ---------- Figure 5: Java vs Kotlin, leakage ----------
groups = ["All names", "Names never in a string"]
java, kotlin, rings = [15.3, 14], [41.8, 37], [50.7, 33.3]
fig, ax = plt.subplots(figsize=(3.45, 2.2))
x = range(2); w = 0.26
ax.bar([i - w for i in x], java, w, color=BLUE, label="Java apps (5)")
ax.bar(list(x), kotlin, w, color="#6E9BCB", label="Kotlin apps (4)")
ax.bar([i + w for i in x], rings, w, color=ORANGE, label="My Rings (unseen)")
for i in x:
    for dx, val in ((-w, java[i]), (0, kotlin[i]), (w, rings[i])):
        ax.text(i + dx, val + 1.2, f"{val:g}%", ha="center", fontsize=6.3, color=INK)
ax.set_xticks(list(x)); ax.set_xticklabels(groups, fontsize=6.3)
ax.set_ylabel("Exactly right (%)"); ax.set_ylim(0, 60); clean(ax)
ax.legend(frameon=False, fontsize=6.3, loc="upper right")
fig.savefig(f"{OUT}/fig5_language.png", dpi=220, bbox_inches="tight"); plt.close(fig)
print("figures written")
