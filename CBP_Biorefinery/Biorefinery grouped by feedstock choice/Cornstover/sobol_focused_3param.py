"""
sobol_focused_3param.py
=======================
Focused Sobol sensitivity analysis for the CBP + ETJ biorefinery TEA model,
restricted to the three parameters identified by Morris screening as
dominant and/or exhibiting nonlinear / interaction behaviour:

  1. Disc mill exponent          — µ* = 8.12, σ/µ* ≈ 0.95  (largest CAPEX driver)
  2. Ethanol split fraction      — µ* = 20.1, σ/µ* = 1.40  (above σ=µ* line → interactions)
  3. Ethanol co-product price    — µ* = 21.5, σ/µ* = 1.30  (above σ=µ* line → interactions)

Split fraction and ethanol price sit above the σ=µ* line in the Morris
plot, indicating nonlinearity and/or interactions. Because the co-product
revenue term is split_fraction × eth_price × flow, these two parameters
are multiplicatively coupled. Morris cannot decompose interaction vs.
nonlinearity; Sobol S_ij does.

Sobol indices computed
-----------------------
S1   : first-order index  — independent contribution of each parameter
ST   : total-order index  — S1 + all interaction terms involving that parameter
S2   : second-order index — pairwise interaction contribution (Saltelli estimator)

Interpretation guide
---------------------
  ST - S1 ≈ 0          : parameter acts independently (like disc mill exponent)
  ST - S1 >> 0         : parameter is involved in interactions
  S2[split, eth_price] : fraction of MSSP variance from split×eth_price coupling

Sampler
-------
Uses BioSTEAM's model.sample('SOBOL') which calls SALib's Saltelli sampler
and samples uniformly within each parameter's [lb, ub] bounds. This is
standard practice for Sobol indices: the variance decomposition requires
uniform sampling over the input space; the Triangle mode is not used.
Total model evaluations = N × (2k + 2) = N × 8 for k=3.
Recommended N: 1024 (8192 evals, ~4-6 hr); 512 for a quick check (~4096 evals).

References
----------
Saltelli, A. et al. Variance based sensitivity analysis of model output.
  Design and estimator for the total sensitivity index. Computer Physics
  Communications 181, 259–270 (2010). doi:10.1016/j.cpc.2009.09.018
Saltelli, A. Making best use of model evaluations to compute sensitivity
  indices. Computer Physics Communications 145, 280–297 (2002).
  doi:10.1016/S0010-4655(02)00280-1
Morris results: Morris_mustar_sigma_CBP_ETJ_scale_100pct.png (2026-05-29)
"""

# ---------------------------------------------------------------------------
# Path bootstrap — identical to gsa_saf.py
# ---------------------------------------------------------------------------
import sys
from pathlib import Path

def _find_ancestor_with_file(start: Path, sentinel: str) -> Path:
    current = start.resolve()
    for _ in range(10):
        if (current / sentinel).exists():
            return current
        if current.parent == current:
            break
        current = current.parent
    raise FileNotFoundError(
        f"Could not find a directory containing '{sentinel}' "
        f"while walking up from {start}."
    )

_HERE            = Path(__file__).resolve().parent
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT        = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ') / 'ATJ'

