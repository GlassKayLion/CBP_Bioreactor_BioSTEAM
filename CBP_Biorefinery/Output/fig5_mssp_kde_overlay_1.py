#!/usr/bin/env python3
"""
fig5_mssp_kde_overlay.py
------------------------
Overlay KDE plots of MSSP uncertainty distributions for three feedstock baselines.
Reads directly from samples_*.xlsx files co-located with this script.

Output: fig5_mssp_kde_overlay.png
"""

import matplotlib
matplotlib.use('Agg')

FONT = 'Arial'

import matplotlib as mpl
mpl.rcParams['font.family'] = FONT
mpl.rcParams['font.size'] = 12
mpl.rcParams['axes.labelsize'] = 12
mpl.rcParams['xtick.labelsize'] = 12
mpl.rcParams['ytick.labelsize'] = 12
mpl.rcParams['legend.fontsize'] = 12
mpl.rcParams['text.color'] = 'black'
mpl.rcParams['axes.labelcolor'] = 'black'
mpl.rcParams['xtick.color'] = 'black'
mpl.rcParams['ytick.color'] = 'black'
mpl.rcParams['text.usetex'] = False
mpl.rcParams['mathtext.default'] = 'regular'

import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
from scipy.stats import gaussian_kde

# ── Palette (matching fig1/fig3) ──────────────────────────────────────────────
C_STOVER = '#F3C354'
C_POPLAR = '#A280B9'
C_SWITCH = '#79BF82'
C_GRID   = '#EEEEEE'

# ── Cases ─────────────────────────────────────────────────────────────────────
base = os.path.dirname(os.path.abspath(__file__))

CASES = [
    ('Corn stover', C_STOVER, os.path.join(base, 'corn_stover_solids_adjustment/Uncertainty_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_baseline.xlsx')),
    ('Poplar',      C_POPLAR, os.path.join(base, 'poplar_solids_adjustment_2/Uncertainty_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_baseline.xlsx')),
    ('Switchgrass', C_SWITCH, os.path.join(base, 'switchgrass_2/Uncertainty_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_baseline.xlsx')),
]

MSSP_COL = 'Minimum SAF selling price [USD/Gal]'
BW_METHOD = 'scott'
X_MIN, X_MAX = 0.0, 14.0

# ── Load MSSP samples ─────────────────────────────────────────────────────────
def load_mssp(path):
    df = pd.read_excel(path, header=1)   # row 1 is Feature names
    col = MSSP_COL
    if col not in df.columns:
        matches = [c for c in df.columns
                   if 'minimum saf' in c.lower() or 'mssp' in c.lower()]
        if not matches:
            raise KeyError(f"FSSP column not found in {os.path.basename(path)}")
        col = matches[0]
    return pd.to_numeric(df[col], errors='coerce').dropna().values

# ── Plot ──────────────────────────────────────────────────────────────────────
fig, ax = plt.subplots(figsize=(11.5, 8))
x_grid = np.linspace(X_MIN, X_MAX, 1000)

for label, color, path in CASES:
    samples = load_mssp(path)
    print(f"{label}: n={len(samples)}, median=${np.median(samples):.2f}, "
          f"5th–95th=[${np.percentile(samples,5):.2f}, ${np.percentile(samples,95):.2f}]")

    kde = gaussian_kde(samples, bw_method=BW_METHOD)
    y   = kde(x_grid)

    ax.plot(x_grid, y, color=color, linewidth=2.0,
            label=label, zorder=3)
    ax.fill_between(x_grid, y, color=color, alpha=0.12, zorder=2)

    med = np.median(samples)
    ax.axvline(med, color=color, linestyle=':', linewidth=1.4,
               alpha=0.85, zorder=4)

# ── Axes ──────────────────────────────────────────────────────────────────────
ax.set_xlabel('Minimum fuel selling price, dollars per gallon; 2024 cost year',
              labelpad=8)
ax.set_ylabel('Probability density', labelpad=8)
ax.set_xlim(X_MIN, X_MAX)
ax.set_ylim(bottom=0)

ax.xaxis.set_major_formatter(
    ticker.FuncFormatter(lambda v, _: f'${v:g}'))
ax.xaxis.set_major_locator(ticker.MultipleLocator(2))
ax.xaxis.set_minor_locator(ticker.MultipleLocator(1))

# ── Grid & spines ─────────────────────────────────────────────────────────────
ax.set_axisbelow(True)
ax.xaxis.grid(True, color=C_GRID, linewidth=0.8, zorder=0)
ax.xaxis.grid(True, which='minor', color=C_GRID, linewidth=0.4, zorder=0)
ax.yaxis.grid(False)
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)
ax.spines['left'].set_color('black')
ax.spines['left'].set_linewidth(1.0)
ax.spines['bottom'].set_color('black')
ax.spines['bottom'].set_linewidth(1.0)

# ── Legend ────────────────────────────────────────────────────────────────────
handles, labels = ax.get_legend_handles_labels()
ax.legend(handles, labels, frameon=True, loc='upper right',
          prop={'family': FONT, 'size': 11})

ax.annotate('dotted lines: median',
            xy=(0.98, 0.06), xycoords='axes fraction',
            ha='right', va='bottom', fontsize=10,
            color='#666666', style='italic')

plt.tight_layout()
plt.savefig('fig5_mssp_kde_overlay_new.png',
            dpi=500, bbox_inches='tight', facecolor='white')
print("Saved.")
