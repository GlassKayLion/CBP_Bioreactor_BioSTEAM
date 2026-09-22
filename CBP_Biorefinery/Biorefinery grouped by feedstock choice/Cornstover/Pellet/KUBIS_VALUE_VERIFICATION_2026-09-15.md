# Kubis et al. (2023) — consolidated value verification

**Prepared:** 2026-09-15 22:15 EDT
**Scope:** every Kubis-sourced numeric value currently live in the corn stover CBP / Scenario II codebase, gathered from source and re-checked arithmetically.
**Method:** values read directly from the files cited below (no values carried over from prior write-ups); every derived figure recomputed independently; cross-checked against `KUBIS_AUDIT_HANDOFF.md`, `Kubis_Validation_Findings_Checklist.docx` (through the 2026-09-02 status refresh) and `kubis_saf_pellet_alignment_review_FINDINGS.md` (2026-09-10).

**UPDATE 2026-09-18 — the workbooks have since been read directly.** `TEA Economics 6.22.23.xlsm` and `Appendix B.xlsx` were opened from `~/Downloads/MK CBP TEA - Copy/` and every cited cell was compared against the code. All matched. Finding 1 below is retracted as a result, and four citation corrections are recorded at the end. Only the paper- and ESI-sourced values remain unverified against source; see `Kubis_Manual_Check_Plan.docx`.

**Source of truth for the paper's own numbers:** `TEA_Economics_6.22.23.xlsm` (internal workbook), published ESI `Appendix_B.xlsx`, and the paper text — cited per row. The paper PDF itself (`~/Downloads/Kubis_Paper.pdf`) was **not** re-read for this pass; Downloads is not a connected folder. Every "Kubis value" column below is therefore the value **as transcribed into the code/audit record**, re-verified for internal consistency and arithmetic, not re-read from the source document.

---

## A. Cost basis and TEA economics (2019$)

Primary definitions: `parameters_kubis_tea_economics.py` (Cornstover root, reference/documentation module), `cbp_etj_biorefinery_cornstover_kubis.py`, `scenario_ii_integration_driver_cornstover.py`, `cellulosic_tea_etj_kubis.py`.

