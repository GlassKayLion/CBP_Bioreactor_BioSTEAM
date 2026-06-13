"""
plot_mssp_comparison.py
========================
Reads Monte Carlo / uncertainty output Excel files for all six CBP biorefinery
scenarios and plots KDE distributions of the Minimum SAF Selling Price (MSSP)
across feedstock types and plant scales.

Two figures are produced:
  1. MSSP_comparison_all_scenarios_scales.png — all scenarios × all scales
  2. MSSP_comparison_baseline_only.png        — baseline scale only (scale_100pct)

Paths are imported from run_all_scenarios_parallel.SCENARIO_OUTPUT_DIRS so
there is a single source of truth.

How to run
----------
    python plot_mssp_comparison.py
"""

from __future__ import annotations

import warnings
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.lines as mlines
import numpy as np
import pandas as pd
import seaborn as sns

from run_all_scenarios_parallel import SCENARIO_OUTPUT_DIRS, _CBP_BIOREFINERY

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SAF_MARKET_PRICE_GAL = 8.00  # USD/gal reference line

MSSP_COL = ('-', 'Minimum SAF selling price [USD/Gal]')

# Visual encoding -----------------------------------------------------------

FEEDSTOCK_COLORS = {
    'Cornstover':         'steelblue',
    'Cornstover IA':      'steelblue',
    'Switchgrass BTR':    'darkorange',
    'Switchgrass BTR IA': 'darkorange',
    'Poplar BTR':         'forestgreen',
    'Poplar BTR IA':      'forestgreen',
}

SCENARIO_ALPHAS = {
    'Cornstover':         1.0,
    'Cornstover IA':      0.6,
    'Switchgrass BTR':    1.0,
    'Switchgrass BTR IA': 0.6,
    'Poplar BTR':         1.0,
    'Poplar BTR IA':      0.6,
}

# Map scale file label (as it appears in the filename) to plot style
SCALE_STYLES: dict[str, dict] = {
    'scale_050pct': dict(linestyle=':',    linewidth=1.5),
    'scale_070pct': dict(linestyle='--',   linewidth=1.5),
    'scale_100pct': dict(linestyle='-',    linewidth=2.0),
    'scale_150pct': dict(linestyle='-.',   linewidth=1.5),
    'scale_200pct': dict(linestyle=(0, (5, 2, 1, 2)), linewidth=1.5),
}

SCALE_ORDER = ['scale_050pct', 'scale_070pct', 'scale_100pct', 'scale_150pct', 'scale_200pct']

OUTPUT_DIR = _CBP_BIOREFINERY / 'Output'

# ---------------------------------------------------------------------------
# Data loading helpers
# ---------------------------------------------------------------------------

def _find_uncertainty_files(output_dir: Path, label: str) -> list[tuple[str, Path]]:
    """
    Return a sorted list of (scale_label, path) tuples for Uncertainty Excel
    files found in *output_dir*.

    Primary pattern : Uncertainty_*_scale_*.xlsx
    Fallback pattern: Uncertainty_*.xlsx  (scale_label set to 'unknown')
    """
    if not output_dir.is_dir():
        warnings.warn(
            f"[{label}] Output directory not found, skipping: {output_dir}",
            stacklevel=2,
        )
        return []

    files = sorted(output_dir.glob('Uncertainty_*_scale_*.xlsx'))
    if files:
        results = []
        for f in files:
            # Extract scale label from filename (e.g. "scale_100pct")
            stem = f.stem
            for scale in SCALE_ORDER:
                if scale in stem:
                    results.append((scale, f))
                    break
            else:
                results.append(('unknown', f))
        return results

    # Fallback
    fallback = sorted(output_dir.glob('Uncertainty_*.xlsx'))
    if fallback:
        warnings.warn(
            f"[{label}] No scale-labelled files found; falling back to "
            f"Uncertainty_*.xlsx ({len(fallback)} file(s)).",
            stacklevel=2,
        )
        return [('unknown', f) for f in fallback]

    warnings.warn(
        f"[{label}] No Uncertainty Excel files found in {output_dir}",
        stacklevel=2,
    )
    return []


