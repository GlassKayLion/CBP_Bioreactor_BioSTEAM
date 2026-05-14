# Session Log — 2026-05-14
## Inflation-Adjusted Integrated CBP + ETJ Biorefinery Files

### Objective

Create 2025-price-basis versions of the three integrated CBP + ETJ biorefinery simulation files (Cornstover, Poplar, Switchgrass). The original files contained a mix of price years — CBP stream prices inflated to 2024$ via a single blanket WPU0613 index inside `Build_Flowsheet()`, ETJ stream and catalyst prices in ~2022$, and utilities at 2024 values. The goal was to bring every price to a consistent 2025$ basis using commodity-specific indices.

---

### Background: Price Basis Mismatch in the Source Files

The source files had three separate price layers that did not share a common year:

| Layer | Source | Year |
|---|---|---|
| CBP stream prices (DAP, CSL, NaOH, denaturant, natural gas) | NREL Humbird 2011 template × WPU0613 (2007→2024) | 2024$ |
| Feedstock prices (cornstover, poplar, switchgrass) | BTR 2022$ × feedstock-specific PPI 2022→2024 | 2024$ |
| ETJ stream prices (Hydrogen_In, RN, RD) | `etj_settings.py` hardcoded | ~2022$ |
| ETJ catalyst prices (R201, R202, R203) | `etj_settings.py` hardcoded | ~2022$ |
| Electricity | EIA Table 5.3 | 2024$ |
| Natural gas (BT) | EIA AEO | 2024$ |

---

### Step 1 — Copy Source Files to Create Inflation-Adjusted Versions

Three new files were created by copying the existing non-adjusted integrated files:

| New File | Copied From |
|---|---|
| `Cornstover/cbp_etj_biorefinery_cornstover_inflation_adjusted.py` | `cbp_etj_biorefinery_43.py` |
| `Poplar/cbp_etj_biorefinery_poplar_BTR_inflation_adjusted.py` | `cbp_etj_biorefinery_poplar_BTR.py` |
| `Switchgrass/cbp_etj_biorefinery_switchgrass_BTR_inflation_adjusted.py` | `cbp_etj_biorefinery_switchgrass_BTR.py` |

Each file received an updated module docstring identifying it as an inflation-adjusted 2025$ file, updated `_OUTPUT_DIR` paths (e.g. `CBP_ETJ_IA`, `CBP_ETJ_Poplar_BTR_IA`, `CBP_ETJ_Switchgrass_BTR_IA`), and an updated print statement.

---

### Step 2 — Correct CBP Stream Prices (All Three Files)

`Build_Flowsheet()` applies a blanket WPU0613 (Basic Inorganic Chemicals) inflation factor of 1.8589 (2007→2024) to every NREL stream price. We overrode each CBP stream with its own commodity-specific 2007→2025 ratio immediately after `Build_Flowsheet()` returns. The ratio format is `(commodity 2025 index) / (WPU0613 2007→2024 factor 1.8589)`.

| Stream | Index | Correction Factor | Rationale |
|---|---|---|---|
| DAP | PCU325312325312 (Phosphatic Fertilizer Mfg) | × 1.1037 | 2.0517 / 1.8589 |
| CSL | WPU012202 (Farm Products: Corn) | × 0.6553 | 1.2181 / 1.8589 |
| NaOH | PCU3251803251804 (Sodium Hydroxide) | × 0.9013 | 1.6754 / 1.8589 |
| Denaturant | WPU0571 (Gasoline) | × 0.5163 | 0.9598 / 1.8589 |

Each override is wrapped in a `try/except AttributeError` block to be safe if a stream is absent in a particular flowsheet configuration.

---

### Step 3 — Correct Natural Gas Price (All Three Files)

The boiler/turbogenerator (`FE.BT`) natural gas price was updated from the 2024 EIA value ($0.110/kg) to the 2025 MHHNGSP (Henry Hub Natural Gas Spot Price) annual average.

- 2025 MHHNGSP annual average: $3.527/MMBtu
- Converted to $/kg: **$0.1768/kg**
- Applied as: `FE.BT.natural_gas_price = 0.1768`

---

### Step 4 — Correct ETJ Product Stream Prices (All Three Files)

The ETJ product and co-feed stream prices in `etj_settings.py` are ~2022$. We overrode them directly on the stream objects after `create_etj_system_no_facilities()`:

| Stream | 2022$ Price | 2025$ Price | Index / Source |
|---|---|---|---|
| `Hydrogen_In` | $8.46/kg | **$11.038/kg** | WPU06790309 ratio 1.3047 |
| `RN` (renewable naphtha) | $0.71/kg | **$0.5228/kg** | BASF annual naphtha ratio 0.7364 |
| `RD` (renewable diesel) | $1.888/kg | **$1.1959/kg** | DDFUELUSGULF spot ratio 0.6334 |

---

### Step 5 — Correct ETJ Catalyst Prices (All Three Files)

During investigation we discovered that ETJ catalyst costs are not stream prices — they are stored as `float` attributes directly on the reactor unit objects (`unit.catalyst_price`) inside `etj_no_facilities.py`. They must be overridden on the unit objects after the ETJ system is built.

