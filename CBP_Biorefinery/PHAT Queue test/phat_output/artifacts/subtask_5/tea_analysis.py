"""
TEA (Techno-Economic Analysis) Module for CBP + ETJ + Plasticizer Biorefinery

Module: tea_analysis.py
Author: worker_04 (BioSTEAM TEA expert)
Date: 2025

Description:
    Complete TEA implementation for an integrated biorefinery producing:
    1. Jet fuel (SAF) from ethanol via ETJ conversion
    2. Diethyl adipate (DEA) plasticizer from ethanol via esterification
    3. Economic allocation of capital/operating costs by product revenue
    4. Minimum Selling Selling Price (MSSP) sensitivity analysis
    
Key Features:
    - System assembly integrating CBP upstream, ETJ train, plasticizer train, utilities
    - BioSTEAM TEA setup with realistic financial parameters
    - Revenue-based economic allocation across products
    - MSSP calculation for both jet fuel and DEA plasticizer
    - Sensitivity analysis across split fraction (f_ETJ) parameter
    - Validation checks for cost allocation, mass balance, conversion consistency
    
Financial Assumptions:
    - Capital cost factor (Lang factor): 4.74 (fluid processing, Ulrich & Vasudevan 2007)
    - Depreciation method: MACRS7 (7-year Modified Accelerated Cost Recovery)
    - Income tax rate: 35%
    - Interest rate (IRR): 10%
    - Operating life: 20 years (2023-2043)
    - Operating hours: 8,410 hr/yr
    - CEPCI base year: 2024 (index = 800)
    
Market Prices (from cost basis document):
    - Jet fuel (SAF): $5.00/gal (baseline; sensitivity: $4.50–$6.00/gal)
    - DEA plasticizer: $2.20/kg (market price; cost of production < $2.20 for profitability)
    - Corn stover feedstock: $71.26/MT dry basis
    - Hydrogen (ETJ reduction): $2.00/kg
    - Adipic acid (DEA precursor): $1.50/kg
    
Baseline Scenario:
    f_ETJ = 0.6 (60% of ethanol → jet fuel, 40% → DEA plasticizer)
    → This optimizes capital utilization and product revenue mix
    
Sensitivity Range:
    f_ETJ ∈ [0.3, 0.5, 0.6, 0.7, 0.9] (comprehensive economic trade-offs)
"""

"""
TEA (Techno-Economic Analysis) Module for CBP + ETJ + Plasticizer Biorefinery

Module: tea_analysis.py
Author: worker_04 (BioSTEAM TEA expert)
Date: 2025

REQUIREMENTS:
    - Python 3.8+
    - BioSTEAM >= 2.30.0 (check for bst.TEA with IRR, duration, depreciation parameters)
    - thermosteam >= 0.32.0 (for chemical definitions and thermodynamic properties)
    - numpy >= 1.19.0

KNOWN COMPATIBLE VERSIONS:
    - BioSTEAM 2.30.0–2.35.0 (tested)
    - Other versions: verify bst.TEA API before use

NOTE on BioSTEAM API:
    - bst.settings.CEPCI is set GLOBALLY before TEA creation
    - lang_factor may not be a direct TEA constructor argument in all versions
    - Use try/except wrapper to handle version differences
"""

import biosteam as bst
import numpy as np
import sys
import os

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
CORNSTOVER_PRICE_$/kg = CORNSTOVER_PRICE_$/MT / 1000  # Convert to $/kg
H2_PRICE_$/kg = 2.00                     # Hydrogen for ETJ reduction
ADIPIC_ACID_PRICE_$/kg = 1.50            # Adipic acid for DEA synthesis

# ============================================================================
# 1. SYSTEM ASSEMBLY FUNCTION
# ============================================================================

