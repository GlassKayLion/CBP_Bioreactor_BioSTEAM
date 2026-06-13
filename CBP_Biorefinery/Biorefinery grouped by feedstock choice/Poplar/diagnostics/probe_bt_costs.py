#!/usr/bin/env python3
"""
probe_bt_costs.py
=================
Diagnostic Agent 1: BT cost internals before and after the pellet override.

Runs fully standalone — build baseline, inspect BT, apply pellet scenario,
inspect BT again.

Execute:
    conda run -n py39 python diagnostics/probe_bt_costs.py
"""

import sys
import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Path bootstrap (same logic as cbp_etj_biorefinery_poplar_BTR_inflation_adjusted.py)
# ---------------------------------------------------------------------------
_HERE = Path(__file__).resolve().parent.parent   # Poplar/
_DIAG = Path(__file__).resolve().parent           # Poplar/diagnostics/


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


_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ') / 'ATJ'

for _p in [str(_HERE), str(_CBP_BIOREFINERY), str(_ATJ_ROOT)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

print("=== Path bootstrap ===")
print(f"  _HERE            : {_HERE}")
print(f"  _CBP_BIOREFINERY : {_CBP_BIOREFINERY}")
print(f"  _ATJ_ROOT        : {_ATJ_ROOT}")
print()

# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------
import biosteam as bst
import inspect

# ---------------------------------------------------------------------------
# Helper: dump BT cost-related attributes
# ---------------------------------------------------------------------------

def dump_cost_attrs(BT, label=""):
    sep = "=" * 60
    print(f"\n{sep}")
    print(f"  BT COST DUMP — {label}")
    print(sep)

    # ---- cost_items ----
    print("\n[cost_items]")
    if hasattr(BT, 'cost_items') and BT.cost_items:
        for k, ci in BT.cost_items.items():
            attrs = {}
            for attr in ('cost', 'n', 'CE', 'S', 'BM', 'N', 'kW', 'ub', 'lb'):
                try:
                    attrs[attr] = getattr(ci, attr)
                except AttributeError:
                    pass
            print(f"  '{k}': {attrs}")
    else:
        print("  (empty or not present)")

    # ---- F_BM ----
    print("\n[F_BM]")
    try:
        print(f"  {BT.F_BM}")
        if 'Boiler' in BT.F_BM:
            print(f"  F_BM['Boiler'] = {BT.F_BM['Boiler']}  (Lynd target = 1.8)")
        else:
            print("  WARNING: 'Boiler' key NOT in F_BM")
    except Exception as e:
        print(f"  ERROR: {e}")

    # ---- purchase_costs ----
    print("\n[purchase_costs]")
    try:
        print(f"  {BT.purchase_costs}")
    except Exception as e:
        print(f"  ERROR: {e}")

    # ---- Scalar cost properties ----
    for attr in ('purchase_cost', 'installed_cost', 'utility_cost', 'material_cost',
                 'net_cost', 'capital_cost'):
        try:
            val = getattr(BT, attr)
            print(f"\n[{attr}]")
            print(f"  {val}")
        except Exception as e:
            print(f"\n[{attr}] ERROR: {e}")

    # ---- All cost/price/utility/material attrs ----
    print("\n[attrs containing: cost | price | utility | material]")
    keywords = ('cost', 'price', 'utility', 'material')
    matched = [a for a in dir(BT)
               if any(k in a.lower() for k in keywords)
               and not a.startswith('__')]
    for attr in sorted(matched):
        try:
            val = getattr(BT, attr)
            if callable(val) and not isinstance(val, (dict, list, tuple)):
                print(f"  {attr}: <callable> {type(val).__name__}")
            else:
                print(f"  {attr}: {val}")
        except Exception as e:
            print(f"  {attr}: ERROR {e}")

    print()


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

def main():
    print("\n" + "#" * 70)
    print("  AGENT 1: BT internals diagnostic")
    print("#" * 70 + "\n")

    # -----------------------------------------------------------------------
    # Step (a): Build baseline
    # -----------------------------------------------------------------------
    print(">>> Step (a): Building baseline via build_integrated_biorefinery() ...")
    from cbp_etj_biorefinery_poplar_BTR_inflation_adjusted import build_integrated_biorefinery
    result = build_integrated_biorefinery()

    FE = result['F']
    integrated_sys = result['sys']
    tea = result['tea']
    SAF_stream = result['SAF_stream']
    print(f"  Baseline MSSP = ${result['MSSP_gal']:.4f}/gal SAF")

    # -----------------------------------------------------------------------
    # Step (b): Locate BT
    # -----------------------------------------------------------------------
    print("\n>>> Step (b): Locating BT ...")
    BT = None
    for candidate in ('BT', 'boiler_turbogenerator', 'boiler', 'BoilerTurbogenerator'):
        BT = getattr(FE, candidate, None)
        if BT is not None:
            print(f"  Found BT as FE.{candidate} = {BT}")
            print(f"  BT.ID = {BT.ID}")
            break
    if BT is None:
        # Try scanning all units
        print("  Direct lookup failed — scanning all units...")
        for u in integrated_sys.units:
            if 'boiler' in u.ID.lower() or 'BT' in u.ID:
                BT = u
                print(f"  Found via scan: {u.ID} ({type(u).__name__})")
                break
    if BT is None:
        print("  FATAL: BT not found. Aborting.")
        sys.exit(1)

    # -----------------------------------------------------------------------
    # Step (c)+(d): BEFORE state
    # -----------------------------------------------------------------------
    dump_cost_attrs(BT, label="BEFORE pellet override")

    # -----------------------------------------------------------------------
    # Step (e): Call BT._cost() explicitly
    # -----------------------------------------------------------------------
    print("\n>>> Step (e): Calling BT._cost() explicitly ...")
    has_cost_method = hasattr(BT, '_cost') and callable(getattr(BT, '_cost'))
    print(f"  BT has _cost method: {has_cost_method}")
    if has_cost_method:
        try:
            BT._cost()
            print("  _cost() called successfully")
        except Exception as e:
            print(f"  _cost() raised: {e}")
    dump_cost_attrs(BT, label="AFTER explicit _cost() call")

    # -----------------------------------------------------------------------
    # Step (i): type and MRO
    # -----------------------------------------------------------------------
    print("\n>>> Step (i): type(BT) and MRO ...")
    print(f"  type(BT) = {type(BT)}")
    print(f"  MRO:")
    for cls in type(BT).__mro__:
        print(f"    {cls}")

    # -----------------------------------------------------------------------
    # Step (j): _design method check
    # -----------------------------------------------------------------------
    print("\n>>> Step (j): checking _design method ...")
    has_design = hasattr(BT, '_design') and callable(getattr(BT, '_design'))
    print(f"  BT has _design: {has_design}")
    if has_design:
        # Print source if available
        try:
            src = inspect.getsource(BT._design)
            print("  _design source (first 1000 chars):")
            print("  " + src[:1000].replace('\n', '\n  '))
        except Exception as e:
            print(f"  Could not get _design source: {e}")
        # Call _design and see if anything resets
        print("\n  Calling BT._design() ...")
        try:
            BT._design()
            print("  _design() completed without error")
        except Exception as e:
            print(f"  _design() raised: {e}")
        dump_cost_attrs(BT, label="AFTER explicit _design() call")

    # -----------------------------------------------------------------------
    # Step (f): Apply the pellet scenario
    # -----------------------------------------------------------------------
    print("\n" + "=" * 70)
    print(">>> Step (f): Applying pellet scenario via apply_pellet_scenario() ...")
    print("=" * 70)
    from pellet_scenario_poplar import apply_pellet_scenario
    plt_result = apply_pellet_scenario(result, pellet_price=0.18, verbose=True)

    # Re-fetch BT (should be the same object)
    BT_after = FE.BT
    same_obj = BT_after is BT
    print(f"\n  BT object same after pellet scenario? {same_obj}")

    # -----------------------------------------------------------------------
    # Step (g)+(f) AFTER state
    # -----------------------------------------------------------------------
    dump_cost_attrs(BT_after, label="AFTER pellet override")

    # -----------------------------------------------------------------------
    # Step (g): installed_cost after override — was it recomputed?
    # -----------------------------------------------------------------------
    print("\n>>> Step (g): installed_cost recomputation check ...")
    print(f"  BT.installed_cost (AFTER override) = {BT_after.installed_cost}")

    # -----------------------------------------------------------------------
    # Step (h): F_BM['Boiler'] value
    # -----------------------------------------------------------------------
    print("\n>>> Step (h): F_BM['Boiler'] check ...")
    try:
        fbm = BT_after.F_BM
        print(f"  BT.F_BM = {fbm}")
        if 'Boiler' in fbm:
            print(f"  F_BM['Boiler'] = {fbm['Boiler']}")
            if abs(fbm['Boiler'] - 1.8) < 0.01:
                print("  OK: F_BM['Boiler'] == 1.8 (matches Lynd 2017)")
            else:
                print(f"  MISMATCH: F_BM['Boiler'] = {fbm['Boiler']}, expected 1.8")
        else:
            print("  WARNING: 'Boiler' key not in F_BM after override")
    except Exception as e:
        print(f"  ERROR: {e}")

    # -----------------------------------------------------------------------
    # Additional: neuter _cost and test
    # -----------------------------------------------------------------------
    print("\n>>> Extra: Neutering BT._cost = lambda: None and checking ...")
    original_cost = BT_after._cost if has_cost_method else None
    BT_after._cost = lambda: None
    print("  BT._cost neutered (set to lambda: None)")

    # Check installed_cost after neutering
    try:
        ic_after_neuter = BT_after.installed_cost
        print(f"  BT.installed_cost after neuter: {ic_after_neuter}")
    except Exception as e:
        print(f"  installed_cost error after neuter: {e}")

    # Verify _cost no longer runs by explicitly calling it
    try:
        BT_after._cost()
        print("  BT._cost() called — returned None (neutered)")
    except Exception as e:
        print(f"  BT._cost() after neuter raised: {e}")

    # Now explicitly call _design and check if cost_items reset
    if has_design:
        print("  Calling BT._design() after neutering _cost ...")
        try:
            BT_after._design()
            print("  _design() completed")
        except Exception as e:
            print(f"  _design() raised: {e}")
        dump_cost_attrs(BT_after, label="AFTER neuter + _design()")

    # -----------------------------------------------------------------------
    # Solve MSSP after pellet scenario
    # -----------------------------------------------------------------------
    print("\n>>> Solving MSSP after pellet scenario ...")
    try:
        tea_after = plt_result['tea']
        SAF_after = plt_result['SAF_stream']
        MSSP_after_kg = tea_after.solve_price(SAF_after)
        SAF_density = 2.858  # kg/gal
        MSSP_after_gal = MSSP_after_kg * SAF_density
        print(f"  MSSP after pellet scenario = ${MSSP_after_gal:.4f}/gal SAF")
        print(f"  Baseline MSSP              = ${result['MSSP_gal']:.4f}/gal SAF")
        delta = MSSP_after_gal - result['MSSP_gal']
        print(f"  Delta MSSP                 = {delta:+.4f} $/gal")
    except Exception as e:
        print(f"  MSSP solve failed: {e}")

    print("\n" + "#" * 70)
    print("  AGENT 1 DIAGNOSTIC COMPLETE")
    print("#" * 70 + "\n")


if __name__ == '__main__':
    main()
