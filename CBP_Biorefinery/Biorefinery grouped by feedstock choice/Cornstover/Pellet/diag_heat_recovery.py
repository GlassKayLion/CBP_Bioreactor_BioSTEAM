#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
diag_heat_recovery.py
=====================

READ-ONLY diagnostic. Answers ONE question: does
clean_steam_generator.generate_clean_steam() buy its heat from a utility
agent (process steam) instead of taking it from the rectification condenser
it is sized against?

If it does, the Tier B heat-recovery splice pays for the heat Kubis Scenario I
recovers, which would inflate boiler steam demand, purchased natural gas and
MESP in every run that uses the splice.

It builds only a throwaway pure-water stream and HXutility in a fresh thermo
context -- it does NOT build, simulate or modify the biorefinery, and writes
no files.

STATUS: written without being executed (BioSTEAM is not available where this
was authored). Lines marked [n/a] mean a value could not be read, which is
information, not a pass.

Usage
------
::

    conda activate py39
    cd <this folder>
    python diag_heat_recovery.py
    python diag_heat_recovery.py --duty 271300000
"""

from __future__ import annotations

import sys
import os
import importlib.util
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
_SHARED_MODULES_DIR = _CBP_BIOREFINERY / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation'

for _p in reversed((str(_CORNSTOVER_DIR), str(_CBP_BIOREFINERY), str(_ATJ_ROOT),
                    str(_HERE), str(_SHARED_MODULES_DIR))):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load_local_module(module_filename, unique_tag):
    """Same cache-bypass pattern used throughout this project -- see
    tier_b_live_splice_cornstover.py for why this matters."""
    local_path = os.path.join(_HERE, module_filename)
    if os.path.isfile(local_path):
        path = local_path
    else:
        path = None
        for entry in sys.path:
            candidate = os.path.join(entry, module_filename)
            if os.path.isfile(candidate):
                path = candidate
                break
        if path is None:
            raise FileNotFoundError(
                f"Could not find {module_filename} in {_HERE} or "
                f"anywhere on sys.path."
            )
    spec = importlib.util.spec_from_file_location(
        f'check_natural_gas_wiring__{unique_tag}_LOCAL', path,
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    print(f"  [DIAGNOSTIC] {module_filename} loaded from: {mod.__file__}")
    return mod




import argparse  # noqa: E402

import biosteam as bst  # noqa: E402

_steam_mod = _load_local_module('clean_steam_generator.py', 'cleansteam')
generate_clean_steam = _steam_mod.generate_clean_steam

# Tier B rectification condenser duty as printed by the user's own
# 2026-08-20 baseline_run.log ("Tier B condenser duty: 223,388,802 kJ/hr").
# Default only -- pass --duty to use a figure from a fresher run.
DEFAULT_CONDENSER_DUTY_KJ_PER_HR = 223_388_802.0


def _try(label, fn):
    """Evaluate fn(); on failure print why (never fail silently), return None."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - diagnostic must report, not hide
        print(f"  [n/a] {label}: {type(exc).__name__}: {exc}")
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--duty', type=float,
                    default=DEFAULT_CONDENSER_DUTY_KJ_PER_HR,
                    help="rectification condenser duty to recover, kJ/hr "
                         "(positive magnitude). Default "
                         f"{DEFAULT_CONDENSER_DUTY_KJ_PER_HR:,.0f}.")
    args = ap.parse_args()

    if args.duty <= 0:
        raise SystemExit("--duty must be a positive magnitude in kJ/hr.")

    # clean_steam_generator.py's own __main__ sets this same minimal thermo.
    # This MUTATES BioSTEAM's global thermo setting, so run this script in its
    # own process, never inside a session that has built the biorefinery.
    # The clean-steam stream is pure water under either chemicals package, so
    # it flashes to the same temperature and the agent picked by temperature
    # is the same. Caveat: agent choice also depends on the registered agent
    # pool, and the real build appends its own agents
    # (cbp_etj_biorefinery_cornstover_kubis.py:1306-1351), so a real run could
    # in principle pick a different agent for the same temperature.
    bst.settings.set_thermo(["Water", "Ethanol"], cache=True)

    print("=" * 78)
    print("WHAT THIS CHECKS")
    print("=" * 78)
    print("  Kubis Scenario I recovers the rectification condenser's heat to")
    print("  raise pasteurization steam (Kubis et al. 2023, p.3843-3844).")
    print("  clean_steam_generator.generate_clean_steam() builds that steam as")
    print("  a STANDALONE bst.HXutility with V=1.0. A standalone HXutility is")
    print("  served by a utility agent. If the agent it draws is process steam")
    print("  with a duty equal to the condenser duty, then this heat is being")
    print("  bought rather than recovered. What the condenser itself then does")
    print("  with its heat is NOT tested here -- that needs the real model.")
    print(f"\n  Condenser duty under test: {args.duty:,.0f} kJ/hr "
          f"({args.duty/1e6:,.2f} GJ/hr)")

    print("\n" + "=" * 78)
    print("1. BUILD THE CLEAN STEAM STREAM (the function's own output)")
    print("=" * 78)
    steam = generate_clean_steam(args.duty, ID='DIAG_clean_steam')
    heater = _try('steam.source', lambda: steam.source)
    if heater is None:
        print("  *** Could not reach the HXutility that produced the stream; "
              "cannot continue.")
        return
    print(f"  heater unit     : {heater.ID} ({type(heater).__name__})")
    print(f"  steam outlet    : {steam.ID}  phase={steam.phase!r}  "
          f"T={steam.T-273.15:.1f} C  P={steam.P/101325:.3f} atm  "
          f"F_mass={steam.F_mass:,.1f} kg/hr")

    print("\n" + "=" * 78)
    print("2. WHICH UTILITY AGENT SERVES THAT HEATER")
    print("=" * 78)
    hus = _try('heater.heat_utilities', lambda: list(heater.heat_utilities))
    if hus is None:
        print("  *** heat_utilities unreadable; cannot continue.")
        return
    if not hus:
        print("  NO heat utilities on the heater. That would mean the duty is "
              "NOT bought\n  as a utility -- the opposite of the suspected "
              "double count. Stop here and\n  report this result; the rest of "
              "the reasoning below does not apply.")
        return
    # HeatUtility.duty is the UTILITY-side duty, i.e. the process duty divided
    # by agent.heat_transfer_efficiency (0.95 for low_pressure_steam in
    # BioSTEAM 2.44.3), so it is ~5% larger than the heat the process asked
    # for. hu.unit_duty is the process-side figure, which is what compares
    # against the condenser duty. Both are printed; the comparison in
    # section 3 uses unit_duty.
    process_duty = 0.0
    utility_duty = 0.0
    for hu in hus:
        agent = _try('hu.agent', lambda h=hu: h.agent)
        agent_id = getattr(agent, 'ID', None)
        eff = getattr(agent, 'heat_transfer_efficiency', None)
        duty = _try('hu.duty', lambda h=hu: h.duty)
        unit_duty = _try('hu.unit_duty', lambda h=hu: h.unit_duty)
        flow = _try('hu.flow', lambda h=hu: h.flow)
        cost = _try('hu.cost', lambda h=hu: h.cost)
        print(f"  agent={str(agent_id):26s} "
              f"process_duty={(unit_duty or 0.0)/1e6:>10,.2f} GJ/hr  "
              f"utility_duty={(duty or 0.0)/1e6:>10,.2f} GJ/hr")
        print(f"  {'':32s}flow={(flow or 0.0):>12,.2f} kmol/hr  "
              f"cost={(cost or 0.0):>10,.2f} USD/hr  "
              f"heat_transfer_efficiency={eff}")
        if unit_duty and unit_duty > 0:
            process_duty += unit_duty
        if duty and duty > 0:
            utility_duty += duty
    heating_duty = process_duty if process_duty else utility_duty
    if not process_duty and utility_duty:
        print("\n  NOTE: unit_duty was unreadable, so section 3 falls back to "
              "the utility-side\n  duty, which runs ~1/heat_transfer_efficiency "
              "high. Read the ratio with that\n  in mind.")
    util_cost = _try('heater.utility_cost', lambda: heater.utility_cost)
    if util_cost is not None:
        print(f"\n  heater.utility_cost = {util_cost:,.2f} USD/hr")

    print("\n" + "=" * 78)
    print("3. DOES THE PURCHASED DUTY MATCH THE CONDENSER DUTY")
    print("=" * 78)
    print(f"  process-side heat bought from utilities : "
          f"{heating_duty/1e6:>10,.2f} GJ/hr")
    print(f"  condenser duty it was sized to absorb   : "
          f"{args.duty/1e6:>10,.2f} GJ/hr")
    ratio = heating_duty / args.duty
    print(f"  ratio                                   : {ratio:>10.4f}")
    if utility_duty:
        print(f"  (utility-side duty, for reference       : "
              f"{utility_duty/1e6:>10,.2f} GJ/hr)")

    print("\n" + "=" * 78)
    print("READING THE RESULT")
    print("=" * 78)
    if heating_duty <= 0:
        print("  No positive heating duty was drawn. The suspected double "
              "count is NOT\n  confirmed by this check.")
    elif 0.95 <= ratio <= 1.05:
        print("  CONFIRMED by this check: the clean-steam heater buys a "
              "heating utility of\n  essentially the same process duty it was "
              "sized to recover. So this heat is\n  purchased, not recovered.")
        print("\n  What this does NOT establish: that the condenser is "
              "unlinked in the real\n  model (no condenser exists in this "
              "test), how much of plant steam demand\n  this is, or what MESP "
              "becomes once it is fixed. Each needs the real model.")
    else:
        print("  A heating utility IS drawn, but its duty does not match the "
              "condenser duty\n  (see the ratio above). Something else is "
              "scaling it; do not describe this\n  as a clean double count "
              "until that is explained.")
    print("\n  Read-only with respect to the biorefinery: it is never built, "
          "touched or\n  re-simulated, and no file is written. For "
          "completeness, this script does\n  mutate BioSTEAM's global thermo "
          "setting, and generate_clean_steam() calls\n  simulate() twice on "
          "its own throwaway heater "
          "(clean_steam_generator.py:111,124).")


if __name__ == '__main__':
    main()
