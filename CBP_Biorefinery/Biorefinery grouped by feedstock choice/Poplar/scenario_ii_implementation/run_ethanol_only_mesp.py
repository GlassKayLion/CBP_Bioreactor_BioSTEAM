#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_ethanol_only_mesp.py
=====================================================
Deterministic MESP for the poplar pellet + CBP + distillation + boiler
biorefinery, with the Tier-A Kubis Scenario II biogas boiler/turbine
split (Task 4) wired onto the boiler. No ETJ upgrading — ethanol is the
final product.

Pipeline
--------
  1. build_ethanol_only_biorefinery()       -- CBP + distillation +
                                                boiler, no ETJ
                                                (ethanol_only_biorefinery_poplar.py)
  2. apply_pellet_scenario(...)              -- pellet co-product train +
                                                gas-fired boiler swap
                                                (pellet_scenario_poplar.py)
  3. _apply_tier_a_task4_biogas_split_turbine(...) -- 61/39 biogas
                                                boiler/turbine split
                                                (scenario_ii_integration_driver.py)
  4. _apply_tier_a_task5_capex_fix(...)      -- corrects BT.installed_cost
                                                (missing 2nd-stage 1.8x
                                                install factor + boiler
                                                reference-anchor bug)
                                                (scenario_ii_integration_driver.py)
  5. resimulate_pellet_system_with_added_units(...) -- re-sync system/TEA
                                                with the new splitter +
                                                turbine-train units
                                                (scenario_ii_resim_fix.py)
  6. Re-solve MESP on the post-splice system (two-pass).

None of the imported functions are modified — this script only composes
them in a new order (ethanol-only instead of CBP+ETJ+pellet). Task 5 is
included because it corrects the installed cost of the SAME BT object
Task 4 splices into (apply_pellet_scenario swaps BT to
GasFiredBoilerTurbogenerator, whose installed_cost is missing a 2nd-stage
1.8x factor on the 'Boiler'/'Gas turbine' line items) -- running Task 4
without Task 5 would price MESP off understated boiler/turbine CAPEX.
Task 1 (elevated-pressure steam, a separate steam-cycle change) is still
intentionally NOT applied — only "the gas boiler" (Task 4) plus its
CAPEX correction (Task 5) were requested.
"""

from __future__ import annotations

import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Path bootstrap — identical ancestor-search strategy already used by
# scenario_ii_integration_driver.py (read, not modified).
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

import biosteam as bst  # noqa: E402

from ethanol_only_biorefinery_poplar import build_ethanol_only_biorefinery  # noqa: E402
from pellet_scenario_poplar import apply_pellet_scenario, PELLET_PRICE_2024  # noqa: E402
from scenario_ii_resim_fix import resimulate_pellet_system_with_added_units  # noqa: E402
from scenario_ii_integration_driver import (  # noqa: E402
    _apply_tier_a_task4_biogas_split_turbine,
    _apply_tier_a_task5_capex_fix,
)
from cbp_etj_biorefinery_poplar import ethanol_density_kggal  # noqa: E402
from parameters import OPERATING_HOURS  # noqa: E402


def run_ethanol_only_mesp(pellet_price: float = PELLET_PRICE_2024):
    """
    Build the ethanol-only pellet+CBP+distillation+boiler biorefinery,
    splice in the Tier-A biogas boiler/turbine split, and solve MESP.

    Returns
    -------
    dict with keys: baseline_result, pellet_result, report, MESP_kg,
                     MESP_gal, ethanol_MMgal_yr
    """
    print("=" * 70)
    print("Ethanol-only MESP -- poplar pellet + CBP + distillation "
          "+ biogas boiler/turbine")
    print("=" * 70)

    baseline_result = build_ethanol_only_biorefinery()
    pellet_result = apply_pellet_scenario(baseline_result, pellet_price=pellet_price)

    FE = pellet_result['F']
    ethanol_stream = FE.stream.ethanol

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

    # tea/sys were re-pointed in place by resimulate_pellet_system_with_added_units
    tea = pellet_result['tea']
    integrated_sys = pellet_result['sys']

    # Re-solve MESP post-splice — the turbine's power export changes the
    # electricity balance, so MESP is re-solved after the splice, not
    # inherited from build_ethanol_only_biorefinery()'s pre-splice value.
    # Two-pass pattern mirrors CBP_Biorefinery_Poplar_BTR.py.
    MESP_kg = tea.solve_price(ethanol_stream)
    ethanol_stream.price = MESP_kg
    integrated_sys.simulate()
    MESP_kg = tea.solve_price(ethanol_stream)
    ethanol_stream.price = MESP_kg
    MESP_gal = MESP_kg * ethanol_density_kggal

    ethanol_MMgal_yr = (
        ethanol_stream.F_mass / ethanol_density_kggal * OPERATING_HOURS / 1e6
    )

    task4_report = report.get('task4_biogas_split_turbine', {})
    task5_report = report.get('task5_capex_fix', {})

    print("\n" + "=" * 70)
    print("RESULTS")
    print("=" * 70)
    if task5_report:
        print(f"  BT installed cost (CAPEX fix): "
              f"${task5_report.get('installed_cost_before_usd', float('nan'))/1e6:.2f} MM "
              f"-> ${task5_report.get('installed_cost_after_usd', float('nan'))/1e6:.2f} MM")
    print(f"  MESP:                        ${MESP_gal:.3f}/gal ethanol")
    print(f"  Ethanol production:          {ethanol_MMgal_yr:.2f} MM gal/yr")
    if task4_report.get('skipped'):
        print(f"  Biogas boiler/turbine split: SKIPPED "
              f"({task4_report.get('reason')})")
    else:
        print(f"  Biogas split -- to boiler:   "
              f"{task4_report.get('to_boiler_F_mass_kg_hr', float('nan')):,.0f} kg/hr (61%)")
        print(f"  Biogas split -- to turbine:  "
              f"{task4_report.get('to_turbine_F_mass_kg_hr', float('nan')):,.0f} kg/hr (39%)")
        print(f"  Turbine net power:           "
              f"{task4_report.get('net_power_kW', float('nan')):,.0f} kW")

    etj_unit_ids = [u.ID for u in integrated_sys.units if 'ETJ' in u.ID.upper()]
    print(f"  ETJ units present in system:  "
          f"{etj_unit_ids or 'NONE (confirmed ethanol-only)'}")
    print("=" * 70 + "\n")

    return dict(
        baseline_result  = baseline_result,
        pellet_result     = pellet_result,
        report            = report,
        MESP_kg           = MESP_kg,
        MESP_gal          = MESP_gal,
        ethanol_MMgal_yr  = ethanol_MMgal_yr,
    )


if __name__ == '__main__':
    run_ethanol_only_mesp()
