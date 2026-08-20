# Brief — `gsa_saf.py`

> Location: `CBP_Biorefinery/gsa_saf.py`

---

## 1. Purpose and rationale

`gsa_saf.py` is the **uncertainty and sensitivity analysis layer** built on
top of the integrated CBP + ETJ biorefinery system. It targets **MSSP
(Minimum SAF Selling Price)** as the primary economic metric, replacing the
older `gsa.py`, which targets **MESP (Minimum Ethanol Selling Price)**.

The module provides three callables:

1. **`Construct_Model_At_Scales_SAF`** — builds one `biosteam.evaluation.Model`
   per scale factor, wires every uncertain parameter (prices, splits,
   reaction conversions, throughput) with `±10%` triangular distributions,
   and registers SAF-centric metrics.
2. **`Run_simulation_SAF`** — Latin Hypercube Monte Carlo driver. Defaults
   to `N = 2000` samples.
3. **`Run_Morris_SAF`** — Morris One-At-A-Time elementary-effects screening
   targeting MSSP, returning a SALib results DataFrame.

A private helper `_normalize_conversions` keeps fermentation +
solubilization reaction sets inside the physically feasible simplex when
Morris perturbs many conversions independently.

The module is **imported by**
`cbp_etj_biorefinery_cornstover_inflation_adjusted.py` in its `__main__`
runner — the biorefinery script supplies the converged `Integrated_system`,
`tea`, flowsheet, and feedstock baseline; `gsa_saf` consumes those.

---

## 2. Differences from `gsa.py` (called out in the docstring)

- Primary metric is **MSSP [USD/gal SAF]** instead of MESP.
- Secondary metric is **SAF production [MM gal/yr]** instead of ethanol
  production.
- **Ethanol-split fraction** is added as a new coupled parameter
  (Splitter_ETJ on Ethanol).
- SAF, RN, RD selling prices replace the ethanol selling price as
  isolated parameters.
- Morris screening targets MSSP; outputs are prefixed `CBP_ETJ_SAF`.

---

## 3. Module-level constants

| Name | Value | Meaning |
|---|---|---|
| `_HERE`, `_CBP_BIOREFINERY`, `_ATJ_ROOT` | Path objects | Path-bootstrap anchors (same scheme as the biorefinery script). |
| `_OUTPUT_DIR` | `_CBP_BIOREFINERY / 'Output' / 'CBP_ETJ'` | All Excel/PNG outputs land here. **Note:** this is `Output/CBP_ETJ/`, *not* the `Output/CBP_ETJ_IA/` folder used by the IA biorefinery script. |
| `SAF_density_kgL` | `0.755` | kg/L — ASTM D7566 Annex A5 ATJ-SPK midpoint. |
| `liter_per_gallon` | `3.78541` | L/gal. |
| `SAF_density_kggal` | `≈ 2.858` | kg/gal — converts `solve_price` (USD/kg) to USD/gal. |
| `operating_hours` | `8410` | hr/yr — Lynd 2017 Table S.1. |
| `MSSP_COL`, `IRR_COL`, `PBP_COL` | string label keys | **Must match** the strings used in `Metric(name=...)` exactly; downstream column lookups (`model.table`) depend on them. |

---

## 4. Functions

### 4.1 `_find_ancestor_with_file(start, sentinel) -> Path`

A copy of the same path-bootstrap helper used in the inflation-adjusted
biorefinery script: walks upward (max 10 hops) until it finds a directory
containing `sentinel`. Raises `FileNotFoundError` if not found.

Used at module import to add `CBP_Biorefinery/` and `ATJ/` to `sys.path`
so `atj_saf.atj_bst.*` and `Cellulosic_Ethanol_BioSTEAM` imports resolve
regardless of the caller's working directory.

---

### 4.2 `_normalize_conversions(parallel_rxn, cap=0.999) -> None`

