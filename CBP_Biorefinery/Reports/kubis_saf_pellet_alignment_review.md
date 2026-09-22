# Review brief: Kubis SAF pellet-scenario files (feedstock → SAF uncertainty analysis)

**Date written:** 2026-09-10
**Author of the files under review:** Claude (Cowork session), at Kay's request
**Purpose of this document:** hand a second reviewer (human or agent) everything needed to check the four new files below for correctness and for consistency with prior, already-validated runs — before the 2,000-sample Monte Carlo is actually run.

## 1. Why this needs a second look

`kubis_saf_biorefinery.py` is the first script in this codebase to combine `build_etj=True` (the full feedstock→ethanol→ETJ→SAF pipeline) with the Tier A and Tier B Scenario II live splices. Every prior validated run of Tier A/B (`ethanol_only_mesp_cornstover_full_scenario_ii.py`, `ethanol_only_uncertainty_cornstover.py`) used `build_etj=False` — ethanol as the priced end product, no ETJ system constructed at all. That combination has now been smoke-tested once and it converged end-to-end (`[Tier A] Full system re-simulation after splices: SUCCESS`, `[Tier B live splice] Full system re-simulation: SUCCESS`), but "it ran without crashing" is not the same as "the physics and economics are right." One run is not enough evidence to trust before spending Monte Carlo compute on it.

## 2. Files under review

| File | Lines | Role |
|---|---|---|
| `kubis_saf_biorefinery.py` | 120 | Builds Kubis-basis corn stover biorefinery with `build_etj=True`, applies pellet scenario + Tier A + Tier B splices, solves SAF MSSP. |
| `kubis_saf_price_params.py` | 78 | Electricity/pellet/ethanol-co-product/RN/RD/H2 price parameters + ethanol-split-fraction parameter + equipment-cost widening. |
| `kubis_saf_reaction_params.py` | 81 | R337 (CBP) fermentation/solubilization conversions + R201/R202 (ETJ) conversions + catalyst prices + renormalization specs. |
| `kubis_saf_uncertainty.py` | 114 | Ties the above into a `bst.Model`, defines MSSP/IRR/payback/SAF-production metrics, runs LHS sampling. |

All four live in `Cornstover/Pellet/` alongside the files they were adapted from.

## 3. Numbers from the one smoke-test run so far (2026-09-10)

These are the only real data points that exist right now. Treat them as a single sample, not a validated baseline.

| Quantity | Value | Source |
|---|---|---|
| SAF MSSP, build_etj=True, **before** pellet scenario/Tier A/B | $5.422/gal | printed by `build_integrated_biorefinery()` itself, inside `kubis_saf_biorefinery.py`'s call |
| SAF MSSP, build_etj=True, **after** pellet + Tier A + Tier B | $4.852/gal | printed at the end of `build_kubis_saf_biorefinery()` |
| Reduction from pellet co-product + Scenario II | ~10.5% | derived |
| Biogas boiler/turbine split (Tier A) | 61% / 39% | printed during Tier A |
| NG makeup, actual simulated draw | 0.0 kg/hr, $0.00M/yr | printed during pellet scenario application |
| Tier B condenser duty | 221,638,268 kJ/hr | printed during Tier B |
| Tier B condenser duty vs Kubis reference (84.9M kJ/hr) | **2.61x** | derived |
| Real beer feed to Tier B (s33) | 427,972 kg/hr, 107.2°C | printed during Tier B topology check |
| Ethanol through beer stripper | 21,367 kg/hr in/out (99.24% recovery to overhead) | printed during Tier B |
| Rectification recovery (single-feed adapter) | 99.84% to overhead | printed during Tier B |

## 4. Priority item: condenser duty ratio looks different from the prior validated figure

This is the single most important thing to chase down before trusting the SAF numbers.

Kay's prior corn stover work (ethanol-only, `build_etj=False`, same pellet scenario, same Tier A/B splices) found the Tier B condenser duty converging to **271,342,136 kJ/hr, a 3.20x ratio** against Kubis's 84.9M kJ/hr reference, after the CO2-scrubber-loop fix. This run — same feedstock, same pellet scenario, same Tier A/B splice code, the *only* difference being `build_etj=True` instead of `False` — came back at **221,638,268 kJ/hr, a 2.61x ratio**. That is an 18% drop in the ratio from a change that, by the system's topology, should not touch Tier B at all: `Splitter_ETJ` sits downstream of the finished `ethanol_product` stream, splitting it toward ETJ vs. direct sale, while Tier B's rectification/stripper train sits entirely upstream of that split. Nothing in Tier B's own code branches on `build_etj`.

Two explanations are plausible and need to be told apart:

