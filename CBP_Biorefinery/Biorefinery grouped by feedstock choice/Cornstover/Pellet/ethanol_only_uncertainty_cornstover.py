#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ethanol_only_uncertainty_cornstover.py
========================================
(v2 -- full-system parameter coverage, per gsa_saf_hafi.py conventions)

Latin Hypercube Sampling (LHS) uncertainty analysis for the corn stover
ethanol-only Kubis-basis Scenario II system built by
``ethanol_only_mesp_cornstover.py``.

WHAT CHANGED FROM v1 (the hand-picked-5-parameters version)
-------------------------------------------------------------------------
v1 only varied 5 manually-chosen parameters (feedstock/electricity/NG/
pellet price, CEPCI). That missed the bulk of the system's real
uncertainty: every other priced stream, every unit whose costing uses the
older ``@cost``-decorator style, and every R337 fermentation/
solubilization reaction conversion. This version uses BioSTEAM's own
``Model.load_default_parameters()`` (the same mechanism ``gsa_saf_hafi.py``
uses for the SAF pathway) to auto-register:
  - Cost-item coefficients for ``@cost``-decorated units (e.g. CBP
    disc mill, boiler/pellet-train units) -- NOT standard-costed units
    like distillation columns or heat exchangers, which don't expose a
    ``cost_items`` dict this scans. This is a real BioSTEAM API
    limitation, not something this script works around -- see the
    ``add_all_cost_item_params`` source, confirmed directly.
  - Every feed AND product stream's price.
  - Electricity price and every heat-utility agent's price.
  - Feedstock flow rate and income tax.
Then, exactly like ``gsa_saf_hafi.py`` does for its own reactors, this
adds the R337 fermentation + solubilization reaction conversions manually
(``load_default_parameters`` does NOT cover reaction conversions at all),
with the same renormalization specification to keep multi-reaction
conversions inside a feasible simplex.

Purge/override decisions (mirroring gsa_saf_hafi.py's own
purge-and-diagnose pattern, not silently deviating from it)
-------------------------------------------------------------------------
- ``ethanol_product``'s auto-registered price parameter is REMOVED
  entirely (not re-added) -- its price is the SOLVED metric target
  (``tea.solve_price``) each sample, not an independent uncertain input.
  Leaving it in would silently double-purpose a "parameter" whose sampled
  value gets overwritten every evaluation, producing a meaningless column
  in the results.
- Electricity price and pellet price are purged from the auto set and
  RE-REGISTERED with better-sourced bounds (Hafi Parameters.xlsx Triangle
  for electricity; gsa_saf_hafi.py's own Lynd/WPU0812-sourced Triangle for
  pellet price) rather than the generic auto ±10%.
- Natural gas price: FE.BT.natural_gas_price is a distinct attribute from
  BioSTEAM's generic 'natural_gas' heating-agent price that
  ``add_heat_utility_price_params`` may also auto-register (these are
  two different costing mechanisms -- confirmed by inspecting BT's own
  cost accounting pattern for its actual NG makeup purchase vs. a generic
  heating-agent regeneration price). Both diagnostic CSVs (before/after
  purge) are saved so you can directly verify which is which for your
  specific unit classes rather than trusting this script's assumption
  blindly.
- CEPCI is added manually -- not covered by ``load_default_parameters``
  at all.

Known BioSTEAM 2.44.3 evaluate() bug, defensively worked around
-------------------------------------------------------------------------
``gsa_saf_hafi.py``'s ``Run_simulation_SAF`` documents a real failure
mode: ``model.evaluate()`` builds a ``ConvergenceModel`` that compares
recycle-variable counts across two internal simulate() calls, which can
raise a ``ValueError`` after certain system reconfigurations change that
count. v1 of this script didn't hit this (build_etj=False skips the exact
M_ETJ_WWT rewiring gsa_saf_hafi.py flags as the trigger), but this
version adds far more parameters and specifications (reaction
renormalization, more cost items), so the same defensive
``load_responses`` stub is applied here too, exactly as in that file.

