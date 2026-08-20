"""
gsa_saf_v2.py
=============
Wider-range GSA for the regular cbp_etj_biorefinery.py flow.

Same module-level entry points as gsa_saf.py (Construct_Model_At_Scales_SAF,
Run_simulation_SAF, Run_Morris_SAF) so it can be used as a drop-in
replacement: change the import in cbp_etj_biorefinery.py to::

    from gsa_saf_v2 import (Construct_Model_At_Scales_SAF,
                            Run_Morris_SAF, Run_simulation_SAF)

Wider ranges (WIDER_RANGE_PCT, default ±30%) on:
  - RD (renewable diesel) selling price
  - RN (renewable naphtha) selling price
  - Hydrogen_In price                          (new vs. gsa_saf.py)
  - Ethanol product price                      (new vs. gsa_saf.py)
  - Ethanol Splitter_ETJ split fraction
  - R337 fermentation reaction conversions
  - R337 solubilization reaction conversions

Narrow ranges (NARROW_RANGE_PCT, default ±10%) on everything else
(SAF price, feedstock price, throughput).

Output workbooks are written to Output/CBP_ETJ_v2/ to avoid colliding
with gsa_saf.py outputs in Output/CBP_ETJ/.
"""

import sys
from pathlib import Path
from collections import defaultdict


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

_OUTPUT_DIR = _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_v2'

from chaospy import distributions as shape
import biosteam as bst
import pandas as pd

# ---------------------------------------------------------------------------
# Range configuration — tune to your study.
# ---------------------------------------------------------------------------
WIDER_RANGE_PCT  = 0.30   # ±30%
NARROW_RANGE_PCT = 0.10   # ±10%


def _normalize_conversions(parallel_rxn, cap=0.999):
    by_reactant = defaultdict(list)
    for r in parallel_rxn:
        by_reactant[r.reactant].append(r)
    for reactant, rxns in by_reactant.items():
        total = sum(r.X for r in rxns)
        if total > cap:
            scale = cap / total
            for r in rxns:
                r.X *= scale


SAF_density_kgL   = 0.755
liter_per_gallon  = 3.78541
SAF_density_kggal = SAF_density_kgL * liter_per_gallon
operating_hours   = 8410

MSSP_COL = 'Minimum SAF selling price'
IRR_COL  = 'Internal rate of return'
PBP_COL  = 'Payback period'


def _triangle(baseline, pct, lo_clip=None, hi_clip=None):
    lo = baseline * (1.0 - pct)
    hi = baseline * (1.0 + pct)
    if lo_clip is not None:
        lo = max(lo, lo_clip)
    if hi_clip is not None:
        hi = min(hi, hi_clip)
    return lo, baseline, hi


