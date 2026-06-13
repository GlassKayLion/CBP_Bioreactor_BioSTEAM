#!/usr/bin/env python3
"""
minimal_add_product.py
======================
Agent 5 diagnostic: test every approach for adding a co-product stream to an
existing BioSTEAM system so that tea.solve_price() recognizes its revenue.

IMPORTANT DESIGN NOTE:
    build_integrated_biorefinery() can only be called ONCE per Python process.
    The second call to Build_Flowsheet() tries to look up H2SO4_storage etc.
    on the NREL template which have already been removed from the flowsheet
    registry by remove_unit_and_associated_streams() during the first call.

    Therefore, all approaches are tested on the SAME system object (obtained
    once at startup), with state carefully restored between tests.

Key findings from reading BioSTEAM 2.44.3 source code:

  System.products  = property with lazy cache in _products
                     On cache miss: returns utils.products(self.streams)
                     utils.products(streams) = [s for s in streams if not s._sink]

  System.streams   = property with lazy cache in _streams
                     On cache miss: iterates all units ins+outs

  System.units     = property with lazy cache in _units
                     On cache miss: iterates self._path + self._facilities

  System.cost_units = property with lazy cache in _cost_units
                     On cache miss: iterates self._path + self._facilities

  tea.sales        = system.sales = operating_hours * sum(s.cost for s in products)

  Stream._price2cost(stream):
    - if stream.sink and not stream.source: feed  -> return -price2cost
    - elif stream.source:                   product -> return +price2cost
    - else: raise ValueError "stream must be either a feed or a product"

  Stream.source is the Unit that this stream exits from (outlet).
  Stream.sink   is the Unit that this stream enters (inlet).

CORRECT PATTERN (confirmed by code reading):
    1. Create a unit whose outlet IS the product stream (so stream.source != None)
    2. Simulate that unit to populate outlet stream flow
    3. Add the unit to system._path
    4. Clear system caches by deleting: _products, _streams, _units, _unit_set, _cost_units
    5. Verify system.products now includes the new stream
    6. tea.solve_price() then sees the revenue

SINGLE-BUILD LIMITATION:
    BioSTEAM maintains a global flowsheet registry. The NREL cellulosic ethanol
    template creates units like H2SO4_storage, T201, etc. Build_Flowsheet() then
    calls FE.remove_unit_and_associated_streams() to remove them. On a second
    call, those units are already gone, causing AttributeError.
    This means all tests must be done on the same system object.
"""

import sys
import os
from pathlib import Path
import traceback
import copy

# ---------------------------------------------------------------------------
# Path bootstrap
# ---------------------------------------------------------------------------
_HERE = Path(__file__).resolve().parent.parent  # Poplar/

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

os.chdir(str(_HERE))  # ensure relative file writes go to Poplar/

print(f"Poplar dir   : {_HERE}")
print(f"CBP dir      : {_CBP_BIOREFINERY}")
print(f"ATJ root     : {_ATJ_ROOT}")

# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------
import biosteam as bst
import numpy as np

SAF_density_kggal = 0.755 * 3.78541  # kg/gal

# ---------------------------------------------------------------------------
# Helper: clear BioSTEAM System caches so properties recompute from _path
# ---------------------------------------------------------------------------
_SYSTEM_CACHES = ('_products', '_streams', '_units', '_unit_set',
                  '_cost_units', '_feeds')

def _clear_caches(sys_obj):
    """Delete all cached properties on sys_obj (and sub-systems) so they
    recompute from _path on next access."""
    cleared = []
    for attr in _SYSTEM_CACHES:
        if hasattr(sys_obj, attr):
            delattr(sys_obj, attr)
            cleared.append(attr)
    # Also clear sub-systems
    if hasattr(sys_obj, '_path'):
        for item in sys_obj._path:
            if isinstance(item, bst.System):
                _clear_caches(item)
    return cleared

# ---------------------------------------------------------------------------
# Build the baseline ONCE
# ---------------------------------------------------------------------------
print("\n" + "="*70)
print("BUILDING BASELINE BIOREFINERY (once only)")
print("="*70)

from cbp_etj_biorefinery_poplar_BTR import build_integrated_biorefinery

