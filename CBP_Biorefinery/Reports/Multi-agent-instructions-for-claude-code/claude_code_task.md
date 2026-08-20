# Task for Claude Code: Widen Equipment Cost Uncertainty in `gsa_saf.py`

## Context

You're working on a BioSTEAM technoeconomic model of a CBP (consolidated bioprocessing) + ETJ (ethanol-to-jet) biorefinery producing SAF (sustainable aviation fuel). The primary output metric is MSSP (Minimum SAF Selling Price, USD/gal). The GSA/uncertainty analysis lives in `gsa_saf.py`.

## What Was Already Done

In `gsa_saf.py`, two changes were made to `Construct_Model_At_Scales_SAF`:

1. **Ethanol split fraction bounds widened** from ±10% around baseline to `Triangle(0.10, baseline_split, 0.90)`
2. **Ethanol co-product price added as a new isolated parameter** with `Triangle(1.50/density, 2.777/density, 5.277/density)` in USD/kg, where `density = 2.98668` kg/gal. Baseline is Humbird MESP adjusted to 2024$; upper bound is Humbird + 2025 average D3 RIN (~$2.50/gal).

## The Remaining Problem

All equipment purchase cost parameters are currently set with ±10% triangular distributions by this call:

```python
model.load_default_parameters(lignocellulose, operating_days=False)
```

However, the Humbird 2011 NREL report (which the model's cost basis derives from) explicitly states its cost estimates carry **±25% uncertainty on TCI**, consistent with AACE Class 4. So ±10% is too tight and systematically underweights capital cost uncertainty in the GSA.

## The Ask

After `model.load_default_parameters(...)` runs, iterate over `model.parameters` and replace the triangular distributions on equipment **base cost** parameters with ±25% triangular distributions, leaving all other parameters (exponents, electricity rates, conversion efficiencies, stream prices) unchanged.

### Filter

Target parameters whose name contains `'base cost'` (case-insensitive). From the model stats file, these appear as e.g.:
- `Disc mill base cost [USD]`
- `Boiler base cost [USD]`
- `Wastewater system base cost [USD]`
- `Turbogenerator base cost [USD]`
- etc.

### Replacement distribution

```python
from chaospy import distributions as shape
new_dist = shape.Triangle(mid * 0.75, mid, mid * 1.25)
```

Where `mid` is read from the existing distribution's mode (for a symmetric triangular distribution, `mid = (p.distribution.lower + p.distribution.upper) / 2`).

### Implementation

Define a module-level helper function:

```python
def _widen_equipment_costs(model, factor=0.25):
    """
    Replace ±10% triangular distributions on equipment base cost parameters
    with ±factor distributions, consistent with AACE Class 4 uncertainty
    (~±25% TCI) documented in Humbird et al. 2011 (NREL/TP-5100-47764).

    Only affects parameters whose name contains 'base cost' (case-insensitive).
    Leaves exponents, electricity rates, conversion efficiencies, and stream
    prices unchanged.
    """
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

Call it immediately after `model.load_default_parameters(...)` inside the `for i in ranges:` loop in `Construct_Model_At_Scales_SAF`:

```python
model.load_default_parameters(lignocellulose, operating_days=False)
_widen_equipment_costs(model, factor=0.25)
```

## Call Site

Inside `Construct_Model_At_Scales_SAF`, within the `for i in ranges:` loop, at approximately line 271 of `gsa_saf.py`:

```python
model = Model(flowsheet, metrics)
model.load_default_parameters(lignocellulose, operating_days=False)
# <-- insert _widen_equipment_costs(model, factor=0.25) here
```

## Reference

Humbird, D. et al. *Process Design and Economics for Biochemical Conversion of Lignocellulosic Biomass to Ethanol.* NREL/TP-5100-47764 (2011). The report states the analysis is consistent with AACE Class 4, carrying approximately ±25% uncertainty in TCI.