def Construct_Model_At_Scales_SAF(ranges, flowsheet, F, tea, baseline,
                                   feedstock_name,
                                   wider_pct=WIDER_RANGE_PCT,
                                   narrow_pct=NARROW_RANGE_PCT):
    """
    Like gsa_saf.Construct_Model_At_Scales_SAF, but with wider triangular
    distributions on RD, RN, Hydrogen_In, ethanol product price, ethanol
    split fraction, and all R337 reaction conversions. SAF price /
    feedstock price / throughput retain the original ±10% ranges.
    """
    from biosteam.evaluation import Model, Metric

    models = []
    for i in ranges:
        _feedstock = F.stream[feedstock_name]
        try:
            _feedstock.F_mass = baseline * i / 10
        except Exception:
            _feedstock.imass['l', :] *= (baseline * i / 10) / max(_feedstock.F_mass, 1e-9)

        flowsheet.simulate()
        teA = tea
        SAF_stream = F.stream.SAF

        IRR             = lambda: teA.solve_IRR()
        utility_cost    = lambda: teA.utility_cost / 1e6
        payback_period  = lambda: teA.TCI / (teA.sales - teA.AOC)
        PBP             = lambda: teA.PBP
        MSSP            = lambda: teA.solve_price(F.stream.SAF) * SAF_density_kggal
        SAF_production  = lambda: (
            F.stream.SAF.F_mass / SAF_density_kggal * operating_hours / 1e6)
        ethanol_coproduct = lambda: (
            F.stream.ethanol_product.F_mass / 789 * 264.172 * operating_hours / 1e6)

        metrics = (
            Metric('Minimum SAF selling price',  MSSP,              'USD/Gal'),
            Metric('Internal rate of return',    IRR,               '%'),
            Metric('Utility cost',               utility_cost,      '10^6 USD/yr'),
            Metric('Payback period',             payback_period,    'yr'),
            Metric('PBP_BST',                    PBP,               'yr'),
            Metric('SAF production',             SAF_production,    'MM Gal/yr'),
            Metric('Ethanol co-product',         ethanol_coproduct, 'MM Gal/yr'),
        )

        lignocellulose = F.stream[feedstock_name]
        model = Model(flowsheet, metrics)
        model.load_default_parameters(lignocellulose, operating_days=False)

        # SAF (narrow)
        SAF_baseline_price = teA.solve_price(SAF_stream)
        lo, mid, hi = _triangle(SAF_baseline_price, narrow_pct)

        @model.parameter(element=SAF_stream, kind='isolated', units='USD/kg',
                         distribution=shape.Triangle(lo, mid, hi))
        def set_SAF_price(saf_price):
            SAF_stream.price = saf_price

        # RN (wide)
        RN_stream = F.stream.RN
        lo, mid, hi = _triangle(RN_stream.price, wider_pct)

        @model.parameter(element=RN_stream, kind='isolated', units='USD/kg',
                         distribution=shape.Triangle(lo, mid, hi))
        def set_RN_price(rn_price):
            RN_stream.price = rn_price

        # RD (wide)
        RD_stream = F.stream.RD
        lo, mid, hi = _triangle(RD_stream.price, wider_pct)

        @model.parameter(element=RD_stream, kind='isolated', units='USD/kg',
                         distribution=shape.Triangle(lo, mid, hi))
        def set_RD_price(rd_price):
            RD_stream.price = rd_price

        # Hydrogen_In (wide; new parameter)
        try:
            H2_stream = F.stream.Hydrogen_In
        except AttributeError:
            H2_stream = None
        if H2_stream is not None and H2_stream.price > 0:
            lo, mid, hi = _triangle(H2_stream.price, wider_pct)

            @model.parameter(element=H2_stream, kind='isolated', units='USD/kg',
                             distribution=shape.Triangle(lo, mid, hi))
            def set_H2_price(h2_price):
                H2_stream.price = h2_price

        # Ethanol product price (wide; new parameter)
        try:
            eth_prod = F.stream.ethanol_product
        except AttributeError:
            eth_prod = None
        if eth_prod is not None and eth_prod.price > 0:
            lo, mid, hi = _triangle(eth_prod.price, wider_pct)

            @model.parameter(element=eth_prod, kind='isolated', units='USD/kg',
                             distribution=shape.Triangle(lo, mid, hi))
            def set_eth_product_price(eth_price):
                eth_prod.price = eth_price

        # Ethanol split fraction (wide; clamped to [0.01, 0.99])
        splitter = F.unit.Splitter_ETJ
        _etoh_idx = splitter.chemicals.index('Ethanol')
        baseline_split = float(splitter.split[_etoh_idx])
        lo, mid, hi = _triangle(baseline_split, wider_pct,
                                lo_clip=0.01, hi_clip=0.99)

        @model.parameter(element=splitter, kind='coupled', units='fraction',
                         distribution=shape.Triangle(lo, mid, hi))
        def set_ethanol_split(split_fraction, _s=splitter):
            _s.split[:] = split_fraction

        # Fermentation conversions (wide)
        for k in F.unit.R337.fermentation:
            zz = k
            lo, mid, hi = _triangle(k.X, wider_pct, lo_clip=0.0, hi_clip=1.0)

            @model.parameter(
                element=k.to_df()["Stoichiometry (by mol)"][0],
                kind='coupled',
                distribution=shape.Triangle(lo, mid, hi),
            )
            def set_fermentation_conversion(conversion, _rxn=zz):
                _rxn.X = conversion

        # Solubilization conversions (wide)
        for k in F.unit.R337.solubilization:
            zz = k
            lo, mid, hi = _triangle(k.X, wider_pct, lo_clip=0.0, hi_clip=1.0)

            @model.parameter(
                element=k.to_df()["Stoichiometry (by mol)"][0],
                kind='coupled',
                distribution=shape.Triangle(lo, mid, hi),
            )
            def set_solubilization_conversion(conversion, _rxn=zz):
                _rxn.X = conversion

        R337 = F.unit.R337
        R337.specifications = [
            s for s in R337.specifications
            if getattr(s, '__name__', '') != '_renormalize_R337_conversions'
        ]
        R337.run_after_specifications = False

        @R337.add_specification(run=False)
        def _renormalize_R337_conversions(_R337=R337):
            _normalize_conversions(_R337.solubilization)
            _normalize_conversions(_R337.fermentation)

        # Feedstock price (narrow)
        feedstock = F.stream[feedstock_name]
        lo, mid, hi = _triangle(feedstock.price, narrow_pct)

        @model.parameter(element=feedstock, kind='isolated', units='USD/kg',
                         distribution=shape.Triangle(lo, mid, hi))
        def set_feed_price(feedstock_price):
            feedstock.price = feedstock_price

        # Throughput (narrow)
        lo, mid, hi = _triangle(feedstock.F_mass, narrow_pct)

        @model.parameter(element=feedstock, kind='coupled',
                         distribution=shape.Triangle(lo, mid, hi))
        def set_crushing_capacity(capacity):
            feedstock.F_mass = capacity

        models.append(model)

    return models