result = build_integrated_biorefinery()
integrated_sys = result['sys']
tea            = result['tea']
SAF_stream     = result['SAF_stream']
FE             = result['F']

# Baseline MSSP
MSSP_before_kg  = tea.solve_price(SAF_stream)
MSSP_before_gal = MSSP_before_kg * SAF_density_kggal
sales_before     = tea.sales
tci_before       = tea.TCI

print(f"\nBASELINE:")
print(f"  MSSP       : ${MSSP_before_gal:.4f}/gal")
print(f"  tea.sales  : ${sales_before/1e6:.4f} MM/yr")
print(f"  tea.TCI    : ${tci_before/1e6:.2f} MM")

# ---------------------------------------------------------------------------
# Inspect internals
# ---------------------------------------------------------------------------
print("\n--- BioSTEAM 2.44.3 System internals ---")
print(f"  integrated_sys type     : {type(integrated_sys)}")
print(f"  tea type                : {type(tea)}")
print(f"  integrated_sys._path len: {len(integrated_sys._path)}")
print(f"  integrated_sys.products : {[s.ID for s in integrated_sys.products]}")
print(f"  Number of products      : {len(integrated_sys.products)}")
print(f"  Has _products cache     : {hasattr(integrated_sys, '_products')}")
print(f"  Has _streams cache      : {hasattr(integrated_sys, '_streams')}")
print(f"  Has _units cache        : {hasattr(integrated_sys, '_units')}")
print(f"  Has _cost_units cache   : {hasattr(integrated_sys, '_cost_units')}")
print(f"  tea.system is integrated_sys: {tea.system is integrated_sys}")

# Test _price2cost on a sourceless stream
s_test = bst.Stream('test_sourceless', Water=100, units='kg/hr')
s_test.price = 0.10
print(f"\n  _price2cost test on sourceless stream:")
print(f"    s_test.source: {s_test.source}")
try:
    pc = integrated_sys._price2cost(s_test)
    print(f"    _price2cost = {pc}")
except Exception as e:
    print(f"    raises: {e}")

# ---------------------------------------------------------------------------
# Summary table
# ---------------------------------------------------------------------------
results = []

def record(approach, mssp_after_gal, sales_after, tci_after, error_msg="", notes=""):
    sales_changed = abs(sales_after - sales_before) > 1.0  # > $1/yr
    tci_changed   = abs(tci_after - tci_before) > 1000     # > $1k
    mssp_delta    = (mssp_after_gal - MSSP_before_gal) if mssp_after_gal is not None else None
    results.append(dict(
        approach      = approach,
        mssp_before   = f"${MSSP_before_gal:.4f}",
        mssp_after    = f"${mssp_after_gal:.4f}" if mssp_after_gal is not None else "N/A",
        mssp_delta    = f"{mssp_delta:.4f}" if mssp_delta is not None else "N/A",
        sales_changed = sales_changed,
        tci_changed   = tci_changed,
        error         = error_msg[:80] if error_msg else "",
        notes         = notes[:120] if notes else "",
    ))
    print(f"\n  [{approach}]")
    if mssp_after_gal is not None:
        print(f"    MSSP: ${MSSP_before_gal:.4f} -> ${mssp_after_gal:.4f} "
              f"(delta ${mssp_delta:.4f}/gal)")
    print(f"    sales changed: {sales_changed} "
          f"(${sales_before/1e6:.4f}MM -> ${sales_after/1e6:.4f}MM)")
    print(f"    TCI changed  : {tci_changed} "
          f"(${tci_before/1e6:.2f}MM -> ${tci_after/1e6:.2f}MM)")
    if error_msg:
        print(f"    ERROR: {error_msg[:200]}")
    if notes:
        print(f"    NOTES: {notes}")

# ===========================================================================
# Helper: save and restore _path + caches between tests
# ===========================================================================
_original_path = integrated_sys._path  # tuple — immutable, safe to save

def _restore_baseline():
    """Restore the system to its original _path and clear all caches."""
    integrated_sys._path = _original_path
    _clear_caches(integrated_sys)
    # Verify the path is restored
    assert integrated_sys._path is _original_path, "Path restore failed"

# ===========================================================================
# APPROACH A: Patch _products directly (stream with no source)
# ===========================================================================
print("\n" + "="*70)
print("APPROACH A: Patch _products directly (free-floating stream, no source)")
print("="*70)

