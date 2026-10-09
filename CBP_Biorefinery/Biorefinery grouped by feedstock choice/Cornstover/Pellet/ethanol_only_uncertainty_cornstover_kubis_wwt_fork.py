#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ethanol_only_uncertainty_cornstover_kubis_wwt_fork.py
========================================================
(v1 -- forked from ethanol_only_uncertainty_cornstover.py, 2026-09-22)

FORK of ethanol_only_uncertainty_cornstover.py that points at
ethanol_only_mesp_cornstover_kubis_wwt_fork.py instead of
ethanol_only_mesp_cornstover.py.

Why this fork exists
-------------------------------------------------------------------------
ethanol_only_uncertainty_cornstover.py imports
``solve_ethanol_only_mesp_with_scenario_ii`` from
``ethanol_only_mesp_cornstover.py`` -- the ORIGINAL Tier-A-only driver
(no Tier B rectification/heat-recovery splice, no Kubis anaerobic-only
WWT splice). That script's own docstring discloses this scope limit
directly.

The actual validated corn stover ethanol-only result (the ~5%-gap number
against Kubis's reported Scenario II $1.34/gal) was produced by a
DIFFERENT, later script: ``ethanol_only_mesp_cornstover_kubis_wwt_fork.py``
(created 2026-09-03, "Final validation branch" / "Final edits" commits),
which adds two things the original UA script's build path never had:
  1. The Kubis anaerobic-only WWT splice (``kubis_anaerobic_only_wwt_splice.py``)
     -- removes the aerobic digester / RO train to match Kubis's own
     WWT design and CAPEX basis. This is the change the commit history
     says actually closed the gap ("removing the aerobic digester which
     reduces CAPEX to match Kubis").
  2. The live Tier B splice (``tier_b_live_splice_cornstover.py``) --
     rectification column + heat recovery, previously never spliced
     back into the live TEA-scored system at all.

Running the ORIGINAL uncertainty script therefore does NOT sample around
the validated baseline -- it samples around the older, pre-WWT-splice,
pre-Tier-B MESP. This fork fixes that by importing
``solve_ethanol_only_mesp_with_kubis_wwt_fork`` instead, and threading
through its extra knobs (``run_tier_b_resimulate``, ``apply_wwt_splice``,
``use_two_feed_column``) so the Monte Carlo runs on the same system
configuration that produced the validated point estimate.

Everything else -- the full-system parameter registration via
``load_default_parameters``, the electricity/pellet/NG/CEPCI parameter
re-registration, the R337 reaction-conversion parameters, the equipment
cost widening, the metric definitions and evaluation order, the Spearman
analysis, and the KDE/tornado plotting -- was copied from
ethanol_only_uncertainty_cornstover.py, EXCEPT for the later edits listed
here (2026-10-06): equipment base costs are now Triangle(-15%, baseline, +30%)
(was +/-10%); the pellet and natural-gas distributions are Triangles built from
2024 monthly-spread multipliers on this run's baseline; and the baseline report
is saved before sampling instead of after. Also different from the original: the
import, the two call sites that build the system, the result-dict key that changed
name (``ethanol_MESP_gal_after_tier_a`` -> renamed
``ethanol_MESP_gal_after_full_scenario_ii`` in the wwt-fork return dict),
the sys.path bootstrap order, and the output directory.
See the inline ``FORK CHANGE`` comments below for exactly what moved.

Residual risk NOT independently verified here (flagged, not silently
assumed away)
-------------------------------------------------------------------------
``build_model()``'s Step 1 calls
``model.load_default_parameters(corn_stover_stream, operating_days=False)``
against ``tea.system`` -- which, on this fork's build path, is the
system AFTER the WWT splice has already removed/rewired units (the WWT
splice's own docstring says it removes S604/ReverseOsmosis and changes
the AD cake stream). ``load_default_parameters`` auto-registers price
parameters by scanning whatever units/streams exist on ``tea.system`` at
call time, so it should simply skip anything the splice already removed
-- but this has NOT been runtime-verified (no BioSTEAM install in the
environment that wrote this fork; see the session's other audit notes on
why). Before trusting a full 2000-sample run, do a quick sanity check
after Step 1 in your own environment: compare
``parameters_before_purge.csv``'s row count and element list here against
the ORIGINAL script's own dump from the same directory, and confirm
nothing references a stream/unit ID that the WWT splice actually removed
(``S604`` and whatever the pre-splice AD cake stream was named are the
two to look for specifically). If ``load_default_parameters`` raises or
silently registers a parameter on a dead reference, that would surface
either as an exception on the first sample or as a column of NaN/constant
values in the model table -- the "N/2000 converged" print and
``table.describe()`` output will show it either way.

Run as a script
----------------
::

    python ethanol_only_uncertainty_cornstover_kubis_wwt_fork.py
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
_OUTPUT_DIR = _CBP_BIOREFINERY / 'Output' / 'corn_stover_kubis_2019_wwt_fork_UA'
# FORK CHANGE: separate output directory from the original script's
# 'corn_stover_kubis_2019' -- this run is on a different system
# configuration and must not silently overwrite the original UA's
# saved tables/plots (or vice versa, if both are ever run in the same
# session).

# FORK CHANGE: bootstrap order reversed to match
# ethanol_only_mesp_cornstover_kubis_wwt_fork.py's own sys.path order
# (see that file's copy of this same block, and
# kubis_saf_pellet_alignment_review_FINDINGS.md Finding 3 for the reasoning:
# sys.path.insert(0, ...) means the LAST path inserted ends up with the
# HIGHEST priority, so the desired final priority
# _CORNSTOVER_DIR > _CBP_BIOREFINERY > _ATJ_ROOT > _HERE > _SHARED
# requires inserting in the REVERSE of that order). The original
# ethanol_only_uncertainty_cornstover.py inherited the older,
# non-reversed bootstrap from ethanol_only_mesp_cornstover.py -- kept
# as-is there since it wraps a different build path, but corrected here
# to match the wwt-fork lineage this file now imports from, so the two
# stay consistent about which same-named file (e.g. rectification_column.py)
# resolves from Pellet/ versus Poplar's _SHARED.
for _p in reversed((str(_CORNSTOVER_DIR), str(_CBP_BIOREFINERY), str(_ATJ_ROOT),
                    str(_HERE), str(_SHARED_MODULES_DIR))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import biosteam as bst  # noqa: E402
from chaospy import distributions as shape  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

# FORK CHANGE: import from the Kubis WWT-fork driver instead of the
# original Tier-A-only ethanol_only_mesp_cornstover.py. Importing this
# module also applies its two module-level compat monkeypatches
# (biorefineries.tea.voc_table's unit/functional_unit kwarg shim, and
# the CellulosicEthanolTEA._fill_depreciation_array out-of-bounds/padding
# fix) as a side effect of the import itself -- not duplicated here, so
# there is exactly one copy of each patch to keep in sync.
from ethanol_only_mesp_cornstover_kubis_wwt_fork import (  # noqa: E402
    solve_ethanol_only_mesp_with_kubis_wwt_fork,
    KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL,
)
from parameters import (  # noqa: E402
    ETHANOL_DENSITY_KGL, LITER_PER_GALLON,
    UNCERTAINTY_LB_MULT, UNCERTAINTY_UB_MULT,
    EQUIP_COST_DEFAULT_FACTOR, EQUIP_COST_WIDEN_FACTOR,
)

ETHANOL_DENSITY_KGGAL = LITER_PER_GALLON * ETHANOL_DENSITY_KGL

# Electricity price bounds, REBUILT 2026-10-06 on a 2019 basis with the SAME method
# Hafi used. Hafi Parameters.xlsx (sheet 'local sensitivity parameters', row
# 'Electricity cost') says: "EIA prices - baseline is US avg for March 2025, low is
# avg of West South Central, and high is avg of New England for same Mar 2025"
# (source column: "EIA industrial price"). Census-division averages are only
# taken from EIA Electric Power Monthly Table 5.6.A/B, which is the table used
# here, with 2019 data. Source: EIA Electric Power Monthly
# (December 2019 edition, data through October 2019; table generated 12/17/2019), Table 5.6.B, Industrial, Year-to-Date through
# October 2019 (preliminary), cents/kWh: New England 12.92, West South Central 5.51,
# U.S. Total 6.88. Division averages used as bounds: LB = 5.51 c/kWh, UB = 12.92 c/kWh.
# Differences from Hafi's version, stated plainly: (1) the period is a 10-month
# year-to-date average (Jan-Oct 2019), not a single month, and it is a preliminary
# EIA estimate -- the full-year 2019 division table was not available; (2) the mode is
# the LIVE baseline of the run (bst.settings.electricity_price; 0.0681 = Kubis's 2019
# annual US average when the 2019 driver is used, NOT the YTD US average 6.88), and
# an assert checks LB < baseline < UB. With a 0.0681 mode, the mean of this
# Triangle = (0.0551 + 0.0681 + 0.1292) / 3 = 0.0841, i.e. +23.5% above the mode (Hafi's own bounds also skew high:
# +32% above his baseline), so the UA mean electricity price sits above baseline.
_ELECTRICITY_PRICE_LB = 0.0551
_ELECTRICITY_PRICE_UB = 0.1292

# FIXED 2026-09-29 (open item flagged in the SI doc, Table S11), REVISED
# same day per Kay's clarification: the previous bounds here
# (_PELLET_PRICE_LB=0.050, _PELLET_PRICE_MODE=0.180, _PELLET_PRICE_UB=0.331)
# were reused verbatim from gsa_saf_hafi.py's own pellet-price parameter --
# hardcoded absolute dollars from a DIFFERENT study, with a MODE (0.180)
# that didn't match this run's own baseline at all.
#
# FIRST fix attempt (same day, now superseded) used the SAME month
# (October) across 6 different YEARS (2019-2024) as the source of
# variability. Kay's clarification: that's the wrong axis. We don't know
# what a full year's AVERAGE price will be ahead of time, but we do know
# roughly how much a price swings WITHIN a year, month to month -- so the
# uncertainty range should come from a histogram of one year's 12 monthly
# values, not from comparing single-month snapshots across years (which
# conflates real multi-year price drift with month-to-month noise, and
# says nothing about within-year variability at all).
#
# Derivation: EIA Monthly Densified Biomass Fuel Report, Export sales
# ("primarily utility-grade pellets" -- the closer match in kind to this
# system's bulk fuel-pellet co-product than the Domestic retail+wholesale
# blend), ALL 12 months of 2024 (the same year this codebase's other
# 2024$-basis parameters, e.g. Cornstover/parameters.py, are anchored to):
#   Jan $198.29   Apr $193.58   Jul $184.03   Oct $204.22
#   Feb $196.77   May $187.71   Aug $187.41   Nov $202.24
#   Mar $201.45   Jun $193.92   Sep $198.67   Dec $196.75
#   (https://www.eia.gov/biofuels/biomass/?year=2024&month=MM#table_data,
#   each month's own archived release)
# 2024 monthly mean = $195.42/short-ton (min $184.03 in Jul, max $204.22
# in Oct); min/mean = 0.9417, max/mean = 1.0450. Applied as multipliers on
# THIS RUN'S ACTUAL baseline (pellet_bagged.price) below -- same
# self-consistent "baseline * ratio" pattern as before, just with the
# ratio now describing real within-year monthly spread instead of a
# year-to-year comparison.
# DELIBERATE ASSUMPTION (disclosed 2026-10-06): the multipliers below and the NG
# multipliers further down come from 2024 monthly data, but this script's baseline
# is the Kubis 2019-basis system. The 2024 *relative* month-to-month spread is
# used as a stand-in for the 2019 relative spread; it is not 2019 data.
_PELLET_PRICE_LB_MULT = 0.9417152799099376   # min(Jan..Dec 2024) / mean
_PELLET_PRICE_UB_MULT = 1.0450312148193635   # max(Jan..Dec 2024) / mean

# Natural gas price -- same fix, same day, applied to Henry Hub (MHHNGSP)
# monthly spot prices for 2024 (https://www.eia.gov/dnav/ng/hist/rngwhhdM.htm):
#   Jan $3.18   Apr $1.60   Jul $2.07   Oct $2.20
#   Feb $1.72   May $2.12   Aug $1.99   Nov $2.12
#   Mar $1.49   Jun $2.54   Sep $2.28   Dec $3.01
# 2024 monthly mean = $2.1933/MMBtu (exactly matches the annual-average
# figure Cornstover/parameters.py and this codebase's other 2024$-basis
# scripts already cite as NATURAL_GAS_PRICE's source -- good cross-check
# that these 12 monthly values are the right series). min/mean = 0.6793
# (min $1.49 in Mar), max/mean = 1.4498 (max $3.18 in Jan) -- a much
# wider, visibly right-skewed range than the flat +-10% UNCERTAINTY_LB_
# MULT/UB_MULT used elsewhere in this codebase, reflecting real winter
# spot-price spikes rather than an assumed symmetric swing. Because the
# real monthly histogram is this skewed, NG price below is now a Triangle
# (mode = this run's actual baseline) instead of the previous flat
# Uniform(baseline*0.9, baseline*1.1) -- a flat Uniform across this wide
# a range would put equal probability mass on prices the real 2024
# monthly data never actually got close to on the low side.
_NG_PRICE_LB_MULT = 0.6793313069908814   # min(Jan..Dec 2024) / mean
_NG_PRICE_UB_MULT = 1.4498480243161094   # max(Jan..Dec 2024) / mean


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


# Equipment purchase (base) cost bounds, ASYMMETRIC: -15% / +30% around the
# baseline, mode = baseline. Source: the accuracy band for "budget estimates"
# stated in Loh, Lyons & White, "Process Equipment Cost Estimation: Final
# Report" (DOE/NETL, Jan 2002), "Assessment" section, p. 3: "+30%/-15%".
# Related published figure, for context: Humbird et al. (2011, NREL/TP-5100-47764,
# p. 68) state "the expected accuracy of the TCI analysis is +/-25%" (citing Cran's
# methodology), i.e. a symmetric band on TOTAL capital investment, not on equipment
# purchase cost. It is a published capital-estimate accuracy statement for this same
# process family, not a measured equipment-price comparison, and it is not what is
# applied below.
# CAVEATS: (1) the Loh et al. band is the report's own one-sentence claim about its
# chart correlations, not a measured comparison against vendor quotes;
# (2) the asymmetry is a judgment call, not validated bias data;
# (3) Triangle(-15%, 0, +30%) has mean +5% above baseline, so the UA mean
# capital cost (and MESP) will sit slightly above the deterministic baseline.
# (The same applies, smaller, to the other asymmetric triangles in this file:
# NG Triangle mean = baseline x 1.043 (+4.3%); pellet Triangle mean = baseline x
# 0.9956 (-0.4%). Compare UA means to the saved baseline report, not to each other.)
# This deliberately replaces Hafi's +/-EQUIP_COST_WIDEN_FACTOR (+/-10%, a
# no-op vs the BioSTEAM default); EQUIP_COST_WIDEN_FACTOR is still imported
# above but is no longer used.
_EQUIP_COST_LB_FRAC = 0.15   # lower bound = mid * (1 - 0.15)
_EQUIP_COST_UB_FRAC = 0.30   # upper bound = mid * (1 + 0.30)


def _widen_equipment_costs(model, lb_frac=_EQUIP_COST_LB_FRAC,
                           ub_frac=_EQUIP_COST_UB_FRAC):
    """
    Replace the default (symmetric +/-10%) triangular distributions on
    equipment base-cost parameters with an asymmetric triangle:
    Triangle(mid*(1-lb_frac), mid, mid*(1+ub_frac)).

    `mid` is recovered as the midpoint of the existing distribution's
    bounds, which equals the baseline cost ONLY because the BioSTEAM default
    is symmetric about the baseline (confirmed: sampled base costs spanned
    0.90-1.10x nominal in the 2019-basis UA output). If a parameter's
    default were asymmetric, this midpoint would not be the baseline.
    """
    n_widened = 0
    n_skipped = 0
    for p in model.parameters:
        if 'base cost' not in str(p.name).lower():
            continue
        try:
            # chaospy returns .lower/.upper as 1-element numpy arrays in some
            # versions; scalarize so Triangle() gets plain floats (passing
            # arrays can break on numpy >= 2.4, which rejects array->scalar casts).
            mid = float(np.ravel((p.distribution.lower + p.distribution.upper) / 2)[0])
        except Exception:
            n_skipped += 1   # distribution without scalar lower/upper: left unchanged
            continue
        p.distribution = shape.Triangle(mid * (1 - lb_frac), mid, mid * (1 + ub_frac))
        n_widened += 1
    assert n_widened > 0, (
        "_widen_equipment_costs matched NO parameter whose name contains "
        "'base cost' -- the equipment-cost distributions were NOT changed. "
        "Print [p.name for p in model.parameters] to see the actual names."
    )
    if n_skipped:
        print(f"  WARNING _widen_equipment_costs: {n_skipped} 'base cost' parameter(s) "
              f"were SKIPPED (no readable .lower/.upper) and keep their default bounds.")
    print(f"  _widen_equipment_costs: set {n_widened} base cost parameters "
          f"to -{lb_frac*100:.0f}% / +{ub_frac*100:.0f}% (mode = baseline)")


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
                           run_tier_b_resimulate: bool = True,
                           apply_wwt_splice: bool = True,
                           use_two_feed_column: bool = False,
                           save_to_excel: bool = True,
                           output_dir=None):
    """
    Print a baseline (deterministic, no Monte Carlo) report for the corn
    stover ethanol-only Kubis-basis system, WITH the Kubis anaerobic-only
    WWT splice and live Tier B splice applied (the validated
    configuration), unless explicitly turned off via the kwargs below.

    FORK CHANGE: calls ``solve_ethanol_only_mesp_with_kubis_wwt_fork``
    instead of ``solve_ethanol_only_mesp_with_scenario_ii`` -- the same
    call ``build_model()`` makes before wrapping the system in a
    ``bst.Model`` -- so this runs in seconds, not the minutes/hours the
    full 2000-sample LHS analysis takes.
    """
    kwargs = {}
    if pellet_price is not None:
        kwargs['pellet_price'] = pellet_price

    result = solve_ethanol_only_mesp_with_kubis_wwt_fork(
        run_tier_a_resimulate=run_tier_a_resimulate,
        run_tier_b_resimulate=run_tier_b_resimulate,
        apply_wwt_splice=apply_wwt_splice,
        use_two_feed_column=use_two_feed_column,
        **kwargs,
    )
    pellet_result = result['pellet_result']
    FE = pellet_result['F']
    tea = pellet_result['tea']
    corn_stover_stream = FE.stream.corn_stover
    pellet_bagged = pellet_result['pellet_streams']['pellet_bagged']

    # FORK CHANGE: key renamed in the wwt-fork driver's return dict --
    # 'ethanol_MESP_gal_after_tier_a' (original) is
    # 'ethanol_MESP_gal_after_full_scenario_ii' here, since this figure
    # now reflects Tier A + WWT splice + Tier B, not Tier A alone.
    mesp_gal = result['ethanol_MESP_gal_after_full_scenario_ii']
    irr = tea.solve_IRR()
    payback = tea.TCI / (tea.sales - tea.AOC)

    print("\n" + "=" * 70)
    print("BASELINE REPORT -- Corn Stover Ethanol-Only, Kubis WWT fork "
          "(+ Tier A + live Tier B)")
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
    gap_abs = mesp_gal - KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL
    gap_pct = gap_abs / KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL * 100
    print(f"  vs. Kubis's own reported Scenario II MESP "
          f"(${KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL:.2f}/gal): "
          f"{gap_abs:+.3f}/gal ({gap_pct:+.1f}%)")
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


def build_model(pellet_price: float = None,
                 run_tier_a_resimulate: bool = True,
                 run_tier_b_resimulate: bool = True,
                 apply_wwt_splice: bool = True,
                 use_two_feed_column: bool = False):
    """
    Build the corn stover ethanol-only Kubis-basis system ONCE -- with the
    WWT splice and live Tier B splice applied by default (the validated
    configuration) -- then wrap it in a ``bst.Model`` with FULL-SYSTEM
    parameter coverage. Identical parameter/metric registration to
    ethanol_only_uncertainty_cornstover.py; only the build call changed.
    """
    kwargs = {}
    if pellet_price is not None:
        kwargs['pellet_price'] = pellet_price
    # FORK CHANGE: build via the WWT-fork driver, with its Tier B / WWT
    # splice / two-feed-column knobs threaded through rather than
    # hardcoded, so a caller can still reproduce the ORIGINAL
    # (pre-splice) path for a direct A/B comparison by passing
    # apply_wwt_splice=False, run_tier_b_resimulate=False -- without
    # needing a third copy of this file.
    baseline_result = solve_ethanol_only_mesp_with_kubis_wwt_fork(
        run_tier_a_resimulate=run_tier_a_resimulate,
        run_tier_b_resimulate=run_tier_b_resimulate,
        apply_wwt_splice=apply_wwt_splice,
        use_two_feed_column=use_two_feed_column,
        **kwargs,
    )
    pellet_result = baseline_result['pellet_result']
    FE = pellet_result['F']
    tea = pellet_result['tea']
    ethanol_product = FE.stream.ethanol_product
    corn_stover_stream = FE.stream.corn_stover
    pellet_bagged = pellet_result['pellet_streams']['pellet_bagged']

    baseline_electricity_price = bst.settings.electricity_price
    assert _ELECTRICITY_PRICE_LB < baseline_electricity_price < _ELECTRICITY_PRICE_UB, (
        f"live electricity baseline {baseline_electricity_price} is outside the 2019-basis "
        f"bounds ({_ELECTRICITY_PRICE_LB}, {_ELECTRICITY_PRICE_UB}); wrong year-basis driver?"
    )
    baseline_ng_price = FE.BT.natural_gas_price
    baseline_cepci = bst.settings.CEPCI

    model = bst.Model(tea.system)

    # ------------------------------------------------------------------
    # Step 1: auto-register the full default parameter set.
    #
    # NOTE (see module docstring's "Residual risk" section): tea.system
    # here already has the WWT splice's unit removals/rewiring applied
    # (e.g. S604/ReverseOsmosis removed), unlike the original script's
    # Tier-A-only system. load_default_parameters scans tea.system as it
    # exists at this call, so it should naturally skip anything the
    # splice removed -- but this has not been runtime-verified. Check
    # parameters_before_purge.csv below before trusting a full run.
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
        distribution=shape.Triangle(
            pellet_bagged.price * _PELLET_PRICE_LB_MULT,
            pellet_bagged.price,
            pellet_bagged.price * _PELLET_PRICE_UB_MULT,
        ),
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
        distribution=shape.Triangle(
            baseline_ng_price * _NG_PRICE_LB_MULT,
            baseline_ng_price,
            baseline_ng_price * _NG_PRICE_UB_MULT,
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
    # R337 (the CBP reactor) sits upstream of the WWT splice / Tier B, so
    # it is unaffected by either -- same reactor object either build path.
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
    _widen_equipment_costs(model)  # -15% / +30%, see _EQUIP_COST_*_FRAC

    _dump_parameters(model, 'parameters_after_purge.csv')
    print(f"\nTotal parameters in model: {len(model.parameters)}")
    print("=" * 70 + "\n")

    # ------------------------------------------------------------------
    # Metrics: Ethanol MESP, IRR, Payback period.
    #
    # ORDER MATTERS: MESP must be registered (and therefore evaluated)
    # BEFORE IRR. tea.solve_price() sets ethanol_product.price as a side
    # effect; tea.solve_IRR() then reports the IRR AT that break-even
    # price. If IRR were evaluated first, it would use whatever price was
    # last set by a previous sample (or the build-time default), giving
    # misleading IRR values -- same caveat gsa_saf_hafi.py documents for
    # its own MSSP-then-IRR ordering, and kubis_saf_uncertainty.py's own
    # review confirmed this same ordering requirement.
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
                              run_tier_a_resimulate: bool = True,
                              run_tier_b_resimulate: bool = True,
                              apply_wwt_splice: bool = True,
                              use_two_feed_column: bool = False):
    """
    Build the model, draw N_samples via Latin Hypercube Sampling, evaluate
    every sample, print/save the model report, and rank parameters by
    Spearman correlation against the ethanol MESP metric.

    Defaults to the validated configuration (WWT splice + live Tier B
    applied). Pass apply_wwt_splice=False, run_tier_b_resimulate=False to
    reproduce the ORIGINAL (pre-fix) uncertainty analysis for a direct
    before/after comparison, without needing the other script.
    """
    model, baseline_result = build_model(
        pellet_price=pellet_price,
        run_tier_a_resimulate=run_tier_a_resimulate,
        run_tier_b_resimulate=run_tier_b_resimulate,
        apply_wwt_splice=apply_wwt_splice,
        use_two_feed_column=use_two_feed_column,
    )

    # FIXED 2026-10-06: the baseline report used to be saved AFTER the
    # sampling loop below, at which point the shared flowsheet/TEA objects
    # still hold the LAST Latin Hypercube sample's parameter values (e.g. the
    # earlier 2019-basis run's saved "baseline" report showed electricity and
    # natural gas values that differed from the $0.0681/kWh / $0.1272/kg baselines,
    # as seen on the user's saved output -- the exact figures are not re-verified here).
    # Saved here instead, right after build_model() and before any sample is
    # loaded, so it genuinely reflects the baseline system.
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        _baseline_tea = baseline_result['pellet_result']['tea']
        _baseline_report_path = _OUTPUT_DIR / 'ethanol_only_baseline_report.xlsx'
        _baseline_tea.save_report(str(_baseline_report_path))
        print(f"Baseline system report saved (pre-sampling): {_baseline_report_path}")
    except Exception as e:
        print(f"  WARNING: tea.save_report() failed ({e!r}) -- likely the "
              f"graphviz `dot`-binary-not-on-PATH issue already noted "
              f"elsewhere in this codebase. The UA itself is unaffected.")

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

    # (baseline report now saved BEFORE sampling -- see above; saving it here
    # captured the last sample's state, not the baseline.)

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
        Visualization(model, name='ethanol_only_kubis_wwt_fork')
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
    the corn stover ethanol-only Kubis-basis system (WWT-fork + Tier B
    configuration). Unchanged from ethanol_only_uncertainty_cornstover.py
    other than the default ``name`` tag, to keep filenames distinct from
    the original script's own output.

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
                      f"Corn Stover Ethanol-Only (Kubis basis, WWT fork)")
        _save(f"{output_dir}/Spearman_{fname}_tornado_ethanol_only_{name}.png")


if __name__ == '__main__':
    result = run_uncertainty_analysis(N_samples=2000, rule='L')
