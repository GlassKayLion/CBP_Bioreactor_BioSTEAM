# Brief — `cbp_etj_biorefinery_cornstover_inflation_adjusted.py`

> Location: `CBP_Biorefinery/Biorefinery grouped by feedstock choice/Cornstover/cbp_etj_biorefinery_cornstover_inflation_adjusted.py`

---

## 1. Purpose and rationale

This module **builds, simulates, and prices a fully integrated lignocellulosic
biorefinery for Sustainable Aviation Fuel (SAF)** from corn stover. The plant
couples two process systems:

- **CBP (Consolidated Bioprocessing)** — a *C. thermocellum* one-pot
  saccharification + fermentation reactor producing ethanol, built on the
  NREL cellulosic ethanol template (Humbird 2011 [2]).
- **ETJ (Ethanol-to-Jet)** — the Hafi/Wadgama Alcohol-to-Jet route
  (dehydration → oligomerisation → hydrogenation → fractionation) producing
  ATJ-SPK SAF plus renewable naphtha (RN), renewable diesel (RD) and
  blendstock-grade ethanol co-product.

The defining feature versus the non-IA sibling module is **a complete
2025-USD price basis correction**. Every chemical, utility, feedstock, and
catalyst price that BioSTEAM inherits from older datasets (NREL 2007,
Hafi 2022, BioSTEAM 2024) is rescaled to a 2025 USD basis using
commodity-specific BLS PPI and EIA series. See the module docstring for the
full table of multipliers and FRED series identifiers.

Outputs of a single run:

- A converged `biosteam.System` (`Integrated_system`) that wires
  CBP → splitter → ETJ → wastewater mixer → WWTC.
- A `TEA` object (`create_cellulosic_ethanol_tea` from Hafi's
  `cellulosic_tea_etj`).
- The **Minimum SAF Selling Price (MSSP)** in USD/gal solved at NPV = 0.
- Monte Carlo / Spearman tornado figures and Excel tables, when run as
  `__main__` (delegates uncertainty analysis to `gsa_saf.py`).

---

## 2. Why it exists (vs. the un-inflated parent)

`Build_Flowsheet()` (in `CBP_Modified_Biorefinery.py`) applies a single
blanket **WPU0613 (Basic Inorganic Chemicals) 2007→2024 factor of 1.8589**
to every NREL-template stream price. That over- or under-prices most
commodities, e.g.:

| Stream | Right index | 2007→2025 factor | WPU0613 correction |
|---|---|---|---|
| DAP        | PCU325312325312 (phosphatic fert.) | 2.0517 | × 1.1037 |
| CSL        | WPU012202 (corn)                   | 1.2181 | × 0.6553 |
| NaOH       | PCU3251803251804 (NaOH)            | 1.6754 | × 0.9013 |
| Denaturant | WPU0571 (gasoline)                 | 0.9598 | × 0.5163 |
| Cornstover | WPU012202 (corn) 2022→2025         | 0.5949 | (replaces value) |

ETJ catalysts and product streams come out of `etj_no_facilities.py` at
~2022 USD; they are *separately* rescaled to 2025 with WPU061 / WPU102 /
WPU06790309 / BASF-naphtha / DDFUELUSGULF ratios.

Natural gas (`MHHNGSP`) and industrial electricity (EIA Table 5.3) are
overwritten with 2025 annual averages.

---

## 3. Module-level constants

| Name | Value | Meaning |
|---|---|---|
| `ethanol_density_kgL`   | `0.789` | kg/L pure ethanol |
| `liter_per_gallon`      | `3.78541` | L/gal |
| `ethanol_density_kggal` | `2.987…` | kg/gal — used to convert solve_price (USD/kg) to USD/gal |
| `operating_hours`       | `8410`  | hr/yr — Lynd 2017 Table S.1 |
| `SAF_density_kgL`       | `0.755` | kg/L — ASTM D7566 Annex A5 ATJ-SPK midpoint |
| `SAF_density_kggal`     | `~2.858` | kg/gal — used to convert MSSP from USD/kg to USD/gal |
| `_HERE`, `_CBP_BIOREFINERY`, `_ATJ_ROOT`, `_OUTPUT_DIR` | Path objects | Bootstrap-resolved repo locations |
| `__all__`               | `('build_integrated_biorefinery',)` | Public API |

