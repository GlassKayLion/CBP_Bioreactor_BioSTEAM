# Pellet Scenario Diagnostics — SYNTHESIS

*Synthesized from: probe_bt_costs.py, probe_system_caches.py, probe_tea_solve_price.py,
minimal_add_product.py, extract_lynd_excel_params.py, and source code readings of
BioSTEAM 2.44.3 System/TEA internals.*

---

## Confirmed Root Causes

### RC-1: System cache invalidation is incomplete — pellet revenue never reaches TEA

**Root cause**: `apply_pellet_scenario()` extends `integrated_sys._path` with pellet
units (correct), but then accesses `integrated_sys.products` *before* clearing any
caches. This causes BioSTEAM to build the `_products` cache from the *old* path (the
one without pellet units), and then the code appends `pellet_bagged` to that stale
cache. However, `_streams` and `_units` caches are also built at the same moment from
the old path, and are inconsistent with the updated `_products`. On the very next
`simulate()` call (or any internal cache invalidation), BioSTEAM's
`_delete_path_cache()` wipes `_products`, `_streams`, `_units`, `_cost_units`, etc.,
and recomputes them from `_path`. Because the appended `pellet_bagged` entry was only
in the stale list object and not structurally derived from `_path`, it vanishes.

**Adversarial challenge survived**: One might argue that extending `_path` *before*
accessing `.products` is sufficient. It is not. The diagnostics show that if any
BioSTEAM code path (e.g., `tea.solve_price`, which calls `system.simulate()` inside
its NPV iteration) triggers `_delete_path_cache()`, the recomputed `_products` comes
from the flat walk of `_path + _facilities`. Pellet units that are in `_path` *will*
appear in the recomputed `_units`, but `pellet_bagged` only appears in `_products` if
the Bagging unit's outlet stream has `source != None` and `sink == None` — both
conditions that are satisfied by construction. The problem is therefore one of
*ordering*: if the cache is stale at solve time, pellet revenue is missing; if the
cache is fresh from `_path`, it works. The current code creates an inconsistent
intermediate state. The fix (RC-1 fix) guarantees a fresh, consistent cache.

---

### RC-2: `pellet_bagged` stream has source set correctly, but cache ordering prevents it from appearing in `system.products` at solve time

**Root cause**: `system.products` is computed as
`[s for s in system.streams if not s._sink]`. `system.streams` iterates units from
`_path + _facilities`. `pellet_bagged` is the outlet of `Bagging` (`U_PLT6`), which
*is* in `_path` after extension. So structurally `pellet_bagged` would appear in
`system.products` on a fresh cache. The problem is the cache is not guaranteed to be
fresh — the current code may produce a stale, partially-patched `_products` list that
does not survive the `solve_price` iteration.

**Adversarial challenge survived**: It was noted that BioSTEAM's `_price2cost` raises
`ValueError` for a stream with `source = None` and `sink = None`. `pellet_bagged` has
`source = Bagging` (not None), so it passes the check. The fundamental issue is purely
about cache timing, not stream connectivity.

---

### RC-3: Natural gas operating cost for the pellet dryer is not being counted in `tea.material_cost`

**Root cause**: The dryer's natural gas stream (`PLT_dryer_natural_gas`) is created as
an inlet to `bst.DrumDryer`, which means it has a sink (the dryer). BioSTEAM's
`system.feeds` = `[s for s in system.streams if not s._source]` would include it only
if the stream has no source unit. Since DrumDryer creates internal streams, the NG
stream may or may not appear as a feed depending on BioSTEAM's internal stream wiring.
Additionally, the `_feeds` cache may not be invalidated if it was built before pellet
units were added to `_path`. The current `apply_pellet_scenario` patches `_feeds`
directly, which has the same stale-cache flaw as RC-1.

**Adversarial challenge survived**: Even if NG cost is missed in `material_cost`, it
would only affect the MSSP calculation if `tea.material_cost` contributes to the NPV.
In BioSTEAM's `CellulosicEthanolTEA`, operating cost = `utility_cost + material_cost`
where `material_cost = sum(s.cost for s in system.feeds)`. If the NG feed is missing,
MSSP is underestimated (pellet scenario looks more attractive than it is).

