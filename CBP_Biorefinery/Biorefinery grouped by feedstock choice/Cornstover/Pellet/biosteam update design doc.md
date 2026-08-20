# BioSTEAM Updated Fork — Migration Design Doc

**Status.** Design for review. No production code has been modified. This
document proposes creating an isolated, copy-based fork of the relevant
production files under a new `BioSTEAM updated fork/` directory, targeting
the current biosteam release (2.53.11 at time of writing) instead of the
project's pinned 2.44.3. Do not begin implementation until this is reviewed.

---

## 1. Why this migration, and why now

This follows directly from the MESH-instability investigation
(`MULTIAGENT_WORKFLOW_DESIGN.md`, Pair B/C, and the rounds 4–7 follow-up
sweeps). Two things were established empirically, not assumed:

1. **The current biosteam release fixes a real class of failure, partially.**
   A direct before/after comparison, same feeds, same grid, same gate
   definitions, gave:

   | | 2.44.3 (pinned, old solver) | 2.53.11 (new solver, residual-gated) |
   |---|---|---|
   | Genuinely trustworthy results | 9.8% | ~26–28% (two independent grid samples agreed: 26.1%, 27.6%) |
   | Phantom-100%-split pathology | present, repeated | **0 occurrences across 1,508 points tested** |
   | Near-zero-distillate collapse | present, mixed rate | still present, 3.6–9.1% depending on config mix |
   | New failure modes | n/a | ~13–14% high-residual (unconverged but plausible-looking output), ~12–13% timeout |

2. **This does not fix everything, and does not fix a different, already-identified problem.**
   The rectification condenser duty finding from Q1 (223.4M vs Kubis's 84.9M
   kJ/hr, driven by the adapter pooling two feeds into one before a
   single-feed column) is **unaffected** by this migration — confirmed
   directly by reproducing the exact Q1 feed conditions under 2.53.11: R_min
   came out *higher* (7.369 vs 7.286, +1.1%), and the underlying
   `_run_McCabeThiele` algorithm is byte-for-byte identical between
   versions. That is a separate, architectural problem (see `HANDOFF_two_feed_rectification_column.md`)
   and this migration does not touch it. **Do not present this migration as
   a fix for the duty gap.**

The case for migrating anyway: near-zero collapse aside, this is a
substantial, verified reliability improvement on the MESH-based path, a
real convergence-quality signal (`residual()`) where none existed before,
and — as raised directly — a reviewer will reasonably ask why an actively
maintained upstream fix wasn't adopted once it's known to exist.

---

## 2. Non-negotiable constraint: this must not touch the pinned investigation

Every finding in this investigation (`MULTIAGENT_WORKFLOW_DESIGN.md`,
`RECTIFICATION_DUTY_MESH_REPORT.md`, all `pairB_round*`/`probe_mesh_*`
scripts) is tied to biosteam 2.44.3 specifically, per the checklist's own
version-pinning and module-identity requirements (checklist items 8, 10 —
this exact codebase has previously lost hours to stale-duplicate-file
confusion). This migration must be **strictly additive**:

- The existing `py39` conda environment (biosteam 2.44.3) is untouched.
- No existing file in the `Pellet/` directory is edited or deleted.
- All migration work happens in a **new sibling directory**,
  `BioSTEAM updated fork/`, containing **copies**, not moves.
- The new environment, `py312_biosteam_latest` (already built and verified
  — see §4), is separate from `py39` and is never activated for old-code
  runs.

If a reviewer needs to re-run any pre-migration finding, `Pellet/` must
reproduce it exactly as before, with zero dependency on anything in the
fork.

---

## 3. Scope: what actually needs to change

A repo-wide grep (not a guess) for the specific APIs known to be renamed or
removed (`fallback_maxiter`, `molar_tolerance`, `relative_molar_tolerance`,
`.converged`) found exactly one **production** file with real touchpoints:

### 3.1 `rectification_column.py` — the file that needs real edits

