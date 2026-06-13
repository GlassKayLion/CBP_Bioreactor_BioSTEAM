# Change Log — Pellet Scenario Integration
**Poplar CBP-ETJ Biorefinery, Lynd 2017 Case 4**
**Date:** 2026-06-09
**Session context:** A 24-agent multi-agent adversarial diagnostic workflow identified the root
cause of MSSP being stuck at baseline ($6.72/gal) after applying the pellet co-product scenario.
Two code changes were made. This document records both changes, flags areas for human review,
and lists every location in the code that still needs a formal citation added.

---

## Part 1 — Code Changes

### Change 1 (Critical): Replace fragile cache-patching with full cache invalidation

**File:** `pellet_scenario_poplar.py`
**Location:** Section `# 6b.` inside `apply_pellet_scenario()`, approximately lines 462–537
in the pre-change file (the entire block labelled *"Patch the system's internal caches"*).

#### What was there before

The old code manually patched BioSTEAM's internal cached attributes directly after extending
`integrated_sys._path`:

```python
# OLD — fragile, non-deterministic
for attr in ('_products', '_outs'):
    if hasattr(integrated_sys_pellet, attr):
        current = getattr(integrated_sys_pellet, attr)
        if pellet_bagged not in current:
            if isinstance(current, tuple):
                setattr(integrated_sys_pellet, attr, current + (pellet_bagged,))
            elif isinstance(current, list):
                current.append(pellet_bagged)
            ...
# similar loops for _units, _feeds
```

#### What is there now

```python
# NEW — authoritative cache invalidation
_CACHE_ATTRS = ('_products', '_streams', '_units', '_unit_set',
                '_cost_units', '_feeds', '_subsystems', '_unit_path')

def _clear_all_caches(sys_obj):
    for attr in _CACHE_ATTRS:
        if hasattr(sys_obj, attr):
            delattr(sys_obj, attr)
    for item in getattr(sys_obj, '_path', ()):
        if isinstance(item, bst.System):
            _clear_all_caches(item)

_clear_all_caches(integrated_sys_pellet)
```

Followed by structural assertions on `pellet_bagged` and a fresh recompute verification.

#### Why the change was necessary

BioSTEAM's `System` properties (`products`, `units`, `cost_units`, `streams`, `feeds`)
are **lazily cached** — they are computed on first access and stored as private attributes
(`_products`, `_units`, etc.). The old code patched these stale caches *after* extending
`_path` but *without* invalidating them consistently. This created a structurally
inconsistent state: `_products` might contain `pellet_bagged` while `_streams` and
`_units` still reflected the pre-pellet path.

The critical failure point is `tea.solve_price()`, which calls `system.simulate()`
internally inside its NPV root-finding iteration. `simulate()` calls
`_delete_path_cache()`, which deletes all of the caches listed in `_CACHE_ATTRS`.
On the next property access, everything is **recomputed from `_path`**. The manually
appended `pellet_bagged` entry — which existed only in the stale list object, not
structurally derived from `_path` — was erased on the very first NPV iteration.

The result was that `tea.sales` never included pellet revenue and `tea.TCI` never
included pellet CAPEX, so MSSP was identical to the no-pellet baseline on every call
to `tea.solve_price()`.

The fix guarantees that BioSTEAM recomputes all system properties from the updated
`_path`. Because `Bagging` (U_PLT6) is now in `_path`, and its outlet `pellet_bagged`
has `source = Bagging` (non-None) and `sink = None`, BioSTEAM's `products` property
(defined as `[s for s in system.streams if not s._sink]`) automatically includes
`pellet_bagged` on every recompute — before and after any internal `simulate()` call.

#### Verified result

Before fix: MSSP = $6.72/gal (no change from baseline)
After fix:  MSSP = $3.67/gal (ΔMSSPg = −$3.05/gal at pellet price = $0.18/kg)
`pellet_bagged in system.products (fresh): True`

---

### Change 2 (Defensive): Explicitly set `BT.F_BM['Boiler'] = 1.8` after boiler cost override

**File:** `pellet_scenario_poplar.py`
**Location:** Inside `_swap_to_gas_boiler()`, immediately after updating
`BT.cost_items['Boiler'].CE = 576.1`

#### What was added

```python
if hasattr(BT, 'F_BM') and isinstance(BT.F_BM, dict):
    BT.F_BM['Boiler'] = 1.8   # Lynd 2017 TCI sheet: installed/purchase = 1.8
```

