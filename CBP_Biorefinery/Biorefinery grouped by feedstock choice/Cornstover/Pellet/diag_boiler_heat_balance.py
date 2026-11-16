#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
diag_boiler_heat_balance.py
===========================

READ-ONLY diagnostic. Answers one question: in the pellet scenario, does
biogas alone really cover the boiler's steam demand (so the simulated
natural gas draw of 0.0 kg/hr is physically right), or does the heat
balance say natural gas should be drawn (as the diverted-lignin heuristic
in pellet_train.estimate_natural_gas_demand implies)?

It rebuilds the same pipeline as check_natural_gas_wiring.py (baseline ->
pellet scenario), then ONLY READS attributes from the already-simulated
boiler (BT) and prints:

  1. the flags/efficiencies that drive BioSTEAM's BoilerTurbogenerator._design
  2. the fuel inlets (solid fuel, biogas, natural gas: flow and heating value)
  3. steam demand, listed per heat utility
  4. the heat balance: boiler_efficiency x fuel heat  vs  steam demand
  5. two self-consistency checks against BT's own computed attributes
  6. the heuristic's inputs, recomputed with its own formula, side by side

It does NOT call simulate(), set any attribute, write any file, or change
the model. Results are printed only.

STATUS: written without being executed (BioSTEAM is not available where
this was authored). Treat any line marked [n/a] or WARN as information, not
as a pass.

Usage
------
::

    conda activate py39
    cd <this folder>
    python diag_boiler_heat_balance.py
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




import biosteam as bst  # noqa: E402,F401

from cbp_etj_biorefinery_cornstover_kubis import (  # noqa: E402
    build_integrated_biorefinery,
    KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG,
)
_pellet_mod = _load_local_module('pellet_scenario_poplar.py', 'pellet_hb')
apply_pellet_scenario = _pellet_mod.apply_pellet_scenario

# Constants of pellet_train.estimate_natural_gas_demand (its defaults/locals),
# copied so the heuristic can be shown next to the real heat balance.
HEUR_LIGNIN_HHV_MJ_KG = 21.0
HEUR_BOILER_EFF = 0.97
HEUR_NG_HHV_MJ_KG = 52.2
# Value printed by the pellet scenario log on 2026-10-12, for comparison only.
HEUR_LOGGED_KG_HR = 11107.4
OPERATING_HR_YR = 8410
# kJ per kmol of superheated steam, as hard-coded in BoilerTurbogenerator._design
# (duty_over_mol = 39000). Used only for a self-consistency check.
STEAM_KJ_PER_KMOL = 39000.0


