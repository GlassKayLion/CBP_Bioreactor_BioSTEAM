#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kubis_saf_biorefinery.py
=========================
Builds the full corn stover biorefinery -- feedstock through ethanol to
ETJ/SAF -- on the Kubis et al. (2023) economic basis, with the pellet
co-product scenario and both live Scenario II splices (Tier A, Tier B)
applied. Same setup validated for the ethanol-only pellet case study in
``ethanol_only_mesp_cornstover_full_scenario_ii.py``, but with
``build_etj=True`` so SAF (not ethanol) is the priced product.

CAVEAT: Tier A/B have only ever been validated against the ethanol-only
(build_etj=False) pipeline. Combining them with build_etj=True is new --
check ``tier_b_result['resimulate_ok']`` before trusting MSSP downstream.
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
    raise FileNotFoundError(f"no ancestor of {start} contains {sentinel!r}")


_HERE = Path(__file__).resolve().parent
_CORNSTOVER_DIR = _HERE.parent
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ') / 'ATJ'
_SHARED = _CBP_BIOREFINERY / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation'

# Reversed insertion order so _HERE/_CORNSTOVER_DIR (local, most specific)
# outrank _SHARED -- see full_scenario_ii's own note on this footgun.
for _p in reversed((str(_CORNSTOVER_DIR), str(_CBP_BIOREFINERY), str(_ATJ_ROOT), str(_HERE), str(_SHARED))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from cbp_etj_biorefinery_cornstover_kubis import (  # noqa: E402
    build_integrated_biorefinery, KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG,
)
from pellet_scenario_poplar import apply_pellet_scenario  # noqa: E402
from scenario_ii_integration_driver_cornstover import (  # noqa: E402
    apply_tier_a_live_splices, KUBIS_CEPCI_2019,
    KUBIS_CORNSTOVER_PRICE_USD_PER_KG, KUBIS_PELLET_PRICE_USD_PER_KG,
)
from tier_b_live_splice_cornstover import apply_tier_b_live_splice  # noqa: E402
from parameters import SAF_DENSITY_KGGAL  # noqa: E402

# Same Kubis et al. (2023) Tier B rectification targets that
# print_full_scenario_ii_report() checks the ethanol-only build against.
# NOTE: this 84.9e6 kJ/hr (-20.3 MMkcal/hr) figure is from LYND 2017's
# reference-case rectification column (2 atm, 35 stages), NOT from Kubis.
# Kubis does not disclose a condenser duty for the revised Scenario I column
# (3.1 atm, 24 stages, feeds at 16/10) that this model implements, so any
# ratio against it is a comparison with Lynd 2017 across a different column
# geometry -- not an open Kubis validation gap.
_LYND2017_REFERENCE_CONDENSER_DUTY_KJ_PER_HR = 84.9e6


def build_kubis_saf_biorefinery(
    pellet_price: float = KUBIS_PELLET_PRICE_USD_PER_KG,
    run_tier_a_resimulate: bool = True,
    run_tier_b_resimulate: bool = True,
):
    """
    Build the Kubis-basis corn stover biorefinery through to SAF, with the
    pellet scenario and both Scenario II splices applied, then solve MSSP.

    Returns
    -------
    dict with 'pellet_result' (includes etj_sys/SAF_stream via its 'F'
    flowsheet), 'tier_a_report', 'tier_b_result', 'report', 'MSSP_gal'.
    """
    print("=" * 70)
    print("Kubis-basis corn stover biorefinery: feedstock -> SAF, "
          "pellet Scenario II (Tier A + Tier B)")
    print("=" * 70)

    baseline_result = build_integrated_biorefinery(
        cepci=KUBIS_CEPCI_2019,
        cornstover_price=KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
        build_etj=True,
    )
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
    )
    if not tier_b_result.get('applied') or not tier_b_result.get('resimulate_ok', True):
        print("  WARNING: Tier B live splice did not apply/resimulate cleanly "
              "-- see report.get('tier_b_live_splice_abort_reason').")

    # Surface Tier B's own diagnostics here too, instead of only trusting
    # 'applied'/'resimulate_ok' -- same comparison print_full_scenario_ii_report()
    # does for the ethanol-only build.
    if tier_b_result.get('achieved_y_top') is not None:
        print(f"  Tier B y_top:       {tier_b_result['achieved_y_top']:.4f} (target 0.925)")
        print(f"  Tier B x_bot:       {tier_b_result['achieved_x_bot']:.6f} (target 0.0005)")
    if tier_b_result.get('condenser_Q_kJ_per_hr') is not None:
        _Q = abs(tier_b_result['condenser_Q_kJ_per_hr'])
        print(f"  Tier B condenser Q: {_Q:,.0f} kJ/hr "
              f"({_Q / _LYND2017_REFERENCE_CONDENSER_DUTY_KJ_PER_HR:.2f}x Kubis ref, "
              f"{_LYND2017_REFERENCE_CONDENSER_DUTY_KJ_PER_HR:,.0f} kJ/hr)")

    tea = pellet_result['tea']
    FE = pellet_result['F']
    SAF_stream = FE.stream.SAF
    MSSP_kg = tea.solve_price(SAF_stream)
    SAF_stream.price = MSSP_kg  # must precede solve_IRR()
    MSSP_gal = MSSP_kg * SAF_DENSITY_KGGAL

    print(f"\n  MSSP: ${MSSP_gal:.3f}/gal SAF (Kubis basis, full Scenario II)")

    return {
        'pellet_result': pellet_result,
        'tier_a_report': tier_a_report,
        'tier_b_result': tier_b_result,
        'report': report,
        'MSSP_gal': MSSP_gal,
    }


if __name__ == '__main__':
    build_kubis_saf_biorefinery()
