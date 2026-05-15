# NOTICE.md
### Flagged issues for Claude Code to action
> Generated during codebase review session. Each item describes a specific
> code change, defensive addition, or documentation correction to be made.
> Items are ordered by severity.

---

## 1. HARD STOP — `etj_waste_gases` silent disconnect
**File:** `cbp_etj_biorefinery_43.py` and `cbp_etj_biorefinery_cornstover_inflation_adjusted.py`
**Severity:** Critical — silent energy balance corruption, inflated MSSP

**Current behaviour:** If `FE.stream.search('etj_waste_gases')` returns `None` AND the
`etj_sys.outs` fallback (scanning for stream IDs containing `'waste'` or `'gas'`) also fails,
`FE.BT.ins[1]` is left disconnected with no exception and no warning. The run continues
with a broken energy balance.

**Required change:** Replace the silent failure with a hard `RuntimeError`:

```python
raise RuntimeError(
    "etj_waste_gases stream could not be located in the flowsheet or etj_sys.outs. "
    "FE.BT.ins[1] is disconnected — energy balance is invalid. "
    "Check that create_etj_system_no_facilities produced a waste gas outlet."
)
```

Do not demote to a warning. A disconnected combustion inlet silently corrupts utility
costs and MSSP. The run must not continue.

---

## 2. BUG — `auxiliary_unit_names` string not tuple
**File:** `cbp_reactor.py`, class `Consolidated_Bioprocessing`
**Severity:** High — fragile, will cause double-accounting if naively "fixed"

**Current code:**
```python
auxiliary_unit_names = ('disc_mill')
```

**Problem:** `('disc_mill')` is a string, not a tuple. Python iterates it character by
character. BioSTEAM's auxiliary registration finds no character match and silently does
nothing. The auxiliary path is currently inert.

**Required change:** Before fixing the tuple syntax, decide on a single source of truth
for disc mill costing:

- **Option A (recommended):** Remove the `auxiliary_unit_names` line entirely and rely
  solely on the `@cost` decorator on `Consolidated_Bioprocessing_Units`. The decorator
  already exposes "Disc Mill" as a named cost line item via `self._decorated_cost()`.
- **Option B:** Remove the `@cost` decorator from `Consolidated_Bioprocessing_Units`
  and fix the tuple to `('disc_mill',)` to activate the auxiliary path.

**Do not** fix the tuple without also removing the decorator — doing so activates both
paths simultaneously and double-counts the disc mill in TCI.

---

## 3. BUG — `Disc_Mill_Lynd._run` drops non-liquid phases silently
**File:** `cbp_reactor.py`, class `Disc_Mill_Lynd`, method `_run`
**Severity:** High — silent mass loss on any non-standard feed

**Current code:** `_run` forwards only `ins[0]['l']` (liquid phase) to `outs[0]`.
Solid and vapour phases are silently dropped.

**Required change 1:** Add a mass conservation assertion at the end of `_run`:

```python
mass_in = self.ins[0].F_mass
mass_out = sum(s.F_mass for s in self.outs)
assert abs(mass_in - mass_out) < 1e-3, (
    f"Disc_Mill_Lynd mass not conserved: in={mass_in:.2f} kg/hr, "
    f"out={mass_out:.2f} kg/hr. Check feed phase representation."
)
```

**Required change 2:** Add a unit test with an explicit multi-phase feed:

```python
def test_disc_mill_mass_conservation():
    feed = bst.Stream('test_feed',
        Cellulose=1000,  # solid
        Water=500,       # liquid
        CO2=10,          # gas
        units='kg/hr'
    )
    mill = Disc_Mill_Lynd('test_mill', ins=feed)
    mill.simulate()
    mass_in  = feed.F_mass
    mass_out = sum(s.F_mass for s in mill.outs)
    assert abs(mass_in - mass_out) < 1e-6, (
        f"Mass not conserved: in={mass_in:.2f}, out={mass_out:.2f}"
    )
```

Note: this test currently fails and should be fixed alongside the assertion.

---

## 4. DESIGN SMELL — `solve_price` hidden mutation
**File:** `cbp_etj_biorefinery_43.py` and `cbp_etj_biorefinery_cornstover_inflation_adjusted.py`
**Severity:** Medium — not a bug in current code, but a trap for future developers