try:
    dummy_A = bst.Stream('dummy_A', Water=1000, units='kg/hr')
    dummy_A.price = 0.10

    # Force _products cache to exist if not cached
    _ = integrated_sys.products
    print(f"  Before: _products in cache: {hasattr(integrated_sys, '_products')}")

    # Append dummy to _products cache
    integrated_sys._products.append(dummy_A)
    print(f"  dummy_A in sys.products: {dummy_A in integrated_sys.products}")
    print(f"  dummy_A.source: {dummy_A.source}")  # None — no unit owns it

    # Try sales — will sum(s.cost for s in products) include dummy_A?
    sales_A = tea.sales
    print(f"  tea.sales with dummy appended: ${sales_A/1e6:.4f}MM")

    # Try solve_price — _price2cost will check stream.source
    try:
        MSSP_A_kg  = tea.solve_price(SAF_stream)
        MSSP_A_gal = MSSP_A_kg * SAF_density_kggal
        record("A: patch _products (no source)", MSSP_A_gal, sales_A, tea.TCI,
               notes="Stream appended to _products cache. No owning unit.")
    except Exception as e2:
        record("A: patch _products (no source)", None, sales_A, tea.TCI, str(e2),
               notes="tea.sales does update but solve_price fails on _price2cost")

finally:
    _restore_baseline()

# ===========================================================================
# APPROACH B: Patch _outs directly (System._outs attribute, if it exists)
# ===========================================================================
print("\n" + "="*70)
print("APPROACH B: Patch system._outs directly (if it exists)")
print("="*70)

try:
    dummy_B = bst.Stream('dummy_B', Water=1000, units='kg/hr')
    dummy_B.price = 0.10

    if hasattr(integrated_sys, '_outs'):
        current_outs = integrated_sys._outs
        print(f"  _outs type: {type(current_outs)}, len: {len(current_outs)}")
        if isinstance(current_outs, tuple):
            integrated_sys._outs = current_outs + (dummy_B,)
        elif isinstance(current_outs, list):
            current_outs.append(dummy_B)
        print(f"  dummy_B in _outs: {dummy_B in integrated_sys._outs}")
    else:
        print("  _outs attribute NOT found on System — skipping actual patch")

    try:
        sales_B = tea.sales
        MSSP_B_kg  = tea.solve_price(SAF_stream)
        MSSP_B_gal = MSSP_B_kg * SAF_density_kggal
        record("B: patch _outs", MSSP_B_gal, sales_B, tea.TCI,
               notes="_outs exists" if hasattr(integrated_sys, '_outs') else "_outs not found")
    except Exception as e2:
        record("B: patch _outs", None, tea.sales, tea.TCI, str(e2))

finally:
    _restore_baseline()

# ===========================================================================
# APPROACH C: Add unit to _path + clear ALL caches
#    This is the theoretically correct approach based on source code reading
# ===========================================================================
print("\n" + "="*70)
print("APPROACH C: Add unit (StorageTank) to _path + clear ALL caches")
print("="*70)

_dummy_tank_C = None
try:
    dummy_C = bst.Stream('dummy_C', Water=1000, units='kg/hr')
    dummy_C.price = 0.10

    dummy_tank_C = bst.units.StorageTank(
        'dummy_tank_C',
        ins  = bst.Stream('dummy_feed_C', Water=1000, units='kg/hr'),
        outs = dummy_C,
    )
    dummy_tank_C.simulate()
    _dummy_tank_C = dummy_tank_C  # keep reference for cleanup

    print(f"  dummy_C.source: {dummy_C.source}")  # should be dummy_tank_C
    print(f"  dummy_C.sink  : {dummy_C.sink}")    # should be None (product)
    print(f"  dummy_C.F_mass: {dummy_C.F_mass:.2f} kg/hr")

    # Add unit to _path
    integrated_sys._path = _original_path + (dummy_tank_C,)
    print(f"  _path extended: {len(integrated_sys._path)} elements")

    # Clear ALL caches
    cleared = _clear_caches(integrated_sys)
    print(f"  Caches cleared: {cleared}")

    # Verify dummy_C is in products
    prods = integrated_sys.products
    print(f"  dummy_C in sys.products: {dummy_C in prods}")
    print(f"  sys.products IDs: {[s.ID for s in prods]}")

    # Compute tea.sales directly
    sales_C = tea.sales
    print(f"  tea.sales with dummy_C: ${sales_C/1e6:.4f}MM (was ${sales_before/1e6:.4f}MM)")
    expected_delta = dummy_C.F_mass * dummy_C.price * integrated_sys.operating_hours / 1e6
    print(f"  Expected revenue delta: ${expected_delta:.4f}MM/yr")

    try:
        MSSP_C_kg  = tea.solve_price(SAF_stream)
        MSSP_C_gal = MSSP_C_kg * SAF_density_kggal
        record("C: StorageTank in _path + clear caches", MSSP_C_gal, sales_C, tea.TCI,
               notes=f"dummy_C.source={dummy_C.source}, in products={dummy_C in prods}")
    except Exception as e2:
        record("C: StorageTank in _path + clear caches", None, sales_C, tea.TCI, str(e2))

