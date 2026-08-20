#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ethanol_only_gsa.py
=====================================================
Global Sensitivity Analysis (GSA) — LHS Monte Carlo + Morris OAT screening
— for the ethanol-only pellet + CBP + distillation + biogas boiler/turbine
biorefinery (``ethanol_only_biorefinery_poplar.py`` +
``run_ethanol_only_mesp.py``'s Task 4/Task 5 pipeline).

Adapted from ``gsa_saf_hafi.py``'s ``Construct_Model_At_Scales_SAF``, with
the primary metric switched from MSSP [USD/gal SAF] to MESP [USD/gal
ethanol] and every ETJ-specific parameter (SAF/RN/RD/H2 price, ethanol
split fraction, R201/R202/R203 conversions + catalyst prices) dropped —
none of those units exist in the ethanol-only system. There is also no
ethanol *price* parameter: unlike the ETJ build (where ``ethanol_product``
is an exogenously-priced co-product), ethanol is this system's sole
solved-for product, so its price is MESP's output, not a GSA input.

Known LHS/Morris pitfall (already diagnosed elsewhere in this project):
``Run_Morris_SAF`` reuses the SAME ``bst.Model`` object as the LHS run and
calls ``model.evaluate()`` again, which overwrites ``model.table`` IN
PLACE. Any caller that reads ``model.table`` only after both have run gets
the Morris OAT trajectories, not the genuine LHS distribution. Fix baked
into ``run_ethanol_only_gsa`` below: ``model.table`` is copied to
``df_lhs`` immediately after the LHS call returns, before Morris ever
touches the model.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path


# ---------------------------------------------------------------------------
# Path bootstrap — identical ancestor-search strategy already used by
# scenario_ii_integration_driver.py / run_ethanol_only_mesp.py.
# ---------------------------------------------------------------------------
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


_HERE = Path(__file__).resolve().parent               # .../Poplar/scenario_ii_implementation
_POPLAR_DIR = _HERE.parent                              # .../Poplar
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ') / 'ATJ'

for _p in (str(_POPLAR_DIR), str(_CBP_BIOREFINERY), str(_ATJ_ROOT), str(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pandas as pd  # noqa: E402
import biosteam as bst  # noqa: E402
from biosteam.evaluation import Model, Metric  # noqa: E402
from chaospy import distributions as shape  # noqa: E402

from gsa_saf_hafi import (  # noqa: E402
    _widen_equipment_costs,
    _normalize_conversions,
    Run_simulation_SAF,
    Run_Morris_SAF,
)
from scenario_ii_gsa_sweep import add_scenario_ii_tier_a_gsa_parameters
from ethanol_only_biorefinery_poplar import build_ethanol_only_biorefinery
from pellet_scenario_poplar import apply_pellet_scenario
from pellet_train import set_pellet_price
from scenario_ii_integration_driver import (
    _apply_tier_a_task4_biogas_split_turbine,
    _apply_tier_a_task5_capex_fix,
)
from scenario_ii_resim_fix import resimulate_pellet_system_with_added_units
from parameters import (
    UNCERTAINTY_LB_MULT,
    UNCERTAINTY_UB_MULT,
    EQUIP_COST_WIDEN_FACTOR,
    ETHANOL_DENSITY_KGGAL,
    OPERATING_HOURS,
    POPLAR_BTR_TONS_PER_KG,
)

__all__ = ('Construct_Ethanol_Only_Model', 'build_ethanol_only_tier_a_system',
           'run_ethanol_only_gsa')

# EIA 2024 average wood pellet price range, $217-239/metric ton (average
# $227/ton) -> USD/kg by dividing by 1000 kg/metric ton. Replaces the
# Lynd-2017-derived PELLET_PRICE_2024 ($0.331/kg) as this analysis's pellet
# price basis, at the user's request.
PELLET_PRICE_EIA_2024_LB  = 217 / 1000   # USD/kg
PELLET_PRICE_EIA_2024_AVG = 227 / 1000   # USD/kg
PELLET_PRICE_EIA_2024_UB  = 239 / 1000   # USD/kg


def build_ethanol_only_tier_a_system(pellet_price: float = PELLET_PRICE_EIA_2024_AVG):
    """
    Build the converged ethanol-only + pellet + Task4 (biogas
    boiler/turbine split) + Task5 (CAPEX fix) system — the exact pipeline
    ``run_ethanol_only_mesp.py`` uses, minus the final MESP print/return.

    Returns
    -------
    (pellet_result, report)
        ``pellet_result`` : dict from ``apply_pellet_scenario``, with
        ``'sys'``/``'tea'`` re-pointed post-splice.
        ``report`` : dict, Tier A diagnostics (Task4/Task5), suitable as
        the ``tier_a_report`` argument to
        ``add_scenario_ii_tier_a_gsa_parameters``.
    """
    baseline_result = build_ethanol_only_biorefinery()
    pellet_result = apply_pellet_scenario(baseline_result, pellet_price=pellet_price)

    FE = pellet_result['F']
    report = {}
    # Task 5 first (matches scenario_ii_integration_driver.py's own
    # ordering) — corrects BT.installed_cost before Task 4 splices new
    # units onto the same BT object.
    _apply_tier_a_task5_capex_fix(FE, report)
    task4_result = _apply_tier_a_task4_biogas_split_turbine(FE, report)

    new_units = []
    if task4_result is not None:
        splitter, turbine_train = task4_result
        if splitter is not None:
            new_units.append(splitter)
        if isinstance(turbine_train, dict):
            new_units.extend(
                u for u in turbine_train.values() if hasattr(u, 'ID')
            )

    resimulate_pellet_system_with_added_units(pellet_result, new_units)

    return pellet_result, report


def Construct_Ethanol_Only_Model(pellet_result, tier_a_report, feedstock_name='poplar'):
    """
    Build a ``bst.Model`` for GSA on the converged ethanol-only + pellet +
    Tier A system, with MESP as the primary metric.

    Parameters
    ----------
    pellet_result : dict
        Converged result from ``build_ethanol_only_tier_a_system`` (or
        equivalently ``apply_pellet_scenario`` + Task4/Task5 +
        ``resimulate_pellet_system_with_added_units``).
    tier_a_report : dict
        Tier A diagnostics dict (from the same pipeline call); passed
        through to ``add_scenario_ii_tier_a_gsa_parameters``.
    feedstock_name : str
        Stream ID of the feedstock stream.

    Returns
    -------
    bst.Model
    """
    FE = pellet_result['F']
    tea = pellet_result['tea']
    integrated_sys = pellet_result['sys']
    ethanol_stream = FE.stream.ethanol
    lignocellulose = FE.stream[feedstock_name]

    # ------------------------------------------------------------------
    # Metrics
    # MESP must be evaluated BEFORE IRR: solve_price() sets
    # ethanol_stream.price as a side effect that solve_IRR() depends on
    # to compute IRR at the break-even price for that sample (same
    # ordering rationale as the existing MSSP/IRR pattern in
    # gsa_saf_hafi.py's Construct_Model_At_Scales_SAF).
    # ------------------------------------------------------------------
    MESP = lambda: tea.solve_price(ethanol_stream) * ETHANOL_DENSITY_KGGAL
    IRR = lambda: tea.solve_IRR()
    utility_cost = lambda: tea.utility_cost / 1e6
    payback_period = lambda: tea.TCI / (tea.sales - tea.AOC)
    PBP = lambda: tea.PBP
    ethanol_production = lambda: (
        ethanol_stream.F_mass / ETHANOL_DENSITY_KGGAL * OPERATING_HOURS / 1e6
    )

    metrics = (
        # Name contains "selling price" deliberately -- Run_Morris_SAF's
        # response-vector extraction (gsa_saf_hafi.py:960-972) hardcodes a
        # lookup for a column matching 'SAF'/'MSSP'/'selling' (its intended
        # generic fallback path when the exact MSSP_COL name isn't found);
        # this metric name is chosen so that fallback finds MESP's column
        # correctly instead of raising KeyError.
        Metric('Minimum ethanol selling price', MESP, 'USD/Gal'),
        Metric('Internal rate of return', IRR, '%'),
        Metric('Utility cost', utility_cost, '10^6 USD/yr'),
        Metric('Payback period', payback_period, 'yr'),
        Metric('PBP_BST', PBP, 'yr'),
        Metric('Ethanol production', ethanol_production, 'MM Gal/yr'),
    )

    # ------------------------------------------------------------------
    # Model and default equipment cost parameters
    # ------------------------------------------------------------------
    model = Model(integrated_sys, metrics)
    model.load_default_parameters(lignocellulose, operating_days=False)
    _widen_equipment_costs(model, factor=EQUIP_COST_WIDEN_FACTOR)

    # Purge auto-registered price/flow params re-registered manually below
    # (feedstock price + throughput + pellet price). No SAF/RN/RD/
    # ethanol_product/Hydrogen_In to purge — none of those streams exist
    # in this system.
    pellet_bagged = pellet_result['pellet_streams']['pellet_bagged']
    _purge_ids = {feedstock_name, pellet_bagged.ID}
    model._parameters = [
        p for p in model._parameters
        if not (hasattr(p.element, 'ID') and p.element.ID in _purge_ids)
    ]

    # ------------------------------------------------------------------
    # Feedstock selling price — isolated parameter
    # Uniform($50-100/dry short ton), converted to the model's USD/kg
    # price units the same way the baseline poplar price already is
    # elsewhere in this codebase (divide by POPLAR_BTR_TONS_PER_KG, the
    # kg-per-short-ton conversion factor) -- NOT gsa_saf_hafi.py's literal
    # Uniform(50,100) USD/kg, which is 650-1300x the real ~$0.077/kg
    # baseline and swamps every other GSA parameter.
    # ------------------------------------------------------------------
    lb_FEEDSTOCK = 50 / POPLAR_BTR_TONS_PER_KG   # USD/kg (from $50/dry ton)
    ub_FEEDSTOCK = 100 / POPLAR_BTR_TONS_PER_KG   # USD/kg (from $100/dry ton)

    @model.parameter(
        element=lignocellulose,
        kind='isolated',
        units='USD/kg',
        distribution=shape.Uniform(lb_FEEDSTOCK, ub_FEEDSTOCK),
    )
    def set_FEEDSTOCK_price(lignocellulose_price):
        lignocellulose.price = lignocellulose_price

    # ------------------------------------------------------------------
    # Fermentation reaction conversions — coupled parameters
    # All R337 fermentation reactions, ±10% triangular. Closure fix:
    # zz=k captures reaction by value.
    # ------------------------------------------------------------------
    for k in FE.unit.R337.fermentation:
        zz = k
        lb = k.X * UNCERTAINTY_LB_MULT
        ub = min(1.0, k.X * UNCERTAINTY_UB_MULT)

        @model.parameter(
            element=k.to_df()["Stoichiometry (by mol)"][0],
            kind='coupled',
            distribution=shape.Triangle(lb, k.X, ub),
        )
        def set_fermentation_conversion(conversion, _rxn=zz):
            _rxn.X = conversion

    # ------------------------------------------------------------------
    # Solubilization reaction conversions — coupled parameters
    # ------------------------------------------------------------------
    for k in FE.unit.R337.solubilization:
        zz = k
        lb = k.X * UNCERTAINTY_LB_MULT
        ub = min(1.0, k.X * UNCERTAINTY_UB_MULT)

        @model.parameter(
            element=k.to_df()["Stoichiometry (by mol)"][0],
            kind='coupled',
            distribution=shape.Triangle(lb, k.X, ub),
        )
        def set_solubilization_conversion(conversion, _rxn=zz):
            _rxn.X = conversion

    # ------------------------------------------------------------------
    # Pre-_run() normalization spec on R337 (idempotent re-registration).
    # ------------------------------------------------------------------
    R337 = FE.unit.R337
    R337.specifications = [
        s for s in R337.specifications
        if getattr(s, '__name__', '') != '_renormalize_R337_conversions'
    ]
    R337.run_after_specifications = False  # specs fire BEFORE _run()

    @R337.add_specification(run=False)
    def _renormalize_R337_conversions(_R337=R337):
        _normalize_conversions(_R337.solubilization)
        _normalize_conversions(_R337.fermentation)

    # ------------------------------------------------------------------
    # Feedstock throughput — coupled parameter
    # ------------------------------------------------------------------
    lb_tp = lignocellulose.F_mass * UNCERTAINTY_LB_MULT
    ub_tp = lignocellulose.F_mass * UNCERTAINTY_UB_MULT

    @model.parameter(
        element=lignocellulose,
        kind='coupled',
        distribution=shape.Triangle(lb_tp, lignocellulose.F_mass, ub_tp),
    )
    def set_crushing_capacity(capacity):
        lignocellulose.F_mass = capacity

    # ------------------------------------------------------------------
    # Pellet selling price — isolated parameter
    # Triangle($217-239/metric ton, avg $227/ton -> $/kg), EIA 2024 wood
    # pellet price range. Isolated: price change affects revenue only,
    # not mass/energy balances, so re-simulation is not needed.
    # ------------------------------------------------------------------
    @model.parameter(
        element=pellet_bagged,
        kind='isolated',
        units='USD/kg',
        distribution=shape.Triangle(
            PELLET_PRICE_EIA_2024_LB, PELLET_PRICE_EIA_2024_AVG, PELLET_PRICE_EIA_2024_UB,
        ),
    )
    def set_pellet_price_param(price, _s=pellet_bagged):
        set_pellet_price({'pellet_bagged': _s}, price=price)

    # ------------------------------------------------------------------
    # Biogas boiler/turbine split fraction (Task 4) — reused unmodified.
    # ------------------------------------------------------------------
    add_scenario_ii_tier_a_gsa_parameters(
        model, pellet_result, tier_a_report, split_half_width=0.10,
    )

    return model


def run_ethanol_only_gsa(
    N_samples: int = 2000,
    morris_iterations: int = 300,
    pellet_price: float = PELLET_PRICE_EIA_2024_AVG,
):
    """
    End-to-end ethanol-only GSA: build the converged system, construct the
    ``bst.Model``, run LHS Monte Carlo, capture the genuine LHS table
    BEFORE Morris runs, then run Morris OAT screening.

    Returns
    -------
    dict with keys: model, pellet_result, report, df_lhs, morris_results
    """
    pellet_result, report = build_ethanol_only_tier_a_system(pellet_price=pellet_price)
    model = Construct_Ethanol_Only_Model(pellet_result, tier_a_report=report)

    sim = Run_simulation_SAF(model, N_samples=N_samples, rule='L')

    # Capture the genuine LHS table NOW, before Run_Morris_SAF reuses this
    # same model object and overwrites model.table in place.
    df_lhs = model.table.copy()

    _, problem, _ = sim
    morris_results = Run_Morris_SAF(model, problem, num_iterations=morris_iterations)

    df_lhs.to_csv('ethanol_only_gsa_lhs_results.csv')
    if isinstance(morris_results, pd.DataFrame):
        morris_results.to_csv('ethanol_only_gsa_morris_results.csv')

    mesp_cols = [c for c in df_lhs.columns if 'selling price' in str(c).lower()]
    if mesp_cols:
        s = df_lhs[mesp_cols[0]]
        print(
            f"MESP (LHS, N={N_samples}) summary: "
            f"mean={s.mean():.3f}  median={s.median():.3f}  "
            f"min={s.min():.3f}  max={s.max():.3f}  std={s.std():.3f}"
        )

    return dict(
        model         = model,
        pellet_result = pellet_result,
        report        = report,
        df_lhs        = df_lhs,
        morris_results = morris_results,
    )


if __name__ == '__main__':
    _t0 = time.time()
    _result = run_ethanol_only_gsa()
    print(f"Ethanol-only GSA completed in {(time.time()-_t0)/60:.1f} minutes")
