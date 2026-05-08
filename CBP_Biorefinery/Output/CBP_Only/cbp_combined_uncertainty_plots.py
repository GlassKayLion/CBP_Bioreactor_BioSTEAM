#!/usr/bin/env python3
"""
cbp_combined_uncertainty_plots.py
===================================
Produces combined KDE uncertainty plots for the CBP biorefinery model
across all five feedstock / price scenarios on shared axes.

Outputs (saved to <script_dir>/Output/Combined/):
    combined_MESP_pdf.png          — MESP probability density (PDF)
    combined_MESP_cdf.png          — MESP cumulative probability (CDF)
    combined_IRR_pdf.png           — IRR probability density (PDF)
    combined_IRR_cdf.png           — IRR cumulative probability (CDF)
    combined_PBP_pdf.png           — Payback period probability density (PDF)
    combined_PBP_cdf.png           — Payback period cumulative probability (CDF)
    combined_EtOH_pdf.png          — Ethanol production probability density (PDF)
    combined_EtOH_cdf.png          — Ethanol production cumulative probability (CDF)
    combined_all_metrics.png       — 4×2 panel of all metrics and both plot types

Data files are resolved relative to this script's own directory, so the
script can be called from any working directory.

Usage:
    python cbp_combined_uncertainty_plots.py          # from any directory
    python Output/CBP_Only/cbp_combined_uncertainty_plots.py  # also fine

Dependencies: pandas, matplotlib, seaborn, numpy, scipy
"""

import os
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as tk
import seaborn as sns

# ── Resolve paths relative to this script, not the working directory ──────────
SCRIPT_DIR = Path(__file__).resolve().parent
OUT_DIR    = SCRIPT_DIR / "Output" / "Combined"
OUT_DIR.mkdir(parents=True, exist_ok=True)

def data_path(filename):
    """Return absolute path to a data file sitting next to this script."""
    return str(SCRIPT_DIR / filename)

# ── Dataset definitions ───────────────────────────────────────────────────────
# Each entry: (label, filename, line style, color)
# Files must live in the same directory as this script.
DATASETS = [
    (
        "Corn Stover (BTR)",
        data_path("Validation_Uncertainty_CBP_therm0.xlsx"),
        "-",
        "#0E7C7B",   # deep teal
    ),
    (
        "Poplar (BTR)",
        data_path("Validation_Uncertainty_CBP_poplar_BTR0.xlsx"),
        "-",
        "#1A73B0",   # blue
    ),
    (
        "Poplar (Delivered)",
        data_path("Validation_Uncertainty_CBP_poplar_delivered0.xlsx"),
        "--",
        "#1A73B0",   # blue dashed (same feedstock, different price)
    ),
    (
        "Switchgrass (BTR)",
        data_path("Validation_Uncertainty_CBP_switchgrass_BTR0.xlsx"),
        "-",
        "#E8820C",   # amber
    ),
    (
        "Switchgrass (Khanna)",
        data_path("Validation_Uncertainty_CBP_switchgrass_Khanna_0.xlsx"),
        "--",
        "#E8820C",   # amber dashed (same feedstock, different price)
    ),
]

# ── Output metric column names (multi-level index level 1) ───────────────────
METRICS = {
    "MESP":  ("Minimum ethanol fuel selling price [USD/Gal]",
               "Minimum Ethanol Selling Price (USD/Gal)", "%g"),
    "IRR":   ("Internal rate of return [%]",
               "Internal Rate of Return (%)", ".0%"),
    "PBP":   ("Payback period [yr]",
               "Payback Period (yr)", "%g"),
    "EtOH":  ("Ethanol production [MM Gal/yr]",
               "Ethanol Production (MM Gal/yr)", "%g"),
}

# ── Formatting helpers ────────────────────────────────────────────────────────
plt.rcParams.update({
    "font.family":       "Arial",
    "font.size":         12,
    "axes.titlesize":    13,
    "axes.labelsize":    12,
    "xtick.labelsize":   12,
    "ytick.labelsize":   12,
    "legend.fontsize":   11,
    "legend.framealpha": 0.85,
    "figure.dpi":        400,
})

# ── Load all datasets ─────────────────────────────────────────────────────────
print("Loading datasets...")
loaded = []
for label, path, ls, color in DATASETS:
    print(f"  {label}: {path}")
    df = pd.read_excel(path, header=[0, 1], index_col=0)
    # Extract only the output metric columns (top-level = '-')
    outputs = df["-"].copy()
    loaded.append({
        "label": label,
        "ls":    ls,
        "color": color,
        "df":    outputs,
    })
