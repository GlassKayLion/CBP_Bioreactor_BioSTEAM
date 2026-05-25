# POET Retrofit TEA — Analysis Summary

End-to-end summary of the audit, refactor, and MSSP analysis performed on
`poet_retrofit_tea_1.py` and its supporting modules. Read this alongside
`README.md` (which documents the per-file structure) and the inline source
comments.

## 1. Objective

Build a POET Ohio dry-grind retrofit TEA where:

- The existing 68 MGY corn ethanol plant operates unchanged (Scenario A).
- A CBP cornstover side-stream (Lynd 2017 [1], C. thermocellum) adds
  cellulosic ethanol (Scenario B add-on).
- An ATJ unit converts a fraction of the cellulosic ethanol into SAF +
  diesel + naphtha.
- All numbers expressed in 2024 USD.
- Output reports the **Minimum SAF Selling Price (MSSP)** on multiple
  framings.

## 2. Initial audit of `poet_retrofit_tea_1.py`

Findings on the as-received script:

| Category | Issue |
|---|---|
| **File overwrite** | `CBP_Modified_Biorefinery.Build_Flowsheet()` unconditionally wrote `VOC_cs_3.xlsx`, `COST_BREAKDOWN_CS_updated.xlsx`, `Scale_performance_CBP_final.xlsx` into the working directory — clobbering the canonical Cornstover outputs every time the POET script ran. |
| **Stale scale in outputs** | Even when the POET script re-scaled the feedstock to 20,833 kg/hr, the Excel writes happened *before* re-scaling, so the saved files always reflected the 104,000 kg/hr Lynd reference scale. |
| **Ethanol price basis ambiguity** | `0.67 * 191.877 / 148.575 ≈ 0.865` was assigned to `stream.price` (BioSTEAM `$/kg` convention) in the canonical CBP module but treated as `$/gal` in the POET driver — a 3× discrepancy. |
| **Hard-coded printout** | AOC line displayed `"$0.069/kg"` for stover, but `PRICES['stover']` evaluates to `$0.073/kg`. |
| **CBP reactor sizing not configurable** | Max vessel volume (757 m³) and N reactors were hard-coded at module level; no way to parameterize. |
| **Stover MT/day mis-labelled** | Default `stover_kghr=20_833` documented as "~500 dry MT/day" but actually ~399 dry MT/day (500 *wet* MT/day). |
| **Unverified literature CAPEX figures** | The Humbird vessel correlation values cited didn't match the standard $844k / 3596 m³ figure; ATJ unit cost figures cited NREL TP-5100-66291 Table 3 without verifiable line-item alignment. |
| **MESP/MSSP printed in $/kg** | Per BioSTEAM default; user convention is $/gal. |

## 3. Files created (new POET stack)

All in `Cornstover/POET_Retrofit/`:

| File | Role |
|---|---|
| `cbp_reactor_POET.py` | CBP reactor with configurable per-vessel volume (capped at 757 m³ per Humbird Appendix A) and N reactors via `make_consolidated_bioprocessing_units(...)` factory. |
| `CBP_Modified_Biorefinery_POET.py` | Patched flowsheet: parameterized `Build_Flowsheet(stover_kghr, scenario_label, save_outputs, ...)`. No Excel writes by default; when enabled, filenames embed scale + scenario label so canonical outputs are never clobbered. Exports a single `DEFAULT_ETHANOL_PRICE_USD_PER_KG` constant the POET driver imports. |
| `gsa_saf_POET.py` | Drop-in for `gsa_saf.py` with wider (±30%, configurable) Triangle distributions on RD / RN / Hydrogen_In / ethanol product price / Splitter_ETJ split / R337 fermentation & solubilization conversions. Two new parameters vs. canonical: `Hydrogen_In.price` and `ethanol_product.price`. Outputs to `Output/CBP_ETJ_POET/`. |
| `README.md` | File hierarchy + per-script change tables vs. canonical sources. |
| `ANALYSIS_SUMMARY.md` | This document. |

Regular-flow counterparts (live alongside canonical sources, not in
`POET_Retrofit/`):

| File | Role |
|---|---|
| `CBP_Biorefinery/cbp_reactor_v2.py` | Same configurable-Vol/N pattern as POET, for the regular `cbp_etj_biorefinery.py` flow. |
| `CBP_Biorefinery/gsa_saf_v2.py` | Same wider-range GSA, drop-in for `gsa_saf.py`. Outputs to `Output/CBP_ETJ_v2/`. |

## 4. Numerical fixes applied to `poet_retrofit_tea_1.py`