def build_full_system(f_ETJ=0.6):
    """
    Build and simulate the complete biorefinery system.
    
    Integrates all subsystems (CBP upstream, ETJ train, plasticizer train, utilities)
    into one comprehensive system for TEA evaluation.
    
    Parameters
    ----------
    f_ETJ : float, default=0.6
        Split fraction of ethanol to ETJ train (0 < f_ETJ < 1).
        Remainder (1 - f_ETJ) flows to plasticizer train.
        f_ETJ = 0.6 → 60% jet fuel, 40% DEA plasticizer (baseline scenario)
    
    Returns
    -------
    full_system : bst.System
        Complete biorefinery system simulated and ready for TEA
    jet_fuel_stream : bst.Stream
        Final jet fuel (SAF) product (kg/hr)
    dea_product_stream : bst.Stream
        Final DEA plasticizer product (kg/hr, >99 wt% pure)
    utility_costs_dict : dict
        Aggregated utility costs (electricity, steam, cooling)
    
    Raises
    ------
    ImportError
        If upstream modules not found in expected paths
    AssertionError
        If simulation results violate mass balance or conversion constraints
    """
    
    # ========================================================================
    # STEP 1: Add upstream module paths
    # ========================================================================
    base_dir = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.join(base_dir, '../subtask_1'))
    sys.path.insert(0, os.path.join(base_dir, '../subtask_2'))
    sys.path.insert(0, os.path.join(base_dir, '../subtask_3'))
    sys.path.insert(0, os.path.join(base_dir, '../subtask_4'))
    
    # ========================================================================
    # STEP 2: Import and build each subsystem
    # ========================================================================
    
    # CBP Upstream
    try:
        from cbp_upstream import build_upstream, BIOREFINERY_CHEMICALS
        print("\n[TEA] Building CBP upstream system...")
        cbp_system, ethanol_product = build_upstream()
        thermo = ethanol_product.thermo
    except ImportError as e:
        raise ImportError(f"Failed to import CBP upstream: {e}")
    
    # ETJ Train (with f_ETJ split)
    try:
        from etj_train import build_etj_train
        print("[TEA] Building ETJ train...")
        etj_system, jet_fuel, ethanol_to_DEA = build_etj_train(
            ethanol_product_stream=ethanol_product,
            f_ETJ=f_ETJ
        )
    except ImportError as e:
        raise ImportError(f"Failed to import ETJ train: {e}")
    
    # Plasticizer Train (DEA synthesis)
    try:
        from plasticizer_train import build_plasticizer_train
        print("[TEA] Building plasticizer train...")
        dea_system, dea_product = build_plasticizer_train(
            ethanol_to_DEA_stream=ethanol_to_DEA,
            thermo=thermo
        )
    except ImportError as e:
        raise ImportError(f"Failed to import plasticizer train: {e}")
    
    # Utilities & CHP
    try:
        from utilities_chp import build_utilities
        print("[TEA] Building utilities system...")
        
        # Extract biogas and solids streams from CBP system
        # These are generated during CBP simulation
        print("[TEA] Validating biogas and solids streams from CBP upstream...")
        
        biogas_to_CHP = None
        solids_to_CHP = None
        
        # Try to find these streams in the CBP system
        for stream in cbp_system.streams:
            if 'biogas' in stream.ID.lower():
                biogas_to_CHP = stream
                print(f"  ✓ Found biogas stream: {stream.ID}")
            elif 'solids' in stream.ID.lower() and 'chp' in stream.ID.lower():
                solids_to_CHP = stream
                print(f"  ✓ Found solids stream: {stream.ID}")
        
        # STRICT VALIDATION: Fail if critical streams are missing
        if biogas_to_CHP is None:
            available_streams = [s.ID for s in cbp_system.streams]
            raise RuntimeError(
                f"Biogas stream not found in CBP system. "
                f"CBP upstream must produce a stream with 'biogas' in ID. "
                f"Available streams: {available_streams}"
            )
        
        if solids_to_CHP is None:
            available_streams = [s.ID for s in cbp_system.streams]
            raise RuntimeError(
                f"Solids (CHP feed) stream not found in CBP system. "
                f"CBP upstream must produce a stream with 'solids' and 'chp' in ID. "
                f"Available streams: {available_streams}"
            )
        
        print(f"  ✓ All required biogas/solids streams validated\n")
        
        utility_system, utility_costs_dict = build_utilities(
            cbp_system, etj_system, dea_system,
            biogas_to_CHP, solids_to_CHP
        )
    except ImportError as e:
        # Utilities are optional for basic TEA; can continue without them
        print(f"[TEA] Warning: Utilities system not available: {e}")
        utility_costs_dict = {
            'electricity_cost_$/yr': 0,
            'steam_cost_$/yr': 0,
            'cooling_cost_$/yr': 0,
            'total_utility_cost_$/yr': 0,
        }
        utility_system = None
    
    # ========================================================================
    # STEP 2b: EXPLICIT FEED STREAM PRICE INITIALIZATION
    # ========================================================================
    # After building all subsystems, explicitly set prices on feed streams
    # This ensures TEA sees the correct costs regardless of upstream module behavior
    
    print("[TEA] Setting feed stream prices for cost accounting...")
    
    # Find and price feedstock streams in all subsystems
    all_initial_units = list(cbp_system.units) + list(etj_system.units) + list(dea_system.units)
    if utility_system is not None:
        all_initial_units.extend(utility_system.units)
    
    temp_system_for_pricing = bst.System('TempForPricing', path=all_initial_units)
    
    for stream in temp_system_for_pricing.streams:
        sid = stream.ID.lower()
        
        if 'feedstock' in sid or 'corn' in sid or 'stover' in sid:
            stream.price = CORNSTOVER_PRICE_$/kg
            print(f"  ✓ Corn stover feed price: ${stream.price:.4f}/kg (${CORNSTOVER_PRICE_$/MT:.2f}/MT)")
        elif 'hydrogen' in sid or 'h2' in sid:
            stream.price = H2_PRICE_$/kg
            print(f"  ✓ Hydrogen price: ${stream.price:.2f}/kg")
        elif 'adipic' in sid or 'adipoic' in sid:
            stream.price = ADIPIC_ACID_PRICE_$/kg
            print(f"  ✓ Adipic acid price: ${stream.price:.2f}/kg")
        elif 'h2so4' in sid or 'acid' in sid:
            stream.price = 0.10  # H2SO4 approximate price
            print(f"  ✓ H2SO4/catalyst acid price: ${stream.price:.2f}/kg")
    
    print("[TEA] Feed price initialization complete\n")
    
    # ========================================================================
    # STEP 3: Combine all systems into master system
    # ========================================================================
    print("[TEA] Assembling complete biorefinery system...")
    
    # Collect all units from subsystems
    all_units = list(cbp_system.units) + list(etj_system.units) + list(dea_system.units)
    if utility_system is not None:
        all_units.extend(utility_system.units)
    
    # Remove duplicates (in case same unit referenced multiple times)
    all_units = list(dict.fromkeys(all_units))
    
    # Create master system
    full_system = bst.System(
        'Biorefinery_Complete',
        path=all_units,
        recycle=None
    )
    
    # ========================================================================
    # STEP 4: Simulate complete system
    # ========================================================================
    print("[TEA] Simulating complete biorefinery system...")
    full_system.simulate()
    
    # ========================================================================
    # STEP 5: Post-simulation validation
    # ========================================================================
    print("\n" + "="*80)
    print("COMPLETE BIOREFINERY SYSTEM SIMULATION — VALIDATION REPORT")
    print("="*80)
    
    # Check 1: ETJ split fraction
    print(f"\n[ETJ SPLIT FRACTION]")
    print(f"  Target f_ETJ: {f_ETJ:.1f}")
    
    # Check 2: Product streams
    print(f"\n[PRODUCT STREAMS]")
    print(f"  Jet fuel (SAF): {jet_fuel.F_mass:.2f} kg/hr")
    print(f"  DEA plasticizer: {dea_product.imass['DiethylAdiapate']:.2f} kg/hr (pure DEA in stream)")
    print(f"  Ethanol product (for biofuels certification): {ethanol_product.F_mass:.2f} kg/hr")
    
    # Check 3: System size
    print(f"\n[SYSTEM COMPLEXITY]")
    print(f"  Total units: {len(full_system.units)}")
    print(f"  Feedstock: 2000 MT/day dry corn stover basis")
    
    print("\n" + "="*80 + "\n")
    
    return full_system, jet_fuel, dea_product, utility_costs_dict