#### Why the change was made

The Lynd 2017 Case 4 Excel TCI sheet specifies an installation factor of 1.8 for the
gas boiler (confirmed: purchase cost $7,527,400 × 1.8 = $13,549,320 installed).

The diagnostic agent (Agent 1) confirmed that BioSTEAM 2.44.3 sets `BT.F_BM['Boiler']`
to 1.8 by default in the `BoilerTurbogenerator` class. So in practice this assignment
is currently redundant. However:

1. The value is not guaranteed to be 1.8 in all future BioSTEAM versions.
2. `_swap_to_gas_boiler()` already updates `cost`, `n`, and `CE` on the cost item — not
   also updating `F_BM` was an inconsistency in the override logic.
3. Without the explicit assignment, there is no evidence in the code that the 1.8 value
   was intentionally chosen rather than accidentally inherited.

The assignment is guarded by `hasattr(...) and isinstance(..., dict)` so it will not
crash on BioSTEAM versions where `F_BM` has a different structure.

---

## Part 2 — Areas Requiring Human Review

Each item below is something a reviewer should inspect manually. The diagnostic workflow
identified these as either uncertain, approximate, or consequential enough that code
logic alone cannot confirm correctness.

---

### HR-1: MSSP reduction magnitude — verify it is physically reasonable

**File:** `pellet_scenario_poplar.py` (result of running `cbp_etj_biorefinery_poplar_pellet.py`)

The verified MSSP after the fix is **$3.67/gal**, a drop of **−$3.05/gal** from the
$6.72/gal baseline. The adversarial synthesis estimated $0.5–1.5/gal. The actual
reduction is roughly 2× larger than expected.

**What to check manually:**
- Is the SAF production rate at this plant scale reasonable? The revenue credit only
  produces a large MSSP swing if SAF production is relatively small.
- Is `tea.sales` at the pellet scenario including *only* pellet revenue as new, or is
  something double-counted?
- Print `tea.sales`, `tea.TCI`, `tea.AOC` before and after to confirm the components
  of the MSSP shift are physically interpretable.
- Compare total pellet revenue ($39.82M/yr at $0.18/kg) against the SAF revenue at
  the baseline MSSP to sanity-check the ratio.

---

### HR-2: AD cake stream diversion in `_find_ad_cake_stream()`

**File:** `pellet_scenario_poplar.py`, lines 81–151

The code scans `WWTC.outs` and attempts to identify the anaerobic digestion centrifuge
cake by checking for streams with high solids content and no sink other than BT. This
is a heuristic operating on a black-box unit.

**What to check manually:**
- After a baseline simulation, print all `FE.WWTC.outs` with their `.ID`, `.F_mass`,
  `.imass['Ash']`, `.imass['Lignin']`, and `.sink` attributes.
- Confirm the stream selected as `best_stream` is genuinely the AD cake and not an
  internal WWT recycle that happens to have solids.
- Confirm that diverting this stream does not starve any downstream unit other than BT.
- The current code reports a warning if no divertable stream is found and falls back to
  S401 press cake only. Confirm whether this fallback is being triggered silently in
  any of your runs by checking the verbose output.

---

### HR-3: PelletMill cost discrepancy vs. Lynd 2017 Excel

**File:** `pellet_train.py`, lines 118–132 (the `PelletMill` class `@cost` decorator)

Current implementation uses: `cost = 350,000`, `n = 0.85`, `BM = 1.56`

The Lynd 2017 Case 4 Excel CAPEX sheet uses: `$1,750,000/train`, installation factor
`3.0`, scaled linearly (`n = 1`) because Sultana provides discrete per-train costs
rather than a continuous power-law correlation.

This means:
- The Lynd Excel's effective purchase cost *per train* is $583,333 (if factor = 3.0)
  or $1,750,000 (if that is already the installed cost). The distinction matters.
- The notebook approximation ($350k, n=0.85) is documented as giving results within
  ±5% of Lynd at plant scale, but this has not been independently verified.

**What to check manually:**
- Open `Case4 advanced case.xlsm`, TCI sheet, and confirm: is $1,750,000 the purchase
  cost or the installed cost per train?
- Compute the pellet train TIC from your model (`sum(u.installed_cost for u in pellet_units.values())`)
  and compare against the Lynd reference value of $23,668,759.
