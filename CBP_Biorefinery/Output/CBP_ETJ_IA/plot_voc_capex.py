"""
plot_voc_capex.py
-----------------
Generates three publication-style charts from the CBP-ETJ SAF model outputs:

  1. CAPEX by process area (horizontal bar, installed cost)
  2. CBP area (R337) sub-unit cost breakdown (horizontal bar, purchase cost)
  3. Variable operating cost waterfall — costs vs. co-product credits

Usage:
    python plot_voc_capex.py

Expects the following files in the same directory (or update paths below):
    CapEx_by_Area_CBP_ETJ.xlsx
    VOC_Table_CBP_ETJ.xlsx

Outputs saved to the same directory as the script:
    CapEx_by_Area.png
    CapEx_R337_breakdown.png
    VOC_waterfall.png
"""

import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
from pathlib import Path

# ── paths ──────────────────────────────────────────────────────────────────
HERE = Path(__file__).parent
CAPEX_FILE = HERE / "CapEx_by_Area_CBP_ETJ.xlsx"
VOC_FILE   = HERE / "VOC_Table_CBP_ETJ.xlsx"
OUT_DIR    = HERE

# ── style ──────────────────────────────────────────────────────────────────
BLUE       = "#2C5F8A"
RED        = "#B03A2E"
ORANGE     = "#D4813A"
GREY       = "#7F8C8D"
LIGHTGREY  = "#ECF0F1"
GREEN      = "#1E7A5A"

plt.rcParams.update({
    "font.family"      : "DejaVu Sans",
    "axes.spines.top"  : False,
    "axes.spines.right": False,
    "axes.grid"        : True,
    "grid.axis"        : "x",
    "grid.linestyle"   : "--",
    "grid.alpha"       : 0.4,
    "axes.axisbelow"   : True,
    "figure.dpi"       : 150,
})

# ══════════════════════════════════════════════════════════════════════════
# Chart 1 — CAPEX by process area
# ══════════════════════════════════════════════════════════════════════════
capex = pd.read_excel(CAPEX_FILE)
capex = capex[capex["Area"] != "TOTAL"].copy()
capex = capex[capex["Installed cost (MM$)"] > 0].copy()
capex = capex.sort_values("Installed cost (MM$)", ascending=True)

colors = [RED if "337" in str(a) else BLUE for a in capex["Area"]]

fig, ax = plt.subplots(figsize=(10, 5))
bars = ax.barh(capex["Area"], capex["Installed cost (MM$)"],
               color=colors, edgecolor="white", linewidth=0.5)

for bar, val in zip(bars, capex["Installed cost (MM$)"]):
    ax.text(val + 1.5, bar.get_y() + bar.get_height() / 2,
            f"${val:.1f}MM", va="center", fontsize=9,
            color="#2C3E50", fontweight="bold")

total = capex["Installed cost (MM$)"].sum()
ax.axvline(total * 0.51, color=RED, linestyle=":", alpha=0.5, linewidth=1)

ax.set_xlabel("Installed Cost (MM USD, 2024$)", fontsize=11)
ax.set_title("Installed Capital Cost by Process Area\nCBP-ETJ SAF Biorefinery — Cornstover IA Baseline",
             fontsize=12, fontweight="bold", pad=12)

cbp_patch  = mpatches.Patch(color=RED,  label="CBP Reactor Area (Area 337)")
other_patch = mpatches.Patch(color=BLUE, label="Other areas")
ax.legend(handles=[cbp_patch, other_patch], fontsize=9, loc="lower right")

ax.set_xlim(0, capex["Installed cost (MM$)"].max() * 1.18)
fig.tight_layout()
fig.savefig(OUT_DIR / "CapEx_by_Area.png", dpi=150, bbox_inches="tight")
plt.close(fig)
print("Saved: CapEx_by_Area.png")


# ══════════════════════════════════════════════════════════════════════════
# Chart 2 — R337 CBP area sub-unit breakdown
# ══════════════════════════════════════════════════════════════════════════
r337_items = {
    "Disc Mill"              : 134_733_977.5,
    "Reactors (×39)"         :  22_483_150.7,
    "Agitators (×39)"        :   1_398_537.2,
    "Heat exchangers (×39)"  :     363_759.8,
    "Recirculation pumps (×39)":   261_962.4,
    "Cleaning in place"      :     244_636.8,
}

df337 = pd.DataFrame(list(r337_items.items()), columns=["Item", "Purchase cost ($)"])
df337["Purchase cost (MM$)"] = df337["Purchase cost ($)"] / 1e6
df337 = df337.sort_values("Purchase cost (MM$)", ascending=True)

total_r337 = df337["Purchase cost (MM$)"].sum()
total_plant = capex["Purchase cost (MM$)"].sum() if "Purchase cost (MM$)" in capex.columns else 319.5

colors337 = [RED if "Disc Mill" in item else BLUE for item in df337["Item"]]

fig, ax = plt.subplots(figsize=(10, 5))
bars = ax.barh(df337["Item"], df337["Purchase cost (MM$)"],
               color=colors337, edgecolor="white", linewidth=0.5)