The `_OUTPUT_DIR` resolves to `CBP_Biorefinery/Output/CBP_ETJ_IA/`.

---

## 4. Functions

### 4.1 `_find_ancestor_with_file(start, sentinel) -> Path`

**Purpose.** Walk up from `start` looking for the first directory that
contains a file or folder named `sentinel`. Used to anchor `sys.path`
entries (`CBP_Biorefinery/` via `cbp_reactor.py`, and the `ATJ/` folder)
regardless of which working directory the module is invoked from.

| Param | Type | Description |
|---|---|---|
| `start` | `pathlib.Path` | Starting point for the walk (typically `Path(__file__).resolve().parent`). |
| `sentinel` | `str` | Name of a file/dir to look for in each ancestor. |

**Returns:** `Path` of the ancestor that contains `sentinel`.

**Raises:** `FileNotFoundError` if no ancestor is found within 10 hops.

**Edge cases.** The 10-hop limit is the hard guard against root-loops on
non-POSIX layouts. The walk stops if `current.parent == current` (root).

---

### 4.2 `build_integrated_biorefinery(...) -> dict`

**Purpose.** End-to-end constructor and solver for the integrated CBP + ETJ
biorefinery on 2025-USD pricing. Returns the simulated system, TEA, and
MSSP for downstream uncertainty work.

#### Parameters

| Param | Type | Default | Meaning |
|---|---|---|---|
| `feedstock_total_flow` | `float` | `104229.16` | Cornstover feed kg/hr — Lynd 2017 Table S.1 baseline. |
| `X_substrate` | `float` | `0.95` | Fractional substrate conversion at CBP reactor — provided for GSA hooks. |
| `cepci` | `float` | `800` | 2024 annual average CEPCI; restored after `load_process_settings()` resets `bst.CE` to 525.4 (NREL 2007 basis). |
| `electricity_price` | `float` | `0.08608` | USD/kWh — EIA Table 5.3 industrial avg 2025. |
| `cornstover_price` | `float` | `70/907.15 × 172.287/289.609` | USD/kg — $70/dry ton (2022$ BTR), inflated to 2025 via WPU012202 corn PPI. |
| `ethanol_split` | `float` | `0.50` | Fraction of recovered ethanol routed to ETJ feed (rest leaves as denatured ethanol co-product). |
| `include_blowdown_recycle` | `bool` | `False` | Reserved/future use; not currently consumed. |

#### Returns

`dict` with keys:

| Key | Type | Description |
|---|---|---|
| `sys` | `bst.System` | The fully wired integrated system (`Integrated_system`). |
| `cbp_sys` | `bst.System` | Inner CBP system returned by `Build_Flowsheet()`. |
| `etj_sys` | `bst.System` | Inner ETJ system from `create_etj_system_no_facilities`. |
| `tea` | `TEA` | Hafi's `create_cellulosic_ethanol_tea` instance. |
| `F` | `bst.Flowsheet` | Active flowsheet handle (`FE`). |
| `baseline` | `float` | Baseline feedstock mass flow returned by `Build_Flowsheet`. |
| `areas` | `tuple[UnitGroup]` | 8 `UnitGroup` objects: Area 100/337/400/500/600/700/800 + ETJ. |
| `AllAreas` | `UnitGroup` | Sum of all area unit lists. |
| `MSSP_gal` | `float` | Minimum SAF Selling Price, USD/gal. |
| `ethanol_price_gal` | `float` | Ethanol co-product price, USD/gal. |
| `SAF_stream` | `bst.Stream` | The `SAF` product stream (handy for downstream `solve_IRR()`). |
| `WWTC` | `Unit` | The wastewater treatment unit; exposed for diagnostics. |

#### Exceptions

- `ValueError` if `Build_Flowsheet()` returns something other than a
  4- or 5-tuple (catches mismatched local vs. uploaded versions early).
- `AttributeError` / `KeyError` on optional stream lookups are
  **swallowed silently** — the inflation block is defensive so a missing
  stream (e.g. CSL not present in some sub-configurations) does not abort
  the build.

#### Execution flow (numbered to match in-file comments)

1. **`Build_Flowsheet()`** — runs the NREL CBP template; returns
   `(df, teA, cbp_sys, FE, baseline)` (or 4-tuple older variant).