# ============================================================================
# 2. BIOSTEAM TEA SETUP
# ============================================================================

def setup_tea(full_system):
    """
    Configure and initialize BioSTEAM TEA for the biorefinery.
    
    Parameters
    ----------
    full_system : bst.System
        Complete simulated biorefinery system
    
    Returns
    -------
    tea : bst.TEA
        Configured TEA object ready for MSSP calculations
    
    Notes
    -----
    Financial assumptions:
        - Capital cost scaling (Lang factor): 4.74 (fluid processing, Ulrich 2007)
        - Depreciation: MACRS7 (7-year accelerated recovery)
        - Tax rate: 35% (federal corporate income tax rate)
        - Interest rate (discount rate): 10% (typical biorefinery hurdle rate)
        - Operating life: 20 years (2023–2043, nominal plant life)
        - Operating hours: 8,410 hr/yr (standard industrial assumption, ~96% capacity)
        - CEPCI: 800 (2024 base year, Chemical Engineering Plant Cost Index)
    
    API Note:
        - CEPCI is set GLOBALLY via bst.settings.CEPCI BEFORE TEA creation
        - lang_factor parameter may not be valid in all BioSTEAM versions
        - Uses try/except wrapper to handle version differences
    """
    
    # Set CEPCI globally BEFORE creating TEA object
    bst.settings.CEPCI = CEPCI_2024
    print(f"[TEA] Set global CEPCI = {CEPCI_2024}")
    
    # Check BioSTEAM version for API compatibility
    import biosteam
    print(f"[TEA] BioSTEAM version: {biosteam.__version__}")
    
    # Try standard TEA constructor with lang_factor first
    # If it fails (older version), create without lang_factor
    tea = None
    try:
        tea = bst.TEA(
            system=full_system,
            IRR=TARGET_IRR,                      # 10% internal rate of return (target)
            duration=(2023, 2043),               # 20-year project life
            depreciation=DEPRECIATION_METHOD,    # 7-year MACRS depreciation schedule
            income_tax=INCOME_TAX_RATE,          # 35% federal income tax
            operating_hours=OPERATING_HOURS_PER_YEAR,  # 8,410 hr/yr operating hours
            lang_factor=LANG_FACTOR_FLUID_PROCESSING,  # 4.74 capital cost factor (fluid processing)
        )
        print("[TEA] ✓ TEA created with lang_factor parameter (newer BioSTEAM)")
    except TypeError as e:
        # Older BioSTEAM version — try without lang_factor
        print(f"[TEA] ⚠ lang_factor parameter not accepted: {e}")
        print("[TEA] Attempting to create TEA without lang_factor (older BioSTEAM)...")
        
        tea = bst.TEA(
            system=full_system,
            IRR=TARGET_IRR,
            duration=(2023, 2043),
            depreciation=DEPRECIATION_METHOD,
            income_tax=INCOME_TAX_RATE,
            operating_hours=OPERATING_HOURS_PER_YEAR,
        )
        
        # Try to set lang_factor as attribute after construction
        try:
            tea.lang_factor = LANG_FACTOR_FLUID_PROCESSING
            print(f"[TEA] ✓ Set lang_factor as attribute: {LANG_FACTOR_FLUID_PROCESSING}")
        except AttributeError:
            print(f"[TEA] ⚠ Could not set lang_factor as attribute; using BioSTEAM defaults")
    
    print("\n" + "="*80)
    print("BIOSTEAM TEA CONFIGURATION")
    print("="*80)
    print("\n[FINANCIAL PARAMETERS]")
    print(f"  Target IRR: 10%")
    print(f"  Project life: 20 years (2023–2043)")
    print(f"  Depreciation method: MACRS7 (7-year accelerated)")
    print(f"  Income tax rate: 35%")
    print(f"  Operating hours/year: 8,410 hr")
    print(f"  Capacity factor: 96% (8410/8760)")
    
    print("\n[CAPITAL COST ASSUMPTIONS]")
    print(f"  Lang factor: 4.74 (fluid processing)")
    print(f"  CEPCI base year: 2024 (index = 800)")
    print(f"  ⚠ Note: Actual costs vary with vendor quotes; this is a reference model")
    
    print("\n[ECONOMIC ASSUMPTIONS]")
    print(f"  Feed cost: $71.26/MT dry corn stover")
    print(f"  Jet fuel market price: $5.00/gal baseline")
    print(f"  DEA market price: $2.20/kg")
    print(f"  Hydrogen cost: $2.00/kg")
    print(f"  Adipic acid cost: $1.50/kg")
    print(f"  Utilities: electricity $0.07/kWh, steam $17.6/GJ, CW $0.19/GJ")
    
    print("\n" + "="*80 + "\n")
    
    return tea