| Reactor | Unit | 2022$ Price | 2025$ Price | Index |
|---|---|---|---|---|
| R201 — Dehydration | `FE.R201.catalyst_price` | $36.81/kg | **$31.02/kg** | WPU061 ratio 0.8427 |
| R202 — Oligomerization | `FE.R202.catalyst_price` | $158.4/kg | **$184.31/kg** | WPU102 ratio 1.1636 |
| R203 — Hydrogenation | `FE.R203.catalyst_price` | $59.12/kg | **$68.74/kg** | WPU102 ratio 1.1636 |

---

### Step 6 — Correct Electricity Price (All Three Files)

EIA Table 5.3 (Electric Power Monthly, industrial sector annual average) was used to update the electricity price from the 2024 value to the 2025 value.

- 2024 value: $0.0813/kWh
- 2025 Jan–Dec industrial average: 8.6075 ¢/kWh → **$0.08608/kWh**
- Applied as the `electricity_price` parameter default in `simulate_biorefinery()`

---

### Step 7 — Correct Feedstock Prices with Feedstock-Specific PPIs (All Three Files)

The source files inflated the 2022$ feedstock price to 2024$ using the feedstock-specific PPI. The IA files extend this to 2025$ using the same PPI series. Each override is placed in the CBP corrections block immediately after the natural gas correction, so it takes effect before simulation.

#### Cornstover — WPU012202 (BLS Farm Products: Corn PPI)

| Year | Index Value |
|---|---|
| 2022 annual avg | 289.609 |
| 2025 annual avg | 172.287 |
| Ratio (2022→2025) | **0.5949** |

```python
FE.stream["cornstover"].price = 70/907.15 * 172.287/289.609
```

Parameter default also updated: `cornstover_price: float = 70/907.15 * 172.287/289.609`

#### Poplar — WPU0812 (BLS Hardwood Lumber PPI)

Downloaded `WPU0812.csv` into the `CBP_Biorefinery` folder.

| Year | Index Value |
|---|---|
| 2022 annual avg | 289.664 |
| 2025 annual avg | 278.837 |
| Ratio (2022→2025) | **0.9626** |

```python
FE.stream["poplar"].price = 70/907.185 * 278.837/289.664
```

Parameter default also updated: `poplar_price: float = 70/907.185 * 278.837/289.664`

#### Switchgrass — WPU01 (BLS Agricultural Products PPI)

Downloaded `WPU01.csv` into the `CBP_Biorefinery` folder. Note: WPU01 uses a different index base year than the earlier 2022→2024 series used in the source file (`222.757/250.700`); the downloaded CSV contains values in the ~22–28 range reflecting the current BLS base year.

| Year | Index Value |
|---|---|
| 2022 annual avg | 23.692 |
| 2025 annual avg | 27.867 |
| Ratio (2022→2025) | **1.1762** |

```python
FE.stream["switchgrass"].price = 70/907.15 * 27.867/23.692
```

Parameter default also updated: `switchgrass_price: float = 70/907.15 * 27.867/23.692`

---

### Files Modified / Created

| File | Status |
|---|---|
| `Cornstover/cbp_etj_biorefinery_cornstover_inflation_adjusted.py` | Created — fully updated |
| `Poplar/cbp_etj_biorefinery_poplar_BTR_inflation_adjusted.py` | Created — fully updated |
| `Switchgrass/cbp_etj_biorefinery_switchgrass_BTR_inflation_adjusted.py` | Created — fully updated |

All three files share a consistent 2025$ price basis across: CBP process streams, ETJ product streams, ETJ catalyst prices, natural gas, electricity, and feedstocks.

---

### Price Summary Table (2025$ Basis)

| Item | Old Value | New Value (2025$) | Source |
|---|---|---|---|
| DAP | NREL 2007$ × 1.8589 | × 1.1037 correction | PCU325312325312 |
| CSL | NREL 2007$ × 1.8589 | × 0.6553 correction | WPU012202 |
| NaOH | NREL 2007$ × 1.8589 | × 0.9013 correction | PCU3251803251804 |
| Denaturant | NREL 2007$ × 1.8589 | × 0.5163 correction | WPU0571 |
| Natural gas (BT) | $0.110/kg | $0.1768/kg | MHHNGSP 2025 avg |
| Electricity | $0.0813/kWh | $0.08608/kWh | EIA Table 5.3 2025 |
| Hydrogen_In | $8.46/kg | $11.038/kg | WPU06790309 |
| Renewable naphtha (RN) | $0.71/kg | $0.5228/kg | BASF naphtha |
| Renewable diesel (RD) | $1.888/kg | $1.1959/kg | DDFUELUSGULF |
| Dehydration catalyst (R201) | $36.81/kg | $31.02/kg | WPU061 |
| Oligomerization catalyst (R202) | $158.4/kg | $184.31/kg | WPU102 |
| Hydrogenation catalyst (R203) | $59.12/kg | $68.74/kg | WPU102 |
| Cornstover feedstock | $70/dry ton (2022$) | × WPU012202 ratio 0.5949 | BLS Farm Products: Corn |
| Poplar feedstock | $70/dry ton (2022$) | × WPU0812 ratio 0.9626 | BLS Hardwood Lumber |
| Switchgrass feedstock | $70/dry ton (2022$) | × WPU01 ratio 1.1762 | BLS Agricultural Products |