2. **Restore harness settings.** `bst.settings.CEPCI = cepci`,
   `bst.settings.electricity_price = electricity_price` — `load_process_settings()`
   inside the CBP build resets these to NREL defaults (CE = 525.4).
3. **Inflation block 1 — CBP streams.** Apply DAP / CSL / NaOH / denaturant
   multipliers; set `FE.BT.natural_gas_price = 0.1768` and override
   `FE.stream['cornstover'].price`. All wrapped in try/except so missing
   attributes degrade gracefully.
4. **Tighten WWT convergence.** Set `fixed-point, maxiter=1000, mol=10`
   on the WWT sub-system (looked up via `cbp_sys.find_system(FE.R602)`,
   falling back to `FE.WWTC` if needed).
5. **`cbp_sys.simulate()`** — *must happen before splitter construction* so
   the `ethanol` outlet has real flow.
6. **Splitter_ETJ** — `bst.units.Splitter` on `FE.stream.ethanol`,
   `outs = ('ethanol_product', 'etj_feed')`, `split={'Ethanol': 1 - ethanol_split}`.
   BioSTEAM convention: `split[x]` = fraction to `outs[0]`. The denatured
   ethanol price is copied from the parent inlet because BioSTEAM gives new
   outlet streams `price = 0` by default.
7. **`create_etj_system_no_facilities(ins=splitter.outs[1])`** — Hafi ETJ
   with no facilities (CBP supplies BT/CWP/CT/PWC/ADP/CIP).
8. **Inflation block 2 — catalysts.** Overwrite `FE.R201/R202/R203.catalyst_price`
   to 2025 levels (WPU061 / WPU102 ratios).
9. **Spec patches** on `H302` / `H303`. The original ETJ definitions used
   `add_specification(run=False)` that manually called `_run/_design/_cost`,
   which BioSTEAM ≥ 2.53 flags as `UnitInheritanceError`. The patch clears
   each unit's specs, sets `run_after_specifications = True`, and registers
   a tiny new spec that forces `outs[0].phase = 'l'` post-run.
10. **Seed `dehyd_recycle`.** Sets `imol['g','Ethanol'] = 1e-6` so that
    the rigorous mixer downstream produces a `MixedStream` on iteration 1
    and avoids an R201 phase mismatch on the first solver pass.
11. **ETJ wastewater wiring.** A `bst.units.Mixer('M_ETJ_WWT', ...)`
    combines the existing WWTC inlet with `FE.H602.outs[0]` (the ETJ
    `WW_cooler` outlet, which itself aggregates `flash_1` bottoms +
    `D201` bottoms + `D202` bottoms via an internal `WW_mixer`). Then
    `FE.WWTC.ins[0]` is rewired to the mixer outlet.
12. **ETJ waste gases → BT.** Looks up `etj_waste_gases` via
    `FE.stream.search(...)`, falling back to scanning `etj_sys.outs` for
    a stream whose ID contains `waste` or `gas`. Assigned to `FE.BT.ins[1]`.
13. **Custom utility agents.** Two agents added with unique IDs (so
    `load_process_settings()` cannot strip them):
    - `cbp_etj_furnace` — methane utility @ `T = 1500 K`,
      `T_limit = 450 K`, `phase = 'g'`, `heat_transfer_efficiency = 0.85`
      (used by ETJ furnaces H201/H202/H204).
    - `cbp_etj_refrigerant` — liquid ethylene @ `T = 170 K`,
      `T_limit = None`, `phase = 'l'` (latent path for the ~208 K naphtha
      condenser H301).
    Both reuse the existing utility's `thermo` if present, otherwise build
    a minimal `tmo.Thermo` on the fly.
14. **`splitter.simulate()`** → **`etj_sys.simulate()`**.
15. **Restore electricity price** a third time (ETJ settings may have
    touched it).
16. **WWTC second-pass simulation.** `M_ETJ_WWT.simulate()` then
    `FE.WWTC.simulate()` so wastewater accounting reflects ETJ inputs.
17. **`Integrated_system`** — `bst.System(..., path=tuple([cbp_sys,
    splitter, etj_sys, M_ETJ_WWT, FE.WWTC]))`. **Before `WWTC` is added**
    to the path, `FE.WWTC._check_run = lambda: None` patches out the
    `UnitInheritanceError` that the legacy
    `WastewaterSystemCost._run` triggers in BioSTEAM ≥ 2.53. The patch is
    intentionally instance-scoped.
