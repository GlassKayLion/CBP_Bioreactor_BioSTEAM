#!/usr/bin/env python
"""
run_v2_morris.py
================
Morris One-At-A-Time (OAT) elementary effects screening for the
integrated CBP + ETJ biorefinery, using cbp_reactor_v2 + gsa_saf_v2.

What it does
------------
1. Aliases v2 modules into sys.modules (no source-file edits).
2. Builds the integrated biorefinery.
3. Runs LHS first to get a stable model + problem dict (Morris needs the
   GSA problem dict that LHS produces). Uses a small N for this.
4. Runs Morris OAT screening with the requested number of trajectories.
   Each trajectory = (k+1) evaluations where k = number of parameters
   (~190). So 30 trajectories ≈ 5,700 sims; 100 trajectories ≈ 19,000 sims.
5. Reports the top 15 parameters by µ* (mean abs. elementary effect) with
   their σ (interaction/non-linearity indicator).
6. Writes Excel workbook to CBP_Biorefinery/Output/CBP_ETJ_v2/.

Runtime
-------
Each trajectory is ~k+1 ≈ 190 simulations. Morris is roughly:
    trajectories  ×  (190 sims × ~0.3 sec/sim) ≈ trajectories × 1 min

  30 trajectories  → ~30 min   (initial screening)
 100 trajectories  → ~1.5 hr   (publication-grade, matches canonical)

Usage
-----
From any cwd:
    python run_v2_morris.py             # 30 trajectories (default, screening)
    python run_v2_morris.py 100         # 100 trajectories (full)
    python run_v2_morris.py 50 v2_morris50  # custom output suffix
"""
import sys
import time
from pathlib import Path

# ─── CLI args ──────────────────────────────────────────────────────────
N_TRAJECTORIES = int(sys.argv[1]) if len(sys.argv) > 1 else 30
OUTPUT_SUFFIX = sys.argv[2] if len(sys.argv) > 2 else f'morris{N_TRAJECTORIES}'

# Use a small LHS sample to set up the problem dict before Morris.
_LHS_BOOTSTRAP_N = 50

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
print(f"[{time.strftime('%H:%M:%S')}] Morris trajectories = {N_TRAJECTORIES}")

# ─── Build ─────────────────────────────────────────────────────────────
print(f"\n[{time.strftime('%H:%M:%S')}] [1/4] build_integrated_biorefinery()")
from cbp_etj_biorefinery import build_integrated_biorefinery
result = build_integrated_biorefinery()
integrated_sys = result['sys']
tea            = result['tea']
FE             = result['F']
baseline       = result['baseline']

t1 = time.time()
print(f"[{time.strftime('%H:%M:%S')}] build complete in {t1-t0:.1f}s")
print(f"  R337 module:    {type(FE.unit.R337).__module__}")

# ─── GSA model ─────────────────────────────────────────────────────────
print(f"\n[{time.strftime('%H:%M:%S')}] [2/4] Construct_Model_At_Scales_SAF")
from gsa_saf_v2 import (Construct_Model_At_Scales_SAF, Run_simulation_SAF,
                         Run_Morris_SAF)

models = Construct_Model_At_Scales_SAF(
    [10], integrated_sys, FE, tea, baseline, feedstock_name='cornstover',
)
k = len(models[0].parameters)
print(f"  Parameters:     {k}")
print(f"  Estimated Morris sims: {N_TRAJECTORIES} × {k+1} = "
      f"{N_TRAJECTORIES*(k+1)}")

# ─── LHS bootstrap (needed for stable problem dict + base state) ───────
print(f"\n[{time.strftime('%H:%M:%S')}] [3/4] LHS bootstrap "
      f"(N={_LHS_BOOTSTRAP_N}) to set up problem dict")
t_lhs0 = time.time()
sims = [Run_simulation_SAF(m, N_samples=_LHS_BOOTSTRAP_N, rule='L',
                            output_suffix=f'{OUTPUT_SUFFIX}_bootstrap')
        for m in models]
print(f"  bootstrap done in {(time.time()-t_lhs0)/60:.1f} min")

# ─── Morris screening ──────────────────────────────────────────────────
print(f"\n[{time.strftime('%H:%M:%S')}] [4/4] Run_Morris_SAF "
      f"(trajectories={N_TRAJECTORIES})")
t_m0 = time.time()
for m, problem, samples in sims:
    morris_df = Run_Morris_SAF(m, problem, num_iterations=N_TRAJECTORIES,
                                output_suffix=OUTPUT_SUFFIX)
t_m1 = time.time()
print(f"\n[{time.strftime('%H:%M:%S')}] Morris complete in "
      f"{(t_m1-t_m0)/60:.1f} min")
print(f"[{time.strftime('%H:%M:%S')}] total elapsed:   {(t_m1-t0)/60:.1f} min")

# ─── Summary: top 15 by µ* ─────────────────────────────────────────────
print("\n── Top 15 parameters by µ* (mean absolute elementary effect) ──")
top = morris_df.sort_values('µ*', ascending=False).head(15)
print(top.to_string(index=False))

print(f"\n  Output: {_CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_v2'}/"
      f"Morris_MSSP_CBP_ETJ_SAF_v2_{OUTPUT_SUFFIX}.xlsx")
print(f"  Run complete in {(time.time()-t0)/60:.1f} min total.")
