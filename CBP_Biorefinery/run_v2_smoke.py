#!/usr/bin/env python
"""
run_v2_smoke.py
===============
Smoke test for the v2 modules (cbp_reactor_v2 + gsa_saf_v2).

What it does
------------
1. Aliases the v2 modules into sys.modules so the canonical
   cbp_etj_biorefinery imports resolve to v2 — no source-file edits.
2. Builds the integrated CBP + ETJ biorefinery via the canonical
   build_integrated_biorefinery() function.
3. Confirms the R337 reactor instance comes from cbp_reactor_v2.
4. Runs a 10-sample LHS Monte Carlo via gsa_saf_v2.Run_simulation_SAF.
5. Prints summary stats and writes Excel workbooks to
   CBP_Biorefinery/Output/CBP_ETJ_v2/.

Runtime: ~3–5 minutes on a typical laptop.

Usage
-----
From the CBP_Biorefinery/ directory or any cwd:
    python run_v2_smoke.py
"""
import sys
import time
from pathlib import Path

# ─── Path bootstrap ────────────────────────────────────────────────────
# This script lives in CBP_Biorefinery/. cbp_etj_biorefinery.py lives in
# CBP_Biorefinery/Biorefinery grouped by feedstock choice/Cornstover/.
_HERE = Path(__file__).resolve().parent
_CBP_BIOREFINERY = _HERE
_CORN = _CBP_BIOREFINERY / "Biorefinery grouped by feedstock choice" / "Cornstover"
for p in (str(_CBP_BIOREFINERY), str(_CORN)):
    if p not in sys.path:
        sys.path.insert(0, p)

# ─── Alias v2 modules ──────────────────────────────────────────────────
# This makes the canonical `from cbp_reactor import ...` and
# `from gsa_saf import ...` imports inside CBP_Modified_Biorefinery.py
# and cbp_etj_biorefinery.py resolve to the v2 variants instead.
import cbp_reactor_v2 as _cbp_v2
sys.modules['cbp_reactor'] = _cbp_v2

import gsa_saf_v2 as _gsa_v2
sys.modules['gsa_saf'] = _gsa_v2

print(f"[{time.strftime('%H:%M:%S')}] cbp_reactor -> {sys.modules['cbp_reactor'].__name__}")
print(f"[{time.strftime('%H:%M:%S')}] gsa_saf     -> {sys.modules['gsa_saf'].__name__}")

# ─── Build the integrated biorefinery ──────────────────────────────────
t0 = time.time()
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
print(f"  SAF flow:       {SAF_stream.F_mass:.1f} kg/hr")
print(f"  R337 module:    {type(FE.unit.R337).__module__}")
print(f"  R337.Vol cap:   {FE.unit.R337.Vol} m³")

assert type(FE.unit.R337).__module__ == 'cbp_reactor_v2', (
    "R337 reactor did not pick up cbp_reactor_v2 — check sys.modules aliasing."
)

# ─── 10-sample LHS ─────────────────────────────────────────────────────
print(f"\n[{time.strftime('%H:%M:%S')}] [2/3] Construct_Model_At_Scales_SAF")
from gsa_saf_v2 import Construct_Model_At_Scales_SAF, Run_simulation_SAF

models = Construct_Model_At_Scales_SAF(
    [10], integrated_sys, FE, tea, baseline, feedstock_name='cornstover',
)
print(f"  Parameters:     {len(models[0].parameters)}")

print(f"\n[{time.strftime('%H:%M:%S')}] [3/3] Run_simulation_SAF (N=10)")
t2 = time.time()
sims = [Run_simulation_SAF(m, N_samples=10, rule='L', output_suffix='smoke10')
        for m in models]
t3 = time.time()
print(f"\n[{time.strftime('%H:%M:%S')}] LHS complete in {t3-t2:.1f}s")

# ─── Summary ───────────────────────────────────────────────────────────
df = sims[0][0].table
nan_count = df.isna().sum().sum()
total_cells = df.shape[0] * df.shape[1]
print(f"\n  Table shape:    {df.shape}")
print(f"  NaN cells:      {nan_count}/{total_cells} "
      f"({100*nan_count/total_cells:.2f}%)")

def _find(prefix):
    cands = [c for c in df.columns if prefix in str(c)]
    return cands[0] if cands else None

mssp_col = _find('SAF selling') or _find('MSSP')
irr_col  = _find('rate of return')
if mssp_col:
    s = df[mssp_col].dropna()
    print(f"  MSSP min/mean/max: "
          f"${s.min():.3f} / ${s.mean():.3f} / ${s.max():.3f} /gal")
if irr_col:
    s = df[irr_col].dropna()
    print(f"  IRR  min/mean/max: "
          f"{s.min()*100:.1f}% / {s.mean()*100:.1f}% / {s.max()*100:.1f}%")

print(f"\n  Output: {_CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_v2'}")
print(f"  Total runtime: {(time.time()-t0)/60:.1f} min")
print("\nSmoke test passed.")