finally:
    _restore_baseline()

# ===========================================================================
# APPROACH D: Add Mixer unit to _path + clear caches
#    Using Mixer instead of StorageTank (simpler unit)
# ===========================================================================
print("\n" + "="*70)
print("APPROACH D: Add Mixer to _path + clear ALL caches")
print("="*70)

try:
    dummy_D = bst.Stream('dummy_D', Water=1000, units='kg/hr')
    dummy_D.price = 0.10

    null_in_D = bst.Stream('null_in_D')
    dummy_mixer_D = bst.Mixer(
        'dummy_mixer_D',
        ins  = null_in_D,
        outs = dummy_D,
    )
    dummy_mixer_D.simulate()

    print(f"  dummy_D.source: {dummy_D.source}")
    print(f"  dummy_D.sink  : {dummy_D.sink}")

    # Add to _path
    integrated_sys._path = _original_path + (dummy_mixer_D,)
    cleared = _clear_caches(integrated_sys)
    print(f"  Caches cleared: {cleared}")

    prods = integrated_sys.products
    print(f"  dummy_D in sys.products: {dummy_D in prods}")

    sales_D = tea.sales
    print(f"  tea.sales with dummy_D: ${sales_D/1e6:.4f}MM (delta ${(sales_D-sales_before)/1e6:.4f}MM)")

    try:
        MSSP_D_kg  = tea.solve_price(SAF_stream)
        MSSP_D_gal = MSSP_D_kg * SAF_density_kggal
        record("D: Mixer in _path + clear caches", MSSP_D_gal, sales_D, tea.TCI,
               notes=f"dummy_D.source={dummy_D.source}, in products={dummy_D in prods}")
    except Exception as e2:
        record("D: Mixer in _path + clear caches", None, sales_D, tea.TCI, str(e2))

finally:
    _restore_baseline()

# ===========================================================================
# APPROACH E: Direct TEA attribute check — no independent stream list
# ===========================================================================
print("\n" + "="*70)
print("APPROACH E: TEA internals — does it have its own stream list?")
print("="*70)

try:
    import inspect

    print("  TEA attributes that might hold stream/product lists:")
    for attr in sorted(dir(tea)):
        if any(k in attr.lower() for k in ['stream', 'product', 'feed', 'inlet', 'outlet', 'revenue']):
            try:
                val = getattr(tea, attr)
                if callable(val):
                    continue
                if hasattr(val, '__len__'):
                    print(f"    {attr}: {type(val).__name__}, len={len(val)}")
                else:
                    print(f"    {attr}: {type(val).__name__} = {str(val)[:80]}")
            except Exception as e2:
                print(f"    {attr}: <error: {e2}>")

    print("\n  tea.system is integrated_sys:", tea.system is integrated_sys)
    print("  tea.sales delegates to: tea.system.sales")
    print("  No independent stream list in TEA — all flows through system.products")

    # Public 'add' methods on System?
    pub_add = [m for m in dir(integrated_sys)
               if not m.startswith('_') and callable(getattr(integrated_sys, m, None))
               and ('add' in m.lower() or 'append' in m.lower() or 'product' in m.lower())]
    print(f"\n  System public add/append/product methods: {pub_add}")

    record("E: TEA introspection", MSSP_before_gal, sales_before, tci_before,
           notes="TEA has no independent stream list. Delegates to system.products.")

