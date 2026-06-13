#!/usr/bin/env python3
"""
probe_tea_solve_price.py
========================
Diagnostic script to trace exactly how BioSTEAM TEA.solve_price computes
MSSP — specifically which stream list provides revenue and which unit list
provides capital costs.  Then applies the pellet scenario and checks whether
those lists change.

Run from the Poplar/ directory:
    conda run -n py39 python diagnostics/probe_tea_solve_price.py
"""

import sys
import os
import inspect
from pathlib import Path

# ---------------------------------------------------------------------------
# Path bootstrap (mirrors cbp_etj_biorefinery_poplar_BTR.py)
# ---------------------------------------------------------------------------
_HERE = Path(__file__).resolve().parent.parent   # Poplar/

def _find_ancestor_with_file(start: Path, sentinel: str) -> Path:
    current = start.resolve()
    for _ in range(12):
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
# STEP (a): Build baseline biorefinery and get the tea object
# ---------------------------------------------------------------------------
print("=" * 70)
print("STEP (a): Building baseline integrated biorefinery")
print("=" * 70)

from cbp_etj_biorefinery_poplar_BTR import build_integrated_biorefinery, SAF_density_kggal
result = build_integrated_biorefinery()

integrated_sys = result['sys']
tea            = result['tea']
SAF_stream     = result['SAF_stream']
FE             = result['F']

print("\n[BUILD COMPLETE]")
print(f"  System ID   : {integrated_sys.ID}")
print(f"  SAF stream  : {SAF_stream.ID}")
print(f"  Baseline MSSP: ${result['MSSP_gal']:.4f}/gal SAF")

# ---------------------------------------------------------------------------
# STEP (b): Print type and MRO of the TEA object
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP (b): TEA class type and MRO")
print("=" * 70)
print(f"  type(tea) = {type(tea)}")
print("  MRO:")
for cls in type(tea).__mro__:
    print(f"    {cls}")

# ---------------------------------------------------------------------------
# STEP (c): Source of tea.solve_price
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP (c): Source of tea.solve_price")
print("=" * 70)
try:
    print(inspect.getsource(tea.solve_price))
except Exception as e:
    print(f"  [error getting source: {e}]")

# ---------------------------------------------------------------------------
# STEP (d): Source of solve_sales (called internally by solve_price)
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP (d): Source of tea.solve_sales  [called inside solve_price]")
print("=" * 70)
try:
    print(inspect.getsource(tea.solve_sales))
except Exception as e:
    print(f"  [error: {e}]")

# ---------------------------------------------------------------------------
# STEP (e): How revenues enter — trace system.products, system.sales
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP (e): Revenue tracing — system.products and system.sales")
print("=" * 70)

# Source of System.sales
import biosteam as bst
try:
    print("--- System.sales property source ---")
    print(inspect.getsource(bst.System.sales.fget))
except Exception as e:
    print(f"  [error: {e}]")

print()
print("--- system.products (no-sink streams, baseline) ---")
try:
    prods = integrated_sys.products
    for s in prods:
        print(f"  {s.ID:30s}  price={s.price:.4f} $/kg  F_mass={s.F_mass:.1f} kg/hr")
except Exception as e:
    print(f"  [error: {e}]")

# ---------------------------------------------------------------------------
# STEP (f): Print tea.sales, tea.material_cost, tea.utility_cost (baseline)
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP (f): Baseline TEA summary")
print("=" * 70)
try:
    print(f"  tea.sales          = ${tea.sales/1e6:.3f} MM$/yr")
    print(f"  tea.material_cost  = ${tea.material_cost/1e6:.3f} MM$/yr")
    print(f"  tea.utility_cost   = ${tea.utility_cost/1e6:.3f} MM$/yr")
    print(f"  tea.TCI            = ${tea.TCI/1e6:.1f} MM")
    print(f"  tea.FOC            = ${tea.FOC/1e6:.3f} MM$/yr")
except Exception as e:
    print(f"  [error: {e}]")

# ---------------------------------------------------------------------------
# STEP (g): Source of the 'sales' property in the MRO
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP (g): Source of 'sales' property (MRO walk)")
print("=" * 70)
for cls in type(tea).__mro__:
    if 'sales' in cls.__dict__:
        obj = cls.__dict__['sales']
        if isinstance(obj, property):
            print(f"  Found in class: {cls}")
            try:
                print(inspect.getsource(obj.fget))
            except Exception as e:
                print(f"  [error: {e}]")
        else:
            print(f"  Found in class {cls} as non-property: {type(obj)}")
        break

