"""
make_charts.py
Generates total-contribution bar charts from:
  - CapEx_by_Area_CBP_ETJ.xlsx  → CapEx by area (purchase vs installed)
  - VOC_Table_CBP_ETJ.xlsx      → Variable Operating Costs by category
  - System_Report_CBP_ETJ.xlsx  → Itemized equipment costs
"""

import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
from pathlib import Path

# ── paths ──────────────────────────────────────────────────────────────────────
DATA_DIR = Path(".")          # edit if files live elsewhere
OUT_DIR  = Path("charts")
OUT_DIR.mkdir(exist_ok=True)

CAPEX_FILE  = DATA_DIR / "CapEx_by_Area_CBP_ETJ.xlsx"
VOC_FILE    = DATA_DIR / "VOC_Table_CBP_ETJ.xlsx"
SYS_FILE    = DATA_DIR / "System_Report_CBP_ETJ.xlsx"

# ── style ──────────────────────────────────────────────────────────────────────
COLORS = {
    "purchase":  "#2E86AB",
    "installed": "#A23B72",
    "positive":  "#2E86AB",
    "negative":  "#E84855",
    "equipment": "#3D5467",
    "highlight": "#F18F01",
}
plt.rcParams.update({
    "font.family": "Arial",
    "axes.spines.top":   False,
    "axes.spines.right": False,
    "axes.grid":         True,
    "axes.grid.axis":    "x",
    "grid.alpha":        0.35,
    "grid.linestyle":    "--",
})


# ══════════════════════════════════════════════════════════════════════════════
# 1. CAPEX BY AREA
# ══════════════════════════════════════════════════════════════════════════════
def chart_capex():
    df = pd.read_excel(CAPEX_FILE)
    df = df[df["Area"] != "TOTAL"].copy()
    df = df.sort_values("Installed cost (MM$)", ascending=True)

    x      = np.arange(len(df))
    width  = 0.38
    labels = df["Area"].tolist()

    fig, ax = plt.subplots(figsize=(11, 6))
    b1 = ax.barh(x - width/2, df["Purchase cost (MM$)"],  width, label="Purchase cost",  color=COLORS["purchase"])
    b2 = ax.barh(x + width/2, df["Installed cost (MM$)"], width, label="Installed cost", color=COLORS["installed"])

    # value labels
    for bar in (*b1, *b2):
        w = bar.get_width()
        if w > 1:
            ax.text(w + 1, bar.get_y() + bar.get_height()/2,
                    f"${w:.1f}M", va="center", fontsize=8)

    ax.set_yticks(x)
    ax.set_yticklabels(labels, fontsize=9)
    ax.set_xlabel("Cost (MM$)", fontsize=10)
    ax.set_title("CapEx by Process Area — CBP + ETJ System\nPurchase vs Installed Cost", fontsize=12, fontweight="bold")
    ax.legend(loc="lower right", fontsize=9)
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${v:,.0f}M"))

    # total callout
    total_pc = df["Purchase cost (MM$)"].sum()
    total_ic = df["Installed cost (MM$)"].sum()
    ax.text(0.98, 0.02,
            f"Total Purchase: ${total_pc:.1f}M\nTotal Installed: ${total_ic:.1f}M",
            transform=ax.transAxes, ha="right", va="bottom", fontsize=9,
            bbox=dict(boxstyle="round,pad=0.4", fc="white", ec="grey", alpha=0.85))

    fig.tight_layout()
    out = OUT_DIR / "capex_by_area.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"  Saved → {out}")


# ══════════════════════════════════════════════════════════════════════════════
# 2. VARIABLE OPERATING COSTS (VOC)
# ══════════════════════════════════════════════════════════════════════════════
def chart_voc():
    df = pd.read_excel(VOC_FILE)
    df.columns = ["Category", "Item", "Price", "Cost_MMpy"]
    # forward-fill category column
    df["Category"] = df["Category"].ffill()
    # drop the summary row and rows without an item name
    df = df[df["Item"].notna() & (df["Item"] != "0")].copy()
    # remove the aggregate "Variable operating cost" row
    df = df[~df["Category"].str.lower().str.contains("variable operating", na=False)]

    df["Cost_MMpy"] = pd.to_numeric(df["Cost_MMpy"], errors="coerce").fillna(0)

    # sort by absolute value descending for readability
    df = df.sort_values("Cost_MMpy", key=abs, ascending=True)

    colors = [COLORS["negative"] if v < 0 else COLORS["positive"] for v in df["Cost_MMpy"]]

    fig, ax = plt.subplots(figsize=(11, 7))
    bars = ax.barh(df["Item"], df["Cost_MMpy"], color=colors, edgecolor="white", linewidth=0.4)

    for bar in bars:
        w = bar.get_width()
        label = f"${abs(w):.2f}M" if abs(w) >= 0.01 else ""
        xpos  = w + 0.3 if w >= 0 else w - 0.3
        ha    = "left" if w >= 0 else "right"
        if label:
            ax.text(xpos, bar.get_y() + bar.get_height()/2,
                    label, va="center", ha=ha, fontsize=7.5)

    ax.axvline(0, color="black", linewidth=0.8)
    ax.set_xlabel("Cost / Credit (MM$/yr)", fontsize=10)
    ax.set_title("Variable Operating Costs — CBP + ETJ System\nAnnual Contribution per Item", fontsize=12, fontweight="bold")
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${v:+.0f}M"))
    ax.tick_params(axis="y", labelsize=8)

    # legend patches
    from matplotlib.patches import Patch
    legend_els = [Patch(facecolor=COLORS["positive"], label="Cost"),
                  Patch(facecolor=COLORS["negative"], label="Credit / Revenue")]
    ax.legend(handles=legend_els, fontsize=9, loc="lower right")

    fig.tight_layout()
    out = OUT_DIR / "voc_contributions.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"  Saved → {out}")