| # | Quantity | Value in code | Source cited | Check |
|---|---|---|---|---|
| A1 | Cost year | 2019 | DCFROI Ref. Case!B44 | OK |
| A2 | CEPCI | 607.5 | CAPEX!B2 | OK — identical in both definition sites |
| A3 | Feedstock price, dry basis | $81.37 / dry short ton | OPEX!B18 | OK |
| A4 | Feedstock moisture | 0.20 | OPEX!B1 | OK |
| A5 | Feedstock price, wet basis | 81.37 / 907.18474 × 0.80 = **0.0717561 $/kg** | derived | Recomputed 0.0717561; OPEX!G34 = 0.0717683 → agrees to 0.017% |
| A6 | (cross-check) wet short-ton price | 81.37 × 0.80 = 65.096 | OPEX!B19 | Exact |
| A7 | Pellet price | 166.0 / 1000 = **0.166 $/kg** ($166/Mg) | Revenues!D4, DCFROI E33 | Revenue back-check: 32,334.44 kg/hr × 8,410 hr / 1000 × 166 = $45,140,818.31/yr vs D28 $45,140,818.59 → 6e-7 relative. Confirms $/Mg, not $/short ton |
| A8 | Electricity | 0.0681 $/kWh | OPEX!B24 | OK — same value in both definition sites |
| A9 | Natural gas | 0.127214388 $/kg | OPEX!B9 | OK. Prior value 0.128328 (generic re-derivation, 2.56 × 0.050128 = 0.128328) was 0.88% high |
| A10 | Natural gas | 2.56416 $/MMBtu | OPEX!B8 | OK (reference only) |
| A11 | Boiler efficiency | 0.97 | OPEX!B12 | OK (reference only — not wired into the model) |
| A12 | CSL | 0.0683344 $/kg | OPEX!B20 | OK |
| A13 | DAP | 0.306355 $/kg | OPEX!B21 | OK — reference only; urea is the consumed N source |
| A14 | Urea | 0.245281667 $/kg | OPEX!B22 | OK — live since Item 29 fix (2026-09-01) |
| A15 | Cooling tower chemicals | 1.67034 $/kg | OPEX!B23 | OK |
| A16 | Makeup water | 0.000271215 $/kg | OPEX!B25 | 0.000123 $/lb × 2.20462 = 0.00027117 → agrees to 0.02% |
| A17 | Blanket WPU0613 correction, 2019 vs 2024 | 0.80869 | derived from FRED | Recomputed (279.5917/185.9917)/1.858871 = 0.808686 → OK |
| A18 | NaOH multiplier | 0.81132 | PCU3251803251804 | Recomputed 0.811306 → OK. **No Kubis figure exists**; PPI proxy, disclosed |
| A19 | Denaturant multiplier | 0.44436 | WPU0571 | Recomputed 0.444348 → OK. **No Kubis figure exists**; PPI proxy, disclosed |
| A20 | DAP / CSL PPI multipliers | 0.58016 / 0.57574 | superseded | Recomputed 0.580148 / 0.575732 → arithmetic OK, but **superseded** by A13/A12 direct prices. Not applied |
| A21 | Operating hours | 8,410 hr/yr | OPEX!B4, Revenues!D2 | OK |
| A22 | Operating days | 8410/24 = 350.41667 | derived | Exact |
| A23 | Labor, 2007$ | $2,479,582 | Labor!D18 | OK |
| A24 | Labor inflation 2007→2019 | 1.23 | Labor!B22 | OK |
| A25 | Labor, 2019$ | $3,049,885.86 | Labor!D25 | 2,479,582 × 1.23 = 3,049,885.86 exactly |
| A26 | Labor burden | 0.90 of labor | OPEX!E76 | OK |
| A27 | Maintenance | 0.03 of ISBL | OPEX!F76 | OK |
| A28 | Property insurance + tax | 0.007 of FCI | OPEX!G76 | OK |
| A29 | Equity / debt fraction | 0.40 / 0.60 | DCFROI B11/B13 | OK — `finance_fraction=0.6` |
| A30 | Loan interest / term | 0.08 / 10 yr | DCFROI B14/B15 | OK |
| A31 | Working capital | 0.05 of FCI | DCFROI B26 | OK |
| A32 | Salvage value | 0.0 | DCFROI B28/B29 | OK |
| A33 | Depreciation, general plant | 7 yr (MACRS7) | DCFROI B31 | OK |
| A34 | Depreciation, steam/power | MACRS20 | DCFROI B32 is **blank** | **Unverifiable** — do not treat as Kubis-matched |
| A35 | Construction schedule | 3 yr, (0.08, 0.60, 0.32) | DCFROI B33–B36 | Sums to 1.00 — OK |
| A36 | Startup time | 0.25 yr (`startup_months=3`) | DCFROI B37 | OK |
| A37 | Startup sales / VOC / FOC fractions | 0.50 / 0.75 / 1.00 | DCFROI B38–B40 | OK |
| A38 | Discount rate (IRR) | 0.10 | DCFROI B41 | OK |
| A39 | Income tax | 0.21 | DCFROI B42 | OK |
| A40 | Indirect cost factors | warehouse 0.04, site dev 0.09, piping 0.045, proratable 0.10, field 0.10, construction 0.20, contingency 0.10, other indirect 0.10 | TCI B28–B39 | OK |
| A41 | Plant life | (2023, 2053) | **not stated by Kubis** | Unverifiable; NREL/BioSTEAM convention |
| A42 | RNG price | 0.83898 $/kg | Revenues!D5 | S3–S5 only; not used by Ref/S-I/S-II |
| A43 | CO2 price | $50 / short ton | Revenues!D6 | S3–S5 only |

## B. Distillation train and heat recovery