| # | Fix | Before | After |
|---|---|---|---|
| 1 | Ethanol price basis (first pass — `$0.67/kg` baseline) | `0.67 × 191.877/148.575 / (3.78541 × 0.789)` ≈ `$0.290/kg` | `0.67 × 191.877/148.575` ≈ `$0.865/kg` |
| 2 | Ethanol price basis (second pass — pin at Humbird MESP) | `$0.865/kg` (from $0.67/kg basis) | `2.15 × 191.877/148.575 / (3.78541 × 0.789)` ≈ **`$0.930/kg` = `$2.78/gal` (2024 USD)** |
| 3 | CSL price (Humbird 2007$ raw → 2024$) | `0.0567` | `0.0567 × WPU0613_2007_TO_2024` ≈ `$0.105/kg` |
| 4 | DAP price (Humbird 2007$ baseline → 2024$) | `0.40` (un-documented basis) | `0.3157 × WPU0613_2007_TO_2024` ≈ `$0.587/kg` |
| 5 | Stover price precision | `345.735 / 366.724` | `WPU0613_2024 / WPU0613_2022 = 345.7345 / 366.724` |
| 6 | MESP / MSSP printout units | `$/kg` only | `$/gal (= $/kg, 2024 USD)` |
| 7 | Hard-coded labels | `"$0.069/kg, BTR"`, `"$2.50/kg, SMR"` | Live `${PRICES['stover']:.3f}/kg`, `${PRICES['hydrogen']:.2f}/kg` |
| 8 | ATJ feedstock | `atj_eth = mb_corn['etoh'] * atj_frac` | `atj_eth = mb_cbp['etoh'] * atj_frac` (cellulosic only — no corn EtOH diverted) |
| 9 | `rev_cbp` accounting | All CBP EtOH counted as sold | Only the un-diverted fraction sold: `cbp_eth_sold = mb_cbp['etoh'] * (1 - atj_frac * 0.999)` |

## 5. Structural fixes (suppression of noise & import errors)

- **`ModuleNotFoundError: Cellulosic_Ethanol_BioSTEAM`** — added the
  walk-up-to-`cbp_reactor.py` sentinel pattern to `cbp_reactor_POET.py`
  and `CBP_Modified_Biorefinery_POET.py` so they bootstrap
  `CBP_Biorefinery/` onto `sys.path` regardless of cwd.
- **Duplicate stream warnings** — removed orphan module-level `DAP1` /
  `CSL1` from `cbp_reactor_POET.py`. Renamed the `Build_Flowsheet()`
  R337 nutrient placeholders to `DAP_R337_in` / `CSL_R337_in` so they no
  longer collide with the streams the
  `Cellulosic_Ethanol_BioSTEAM/.../cofermentation.py` factory registers.
- **BioSTEAM-internal `replaced in registry` warnings** — the remaining
  five (`cornstover`, `Feedstock_Sample`, `DAP_R337_in`, `CSL_R337_in`,
  `water_for_solids_loading`) come from `biorefinery_t.py:64` and
  `thermosteam/network.py:328` during normal system construction. They
  are now scoped-suppressed with `warnings.filterwarnings` inside
  `Build_Flowsheet`, restored before return.

After all of the above the script exits cleanly with **0 `has been
replaced in registry` warnings**.

## 6. MSSP framings implemented

### 6.1 Full retrofit basis (default)

EBITDA is computed for the full add-on (CBP + ATJ together) against the
full add-on TCI. MSSP solves the SAF $/kg that makes:

- `EBITDA = 0` (break-even), or
- `EBITDA / add-on TCI = 10%` (simple unlevered cash-on-cash return).

### 6.2 Option A — SAF primary, ATJ sub-system isolated (NREL convention)

Because PRICES['ethanol'] is fixed at the Humbird MESP (i.e., by
construction CBP is break-even on its own), the CBP block is dropped
from the SAF cost burden. The ATJ unit "buys" ethanol from CBP at
`PRICES['ethanol']`; diesel + naphtha are co-product credits; SAF is the
primary product. CAPEX-weighted share of shared labor is applied.

This is the framing the user picked. Both MSSP-A flavours are reported:
`MSSP-A (EBITDA = 0)` and `MSSP-A (10% on ATJ TCI)`.

## 7. Final results (latest run)

### 7.1 Scenario A — POET corn plant alone (unchanged)

| Metric | Value |
|---|---|
| Corn feed | 71,670 kg/hr |
| Ethanol | 60.0 MGY |
| FCI | $299.9 MM |
| TCI | $359.9 MM |
| Annual revenue | $192.0 MM/yr |
| AOC | $103.4 MM/yr |
| EBITDA | $88.7 MM/yr (46% margin) |

### 7.2 Scenario B base — 20,833 kg/hr stover; 80%/55% CBP perf; 30% of CBP EtOH → ATJ

| Metric | Value |
|---|---|
| CBP EtOH (total / sold / → ATJ) | 6.22 / 4.36 / 1.87 MGY |
| SAF produced | 0.55 MGY |
| Add-on TCI | $122.6 MM |
| Add-on revenue | $14.3 MM/yr |
| Add-on AOC | $16.8 MM/yr |
| EBITDA | –$2.5 MM/yr |
| Approx. unlevered IRR | –2.8 % |
| MSSP full-basis (EBITDA = 0) | $6.70 /gal |
| MSSP full-basis (10% on add-on TCI) | $21.94 /gal |
| **MSSP-A (EBITDA = 0)** | **$8.70 /gal** |
| **MSSP-A (10% on ATJ TCI)** | **$10.79 /gal** |