def Run_simulation_SAF(model, N_samples=2000, rule='L', output_suffix=''):
    """LHS Monte Carlo. Writes into Output/CBP_ETJ_v2/."""
    import numpy as np
    np.seterr(all='warn', under='ignore', divide='raise')
    np.random.seed()

    problem = model.problem()
    samples = model.sample(N_samples, rule, problem=problem)
    model.load_samples(samples)

    from biosteam.evaluation._prediction import ConvergenceModel as _CM
    _orig_load_responses = _CM.load_responses
    def _stub(self):
        self.responses = set()
        self.data = {'samples': [], 'actual': {}, 'predicted': {}}
    _CM.load_responses = _stub
    try:
        model.evaluate(notify=1000)
    finally:
        _CM.load_responses = _orig_load_responses

    df3 = model.table
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    suffix = f"_{output_suffix}" if output_suffix else ""
    df3.describe().to_excel(
        str(_OUTPUT_DIR / f"Description_CBP_ETJ_SAF_v2{suffix}.xlsx"))
    df3.to_excel(
        str(_OUTPUT_DIR / f"Uncertainty_CBP_ETJ_SAF_v2{suffix}.xlsx"))
    return (model, problem, samples)


def Run_Morris_SAF(model, problem, num_iterations, output_suffix=''):
    """
    Morris OAT screening against Minimum SAF Selling Price (MSSP).

    Parameters
    ----------
    model : bst.Model
        BioSTEAM uncertainty model (already constructed and sampled).
    problem : dict
        SALib problem dict returned by model.problem().
    num_iterations : int
        Number of Morris trajectories to generate.
    output_suffix : str, optional
        Appended to output filenames to distinguish runs.

    Warning
    -------
    Trajectory retention degrades rapidly with per-sample failure rate.
    Each Morris trajectory block contains k+1 samples (where k = number
    of parameters). A block is discarded if any single sample fails (NaN).
    Expected retention:

        P(retention) = (1 - p)^(k+1)

    where p is the per-sample failure rate. At k=30 and p=0.05, retention
    is ~20%. Retention drops below 50% at p ≈ 2.2%. Always check NaN
    counts before interpreting sensitivity rankings. Recommended:
    num_iterations ≥ 100 for k > 20.

    Returns
    -------
    pd.DataFrame
        DataFrame with columns Feature, µ*, µ* conf, σ for each parameter.
        Also written to Output/CBP_ETJ_v2/Morris_MSSP_CBP_ETJ_SAF_v2{suffix}.xlsx.
    """
    import numpy as np
    import math
    from SALib.sample  import morris as morris_sample
    from SALib.analyze import morris as morris_analyze

    for p in model.parameters:
        if 'split' in str(p.name).lower() and 'fraction' in str(p.name).lower():
            lo, hi = p.distribution.lower, p.distribution.upper
            lo = max(lo, 0.10); hi = min(hi, 0.95)
            from chaospy import distributions as _shape
            p.distribution = _shape.Uniform(lo, hi)

    _F = bst.main_flowsheet
    try:
        _F.stream.dehyd_recycle.imol['g', 'Ethanol'] = 1e-6
    except Exception:
        pass

    np.random.seed()
    samples = model.sample(num_iterations, 'MORRIS', problem=problem, num_levels=6)
    model.load_samples(samples)

    from biosteam.evaluation._prediction import ConvergenceModel as _CM
    _orig_lr = _CM.load_responses
    def _stub(self):
        self.responses = set()
        self.data = {'samples': [], 'actual': {}, 'predicted': {}}
    _CM.load_responses = _stub
    try:
        model.evaluate(notify=500)
    finally:
        _CM.load_responses = _orig_lr

    mssp_col = ('-', f'{MSSP_COL} [USD/Gal]')
    if mssp_col not in model.table.columns:
        cands = [c for c in model.table.columns
                 if 'SAF' in str(c) or 'MSSP' in str(c) or 'selling' in str(c).lower()]
        mssp_col = cands[0] if cands else mssp_col
    Y_raw = model.table[mssp_col].to_numpy(dtype=float)

    k_plus_1 = samples.shape[0] // num_iterations
    n_traj   = len(Y_raw) // k_plus_1
    valid_mask = np.ones(n_traj, dtype=bool)
    for t in range(n_traj):
        block = Y_raw[t * k_plus_1 : (t + 1) * k_plus_1]
        if np.any(np.isnan(block)):
            valid_mask[t] = False
    n_valid = int(valid_mask.sum())
    if n_valid == 0:
        return pd.DataFrame({'Feature': problem['names'],
                             'mu_star': np.nan, 'mu_star_conf': np.nan, 'sigma': np.nan})

    valid_traj_indices = [t for t in range(n_traj) if valid_mask[t]]
    valid_idx = np.concatenate([
        np.arange(t * k_plus_1, (t + 1) * k_plus_1)
        for t in valid_traj_indices
    ])
    samples_valid = samples[valid_idx]
    Y = Y_raw[valid_idx]
    problem_valid = dict(problem); problem_valid['num_trajectories'] = n_valid

    Si = morris_analyze.analyze(problem_valid, samples_valid, Y,
                                conf_level=0.95, print_to_console=True)
    results_df = pd.DataFrame({
        'Feature': Si['names'],
        'µ*':      Si['mu_star'],
        'µ* conf': Si['mu_star_conf'],
        'σ':       Si['sigma'],
    })
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    suffix = f"_{output_suffix}" if output_suffix else ""
    results_df.to_excel(
        str(_OUTPUT_DIR / f"Morris_MSSP_CBP_ETJ_SAF_v2{suffix}.xlsx"),
        index=False,
    )
    return results_df