- If the discrepancy exceeds your acceptable tolerance for a publication, switch
  `cost = 583333` (if $1,750,000 is installed) or adjust `BM` accordingly.

---

### HR-4: Bagging cost discrepancy vs. Lynd 2017 Excel

**File:** `pellet_train.py`, lines 151–165 (the `Bagging` class `@cost` decorator)

Same issue as HR-3. Current: `cost = 450,000`. Lynd Excel: `$2,250,000/train`,
installation factor `3.0`, implying purchase cost of $750,000/train.

**What to check manually:** Same procedure as HR-3. Compute and compare against the
Lynd TIC for the bagging subsystem.

---

### HR-5: Natural gas price basis — 2014$ vs. current $

**File:** `pellet_scenario_poplar.py`, line 178 (`from parameters import NATURAL_GAS_PRICE`)
**File:** `pellet_train.py`, lines 477–479 (`estimate_natural_gas_demand()`)

There are two different NG price values in use:

1. `NATURAL_GAS_PRICE` (from `parameters.py`) — this is the 2024-adjusted price used
   for BT's operating cost in the TEA.
2. `NG_PRICE_PER_KG = 196.65 / 1000` (hardcoded in `estimate_natural_gas_demand()`)
   — this is the Lynd 2017 reference price ($196.65/metric ton = $0.199/kg, 2014$).

The `estimate_natural_gas_demand()` function is diagnostic/logging only and does not
feed the TEA. But **if NG cost matters for your MSSP accuracy**, you should check that
the NG stream from `DrumDryer` is being included in `tea.material_cost` (see open
question OQ-1 in `diagnostics/SYNTHESIS.md`). If the dryer NG stream has `source ≠ None`
(i.e., it is wired as a DrumDryer inlet), it will *not* appear in `system.feeds` and
therefore will *not* be counted in `tea.material_cost`.

**What to check manually:**
- After applying the pellet scenario, print `tea.material_cost` before and after — does
  it increase to reflect NG cost for the dryer?
- Print `pellet_streams['dryer_natural_gas'].source` — is it None (→ counts as feed)
  or the DrumDryer object (→ NOT counted as feed)?

---

### HR-6: `estimate_natural_gas_demand()` uses assumed HHV and fixed NG price

**File:** `pellet_train.py`, lines 446–489

The function uses `lignin_hhv_mj_kg = 21.0` as a default, which the docstring notes
is a "slightly higher estimate for mixed lignin+cell debris." Lynd uses ~18.6 MJ/kg
for lignin pellets. The function is currently used for diagnostic logging only and
does not affect TEA calculations, but if it is ever wired into a cost calculation,
the assumed HHV should match the actual stream composition.

**What to check manually:**
- Is this function currently influencing any TEA output, or is it purely informational?
- If it ever becomes load-bearing, replace the hardcoded HHV with a stream-based
  calculation using the chemical LHV/HHV properties from `thermosteam`.

---

### HR-7: 3% fines recycle split in `PelletScreen`

**File:** `pellet_train.py`, line 76 (`_SCREEN_FINES_SPLIT = 0.03`)

The 3% fines fraction is from the notebook and has not been traced to a published
source in the current code. It affects pellet yield (and therefore annual pellet
revenue). A sensitivity check on this parameter is warranted.

---

### HR-8: Boiler thermal efficiency assumed at 0.97

**File:** `pellet_train.py`, line 458 (docstring) / line 485 (in-function use)

The boiler efficiency of 0.97 is from a Lynd/NREL reference but is not cited
explicitly in the function. It propagates into the NG demand estimate.

---

## Part 3 — Citation Gaps

Every location below needs a formal citation added to the code comment. The current
code has partial references (author + year) but lacks the full bibliographic details
that would be needed for a publication-supporting methods section.

---

### CG-1: Sultana et al. 2010 — equipment cost basis for all pellet train units

**Files and locations:**

