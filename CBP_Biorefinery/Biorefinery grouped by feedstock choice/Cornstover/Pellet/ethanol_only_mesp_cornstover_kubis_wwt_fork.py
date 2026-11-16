#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ethanol_only_mesp_cornstover_kubis_wwt_fork.py
================================================

FORK of ethanol_only_mesp_cornstover_full_scenario_ii.py (2026-09-02,
Kubis validation audit) exploring the effect of aligning the wastewater
treatment (WWT) train with Kubis et al. (2023)'s own anaerobic-only + centrifuge
design, instead of BioSTEAM's default full NREL-2011 train (anaerobic +
aerobic digestion + membrane bioreactor + reverse osmosis).

This is a "live splice" fork in the same sense as Tier A / Tier B / the
pellet scenario already are in this codebase -- a new module applied
post-hoc to the already-built flowsheet, not a directory copy and not a
git branch. (git branching was considered and ruled out for this repo:
a stale, permission-locked .git/index.lock, a large unrelated dirty
working tree, and no configured git user identity all made it
impractical -- and a directory copy would just be a second, harder-to-
maintain "Pellet"/"BioSTEAM updated fork"-style sibling on top of the two
that already exist, so the live-splice-as-new-module approach already
used for every other fork in this codebase is more consistent.)

See kubis_anaerobic_only_wwt_splice.py's module docstring for the full
evidence trail (workbook CAPEX itemization, paper/SI text grep, BioSTEAM
source) and the competing MESP effects this is NOT assumed to resolve in
any particular direction: CAPEX down (WWTC cost basis), OPEX down
(caustic/air feed removed), OPEX up (lost RO-water recycle credit, a
REAL effect verified directly from BioSTEAM's ProcessWaterCenter source),
and pellet by-product credit down (smaller, anaerobic-only AD cake).

Run as a script
----------------
::

    python ethanol_only_mesp_cornstover_kubis_wwt_fork.py

Set SKIP_WWT_SPLICE=True below (or pass apply_wwt_splice=False) to run
the ORIGINAL full-NREL-WWT-train path for a direct side-by-side
before/after comparison in one session.
"""

from __future__ import annotations

import sys
from pathlib import Path

# FORK PATCH (not in original migration scope): biorefineries.tea.voc_table's
# `unit` kwarg was renamed to `functional_unit` in SOME biorefineries
# versions (2.35.1, unpinned) but not others -- CBP_Modified_Biorefinery.py
# is a SHARED, un-forked file, so patched here instead of edited in place,
# to avoid touching the pinned py39 investigation's path.
# FIXED (2026-09-02, same day as this fork's first run): the original
# patch (identical in ethanol_only_mesp_cornstover_full_scenario_ii.py)
# unconditionally renamed 'unit' -> 'functional_unit', which crashed with
# "voc_table() got an unexpected keyword argument 'functional_unit'" when
# this fork was actually run in Kay's (py39) conda env, whose installed
# biorefineries version still uses the OLD 'unit' kwarg. Fixed by
# detecting the real parameter name at import time via
# inspect.signature() instead of assuming -- this makes the same script
# safe to run from EITHER conda environment without editing.
import inspect as _inspect  # noqa: E402
import biorefineries.tea as _tea  # noqa: E402
_orig_voc_table = _tea.voc_table
_voc_table_uses_functional_unit = (
    'functional_unit' in _inspect.signature(_orig_voc_table).parameters
)
def _voc_table_compat(*args, **kwargs):
    if _voc_table_uses_functional_unit and 'unit' in kwargs:
        kwargs['functional_unit'] = kwargs.pop('unit')
    result = _orig_voc_table(*args, **kwargs)
    print("  [DIAGNOSTIC] voc_table returned columns:", list(result.columns))
    if 'Cost [MM$/yr]' in result.columns:
        result = result.rename(columns={'Cost [MM$/yr]': 'flowsheet_sys\n[MM$ / yr]'})
    return result
_voc_table_compat_v1 = _voc_table_compat

def _voc_table_compat(*args, **kwargs):
    result = _voc_table_compat_v1(*args, **kwargs)
    if 'flowsheet_sys\n[MM$ / yr]' in result.columns and 'flowsheet_sys [MM$/yr]' not in result.columns:
        result['flowsheet_sys [MM$/yr]'] = result['flowsheet_sys\n[MM$ / yr]']
    return result

_tea.voc_table = _voc_table_compat

# FORK PATCH #3/#4: see ethanol_only_mesp_cornstover_full_scenario_ii.py's
# own copy of this patch block for the full explanation (out-of-bounds
# `start` index / empty-list `d` padding bug in CBP_Modified_Biorefinery.py's
# call into teA._fill_depreciation_array).
_orig_fill_depreciation_array = _tea.CellulosicEthanolTEA._fill_depreciation_array
def _fill_depreciation_array_compat(self, D, start, years, TDC):
    if start >= len(D):
        print(f"  [DIAGNOSTIC] _fill_depreciation_array got out-of-bounds "
              f"start={start} for len(D)={len(D)}; using self._start="
              f"{self._start} instead.")
        start = self._start
    needed = start + years
    if len(D) < needed:
        pad = needed - len(D)
        print(f"  [DIAGNOSTIC] _fill_depreciation_array: D has length "
              f"{len(D)}, padding {pad} zeros in place to reach {needed} "
              f"(start={start} + years={years}) before delegating.")
        if isinstance(D, list):
            D.extend([0.0] * pad)
        else:
            raise TypeError(
                f"D is length {len(D)} (need {needed}) and is not a plain "
                f"list -- refusing to guess how to pad type {type(D)!r}"
            )
    return _orig_fill_depreciation_array(self, D, start, years, TDC)
_tea.CellulosicEthanolTEA._fill_depreciation_array = _fill_depreciation_array_compat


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
_SHARED_MODULES_DIR = _CBP_BIOREFINERY / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation'

for _p in reversed((str(_CORNSTOVER_DIR), str(_CBP_BIOREFINERY), str(_ATJ_ROOT),
                    str(_HERE), str(_SHARED_MODULES_DIR))):
    # See ethanol_only_mesp_cornstover_full_scenario_ii.py's own copy of
    # this bootstrap for why the loop must run in reverse.
    if _p not in sys.path:
        sys.path.insert(0, _p)

import biosteam as bst  # noqa: E402

from cbp_etj_biorefinery_cornstover_kubis import (  # noqa: E402
    build_integrated_biorefinery,
    KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG,
)
from kubis_anaerobic_only_wwt_splice import (  # noqa: E402
    apply_kubis_anaerobic_only_wwt_splice,
)
from pellet_scenario_poplar import apply_pellet_scenario  # noqa: E402

from scenario_ii_integration_driver_cornstover import (  # noqa: E402
    apply_tier_a_live_splices,
    KUBIS_CEPCI_2019,
    KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
    KUBIS_PELLET_PRICE_USD_PER_KG,
)
from tier_b_live_splice_cornstover import apply_tier_b_live_splice  # noqa: E402
from corrected_cooling_tower import apply_corrected_cooling_tower  # noqa: E402
# NOTE: this 84.9e6 kJ/hr (-20.3 MMkcal/hr) figure is from LYND 2017's
# reference-case rectification column (2 atm, 35 stages), NOT from Kubis.
# Kubis does not disclose a condenser duty for the revised Scenario I column
# (3.1 atm, 24 stages, feeds at 16/10) that this model implements, so any
# ratio against it is a comparison with Lynd 2017 across a different column
# geometry -- not an open Kubis validation gap.
_LYND2017_REFERENCE_CONDENSER_DUTY_KJ_PER_HR = 84.9e6
_KUBIS_TARGET_Y_TOP_MASS = 0.925
_KUBIS_TARGET_X_BOT_MASS = 0.0005

# Kubis & Lynd (2023)'s own REPORTED Scenario II MESP (their paper's
# figure, NOT a BioSTEAM re-simulation) -- $1.34/gal. Sourced from two
# independent audit documents already in this codebase, both citing
# corn_stover_validation_whitepaper.docx as the ultimate source:
#   KUBIS_AUDIT_HANDOFF.md: "current headline result MESP = $1.536/gal
#     vs Kubis $1.34/gal (+14.6%)"
#   Pellet/HANDOFF_two_feed_rectification_column.md: "Kubis's target MESP
#     (Scenario II, their basis): $1.34/gal."
# NOTE: this is DIFFERENT from parameters_kubis_tea_economics.py's
# KUBIS_REFERENCE_CASE_MESP_USD_PER_GAL (= 1.4284884931339548) -- that
# constant is Kubis's own workbook "Reference Case" tab (DCFROI Ref.
# Case!B45), a DIFFERENT scenario from the Scenario II this whole model
# targets. Only 2 decimal places are documented anywhere in this codebase
# for the Scenario II paper figure -- do not report it to more precision
# than that.
KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL = 1.34


def _axe_denaturant(FE):
    """
    ADDED 2026-10-20 (approved by Kay Glass): drop the denaturant for the
    ethanol-only Kubis comparison runs. Kubis & Lynd 2023 sell undenatured
    gallons and have no denaturant line (TEA_Economics_6.22.23.xlsm OPEX VOC
    rows 34-64). In these runs the denaturant was bought (~$2.46M/yr in the 2026-10-19 run) and then
    lost: Splitter_ETJ's split names only 'Ethanol', so the denaturant (and the
    product water) went to the unconnected etj_feed stream
    (cbp_etj_biorefinery_cornstover_kubis.py, Splitter_ETJ). The joined
    ethanol-to-jet refinery is NOT changed -- only these ethanol-only drivers
    call this. The dose is set each simulate by the ethanol-purification
    specification on M701 from M701.denaturant_fraction (0.022), so setting
    the fraction to 0 removes the purchase; the denaturant tank and pump then
    size to zero.
    """
    M701 = FE.unit.M701
    if not hasattr(M701, 'denaturant_fraction'):
        raise RuntimeError("M701 has no 'denaturant_fraction'; cannot remove the denaturant")
    M701.denaturant_fraction = 0.
    print("  [denaturant] M701.denaturant_fraction set to 0 (ethanol-only Kubis comparison; "
          "undenatured gallons, as Kubis)")


def _check_denaturant_axed(FE):
    flow = FE.stream.denaturant.F_mass
    if flow > 1e-6:
        raise RuntimeError(f"denaturant was to be removed but still flows at {flow:.3f} kg/hr")
    print(f"  [denaturant] check: denaturant purchase = {flow:.3g} kg/hr")


def solve_ethanol_only_mesp_with_kubis_wwt_fork(
    pellet_price: float = KUBIS_PELLET_PRICE_USD_PER_KG,
    run_tier_a_resimulate: bool = True,
    run_tier_b_resimulate: bool = True,
    use_two_feed_column: bool = False,
    apply_wwt_splice: bool = True,
    wwt_splice_kwargs: dict = None,
    include_denaturant: bool = False,
):
    """
    Same as solve_ethanol_only_mesp_with_full_scenario_ii(), with the
    Kubis anaerobic-only WWT splice applied right after
    build_integrated_biorefinery() and before apply_pellet_scenario() --
    so pellet_scenario_poplar.py's already-fixed _find_ad_cake_stream
    (FE.S603.outs[1]) picks up the smaller, anaerobic-only cake.

    Set apply_wwt_splice=False to run the ORIGINAL full-NREL-WWT-train
    path unchanged, for a direct before/after comparison.

    Returns
    -------
    Same dict shape as solve_ethanol_only_mesp_with_full_scenario_ii(),
    plus 'wwt_splice_report' (the dict returned by
    apply_kubis_anaerobic_only_wwt_splice(), or {'applied': False,
    'abort_reason': 'skipped by caller'} if apply_wwt_splice=False).
    """
    print("=" * 70)
    print("Ethanol-only MESP -- CORN STOVER, Kubis ANAEROBIC-ONLY WWT fork "
          "(+ Tier A + LIVE Tier B splice)")
    print("(Kubis economic basis: CEPCI=607.5, feedstock=$81.37/dry short ton, "
          "pellets=$166/Mg)")
    print("=" * 70)

    baseline_result = build_integrated_biorefinery(
        cepci=KUBIS_CEPCI_2019,
        cornstover_price=KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
        build_etj=False,
    )
    if not include_denaturant:
        _axe_denaturant(baseline_result['F'])
    apply_corrected_cooling_tower(baseline_result['F'])
    ethanol_MESP_gal_before_tier_a = baseline_result['MESP_gal']
    if not include_denaturant:
        print("  [denaturant] NOTE: the 'before' MESP below was solved during the build, "
              "before the denaturant was removed, so it still includes the denaturant cost.")
    print(f"\n  Ethanol MESP before WWT splice / pellet scenario / Tier A / "
          f"Tier B: ${ethanol_MESP_gal_before_tier_a:.3f}/gal (NOT the "
          f"final answer)")

    if apply_wwt_splice:
        wwt_splice_report = apply_kubis_anaerobic_only_wwt_splice(
            baseline_result, **(wwt_splice_kwargs or {}),
        )
        if not wwt_splice_report.get('applied'):
            print("\n" + "=" * 70)
            print("KUBIS WWT SPLICE DID NOT APPLY -- see "
                  "wwt_splice_report['abort_reason'] above. Falling back "
                  "to the original full-NREL-WWT-train path.")
            print("=" * 70)
        elif not wwt_splice_report.get('resimulate_ok', True):
            print("\n" + "=" * 70)
            print("KUBIS WWT SPLICE APPLIED BUT RESIMULATE FAILED -- "
                  "downstream results reflect an inconsistent system "
                  "state. Treat everything below as unreliable until "
                  "this is fixed.")
            print("=" * 70)
    else:
        wwt_splice_report = {'applied': False, 'abort_reason': 'skipped by caller'}
        print("\n  [kubis_wwt] apply_wwt_splice=False -- running the "
              "ORIGINAL full-NREL-WWT-train path unchanged.")

    pellet_result = apply_pellet_scenario(
        baseline_result, pellet_price=pellet_price,
        natural_gas_price=KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG,
    )

    report = {}
    tier_a_report = apply_tier_a_live_splices(
        pellet_result, run_resimulate=run_tier_a_resimulate,
    )
    report.update(tier_a_report)

    tier_b_result = apply_tier_b_live_splice(
        pellet_result, report, run_resimulate=run_tier_b_resimulate,
        use_two_feed_column=use_two_feed_column,
    )

    if not tier_b_result.get('applied'):
        print("\n" + "=" * 70)
        print("TIER B LIVE SPLICE DID NOT APPLY -- see "
              "report['tier_b_live_splice_abort_reason'] above. "
              "Falling back to Tier-A-only MESP; this is NOT the full "
              "Scenario II answer.")
        print("=" * 70)
    elif not tier_b_result.get('resimulate_ok', True):
        print("\n" + "=" * 70)
        print("TIER B LIVE SPLICE APPLIED BUT RESIMULATE FAILED -- price "
              "below reflects a system in an inconsistent state. Treat "
              "the MESP number as unreliable until this is fixed.")
        print("=" * 70)

    # ADDED 2026-11-09 (decided by Kay Glass): (1) beer stripper fed at stage 1 instead of
    # 20, with its reboiler duty from the whole-column energy balance
    # (beer_stripper_energy_balance_2026_11_09.py); (2) turbine exhaust heat recovered as
    # real steam that heats the stripper reboiler in a closed condensate loop, as Kubis &
    # Lynd 2023 p. 3845 (exhaust cooled to 10 K above the 148 C process condensate;
    # turbine_exhaust_heat_recovery_2026_11_09.py). (2) re-simulates the plant, so both
    # take effect before the price solve. Both need the live units in the TEA system:
    # if Tier B did not apply / did not re-simulate (stripper missing) or the gas turbine
    # is not in the system (Tier A re-simulation off or failed), the affected fix is
    # skipped with a printed warning, the result is a fallback, and the UA runner
    # refuses to sample it.
    from beer_stripper_energy_balance_2026_11_09 import (
        apply_beer_stripper_feed_stage_and_energy_balance)
    from turbine_exhaust_heat_recovery_2026_11_09 import apply_turbine_exhaust_heat_recovery
    _units_now = set(pellet_result['tea'].system.units)
    _stripper = getattr(pellet_result['F'].unit, 'T6_LiveStripper', None)
    _expander = getattr(pellet_result['F'].unit, 'BiogasTurbine_Expander', None)
    if _stripper is not None and _stripper in _units_now:
        _loop = _expander is not None and _expander in _units_now
        report['beer_stripper_energy_balance'] = apply_beer_stripper_feed_stage_and_energy_balance(
            pellet_result, resimulate=not _loop,
            require_pasteurization_condenser=not use_two_feed_column)
        if _loop:
            report['turbine_exhaust_heat_recovery'] = apply_turbine_exhaust_heat_recovery(
                pellet_result, require_pasteurization_condenser=not use_two_feed_column)
        else:
            print("  *** turbine exhaust heat recovery NOT applied: the gas turbine is not in "
                  "the TEA system (Tier A re-simulation off or failed). Fallback result.")
    else:
        print("  *** stripper fix and turbine exhaust heat recovery NOT applied: Tier B's "
              "stripper is not in the TEA system (Tier B did not apply or did not "
              "re-simulate). Fallback result, not the 2026-11-09 basis.")

    tea = pellet_result['tea']
    ethanol_product = pellet_result['F'].stream.ethanol_product
    from parameters import ETHANOL_DENSITY_KGL, LITER_PER_GALLON
    ethanol_density_kggal = LITER_PER_GALLON * ETHANOL_DENSITY_KGL

    print("\n  [DIAGNOSTIC] Pre-solve_price TEA state:")
    print(f"    tea.system.ID = {tea.system.ID}, "
          f"operating_hours = {tea.system.operating_hours}")
    _units = tea.system.units
    _ids = [u.ID for u in _units]
    _dupes = {i: _ids.count(i) for i in set(_ids) if _ids.count(i) > 1}
    print(f"    len(tea.system.units) = {len(_units)}, duplicate IDs = {_dupes}")
    print(f"    tea.TCI = {tea.TCI:,.0f}")
    print(f"    tea.FCI = {tea.FCI:,.0f}")
    _costs = sorted(
        ((u.ID, u.installed_cost) for u in _units), key=lambda t: -t[1]
    )[:15]
    print("    top 15 units by installed_cost:")
    for _uid, _c in _costs:
        print(f"      {_uid:>28}: ${_c:,.0f}")
    print(f"    ethanol_product.F_mass = {ethanol_product.F_mass:,.1f} kg/hr")
    print(f"    tea.VOC = {tea.VOC:,.0f}, tea.FOC(tea.FCI) = "
          f"{tea._FOC(tea.FCI):,.0f}, tea.sales = {tea.sales:,.0f}")

    if not include_denaturant:
        _check_denaturant_axed(pellet_result['F'])
    MESP_kg_after = tea.solve_price(ethanol_product)
    ethanol_product.price = MESP_kg_after
    ethanol_MESP_gal_after = MESP_kg_after * ethanol_density_kggal

    print("\n" + "=" * 70)
    print("RESULT")
    print("=" * 70)
    print(f"  Ethanol MESP BEFORE WWT splice / Scenario II: "
          f"${ethanol_MESP_gal_before_tier_a:.3f}/gal")
    _fix_label = ((' + stripper fix' if report.get('beer_stripper_energy_balance') else '')
                  + (' + turbine exhaust heat recovery' if report.get('turbine_exhaust_heat_recovery') else ''))
    print(f"  Ethanol MESP AFTER  Kubis WWT fork + Tier A + Tier B (live){_fix_label}: "
          f"${ethanol_MESP_gal_after:.3f}/gal  <-- this is the answer, IF "
          f"the WWT splice and Tier B both applied and resimulated OK "
          f"(see above)")
    if wwt_splice_report.get('applied'):
        print(f"\n  Kubis WWT splice: AD cake (anaerobic-only) = "
              f"{wwt_splice_report.get('ad_cake_mass_kg_per_hr'):,.1f} kg/hr "
              f"(vs. 6,523.8 kg/hr combined anaerobic+aerobic before this "
              f"fork)")
        print(f"  Kubis WWT splice: WWTC installed cost = "
              f"${wwt_splice_report.get('wwtc_installed_cost_usd'):,.0f}")
        if wwt_splice_report.get('disconnected_ro_water_consumers'):
            print(f"  Kubis WWT splice: disconnected RO-water recycle from "
                  f"{wwt_splice_report['disconnected_ro_water_consumers']} "
                  f"-- expect higher 'Reverse osmosis water' utility spend")

    if report.get('beer_stripper_energy_balance'):
        print("  (The Tier B y_top/x_bot, condenser and pasteurization figures below are from "
              "Tier B, BEFORE the 2026-11-09 stripper fix; the post-fix rectifier condenser is "
              "in the [pasteurization steam] lines above.)")
    tb = report.get('tier_b_live_splice', {})
    if tb.get('achieved_y_top') is not None:
        print(f"\n  Tier B rectification: achieved y_top={tb['achieved_y_top']:.4f} "
              f"(target mass frac {_KUBIS_TARGET_Y_TOP_MASS}), "
              f"x_bot={tb['achieved_x_bot']:.6f} "
              f"(target {_KUBIS_TARGET_X_BOT_MASS})")
    if tb.get('condenser_Q_kJ_per_hr') is not None:
        Q = abs(tb['condenser_Q_kJ_per_hr'])
        ratio = Q / _LYND2017_REFERENCE_CONDENSER_DUTY_KJ_PER_HR
        print(f"  Tier B condenser duty: {Q:,.0f} kJ/hr "
              f"({ratio:.2f}x Lynd 2017 reference-case duty "
              f"{_LYND2017_REFERENCE_CONDENSER_DUTY_KJ_PER_HR:,.0f} kJ/hr)")
    past = tb.get('pasteurization') or {}
    if past.get('pasteurized_slurry_T_C') is not None:
        print(f"  Tier B pasteurization: slurry out T = "
              f"{past['pasteurized_slurry_T_C']:.1f} C "
              f"(target ~105 C), steam flow = "
              f"{past['required_steam_flow_kg_hr']:,.0f} kg/hr")
    print("=" * 70)

    return {
        'baseline_result': baseline_result,
        'wwt_splice_report': wwt_splice_report,
        'pellet_result': pellet_result,
        'tier_a_report': tier_a_report,
        'tier_b_result': tier_b_result,
        'report': report,
        'ethanol_MESP_gal_before_tier_a': ethanol_MESP_gal_before_tier_a,
        'ethanol_MESP_gal_after_full_scenario_ii': ethanol_MESP_gal_after,
    }


def print_kubis_wwt_fork_report(pellet_price: float = None,
                                 run_tier_a_resimulate: bool = True,
                                 run_tier_b_resimulate: bool = True,
                                 use_two_feed_column: bool = False,
                                 apply_wwt_splice: bool = True,
                                 save_to_excel: bool = True,
                                 output_dir=None):
    """
    Same house-style baseline report as
    ethanol_only_mesp_cornstover_full_scenario_ii.print_full_scenario_ii_report(),
    with the Kubis WWT splice's own diagnostics added.
    """
    kwargs = {}
    if pellet_price is not None:
        kwargs['pellet_price'] = pellet_price

    result = solve_ethanol_only_mesp_with_kubis_wwt_fork(
        run_tier_a_resimulate=run_tier_a_resimulate,
        run_tier_b_resimulate=run_tier_b_resimulate,
        use_two_feed_column=use_two_feed_column,
        apply_wwt_splice=apply_wwt_splice,
        **kwargs,
    )
    pellet_result = result['pellet_result']
    FE = pellet_result['F']
    tea = pellet_result['tea']
    corn_stover_stream = FE.stream.corn_stover
    pellet_bagged = pellet_result['pellet_streams']['pellet_bagged']
    tb = result['report'].get('tier_b_live_splice', {})
    wwt = result['wwt_splice_report']

    mesp_gal = result['ethanol_MESP_gal_after_full_scenario_ii']
    tier_b_ok = result['tier_b_result'].get('applied') and \
        result['tier_b_result'].get('resimulate_ok', True) is not False

    irr = tea.solve_IRR()
    payback = tea.TCI / (tea.sales - tea.AOC)

    print("\n" + "=" * 70)
    print("BASELINE REPORT -- Corn Stover Ethanol-Only, Kubis WWT fork "
          "(+ Tier A + live Tier B)")
    print("=" * 70)
    print(f"  Kubis WWT splice applied & resimulated OK: "
          f"{wwt.get('applied') and wwt.get('resimulate_ok', True) is not False}")
    print(f"  Tier B live splice applied & resimulated OK: {tier_b_ok}")
    if not tier_b_ok:
        print("  *** MESP below does NOT reflect a working Tier B splice ***")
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
    print(f"  CEPCI:             {bst.settings.CEPCI:.1f}")
    print("=" * 70)
    # 2026-10-19: FINAL makeup natural gas, read from the solved system (the
    # "[pellet] NG makeup at PELLET STAGE" line above is taken before the
    # Tier A/B splices and is not the final value).
    try:
        _ng = FE.BT.natural_gas
        _ng_price = bst.stream_utility_prices.get('Natural gas', 0.0)
        print(f"  Natural gas (final, BT makeup): {_ng.F_mass:,.1f} kg/hr -> "
              f"${_ng.F_mass * _ng_price * tea.operating_hours / 1e6:.2f}M/yr "
              f"at ${_ng_price:.4f}/kg")
    except Exception as e:
        print(f"  Natural gas (final, BT makeup): could not read ({e!r})")
    print("=" * 70)
    if tb.get('achieved_y_top') is not None:
        print(f"  Tier B y_top:      {tb['achieved_y_top']:.4f} (target 0.925)")
        print(f"  Tier B x_bot:      {tb['achieved_x_bot']:.6f} (target 0.0005)")
    print("=" * 70)

    # --- shared baseline record (added 2026-10-06; moved ahead of the diagnostics below
    # so it records the system exactly as solved). Reads the live objects only (no
    # simulate / solve_price / sampling, no random seed) and writes
    # baseline_record_<label>.json/.xlsx next to the other outputs when save_to_excel is
    # True. A failure here is printed with its traceback but never touches the results
    # above or the return value.
    if save_to_excel:
        try:
            from baseline_record import record_baseline
            _tier_b = result['tier_b_result']
            _rec_dir = Path(output_dir) if output_dir else (_CBP_BIOREFINERY / 'Output' / 'corn_stover_kubis_2019_wwt_fork')
            record_baseline(
                label=('ethanol_2019_' + ('wwt_splice' if wwt.get('applied') else 'full_wwt')
                      + ('_twofeed' if use_two_feed_column else '')),
                system=tea.system,
                tea=tea,
                out_dir=_rec_dir,
                flags={
                    'cost_year': '2019',
                    'wwt_splice_requested': bool(apply_wwt_splice),
                    'wwt_splice_applied': bool(wwt.get('applied')),
                    'wwt_resimulate_ok': wwt.get('resimulate_ok'),   # raw: True / False / None (not attempted)
                    'tier_a_resimulate_requested': bool(run_tier_a_resimulate),
                    'tier_b_resimulate_requested': bool(run_tier_b_resimulate),
                    'tier_b_applied': bool(_tier_b.get('applied')),
                    'tier_b_resimulate_ok': _tier_b.get('resimulate_ok'),   # raw: True / False / None (not attempted)
                    'tier_b_applied_and_ok': bool(tier_b_ok),
                    'pellet_scenario': True,
                    'build_etj': False,
                    'use_two_feed_column': bool(use_two_feed_column),
                },
                kpis={
                    'MESP_USD_per_gal': mesp_gal,
                    'MESP_before_splices_USD_per_gal': result['ethanol_MESP_gal_before_tier_a'],
                    'IRR': irr,
                    'payback_yr': payback,
                    'TCI_USD': tea.TCI,
                    'AOC_USD_per_yr': tea.AOC,
                    'sales_USD_per_yr': tea.sales,
                },
                script=__file__,
            )
        except Exception:
            import traceback
            traceback.print_exc()
            print("  NOTE: baseline_record failed (traceback above); the results printed "
                  "above are unaffected.")

    # --- MESP contribution breakdown + brine diagnostic (added on request) ---
    scenario_tag = 'fork' if apply_wwt_splice else 'control'
    effect_summary = None
    try:
        from mesp_contribution_report import (
            mesp_contribution_breakdown, report_brine_stream,
            wwt_effect_summary,
        )
        from parameters import ETHANOL_DENSITY_KGL, LITER_PER_GALLON
        ethanol_product = FE.stream.ethanol_product
        ethanol_density_kggal = LITER_PER_GALLON * ETHANOL_DENSITY_KGL
        mesp_contribution_breakdown(
            tea, ethanol_product, corn_stover_stream, ethanol_density_kggal,
            coproduct_streams=[pellet_bagged],
        )
        report_brine_stream(FE, operating_hours=tea.system.operating_hours)
        # 2026-09-02 addition: finer-grained decomposition of the
        # "Co-product credits" and "Utilities" lines above, isolating
        # exactly the effects kubis_anaerobic_only_wwt_splice.py's own
        # docstring calls out as competing (pellet credit, caustic feed,
        # process/RO makeup water, electricity). See
        # mesp_contribution_report.wwt_effect_summary's docstring for the
        # method and its limits.
        effect_summary = wwt_effect_summary(
            tea, ethanol_product, corn_stover_stream, ethanol_density_kggal,
            pellet_stream=pellet_bagged,
            label=f"{scenario_tag}: {'Kubis anaerobic-only WWT' if apply_wwt_splice else 'full NREL WWT (control)'}",
        )
        gap_abs = mesp_gal - KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL
        gap_pct = gap_abs / KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL * 100
        print(f"\n  vs. Kubis's own reported Scenario II MESP "
              f"(${KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL:.2f}/gal): "
              f"{gap_abs:+.3f}/gal ({gap_pct:+.1f}%)")
    except Exception as e:
        print(f"  NOTE: MESP contribution / brine / effect-summary report "
              f"failed ({e!r}) -- this does not affect the MESP result "
              "above. NOTE: the brine diagnostic specifically no longer "
              "applies once the Kubis WWT splice removes S604 "
              "(ReverseOsmosis) -- expect this to fail or read zero after "
              "a successful splice, that is not itself a bug.")

    if save_to_excel:
        out_dir = Path(output_dir) if output_dir else (_CBP_BIOREFINERY / 'Output' / 'corn_stover_kubis_2019_wwt_fork')
        out_dir.mkdir(parents=True, exist_ok=True)
        try:
            # FIXED (2026-09-02): filename used to be the SAME regardless
            # of apply_wwt_splice, so running --no-wwt-splice after the
            # fork run silently overwrote the fork run's Excel report (and
            # vice versa). Now scenario-tagged so both can coexist.
            xlsx_path = out_dir / f'ethanol_only_kubis_wwt_{scenario_tag}_report.xlsx'
            tea.save_report(str(xlsx_path))
            print(f"Full TEA report (Excel) saved: {xlsx_path}")
        except Exception as e:
            print(f"  NOTE: tea.save_report() Excel export failed ({e!r})")
        if effect_summary is not None:
            try:
                import json
                json_path = out_dir / f'wwt_effect_summary_{scenario_tag}.json'
                payload = dict(effect_summary)
                payload['scenario_tag'] = scenario_tag
                payload['apply_wwt_splice'] = apply_wwt_splice
                payload['tci_usd'] = float(payload['tci_usd'])
                json_path.write_text(json.dumps(payload, indent=2))
                print(f"WWT effect summary (JSON) saved: {json_path}")
            except Exception as e:
                print(f"  NOTE: wwt_effect_summary JSON export failed ({e!r})")


    return {
        'mesp_gal': mesp_gal, 'irr': irr, 'payback': payback,
        'tea': tea, 'result': result, 'tier_b_ok': tier_b_ok,
        'effect_summary': effect_summary, 'scenario_tag': scenario_tag,
    }


if __name__ == '__main__':
    import sys as _sys
    _use_two_feed = '--two-feed' in _sys.argv
    _skip_wwt_splice = '--no-wwt-splice' in _sys.argv
    if _use_two_feed:
        print("  [CLI] --two-feed flag set -- using the real two-feed "
              "RectificationColumn (opt-in, see its own docstring for "
              "the disclosed convergence risk).")
    if _skip_wwt_splice:
        print("  [CLI] --no-wwt-splice flag set -- running the ORIGINAL "
              "full-NREL-WWT-train path for comparison.")
    result = print_kubis_wwt_fork_report(
        use_two_feed_column=_use_two_feed,
        apply_wwt_splice=not _skip_wwt_splice,
    )
