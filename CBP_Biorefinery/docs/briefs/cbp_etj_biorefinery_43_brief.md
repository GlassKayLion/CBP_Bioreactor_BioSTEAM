# Brief — `cbp_etj_biorefinery_43.py`

> Location: `CBP_Biorefinery/Biorefinery grouped by feedstock choice/Cornstover/cbp_etj_biorefinery_43.py`

---

## 1. Purpose and rationale

This module **builds, simulates, and prices the integrated CBP + ETJ
biorefinery for SAF production from corn stover** — *without* the
2025-USD inflation correction layer that the
`_inflation_adjusted` sibling adds.

It is the **parent / baseline version** of
`cbp_etj_biorefinery_cornstover_inflation_adjusted.py`. The two scripts
share an identical skeleton — same path bootstrap, same constants, same
22-step build sequence, same `Visualization_SAF` helper, same
`__main__` runner — but `_43` accepts whatever stream prices
`Build_Flowsheet()` and `create_etj_system_no_facilities` provide
(NREL 2007$ × blanket WPU0613 factor, and Hafi ~2022$ catalyst/product
prices respectively).

Use `_43` when you want:

- A baseline TEA on the *pre-correction* price basis to **diff against**
  the inflation-adjusted MSSP.
- The minimum-friction version that does not touch any catalyst, NG, or
  feedstock price after the parent build.
- The historical / archival version that the inflation-adjusted file
  was forked from.

Use the inflation-adjusted sibling when you need 2025$ MSSP for
publication.

---

## 2. What this module does (and does NOT do) relative to its IA sibling

| Aspect | `_43` (this file) | `_inflation_adjusted` sibling |
|---|---|---|
| CBP stream price corrections (DAP, CSL, NaOH, denaturant) | **none** | Multipliers applied (1.1037 / 0.6553 / 0.9013 / 0.5163) |
| ETJ catalyst price corrections (R201/R202/R203) | **none** | Set to 31.02 / 184.31 / 68.74 USD/kg |
| Natural gas price | not overridden (uses `Build_Flowsheet` default) | `FE.BT.natural_gas_price = 0.1768` (2025 MHHNGSP) |
| Feedstock price | `70 / 907.15` USD/kg (2022$ /ton, no inflation) | × 172.287/289.609 (WPU012202 2022→2025) |
| ETJ product prices | `Hydrogen_In=8.46, RN=0.71, RD=1.888` (2022$) | `11.038, 0.5228, 1.1959` (2025$) |
| Electricity price default | `0.0813` USD/kWh (EIA 2024) | `0.08608` USD/kWh (EIA 2025 avg) |
| Output directory | `Output/CBP_ETJ/` | `Output/CBP_ETJ_IA/` |
| `__all__` | `('build_integrated_biorefinery',)` | identical |
| `Visualization_SAF` | identical | identical |
| `__main__` runner | identical (delegates to `gsa_saf.py`) | identical |

Everything else — utility-agent injection, WWT wiring, `_check_run`
patch, splitter ordering, `dehyd_recycle` seeding, custom heating /
refrigerant agents, OSBL list, area grouping — is **bit-for-bit
identical** between the two files.

---

## 3. Module-level constants

| Name | Value | Meaning |
|---|---|---|
| `ethanol_density_kgL`   | `0.789` | kg/L pure ethanol |
| `liter_per_gallon`      | `3.78541` | L/gal |
| `ethanol_density_kggal` | `~2.987` | kg/gal |
| `operating_hours`       | `8410` | hr/yr — Lynd 2017 Table S.1 |
| `SAF_density_kgL`       | `0.755` | kg/L — ASTM D7566 Annex A5 ATJ-SPK midpoint |
| `SAF_density_kggal`     | `~2.858` | kg/gal |
| `_HERE`, `_CBP_BIOREFINERY`, `_ATJ_ROOT`, `_OUTPUT_DIR` | Path objects | Bootstrap-resolved repo locations |
| `__all__` | `('build_integrated_biorefinery',)` | Public API |

