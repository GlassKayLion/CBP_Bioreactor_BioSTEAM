# NOTICE Fixes Brief
> Summarises all changes applied in response to `docs/briefs/NOTICE.md`.
> Items follow the same numbering and severity order as the source document.
> Date applied: 2026-05-21

---

## Issue 1 — `etj_waste_gases` silent disconnect (Critical)
**Files changed:** `cbp_etj_biorefinery_43.py`, `cbp_etj_biorefinery_cornstover_inflation_adjusted.py`, `cbp_etj_biorefinery.py`

Replaced the 2-tier lookup + silent pass with a **3-tier lookup followed by a hard `RuntimeError`**.

| Tier | Method | Rationale |
|---|---|---|
| 1 | `FE.stream.search('etj_waste_gases')` | Primary — works whenever ETJ and CBP share the same flowsheet |
| 2 | `FE.unit.S203.outs[1]` | Structural — S203 is always `psa_splitter` per `etj_no_facilities.py:176` |
| 3 | Scan `etj_sys.outs` for IDs containing `'waste'` or `'gas'` | Pattern fallback |

If all three tiers fail, a `RuntimeError` halts the run with a message identifying the most likely
root cause (ETJ and CBP systems registered on different flowsheets). Previously the run continued
silently with `FE.BT.ins[1]` disconnected, corrupting utility costs and MSSP.

---

## Issue 2 — `auxiliary_unit_names` string not tuple (High)
**File changed:** `cbp_reactor.py`

Removed the line:
```python
auxiliary_unit_names = ('disc_mill')
```

**Option A** from the NOTICE was applied: the `self.auxiliary("disc_mill", Disc_Mill_Lynd, ...)`
call inside `_init` is the sole registration path for the disc mill. The `@cost` decorator on
`Consolidated_Bioprocessing_Units` is the sole costing path. The inert string-as-tuple line was
doing nothing (Python iterates it character by character, finding no unit match); activating it
while the decorator was still present would have double-counted disc mill TCI.

---

## Issue 3 — `Disc_Mill_Lynd._run` drops non-liquid phases (High)
**Files changed:** `cbp_reactor.py`, new `test_cbp_reactor.py`

Added a mass conservation assertion at the end of `Disc_Mill_Lynd._run`:
```python
mass_in  = self.ins[0].F_mass
mass_out = sum(s.F_mass for s in self.outs)
assert abs(mass_in - mass_out) < 1e-3, (
    f"Disc_Mill_Lynd mass not conserved: in={mass_in:.2f} kg/hr, "
    f"out={mass_out:.2f} kg/hr. Check feed phase representation."
)
```

The assertion **intentionally fails** on any multi-phase feed because the current `_run` only
forwards `ins[0]['l']` (liquid phase) to `outs[0]`; solid and vapour phases are silently dropped.
The assertion and the accompanying test in `test_cbp_reactor.py` (`test_disc_mill_mass_conservation`)
mark this as a known failure and provide the test scaffold. Fixing the phase-forwarding logic in
`_run` is the required next step to make the test pass.

---

## Issue 4 — `solve_price` hidden mutation (Medium)
**Files changed:** `cbp_etj_biorefinery_43.py`, `cbp_etj_biorefinery_cornstover_inflation_adjusted.py`, `cbp_etj_biorefinery.py`

Added `SAF_stream.price = MSSP_kg` as an explicit assignment immediately after
`tea.solve_price(SAF_stream)`, with an inline comment:
```python
MSSP_kg  = tea.solve_price(SAF_stream)
SAF_stream.price = MSSP_kg  # explicit: solve_price mutates stream price; must precede solve_IRR()
MSSP_gal = MSSP_kg * SAF_density_kggal
```

The mutation was always occurring as a `solve_price` side effect. Making it explicit at every
call site eliminates the hidden dependency and clarifies why `SAF_stream.price` must be set
before any subsequent `solve_IRR()` call.

---

## Issue 5 — `num_levels` docstring mismatch (Medium)
**File changed:** `gsa_saf.py`

Replaced:
```python
# Draw Morris samples (num_levels=4 is SALib default; reduces extreme bounds)
```
With:
```python
# Draw Morris samples (num_levels=6; higher than SALib default of 4 — better coverage of
# nonlinear regions in the biochemical/economic response surface.
# Do not reduce to 4 without re-validating sensitivity rankings.)
```

The code correctly used `num_levels=6`; only the comment was wrong. The updated comment
explains the rationale and warns against reducing the value.

---

## Issue 6 — `cbp_etj_biorefinery_43_brief.md` cornstover price error (Medium)
**File changed:** `docs/briefs/cbp_etj_biorefinery_43_brief.md`

Three targeted corrections were applied:

1. **Parameters table** — `cornstover_price` default corrected from `70/907.15` (raw 2022$) to
   `70/907.15 * 345.735/366.724` (2022$ inflated to 2024$ via WPU0613), reflecting what
   `Build_Flowsheet()` actually sets.

2. **Execution flow step 12** — updated to describe the new 3-tier lookup + `RuntimeError`
   (aligned with the Issue 1 fix above).

3. **Non-obvious behaviour** — replaced the incorrect claim that `_43` uses "raw 2022 USD with
   no correction at all" with the corrected mechanism: `_43` retains the WPU0613-adjusted 2024$
   price; the IA sibling applies a corn-specific WPU012202 correction (factor ~0.5949) that gives
   a *lower* price. **`_43` therefore has the higher feedstock cost at runtime** (~1.58× the IA
   value), not the lower one as the brief previously stated.

4. **Edge case item 8** — updated to describe the `RuntimeError` behaviour replacing the former
   silent pass on stream lookup failure.

---

## Issue 7 — Morris trajectory retention warning (Low)
**File changed:** `gsa_saf.py`

Added a `Warning` section to the `Run_Morris_SAF` docstring documenting trajectory retention
degradation:

```
Warning
-------
Trajectory retention degrades rapidly with per-sample failure rate.
Each Morris trajectory block contains k+1 samples (where k = number of parameters).
A block is discarded if any single sample fails (NaN). Expected retention:

    P(retention) = (1 - p)^(k+1)

where p is the per-sample failure rate. At k=30 and p=0.05, retention is ~20%.
Retention drops below 50% at p ≈ 2.2%. Always check NaN counts before
interpreting sensitivity rankings. Recommended: num_iterations ≥ 100 for k > 20.
```

---

## Issue 8 — Triple import of `bst` and `tmo` (Low)
**File changed:** `cbp_reactor.py`

Removed the two duplicate `import biosteam as bst` lines and the duplicate
`import thermosteam as tmo` line. Only the first occurrence of each is retained.

Before:
```python
import biosteam as bst
import matplotlib as mpl
import biosteam as bst        # duplicate
import thermosteam as tmo
from biosteam import stream_kwargs
import pandas as pd
import biosteam as bst        # duplicate
import thermosteam as tmo     # duplicate
```

After:
```python
import biosteam as bst
import matplotlib as mpl
import thermosteam as tmo
from biosteam import stream_kwargs
import pandas as pd
```

---

## Issue 9 — Operating temperature docstring discrepancy (Low)
**File changed:** `cbp_reactor.py`

Updated the `Consolidated_Bioprocessing` class docstring from:
```
Temp      Operating temperature [K] (55°C); Lynd et al[1], Table S.2
```
to:
```
Temp      Operating temperature [K] (60°C); Balch et al. 2017
```

The code value `Temp = 60 + 273.15` and its inline cite (Balch et al. 2017) were already
correct. Only the docstring description was wrong. No code value was changed.