| # | Quantity | Value in code | Where | Check |
|---|---|---|---|---|
| B1 | Beer stripper stages | 25 | `beer_stripper_column.py:132` | Matches checklist Item 13 |
| B2 | Beer stripper pressure | 3.2 atm | `beer_column_binarydistillation.py:54`, `elevated_pressure_steam.py:106` | OK |
| B3 | Beer column bottoms target | x_bot 0.001 (that column) / 0.0005 Scenario I spec | `beer_column_binarydistillation.py:53` | Two different targets in two modules — see Finding 5 |
| B4 | Rectification pressure | 3.1 atm | `rectification_column_binarydistillation_adapter.py:87` | OK |
| B5 | Rectification y_top | 0.925 mass → 0.8283 mole | same, :82 | Mass→mole recomputed: 0.828300 — OK |
| B6 | Rectification x_bot | 0.0005 mass → 0.000196 mole | same, :83 | Recomputed 0.00019563 — OK |
| B7 | Reflux factor k | 1.2 | same, :100 | **Not a Kubis value** — BioSTEAM default; Kubis states no reflux ratio (checklist Item 17) |
| B8 | Rectification stages | **25 converged** vs Kubis's stated **24** | adapter docstring, Item 15 disclosure | Checklist Item 15 said this was "not conclusively re-checked" — now confirmed: the default single-feed adapter lands on 25 |
| B9 | Rectification feed stages | Kubis: 16 and 10 (two feeds) | `stage_count_sweep.py`, `rectification_column.py` (N_stages=24) | Two-feed column exists but is opt-in (`--two-feed`, default False). Default runs use one pooled feed — Item 16 still open |
| B10 | Elevated process steam | 4.44 atm (Tsat 147.9 °C) | `elevated_pressure_steam.py:104` | Paper p. 3844 |
| B11 | Reference-case steam | 2.1 atm | same, :105 | OK |
| B12 | Pasteurization pressure | 1.2 atm | `pasteurization_feed_pump.py:60`, `steam_recovery_compressor.py:116` | Compressor outlet ~122.6 °C vs Kubis's 124 °C (1.4 °C) |
| B13 | Clean-steam generator low P | 1.0 atm | `clean_steam_generator.py:59` | Corrected value after the `rigorous=True` flash fix |
| B14 | Compressor isentropic efficiency (steam) | 0.75 | `steam_recovery_compressor.py:117` | **Not a Kubis value** — engineering assumption |
| B15 | Feedwater preheat in / out | 33 °C / 50 °C | `feedwater_preheater.py:119–120` | Paper p. 3843–3844 |
| B16 | Spiral split fraction | 0.25 | same, :123 | Paper's "roughly a quarter" — approximate by construction |
| B17 | Reference condenser duty | 84.9e6 kJ/hr (−20.3 MMkcal/hr) | 4 modules | See Finding 3 — the *reported ratio* is inconsistent across documents |

## C. Biogas boiler / gas turbine

| # | Quantity | Value in code | Kubis (ESI App. A.3, Table 3 / p. 3847) | Check |
|---|---|---|---|---|
| C1 | Boiler / turbine biogas split | 0.61 / 0.39 | 61% / 39%, p. 3847 | Sums to 1.00 — OK |
| C2 | Compressor pressure ratio | 15.4 | 15.4 | OK (Item 20 fix, 2026-08-31) |
| C3 | Turbine isentropic efficiency | 0.90 | 90% | OK |
| C4 | Compressor isentropic efficiency | 0.88 | 88% | OK |
| C5 | Ambient T / P | 298.15 K / 101325 Pa | 25 °C / 1.013 bar | OK |
| C6 | Excess air ratio | 2.0 | **not stated** | Own assumption, disclosed. See Finding 6 |
| C7 | Compressor mechanical efficiency | **absent** | 99% | Not implemented |
| C8 | Combustor efficiency | **absent** | 99.5% | Not implemented |
| C9 | Generator efficiency | **absent** | 98.5% | Not implemented |
| C10 | Turbine inlet / exhaust temperature | **absent** | 1342 °C / 675 °C | Not implemented |
| C11 | Air / fuel feed rate | **absent** | 18.1 / 0.48 kg/s | Not implemented |
| C12 | Net power / thermal efficiency | **absent** (validation target) | 8,830 kW / 37.0% | No target check in code |

## D. CBP fermentation (`cbp_reactor.py`, Kubis ESI App. A.2 Table 2 "Revised")