`_OUTPUT_DIR` resolves to `CBP_Biorefinery/Output/CBP_ETJ/` (no `_IA`
suffix — this is the key filesystem distinction from the inflation-adjusted
script).

---

## 4. Functions

### 4.1 `_find_ancestor_with_file(start, sentinel) -> Path`

Identical to the helper in every other script in this codebase: walks
upward (max 10 hops) until a directory containing `sentinel` is found.
Used at module import to put `CBP_Biorefinery/` and `ATJ/` on
`sys.path`. Raises `FileNotFoundError` if no ancestor is found.

| Param | Type | Description |
|---|---|---|
| `start` | `pathlib.Path` | Starting point (`Path(__file__).resolve().parent`). |
| `sentinel` | `str` | File/dir name to search for. |

**Returns:** `Path` of the first ancestor containing `sentinel`.

---

### 4.2 `build_integrated_biorefinery(...) -> dict`

End-to-end constructor for the integrated CBP + ETJ biorefinery on
**inherited (pre-correction) pricing**.

#### Parameters

| Param | Type | Default | Meaning |
|---|---|---|---|
| `feedstock_total_flow` | `float` | `104229.16` | Cornstover feed kg/hr — Lynd 2017 Table S.1. |
| `X_substrate` | `float` | `0.95` | Fractional substrate conversion at CBP reactor. |
| `cepci` | `float` | `800` | 2024 annual avg; restored after `load_process_settings()` resets to 525.4. |
| `electricity_price` | `float` | `0.0813` | USD/kWh — EIA 2024. |
| `cornstover_price` | `float` | `70 / 907.15 * 345.735/366.724` | USD/kg — $70/dry ton (2022$ BTR) inflated to 2024$ via WPU0613. Set by `Build_Flowsheet()`; `_43` does not override it further. |
| `ethanol_split` | `float` | `0.50` | Fraction of recovered ethanol routed to ETJ. |
| `include_blowdown_recycle` | `bool` | `False` | Reserved/future use. |

#### Returns

`dict` with keys: `sys, cbp_sys, etj_sys, tea, F, baseline, areas,
AllAreas, MSSP_gal, ethanol_price_gal, SAF_stream, WWTC`.

Same shape as the inflation-adjusted variant. See
`inflation_cornstover_brief.md` §4.2 for full key-by-key descriptions.

#### Exceptions

- `ValueError` if `Build_Flowsheet()` returns other than 4 or 5 values.
- `AttributeError` / `KeyError` on optional stream lookups are
  **swallowed silently** — the price-setting blocks are defensive so
  missing streams do not abort the build.

#### Execution flow (numbered to match in-file comments)

1. **`Build_Flowsheet()`** — runs the NREL CBP template. Returns
   `(df, teA, cbp_sys, FE, baseline)` (or 4-tuple older variant).
2. **Restore CEPCI and electricity price** (twice — once at step 2, once
   at step 6; both before any simulation).
3. **(No CBP stream inflation block.)** This is the central difference
   from the IA sibling.
4. **Tighten WWT convergence.** `fixed-point, maxiter=1000, mol=10` on
   the WWT sub-system (via `cbp_sys.find_system(FE.R602)` or fallback to
   `FE.WWTC`).
5. **`cbp_sys.simulate()`** — must happen before splitter construction.
6. **Splitter_ETJ.** `bst.units.Splitter(ins=FE.stream.ethanol,
   outs=('ethanol_product', 'etj_feed'),
   split={'Ethanol': 1.0 - ethanol_split})`. Ethanol price copied from
   the parent stream onto `outs[0]`.
7. **`create_etj_system_no_facilities(ins=splitter.outs[1])`** — Hafi
   ETJ with no facilities (CBP supplies BT / CWP / CT / PWC / ADP / CIP).
8. **(No ETJ catalyst inflation block.)** Catalyst prices retain their
   `etj_settings` 2022$ defaults.
