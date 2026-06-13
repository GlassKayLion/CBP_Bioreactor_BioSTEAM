import matplotlib
matplotlib.use('Agg')

FONT = 'Arial'   # metrically identical to Arial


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

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np

# ── Palette (from spec) ──────────────────────────────────────────────────────
C_BLUE   = '#F3C354'   # corn stover
C_TEAL   = '#A280B9'   # poplar
C_AMBER  = '#79BF82'   # switchgrass
C_GRAY   = '#888780'   # literature
C_GRID   = '#EEEEEE'

# ── Data ─────────────────────────────────────────────────────────────────────
# Each entry: (label, color, point_value, range_low, range_high)
# range_low/high = None for point estimates
entries = [
    ("Poplar,\npellet co-product ($180/Mg)",
     C_TEAL,  2.55, None, None),
    ("Poplar baseline",
     C_TEAL,  4.61, None, None),
    ("Corn stover baseline",
     C_BLUE,  5.52, None, None),
    ("Switchgrass baseline",
     C_AMBER, 6.45, None, None),
    ("Tao et al. 2017,\ncorn stover ETJ (MFSP)",
     C_GRAY,  5.37, None, None),
    ("Uddin et al. 2025,\ncorn stover EH+ETJ",
     C_GRAY,  5.63, None, None),
    ("Phillips et al. 2022, corn stover\nEH+ETJ, no co-products",
     C_GRAY,  6.35, None, None),
    ("Yao et al. 2017, switchgrass ATJ\n(5th–95th pct.)",
     C_GRAY,  None, 5.68, 9.40),
    ("Bianco et al. 2026, switchgrass ATJ\n(site range)",
     C_GRAY,  None, 7.91, 12.82),
]

# Reverse so lowest MSSP is at the top
entries = entries[::-1]

labels     = [e[0] for e in entries]
colors     = [e[1] for e in entries]
points     = [e[2] for e in entries]
range_low  = [e[3] for e in entries]
range_high = [e[4] for e in entries]

n = len(entries)

# ── Figure geometry ──────────────────────────────────────────────────────────
BAR_HEIGHT   = 0.45
MIN_SPACING  = 0.75          # minimum y-spacing between bar centres
y_positions  = np.arange(n) * MIN_SPACING

fig_height   = max(7.0, y_positions[-1] + 1.5)
fig, ax      = plt.subplots(figsize=(12, fig_height))

# ── Draw bars ────────────────────────────────────────────────────────────────
for i, (label, color, point, rlo, rhi) in enumerate(entries):
    y = y_positions[i]
    if point is not None:
        ax.barh(y, point, height=BAR_HEIGHT, color=color,
                linewidth=0, zorder=3)
        ax.text(point + 0.12, y, f'${point:.2f}',
                va='center', ha='left', fontsize=12,
                fontfamily=FONT, color='black')
    else:
        # range bar: semi-transparent fill, solid border
        width = rhi - rlo
        ax.barh(y, width, left=rlo, height=BAR_HEIGHT,
                color=color, linewidth=0, zorder=3)
        # end-cap ticks
        for xval in (rlo, rhi):
            ax.plot([xval, xval],
                    [y - BAR_HEIGHT * 0.5, y + BAR_HEIGHT * 0.5],
                    color="Black", linewidth=1.0, zorder=4)
        ax.text(rhi + 0.12, y,
                f'${rlo:.2f}–{rhi:.2f}',
                va='center', ha='left', fontsize=12,
                fontfamily=FONT, color='black')

# ── Dotted divider between "this work" and literature ────────────────────────
# "this work" entries (after reversal) are indices 5–8 (original 0–3)
# divider sits between index 4 and 5 in reversed list
divider_y = (y_positions[4] + y_positions[5]) / 2
ax.axhline(divider_y, color='#AAAAAA', linewidth=0.8,
           linestyle='-', zorder=2)

# ── Y-axis labels ─────────────────────────────────────────────────────────────
ax.set_yticks(y_positions)
ax.set_yticklabels(labels)

# ── X-axis ───────────────────────────────────────────────────────────────────
ax.set_xlim(0, 16)
ax.set_xlabel('Minimum fuel selling price, dollars per gallon; 2024 cost year', labelpad=8)
ax.xaxis.set_major_formatter(
    matplotlib.ticker.FuncFormatter(lambda x, _: f'${x:g}'))

# ── Grid & spines ─────────────────────────────────────────────────────────────
ax.set_axisbelow(True)
ax.xaxis.grid(False)
ax.yaxis.grid(False)
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)
ax.spines['left'].set_visible(True)
ax.spines['left'].set_color('black')
ax.spines['left'].set_linewidth(1.0)
ax.spines['bottom'].set_color('black')

# ── Legend ────────────────────────────────────────────────────────────────────
legend_handles = [
    mpatches.Patch(color=C_BLUE,  label='Corn stover (this work)'),
    mpatches.Patch(color=C_TEAL,  label='Poplar (this work)'),
    mpatches.Patch(color=C_AMBER, label='Switchgrass (this work)'),
    mpatches.Patch(color=C_GRAY,  label='Literature'),
]
ax.legend(handles=legend_handles, fontsize=12, frameon=True,
          loc='upper right', prop={'family': FONT, 'size': 12})

plt.tight_layout()
plt.savefig('fig1_mssp_benchmark.png',
            dpi=300, bbox_inches='tight', facecolor='white')
print("Saved.")