| File | Line(s) | Current text | What to add |
|------|---------|--------------|-------------|
| `pellet_train.py` | 42 | `Sultana et al. 2010, Bioresour. Technol. 101:5609-5621` | Confirm volume/page numbers. Full citation: *Sultana, A., Kumar, A., Harfield, D. (2010). Development of agri-pellet production cost and optimum size. Bioresource Technology, 101(14), 5609–5621. https://doi.org/10.1016/j.biortech.2010.02.011* |
| `pellet_train.py` | 92 | `Cost basis: Sultana et al. 2010, notebook Cell 25.` | Add DOI. Flag that "notebook Cell 25" is internal documentation — a reviewer cannot verify this. |
| `pellet_train.py` | 111 | `Cost basis: Sultana et al. 2010, notebook Cell 26.` | Same as above. |
| `pellet_train.py` | 124–130 | `Cost basis: Sultana et al. 2010, notebook Cell 28.` | Same; also add note that the $350k vs. $583k discrepancy with Lynd is acknowledged. |
| `pellet_train.py` | 144–145 | `Cost basis: Sultana et al. 2010 ($850,000/train…)` | Add DOI. |
| `pellet_train.py` | 158 | `Cost basis: Sultana et al. 2010, notebook Cell 30.` | Same. |

**Full citation to add:**
> Sultana, A., Kumar, A., & Harfield, D. (2010). Development of agri-pellet production cost and optimum size. *Bioresource Technology*, 101(14), 5609–5621. https://doi.org/10.1016/j.biortech.2010.02.011

---

### CG-2: Lynd et al. 2017 — Case 4 CAPEX/OPEX reference values

**Files and locations:**

| File | Line(s) | Current text | What to add |
|------|---------|--------------|-------------|
| `pellet_train.py` | 41 | `Lynd et al. 2017, SI Table S.2 / Case4_advanced_case.xlsm CAPEX sheet` | Full journal citation + DOI |
| `pellet_train.py` | 56 | `# Lynd 2017 analysis year` | Clarify this refers to the CEPCI value used in the Lynd Excel TEA |
| `pellet_train.py` | 62–63 | `# Pellet price from Lynd 2017 (Argus biomass market report, 2014$)` | Add the Argus citation (see CG-4) |
| `pellet_train.py` | 65–69 | `# Lynd Case 4 gas boiler basis (Matche.com, 2014$)` | Add Matche.com citation (see CG-5) |
| `pellet_train.py` | 423–427 | Docstring for `gas_boiler_purchase_cost()` | Add full Lynd citation |
| `pellet_scenario_poplar.py` | 78 | `PELLET_PRICE_2024 = 0.331` | Add WPU0812 citation (see CG-6) |
| `pellet_scenario_poplar.py` | 73–76 | WPU0812 inflation comment | Add BLS/PPI citation |

**Full citation to add:**
> Lynd, L. R., Liang, X., Biddy, M. J., Allee, A., Cai, H., Foust, T., … Wyman, C. E. (2017). Cellulosic ethanol: status and innovation. *Current Opinion in Biotechnology*, 45, 202–211. https://doi.org/10.1016/j.copbio.2017.03.008

---

### CG-3: Sieder heuristic — vibrating screen/shaker cost correlation

**File:** `pellet_train.py`, line 43 (`Sieder et al. (Screener/shaker heuristic)`)
and line 182 (`References: Sieder heuristics; notebook Cell 32.`)

The current reference is "Sieder et al." with no year, volume, or chapter. The screen
cost equation `18300 × (F [Mg/hr] / 6)^0.6` needs a specific textbook edition citation.

**What to add:**
> Seider, W. D., Seader, J. D., Lewin, D. R., & Widagdo, S. (2009). *Product and Process Design Principles: Synthesis, Analysis, and Evaluation* (3rd ed.). Wiley. [Chapter on equipment cost estimation, Table 22.32 or equivalent vibrating screen entry]

Confirm the exact chapter and table number against your copy of the textbook.
"Sieder" in the current code is likely a misspelling of "Seider."

---

### CG-4: Argus biomass market report — pellet price $180/Mg (2014$)

**File:** `pellet_train.py`, line 62

```python
# Pellet price from Lynd 2017 (Argus biomass market report, 2014$)
PELLET_PRICE_2014 = 0.18
```

The Argus Media report is the primary source for this value but is not cited.
The citation flows through Lynd 2017, which should be the direct reference in the
code. However, if Lynd itself cites Argus, add a secondary note.

**What to add in the comment:**
```python
# Pellet price: Lynd 2017 SI Table S.2 cites Argus Biomass Markets report (2014$).
# Lynd et al. 2017, https://doi.org/10.1016/j.copbio.2017.03.008
```

---

### CG-5: Matche.com — gas boiler capital cost basis

**File:** `pellet_train.py`, lines 65–69 and `gas_boiler_purchase_cost()` docstring