except Exception as e:
    record("E: TEA introspection", None, sales_before, tci_before, str(e))

# ===========================================================================
# APPROACH F: Create new bst.System with dummy unit + re-register TEA
# ===========================================================================
print("\n" + "="*70)
print("APPROACH F: Create new bst.System with dummy unit + re-register TEA")
print("="*70)

try:
    dummy_F = bst.Stream('dummy_F', Water=1000, units='kg/hr')
    dummy_F.price = 0.10

    null_in_F = bst.Stream('null_in_F')
    dummy_mixer_F = bst.Mixer(
        'dummy_mixer_F',
        ins  = null_in_F,
        outs = dummy_F,
    )
    dummy_mixer_F.simulate()
    print(f"  dummy_F.source: {dummy_F.source}")

    # Build new System with original _path + dummy unit
    new_sys_F = bst.System(
        'sys_with_dummy_F',
        path = _original_path + (dummy_mixer_F,),
    )

    print(f"  new_sys_F products: {[s.ID for s in new_sys_F.products]}")
    print(f"  dummy_F in new products: {dummy_F in new_sys_F.products}")

    # Re-register TEA on new system
    original_sys_F = tea.system
    tea._system = new_sys_F
    new_sys_F._TEA = tea

    sales_F = tea.sales
    print(f"  tea.sales with new sys + dummy_F: ${sales_F/1e6:.4f}MM")

    try:
        MSSP_F_kg  = tea.solve_price(SAF_stream)
        MSSP_F_gal = MSSP_F_kg * SAF_density_kggal
        record("F: new System + re-register TEA", MSSP_F_gal, sales_F, tea.TCI,
               notes=f"dummy_F in products: {dummy_F in new_sys_F.products}")
    except Exception as e2:
        record("F: new System + re-register TEA", None, sales_F, tea.TCI, str(e2))

    # Restore TEA to original system
    tea._system = original_sys_F
    if hasattr(original_sys_F, '_TEA'):
        original_sys_F._TEA = tea

except Exception as e:
    record("F: new System + re-register TEA", None, sales_before, tci_before, str(e))
    traceback.print_exc()

# Restore baseline after Approach F which did not use _restore_baseline
_restore_baseline()

# ===========================================================================
# APPROACH G: Add outlet to an EXISTING unit (not a new unit)
#    The dummy stream becomes an additional outlet of BT
# ===========================================================================
print("\n" + "="*70)
print("APPROACH G: Add stream as extra outlet of existing BT unit + clear caches")
print("="*70)

try:
    dummy_G = bst.Stream('dummy_G', Water=1000, units='kg/hr')
    dummy_G.price = 0.10

    BT = FE.BT
    original_outs_G = list(BT._outs)
    print(f"  BT._outs before: {[s.ID for s in BT._outs]}")

    # Add dummy_G as a new outlet of BT
    BT._outs = original_outs_G + [dummy_G]
    print(f"  BT._outs after : {[s.ID for s in BT._outs]}")
    print(f"  dummy_G.source : {dummy_G.source}")  # should be BT now
    print(f"  dummy_G.sink   : {dummy_G.sink}")

    # Clear caches
    cleared = _clear_caches(integrated_sys)
    print(f"  Caches cleared: {cleared}")

    prods = integrated_sys.products
    print(f"  dummy_G in sys.products: {dummy_G in prods}")

    sales_G = tea.sales
    print(f"  tea.sales with dummy_G: ${sales_G/1e6:.4f}MM (delta ${(sales_G-sales_before)/1e6:.4f}MM)")

    try:
        MSSP_G_kg  = tea.solve_price(SAF_stream)
        MSSP_G_gal = MSSP_G_kg * SAF_density_kggal
        record("G: add outlet to BT + clear caches", MSSP_G_gal, sales_G, tea.TCI,
               notes=f"dummy_G.source={dummy_G.source}, in products={dummy_G in prods}")
    except Exception as e2:
        record("G: add outlet to BT + clear caches", None, sales_G, tea.TCI, str(e2))

finally:
    # Restore BT._outs
    BT._outs = original_outs_G
    _restore_baseline()