# ══════════════════════════════════════════════════════════════════════════════
# 3. TOP EQUIPMENT INSTALLED COSTS  (Itemized costs sheet)
# ══════════════════════════════════════════════════════════════════════════════
def chart_equipment():
    df = pd.read_excel(SYS_FILE, sheet_name="Itemized costs")
    df.columns = ["ID", "Unit", "Purchase_MM", "Utility_MM", "Installed_MM"]
    df = df.dropna(subset=["Installed_MM"])
    df["Installed_MM"] = pd.to_numeric(df["Installed_MM"], errors="coerce").fillna(0)
    df = df[df["Installed_MM"] > 0].copy()

    # keep top 20 by installed cost
    df = df.nlargest(20, "Installed_MM").sort_values("Installed_MM", ascending=True)
    label = df["ID"].astype(str) + " — " + df["Unit"].astype(str)

    fig, ax = plt.subplots(figsize=(12, 8))
    bars = ax.barh(label, df["Installed_MM"],
                   color=COLORS["equipment"], edgecolor="white", linewidth=0.4)

    for bar in bars:
        w = bar.get_width()
        if w > 0.5:
            ax.text(w + 0.5, bar.get_y() + bar.get_height()/2,
                    f"${w:.1f}M", va="center", fontsize=8)

    ax.set_xlabel("Installed Cost (MM$)", fontsize=10)
    ax.set_title("Top 20 Equipment — Installed Cost Contributions\nCBP + ETJ System", fontsize=12, fontweight="bold")
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${v:,.0f}M"))
    ax.tick_params(axis="y", labelsize=8)

    total = df["Installed_MM"].sum()
    ax.text(0.98, 0.02, f"Top-20 Total: ${total:.1f}M",
            transform=ax.transAxes, ha="right", va="bottom", fontsize=9,
            bbox=dict(boxstyle="round,pad=0.4", fc="white", ec="grey", alpha=0.85))

    fig.tight_layout()
    out = OUT_DIR / "equipment_installed_cost.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"  Saved → {out}")


# ══════════════════════════════════════════════════════════════════════════════
# 4. BONUS: stacked bar — VOC by top-level category
# ══════════════════════════════════════════════════════════════════════════════
def chart_voc_by_category():
    df = pd.read_excel(VOC_FILE)
    df.columns = ["Category", "Item", "Price", "Cost_MMpy"]
    df["Category"] = df["Category"].ffill()
    df = df[df["Item"].notna() & (df["Item"] != "0")].copy()
    df = df[~df["Category"].str.lower().str.contains("variable operating", na=False)]
    df["Cost_MMpy"] = pd.to_numeric(df["Cost_MMpy"], errors="coerce").fillna(0)

    grouped = df.groupby("Category")["Cost_MMpy"].sum().sort_values()

    cat_colors = ["#E84855" if v < 0 else "#2E86AB" for v in grouped]

    fig, ax = plt.subplots(figsize=(9, 5))
    bars = ax.barh(grouped.index, grouped.values, color=cat_colors, edgecolor="white")

    for bar in bars:
        w = bar.get_width()
        xpos = w + 0.3 if w >= 0 else w - 0.3
        ha   = "left" if w >= 0 else "right"
        ax.text(xpos, bar.get_y() + bar.get_height()/2,
                f"${abs(w):.1f}M/yr", va="center", ha=ha, fontsize=9)

    ax.axvline(0, color="black", linewidth=0.8)
    ax.set_xlabel("Net Cost / Credit (MM$/yr)", fontsize=10)
    ax.set_title("VOC Summary by Category — CBP + ETJ System", fontsize=12, fontweight="bold")
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${v:+.0f}M"))
    ax.tick_params(axis="y", labelsize=9)

    fig.tight_layout()
    out = OUT_DIR / "voc_by_category.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"  Saved → {out}")


# ── run ────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("Generating charts …")
    chart_capex()
    chart_voc()
    chart_equipment()
    chart_voc_by_category()
    print("Done. Charts saved to ./charts/")
