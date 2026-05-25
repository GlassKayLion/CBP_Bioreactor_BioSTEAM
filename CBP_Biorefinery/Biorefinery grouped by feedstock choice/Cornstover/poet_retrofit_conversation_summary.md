# POET Ohio Retrofit TEA — Conversation Summary

**Date:** May 19, 2026  
**Topic:** Techno-economic analysis of a CBP + ATJ retrofit onto the POET Ohio corn ethanol biorefinery, modeled in BioSTEAM.

---

## 1. POET Ohio Plant — Background

**Question:** Do you have schematics and unit processes for the POET ethanol plant in Ohio?

**Summary:** No proprietary schematics exist publicly. The POET Ohio facilities (Leipsic, Fostoria, Marion) are conventional corn dry-mill biorefineries using POET's patented **BPX™ process**, which eliminates high-temperature jet cooking and reduces energy use by 8–15% versus conventional designs. Co-products include DDGS, corn oil, CO₂, and an asphalt rejuvenator. Six Ohio/Indiana plants have combined-heat-and-power (CHP) systems installed.

**Capacities:**
| Plant | Location | Capacity |
|---|---|---|
| POET Biorefining – Leipsic | Leipsic, OH | ~68 MGY |
| POET Biorefining – Fostoria | Fostoria, OH | ~68 MGY |
| POET Biorefining – Marion | Marion, OH | ~69 MGY |

---

## 2. NREL Report Alignment

**Question:** Does the POET plant follow NREL report standards?

NREL's flagship ethanol design reports (e.g., TP-5100-47764) target **cellulosic/lignocellulosic** ethanol, not conventional corn dry-grind. The most relevant reference for POET's process is **Kwiatkowski et al. 2006** (*Ind. Crops Prod.* 23, 288–296). POET broadly follows the dry-mill framework but departs from NREL's baseline via BPX™ (no jet cooker) and CHP (exceeds NREL baseline energy efficiency).

---

## 3. BioSTEAM `biorefineries` Package Inspection

**Installed:** `biorefineries==2.35.1`, `biosteam==2.53.10`

**Most relevant module: `biorefineries.corn`** — conventional dry-grind at ~44 MGY (46,375 kg/hr), requiring a **1.545× scale factor** for POET Ohio. Uses `ConventionalEthanolTEA` from `biorefineries.corn.tea`. Shares 13 chemicals with `biorefineries.cornstover`.

---

## 4. User's CBP Module — `CBP_Modified_Biorefinery.py`

The user provided their own CBP implementation:

**Organism: *Clostridium thermocellum*** — a thermophilic CBP bacterium (55°C) that simultaneously secretes cellulases and ferments sugars to ethanol. Distinct from *C. phytofermentans* (mesophile, ~35°C) used in earlier literature. *C. thermocellum* co-produces acetate, formate, and lactate alongside ethanol — these are captured in the stoichiometry via an EtOH selectivity parameter.

**CBP definition:** Consolidated Bioprocessing (CBP) — combines cellulase production, cellulose hydrolysis, and fermentation in a **single vessel**, eliminating exogenous enzyme costs entirely.

**Implementation in `CBP_Modified_Biorefinery.py`:**
- Instantiates the NREL cellulosic ethanol baseline (`Cellulosic_Ethanol_BioSTEAM`) then surgically removes Areas 200 (dilute-acid pretreatment) and 300 (SSCF) from the live BioSTEAM flowsheet
- Replaces them with **R337** (`Consolidated_Bioprocessing_Units` from `cbp_reactor.py`) — a disc-mill cotreatment unit + *C. thermocellum* fermentation reactor per Lynd et al. 2017 Scenario 3
- Feedstock composition from Lynd et al. Table S.1: Glucan 28.3%, Xylan 15.8%, Lignin 12.7%, Ash 4.0%, Water 20.2%
- All stream prices PPI-inflated from NREL 2007$ to 2024$ using BLS WPU0613 (Basic Inorganic Chemicals)
- Cornstover price: $70/dry ton (2022$, BTR 2023) inflated to 2024$ via WPU0613 → **$0.0727/kg**
- Ethanol price: BLS PCU325193 (Ethyl Alcohol Manufacturing) 2024/2007 ratio applied to $0.67/gal baseline → **$0.290/kg ($0.865/gal)**
- Electricity: EIA Electric Power Monthly 2024 avg → **$0.0813/kWh**
- Natural gas: EIA Henry Hub 2024 avg → **$0.110/kg**
- CEPCI: **800** (2024 basis), restored after `cellulosic.load_process_settings()` resets it to 525.4
- Full two-pass MESP convergence loop + MACRS 7-yr depreciation TEA
- Plugs into `gsa.py` → `Construct_Model_At_Scales` → Morris screening + 2,000-sample Monte Carlo uncertainty analysis with KDE plots and Spearman rank correlations

