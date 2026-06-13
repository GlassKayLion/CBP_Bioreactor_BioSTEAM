# Brief — Hafi Parameters Refactor

> Date: 2026-06-04
> Scope: `Biorefinery grouped by feedstock choice/Cornstover/`

---

## 1. Summary

Four new files were created in the Cornstover folder by extracting every
hardcoded numeric parameter from three existing scripts and centralising them
in a single `parameters.py` module. The baseline files are **not modified**.

| New file | Source |
|---|---|
| `gsa_saf_hafi.py` | `CBP_Biorefinery/gsa_saf.py` |
| `cbp_etj_biorefinery_cornstover_IA_past3_hafi.py` | `cbp_etj_biorefinery_cornstover_IA_pasteurization_3.py` (same folder) |
| `cbp_reactor_hafi.py` | `CBP_Biorefinery/cbp_reactor.py` |
| `parameters.py` | *(new — no source)* |

All four files live in
`Biorefinery grouped by feedstock choice/Cornstover/`.

Each refactored script opens with a `from parameters import (...)` block. No
logic, algorithm, or comment was altered — only numeric literals that
represent physical constants, economic data, or process design specifications
were replaced with named references.

---

## 2. Quality-assurance process

The refactor was executed by a supervised multi-agent workflow:

- **Three writer agents** (one per script) created the initial copies in
  parallel, replacing literals with parameter names.
- **One supervisor agent** reviewed each copy against its original in three
  sequential rounds, checking for value-integrity violations (hallucinated
  numbers), missed extractions, broken expressions, and missing imports.
- **Writers applied corrections** after each supervisor round before the next
  review began.

All three files were marked **approved** by the supervisor after the third
and final round. Specific verification notes per file are in Section 4.

---

## 3. `parameters.py` — structure

`parameters.py` is the authoritative source of truth for all extracted
values. The Python variables take precedence; `Hafi Parameters.xlsx` is
loaded at import for cross-reference and documentation only (it does **not**
override any variable).

### 3.1 Sections and counts

| # | Section | Variables |
|---|---|---|
| 1 | Physical constants and unit conversions | 8 |
| 2 | Plant operations | 2 |
| 3 | TEA economic basis | 3 |
| 4 | Feedstock price (cornstover) | 4 |
| 5 | Ethanol co-product price | 3 |
| 6 | Feedstock flow and scale parameters | 3 |
| 7 | CBP reactor design | 6 |
| 8 | Disc mill cost correlation | 8 |
| 9 | Pasteurization unit design | 3 |
| 10 | Solubilization reaction conversions | 16 |
| 11 | Contamination loss reactions | 5 |
| 12 | Fermentation reaction conversions | 9 |
| 13 | Nutrient stoichiometric coefficients | 8 |
| 14 | Inflation adjustment multipliers (CBP streams) | 4 |
| 15 | ETJ system stream and catalyst prices | 6 |
| 16 | GSA / uncertainty analysis parameters | 12 |
| 17 | Hafi Parameters.xlsx cross-reference loader | function + dict |
| | **Total defined** | **101** |

99 names are imported across the three refactored scripts; 2 extras
(`OPERATING_DAYS`, `CBP_TEMP_C`) are defined for documentation completeness
but not strictly required by any import block. Zero missing names confirmed
by cross-check at the time of generation.

### 3.2 Hafi Parameters mapping

Where a variable corresponds to a parameter in `Hafi Parameters.xlsx`, its
entry in `parameters.py` carries a comment block with the Hafi baseline,
low, high, and distribution type. The table below lists every such mapping
and notes where the authoritative script value differs from the Hafi
baseline (and why).

