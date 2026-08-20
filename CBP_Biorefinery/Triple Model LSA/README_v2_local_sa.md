# v2 Local Sensitivity Analysis

`run_v2_local_sa.py` performs a one-at-a-time (OAT) local sensitivity analysis
for the integrated CBP + ETJ biorefinery, using the same `sys.modules` aliasing
pattern as the other v2 runners (no source-file edits required).

## Usage

```bash
python run_v2_local_sa.py        # from CBP_Biorefinery/ or any cwd
```

Runtime: ~8–14 minutes (9 parameters × 9 perturbation levels × ~10 s/eval).

## Parameters swept

Each parameter is varied OAT at −30/−20/−10/−5/0/+5/+10/+20/+30% of its
baseline while all others are held fixed.

| # | Parameter | Baseline | Why included |
|---|---|---|---|
| 1 | `Hydrogen_In.price` | ~$2.50/kg | New in `gsa_saf_v2` |
| 2 | `ethanol_product.price` | — | New in `gsa_saf_v2` |
| 3 | Disc mill exponent `n` | 0.63 | Scaling uncertainty (see note below) |
| 4 | `RD.price` (renewable diesel) | — | Context — same ±30% window |
| 5 | `RN.price` (renewable naphtha) | — | Context — same ±30% window |
| 6 | `Splitter_ETJ` ethanol split fraction | 0.50 | Context — same ±30% window |
| 7 | Glucan→Glucose solubilization X | 0.88 | Context — same ±30% window |
| 8 | Xylan→Xylose solubilization X | 0.88 | Context — same ±30% window |
| 9 | Cornstover (feedstock) price | ~$0.073/kg | Context — same ±30% window |

Primary metric: **MSSP (USD/gal SAF)**. IRR and payback period are also
recorded at every point.

## Sensitivity metric

Normalized sensitivity coefficient (elasticity) using a symmetric central
difference at ±10%:

```
e = [ MSSP(+10%) - MSSP(-10%) ] / ( 2 * MSSP_0 ) / 0.10
```

This is dimensionless and directly comparable across all parameters regardless
of their units or magnitudes.

| Sign | Interpretation |
|---|---|
| `e > 0` | MSSP rises when the parameter rises (cost driver) |
| `e < 0` | MSSP falls when the parameter rises (revenue or yield driver) |

Elasticity is also computed at ±30% for comparison; nonlinearity shows up as
a meaningful difference between `e(±10%)` and `e(±30%)`.

## Disc mill exponent note

The disc mill CAPEX scales as:

```
C = C_ref * (F / F_ref)^n * (CEPCI / CE_ref)
```

At the Lynd 2017 baseline scale (`F ≈ F_ref = 105,820 kg/hr`), the ratio
`F/F_ref ≈ 0.985`, so `(F/F_ref)^n ≈ 1` regardless of `n`. This means the
elasticity of MSSP with respect to `n` is expected to be near zero at the
baseline operating point — the sweep will confirm this, and that is the
correct result. The sensitivity would be larger at scales materially above or
below the reference throughput.

## Outputs

All outputs land in `CBP_Biorefinery/Output/CBP_ETJ_v2/`:

```
Output/CBP_ETJ_v2/
├── LocalSA_CBP_ETJ_SAF_v2.xlsx    # Elasticity table + per-parameter sweep
│                                  # tables + combined sheet
├── LocalSA_tornado_v2.png         # Tornado chart sorted by |e at ±10%|
│                                  # Focus parameters are color-coded
└── LocalSA_sweeps_v2.png          # 3×3 grid of MSSP vs. perturbation curves
                                   # Focus parameter subplots have colored borders
```

### Excel sheet layout

| Sheet | Contents |
|---|---|
| `Elasticity` | One row per parameter: baseline value, MSSP₀, e(±10%), e(±30%), MSSP at ±30%, total swing |
| `All sweeps` | All 9 × 9 = 81 rows combined |
| `<parameter name>` | Individual sweep table for each parameter |

## What you get vs. the LHS / Morris runners

| | `run_v2_lhs.py` / `run_v2_morris.py` | `run_v2_local_sa.py` |
|---|---|---|
| Method | Global (LHS Monte Carlo / Morris OAT) | Local OAT |
| Parameters varied | All simultaneously (LHS) or one at a time via Morris | One at a time, explicit grid |
| Metric | Distribution of MSSP across full parameter space | MSSP at discrete perturbation levels |
| New parameters covered | Yes (H2 price, ethanol price embedded in distributions) | Yes — explicitly isolated and labeled |
| Disc mill exponent | Not a GSA parameter | Explicit sweep |
| Output | Excel tables + KDE/Spearman plots | Excel tables + tornado + sweep curves |
| Runtime | ~10 min (LHS, N=2000) / ~30 min (Morris, 30 traj) | ~8–14 min |