# ===========================================================================
# APPROACH H: Pellet-scenario-style cache patch (what pellet_scenario does)
#   Step 1: add pellet unit to _path (what pellet_scenario does)
#   Step 2: patch _products cache (what pellet_scenario does)
#   BUT: does NOT clear all caches first
# ===========================================================================
print("\n" + "="*70)
print("APPROACH H: Pellet-scenario pattern (_path extend + _products patch, "
      "NO cache clear)")
print("="*70)

try:
    dummy_H = bst.Stream('dummy_H', Water=1000, units='kg/hr')
    dummy_H.price = 0.10

    null_in_H = bst.Stream('null_in_H')
    dummy_mixer_H = bst.Mixer(
        'dummy_mixer_H',
        ins  = null_in_H,
        outs = dummy_H,
    )
    dummy_mixer_H.simulate()

    # Extend _path (what pellet_scenario does)
    integrated_sys._path = _original_path + (dummy_mixer_H,)
    print(f"  _path extended: {len(integrated_sys._path)} elements")

    # Patch _products — but DO NOT clear other caches first
    # This mimics what pellet_scenario_poplar.py does
    if hasattr(integrated_sys, '_products'):
        print("  _products cache exists (from previous test cleanup miss? Checking...)")
    else:
        # Force cache creation
        _ = integrated_sys.products  # triggers recompute
        print("  _products cache created by accessing .products")

    # Now add dummy_H to _products
    if dummy_H not in integrated_sys._products:
        integrated_sys._products.append(dummy_H)
    print(f"  dummy_H in _products: {dummy_H in integrated_sys._products}")

    # Check: is dummy_H also in sys.streams? (needed for _price2cost path)
    print(f"  dummy_H in sys.streams: {dummy_H in integrated_sys.streams}")
    print(f"  dummy_H.source: {dummy_H.source}")

    sales_H = tea.sales
    print(f"  tea.sales: ${sales_H/1e6:.4f}MM (delta ${(sales_H-sales_before)/1e6:.4f}MM)")

    try:
        MSSP_H_kg  = tea.solve_price(SAF_stream)
        MSSP_H_gal = MSSP_H_kg * SAF_density_kggal
        record("H: pellet-scenario pattern (extend+patch, no full cache clear)",
               MSSP_H_gal, sales_H, tea.TCI,
               notes="Mimics pellet_scenario.py — _path extend + _products append")
    except Exception as e2:
        record("H: pellet-scenario pattern (extend+patch, no full cache clear)",
               None, sales_H, tea.TCI, str(e2))

finally:
    _restore_baseline()

# ===========================================================================
# APPROACH I: The COMPLETE correct pattern with all cache clears + unit in path
#   (same as C but with cache clearing done BEFORE accessing .products)
# ===========================================================================
print("\n" + "="*70)
print("APPROACH I: Complete correct pattern — add unit to _path + clear ALL caches")
print("="*70)

try:
    dummy_I = bst.Stream('dummy_I', Water=1000, units='kg/hr')
    dummy_I.price = 0.10

    null_in_I = bst.Stream('null_in_I')
    dummy_mixer_I = bst.Mixer(
        'dummy_mixer_I',
        ins  = null_in_I,
        outs = dummy_I,
    )
    dummy_mixer_I.simulate()
    print(f"  dummy_I.source: {dummy_I.source}")

    # 1. Add to _path
    integrated_sys._path = _original_path + (dummy_mixer_I,)

    # 2. Clear ALL caches (including on any sub-systems in _path)
    cleared = _clear_caches(integrated_sys)
    print(f"  ALL caches cleared: {cleared}")

    # 3. Verify stream is in products (triggers cache recompute from _path)
    prods = integrated_sys.products
    in_prods = dummy_I in prods
    print(f"  dummy_I in sys.products: {in_prods}")
    print(f"  dummy_I.source: {dummy_I.source}")  # must be dummy_mixer_I
    print(f"  dummy_I.sink  : {dummy_I.sink}")    # must be None

    # 4. Compute tea.sales
    sales_I = tea.sales
    expected_rev = dummy_I.F_mass * dummy_I.price * integrated_sys.operating_hours / 1e6
    print(f"  tea.sales: ${sales_I/1e6:.4f}MM (was ${sales_before/1e6:.4f}MM)")
    print(f"  Expected revenue from dummy_I: ${expected_rev:.4f}MM/yr")
    print(f"  Actual delta in sales: ${(sales_I-sales_before)/1e6:.4f}MM/yr")

    # 5. Solve price
    try:
        MSSP_I_kg  = tea.solve_price(SAF_stream)
        MSSP_I_gal = MSSP_I_kg * SAF_density_kggal
        record("I: complete pattern (unit+_path+ALL cache clear)",
               MSSP_I_gal, sales_I, tea.TCI,
               notes=f"dummy_I in products={in_prods}, source={dummy_I.source}")
    except Exception as e2:
        record("I: complete pattern (unit+_path+ALL cache clear)",
               None, sales_I, tea.TCI, str(e2))

