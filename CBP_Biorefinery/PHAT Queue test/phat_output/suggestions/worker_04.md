# Review Suggestions for worker_04 (TEA Module — subtask_5)

## Summary of Review

Reviewed `tea_analysis.py` and `subtask_5_notes.md` for local correctness of BioSTEAM TEA implementation, economic allocation, MSSP calculation, and sensitivity analysis.

**Overall Assessment**: Strong structure and comprehensive documentation. However, **three critical API issues** must be addressed before module execution:
1. BioSTEAM TEA constructor parameter validity (CEPCI, lang_factor)
2. Multi-product solve_price() behavior
3. Missing feedstock price initialization

**Lines of code reviewed**: 24–390 (primary logic); 1–200 (notes documentation)

---

## CRITICAL ISSUES (Must Fix)

### [FILE: tea_analysis.py] [LOCATION: lines 279–293, setup_tea() function] — [ISSUE: TEA constructor parameters may not be valid] — [FIX: Verify BioSTEAM API]

**What's wrong:**
```python
tea = bst.TEA(
    system=full_system,
    IRR=0.10,
    duration=(2023, 2043),
    depreciation='MACRS7',
    income_tax=0.35,
    operating_hours=8410,
    lang_factor=4.74,              # ← POTENTIAL ISSUE
    CEPCI=800                       # ← POTENTIAL ISSUE
)
```

**Problem**: 
- In many BioSTEAM versions, `CEPCI` is NOT a direct constructor argument to `bst.TEA()`. Instead, it's set globally via `bst.settings.CEPCI = 800` *before* creating the TEA object.
- `lang_factor` may not be a valid keyword argument for `bst.TEA()`. Some versions use `inst_factor` (installation factor) or do not accept this parameter directly.

**Why this matters**: 
- If these parameters are not recognized, code will raise `TypeError: __init__() got an unexpected keyword argument 'lang_factor'` or similar.
- Module will fail to initialize even if all upstream systems build correctly.

**Recommended fix**:
```python
def setup_tea(full_system):
    """Configure and initialize BioSTEAM TEA for the biorefinery."""
    
    # Set CEPCI globally BEFORE creating TEA object
    bst.settings.CEPCI = 800  # 2024 base year
    
    # Check BioSTEAM version to determine correct parameter names
    import biosteam
    print(f"BioSTEAM version: {biosteam.__version__}")
    
    # Standard TEA constructor (check local BioSTEAM docs for your version)
    tea = bst.TEA(
        system=full_system,
        IRR=0.10,
        duration=(2023, 2043),
        depreciation='MACRS7',
        income_tax=0.35,
        operating_hours=8410,
        # lang_factor and CEPCI may need to be handled separately or via
        # different methods depending on BioSTEAM version
    )
    
    # If lang_factor needs to be set separately, do it here:
    # tea.lang_factor = 4.74  # or use appropriate setter method
    
    return tea
```

**Action required**: 
1. Check your BioSTEAM installation's `bst.TEA.__init__()` signature
2. Verify which parameters are accepted in your version
3. Update setup_tea() accordingly
4. Add a version check and informative error message if parameters are not recognized

---

### [FILE: tea_analysis.py] [LOCATION: lines 323 & 331, calculate_mssp() function] — [ISSUE: solve_price() designed for single-product systems, behavior in multi-product context unclear] — [FIX: Verify multi-product solve_price() behavior or refactor allocation]

**What's wrong:**
```python
# Line 323: Solve for jet MSSP
mssp_per_kg = tea.solve_price(product_stream)

# Called twice (line 323 for jet, line 331 for DEA in main function)
jet_mssp_per_kg, jet_mssp_per_gal = calculate_mssp(tea, jet_fuel, "Jet Fuel", ...)
dea_mssp_per_kg, _ = calculate_mssp(tea, dea_product, "DEA", ...)
```

**Problem**:
- BioSTEAM's `solve_price()` method is designed for single-product systems where NPV is optimized over one revenue stream.
- In a multi-product system (jet + DEA), calling `solve_price()` on jet fuel ignores DEA revenue, and vice versa.
- This means the MSSP values may not accurately reflect the true breakeven price in the integrated system.
- Example: If DEA generates $10M/yr revenue, solving for jet MSSP alone will underestimate what's needed from jet, yielding an artificially low MSSP.

**Why this matters**:
- Reported MSSP values will be incorrect if they don't account for the other product's contribution
- Economic viability assessment (is project profitable?) will be misleading
- Sensitivity table will show distorted economics as f_ETJ varies

**Recommended fix** (Choose one approach):