---

## 5. Retrofit Design

**Scenario A — Base Plant** (~68 MGY corn ethanol + DDGS + crude oil)

**Scenario B — Retrofit Add-On:**
- **CBP side stream:** ~500 dry MT/day corn stover → disc-mill cotreatment → *C. thermocellum* CBP fermentation → beer buffered in 16-hr holding tanks → shared distillation (scheduled off-shift)
- **ATJ train:** 30–50% of corn ethanol diverted → dehydration → oligomerization → hydrogenation → fractionation → SAF + diesel + naphtha (NREL TP-5100-66291 basis)

### CBP Performance Parameters (Lynd et al. 2017 [1], Table 1)

| Parameter | Base scenario | Target scenario (Scenario 3) |
|---|---|---|
| Organism | *C. thermocellum* | *C. thermocellum* |
| Operating temperature | 55°C | 55°C |
| Glucan conversion | 80% | 90% |
| Xylan conversion | 70% | 85% |
| EtOH selectivity | 55% | 80% |
| Fermentation titer (sizing) | 10 g/L | 40 g/L |
| Fermentation tau | ~120 hr | ~120 hr |
| Cotreatment | Disc mill | Disc mill |

### ATJ Design Basis (NREL TP-5100-66291)

Ethylene-route: EtOH → C₂H₄ (H-ZSM-5, 350°C) → C₄–C₁₆ olefins (Ni-HZSM-5, 200°C, 50 bar) → paraffins (Pd/Al₂O₃, 175°C, 50 bar) → SAF/diesel/naphtha by distillation. Product carbon yield: ~55% jet, ~25% diesel, ~20% naphtha. ASTM D7566 Annex A5 compliant (up to 50% blend).

---

## 6. BioSTEAM Implementation

**File: `poet_retrofit_tea.py`**

```python
# Key functions

# Mass balances (analytical stoichiometry)
corn_mass_balance(corn_kghr)              # Kwiatkowski 2006 [4]
cbp_mass_balance(stover_kghr, scenario)   # C. thermocellum, Lynd 2017 [1]
atj_mass_balance(ethanol_kghr)            # NREL TP-5100-66291 [5]

# BioSTEAM flowsheet builders
build_cbp_system(stover_kghr, scenario)   # calls CBP_Modified_Biorefinery.Build_Flowsheet()
build_corn_system(mb)                     # pre-seeded corn plant
build_atj_system(mb_atj)                  # ATJ add-on module

# Calibrated CAPEX (NREL/literature correlations, 2024$)
corn_plant_capex_MM(corn_kghr)            # Kwiatkowski 2006 Table 6, CEPCI-scaled
cbp_addon_capex_MM(stover_kghr, scenario, titer_gL)  # NREL 2011 vessel correlation
atj_addon_capex_MM(ethanol_kghr)          # NREL TP-5100-66291 Table 3

# Main entry point
run_comparison(cbp_scenario, atj_frac, cbp_titer_gL, stover_kghr, run_cbp_simulation)
```

**CBP integration pattern:**
```python
# build_cbp_system() calls this directly when CBP_Modified_Biorefinery is on the path:
import CBP_Modified_Biorefinery
df, teA, flowsheet_sys, FE, baseline = CBP_Modified_Biorefinery.Build_Flowsheet()
# Optional rescale for POET side-stream (default is full 104,000 kg/hr Lynd basis):
scale_factor = stover_kghr / 104_000
FE.stream['cornstover'].F_mass *= scale_factor
```

**Known simulation note:** T402 rectifier cannot converge at `y_top=0.915` with the simplified thermo package; relaxed to `y_top=0.88`. Use `ShortcutColumn` or the full `biorefineries.cornstover` chemical package for production-grade convergence.

---

## 7. TEA Results (2024$, CEPCI=800)

### Scenario A — Base Corn Dry-Grind Plant

| Metric | Value |
|---|---|
| Corn feed | 71,670 kg/hr (1,720 MT/day) |
| Ethanol output | 60.0 MGY |
| FCI (Kwiatkowski 2006 Table 6, scaled) | $300 MM |
| TCI | $360 MM |
| Annual revenue | $76 MM/yr |
| AOC | $102 MM/yr |
| EBITDA | −$26 MM/yr (−34% margin) |

> **Note:** Negative EBITDA reflects that corn ethanol margins are thin-to-negative at 2024 spot prices without RIN credits, blender credits, and co-product premiums — consistent with industry data for unhedged plants in 2024.

---

### Scenario B Add-On — Base (*C. thermocellum* base, 10 g/L titer, 30% ATJ)