| # | Quantity | Value in code | Kubis "Revised" | Check |
|---|---|---|---|---|
| D1 | Temperature | **60 °C** (`Temp = 60 + 273.15`, cited to Balch et al. 2017) | **55 °C** | **Mismatch — see Finding 2** |
| D2 | Residence time | 6 days | 6 days | OK |
| D3 | Carbohydrate solubilization | 0.88 (`X_substrate`) | 88% | OK |
| D4 | Conversion to products | 0.882 × 0.97 = 0.85554 | 85.55% | Exact |
| D5 | Conversion to cells (stoichiometric X) | 0.0475 / 0.97 = 0.04897 | 4.75% | Arithmetic exact; **realized** value is ≈1.8% (checklist Item 7, ~2.6× low) |
| D6 | Conversion to byproducts | 4.75% | 4.75% | OK |
| D7 | Contamination loss | 3% | 3% | OK |
| D8 | Total conversion | implied 85.55 + 4.75 + 4.75 + 3.00 = 98.05 | 98.06% | Closes to 0.01 pp — internally consistent |
| D9 | N source | Urea | urea, 0.387 g/L | OK since 2026-09-01 (Item 29) |
| D10 | CSL loading | code uses per-reaction coefficients | 0.64 wt% (Revised, up from 0.155) | **Not verified** — the aggregate wt% implied by the reaction coefficients was not back-computed |
| D11 | Ethanol titer / productivity | not a model input | 50.26 g/L / 8.36 g/L-day | Validation targets, unchecked in code |

## E. Wastewater / anaerobic digestion (`kubis_anaerobic_only_wwt_splice.py`)

| # | Quantity | Value in code | Source | Check |
|---|---|---|---|---|
| E1 | Organics → biogas | 0.921 | AD table, Revised Case | 0.921 + 0.029 = 0.950 = stated 95% total BOD conversion — consistent |
| E2 | Organics → biomass | 0.029 | same | OK |
| E3 | Biogas CH4 fraction | 0.4892 | same (48.92 vol%) | OK |
| E4 | Anaerobic-only WWT CAPEX | $35,128,901.32 | CAPEX!P121 | Workbook total reads 35,128,901.317 → .32. Correct. (Read 2026-09-18) |

## F. Validation targets (not inputs)

| # | Target | Value | Source |
|---|---|---|---|
| F1 | Reference Case MESP | $1.4284884931 / gal | DCFROI B45 / Revenues D10 |
| F2 | Reference Case ethanol production | 60.0267 MM gal/yr | DCFROI B43 (paper: 60.03 MGY) |
| F3 | Reference Case FCI | $271,806,600 | DCFROI B4/B5, TCI B42 |
| F4 | Scenario II MESP | $1.34 / gal | paper Table 1 |
| F5 | Boiler CAPEX (S2) | $1,662,120 (2004$) / $2,524,344.75 (2019$) | workbook row 126 + Appendix_B |
| F6 | Biogas turbine + heat recovery CAPEX | $6,697,687.50 + $334,884.375 = $7,032,571.875 | same |
| F7 | Ethanol yield | 0.46 g/g solubilized carbohydrate; 85.6 gal/dry Mg | paper p. 3843 |

---

## Findings from this pass

**1. RETRACTED (2026-09-18). The AD CAPEX constant is correct.** `CAPEX!P121`, labelled "Anerobic Digester", reads 35,128,901.317 — so `KUBIS_WWT_ANAEROBIC_ONLY_CAPEX_USD = 35_128_901.32` matches the workbook exactly. The earlier claim came from adding the two *rounded* component figures quoted in the code comment (27,618,306.16 + 7,510,595.14), which lose a cent between them. The components themselves check out: `P112` = 27,618,306.161 for the biodigester, and `P113:P120` sum to 7,510,595.16 across the eight NREL-2011 ancillary items. Nothing to fix.

**2. Fermentation temperature disagrees with Kubis and is not on any checklist.** `cbp_reactor.py:129` sets 60 °C citing Balch et al. 2017; Kubis ESI App. A.2 Table 2 states 55 °C for **both** the Original and Revised condition sets (`KUBIS_AUDIT_HANDOFF.md` lines 382). A 5 °C offset changes reactor duty, cooling load and VLE slightly. This is the only Table 2 row I found where the code and the table disagree without a disclosure comment. Worth adding as a checklist item, with the note that `cbp_reactor.py` is a shared file under the two-tier sign-off rule.