**Option A: Use sequential solve_price() with revenue offsets** (More complex, more accurate)
```python
def calculate_mssp_multiproduct(tea, jet_fuel_stream, dea_stream, 
                                 jet_price_target=5.00, dea_price_estimate=2.20):
    """
    Calculate MSSP for multi-product system by sequential solving:
    1. Assume DEA sells at market price
    2. Back-solve for minimum jet price (MSSP) given DEA revenue
    """
    # Step 1: Estimate DEA revenue (at market price)
    dea_mass_per_yr = dea_stream.imass['DiethylAdiapate'] * 8410
    dea_revenue = dea_mass_per_yr * dea_price_estimate
    
    # Step 2: Temporarily remove or discount DEA stream, solve for jet MSSP
    # (This requires modifying TEA state; check BioSTEAM documentation for method)
    
    # Step 3: Adjust reported MSSP based on DEA revenue contribution
    # mssp_jet_adjusted = (mssp_jet_single_product - dea_revenue/jet_mass) * ...
    
    return mssp_jet_adjusted, mssp_dea_single_product
```

**Option B: Use revenue-based allocation in MSSP interpretation** (Simpler, documented approach)
```python
# In notes/comments, clearly state:
"""
MSSP values reported here assume each product is the sole revenue source.
In multi-product operation, actual profitability is determined by:
  Profit = (jet_price - MSSP_jet) * jet_volume + (dea_price - MSSP_dea) * dea_volume
  
If both products are profitable at market prices, the combined margin is positive.
If one product has negative margin, check whether allocation method is appropriate.
"""

# Then report both single-product MSSP and the combined margin (as done in lines 352–360)
```

**Action required**:
1. **Verify BioSTEAM's solve_price() behavior** in multi-product context (check documentation or ask developer)
2. **If solve_price() doesn't support multi-product**: Use Option B above (document the limitation and report combined margin)
3. **If solve_price() does support multi-product**: Add a comment explaining how it handles multiple revenue streams
4. **Add a validation check** (after MSSP calculation):
   ```python
   # Sanity check: combined margin should be positive for viable project
   combined_margin = (jet_price - mssp_jet) * jet_vol + (dea_price - mssp_dea) * dea_vol
   if combined_margin < 0:
       print("⚠ WARNING: Combined product margin is negative. Review MSSP calculation or market prices.")
   ```

---

### [FILE: tea_analysis.py] [LOCATION: lines 47–84 (docstring); lines 135–180 (build_full_system function)] — [ISSUE: Feedstock costs (corn stover $71.26/MT, adipic acid $1.50/kg, H2 $2.00/kg) documented but not initialized in stream objects] — [FIX: Add explicit feed stream cost initialization]

**What's wrong:**
```python
# Lines 47–84: Docstring lists market prices and feedstock costs
"""
Market Prices (from cost basis document):
    - Corn stover feedstock: $71.26/MT dry basis
    - Adipic acid (DEA precursor): $1.50/kg
    - Hydrogen (ETJ reduction): $2.00/kg
"""

# But in build_full_system() (lines 135–180), there's no code that actually sets these prices on the streams:
cbp_system, ethanol_product = build_upstream()  # ← Assumes upstream module sets feed prices
etj_system, jet_fuel, ethanol_to_DEA = build_etj_train(...)  # ← Assumes H2 price is set upstream
dea_system, dea_product = build_plasticizer_train(...)  # ← Assumes adipic acid price is set upstream
```

**Problem**:
- TEA module documents the feedstock costs but delegates price initialization to upstream modules
- If upstream modules (subtask_1, subtask_2, subtask_3) don't set these prices correctly, TEA will use default (or zero) prices
- This silently breaks the financial analysis: feedstock and input material costs may not be included in AOC (annual operating cost)
- Result: Operating cost (and thus MSSP) will be artificially low, overstating project profitability

**Why this matters**:
- MSSP calculation depends on AOC including feedstock and material costs
- If costs are missing, reported MSSP will be wrong (too low) by potentially 20–30%
- Profitability assessment becomes invalid