for bar, val, item in zip(bars, df337["Purchase cost (MM$)"], df337["Item"]):
    pct_area  = val / total_r337 * 100
    pct_plant = val / total_plant * 100
    label = f"${val:.1f}MM  ({pct_area:.0f}% of CBP area)"
    if "Disc Mill" in item:
        label += f"  |  {pct_plant:.0f}% of total plant"
    ax.text(val + 0.5, bar.get_y() + bar.get_height() / 2,
            label, va="center", fontsize=8.5,
            color="#2C3E50", fontweight="bold" if "Disc Mill" in item else "normal")

ax.set_xlabel("Purchase Cost (MM USD, 2024$)", fontsize=11)
ax.set_title("CBP Reactor Area (R337) — Purchase Cost Breakdown\nDisc mill dominates CBP area capital",
             fontsize=12, fontweight="bold", pad=12)

disc_patch  = mpatches.Patch(color=RED,  label="Disc Mill")
other_patch = mpatches.Patch(color=BLUE, label="Other R337 components")
ax.legend(handles=[disc_patch, other_patch], fontsize=9, loc="lower right")

ax.set_xlim(0, df337["Purchase cost (MM$)"].max() * 1.45)
fig.tight_layout()
fig.savefig(OUT_DIR / "CapEx_R337_breakdown.png", dpi=150, bbox_inches="tight")
plt.close(fig)
print("Saved: CapEx_R337_breakdown.png")


# ══════════════════════════════════════════════════════════════════════════
# Chart 3 — VOC waterfall: costs vs co-product credits
# ══════════════════════════════════════════════════════════════════════════
voc_raw = pd.read_excel(VOC_FILE)

# Clean up: fill category forward, drop blanks
voc_raw.columns = ["Category", "Item", "Price", "Cost_MMpyr"]
voc_raw["Category"] = voc_raw["Category"].ffill()
voc_raw = voc_raw.dropna(subset=["Cost_MMpyr"])
voc_raw = voc_raw[voc_raw["Cost_MMpyr"] != 0]
voc_raw["Cost_MMpyr"] = pd.to_numeric(voc_raw["Cost_MMpyr"], errors="coerce")
voc_raw = voc_raw.dropna(subset=["Cost_MMpyr"])

# Separate costs and credits
costs   = voc_raw[voc_raw["Cost_MMpyr"] > 0].copy()
credits = voc_raw[voc_raw["Cost_MMpyr"] < 0].copy()

# Build clean labels
def label(row):
    item = str(row["Item"]).strip()
    if item in ["nan", "None", "NaN"] or not item:
        return str(row["Category"]).strip()
    return item

costs["Label"]   = costs.apply(label, axis=1)
credits["Label"] = credits.apply(label, axis=1)

# Sort
costs   = costs.sort_values("Cost_MMpyr", ascending=True)
credits = credits.sort_values("Cost_MMpyr", ascending=False)

# Color map for costs
def cost_color(label_str):
    l = label_str.lower()
    if "cornstover" in l or "feedstock" in l:
        return ORANGE
    if "electricity" in l:
        return GREEN
    if "hydrogen" in l:
        return RED
    return BLUE

cost_colors   = [cost_color(l) for l in costs["Label"]]
credit_colors = [GREEN if "electricity" in l.lower() else
                 "#5D6D7E" if "ethanol" in l.lower() else
                 GREY for l in credits["Label"]]

fig, axes = plt.subplots(1, 2, figsize=(14, 6),
                         gridspec_kw={"width_ratios": [2, 1]})

# Left: costs
ax = axes[0]
bars = ax.barh(costs["Label"], costs["Cost_MMpyr"],
               color=cost_colors, edgecolor="white", linewidth=0.5)
for bar, val in zip(bars, costs["Cost_MMpyr"]):
    ax.text(val + 0.3, bar.get_y() + bar.get_height() / 2,
            f"${val:.1f}MM", va="center", fontsize=8.5, color="#2C3E50")
ax.set_xlabel("Annual Cost (MM USD/yr)", fontsize=10)
ax.set_title("Variable Operating Costs", fontsize=11, fontweight="bold")
ax.set_xlim(0, costs["Cost_MMpyr"].max() * 1.22)

# Right: credits
ax2 = axes[1]
bars2 = ax2.barh(credits["Label"], credits["Cost_MMpyr"].abs(),
                 color=credit_colors, edgecolor="white", linewidth=0.5)
for bar, val in zip(bars2, credits["Cost_MMpyr"].abs()):
    ax2.text(val + 0.3, bar.get_y() + bar.get_height() / 2,
             f"${val:.1f}MM", va="center", fontsize=8.5, color="#2C3E50")
ax2.set_xlabel("Annual Credit (MM USD/yr)", fontsize=10)
ax2.set_title("Co-product Credits", fontsize=11, fontweight="bold")
ax2.set_xlim(0, credits["Cost_MMpyr"].abs().max() * 1.22)

fig.suptitle("Variable Operating Cost Breakdown — CBP-ETJ SAF Biorefinery\nCornstover IA Baseline (2024$)",
             fontsize=12, fontweight="bold", y=1.01)
fig.tight_layout()
fig.savefig(OUT_DIR / "VOC_waterfall.png", dpi=150, bbox_inches="tight")
plt.close(fig)
print("Saved: VOC_waterfall.png")

print("\nAll charts generated successfully.")