print(f"  Loaded {len(loaded)} datasets, {len(loaded[0]['df'])} rows each.\n")

# ── CVaR helper (worst 5% mean) ───────────────────────────────────────────────
def cvar(series, tail=0.05):
    """Return conditional value at risk: mean of worst-case tail fraction."""
    s = series.dropna().sort_values(ascending=True)
    n_tail = max(1, int(len(s) * tail))
    return s.iloc[-n_tail:].mean()   # upper tail = highest MESP / longest PBP

def cvar_irr(series, tail=0.05):
    """IRR CVaR: mean of lowest tail (worst case = lowest IRR)."""
    s = series.dropna().sort_values(ascending=True)
    n_tail = max(1, int(len(s) * tail))
    return s.iloc[:n_tail].mean()

# ── Summary statistics ─────────────────────────────────────────────────────────
print("=" * 72)
print(f"{'Scenario':<30}  {'MESP':>8}  {'IRR':>7}  {'PBP':>7}  {'EtOH':>9}  {'N':>5}")
print(f"{'':30}  {'USD/Gal':>8}  {'%':>7}  {'yr':>7}  {'MM Gal':>9}  {'':>5}")
print("-" * 72)
for d in loaded:
    df = d["df"]
    mesp = df["Minimum ethanol fuel selling price [USD/Gal]"].median()
    irr  = df["Internal rate of return [%]"].median() * 100
    pbp  = df["Payback period [yr]"].median()
    etoh = df["Ethanol production [MM Gal/yr]"].median()
    n    = df["Minimum ethanol fuel selling price [USD/Gal]"].notna().sum()
    print(f"  {d['label']:<28}  {mesp:>8.3f}  {irr:>6.1f}%  {pbp:>7.2f}  {etoh:>9.2f}  {n:>5}")
print("=" * 72)
print()

# ── Core plot function ────────────────────────────────────────────────────────
def make_kde_plot(ax, datasets, col_name, xlabel, cumulative, fmt_x, lw=2.2):
    """
    Draw KDE curves for every dataset onto the given axes.

    For PDFs: uses seaborn kdeplot with fill.
    For CDFs: computes empirical CDF directly to guarantee visible curves.

    Parameters
    ----------
    ax          : matplotlib Axes
    datasets    : list of dataset dicts (loaded list)
    col_name    : str, column name within the '-' output table
    xlabel      : str, x-axis label
    cumulative  : bool, CDF if True else PDF
    fmt_x       : str, matplotlib tick format string for x-axis
    lw          : float, line width
    """
    from scipy.stats import gaussian_kde

    for d in datasets:
        series = d["df"][col_name].dropna()
        if len(series) < 20:
            continue
        # Convert IRR to percentage for display
        if "rate of return" in col_name.lower():
            series = series * 100

        if not cumulative:
            # PDF via seaborn (handles bandwidth automatically)
            sns.kdeplot(
                data=series,
                ax=ax,
                fill=True,
                alpha=0.18,
                linewidth=lw,
                linestyle=d["ls"],
                color=d["color"],
                label=d["label"],
                warn_singular=False,
            )
        else:
            # Empirical CDF — reliable and always visible
            sorted_vals = np.sort(series.values)
            cdf_vals    = np.arange(1, len(sorted_vals) + 1) / len(sorted_vals)
            ax.plot(
                sorted_vals, cdf_vals,
                color=d["color"],
                linestyle=d["ls"],
                linewidth=lw,
                label=d["label"],
                alpha=0.9,
            )

    ax.set_xlabel(xlabel)
    ax.set_ylabel("Probability ≤ value" if cumulative else "Probability density")
    if cumulative:
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_ylim(0, 1.02)


    ax.legend(loc="best", fontsize=11)
    return ax

# ── Individual figure function ────────────────────────────────────────────────
def plot_metric_pair(metric_key, save=True):
    """
    Generate side-by-side PDF + CDF for one metric and save to disk.
    Returns (fig_pdf, fig_cdf).
    """
    col_name, xlabel, fmt_x = METRICS[metric_key]
    figs = []
    for cumulative, suffix in [(False, "pdf"), (True, "cdf")]:
        fig, ax = plt.subplots(figsize=(7, 4.5))
        make_kde_plot(ax, loaded, col_name, xlabel, cumulative, fmt_x)
        plot_type = "Cumulative Distribution" if cumulative else "Probability Density"
        ax.set_title(f"{xlabel} — {plot_type}", fontsize=13, pad=10)
        fig.tight_layout()
        if save:
            fname = str(OUT_DIR / f"combined_{metric_key}_{suffix}.png")
            fig.savefig(fname, dpi=400, bbox_inches="tight")
            print(f"  Saved: {fname}")
        figs.append(fig)
    return figs

