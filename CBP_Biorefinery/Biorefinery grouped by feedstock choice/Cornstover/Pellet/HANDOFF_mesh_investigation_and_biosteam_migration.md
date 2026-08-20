# Handoff: MESH Investigation + BioSTEAM Version Migration

**Purpose of this document.** A complete handoff for picking this work up
in a new session/agent with no prior context. Everything here is traceable
to a live-verified artifact (a script, a JSON result file, or a direct
package-source read) — where a claim can't be traced to one, it's flagged
as such. Read this top to bottom before touching anything; the order
matters (later work depends on findings from earlier work).

**Repo root for everything below:**
```
/Users/kmg6685/BioSteam_Testing/LCA_TEA_SAF/Biosteam-LCA-TEA-JF/Code_In_Development/
  Lee Lynd 2017 Validation Case Studies/CBP_Bioreactor_BioSTEAM/CBP_Biorefinery/
    Biorefinery grouped by feedstock choice/
      Cornstover/
        Pellet/                    <- pinned biosteam 2.44.3 investigation (original, DO NOT EDIT)
        BioSTEAM updated fork/     <- biosteam >=2.50 migration fork (additive, copies only)
      Poplar/                      <- sibling feedstock; shares some modules with Cornstover (see below)
```

---

## 0. Two conda environments — do not confuse them

