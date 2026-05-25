#!/usr/bin/env python
"""
run_v2_local_sa.py
==================
One-at-a-time (OAT) local sensitivity analysis for the CBP + ETJ biorefinery,
focusing on:

  Focus parameters
  ----------------
  1. Hydrogen_In.price         — new in gsa_saf_v2 (H2 purchase cost)
  2. ethanol_product.price     — new in gsa_saf_v2 (co-product EtOH price)
  3. Disc mill scaling exponent n  — baseline 0.63 (six-tenths rule)

  Context parameters (same "wide" ±30% grid for comparison)
  ----------------------------------------------------------
  4. RD (renewable diesel) selling price
  5. RN (renewable naphtha) selling price
  6. Splitter_ETJ ethanol split fraction
  7. Glucan→Glucose solubilization conversion (X_Glucan, baseline 0.88)
  8. Xylan→Xylose  solubilization conversion  (X_Xylan,  baseline 0.88)
  9. Cornstover (feedstock) price

Each parameter is swept OAT at -30/-20/-10/-5/0/+5/+10/+20/+30% of its
baseline while all others are held fixed.  Primary metric: MSSP (USD/gal SAF).
IRR and payback period are also recorded.

Sensitivity metric
------------------
Normalized sensitivity coefficient (elasticity) using central difference:
    e = ( MSSP(+10%) - MSSP(-10%) ) / ( 2 * MSSP_0 ) / 0.10

This is dimensionless and comparable across parameters regardless of units.
e > 0 : MSSP rises when parameter rises (a cost driver)
e < 0 : MSSP falls when parameter rises (a revenue / yield driver)

Disc mill exponent note
-----------------------
The disc mill CAPEX scales as  C = C_ref * (F / F_ref)^n * (CEPCI / CE_ref).
At the baseline scale (F ≈ F_ref), sensitivity to n is inherently small because
(F/F_ref)^n ≈ 1 regardless of n.  The sweep still shows how MSSP would change
if n differed from the literature value of 0.63 at scales near the reference.

Outputs  →  Output/CBP_ETJ_v2/
-------------------------------
  LocalSA_CBP_ETJ_SAF_v2.xlsx    sweep tables + elasticity summary
  LocalSA_tornado_v2.png          tornado chart (sorted by |e at ±10%|)
  LocalSA_sweeps_v2.png           per-parameter MSSP vs. perturbation curves

Runtime:  ~8–14 min  (9 params × 9 points × ~10 s/eval)

Usage
-----
    python run_v2_local_sa.py        # from CBP_Biorefinery/ or any cwd
"""

import sys
import time
import warnings
import numpy as np
import pandas as pd
from pathlib import Path