811 lines. 15 distinct references to the old API, at these locations
(verified via direct grep, not estimated):

| Lines | What's there | Required change |
|---|---|---|
| 214–216, 271–273 | Constructor defaults: `fallback_maxiter=50`, `molar_tolerance=1e-4`, `relative_molar_tolerance=1e-6`, assigned as instance attrs | Rename to `tolerance=1e-4`, `relative_tolerance=1e-6`; **the `fallback_maxiter` concept no longer exists** — the new solver's algorithm cascade (`inside out → phenomena → simultaneous correction → sequential modular`) replaces it. Needs a decision, not a mechanical rename (§5). |
| 227–229 | Trial-object settings cached as `self._trial_fallback_maxiter` etc. | Same rename; re-derive what "trial" vs "production" settings divergence (checklist item 6, the original reason these exist) means under the new algorithm-cascade model. |
| 249–254, 416–423 | Comments and trial-column construction explicitly defending against biosteam's *old* weak defaults (`fallback_maxiter=1`, `molar_tolerance=1e-3`, `relative_molar_tolerance=1e-4`) | These specific weak-default values may not exist under the new API at all — verify the new defaults live, don't assume they carried over. |
| 266, 298–301, 648 | Comments/error-messages referencing `self.converged` and the old tolerance names | Rewrite to describe `residual()`-based reasoning; stale comments referencing a removed attribute are exactly the kind of thing that misleads the next person to read this file. |

### 3.2 `rectification_column_binarydistillation_adapter.py` — copy, verify, likely no logic changes

221 lines. Uses `bst.units.BinaryDistillation`, whose relevant algorithm
(`_run_McCabeThiele`) is confirmed byte-identical between 2.44.3 and
2.53.11. Expected to work with at most constructor-kwarg compatibility
checks (`is_divided`, `partial_condenser`, etc. — verify each still exists
and defaults the same way before trusting it silently). No `.converged`/
tolerance-attribute touchpoints found here.

### 3.3 Driver / integration files — resolved by Phase 0 (§5)

**Phase 0 complete.** Confirmed import graph, from actual `import`
statements, not naming or comment references:

```
beer_stripper_column.py       ─┐
co2_scrubber_flash_train.py   ─┼→ scenario_ii_integration_driver_cornstover.py  (base driver)
                                │
tier_b_live_splice_cornstover.py  (library: apply_tier_a_live_splices / apply_tier_b_live_splice — no imports of its own from this set)
                                │
                                └→ ethanol_only_mesp_cornstover_full_scenario_ii.py  ← canonical entry point (has __main__, computes MESP)
```

`two_feed_diagnostic.py`, `check_reflux_boilup_consistency.py`,
`stage_count_sweep.py`, `test_vle_azeotrope.py`, `tier_b_ethanol_audit.py`,
`fix_molsieve_pressure.py`, `validator_falsify_guarded_search.py` all
consume pieces of the above for diagnostics; none are entry points.

**The finding that reshapes this migration's scope.** Line 132 of the base
driver:

```python
from rectification_column_binarydistillation_adapter import RectificationColumnBD as RectificationColumn
```

The base driver imports the BinaryDistillation adapter **aliased as**
`RectificationColumn`. Everywhere the driver's code says
`RectificationColumn(...)`, it is actually building `RectificationColumnBD`.
The real `rectification_column.py` (MESHDistillation-based — the class §3.1
is about) is reachable only through an explicit opt-in, threaded as
`use_two_feed_column=False` by default at every layer down to:

```python
_use_two_feed = '--two-feed' in _sys.argv   # ethanol_only_mesp_cornstover_full_scenario_ii.py, line 305
```

`apply_tier_b_live_splice`'s own docstring states the reason directly:
*"the single-feed adapter always converges by construction"* — i.e. this
was a deliberate choice to default to the deterministic, non-iterative
McCabe-Thiele path specifically because the genuine two-feed MESH column
was known to be unreliable.