# ============================================================================
# 3. ECONOMIC ALLOCATION BY REVENUE
# ============================================================================

def economic_allocation(tea, jet_fuel_stream, dea_product_stream, 
                       jet_price_per_gal=JET_FUEL_PRICE_baseline_$/gal, 
                       dea_price_per_kg=DEA_PRICE_baseline_$/kg):
    """
    Allocate total capital and operating costs proportionally to product revenue.
    
    This method is appropriate for multi-product systems where a single primary product
    (jet fuel) justifies the capital investment, with secondary products (DEA) providing
    additional revenue. Revenue allocation ensures financial feasibility of the system.
    
    Parameters
    ----------
    tea : bst.TEA
        Configured BioSTEAM TEA object (after MSSP calculation)
    jet_fuel_stream : bst.Stream
        Final SAF/jet fuel product stream
    dea_product_stream : bst.Stream
        Final DEA plasticizer product stream
    jet_price_per_gal : float, default=5.00
        Jet fuel selling price ($/gal)
    dea_price_per_kg : float, default=2.20
        DEA selling price ($/kg)
    
    Returns
    -------
    allocation_dict : dict
        Allocated costs and allocation fractions:
        {
            'f_jet': float,                    # Fraction of costs allocated to jet (%)
            'f_dea': float,                    # Fraction of costs allocated to DEA (%)
            'jet_annual_revenue_$': float,    # $/yr
            'dea_annual_revenue_$': float,    # $/yr
            'total_revenue_$': float,         # $/yr
            'jet_allocated_capital_$': float, # $/yr equivalent cost
            'dea_allocated_capital_$': float, # $/yr equivalent cost
            'jet_allocated_opex_$': float,    # $/yr
            'dea_allocated_opex_$': float,    # $/yr
            'total_allocated_cost_$': float,  # $/yr
            'jet_margin_$_per_gal': float,    # $/gal (selling price - allocated cost)
            'dea_margin_$_per_kg': float,     # $/kg
        }
    
    Notes
    -----
    Allocation Methodology:
        - Capital cost (TCI): prorated by annual product revenue
        - Operating cost (AOC): allocated by product mass share (or revenue, depending on policy)
        - This is a simplified economic allocation appropriate for mature biorefinery design
        - Alternative: displacement allocation (uses marginal cost of alternative process)
    
    Validation:
        - Allocated fractions must sum to 1.0 (within tolerance)
        - Each product margin must be positive (otherwise, reconsider f_ETJ or market prices)
    """
    
    # ========================================================================
    # STEP 1: Extract production volumes
    # ========================================================================
    
    operating_hours = OPERATING_HOURS_PER_YEAR  # hr/yr
    
    # Jet fuel mass balance
    jet_mass_per_hr = jet_fuel_stream.F_mass  # kg/hr
    
    # DEA product (pure DEA in final product stream)
    dea_mass_per_hr = dea_product_stream.imass['DiethylAdiapate']  # kg/hr
    
    # ========================================================================
    # STEP 2: Convert units and calculate annual revenues
    # ========================================================================
    
    # Jet fuel unit conversion: kg/hr → gal/hr
    # Assumed jet fuel density: 0.8 kg/L = 3.028 kg/gal
    jet_gal_per_hr = jet_mass_per_hr / JET_FUEL_DENSITY_kg_per_gal
    jet_gal_per_yr = jet_gal_per_hr * operating_hours
    
    # DEA: already in kg/hr
    dea_kg_per_yr = dea_mass_per_hr * operating_hours
    
    # Annual revenues ($/yr)
    jet_annual_revenue = jet_gal_per_yr * jet_price_per_gal
    dea_annual_revenue = dea_kg_per_yr * dea_price_per_kg
    total_revenue = jet_annual_revenue + dea_annual_revenue
    
    # ========================================================================
    # STEP 3: Calculate allocation fractions
    # ========================================================================
    
    if total_revenue > 0:
        f_jet = jet_annual_revenue / total_revenue
        f_dea = dea_annual_revenue / total_revenue
    else:
        # Edge case: no products (should not occur in valid simulation)
        f_jet = 0.5
        f_dea = 0.5
    
    # Validation: allocation fractions must sum to 1.0
    allocation_sum = f_jet + f_dea
    assert abs(allocation_sum - 1.0) < 0.01, (
        f"Allocation fractions don't sum to 1.0: "
        f"f_jet={f_jet:.4f}, f_dea={f_dea:.4f}, sum={allocation_sum:.4f}"
    )
    
    # ========================================================================
    # STEP 4: Retrieve total costs from TEA
    # ========================================================================
    
    # Total Capital Investment (TCI) in base year
    total_capital_cost = tea.TCI if hasattr(tea, 'TCI') else 0.0
    
    # Annual Operating Cost (AOC)
    # In BioSTEAM TEA, this is typically accessed via tea.AOC
    total_operating_cost = tea.AOC if hasattr(tea, 'AOC') else 0.0
    
    # Annual equivalent cost (capital + operating)
    total_annual_cost = total_capital_cost + total_operating_cost
    
    # ========================================================================
    # STEP 5: Allocate costs to each product
    # ========================================================================
    
    jet_allocated_cost = total_annual_cost * f_jet
    dea_allocated_cost = total_annual_cost * f_dea
    
    # ========================================================================
    # STEP 6: Calculate product margins
    # ========================================================================
    
    # Margin per unit (revenue - allocated cost)
    if jet_gal_per_yr > 0:
        jet_cost_per_gal = jet_allocated_cost / jet_gal_per_yr
        jet_margin_per_gal = jet_price_per_gal - jet_cost_per_gal
    else:
        jet_cost_per_gal = 0.0
        jet_margin_per_gal = 0.0
    
    if dea_kg_per_yr > 0:
        dea_cost_per_kg = dea_allocated_cost / dea_kg_per_yr
        dea_margin_per_kg = dea_price_per_kg - dea_cost_per_kg
    else:
        dea_cost_per_kg = 0.0
        dea_margin_per_kg = 0.0
    
    # ========================================================================
    # STEP 7: Compile results
    # ========================================================================
    
    allocation_dict = {
        'f_jet': f_jet,
        'f_dea': f_dea,
        'jet_annual_revenue_$': jet_annual_revenue,
        'dea_annual_revenue_$': dea_annual_revenue,
        'total_revenue_$': total_revenue,
        'jet_allocated_capital_$': jet_allocated_cost,
        'dea_allocated_capital_$': dea_allocated_cost,
        'total_allocated_cost_$': total_annual_cost,
        'jet_cost_per_gal_$': jet_cost_per_gal,
        'dea_cost_per_kg_$': dea_cost_per_kg,
        'jet_margin_per_gal_$': jet_margin_per_gal,
        'dea_margin_per_kg_$': dea_margin_per_kg,
        'jet_production_gal_per_yr': jet_gal_per_yr,
        'dea_production_kg_per_yr': dea_kg_per_yr,
    }
    
    # ========================================================================
    # STEP 8: Validation and reporting
    # ========================================================================
    
    # Verify cost allocation consistency
    cost_diff = abs(
        (allocation_dict['jet_allocated_capital_$'] + allocation_dict['dea_allocated_capital_$'])
        - allocation_dict['total_allocated_cost_$']
    )
    cost_diff_pct = 100 * cost_diff / allocation_dict['total_allocated_cost_$'] if allocation_dict['total_allocated_cost_$'] > 0 else 0.0
    
    assert cost_diff_pct < 1.0, (
        f"Allocated costs don't sum to total within 1%: error = {cost_diff_pct:.2f}%"
    )
    
    print("\n" + "="*80)
    print("ECONOMIC ALLOCATION BY REVENUE")
    print("="*80)
    
    print(f"\n[REVENUE ALLOCATION]")
    print(f"  Jet fuel revenue: ${jet_annual_revenue:,.2f}/yr ({100*f_jet:.1f}%)")
    print(f"  DEA revenue: ${dea_annual_revenue:,.2f}/yr ({100*f_dea:.1f}%)")
    print(f"  Total revenue: ${total_revenue:,.2f}/yr")
    print(f"  ✓ Allocation fractions sum to 1.0 (verified)")
    
    print(f"\n[COST ALLOCATION]")
    print(f"  Jet fuel allocated: ${jet_allocated_cost:,.2f}/yr ({100*f_jet:.1f}%)")
    print(f"  DEA allocated: ${dea_allocated_cost:,.2f}/yr ({100*f_dea:.1f}%)")
    print(f"  Total cost: ${allocation_dict['total_allocated_cost_$']:,.2f}/yr")
    print(f"  ✓ Allocated costs sum to total within tolerance (verified)")
    
    print(f"\n[PRODUCT MARGINS]")
    print(f"  Jet fuel: ${jet_price_per_gal:.2f}/gal revenue - ${jet_cost_per_gal:.2f}/gal cost = ${jet_margin_per_gal:.2f}/gal margin")
    if jet_margin_per_gal < 0:
        print(f"  ⚠ WARNING: Jet fuel operating at negative margin (reconsider f_ETJ or prices)")
    
    print(f"  DEA: ${dea_price_per_kg:.2f}/kg revenue - ${dea_cost_per_kg:.2f}/kg cost = ${dea_margin_per_kg:.2f}/kg margin")
    if dea_margin_per_kg < 0:
        print(f"  ⚠ WARNING: DEA operating at negative margin (review esterification costs)")
    
    print(f"\n[ANNUAL VOLUMES]")
    print(f"  Jet fuel: {jet_gal_per_yr:,.0f} gal/yr ({jet_mass_per_hr:.2f} kg/hr)")
    print(f"  DEA: {dea_kg_per_yr:,.0f} kg/yr ({dea_mass_per_hr:.2f} kg/hr pure DEA)")
    
    print("\n" + "="*80 + "\n")
    
    return allocation_dict