| `parameters.py` variable | Hafi parameter name | Hafi baseline | Script value | Notes |
|---|---|---|---|---|
| `OPERATING_DAYS` | Operating days | 330 days/yr | 330 (Hafi baseline adopted) | `OPERATING_HOURS = 8410` hr/yr (Lynd basis) remains the primary variable used in scripts |
| `ELECTRICITY_PRICE` | Electricity cost | 0.0826 USD/kWh | 0.0813 | 0.0813 is EIA Table 5.3 2024 annual avg; Hafi baseline is Mar 2025 US avg. Authoritative value: 0.0813. |
| `RN_PRICE` | Renewable naphtha price | 0.57 USD/kg | 0.6049 | Hafi = 2025 avg; script = $0.71 (2022$) × BASF naphtha 2024/2022 ratio 0.8519 → 2024$. |
| `RD_PRICE` | Renewable diesel price | 1.28 USD/kg | 1.2725 | $1.888 (2022$) × DDFUELUSGULF 2024/2022 ratio 0.6740. Close to Hafi baseline. |
| `HYDROGEN_IN_PRICE` | Hydrogen cost | 3.7 USD/kg | 9.553 | Hafi = ATR delivered; script = ATR + compression + transport, 2022→2024 adjusted. Different scope, both documented. |
| `R201_CATALYST_PRICE` | Dehydration catalyst price | 36.8 USD/kg | 31.40 | $36.81 (2022$) × WPU061 Industrial Chemicals 2024/2022 ratio 0.8530. |
| `R202_CATALYST_PRICE` | Oligomerization catalyst price | 133.8 USD/kg | 158.20 | $158.4 (2022$) × WPU102 Nonferrous Metals ratio 0.9987. |
| `R203_CATALYST_PRICE` | Hydrogenation catalyst price | 53.17 USD/kg | 59.04 | $59.12 (2022$) × WPU102 ratio 0.9987. |

---

## 4. Per-file verification notes

### 4.1 `gsa_saf_hafi.py` — 18 parameters extracted

All 18 imported values verified exact. One cosmetic discrepancy: an inline
comment on line 259 (in the SAF production metric lambda) still references
the old snake_case name `SAF_density_kggal` rather than the new
`SAF_DENSITY_KGGAL`. This is a documentation inconsistency with no
execution impact.

Parameters extracted:

```
SAF_DENSITY_KGL, LITER_PER_GALLON, SAF_DENSITY_KGGAL, OPERATING_HOURS,
SPLIT_LB, SPLIT_UB, ETHANOL_DENSITY_KGGAL, ETHANOL_PRICE_BASELINE_GAL,
ETHANOL_PRICE_LB_GAL, ETHANOL_PRICE_UB_GAL, EQUIP_COST_WIDEN_FACTOR,
EQUIP_COST_DEFAULT_FACTOR, UNCERTAINTY_LB_MULT, UNCERTAINTY_UB_MULT,
MORRIS_NUM_LEVELS, MORRIS_SPLIT_CLAMP_LO, MORRIS_SPLIT_CLAMP_HI,
LHS_N_SAMPLES
```

---

### 4.2 `cbp_etj_biorefinery_cornstover_IA_past3_hafi.py` — 30 parameters extracted

All 30 values verified exact. Key structural note: `SCALE_RANGES` and
`SCALE_LABELS` are imported from `parameters.py` but the `__main__` block
copies them into local `_SCALE_RANGES` / `_SCALE_LABELS` variables before
the conditional `if BASELINE_ONLY:` mutation, so the module-level imports
are never mutated. The cornstover price formula is preserved as:

```python
cornstover_price: float = (
    CORNSTOVER_PRICE_BTR_DRY_TON / CORNSTOVER_BTR_TONS_PER_KG
    * WPU012202_2024 / WPU012202_2022
),
```

which evaluates identically to the original `70/907.15 * 170.3730/289.6091`.

Parameters extracted:

```
FEEDSTOCK_TOTAL_FLOW, CEPCI, ELECTRICITY_PRICE, CORNSTOVER_PRICE_BTR_DRY_TON,
CORNSTOVER_BTR_TONS_PER_KG, WPU012202_2024, WPU012202_2022,
ETHANOL_COPRODUCT_PRICE_2007_GAL, PCU325193325193_2024, PCU325193325193_2007,
DAP_INFL, CSL_INFL, NAOH_INFL, DENATURANT_INFL, NATURAL_GAS_PRICE,
HYDROGEN_IN_PRICE, RN_PRICE, RD_PRICE, R201_CATALYST_PRICE,
R202_CATALYST_PRICE, R203_CATALYST_PRICE, ETHANOL_DENSITY_KGL,
LITER_PER_GALLON, OPERATING_HOURS, SAF_DENSITY_KGL, SAF_DENSITY_KGGAL,
T_PAST_C, P_PAST_ATM, TAU_PER_TANK, SCALE_RANGES, SCALE_LABELS
```

---

### 4.3 `cbp_reactor_hafi.py` — 50+ parameters extracted

All values verified exact. Specific structural verifications:

- `CBP_TEMP_K = CBP_TEMP_C + 273.15 = 333.15 K` — correctly preserves the
  original `60 + 273.15` without duplicating the arithmetic in the class
  attribute.