# ---------------------------------------------------------------------------
# What list does 'sales' iterate over?  -> system.products (no-sink streams)
# The key question: what is 'system.products'?
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP (e cont.): Source of System.products property")
print("=" * 70)
try:
    print(inspect.getsource(bst.System.products.fget))
except Exception as e:
    print(f"  [error: {e}]")

print("\n--- utils.products (what makes a stream a product?) ---")
from biosteam import utils
try:
    print(inspect.getsource(utils.products))
except Exception as e:
    print(f"  [error: {e}]")

# ---------------------------------------------------------------------------
# STEP (i): Source of installed_equipment_cost and cost_units
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP (i): TCI / installed_equipment_cost computation chain")
print("=" * 70)

try:
    print("--- System.cost_units property source ---")
    print(inspect.getsource(bst.System.cost_units.fget))
except Exception as e:
    print(f"  [error: {e}]")

try:
    print("--- System.installed_equipment_cost property source ---")
    print(inspect.getsource(bst.System.installed_equipment_cost.fget))
except Exception as e:
    print(f"  [error: {e}]")

print("\n--- BASELINE cost_units (unit IDs with purchase costs) ---")
try:
    cu_baseline = set(integrated_sys.cost_units)
    print(f"  N cost_units (baseline) = {len(cu_baseline)}")
    for u in sorted(cu_baseline, key=lambda x: x.ID):
        print(f"    {u.ID:30s}  installed_cost=${u.installed_cost/1e6:.3f} MM")
except Exception as e:
    print(f"  [error: {e}]")

# ---------------------------------------------------------------------------
# STEP (j): OSBL_units — are pellet units ISBL or OSBL?
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP (j): OSBL units list")
print("=" * 70)
try:
    osbl = tea.OSBL_units
    print(f"  N OSBL units = {len(osbl)}")
    for u in osbl:
        print(f"    {u.ID}")
    print("\n  Pellet units would be ISBL (not in OSBL list) unless manually added.")
    print("  This means pellet CAPEX is counted in ISBL_installed_equipment_cost.")
except AttributeError:
    print("  tea.OSBL_units not found (may not be CellulosicEthanolTEA)")
except Exception as e:
    print(f"  [error: {e}]")

# ---------------------------------------------------------------------------
# STEP (h): Apply pellet scenario and check whether tea.sales changes
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("STEP (h): Applying pellet scenario — check if tea.sales changes")
print("=" * 70)

# Record baseline values
sales_before  = tea.sales
tci_before    = tea.TCI
cost_units_before = set(integrated_sys.cost_units)
prods_before  = list(integrated_sys.products)

print(f"  BEFORE pellet scenario:")
print(f"    tea.sales     = ${sales_before/1e6:.4f} MM$/yr")
print(f"    tea.TCI       = ${tci_before/1e6:.2f} MM")
print(f"    N cost_units  = {len(cost_units_before)}")
print(f"    N products    = {len(prods_before)}")
print(f"    product IDs   = {[s.ID for s in prods_before]}")

print()
try:
    from pellet_scenario_poplar import apply_pellet_scenario, PELLET_PRICE_2024
    plt_result = apply_pellet_scenario(result, pellet_price=PELLET_PRICE_2024, verbose=True)
except Exception as e:
    print(f"  [apply_pellet_scenario FAILED: {e}]")
    import traceback
    traceback.print_exc()
    plt_result = None