**Purpose.** When Morris perturbs each reaction's conversion `X`
independently by `±10%`, *parallel* reactions consuming the same reactant
(e.g. multiple `Xylan → …` solubilization paths) can have a *sum of X*
that exceeds 1.0. `thermosteam` rejects this as
`InfeasibleRegion("conversion … over 100%")`. This helper rescales each
group of same-reactant reactions proportionally so `sum(X) == cap`.

| Param | Type | Description |
|---|---|---|
| `parallel_rxn` | `tmo.reaction.ParallelReaction` | Iterable of reactions. |
| `cap` | `float` (default `0.999`) | Maximum allowed sum of `X` per reactant. |

**Returns:** `None`. **Mutates** `r.X` in place.

**Exceptions:** none — silently no-ops on already-feasible inputs.

**Edge cases / non-obvious.**

- Reactions are grouped by `r.reactant` (a string, e.g. `'Xylan'`).
- `X` is the *fraction of reactant consumed*, **independent of
  stoichiometric coefficient**, so `"3 Xylose → 5 Ethanol"` and
  `"Xylose → ..."` are scaled identically.
- Used as a `@R337.add_specification(run=False)` pre-`_run()` hook in
  `Construct_Model_At_Scales_SAF` so it fires *after* every Morris setter
  has updated `r.X` but *before* `_run()` applies the reactions.

#### Usage example

```python
from gsa_saf import _normalize_conversions

R337 = F.unit.R337
_normalize_conversions(R337.solubilization, cap=0.999)
_normalize_conversions(R337.fermentation, cap=0.999)
```

---

### 4.3 `Construct_Model_At_Scales_SAF(ranges, flowsheet, F, tea, baseline, feedstock_name) -> list[bst.Model]`

**Purpose.** Build one BioSTEAM `Model` per scale factor; register
default cost parameters + SAF-specific isolated/coupled parameters +
metrics; return the list of models ready for `model.evaluate()`.

#### Parameters

| Param | Type | Description |
|---|---|---|
| `ranges` | `list[int]` | Scale factors in tenths-of-baseline. `[10]` ⇒ 1× baseline. `[5, 10, 15]` ⇒ 0.5×, 1×, 1.5×. |
| `flowsheet` | `bst.System` | The integrated system (already simulated once). |
| `F` | `bst.Flowsheet` | Active flowsheet handle. |
| `tea` | `TEA` | TEA object on the integrated system. |
| `baseline` | `float` | Baseline cornstover `F_mass` [kg/hr]. |
| `feedstock_name` | `str` | Stream ID of the feedstock (e.g. `'cornstover'`). |

**Returns:** `list[bst.Model]` — one entry per scale factor.

**Exceptions:** none raised explicitly; `F_mass` assignment falls back to a
liquid-phase rescale when `_feedstock` is a `MixedStream`. Any unexpected
state in the reaction lists would propagate from the underlying
`Metric` / `Triangle` constructors.

#### Workflow per scale factor

1. **Scale feedstock.** `_feedstock.F_mass = baseline * i / 10`.
   Fallback: `_feedstock.imass['l', :] *= (baseline * i / 10) / F_mass`.
2. **`flowsheet.simulate()`** — uses the already-built integrated system.
   **Do not** call `F.create_system()` here: it would rebuild a CBP-only
   system without the splitter, ETJ path, or custom utility agents.
