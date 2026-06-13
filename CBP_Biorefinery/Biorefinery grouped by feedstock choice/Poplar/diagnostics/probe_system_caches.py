#!/usr/bin/env python3
"""
probe_system_caches.py
----------------------
Diagnostic agent 2: probe BioSTEAM System cache architecture and verify
whether the pellet scenario cache-patching approach actually works.

Steps:
  (a) Build the integrated biorefinery and get the system object
  (b) Print all _ attributes containing product/unit/feed/ins/outs/cost/path
  (c) Print contents of each candidate attribute
  (d) Check whether system.products is a property or stored attribute
  (e) Same for units, cost_units, feeds
  (f) Apply pellet scenario and verify pellet_bagged appears in products
  (g) If products is a property, trace what it reads from
"""

import sys
from pathlib import Path
import inspect

# ---------------------------------------------------------------------------
# Path bootstrap — same logic as cbp_etj_biorefinery_poplar_BTR.py
# ---------------------------------------------------------------------------
_HERE = Path(__file__).resolve().parent.parent   # Poplar/

def _find_ancestor_with_file(start: Path, sentinel: str) -> Path:
    current = start.resolve()
    for _ in range(10):
        if (current / sentinel).exists():
            return current
        if current.parent == current:
            break
        current = current.parent
    raise FileNotFoundError(
        f"Could not find '{sentinel}' walking up from {start}."
    )

_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ') / 'ATJ'