finally:
    _restore_baseline()

# ===========================================================================
# APPROACH J: Verify pellet_bagged stream from existing pellet_scenario
#   What is pellet_bagged's source/sink after apply_pellet_scenario?
# ===========================================================================
print("\n" + "="*70)
print("APPROACH J: Apply actual pellet scenario and inspect pellet_bagged stream")
print("="*70)

try:
    from pellet_scenario_poplar import apply_pellet_scenario
    plt_result = apply_pellet_scenario(result, pellet_price=0.18, verbose=True)

    pellet_bagged = plt_result['pellet_streams']['pellet_bagged']
    sys_plt       = plt_result['sys']
    tea_plt       = plt_result['tea']
    saf_plt       = plt_result['SAF_stream']

    print(f"\n  pellet_bagged.ID    : {pellet_bagged.ID}")
    print(f"  pellet_bagged.source: {pellet_bagged.source}")
    print(f"  pellet_bagged.sink  : {pellet_bagged.sink}")
    print(f"  pellet_bagged.price : {pellet_bagged.price}")
    print(f"  pellet_bagged.F_mass: {pellet_bagged.F_mass:.2f} kg/hr")
    print(f"  pellet_bagged in sys.products: {pellet_bagged in sys_plt.products}")

    # Is the pellet_mixer_I in _path?
    pellet_unit_ids = {u.ID for u in plt_result.get('pellet_units', {}).values()}
    pellet_unit_ids.add('M_PLT_FEED')
    path_ids = {getattr(p, 'ID', str(p)) for p in sys_plt._path}
    overlap = pellet_unit_ids & path_ids
    print(f"  Pellet unit IDs in sys._path: {overlap}")

    # Check caches
    print(f"  _products cached: {hasattr(sys_plt, '_products')}")
    print(f"  _streams  cached: {hasattr(sys_plt, '_streams')}")
    print(f"  _units    cached: {hasattr(sys_plt, '_units')}")

    sales_J = tea_plt.sales
    print(f"  tea.sales after apply_pellet_scenario: ${sales_J/1e6:.4f}MM")
    print(f"  delta from baseline: ${(sales_J-sales_before)/1e6:.4f}MM/yr")

    expected_rev_J = (pellet_bagged.F_mass * pellet_bagged.price *
                      integrated_sys.operating_hours / 1e6)
    print(f"  Expected pellet revenue: ${expected_rev_J:.4f}MM/yr")

    try:
        MSSP_J_kg  = tea_plt.solve_price(saf_plt)
        MSSP_J_gal = MSSP_J_kg * SAF_density_kggal
        record("J: apply_pellet_scenario (actual production code)",
               MSSP_J_gal, sales_J, tea_plt.TCI,
               notes=f"pellet_bagged in products={pellet_bagged in sys_plt.products}, "
                     f"source={pellet_bagged.source}")
    except Exception as e2:
        record("J: apply_pellet_scenario", None, sales_J, tea_plt.TCI, str(e2))

except Exception as e:
    record("J: apply_pellet_scenario", None, sales_before, tci_before, str(e))
    traceback.print_exc()

# ===========================================================================
# SUMMARY TABLE
# ===========================================================================
print("\n\n" + "="*120)
print("SUMMARY TABLE")
print("="*120)

header = (f"{'Approach':<55} {'MSSP_before':>12} {'MSSP_after':>12} "
          f"{'Delta$/gal':>12} {'SalesChg':>10} {'TCIChg':>8}")