3. **Locate `F.stream.SAF`**.
4. **Define seven metrics** (in the order they are registered, which is
   important because `solve_price` has side effects):

   | Metric | Units | Implementation |
   |---|---|---|
   | `Minimum SAF selling price` | `USD/Gal` | `teA.solve_price(F.stream.SAF) * SAF_density_kggal` |
   | `Internal rate of return` | `%` | `teA.solve_IRR()` |
   | `Utility cost` | `10^6 USD/yr` | `teA.utility_cost / 1e6` |
   | `Payback period` | `yr` | `teA.TCI / (teA.sales - teA.AOC)` |
   | `PBP_BST` | `yr` | `teA.PBP` |
   | `SAF production` | `MM Gal/yr` | `SAF.F_mass / SAF_density_kggal * 8410 / 1e6` |
   | `Ethanol co-product` | `MM Gal/yr` | `ethanol_product.F_mass / 789 * 264.172 * 8410 / 1e6` |

   **Order is load-bearing.** MSSP is evaluated *before* IRR so that the
   `solve_price` side-effect (`SAF.price = MSSP_kg`) is already in place
   when `solve_IRR()` is called — IRR then returns the discount rate used
   to solve MSSP (~10%). If IRR ran first, it would use whatever the
   isolated SAF-price parameter happened to set, producing wildly
   negative numbers.

5. **`model = Model(flowsheet, metrics)`** then
   `model.load_default_parameters(lignocellulose, operating_days=False)`.
   `operating_days=False` pins plant hours at 8,410 hr/yr.

6. **Register parameters** (all `±10%` triangular unless noted):

   | Parameter | Element | Kind | Distribution |
   |---|---|---|---|
   | `set_SAF_price` | `F.stream.SAF` | `isolated` | Triangle(0.9·p₀, p₀, 1.1·p₀) where `p₀ = teA.solve_price(SAF_stream)` |
   | `set_RN_price`  | `F.stream.RN`  | `isolated` | Triangle around `RN.price` |
   | `set_RD_price`  | `F.stream.RD`  | `isolated` | Triangle around `RD.price` |
   | `set_ethanol_split` | `F.unit.Splitter_ETJ` | `coupled` | Triangle around `split[Ethanol]`, clamped to `[0,1]` |
   | `set_fermentation_conversion` (one per reaction) | rxn stoich row | `coupled` | Triangle(0.9·X, X, min(1, 1.1·X)) |
   | `set_solubilization_conversion` (one per reaction) | rxn stoich row | `coupled` | Triangle(0.9·X, X, min(1, 1.1·X)) |
   | `set_feed_price` | feedstock stream | `isolated` | Triangle around `feedstock.price` |
   | `set_crushing_capacity` | feedstock stream | `coupled` | Triangle around scaled `F_mass` |

   **Reaction-loop closure idiom.** `zz = k` and `_rxn=zz` in the
   defaulted-argument trick captures each reaction by value — without this
   every registered setter would close over the *last* `k` and overwrite
   the same reaction.

7. **R337 pre-`_run` normalization spec.** Registered *after* all reaction
   parameters so it runs after every Morris setter. Idempotent: removes
   any prior `_renormalize_R337_conversions` spec before re-adding.
   Sets `R337.run_after_specifications = False` so specs fire *before*
   `_run()`.

8. `models.append(model)`.

#### Non-obvious behaviour

- **`element=k.to_df()["Stoichiometry (by mol)"][0]`** is used as the
  parameter element label — `bst.Model.parameter` only needs a stable
  hashable for grouping in the table; the stoichiometric string row is a
  human-readable identifier per reaction.
- **`splitter.split[_etoh_idx]`** — `splitter.split` is a `SparseArray`
  over the full chemical set. Splitter_ETJ is built with a scalar split,
  so every chemical has the same fraction; Ethanol is sampled because
  it dominates the stream.
- **MSSP must be metric index 0** — `Run_Morris_SAF` patches
  `_orig_metrics[0]` directly to instrument NaN MSSP returns.

#### Usage example

```python
from gsa_saf import Construct_Model_At_Scales_SAF

models = Construct_Model_At_Scales_SAF(
    ranges=[10],                 # 1× baseline only
    flowsheet=integrated_sys,
    F=FE,
    tea=tea,
    baseline=baseline,
    feedstock_name='cornstover',
)
model = models[0]
```

---

### 4.4 `Run_simulation_SAF(model, N_samples=2000, rule='L') -> tuple[Model, dict, ndarray]`

