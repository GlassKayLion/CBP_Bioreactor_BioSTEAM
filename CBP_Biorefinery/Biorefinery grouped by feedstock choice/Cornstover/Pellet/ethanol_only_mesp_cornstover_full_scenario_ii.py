#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ethanol_only_mesp_cornstover_full_scenario_ii.py
==================================================

Same corn stover ethanol-only, Kubis-basis build as
``ethanol_only_mesp_cornstover.py``, but goes one step further: applies
Tier B (Task 1 distillation redesign, Task 2 CO2 scrubber loop, AND Task 3
pasteurization heat recovery) as a REAL LIVE SPLICE into the system --
replacing D402/M402/D403/PastPump/PastHX -- before solving price, via
``tier_b_live_splice_cornstover.apply_tier_b_live_splice``. Unlike the
original drivers, Tier B's cost and physics here actually reach MESP; it
is not a standalone diagnostic.

The feedwater preheater (part of Task 3) runs as a real, live diagnostic
but is NOT wired back into the slurry path -- see
``tier_b_live_splice_cornstover.py``'s module docstring for why.

Run as a script
----------------
::

    python ethanol_only_mesp_cornstover_full_scenario_ii.py
"""

from __future__ import annotations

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


_HERE = Path(__file__).resolve().parent
_CORNSTOVER_DIR = _HERE.parent
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ') / 'ATJ'
# *** VERIFY/EDIT THIS PATH *** -- same shared-modules location as
# ethanol_only_mesp_cornstover.py / scenario_ii_integration_driver_cornstover.py.
_SHARED_MODULES_DIR = _CBP_BIOREFINERY / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation'

for _p in reversed((str(_CORNSTOVER_DIR), str(_CBP_BIOREFINERY), str(_ATJ_ROOT),
                    str(_HERE), str(_SHARED_MODULES_DIR))):
    # BUG FOUND AND FIXED (confirmed live: a diagnostic print showed
    # RectificationColumnBD resolving to the Poplar copy instead of the
    # Pellet one, even though _HERE -- the Pellet dir -- was clearly
    # intended to take priority as the local/primary directory).
    # `sys.path.insert(0, _p)` called repeatedly in a forward loop
    # REVERSES the intended priority: whatever gets inserted LAST ends up
    # at index 0 (highest priority). Since _SHARED_MODULES_DIR was last in
    # the original tuple, it was silently winning over _HERE every time
    # this bootstrap ran. Iterating in reverse fixes it: the first item in
    # the tuple (_CORNSTOVER_DIR) is now inserted last, landing at index 0
    # as intended, with _SHARED_MODULES_DIR correctly ending up lowest
    # priority as a fallback rather than shadowing local files.
    if _p not in sys.path:
        sys.path.insert(0, _p)

import biosteam as bst  # noqa: E402

from cbp_etj_biorefinery_cornstover_kubis import (  # noqa: E402
    build_integrated_biorefinery,
    KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG,
)
from pellet_scenario_poplar import apply_pellet_scenario  # noqa: E402

from scenario_ii_integration_driver_cornstover import (  # noqa: E402
    apply_tier_a_live_splices,
    KUBIS_CEPCI_2019,
    KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
    KUBIS_PELLET_PRICE_USD_PER_KG,
)
from tier_b_live_splice_cornstover import apply_tier_b_live_splice  # noqa: E402

# NOTE: this 84.9e6 kJ/hr (-20.3 MMkcal/hr) figure is from LYND 2017's
# reference-case rectification column (2 atm, 35 stages), NOT from Kubis.
# Kubis does not disclose a condenser duty for the revised Scenario I column
# (3.1 atm, 24 stages, feeds at 16/10) that this model implements, so any
# ratio against it is a comparison with Lynd 2017 across a different column
# geometry -- not an open Kubis validation gap.
_LYND2017_REFERENCE_CONDENSER_DUTY_KJ_PER_HR = 84.9e6
_KUBIS_TARGET_Y_TOP_MASS = 0.925
_KUBIS_TARGET_X_BOT_MASS = 0.0005


def solve_ethanol_only_mesp_with_full_scenario_ii(
    pellet_price: float = KUBIS_PELLET_PRICE_USD_PER_KG,
    run_tier_a_resimulate: bool = True,
    run_tier_b_resimulate: bool = True,
    use_two_feed_column: bool = False,
):
    """
    Build the corn stover CBP-only (no ETJ) biorefinery, apply the pellet
    scenario, Tier A splices, THEN Tier B's live distillation-train splice
    (not a standalone diagnostic), then re-solve price.

    use_two_feed_column (default False): passed straight through to
    apply_tier_b_live_splice -- opts into the real, genuine two-feed
    RectificationColumn instead of the single-feed RectificationColumnBD
    adapter. See that function's own docstring for the real, disclosed
    convergence risk before setting this True.

    Returns
    -------
    dict with keys:
        'baseline_result', 'pellet_result', 'tier_a_report',
        'tier_b_result' (return of apply_tier_b_live_splice), 'report'
        (combined flat report dict), 'ethanol_MESP_gal_before_tier_a',
        'ethanol_MESP_gal_after_full_scenario_ii'.
    """
    print("=" * 70)
    print("Ethanol-only MESP -- CORN STOVER, FULL Scenario II "
          "(Tier A + LIVE Tier B splice)")
    print("(Kubis economic basis: CEPCI=607.5, feedstock=$81.37/dry short ton, "
          "pellets=$166/Mg)")
    print("=" * 70)

    baseline_result = build_integrated_biorefinery(
        cepci=KUBIS_CEPCI_2019,
        cornstover_price=KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
        build_etj=False,
    )
    ethanol_MESP_gal_before_tier_a = baseline_result['MESP_gal']
    print(f"\n  Ethanol MESP before pellet scenario / Tier A / Tier B: "
          f"${ethanol_MESP_gal_before_tier_a:.3f}/gal (NOT the final answer)")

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

    # Re-solve price against whatever state the system is actually in now
    # (post-Tier-A, and post-Tier-B if it applied and resimulated OK).
    tea = pellet_result['tea']
    ethanol_product = pellet_result['F'].stream.ethanol_product
    from parameters import ETHANOL_DENSITY_KGL, LITER_PER_GALLON
    ethanol_density_kggal = LITER_PER_GALLON * ETHANOL_DENSITY_KGL

    MESP_kg_after = tea.solve_price(ethanol_product)
    ethanol_product.price = MESP_kg_after
    ethanol_MESP_gal_after_full_scenario_ii = MESP_kg_after * ethanol_density_kggal

    print("\n" + "=" * 70)
    print("RESULT")
    print("=" * 70)
    print(f"  Ethanol MESP BEFORE Scenario II: "
          f"${ethanol_MESP_gal_before_tier_a:.3f}/gal")
    print(f"  Ethanol MESP AFTER  Tier A + Tier B (live): "
          f"${ethanol_MESP_gal_after_full_scenario_ii:.3f}/gal  "
          f"<-- this is the answer, IF Tier B applied and resimulated OK "
          f"(see above)")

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
        'pellet_result': pellet_result,
        'tier_a_report': tier_a_report,
        'tier_b_result': tier_b_result,
        'report': report,
        'ethanol_MESP_gal_before_tier_a': ethanol_MESP_gal_before_tier_a,
        'ethanol_MESP_gal_after_full_scenario_ii': ethanol_MESP_gal_after_full_scenario_ii,
    }


def print_full_scenario_ii_report(pellet_price: float = None,
                                   run_tier_a_resimulate: bool = True,
                                   run_tier_b_resimulate: bool = True,
                                   use_two_feed_column: bool = False,
                                   save_to_excel: bool = True,
                                   output_dir=None):
    """
    Baseline (deterministic, no Monte Carlo) report for the full Tier A +
    live Tier B corn stover ethanol-only system. Same house style as
    ``ethanol_only_uncertainty_cornstover.print_baseline_report``, with
    Tier B's own diagnostics added.

    use_two_feed_column (default False): see apply_tier_b_live_splice's
    own docstring for the real, disclosed convergence risk before True.
    """
    kwargs = {}
    if pellet_price is not None:
        kwargs['pellet_price'] = pellet_price

    result = solve_ethanol_only_mesp_with_full_scenario_ii(
        run_tier_a_resimulate=run_tier_a_resimulate,
        run_tier_b_resimulate=run_tier_b_resimulate,
        use_two_feed_column=use_two_feed_column,
        **kwargs,
    )
    pellet_result = result['pellet_result']
    FE = pellet_result['F']
    tea = pellet_result['tea']
    corn_stover_stream = FE.stream.corn_stover
    pellet_bagged = pellet_result['pellet_streams']['pellet_bagged']
    tb = result['report'].get('tier_b_live_splice', {})

    mesp_gal = result['ethanol_MESP_gal_after_full_scenario_ii']
    tier_b_ok = result['tier_b_result'].get('applied') and \
        result['tier_b_result'].get('resimulate_ok', True) is not False

    irr = tea.solve_IRR()
    payback = tea.TCI / (tea.sales - tea.AOC)

    print("\n" + "=" * 70)
    print("BASELINE REPORT -- Corn Stover Ethanol-Only, FULL Scenario II "
          "(Tier A + live Tier B)")
    print("=" * 70)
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
    if tb.get('achieved_y_top') is not None:
        print(f"  Tier B y_top:      {tb['achieved_y_top']:.4f} (target 0.925)")
        print(f"  Tier B x_bot:      {tb['achieved_x_bot']:.6f} (target 0.0005)")
    if tb.get('condenser_Q_kJ_per_hr') is not None:
        Q = abs(tb['condenser_Q_kJ_per_hr'])
        print(f"  Tier B condenser Q: {Q:,.0f} kJ/hr "
              f"({Q/_LYND2017_REFERENCE_CONDENSER_DUTY_KJ_PER_HR:.2f}x Kubis ref)")
    print("=" * 70)

    # --- MESP contribution breakdown + brine diagnostic (added on request) ---
    try:
        from mesp_contribution_report import (
            mesp_contribution_breakdown, report_brine_stream,
        )
        from parameters import ETHANOL_DENSITY_KGL, LITER_PER_GALLON
        ethanol_product = FE.stream.ethanol_product
        ethanol_density_kggal = LITER_PER_GALLON * ETHANOL_DENSITY_KGL
        mesp_contribution_breakdown(
            tea, ethanol_product, corn_stover_stream, ethanol_density_kggal,
            coproduct_streams=[pellet_bagged],
        )
        report_brine_stream(FE, operating_hours=tea.system.operating_hours)
    except Exception as e:
        print(f"  NOTE: MESP contribution / brine report failed ({e!r}) "
              "-- this does not affect the MESP result above.")

    if save_to_excel:
        out_dir = Path(output_dir) if output_dir else (_CBP_BIOREFINERY / 'Output' / 'corn_stover_kubis_2019')
        out_dir.mkdir(parents=True, exist_ok=True)
        try:
            xlsx_path = out_dir / 'ethanol_only_full_scenario_ii_report.xlsx'
            tea.save_report(str(xlsx_path))
            print(f"Full TEA report (Excel) saved: {xlsx_path}")
        except Exception as e:
            print(f"  NOTE: tea.save_report() Excel export failed ({e!r})")

    return {
        'mesp_gal': mesp_gal, 'irr': irr, 'payback': payback,
        'tea': tea, 'result': result, 'tier_b_ok': tier_b_ok,
    }


if __name__ == '__main__':
    import sys as _sys
    # Simple opt-in: `python ethanol_only_mesp_cornstover_full_scenario_ii.py --two-feed`
    _use_two_feed = '--two-feed' in _sys.argv
    if _use_two_feed:
        print("  [CLI] --two-feed flag set -- using the real two-feed "
              "RectificationColumn (opt-in, see its own docstring for "
              "the disclosed convergence risk).")
    result = print_full_scenario_ii_report(use_two_feed_column=_use_two_feed)