**Consequence:** `rectification_column.py` is not part of the default
production path that produces the official Scenario II MESP number. Since
`RectificationColumnBD`/`BinaryDistillation` is separately confirmed
algorithmically untouched by the biosteam version upgrade (§1, point 2),
migrating `rectification_column.py` alone would not change the default
MESP result — it would only affect the already-disabled `--two-feed`
path.

**This does not change the goal, per direct confirmation:** the purpose of
this migration is explicitly to find out whether the genuine two-feed
column is *usable* under the new solver, as a precondition for any future
decision about shifting the production default — not to shift that
default now. Phases 1–4 (§5) proceed exactly as scoped, targeting
`rectification_column.py` and exercised via the `--two-feed` path. Phase 5
(integration) and any decision to change `apply_tier_b_live_splice`'s
default are explicitly out of scope until Phase 4 establishes the two-feed
column is actually reliable under the new solver.

### 3.4 Explicitly out of scope

Every `pairB_round*_*.py` and `probe_mesh_*.py` script. These are the
historical evidence base for the pinned-version investigation and must
never be edited or moved — if a fork-equivalent of one of them is useful
later (e.g., re-running round 6/7's sweep logic against the migrated
production class instead of a standalone script), it gets a **new** file in
the fork directory, not an edit to the original.

---

## 4. Environment

Already built and verified, not proposed:

- **Name:** `py312_biosteam_latest` (conda env, Python 3.12 — biosteam
  ≥2.50 requires Python ≥3.12, confirmed via PyPI metadata; the project's
  standard `py39` cannot run it at all).
- **biosteam version confirmed live:** 2.53.11.
- **Non-trivial dependency resolution already done and worth preserving:**
  numba/llvmlite had to come from conda-forge (pip's isolated build
  environment couldn't build llvmlite from source on this machine even
  with cmake installed — a real, reproducible pip limitation, not a
  one-off flake); numpy had to be pinned to exactly 2.2.6 to satisfy scipy
  1.18.0 (needs numpy ≥2.0) and numba 0.61.2 (needs numpy ≤2.2)
  simultaneously; several transitive deps needed `--no-deps` installs
  under their PyPI project name rather than their import name (`colors` ←
  `ansicolors`, `PIL` ← `Pillow`, `dateutil` ← `python-dateutil`, `yaml` ←
  `PyYAML`).
- **Action for this migration:** freeze this exact environment
  (`pip freeze` captured to `/tmp/py312_biosteam_latest_freeze.txt`, 46
  packages) into `BioSTEAM updated fork/environment_freeze.txt` at fork
  creation time, so the fork is reproducible without re-deriving the
  numpy/scipy/numba pin chain from scratch.

---

## 5. Phased plan

### Phase 0 — Dependency audit ✅ COMPLETE

Result: see §3.3. `rectification_column.py` is reachable only via the
`--two-feed` opt-in on `ethanol_only_mesp_cornstover_full_scenario_ii.py`
(default off); the base driver's default path uses `RectificationColumnBD`
via an import alias, not the real MESHDistillation class. Goal for the
rest of this plan, confirmed directly: determine whether the two-feed
column is usable under the new solver, as a precondition for any future
decision about the default — not to change that default now.

### Phase 1 — Copy

Create `BioSTEAM updated fork/` (sibling to `Pellet/`, i.e. inside
`Cornstover/`) and copy in the Phase-0-confirmed file list verbatim, byte
for byte, before any edits. Commit/record this copy as its own step so the
diff in Phase 2 shows only intentional migration changes, not
copy-plus-edit conflated together.

### Phase 2 — Mechanical API migration

Apply the renames in §3.1 (`molar_tolerance`→`tolerance`,
`relative_molar_tolerance`→`relative_tolerance`). Verify every renamed
attribute actually exists and does what the old one did via a live
`hasattr()`/behavior check in the new environment before trusting the
rename — this project has direct, recent experience with silent
attribute-shadowing (setting a nonexistent attribute doesn't error, it
just does nothing) being the exact failure mode a "should be
straightforward" rename can hide.

