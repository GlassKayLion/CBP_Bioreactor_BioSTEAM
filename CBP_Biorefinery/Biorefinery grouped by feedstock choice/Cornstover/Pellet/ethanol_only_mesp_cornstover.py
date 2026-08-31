#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ethanol_only_mesp_cornstover.py
================================

Solves the minimum ethanol selling price (MESP) for corn-stover-to-ethanol
production alone, WITH the Kubis et al. 2023 Scenario II changes actually
applied (CAPEX fix, elevated-pressure steam agent, biogas boiler/turbine
split) -- on Kubis's own economic basis (2019 CEPCI, $81.37/dry short ton
feedstock, $166/Mg pellets).

Why this is a separate script and not just ``build_integrated_biorefinery(
ethanol_split=0)``
-----------------------------------------------------------------------------
Setting ``ethanol_split=0`` alone still builds the full ETJ system (just fed
with ~zero flow) -- which either (a) risks a zero-flow simulation failure in
ETJ's reactor/cost correlations, or (b) if it happens to simulate anyway,
silently still counts ETJ's capital cost in the TEA for a plant that a real
ethanol-only build would never construct. Neither is the right answer to
"what's the MESP if this were an ethanol-only plant". Instead, this script
uses ``build_integrated_biorefinery(build_etj=False, ...)`` -- a real branch
added to that function which skips constructing ``etj_sys`` entirely, skips
the ETJ-wastewater and ETJ-waste-gas routing, and solves price on the actual
ethanol product stream rather than a fixed co-product price assumption.

Why the price must be RE-SOLVED after Tier A, not read from
``build_integrated_biorefinery()``'s own return value
-----------------------------------------------------------------------------
Important finding while building this: ``build_integrated_biorefinery()``
solves and prints its own MESP/MSSP BEFORE the pellet scenario or any Tier A
splice (CAPEX fix, elevated steam, biogas turbine) is applied -- and neither
``apply_pellet_scenario`` nor ``apply_tier_a_live_splices`` re-solves price
afterward. That means every MSSP number printed by the existing Scenario II
drivers (poplar $5.371/gal, corn stover $4.153/gal) is a PRE-Scenario-II
baseline figure, not a validated end-state number. This script re-solves
price explicitly after Tier A so the number it reports genuinely reflects
the Scenario II changes.

Scope limit inherited from the existing drivers, disclosed the same way:
Tier B (rectification/heat-recovery chain) has never been spliced back into
the live TEA-scored system in either driver -- it runs standalone on
extracted streams. So this ethanol-only MESP reflects Tier A's cost/duty
impact (CAPEX fix, elevated steam agent, biogas split/turbine) but NOT
Tier B's (rectification column, clean-steam pasteurization heat recovery).
That is an existing, disclosed scope limit, not something new introduced
here.

Run as a script
----------------
::

    python ethanol_only_mesp_cornstover.py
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
# scenario_ii_integration_driver_cornstover.py; see that file's docstring.
_SHARED_MODULES_DIR = _CBP_BIOREFINERY / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation'