**Purpose.** Drive Latin Hypercube Monte Carlo on a model produced by
`Construct_Model_At_Scales_SAF`. Saves description / raw tables to
`_OUTPUT_DIR`.

#### Parameters

| Param | Type | Default | Description |
|---|---|---|---|
| `model` | `bst.Model` | — | Output of `Construct_Model_At_Scales_SAF`. |
| `N_samples` | `int` | `2000` | Number of MC samples. |
| `rule` | `str` | `'L'` | Sampling rule; `'L'` = Latin Hypercube. |

**Returns:** `tuple(model, problem, samples)`.

- `model` — the same `bst.Model`, now with `model.table` populated.
- `problem` — SALib-compatible problem dict (`model.problem()`).
- `samples` — `np.ndarray` of sampled parameter values.

**Exceptions:** none raised explicitly; the BioSTEAM `evaluate` exception
hook is left at its default.

#### Workflow

1. `np.seterr(all='warn', under='ignore', divide='raise')` and reseed.
2. Build problem, sample, load samples.
3. **Patch `ConvergenceModel.load_responses`.** The default BioSTEAM 2.44.3
   `evaluate()` always constructs a `ConvergenceModel`, which calls
   `load_responses()` → two consecutive `simulate(design_and_cost=False)`
   calls and compares their recycle-variable counts. For
   `Integrated_system`, the first call detects the M_ETJ_WWT rewiring of
   `WWTC.ins[0]` and recompiles the path with `update_configuration=True`,
   changing the recycle variable count (e.g. 86 vs 88). The shape mismatch
   raises `ValueError`. The stub replaces `load_responses` with a no-op
   that initializes `self.data` (required by `__enter__`) and clears
   `self.responses` (turning `__enter__`/`__exit__` loops into zero-iter
   no-ops). BioSTEAM then falls back to the last converged state as the
   initial guess per sample — standard sequential-modular behaviour.
4. `model.evaluate(notify=1000)`, with `load_responses` restored via
   `finally`.
5. Write `Description_*.xlsx` and `Uncertainty_*.xlsx` to `_OUTPUT_DIR`.

#### Non-obvious behaviour

- **A pre-stabilisation `simulate(design_and_cost=False)` does NOT work** —
  it leaves the system in a partial state that corrupts
  `teA.solve_price()` (returns negative MSSP) and breaks the
  `Triangle(lb, mid, ub)` distributions where `lb > mid`. The
  `load_responses` stub is the only working workaround.
- The output filenames are **always** the `*_AVG.xlsx` variants
  (`Description_CBP_ETJ_SAF_CEPCI_elec_feedstock_AVG.xlsx`,
  `Uncertainty_..._AVG.xlsx`). Repeated runs overwrite — guard yourself by
  renaming the output directory between runs.
- `model.exception_hook` is *not* set here, so failed evaluations silently
  produce `FailedEvaluation` rows (NaN). Use `Run_Morris_SAF` for an
  instrumented variant.

#### Usage example

```python
from gsa_saf import Construct_Model_At_Scales_SAF, Run_simulation_SAF

models = Construct_Model_At_Scales_SAF([10], integrated_sys, FE, tea,
                                       baseline, 'cornstover')
sim = Run_simulation_SAF(models[0], N_samples=2000, rule='L')
model, problem, samples = sim
```

---

### 4.5 `Run_Morris_SAF(model, problem, num_iterations) -> pd.DataFrame`

**Purpose.** Run Morris one-at-a-time elementary-effects screening on the
SAF model, target MSSP, write `Morris_MSSP_CBP_ETJ_SAF.xlsx`, return a
results DataFrame.

#### Parameters

| Param | Type | Description |
|---|---|---|
| `model` | `bst.Model` | Output of `Construct_Model_At_Scales_SAF`. |
| `problem` | `dict` | SALib problem dict from `model.problem()` (typically obtained from `Run_simulation_SAF`). |
| `num_iterations` | `int` | Number of Morris trajectories. |