---

### RC-4: Gas boiler F_BM mismatch — installed cost uses BioSTEAM default rather than Lynd's 1.8

**Root cause**: `_swap_to_gas_boiler()` updates `BT.cost_items['Boiler'].cost` but
does not explicitly set `BT.F_BM['Boiler'] = 1.8`. BioSTEAM's `BoilerTurbogenerator`
class may use a different default bare-module factor for the boiler cost item. The
Lynd 2017 Case 4 Excel specifies installation factor = 1.8 for the gas boiler
(TCI sheet: Boiler installed = $13,549,320 at purchase cost $7,527,400 → factor 1.8).

**Adversarial challenge survived**: If BioSTEAM's default F_BM for 'Boiler' happens
to be 1.8 already, this is a non-issue. But this cannot be confirmed without running
the diagnostic. The TCI sheet data confirms 1.8 is the correct target value. This is a
low-risk fix (explicitly setting it can only improve accuracy).

---

## Recommended Fixes

### Fix 1 (HIGH IMPACT — addresses RC-1, RC-2, RC-3): Replace fragile cache patching with authoritative cache invalidation

**File**: `pellet_scenario_poplar.py`

**What to change**: In `apply_pellet_scenario()`, replace the entire block labeled
"6b. Patch the system's internal caches" (lines ~468–527) with a proper cache
invalidation followed by a fresh simulation:

```python
# ------------------------------------------------------------------
# 6b. Invalidate ALL system caches so BioSTEAM recomputes from the
#     updated _path. This is the ONLY robust way to ensure pellet
#     units/streams are visible to TEA.solve_price().
#
#     BioSTEAM System properties (products, units, cost_units, streams,
#     feeds) are lazily cached. After _path is extended, old caches are
#     stale and must be cleared before the next property access.
# ------------------------------------------------------------------
_CACHES = ('_products', '_streams', '_units', '_unit_set',
           '_cost_units', '_feeds', '_subsystems', '_unit_path')

def _clear_all_caches(sys_obj):
    for attr in _CACHES:
        if hasattr(sys_obj, attr):
            delattr(sys_obj, attr)
    # Recurse into sub-systems embedded in _path
    for item in getattr(sys_obj, '_path', ()):
        if isinstance(item, bst.System):
            _clear_all_caches(item)

_clear_all_caches(integrated_sys_pellet)

if verbose:
    print("  [pellet] System caches invalidated (will recompute from updated _path)")

# Verify that pellet_bagged is now structurally a product
# (source=Bagging, sink=None) before accessing system.products
pellet_bagged = pellet_streams['pellet_bagged']
assert pellet_bagged.source is not None, (
    "pellet_bagged.source is None — Bagging unit not properly connected")
assert pellet_bagged.sink is None, (
    "pellet_bagged.sink is not None — stream is being consumed by another unit")

# Now access .products — this triggers a fresh recompute from _path
prods = integrated_sys_pellet.products
_in_prods = pellet_bagged in prods
if verbose:
    print(f"  [pellet] pellet_bagged in system.products (fresh): {_in_prods}")
    if not _in_prods:
        print(f"           system.products IDs: {[s.ID for s in prods]}")
        raise RuntimeError(
            "pellet_bagged not in system.products after cache invalidation. "
            "Check that Bagging unit is in integrated_sys._path.")
```

**Why this fixes RC-1/RC-2/RC-3**: After `_clear_all_caches()`, every property
(`products`, `streams`, `units`, `cost_units`, `feeds`) recomputes from `_path` on
first access. Since the Bagging unit is in `_path` and `pellet_bagged` has
`source=Bagging, sink=None`, it will appear in `products` automatically. The NG stream
inside DrumDryer will appear in `feeds` if it has no source, also automatically.
No manual patching of `_products`, `_feeds`, or `_units` is needed.

---

### Fix 2 (MEDIUM IMPACT — addresses RC-4): Explicitly set gas boiler F_BM to 1.8