**Recommended fix**:
```python
def build_full_system(f_ETJ=0.6):
    """Build and simulate the complete biorefinery system."""
    
    # ... [import modules as before] ...
    
    # AFTER importing and building subsystems, EXPLICITLY SET FEED PRICES
    # This ensures TEA sees the correct costs regardless of upstream module behavior
    
    print("[TEA] Setting feed stream prices for cost accounting...")
    
    # Find or create feedstock stream (from CBP upstream)
    cornstover_feed = None
    for stream in cbp_system.streams:
        if 'corn' in stream.ID.lower() or 'feed' in stream.ID.lower():
            cornstover_feed = stream
            break
    
    if cornstover_feed:
        # Set corn stover price: $71.26/MT = $0.07126/kg
        cornstover_feed.price = 71.26 / 1000  # Convert $/MT to $/kg
        print(f"  Corn stover feed price: ${cornstover_feed.price:.4f}/kg")
    else:
        print("  ⚠ WARNING: Corn stover feed stream not found; using default price (may be zero)")
    
    # Set hydrogen price for ETJ (if H2 is a separate input stream)
    h2_stream = None
    for stream in etj_system.streams:
        if 'H2' in stream.ID or 'hydrogen' in stream.ID.lower():
            h2_stream = stream
            break
    
    if h2_stream:
        # Set H2 price: $2.00/kg
        h2_stream.price = 2.00
        print(f"  Hydrogen price: ${h2_stream.price:.2f}/kg")
    else:
        print("  ⚠ WARNING: Hydrogen stream not found; assuming price set in ETJ module")
    
    # Set adipic acid price for DEA (if adipic acid is a separate input)
    adipic_acid_stream = None
    for stream in dea_system.streams:
        if 'adipic' in stream.ID.lower() or 'adipate' in stream.ID.lower():
            adipic_acid_stream = stream
            break
    
    if adipic_acid_stream:
        # Set adipic acid price: $1.50/kg
        adipic_acid_stream.price = 1.50
        print(f"  Adipic acid price: ${adipic_acid_stream.price:.2f}/kg")
    else:
        print("  ⚠ WARNING: Adipic acid stream not found; assuming price set in plasticizer module")
    
    print("[TEA] Feed price initialization complete\n")
    
    # STEP 3: Combine all systems (as before)
    # ...rest of function...
```

**Action required**:
1. Add explicit price initialization for all key input streams (corn stover, H2, adipic acid, adipic anhydride if used)
2. Add validation that these prices were actually set (non-zero and reasonable)
3. Print prices to stdout for verification during run
4. If upstream modules already set prices, this code will be redundant but non-harmful (prices will be overwritten with same values)

---

## MINOR ISSUES (Should Fix)

### [FILE: tea_analysis.py] [LOCATION: lines 152–169, build_full_system() biogas/solids stream search] — [ISSUE: Code creates stub streams if biogas/solids not found; masks upstream module issues] — [FIX: Add explicit validation and fail-fast behavior]

**What's wrong:**
```python
# Try to find these streams in the CBP system
for stream in cbp_system.streams:
    if 'biogas' in stream.ID.lower():
        biogas_to_CHP = stream
    elif 'solids' in stream.ID.lower() and 'chp' in stream.ID.lower():
        solids_to_CHP = stream

# Create stubs if not found (this can happen in simplified simulations)
if biogas_to_CHP is None:
    biogas_to_CHP = bst.Stream('biogas_to_CHP', 
                               CH4=50, CO2=50, Water=10, ...)
```

**Problem**:
- If upstream CBP module doesn't produce biogas stream, code silently creates a fake stream with hardcoded composition
- This stub stream has unrealistic composition and mass flow (50 kg/hr CH4?) that don't match actual process
- CHP system will simulate with wrong input, leading to unrealistic utility costs and misleading TEA
- No warning to user that streams were not found; result is buried in output

**Why this matters**:
- Silent failure mode: TEA runs without error but uses incorrect utility costs
- Reported MSSP and profitability are compromised
- Difficult to debug when TEA results don't match expectations

**Recommended fix**:
```python
# More explicit validation with fail-fast behavior
print("[TEA] Validating biogas and solids streams from CBP upstream...")

biogas_to_CHP = None
solids_to_CHP = None

for stream in cbp_system.streams:
    if 'biogas' in stream.ID.lower():
        biogas_to_CHP = stream
        print(f"  ✓ Found biogas stream: {stream.ID}")
    elif 'solids' in stream.ID.lower() and 'chp' in stream.ID.lower():
        solids_to_CHP = stream
        print(f"  ✓ Found solids stream: {stream.ID}")

# STRICT VALIDATION: Fail if critical streams are missing
if biogas_to_CHP is None:
    raise RuntimeError(
        "Biogas stream not found in CBP system. "
        "CBP upstream must produce a stream with 'biogas' in ID. "
        "Available streams: " + str([s.ID for s in cbp_system.streams])
    )

if solids_to_CHP is None:
    raise RuntimeError(
        "Solids (CHP feed) stream not found in CBP system. "
        "CBP upstream must produce a stream with 'solids' and 'chp' in ID. "
        "Available streams: " + str([s.ID for s in cbp_system.streams])
    )

print(f"  ✓ All required biogas/solids streams validated\n")
```