**Returns:** `pd.DataFrame` with columns `Feature`, `µ*`, `µ* conf`, `σ`.
On total failure (no valid trajectories), returns a NaN-filled DataFrame
with the same columns.

**Exceptions:** none raised explicitly; the first sample's exception is
captured into a closure and printed via `traceback.print_exc()`. Empty
results are flagged with a `print(...)` warning.

#### Workflow

1. **Clamp split-fraction bounds to `[0.10, 0.95]`.** Morris OAT pushes
   parameters to exact bounds (0/1 for normalized params). At
   `split_fraction = 0`, no ethanol feeds ETJ → SAF yield = 0 → all
   metrics NaN. At `split_fraction = 1`, no ethanol product → revenue
   collapses → NaN. Replace the parameter's distribution with
   `chaospy.Uniform(max(lo, 0.10), min(hi, 0.95))`.
2. **Seed `dehyd_recycle`.** Same trick as the biorefinery script —
   ensure `imol['g','Ethanol'] = 1e-6` so the rigorous mixer produces a
   `MixedStream` on iteration 1.
3. **Draw Morris samples.** `model.sample(num_iterations, 'MORRIS',
   problem=problem, num_levels=6)`. **The docstring comment says
   `num_levels=4`** but the code uses `6` — flag as a known discrepancy in
   the final docs.
4. **Patch `ConvergenceModel.load_responses`** identically to
   `Run_simulation_SAF`.
5. **Instrument exception hook.** Captures the first exception with a
   full traceback (closure `_first_error`) so root causes of mass NaN
   blocks are visible.
6. **Instrument the MSSP metric.** Wraps `model.metrics[0].getter` with
   `_debug_mssp`: prints the first 3 MSSP values; on the first NaN/None,
   prints `SAF.F_mass`, `SAF.price`, and `tea.NPV` for diagnosis.
7. **`model.evaluate(notify=500)`** — wraps in try/finally that restores
   `load_responses` and `exception_hook` unconditionally.
8. **Extract `Y_raw`** from `model.table` at column
   `('-', f'{MSSP_COL} [USD/Gal]')`. Falls back to any column containing
   `'SAF'`/`'MSSP'`/`'selling'` if the canonical column is missing.
9. **Drop NaN trajectories whole.** Morris samples come in trajectory
   blocks of size `k+1` where `k = number of params (or groups)`. SALib
   requires complete trajectory blocks, so any block with even one NaN is
   dropped in its entirety. `k_plus_1` is inferred from
   `samples.shape[0] // num_iterations` — works for both grouped and
   ungrouped problems.
10. **Reconstruct `samples_valid`, `Y`** from valid trajectory indices and
    assert alignment. Update `problem_valid['num_trajectories']` to match.
11. **`morris_analyze.analyze(problem_valid, samples_valid, Y, conf_level=0.95, print_to_console=True)`**.
12. Wrap `Si` into a DataFrame, save to `Morris_MSSP_CBP_ETJ_SAF.xlsx`,
    return.

#### Non-obvious behaviour / pitfalls

- **MSSP metric must be index 0.** The metric-wrapper patch grabs
  `_orig_metrics[0]` and assumes it is the MSSP metric. `Construct_Model_At_Scales_SAF`
  registers MSSP first specifically so this works.
- **Whole-trajectory drops mean partial failure costs are amplified.**
  A 5% per-sample failure rate translates to roughly `(1 − 0.95^(k+1))`
  trajectory-loss rate, which can easily exceed 50% for large `k`.
- **`num_levels=6` vs docstring `4`.** Likely a tuning leftover. Document
  the actual value (`6`).
- **Empty-results branch returns NaN frame with `mu_star=nan`** —
  downstream callers should check `df['µ*'].isna().all()` before
  plotting.