18. **Inflation block 3 — ETJ products.** Set
    `Hydrogen_In.price = 11.038`, `RN.price = 0.5228`, `RD.price = 1.1959`.
19. **TEA.** `create_etj_tea(integrated_sys, OSBL_units=(...))` — OSBL
    list explicitly enumerates: `WWTC, CWP, CT, PWC, ADP, T701, T702, P701,
    P702, M701, FWT, CSL_storage, DAP_storage, BT`.
20. **MSSP.** `tea.solve_price(SAF_stream)` → `* SAF_density_kggal` →
    `MSSP_gal` (USD/gal). Ethanol co-product price is normally inherited
    from the inflation-adjusted parent stream; if zero (a rare edge case),
    it is rebuilt from the NREL $0.67/gal (2007$) value × `PCU325193325193`
    inflation × gal→kg.
21. **Unit grouping.** Eight `bst.process_tools.UnitGroup`s tagged
    Area100 / Area337 / Area400 / Area500 / Area600 / Area700 / Area800 /
    AreaETJ. The collated `AllAreas` is `UG('All areas', sum([a.units for a in areas], []))`.
22. **Print summary**, then `return` the dict.

#### Non-obvious behaviour and known pitfalls

- **Ordering matters:** building the splitter before `cbp_sys.simulate()`
  disconnects the ethanol stream from its sink, leaving zero flow forever.
- **Stream price ≠ Unit price.** Catalyst prices live on the *unit*
  (`FE.R201.catalyst_price`) and must be set *after*
  `create_etj_system_no_facilities` constructs the units — the `etj_settings`
  module bakes the original prices in at import time.
- **`_check_run` patch is intentional.** Do not "fix" `WastewaterSystemCost`
  globally — only this instance is patched, leaving all other inheritance
  checks active.
- **Three-times electricity restore** is not paranoia: both
  `Build_Flowsheet()` and `etj_sys.simulate()` can call
  `load_process_settings()` internally, each of which resets the price.
- **The `cornstover_price` formula** in the default signature is evaluated
  once at function-definition time — i.e. it is a literal default, not a
  surprise. If you override it at call time the formula is ignored.
- **`F` (parameter) and `FE` (returned dict key) are the same object** —
  the local name `FE` simply preserves the variable used in the original
  Hafi/Wadgama notebook.

#### Usage example

```python
from cbp_etj_biorefinery_cornstover_inflation_adjusted import (
    build_integrated_biorefinery,
)

result = build_integrated_biorefinery(
    feedstock_total_flow=104229.16,
    cepci=800,
    electricity_price=0.08608,
    ethanol_split=0.50,
)
sys, tea = result['sys'], result['tea']
print(f"MSSP: ${result['MSSP_gal']:.3f}/gal")
print(f"Ethanol co-product: ${result['ethanol_price_gal']:.3f}/gal")
```

---

### 4.3 `Visualization_SAF(model, name, output_dir=None) -> None`

**Purpose.** Render the standard suite of SAF-focused uncertainty figures
and Excel tables from a Monte Carlo'd BioSTEAM `Model`. Replaces the older
ethanol-centric `Visualization` helper from the parent `gsa.py`.

#### Parameters

| Param | Type | Description |
|---|---|---|
| `model` | `bst.Model` | A BioSTEAM `Model` that has already had `model.evaluate(...)` called — i.e. `model.table` is populated. |
| `name` | `str` | Run identifier (suffix on all generated files, e.g. `'AVG'`, `'0'`). |
| `output_dir` | `str | None` | Directory for outputs. Default `None` → `_OUTPUT_DIR` (`Output/CBP_ETJ_IA/`). Created if missing. |

**Returns:** `None`. All side effects: PNG/XLSX files, and `plt.show()` per figure.

**Exceptions:** none raised explicitly. Missing metric columns simply skip
the corresponding plot.

#### Outputs (per `name`)