### 7.3 Scenario B target — same stover; 90%/80% CBP perf; 50% of CBP EtOH → ATJ

| Metric | Value |
|---|---|
| CBP EtOH (total / sold / → ATJ) | 10.45 / 5.23 / 5.22 MGY |
| SAF produced | 1.54 MGY |
| Add-on TCI | $102.6 MM |
| Add-on revenue | $20.6 MM/yr |
| Add-on AOC | $16.2 MM/yr |
| EBITDA | $4.4 MM/yr |
| Approx. unlevered IRR | 7.2 % |
| MSSP full-basis (EBITDA = 0) | –$0.31 /gal |
| MSSP full-basis (10% on add-on TCI) | $3.50 /gal |
| **MSSP-A (EBITDA = 0)** | **$8.48 /gal** |
| **MSSP-A (10% on ATJ TCI)** | **$9.86 /gal** |

### 7.4 Why MSSP-A floors at ~$8–11/gal

Ethanol feedstock dominates ATJ AOC. With cellulosic ethanol pinned at
**$2.78/gal** and ATJ's mass yield to SAF ~30%, each gallon of SAF must
recover at least **$2.78 / 0.31 ≈ $9.0/gal** in feedstock cost alone —
before TCI burden or other AOC. This makes the SAF carry the project,
and at this ethanol-feedstock price the unit doesn't pencil at real
2024 SAF market prices (~$4–7/gal with credits).

## 8. Caveats and recommended next steps

1. **Ethanol price assumption is the dominant lever.** Humbird's $2.15/gal
   is the *break-even* MESP for standalone cellulosic ethanol. Using it
   as the *transfer price* into ATJ effectively pre-allocates all of the
   project's profit headroom to the CBP side and forces SAF to carry the
   incremental return. If you instead price the cellulosic ethanol at
   the **D6 fuel-ethanol rack price** (~$1.85/gal in 2024$), MSSP-A
   drops roughly proportionally (~$1.85 / $2.78 ≈ 0.67×), landing
   around $6–7/gal — within the actual SAF market range.
2. **Untested at non-default CBP scale.** The
   `Cellulosic_Ethanol_BioSTEAM.Biorefinery(total_flow=stover_kghr)`
   factory has only been exercised end-to-end at `stover_kghr=20,833`.
   Other equipment-sizing functions inside the NREL template may rely
   on hard-coded reference flows that don't scale linearly. If you
   change the side-stream size materially, spot-check equipment sizes
   and CAPEX outputs against engineering common sense.
3. **MSSP framing is analytical, not a discounted-cash-flow MSSP.** The
   "10% on TCI" target is simple unlevered cash-on-cash, not a 30-yr
   NPV solve at 10% discount with depreciation and tax. Add 30–50% to
   the MSSP number to approximate the standard NREL-style 10% IRR MSSP
   (deprec. shields are partial offsets). For a true NPV MSSP, plug the
   ATJ sub-system into BioSTEAM's `create_cellulosic_ethanol_tea` (or
   the SAF-target variant) and call `tea.solve_price(SAF_stream)`.
4. **Co-product transfer prices.** Diesel and naphtha are valued at
   `$0.65/kg` and `$0.50/kg` respectively. These are reasonable 2024
   bulk values but uncited; if the study is sensitive to them, source
   from EIA refiner sales prices and add the years to `PRICES`.
5. **Reactor configurability is plumbed but not yet stress-tested.**
   The factory `make_consolidated_bioprocessing_units(max_volume_m3=...,
   N_reactors=...)` raises `ValueError` for `V > 757`. Stress-test with
   very small `N` (forced few reactors) and very small `max_volume_m3`
   to confirm the BioSTEAM `BatchBioreactor` reaches reasonable design
   solutions.
6. **GSA not yet wired into the POET driver.** `gsa_saf_POET.py` is a
   drop-in for the integrated `cbp_etj_biorefinery.py` flow with wider
   ranges, but `poet_retrofit_tea_1.py` does not currently invoke any
   GSA. If you want a sensitivity analysis on MSSP-A, the ATJ
   sub-system needs a proper BioSTEAM-level TEA representation (per
   caveat 3) before GSA can run against it.

## 9. References

- [1] Lynd et al., *Curr. Opin. Biotechnol.* 45, 202–211 (2017).
- [2] Humbird et al., NREL/TP-5100-47764 (2011).
- [3] Cortes-Peña et al., *ACS Sustain. Chem. Eng.* 8, 3302–3310 (2020).
- [4] ASTM D7566 Annex A5 (ATJ-SPK).
- [5] NREL TP-5100-66291 (ATJ pathway TEA).
- [6] BLS WPU0613, PPI Basic Inorganic Chemicals (FRED).
- [7] BLS PCU325193, PPI Ethyl Alcohol Manufacturing (FRED).
- [10] EIA Henry Hub Natural Gas Spot Price.
- [12] Langholtz, 2023 Billion-Ton Report. ORNL (2024).