print(header)
print("-"*120)

for r in results:
    print(f"{r['approach']:<55} {r['mssp_before']:>12} {r['mssp_after']:>12} "
          f"{r['mssp_delta']:>12} {str(r['sales_changed']):>10} "
          f"{str(r['tci_changed']):>8}")
    if r['notes']:
        print(f"  Notes: {r['notes']}")
    if r['error']:
        print(f"  Error: {r['error']}")

print("="*120)

# ===========================================================================
# KEY CONCLUSIONS
# ===========================================================================
print("\n\n" + "="*80)
print("KEY CONCLUSIONS (from BioSTEAM 2.44.3 source code analysis)")
print("="*80)
print("""
BIOSTEAM INTERNAL ARCHITECTURE (v2.44.3):
==========================================

1. System.products is a PROPERTY with lazy cache in _products.
   - On cache miss: recomputes from utils.products(self.streams)
   - utils.products(streams) = [s for s in streams if not s._sink]
   - i.e., products = all streams that have NO downstream unit (no sink)

2. System.streams is a PROPERTY with lazy cache in _streams.
   - On cache miss: iterates all self.units, collecting their _ins + _outs
   - So a stream only appears in .streams if it belongs to a unit in the path

3. System.units is a PROPERTY with lazy cache in _units.
   - On cache miss: iterates self._path + self._facilities

4. Stream.source = the unit that this stream exits (the unit it is an outlet of)
   Stream.sink   = the unit that this stream enters (the unit it is an inlet of)

5. tea.sales = system.operating_hours * sum(s.cost for s in system.products)

6. tea.solve_price uses system._price2cost(stream):
   - if stream.sink and not stream.source: it is a FEED -> price2cost is negative
   - elif stream.source: it is a PRODUCT -> price2cost is positive
   - else: raises ValueError "stream must be either a feed or a product"

   A free-floating stream (no source, no sink) raises ValueError.

CORRECT PATTERN TO ADD A CO-PRODUCT:
======================================

Step 1. Create a unit that outputs the co-product stream.
        (so stream.source != None — the stream has a recognized owner)

Step 2. Simulate the unit to populate outlet stream flow.

Step 3. Add the unit to system._path:
        system._path = system._path + (new_unit,)

Step 4. Clear ALL system caches:
        for attr in ('_products', '_streams', '_units', '_unit_set', '_cost_units'):
            if hasattr(system, attr): delattr(system, attr)

Step 5. Verify: assert co_product_stream in system.products

Step 6. tea.solve_price(saf_stream) now includes co-product revenue.

WHY pellet_scenario_poplar.py FAILS:
======================================
The current pellet_scenario code:
  1. Extends _path (correct)
  2. Accesses system.products (this BUILDS the _products cache from current _path)
  3. Then appends pellet_bagged to the _products cache

  PROBLEM: After step 2, _streams and _units are also computed and cached from
  the ORIGINAL _path (before the pellet units were added). This means the
  cache is inconsistent: _products includes pellet_bagged but _units and
  _streams do NOT include the pellet mixer.

  If any code path accesses system.streams or system.units, it uses the stale
  cached version that does NOT include the pellet train.

  Also, if _products cache already existed from a PREVIOUS call (e.g., from
  integrated_sys.simulate() which may trigger products access), then step 2
  returns the OLD cache and the extend in step 3 adds pellet_bagged to the
  STALE cache — but _path was extended in step 1, so on NEXT cache invalidation
  it will be correct. The root issue is INCONSISTENT cache state.

RECOMMENDED FIX:
==================
In apply_pellet_scenario(), replace the _products patch block with:

    # Clear ALL system caches so they recompute from extended _path
    for attr in ('_products', '_streams', '_units', '_unit_set', '_cost_units'):
        if hasattr(integrated_sys_pellet, attr):
            delattr(integrated_sys_pellet, attr)
    # Also clear sub-system caches
    for item in integrated_sys_pellet._path:
        if isinstance(item, bst.System):
            for attr in ('_products', '_streams', '_units', '_unit_set', '_cost_units'):
                if hasattr(item, attr): delattr(item, attr)

    # Verify pellet_bagged is now in products (from _path recompute)
    assert pellet_bagged in integrated_sys_pellet.products
""")
