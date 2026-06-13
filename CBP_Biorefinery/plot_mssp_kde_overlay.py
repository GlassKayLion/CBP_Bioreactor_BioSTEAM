#!/usr/bin/env python3
"""
plot_mssp_kde_overlay.py
------------------------
Overlay KDE plots of MSSP uncertainty distributions for all four cases:
  - Corn stover baseline
  - Poplar baseline
  - Switchgrass baseline
  - Poplar + pellet co-product

Input files (Uncertainty_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_baseline*.xlsx)
are expected in their respective output directories. Edit CASES below to match
your local paths.

Output: MSSP_KDE_Overlay.png saved to OUTPUT_DIR.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
from scipy.stats import gaussian_kde

# ---------------------------------------------------------------------------
# Configuration — edit paths to match your output directories
# ---------------------------------------------------------------------------

_BASE = Path(__file__).resolve().parent  # adjust if running from elsewhere

CASES = {
    'Corn stover': {
        'path': _BASE / 'Output/CBP_ETJ_IA_past/Uncertainty_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_baseline.xlsx',
        'color': '#2166AC',   # blue
        'linestyle': '-',
    },
    'Poplar': {
        'path': _BASE / 'Output/CBP_ETJ_IA_past_poplar/Uncertainty_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_baseline.xlsx',
        'color': '#4DAC26',   # green
        'linestyle': '-',
    },
    'Switchgrass': {
        'path': _BASE / 'Output/CBP_ETJ_IA_past_switchgrass/Uncertainty_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_baseline.xlsx',
        'color': '#D6604D',   # red-orange
        'linestyle': '-',
    },
    'Poplar + pellets': {
        'path': _BASE / 'Output/CBP_ETJ_IA_past_poplar_pellet/Uncertainty_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_baseline_pellet.xlsx',
        'color': '#8073AC',   # purple
        'linestyle': '--',    # dashed to distinguish from poplar baseline
    },
}

OUTPUT_DIR = _BASE / 'Output'
MSSP_COL   = 'Minimum SAF selling price [USD/Gal]'
HEADER_ROW = 1   # 0-indexed: row 1 is the 'Feature' row used as column names

# KDE bandwidth method — 'scott' or 'silverman', or a float scalar
BW_METHOD = 'scott'

# x-axis range for the KDE evaluation grid
X_MIN = 0.0
X_MAX = 14.0

# ---------------------------------------------------------------------------
# Load data
# ---------------------------------------------------------------------------

def load_mssp(path: Path, col: str = MSSP_COL, header: int = HEADER_ROW) -> np.ndarray:
    """
    Read MSSP samples from a BioSTEAM uncertainty output xlsx.

    The file has two header rows:
      Row 0 — 'Element' labels (unit/stream names)
      Row 1 — 'Feature' labels (parameter names, used as column names)
      Row 2 — blank
      Row 3+ — numeric samples

    pandas.read_excel with header=1 uses row 1 as column names.
    Rows that are entirely NaN (the blank row 2) are dropped automatically
    once we select the MSSP column and coerce to numeric.
    """
    df = pd.read_excel(path, header=header)
    if col not in df.columns:
        # Try case-insensitive match
        matches = [c for c in df.columns if 'minimum saf' in c.lower() or 'mssp' in c.lower()]
        if not matches:
            raise KeyError(
                f"Column '{col}' not found in {path.name}.\n"
                f"Available columns (first 10): {list(df.columns[:10])}"
            )
        col = matches[0]
    samples = pd.to_numeric(df[col], errors='coerce').dropna().values
    return samples


# ---------------------------------------------------------------------------
# Plot
# ---------------------------------------------------------------------------

def plot_kde_overlay(cases: dict, output_dir: Path, bw_method=BW_METHOD,
                     x_min: float = X_MIN, x_max: float = X_MAX):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(figsize=(7, 4.5))

    x_grid = np.linspace(x_min, x_max, 1000)

    loaded = {}
    for label, cfg in cases.items():
        path = cfg['path']
        if not Path(path).exists():
            print(f"  WARNING: file not found, skipping '{label}': {path}")
            continue
        try:
            samples = load_mssp(Path(path))
            loaded[label] = (samples, cfg)
            print(f"  {label}: {len(samples)} samples, "
                  f"median={np.median(samples):.3f}, "
                  f"90% CI=[{np.percentile(samples,5):.3f}, {np.percentile(samples,95):.3f}]")
        except Exception as e:
            print(f"  WARNING: could not load '{label}': {e}")

    if not loaded:
        print("No data loaded — check paths in CASES dict.")
        return

    for label, (samples, cfg) in loaded.items():
        kde = gaussian_kde(samples, bw_method=bw_method)
        y   = kde(x_grid)

        ax.plot(
            x_grid, y,
            color     = cfg['color'],
            linestyle = cfg['linestyle'],
            linewidth = 2.0,
            label     = f"{label}  (n={len(samples):,})",
            zorder    = 3,
        )
        # Shaded fill under curve
        ax.fill_between(
            x_grid, y,
            color   = cfg['color'],
            alpha   = 0.08,
            zorder  = 2,
        )
        # Vertical median line
        med = np.median(samples)
        ax.axvline(
            med,
            color     = cfg['color'],
            linestyle = ':',
            linewidth = 1.2,
            alpha     = 0.7,
            zorder    = 4,
        )

    # Axes formatting
    ax.set_xlabel('Minimum SAF Selling Price ($/gal)', fontsize=11)
    ax.set_ylabel('Probability density', fontsize=11)
    ax.set_title('MSSP Uncertainty Distribution — CBP-ETJ Pathways', fontsize=12, pad=10)
    ax.set_xlim(x_min, x_max)
    ax.set_ylim(bottom=0)
    ax.xaxis.set_minor_locator(ticker.AutoMinorLocator(2))
    ax.yaxis.set_minor_locator(ticker.AutoMinorLocator(2))
    ax.tick_params(which='both', direction='in', top=True, right=True)
    ax.spines[['top', 'right']].set_visible(False)

    # Legend
    leg = ax.legend(
        fontsize    = 9,
        frameon     = True,
        framealpha  = 0.9,
        edgecolor   = '#cccccc',
        loc         = 'upper right',
    )

    # Annotation: dotted lines are medians
    ax.annotate(
        '⋯ median',
        xy=(0.98, 0.06), xycoords='axes fraction',
        ha='right', va='bottom', fontsize=8, color='#666666',
    )

    fig.tight_layout()

    out_path = output_dir / 'MSSP_KDE_Overlay.png'
    fig.savefig(out_path, dpi=200, bbox_inches='tight')
    print(f"\n  Saved: {out_path}")
    plt.close(fig)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    # Allow overriding the base directory as a CLI argument
    if len(sys.argv) > 1:
        base_override = Path(sys.argv[1])
        for cfg in CASES.values():
            # Reconstruct path relative to the new base
            cfg['path'] = base_override / Path(cfg['path']).relative_to(_BASE)
        output_dir = base_override / 'Output'
    else:
        output_dir = OUTPUT_DIR

    print("Loading MSSP samples...")
    plot_kde_overlay(CASES, output_dir)