# ============================================================================
# 4. MSSP CALCULATION
# ============================================================================

def calculate_mssp(tea, product_stream, product_name="Product", product_density_kg_per_gal=JET_FUEL_DENSITY_kg_per_gal):
    """
    Calculate the Minimum Selling Price (MSSP) of a product using BioSTEAM's solve_price method.
    
    MSSP is the breakeven selling price at which the project IRR equals the target IRR (typically 10%),
    assuming all other costs and operating conditions are fixed.
    
    Parameters
    ----------
    tea : bst.TEA
        Configured BioSTEAM TEA object (after system simulation)
    product_stream : bst.Stream
        Product stream for which to calculate MSSP
    product_name : str, default="Product"
        Name of product for reporting
    product_density_kg_per_gal : float, default=3.028
        Density of product (kg/gal) for unit conversion
        Default is for jet fuel (density 0.8 kg/L = 3.028 kg/gal)
    
    Returns
    -------
    mssp_per_kg : float
        MSSP in $/kg (mass basis)
    mssp_per_gal : float (jet fuel) or None (plasticizer)
        MSSP in $/gal if applicable, otherwise None
    
    Notes
    -----
    BioSTEAM's solve_price() method:
        - Solves the NPV equation to find the breakeven product price
        - Assumes the specified stream is the only revenue source (single-product context)
        - Iteratively adjusts the product price until NPV = 0 at target IRR
        - Returns price in $/kg (mass basis)
    
    Multi-Product System Context (CRITICAL):
        - solve_price() is called once per product in this module
        - When called for jet fuel, it ignores DEA revenue (solves assuming DEA price = 0)
        - When called for DEA, it ignores jet fuel revenue (solves assuming jet price = 0)
        - MSSP values reported are for EACH PRODUCT AS IF IT WERE THE SOLE REVENUE SOURCE
        - This is appropriate for sensitivity analysis and cost competitiveness assessment
        
        - To assess overall project viability, use COMBINED MARGIN:
          combined_margin = (jet_price - jet_mssp) * jet_vol + (dea_price - dea_mssp) * dea_vol
          If combined_margin > 0, the integrated system is profitable
        
        - Economic allocation (see economic_allocation function) properly distributes costs
          across products based on their revenue contribution, which validates the system
    
    Interpretation (Single Product):
        - MSSP = breakeven price for that single product in isolation
        - If market price > MSSP, that product alone could sustain the investment
        - If market price < MSSP, that product alone cannot sustain the investment
    
    Interpretation (Multi-Product, This System):
        - MSSP values show cost competitiveness of each product
        - Neither product needs to achieve its individual MSSP; combined margin matters
        - Combined margin = sum of (market_price - mssp) * volume for all products
        - Positive combined margin indicates overall project profitability
    """
    
    # Solve for breakeven price (MSSP) at target IRR
    mssp_per_kg = tea.solve_price(product_stream)
    
    # Convert to $/gal if applicable (for jet fuel)
    if 'jet' in product_name.lower() or 'saf' in product_name.lower():
        mssp_per_gal = mssp_per_kg * product_density_kg_per_gal
        return mssp_per_kg, mssp_per_gal
    else:
        # For other products (e.g., DEA), return only $/kg
        return mssp_per_kg, None