# ── Path bootstrap ─────────────────────────────────────────────────────────
_HERE            = Path(__file__).resolve().parent
_CBP_BIOREFINERY = _HERE
_CORN = _CBP_BIOREFINERY / "Biorefinery grouped by feedstock choice" / "Cornstover"
for _p in (str(_CBP_BIOREFINERY), str(_CORN)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# ── Alias v2 modules ──────────────────────────────────────────────────────
import cbp_reactor_v2 as _cbp_v2
sys.modules['cbp_reactor'] = _cbp_v2

import gsa_saf_v2 as _gsa_v2
sys.modules['gsa_saf'] = _gsa_v2

print(f"cbp_reactor  -> {sys.modules['cbp_reactor'].__name__}")
print(f"gsa_saf      -> {sys.modules['gsa_saf'].__name__}")

# ── Build biorefinery (once) ───────────────────────────────────────────────
t0 = time.time()
print(f"\n[{time.strftime('%H:%M:%S')}] Building integrated biorefinery …")

from cbp_etj_biorefinery import build_integrated_biorefinery
result = build_integrated_biorefinery()

sys_int    = result['sys']
tea        = result['tea']
FE         = result['F']
baseline   = result['baseline']
SAF_stream = result['SAF_stream']
MSSP_0     = result['MSSP_gal']        # USD/gal at baseline

SAF_density_kggal = 0.755 * 3.78541   # kg/gal  (ASTM D7566 A5 midpoint)

print(f"[{time.strftime('%H:%M:%S')}] Build complete in {time.time()-t0:.0f} s")
print(f"  Baseline MSSP = ${MSSP_0:.4f}/gal SAF")
print(f"  TCI           = ${tea.TCI/1e6:.1f} MM")

assert type(FE.unit.R337).__module__ == 'cbp_reactor_v2', (
    "R337 did not pick up cbp_reactor_v2 — check sys.modules aliasing."
)

# ── Helper: evaluate at current system state ──────────────────────────────
def _eval():
    """Simulate and return (MSSP_gal, IRR, payback_yr).  NaN on failure."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            sys_int.simulate()
        mssp = tea.solve_price(FE.stream.SAF) * SAF_density_kggal
    except Exception:
        return float('nan'), float('nan'), float('nan')
    try:
        irr = tea.solve_IRR()
    except Exception:
        irr = float('nan')
    try:
        net = tea.sales - tea.AOC
        pbp = tea.TCI / net if net > 0 else float('nan')
    except Exception:
        pbp = float('nan')
    return mssp, irr, pbp


# ── OAT sweep ──────────────────────────────────────────────────────────────
PERTURB_PCTS = [-30, -20, -10, -5, 0, 5, 10, 20, 30]


def _sweep(label, setter, getter, perturb_pcts=PERTURB_PCTS,
           lo_clip=None, hi_clip=None):
    """
    Sweep one parameter OAT.

    setter(value) : sets the parameter to value
    getter()      : returns current (baseline) parameter value
    Returns list of result dicts.
    """
    base_val = getter()
    rows = []
    for pct in perturb_pcts:
        val = base_val * (1.0 + pct / 100.0)
        if lo_clip is not None:
            val = max(val, lo_clip)
        if hi_clip is not None:
            val = min(val, hi_clip)
        setter(val)
        mssp, irr, pbp = _eval()
        rows.append({
            'Parameter':        label,
            'Perturbation (%)': pct,
            'Value':            val,
            'Baseline value':   base_val,
            'MSSP ($/gal)':     mssp,
            'IRR':              irr,
            'Payback (yr)':     pbp,
        })
        tag = 'base' if pct == 0 else f'{pct:+d}%'
        print(f"  {label:<46s}  {tag:6s}  MSSP=${mssp:.3f}/gal")

    # Restore baseline and re-simulate so the next parameter starts clean
    setter(base_val)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        sys_int.simulate()
    return rows


# ── Helper: find Disc Mill CostItem through MRO ───────────────────────────
def _disc_mill_item():
    """Return the CostItem for 'Disc Mill' from R337's class hierarchy."""
    for cls in type(FE.unit.R337).__mro__:
        d = cls.__dict__.get('cost_items', {})
        if 'Disc Mill' in d:
            return d['Disc Mill']
    return None


# ── Run sweeps ─────────────────────────────────────────────────────────────
all_rows = []

# 1. Hydrogen_In price  (new in v2)
print(f"\n[{time.strftime('%H:%M:%S')}] 1/9  Hydrogen_In.price  (new in v2) …")
H2 = FE.stream.Hydrogen_In
all_rows += _sweep(
    'H2 price (USD/kg)',
    lambda v: setattr(H2, 'price', v),
    lambda:   H2.price,
    lo_clip=0.0,
)

# 2. Ethanol product price  (new in v2)
print(f"\n[{time.strftime('%H:%M:%S')}] 2/9  ethanol_product.price  (new in v2) …")
eth_prod = FE.stream.ethanol_product
all_rows += _sweep(
    'Ethanol product price (USD/kg)',
    lambda v: setattr(eth_prod, 'price', v),
    lambda:   eth_prod.price,
    lo_clip=0.0,
)

# 3. Disc mill scaling exponent n
print(f"\n[{time.strftime('%H:%M:%S')}] 3/9  Disc mill exponent n …")
dm = _disc_mill_item()
if dm is None:
    print("  WARNING: Disc Mill cost item not found — skipping exponent sweep.")
else:
    print(f"  Disc Mill CostItem found: n={dm.n}, S={dm.S:.2f} m3/hr, CE={dm.CE}")
    all_rows += _sweep(
        'Disc mill exponent n',
        lambda v: setattr(dm, 'n', v),
        lambda:   dm.n,
        lo_clip=0.30,   # physically unreasonable below ~0.3
        hi_clip=0.90,
    )

# 4. RD (renewable diesel) price
print(f"\n[{time.strftime('%H:%M:%S')}] 4/9  RD.price …")
RD = FE.stream.RD
all_rows += _sweep(
    'RD price (USD/kg)',
    lambda v: setattr(RD, 'price', v),
    lambda:   RD.price,
    lo_clip=0.0,
)

# 5. RN (renewable naphtha) price
print(f"\n[{time.strftime('%H:%M:%S')}] 5/9  RN.price …")
RN = FE.stream.RN
all_rows += _sweep(
    'RN price (USD/kg)',
    lambda v: setattr(RN, 'price', v),
    lambda:   RN.price,
    lo_clip=0.0,
)

# 6. Splitter_ETJ ethanol split fraction
# Follows gsa_saf_v2 convention: split[:] = scalar (uniform across all chemicals)
print(f"\n[{time.strftime('%H:%M:%S')}] 6/9  Splitter_ETJ split …")
splitter    = FE.unit.Splitter_ETJ
_etoh_idx   = splitter.chemicals.index('Ethanol')
_split_base = float(splitter.split[_etoh_idx])

def _set_split(v):
    splitter.split[:] = v

all_rows += _sweep(
    'Ethanol split to ETJ (fraction)',
    _set_split,
    lambda: float(splitter.split[_etoh_idx]),
    lo_clip=0.05,
    hi_clip=0.95,
)

# 7. Glucan→Glucose solubilization conversion (dominant sugar yield)
print(f"\n[{time.strftime('%H:%M:%S')}] 7/9  Glucan->Glucose solubilization X …")
glucan_rxn = next(
    r for r in FE.unit.R337.solubilization
    if r.reactant == 'Glucan'
    and 'Glucose' in str(r)
    and 'Oligomer' not in str(r)
    and 'HMF' not in str(r)
)
all_rows += _sweep(
    'Glucan->Glc solubilization X',
    lambda v: setattr(glucan_rxn, 'X', min(v, 0.999)),
    lambda:   glucan_rxn.X,
    lo_clip=0.0,
    hi_clip=0.999,
)

# 8. Xylan→Xylose solubilization conversion
print(f"\n[{time.strftime('%H:%M:%S')}] 8/9  Xylan->Xylose solubilization X …")
xylan_rxn = next(
    r for r in FE.unit.R337.solubilization
    if r.reactant == 'Xylan'
    and 'Xylose' in str(r)
    and 'Oligomer' not in str(r)
    and 'Furfural' not in str(r)
)
all_rows += _sweep(
    'Xylan->Xyl solubilization X',
    lambda v: setattr(xylan_rxn, 'X', min(v, 0.999)),
    lambda:   xylan_rxn.X,
    lo_clip=0.0,
    hi_clip=0.999,
)

# 9. Feedstock price
print(f"\n[{time.strftime('%H:%M:%S')}] 9/9  Cornstover price …")
feedstock = FE.stream.cornstover
all_rows += _sweep(
    'Cornstover price (USD/kg)',
    lambda v: setattr(feedstock, 'price', v),
    lambda:   feedstock.price,
    lo_clip=0.0,
)

print(f"\n[{time.strftime('%H:%M:%S')}] All sweeps done in {(time.time()-t0)/60:.1f} min")

# ── Elasticity table ───────────────────────────────────────────────────────
df_all = pd.DataFrame(all_rows)

def _elasticity(sub, delta_pct):
    """Symmetric finite-difference elasticity at ±delta_pct%."""
    r0 = sub[sub['Perturbation (%)'] ==  0          ]
    rp = sub[sub['Perturbation (%)'] ==  delta_pct  ]
    rm = sub[sub['Perturbation (%)'] == -delta_pct  ]
    if r0.empty or rp.empty or rm.empty:
        return np.nan
    m0 = r0['MSSP ($/gal)'].iat[0]
    mp = rp['MSSP ($/gal)'].iat[0]
    mm = rm['MSSP ($/gal)'].iat[0]
    if np.isnan(m0) or m0 == 0:
        return np.nan
    return (mp - mm) / (2.0 * m0) / (delta_pct / 100.0)

elast_rows = []
for p in df_all['Parameter'].unique():
    sub  = df_all[df_all['Parameter'] == p]
    r0   = sub[sub['Perturbation (%)'] == 0]
    mssp0     = r0['MSSP ($/gal)'].iat[0]  if not r0.empty else np.nan
    base_val  = r0['Baseline value'].iat[0] if not r0.empty else np.nan

    e10 = _elasticity(sub, 10)
    e30 = _elasticity(sub, 30)

    # Absolute MSSP swing across the full ±30% window
    rp30 = sub[sub['Perturbation (%)'] ==  30]
    rm30 = sub[sub['Perturbation (%)'] == -30]
    swing30 = (rp30['MSSP ($/gal)'].iat[0] - rm30['MSSP ($/gal)'].iat[0]
               if not rp30.empty and not rm30.empty else np.nan)

    elast_rows.append({
        'Parameter':                   p,
        'Baseline value':              base_val,
        'Baseline MSSP ($/gal)':       mssp0,
        'Elasticity at +/-10%':        e10,
        'Elasticity at +/-30%':        e30,
        'MSSP at -30% ($/gal)':        rm30['MSSP ($/gal)'].iat[0] if not rm30.empty else np.nan,
        'MSSP at +30% ($/gal)':        rp30['MSSP ($/gal)'].iat[0] if not rp30.empty else np.nan,
        'MSSP swing +/-30% ($/gal)':   swing30,
    })

df_elast = (pd.DataFrame(elast_rows)
              .sort_values('Elasticity at +/-10%', key=abs, ascending=False)
              .reset_index(drop=True))

# ── Save Excel ─────────────────────────────────────────────────────────────
_OUT = _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_v2'
_OUT.mkdir(parents=True, exist_ok=True)
xl_path = _OUT / 'LocalSA_CBP_ETJ_SAF_v2.xlsx'

with pd.ExcelWriter(str(xl_path)) as writer:
    df_elast.to_excel(writer, sheet_name='Elasticity', index=False)
    df_all.to_excel(writer, sheet_name='All sweeps', index=False)
    for p in df_all['Parameter'].unique():
        sub = df_all[df_all['Parameter'] == p].copy()
        # Sheet name: strip special chars, cap at 31 chars (Excel limit)
        sheet = (p.replace('/', '-')
                  .replace('(', '').replace(')', '')
                  .replace('>', '-').replace('<', '-')
                  .strip()[:31])
        sub.to_excel(writer, sheet_name=sheet, index=False)

print(f"\nExcel saved  ->  {xl_path}")

# ── Plots ──────────────────────────────────────────────────────────────────
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

FOCUS = {
    'H2 price (USD/kg)',
    'Ethanol product price (USD/kg)',
    'Disc mill exponent n',
}
FOCUS_COLOR   = '#d73027'
CONTEXT_COLOR = '#4575b4'
DISC_COLOR    = '#756bb1'

param_color = {
    'H2 price (USD/kg)':              '#d73027',
    'Ethanol product price (USD/kg)': '#fc8d59',
    'Disc mill exponent n':           '#756bb1',
    'RD price (USD/kg)':              '#4575b4',
    'RN price (USD/kg)':              '#74add1',
    'Ethanol split to ETJ (fraction)':'#313695',
    'Glucan->Glc solubilization X':   '#1a9850',
    'Xylan->Xyl solubilization X':    '#66bd63',
    'Cornstover price (USD/kg)':      '#8c510a',
}

# ── 1. Tornado chart ───────────────────────────────────────────────────────
fig, ax = plt.subplots(figsize=(9, 5.5))

df_tor = (df_elast.dropna(subset=['Elasticity at +/-10%'])
                  .sort_values('Elasticity at +/-10%', key=abs))

colors = [FOCUS_COLOR if p in FOCUS else CONTEXT_COLOR for p in df_tor['Parameter']]
colors = [DISC_COLOR if p == 'Disc mill exponent n' else c
          for p, c in zip(df_tor['Parameter'], colors)]

bars = ax.barh(df_tor['Parameter'], df_tor['Elasticity at +/-10%'],
               color=colors, edgecolor='white', height=0.65)

ax.axvline(0, color='black', linewidth=0.8)

for bar, label in zip(bars, df_tor['Parameter']):
    e = bar.get_width()
    if abs(e) < 1e-9:
        continue
    x_ann = e + (0.01 if e >= 0 else -0.01)
    ha     = 'left' if e >= 0 else 'right'
    if label in FOCUS:
        tag = ' [new]' if label != 'Disc mill exponent n' else ' [exponent]'
        ax.annotate(f'{e:+.3f}{tag}',
                    xy=(e, bar.get_y() + bar.get_height() / 2),
                    xytext=(x_ann, bar.get_y() + bar.get_height() / 2),
                    fontsize=7, va='center', ha=ha,
                    color=param_color.get(label, FOCUS_COLOR))

ax.set_xlabel(
    'Normalized sensitivity (elasticity)\n'
    'e = [MSSP(+10%) - MSSP(-10%)] / (2 * MSSP_0) / 0.10',
    fontsize=9,
)
ax.set_title(
    'Local OAT Sensitivity — MSSP response to +/-10% parameter perturbation\n'
    'CBP + ETJ Biorefinery  (2024 USD, v2 modules)',
    fontsize=10,
)
ax.tick_params(axis='y', labelsize=8)

legend_patches = [
    mpatches.Patch(color=FOCUS_COLOR,   label='New parameters (H2, EtOH price)'),
    mpatches.Patch(color=DISC_COLOR,    label='Disc mill exponent'),
    mpatches.Patch(color=CONTEXT_COLOR, label='Context parameters'),
]
ax.legend(handles=legend_patches, fontsize=8, loc='lower right')

plt.tight_layout()
fig.savefig(str(_OUT / 'LocalSA_tornado_v2.png'), dpi=150, bbox_inches='tight')
plt.close(fig)
print(f"Tornado chart  ->  {_OUT / 'LocalSA_tornado_v2.png'}")

# ── 2. Per-parameter sweep curves  (3×3 grid) ─────────────────────────────
params_ordered = list(df_all['Parameter'].unique())
ncols = 3
nrows = (len(params_ordered) + ncols - 1) // ncols

fig2, axes = plt.subplots(nrows, ncols, figsize=(14, 4.2 * nrows))
axes_flat  = axes.flatten()

for i, p in enumerate(params_ordered):
    ax2   = axes_flat[i]
    sub   = df_all[df_all['Parameter'] == p].sort_values('Perturbation (%)')
    color = param_color.get(p, CONTEXT_COLOR)

    ax2.plot(sub['Perturbation (%)'], sub['MSSP ($/gal)'],
             marker='o', linewidth=1.8, color=color, markersize=4)
    ax2.axvline(0,       color='grey', linewidth=0.7, linestyle='--')
    ax2.axhline(MSSP_0,  color='grey', linewidth=0.7, linestyle=':')

    # Annotate baseline MSSP
    ax2.annotate(f'  base={MSSP_0:.2f}',
                 xy=(0, MSSP_0), fontsize=6, color='grey', va='bottom')

    ax2.set_xlabel('Perturbation (%)', fontsize=8)
    ax2.set_ylabel('MSSP ($/gal)',     fontsize=8)
    ax2.set_title(p,                   fontsize=8.5)
    ax2.tick_params(labelsize=7)

    if p in FOCUS:
        for spine in ax2.spines.values():
            spine.set_edgecolor(color)
            spine.set_linewidth(1.5)

for j in range(len(params_ordered), len(axes_flat)):
    axes_flat[j].set_visible(False)

fig2.suptitle(
    'OAT Local Sensitivity — MSSP sweep curves\n'
    'CBP + ETJ Biorefinery  (2024 USD, v2 modules)\n'
    'Highlighted borders = focus parameters',
    fontsize=10, y=1.01,
)
plt.tight_layout()
fig2.savefig(str(_OUT / 'LocalSA_sweeps_v2.png'), dpi=150, bbox_inches='tight')
plt.close(fig2)
print(f"Sweep curves   ->  {_OUT / 'LocalSA_sweeps_v2.png'}")

# ── Console summary ────────────────────────────────────────────────────────
print(f"\n{'─'*72}")
print(f"  LOCAL SENSITIVITY SUMMARY  (baseline MSSP = ${MSSP_0:.3f}/gal SAF)")
print(f"{'─'*72}")
print(f"  {'Parameter':<46}  {'e(+/-10%)':>9}  {'e(+/-30%)':>9}  {'Swing+/-30%':>13}")
print(f"  {'':─<46}  {'':─>9}  {'':─>9}  {'':─>13}")

for _, row in df_elast.iterrows():
    p    = row['Parameter']
    e10  = row['Elasticity at +/-10%']
    e30  = row['Elasticity at +/-30%']
    sw30 = row['MSSP swing +/-30% ($/gal)']
    e10s  = f'{e10:+.3f}' if not np.isnan(e10)  else '    n/a'
    e30s  = f'{e30:+.3f}' if not np.isnan(e30)  else '    n/a'
    sw30s = f'${sw30:+.2f}/gal' if not np.isnan(sw30) else '         n/a'
    star  = '  [NEW]' if p in {'H2 price (USD/kg)', 'Ethanol product price (USD/kg)'} \
            else ('  [exp]' if p == 'Disc mill exponent n' else '')
    print(f"  {p:<46}  {e10s:>9}  {e30s:>9}  {sw30s:>13}{star}")

print(f"{'─'*72}")
print(f"  [NEW]  = newly added in gsa_saf_v2 (not in canonical gsa_saf.py)")
print(f"  [exp]  = disc mill CAPEX scaling exponent (literature value 0.63)")
print(f"  e > 0  : MSSP rises when parameter rises  (cost driver)")
print(f"  e < 0  : MSSP falls when parameter rises  (revenue / yield driver)")
print(f"\n  Total runtime : {(time.time()-t0)/60:.1f} min")
print(f"  Outputs       : {_OUT}/")
