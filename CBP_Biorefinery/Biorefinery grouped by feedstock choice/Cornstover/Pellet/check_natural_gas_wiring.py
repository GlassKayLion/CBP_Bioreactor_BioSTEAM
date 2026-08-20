#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_natural_gas_wiring.py
=============================

Checks exactly how BT (the boiler/turbogenerator) actually consumes
natural gas -- whether it has a real inlet stream for it, what that
stream's flow/price actually are, whether that stream is the SAME
object as FE.stream.natural_gas (the one showing 0.0 kg/hr in the TEA
report), and whether BT.natural_gas_price is actually being read by
the real cost calculation or just sitting unused.

Does NOT rewire, resimulate, or change anything -- pure inspection,
built the same way as two_feed_diagnostic.py: build up through the real
pipeline (baseline -> pellet scenario, which is where BT gets swapped
to GasFiredBoilerTurbogenerator and natural_gas_price gets set), then
just look.

Usage
------
::

    python check_natural_gas_wiring.py
"""

from __future__ import annotations

import sys
import os
import inspect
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


import biosteam as bst  # noqa: E402

from cbp_etj_biorefinery_cornstover_kubis import (  # noqa: E402
    build_integrated_biorefinery,
    KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG,
)
_pellet_mod = _load_local_module('pellet_scenario_poplar.py', 'pellet')
apply_pellet_scenario = _pellet_mod.apply_pellet_scenario
GasFiredBoilerTurbogenerator = _pellet_mod.GasFiredBoilerTurbogenerator

from parameters import NATURAL_GAS_PRICE as PARAMS_PY_NATURAL_GAS_PRICE  # noqa: E402


def main():
    print("=" * 70)
    print("Building baseline + pellet scenario (real pipeline, no shortcuts)...")
    print("=" * 70)
    baseline_result = build_integrated_biorefinery(build_etj=False)
    pellet_result = apply_pellet_scenario(
        baseline_result,
        natural_gas_price=KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG,
    )
    FE = pellet_result['F']
    BT = FE.BT

    print("\n" + "=" * 70)
    print("1. WHAT CLASS IS BT ACTUALLY RUNNING AS")
    print("=" * 70)
    print(f"  BT.__class__          = {BT.__class__}")
    print(f"  BT.__class__.__mro__  = {[c.__name__ for c in BT.__class__.__mro__]}")
    is_gas_fired = isinstance(BT, GasFiredBoilerTurbogenerator)
    print(f"  isinstance(BT, GasFiredBoilerTurbogenerator) = {is_gas_fired}")
    if not is_gas_fired:
        print("  *** WARNING: BT was NOT actually swapped to the gas-fired class. "
              "Everything below may be irrelevant -- check apply_pellet_scenario() "
              "ran successfully before this point.")

    print("\n" + "=" * 70)
    print("2. BT.natural_gas_price -- the attribute we fixed")
    print("=" * 70)
    ng_price_attr = getattr(BT, 'natural_gas_price', None)
    print(f"  BT.natural_gas_price = {ng_price_attr}")
    print(f"  Expected (Kubis 2019 basis) = {KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG}")
    print(f"  parameters.py's NATURAL_GAS_PRICE (2024 basis, for comparison) = "
          f"{PARAMS_PY_NATURAL_GAS_PRICE}")
    if ng_price_attr == PARAMS_PY_NATURAL_GAS_PRICE:
        print("  *** WARNING: BT.natural_gas_price matches parameters.py's 2024 "
              "value exactly -- the fix may not have taken effect, or something "
              "reset it after apply_pellet_scenario() ran.")
    elif ng_price_attr == KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG:
        print("  OK -- matches the corrected Kubis 2019 value.")
    else:
        print("  NEITHER value matches exactly -- worth a closer look at what "
              "set this.")

    print("\n" + "=" * 70)
    print("3. BT.ins -- every real inlet stream, by ID/flow/price")
    print("=" * 70)
    ng_stream_direct = None
    try:
        ng_stream_direct = FE.stream.natural_gas
    except AttributeError:
        pass

    for i, s in enumerate(BT.ins):
        if s is None:
            print(f"  ins[{i}]: None (empty slot)")
            continue
        is_same_as_named = (ng_stream_direct is not None and s is ng_stream_direct)
        print(f"  ins[{i}]: ID={s.ID!r}  F_mass={s.F_mass:,.2f} kg/hr  "
              f"price={s.price}  "
              f"{'<== SAME OBJECT as FE.stream.natural_gas' if is_same_as_named else ''}")

    if ng_stream_direct is not None:
        is_in_ins = any(s is ng_stream_direct for s in BT.ins if s is not None)
        print(f"\n  FE.stream.natural_gas (the one in the TEA report) is "
              f"{'ALSO' if is_in_ins else 'NOT'} one of BT.ins.")
        print(f"    ID={ng_stream_direct.ID}  F_mass={ng_stream_direct.F_mass:,.2f} "
              f"kg/hr  price={ng_stream_direct.price}")
        if not is_in_ins:
            print("  *** This confirms the report's 'natural_gas' stream is a "
                  "DIFFERENT object than whatever BT actually consumes (if "
                  "anything) -- likely a vestigial, disconnected leftover from "
                  "the original NREL template, not a bug in the cost itself. "
                  "The real fuel inlet (if any) is listed under BT.ins above.")
    else:
        print("\n  FE.stream.natural_gas does not exist as a registered stream "
              "at all (AttributeError) -- the report's 0.0 kg/hr entry may be "
              "referring to something else entirely.")

    print("\n" + "=" * 70)
    print("4. IMPLIED NATURAL GAS COST, computed directly from BT.ins")
    print("=" * 70)
    OPERATING_HOURS = 8410  # Lynd et al. basis, matches this codebase throughout
    total_ng_cost_per_yr = 0.0
    for s in BT.ins:
        if s is not None and s.price and s.price > 0 and s.F_mass > 0:
            cost_per_yr = s.F_mass * s.price * OPERATING_HOURS
            print(f"  {s.ID}: {s.F_mass:,.2f} kg/hr x ${s.price:.4f}/kg x "
                  f"{OPERATING_HOURS} hr/yr = ${cost_per_yr:,.0f}/yr")
            total_ng_cost_per_yr += cost_per_yr
    print(f"\n  TOTAL implied fuel cost across all priced BT inlets: "
          f"${total_ng_cost_per_yr:,.0f}/yr")
    print(f"  (compare against the pellet-scenario log's separate estimate: "
          f"~$16.39M/yr)")

    print("\n" + "=" * 70)
    print("5. WHERE natural_gas_price IS ACTUALLY USED -- base class source")
    print("=" * 70)
    base_class = bst.facilities.BoilerTurbogenerator
    for method_name in ('_run', '_design', '_cost'):
        method = getattr(base_class, method_name, None)
        if method is None:
            continue
        try:
            src = inspect.getsource(method)
        except (OSError, TypeError) as e:
            print(f"  Could not get source for {method_name}: {e}")
            continue
        if 'natural_gas' in src.lower():
            print(f"\n  --- bst.facilities.BoilerTurbogenerator.{method_name} "
                  f"(REFERENCES natural_gas) ---")
            print(src)
        else:
            print(f"  {method_name}: does not reference natural_gas anywhere "
                  f"in its source.")


if __name__ == '__main__':
    main()
