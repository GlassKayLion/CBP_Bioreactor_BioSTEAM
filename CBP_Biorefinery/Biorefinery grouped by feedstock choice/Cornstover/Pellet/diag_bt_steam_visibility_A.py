# -*- coding: utf-8 -*-
"""
diag_bt_steam_visibility_A.py -- IN-MEMORY diagnostic for configuration A.

STATUS: NOT executed against the real Kubis / Scenario II system. Smoke-run only against
a toy BoilerTurbogenerator + a mock of the A module (see the writer's session).

Purpose: show, inside YOUR real configuration-A model, whether Tier A Task 1 (the
`BT.agent = agent` line in scenario_ii_integration_driver_cornstover.py) removes the
process low-pressure steam demand from the boiler-turbogenerator's steam accounting.

WHAT IT WRITES: this script itself writes no file and uses no random numbers. BUT the
build it calls (build_integrated_biorefinery) is the same build configuration A runs, and
that build runs tea.solve_price / solve_IRR and the shared CBP_Modified_Biorefinery.py
writes xlsx files (VOC_cs_3.xlsx, COST_BREAKDOWN_CS_updated.xlsx,
Scale_performance_CBP_final.xlsx in the pilot copy) to the CURRENT WORKING DIRECTORY. To
keep those out of your folders, main() switches to a fresh temporary directory for the
build and deletes it afterwards. It never calls tea.save_report, never solves the final
MSSP, never runs Tier B, and saves no result.

What it does:
  1. Builds configuration A exactly as saf_config_a_2024_solids_bt_full_wwt.py does
     (same build_integrated_biorefinery(...) call and constants imported from that file).
  2. Snapshot 0: BT as built, before Tier A (first without, then with BT.simulate()).
  3. Applies ONLY Task 1 (`_apply_tier_a_task1_elevated_steam`) from the driver module
     that A imports, then snapshot 1 (BT.simulate()).
  4. Re-adds the previous agent to BT.other_agents (if absent), snapshot 2.
Each snapshot prints: BT.agent.ID, BT.other_agents IDs, the heat duty (MW) of the heat
utilities the BT counted (BT.steam_utilities), the low-pressure-steam duty (MW) actually
drawn by all other units (BT.other_units), BT heat content (MW), BT Work (MW), and
natural gas fed to the BT (kg/hr).

CAVEATS: (a) "Task 1 only" means whichever driver version is on your path: if the fix
(previous agent re-added to BT.other_agents) is already in that driver, snapshot 1 will
already count low-pressure steam, and the script prints which case you are in.
(b) Snapshots are a standalone BT.simulate() with every other unit frozen at its built
state; they omit Task 4's biogas split, Task 5 and the full-system re-simulation, so the
Work / natural-gas numbers here are not the final post-Tier-A values. What they show is
the mechanism: low-pressure steam drawn vs counted. (c) The in-memory plant is left in a
deliberately inconsistent state and Task 1 appends the elevated-pressure agent to the
global bst.HeatUtility.heating_agents; do not reuse `plant` after this script.

Usage: save this file INTO the Cornstover/Pellet folder (it imports the A module from its
own directory) and run it with your normal python:
    python diag_bt_steam_visibility_A.py
Takes about as long as one build of configuration A (no Tier A re-simulation, no Tier B).
"""
import os
import tempfile

import saf_config_a_2024_solids_bt_full_wwt as A

LP_ID = 'low_pressure_steam'


def _mw(kj_per_hr):
    return kj_per_hr / 3600.0 / 1000.0