def _load_mssp(path: Path) -> pd.Series | None:
    """
    Read a BioSTEAM uncertainty Excel file (MultiIndex header) and return the
    MSSP column as a Series with NaNs dropped.
    Returns None if the column cannot be found.
    """
    try:
        df = pd.read_excel(path, header=[0, 1])
    except Exception as exc:  # noqa: BLE001
        warnings.warn(f"Could not read {path}: {exc}", stacklevel=2)
        return None

    if MSSP_COL not in df.columns:
        # Try partial match in case the exact string differs slightly
        matches = [c for c in df.columns if 'Minimum SAF selling price' in str(c)]
        if not matches:
            warnings.warn(
                f"MSSP column {MSSP_COL!r} not found in {path.name}. "
                f"Available columns: {list(df.columns[:10])} …",
                stacklevel=2,
            )
            return None
        col = matches[0]
    else:
        col = MSSP_COL

    return df[col].dropna()


# ---------------------------------------------------------------------------
# Summary statistics
# ---------------------------------------------------------------------------

def _print_stats(records: list[dict]) -> None:
    """Print a formatted summary statistics table."""
    header = (
        f"{'Scenario':<22} {'Scale':<14} {'N':>6} "
        f"{'Mean':>8} {'Median':>8} {'P5':>8} {'P95':>8}"
    )
    sep = '-' * len(header)
    print()
    print('MSSP Summary Statistics (USD/gal)')
    print(sep)
    print(header)
    print(sep)
    for rec in records:
        s = rec['data']
        print(
            f"{rec['label']:<22} {rec['scale']:<14} {len(s):>6} "
            f"{s.mean():>8.2f} {s.median():>8.2f} "
            f"{s.quantile(0.05):>8.2f} {s.quantile(0.95):>8.2f}"
        )
    print(sep)
    print()


# ---------------------------------------------------------------------------
# Plotting helpers
# ---------------------------------------------------------------------------

def _add_market_line(ax: plt.Axes) -> None:
    ax.axvline(
        SAF_MARKET_PRICE_GAL,
        color='grey',
        linestyle='--',
        linewidth=1.2,
        zorder=0,
    )
    ax.text(
        SAF_MARKET_PRICE_GAL + 0.05,
        ax.get_ylim()[1] * 0.95,
        f'Market SAF ~${SAF_MARKET_PRICE_GAL:.2f}/gal',
        color='grey',
        fontsize=8,
        va='top',
    )


def _standard_axes(ax: plt.Axes) -> None:
    ax.set_xlabel('Minimum SAF Selling Price (USD/gal)', fontsize=11)
    ax.set_ylabel('Probability Density', fontsize=11)


def _build_legend_handles(plotted: list[dict]) -> list:
    """Build legend handles from plotted records."""
    handles = []
    seen_labels = set()
    for rec in plotted:
        legend_label = rec['legend_label']
        if legend_label not in seen_labels:
            handles.append(
                mlines.Line2D(
                    [], [],
                    color=rec['color'],
                    alpha=rec['alpha'],
                    label=legend_label,
                    **rec['style'],
                )
            )
            seen_labels.add(legend_label)
    return handles


# ---------------------------------------------------------------------------
# Main plotting function
# ---------------------------------------------------------------------------