if plt_result is not None:
    integrated_sys_plt = plt_result['sys']
    tea_plt            = plt_result['tea']
    pellet_streams     = plt_result['pellet_streams']

    print(f"\n  AFTER pellet scenario:")
    # Invalidate caches so fresh values are computed
    for attr in ('_products', '_cost_units', '_feeds', '_streams', '_units', '_unit_path'):
        if hasattr(integrated_sys_plt, attr):
            try:
                delattr(integrated_sys_plt, attr)
                print(f"    [cache cleared: {attr}]")
            except Exception:
                pass

    try:
        sales_after = tea_plt.sales
        tci_after   = tea_plt.TCI
        cost_units_after = set(integrated_sys_plt.cost_units)
        prods_after      = list(integrated_sys_plt.products)

        print(f"    tea.sales     = ${sales_after/1e6:.4f} MM$/yr")
        print(f"    tea.TCI       = ${tci_after/1e6:.2f} MM")
        print(f"    N cost_units  = {len(cost_units_after)}")
        print(f"    N products    = {len(prods_after)}")
        print(f"    product IDs   = {[s.ID for s in prods_after]}")

        delta_sales = sales_after - sales_before
        delta_tci   = tci_after - tci_before
        print(f"\n    Delta sales = ${delta_sales/1e6:+.4f} MM$/yr  (expected pellet revenue)")
        print(f"    Delta TCI   = ${delta_tci/1e6:+.2f} MM       (expected pellet CAPEX)")

        new_units = cost_units_after - cost_units_before
        if new_units:
            print(f"\n    NEW cost_units added ({len(new_units)}):")
            for u in sorted(new_units, key=lambda x: x.ID):
                print(f"      {u.ID:30s}  installed_cost=${u.installed_cost/1e6:.4f} MM")
        else:
            print("\n    WARNING: NO new cost_units added — pellet CAPEX will be MISSED")

        new_prods = [s for s in prods_after if s not in prods_before]
        if new_prods:
            print(f"\n    NEW products added ({len(new_prods)}):")
            for s in new_prods:
                print(f"      {s.ID:30s}  price=${s.price:.4f} $/kg  F_mass={s.F_mass:.1f} kg/hr")
        else:
            print("\n    WARNING: NO new product streams added — pellet revenue will be MISSED")

    except Exception as e:
        print(f"    [error computing post-pellet metrics: {e}]")
        import traceback
        traceback.print_exc()

    # Now solve MSSP with pellet scenario
    print("\n" + "=" * 70)
    print("STEP (h cont.): Solve MSSP with pellet scenario")
    print("=" * 70)
    try:
        MSSP_kg_plt  = tea_plt.solve_price(plt_result['SAF_stream'])
        MSSP_gal_plt = MSSP_kg_plt * SAF_density_kggal
        print(f"  MSSP after pellet scenario = ${MSSP_gal_plt:.4f}/gal SAF")
        print(f"  Baseline MSSP              = ${result['MSSP_gal']:.4f}/gal SAF")
        print(f"  Delta MSSP                 = ${MSSP_gal_plt - result['MSSP_gal']:+.4f}/gal SAF")
    except Exception as e:
        print(f"  [solve_price failed: {e}]")
        import traceback
        traceback.print_exc()

# ---------------------------------------------------------------------------
# FINAL DIAGNOSIS
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
print("FINAL DIAGNOSIS — How to add pellet streams/units to TEA lists")
print("=" * 70)
print("""
REVENUE side  (system.sales → system.products):
  system.products = [s for s in system.streams if not s._sink]
  i.e., products = streams with NO downstream unit (orphan outlet streams).

  To make pellet_bagged count as revenue:
    pellet_bagged must have:
      - s._source != None  (it comes from the Bagging unit outlet)
      - s._sink   == None  (no downstream unit — it leaves the system)
    IF these conditions hold AND pellet_bagged is in system.streams
    (i.e., Bagging unit is in system.units), then it auto-appears in products.

  The correct fix is therefore:
    1. Ensure Bagging (and all pellet units) appear in integrated_sys._path
       so system.units picks them up.
    2. Delete cached attributes  _products, _cost_units, _streams, _units,
       _unit_path, _feeds  (call integrated_sys._delete_path_cache() if available,
       or delete individually).
    3. Call integrated_sys.simulate() so streams are populated.
    4. Then call tea.solve_price() — products is recomputed from scratch.

CAPITAL side  (installed_equipment_cost → system.cost_units):
  system.cost_units = {u for u in system._path+system._facilities
                       if u._design or u._cost}
  To make pellet units count in TCI/CAPEX:
    - They must be in system._path (or system._facilities).
    - And they must have _design or _cost methods (they do — @cost decorator).

  The correct fix is:
    1. Same as above: extend integrated_sys._path to include pellet units.
    2. Delete all cached attributes (especially _cost_units).
    3. Re-simulate.

SUMMARY: The root cause of the stuck MSSP is that patching _products and
_units caches directly is fragile — the caches may be invalidated and
recomputed from _path (excluding pellet units), or may not be invalidated at
all (so stale pre-pellet values persist).

The ONLY robust fix is:
    1. Add pellet units to integrated_sys._path  ← already done in pellet_scenario
    2. Call integrated_sys._delete_path_cache()  ← THIS IS THE MISSING STEP
       (or manually delete _products, _cost_units, _streams, _units, _unit_path)
    3. Call integrated_sys.simulate()
    4. Call tea.solve_price(SAF_stream)

The pellet_scenario_poplar.py code does extend _path (step 1), but then
patches _products/_units caches directly INSTEAD OF invalidating them and
letting BioSTEAM recompute from the updated _path.  This means the patches
only work if the cached attribute happened to not already exist; if it does
exist, the direct assignment is over-written when BioSTEAM invalidates caches
on the next simulate() call, losing the pellet stream/unit additions.
""")

print("Script complete.")
