#!/usr/bin/env python3
"""
fig2_mssp_decomposition.py
--------------------------
Stacked-bar MFSP cost decomposition across three feedstock baselines.
Reads directly from the MFSP_Breakdown_*.xlsx files co-located with this script.

Positive cost components stack upward from zero; credits (utilities net,
co-product) stack downward. A horizontal rule on each bar marks the net MSSP,
with its value labelled in white just below the rule.

Output: fig2_mssp_decomposition.png
"""

import os
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')

FONT = 'Arial'

import matplotlib as mpl
mpl.rcParams['font.family'] = FONT
mpl.rcParams['font.size'] = 13
mpl.rcParams['axes.labelsize'] = 14
mpl.rcParams['xtick.labelsize'] = 14
mpl.rcParams['ytick.labelsize'] = 13
mpl.rcParams['legend.fontsize'] = 13
mpl.rcParams['text.color'] = 'black'
mpl.rcParams['axes.labelcolor'] = 'black'
mpl.rcParams['xtick.color'] = 'black'
mpl.rcParams['ytick.color'] = 'black'
mpl.rcParams['text.usetex'] = False
mpl.rcParams['mathtext.default'] = 'regular'

import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
import matplotlib.patheffects as pe

# Gap (in $/gal) between the net MFSP line and the top of its value label,
# placed just below the line. The label is white; a thin dark outline keeps it
# legible on the light grey bands the line can fall on. Set OUTLINE = None for
# pure white with no outline.
LABEL_DIST_BELOW_LINE = 0.12
OUTLINE = '#33332F'

# Palette extracted from the reference figure. Feedstock, co-product and fixed
# operating costs reuse the corn stover / poplar / switchgrass feedstock palette.
COLORS = {
    'Feedstock':                '#F3C354',
    'Other variable op. costs': '#E08B3A',
    'Utilities (net)':          '#60C2CF',
    'Co-product credits':       '#A280B9',
    'Fixed operating costs':    '#79BF82',
    'Depreciation':             '#888880',
    'Interest':                 '#B5B2A9',
    'Taxes':                    '#D3D0C7',
    'Avg. return on investment':'#4A4A48',
}

# Legend / stacking order. Keys are the component labels used on the plot;
# the value is how the row is named in the breakdown spreadsheets.
COMPONENTS = [
    ('Feedstock',                 'Feedstock'),
    ('Other variable op. costs',  'Other variable op. costs'),
    ('Utilities (net)',           'Utilities (net)'),
    ('Co-product credits',        'Co-product credits'),
    ('Fixed operating costs',     'Fixed operating costs'),
    ('Depreciation',              'Depreciation'),
    ('Interest',                  'Interest'),
    ('Taxes',                     'Taxes'),
    ('Avg. return on investment', 'Avg return on investment'),
]
MSSP_KEY = 'MSSP'
VALUE_COL = '$/gal'

# Feedstocks: (display name, breakdown file)
base = os.path.dirname(os.path.abspath(__file__))
FEEDSTOCKS = [
    ('Corn stover', os.path.join(base, 'corn_stover_solids_adjustment/MFSP_Breakdown_CBP_ETJ_past_corn_stover.xlsx')),
    ('Poplar',      os.path.join(base, 'poplar_solids_adjustment_2/MFSP_Breakdown_CBP_ETJ_past_poplar.xlsx')),
    ('Switchgrass', os.path.join(base, 'switchgrass_2/MFSP_Breakdown_CBP_ETJ_past_switchgrass.xlsx')),
]

# Load $/gal values keyed by component, per feedstock.
data = {}
mssp = {}
for name, path in FEEDSTOCKS:
    s = pd.read_excel(path).set_index('Component')[VALUE_COL]
    data[name] = {plot_key: float(s[xlsx_key]) for plot_key, xlsx_key in COMPONENTS}
    mssp[name] = float(s[MSSP_KEY])

names = [n for n, _ in FEEDSTOCKS]
x = np.arange(len(names))
WIDTH = 0.62

fig, ax = plt.subplots(figsize=(12, 9))

# Stack: positive components accumulate above zero, negative below zero.
pos_bottom = np.zeros(len(names))
neg_bottom = np.zeros(len(names))
for plot_key, _ in COMPONENTS:
    vals = np.array([data[n][plot_key] for n in names])
    bottoms = np.where(vals >= 0, pos_bottom, neg_bottom)
    ax.bar(x, vals, WIDTH, bottom=bottoms,
           color=COLORS[plot_key], label=plot_key, linewidth=0, zorder=3)
    pos_bottom = np.where(vals >= 0, pos_bottom + vals, pos_bottom)
    neg_bottom = np.where(vals < 0,  neg_bottom + vals, neg_bottom)

bar_tops = pos_bottom.copy()

# Net MSSP rule on each bar, with its value labelled in white just below the rule.
label_effects = [pe.withStroke(linewidth=2.2, foreground=OUTLINE)] if OUTLINE else None
for i, (xi, n) in enumerate(zip(x, names)):
    m = mssp[n]
    ax.plot([xi - WIDTH / 2, xi + WIDTH / 2], [m, m],
            color='black', linewidth=2.2, zorder=6, solid_capstyle='butt')
    ax.text(xi, m - LABEL_DIST_BELOW_LINE, f'${m:.2f}', ha='center', va='top',
            fontsize=14, color='white', zorder=7, path_effects=label_effects)

# Zero line.
ax.axhline(0, color='black', linewidth=1.4, zorder=5)

# Axes.
ax.set_ylabel('MFSP ($/gal)', labelpad=8)
ax.set_xticks(x)
ax.set_xticklabels(names)
ax.set_xlim(-0.6, len(names) - 0.4)

ymax = bar_tops.max()
ymin = neg_bottom.min()
ax.set_ylim(np.floor(ymin) - 0.5, np.ceil(ymax) + 0.7)
ax.yaxis.set_major_locator(ticker.MultipleLocator(1))
ax.yaxis.set_major_formatter(
    ticker.FuncFormatter(lambda v, _: f'${v:.0f}' if v >= 0 else f'-${abs(v):.0f}'))

# Grid and spines.
ax.set_axisbelow(True)
ax.yaxis.grid(True, color='#EEEEEE', linewidth=0.8, zorder=0)
ax.xaxis.grid(False)
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)
ax.spines['left'].set_color('black')
ax.spines['left'].set_linewidth(1.0)
ax.spines['bottom'].set_color('black')
ax.spines['bottom'].set_linewidth(1.0)

# Legend in component order, outside the plot on the right.
handles, labels = ax.get_legend_handles_labels()
ax.legend(handles, labels, loc='upper left', bbox_to_anchor=(1.01, 1.0),
          frameon=True, prop={'family': FONT, 'size': 13})

plt.tight_layout()
plt.savefig('fig2_mssp_decomposition.png', dpi=300,
            bbox_inches='tight', facecolor='white')
print('Saved fig2_mssp_decomposition.png')
for n in names:
    print(f'  {n}: MSSP ${mssp[n]:.2f}/gal')
