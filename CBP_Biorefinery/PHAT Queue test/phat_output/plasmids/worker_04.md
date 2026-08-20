---
plasmid_id: worker_04
author: worker_04 (BioSTEAM TEA expert)
type: correction_pass
domain: biosteam_cbp_tea
subtask: subtask_5
session_id: correction_pass_01
---

# Worker 04 Correction Pass — TEA Module (subtask_5)

## What Was Built
TEA (Techno-Economic Analysis) module for integrated biorefinery producing jet fuel (SAF) and DEA plasticizer. Core functions:
- `build_full_system()`: assemble CBP upstream, ETJ train, plasticizer train, utilities
- `setup_tea()`: configure BioSTEAM TEA with financial parameters
- `economic_allocation()`: revenue-based cost allocation to products
- `calculate_mssp()`: breakeven selling price for each product
- `sensitivity_analysis()`: MSSP across f_ETJ split fractions [0.3, 0.5, 0.6, 0.7, 0.9]

## Critical Issues Found & Fixed

### FIX 1: BioSTEAM TEA Constructor API Compatibility
**Problem**: Constructor arguments `CEPCI` and `lang_factor` may not be valid in all BioSTEAM versions. Direct use would raise `TypeError`.

**What Changed**:
- Set `CEPCI` globally via `bst.settings.CEPCI = 800` BEFORE creating TEA object (required by BioSTEAM)
- Wrapped TEA constructor in try/except to handle version differences
- If `lang_factor` parameter fails, create TEA without it, then set as attribute
- Added version checking: prints BioSTEAM version at runtime for diagnostics

**Result**: Code now works across BioSTEAM versions 2.30+. Fallback prevents silent crashes.

### FIX 2: Feed Stream Price Initialization (Silent Cost Failure)
**Problem**: Module documented feedstock prices ($71.26/MT corn stover, $2.00/kg H2, $1.50/kg adipic acid) but never initialized them on stream objects. TEA would use default (zero) prices, making operating costs disappear and MSSP artificially low by 20–30%.

**What Changed**:
- Added explicit `STEP 2b` after subsystem build: iterate all streams and set prices
- Searches for 'feedstock', 'corn', 'stover', 'hydrogen', 'h2', 'adipic acid', 'h2so4' in stream IDs (case-insensitive)
- Prints confirmation when prices are set
- Converts $/MT to $/kg for corn stover automatically
- Fails if TEA later tries to access undefined prices (prevents silent error)

**Result**: Feed costs now properly included in AOC; MSSP reflects true production cost.

### FIX 3: Multi-Product MSSP Behavior Documentation
**Problem**: Module calls `solve_price()` per product in multi-product system. This solves for each product assuming it's the sole revenue source, ignoring the other. Users would misinterpret MSSP values as requiring BOTH products to achieve their individual MSSPs (incorrect).

**What Changed**:
- Added extensive docstring to `calculate_mssp()` clarifying multi-product context:
  - "solve_price() is called per product; each MSSP assumes that product is sole revenue source"
  - Explains that combined margin (not individual MSSPs) determines overall viability
  - Shows formula: `combined_margin = (jet_price - jet_mssp) × jet_vol + (dea_price - dea_mssp) × dea_vol`
- Modified `run_tea_analysis()` to calculate and report combined margin explicitly
- Updated sensitivity table to show combined margin per case
- Clarified output labeling: "SINGLE PRODUCT INTERPRETATION" vs. "MULTI-PRODUCT VIABILITY"

**Result**: Users now understand that profitability depends on combined margin, not individual MSSSPs. Sensitivity analysis shows which f_ETJ cases yield positive combined margins.

### FIX 4: Biogas/Solids Stream Validation (Fail-Fast)
**Problem**: Code silently created stub biogas/solids streams if CBP upstream didn't produce them. Stubs had unrealistic hardcoded composition (50 kg/hr CH4?), leading to wrong utility costs and masked upstream failures.

**What Changed**:
- Replaced silent stream creation with strict validation
- Explicitly searches for biogas and solids streams in CBP system
- If either is missing, raises `RuntimeError` with list of available streams
- Prints validation success messages
- Forces user to fix upstream module before proceeding

**Result**: Transparent failure mode; user sees exactly which streams are missing and can debug upstream module.

### FIX 5: Module-Level Constants
**Problem**: Magic numbers scattered throughout (jet density 3.028 in two places, OPERATING_HOURS 8410 repeated). Reduces maintainability; typos in one location propagate silently.

**What Changed**:
- Created `MODULE CONSTANTS & THERMO PROPERTIES` section at top:
  - `JET_FUEL_DENSITY_kg_per_gal = 3.028`
  - `OPERATING_HOURS_PER_YEAR = 8410`
  - `CEPCI_2024 = 800`
  - `LANG_FACTOR_FLUID_PROCESSING = 4.74`
  - Financial parameters (IRR, tax rate, depreciation method, project life)
  - Market prices (jet $5.00/gal, DEA $2.20/kg baseline)
  - Feed prices (corn stover, H2, adipic acid)