### Phase 3 — Redesign the convergence/acceptance logic (not mechanical — needs decisions, see §6)

Replace every `.converged`-based check with a real acceptance predicate.
This is the part of the migration that matters most and is not a
find-and-replace: `.converged` being gone forces `rectification_column.py`
to decide, for the first time as an explicit policy rather than trusting a
flag, what "good enough to accept" means. Round 6/7 established the
components this predicate needs (§6); this phase wires them into the
production class's actual solve path (`_solve_composition_targets()` or
equivalent), not a diagnostic script sitting beside it.

### Phase 4 — Unit-level verification

Re-run the equivalent of round 6/7's sweep (a smaller grid is fine, per
the working pattern already established — 176 points was sufficient to
get a stable, cross-validated compliance-rate estimate) against the
**migrated `RectificationColumn` class itself**, not the standalone
`MESHDistillation` calls the round 6/7 scripts used directly. This closes
a real gap: round 6/7 validated the *solver*, not the *production
wrapper*, and the wrapper is exactly what Phase 2/3 changes.

### Phase 5 — Integration verification (gated on Phase 4 showing the two-feed column is actually usable)

Run `ethanol_only_mesp_cornstover_full_scenario_ii.py --two-feed` end-to-end
inside the fork environment — the flag is required; without it the driver
exercises `RectificationColumnBD`, not the migrated class, and this phase
would silently test nothing. Compare key outputs (condenser duty, achieved
purity, overall MESP) against a known-good `--two-feed` run from the
pinned `py39`/2.44.3 environment for the same scenario. A unit passing in
isolation and a multi-unit recycle system converging together are not the
same claim — this project's own evidence trail (checklist item 9, process
isolation; the recycle-loop-breaking bug found earlier when an adapter
used a frozen `Stream` instead of a live `Mixer`) is a direct precedent
for why this step cannot be skipped **if** Phase 4 justifies reaching it.
If Phase 4 shows the two-feed column is still not reliable enough to be
worth integrating, stop there — Phase 5 is not owed just because Phase
1–4 happened.

### Phase 6 — Decision point

Given Phase 4 (and Phase 5, if reached) results, decide: is the two-feed
column now usable at all; if so, does it warrant ever becoming the
default (a separate, larger decision than this document scopes); or does
it stay a documented, available-but-not-default `--two-feed` option.
Not pre-decided by this document.

---

## 6. The acceptance predicate — open design decisions, not yet resolved

This is the crux of Phase 3 and should be resolved *before* implementation
starts, per this doc's purpose. Round 6/7 established four independent
signals, each catching a distinct failure mode the others miss:

