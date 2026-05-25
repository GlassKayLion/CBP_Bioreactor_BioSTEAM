# v2 Local Runners

Self-contained driver scripts that exercise the integrated CBP + ETJ
biorefinery (`cbp_etj_biorefinery.py` in
`Biorefinery grouped by feedstock choice/Cornstover/`) with `cbp_reactor_v2`
and `gsa_saf_v2` substituted in — without touching any canonical source
files.

The substitution is done via `sys.modules` aliasing at the top of each
runner:

```python
import cbp_reactor_v2 as _cbp_v2
sys.modules['cbp_reactor'] = _cbp_v2

import gsa_saf_v2 as _gsa_v2
sys.modules['gsa_saf'] = _gsa_v2
```

Any subsequent `from cbp_reactor import …` or `from gsa_saf import …`
anywhere in the import chain resolves to the v2 variants. To revert,
just don't run these scripts — the canonical files are unmodified.

## Files

| Script | Purpose | Default runtime | CLI args |
|---|---|---|---|
| `run_v2_smoke.py` | Build the integrated biorefinery and run a 10-sample LHS sanity check. Confirms R337 picked up `cbp_reactor_v2` and gsa_saf_v2 produced a non-NaN table. | ~3–5 min | (none) |
| `run_v2_lhs.py` | LHS Monte Carlo uncertainty analysis. Reports min / P5 / median / P95 / max / mean for MSSP, IRR, payback, SAF production, ethanol co-product. | ~10 min @ N=2000; ~50 min @ N=10000 | `[N_samples=2000] [output_suffix]` |
| `run_v2_morris.py` | Morris OAT screening — ranks parameters by µ* (mean abs. elementary effect) and σ (interactions). Top 15 printed; full table in Excel. | ~30 min @ 30 traj; ~1.5 hr @ 100 traj | `[N_trajectories=30] [output_suffix]` |

## Usage

From any working directory (the scripts bootstrap their own paths):

```bash
cd CBP_Biorefinery

# Quick verification (~3-5 min)
python run_v2_smoke.py

# Standard LHS analysis (~10 min)
python run_v2_lhs.py

# Custom sample count (~50 min)
python run_v2_lhs.py 10000

# Custom sample count + output suffix
python run_v2_lhs.py 5000 sensitivity_run_alpha

# Morris screening (~30 min)
python run_v2_morris.py

# Full-quality Morris (~1.5 hr, matches canonical script)
python run_v2_morris.py 100
```

## Outputs

All outputs land in `CBP_Biorefinery/Output/CBP_ETJ_v2/` so they never
collide with the canonical `Output/CBP_ETJ/` workbooks. File names embed
the run type and the output_suffix you provide:

```
Output/CBP_ETJ_v2/
├── Description_CBP_ETJ_SAF_v2_<suffix>.xlsx   # df.describe() of the LHS table
├── Uncertainty_CBP_ETJ_SAF_v2_<suffix>.xlsx   # full LHS table (all samples × all params + metrics)
└── Morris_MSSP_CBP_ETJ_SAF_v2_<suffix>.xlsx   # Morris µ*, σ, conf intervals per parameter
```

## What you get vs. the canonical analysis

| | Canonical (`cbp_etj_biorefinery.py` main) | v2 runners |
|---|---|---|
| Reactor | `cbp_reactor.Consolidated_Bioprocessing_Units` | `cbp_reactor_v2` (factory-configurable Vol/N, 757 m³ hard cap enforced) |
| GSA | `gsa_saf` (±10% on everything) | `gsa_saf_v2` (±30% on RD/RN/Hydrogen_In/ethanol price/Splitter/conversions; ±10% elsewhere) |
| New parameters | — | `Hydrogen_In.price`, `ethanol_product.price` |
| Default N (LHS) | 10000 | 2000 (user-overridable) |
| Default trajectories (Morris) | 100 | 30 (user-overridable) |
| Output directory | `Output/CBP_ETJ/` | `Output/CBP_ETJ_v2/` |
| Source files modified | n/a | none |

## Latest validated results (2000-sample LHS, v2 modules)

Run completed in ~10 minutes on M-series Mac; 0/394,000 NaN cells.

| Metric | min | P5 | P50 | P95 | max | mean |
|---|---|---|---|---|---|---|
| MSSP ($/gal SAF) | 5.667 | 7.248 | 9.221 | 11.758 | 15.701 | 9.330 |
| IRR | 3.8% | 6.7% | 10.2% | 14.0% | 17.2% | 10.2% |
| Payback period (yr) | 5.86 | 6.82 | 8.55 | 11.13 | 14.69 | 8.71 |
| SAF production (MGY) | 8.00 | 8.96 | 11.29 | 13.61 | 14.57 | 11.29 |
| Ethanol co-product (MGY) | 20.26 | 22.74 | 28.58 | 34.42 | 36.96 | 28.59 |

Baseline (no perturbation) MSSP for reference: **$6.479/gal SAF**, TCI
$914.7 MM. The LHS median of $9.22/gal sits above the baseline because
the wider ±30% distributions on cost/yield parameters create asymmetric
upside in MSSP (revenue prices drop further than yields can recover when
both are perturbed downward simultaneously).

## Troubleshooting

- **`ModuleNotFoundError: cbp_reactor_v2`** — make sure you're running
  the script from `CBP_Biorefinery/` or that `CBP_Biorefinery/` is on
  `sys.path`. The script attempts to add itself but only finds the
  modules in its own directory.
- **`AssertionError: R337 reactor did not pick up cbp_reactor_v2`** —
  something imported `cbp_reactor` before the alias was set. This
  shouldn't happen with these runners; if you see it, paste the
  traceback.
- **Long Morris run is slow** — Morris pushes parameters to exact
  bounds, which can drive some samples into infeasible territory
  (zero-flow streams). `gsa_saf_v2`'s `Run_Morris_SAF` clamps the
  ethanol-split parameter to `[0.10, 0.95]` for this reason; if you see
  high NaN rates, examine which parameter is hitting its bound.
- **`CostWarning: vessel length out of bounds`** — these come from the
  canonical ATJ unit cost correlations (`AdiabaticReactor: R201` etc.)
  when sized at the integrated-system flow. They're informational, not
  errors. They appear in the canonical `cbp_etj_biorefinery.py` runs too.