| File | Description |
|---|---|
| `Description_CBP_ETJ_SAF_CEPCI_elec_feedstock_{name}.xlsx` | `df.describe()` summary stats. |
| `Uncertainty_CBP_ETJ_SAF_CEPCI_elec_feedstock_{name}.xlsx` | Raw Monte Carlo table. |
| `kde_IRR_CDF_CBP_ETJ_{name}.png`, `kde_IRR_PDF_CBP_ETJ_{name}.png` | IRR CDF + PDF. |
| `kde_MSSP_CDF_CBP_ETJ_{name}.png`, `kde_MSSP_PDF_CBP_ETJ_{name}.png` | MSSP CDF + PDF. |
| `kde_PBP_CDF_CBP_ETJ_{name}.png`, `kde_PBP_PDF_CBP_ETJ_{name}.png` | Payback period CDF + PDF. |
| `Spearman_RHO_CBP_ETJ_SAF_{name}.xlsx` | Full Spearman ρ table. |
| `Spearman_IRR_tornado_CBP_ETJ_{name}.png` | Tornado plot on IRR. |
| `Spearman_MSSP_tornado_CBP_ETJ_{name}.png` | Tornado plot on MSSP. |

#### Non-obvious behaviour

- **Column lookups assume MultiIndex columns** of the form
  `('-', 'Minimum SAF selling price [USD/Gal]')`. The leading `'-'` is the
  BioSTEAM default group when no `Metric(group=...)` is specified. Any
  Metric label or unit change must be mirrored here or the columns vanish.
- **CVaR uses a `2000` sample convention** — `tail = int(n * 0.05)` is
  exactly 100 at `n=2000`, matching the original ethanol visualisation
  for cross-comparability. Smaller MC runs will silently use the same 5%
  rule but with fewer samples.
- **Spearman tornado plots** sort and label parameters via
  `q.describe()` for each `q in model.parameters`. The figure height
  auto-scales to `max(4, n_params * 0.35)` inches.

#### Usage example

```python
from gsa_saf import Construct_Model_At_Scales_SAF, Run_simulation_SAF
from cbp_etj_biorefinery_cornstover_inflation_adjusted import (
    build_integrated_biorefinery, Visualization_SAF, _OUTPUT_DIR,
)

result = build_integrated_biorefinery()
models = Construct_Model_At_Scales_SAF(
    [10], result['sys'], result['F'], result['tea'],
    result['baseline'], feedstock_name='cornstover',
)
sim = Run_simulation_SAF(models[0], N_samples=2000, rule='L')
Visualization_SAF(sim[0], name='AVG', output_dir=str(_OUTPUT_DIR))
```

---

## 5. Inter-function relationships

```
__main__
  │
  ├── build_integrated_biorefinery()  ──┐
  │     uses: _find_ancestor_with_file  │  returns dict (sys, tea, FE, …)
  │     calls: Build_Flowsheet,         │
  │            create_etj_system_no_facilities,
  │            create_etj_tea
  │                                     │
  ├── gsa_saf.Construct_Model_At_Scales_SAF(...)  ── builds bst.Model
  ├── gsa_saf.Run_simulation_SAF(model)           ── runs Monte Carlo
  └── Visualization_SAF(model, name)              ── KDE / tornado plots
```

The script-mode block (`if __name__ == '__main__'`) is a thin runner: it
builds the biorefinery, prints SAF production / TCI / IRR / MSSP, ensures
`_OUTPUT_DIR` exists, then defers all GSA work to `gsa_saf.py`.

---

## 6. Edge cases / gotchas to highlight in final docs

1. The `bst.Splitter` outlet **price is zero by default**; the manual copy
   from `FE.stream.ethanol.price` is load-bearing for ethanol co-product
   revenue.
2. `solve_price(SAF_stream)` mutates `SAF_stream.price` as a side effect.
   In `__main__`, the price is re-set before `solve_IRR()` because
   intervening re-simulations may overwrite it.
3. The integrated path lists `WWTC` **after** the `_check_run` patch — the
   patch order in the source is deliberate.
4. `etj_waste_gases` resolution has two fallbacks; if the search fails the
   stream is left disconnected and no warning is emitted to BT itself —
   only the WWTC missing-H602 branch warns.
5. CSL/DAP `InfeasibleRegion` is avoided by attaching storage units with
   realistic flows *before* `simulate()`. This is delegated to `Build_Flowsheet`.
6. `bst.CE` resets to 525.4 inside `load_process_settings()` — the manual
   override to 800 must happen *after* that call, or the TCI numbers will
   be on the NREL 2007 basis.
7. The path bootstrap walks **10 ancestors max**; deeper nesting will
   raise `FileNotFoundError` from `_find_ancestor_with_file`.