1. **Real, benign sensitivity.** The beer feed composition/mass reaching Tier B in this run (21,367 kg/hr ethanol) is close to but not identical to whatever the prior 3.20x run saw — small upstream differences (e.g., from WWTC now receiving ETJ wastewater when `build_etj=True`, which could very slightly perturb a recycle loop feeding back toward fermentation) could put the rectification column at a different point on its reflux/boilup curve. The column's own documentation already discloses non-monotonic composition-target convergence in parts of its operating range, so a small feed change producing a large duty change is not inherently implausible.
2. **A real bug or unaccounted interaction.** Something about `build_etj=True`'s system-path construction (order of unit compilation, recycle convergence, or how `WWTC`'s new ETJ-wastewater inlet is wired) is silently changing conditions upstream of Tier B in a way it shouldn't.

**What to check:** re-run `ethanol_only_mesp_cornstover_full_scenario_ii.py` (`build_etj=False`) fresh, right now, with the exact same pellet price and Tier A/B flags as the `kubis_saf_biorefinery.py` smoke test, and diff the two runs unit-by-unit on: the real beer feed stream (s33) mass and composition into Tier B, the achieved `y_top`/`x_bot` values Tier B's rectification reports (its own `tier_b_result['achieved_y_top']`/`['achieved_x_bot']` keys — note `kubis_saf_biorefinery.py` does not currently print these, only the underlying `tier_b_live_splice_cornstover.py` module's own condenser-duty print reaches the console; pull the rest straight from `tier_b_result`), and the condenser duty itself. If the beer feed is materially different between the two runs, trace that difference back through R337/WWTC. If the beer feed is essentially identical but the column still lands at a different duty, that points at real column sensitivity rather than a build_etj-specific bug, and the 3.20x-vs-2.61x figures both become legitimate operating points rather than one being "right" and the other "wrong."

## 5. File-by-file checklist

### `kubis_saf_biorefinery.py`

- Confirm `tier_a_report` and `tier_b_result` are actually inspected, not just checked for `.get('applied')`/`.get('resimulate_ok')` — pull `tier_b_result['achieved_y_top']`, `['achieved_x_bot']`, `['condenser_Q_kJ_per_hr']` and compare against the 0.925/0.0005/84.9M-kJ/hr Kubis targets the same way `print_full_scenario_ii_report()` does, since this script currently reports none of that.
- Verify `build_integrated_biorefinery(cepci=KUBIS_CEPCI_2019, cornstover_price=KUBIS_CORNSTOVER_PRICE_USD_PER_KG, build_etj=True)` is actually redundant with the function's own defaults (both now equal the corrected wet-basis `0.0717561` figure) rather than silently overriding it with a stale value — confirm `KUBIS_CORNSTOVER_PRICE_USD_PER_KG` (imported from `scenario_ii_integration_driver_cornstover.py`) still equals the function's own default at the time this runs; the two constants living in two files is a duplication risk if one gets corrected and not the other.
- The sys.path bootstrap block was copied from `ethanol_only_mesp_cornstover_full_scenario_ii.py` verbatim (same reversed-insertion-order fix for the `_HERE`-vs-`_SHARED` priority bug documented there). Confirm this file doesn't need `_SHARED` (Poplar's `scenario_ii_implementation/`) for anything `cbp_etj_biorefinery_cornstover_kubis.py` itself doesn't already pull in directly — if it's dead weight, fine, but worth confirming it isn't silently shadowing a Pellet-local file the way that bug once did.

### `kubis_saf_price_params.py`

- **Ethanol co-product price parameter is likely inert.** `build_integrated_biorefinery`'s default `ethanol_split=1.0` sends 100% of recovered ethanol to ETJ, leaving `ethanol_product`'s direct-sale stream at (or near) zero flow. `add_price_parameters` unconditionally registers a price parameter on it regardless. This shouldn't break anything (an isolated price parameter on a zero-flow stream just doesn't move any metric), but confirm that's actually the case rather than silently contributing spurious variance to the LHS design, and consider gating it the same way the ethanol-split parameter itself is gated (`if SPLIT_LB < baseline_split < SPLIT_UB`).
- The RN/RD/Hydrogen_In price-parameter loop defines `set_stream_price` fresh each iteration with `_s=stream` as the default-argument closure fix — verify (e.g. by printing `model.parameters` and their bound streams) that all three actually ended up as three *distinct* registered parameters rather than three parameters all quietly closing over the same final loop variable. The default-argument pattern should prevent this, but it's exactly the kind of Python closure bug worth a second pair of eyes on.
- Bounds check: `_ELECTRICITY` bounds (0.0641–0.1798) and pellet bounds (0.050/0.180/0.331) were copied from `ethanol_only_uncertainty_cornstover.py` as-is. Confirm these Hafi-sourced bounds are still the right choice for a SAF-basis run rather than something that should be re-derived for this specific system.

### `kubis_saf_reaction_params.py`