for _p in [str(_HERE), str(_CBP_BIOREFINERY), str(_ATJ_ROOT)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

print("=== Path bootstrap ===")
print(f"  Poplar dir       : {_HERE}")
print(f"  CBP_Biorefinery  : {_CBP_BIOREFINERY}")
print(f"  ATJ root         : {_ATJ_ROOT}")
print()

# ---------------------------------------------------------------------------
# (a) Build the baseline integrated biorefinery
# ---------------------------------------------------------------------------
print("=" * 70)
print("STEP (a): Building integrated biorefinery")
print("=" * 70)

from cbp_etj_biorefinery_poplar_BTR import build_integrated_biorefinery

result = build_integrated_biorefinery()

integrated_sys = result['sys']
tea            = result['tea']
FE             = result['F']
SAF_stream     = result['SAF_stream']
MSSP_baseline  = result['MSSP_gal']

print(f"\nBaseline MSSP: ${MSSP_baseline:.4f}/gal SAF")
print(f"System type  : {type(integrated_sys)}")
print(f"System ID    : {integrated_sys.ID}")

# ---------------------------------------------------------------------------
# (b) Print all _ attributes containing relevant keywords
# ---------------------------------------------------------------------------
print()
print("=" * 70)
print("STEP (b): System _ attributes containing product/unit/feed/ins/outs/cost/path")
print("=" * 70)

KEYWORDS = ['product', 'unit', 'feed', 'ins', 'outs', 'cost', 'path']

for attr in sorted(dir(integrated_sys)):
    if attr.startswith('_') and any(k in attr.lower() for k in KEYWORDS):
        try:
            val = getattr(integrated_sys, attr, 'N/A')
            val_len = len(val) if hasattr(val, '__len__') else 'n/a'
            print(f"  {attr}: {type(val).__name__}, len={val_len}")
        except AttributeError:
            print(f"  {attr}: <AttributeError — not set>")

# ---------------------------------------------------------------------------
# (c) Print actual contents of each candidate attribute
# ---------------------------------------------------------------------------
print()
print("=" * 70)
print("STEP (c): Contents of cache attributes")
print("=" * 70)

CONTENT_ATTRS = ['_products', '_feeds', '_units', '_cost_units', '_streams',
                 '_ins', '_outs', '_path', '_facilities']

for attr in CONTENT_ATTRS:
    try:
        val = getattr(integrated_sys, attr)
        print(f"\n  {attr} (type={type(val).__name__}, len={len(val) if hasattr(val,'__len__') else 'n/a'}):")
        if hasattr(val, '__iter__'):
            items = list(val)
            for i, item in enumerate(items[:10]):
                # show stream ID or unit ID
                item_id = getattr(item, 'ID', repr(item))
                print(f"    [{i}] {type(item).__name__}: {item_id}")
            if len(items) > 10:
                print(f"    ... ({len(items) - 10} more)")
        else:
            print(f"    {val!r}")
    except AttributeError:
        print(f"\n  {attr}: <not currently set — will be lazily created on access>")

# ---------------------------------------------------------------------------
# (d) Check whether system.products is a property or a stored instance attr
# ---------------------------------------------------------------------------
print()
print("=" * 70)
print("STEP (d): Is system.products a property or instance attribute?")
print("=" * 70)

for prop_name in ('products', 'units', 'cost_units', 'feeds', 'streams'):
    print(f"\n  --- {prop_name} ---")
    # Walk MRO to find where it is defined
    for cls in type(integrated_sys).__mro__:
        if prop_name in cls.__dict__:
            obj = cls.__dict__[prop_name]
            print(f"  Defined in: {cls.__name__} as {type(obj).__name__}")
            if isinstance(obj, property):
                print("  TYPE: PROPERTY (lazily computed from cache)")
                try:
                    src = inspect.getsource(obj.fget)
                    # Print only first 15 lines for readability
                    lines = src.split('\n')[:15]
                    for ln in lines:
                        print(f"    {ln}")
                    if len(src.split('\n')) > 15:
                        print(f"    ... ({len(src.split(chr(10)))-15} more lines)")
                except Exception as e:
                    print(f"  (source unavailable: {e})")
            else:
                print(f"  TYPE: {type(obj).__name__} (not a property)")
            break
    else:
        print(f"  '{prop_name}' not found in MRO")

# ---------------------------------------------------------------------------
# (e) Show what _delete_path_cache does (which attributes it invalidates)
# ---------------------------------------------------------------------------
print()
print("=" * 70)
print("STEP (e): _delete_path_cache method — what it clears")
print("=" * 70)

try:
    src = inspect.getsource(integrated_sys._delete_path_cache)
    print(src)
except Exception as e:
    print(f"  Could not get source: {e}")

# ---------------------------------------------------------------------------
# (f) Apply pellet scenario and verify cache behavior
# ---------------------------------------------------------------------------
print()
print("=" * 70)
print("STEP (f): Apply pellet scenario and verify cache patching")
print("=" * 70)

# Delete any existing _products cache so we get a fresh read
for attr in ('_products', '_units', '_cost_units', '_feeds', '_streams'):
    try:
        delattr(integrated_sys, attr)
        print(f"  Deleted existing {attr} cache before apply_pellet_scenario")
    except AttributeError:
        print(f"  {attr} not set before apply_pellet_scenario")

# Check baseline products
print("\n  === Baseline products (before pellet scenario) ===")
baseline_products = integrated_sys.products
for s in baseline_products:
    print(f"    {s.ID}: price={s.price:.4f} $/kg, F_mass={s.F_mass:.1f} kg/hr")

print("\n  === Baseline units count ===")
print(f"    len(integrated_sys.units) = {len(integrated_sys.units)}")
print(f"    len(integrated_sys.cost_units) = {len(integrated_sys.cost_units)}")

# Now apply the pellet scenario
print("\n  Applying pellet scenario...")
import sys as _sys
_orig_stdout = _sys.stdout

from pellet_scenario_poplar import apply_pellet_scenario, PELLET_PRICE_2024
plt_result = apply_pellet_scenario(result, pellet_price=PELLET_PRICE_2024, verbose=True)

integrated_sys_pellet = plt_result['sys']
tea_pellet             = plt_result['tea']
pellet_streams         = plt_result['pellet_streams']
pellet_bagged          = pellet_streams['pellet_bagged']

print(f"\n  pellet_bagged stream: {pellet_bagged.ID}, "
      f"price={pellet_bagged.price:.4f} $/kg, "
      f"F_mass={pellet_bagged.F_mass:.1f} kg/hr")

# ---------------------------------------------------------------------------
# Check: are _ attributes set or not after patching?
# ---------------------------------------------------------------------------
print()
print("  === Internal cache state AFTER apply_pellet_scenario ===")
for attr in ('_products', '_feeds', '_units', '_cost_units', '_streams',
             '_ins', '_outs'):
    has = hasattr(integrated_sys_pellet, attr)
    if has:
        val = getattr(integrated_sys_pellet, attr)
        val_len = len(val) if hasattr(val, '__len__') else 'n/a'
        print(f"    {attr}: SET, type={type(val).__name__}, len={val_len}")
    else:
        print(f"    {attr}: NOT SET (will be lazily computed on next access)")

# ---------------------------------------------------------------------------
# Critical check: is pellet_bagged in system.products?
# ---------------------------------------------------------------------------
print()
print("  === Is pellet_bagged in system.products after patching? ===")
try:
    prods = integrated_sys_pellet.products
    in_prods = pellet_bagged in prods
    print(f"  pellet_bagged in system.products: {in_prods}")
    print(f"  system.products stream IDs:")
    for s in prods:
        marker = " <<< PELLET" if s is pellet_bagged else ""
        print(f"    {s.ID}: price={s.price:.4f}, F_mass={s.F_mass:.1f} kg/hr{marker}")
except Exception as e:
    print(f"  ERROR accessing system.products: {e}")

# ---------------------------------------------------------------------------
# Check if pellet units are in cost_units
# ---------------------------------------------------------------------------
print()
print("  === Are pellet units in system.cost_units after patching? ===")
try:
    cu = integrated_sys_pellet.cost_units
    pellet_unit_ids = {u.ID for u in plt_result['pellet_units'].values()}
    pellet_units_in_cost = {u.ID for u in cu} & pellet_unit_ids
    print(f"  Pellet unit IDs: {sorted(pellet_unit_ids)}")
    print(f"  In cost_units:   {sorted(pellet_units_in_cost)}")
    print(f"  Missing from cost_units: {sorted(pellet_unit_ids - pellet_units_in_cost)}")
except Exception as e:
    print(f"  ERROR: {e}")

# ---------------------------------------------------------------------------
# Determine what _products actually reads from
# ---------------------------------------------------------------------------
print()
print("=" * 70)
print("STEP (g): Trace what system.products reads from")
print("=" * 70)

print("""
BioSTEAM System.products is a LAZY PROPERTY that works as follows:

  1. Try to return self._products (cached list)
  2. If AttributeError (not set), compute:
       self._products = utils.products(self.streams)
       where utils.products(streams) = [s for s in streams if not s._sink]
  3. self.streams is ALSO a lazy property:
       - Tries self._streams
       - If not set, iterates self.units (which iterates self._path + self._facilities)
         and collects all s in u._ins + u._outs

So the full lazy chain is:
  system.products  → self._products if set
                   → utils.products(self.streams)  [which rebuilds from units]
                   → system.streams  → self._streams if set
                                     → iterate system.units
                                     → system.units  → self._units if set
                                                     → iterate self._path + self._facilities

The cache invalidation method _delete_path_cache() deletes:
  _subsystems, _units, _unit_path, _cost_units, _streams, _feeds, _products
""")

# Force a fresh read by deleting all downstream caches
print("  Forcing fresh product read (deleting _products, _streams, _units caches)...")
for attr in ('_products', '_streams', '_units', '_cost_units', '_feeds'):
    try:
        delattr(integrated_sys_pellet, attr)
    except AttributeError:
        pass

print("  Checking system.products after full cache invalidation...")
try:
    prods_fresh = integrated_sys_pellet.products
    in_prods_fresh = pellet_bagged in prods_fresh
    print(f"  pellet_bagged in system.products (fresh): {in_prods_fresh}")
    print(f"  Total products (fresh): {len(prods_fresh)}")
    for s in prods_fresh:
        marker = " <<< PELLET" if s is pellet_bagged else ""
        print(f"    {s.ID}: price={s.price:.4f}, F_mass={s.F_mass:.1f} kg/hr{marker}")
except Exception as e:
    print(f"  ERROR: {e}")

# ---------------------------------------------------------------------------
# Root cause diagnosis
# ---------------------------------------------------------------------------
print()
print("=" * 70)
print("ROOT CAUSE DIAGNOSIS")
print("=" * 70)

print("""
How products/units/cost_units are built after _path is modified:

  system.units    iterates  self._path + self._facilities
  system.streams  iterates  system.units (all u._ins + u._outs)
  system.products filters   system.streams  (where s._sink is None)

Therefore: extending integrated_sys._path with pellet units IS sufficient —
  BUT ONLY if the downstream caches (_units, _streams, _products) are either:
    (i)  not yet set  (first access after the _path change), OR
    (ii) explicitly deleted via _delete_path_cache() or manual delattr.

The pellet_scenario_poplar.py approach patches _products, _units, and
_cost_units directly by set/extend — this works correctly IF those
attributes were already set (the try-block in each property returns the
cached value without recomputing).

However, there is a CRITICAL SUBTLETY:

  system.products checks _products first.
  If we patched _products to include pellet_bagged: OK.
  But if pellet_bagged has F_mass=0 AND no sink, it still counts as a product
  in terms of membership — the TEA revenue depends on pellet_bagged.price × F_mass.

  The real question is: why does MSSP not change?
  Possibilities:
    1. _products was NOT patched (the try-break in the patching loop failed).
    2. pellet_bagged.price = 0 after patching.
    3. pellet_bagged.F_mass = 0 (pellet train not simulated properly).
    4. TEA is still using the OLD system object (tea._system != integrated_sys_pellet).
""")

# Let's run the actual MSSP solve
print("  === Solving MSSP with pellet scenario ===")
SAF_density_kggal = 0.755 * 3.78541   # kg/gal
try:
    MSSP_pellet_kg  = tea_pellet.solve_price(SAF_stream)
    MSSP_pellet_gal = MSSP_pellet_kg * SAF_density_kggal
    print(f"  MSSP (baseline): ${MSSP_baseline:.4f}/gal")
    print(f"  MSSP (pellet):   ${MSSP_pellet_gal:.4f}/gal")
    print(f"  Delta MSSP:      ${MSSP_pellet_gal - MSSP_baseline:.4f}/gal")
    if abs(MSSP_pellet_gal - MSSP_baseline) < 0.001:
        print("  !! MSSP UNCHANGED — pellet revenue not reaching TEA solver")
    else:
        print("  ✓ MSSP changed — pellet revenue is being counted")
except Exception as e:
    print(f"  ERROR solving MSSP: {e}")

# Check TEA links
print()
print("  === TEA linkage check ===")
# TEA uses .system (public), not ._system
try:
    _tea_sys = tea_pellet.system
    print(f"  tea.system is integrated_sys_pellet: {_tea_sys is integrated_sys_pellet}")
    print(f"  tea.system.ID: {_tea_sys.ID}")
except AttributeError as e:
    print(f"  tea.system not accessible: {e}")
try:
    print(f"  tea.sales:  ${tea_pellet.sales/1e6:.3f} MM$/yr")
    print(f"  tea.AOC:    ${tea_pellet.AOC/1e6:.3f} MM$/yr")
    print(f"  tea.TCI:    ${tea_pellet.TCI/1e6:.3f} MM$")
except Exception as e:
    print(f"  tea metrics error: {e}")

# Check pellet revenue calculation manually
try:
    operating_hours = 8410
    plt_rev = pellet_bagged.F_mass * pellet_bagged.price * operating_hours / 1e6
    print(f"\n  Manual pellet revenue: {pellet_bagged.F_mass:.1f} kg/hr × "
          f"${pellet_bagged.price:.4f}/kg × {operating_hours} hr/yr = "
          f"${plt_rev:.3f} MM$/yr")
    print(f"  This should reduce MSSP by ~${plt_rev * 1e6 / (SAF_stream.F_mass / SAF_density_kggal * operating_hours):.4f}/gal")
except Exception as e:
    print(f"  Manual revenue calc error: {e}")

print()
print("=" * 70)
print("DIAGNOSIS COMPLETE")
print("=" * 70)