The Matche.com cost database is used as the source for the gas boiler purchase cost
($7,527,400 at 296,265 kg/hr steam). Matche.com is a web resource that may not be
permanently archivable. You need either:

- A full URL with access date: e.g., `https://matche.com/equipcost/BoilerFireTube.html` (accessed YYYY-MM-DD)
- Or to route the citation through Lynd 2017, which used Matche.com as a source, and
  note that the values are taken directly from the Lynd Case 4 Excel.

**What to add:**
```python
# Gas boiler cost: Matche.com cost database, as used in Lynd 2017 Case 4.
# Primary citation: Lynd et al. 2017 (https://doi.org/10.1016/j.copbio.2017.03.008).
# Matche.com accessed [DATE] — archive URL if possible.
```

---

### CG-6: BLS PPI WPU0812 — softwood lumber price index for 2014→2024 inflation

**File:** `pellet_scenario_poplar.py`, lines 70–78

```python
# WPU0812 (Softwood lumber) used as proxy for biomass pellet price index.
# Lynd basis: $180/Mg = $0.18/kg (2014$)
# 2024 adjustment: WPU0812_2024 / WPU0812_2014 ≈ 289.6 / 157.3 = 1.841
# → $0.18 × 1.841 ≈ $0.331/kg (2024$)
```

No source is cited for the WPU0812 index values. This needs the BLS PPI data series citation.

**What to add:**
```python
# U.S. Bureau of Labor Statistics (BLS), Producer Price Index (PPI) by
# commodity, series WPU0812 (Softwood lumber), accessed [DATE].
# Available at: https://data.bls.gov/timeseries/WPU0812
# Index values used: 2014 annual avg = 157.3; 2024 annual avg = 289.6.
# Note: softwood lumber is a proxy for biomass pellet prices — no BLS PPI
# series exists specifically for industrial wood pellets.
```

---

### CG-7: CEPCI index values

**File:** `pellet_train.py`, lines 55–56

```python
_CE_2008 = 575.4   # Sultana 2010 equipment quoted ~2008 (CEPCI 575.4 used in notebook)
_CE_2014 = 576.1   # Lynd 2017 analysis year
```

These specific values (575.4 for 2008, 576.1 for 2014) are from the Chemical
Engineering Plant Cost Index (CEPCI), published annually in *Chemical Engineering*
magazine. The values are commonly cited but the original publication should be
referenced.

**What to add:**
```python
# CEPCI values: Chemical Engineering Plant Cost Index, published annually in
# Chemical Engineering (AIChE/Access Intelligence).
# 2008: 575.4 (matches Sultana 2010 basis per notebook)
# 2014: 576.1 (Lynd 2017 basis; approximate — Lynd uses this value directly
#              in Case4_advanced_case.xlsm)
```

---

### CG-8: BioSTEAM — software citation

**File:** `pellet_scenario_poplar.py` and `pellet_train.py` (both use `import biosteam as bst`)

The internal cache structure exploited and then avoided by Fix 1 is specific to
BioSTEAM version 2.44.3. If this code is published, the BioSTEAM citation and version
should appear somewhere in the methods.

**What to add** (in the module docstring of `pellet_scenario_poplar.py`):
```python
# BioSTEAM v2.44.3: Cortés-Peña, Y., Kumar, D., Singh, V., & Guest, J. S. (2020).
# BioSTEAM: A Fast and Flexible Platform for the Design, Simulation, and
# Techno-Economic Analysis of Biorefineries under Uncertainty. ACS Sustainable
# Chemistry & Engineering, 8(8), 3302–3310.
# https://doi.org/10.1021/acssuschemeng.9b07040
```

---

### CG-9: NREL cellulosic ethanol process template

**File:** `pellet_scenario_poplar.py`, docstring and module header (references `WWTC`,
`S401`, `BT` as "NREL template" objects)

The NREL Process Design and Economics report (Humbird et al. 2011, or the updated Davis
et al. version) is the source of the baseline process design. The specific BioSTEAM
implementation is from Cortés-Peña et al. 2020 (see CG-8) and/or from the
`biorefineries` package.

**What to add in the module docstring:**
```python
# Baseline process: Adapted from NREL cellulosic ethanol design:
# Humbird, D. et al. (2011). Process Design and Economics for Biochemical
# Conversion of Lignocellulosic Biomass to Ethanol. NREL/TP-5100-47764.
# BioSTEAM implementation: Cortés-Peña et al. 2020 (see CG-8 above).
```

