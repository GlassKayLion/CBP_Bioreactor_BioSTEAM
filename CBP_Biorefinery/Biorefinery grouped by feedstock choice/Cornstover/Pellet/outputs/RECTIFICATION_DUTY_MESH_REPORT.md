# Rectification Duty and MESH Instability — Investigation Report

## Status summary

| Question | Outcome | Confidence |
|---|---|---|
| Q1 — Rectification condenser duty / R_min (Pair A) | CONFIRMED (ACCEPT) | high |
| Q2 — MESH comparison: real feed vs clean binary feed (Pair B) | ESCALATED — unresolved | n/a (closest claim unvalidated) |
| Q3 — MESH instability / non-monotonic, "irreproducible" convergence (Pair C) | ACCEPT_NARROWED | medium |

---

## Q1 — Rectification condenser duty

### Finding
R_min = 7.286 (driving R = 8.743 and the 2.63x condenser-duty inflation vs. Kubis's 84.9 million kJ/hr) is a real, correctly-computed McCabe-Thiele result for the actual feed BioSTEAM sees in this model: a single, **pooled** feed at only 10.93 mol% (23.7 wt%) ethanol, essentially saturated/slightly-superheated vapor (q = -0.00057, phase='g', V=1.0). The graphical pinch occurs at x_Rmin = 0.0106 (where the near-horizontal q-line crosses the equilibrium curve), and the line from that pinch (0.0106, 0.109) to the target overhead point (0.8283, 0.8283) has slope m = 0.8793, giving Rmin = m/(1-m) = 7.286 exactly.

The root cause is **not** azeotrope proximity of y_top per se, but that `rectification_column_binarydistillation_adapter.py` merges Kubis's two physically separate feeds — the beer-stripper wet-ethanol vapor and the mol-sieve reject — into ONE combined feed via an internal `bst.Mixer` before a single-feed `BinaryDistillation` column. Kubis's real design instead injects these two streams at separate stages (16 and 10 of a 24-stage column). This collapses a degree of freedom, forcing the pooled ~24 wt% feed to be separated up to 92.5 wt% in one column, which mechanically requires a much higher reflux — consistent with a prior, independently-found 3.20x condenser-duty inflation for the same adapter.

### Evidence
- **Source read**, `biosteam/units/distillation.py` (2.44.3, `_run_McCabeThiele`, lines ~1279-1362): the exact q_line/brentq pinch algorithm BioSTEAM uses to compute `Design['Minimum reflux']`.
- **Script output**, `/tmp/reproduce_rmin.py` (full integrated biorefinery, `run_resimulate=True` through Tier A and Tier B live splices): live values zf=0.109303, q=-0.00057357, y_top=0.828300, x_bot=0.000196; hand-reproduction of BioSTEAM's own formula gives x_Rmin=0.010555, y_Rmin=0.109246, m=0.879314, Rmin=7.285932 — exact match (6 decimals) to `Design_results['Minimum reflux']`. Confirms the single feed reaching the column is 23.67 wt%/10.93 mol% ethanol vapor.
- **Source read**, `HANDOFF_two_feed_rectification_column.md` (lines 53-55, 78-135): documents Kubis's real design feeding stages 16 and 10 separately, and independently diagnoses the same adapter's feed-pooling as removing a degree of freedom, previously found to cause 3.20x condenser-duty inflation (272,020,284 vs 84,900,000 kJ/hr reference).
- **Source read**, `rectification_column_binarydistillation_adapter.py` (lines 92-126): confirms the constructor wires `bst.Mixer(ins=[vapor_feed, sieve_recycle])` into a single `BinaryDistillation(ins=self._mixer-0, ...)` — architecturally guaranteeing one pooled feed.
- **Script output**, `/tmp/check_azeotrope_bp.py`: azeotrope location is ~0.895 mole (1 atm) and ~0.905 mole (3.1 atm) — essentially pressure-insensitive — ruling out pressure-shifted-azeotrope as the driver.

### Independently verified by
Validator reran `/tmp/reproduce_rmin.py` and `/tmp/check_azeotrope_bp.py` from clean processes; both matched the inspector's numbers exactly. Confirmed biosteam 2.44.3 source at the cited lines matches verbatim. Verified the HANDOFF doc quotes and the adapter's Mixer→BinaryDistillation wiring exist verbatim. Confirmed the correct (patched) Pellet-directory adapter module is the one actually loaded, not a stale Poplar-directory duplicate. Ran a falsification test: recomputed Rmin analytically at fixed q/y_top while sweeping zf from 0.0106 to 0.6 — Rmin fell monotonically from 84.0 to ~1.05-1.15, exactly reproducing 7.286 at the live zf=0.1093, confirming zf (feed dilution from pooling) is the dominant, quantitatively-controlling variable rather than azeotrope proximity of y_top.

### What this does NOT establish
- Whether the resimulation run that produced this evidence is bit-for-bit identical to whatever produced the originally seeded 223.4M kJ/hr / R=8.743 figures; a separate unit-level discrepancy (222,589,798 J/hr on-unit vs 223,388,802 kJ/hr splice-reported) remains unresolved and is a distinct open thread.
- Independent verification of Kubis et al.'s stage/feed-location claim (stages 16 and 10 of 24) against the primary source PDF — this relies on a secondary transcription in the project's HANDOFF document.
- What Rmin/duty a corrected two-feed (or two-injection-point) column would actually produce — the mechanism that *produces* the current high Rmin is shown, but not that fixing feed staging would bring duty down to Kubis's 84.9M kJ/hr specifically; other factors (is_divided=True vs CMO, k=1.2 tuning, unrealistic sieve-recycle placeholder flow) were not quantified.
- Independent resolution of whether Kubis's 92.5% target is mass or mole basis — relies on the HANDOFF document's quoted passage, not the primary Kubis paper.
- Line-by-line verification of BioSTEAM's `get_feed_quality()` for this specific multi-stream feed's phase/enthalpy handling — q=-0.00057 was taken at face value from the live column object.

---

## Q2 — MESH comparison (real feed vs clean binary feed)

### Finding
**Unresolved / escalated for human review.** No sealed, validator-accepted finding exists for this question. The closest available claim (Round 2 inspector, never substantively validated) is:

> Holding feed composition, total feed mass, N_stages, per-stage pressure profile, MESH solver settings, and the VLE/activity-coefficient (DortmundActivityCoefficients Gamma) model all identical, the azeotrope-violating y_top=1.0000/x_bot=0.000000 pathology is reproduced specifically by feeding the column at TWO separate feed stages (e.g. production spacing 15/9, or adjacent 12/11) rather than pooling the same material into ONE feed stage (which never exceeds y_top=0.8806 across 16 grid points tested). The effect is non-monotonic in feed-stage separation (maximum separation 23/0 gives the mildest result, 0.6323), and is confirmed not to be explained by (a) feed composition/pressure, (b) a different Gamma model or numeric VLE output between the clean 2-chemical and real multi-chemical thermo (verified bit-identical), or (c) the `converged` flag being trivially/incorrectly satisfied (all 64 tested points across both benign and pathological outcomes report converged=True with near-zero mass-balance error). Net: two-feed-stage MESH topology, not feed identity or VLE model choice, is the reproducible differentiator, but the exact geometric/topological condition (why 15/9 and 12/11 trigger it while 23/0 and pooled do not) is not pinned down.

This claim was **not accepted** as a sealed finding because no round produced a validator that both engaged substantively and recorded a coherent checklist/falsification result: Round 1's validator returned verdict=REJECT but with placeholder/non-substantive content ("reproduction_notes": "test", checklist "a": "pass"), so it cannot be treated as a genuine methodological objection; Round 2 sharpened the claim but the Round 2 validator call itself failed outright ("validator call failed after retries") — no verdict, checklist, or falsification attempt was ever produced for the strongest version of the claim.

### Evidence
(Reported here only as context for the unresolved claim above — none of this has passed independent validation.)
- `pairB_round2_feedstage_spacing.py`: controlled A/B/C/D comparison (pooled vs. adjacent-split vs. production-split vs. extreme-split feed stages) on identical clean binary feed mass/composition; pooled config never exceeded y_top=0.8806, while adjacent (12,11) and production (15,9) splits reached y_top up to 0.9998–1.0000, and extreme split (23,0) stayed mild (0.6323).
- `pairB_round2_gamma_identity_and_azeotrope_check.py`: confirmed the Gamma class and its numeric output are bit-identical between the clean 2-chemical and real multi-chemical thermo, and that this Gamma model's own bubble-point curve at 3.1 atm never exceeds y=0.9891 — so the split-feed y_top=1.0000 result is a genuine violation of the model's own physics.
- `rectification_column.py` (lines 512-529) docstring: independently documents the project's own prior discovery of the same y_top→1.0/x_bot→0 pattern across a stage-count sweep, describing it as a known, recurring MESH artifact.

### Independently verified by
Not independently verified. Round 1's validator pass was placeholder text and cannot be relied upon as either confirmation or refutation. Round 2 had no validator pass at all (call failed after retries).

### What this does NOT establish
- Why two-feed topology specifically (as opposed to "more than one feed stage" generically) triggers the pathology — only 4 of many possible feed-stage-pair combinations were tested, and the effect is non-monotonic in stage separation (adjacent and production spacing trigger it; maximal separation does not).
- Whether the documented real-feed pressure mismatch elsewhere in this repo (sieve recycle at 1.6 atm feeding a stage forced to 3.1+ atm) is an additive, real-feed-specific co-factor — this was deliberately held constant across all tested configs and so was neither tested nor ruled out as a contributor in the real (non-clean-binary) system.
- Any mechanistic (rather than empirical/correlational) explanation from tracing the MultiStageEquilibrium fixed-point iteration itself.
- Any validated conclusion at all — this entire section reflects an escalated, human-review-pending question, not an accepted finding.

---

## Q3 — MESH instability

### Finding (ACCEPT_NARROWED — narrowed claim only, per validator's Round 3 narrowing)
The core mechanism is verified and reproducible: BioSTEAM 2.44.3's `MultiStageEquilibrium.converged` flag (set only at `phase_equilibrium.py:1515/1536`, read nowhere else in the package) cannot distinguish a physically valid VLE fixed point from a degenerate one. Because every trial column in `RectificationColumn`'s search is a fresh, cold-started object with no continuation between neighboring (N_stages, reflux, boilup) points, the search can and does land on mutually inconsistent, sometimes azeotrope-violating fixed points as N_stages varies. This is deterministic per-point (confirmed 3/3 and 2/2 identical across independent fresh processes), so the "irreproducibility" referenced in the original question really means **attractor-sensitivity to which grid point is evaluated**, not stochastic noise.

This mechanism is now confirmed to occur **within the actual production default search bounds** (reflux 1.0-5.0, boilup 0.5-4.0), not only at the inspector's original out-of-bounds reflux=6/boilup=5 probe point.

However, per the validator's explicit narrowing, two qualifications apply:
1. The headline artifact (`probe_mesh_unphysical_convergence.py`, reflux=6.0/boilup=5.0) technically demonstrates the phenomenon only in the raw, unguarded engine at settings **outside** the documented production bounds — suggestive of, but not by itself proof of, behavior in the actual guarded production search path.
2. Neither the inspector's evidence nor the validator's supplementary in-bounds test reproduces or explains the specific "~95% of grid points converging cleanly" statistic from the original question — the guarded in-bounds search instead showed non-uniform, often much lower (11%–89%) raw converged fractions and guard-rejected (`composition_converged=False`) outcomes rather than "converging cleanly." The provenance of the "~95%" figure and its connection to this mechanism remains unestablished.

A prior Round 2 hypothesis — that a `MESHDistillation._setup()` caching defect (silently resetting `maxiter`/`fallback_maxiter`/tolerances to biosteam's weak defaults when a persistent column's reflux/boilup are mutated post-construction) explains the pattern — was confirmed as a **real, reproducible biosteam defect** but was **rejected as the causal explanation**: `RectificationColumn._run()` always delegates to `_solve_composition_targets`, which rebuilds the answer from protected, freshly-constructed trial columns and overwrites the persistent object's corrupted state every cycle, rendering the defect functionally inert on physical outputs; and `stage_count_sweep.py`, the actual source of the "~95%" statistic, never triggers the defect at all (calls `_solve_composition_targets` directly, not `.simulate()`, and its trial objects never have reflux/boilup reassigned post-construction).

### Evidence
- **Script output**, `probe_mesh_unphysical_convergence.py` (fresh script this round): with identical feeds, reflux=6.0, boilup=5.0, maxiter=300, varying only N_stages (24,30,40,50,60), `converged=True` at every point while y_top is wildly non-monotonic and hits exactly 1.000000 at N=50 with distillate collapsed to 2.77 kg/hr out of 273,155 kg/hr feed (recovery 0.0000) — a mass balance that closes exactly despite being thermodynamically impossible.
- Same script run 3x as independent OS processes: bit-for-bit identical output at N=50 each time — ruling out stochastic/process-level nondeterminism.
- **Source read**, `rectification_column.py` lines 388-436 (`_trial_column`) and 512-529 (guard docstring): every grid-search trial is a brand-new cold-started object (no warm start between neighboring points); the project's own docstring independently documents having previously observed this exact degenerate pattern (y_top up to 1.0000, x_bot=0.000000 at 30-60 stages) before guards were added.
- **Validator's own falsification test** (`validator_falsify_guarded_search.py`): ran the actual guarded production entry point (`_solve_composition_targets`, default bounds, N_stages=24 and 50) — reproducible across 2 independent runs. Found the phenomenon recurs in-bounds (N=50: only 1/9 coarse grid points numerically converged, 8/9 rejected by azeotrope-ceiling or recovery guards), supporting the general mechanism, but the observed converged fractions (11%-89%, non-uniform by stage count) do not match a stable "~95%" rate, and the guarded search's own composition criterion reports failure (`composition_converged=False`) rather than "converging cleanly."
- **Validator's rejection of the Round 2 caching-defect hypothesis**: direct instrumented test (`/tmp/verify_c_production_path.py`) of calling `.simulate()` twice on the same persistent production-style column confirmed the caching reset does fire (maxiter drops 200→10) but produced bit-for-bit identical `composition_converged`/y_top/x_bot results across both calls, because `RectificationColumn._run()` overwrites the corrupted self-state with a freshly-solved, protected `trial_best` object every cycle before anything downstream reads it.

### Independently verified by
Validator reran `probe_mesh_unphysical_convergence.py` 3x as independent processes: byte-identical to the inspector's reported table each time. Confirmed via package-wide grep that `MultiStageEquilibrium.converged` is set only at the two cited lines and read nowhere else in installed biosteam 2.44.3. Confirmed `rectification_column.py`'s cited lines match verbatim, and that the trial-column construction path always has `args == self._last_args` at construction (so the Round 2 caching-defect branch never fires there). Independently ran the guarded production search itself (`validator_falsify_guarded_search.py`) as a genuine falsification attempt, twice as separate processes with identical results, which both closed a self-identified gap (confirms the mechanism operates in-bounds) and surfaced a real, reported discrepancy against the "~95%" framing in the original question.

### What this does NOT establish
- The exact internal numerical mechanism (K-value extrapolation error, ill-conditioned Jacobian near flooding, or genuine bifurcation of the true nonlinear MESH equations) that produces the degenerate near-zero-distillate fixed point — only the RectificationColumn/converged-flag-level phenomenon was demonstrated, not biosteam's internal numerics.
- Whether the fully guarded production search, run end-to-end across multiple stage counts inside a live, fully-resimulated multi-unit System, still ends up non-monotonic after guard rejection — the evidence is at the RectificationColumn/isolated-search level, not inside a live recycle-converged biorefinery.
- Whether the guarded search picks systematically different "best" points across repeated runs at the same stage count when reflux/boilup bounds or grid resolution are held fixed (determinism was checked at the raw fixed-point level, not through the grid-search entry point).
- A precise, confirmed link between this mechanism and the specific "~95% of grid points converging cleanly" statistic from the original question — this connection remains unestablished (see narrowing above).
- Whether a similarly degenerate fixed point exists strictly inside the production default bounds using the exact same reflux/boilup values as the original headline artifact (reflux=6.0/boilup=5.0 is outside those bounds; the validator's supplementary in-bounds test used different values and found a qualitatively similar but quantitatively different signature).

---

## Hypotheses eliminated

- **Azeotrope proximity of y_top as the primary driver of R_min=7.286** (Pair A) — ruled out: the McCabe-Thiele pinch point (x_Rmin=0.0106) is far from the azeotrope region (~0.90-0.905 mole); a zf-sweep (feed composition) at fixed q/y_top reproduces Rmin monotonically and quantitatively, while azeotrope location is essentially unchanged by pressure.
- **Pressure (3.1 atm) shifting the ethanol-water azeotrope enough to explain high R_min** (Pair A) — ruled out: `BubblePoint` scan shows azeotrope at ~0.895 mole (1 atm) vs ~0.905 mole (3.1 atm), a negligible shift.
- **Enforced Rmin floor (self._Rmin=0.01) silently clamping/overriding the computed value** (Pair A) — ruled out: hand-reproduced Rmin (7.285932) matches Design_results exactly, well above the floor.
- **A different Gamma/VLE model between the clean 2-chemical and real multi-chemical thermo explaining the MESH azeotrope-violating results** (Pair B, unvalidated round 2) — reported as tested and ruled out (Gamma class and numeric output confirmed bit-identical), though this claim itself was never independently validated.
- **Trivial/incorrectly-satisfied `converged` flag as the sole explanation of the Pair B pathology** (Pair B, unvalidated round 2) — reported as ruled out (all 64 tested points, benign and pathological, report converged=True with near-zero mass-balance error), but again unvalidated.
- **Severity scaling monotonically with feed-stage separation** (Pair B, unvalidated round 2) — reported as ruled out (max separation 23/0 gave the mildest result, not the worst), but unvalidated.
- **`MESHDistillation._setup()` reflux/boilup caching defect as the cause of Pair C's non-monotonic/irreproducible pattern** (Pair C) — the defect itself is real and reproducible, but was eliminated as the causal explanation: the validator's direct falsification test showed the persistent object's corrupted state is always overwritten by a protected `trial_best` object before being read, and the actual script (`stage_count_sweep.py`) that produced the "~95%" statistic never triggers the defect at all.
- **Stochastic/process-level nondeterminism (BLAS races, hash-seed effects) as the source of Pair C's "irreproducibility"** (Pair C) — ruled out: identical inputs produce bit-for-bit identical outputs across independent fresh processes (3/3 and 2/2); the true source is attractor-sensitivity to grid point, not run-to-run noise.
- **Genuine physical multiplicity of VLE steady states (not a code artifact) as the explanation for divergence with different initial guesses** (Pair C, round 2 line of reasoning) — the divergence mapped exactly onto two deterministic code branches (guess equals final value vs. not) rather than a continuum of physically-motivated solution branches.

---

## Cross-pair contradictions

None detected. Pair A's finding concerns the single-feed `BinaryDistillation` adapter and its `R_min`/reflux; Pair B's (unvalidated) closest claim and Pair C's accepted finding both concern the separate two-feed `MESHDistillation`/`RectificationColumn` pathway. All three converge on a consistent higher-level theme — that feed-pooling/feed-staging structure and the `converged` flag's inability to certify physical validity are recurring, related failure modes across both the BinaryDistillation and MESH pathways — but none of the accepted or escalated claims directly conflict with one another.

---

## Flagged for human review

### Pair B — MESH comparison (real feed vs clean binary feed)
**Status:** ESCALATED_FOR_HUMAN_REVIEW

**Why unresolved:** Round 1's validator returned a verdict (REJECT) but its content is placeholder/non-substantive text ("reproduction_notes": "test", "falsification_attempt": "test", checklist "a": "pass") — i.e., no real independent reproduction or falsification test was actually recorded despite verdict=REJECT, so round 1's rejection cannot be treated as a genuine methodological objection; it is uninterpretable as evidence against the claim. Round 2 sharpened the claim (ruling out Gamma-model mismatch and trivial-convergence-flag explanations) and submitted stronger controlled A/B/C/D evidence, but the round 2 validator call itself failed outright ("error": "validator call failed after retries") — no verdict, no checklist, no falsification attempt was ever produced for the strongest version of the claim. There is therefore no round in which a validator both (a) engaged substantively and (b) recorded a coherent checklist/falsification result. Additionally, the inspector's own round 2 known_gaps flag that (i) only 4 of many possible feed-stage-pair combinations were tested, so the precise topological trigger condition is unproven beyond correlation, (ii) the real-feed pressure-mismatch hypothesis (sieve recycle at 1.6 atm feeding a stage forced to 3.1+ atm, noted elsewhere in this repo's RECTIFICATION_DUTY_MESH_REPORT.md) was deliberately held constant across configs and thus neither tested nor ruled out as an additive real-feed-specific factor, and (iii) no line-by-line trace of the MultiStageEquilibrium fixed-point iteration was done to mechanistically explain why two-feed topology diverges — the finding remains an empirical correlation, not a derived mechanism.

**What would settle it:** Two concrete follow-ups would settle this: (1) Re-run the round-2 validator (or a fresh validator) specifically against pairB_round2_feedstage_spacing.py and pairB_round2_gamma_identity_and_azeotrope_check.py with a real, substantive falsification attempt — e.g., independently re-execute both scripts, and additionally sweep feed_stages over a denser set of stage-pair combinations (all (i,j) pairs with i,j in {0,4,8,12,16,20,23}, ~21 pairs x the same 16-point reflux/boilup grid) to determine whether the trigger condition is "more than one feed stage" generically or a specific spacing/location interaction (e.g. proximity to the top rectifying section) — this directly resolves inspector's round-2 known_gap (ii). (2) Separately, re-run the SAME two-feed vs pooled A/B comparison but with the sieve-recycle feed stage's pressure deliberately set to its real-world 1.6 atm (rather than held identical at 3.1 atm as round 2 did) to test whether the documented cross-repo pressure-mismatch (RECTIFICATION_DUTY_MESH_REPORT.md) is an additive/necessary co-factor for the real-feed case specifically, or whether topology alone (as shown with matched pressures) is fully sufficient. Together these two runs (est. 1-2 short Python scripts, reusing existing harness) would let a validator issue a real checklist-backed ACCEPT/ACCEPT_NARROWED/DISPROVED instead of the placeholder round-1 verdict and the missing round-2 verdict.

**Cost estimate:** Low-to-medium: roughly 2-4 hours of compute/engineer time — two new Python scripts reusing the existing RectificationColumn/MESHDistillation harness already built in rounds 1-2 (dense feed_stages-pair sweep: ~21 pairs x 16 grid points = 336 column solves; one pressure-mismatch variant re-run of the existing 4-config A/B/C/D script), plus one real validator pass with an actual falsification attempt and checklist against both existing and new evidence.

---

## Provenance

- **biosteam version:** 2.44.3 (installed at `/Users/kmg6685/.conda/envs/py39/lib/python3.9/site-packages/biosteam`)
- **Repo path:** `/Users/kmg6685/BioSteam_Testing/LCA_TEA_SAF/Biosteam-LCA-TEA-JF/Code_In_Development/Lee Lynd 2017 Validation Case Studies/CBP_Bioreactor_BioSTEAM/CBP_Biorefinery/Biorefinery grouped by feedstock choice/Cornstover/Pellet`
- **Rounds used per pair:**
  - Pair A (R_min / condenser duty): 1 round, ACCEPT (high confidence)
  - Pair B (MESH comparison): 2 rounds, escalated for human review — no accepted round
  - Pair C (MESH instability): 3 rounds, ACCEPT_NARROWED (medium confidence)
- **Report generated:** 2026-08-14
