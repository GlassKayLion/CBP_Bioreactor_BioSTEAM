# Feedstock Scripts Parameters Refactor — 2026-06-05

## Session Summary

Reviewed and fixed the two most recent feedstock-specific biorefinery scripts
(switchgrass and poplar `_past_1` variants) for consistency with the cornstover
reference script `cbp_etj_biorefinery_cornstover_IA_past3_hafi.py` and the
centralized `parameters.py` file.

A four-agent workflow was used:
- **Agent 1** — compared switchgrass `_past_1` against the cornstover reference
- **Agent 2** — compared poplar `_past_1` against the cornstover reference
- **Agent 4** — audited all hardcoded numeric values in both files against `parameters.py`
- **Agent 3** — independently verified all findings for hallucinations and logic errors before any edits were applied

---

## Files Modified

| File | Location |
|---|---|
| `cbp_etj_biorefinery_switchgrass_BTR_no_splitter_worse_fermentation_performance_past_1.py` | `Biorefinery grouped by feedstock choice/Switchgrass/` |
| `cbp_etj_biorefinery_poplar_BTR_no_splitter_worse_fermentation_performance_past_1.py` | `Biorefinery grouped by feedstock choice/Poplar/` |

Reference file (not modified): `Cornstover/cbp_etj_biorefinery_cornstover_IA_past3_hafi.py`  
Parameter source (not modified): `Cornstover/parameters.py`

---

## Changes Applied to Both Files

### 1. Path Bootstrap Extended

Both scripts now add the `Cornstover` directory to `sys.path` so that
`parameters.py` (which lives there) can be imported from a sibling directory.

```python
# Before
for _p in [str(_HERE), str(_CBP_BIOREFINERY), str(_ATJ_ROOT)]:

# After
_CORNSTOVER_DIR = _HERE.parent / 'Cornstover'
for _p in [str(_HERE), str(_CBP_BIOREFINERY), str(_ATJ_ROOT), str(_CORNSTOVER_DIR)]:
```

### 2. Parameters Import Block Added

A `from parameters import (...)` block was inserted immediately after the path
bootstrap, before the `import biosteam` line. Imported constants:

```
ETHANOL_DENSITY_KGL, LITER_PER_GALLON, OPERATING_HOURS, SAF_DENSITY_KGL,
FEEDSTOCK_TOTAL_FLOW, T_PAST_C, P_PAST_ATM, TAU_PER_TANK, CEPCI,
ELECTRICITY_PRICE, NATURAL_GAS_PRICE, ETHANOL_COPRODUCT_PRICE_2007_GAL,
PCU325193325193_2024, PCU325193325193_2007, DAP_INFL, CSL_INFL, NAOH_INFL,
DENATURANT_INFL, HYDROGEN_IN_PRICE, RN_PRICE, RD_PRICE, R201_CATALYST_PRICE,
R202_CATALYST_PRICE, R203_CATALYST_PRICE, SCALE_RANGES, SCALE_LABELS
```

### 3. Module-Level Constants

```python
# Before (hardcoded)
ethanol_density_kgL   = 0.789
liter_per_gallon      = 3.78541
operating_hours       = 8410
SAF_density_kgL       = 0.755

# After (from parameters.py)
ethanol_density_kgL   = ETHANOL_DENSITY_KGL
liter_per_gallon      = LITER_PER_GALLON
operating_hours       = OPERATING_HOURS
SAF_density_kgL       = SAF_DENSITY_KGL
```

### 4. Pasteurization Unit Parameters

```python
# Before (hardcoded)
T_past       = 105.0 + 273.15
P_past       = 1.2 * 101325.0
tau_per_tank = 0.25

# After (from parameters.py)
T_past       = T_PAST_C + 273.15        # K; Kubis spec
P_past       = P_PAST_ATM * 101325.0    # Pa; Kubis spec
tau_per_tank = TAU_PER_TANK             # hr; 30 min total / 2 tanks
```

### 5. Build Function Signature Defaults

```python
# Before
def build_integrated_biorefinery(
    feedstock_total_flow: float = 104229.16,
    cepci: float = 800,
    electricity_price: float = 0.0813,

# After
def build_integrated_biorefinery(
    feedstock_total_flow: float = FEEDSTOCK_TOTAL_FLOW,
    cepci: float = CEPCI,
    electricity_price: float = ELECTRICITY_PRICE,
```

### 6. CBP Stream Inflation Multipliers

All four multipliers replaced with named constants from `parameters.py`:

```python
# Before (hardcoded literals)
FE.stream.DAP.price      *= 1.0010   # was also 1.0011 in poplar (SG had rounding error)
FE.stream.CSL.price      *= 0.6479   # was also 0.6480 in poplar (SG had rounding error)
FE.stream.NaOH.price     *= 0.8631   # was also 0.8632 in poplar (SG had rounding error)
FE.stream.denaturant.price *= 0.5745

# After
FE.stream.DAP.price        *= DAP_INFL      # 1.0011
FE.stream.CSL.price        *= CSL_INFL      # 0.6480
FE.stream.NaOH.price       *= NAOH_INFL     # 0.8632
FE.stream.denaturant.price *= DENATURANT_INFL  # 0.5745
```

Note: the switchgrass script had three values off by ±0.0001 from `parameters.py`
(DAP, CSL, NaOH). These are now auto-corrected by using the constants.

### 7. Natural Gas Price

```python
# Before
FE.BT.natural_gas_price = 0.1099

# After
FE.BT.natural_gas_price = NATURAL_GAS_PRICE
```

### 8. Ethanol Co-Product Price