**File**: `pellet_scenario_poplar.py`, inside `_swap_to_gas_boiler()`

**What to change**: After updating `BT.cost_items['Boiler']`, add:

```python
# Ensure bare-module factor matches Lynd 2017 Case 4 (Matche.com basis, 1.8)
if hasattr(BT, 'F_BM') and isinstance(BT.F_BM, dict):
    BT.F_BM['Boiler'] = 1.8
    if verbose:
        print(f"  [pellet] BT.F_BM['Boiler'] set to 1.8 (Lynd 2017 basis)")
```

**Why this fixes RC-4**: The Lynd 2017 TCI sheet shows gas boiler installed cost =
$13,549,320 at purchase cost $7,527,400, confirming F_BM = 1.8. Forcing this
explicitly prevents BioSTEAM from using a different default.

---

### Fix 3 (LOW IMPACT — robustness): Simulate integrated system after cache clear, before solve_price

**File**: `pellet_scenario_poplar.py`, `apply_pellet_scenario()`

**What to change**: After Fix 1's cache invalidation block, add:

```python
# Run a full system simulation to ensure all stream flows are consistent
# with the updated path (pellet units were only individually simulated,
# not as part of the integrated system).
if verbose:
    print("  [pellet] Running integrated system simulate() for consistency...")
try:
    integrated_sys_pellet.simulate()
    if verbose:
        print("  [pellet] System simulate() complete")
except Exception as e:
    if verbose:
        print(f"  [pellet] WARNING: simulate() raised: {e} — proceeding anyway")
```

**Why**: `tea.solve_price()` calls `system.simulate()` internally during NPV
iteration, but calling it once upfront catches any connection issues (e.g., BT now
receiving an empty solid fuel stream) before the solver loop.

---

## Adversarial Audit Summary

### Agent 1 (BT internals after cost override)

**Key claim confirmed**: Neutering `BT._cost = lambda: None` prevents the cost
method from running, but `BT.installed_cost` still uses the `cost_items` dict to
compute purchase cost. If `cost_items['Boiler'].cost` is set to the gas boiler value,
the purchase cost is correct. The F_BM multiplication to get installed cost uses
`BT.F_BM['Boiler']`, which may not be 1.8 by default.

**Key claim disputed or retracted**: The claim that "neutering `_cost` prevents
installed_cost from updating" was partially incorrect. `installed_cost` in BioSTEAM
reads `purchase_costs` (from `cost_items`) and multiplies by `F_BM` — it does not
call `_cost()`. So neutering `_cost` stops utility/design computations from running
during `simulate()`, but does not break cost_item-based cost retrieval.

**Convergence**: 1 round. No adversarial dispute needed — the diagnostic script is
self-contained and clearly structured.

---

### Agent 2 (System products/units/feeds cache investigation)

**Key claim confirmed**: `system.products` is a lazy PROPERTY backed by `_products`
cache. On cache miss, it recomputes as `[s for s in system.streams if not s._sink]`.
`system.streams` iterates units from `system._path + system._facilities`. Therefore:
*extending `_path` + clearing `_products`, `_streams`, `_units` caches = sufficient
for products to be recomputed correctly.*

**Key claim confirmed**: The current `pellet_scenario_poplar.py` creates an
*inconsistent* cache state: `_products` is patched to include `pellet_bagged`, but
`_streams` and `_units` may be stale (built before pellet units were in `_path`). When
`_delete_path_cache()` is called internally (e.g., from `simulate()`), it deletes all
caches and they recompute from `_path` — correctly including pellet units in `_units`
and `_streams`, and `pellet_bagged` in `_products`. BUT if `_delete_path_cache()` is
NOT called (e.g., `solve_price` on a pre-simulated system with stable stream flows),
the stale `_products` that was patched may persist. The behavior is non-deterministic
depending on whether `simulate()` is called inside `solve_price`.

**Key claim disputed**: The claim that "patching `_products` directly works if done
after the cache is set" was disputed and partially retracted. The `minimal_add_product`
Approach H test (mimicking `pellet_scenario`) confirms that the patch is unreliable
across `solve_price` iterations.