| Signal | Threshold used in round 6/7 | Catches |
|---|---|---|
| `y_mass >= GATE_THRESHOLD` | 0.80 | Genuinely poor separations |
| `y_mass < AZEOTROPE_SENTINEL` | 0.999 (real azeotrope ≈0.959 at 3.1 atm; sentinel set generously above it) | Phantom-perfect-split (0 occurrences post-migration, but the mechanism — `_run_decoupled_KTvle`'s empty-liquid→dew-point substitution — is confirmed still present in the new code, just less exposed) |
| `ethanol_recovery >= MIN_RECOVERY` | 0.50 | Near-zero-distillate collapse (still occurs post-migration, 3.6–9.1%) |
| `residual() <= RESIDUAL_THRESHOLD` | 1e-2 (bimodal gap is stark: good solves ~1e-5–1e-7, bad ones often >1, some >1e5) | Unconverged-but-plausible-looking output (13–14% of raw "compliant" results before this check was added — this was found *after* an initial headline number had to be walked back, so treat it as load-bearing, not optional) |

**Open questions this document does not resolve:**

1. **What happens when the predicate fails?** Round 6/7 scripts just
   recorded and moved on (diagnostic context). Production code cannot do
   that — options: (a) retry with different solver settings (untested —
   round 5's neighbor-K-seeded continuation made things *worse* on the old
   solver; whether the same holds on the new solver's algorithm cascade is
   unknown and would need its own small validation before trusting it),
   (b) raise an explicit exception rather than silently returning a bad
   result, (c) fall back to the old solver/API as a secondary attempt. No
   recommendation made here — this is a real product decision, not an
   engineering detail.
2. **Are these four thresholds right for production, or just for this
   diagnostic sweep?** They were tuned for a clean binary Water/Ethanol
   feed at 3.1 atm. If the fork is meant to generalize beyond this exact
   system, the azeotrope sentinel in particular is system-specific and
   would need re-deriving for any other chemical system this class is
   used for elsewhere in the codebase.
3. **Timeout policy.** The 12–13% timeout rate observed used a 25s
   per-point hard cap tuned for a diagnostic sweep prioritizing throughput.
   Production code solving one column, once, has a different cost/benefit
   for a longer cap — this needs its own decision, not inheriting the
   sweep script's value by default.

---

## 7. Residual risks, stated plainly

- **The root mechanism is still in the code.** `_run_decoupled_KTvle`'s
  `if bottom.isempty(): ... dew_point` substitution is confirmed present,
  unchanged, in the current biosteam release, including inside the new
  default `inside out` algorithm's `bubble point` decomposition mode. The
  migration is riding on the new algorithm cascade making this branch far
  less likely to become the *final* answer — that's a reasonable inference
  from the evidence, not a guarantee, and near-zero-collapse still showing
  up post-migration is consistent with the mechanism not being gone.
- **New failure modes need production-grade handling, not just detection.**
  High-residual and timeout together were ~25–27% of points in the round
  6/7 samples. Detecting them (§6) is necessary but not sufficient without
  §6 question 1 being resolved.
- **Dependency fragility.** The numpy/scipy/numba pin chain required for
  this environment is tight (numpy exactly compatible with both scipy
  ≥2.0 and numba ≤2.2 simultaneously) and will need re-verification on any
  future `pip install --upgrade` of anything in this environment.
- **Operational note, not a design risk:** large validation sweeps in this
  session were killed by the execution environment at inconsistent
  durations (27 min once, 175 min another time) for reasons outside this
  investigation's visibility. Phase 4/5 verification runs should keep the
  incremental-checkpoint-per-config pattern already used in round 6/7's
  scripts, and should be scoped small per the same lesson (a 176-point
  sweep was sufficient to get a stable estimate; there is no evidence a
  1,332-point sweep added meaningfully more confidence than the smaller
  one — the two independent runs agreed to within 1.5 percentage points).

---

## 8. Acceptance criteria for calling this migration done

1. Every file in the Phase-0-confirmed list imports and runs under
   `py312_biosteam_latest` with zero `AttributeError`s traceable to the
   old API.
2. `rectification_column.py`'s core solve path has an explicit, documented
   acceptance predicate (§6) wired in — not left implicit via a flag that
   no longer exists.
3. §6 question 1 (failure policy) has an actual answer implemented, not a
   TODO.
4. Phase 4 unit-level re-verification, run against the *migrated
   production class*, reproduces a compliance rate consistent with round
   6/7's ~26–28% (same order of magnitude; exact match not expected given
   different grids).
5. Phase 5 integration run completes end-to-end and its key outputs are
   compared, explicitly and in writing, against a pinned-environment
   baseline for the same scenario — not just "it ran without crashing."
6. `Pellet/` is byte-for-byte unchanged; `git diff` (or equivalent) against
   the pre-migration state of that directory is empty.

---

## 9. What this document is deliberately not doing

It is not estimating a timeline, not picking the §6 failure policy, not
confirming which driver script is canonical (Phase 0's job), and not
claiming this fixes the Q1 duty finding. Each of those is either a Phase-0
output or a decision for whoever reviews this doc to make explicitly,
rather than something to infer from the fact that a migration is happening.