| Metric | Value |
|---|---|
| CBP EtOH output | +6.2 MGY |
| SAF / jet fuel | +5.3 MGY |
| CBP bioreactors | 18 × 1,900 m³ |
| CBP ISBL (×1.35 brownfield) | $54 MM |
| ATJ ISBL (×1.45 brownfield) | $33 MM |
| **Total add-on TCI** | **$123 MM** |
| New revenue | +$27 MM/yr |
| Add-on AOC | +$19 MM/yr |
| **Incremental EBITDA** | **+$7.5 MM/yr** |
| **Simple payback** | **16 years** |
| **Approx. unlevered IRR** | **6%** |

---

### Scenario B Add-On — Target (*C. thermocellum* Scenario 3, 40 g/L titer, 50% ATJ)

| Metric | Value |
|---|---|
| CBP EtOH output | +10.5 MGY |
| SAF / jet fuel | +8.9 MGY |
| CBP bioreactors | 8 × 1,900 m³ (fewer due to higher titer) |
| **Total add-on TCI** | **$103 MM** |
| New revenue | +$44 MM/yr |
| Add-on AOC | +$19 MM/yr |
| **Incremental EBITDA** | **+$25 MM/yr** |
| **Simple payback** | **4.1 years** |
| **Approx. unlevered IRR** | **24%** |

---

### Side-by-Side (target scenario)

| Metric | Scenario A | B add-on | A+B total |
|---|---|---|---|
| Ethanol (MGY) | 60.0 | +10.5 | 70.5 |
| SAF/jet (MGY) | — | +8.9 | 8.9 |
| TCI ($MM) | $360 | +$103 | $462 |
| Revenue ($MM/yr) | $76 | +$44 | $120 |
| EBITDA ($MM/yr) | −$26 | +$25 | −$1 |
| Simple payback | — | 4.1 yrs | — |
| Add-on IRR | — | 24% | — |

The retrofit meaningfully offsets the base plant's thin margins — the combined plant nearly breaks even on EBITDA at current 2024 prices, before RIN credits.

---

## 8. Key Sensitivities

- **Titer** is the single largest CAPEX driver: 18 vessels at 10 g/L vs. 8 vessels at 40 g/L — $34MM vs. $15MM fermenter cost
- **EtOH selectivity** in *C. thermocellum*: current 55% (base) vs. 80% (Scenario 3 target) drives both CBP ethanol yield and ATJ feed volume
- **SAF price** ($0.85/kg assumed with blender credit): dominant ATJ revenue driver
- **Stover supply** at POET scale: 500 dry MT/day is conservative (~8% of theoretically available stover within 50-mi radius of Marion/Leipsic)
- **H₂ price**: SMR $2.50/kg assumed; green H₂ at $2–3/kg or onsite electrolysis materially shifts ATJ CI and economics

---

## 9. Next Steps

1. Integrate `poet_retrofit_tea.py` into the existing `gsa.py` uncertainty pipeline — `run_comparison()` returns the live `sys_A` and `sys_atj` BioSTEAM objects, and `Build_Flowsheet()` returns `teA`/`flowsheet_sys` ready for `Construct_Model_At_Scales`
2. Add corn ethanol RIN credit (~$0.45/gal D6 RIN, 2024 avg) and cellulosic ethanol RIN (~$1.50/gal D3) to revenue — likely flips Scenario A to slightly positive EBITDA
3. Add SAF blender credit / 45Z tax credit ($1.25–1.75/gal) to ATJ revenue
4. Run Morris screening + Monte Carlo on {SAF price, stover price, *C. thermocellum* titer, EtOH selectivity, H₂ price, CEPCI} using existing `gsa.py` framework
5. Replace `T402` `BinaryDistillation` with `ShortcutColumn` to resolve the >100 stages convergence note

---

## 10. File Deliverables

| File | Description |
|---|---|
| `poet_retrofit_tea.py` | Main TEA module — corn plant + CBP integration + ATJ |
| `CBP_Modified_Biorefinery.py` | User's CBP flowsheet (*C. thermocellum*, R337 topology) |

```python
# Quickstart
from poet_retrofit_tea import run_comparison

# Base C. thermocellum scenario, 30% ATJ diversion
r = run_comparison(cbp_scenario='base', atj_frac=0.30, cbp_titer_gL=10.0)

# Lynd 2017 Scenario 3 target, 50% ATJ
r2 = run_comparison(cbp_scenario='target', atj_frac=0.50, cbp_titer_gL=40.0)

# Access objects for GSA
sys_A       = r['systems']['A']     # corn plant bst.System
sys_atj     = r['systems']['atj']   # ATJ bst.System
# CBP system returned by build_cbp_system() directly:
_, teA, flowsheet_sys, FE, _, mb = build_cbp_system(stover_kghr=20_833, scenario='base')
```

**Dependencies:** `biosteam`, `biorefineries`, `thermosteam`, `numpy`, `CBP_Modified_Biorefinery` (user module), `cbp_reactor` (user module)