9. **Spec patches on `H302` / `H303`.** Identical to IA sibling: clear
   the original `add_specification(run=False)` spec; set
   `run_after_specifications = True`; register a new spec that forces
   `outs[0].phase = 'l'` post-run. Suppresses `UnitInheritanceError` in
   BioSTEAM ≥ 2.53.
10. **Seed `dehyd_recycle`.** `imol['g','Ethanol'] = 1e-6` so the
    rigorous mixer downstream produces a `MixedStream` on iteration 1
    (avoids R201 phase mismatch).
11. **ETJ wastewater wiring.** `bst.units.Mixer('M_ETJ_WWT', ...)`
    combines the existing `WWTC.ins[0]` with `FE.H602.outs[0]` (which
    aggregates flash_1 + D201 + D202 bottoms via an internal `WW_mixer`).
    `FE.WWTC.ins[0]` is rewired to the mixer outlet.
12. **ETJ waste gases → BT.** Three-tier lookup: (1) `FE.stream.search('etj_waste_gases')`
    by stream ID; (2) `FE.unit.S203.outs[1]` direct unit reference (S203 is always
    `psa_splitter` per `etj_no_facilities.py:176`); (3) scan `etj_sys.outs` for IDs
    containing `'waste'` or `'gas'`. If all three fail, raises `RuntimeError` — the run
    does not continue with a disconnected BT inlet.
13. **Custom utility agents** with unique IDs that survive
    `load_process_settings` resets:
    - `cbp_etj_furnace` — Methane @ T=1500 K, T_limit=450 K,
      phase='g', `heat_transfer_efficiency=0.85` (for ETJ furnaces
      H201/H202/H204).
    - `cbp_etj_refrigerant` — Ethylene @ T=170 K, T_limit=None,
      phase='l' (latent path for the ~208 K H301 naphtha condenser).
    Both reuse existing thermo if present, else build a minimal
    `tmo.Thermo` on the fly.
14. **`splitter.simulate()`** → **`etj_sys.simulate()`**.
15. **Restore electricity price** (third time — ETJ settings may have
    touched it).
16. **WWTC second-pass.** `M_ETJ_WWT.simulate()` then
    `FE.WWTC.simulate()` so wastewater accounting reflects ETJ inputs.
17. **Integrated system.** `bst.System('Integrated_system',
    path=tuple([cbp_sys, splitter, etj_sys, M_ETJ_WWT, FE.WWTC]))`.
    Before `WWTC` is added, `FE.WWTC._check_run = lambda: None` is
    patched (instance-scoped) to suppress `UnitInheritanceError` from
    `WastewaterSystemCost._run`'s side-effects.
18. **ETJ product prices** (2022$ defaults — the only "set" block in
    this script):
    - `Hydrogen_In.price = 8.46`
    - `RN.price = 0.71`
    - `RD.price = 1.888`
19. **TEA.** `create_etj_tea(integrated_sys, OSBL_units=(...))` with
    OSBL list `(WWTC, CWP, CT, PWC, ADP, T701, T702, P701, P702, M701,
    FWT, CSL_storage, DAP_storage, BT)`.
20. **MSSP.** `tea.solve_price(SAF_stream) * SAF_density_kggal`
    → `MSSP_gal`. Ethanol co-product price normally inherited from the
    parent `FE.stream.ethanol`; if zero, rebuilt from the NREL
    $0.67/gal (2007$) × `PCU325193325193` inflation × gal→kg.
21. **Unit grouping.** Eight `UnitGroup`s tagged Area100 / Area337 /
    Area400 / Area500 / Area600 / Area700 / Area800 / AreaETJ, plus
    `AllAreas`.
22. **Print summary, return dict.**

#### Non-obvious behaviour / known pitfalls

- **Ordering matters:** building the splitter before
  `cbp_sys.simulate()` disconnects the ethanol stream and leaves zero
  flow forever.