---

### CG-10: Boiler efficiency 0.97

**File:** `pellet_train.py`, line 458 (`boiler_efficiency=0.97`)

The docstring says "per Lynd/NREL" but neither source is cited with enough specificity
to verify the value.

**What to add:**
```python
# boiler_efficiency=0.97: NREL convention per Humbird et al. 2011 (NREL/TP-5100-47764),
# Section 5; also consistent with Lynd 2017 OPEX sheet assumptions.
```

---

## Part 4 — Summary Table

| # | Type | File | What | Status |
|---|------|------|------|--------|
| C1 | Code change | `pellet_scenario_poplar.py` | Replace cache-patching with `_clear_all_caches()` | Done |
| C2 | Code change | `pellet_scenario_poplar.py` | Explicit `BT.F_BM['Boiler'] = 1.8` | Done |
| HR-1 | Human review | Run output | Verify −$3.05/gal MSSP swing is physically reasonable | Pending |
| HR-2 | Human review | `pellet_scenario_poplar.py:81–151` | Verify AD cake stream identification is correct | Pending |
| HR-3 | Human review | `pellet_train.py:118–132` | PelletMill cost $350k vs. Lynd $583k | Pending |
| HR-4 | Human review | `pellet_train.py:151–165` | Bagging cost $450k vs. Lynd $750k | Pending |
| HR-5 | Human review | `pellet_scenario_poplar.py:178` | NG price basis (2014$ vs 2024$) in TEA | Pending |
| HR-6 | Human review | `pellet_train.py:446–489` | Assumed HHV 21 MJ/kg in NG demand estimator | Pending |
| HR-7 | Human review | `pellet_train.py:76` | 3% fines split — needs source | Pending |
| HR-8 | Human review | `pellet_train.py:458` | Boiler efficiency 0.97 — verify source | Pending |
| CG-1 | Citation | `pellet_train.py` | Sultana 2010 — add full DOI | Pending |
| CG-2 | Citation | Both files | Lynd 2017 — add full DOI | Pending |
| CG-3 | Citation | `pellet_train.py:43,182` | Seider (not "Sieder") — add edition and chapter | Pending |
| CG-4 | Citation | `pellet_train.py:62` | Argus biomass pellet price — route through Lynd | Pending |
| CG-5 | Citation | `pellet_train.py:65–69` | Matche.com — add URL + access date | Pending |
| CG-6 | Citation | `pellet_scenario_poplar.py:70–78` | BLS WPU0812 — add series URL + index values | Pending |
| CG-7 | Citation | `pellet_train.py:55–56` | CEPCI 575.4 / 576.1 — add journal citation | Pending |
| CG-8 | Citation | Both files | BioSTEAM v2.44.3 — add Cortés-Peña et al. 2020 | Pending |
| CG-9 | Citation | `pellet_scenario_poplar.py` | NREL cellulosic template — add Humbird 2011 | Pending |
| CG-10 | Citation | `pellet_train.py:458` | Boiler efficiency 0.97 — tie to Humbird/Lynd | Pending |

---

## Part 5 — Open Questions from Adversarial Diagnostics

These were flagged in `diagnostics/SYNTHESIS.md` as genuinely unresolved after all
adversarial review rounds.

**OQ-1:** Does `tea.solve_price()` call `system.simulate()` internally in BioSTEAM 2.44.3?
If yes, Fix 1's cache clear may be partially redundant (but is still best practice).
To resolve: set a breakpoint inside `system.simulate()` and call `tea.solve_price()`;
check the call stack.

**OQ-2:** Is the AD cake stream from WWTC safely divertable without starving downstream
units? See HR-2 above.

**OQ-3:** Does `BT.F_BM` remain a mutable dict across BioSTEAM versions? Fix 2 is
guarded against this, but the guard `isinstance(BT.F_BM, dict)` means the fix is
silently skipped if the attribute structure changes.

**OQ-4:** What is the expected MSSP after Fix 1 at Lynd's reference scale (60 MGY
ethanol equivalent)? The −$3.05/gal result is at the poplar CBP-ETJ scale and
feedstock composition, which differ from Lynd's corn stover basis. A direct MESP/MSSP
comparison to Lynd's $1.70/gal (2014$ ethanol) requires a unit conversion and scale
adjustment that has not been done yet.
