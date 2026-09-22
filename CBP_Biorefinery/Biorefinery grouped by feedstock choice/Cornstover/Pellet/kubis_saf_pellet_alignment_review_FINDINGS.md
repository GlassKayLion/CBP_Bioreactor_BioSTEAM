# Second-reviewer findings: Kubis SAF pellet-scenario files

**Date:** 2026-09-10
**Reviewer:** Claude (Cowork session), second pass at Kay's request
**Reviewing:** the four files and claims in `kubis_saf_pellet_alignment_review.md` (the handoff brief), against the actual source in `Cornstover/Pellet/` and its supporting modules.

**Bottom line up front:** the checklist items in Section 5 are mostly correct as stated, and I confirmed most of them directly against the source. But two of them turned out to be more (or less) serious than the brief suspected — see 1 and 3 below. Section 4's condenser-duty discrepancy is **not resolved** — that requires actually running `ethanol_only_mesp_cornstover_full_scenario_ii.py` with `build_etj=False`, which I could not do from this environment (details at the end). I'd hold the Monte Carlo until at minimum the R202 labeling bug (item 1) is fixed and Section 4 is run.

---

## 1. FIXED (2026-09-10): R202 oligomerization parameters got identical, colliding labels

This is the most important thing I found. In `kubis_saf_reaction_params.py`:

```python
for rxn in FE.R202.reaction:
    ...
    @model.parameter(element=f'Oligomerization {rxn.reactant} (R202)', kind='coupled', ...)
    def set_olig(X, _rxn=rxn):
        _rxn.X = X
```

I traced `FE.R202.reaction` back to its definition in `ATJ/atj_saf/atj_bst/etj_no_facilities.py`:

```python
oligomerization_rxn = bst.ParallelReaction([
    bst.Reaction('2Ethylene,g -> Butene,g',        reactant='Ethylene', ...),
    bst.Reaction('3Ethylene,g -> Hex-1-ene,g',     reactant='Ethylene', ...),
    bst.Reaction('5Ethylene,g -> Dec-1-ene,l',     reactant='Ethylene', ...),
    bst.Reaction('9Ethylene,g -> Octadec-1-ene,l', reactant='Ethylene', ...),
])
```

