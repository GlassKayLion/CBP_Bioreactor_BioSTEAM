# Session Log — 2026-05-14

## Task
Create poplar BTR and switchgrass BTR versions of `cbp_etj_biorefinery_43.py` (integrated CBP + ETJ biorefinery model).

---

## Files Investigated

| File | Purpose |
|------|---------|
| `Biorefinery grouped by feedstock choice/Cornstover/cbp_etj_biorefinery_43.py` | Source template (825 lines); integrated CBP + ETJ system for corn stover |
| `Biorefinery grouped by feedstock choice/Poplar/CBP_Biorefinery_Poplar_BTR.py` | Poplar BTR CBP-only flowsheet; selected over Delivered scenario per user instruction |
| `Biorefinery grouped by feedstock choice/Switchgrass/CBP_Biorefinery_Switchgrass_BTR_C_therm_1.py` | Switchgrass BTR CBP-only flowsheet; selected over Khanna scenario per user instruction |
| `gsa_saf.py` | GSA/Monte Carlo module for integrated SAF system; contains the Xylan normalization fix |

---

## Xylan Normalization Fix — Assessment

**Location:** `gsa_saf.py`, inside `Construct_Model_At_Scales_SAF()` (lines 396–406).

**What it does:** Registers a pre-`_run()` specification on `R337` that calls `_normalize_conversions()` on both `R337.solubilization` and `R337.fermentation` before each simulation. This prevents `InfeasibleRegion` errors when Morris sampling perturbs multiple Xylan-consuming reactions such that their individual conversions sum to >100%.

**Decision:** The fix does **not** need to be reproduced in the integrated model files. `gsa_saf.Construct_Model_At_Scales_SAF()` uses `F.unit.R337` and `F.stream[feedstock_name]` generically — it applies correctly to poplar and switchgrass without modification, because both feedstocks go through the same `R337` CBP reactor unit.

---

## Files Created

### 1. `Biorefinery grouped by feedstock choice/Poplar/cbp_etj_biorefinery_poplar_BTR.py`

**Changes from `cbp_etj_biorefinery_43.py`:**

- Path bootstrap: added `str(_HERE)` (`Poplar/`) to `sys.path` so `CBP_Biorefinery_Poplar_BTR` is importable when used as a library (not just `__main__`).
- `Build_Flowsheet` import: `from CBP_Biorefinery_Poplar_BTR import Build_Flowsheet`
- Feedstock price parameter renamed: `cornstover_price` → `poplar_price`
- Default feedstock price: `70/907.185 * 263.337/289.664` USD/kg
  - $70/dry ton (2022$) DOE 2023 Billion-Ton Report, woody biomass
  - Inflated to 2024$ via WPU0812 BLS Hardwood Lumber PPI (263.337/289.664)
- Output directory: `CBP_Biorefinery/Output/CBP_ETJ_Poplar_BTR/`
- All output file name strings updated from `CBP_ETJ` → `CBP_ETJ_Poplar_BTR`
- Plot titles updated to include "Poplar BTR"
- `feedstock_name='poplar'` in `__main__` block call to `Construct_Model_At_Scales_SAF`
- Error message in `Build_Flowsheet` result unpacking updated to reference `CBP_Biorefinery_Poplar_BTR.py`
- Print banner updated: "Integrated CBP + ETJ Biorefinery — Poplar BTR"

### 2. `Biorefinery grouped by feedstock choice/Switchgrass/cbp_etj_biorefinery_switchgrass_BTR.py`

**Changes from `cbp_etj_biorefinery_43.py`:**

- Path bootstrap: added `str(_HERE)` (`Switchgrass/`) to `sys.path` so `CBP_Biorefinery_Switchgrass_BTR_C_therm_1` is importable when used as a library.
- `Build_Flowsheet` import: `from CBP_Biorefinery_Switchgrass_BTR_C_therm_1 import Build_Flowsheet`
- Feedstock price parameter renamed: `cornstover_price` → `switchgrass_price`
- Default feedstock price: `70/907.15 * 222.757/250.700` USD/kg
  - $70/dry ton (2022$) DOE 2023 Billion-Ton Report, herbaceous bioenergy crops
  - Inflated to 2024$ via WPU01 BLS Agricultural Products PPI (222.757/250.700)
- Output directory: `CBP_Biorefinery/Output/CBP_ETJ_Switchgrass_BTR/`
- All output file name strings updated from `CBP_ETJ` → `CBP_ETJ_Switchgrass_BTR`
- Plot titles updated to include "Switchgrass BTR"
- `feedstock_name='switchgrass'` in `__main__` block call to `Construct_Model_At_Scales_SAF`
- Error message in `Build_Flowsheet` result unpacking updated to reference `CBP_Biorefinery_Switchgrass_BTR_C_therm_1.py`
- Print banner updated: "Integrated CBP + ETJ Biorefinery — Switchgrass BTR"

---

## Unchanged Elements (intentional)

- All simulation logic, utility agent construction, WWT connection, BT gas connection, splitter logic, ETJ system construction, OSBL unit list, and TEA setup are identical across all three feedstock files.
- Ethanol co-product price formula unchanged (PCU325193325193 inflation basis; feedstock-agnostic).
- Product stream prices (H2 $8.46/kg, RN $0.71/kg, RD $1.888/kg, SAF via MSSP solve) unchanged.
- `gsa_saf.py` not modified.

---

## Feedstock Pricing Summary

| Feedstock | Price (USD/kg, 2024$) | Source | PPI Index |
|-----------|----------------------|--------|-----------|
| Corn stover | `70/907.15 * [WPU0613 ratio]` | BTR 2023 [12] | WPU0613 Basic Inorganic Chemicals |
| Poplar | `70/907.185 * 263.337/289.664` | BTR 2023 [12] | WPU0812 Hardwood Lumber |
| Switchgrass | `70/907.15 * 222.757/250.700` | BTR 2023 [12] | WPU01 Agricultural Products |