- The renormalization-spec loop (`for reactor, groups in ((FE.R337, ...), (FE.R202, ...))`) defines `_renorm` fresh each iteration and immediately decorates it with `@reactor.add_specification(run=False)`, closing over `_groups=groups`. Confirm both specs actually landed on their respective reactors as distinct callables (not the second overwriting the first) — check `FE.R337.specifications` and `FE.R202.specifications` after `add_reaction_parameters()` runs.
- `FE.R202.reaction` iteration builds each parameter's `element=` label as `f'Oligomerization {rxn.reactant} (R202)'`. Confirm `rxn.reactant` renders as a clean chemical name (e.g. `'Ethylene'`) and not an object repr — `gsa_saf_hafi.py`'s older version went out of its way to string-parse a clean label from the reaction's stoichiometry string instead of using `.reactant` directly, which suggests this was already a known gotcha worth re-checking here.
- R201/R202/R203 catalyst price bounds use `UNCERTAINTY_LB_MULT`/`UNCERTAINTY_UB_MULT` (±10% generic) rather than the specific WPU-index-derived bounds `gsa_saf_hafi.py` sourced for R201/R202/R203 catalyst costs elsewhere in this codebase. Confirm ±10% generic is an acceptable simplification here versus pulling in the same sourced bounds.

### `kubis_saf_uncertainty.py`

- The purge list (`{'SAF', 'ethanol_product', 'pellet_bagged'}` plus `'Electricity'`) is broader than `ethanol_only_uncertainty_cornstover.py`'s own purge list (which only purges `ethanol_product`, `pellet_bagged`, and `Electricity` — no `SAF`, since that script never builds a SAF stream at all). Confirm `load_default_parameters` actually auto-registers a `SAF` stream price parameter in the `build_etj=True` case (it should, since SAF is a priced product stream) and that purging it is correct — it's the solved metric target here, same reasoning as `ethanol_product` in the ethanol-only script.
- Confirm the metric evaluation order is preserved end-to-end: `get_MSSP` must run (and therefore call `tea.solve_price`) before `get_IRR` on every sample, exactly as documented in the metric ordering comment. `bst.Model` evaluates metrics in registration order, so as long as `get_MSSP` stays the first `@model.metric` and nothing reorders `model.metrics` later, this holds — but it's a silent-failure-prone assumption worth a reviewer explicitly confirming rather than trusting the comment.
- The `ConvergenceModel.load_responses` monkeypatch is copied verbatim from `ethanol_only_uncertainty_cornstover.py`, which documents this as a real, disclosed BioSTEAM 2.44.3 bug workaround for *that* system's recycle-loop reconfiguration. Confirm the same shape mismatch actually occurs for the `build_etj=True` system (it very likely does, since `M_ETJ_WWT` rewiring `WWTC.ins[0]` is exactly the kind of connection-change `gsa_saf_hafi.py` already documented triggering this same bug for the SAF-pathway system) rather than assuming it transfers over unchanged.

## 6. Cross-checks against prior non-pellet-adjacent validated runs

Beyond the pellet-on/pellet-off comparison in Section 4, these figures from this run should be compared against the historical, already-validated ethanol-only Kubis-basis runs (documented in project notes) to sanity-check that adding `build_etj=True` didn't quietly change anything upstream of the ETJ split:

- Biogas boiler/turbine split: this run's 61%/39% matches the previously validated figure on both poplar and corn stover ethanol-only runs — this is a good sign of internal consistency and is not itself in question.
- NG makeup: this run shows 0.0 kg/hr actual draw, where the ethanol-only corn stover Tier A/B validation (with pellet scenario, without ETJ) found a persistent ~9,909 kg/hr ($16.39M/yr) NG makeup that was called out as an open, unexplained, feedstock-independent gap versus Kubis's zero-NG design. Going from ~9,900 kg/hr to 0 kg/hr by only adding `build_etj=True` is a large, unexplained swing in the same direction as this document's main open question (Section 4) and should be investigated together with it, not treated as a separate, unrelated improvement — it's more likely both symptoms trace back to the same upstream difference between the two build configurations.
- R337 design results, glucan/xylan feed masses, and the general CBP-side numbers printed early in the run should match the equivalent prints from a `build_etj=False` run on the same feedstock exactly, since the CBP reactor sits well upstream of any ETJ-related wiring.

## 7. How to reproduce

```
cd "Cornstover/Pellet"
python kubis_saf_biorefinery.py                 # single build_etj=True smoke test (already run once)
python ethanol_only_mesp_cornstover_full_scenario_ii.py   # the build_etj=False comparison point for Section 4
```

Both should be run back-to-back in fresh interpreter sessions (BioSTEAM keeps global registry state) with identical `pellet_price` before diffing any numbers.

Once Section 4's discrepancy is resolved (or explained and accepted), the intended next step is:

```
python kubis_saf_uncertainty.py     # full LHS Monte Carlo, N=2000 by default
```

## 8. Bottom line for the reviewer

The pipeline runs and converges. The specific number that needs resolving before the Monte Carlo is trusted is the Tier B condenser duty ratio (3.20x historically vs 2.61x here) and its very likely companion, the NG-makeup swing to zero — both point at the same upstream difference between `build_etj=True` and `build_etj=False`, and until that's traced to its source, the $4.852/gal SAF MSSP figure should be treated as provisional.