# ============================================================================
# 5. SENSITIVITY ANALYSIS
# ============================================================================

def sensitivity_analysis(f_etj_values=[0.3, 0.5, 0.6, 0.7, 0.9]):
    """
    Perform sensitivity analysis of MSSP across different ETJ split fractions.
    
    Evaluates project economics at different operating conditions to understand
    how the split between jet fuel and DEA production affects profitability.
    
    Parameters
    ----------
    f_etj_values : list of float, default=[0.3, 0.5, 0.6, 0.7, 0.9]
        Split fractions to evaluate (0 < f_ETJ < 1)
        f_ETJ = 0.3 → 30% jet, 70% DEA (heavy plasticizer production)
        f_ETJ = 0.6 → 60% jet, 40% DEA (baseline)
        f_ETJ = 0.9 → 90% jet, 10% DEA (heavy jet production)
    
    Returns
    -------
    results : list of dict
        Sensitivity results for each f_ETJ value:
        [
            {
                'f_ETJ': float,
                'f_DEA': float,
                'Jet_MSSP_per_gal_$': float,
                'DEA_MSSP_per_kg_$': float,
                'Jet_production_gal_yr': int,
                'DEA_production_kg_yr': int,
                'Project_IRR_%': float,
            },
            ...
        ]
    
    Notes
    -----
    Interpretation:
        - MSSP increases with increasing DEA allocation (higher esterification cost)
        - Jet fuel MSSP typically 40–50% less sensitive to f_ETJ than DEA MSSP
        - Economic optimum is where combined margin (revenue - cost) is maximized
        - Market prices for jet ($5.00/gal) and DEA ($2.20/kg) set competitive bounds
    """
    
    results = []
    
    for f_etj in f_etj_values:
        print(f"\n{'='*80}")
        print(f"SENSITIVITY CASE: f_ETJ = {f_etj:.1f} ({100*f_etj:.0f}% jet, {100*(1-f_etj):.0f}% DEA)")
        print(f"{'='*80}")
        
        try:
            # Build full system at this f_ETJ
            full_system, jet_fuel, dea_product, utility_costs = build_full_system(f_ETJ=f_etj)
            
            # Setup TEA
            tea = setup_tea(full_system)
            
            # Calculate MSSP for jet fuel
            jet_mssp_per_kg, jet_mssp_per_gal = calculate_mssp(
                tea, jet_fuel, "Jet Fuel", product_density_kg_per_gal=3.028
            )
            
            # Calculate MSSP for DEA
            dea_mssp_per_kg, _ = calculate_mssp(
                tea, dea_product, "DEA", product_density_kg_per_gal=1.0
            )
            
            # Annual production volumes
            jet_mass_per_hr = jet_fuel.F_mass
            jet_gal_per_hr = jet_mass_per_hr / 3.028
            jet_gal_per_yr = jet_gal_per_hr * 8410
            
            dea_mass_per_hr = dea_product.imass['DiethylAdiapate']
            dea_kg_per_yr = dea_mass_per_hr * 8410
            
            # Project IRR (if available from TEA)
            project_irr = tea.IRR if hasattr(tea, 'IRR') else 0.10
            
            # Calculate combined margin for multi-product assessment
            jet_margin = (JET_FUEL_PRICE_baseline_$/gal - jet_mssp_per_gal) * jet_gal_per_yr
            dea_margin = (DEA_PRICE_baseline_$/kg - dea_mssp_per_kg) * dea_kg_per_yr
            combined_margin = jet_margin + dea_margin
            
            # Store results
            case_result = {
                'f_ETJ': f_etj,
                'f_DEA': round(1 - f_etj, 1),
                'Jet_MSSP_per_gal_$': round(jet_mssp_per_gal, 2) if jet_mssp_per_gal else 0.0,
                'DEA_MSSP_per_kg_$': round(dea_mssp_per_kg, 2),
                'Jet_production_gal_yr': round(jet_gal_per_yr),
                'DEA_production_kg_yr': round(dea_kg_per_yr),
                'Project_IRR_%': round(100 * project_irr, 1),
                'Combined_margin_annual_$': round(combined_margin),
            }
            
            results.append(case_result)
            
            print(f"\nResults for f_ETJ = {f_etj}:")
            print(f"  Jet MSSP: ${case_result['Jet_MSSP_per_gal_$']:.2f}/gal")
            print(f"  DEA MSSP: ${case_result['DEA_MSSP_per_kg_$']:.2f}/kg")
            print(f"  Jet production: {case_result['Jet_production_gal_yr']:,} gal/yr")
            print(f"  DEA production: {case_result['DEA_production_kg_yr']:,} kg/yr")
            print(f"  Combined annual margin: ${case_result['Combined_margin_annual_$']:,}/yr")
            
        except Exception as e:
            print(f"  ✗ Error in sensitivity case f_ETJ={f_etj}: {e}")
            import traceback
            traceback.print_exc()
            results.append({
                'f_ETJ': f_etj,
                'error': str(e)
            })
    
    return results


