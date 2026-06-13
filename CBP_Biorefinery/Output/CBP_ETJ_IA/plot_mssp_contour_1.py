"""
plot_mssp_contour.py
====================
Contour plot of MSSP [USD/gal SAF] as a function of ethanol split fraction
and ethanol co-product price, from the LSA sweep grid.

Input:  Ethanol_split_price_sweep_CBP_ETJ_SAF_cornstover_IA.xlsx
Output: MSSP_contour_CBP_ETJ_SAF_cornstover_IA.png

Usage:
    python plot_mssp_contour.py                        # auto-finds input alongside script
    python plot_mssp_contour.py sweep.xlsx             # explicit input
    python plot_mssp_contour.py sweep.xlsx out.png     # explicit input + output

Contour lines drawn at:
  $2.50/gal  — fossil jet fuel parity (cost-competitive threshold)
  $3.50/gal  — blended / near-parity threshold
  $5.00/gal  — approximate current SAF market price
  $6.55/gal  — corrected GSA median MSSP (reference line)

Note on split fraction convention:
  Splitter_ETJ.split = fraction to outs[0] = ethanol_product (sold as co-product).
  The remainder (1 - split) goes to outs[1] = atj_feed (ETJ pathway → SAF).
  So high split = more ethanol sold, less SAF produced.

MSSP clipped to [-10, 20] $/gal for display — extreme negatives at high
split + high ethanol price are a mathematical artifact (co-product revenue
exceeds all costs) and distort the colour scale.
"""

import sys
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
from matplotlib.colors import TwoSlopeNorm


