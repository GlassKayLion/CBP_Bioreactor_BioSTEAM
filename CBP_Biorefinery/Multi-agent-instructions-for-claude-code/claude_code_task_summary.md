# Summary: Widened Equipment Cost Uncertainty in `gsa_saf.py`

**Date:** 2026-05-28  
**File modified:** `CBP_Biorefinery/gsa_saf.py`

## What Was Done

### 1. Added module-level helper function `_widen_equipment_costs` (line 124)

Inserted after `_normalize_conversions` and before the SAF physical constants block. The function iterates over all parameters in a BioSTEAM `Model` object, identifies those whose name contains `'base cost'` (case-insensitive), and replaces their existing triangular distribution with a wider ±25% triangular distribution. The mode (`mid`) is derived from the midpoint of the existing distribution's lower and upper bounds. All other parameter types (cost exponents, electricity rates, conversion efficiencies, stream prices) are left unchanged.

```python
def _widen_equipment_costs(model, factor=0.25):
    from chaospy import distributions as _shape
    n_widened = 0
    for p in model.parameters:
        if 'base cost' not in str(p.name).lower():
            continue
        try:
            mid = (p.distribution.lower + p.distribution.upper) / 2
        except Exception:
            continue
        p.distribution = _shape.Triangle(mid * (1 - factor), mid, mid * (1 + factor))
        n_widened += 1
    print(f"  _widen_equipment_costs: widened {n_widened} base cost parameters to ±{factor*100:.0f}%")
```

### 2. Added call site inside `Construct_Model_At_Scales_SAF` (line 296)

Placed immediately after `model.load_default_parameters(lignocellulose, operating_days=False)` within the `for i in ranges:` loop:

```python
model.load_default_parameters(lignocellulose, operating_days=False)
_widen_equipment_costs(model, factor=0.25)
```

## Why

`model.load_default_parameters(...)` sets equipment base cost distributions to ±10% triangular by default. However, the Humbird et al. 2011 NREL report (NREL/TP-5100-47764), which is the cost basis for this model, explicitly states its estimates carry **±25% uncertainty on TCI**, consistent with AACE Class 4. Using ±10% therefore underweights capital cost uncertainty in the GSA and Monte Carlo analysis. The fix brings the distributions in line with the source document's stated accuracy class.

## Effect on Output

Every equipment `base cost` parameter (e.g., `Disc mill base cost [USD]`, `Boiler base cost [USD]`, `Wastewater system base cost [USD]`, `Turbogenerator base cost [USD]`) now samples from a symmetric triangular distribution spanning 75%–125% of its baseline value, instead of 90%–110%. MSSP uncertainty bounds from the GSA/Monte Carlo runs are expected to widen accordingly.

## Reference

Humbird, D. et al. *Process Design and Economics for Biochemical Conversion of Lignocellulosic Biomass to Ethanol.* NREL/TP-5100-47764 (2011).