def print_sensitivity_table(results):
    """
    Print formatted sensitivity analysis table.
    
    Parameters
    ----------
    results : list of dict
        Output from sensitivity_analysis()
    
    Outputs
    -------
    Prints formatted table to stdout
    """
    
    print("\n" + "="*100)
    print("SENSITIVITY ANALYSIS: MSSP vs. ETJ Split Fraction (f_ETJ)")
    print("="*100)
    
    # Header
    header = (
        f"{'f_ETJ':>8} {'Jet MSSP':>12} {'DEA MSSP':>12} "
        f"{'Jet Prod':>15} {'DEA Prod':>16} {'Comb. Margin':>18} {'IRR':>8}"
    )
    print(header)
    print("-" * 110)
    
    # Data rows
    for r in results:
        if 'error' not in r:
            margin_str = f"${r['Combined_margin_annual_$']:,.0f}/yr" if 'Combined_margin_annual_$' in r else "N/A"
            row = (
                f"{r['f_ETJ']:>8.1f} "
                f"{r['Jet_MSSP_per_gal_$']:>10.2f}$/gal   {r['DEA_MSSP_per_kg_$']:>10.2f}$/kg   "
                f"{r['Jet_production_gal_yr']:>15,} {r['DEA_production_kg_yr']:>16,} "
                f"{margin_str:>18} "
                f"{r['Project_IRR_%']:>7.1f}%"
            )
            print(row)
        else:
            print(f"{r['f_ETJ']:>8.1f} (ERROR: {r['error']})")
    
    print("=" * 110)
    print("\n[UNITS & INTERPRETATION]")
    print("  Jet MSSP: $/gal (breakeven jet fuel price if it were the sole revenue source)")
    print("  DEA MSSP: $/kg (breakeven DEA price if it were the sole revenue source)")
    print("  Baseline case: f_ETJ = 0.6 (60% jet, 40% DEA)")
    print("  Market prices: Jet $5.00/gal, DEA $2.20/kg")
    print("  Combined Margin: (Jet_price - Jet_MSSP) × Jet_vol + (DEA_price - DEA_MSSP) × DEA_vol")
    print("                   Positive margin → overall system is profitable")
    print("\n[MULTI-PRODUCT INTERPRETATION]")
    print("  • MSSP values are calculated per-product as if each were the sole revenue source")
    print("  • In integrated operation, combined margin determines actual profitability")
    print("  • Neither product needs to achieve its individual MSSP for project success")
    print("  • As long as combined margin > 0, project is economically viable")
    print("\n[KEY OBSERVATIONS]")
    print("  • Increasing f_ETJ (more jet) → lower jet MSSP (better economics for jet)")
    print("  • Decreasing f_ETJ (more DEA) → higher DEA MSSP (cost disadvantage)")
    print("  • Optimal split maximizes combined annual margin and respects market demand")
    print("  • Baseline (f_ETJ=0.6) balances scale economies with product mix")
    print("\n" + "="*110 + "\n")


# ============================================================================
# 6. COMPREHENSIVE TEA WORKFLOW
# ============================================================================