def _try(label, fn):
    """Evaluate fn(); on failure print why (never fail silently) and return None."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - diagnostic must report, not hide
        print(f"  [n/a] {label}: {type(exc).__name__}: {exc}")
        return None


def _gj(x):
    """Format a kJ/hr quantity as GJ/hr (value / 1e6)."""
    return "n/a" if x is None else f"{x / 1e6:,.2f}"


def main():
    print("=" * 70)
    print("Building baseline + pellet scenario (same pipeline as "
          "check_natural_gas_wiring.py)...")
    print("=" * 70)
    baseline_result = build_integrated_biorefinery(build_etj=False)
    pellet_result = apply_pellet_scenario(
        baseline_result,
        natural_gas_price=KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG,
    )
    FE = pellet_result['F']
    BT = FE.BT
    mixer = pellet_result['pellet_mixer']

    # ------------------------------------------------------------------
    print("\n" + "=" * 70)
    print("1. FLAGS AND EFFICIENCIES READ BY BoilerTurbogenerator._design")
    print("=" * 70)
    B_eff = _try('BT.boiler_efficiency', lambda: BT.boiler_efficiency)
    TG_eff = _try('BT.turbogenerator_efficiency',
                  lambda: BT.turbogenerator_efficiency)
    basis = _try('BT.boiler_efficiency_basis',
                 lambda: BT.boiler_efficiency_basis)
    satisfy = _try('BT.satisfy_system_electricity_demand',
                   lambda: BT.satisfy_system_electricity_demand)
    print(f"  boiler_efficiency                  = {B_eff}")
    print(f"  turbogenerator_efficiency          = {TG_eff}")
    print(f"  boiler_efficiency_basis            = {basis!r}")
    print(f"  satisfy_system_electricity_demand  = {satisfy}")
    if None in (B_eff, TG_eff) or basis not in ('LHV', 'HHV'):
        print("  *** Cannot continue: efficiency or basis unreadable.")
        return

    # ------------------------------------------------------------------
    print("\n" + "=" * 70)
    print(f"2. FUEL INLETS (heating value on the boiler's own basis: {basis})")
    print("=" * 70)
    if len(BT.ins) < 4:
        print(f"  *** BT has only {len(BT.ins)} inlets; expected at least 4 "
              f"(solids, gas, makeup water, natural gas). Cannot continue.")
        return
    # Inlet order as unpacked in BoilerTurbogenerator._design:
    #   feed_solids, feed_gas, makeup_water, feed_CH4, lime, chems = self.ins
    feed_solids, feed_gas, feed_ng = BT.ins[0], BT.ins[1], BT.ins[3]

    def heat(stream):
        if stream.isempty():
            return 0.0
        return _try(f'{stream.ID}.{basis}', lambda: getattr(stream, basis))

    H_solids = heat(feed_solids)
    H_gas = heat(feed_gas)
    H_ng = heat(feed_ng)
    for name, s, h in (('solid fuel', feed_solids, H_solids),
                       ('gas (biogas)', feed_gas, H_gas),
                       ('natural gas', feed_ng, H_ng)):
        print(f"  {name:13s} ID={s.ID!r:24s} F_mass={s.F_mass:>12,.2f} kg/hr"
              f"   heat={_gj(h):>10s} GJ/hr (if kJ/hr)")
    if not feed_gas.isempty():
        for chem in ('CH4', 'CO2', 'Water', 'H2S', 'NH3'):
            val = _try(f'{feed_gas.ID}.imass[{chem!r}]',
                       lambda c=chem: feed_gas.imass[c])
            if val is not None:
                print(f"      biogas {chem:6s}: {val:>12,.2f} kg/hr")
    if None in (H_solids, H_gas, H_ng):
        print("  *** A heating value could not be read; cannot continue.")
        return
    H_noNG = H_solids + H_gas

    # ------------------------------------------------------------------
    print("\n" + "=" * 70)
    print("3. STEAM DEMAND (heat utilities BT must supply)")
    print("=" * 70)
    hus = _try('BT.steam_utilities', lambda: list(BT.steam_utilities))
    if hus is None:
        print("  *** steam_utilities unreadable; cannot continue.")
        return
    H_steam = 0.0
    for hu in hus:
        agent_id = _try('hu.agent.ID', lambda h=hu: h.agent.ID)
        print(f"  {str(agent_id):28s} duty = {_gj(hu.duty):>10s} GJ/hr "
              f"(if kJ/hr)")
        H_steam += hu.duty
    side = _try('BT.side_steam', lambda: BT.side_steam)
    if side:
        side_H = _try('BT.side_steam.H', lambda: side.H)
        if side_H is not None:
            print(f"  {'side_steam':28s} H    = {_gj(side_H):>10s} GJ/hr")
            H_steam += side_H
    print(f"  {'TOTAL steam demand':28s}        = {_gj(H_steam):>10s} GJ/hr")

    # ------------------------------------------------------------------
    print("\n" + "=" * 70)
    print("4. HEAT BALANCE WITHOUT PURCHASED NATURAL GAS")
    print("=" * 70)
    heat_available = B_eff * H_noNG
    margin = heat_available - H_steam
    print(f"  boiler_efficiency x (solid + biogas heat) = "
          f"{_gj(heat_available):>10s} GJ/hr")
    print(f"  steam demand                              = "
          f"{_gj(H_steam):>10s} GJ/hr")
    print(f"  MARGIN (available - demand)               = "
          f"{_gj(margin):>10s} GJ/hr")
    if H_steam:
        print(f"  available / demand                        = "
              f"{heat_available / H_steam:>10.3f}")
    kw_calc = margin * TG_eff / 3600.0
    print(f"  implied turbogenerator output (margin x TG_eff / 3600) = "
          f"{kw_calc:,.0f} kW")

    # ------------------------------------------------------------------
    print("\n" + "=" * 70)
    print("5. SELF-CONSISTENCY CHECKS AGAINST BT's OWN ATTRIBUTES")
    print("=" * 70)
    total_steam = _try('BT.total_steam', lambda: BT.total_steam)
    if total_steam is not None:
        mine = B_eff * (H_noNG + H_ng)
        theirs = total_steam * STEAM_KJ_PER_KMOL
        ratio = theirs / mine if mine else float('nan')
        print(f"  BT.total_steam x {STEAM_KJ_PER_KMOL:,.0f} kJ/kmol = "
              f"{_gj(theirs)} GJ/hr  vs  boiler_eff x all fuel heat = "
              f"{_gj(mine)} GJ/hr  (ratio {ratio:.4f})")
        if not 0.99 <= ratio <= 1.01:
            print("  WARN: ratio is not ~1.00; the heating values or units "
                  "above do not match what BT used. Do not trust section 4 "
                  "until this is explained.")
    if satisfy is False:
        ex = _try('BT._excess_electricity_without_natural_gas',
                  lambda: BT._excess_electricity_without_natural_gas)
        if ex is not None:
            print(f"  BT._excess_electricity_without_natural_gas = "
                  f"{ex:,.0f} kW  vs  implied here {kw_calc:,.0f} kW")
            if abs(ex - kw_calc) > 0.01 * max(abs(ex), abs(kw_calc), 1.0):
                print("  WARN: these differ by more than 1%; section 4 does "
                      "not reproduce BT's own balance.")
    else:
        print("  (_excess_electricity_without_natural_gas check skipped: "
              "satisfy_system_electricity_demand is not False, so BT "
              "subtracts plant demand and boiler power from it.)")
    for label, fn in (
            ("BT.design_results['Work'] (kW)",
             lambda: BT.design_results['Work']),
            ("BT.electricity_demand (kW)", lambda: BT.electricity_demand)):
        val = _try(label, fn)
        if val is not None:
            print(f"  {label} = {val:,.1f}")

    # ------------------------------------------------------------------
    print("\n" + "=" * 70)
    print("6. THE HEURISTIC, RECOMPUTED WITH ITS OWN FORMULA")
    print("=" * 70)
    s = mixer.outs[0]
    dry = s.F_mass - s.imass['Water']
    heat_replaced_kj = dry * HEUR_LIGNIN_HHV_MJ_KG * HEUR_BOILER_EFF * 1000.0
    ng_kg_hr = heat_replaced_kj / 1000.0 / (HEUR_NG_HHV_MJ_KG * HEUR_BOILER_EFF)
    print(f"  pellet feed mixer out: {s.F_mass:,.1f} kg/hr total, "
          f"{dry:,.1f} kg/hr dry")
    print(f"  heuristic heat 'replaced' = {_gj(heat_replaced_kj)} GJ/hr "
          f"({HEUR_LIGNIN_HHV_MJ_KG} MJ/kg x {HEUR_BOILER_EFF})")
    print(f"  heuristic NG flow         = {ng_kg_hr:,.1f} kg/hr "
          f"(logged earlier: {HEUR_LOGGED_KG_HR:,.1f})")
    ng_price = BT.natural_gas_price or 0.0
    print(f"  heuristic NG cost at BT.natural_gas_price (${ng_price:.4f}/kg) = "
          f"${ng_kg_hr * ng_price * OPERATING_HR_YR / 1e6:,.2f}M/yr "
          f"(the heuristic function itself uses $0.19665/kg, so the logged "
          f"$18.37M/yr differs)")
    print("  NOTE: the heuristic assumes ALL of that heat must be bought. It "
          "does not test whether the remaining fuel (biogas) already covers "
          "steam demand, which is what section 4 tests.")

    # ------------------------------------------------------------------
    print("\n" + "=" * 70)
    print("READING THE RESULT")
    print("=" * 70)
    real_ng = feed_ng.F_mass
    print(f"  Simulated natural gas draw: {real_ng:,.2f} kg/hr")
    if satisfy is not False:
        print("  NOTE: satisfy_system_electricity_demand is not False, so BT "
              "also buys gas to cover plant electricity demand and boiler "
              "power. The margin above tests only the steam-heat criterion.")
    if margin >= 0 and real_ng > 0:
        print("  Margin >= 0 but gas WAS drawn: steam heat is covered, so "
              "look at the electricity criterion and the flag above.")
    elif margin >= 0:
        print("  Section 4 margin is >= 0: with the fuel actually wired in, "
              "the steam-heat criterion needs no purchased gas, which is "
              "consistent with a simulated draw of 0. The heuristic does not "
              "test this balance.")
    else:
        print("  Section 4 margin is NEGATIVE: steam demand exceeds what the "
              "wired-in fuel supplies. If the simulated draw is still 0, "
              "something is off (stale simulation, flag, or wiring) and the "
              "pellet MSSP cannot be trusted yet.")
    print("  Diagnostic only: nothing was modified or saved.")


if __name__ == '__main__':
    main()