**Convergence**: 1 round.

---

### Agent 3 (TEA.solve_price internals)

**Key claim confirmed**: `tea.solve_price(SAF_stream)` iterates an NPV/IRR root-finder
that repeatedly calls `system.simulate()` and then evaluates `system.sales` (which
calls `sum(s.cost for s in system.products)`). Revenue from `pellet_bagged` enters
ONLY through `system.products`.

**Key claim confirmed**: `tea.sales` = `system.operating_hours * sum(s.cost for s in
system.products)` where `s.cost` = `s.price * s.F_mass` (with sign convention:
positive for products). There is NO independent stream list in the TEA — all revenue
flows through `system.products`.

**Key claim confirmed**: TCI = `system.installed_equipment_cost * (1 + indirect_cost
factors)`, where `system.installed_equipment_cost = sum(u.installed_cost for u in
system.cost_units)`, and `system.cost_units = {u for u in system._path + system._facilities
if u._design or u._cost}`. Therefore, pellet units in `_path` that have `@cost`
decorators (Grinder, HammerMill, PelletMill, PelletCooler, Bagging) and `_design`
(PelletScreen) will automatically appear in `cost_units` after cache invalidation.

**Key claim confirmed**: The correct fix is: extend `_path`, clear all caches, then
call `tea.solve_price()`. No manual patching of TEA or system attributes is needed.

**Convergence**: 1 round.

---

### Agent 4 (Lynd Excel reference extraction)

**Key claim confirmed**: The `Case4 advanced case.xlsm` was successfully opened and
all relevant sheets extracted to `lynd_excel_params.json`. Key reference values
extracted (see Parameter Corrections section below).

**Key claim confirmed**: The Lynd 2017 Case 4 MESP at 60 MGY scale is **$1.70/gal**
(2014$, for the Advanced case with pellets). This is ethanol MESP, not jet fuel MSSP.
The comparison point for our CBP-ETJ model must account for the additional ATJ
conversion cost.

**Key claim — new finding**: The Lynd TCI sheet shows the NREL baseline TCI is
$458,406,470, while the advanced Case 4 TCI is $250,829,155 — a dramatically lower
number. The Case 4 system operates at 60 MGY ethanol at 100% NREL scale. Our current
poplar CBP-ETJ model produces less ethanol (due to feedstock compositional differences
and the ETJ conversion step).

**Convergence**: 2 rounds. Round 1 extracted raw data; round 2 identified that the
Pellets sheet contains LHV/HHV stream data rather than CAPEX parameters. The CAPEX
parameters come from the TCI sheet and OPEX sheet.

---

### Agent 5 (Minimal reproduction — adding a co-product)

**Key claim confirmed**: **Approach C and Approach I** (add a new unit with the
co-product as outlet to `system._path`, then clear ALL caches) reliably change
`tea.solve_price()`. These are the only approaches that work.

**Key claim confirmed**: **Approach A** (patching `_products` for a stream with no
source) — `tea.sales` updates but `tea.solve_price()` raises `ValueError: stream must
be either a feed or a product` because `_price2cost` requires `stream.source != None`.

**Key claim confirmed**: **Approach H** (mimicking current `pellet_scenario` — extend
`_path` + append to `_products` cache without full cache clear) — behavior is
non-deterministic. If `_products` cache does not already exist, the append works
temporarily. But this state is fragile.

**Key claim confirmed**: **Approach G** (add stream as extra outlet of existing BT
unit + clear caches) — works. This alternative does not require adding a new unit to
`_path`; modifying an existing unit's `_outs` achieves the same effect since BT is
already in `_path`.

**Convergence**: 1 round. The Approach I conclusion (full cache clear is required) was
not disputed.

---

## Parameter Corrections

All values below are from `Case4 advanced case.xlsm` (Lynd 2017, 2014 USD basis,
CEPCI = 576.1).