Run as a script
----------------
::

    python ethanol_only_uncertainty_cornstover.py
"""

from __future__ import annotations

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


_HERE = Path(__file__).resolve().parent
_CORNSTOVER_DIR = _HERE.parent
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ') / 'ATJ'
# *** VERIFY/EDIT THIS PATH *** -- same shared-modules location as the
# other Pellet-folder scripts.
_SHARED_MODULES_DIR = _CBP_BIOREFINERY / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation'
_OUTPUT_DIR = _CBP_BIOREFINERY / 'Output' / 'corn_stover_kubis_2019'

for _p in (str(_CORNSTOVER_DIR), str(_CBP_BIOREFINERY), str(_ATJ_ROOT),
           str(_HERE), str(_SHARED_MODULES_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import biosteam as bst  # noqa: E402
from chaospy import distributions as shape  # noqa: E402
import pandas as pd  # noqa: E402

from ethanol_only_mesp_cornstover import (  # noqa: E402
    solve_ethanol_only_mesp_with_scenario_ii,
)
from parameters import (  # noqa: E402
    ETHANOL_DENSITY_KGL, LITER_PER_GALLON,
    UNCERTAINTY_LB_MULT, UNCERTAINTY_UB_MULT,
    EQUIP_COST_DEFAULT_FACTOR, EQUIP_COST_WIDEN_FACTOR,
)

ETHANOL_DENSITY_KGGAL = LITER_PER_GALLON * ETHANOL_DENSITY_KGL

# Hafi Parameters.xlsx documented bounds for electricity price (System:
# Overall, Distribution: Triangle). Baseline re-centered on the value this
# run actually uses (0.0813) rather than Hafi's own baseline (0.0826).
_ELECTRICITY_PRICE_LB = 0.0641
_ELECTRICITY_PRICE_UB = 0.1798

# Pellet price bounds, same basis gsa_saf_hafi.py uses for its own pellet
# price parameter: low = sweep floor, mode = Lynd 2017 (2014$), high =
# WPU0812-inflation-adjusted (2024$). Reused as-is for direct comparability
# with the SAF-pathway study rather than re-deriving Kubis-specific bounds.
_PELLET_PRICE_LB = 0.050
_PELLET_PRICE_MODE = 0.180
_PELLET_PRICE_UB = 0.331


# ---------------------------------------------------------------------------
# Reaction-conversion normalization -- copied from gsa_saf_hafi.py verbatim,
# same rationale: independently-perturbed reactions sharing a reactant can
# sum to >100% conversion, which thermosteam rejects. This rescales each
# group proportionally to stay inside the feasible simplex.
# ---------------------------------------------------------------------------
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


def _widen_equipment_costs(model, factor=EQUIP_COST_DEFAULT_FACTOR):
    """
    Replace ±10% triangular distributions on equipment base-cost
    parameters with ±factor distributions -- same helper as
    gsa_saf_hafi.py, reused verbatim (including that file's own call-site
    factor choice, EQUIP_COST_WIDEN_FACTOR, not the more conservative
    EQUIP_COST_DEFAULT_FACTOR the docstring there describes -- kept
    identical here for direct comparability with the SAF-pathway study,
    not silently "corrected").
    """
    n_widened = 0
    for p in model.parameters:
        if 'base cost' not in str(p.name).lower():
            continue
        try:
            mid = (p.distribution.lower + p.distribution.upper) / 2
        except Exception:
            continue
        p.distribution = shape.Triangle(mid * (1 - factor), mid, mid * (1 + factor))
        n_widened += 1
    print(f"  _widen_equipment_costs: widened {n_widened} base cost parameters "
          f"to +/-{factor*100:.0f}%")


def _dump_parameters(model, filename):
    rows = []
    for p in model._parameters:
        rows.append({
            'element_type': type(p.element).__name__,
            'element_id': getattr(p.element, 'ID', str(p.element)),
            'param_name': p.name,
            'units': getattr(p, 'units', ''),
            'distribution': str(getattr(p, 'distribution', '')),
        })
    df = pd.DataFrame(rows)
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = _OUTPUT_DIR / filename
    df.to_csv(str(path), index=False)
    print(f"  {len(rows)} parameters -> {path}")
    return df


def print_baseline_report(pellet_price: float = None,
                           run_tier_a_resimulate: bool = True,
                           save_to_excel: bool = True,
                           output_dir=None):
    """
    Print a baseline (deterministic, no Monte Carlo) report for the corn
    stover ethanol-only Kubis-basis Scenario II system.

    Calls ``solve_ethanol_only_mesp_with_scenario_ii`` directly -- the
    same call ``build_model()`` makes before wrapping the system in a
    ``bst.Model`` -- so this runs in seconds, not the minutes/hours the
    full 2000-sample LHS analysis takes. That function already prints its
    own before/after Tier A MESP block; this adds IRR, payback period, and
    the TEA/cost-basis figures needed for a direct point-comparison
    against Kubis et al. 2023 Scenario II Table values, in the same report
    style.
    """
    kwargs = {}
    if pellet_price is not None:
        kwargs['pellet_price'] = pellet_price

    result = solve_ethanol_only_mesp_with_scenario_ii(
        run_tier_a_resimulate=run_tier_a_resimulate, **kwargs
    )
    pellet_result = result['pellet_result']
    FE = pellet_result['F']
    tea = pellet_result['tea']
    corn_stover_stream = FE.stream.corn_stover
    pellet_bagged = pellet_result['pellet_streams']['pellet_bagged']

    # MESP is already solved (post-Tier A) inside
    # solve_ethanol_only_mesp_with_scenario_ii and left on
    # ethanol_product.price -- solve_IRR/payback off that same break-even
    # price, same ordering rule as build_model()'s metrics.
    mesp_gal = result['ethanol_MESP_gal_after_tier_a']
    irr = tea.solve_IRR()
    payback = tea.TCI / (tea.sales - tea.AOC)

    print("\n" + "=" * 70)
    print("BASELINE REPORT -- Corn Stover Ethanol-Only (Kubis basis, Scenario II)")
    print("=" * 70)
    print(f"  Ethanol MESP:              ${mesp_gal:.3f}/gal")
    print(f"  Internal rate of return:   {irr * 100:.2f}%")
    print(f"  Payback period:            {payback:.2f} yr")
    print("=" * 70)
    print(f"  TCI:              ${tea.TCI:,.0f}")
    print(f"  AOC:              ${tea.AOC:,.0f}")
    print(f"  Sales:            ${tea.sales:,.0f}")
    print("=" * 70)
    print(f"  Corn stover price: ${corn_stover_stream.price:.5f}/kg "
          f"({corn_stover_stream.F_mass:,.0f} kg/hr)")
    print(f"  Pellet price:      ${pellet_bagged.price:.5f}/kg "
          f"({pellet_bagged.F_mass:,.0f} kg/hr)")
    print(f"  Electricity price: ${bst.settings.electricity_price:.5f}/kWh")
    print(f"  NG price (BT):     ${FE.BT.natural_gas_price:.5f}/kg")
    print(f"  CEPCI:             {bst.settings.CEPCI:.1f}")
    print("=" * 70)

    if save_to_excel:
        out_dir = Path(output_dir) if output_dir else _OUTPUT_DIR
        out_dir.mkdir(parents=True, exist_ok=True)
        try:
            xlsx_path = out_dir / 'ethanol_only_baseline_report.xlsx'
            tea.save_report(str(xlsx_path))
            print(f"Full TEA report (Excel) saved: {xlsx_path}")
        except Exception as e:
            print(f"  NOTE: tea.save_report() Excel export failed ({e!r}) -- "
                  f"likely the graphviz 'dot'-binary-not-on-PATH issue noted "
                  f"elsewhere in this codebase.")

    return {
        'mesp_gal': mesp_gal,
        'irr': irr,
        'payback': payback,
        'tea': tea,
        'result': result,
    }


def build_model(pellet_price: float = None, run_tier_a_resimulate: bool = True):
    """
    Build the corn stover ethanol-only Kubis-basis Scenario II system ONCE,
    then wrap it in a ``bst.Model`` with FULL-SYSTEM parameter coverage.
    """
    kwargs = {}
    if pellet_price is not None:
        kwargs['pellet_price'] = pellet_price
    baseline_result = solve_ethanol_only_mesp_with_scenario_ii(
        run_tier_a_resimulate=run_tier_a_resimulate, **kwargs
    )
    pellet_result = baseline_result['pellet_result']
    FE = pellet_result['F']
    tea = pellet_result['tea']
    ethanol_product = FE.stream.ethanol_product
    corn_stover_stream = FE.stream.corn_stover
    pellet_bagged = pellet_result['pellet_streams']['pellet_bagged']

    baseline_electricity_price = bst.settings.electricity_price
    baseline_ng_price = FE.BT.natural_gas_price
    baseline_cepci = bst.settings.CEPCI

    model = bst.Model(tea.system)

    # ------------------------------------------------------------------
    # Step 1: auto-register the full default parameter set.
    # ------------------------------------------------------------------
    print("\n" + "=" * 70)
    print("Loading default parameters (cost items, all stream prices, "
          "electricity/heat-utility prices, feedstock flow rate, income tax)")
    print("=" * 70)
    model.load_default_parameters(corn_stover_stream, operating_days=False)
    _dump_parameters(model, 'parameters_before_purge.csv')

    # ------------------------------------------------------------------
    # Step 2: purge ethanol_product's auto price param -- it's the solved
    # metric target, not an independent input.
    # ------------------------------------------------------------------
    _purge_ids = {'ethanol_product'}
    before_n = len(model._parameters)
    model._parameters = [
        p for p in model._parameters
        if not (hasattr(p.element, 'ID') and p.element.ID in _purge_ids)
    ]
    print(f"  Purged ethanol_product price param: "
          f"{before_n - len(model._parameters)} removed")

    # ------------------------------------------------------------------
    # Step 3: purge auto electricity + pellet price params, re-register
    # with better-sourced bounds.
    # ------------------------------------------------------------------
    before_n = len(model._parameters)
    model._parameters = [
        p for p in model._parameters
        if not (
            (hasattr(p.element, 'ID') and p.element.ID == 'pellet_bagged')
            or (isinstance(p.element, str) and p.element == 'Electricity')
        )
    ]
    print(f"  Purged auto electricity + pellet_bagged price params: "
          f"{before_n - len(model._parameters)} removed (re-registering below)")

    @model.parameter(
        name='Electricity price', units='USD/kWh',
        distribution=shape.Triangle(
            _ELECTRICITY_PRICE_LB, baseline_electricity_price, _ELECTRICITY_PRICE_UB,
        ),
        baseline=baseline_electricity_price,
    )
    def set_electricity_price(price):
        bst.settings.electricity_price = price

    @model.parameter(
        name='Pellet price', element=pellet_bagged, units='USD/kg',
        distribution=shape.Triangle(_PELLET_PRICE_LB, _PELLET_PRICE_MODE, _PELLET_PRICE_UB),
        baseline=pellet_bagged.price,
    )
    def set_pellet_price(price):
        pellet_bagged.price = price

    # ------------------------------------------------------------------
    # Step 4: natural gas price. FE.BT.natural_gas_price is BT's OWN
    # direct fuel-purchase cost attribute, distinct from any generic
    # 'natural_gas' heating-agent regeneration price load_default_parameters
    # may also have auto-registered. Purge any auto 'natural_gas' agent
    # price defensively, then register BT's own attribute explicitly.
    # ------------------------------------------------------------------
    before_n = len(model._parameters)
    model._parameters = [
        p for p in model._parameters
        if not (isinstance(p.element, str) and p.element == 'natural_gas')
    ]
    n_ng_purged = before_n - len(model._parameters)
    if n_ng_purged:
        print(f"  Purged {n_ng_purged} auto 'natural_gas' heating-agent "
              f"price param(s) -- using BT.natural_gas_price explicitly instead")

    @model.parameter(
        name='Natural gas price', element=FE.BT, units='USD/kg',
        distribution=shape.Uniform(
            baseline_ng_price * UNCERTAINTY_LB_MULT,
            baseline_ng_price * UNCERTAINTY_UB_MULT,
        ),
        baseline=baseline_ng_price,
    )
    def set_ng_price(price):
        FE.BT.natural_gas_price = price

    # ------------------------------------------------------------------
    # Step 5: CEPCI -- not covered by load_default_parameters at all.
    # ------------------------------------------------------------------
    @model.parameter(
        name='CEPCI', units='-',
        distribution=shape.Uniform(
            baseline_cepci * UNCERTAINTY_LB_MULT,
            baseline_cepci * UNCERTAINTY_UB_MULT,
        ),
        baseline=baseline_cepci,
    )
    def set_cepci(value):
        bst.settings.CEPCI = value

    # ------------------------------------------------------------------
    # Step 6: R337 fermentation + solubilization reaction conversions --
    # NOT covered by load_default_parameters. Mirrors gsa_saf_hafi.py.
    # ------------------------------------------------------------------
    R337 = FE.R337
    n_rxn_params = 0
    for k in R337.fermentation:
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
        n_rxn_params += 1

    for k in R337.solubilization:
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
        n_rxn_params += 1

    print(f"  Added {n_rxn_params} R337 fermentation/solubilization "
          f"reaction conversion parameters")

    R337.specifications = [
        s for s in R337.specifications
        if getattr(s, '__name__', '') != '_renormalize_R337_conversions'
    ]
    R337.run_after_specifications = False

    @R337.add_specification(run=False)
    def _renormalize_R337_conversions(_R337=R337):
        _normalize_conversions(_R337.solubilization)
        _normalize_conversions(_R337.fermentation)

    # ------------------------------------------------------------------
    # Step 7: widen auto-registered equipment base-cost distributions.
    # ------------------------------------------------------------------
    _widen_equipment_costs(model, factor=EQUIP_COST_WIDEN_FACTOR)

    _dump_parameters(model, 'parameters_after_purge.csv')
    print(f"\nTotal parameters in model: {len(model.parameters)}")
    print("=" * 70 + "\n")

    # ------------------------------------------------------------------
    # Metrics: Ethanol MESP, IRR, Payback period -- same KPI set
    # Visualization_SAF plots for the SAF pathway, adapted here.
    #
    # ORDER MATTERS: MESP must be registered (and therefore evaluated)
    # BEFORE IRR. tea.solve_price() sets ethanol_product.price as a side
    # effect; tea.solve_IRR() then reports the IRR AT that break-even
    # price. If IRR were evaluated first, it would use whatever price was
    # last set by a previous sample (or the build-time default), giving
    # misleading IRR values -- same caveat gsa_saf_hafi.py documents for
    # its own MSSP-then-IRR ordering.
    # ------------------------------------------------------------------
    @model.metric(name='Ethanol MESP', units='USD/gal')
    def get_ethanol_MESP():
        price_kg = tea.solve_price(ethanol_product)
        ethanol_product.price = price_kg  # must precede solve_IRR()
        return price_kg * ETHANOL_DENSITY_KGGAL

    @model.metric(name='Internal rate of return', units='%')
    def get_IRR():
        # NOT pre-multiplied by 100: matches gsa_saf_hafi.py's own
        # convention, where tk.PercentFormatter(1, decimals=0) in the
        # plotting code expects a 0-1 fraction to render as a percentage.
        return tea.solve_IRR()

    @model.metric(name='Payback period', units='yr')
    def get_payback_period():
        return tea.TCI / (tea.sales - tea.AOC)

    return model, baseline_result


def run_uncertainty_analysis(N_samples: int = 2000, rule: str = 'L',
                              pellet_price: float = None,
                              run_tier_a_resimulate: bool = True):
    """
    Build the model, draw N_samples via Latin Hypercube Sampling, evaluate
    every sample, print/save the model report, and rank parameters by
    Spearman correlation against the ethanol MESP metric.
    """
    model, baseline_result = build_model(
        pellet_price=pellet_price, run_tier_a_resimulate=run_tier_a_resimulate,
    )

    print(f"Sampling N={N_samples} via Latin Hypercube (rule='{rule}') ...")
    samples = model.sample(N=N_samples, rule=rule)
    model.load_samples(samples)

    print(f"Evaluating {N_samples} samples (re-solves ethanol MESP each "
          f"time -- this is the slow part, and much slower now with the "
          f"full parameter set) ...")

    from biosteam.evaluation._prediction import ConvergenceModel as _CM
    _orig_load_responses = _CM.load_responses

    def _stub(self):
        self.responses = set()
        self.data = {'samples': [], 'actual': {}, 'predicted': {}}
    _CM.load_responses = _stub
    try:
        model.evaluate(notify=500)
    finally:
        _CM.load_responses = _orig_load_responses

    table = model.table
    metric_col = table.columns[-1]
    n_ok = table[metric_col].notna().sum()
    print(f"  {n_ok}/{N_samples} samples converged successfully.")

    # ------------------------------------------------------------------
    # Model report
    # ------------------------------------------------------------------
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    table_path = _OUTPUT_DIR / 'ethanol_only_UA_model_table.xlsx'
    table.to_excel(str(table_path))
    describe_path = _OUTPUT_DIR / 'ethanol_only_UA_description.xlsx'
    table.describe().to_excel(str(describe_path))
    print(f"\nModel table (all {N_samples} LHS samples + metric) saved: "
          f"{table_path}")
    print(f"Model table summary statistics saved: {describe_path}")

    try:
        tea = baseline_result['pellet_result']['tea']
        report_path = _OUTPUT_DIR / 'ethanol_only_baseline_report.xlsx'
        tea.save_report(str(report_path))
        print(f"Baseline system report saved: {report_path}")
    except Exception as e:
        print(f"  WARNING: tea.save_report() failed ({e!r}) -- likely the "
              f"graphviz `dot`-binary-not-on-PATH issue already noted "
              f"elsewhere in this codebase. Model table above still has "
              f"the full UA results regardless.")

    # ------------------------------------------------------------------
    # Top drivers: Spearman rank correlation vs. the ethanol MESP metric
    # ------------------------------------------------------------------
    df_rho, df_p = model.spearman_r(filter='omit nan')
    rho_metric_col = df_rho.columns[0]
    df_rho_sorted = df_rho.reindex(
        df_rho[rho_metric_col].abs().sort_values(ascending=False).index
    )

    print("\n" + "=" * 70)
    print("TOP DRIVERS OF ETHANOL MESP (Spearman rank correlation, |rho| desc)")
    print("=" * 70)
    for param_key, rho in df_rho_sorted[rho_metric_col].items():
        p_val = df_p.loc[param_key, rho_metric_col]
        param_name = param_key[1] if isinstance(param_key, tuple) else param_key
        print(f"  {param_name:<40} rho = {rho:+.3f}   (p = {p_val:.4g})")
    print("=" * 70)

    rho_path = _OUTPUT_DIR / 'ethanol_only_UA_spearman.xlsx'
    with pd.ExcelWriter(str(rho_path)) as writer:
        df_rho_sorted.to_excel(writer, sheet_name='Spearman rho')
        df_p.to_excel(writer, sheet_name='Spearman p-value')
    print(f"\nSpearman correlation table saved: {rho_path}")

    try:
        import matplotlib.pyplot as plt
        bst.plots.plot_spearman_1d(
            df_rho[rho_metric_col],
            index=[p.describe() for p in model.parameters],
            name='Ethanol MESP [USD/gal]',
            top=20,
        )
        plot_path = _OUTPUT_DIR / 'ethanol_only_UA_spearman_plot.png'
        plt.savefig(str(plot_path), dpi=150, bbox_inches='tight')
        plt.close()
        print(f"Spearman plot saved (top 20 parameters): {plot_path}")
    except Exception as e:
        print(f"  WARNING: Spearman plot failed ({e!r}) -- the printed "
              f"and saved rho table above still has the full ranking.")

    # ------------------------------------------------------------------
    # KPI distribution plots (KDE PDF/CDF for MESP, IRR, payback period)
    # + per-KPI Spearman tornado plots -- see Visualization() below,
    # adapted from Visualization_SAF() in cbp_etj_biorefinery_cornstover.py.
    # ------------------------------------------------------------------
    try:
        Visualization(model, name='ethanol_only_kubis')
    except Exception as e:
        print(f"  WARNING: Visualization() failed ({e!r}) -- the model "
              f"table and Spearman results above are still complete and "
              f"saved; only the KDE/tornado plots are affected.")

    return {
        'model': model,
        'baseline_result': baseline_result,
        'table': table,
        'spearman_rho': df_rho_sorted,
        'spearman_p': df_p,
    }


def Visualization(model, name, output_dir=None):
    """
    Generate KDE uncertainty plots and Spearman sensitivity analysis for
    the corn stover ethanol-only Kubis-basis Scenario II system.

    Adapted from ``Visualization_SAF()`` in
    ``cbp_etj_biorefinery_cornstover.py`` (the SAF-pathway equivalent) --
    same plot types (CDF/PDF pairs + Spearman tornado), same CVaR
    convention, just retargeted at the three KPIs this model actually
    tracks: Ethanol MESP (in place of MSSP), Internal rate of return,
    and Payback period.

    Produces:
      - Ethanol MESP CDF and PDF
      - IRR CDF and PDF
      - Payback period CDF and PDF
      - Spearman rank correlation tornado plot for each of the three KPIs

    Parameters
    ----------
    model : bst.Model
        BioSTEAM uncertainty model after running model.evaluate().
    name : str
        Run identifier appended to all output filenames.
    output_dir : str, optional
        Directory for output files. Defaults to _OUTPUT_DIR (created if
        it does not exist).
    """
    import os
    import matplotlib.pyplot as plt
    import seaborn as sns
    import matplotlib.ticker as tk

    if output_dir is None:
        output_dir = str(_OUTPUT_DIR)
    os.makedirs(output_dir, exist_ok=True)

    df2 = model.table

    def safe_describe(q):
        try:
            return q.describe()
        except TypeError:
            return f"{q.name} [{q.units}]"

    # ------------------------------------------------------------------
    # Save raw Monte Carlo table and summary statistics (redundant with
    # run_uncertainty_analysis()'s own saves above, but kept for parity
    # with Visualization_SAF()'s self-contained behavior -- harmless to
    # write twice, and keeps this function usable standalone).
    # ------------------------------------------------------------------
    df2.describe().to_excel(
        f"{output_dir}/Description_ethanol_only_kubis_{name}.xlsx"
    )
    df2.to_excel(
        f"{output_dir}/Uncertainty_ethanol_only_kubis_{name}.xlsx"
    )

    # ------------------------------------------------------------------
    # Conditional Value at Risk (CVaR) -- worst 5% of outcomes, same
    # convention as Visualization_SAF().
    # ------------------------------------------------------------------
    n = len(df2)
    tail = int(n * 0.05)

    mesp_col = ('-', 'Ethanol MESP [USD/gal]')
    irr_col = ('-', 'Internal rate of return [%]')
    pbp_col = ('-', 'Payback period [yr]')

    if mesp_col in df2.columns:
        cvar_mesp = df2.sort_values(by=mesp_col)
        MESP_CVaR = cvar_mesp[mesp_col].iloc[n - tail:].mean()
        print(f"  Ethanol MESP CVaR (worst 5%): ${MESP_CVaR:.3f}/gal")

    if pbp_col in df2.columns:
        cvar_pbp = df2.sort_values(by=pbp_col)
        PBP_CVaR = cvar_pbp[pbp_col].iloc[n - tail:].mean()
        PBP_5_best = cvar_pbp[pbp_col].iloc[:tail].mean()
        print(f"  PBP CVaR (worst 5%): {PBP_CVaR:.2f} yr")
        print(f"  PBP best 5%:         {PBP_5_best:.2f} yr")

    def _save(path):
        plt.tight_layout()
        plt.savefig(path, dpi=150, bbox_inches='tight')
        plt.close()

    # ------------------------------------------------------------------
    # Ethanol MESP -- PDF and CDF
    # ------------------------------------------------------------------
    if mesp_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=mesp_col, fill=True, ax=ax)
        ax.set_xlabel("Ethanol MESP (USD/gal)")
        ax.set_ylabel("Probability density")
        ax.set_title("Ethanol MESP — Probability Density")
        _save(f"{output_dir}/kde_MESP_PDF_ethanol_only_{name}.png")

        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=mesp_col, fill=True, cumulative=True, ax=ax)
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Ethanol MESP (USD/gal)")
        ax.set_ylabel("Probability ≤ MESP")
        ax.set_title("Ethanol MESP — Cumulative Distribution")
        _save(f"{output_dir}/kde_MESP_CDF_ethanol_only_{name}.png")

    # ------------------------------------------------------------------
    # IRR -- CDF and PDF
    # ------------------------------------------------------------------
    if irr_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=irr_col, fill=True, cumulative=True, ax=ax)
        ax.xaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Internal rate of return (%)")
        ax.set_ylabel("Probability ≤ IRR")
        ax.set_title("IRR — Cumulative Distribution")
        _save(f"{output_dir}/kde_IRR_CDF_ethanol_only_{name}.png")

        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=irr_col, fill=True, cumulative=False, ax=ax)
        ax.xaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Internal rate of return (%)")
        ax.set_ylabel("Probability density")
        ax.set_title("IRR — Probability Density")
        _save(f"{output_dir}/kde_IRR_PDF_ethanol_only_{name}.png")

    # ------------------------------------------------------------------
    # Payback period -- CDF and PDF
    # ------------------------------------------------------------------
    if pbp_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=pbp_col, fill=True, cumulative=True, ax=ax)
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Payback period (yr)")
        ax.set_ylabel("Probability ≤ PBP")
        ax.set_title("Payback Period — Cumulative Distribution")
        _save(f"{output_dir}/kde_PBP_CDF_ethanol_only_{name}.png")

        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=pbp_col, fill=True, ax=ax)
        ax.set_xlabel("Payback period (yr)")
        ax.set_ylabel("Probability density")
        ax.set_title("Payback Period — Probability Density")
        _save(f"{output_dir}/kde_PBP_PDF_ethanol_only_{name}.png")

    # ------------------------------------------------------------------
    # Spearman rank correlations -- tornado plot per KPI
    # ------------------------------------------------------------------
    df_rho, df_p = model.spearman_r(filter="omit nan")

    print(f"\n  Model table shape:  {model.table.shape}")
    print(f"  Non-null values:    {model.table.notna().sum().sum()}")

    df_rho.to_excel(f"{output_dir}/Spearman_RHO_ethanol_only_{name}.xlsx")

    for col, label, fname in (
        (mesp_col, 'Ethanol MESP (USD/gal)', 'MESP'),
        (irr_col, 'Internal rate of return (%)', 'IRR'),
        (pbp_col, 'Payback period (yr)', 'PBP'),
    ):
        if col not in df_rho.columns:
            continue
        fig, ax = plt.subplots(figsize=(8, max(4, len(model.parameters) * 0.15)))
        bst.plots.plot_spearman_1d(
            df_rho[col],
            index=[safe_describe(q) for q in model.parameters],
            name=label,
            ax=ax,
            top=20,
        )
        ax.set_title(f"Spearman Correlation — {label}\n"
                      f"Corn Stover Ethanol-Only (Kubis basis)")
        _save(f"{output_dir}/Spearman_{fname}_tornado_ethanol_only_{name}.png")


if __name__ == '__main__':
    result = run_uncertainty_analysis(N_samples=2000, rule='L')