- Both `@cost` decorator expressions for `kW` evaluate identically:
  - `Disc_Mill_Lynd`: `kW = DISC_MILL_KW_SPECIFIC * MJ_TO_KW * DISC_MILL_SCALE`
  - `Consolidated_Bioprocessing_Units`: `kW = DISC_MILL_KW_SPECIFIC * MJ_TO_KW * DISC_MILL_SCALE / DISC_MILL_DENSITY`
- Correctly left as literals (not extracted): `101325` Pa (atmospheric
  pressure), `Nmin=2`, `Nmax=36`, `0.999` (convergence guard), `24` (unit
  conversion hr/day), `1e-3` (mass balance tolerance), stoichiometric
  coefficients embedded in reaction equation strings.

Parameters extracted (representative; full list in import block of file):

```
MJ_TO_KW, DISC_MILL_SCALE, DISC_MILL_COST, DISC_MILL_CE, DISC_MILL_N,
DISC_MILL_BM, DISC_MILL_KW_SPECIFIC, DISC_MILL_DENSITY, DISC_MILL_LIFETIME,
CBP_V_WF, CBP_DAYS, CBP_TAU_0, CBP_VOL, CBP_TEMP_K,
X_GLUCAN_GLUCOSE, X_GLUCAN_OLIGOMER, X_GLUCAN_HMF, X_GALACTAN_OLIGOMER,
X_GALACTAN_HMF, X_MANNAN_OLIGOMER, X_MANNAN_HMF, X_SUCROSE_HMF,
X_XYLAN_XYLOSE, X_XYLAN_OLIGOMER, X_XYLAN_FURFURAL,
X_ARABINAN_ARABINOSE, X_ARABINAN_OLIGOMER, X_ARABINAN_FURFURAL,
X_ACETATE_ACETICACID, X_LIGNIN_SOLUBLE,
LOSS_X_GLUCOSE, LOSS_X_XYLOSE, LOSS_X_ARABINOSE, LOSS_X_GALACTOSE, LOSS_X_MANNOSE,
X_GLUCOSE_ETHANOL, X_GLUCOSE_BIOMASS, X_GLUCOSE_GLYCEROL, X_GLUCOSE_SUCCINATE,
X_XYLOSE_ETHANOL, X_XYLOSE_BIOMASS, X_XYLOSE_GLYCEROL, X_XYLOSE_XYLITOL,
X_XYLOSE_SUCCINATE, CSL_H2O, CSL_LACTIC, CSL_PROTEIN, CSL_CONV,
CSL_COEFF_GLU, DAP_COEFF_GLU, CSL_COEFF_XYL, DAP_COEFF_XYL
```

---

## 5. What was intentionally left as literals

The following categories of numeric literals were **not** extracted, as they
are algorithmic, structural, or stoichiometric quantities that are not
parameters in the TEA/GSA sense:

- Convergence guards: `0.999` (conversion cap), `1e-9` (near-zero guard)
- Atmospheric pressure: `101325` Pa (appears in `P=101325` BioSTEAM defaults)
- Unit conversions embedded in reaction strings (stoichiometric coefficients
  in the string argument to `Rxn(...)`, e.g. `"3 Xylose -> 5 Ethanol + 5 CO2"`)
- BioSTEAM structural bounds: `Nmin=2`, `Nmax=36`
- Mass-balance tolerance: `1e-3`
- `24` hours/day (unit conversion in `_init`)
- Phase flags: `'l'`, `'g'`
- Boolean flags, index values, `None`

---

## 6. How to use the new files

The refactored files are drop-in replacements for their originals. Because
`parameters.py` lives in the same Cornstover directory, the import resolves
automatically when that directory is on `sys.path` (which it is whenever the
cornstover script is run directly or `CBP_Biorefinery` is on the path).

To adjust a parameter for a sensitivity sweep, edit `parameters.py` once;
all three scripts pick up the change automatically.

To use the Hafi Parameters.xlsx ranges for GSA bounds, refer to the comment
blocks in `parameters.py` sections 2–16, which list the Hafi low and high
values alongside the authoritative baseline.

---

## 7. Files changed / created

| Action | Path |
|---|---|
| Created | `Cornstover/parameters.py` |
| Created | `Cornstover/gsa_saf_hafi.py` |
| Created | `Cornstover/cbp_etj_biorefinery_cornstover_IA_past3_hafi.py` |
| Created | `Cornstover/cbp_reactor_hafi.py` |
| Unchanged | `CBP_Biorefinery/gsa_saf.py` |
| Unchanged | `CBP_Biorefinery/cbp_reactor.py` |
| Unchanged | `Cornstover/cbp_etj_biorefinery_cornstover_IA_pasteurization_3.py` |