Both the splitter assignment and the `if ethanol_product.price == 0:` fallback:

```python
# Before
splitter.outs[0].price = 2.15 * (191.877 / 148.575) / ethanol_density_kggal
ethanol_product.price  = (2.15 * (191.877 / 148.575) / ethanol_density_kggal)

# After
splitter.outs[0].price = ETHANOL_COPRODUCT_PRICE_2007_GAL * (PCU325193325193_2024 / PCU325193325193_2007) / ethanol_density_kggal
ethanol_product.price  = (ETHANOL_COPRODUCT_PRICE_2007_GAL * (PCU325193325193_2024 / PCU325193325193_2007) / ethanol_density_kggal)
```

### 9. ETJ Catalyst Prices

```python
# Before
FE.R201.catalyst_price = 31.40
FE.R202.catalyst_price = 158.20
FE.R203.catalyst_price = 59.04

# After
FE.R201.catalyst_price = R201_CATALYST_PRICE
FE.R202.catalyst_price = R202_CATALYST_PRICE
FE.R203.catalyst_price = R203_CATALYST_PRICE
```

### 10. ETJ Stream Prices

```python
# Before
FE.stream.Hydrogen_In.price = 9.553
FE.stream.RN.price          = 0.6049
FE.stream.RD.price          = 1.2725

# After
FE.stream.Hydrogen_In.price = HYDROGEN_IN_PRICE
FE.stream.RN.price          = RN_PRICE
FE.stream.RD.price          = RD_PRICE
```

### 11. Critical Bug Fix — Splitter Missing from Integrated System Path

This was the most consequential bug. In both files, `splitter` was absent from
the integrated system path, meaning the ethanol split was never executed as part
of the integrated simulation loop.

```python
# Before (BUG — splitter absent, ethanol routing broken)
_path = [cbp_sys, etj_sys]

# After (fixed)
_path = [cbp_sys, splitter, etj_sys]
```

### 12. Scale Analysis Parameters

The `__main__` block previously redefined `SCALE_RANGES` and `SCALE_LABELS` as
local literals. They now use the imported constants and shadow them with
underscore-prefixed locals when `BASELINE_ONLY` is set:

```python
# Before
SCALE_RANGES = [5, 7, 10, 15, 20]
SCALE_LABELS = ['scale_050pct', ...]
if BASELINE_ONLY:
    SCALE_RANGES = [10]
    SCALE_LABELS = ['scale_100pct']

# After
_SCALE_RANGES = list(SCALE_RANGES)
_SCALE_LABELS = list(SCALE_LABELS)
if BASELINE_ONLY:
    _SCALE_RANGES = [10]
    _SCALE_LABELS = ['scale_100pct']
```

---

## Poplar-Only Changes

### 13. `raise SystemExit` Removed (Critical)

A stray `raise SystemExit` was present at the end of the MSSP breakdown block
in `__main__`, causing the script to terminate before the Monte Carlo and Morris
OAT uncertainty/sensitivity analysis could run. It was removed entirely.

### 14. Stale Feedstock Comment Fixed

```python
# Before
# USD/kg; BTR $70/dry ton (2022$) → 2024$ via WPU012202: 263.337=2024 avg; 289.664=2022 avg

# After
# USD/kg; BTR $70/dry ton (2022$) → 2024$ via WPU0812 (Hardwood Lumber PPI): 263.337=2024 avg; 289.664=2022 avg
```

---

## What Was Intentionally Left Unchanged

The following items are feedstock-specific and were confirmed correct as-is:

| Item | Switchgrass | Poplar |
|---|---|---|
| Feedstock stream name | `"switchgrass"` | `"poplar"` |
| Build_Flowsheet import | `CBP_Biorefinery_Switchgrass_BTR_C_therm_1` | `CBP_Biorefinery_Poplar_BTR` |
| Feedstock price formula | WPU01 (BLS Agricultural Products PPI) | WPU0812 (Hardwood Lumber PPI) |
| PPI index values | `WPU01_2024=222.757`, `WPU01_2022=250.700` | `WPU0812_2024=263.337`, `WPU0812_2022=289.664` |
| Conversion factor | `907.15 kg/short ton` | `907.185 kg/short ton` |
| Substrate conversion | `X_substrate=0.30` (worse fermentation case) | `X_substrate=0.30` |
| GSA feedstock name | `feedstock_name='switchgrass'` | `feedstock_name='poplar'` |
| `str(_HERE)` in sys.path | kept (scripts outside Cornstover dir) | kept |

---

## Parameters Not Yet in `parameters.py`

The following feedstock-specific price data is correctly kept inline in each
script and is not duplicated in `parameters.py`:

- Switchgrass: `WPU01_2024=222.757`, `WPU01_2022=250.700`
- Poplar: `WPU0812_2024=263.337`, `WPU0812_2022=289.664`
- Both: feedstock price formula (`$70/dry short ton` in 2022$, inflated to 2024$)

If additional feedstocks are added in future, consider adding a `FEEDSTOCK_PRICES`
dict to `parameters.py` keyed by feedstock name.

---

## Agent 3 Verification Notes

- All 17 switchgrass issues and 19 poplar issues reported by Agents 1 and 2 were
  confirmed as real (no hallucinations).
- The three rounding mismatches in the switchgrass file (DAP/CSL/NaOH) were
  independently confirmed by Agent 4's numeric audit.
- Agent 3 confirmed that feedstock-specific items were correctly excluded from
  the change list.
- Both critical bugs (missing splitter in `_path`, `raise SystemExit`) were
  flagged as highest priority.