for _p in (str(_CORNSTOVER_DIR), str(_CBP_BIOREFINERY), str(_ATJ_ROOT),
           str(_HERE), str(_SHARED_MODULES_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import biosteam as bst  # noqa: E402

from cbp_etj_biorefinery_cornstover_kubis import build_integrated_biorefinery  # noqa: E402
# NOTE: this is the Kubis-year (2019$) copy kept in this directory,
# deliberately NOT the shared cbp_etj_biorefinery_cornstover.py that the
# 2024$ case study depends on -- see that module's docstring.
from pellet_scenario_poplar import apply_pellet_scenario  # noqa: E402

# Reuse the driver's own Tier A splice logic verbatim -- no reason to
# duplicate it; it's feedstock-agnostic and already verified working.
from scenario_ii_integration_driver_cornstover import (  # noqa: E402
    apply_tier_a_live_splices,
    KUBIS_CEPCI_2019,
    KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
    KUBIS_PELLET_PRICE_USD_PER_KG,
)


def solve_ethanol_only_mesp_with_scenario_ii(
    pellet_price: float = KUBIS_PELLET_PRICE_USD_PER_KG,
    run_tier_a_resimulate: bool = True,
):
    """
    Build the corn stover CBP-only (no ETJ) biorefinery, apply the pellet
    scenario and Tier A Scenario II splices, then RE-SOLVE the ethanol
    price so it actually reflects those changes.

    Returns
    -------
    dict with keys:
        'baseline_result', 'pellet_result', 'tier_a_report' -- same as the
        full Scenario II driver.
        'ethanol_MESP_gal_before_tier_a' : float, solved inside
            build_integrated_biorefinery() itself -- i.e. BEFORE the pellet
            scenario or Tier A splices. Reported for comparison only.
        'ethanol_MESP_gal_after_tier_a' : float, the actual answer to
            "MESP for ethanol production with the Scenario II changes" --
            re-solved after CAPEX fix + elevated steam + biogas split.
    """
    print("=" * 70)
    print("Ethanol-only MESP -- CORN STOVER, Scenario II (Tier A) applied")
    print("(Kubis economic basis: CEPCI=607.5, feedstock=$81.37/dry short ton, "
          "pellets=$166/Mg)")
    print("=" * 70)

    baseline_result = build_integrated_biorefinery(
        cepci=KUBIS_CEPCI_2019,
        cornstover_price=KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
        build_etj=False,
    )
    ethanol_MESP_gal_before_tier_a = baseline_result['MESP_gal']
    print(f"\n  Ethanol MESP before pellet scenario / Tier A splices: "
          f"${ethanol_MESP_gal_before_tier_a:.3f}/gal "
          f"(NOT the final answer -- see below)")

    pellet_result = apply_pellet_scenario(baseline_result, pellet_price=pellet_price)

    report = {}
    tier_a_report = apply_tier_a_live_splices(
        pellet_result, run_resimulate=run_tier_a_resimulate,
    )
    report.update(tier_a_report)

    # Re-solve: this is the actual point of this script. Neither
    # apply_pellet_scenario nor apply_tier_a_live_splices re-solves price
    # on their own -- confirmed by reading both; see module docstring.
    tea = pellet_result['tea']
    # Fetch fresh from the live flowsheet rather than trusting whatever
    # object reference was carried through baseline_result/pellet_result --
    # safer if any rebuild step replaced the stream object.
    ethanol_product = pellet_result['F'].stream.ethanol_product
    # Reuse the same density constant build_integrated_biorefinery() itself
    # uses, rather than re-deriving it, to avoid any unit-conversion drift.
    from parameters import ETHANOL_DENSITY_KGL, LITER_PER_GALLON
    ethanol_density_kggal = LITER_PER_GALLON * ETHANOL_DENSITY_KGL

    MESP_kg_after_tier_a = tea.solve_price(ethanol_product)
    ethanol_product.price = MESP_kg_after_tier_a
    ethanol_MESP_gal_after_tier_a = MESP_kg_after_tier_a * ethanol_density_kggal

    print("\n" + "=" * 70)
    print("RESULT")
    print("=" * 70)
    print(f"  Ethanol MESP BEFORE Scenario II (pellet + Tier A): "
          f"${ethanol_MESP_gal_before_tier_a:.3f}/gal")
    print(f"  Ethanol MESP AFTER  Scenario II (pellet + Tier A): "
          f"${ethanol_MESP_gal_after_tier_a:.3f}/gal  <-- this is the answer")
    print("=" * 70)

    return {
        'baseline_result': baseline_result,
        'pellet_result': pellet_result,
        'tier_a_report': tier_a_report,
        'report': report,
        'ethanol_MESP_gal_before_tier_a': ethanol_MESP_gal_before_tier_a,
        'ethanol_MESP_gal_after_tier_a': ethanol_MESP_gal_after_tier_a,
    }


if __name__ == '__main__':
    result = solve_ethanol_only_mesp_with_scenario_ii()