# ---------------------------------------------------------------------------
# Parameters — edit these to adjust the plot
# ---------------------------------------------------------------------------
CLIP_LOW             = -10.0  # $/gal display floor
CLIP_HIGH            =  20.0  # $/gal display ceiling
COMPETITIVE_THRESHOLD =  3.50  # $/gal — colourmap vcenter + bold contour
CONTOUR_LEVELS = {
    2.50: dict(colors='white',   linewidths=1.2, linestyles='--',
               label='$2.50  fossil jet parity'),
    3.50: dict(colors='white',   linewidths=2.2, linestyles='-',
               label='$3.50  blended threshold'),
    5.00: dict(colors='#dddddd', linewidths=1.2, linestyles='--',
               label='$5.00  SAF market ~2025'),
    6.55: dict(colors='#bbbbbb', linewidths=1.0, linestyles=':',
               label='$6.55  GSA median'),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def locate_input():
    if len(sys.argv) > 1 and Path(sys.argv[1]).exists():
        return Path(sys.argv[1])
    here = Path(__file__).resolve().parent
    candidates = [
        here / 'Ethanol_split_price_sweep_CBP_ETJ_SAF_cornstover_IA.xlsx',
        here / 'Output' / 'CBP_ETJ_IA' / 'Ethanol_split_price_sweep_CBP_ETJ_SAF_cornstover_IA.xlsx',
    ]
    for c in candidates:
        if c.exists():
            return c
    raise FileNotFoundError(
        "Cannot find Ethanol_split_price_sweep_CBP_ETJ_SAF_cornstover_IA.xlsx. "
        "Place it alongside this script or pass the path as an argument."
    )


def load_grid(path):
    df = pd.read_excel(path)
    # Drop index column if present
    if len(df.columns) == 4:
        df = df.iloc[:, 1:]
    df.columns = ['split', 'eth_price', 'mssp']
    grid = df.pivot(index='eth_price', columns='split', values='mssp')
    X = grid.columns.values   # split fractions
    Y = grid.index.values     # ethanol prices
    Z = grid.values           # MSSP, shape (n_price, n_split)
    return X, Y, Z


def make_plot(X, Y, Z, output_path):
    Z_clipped = np.clip(Z, CLIP_LOW, CLIP_HIGH)
    n_clipped = int(np.sum((Z < CLIP_LOW) | (Z > CLIP_HIGH)))
    print(f"  Clipped {n_clipped} / {Z.size} cells outside [{CLIP_LOW}, {CLIP_HIGH}] $/gal")

    norm = TwoSlopeNorm(vmin=CLIP_LOW, vcenter=COMPETITIVE_THRESHOLD, vmax=CLIP_HIGH)
    cmap = plt.cm.RdYlGn_r

    fig, ax = plt.subplots(figsize=(9, 6.5))

    # Filled contour
    cf = ax.contourf(X, Y, Z_clipped, levels=60, cmap=cmap, norm=norm)

    # Colourbar
    cbar = fig.colorbar(cf, ax=ax, pad=0.02, fraction=0.046)
    cbar.set_label('MSSP [USD/gal SAF]', fontsize=11)
    cbar.ax.yaxis.set_major_formatter(mticker.FormatStrFormatter('$%.0f'))

    # Contour lines
    for level, style in CONTOUR_LEVELS.items():
        label = style.pop('label')
        try:
            cs = ax.contour(X, Y, Z, levels=[level], **style)
            ax.clabel(cs, fmt={level: label}, fontsize=8, inline=True, inline_spacing=4)
        except Exception:
            pass
        style['label'] = label  # restore

    # Bottom x-axis: fraction sold as co-product
    ax.set_xlabel(
        'Ethanol split fraction\n'
        '(fraction of recovered ethanol sold as co-product; remainder \u2192 ETJ feed)',
        fontsize=10
    )
    ax.xaxis.set_major_formatter(mticker.PercentFormatter(xmax=1.0, decimals=0))

    # Top x-axis: fraction to ETJ (mirrored)
    ax2 = ax.twiny()
    ax2.set_xlim(ax.get_xlim())
    ax2.xaxis.set_major_formatter(
        mticker.FuncFormatter(lambda x, _: f'{(1-x)*100:.0f}%')
    )
    ax2.set_xlabel('Fraction of ethanol \u2192 ETJ feed', fontsize=9, color='gray')
    ax2.tick_params(axis='x', colors='gray', labelsize=8)

    ax.set_ylabel('Ethanol co-product price [USD/gal]', fontsize=11)
    ax.set_title(
        'MSSP Sensitivity \u2014 Ethanol Split Fraction vs. Ethanol Price\n'
        'CBP+ETJ Biorefinery, Cornstover IA, 100% scale',
        fontsize=12, fontweight='bold'
    )
    ax.yaxis.set_major_formatter(mticker.FormatStrFormatter('$%.2f'))
    ax.set_xlim(X.min(), X.max())
    ax.set_ylim(Y.min(), Y.max())

    # GSA bounds box
    for xv in [0.10, 0.90]:
        ax.axvline(x=xv, color='white', linewidth=0.8, linestyle=':', alpha=0.6)
    for yv in [1.50, 5.277]:
        ax.axhline(y=yv, color='white', linewidth=0.8, linestyle=':', alpha=0.6)
    ax.text(0.103, 1.52, 'GSA bounds', color='white', fontsize=7,
            alpha=0.8, va='bottom', ha='left')

    # Clipping note
    ax.text(
        0.99, 0.01,
        f'Colour clipped to [{CLIP_LOW:.0f}, {CLIP_HIGH:.0f}] $/gal\n'
        'Extreme negatives at high split + high eth. price\n'
        'are mathematical artifacts (co-product revenue > costs)',
        transform=ax.transAxes, fontsize=7, color='white',
        ha='right', va='bottom', alpha=0.75,
        bbox=dict(boxstyle='round,pad=0.3', facecolor='black',
                  alpha=0.3, edgecolor='none')
    )

    plt.tight_layout()
    plt.savefig(output_path, dpi=180, bbox_inches='tight')
    print(f"\nSaved \u2192 {output_path}")
    plt.show()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == '__main__':
    input_file = locate_input()
    output_file = (
        Path(sys.argv[2]) if len(sys.argv) > 2
        else input_file.parent / 'MSSP_contour_CBP_ETJ_SAF_cornstover_IA.png'
    )

    print(f"Loading {input_file.name} ...")
    X, Y, Z = load_grid(input_file)
    print(f"  Grid: {len(X)} split \u00d7 {len(Y)} price points")
    print(f"  MSSP raw range: {Z.min():.2f} to {Z.max():.2f} $/gal")

    make_plot(X, Y, Z, output_file)
