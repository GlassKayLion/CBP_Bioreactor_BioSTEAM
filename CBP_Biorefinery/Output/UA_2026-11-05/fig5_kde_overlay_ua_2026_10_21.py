#!/usr/bin/env python3
"""
fig5_kde_overlay_ua_2026_10_21.py
---------------------------------
Adapted copy of Output/fig5_mssp_kde_overlay.py for the 2026-10-21 UA runs.
Unchanged: rc settings, KDE method (scipy gaussian_kde, Scott bandwidth),
median lines, styling, and how the Uncertainty_* workbook is read
(pd.read_excel(header=1), i.e. the Feature-name row the Visualization
functions write). Changed: two panels instead of one -- ethanol MESP
(2019 Kubis basis vs 2024) and SAF MSSP (configuration A vs B, 2024) --
an x-range taken from the data, and the output name. Reads ./<config>/.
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

# ── Palette (matching fig3_gsa_tornado_ua_2026_10_21.py) ─────────────────────
C_2019 = '#F3C354'
C_2024 = '#79BF82'
C_A    = '#A280B9'
C_B    = '#E07B5F'
C_GRID = '#EEEEEE'

base = os.path.dirname(os.path.abspath(__file__))
BW_METHOD = 'scott'

PANELS = [
    ('Ethanol MESP [USD/gal]', 'Minimum ethanol selling price, dollars per gallon',
     [('Ethanol, 2019 (Kubis basis)', C_2019, os.path.join(base, '2019_ethanol/Uncertainty_ethanol_only_kubis_2019_ethanol.xlsx')),
      ('Ethanol, 2024', C_2024, os.path.join(base, '2024_ethanol/Uncertainty_ethanol_only_kubis_2024_ethanol.xlsx'))]),
    ('Minimum SAF selling price [USD/Gal]', 'Minimum fuel selling price, dollars per gallon; 2024 cost year',
     [('SAF, configuration A', C_A, os.path.join(base, 'saf_A/Uncertainty_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_saf_A.xlsx')),
      ('SAF, configuration B', C_B, os.path.join(base, 'saf_B/Uncertainty_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_saf_B.xlsx'))]),
]


def load_metric(path, col):
    df = pd.read_excel(path, header=1)   # row 1 is Feature names
    if col not in df.columns:
        raise KeyError(f"{col!r} not found in {os.path.basename(path)}")
    return pd.to_numeric(df[col], errors='coerce').dropna().values


fig, axes = plt.subplots(1, 2, figsize=(20, 8))
for ax, (col, xlabel, cases) in zip(axes, PANELS):
    data = [(label, color, load_metric(path, col)) for label, color, path in cases if os.path.exists(path)]
    if not data:
        ax.set_visible(False)
        print(f'{col}: no workbooks found yet, panel skipped')
        continue
    allv = np.concatenate([d[2] for d in data])
    lo, hi = np.percentile(allv, 0.5), np.percentile(allv, 99.5)
    pad = 0.15 * (hi - lo)
    x_grid = np.linspace(lo - pad, hi + pad, 1000)
    for label, color, samples in data:
        print(f"{label}: n={len(samples)}, median=${np.median(samples):.2f}, "
              f"5th–95th=[${np.percentile(samples,5):.2f}, ${np.percentile(samples,95):.2f}]")
        kde = gaussian_kde(samples, bw_method=BW_METHOD)
        y = kde(x_grid)
        ax.plot(x_grid, y, color=color, linewidth=2.0, label=label, zorder=3)
        ax.fill_between(x_grid, y, color=color, alpha=0.12, zorder=2)
        ax.axvline(np.median(samples), color=color, linestyle=':', linewidth=1.4,
                   alpha=0.85, zorder=4)

    ax.set_xlabel(xlabel, labelpad=8)
    ax.set_ylabel('Probability density', labelpad=8)
    ax.set_xlim(x_grid[0], x_grid[-1])
    ax.set_ylim(bottom=0)
    ax.xaxis.set_major_formatter(ticker.FuncFormatter(lambda v, _: f'${v:g}'))

    ax.set_axisbelow(True)
    ax.xaxis.grid(True, color=C_GRID, linewidth=0.8, zorder=0)
    ax.yaxis.grid(False)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.spines['left'].set_color('black')
    ax.spines['left'].set_linewidth(1.0)
    ax.spines['bottom'].set_color('black')
    ax.spines['bottom'].set_linewidth(1.0)

    handles, labels = ax.get_legend_handles_labels()
    ax.legend(handles, labels, frameon=True, loc='upper right',
              prop={'family': FONT, 'size': 11})
    ax.annotate('dotted lines: median', xy=(0.98, 0.06), xycoords='axes fraction',
                ha='right', va='bottom', fontsize=10, color='#666666', style='italic')

plt.tight_layout()
plt.savefig(os.path.join(base, 'fig5_kde_overlay_ua_2026_10_21.png'),
            dpi=500, bbox_inches='tight', facecolor='white')
print("Saved.")