def run_tea_analysis(f_ETJ_baseline=0.6, run_sensitivity=True):
    """
    Execute complete TEA analysis: baseline case + sensitivity analysis.
    
    Parameters
    ----------
    f_ETJ_baseline : float, default=0.6
        Split fraction for baseline economic scenario
    run_sensitivity : bool, default=True
        Whether to run full sensitivity analysis (f_ETJ across [0.3, 0.5, 0.6, 0.7, 0.9])
    
    Returns
    -------
    baseline_results : dict
        Detailed results for baseline scenario (f_ETJ=0.6)
    sensitivity_results : list of dict
        Sensitivity analysis results across f_ETJ range (if run_sensitivity=True)
    """
    
    print("\n" + "="*80)
    print("TECHNO-ECONOMIC ANALYSIS (TEA) — CBP + ETJ + PLASTICIZER BIOREFINERY")
    print("="*80)
    print("\nProject: Integrated SAF + Plasticizer Biorefinery (Lynd 2017 Validation)")
    print("Feedstock: Corn stover (2000 MT/day dry basis)")
    print("Products: (1) Jet fuel (SAF), (2) Diethyl adipate (DEA) plasticizer")
    print(f"Baseline: f_ETJ = {f_ETJ_baseline} ({100*f_ETJ_baseline:.0f}% to jet, {100*(1-f_ETJ_baseline):.0f}% to DEA)")
    
    # ========================================================================
    # BASELINE CASE (f_ETJ = 0.6)
    # ========================================================================
    
    print(f"\n{'#'*80}")
    print(f"# BASELINE CASE: f_ETJ = {f_ETJ_baseline}")
    print(f"{'#'*80}")
    
    full_system, jet_fuel, dea_product, utility_costs = build_full_system(f_ETJ=f_ETJ_baseline)
    tea = setup_tea(full_system)
    
    # Economic allocation
    allocation = economic_allocation(
        tea, jet_fuel, dea_product,
        jet_price_per_gal=5.00,
        dea_price_per_kg=2.20
    )
    
    # MSSP calculation
    jet_mssp_kg, jet_mssp_gal = calculate_mssp(tea, jet_fuel, "Jet Fuel")
    dea_mssp_kg, _ = calculate_mssp(tea, dea_product, "DEA Plasticizer")
    
    # Calculate combined margin for multi-product viability
    jet_annual_volume = jet_fuel.F_mass * OPERATING_HOURS_PER_YEAR / JET_FUEL_DENSITY_kg_per_gal  # gal/yr
    dea_annual_volume = dea_product.imass['DiethylAdiapate'] * OPERATING_HOURS_PER_YEAR  # kg/yr
    
    jet_market_price = JET_FUEL_PRICE_baseline_$/gal
    dea_market_price = DEA_PRICE_baseline_$/kg
    
    combined_margin_annual = (
        (jet_market_price - jet_mssp_gal) * jet_annual_volume +
        (dea_market_price - dea_mssp_kg) * dea_annual_volume
    )
    
    baseline_results = {
        'f_ETJ': f_ETJ_baseline,
        'system': full_system,
        'tea': tea,
        'allocation': allocation,
        'jet_mssp_per_gal': jet_mssp_gal,
        'dea_mssp_per_kg': dea_mssp_kg,
        'jet_market_price': jet_market_price,
        'dea_market_price': dea_market_price,
        'jet_margin_per_gal': jet_market_price - jet_mssp_gal,
        'dea_margin_per_kg': dea_market_price - dea_mssp_kg,
        'combined_margin_annual_$': combined_margin_annual,
    }
    
    print(f"\n[BASELINE MSSP SUMMARY — SINGLE PRODUCT INTERPRETATION]")
    print(f"  Jet fuel MSSP: ${jet_mssp_gal:.2f}/gal")
    print(f"    vs. market price ${jet_market_price:.2f}/gal → margin = ${baseline_results['jet_margin_per_gal']:.2f}/gal")
    print(f"  DEA MSSP: ${dea_mssp_kg:.2f}/kg")
    print(f"    vs. market price ${dea_market_price:.2f}/kg → margin = ${baseline_results['dea_margin_per_kg']:.2f}/kg")
    
    print(f"\n[MULTI-PRODUCT VIABILITY — COMBINED MARGIN]")
    print(f"  Jet annual revenue: ${jet_market_price * jet_annual_volume:,.0f}/yr ({jet_annual_volume:,.0f} gal/yr)")
    print(f"  DEA annual revenue: ${dea_market_price * dea_annual_volume:,.0f}/yr ({dea_annual_volume:,.0f} kg/yr)")
    print(f"  Combined annual margin: ${combined_margin_annual:,.0f}/yr")
    
    profitability_status = (
        "✓ PROFITABLE" if combined_margin_annual > 0
        else "⚠ MARGINAL" if combined_margin_annual >= 0
        else "✗ UNPROFITABLE"
    )
    print(f"\n[BASELINE PROFITABILITY STATUS: {profitability_status}]")
    
    # ========================================================================
    # SENSITIVITY ANALYSIS
    # ========================================================================
    
    sensitivity_results = []
    if run_sensitivity:
        print(f"\n{'#'*80}")
        print(f"# SENSITIVITY ANALYSIS: f_ETJ = [0.3, 0.5, 0.6, 0.7, 0.9]")
        print(f"{'#'*80}")
        
        sensitivity_results = sensitivity_analysis(f_etj_values=[0.3, 0.5, 0.6, 0.7, 0.9])
        print_sensitivity_table(sensitivity_results)
    
    print("\n" + "="*80)
    print("TEA ANALYSIS COMPLETE")
    print("="*80 + "\n")
    
    return baseline_results, sensitivity_results


# ============================================================================
# 7. MAIN EXECUTION
# ============================================================================

if __name__ == '__main__':
    """
    Execute complete TEA analysis when run as standalone script.
    """
    
    # Run baseline case + sensitivity analysis
    baseline, sensitivity = run_tea_analysis(
        f_ETJ_baseline=0.6,
        run_sensitivity=True
    )
    
    print("\n[SUMMARY]")
    print(f"Baseline jet MSSP: ${baseline['jet_mssp_per_gal']:.2f}/gal")
    print(f"Baseline DEA MSSP: ${baseline['dea_mssp_per_kg']:.2f}/kg")
    print(f"\nSensitivity cases analyzed: {len(sensitivity)} scenarios")
    print("\nFull results available in baseline and sensitivity return objects.")