for _p in [str(_CBP_BIOREFINERY), str(_ATJ_ROOT)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

_OUTPUT_DIR = _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ'

# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------
import numpy as np
import pandas as pd
from chaospy import distributions as shape
import biosteam as bst
from biosteam.evaluation import Model, Metric
from SALib.analyze import sobol as sobol_analyze

# ---------------------------------------------------------------------------
# SAF physical constants — identical to gsa_saf.py
# ---------------------------------------------------------------------------
SAF_density_kgL   = 0.755
liter_per_gallon  = 3.78541
SAF_density_kggal = SAF_density_kgL * liter_per_gallon  # kg/gal ≈ 2.858
operating_hours   = 8410  # hr/yr

# Ethanol density for price unit conversion
ethanol_density_kggal = 2.98668  # kg/gal at 20°C

# ---------------------------------------------------------------------------
# Parameter definitions
# ---------------------------------------------------------------------------
# Disc mill exponent: widened to Triangle(0.4, 0.6, 0.8) per Seider comparable
# equipment (hammer mills 0.78, ball mills 0.69, jet mills 0.39). The 0.6
# baseline is the generic six-tenths rule from Ramirez 2008 corn wet milling.
DISC_MILL_EXP_LB   = 0.4
DISC_MILL_EXP_BASE = 0.6
DISC_MILL_EXP_UB   = 0.8

# Ethanol split fraction: full process design space Triangle(0.10, baseline, 0.90)
SPLIT_LB = 0.10
SPLIT_UB = 0.90

# Ethanol co-product price: Triangle($1.50/gal, $2.777/gal, $5.277/gal)
# Baseline = Humbird MESP 2024$; upper = Humbird + 2025 D3 RIN average (~$2.50/gal)
ETH_PRICE_LB_GAL   = 1.50
ETH_PRICE_BASE_GAL = 2.777
ETH_PRICE_UB_GAL   = 5.277


# ---------------------------------------------------------------------------
# ConvergenceModel stub — identical to gsa_saf.py
# ---------------------------------------------------------------------------
def _patch_convergence_model():
    """
    Patch ConvergenceModel.load_responses to a no-op for the duration of
    model.evaluate(). Returns (_CM class, original method) for restoration.

    See gsa_saf.py for full explanation. Short version: BioSTEAM 2.44.3's
    evaluate() calls load_responses() which runs two simulate() calls and
    compares recycle variable counts. The integrated CBP+ETJ system returns
    inconsistent counts (86 vs 88) causing a ValueError. The stub disables
    convergence prediction entirely; BioSTEAM falls back to using the last
    converged state as the initial guess per sample — correct behaviour.
    """
    from biosteam.evaluation._prediction import ConvergenceModel as _CM
    _orig = _CM.load_responses

    def _stub(self):
        self.responses = set()
        self.data = {'samples': [], 'actual': {}, 'predicted': {}}

    _CM.load_responses = _stub
    return _CM, _orig


# ---------------------------------------------------------------------------
# Build focused 3-parameter Sobol model
# ---------------------------------------------------------------------------
def build_sobol_model(flowsheet, F, tea, feedstock_name='cornstover'):
    """
    Construct a BioSTEAM Model with only the three target parameters.

    Parameters
    ----------
    flowsheet : bst.System
        Integrated CBP+ETJ system (already simulated at baseline).
    F : bst.Flowsheet
        Active BioSTEAM flowsheet.
    tea : TEA
        TEA object for the integrated system.
    feedstock_name : str
        Stream ID of the feedstock stream.

    Returns
    -------
    model : bst.Model
    """
    # ------------------------------------------------------------------
    # Metrics — MSSP must be evaluated before IRR (side-effect ordering).
    # See gsa_saf.py for explanation.
    # ------------------------------------------------------------------
    MSSP = lambda: tea.solve_price(F.stream.SAF) * SAF_density_kggal
    IRR  = lambda: tea.solve_IRR()
    SAF_production = lambda: (
        F.stream.SAF.F_mass / SAF_density_kggal * operating_hours / 1e6
    )
    ethanol_coproduct = lambda: (
        F.stream.ethanol_product.F_mass / 789 * 264.172 * operating_hours / 1e6
    )

    metrics = (
        Metric('Minimum SAF selling price', MSSP,             'USD/Gal'),
        Metric('Internal rate of return',   IRR,              '%'),
        Metric('SAF production',            SAF_production,   'MM Gal/yr'),
        Metric('Ethanol co-product',        ethanol_coproduct,'MM Gal/yr'),
    )

    model = Model(flowsheet, metrics)

    # ------------------------------------------------------------------
    # Parameter 1: Disc mill exponent — coupled
    # Seider-justified bounds: Triangle(0.4, 0.6, 0.8).
    # Locate disc mill unit; try common IDs then fall back to name search.
    # ------------------------------------------------------------------
    disc_mill = None
    for candidate in ['DiscMill', 'disc_mill', 'U301', 'DiscMill_U301']:
        try:
            disc_mill = F.unit[candidate]
            print(f"  Found disc mill unit: {candidate}")
            break
        except Exception:
            continue

    if disc_mill is None:
        for u in flowsheet.units:
            if 'disc' in str(getattr(u, 'ID', '')).lower():
                disc_mill = u
                print(f"  Found disc mill by search: {u}")
                break

    if disc_mill is None:
        raise RuntimeError(
            "Could not locate disc mill unit. Inspect F.unit for the correct ID "
            "and add it to the candidates list above."
        )

    try:
        cost_item_name = list(disc_mill.cost_items.keys())[0]
        baseline_exp   = disc_mill.cost_items[cost_item_name].n
        print(f"  Disc mill baseline exponent ({cost_item_name}.n): {baseline_exp:.3f}")
    except Exception as e:
        print(f"  WARNING: could not read disc mill exponent ({e}); "
              f"using default {DISC_MILL_EXP_BASE}")
        baseline_exp = DISC_MILL_EXP_BASE

    @model.parameter(
        element=disc_mill,
        kind='coupled',
        units='dimensionless',
        distribution=shape.Triangle(DISC_MILL_EXP_LB, baseline_exp, DISC_MILL_EXP_UB),
    )
    def set_disc_mill_exponent(exp, _dm=disc_mill):
        for ci in _dm.cost_items.values():
            ci.n = exp

    # ------------------------------------------------------------------
    # Parameter 2: Ethanol split fraction — coupled
    # Bounds span full process design space [0.10, 0.90].
    # ------------------------------------------------------------------
    splitter      = F.unit.Splitter_ETJ
    _etoh_idx     = splitter.chemicals.index('Ethanol')
    split_baseline = float(splitter.split[_etoh_idx])
    print(f"  Ethanol split fraction baseline: {split_baseline:.3f}")

    @model.parameter(
        element=splitter,
        kind='coupled',
        units='fraction',
        distribution=shape.Triangle(SPLIT_LB, split_baseline, SPLIT_UB),
    )
    def set_ethanol_split(split_fraction, _s=splitter):
        _s.split[:] = split_fraction

    # ------------------------------------------------------------------
    # Parameter 3: Ethanol co-product price — isolated
    # Affects co-product revenue only; no re-simulation needed.
    # ------------------------------------------------------------------
    eth_stream        = F.stream.ethanol_product
    eth_price_base_kg = ETH_PRICE_BASE_GAL / ethanol_density_kggal
    eth_price_lb_kg   = ETH_PRICE_LB_GAL   / ethanol_density_kggal
    eth_price_ub_kg   = ETH_PRICE_UB_GAL   / ethanol_density_kggal

    @model.parameter(
        element=eth_stream,
        kind='isolated',
        units='USD/kg',
        distribution=shape.Triangle(eth_price_lb_kg, eth_price_base_kg, eth_price_ub_kg),
    )
    def set_ethanol_price(eth_price):
        eth_stream.price = eth_price

    print(f"\n  Model built: {len(model.parameters)} parameters, "
          f"{len(model.metrics)} metrics")
    for p in model.parameters:
        d = p.distribution
        print(f"    {p.name}: Triangle({d.lower:.4f}, {d.upper:.4f})")

    return model


# ---------------------------------------------------------------------------
# Run focused Sobol analysis
# ---------------------------------------------------------------------------
def run_sobol_focused(model, N=1024, seed=None, conf_level=0.95):
    """
    Execute focused Sobol analysis on the 3-parameter model.

    Sampling follows the same pattern as SOBOL_Indicies_Streamlined.py:
    model.sample(N, 'SOBOL', problem=problem) delegates to BioSTEAM's
    Saltelli sampler, which samples uniformly within each parameter's
    [lb, ub] bounds. This is standard practice — Sobol indices require
    uniform sampling over the input space; the Triangle mode is not used.

    model.evaluate() is used with the ConvergenceModel stub applied, which
    is necessary for the integrated CBP+ETJ system (see _patch_convergence_model).

    Parameters
    ----------
    model : bst.Model
        Built by build_sobol_model().
    N : int
        Saltelli base sample count. Total evals = N × (2k+2) = N×8 for k=3.
        Recommended: 1024 (8192 evals). Use 512 for a quick check.
    seed : int or None
        Random seed for reproducibility. None = random.
    conf_level : float
        Confidence level for bootstrap confidence intervals on indices.

    Returns
    -------
    Si : dict
        SALib Sobol results with keys S1, ST, S2, S1_conf, ST_conf, S2_conf.
    results_df : pd.DataFrame
        First-order and total-order indices with confidence intervals.
    s2_df : pd.DataFrame
        Second-order (pairwise interaction) indices.
    Y : np.ndarray
        Raw MSSP evaluations (NaNs at failed samples).
    mssp_stats : dict
        Summary statistics of the MSSP distribution.
    """
    np.seterr(all='warn', under='ignore', divide='raise')
    if seed is not None:
        np.random.seed(seed)
    else:
        np.random.seed()

    k      = len(model.parameters)
    n_evals = N * (2 * k + 2)

    print(f"\n{'='*60}")
    print(f"Focused Sobol Analysis — k={k} parameters")
    print(f"  N={N}, total evaluations={n_evals:,}")
    print(f"  Parameters: {[p.name for p in model.parameters]}")
    print(f"{'='*60}\n")

    # ------------------------------------------------------------------
    # Sample — standard BioSTEAM/SALib Saltelli approach.
    # Uniform sampling within [lb, ub] per parameter; Triangle mode unused.
    # ------------------------------------------------------------------
    problem = model.problem()
    samples = model.sample(N, 'SOBOL', problem=problem)
    model.load_samples(samples)

    print(f"  Sample matrix: {samples.shape}")

    # ------------------------------------------------------------------
    # Evaluate — apply ConvergenceModel stub, then restore unconditionally.
    # ------------------------------------------------------------------
    _CM, _orig_lr = _patch_convergence_model()
    try:
        model.evaluate(notify=500)
    finally:
        _CM.load_responses = _orig_lr

    # ------------------------------------------------------------------
    # Extract MSSP column from model.table
    # ------------------------------------------------------------------
    table = model.table
    mssp_col = ('-', 'Minimum SAF selling price [USD/Gal]')
    if mssp_col not in table.columns:
        # Fallback: find by partial match
        candidates = [c for c in table.columns
                      if 'SAF' in str(c) or 'selling' in str(c).lower()]
        if not candidates:
            raise KeyError(
                f"Could not find MSSP column. Available columns: {list(table.columns)}"
            )
        mssp_col = candidates[0]
        print(f"  WARNING: using fallback MSSP column: {mssp_col!r}")

    Y = table[mssp_col].to_numpy(dtype=float)

    n_valid  = int(np.sum(~np.isnan(Y)))
    n_failed = int(np.sum(np.isnan(Y)))
    print(f"\n  Evaluation complete: {n_valid}/{n_evals} valid "
          f"({n_failed} failed, {100*n_failed/n_evals:.1f}%)")

    # ------------------------------------------------------------------
    # NaN handling: impute with median, warn if failure rate > 10%.
    # ------------------------------------------------------------------
    Y_clean = Y.copy()
    if n_failed > 0:
        median_mssp = float(np.nanmedian(Y))
        Y_clean     = np.where(np.isnan(Y_clean), median_mssp, Y_clean)
        print(f"  Imputed {n_failed} NaN values with median MSSP = ${median_mssp:.2f}/gal")
        if n_failed / n_evals > 0.10:
            print(f"  WARNING: {100*n_failed/n_evals:.1f}% failure rate exceeds 10%. "
                  f"Indices may be unreliable — investigate model instability at "
                  f"parameter extremes before citing results.")

    # ------------------------------------------------------------------
    # Sobol analysis
    # ------------------------------------------------------------------
    print(f"\n  Computing Sobol indices (conf_level={conf_level})...")

    Si = sobol_analyze.analyze(
        problem,
        Y_clean,
        calc_second_order=True,
        conf_level=conf_level,
        print_to_console=False,
        seed=seed,
    )

    param_names = problem['names']

    # First-order and total-order table
    results_df = pd.DataFrame({
        'Parameter': param_names,
        'S1':        Si['S1'],
        'S1_conf':   Si['S1_conf'],
        'ST':        Si['ST'],
        'ST_conf':   Si['ST_conf'],
        'ST - S1':   Si['ST'] - Si['S1'],
    }).sort_values('ST', ascending=False).reset_index(drop=True)

    # Second-order pairwise table (upper triangle only)
    s2_rows = []
    for a in range(k):
        for b in range(a + 1, k):
            s2_rows.append({
                'Param A': param_names[a],
                'Param B': param_names[b],
                'S2':      Si['S2'][a, b],
                'S2_conf': Si['S2_conf'][a, b],
            })
    s2_df = (pd.DataFrame(s2_rows)
               .sort_values('S2', ascending=False)
               .reset_index(drop=True))

    mssp_stats = {
        'N_valid':   n_valid,
        'N_imputed': n_failed,
        'mean':      float(np.nanmean(Y)),
        'median':    float(np.nanmedian(Y)),
        'std':       float(np.nanstd(Y)),
        'P5':        float(np.nanpercentile(Y, 5)),
        'P25':       float(np.nanpercentile(Y, 25)),
        'P75':       float(np.nanpercentile(Y, 75)),
        'P95':       float(np.nanpercentile(Y, 95)),
    }

    return Si, results_df, s2_df, Y, mssp_stats


# ---------------------------------------------------------------------------
# Save results
# ---------------------------------------------------------------------------
def save_sobol_results(results_df, s2_df, Y, mssp_stats, Si):
    """Save Sobol results to Excel and print a summary to console."""
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = _OUTPUT_DIR / 'Sobol_Focused_3param_CBP_ETJ_SAF.xlsx'

    with pd.ExcelWriter(str(out_path)) as writer:
        results_df.to_excel(writer, sheet_name='S1_ST',    index=False)
        s2_df.to_excel(     writer, sheet_name='S2_pairs', index=False)
        pd.DataFrame([mssp_stats]).to_excel(writer, sheet_name='MSSP_stats', index=False)
        pd.DataFrame({'MSSP_USD_per_gal': Y}).to_excel(
            writer, sheet_name='Y_raw', index=False
        )

    print(f"\n  Results saved → {out_path}")

    print(f"\n{'='*60}")
    print("Sobol Indices — MSSP [USD/gal SAF]")
    print(f"{'='*60}")
    print("\nFirst-order (S1) and Total-order (ST):")
    print(results_df.to_string(index=False, float_format=lambda x: f"{x:.4f}"))
    print("\nSecond-order (S2) pairwise interactions:")
    print(s2_df.to_string(index=False, float_format=lambda x: f"{x:.4f}"))
    print(f"\nMSSP distribution (n_valid={mssp_stats['N_valid']}):")
    print(f"  Median ${mssp_stats['median']:.2f}  Mean ${mssp_stats['mean']:.2f}  "
          f"Std ${mssp_stats['std']:.2f}")
    print(f"  P5 ${mssp_stats['P5']:.2f}  P25 ${mssp_stats['P25']:.2f}  "
          f"P75 ${mssp_stats['P75']:.2f}  P95 ${mssp_stats['P95']:.2f}")

    print("\nInterpretation:")
    for _, row in results_df.iterrows():
        gap = row['ST - S1']
        note = (f"⚠ interaction contribution {gap:.3f} — coupled with another parameter"
                if gap > 0.05 else "acts independently")
        print(f"  {row['Parameter']}: S1={row['S1']:.3f}, ST={row['ST']:.3f} → {note}")

    if len(s2_df) > 0 and s2_df['S2'].iloc[0] > 0.05:
        top = s2_df.iloc[0]
        print(f"\n  Dominant interaction: {top['Param A']} × {top['Param B']}, "
              f"S2={top['S2']:.3f} ± {top['S2_conf']:.3f}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(
        description='Focused 3-parameter Sobol analysis for CBP+ETJ SAF biorefinery'
    )
    parser.add_argument(
        '--N', type=int, default=1024,
        help='Saltelli base sample count (total evals = N×8 for k=3). '
             'Default: 1024 → 8192 evals. Use 512 for a quick check.'
    )
    parser.add_argument(
        '--seed', type=int, default=None,
        help='Random seed for reproducibility (default: random).'
    )
    parser.add_argument(
        '--scale', type=float, default=1.0,
        help='Plant scale as a fraction of baseline (default: 1.0 = 100%%).'
    )
    args = parser.parse_args()

    print("Building integrated CBP+ETJ biorefinery...")
    try:
        from cbp_etj_biorefinery_cornstover_inflation_adjusted import build_integrated_biorefinery
    except ImportError:
        raise ImportError(
            "Could not import build_integrated_biorefinery from cbp_etj_biorefinery_cornstover_inflation_adjusted. "
            "Run this script from the CBP_Biorefinery directory."
        )

    result    = build_integrated_biorefinery()
    flowsheet = result['sys']
    F         = result['F']
    tea       = result['tea']

    print(f"Biorefinery. Simulating baseline...")
    flowsheet.simulate()
    baseline_mssp = tea.solve_price(F.stream.SAF) * SAF_density_kggal
    print(f"Baseline MSSP: ${baseline_mssp:.3f}/gal SAF")

    model = build_sobol_model(flowsheet=flowsheet, F=F, tea=tea)

    Si, results_df, s2_df, Y, mssp_stats = run_sobol_focused(
        model, N=args.N, seed=args.seed
    )

    save_sobol_results(results_df, s2_df, Y, mssp_stats, Si)
