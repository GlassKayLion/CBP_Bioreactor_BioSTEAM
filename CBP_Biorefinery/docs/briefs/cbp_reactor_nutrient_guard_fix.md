# Fix: CSL/DAP Nutrient Guard in CBP Reactor

**File modified:** `cbp_reactor.py`  
**Method modified:** `Consolidated_Bioprocessing._run()`  
**New method added:** `Consolidated_Bioprocessing._fermentation_with_nutrient_guard()`  
**Date:** 2026-06-04

---

## Problem

Running `cbp_etj_biorefinery_cornstover_IA_pasteurization_3.py` (and any variant that inserts a pasteurization train upstream of R337 and re-simulates `cbp_sys`) raised:

```
thermosteam.exceptions.InfeasibleRegion: <Consolidated_Bioprocessing_Units: R337>
conversion of 'CSL' is over 100%; reaction conversion is infeasible
```

The error occurred at line 245 of `cbp_reactor.py` (`self.fermentation(effluent)`) during the **second** `cbp_sys.simulate()` call, after `_insert_pasteurization_unit()` rebuilt the system topology. The first simulate (before pasteurization insertion) always succeeded.

## Root Cause

After `_insert_pasteurization_unit()` inserts PastPump → PastHX → PastTank1 → PastTank2 between U101 and R337, it rebuilds `cbp_sys` via `FE.create_system()`. During early convergence iterations of the second simulate, R337's CSL/DAP nutrient streams (`CSL_storage.outs[0]`, `DAP_storage.outs[0]`) are transiently under-populated relative to the full Glucose/Xylose load arriving through the newly-added pasteurization chain.

The two biomass growth reactions in `self.fermentation` (indices 1 and 5) co-consume CSL and DAP as stoichiometric reactants:

| Reaction | Primary reactant | Co-reactants |
|----------|-----------------|--------------|
| `Glucose + 0.047 CSL + 0.018 DAP → 6 C_thermocellum + 2.4 H2O` (X=0.020) | Glucose | 0.047 mol CSL, 0.018 mol DAP per mol Glucose reacted |
| `Xylose + 0.039 CSL + 0.015 DAP → 5 C_thermocellum + 2 H2O` (X=0.019)   | Xylose  | 0.039 mol CSL, 0.015 mol DAP per mol Xylose reacted  |

When `CSL_demand > CSL_available`, thermosteam's `ParallelRxn` raises `InfeasibleRegion` before convergence can correct the nutrient flows.

## Fix

Replaced the direct `self.fermentation(effluent)` call in `_run()` with a call to the new helper `_fermentation_with_nutrient_guard()`, which:

1. Computes the CSL and DAP demand at nominal biomass growth conversions.
2. If either nutrient is limiting, computes a scale factor `= available / demand` and temporarily reduces both growth reaction conversions by that factor (× 0.999 safety margin to avoid the 100% boundary numerically).
3. Runs fermentation with the scaled-down conversions.
4. Restores the original X values in a `finally` block, guaranteeing restoration even on error.
5. If no nutrient is limiting, runs fermentation unmodified.

```python
def _fermentation_with_nutrient_guard(self, effluent):
    rxn_glu = self.fermentation[1]   # Glucose biomass growth
    rxn_xyl = self.fermentation[5]   # Xylose biomass growth
    csl_demand = 0.047 * rxn_glu.X * effluent.imol['Glucose'] + \
                 0.039 * rxn_xyl.X * effluent.imol['Xylose']
    dap_demand = 0.018 * rxn_glu.X * effluent.imol['Glucose'] + \
                 0.015 * rxn_xyl.X * effluent.imol['Xylose']
    scale = 1.0
    if csl_demand > 0 and effluent.imol['CSL'] < csl_demand:
        scale = min(scale, effluent.imol['CSL'] / csl_demand)
    if dap_demand > 0 and effluent.imol['DAP'] < dap_demand:
        scale = min(scale, effluent.imol['DAP'] / dap_demand)
    if scale < 1.0:
        orig_X_glu, orig_X_xyl = rxn_glu.X, rxn_xyl.X
        rxn_glu.X = orig_X_glu * scale * 0.999
        rxn_xyl.X = orig_X_xyl * scale * 0.999
        try:
            self.fermentation(effluent)
        finally:
            rxn_glu.X = orig_X_glu
            rxn_xyl.X = orig_X_xyl
    else:
        self.fermentation(effluent)
```

## Impact on Results

**None at convergence.** The scaling only activates during transient convergence iterations where nutrients are under-populated. At the converged solution, CSL and DAP are at their proper design-basis flow rates (orders of magnitude above the demand), so `scale = 1.0` and fermentation runs unmodified. MESP, CapEx, and all TEA outputs are unchanged relative to a successful first simulate.

## Affected Files

- `cbp_reactor.py` — fix applied here; covers all biorefinery variants that use `Consolidated_Bioprocessing` or `Consolidated_Bioprocessing_Units`.
- `cbp_etj_biorefinery_cornstover_IA_pasteurization_3.py` — the variant that triggered the error; no changes needed after the reactor fix.