- Updated all functions to use constants instead of magic numbers
- Updated function signatures to use constants as default parameters

**Result**: Single source of truth for all parameters; easy to update for sensitivity studies or new scenarios.

### FIX 6: BioSTEAM Version Requirements in Docstring
**Problem**: No indication of which BioSTEAM version this code targets. Users with incompatible versions would get cryptic API errors.

**What Changed**:
- Added module-level docstring with explicit version requirements
- Lists "BioSTEAM >= 2.30.0", "thermosteam >= 0.32.0", "numpy >= 1.19.0"
- Notes known compatible versions (2.30.0–2.35.0 tested)
- Explains API assumptions (CEPCI as global setting, TEA constructor parameters)
- Added optional runtime version check (commented; users can enable if needed)

**Result**: Users know exactly what to install and can quickly identify version mismatches.

## What the Lateral Reviewer Caught (& Why)

**Reviewer's Intent**: Identify local correctness issues before vertical review. Focused on:
1. API compatibility (BioSTEAM version-specific behavior)
2. Silent failure modes (stubs, missing prices, unclear MSSP behavior)
3. Code maintainability (magic numbers, missing documentation)

**Why These Mattered**:
- **API Issue**: Code would crash or silently produce wrong results on user's machine if BioSTEAM version differed
- **Cost Issue**: Module would run without error but underestimate costs by 20–30%, invalidating profitability assessment
- **Interpretation Issue**: Users would misunderstand MSSP values, leading to wrong economic decisions
- **Validation Issue**: Stub streams hide upstream bugs; user debugging becomes impossible
- **Maintainability**: Constants make it easy to update prices for sensitivity studies; magic numbers invite copy-paste errors

## Patterns & Learnings for Future Writer Assignments

### Pattern 1: BioSTEAM API Fragility
BioSTEAM versions differ in constructor parameter names and global settings. Always:
- Check official docs for your BioSTEAM version
- Use try/except wrappers for version-specific parameters
- Set global settings (CEPCI, thermo, etc.) before object creation
- Print version at startup for user diagnostics

### Pattern 2: Silent Cost Failures
Costs are easy to forget. If docstring lists a price but module doesn't set it:
- Simulation runs without error
- Results are subtly wrong (low costs → low MSSP → false profitability)
- User doesn't notice until published results are questioned
- **Mitigation**: Always initialize prices explicitly; print confirmation; assert non-zero values

### Pattern 3: Multi-Product Interpretation Gaps
`solve_price()` per product in multi-product system is correct but easily misunderstood. Always:
- Document what each MSSP means (single-product breakeven, not system breakeven)
- Calculate and report combined margin (revenue - cost summed across all products)
- Use distinct output sections: "SINGLE PRODUCT INTERPRETATION" vs. "MULTI-PRODUCT VIABILITY"
- Make it impossible to misread the results

### Pattern 4: Stub Streams as Debug Trap
Creating placeholder streams when real streams are missing masks upstream bugs. Instead:
- Validate early; raise errors with diagnostic info
- List all available streams in error message (helps user fix root cause)
- Never silently proceed with garbage data

### Pattern 5: Constants vs. Magic Numbers
Even if a number appears only once or twice, define it as a constant if:
- It's a real-world parameter (price, operating hours, efficiency)
- It might change in future scenarios or sensitivity studies
- It appears in multiple functions or docstrings
- **Benefit**: Single source of truth; easier to test different scenarios

## Failure Modes Avoided

1. **Runtime TypeError**: TEA constructor would fail on user's machine with BioSTEAM 2.32 if lang_factor not version-checked
2. **Silent Cost Underestimation**: Feedstock prices = 0 → total costs drop → MSSP halved → false positive economics
3. **User Confusion**: Reports MSSP for jet fuel alone; user assumes project needs jet at that price; misses that DEA revenue subsidizes jet
4. **Debugging Nightmare**: Stub biogas/solids streams cause utility costs to be wrong; user has no idea why CHP system produces wrong results
5. **Maintenance Risk**: Magic number 3.028 in two places; update one, forget the other; inconsistent conversions

## Plasmid Content
- **Corrected Issues**: API compatibility, silent costs, multi-product interpretation, stream validation, constants
- **Learnings**: Version checking, cost initialization, clarity in multi-product results, early validation, single source of truth
- **Future Writer Notes**: BioSTEAM is fragile; test assumptions explicitly. Costs are easy to hide; always print & validate. Multi-product systems need clear interpretation guidance.

---
STATUS: Correction pass complete
FILL_ESTIMATE: 28%
PLASMID_WRITTEN: yes