def plot_all(records: list[dict]) -> None:
    """Figure 1: all scenarios × all scales."""
    fig, ax = plt.subplots(figsize=(14, 6), dpi=150)
    plotted = []

    for rec in records:
        data = rec['data']
        scale_label = rec['scale']
        label = rec['label']

        style = SCALE_STYLES.get(scale_label, dict(linestyle='-', linewidth=1.5))
        color = FEEDSTOCK_COLORS.get(label, 'black')
        alpha = SCENARIO_ALPHAS.get(label, 1.0)

        scale_display = scale_label
        if scale_label == 'scale_100pct':
            scale_display = f'{scale_label} (baseline)'

        legend_label = f'{label} — {scale_display}'

        sns.kdeplot(
            data=data,
            ax=ax,
            fill=False,
            color=color,
            alpha=alpha,
            label=legend_label,
            **style,
        )
        plotted.append(dict(
            label=label,
            scale=scale_label,
            color=color,
            alpha=alpha,
            style=style,
            legend_label=legend_label,
        ))

    #_add_market_line(ax)
    _standard_axes(ax)
    ax.set_title(
        'MJSP Distribution — All Feedstock Scenarios × Scales (2024$ basis)',
        fontsize=12,
    )

    handles = _build_legend_handles(plotted)
    ax.legend(
        handles=handles,
        loc='upper left',
        bbox_to_anchor=(1.01, 1),
        borderaxespad=0,
        fontsize=8,
        frameon=True,
    )

    fig.tight_layout()
    out_path = OUTPUT_DIR / 'MSSP_comparison_all_scenarios_scales.png'
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150, bbox_inches='tight')
    print(f"Saved: {out_path}")
    plt.close(fig)


def plot_baseline(records: list[dict]) -> None:
    """Figure 2: baseline scale only (scale_100pct)."""
    baseline_records = [r for r in records if r['scale'] == 'scale_100pct']
    if not baseline_records:
        warnings.warn("No scale_100pct records found; skipping baseline plot.", stacklevel=2)
        return

    fig, ax = plt.subplots(figsize=(14, 6), dpi=150)
    plotted = []

    for rec in baseline_records:
        data = rec['data']
        label = rec['label']
        color = FEEDSTOCK_COLORS.get(label, 'black')
        alpha = SCENARIO_ALPHAS.get(label, 1.0)
        style = SCALE_STYLES['scale_100pct']
        legend_label = f'{label} — scale_100pct (baseline)'

        sns.kdeplot(
            data=data,
            ax=ax,
            fill=False,
            color=color,
            alpha=alpha,
            label=legend_label,
            **style,
        )
        plotted.append(dict(
            label=label,
            scale='scale_100pct',
            color=color,
            alpha=alpha,
            style=style,
            legend_label=legend_label,
        ))

    #_add_market_line(ax)
    _standard_axes(ax)
    ax.set_title(
        'MJSP Distribution — Baseline Scale (100%) — All Feedstock Scenarios (2024$ basis)',
        fontsize=12,
    )

    handles = _build_legend_handles(plotted)
    ax.legend(
        handles=handles,
        loc='upper left',
        bbox_to_anchor=(1.01, 1),
        borderaxespad=0,
        fontsize=9,
        frameon=True,
    )

    fig.tight_layout()
    out_path = OUTPUT_DIR / 'MJSP_comparison_baseline_only.png'
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150, bbox_inches='tight')
    print(f"Saved: {out_path}")
    plt.close(fig)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    all_records: list[dict] = []

    for label, output_dir in SCENARIO_OUTPUT_DIRS.items():
        file_pairs = _find_uncertainty_files(output_dir, label)
        for scale_label, xlsx_path in file_pairs:
            data = _load_mssp(xlsx_path)
            if data is None or data.empty:
                warnings.warn(
                    f"[{label} / {scale_label}] No MSSP data loaded from "
                    f"{xlsx_path.name}; skipping.",
                    stacklevel=1,
                )
                continue
            all_records.append(dict(
                label=label,
                scale=scale_label,
                data=data,
                path=xlsx_path,
            ))

    if not all_records:
        print(
            "No data records were loaded. Ensure that uncertainty output files "
            "exist in the Output subdirectories before running this script."
        )
    else:
        _print_stats(all_records)
        plot_all(all_records)
        plot_baseline(all_records)
        print("Done.")