**Problem:** `tea.solve_price(SAF_stream)` mutates `SAF_stream.price` as a hidden side
effect. This is not obvious at the call site and is the root cause of the metric-ordering
constraint in `gsa_saf.py`.

**Required change:** Make the mutation explicit at every call site. Replace:

```python
MSSP_gal = tea.solve_price(SAF_stream) * SAF_density_kggal
```

With:

```python
MSSP_kg = tea.solve_price(SAF_stream)
SAF_stream.price = MSSP_kg  # explicit: solve_price mutates stream price
MSSP_gal = MSSP_kg * SAF_density_kggal
```

Add an inline comment wherever `solve_price` is called explaining the side effect and
why `SAF_stream.price` must be re-set before any subsequent `solve_IRR()` call.

---

## 5. DOCUMENTATION — `num_levels` docstring mismatch
**File:** `gsa_saf.py`, function `Run_Morris_SAF`
**Severity:** Medium — incorrect documentation, correct code

**Problem:** The docstring states `num_levels=4` but the code uses `num_levels=6`.
The code value (`6`) is correct for this model — higher levels give better coverage
of nonlinear regions in the biochemical conversion + economic parameter space.

**Required change:** Update the docstring to state `num_levels=6` and add an explanation:

```
num_levels=6 is used (not 4 as previously documented). Higher grid resolution
better captures nonlinearities in the coupled biochemical/economic response
surface. Do not reduce to 4 without re-validating sensitivity rankings.
```

---

## 6. DOCUMENTATION — `cbp_etj_biorefinery_43_brief.md` cornstover price error
**File:** `cbp_etj_biorefinery_43_brief.md`
**Severity:** Medium — incorrect brief, correct code

**Problem:** The brief states `_43` uses "raw 2022$ with no inflation correction."
This is wrong. `Build_Flowsheet()` sets:

```python
FE.stream["cornstover"].price = 70/907.15 * 345.735/366.724  # WPU0613 2022→2024
```

`_43` leaves this WPU0613-adjusted 2024$ price in place. The inflation-adjusted sibling
overrides it with the corn-specific WPU012202 series (factor ~0.5949), which gives a
*lower* price. So `_43` has the **higher** feedstock cost at runtime (~1.58× the IA value).

**Required change:** Update the brief's parameters table and non-obvious behaviour
section to reflect the corrected mechanism. A corrected version of the brief is available
at `Output/cbp_etj_biorefinery_43_brief_corrected.md`.

---

## 7. DOCUMENTATION — Morris trajectory retention warning
**File:** `gsa_saf.py`, function `Run_Morris_SAF` docstring
**Severity:** Low — documentation addition, no code change required

**Required change:** Add the following warning to the `Run_Morris_SAF` docstring:

```
Warning: trajectory retention degrades rapidly with per-sample failure rate.
Each Morris trajectory block contains k+1 samples (where k = number of parameters).
A block is discarded if any single sample fails (NaN). Expected retention:

    P(retention) = (1 - p)^(k+1)

where p is the per-sample failure rate. At k=30 and p=0.05, retention is ~20%.
Retention drops below 50% at p ≈ 2.2%. Always check NaN counts before
interpreting sensitivity rankings. Recommended: num_iterations ≥ 100 for k > 20.
```

---

## 8. CODE QUALITY — Triple import of `bst` and `tmo`
**File:** `cbp_reactor.py`
**Severity:** Low — harmless, but reads as careless

**Required change:** Remove duplicate `import biosteam as bst` and
`import thermosteam as tmo` statements. Keep only the first occurrence of each.

---

## 9. DOCUMENTATION — Operating temperature docstring discrepancy
**File:** `cbp_reactor.py`, class `Consolidated_Bioprocessing`
**Severity:** Low — scientific discrepancy, needs deliberate resolution

**Problem:** `Temp = 60 + 273.15` (333.15 K, citing Balch 2017) but the docstring
states 55°C (328.15 K, consistent with Lynd 2017 Table S.2).

**Required change:** Confirm which temperature is scientifically correct for
*C. thermocellum* CBP in this model, then either:
- Update `Temp` to `55 + 273.15` and cite Lynd 2017, or
- Update the docstring to 60°C and cite Balch 2017

Do not leave both values in conflict — this is a factual scientific discrepancy,
not a stylistic one.