All four reactions share `reactant='Ethylene'` by construction (that's the whole point of the renormalization spec — they compete for the same Ethylene pool). So `rxn.reactant` returns the literal string `'Ethylene'` for **all four** loop iterations, and all four `@model.parameter(...)` calls register with the **identical** `element='Oligomerization Ethylene (R202)'`. There is nothing in the four parameters' labels to tell the C4H8, C6H12, C10H20, and C18H36 selectivity parameters apart in `model.parameters`, the model table, or the Spearman rank-correlation output.

This reframes checklist item 2 under `kubis_saf_reaction_params.py`. The brief worried `rxn.reactant` might render as an ugly object repr instead of a clean name — it doesn't; it renders as the perfectly clean string `"Ethylene"`. The actual problem is the opposite: it's *too* clean and *too* identical. This is exactly why `gsa_saf_hafi.py`'s older version bothered to parse the label out of the stoichiometry string instead:

```python
_label = str(_olig_rxn).split('->')[1].strip().split(',')[0].strip()
```

— that parses the **product** (`Butene`, `Hex-1-ene`, etc.) out of each reaction's stoichiometry, which *is* unique per reaction, specifically to avoid this collision.

**Fix applied:** `kubis_saf_reaction_params.py`'s R202 loop now computes `_product_label = str(rxn).split('->')[1].strip().split(',')[0].strip()` the same way `gsa_saf_hafi.py` does, and uses that in the `element=` label instead of `rxn.reactant`. Syntax-checked (`python3 -m py_compile`) after the edit; a backup of the pre-fix file was saved alongside it as `kubis_saf_reaction_params.py.bak_pre_r202_label_fix`. This has not been runtime-verified against a live `bst.Model` (no BioSTEAM install in the environment that made this edit) — worth a quick `[p.name for p in model.parameters if 'Oligomerization' in str(p.element)]` check next time you're in your own environment, to confirm the four labels now read `Oligomerization Butene (R202)`, `Oligomerization Hex-1-ene (R202)`, `Oligomerization Dec-1-ene (R202)`, `Oligomerization Octadec-1-ene (R202)`.

## 2. FIXED (2026-09-10): `kubis_saf_biorefinery.py` didn't inspect Tier B's own diagnostics

```python
if not tier_b_result.get('applied') or not tier_b_result.get('resimulate_ok', True):
    print("  WARNING: ...")
```

That's the entire check. I confirmed `tier_b_live_splice_cornstover.py`'s return dict does carry `'achieved_y_top'`, `'achieved_x_bot'`, and `'condenser_Q_kJ_per_hr'` (lines 1185–1188), so the data is there for the taking — `kubis_saf_biorefinery.py` just never pulls it in or compares it against the 0.925 / 0.0005 / 84.9M kJ/hr Kubis targets the way `ethanol_only_mesp_cornstover_full_scenario_ii.py`'s `print_full_scenario_ii_report()` does for the ethanol-only case.

**Fix applied:** `kubis_saf_biorefinery.py` now prints `tier_b_result['achieved_y_top']`/`['achieved_x_bot']` against the 0.925/0.0005 targets and `['condenser_Q_kJ_per_hr']` against the 84.9M kJ/hr Kubis reference (same `_KUBIS_REFERENCE_CONDENSER_DUTY_KJ_PER_HR` constant and print format `print_full_scenario_ii_report()` uses), right after the existing `applied`/`resimulate_ok` warning check. Syntax-checked; backup saved as `kubis_saf_biorefinery.py.bak_pre_tierb_diag_fix`.

## 3. Confirmed, and better news than the brief expected: the `_SHARED` sys.path entry is not dead weight — it's load-bearing

I checked whether `cbp_etj_biorefinery_cornstover_kubis.py` needs anything from `Poplar/scenario_ii_implementation/` (`_SHARED`) — it doesn't, directly. But `scenario_ii_integration_driver_cornstover.py` (which `kubis_saf_biorefinery.py` also imports) pulls in eight modules that exist **only** under `_SHARED`, with no local copy anywhere in `Cornstover/`, `Cornstover/Pellet/`, or `Cornstover/BioSTEAM updated fork/`:

`elevated_pressure_steam.py`, `clean_steam_generator.py`, `pasteurization_feed_pump.py`, `pasteurization_steam_heater.py`, `feedwater_preheater.py`, `biogas_boiler_turbine_split.py`, `biogas_gas_turbine.py`, `capex_installation_factor_fix.py`.

So `_SHARED` is required, not optional. Separately, four *other* filenames really do exist in both places (`beer_stripper_column.py`, `co2_scrubber_flash_train.py`, `rectification_column.py`, `rectification_column_binarydistillation_adapter.py`) — these are the ones the "silently shadowing a Pellet-local file" footgun is actually about. I traced the `sys.path.insert(0, ...)` loop's reversed-order logic by hand: the final priority order is `_CORNSTOVER_DIR > _CBP_BIOREFINERY > _ATJ_ROOT > _HERE (Pellet) > _SHARED`. Since `_HERE` outranks `_SHARED`, all four of those locally-overridden files resolve to the Pellet-local, corn-stover-basis copy, not the Poplar one. This is correct as written — no action needed here, just don't remove `_SHARED` thinking it's unused.

## 4. Confirmed: `cornstover_price` redundancy is not a stale-value risk right now

`build_integrated_biorefinery`'s own default is `0.0717561`. `KUBIS_CORNSTOVER_PRICE_USD_PER_KG` (imported from `scenario_ii_integration_driver_cornstover.py`) is defined as `81.37 / 907.18474 * 0.80`, which evaluates to `0.07175605709593395` — the same value to 6 significant figures. So the explicit keyword argument in `kubis_saf_biorefinery.py` is indeed currently redundant with the function default, exactly as the brief guessed. The duplication-drift risk the brief flagged is still real as a maintenance concern (two independent places someone could update one and not the other) — I'd suggest having one import the other — but there's no live bug today.

## 5. FIXED (2026-09-10): the ethanol co-product price parameter was inert, as suspected

`build_integrated_biorefinery`'s default is `ethanol_split=1.0`, and `kubis_saf_biorefinery.py` never overrides it. Inside the build:

```python
_effective_ethanol_split = ethanol_split if build_etj else 0.0   # = 1.0 here
...
split = {'Ethanol': 1.0 - _effective_ethanol_split}              # = {'Ethanol': 0.0}
```

So `Splitter_ETJ` sends 0% of recovered ethanol to the direct-sale `ethanol_product` stream. The isolated price parameter `add_price_parameters` registers on it doesn't move any metric — confirmed inert, matching the brief's assessment. **Fix applied:** the parameter is now gated behind the exact same `if SPLIT_LB < baseline_split < SPLIT_UB:` condition `set_ethanol_split` already uses (the `etoh_idx`/`baseline_split` computation was moved up so both parameters can share it) -- when the default `ethanol_split=1.0` leaves `ethanol_product` at ~zero flow, neither parameter registers; when a caller runs the model with a less extreme split, both register together. Syntax-checked; backup saved as `kubis_saf_price_params.py.bak_pre_inert_eth_gate_fix`.

## 6. Confirmed: RN/RD/H2 price parameters and the R337/R202 renormalization specs are three (and two) genuinely distinct closures

Both loops use the `def f(..., _x=loop_var): ...` default-argument pattern, which binds `_x` to that iteration's value at function-*definition* time, not at call time — the classic late-binding closure bug does not apply here. I don't have a running BioSTEAM to print `model.parameters` and `reactor.specifications` and confirm at runtime, but this is a correct, standard pattern and I'd expect three distinct RN/RD/H2 parameters and two distinct (R337, R202) renormalization specs. If you want this runtime-verified rather than just read-verified, that's a 5-second check once you're back in the actual environment (`[p.name for p in model.parameters if 'price' in p.name.lower()]`).

## 7. Confirmed: electricity and pellet price bounds match `ethanol_only_uncertainty_cornstover.py` exactly

`0.0641`/`0.1798` (electricity) and `0.050`/`0.180`/`0.331` (pellet) are identical, character-for-character, between the two files. Whether they're the *right* bounds for a SAF-basis run is a judgment call for you/Dr. Shi, not something I can settle by reading code — but there's no transcription drift.

## 8. Correction to the brief: the "WPU-index-derived" catalyst bounds don't actually exist anywhere

Checklist item 3 under `kubis_saf_reaction_params.py` says the R201/R202/R203 catalyst price bounds use generic ±10% "rather than the specific WPU-index-derived bounds `gsa_saf_hafi.py` sourced ... elsewhere in this codebase." I checked `gsa_saf_hafi.py` directly — its own R201/R202/R203 catalyst price parameters *also* use the plain `UNCERTAINTY_LB_MULT`/`UNCERTAINTY_UB_MULT` (±10%) multiplier, the identical pattern:

```python
_lb = _cp0 * UNCERTAINTY_LB_MULT
_ub = _cp0 * UNCERTAINTY_UB_MULT
```

`WPU0613` (the PPI series the brief may be thinking of) appears exactly once in `gsa_saf_hafi.py`, in the references docstring, and is never actually used in any bound calculation in that file. The WPU-derived bounds that do exist in the codebase (`$0.331/kg`, WPU0812) are for the **pellet** price, not the ETJ catalysts. So there's nothing to "pull in" here — `kubis_saf_reaction_params.py`'s ±10% catalyst bounds are already consistent with the one other place in the codebase that sets them. No action needed; the checklist item's premise doesn't hold up.

## 9. Confirmed: the purge list, metric ordering, and monkeypatch in `kubis_saf_uncertainty.py` are all correct

- Purge list `{'SAF', 'ethanol_product', 'pellet_bagged'}` + `'Electricity'` is a strict superset of `ethanol_only_uncertainty_cornstover.py`'s `{'ethanol_product'}` + electricity + pellet — consistent with `build_etj=True` actually constructing a priced `SAF` stream that needs purging (since `SAF` is the solved metric target here, same reasoning as `ethanol_product` there).
- `get_MSSP` is registered before `get_IRR` via `@model.metric`, matching the documented requirement. I couldn't independently verify BioSTEAM's registration-order guarantee against source (no BioSTEAM install in this environment — see below), but this matches the pattern in the validated ethanol-only script, so it's internally consistent.
- The `ConvergenceModel.load_responses` monkeypatch (the stub function body and the `try/finally` restore) is verbatim identical to `ethanol_only_uncertainty_cornstover.py`'s version. Since the brief's own reasoning for why this bug should transfer (the `WWTC.ins[0]` rewiring via `M_ETJ_WWT` being exactly the kind of connection change that triggers it) is sound and I have no evidence against it, I'd treat this as correctly carried over.

## 10. Section 4 (condenser duty 3.20x vs 2.61x) and Section 6 cross-checks: **not resolved**

The brief's own prescribed fix for this — re-run `ethanol_only_mesp_cornstover_full_scenario_ii.py` (`build_etj=False`) fresh and diff it unit-by-unit against the `build_etj=True` smoke test — requires actually executing BioSTEAM simulations. I could not do that from here: the device shell this session can reach is a lightweight Linux VM with Python 3.10 and no scientific stack installed, not the environment (Python ≥3.12, `biosteam==2.53.11` plus the custom fork/local unit files) your `py312_biosteam_latest_environment_freeze.txt` shows you actually use. Installing a from-scratch stack here wouldn't reliably reproduce your exact environment and risks giving you numbers that don't actually match your setup, so I didn't attempt it.

What I *could* do without running anything: I traced `WWTC`'s wiring in `cbp_etj_biorefinery_cornstover_kubis.py`. When `build_etj=True`, ETJ wastewater is mixed into `WWTC.ins[0]` via a new `M_ETJ_WWT` mixer (lines ~993–1008); `WWTC` itself is patched (`FE.WWTC._check_run = lambda: None`) and described in-code as "a legacy unit." I did not find an explicit `WWTC.outs[...]` stream that recycles treated water back upstream toward fermentation within this file — if that's the whole picture, hypothesis 2 in the brief (something in `build_etj=True`'s construction changing upstream conditions) would seem structurally more likely than hypothesis 1 (a WWTC-recycle-mediated benign sensitivity), simply because I don't see the recycle path hypothesis 1 would need. But BioSTEAM systems can also form recycle loops implicitly through shared stream objects elsewhere in the flowsheet that wouldn't show up in this one file, so I'd treat this as a lead, not an answer — it doesn't replace the actual diff the brief calls for.

**What I'd suggest:** either (a) you run the two scripts yourself (`kubis_saf_biorefinery.py` already ran once; run `ethanol_only_mesp_cornstover_full_scenario_ii.py` with the same pellet price) and send me the printed `tier_b_result` dict (or the full stdout) from both, and I'll do the unit-by-unit diff the brief describes, or (b) if you'd like me to try setting up the real environment in a session that can install biosteam ≥2.53 on Python 3.12 with network access, I can attempt it, but I'd want to flag that risk of subtle mismatch against your actual working setup up front rather than hand you numbers I can't vouch for.

---

## Summary table

| # | Item | Verdict |
|---|---|---|
| 1 | R202 oligomerization parameter labels (`rxn.reactant`) | **Fixed 2026-09-10** — now labeled by product, not shared reactant |
| 2 | `kubis_saf_biorefinery.py` doesn't inspect Tier B diagnostics | **Fixed 2026-09-10** — now prints y_top/x_bot/condenser Q vs. Kubis targets |
| 3 | `_SHARED` sys.path entry | Confirmed load-bearing (not dead weight) — 8 modules only live there |
| 4 | `cornstover_price` default redundancy | Confirmed — matches to 6 sig figs, no drift today |
| 5 | Ethanol co-product price parameter inert | **Fixed 2026-09-10** — now gated on the same split-range condition |
| 6 | RN/RD/H2 + renorm closures distinct | Correct pattern (read-verified, not runtime-verified) |
| 7 | Electricity/pellet bounds copied correctly | Confirmed, byte-for-byte match |
| 8 | R201/R202/R203 catalyst bounds vs. "WPU-derived" bounds | **Brief's premise doesn't hold** — `gsa_saf_hafi.py` uses the same ±10% |
| 9 | Purge list / metric order / monkeypatch | Confirmed correct and consistent |
| 10 | Section 4 condenser duty discrepancy | **Unresolved — needs an actual run, not available in this environment** |

#1, #2, and #5 are now fixed (worth a quick runtime spot-check per above, next time you're in your own environment). #10 is still an open physics/bug question the brief itself said should gate the Monte Carlo — that's the one remaining thing before the 2,000-sample compute budget gets spent.