- **Diagnostic prints are extensive** (column names, NaN counts, sample
  preview). Useful for first runs; consider gating behind a `verbose` flag
  in the final API design — but do not remove unilaterally as they have
  proven essential for diagnosing convergence failures.

#### Usage example

```python
from gsa_saf import (
    Construct_Model_At_Scales_SAF, Run_simulation_SAF, Run_Morris_SAF,
)

models = Construct_Model_At_Scales_SAF([10], integrated_sys, FE, tea,
                                       baseline, 'cornstover')
sim = Run_simulation_SAF(models[0], N_samples=2000)
morris_df = Run_Morris_SAF(sim[0], sim[1], num_iterations=50)
print(morris_df.sort_values('µ*', ascending=False).head(10))
```

---

## 5. Inter-function relationships

```
build_integrated_biorefinery()  →  result dict
        │
        ▼
Construct_Model_At_Scales_SAF(ranges, flowsheet, F, tea, baseline, name)
        │   (registers params + metrics, hooks _normalize_conversions
        │    onto R337 as a pre-run spec)
        ▼
list[bst.Model]
        │
        ├──►  Run_simulation_SAF(model, N=2000)   ── LHS Monte Carlo
        │           │
        │           ▼
        │    Excel: Description_*.xlsx, Uncertainty_*.xlsx
        │
        └──►  Run_Morris_SAF(model, problem, num_iterations)  ── OAT screening
                    │
                    ▼
             Excel: Morris_MSSP_CBP_ETJ_SAF.xlsx
             DataFrame: Feature, µ*, µ* conf, σ
```

Both `Run_simulation_SAF` and `Run_Morris_SAF` apply the same
`ConvergenceModel.load_responses` stub workaround for BioSTEAM 2.44.3's
inability to handle dynamically rewired recycle loops.

---

## 6. Edge cases / gotchas to highlight in final docs

1. **MSSP must be Metric index 0.** Reordering the metrics tuple breaks
   `Run_Morris_SAF`'s diagnostic patch and the
   IRR-evaluated-after-MSSP side-effect chain (which yields the
   discount-rate IRR).
2. **`_normalize_conversions` is essential for Morris** but not strictly
   required for LHS — `±10%` Triangle perturbations rarely push the
   simplex over the cap, but Morris OAT can.
3. **Split-fraction clamping** to `[0.10, 0.95]` happens only in
   `Run_Morris_SAF`. LHS users with `Triangle(0.45, 0.50, 0.55)` style
   bounds are safe; if you widen the distribution, add equivalent clamping.
4. **`Output/CBP_ETJ/` vs `Output/CBP_ETJ_IA/`** — the GSA module writes
   to the non-IA folder by default. The IA biorefinery script writes its
   figures to `Output/CBP_ETJ_IA/`. Cross-comparing runs requires noting
   which folder produced which file.
5. **The `load_responses` patch is BioSTEAM-version-specific.**
   BioSTEAM 2.44.3 is named explicitly. Upgrading BioSTEAM may either
   remove the bug (patch becomes harmless) or change the `ConvergenceModel`
   API (patch becomes broken). Pin versions or test before upgrading.
6. **Reaction-conversion closures** rely on the `_rxn=zz` default-argument
   trick. Refactoring with `lambda` or `functools.partial` is fine but
   *must* preserve the by-value capture.
7. **`model.evaluate` swallows per-sample exceptions** by default and
   reports `FailedEvaluation` in `model.table`. `Run_Morris_SAF` adds a
   capture hook to surface the first traceback; `Run_simulation_SAF` does
   not. Add similar instrumentation if a Monte Carlo run is suspiciously
   NaN-heavy.
8. **`num_levels=6`** in `Run_Morris_SAF` differs from the docstring
   `4` — document the actual value or fix the docstring.
9. **Output Excel files always carry `_AVG` suffix** for the LHS run.
   Repeated invocations overwrite without warning.