**3. The condenser-duty ratio is reported four different ways across current documents.** 2.61× (221.5M kJ/hr) and 2.63× (223.4M) in the checklist's Item 18 / status refresh; 3.14× (266.2M), 3.20× (271.3M / 272.0M) and 3.21× (272.4M) in the more recent full-Scenario-II and corn stover runs. These come from different configurations (WWT fork vs. full Tier A+B, placeholder vs. real sieve recycle), but nothing currently states which number belongs to which configuration. Before this goes anywhere external, pin one canonical figure per named configuration — `kubis_saf_pellet_alignment_review_FINDINGS.md` item 10 is also blocked on exactly this.

**4. The pellet price Monte Carlo mode contradicts the deterministic baseline — and uses the value the audit explicitly rejected.** `kubis_saf_price_params.py` sets `Triangle(0.050, 0.180, 0.331)` while `pellet_bagged.price` is built at 0.166 $/kg. Two problems: the triangular mode (0.180) is not the baseline the model is solved at (0.166), which biases the MC away from the deterministic point; and 0.180 is precisely the $180/Mg figure from OPEX!I4 that `parameters_kubis_tea_economics.py` Section 5 concluded is vestigial and *not* part of the authoritative Reference Case. Recommend mode = 0.166. (The electricity parameter does this correctly — its mode is the live baseline.)

**5. Two different bottoms targets for the beer column.** `beer_column_binarydistillation.py` uses x_bot = 0.001 ("Kubis's one explicit spec for this column"); `beer_stripper_column.py` targets 0.0005, described as the Scenario I bottoms target. Both are labeled as Kubis's. Only one can be the beer-column spec — worth resolving which, even though the BinaryDistillation version is documented as a diagnostic that Kubis's design does not contain.

**6. The gas turbine implements 3 of Kubis's ~11 stated Table 3 parameters.** Pressure ratio and the two isentropic efficiencies were corrected (Item 20); mechanical 99%, combustor 99.5%, generator 98.5%, TIT 1342 °C, exhaust 675 °C, and the 18.1 / 0.48 kg/s air and fuel rates are not represented. Two consequences: modeled net power cannot be checked against Kubis's 8,830 kW / 37.0%, and `EXCESS_AIR_RATIO = 2.0` is a free assumption when Kubis's own air/fuel ratio (18.1 / 0.48 = 37.7 mass basis) could constrain it directly. That is a cheap, concrete way to close out the last open part of Item 20.

**7. `parameters_kubis_tea_economics.py` is documentation-only, and all three of its flagged discrepancies are now fixed in the live code.** Nothing imports it (grep-confirmed across the tree) — it is referenced only in comments. The feedstock $/kg, pellet $/kg and natural gas $/kg it flagged have all since been corrected in the drivers. No action needed, but be aware that editing it changes nothing at runtime.

**8. No drift between the two copies of the codebase.** Every `KUBIS_*` constant is defined identically in `Cornstover/Pellet/` and `Cornstover/BioSTEAM updated fork/`. Confirmed value-by-value. The duplication remains a maintenance hazard, not a current bug.

**9. Still-open items confirmed unchanged.** RO-grade and process water are still on BioSTEAM defaults ($0.00056 / $0.00027 per kg, Humbird basis) with no Kubis figure to align to; NaOH and denaturant remain PPI proxies with no Kubis line item; `steam_power_depreciation='MACRS20'` and `duration=(2023, 2053)` remain unverifiable against a blank/absent source cell.

## What this pass did not verify

- **Superseded 2026-09-18 for the spreadsheets.** `TEA Economics 6.22.23.xlsm` (DCFROI Ref. Case, OPEX, Revenues, Labor, CAPEX, TCI, AD table, Fermentors) and `Appendix B.xlsx` (CAPEX) have now been read directly and every cited cell matched. The paper PDF and ESI appendices have still not been re-read — those remain as transcribed into the code and audit record.
- No model was executed. Every check above is static: arithmetic, units, cross-file consistency. Runtime-dependent claims — realized conversions, achieved column compositions, condenser duty, MESP/MSSP — are reported as they appear in the existing records, not re-measured.
- D10 (CSL loading 0.64 wt%) was not back-computed from the per-reaction coefficients.