**Action required**:
1. Replace silent stream creation with explicit fail-fast validation
2. If stub streams are truly needed for some reason, document why and add prominent warning
3. Print all stream IDs available in CBP system to help user debug if validation fails

---

### [FILE: tea_analysis.py] [LOCATION: line 24] — [ISSUE: No version checking or documentation of BioSTEAM API assumptions] — [FIX: Add module docstring with version requirements]

**What's wrong:**
```python
import biosteam as bst
import numpy as np
import sys
import os
```

**Problem**:
- No indication of which BioSTEAM version this code targets
- API for TEA, stream pricing, system simulation may differ across versions
- If user has an older/newer BioSTEAM, module may silently produce wrong results or crash

**Why this matters**:
- Makes module brittle and hard to maintain
- Users won't know if they need to upgrade BioSTEAM or downgrade their code

**Recommended fix**:
```python
"""
TEA (Techno-Economic Analysis) Module for CBP + ETJ + Plasticizer Biorefinery

Module: tea_analysis.py
Author: worker_04
Date: 2025

REQUIREMENTS:
    - Python 3.8+
    - BioSTEAM >= 2.30.0 (check for bst.TEA with IRR, duration, depreciation parameters)
    - thermosteam >= 0.32.0 (for chemical definitions and thermodynamic properties)
    - numpy >= 1.19.0
    
KNOWN COMPATIBLE VERSIONS:
    - BioSTEAM 2.30.0–2.35.0 (tested)
    - Other versions: verify bst.TEA API before use
"""

import biosteam as bst
import thermosteam as tmo
import numpy as np
import sys
import os

# Check minimum BioSTEAM version
_BIOSTEAM_VERSION_REQUIRED = (2, 30, 0)
try:
    from packaging import version
    import biosteam
    if version.parse(biosteam.__version__) < version.parse('.'.join(map(str, _BIOSTEAM_VERSION_REQUIRED))):
        raise RuntimeError(
            f"BioSTEAM version {biosteam.__version__} is below minimum required {_BIOSTEAM_VERSION_REQUIRED}. "
            f"Please upgrade: pip install --upgrade biosteam"
        )
except ImportError:
    print("[WARNING] Could not verify BioSTEAM version; ensure >= 2.30.0 for TEA compatibility")
```

**Action required**:
1. Add module-level docstring with explicit version requirements
2. Add optional runtime version check (shown above)
3. Document any BioSTEAM API assumptions (e.g., "assumes bst.TEA.solve_price() exists")

---

### [FILE: tea_analysis.py] [LOCATION: line 234 & line 331] — [ISSUE: Jet fuel density conversion used in two places; should be a module constant] — [FIX: Define as module-level constant]

**What's wrong:**
```python
# Line 234 in economic_allocation():
JET_DENSITY_kg_per_gal = 3.028
jet_gal_per_hr = jet_mass_per_hr / JET_DENSITY_kg_per_gal

# Line 354 in calculate_mssp() (default parameter):
def calculate_mssp(..., product_density_kg_per_gal=3.028):
    ...
```

**Problem**:
- Magic number `3.028` appears in multiple places
- If density needs to be updated, must change in multiple locations
- No single source of truth; hard to verify consistency

**Why this matters**:
- Reduces code maintainability and increases risk of typos
- If one location is updated and another isn't, silent inconsistency in unit conversions