| Env | Location | biosteam | Purpose |
|---|---|---|---|
| `py39` | `/Users/kmg6685/.conda/envs/py39` | **2.44.3** (pinned) | Everything under `Pellet/`. Every finding, every round of the MESH investigation, is tied to this exact version. |
| `py312_biosteam_latest` | `/Users/kmg6685/.conda/envs/py312_biosteam_latest` | **2.53.11** | The migration fork. Requires Python 3.12 (biosteam's own PyPI metadata: `requires_python: >=3.12`). |

`py312_biosteam_latest` was non-trivial to build — the dependency chain is
captured in `Pellet/py312_biosteam_latest_environment_freeze.txt` (also
copied to `BioSTEAM updated fork/environment_freeze.txt`). Notable
gotchas if it ever needs rebuilding:
- pip cannot build `llvmlite`/`numba` from source on this machine even
  with `cmake` installed (isolated build env issue, not a version
  mismatch) — install `numba`/`llvmlite` via **conda-forge** first, then
  `pip install biosteam --no-deps` and resolve remaining deps one at a
  time with `--no-deps` (a dependency-resolution loop: try import, catch
  `ModuleNotFoundError`, `pip install <pkg> --no-deps`, repeat).
- `numpy` must be pinned to **exactly 2.2.6** — scipy 1.18.0 needs
  numpy≥2.0, numba 0.61.2 needs numpy≤2.2. Both constraints, one version.
- Several PyPI project names differ from their import names: `colors` ←
  `ansicolors`, `PIL` ← `Pillow`, `dateutil` ← `python-dateutil`, `yaml` ←
  `PyYAML`.

---

## 1. Part 1 — The original MESH investigation (multi-agent workflow)

**Design doc:** `Pellet/MULTIAGENT_WORKFLOW_DESIGN.md`
**Final report:** `Pellet/RECTIFICATION_DUTY_MESH_REPORT.md`

Three questions were investigated via a paired inspector/validator
multi-agent workflow (biosteam 2.44.3 throughout):

- **Q1 — Rectification condenser duty.** `BinaryDistillation` (the
  single-feed adapter, see §5 below) reports 223.4M kJ/hr vs. Kubis's
  84.9M kJ/hr reference (2.63x). **Root cause, CONFIRMED (high
  confidence):** the adapter pools Kubis's two real feed streams (beer
  stripper vapor + mol-sieve reject) into ONE feed via an internal
  `bst.Mixer`, before a single-feed `BinaryDistillation` column, instead
  of Kubis's real design injecting them at two separate stages (16 and
  10 of 24). This forces a dilute ~24 wt% pooled feed up to 92.5 wt% in
  one column, requiring much higher reflux (R=8.743 vs. R_min analysis
  implying Kubis's real R~2.4). **This is a real architectural
  difference, not a numerics bug**, and it is **NOT fixed by the biosteam
  version migration** in Part 4 — confirmed by directly reproducing the
  exact Q1 feed conditions under biosteam 2.53.11: R_min came out
  *higher* (7.369 vs. 7.286, +1.1%), and the algorithm computing it
  (`BinaryDistillation._run_McCabeThiele`) is byte-for-byte identical
  between versions.

- **Q2 — MESH comparison (clean feed vs. real feed).** Escalated,
  unresolved after the original workflow. Follow-up work (Part 2 below)
  materially advanced this.

- **Q3 — MESH instability.** **CONFIRMED (ACCEPT_NARROWED, medium
  confidence).** `MultiStageEquilibrium.converged` (biosteam 2.44.3) is
  set but never read anywhere in the package; it also doesn't check
  physical plausibility. Cold-started trial columns at each grid point
  can land on mutually inconsistent, sometimes azeotrope-violating fixed
  points — deterministic per point (not stochastic), i.e. genuine
  attractor-sensitivity, not noise.

---

## 2. Part 2 — Dense sweeps on the OLD solver (rounds 1-5)

All files: `pairB_round1_*.py` through `pairB_round5*.py`/`probe_mesh_*.py`
in `Pellet/`. **Historical evidence artifacts — never edit these.** Key
outcomes:

- **Round 3/4** (dense feed-stage-pair sweep, `pairB_round4_finegrid_sweep_LOCAL.py`,
  results in `pairB_round4_finegrid_sweep_results.json`, 1,332 points):
  only **9.8%** of points were both gate-passed (≥80% purity) and
  physically plausible. Found TWO distinct degenerate failure modes:
  1. **Phantom-perfect-split**: pooled-feed config landing on
     `y_mass=1.0000`, 100% recovery, ZERO water — thermodynamically
     impossible (real azeotrope at 3.1 atm is ~95.9 wt%, computed live,
     not assumed). A large, substantial-flow result, not an edge case.
  2. **Near-zero-distillate collapse**: split-feed configs (feed stages
     near the column top) landing on a near-zero distillate flow
     (~0.0002%–0.003% of feed) that reports a meaningless "high purity"
     ratio on a physically negligible trickle.
  Both patterns pass biosteam's `.converged` flag and close their mass
  balance exactly — `.converged` cannot distinguish them from real
  solutions.
- **Round 5** (`pairB_round5_continuation_sweep_LOCAL.py`): tested
  whether K-value continuation (seeding a fresh column's initial guess
  from a neighboring, already-converged point's `K`) could fix this.
  **Result: it made things WORSE**, not better — 2.8%–5.6% compliant vs.
  47.2% from independent cold starts on the same config. **Root
  mechanism, found by reading the actual biosteam 2.44.3 source**:
  `_run_decoupled_KTvle`'s per-stage K-update has a crash-avoidance
  fallback — `if bottom.isempty(): ... use dew point of vapor alone`
  instead of the normal bubble-point-of-liquid calculation — that
  silently substitutes different physics with no flag carried into the
  final result. Also found: `use_cache=True` + reusing a live column
  object across `.simulate()` calls is flatly **broken** in 2.44.3 for a
  standalone (`ID=None`) `MESHDistillation` — crashes with
  `ValueError: no components present` even on a completely unchanged
  re-simulate. **Conclusion carried into Part 4: neither warm-starting
  approach helps; don't try either again without new evidence.**

---

## 3. Part 3 — Discovery that the current biosteam release fixes part of this (rounds 6-7)

Files: `pairB_round6_newsolver_dense_sweep_LOCAL.py`,
`pairB_round7_residualgated_sweep_output.txt`/`_results.json`, and the
merged `pairB_round6_MERGED_results.json` (1,332 points, matches round
4's grid exactly for direct comparison). **Run in `py312_biosteam_latest`
(biosteam 2.53.11), not `py39`.**

**What changed upstream, verified by reading the actual source** (compared
installed 2.44.3 against the GitHub `master` branch, which matches
PyPI's current release 2.53.11):
- **`.converged` was REMOVED entirely** (zero occurrences in
  `stage.py`/`distillation.py`). Replaced by a real `residual()` method —
  a live, callable sum-of-squared governing-equation residual. Verified:
  ~1e-5 to 1e-7 on a genuinely converged solve; often >1, some >1e5, on a
  solve that only *looks* plausible.
- **The old 2.44.3 single-algorithm sequential solver (the classical
  Thiele-Geddes-style stage-by-stage method — confirmed live to diverge
  to ~10¹⁶ mol internally on the phantom-split case, while the top-level
  mass balance still looked clean) is now the LAST of a 4-algorithm
  cascade**: `inside out -> phenomena -> simultaneous correction ->
  sequential modular`. Inside-out and simultaneous-correction are the
  standard literature remedies for exactly this class of instability.
- `fallback_maxiter`/`molar_tolerance`/`relative_molar_tolerance` no
  longer exist as attributes — renamed to `tolerance`/`relative_tolerance`,
  no more separate "fallback" concept.
- **NOT fixed**: the `_run_decoupled_KTvle` empty-liquid dew-point
  substitution is still present, verbatim, in the current release — even
  called from inside the new default `inside out` algorithm (its `bubble
  point` decomposition mode).

**Quantitative before/after** (two independent grid samples agreed
closely — 26.1% and 27.6% — good cross-validation):

| | 2.44.3 (old) | 2.53.11, RAW | 2.53.11, residual-gated (CORRECT number) |
|---|---|---|---|
| Genuinely trustworthy | 9.8% | 43.2% (misleading, see below) | **~26-28%** |
| Phantom split | present, repeated | 0/1,508 points tested | 0/1,508 |
| Near-zero collapse | present, mixed | 3.6%-9.1% | 3.6%-9.1% (unchanged) |
| High-residual (plausible but NOT converged) | n/a (metric didn't exist) | *(hidden in the raw 43.2%)* | 13-14% (now caught) |
| Timeout (25s hard cap) | rare | 12-13% | 12-13% |

**Important self-correction on record**: the first pass reported 43.2%
as the headline improvement. That number was **wrong** — 36% of those
"compliant" points had `residual()` values in the thousands-to-hundreds-
of-thousands range (verified: e.g. 120,133; 110,079; 96,563), i.e.
plausible-looking output built on an unconverged solve. The corrected,
residual-gated number (~26-28%) is what should be cited. **Lesson: output
-level physical-plausibility checks alone are not sufficient; residual()
must be checked too.**

**Also directly falsified**: warm-starting the NEW solver via K-value
continuation was tested again (same method as round 5) and again made
results worse or no better — confirms this is not a workaround worth
revisiting.

---

## 4. Part 4 — The migration project (in progress)

**Design doc:** `Pellet/biosteam update design doc.md` — READ THIS FIRST,
it is the authoritative, up-to-date plan and records every decision made
so far with rationale. This handoff summarizes it; the design doc has the
full detail (exact line numbers, full docstrings, etc.).

### 4.1 Critical scope-defining finding (Phase 0)

**The MESH-based `rectification_column.py` class is NOT part of the
default production path.** The base driver
(`scenario_ii_integration_driver_cornstover.py`, line 132) does:
```python
from rectification_column_binarydistillation_adapter import RectificationColumnBD as RectificationColumn
```
— i.e. every `RectificationColumn(...)` call in the driver actually
builds `RectificationColumnBD` (the `BinaryDistillation` adapter). The
real two-feed MESH class is reachable only via an explicit
`--two-feed` CLI flag on `ethanol_only_mesp_cornstover_full_scenario_ii.py`,
threaded as `use_two_feed_column=False` by default at every layer.
`apply_tier_b_live_splice`'s own docstring states why: *"the single-feed
adapter always converges by construction."*

**Therefore: this migration's goal, confirmed directly with the user, is
to determine whether the two-feed column is USABLE under the new solver —
NOT to change the production default.** That decision is explicitly
deferred to after Phase 4 (and Phase 5, if reached).

### 4.2 Confirmed file dependency closure (Phase 0/1)

Verified by actually importing the chain and fixing each real
`ModuleNotFoundError` (a static grep missed 3 of these on the first
pass — don't trust grep alone for this). Final list, all copied into
`BioSTEAM updated fork/`, all byte-identical to their `Pellet/` originals
(verified via `diff`), all `Pellet/` originals confirmed untouched:

```
BioSTEAM updated fork/
├── rectification_column.py                          <- THE migration target (MODIFIED, see 4.3)
├── rectification_column_binarydistillation_adapter.py  <- unmodified copy (algorithm confirmed unaffected)
├── scenario_ii_integration_driver_cornstover.py      <- unmodified copy (base driver)
├── tier_b_live_splice_cornstover.py                  <- unmodified copy (apply_tier_a/b_live_splice)
├── ethanol_only_mesp_cornstover_full_scenario_ii.py  <- unmodified copy (canonical entry point, has __main__)
├── beer_stripper_column.py                           <- unmodified copy
├── co2_scrubber_flash_train.py                       <- unmodified copy
├── pellet_scenario_poplar.py                         <- unmodified copy (local-copy-wins over Poplar's, verified live)
├── pellet_train.py                                   <- unmodified copy (same local-wins pattern)
├── pellet_scenario_resim_fix.py                       <- unmodified copy
├── cbp_etj_biorefinery_cornstover_kubis.py            <- unmodified copy
└── environment_freeze.txt                            <- pip freeze of py312_biosteam_latest
```

**Deliberately NOT copied** — these are genuinely shared, feedstock-
agnostic modules that live ONLY in `Poplar/scenario_ii_implementation/`
and are reused via `sys.path` injection (confirmed: none touch the
affected biosteam API):
`clean_steam_generator.py`, `pasteurization_feed_pump.py`,
`pasteurization_steam_heater.py`, `feedwater_preheater.py`,
`biogas_boiler_turbine_split.py`, `biogas_gas_turbine.py`,
`capex_installation_factor_fix.py`. Also not copied: `Cornstover/parameters.py`
(one level above `Pellet/`, also confirmed clean).

**Import graph** (verified from actual `import` statements, not
docstring mentions):
```
beer_stripper_column.py  ─┐
co2_scrubber_flash_train.py ─┼→ scenario_ii_integration_driver_cornstover.py (base driver)
                              │
tier_b_live_splice_cornstover.py  (library, no imports of its own from this set)
                              │
                              └→ ethanol_only_mesp_cornstover_full_scenario_ii.py  ← canonical entry point
```

**A separate, notable finding from Phase 0/1 due diligence** (not part of
this migration, but worth not losing): `Poplar/scenario_ii_implementation/rectification_column.py`
is an **older (Jul 14), unpatched duplicate** of the Cornstover file —
missing the `fallback_maxiter`/`molar_tolerance`/`relative_molar_tolerance`
fix entirely. It's not on the project's own documented "shared modules"
list, so its presence looks accidental. The base driver protects itself
via `importlib.util.spec_from_file_location` (direct-file-load, bypassing
`sys.modules`) — confirmed via the driver's own diagnostic print
statements that it correctly loads the fork's copy — but any OTHER script
doing a naive `import rectification_column` would silently get the stale
Poplar version instead, because that directory is added to `sys.path`
first. **Flagged for a human decision; not touched.**

### 4.3 What's been changed in the fork's `rectification_column.py` (Phases 2-3, DONE)

The file has extensive `FORK NOTICE` / `FORK Phase N` comments marking
every change and every deliberate non-change — read those in place rather
than trusting this summary alone for exact wording. Structural summary:

**Phase 2 (mechanical rename, verified: constructs without error, full
grid search runs to completion):**
- `molar_tolerance`/`relative_molar_tolerance` → `tolerance`/`relative_tolerance`
  (constructor params, instance attrs, and pass-through kwargs in
  `_trial_column`).
- `fallback_maxiter` kept as a parameter (call-signature compatibility)
  but documented as INERT — no biosteam>=2.50 equivalent exists.
- Fixed a real latent bug: `self.fallback_maxiter` was referenced in an
  error message inside `grid_search` but never actually set as an
  instance attribute post-rename — would have raised `AttributeError`
  the first time that code path executed. Fixed to reference `tolerance`
  instead.

**Phase 3 (acceptance-predicate redesign):**
- `_trial_column` no longer calls the old `_assert_converged()`/
  `.mesh_converged` check (confirmed permanently a no-op under
  biosteam>=2.50 — `.converged` doesn't exist, so `getattr(self,
  'converged', None)` always returns `None`, never `False`; this was
  verified to fire on 51/51 trials in one run, filtering nothing).
- **New `residual_threshold=1e-2` parameter** on
  `_solve_composition_targets`, checked in `score()` via `trial.residual()`
  — FIRST, before the pre-existing azeotrope-ceiling/recovery-floor/
  mass-balance guards (if the residual is bad, nothing else about the
  trial is trustworthy either). Rejected trials are logged in the
  existing `_reject_log` mechanism, same as the other guards.
- **Concrete motivating evidence, not theoretical**: Phase 2's own smoke
  test had produced an apparently-passing result (y_top=0.9243 vs. 0.925
  target) whose winning trial had `trial.residual() = 7,654.65` — deep in
  the "not actually converged" range. After the Phase 3 gate was added,
  the SAME smoke test correctly rejected that trial (18 trials rejected
  for high residual in one run) and landed on a DIFFERENT point
  (reflux=4.5, boilup=1.375, y_top=0.916) that is trustworthy by
  construction (the gate makes it impossible for a high-residual trial
  to ever be selected).
- **Explicitly NOT done, by decision** (see design doc §6 for the
  reasoning): no retry-on-rejection logic (round 5 found neighbor-seeded
  retry makes results WORSE, so none is added here without new evidence);
  no per-trial timeout (a separate decision from a mechanical acceptance
  gate — this file currently has ZERO protection against a single trial
  hanging, unlike the round 6/7 diagnostic scripts which used a
  fork+SIGKILL wrapper).

**Important methodological finding for whoever continues this**:
`residual()` only works on the TRIAL object, checked before adoption —
calling it on the OUTER `RectificationColumn` after
`_solve_composition_targets` has adopted a trial's `.stages`/`.condenser`
etc. raises `AttributeError: ... no attribute '_point_shape'`, because the
outer object never itself goes through biosteam's normal `_run()`/
`hot_start()` sequence (it delegates entirely to the composition search).

**One honest data point already in hand from Phase 3's own test**: the
legitimately-converged winning point found duty = 895.7M kJ/hr — higher
even than the single-feed adapter's already-inflated ~223-225M kJ/hr
(itself 2.6x over Kubis's 84.9M reference). Not yet clear whether the
two-feed column, even when properly gated, is actually *better* on duty —
this needs Phase 4's broader sweep to say anything general.

### 4.4 What's NOT done yet

- **Phase 4 (unit-level verification sweep against the migrated class)** —
  not started. Last discussed: this needs a different sweep design than
  round 6/7's, because `RectificationColumn._solve_composition_targets()`
  already runs its own internal 50-trial grid search per call — so "one
  sweep point" here is one full `.simulate()` (expensive), and the sweep
  dimension should probably be different feed conditions or search
  bounds, not a dense reflux/boilup grid (already covered internally).
  Also discussed: background runs in this session have been killed at
  inconsistent, unpredictable durations (27 min once, 175 min another
  time, cause unknown/outside visibility) — Phase 4's script MUST
  checkpoint incrementally and be resumable (same pattern as round 6/7's
  `--skip-configs`), and should be scoped small rather than ambitious.
- **Phase 5 (integration test)** — explicitly gated on Phase 4 actually
  justifying it. Must run
  `ethanol_only_mesp_cornstover_full_scenario_ii.py --two-feed` (the flag
  is required — without it, the driver exercises `RectificationColumnBD`,
  not the migrated class, silently testing nothing).
- **Phase 6 (decision)** — not reached. Whether the two-feed column is
  usable at all, and separately, whether it should ever become the
  default, are both still open.

---

## 5. Key files quick-reference

| File | Location | Status |
|---|---|---|
| `MULTIAGENT_WORKFLOW_DESIGN.md` | `Pellet/` | Original investigation design, complete |
| `RECTIFICATION_DUTY_MESH_REPORT.md` | `Pellet/` | Original investigation findings (Q1-Q3), complete |
| `HANDOFF_two_feed_rectification_column.md` | `Pellet/` | Earlier, separate handoff doc — predates this one, still useful background |
| `biosteam update design doc.md` | `Pellet/` | **Authoritative migration plan**, phases 0-3 marked complete in place |
| `pairB_round4_finegrid_sweep_LOCAL.py` + results | `Pellet/` | Old-solver dense sweep, 1,332 pts, run in `py39` |
| `pairB_round6_newsolver_dense_sweep_LOCAL.py` + results | `Pellet/` | New-solver dense sweep (raw + residual-gated variants), run in `py312_biosteam_latest` |
| `rectification_column.py` (fork) | `BioSTEAM updated fork/` | Phases 2-3 applied, verified working |
| `environment_freeze.txt` | `BioSTEAM updated fork/` | Reproducibility record for `py312_biosteam_latest` |

## 6. If you only read one paragraph

The two-feed MESH column has real, verified failure modes on biosteam
2.44.3 (phantom-perfect-split, near-zero-collapse), neither of which
biosteam's own `.converged` flag can detect. The current biosteam release
(2.53.11) fixes the phantom-split pattern entirely and roughly triples the
genuinely-trustworthy result rate (9.8%→~27%), but does NOT fix near-zero
-collapse and introduces its own new failure modes (unconverged-but-
plausible output, occasional hangs) that a residual-based gate can catch
but that gate has to be built by hand — biosteam gives you `residual()`,
not a verdict. A migration fork exists, is additive-only (nothing in
`Pellet/` was touched), and has that gate wired into the actual production
`RectificationColumn` class as of Phase 3, verified against a concrete
before/after. Nobody has yet run a broad enough sweep against the migrated
class itself (Phase 4) to say whether it's reliable in general, and this
whole line of work only matters for an opt-in `--two-feed` path that is
NOT what the biorefinery's default MESP number is based on — the default
path uses a different, single-feed column whose own separate duty problem
(Q1) this work does not address.