- **Electricity price is restored three times.** Both
  `Build_Flowsheet()` and `etj_sys.simulate()` can call
  `load_process_settings` internally, each resetting `electricity_price`.
- **`_check_run` patch is intentionally instance-scoped** on `FE.WWTC`
  only — do not "fix" `WastewaterSystemCost` globally.
- **`F` (parameter passed in code) and `FE` (returned dict key) refer to
  the same object** — the local name `FE` is a legacy from the original
  Hafi/Wadgama notebook.
- **`cornstover_price` uses 2022$ inflated to 2024$ via WPU0613.** `Build_Flowsheet()` sets
  `cornstover.price = 70/907.15 * 345.735/366.724` — the BTR 2022$ baseline scaled to 2024$
  using the WPU0613 (Basic Inorganic Chemicals) PPI ratio (~0.9418). The `_43` script leaves
  this value in place with no further correction. The IA sibling overrides it with
  `70/907.15 * 172.287/289.609`, using the corn-specific WPU012202 PPI series (factor ~0.5949),
  which gives a *lower* price than `_43`. As a result, **`_43` has the higher feedstock cost
  at runtime** — roughly 1.58× the IA sibling value. Test this carefully when interpreting
  MSSP differences between the two scripts.
- **InfeasibleRegion on CSL/DAP** is avoided by `Build_Flowsheet`
  connecting storage units with realistic flows before `simulate()`.
- **CEPCI resets to 525.4 inside `load_process_settings()`** — the
  manual override to 800 must happen after that call.

#### Usage example

```python
from cbp_etj_biorefinery_43 import build_integrated_biorefinery

result = build_integrated_biorefinery(
    feedstock_total_flow=104229.16,
    cepci=800,
    electricity_price=0.0813,
    ethanol_split=0.50,
)
print(f"MSSP (uninflated basis): ${result['MSSP_gal']:.3f}/gal")
print(f"Ethanol co-product:      ${result['ethanol_price_gal']:.3f}/gal")
```

---

### 4.3 `Visualization_SAF(model, name, output_dir=None) -> None`

Identical to the IA sibling — same metric-column lookups, same KDE / CDF /
tornado plots, same Excel outputs. The only behavioural difference is
that `output_dir=None` resolves to `Output/CBP_ETJ/` here rather than
`Output/CBP_ETJ_IA/`.

#### Parameters

| Param | Type | Description |
|---|---|---|
| `model` | `bst.Model` | Monte Carlo'd BioSTEAM `Model` with populated `table`. |
| `name` | `str` | Run identifier appended to all output filenames. |
| `output_dir` | `str | None` | Default `None` → `_OUTPUT_DIR` (`Output/CBP_ETJ/`); created if missing. |

**Returns:** `None`. Side effects only.

#### Outputs (per `name`)

| File | Description |
|---|---|
| `Description_CBP_ETJ_SAF_CEPCI_elec_feedstock_{name}.xlsx` | `df.describe()` summary. |
| `Uncertainty_CBP_ETJ_SAF_CEPCI_elec_feedstock_{name}.xlsx` | Raw MC table. |
| `kde_IRR_CDF/PDF_CBP_ETJ_{name}.png` | IRR CDF + PDF. |
| `kde_MSSP_CDF/PDF_CBP_ETJ_{name}.png` | MSSP CDF + PDF. |
| `kde_PBP_CDF/PDF_CBP_ETJ_{name}.png` | Payback period CDF + PDF. |
| `Spearman_RHO_CBP_ETJ_SAF_{name}.xlsx` | Spearman ρ table. |
| `Spearman_IRR_tornado_CBP_ETJ_{name}.png` | IRR tornado. |
| `Spearman_MSSP_tornado_CBP_ETJ_{name}.png` | MSSP tornado. |

#### Non-obvious behaviour