def snapshot(tag, BT, simulate=True):
    if simulate:
        BT.simulate()
    counted = {}
    for hu in BT.steam_utilities:
        counted[hu.agent.ID] = counted.get(hu.agent.ID, 0.0) + hu.duty
    lp_drawn = 0.0
    n_lp_units = 0
    for u in BT.other_units:
        for hu in u.heat_utilities:
            if hu.agent and hu.agent.ID == LP_ID:
                lp_drawn += hu.duty
                n_lp_units += 1
    H_content_MW = _mw(BT.total_steam * 39000.0)
    print(f"\n--- {tag}")
    print(f"  BT class: {type(BT).__name__}")
    print(f"  BT.agent.ID: {BT.agent.ID}")
    print(f"  BT.other_agents IDs: {[a.ID for a in BT.other_agents]}")
    print(f"  heat utilities COUNTED by BT (MW, by agent): "
          f"{ {k: round(float(_mw(v)), 3) for k, v in counted.items()} }")
    print(f"  {LP_ID} actually drawn by other units: {_mw(lp_drawn):,.2f} MW "
          f"({n_lp_units} heat utilities)")
    print(f"  BT heat content: {H_content_MW:,.2f} MW")
    print(f"  BT Work: {BT.design_results['Work'] / 1000.0:,.2f} MW")
    print(f"  natural gas fed to BT (ins[3]): {BT.ins[3].F_mass:,.1f} kg/hr")
    return {'counted_MW': {k: _mw(v) for k, v in counted.items()},
            'lp_drawn_MW': _mw(lp_drawn), 'H_content_MW': H_content_MW,
            'Work_MW': BT.design_results['Work'] / 1000.0,
            'NG_kg_hr': BT.ins[3].F_mass}


def main():
    _orig_cwd = os.getcwd()
    with tempfile.TemporaryDirectory(prefix='diag_bt_steam_') as _tmp:
        os.chdir(_tmp)   # the build writes xlsx files to the CWD; keep them out of your folders
        try:
            plant = A.build_integrated_biorefinery(
                cost_year='2024',
                cepci=A._CEPCI_2024,
                electricity_price=A._ELECTRICITY_PRICE_2024,
                cornstover_price=A.CORNSTOVER_PRICE_2024_USD_PER_KG,
                build_etj=True,
            )
        finally:
            os.chdir(_orig_cwd)
    FE = plant['F']
    BT = FE.BT
    previous_agent = BT.agent
    snapshot("0a. as built (before Tier A), NOT re-simulated", BT, simulate=False)
    s0b = snapshot("0b. as built (before Tier A), BT.simulate()", BT)

    other_ids_before = [a.ID for a in BT.other_agents]
    task1_report = {}
    A._tier_a_driver._apply_tier_a_task1_elevated_steam(FE, task1_report)
    other_ids_after = [a.ID for a in BT.other_agents]
    driver_readds = previous_agent.ID in other_ids_after and previous_agent.ID not in other_ids_before
    print(f"\n  Task 1 as run by THIS driver re-added '{previous_agent.ID}' to BT.other_agents: "
          f"{driver_readds}  (report keys: {sorted(task1_report.get('task1_elevated_steam', {}))})")
    s1 = snapshot("1. after Tier A Task 1 only, BT.simulate()", BT)

    if previous_agent.ID not in {a.ID for a in BT.other_agents} and previous_agent.ID != BT.agent.ID:
        BT.other_agents = [*BT.other_agents, previous_agent]
    s2 = snapshot("2. after re-adding the previous agent to BT.other_agents, BT.simulate()", BT)

    print("\n" + "=" * 70)
    print("SUMMARY (MW)")
    print(f"  driver on your path re-adds the old agent after Task 1: {driver_readds}")
    print(f"  low-pressure steam drawn by process units (snapshot 1): {s1['lp_drawn_MW']:,.2f}")
    print(f"  low-pressure steam COUNTED by BT: before Tier A "
          f"{s0b['counted_MW'].get(LP_ID, 0.0):,.2f} | after Task 1 "
          f"{s1['counted_MW'].get(LP_ID, 0.0):,.2f} | after re-add "
          f"{s2['counted_MW'].get(LP_ID, 0.0):,.2f}")
    print(f"  BT Work: before {s0b['Work_MW']:,.2f} | after Task 1 {s1['Work_MW']:,.2f} "
          f"| after re-add {s2['Work_MW']:,.2f}")
    print(f"  natural gas to BT (kg/hr): before {s0b['NG_kg_hr']:,.1f} | after Task 1 "
          f"{s1['NG_kg_hr']:,.1f} | after re-add {s2['NG_kg_hr']:,.1f}")
    print("=" * 70)


if __name__ == '__main__':
    main()
