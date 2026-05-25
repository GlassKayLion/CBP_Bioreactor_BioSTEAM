#!/usr/bin/env python
"""
run_v2_lhs.py
=============
Latin Hypercube Monte Carlo uncertainty analysis for the integrated CBP +
ETJ biorefinery, using cbp_reactor_v2 + gsa_saf_v2 (wider ranges and the
two new isolated parameters: Hydrogen_In price, ethanol product price).

What it does
------------
1. Aliases v2 modules into sys.modules so no source-file edits are needed.
2. Builds the integrated biorefinery via build_integrated_biorefinery().
3. Constructs the GSA model at scale=10 (= 1× baseline cornstover throughput).
4. Runs an N-sample LHS Monte Carlo through Run_simulation_SAF.
5. Reports min / P5 / median / P95 / max / mean for MSSP, IRR, payback,
   SAF production, and ethanol co-product.
6. Writes Excel workbooks to CBP_Biorefinery/Output/CBP_ETJ_v2/.

Runtime
-------
~10 min for N=2000 (canonical 2× faster than N=10000 the source uses).
Scales roughly linearly with N.

Usage
-----
From any cwd:
    python run_v2_lhs.py             # N=2000 (default)
    python run_v2_lhs.py 5000        # N=5000
    python run_v2_lhs.py 10000 v2_full  # custom suffix on output filename
"""
import sys
import time
from pathlib import Path

# ─── CLI args ──────────────────────────────────────────────────────────
N_SAMPLES = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
OUTPUT_SUFFIX = sys.argv[2] if len(sys.argv) > 2 else f'lhs{N_SAMPLES}'

# ─── Path bootstrap ────────────────────────────────────────────────────
_HERE = Path(__file__).resolve().parent
_CBP_BIOREFINERY = _HERE
_CORN = _CBP_BIOREFINERY / "Biorefinery grouped by feedstock choice" / "Cornstover"
for p in (str(_CBP_BIOREFINERY), str(_CORN)):
    if p not in sys.path:
        sys.path.insert(0, p)

# ─── Alias v2 modules ──────────────────────────────────────────────────
import cbp_reactor_v2 as _cbp_v2
sys.modules['cbp_reactor'] = _cbp_v2

import gsa_saf_v2 as _gsa_v2
sys.modules['gsa_saf'] = _gsa_v2

t0 = time.time()
print(f"[{time.strftime('%H:%M:%S')}] cbp_reactor -> {sys.modules['cbp_reactor'].__name__}")
print(f"[{time.strftime('%H:%M:%S')}] gsa_saf     -> {sys.modules['gsa_saf'].__name__}")
print(f"[{time.strftime('%H:%M:%S')}] N_samples   = {N_SAMPLES}")

# ─── Build ─────────────────────────────────────────────────────────────
print(f"\n[{time.strftime('%H:%M:%S')}] [1/3] build_integrated_biorefinery()")
from cbp_etj_biorefinery import build_integrated_biorefinery
result = build_integrated_biorefinery()
integrated_sys = result['sys']
tea            = result['tea']
FE             = result['F']
baseline       = result['baseline']
SAF_stream     = result['SAF_stream']
MSSP_gal       = result['MSSP_gal']

t1 = time.time()
print(f"[{time.strftime('%H:%M:%S')}] build complete in {t1-t0:.1f}s")
print(f"  Baseline MSSP:  ${MSSP_gal:.3f}/gal SAF")
print(f"  TCI:            ${tea.TCI/1e6:.1f} MM")
print(f"  R337 module:    {type(FE.unit.R337).__module__}")

assert type(FE.unit.R337).__module__ == 'cbp_reactor_v2', (
    "R337 reactor did not pick up cbp_reactor_v2 — check sys.modules aliasing."
)

# ─── GSA model ─────────────────────────────────────────────────────────
print(f"\n[{time.strftime('%H:%M:%S')}] [2/3] Construct_Model_At_Scales_SAF")
from gsa_saf_v2 import Construct_Model_At_Scales_SAF, Run_simulation_SAF

models = Construct_Model_At_Scales_SAF(
    [10], integrated_sys, FE, tea, baseline, feedstock_name='cornstover',
)
print(f"  Parameters:     {len(models[0].parameters)}")

# ─── LHS run ───────────────────────────────────────────────────────────
print(f"\n[{time.strftime('%H:%M:%S')}] [3/3] Run_simulation_SAF (N={N_SAMPLES})")
t2 = time.time()
sims = [Run_simulation_SAF(m, N_samples=N_SAMPLES, rule='L',
                            output_suffix=OUTPUT_SUFFIX)
        for m in models]
t3 = time.time()
print(f"\n[{time.strftime('%H:%M:%S')}] LHS complete in {(t3-t2)/60:.1f} min")
print(f"[{time.strftime('%H:%M:%S')}] total elapsed:   {(t3-t0)/60:.1f} min")

# ─── Summary ───────────────────────────────────────────────────────────
import numpy as np

df = sims[0][0].table
nan_count = df.isna().sum().sum()
total_cells = df.shape[0] * df.shape[1]
print(f"\n  Table shape:    {df.shape}")
print(f"  NaN cells:      {nan_count}/{total_cells} "
      f"({100*nan_count/total_cells:.2f}%)")

def _summarize(col, label, fmt='{:.3f}', units=''):
    s = df[col].dropna()
    if len(s) == 0:
        print(f"  {label:<28s}  [all NaN]")
        return
    p = np.percentile(s.values, [5, 50, 95])
    print(f"  {label:<28s}  "
          f"min={fmt.format(s.min())}{units}  "
          f"P5={fmt.format(p[0])}{units}  "
          f"P50={fmt.format(p[1])}{units}  "
          f"P95={fmt.format(p[2])}{units}  "
          f"max={fmt.format(s.max())}{units}  "
          f"mean={fmt.format(s.mean())}{units}")

def _find(prefix):
    cands = [c for c in df.columns if prefix in str(c)]
    return cands[0] if cands else None

mssp_col = _find('SAF selling') or _find('MSSP')
irr_col  = _find('rate of return')
pbp_col  = _find('Payback period')
sp_col   = _find('SAF production')
ec_col   = _find('Ethanol co-product')

print("\n── Output distributions ──")
if mssp_col: _summarize(mssp_col, 'MSSP',           '${:.3f}', '/gal')
if irr_col:  _summarize(irr_col,  'IRR',            '{:.1%}',  '')
if pbp_col:  _summarize(pbp_col,  'Payback period', '{:.2f}',  ' yr')
if sp_col:   _summarize(sp_col,   'SAF production', '{:.2f}',  ' MGY')
if ec_col:   _summarize(ec_col,   'Ethanol co-prod','{:.2f}',  ' MGY')

print(f"\n  Output: {_CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_v2'}/"
      f"Uncertainty_CBP_ETJ_SAF_v2_{OUTPUT_SUFFIX}.xlsx")
print(f"  Run complete in {(time.time()-t0)/60:.1f} min total.")