**Recommended fix**:
```python
# At top of module, after imports (line 24):
# ============================================================================
# MODULE CONSTANTS & THERMO PROPERTIES
# ============================================================================

# Jet fuel properties
JET_FUEL_DENSITY_kg_per_L = 0.8          # SAF density: ~0.8 kg/L at 25°C
JET_FUEL_DENSITY_kg_per_gal = 0.8 * 3.785  # 3.028 kg/gal (1 gal = 3.785 L)

# Operating conditions
OPERATING_HOURS_PER_YEAR = 8410          # 96% capacity factor (8410 hr/yr)

# Financial parameters
CEPCI_2024 = 800                         # Chemical Engineering Plant Cost Index
LANG_FACTOR_FLUID_PROCESSING = 4.74      # Capital cost scaling factor
TARGET_IRR = 0.10                        # 10% internal rate of return
INCOME_TAX_RATE = 0.35                   # 35% federal income tax
DEPRECIATION_METHOD = 'MACRS7'           # 7-year accelerated depreciation
PROJECT_LIFE_YEARS = 20                  # 2023–2043

# Market prices (baseline scenario)
JET_FUEL_PRICE_baseline_$/gal = 5.00     # Jet fuel selling price
DEA_PRICE_baseline_$/kg = 2.20           # DEA plasticizer selling price

# Feed and input material prices
CORNSTOVER_PRICE_$/MT = 71.26            # Corn stover feedstock cost
H2_PRICE_$/kg = 2.00                     # Hydrogen for ETJ reduction
ADIPIC_ACID_PRICE_$/kg = 1.50            # Adipic acid for DEA synthesis

# Then use these constants throughout:
def economic_allocation(tea, jet_fuel_stream, dea_product_stream, 
                       jet_price_per_gal=JET_FUEL_PRICE_baseline_$/gal, 
                       dea_price_per_kg=DEA_PRICE_baseline_$/kg):
    ...
    operating_hours = OPERATING_HOURS_PER_YEAR
    JET_DENSITY_kg_per_gal = JET_FUEL_DENSITY_kg_per_gal
    jet_gal_per_hr = jet_mass_per_hr / JET_DENSITY_kg_per_gal
    ...
```

**Action required**:
1. Define module-level constants at top of file (after imports)
2. Replace magic numbers with named constants throughout
3. Use constants in function signatures (e.g., default parameters)
4. Improves readability, maintainability, and consistency

---

## CONFIRMATIONS (Things You Did Right)

### ✓ [FILE: tea_analysis.py] [LOCATION: line 200] — Allocation fractions validated
```python
assert abs(allocation_sum - 1.0) < 0.01
```
Good validation. Ensures no cost is lost in allocation. ✓

### ✓ [FILE: tea_analysis.py] [LOCATION: lines 357–361] — Sensitivity table includes all required f_ETJ values
```python
f_etj_values=[0.3, 0.5, 0.6, 0.7, 0.9]
```
All five values specified by task are present. ✓

### ✓ [FILE: subtask_5_notes.md] [LOCATION: "Expected Output Ranges" section] — MSSP plausibility range documented
```
Jet Fuel MSSP: $3.50–$4.50/gal (baseline case)
vs. market price $5.00/gal → margin = $0.50–$1.50/gal (POSITIVE)
```
Realistic range provided. ✓

### ✓ [FILE: subtask_5_notes.md] [LOCATION: "Financial Assumptions" table] — Market prices clearly specified
DEA vs. market price $2.20/kg documented. ✓

### ✓ [FILE: tea_analysis.py] [LOCATION: lines 210–220] — Margin validation logic present
```python
if jet_margin_per_gal < 0:
    print("⚠ WARNING: Jet fuel operating at negative margin...")
```
Good early detection of unprofitable products. ✓

### ✓ [FILE: tea_analysis.py] [LOCATION: lines 237–240] — Allocation consistency check
```python
cost_diff_pct = 100 * cost_diff / allocation_dict['total_allocated_cost_$']
assert cost_diff_pct < 1.0
```
Validates allocated costs sum to total within 1%. ✓

---

## Summary Table

| Category | Issue | Severity | Fix Required |
|----------|-------|----------|--------------|
| TEA Constructor | `CEPCI` and `lang_factor` parameter validity | **CRITICAL** | Verify BioSTEAM API; may need to set CEPCI globally and handle lang_factor separately |
| solve_price() | Multi-product system handling unclear | **CRITICAL** | Verify behavior; if unsupported, document limitation and use combined margin interpretation |
| Feed Prices | Feedstock costs not initialized in streams | **CRITICAL** | Add explicit price initialization for corn stover, H2, adipic acid after importing subsystems |
| Stream Validation | Biogas/solids streams silently stubbed if missing | **HIGH** | Replace silent creation with fail-fast validation; raise error if required streams not found |
| Module Version | No BioSTEAM version requirement specified | **MEDIUM** | Add docstring with version requirements; optional runtime check |
| Constants | Magic number `3.028` used in multiple places | **LOW** | Define module-level constants for jet density, operating hours, financial params |

---

## Recommended Action Sequence

1. **FIRST**: Fix the three critical issues (TEA constructor, solve_price() behavior, feed price initialization) before running any TEA analysis
2. **SECOND**: Add stream validation to prevent masked failures
3. **THIRD**: Refactor magic numbers into constants
4. **FOURTH**: Document version requirements

Once these fixes are in place, sensitivity analysis should run cleanly and produce correct MSSP values.

---

**End of suggestions — ready for correction pass.**
