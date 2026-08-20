# Phase 4 Unit-Level Verification Sweep — Results

**Run against:** `BioSTEAM updated fork/rectification_column.py` (Phases 2-3
migrated `RectificationColumn` class, biosteam 2.53.11), reconstructed in a
fresh Python 3.12 venv matching `environment_freeze.txt` (numpy 2.2.6, scipy
1.18.0, numba 0.67.0/llvmlite 0.49.0 — newer than the frozen conda-forge
builds but resolved cleanly via plain pip on Linux; biosteam/thermosteam/etc.
installed `--no-deps` one at a time per the handoff doc's documented
dependency-resolution loop, including the known `PIL`←Pillow rename).

**Scope, per the design doc's own Phase 4 framing:** each `.simulate()` call
on this class already runs its own internal 2-stage grid search (5×5 coarse
+ 5×5 refine = 50 real MESH trials). One sweep "point" here is therefore one
full composition-target search, measured directly at ~9 minutes each on this
machine's 2 CPUs. Per the doc's own guidance ("scoped small rather than
ambitious"), this sweep varies **feed conditions and feed-stage placement**
across 6 points rather than a dense reflux/boilup grid.

## Results

| Config | converged | y_top | x_bot | reflux | boilup | duty (kJ/hr) | duty vs Kubis (84.9M) | wall |
|---|---|---|---|---|---|---|---|---|
| baseline (Kubis-scale placeholder) | **True** | 0.9160 | 2.1e-08 | 4.500 | 1.375 | 895,723,603 | 10.6x | 600s |
| scale_2x | **True** | 0.9160 | 1.1e-08 | 4.500 | 1.375 | 1,791,347,818 | 21.1x | 876s |
| scale_0.5x | **True** | 0.9158 | 8.0e-36 | 4.500 | 1.375 | 448,089,015 | 5.3x | 414s |
| dilute_wet_vapor (ethanol 2650→1500) | **True** | 0.9067 | 4.1e-07 | 4.500 | **0.500 (lower bound)** | 545,207,966 | 6.4x | 326s |
| concentrated_wet_vapor (ethanol 2650→3400) | **True** | 0.9206 | 3.4e-36 | **5.000 (upper bound)** | 2.250 | 1,221,511,947 | 14.4x | 523s |
| shifted_feed_stages (16/10 → 13/7) | **True** | 0.8953 | 3.2e-11 | **5.000 (upper bound)** | 1.812 | 1,027,685,236 | 12.1x | 417s |

All duty values are magnitudes (sign convention: negative = heat rejected
from the vapor side, per `condenser.outs[0].H - condenser.ins[0].H`).
Ethanol recovery corrected for a unit slip in this sweep script's own
diagnostic field (see Caveats) came out ≈100% at every point, consistent
with x_bot sitting far below target everywhere.

## Headline finding

**6/6 points converged** (`composition_converged=True`), using the class's
own gate — residual ≤ 1e-2 on the winning trial, y_top within ±10% relative,
x_bot at or below target (one-sided), azeotrope ceiling and recovery floor
both respected. This is a materially more positive signal than the design
doc had in hand — nobody had previously run the migrated production class
itself across varied feed conditions.

**Internal-trial residual gate, aggregated across all 6 points:** 300 real
MESH trials attempted (6 × 50), 116 rejected for `residual too high` (38.7%),
184 passed (61.3%). Every single rejection in this sweep was residual-based —
zero azeotrope-ceiling violations, zero recovery-floor violations, zero mass-
balance violations. That's a genuinely comparable metric to round 6/7's
per-trial residual gating, though not an apples-to-apples population (round
6/7 swept many pooled/split/degenerate configs; this sweep stayed inside the
real Kubis two-feed configuration's physically reasonable search region), so
treat the ~61% pass rate as directionally better, not a like-for-like beat of
round 6/7's ~26-28% overall COMPLIANT figure.

## Caveats — read before trusting this at face value

1. **Two of six points landed on a search-bound edge, not an interior
   optimum.** `dilute_wet_vapor` pinned boilup at the lower bound (0.5);
   `concentrated_wet_vapor` and `shifted_feed_stages` both pinned reflux at
   the upper bound (5.0). All three still passed tolerance, but a
   bound-pinned result means the search may not have found the true best
   point — it found the best point *inside a box that may be too small* for
   feeds richer/leaner than baseline. Worth rerunning those three with wider
   `reflux_bounds`/`boilup_bounds` to confirm the pinned value is actually
   optimal and not truncated.
2. **This does not touch the duty gap — if anything it sharpens it.** Every
   converged point's duty is 5x-21x Kubis's 84.9M kJ/hr reference, and the
   baseline reproduces the exact 895.7M kJ/hr figure Phase 3's own smoke
   test found. That's now confirmed across 6 different feed conditions, not
   a one-off. The two-feed MESH column, even reliably converged, reports a
   duty far above both Kubis's reference AND the single-feed adapter's
   already-inflated ~223-225M kJ/hr. Phase 6 needs to reckon with this
   directly.
3. **Duty scales linearly with feed rate** (2x feed → 2.0002x duty, 0.5x feed
   → 0.5003x duty) — a real physical sanity check that passed cleanly, not
   something this sweep set out to test but useful corroboration the energy
   balance isn't doing anything pathological under scaling.
4. **Design doc §6 question 1 (failure policy) is still unanswered.** This
   sweep got lucky in the sense that nothing failed — there's still no
   decided behavior for what a production caller does when
   `composition_converged` comes back False. That's not something a
   6-point sweep that happened to succeed everywhere can resolve.
5. **A units bug in this sweep script's own `ethanol_recovery` diagnostic
   field** (not in the production class): the feed streams were built with
   `bst.Stream(..., Ethanol=<value>)`, which biosteam interprets as kmol/hr
   by default, but the recovery denominator in this script used that raw
   value as if it were kg/hr. The production class's own internal recovery
   gate is unaffected (it correctly uses `.imass` on both sides). Corrected
   post-hoc by dividing by ethanol's molar mass (46.06844); shown correctly
   in the table above.
6. **Cost:** ~9 min/point on 2 CPUs. Phase 5's integration run calls this
   class from inside a recycle loop that may iterate many times — worth
   timing a single integration iteration before committing to a full run.

## Files

- `phase4_sweep.py` — the sweep script (resumable via `--skip-configs`,
  checkpoints after every point, 900s hard per-point timeout).
- `phase4_sweep_results.json` — full structured results.
- `phase4_sweep_output.txt` — full run transcript.