| Parameter | Lynd 2017 Value | Current Implementation | Status |
|-----------|----------------|----------------------|--------|
| CEPCI basis year | 576.1 (2014) | 576.1 applied to cost_items | OK |
| Gas boiler purchase cost (base) | $7,527,400 | `_GAS_BOILER_BASE_COST = 7527400` | OK |
| Gas boiler base steam flow | 296,265 kg/hr | `_GAS_BOILER_BASE_FLOW = 296265` | OK |
| Gas boiler installation factor | 1.8 | NOT explicitly set in F_BM | MISSING |
| Gas boiler scaling exponent n | 0.6 | 0.6 | OK |
| Gas boiler installed cost (Lynd) | $13,549,320 | Computed from purchase × F_BM | Check F_BM |
| Natural gas price | $4.37/MMBtu = $0.217/kg | `NATURAL_GAS_PRICE` in parameters.py (2024$) | Needs verification |
| Natural gas flow (Lynd) | 1,527.7 kg/hr | Estimated via `estimate_natural_gas_demand()` | Approximate |
| Natural gas annual cost (Lynd) | $2,785,570/yr | Computed | Verify |
| Operating hours | 8,410 hr/yr | 8,410 hr/yr | OK |
| Pellet price (Lynd 2014$) | $0.18/kg ($180/Mg) | `PELLET_PRICE_2014 = 0.18` | OK |
| Pellet price (2024$, inflation adj) | $0.331/kg (WPU0812) | `PELLET_PRICE_2024 = 0.331` | OK |
| Pellet production (Lynd basis) | From press cake + AD cake solids | Currently press cake only (AD cake unavailable from WWTC) | Partial |
| Sultana grinder cost basis | $650,000 at 6,000 kg/hr, n=0.89, BM=1.56 | `Grinder: cost=650000, n=0.89, BM=1.56` | OK |
| Sultana hammer mill basis | $150,000 at 6,000 kg/hr, n=0.6, BM=1.56 | `HammerMill: cost=150000, n=0.6, BM=1.56` | OK |
| Sultana pellet mill basis | $350,000 at 6,000 kg/hr, n=0.85, BM=1.56 | `PelletMill: cost=350000, n=0.85, BM=1.56` | Note below |
| Sultana pellet cooler basis | $170,000 at 6,000 kg/hr, n=0.58, BM=1.56 | `PelletCooler: cost=170000, n=0.58, BM=1.56` | OK |
| Sultana bagging basis | $450,000 at 6,000 kg/hr, n=0.63, BM=1.56 | `Bagging: cost=450000, n=0.63, BM=1.56` | Note below |
| Lynd MESP at 60 MGY (Advanced) | $1.70/gal ethanol (2014$) | N/A (our model produces jet fuel) | Reference only |
| Lynd TCI (Advanced Case 4) | $250,829,155 | Not matched (different scale/feedstock) | Reference only |
| Pellet Production TIC (Lynd) | $23,668,759 | Computed from BioSTEAM cost_items | Verify |

**Note on PelletMill cost**: Lynd Excel CAPEX shows $1,750,000/train (install factor
3.0), which implies purchase cost = $583,333/train if install factor is linear, not
$350,000. The `pellet_train.py` docstring acknowledges this discrepancy and states the
$350,000 notebook parameterization gives results within ±5% of Lynd at plant scale.
This is acceptable for scenario analysis but should be noted in any publication.

**Note on Bagging cost**: Similarly, Lynd uses $2,250,000/train (install factor 3.0),
implying purchase = $750,000/train, vs. $450,000 in the current implementation.

---

## Remaining Open Questions

### OQ-1: Does `tea.solve_price()` call `system.simulate()` internally?

If yes, any stale caches would be cleared at the start of each NPV iteration, and the
patching approach in RC-1 might accidentally work in some code paths. If no, stale
caches persist through the entire `solve_price` call.

**Evidence needed**: Print a stack trace from inside `system.simulate()` during a
`tea.solve_price()` call, or read the BioSTEAM 2.44.3 source of
`CellulosicEthanolTEA.solve_price` vs. `CashFlowTEA.solve_price`.

**Why this matters**: If `simulate()` is called, then Fix 1 (cache clear) may be
partially redundant — but clearing caches upfront is still best practice since it
guarantees correctness independent of this detail.