# ── Panel figure (4 metrics × 2 plot types) ──────────────────────────────────
def plot_panel(save=True):
    """
    4-row × 2-column panel: rows = metrics, cols = PDF / CDF.
    """
    metric_keys = ["MESP", "IRR", "PBP", "EtOH"]
    fig, axes = plt.subplots(4, 2, figsize=(14, 18))
    fig.suptitle(
        "CBP Biorefinery Monte Carlo Uncertainty Analysis\n"
        "All Feedstock and Price Scenarios — N = 2,000 Latin Hypercube Samples",
        fontsize=14, fontweight="bold", y=1.01,
    )

    for row, mkey in enumerate(metric_keys):
        col_name, xlabel, fmt_x = METRICS[mkey]
        for col, (cumulative, label) in enumerate([
            (False, "Probability Density"),
            (True,  "Cumulative Distribution"),
        ]):
            ax = axes[row, col]
            make_kde_plot(ax, loaded, col_name, xlabel, cumulative, fmt_x, lw=2.0)
            ax.set_title(f"{xlabel}\n{label}", fontsize=12, pad=6)
            # Only show legend on first plot to avoid repetition
            if row == 0 and col == 0:
                ax.legend(loc="upper right", fontsize=11)
            else:
                ax.get_legend().remove() if ax.get_legend() else None

    # Add a shared legend at bottom
    handles, labels = axes[0, 0].get_legend_handles_labels()
    if handles:
        fig.legend(
            handles, labels,
            loc="lower center",
            ncol=3,
            fontsize=11,
            bbox_to_anchor=(0.5, -0.015),
            framealpha=0.9,
        )
        axes[0, 0].get_legend().remove()

    fig.tight_layout(rect=[0, 0.03, 1, 1])
    if save:
        fname = str(OUT_DIR / "combined_all_metrics.png")
        fig.savefig(fname, dpi=400, bbox_inches="tight")
        print(f"  Saved: {fname}")
    return fig

# ── CVaR summary table ────────────────────────────────────────────────────────
def print_cvar_table():
    """Print CVaR (worst-case 5%) and median statistics for all scenarios."""
    print("\n" + "=" * 80)
    print("CVaR Summary (worst-case 5% tail)  |  Median in parentheses")
    print("=" * 80)
    print(f"{'Scenario':<30}  {'MESP CVaR':>10}  {'IRR CVaR':>9}  {'PBP CVaR':>9}  {'EtOH median':>12}")
    print(f"{'':30}  {'USD/Gal':>10}  {'%':>9}  {'yr':>9}  {'MM Gal/yr':>12}")
    print("-" * 80)
    for d in loaded:
        df = d["df"]
        mesp_cv = cvar(df["Minimum ethanol fuel selling price [USD/Gal]"])
        irr_cv  = cvar_irr(df["Internal rate of return [%]"]) * 100
        pbp_cv  = cvar(df["Payback period [yr]"])
        etoh_md = df["Ethanol production [MM Gal/yr]"].median()
        print(
            f"  {d['label']:<28}  "
            f"{mesp_cv:>10.3f}  "
            f"{irr_cv:>8.1f}%  "
            f"{pbp_cv:>9.2f}  "
            f"{etoh_md:>12.2f}"
        )
    print("=" * 80)

# ── Probability overlap: P(MESP > threshold) ─────────────────────────────────
def print_exceedance_table(threshold_mesp=2.15):
    """
    For each scenario, report P(MESP > threshold) — the probability
    the plant is uneconomical relative to a given price threshold.
    """
    print(f"\n{'='*60}")
    print(f"P(MESP > ${threshold_mesp:.2f}/gal)  — probability of being uneconomical")
    print(f"{'='*60}")
    for d in loaded:
        series = d["df"]["Minimum ethanol fuel selling price [USD/Gal]"].dropna()
        prob = (series > threshold_mesp).mean()
        print(f"  {d['label']:<30}  {prob:.1%}")
    print(f"{'='*60}")

# ── Run everything ────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("Generating individual metric plots...\n")
    for mkey in METRICS:
        print(f"  Metric: {mkey}")
        plot_metric_pair(mkey, save=True)
        plt.close("all")

    print("\nGenerating combined panel figure...")
    plot_panel(save=True)
    plt.close("all")

    print_cvar_table()
    print_exceedance_table(threshold_mesp=2.15)

    print(f"\nAll plots saved to: {OUT_DIR}/")