- **MultiIndex column assumption.** `('-', 'Minimum SAF selling price
  [USD/Gal]')`, `('-', 'Internal rate of return [%]')`, `('-', 'Payback
  period [yr]')`. The leading `'-'` is the BioSTEAM default group when
  no `Metric(group=...)` is supplied.
- **CVaR uses `n × 0.05` tail** — at N=2000 this is exactly 100 samples.
  Smaller MC runs still use 5 % but with fewer samples.
- **Spearman tornado plots** auto-scale figure height to `max(4,
  n_params × 0.35)` inches.

#### Usage example

```python
from gsa_saf import Construct_Model_At_Scales_SAF, Run_simulation_SAF
from cbp_etj_biorefinery_43 import (
    build_integrated_biorefinery, Visualization_SAF, _OUTPUT_DIR,
)

result = build_integrated_biorefinery()
models = Construct_Model_At_Scales_SAF(
    [10], result['sys'], result['F'], result['tea'],
    result['baseline'], feedstock_name='cornstover',
)
sim = Run_simulation_SAF(models[0], N_samples=2000)
Visualization_SAF(sim[0], name='AVG', output_dir=str(_OUTPUT_DIR))
```

---

## 5. Inter-function relationships

```
__main__
  │
  ├── build_integrated_biorefinery()  ──► dict (sys, tea, FE, baseline, MSSP_gal, …)
  │       uses: _find_ancestor_with_file (via module-level bootstrap)
  │       calls: Build_Flowsheet,
  │              create_etj_system_no_facilities,
  │              create_etj_tea
  │
  ├── gsa_saf.Construct_Model_At_Scales_SAF(...) ── builds bst.Model
  ├── gsa_saf.Run_simulation_SAF(model)          ── LHS Monte Carlo
  └── Visualization_SAF(model, name)             ── KDE / tornado plots
```

The `__main__` block (`if __name__ == '__main__'`) is a thin runner: it
builds the biorefinery, prints SAF production / TCI / IRR / MSSP,
ensures `_OUTPUT_DIR` exists, then defers all GSA work to `gsa_saf.py`.

---

## 6. Edge cases / gotchas to highlight in final docs

1. **No inflation corrections.** This is the entire reason this file
   exists as a separate artifact from
   `cbp_etj_biorefinery_cornstover_inflation_adjusted.py`. Document
   prominently which file is the "publication" version and which is the
   baseline.
2. **Output folder is `Output/CBP_ETJ/`** — same as `gsa_saf.py`. Both
   IA and non-IA scripts write the same filenames; mixing runs without
   renaming the output directory will overwrite each other's results.
3. **`bst.Splitter` outlet price is zero by default.** The manual copy
   from `FE.stream.ethanol.price` is load-bearing for ethanol co-product
   revenue.
4. **`solve_price` side-effect.** `solve_price(SAF_stream)` mutates
   `SAF_stream.price`. The `__main__` block re-sets the price before
   `solve_IRR()` because intervening re-simulations may overwrite it
   (see `cbp_etj_biorefinery_43.py:806`).
5. **Path bootstrap walks max 10 ancestors** — deeper nesting raises
   `FileNotFoundError` from `_find_ancestor_with_file`.
6. **Three electricity-price restores** is intentional, not paranoia.
7. **CEPCI override** must happen *after* `load_process_settings()` or
   it gets reset to NREL's 2007 basis (525.4).
8. **`etj_waste_gases` resolution has three tiers** (stream ID → `FE.unit.S203.outs[1]` →
   `etj_sys.outs` pattern scan); if all three fail a `RuntimeError` is raised and the run
   stops — a disconnected BT inlet would silently corrupt the energy balance.
9. **`_check_run` patch order** in the system-path build is deliberate:
   patch before append.
10. **`include_blowdown_recycle`** parameter is declared but never
    consumed. Future-compat hook.
11. **Two prints inside the build** — "--- ETJ Feed ---" and the
    summary banner — emit to stdout and will pollute any caller's
    logging that captures `sys.stdout`. Wrap with redirection if you
    drive this from a notebook / GUI.