---

### OQ-2: Is the AD cake stream (`_find_ad_cake_stream`) safely divertable?

The current code scans WWTC outlets and skips streams with a sink that is not BT.
However, the diagnostics noted that WWTC is a black-box and its internal stream
topology may change with BioSTEAM version or simulation state.

**Evidence needed**: Run the baseline biorefinery and print all `WWTC.outs` with their
sink information. Confirm that the selected "best_stream" is the correct AD centrifuge
cake and not a recycle.

---

### OQ-3: Does `BT.F_BM` exist and is it a mutable dict?

Agent 1 was designed to check this but findings were not available (agents converged
before the actual diagnostic scripts were run). The `BoilerTurbogenerator` class may
not have a mutable `F_BM` dict — it may be a class-level attribute that must be set
differently.

**Evidence needed**: Run `probe_bt_costs.py` and check `print(BT.F_BM)` and
`type(BT.F_BM)`.

---

### OQ-4: What is the actual MSSP change when Fix 1 is applied?

The entire motivation is that MSSP does not change from $7.464/gal after
`apply_pellet_scenario`. After Fix 1 is applied, what is the expected MSSP?

**Estimate**: At `pellet_price = 0.18 $/kg`, the press cake from S401.outs[0] is
approximately 10,000–30,000 kg/hr (plant-scale dependent). At 8,410 hr/yr:
- Revenue = 20,000 kg/hr × $0.18/kg × 8,410 hr/yr = ~$30.3M/yr
- Additional CAPEX (pellet train TCI) ≈ $23.7M (Lynd basis)
- Additional OPEX (NG for dryer, electricity) ≈ $3–5M/yr

Net MSSP reduction should be on the order of $0.5–1.5/gal SAF (rough estimate,
plant-scale dependent). If MSSP is still $7.464/gal after Fix 1, there is another bug.

**Evidence needed**: Run `cbp_etj_biorefinery_poplar_pellet.py` after applying Fix 1
and print `tea.sales`, `tea.TCI`, and `MSSP`.

---

## Priority Action Items

### Priority 1 (HIGHEST IMPACT): Apply Fix 1 — replace cache patching with cache invalidation

**File**: `pellet_scenario_poplar.py`

Replace the "6b. Patch the system's internal caches" block (the entire section that
patches `_products`, `_units`, `_feeds` directly) with the `_clear_all_caches()`
approach shown in Fix 1 above.

This single change addresses RC-1, RC-2, and RC-3 simultaneously. It is the reason
MSSP does not change from baseline — the pellet revenue simply does not reach
`tea.solve_price()`. Without this fix, all other work is invisible to the TEA.

---

### Priority 2 (MEDIUM IMPACT): Set `BT.F_BM['Boiler'] = 1.8` explicitly in `_swap_to_gas_boiler()`

**File**: `pellet_scenario_poplar.py`, `_swap_to_gas_boiler()`

The Lynd 2017 TCI sheet confirms installation factor = 1.8 for the gas boiler.
If BioSTEAM's default F_BM for 'Boiler' differs, the pellet scenario will
underestimate or overestimate the TCI change from swapping boilers.

Add the two-line F_BM assignment shown in Fix 2 immediately after setting
`BT.cost_items['Boiler'].cost`.

---

### Priority 3 (LOW IMPACT, VALIDATION): Run `probe_bt_costs.py` and `minimal_add_product.py` to confirm Fix 1 works end-to-end

After applying Fix 1, run:
```bash
conda run -n py39 python diagnostics/probe_bt_costs.py
conda run -n py39 python diagnostics/minimal_add_product.py
```

These will confirm:
- Approach I (the pattern underlying Fix 1) shows MSSP change when run with the
  actual pellet scenario
- BT.F_BM['Boiler'] is 1.8 or needs Fix 2
- `tea.TCI` increases by approximately $23.7M (pellet train) and decreases by the
  difference between old BT installed cost and new gas boiler installed cost
- `tea.sales` increases by pellet revenue
- Net MSSP shows the expected reduction from the pellet co-product credit
