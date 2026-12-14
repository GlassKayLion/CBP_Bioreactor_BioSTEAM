"""
parameters.py
=============
Centralized parameter definitions for the integrated CBP + ETJ biorefinery
TEA/GSA analysis.

AUTO-GENERATED — do not edit values without updating the corresponding
source documentation.  The Python variables here are authoritative.
Hafi Parameters.xlsx is loaded at the bottom for cross-reference only
and does NOT override any hardcoded values.

Source files that import from this module
-----------------------------------------
  cbp_reactor_hafi.py
      Disc mill unit, CBP reactor class, fermentation/solubilization reactions.
  cbp_etj_biorefinery_cornstover_IA_past3_hafi.py
      Integrated CBP + ETJ biorefinery build function, inflation adjustments,
      ETJ catalyst/stream prices, pasteurization unit parameters.
  gsa_saf_hafi.py
      GSA/Monte Carlo uncertainty analysis using BioSTEAM Model/Metric pattern.

References
----------
[1]  Lynd, L. R. et al. Cellulosic ethanol: status and innovation.
     Current Opinion in Biotechnology 45, 202-211 (2017).
[2]  Humbird, D. et al. Process Design and Economics for Biochemical
     Conversion of Lignocellulosic Biomass to Ethanol. NREL/TP-5100-47764
     (2011). doi:10.2172/1013269.
[3]  Cortes-Pena, Y. et al. BioSTEAM: ACS Sustainable Chem. Eng. 8,
     3302-3310 (2020). doi:10.1021/acssuschemeng.9b07040
[4]  Ramirez et al. Industrial Crops and Products 27, 91-97 (2008).
[5]  Hideno et al. Bioresource Technology 100, 2706-2711 (2009).
[6]  U.S. Bureau of Labor Statistics. WPU0613: PPI Basic Inorganic Chemicals.
[7]  U.S. Bureau of Labor Statistics. PCU325193325193: PPI Ethyl Alcohol Mfg.
[8]  U.S. Bureau of Labor Statistics. WPU012202: PPI Farm Products Corn.
     Not seasonally adjusted, Index 1982=100. Annual averages below are the
     mean of the 12 monthly values, retrieved via FRED,
     https://fred.stlouisfed.org/data/WPU012202 (verified 2026-11-17).
[9]  EIA Electric Power Monthly, Table 5.3 Average Price to Ultimate Customers.
[10] EIA Henry Hub Natural Gas Spot Price.
[12] Langholtz, M. 2023 Billion-Ton Report. ORNL (2024).
     doi:10.23720/BT2023/2316165
"""

# ===========================================================================
# SECTION 1 — Physical Constants and Unit Conversions
# ===========================================================================

# Ethanol physical properties
ETHANOL_DENSITY_KGL   = 0.789            # kg/L; pure ethanol at 20 C
ETHANOL_DENSITY_KGM3  = 789.0            # kg/m3; pure ethanol at 20 C (= KGL * 1000)
ETHANOL_DENSITY_KGGAL = 2.98668          # kg/gal at 20 C (pure ethanol)

LITER_PER_GALLON = 3.78541               # L/gal; exact US liquid gallon
GAL_PER_M3       = 1000.0 / LITER_PER_GALLON  # US gallons per cubic metre ~= 264.172

# SAF (ATJ-SPK) physical properties
# ASTM D7566 Annex A5 ATJ-SPK density midpoint: 0.755 kg/L
SAF_DENSITY_KGL   = 0.755                # kg/L; ASTM D7566 Annex A5 midpoint
SAF_DENSITY_KGGAL = SAF_DENSITY_KGL * LITER_PER_GALLON  # kg/gal ~= 2.858

# Energy unit conversion
MJ_TO_KW = 0.277777778                   # kW per (MJ/hr); exact: 1 MJ = 3600 kJ, 1 hr

# ===========================================================================
# SECTION 2 — Plant Operations
# ===========================================================================

# Hafi Parameters.xlsx: "Operating days"
#   System: Overall | Distribution: Uniform | Baseline: 330 days/yr
#   Low: 297 days/yr | High: 363 days/yr | Ref: NLR report
#   Note: OPERATING_HOURS = 8,410 hr/yr (Lynd basis) is the primary variable
#   used throughout scripts.  OPERATING_DAYS is retained for documentation.
OPERATING_DAYS  = 330                    # days/yr; Hafi baseline (Uniform, 297-363)
OPERATING_HOURS = 8410                   # hr/yr; Lynd et al.[1] Table S.1 (authoritative)

# ===========================================================================
# SECTION 3 — TEA Economic Basis
# ===========================================================================

CEPCI = 800                              # Chemical Engineering Plant Cost Index, 2024 annual avg

# Electricity price
# Hafi Parameters.xlsx: "Electricity cost"
#   System: Overall | Distribution: Triangle | Baseline: 0.0826 USD/kWh
#   Low: 0.0641 USD/kWh | High: 0.1798 USD/kWh
#   Ref: EIA Table 5.3 industrial prices (Mar 2025 US avg for Hafi baseline)
#   Note: script uses 0.0813 USD/kWh (2024 annual avg per EIA Table 5.3) [9].
#   Authoritative value: 0.0813 (2024 annual avg).
ELECTRICITY_PRICE = 0.0813               # USD/kWh; EIA Table 5.3, 2024 annual avg [9]

# Natural gas price
NATURAL_GAS_PRICE = 0.1099               # USD/kg; MHHNGSP 2024 avg $2.1933/MMBtu [10]
                                          # conversion: 0.050128 kg^-1 per ($/MMBtu)^-1

# ===========================================================================
# SECTION 4 — Feedstock Price (Cornstover)
# ===========================================================================
# BTR 2023: $70/dry short ton (2022$), inflated to 2024$ via WPU012202 (Corn PPI).
# Hafi Parameters.xlsx: "Poplar feedstock" baseline 70 USD/dry t (different feedstock).

CORNSTOVER_PRICE_BTR_DRY_TON = 70        # USD/dry short ton, 2022$; BTR [12]
CORNSTOVER_BTR_TONS_PER_KG   = 907.15    # kg/short ton (1 US short ton = 907.185 kg)
WPU012202_2024 = 170.3730                # PPI Farm Products Corn, 2024 annual avg (mean of 12 NSA monthly values; verified 2026-11-17) [8]
WPU012202_2022 = 289.6091                # PPI Farm Products Corn, 2022 annual avg (mean of 12 NSA monthly values; verified 2026-11-17) [8]

POPLAR_PRICE_BTR_DRY_TON = 70        # USD/dry short ton, 2022$; BTR [12]
POPLAR_BTR_TONS_PER_KG   = 907.15    # kg/short ton (1 US short ton = 907.185 kg)
WPU0812_2024 = 263.337                # PPI WPU0812, 2024 annual avg
WPU0812_2022 = 289.664               # PPI WPU0812, 2022 annual avg

SWITCHGRASS_PRICE_BTR_DRY_TON = 70        # USD/dry short ton, 2022$; BTR [12]
SWITCHGRASS_BTR_TONS_PER_KG   = 907.15    # kg/short ton (1 US short ton = 907.185 kg)
WPU01_2024 = 222.757                # PPI WPU01, 2024 annual avg /250.700
WPU01_2022 = 250.700              # PPI WPU01, 2022 annual avg

# ===========================================================================
# SECTION 5 — Ethanol Co-Product Price
# ===========================================================================
# $2.15/gal (2007$) inflated to 2024$ via PCU325193325193 (PPI Ethyl Alcohol Mfg).
# Authoritative 2024$ basis: ~$2.777/gal (~$0.9297/kg).

ETHANOL_COPRODUCT_PRICE_2007_GAL = 2.15  # USD/gal, 2007 Humbird basis [2]
PCU325193325193_2024 = 191.877           # PPI Ethyl Alcohol Mfg, 2024 annual avg [7]
PCU325193325193_2007 = 148.575           # PPI Ethyl Alcohol Mfg, 2007 annual avg [7]

# ===========================================================================
# SECTION 6 — Feedstock Flow and Scale Parameters
# ===========================================================================

# Baseline cornstover feed rate
FEEDSTOCK_TOTAL_FLOW = 104229.16         # kg/hr; Lynd et al.[1] Table S.1

# Scale analysis ranges (in tenths: 10 = 1x baseline)
SCALE_RANGES = [5, 7, 10, 15, 20]       # -> 0.5x, 0.7x, 1.0x, 1.5x, 2.0x baseline
SCALE_LABELS = [
    'scale_050pct',                       # 0.5x baseline throughput
    'scale_070pct',                       # 0.7x baseline throughput
    'scale_100pct',                       # 1.0x baseline (original single-scale result)
    'scale_150pct',                       # 1.5x baseline throughput
    'scale_200pct',                       # 2.0x baseline throughput
]

# ===========================================================================
# SECTION 7 — CBP Reactor Design Parameters
# ===========================================================================

CBP_V_WF  = 0.80                         # working volume fraction; BioSTEAM default [2]
CBP_DAYS  = 6                            # batch residence time [days]; Lynd et al.[1] Table S.2
CBP_TAU_0 = 4                            # cleaning and unloading time [hr]; Humbird [2] Table 9
CBP_VOL   = 757                          # max vessel volume [m3] (~200,000 gal); [2] Appendix A
CBP_TEMP_C = 55                          # operating temperature [C]; Kubis & Lynd 2023 (TEA_Mastersheet
                                         # Fermentation Table E5; Aspen FERMCSL 55 C). CHANGED 2026-12-14 from 60 (Balch et al. 2017)
CBP_TEMP_K = CBP_TEMP_C + 273.15         # operating temperature [K]

# ===========================================================================
# SECTION 8 — Disc Mill Cost Correlation Parameters
# ===========================================================================
# Lynd et al.[1] Table S.2 (citing Ramirez et al.[4] and Hideno et al.[5]).

DISC_MILL_SCALE       = 105820           # reference throughput [kg/hr]: corn as received; Ramirez [4] p. 91
DISC_MILL_COST        = 4700000          # reference INSTALLED cost [$]; Ramirez [4] Table 3, p. 95
DISC_MILL_CE          = 525.4            # reference CEPCI (2007; Ramirez [4] p. 95). CHANGED 2026-12-14 from 575.4
DISC_MILL_N           = 0.6              # six-tenths rule; Seider et al. 2016. CHANGED 2026-12-14 from 0.63
DISC_MILL_BM          = 1.0              # cost is already installed (Ramirez [4] p. 95). CHANGED 2026-12-14 from 1.56
DISC_MILL_KW_SPECIFIC = 0.5              # specific power [MJ/kg]; [1,5]
DISC_MILL_DENSITY     = 1222             # approximate slurry density [kg/m3]; kg/hr -> m3/hr
DISC_MILL_LIFETIME    = 30               # equipment lifetime [years]

# ===========================================================================
# SECTION 9 — Pasteurization Unit Design Parameters
# ===========================================================================
# Kubis et al. (2023) Appendix B: 105 C, 30 min residence, slurry-side.

T_PAST_C   = 105.0                       # C; pasteurization temperature
P_PAST_ATM = 1.2                         # atm; suppress flash at 105 C
TAU_PER_TANK = 0.25                      # hr; 30 min total residence / 2 tanks

# ===========================================================================
# SECTION 10 — Solubilization Reaction Conversions
# ===========================================================================
# Primary conversions: Lynd et al.[1] Table S.2
# Minor degradation products: Humbird et al.[2] Table 20 / Cortes-Pena et al.[3]

# Glucan reactions
X_GLUCAN_GLUCOSE   = 0.88                # Glucan -> Glucose; [1] Table S.2
X_GLUCAN_OLIGOMER  = 0.0030              # Glucan -> GlucoseOligomer; [2] Table 20
X_GLUCAN_HMF       = 0.0030              # Glucan -> HMF; [2] Table 20

# Galactan reactions
X_GALACTAN_OLIGOMER = 0.0240             # Galactan -> GalactoseOligomer; [2]
X_GALACTAN_HMF      = 0.0030             # Galactan -> HMF; [2]

# Mannan reactions
X_MANNAN_OLIGOMER  = 0.0030              # Mannan -> MannoseOligomer; [2]
X_MANNAN_HMF       = 0.0030              # Mannan -> HMF; [2]

# Sucrose reaction
X_SUCROSE_HMF      = 1.0000              # Sucrose -> HMF + Glucose; [2]

# Xylan reactions
X_XYLAN_XYLOSE     = 0.8800              # Xylan -> Xylose; [1] Table S.2
X_XYLAN_OLIGOMER   = 0.0240              # Xylan -> XyloseOligomer; [2]
X_XYLAN_FURFURAL   = 0.0500              # Xylan -> Furfural; [2]

# Arabinan reactions
X_ARABINAN_ARABINOSE = 0.8800            # Arabinan -> Arabinose; [1] Table S.2
X_ARABINAN_OLIGOMER  = 0.0240            # Arabinan -> ArabinoseOligomer; [2]
X_ARABINAN_FURFURAL  = 0.0050            # Arabinan -> Furfural; [2]

# Other solubilization reactions
X_ACETATE_ACETICACID = 1.0000            # Acetate -> AceticAcid; [2]
X_LIGNIN_SOLUBLE     = 0.0500            # Lignin -> SolubleLignin; [2]

# ===========================================================================
# SECTION 11 — Contamination Loss Reaction Conversions
# ===========================================================================
# 3% loss applied to all C5/C6 sugars.
# Adapted from Humbird et al.[2] Table 20 / Cortes-Pena et al.[3].

LOSS_X_GLUCOSE   = 0.0300               # Glucose -> LacticAcid; [2,3]
LOSS_X_XYLOSE    = 0.0300               # Xylose -> LacticAcid; [2,3]
LOSS_X_ARABINOSE = 0.0300               # Arabinose -> LacticAcid; [2,3]
LOSS_X_GALACTOSE = 0.0300               # Galactose -> LacticAcid; [2,3]
LOSS_X_MANNOSE   = 0.0300               # Mannose -> LacticAcid; [2,3]

# ===========================================================================
# SECTION 12 — Fermentation Reaction Conversions
# ===========================================================================
# Primary conversions: Lynd et al.[1] Table S.2
# Byproduct reactions: Humbird et al.[2] / Cortes-Pena et al.[3]

# Glucose fermentation
X_GLUCOSE_ETHANOL   = 0.882             # Glucose -> Ethanol; [1] Table S.2 (optimistic)
X_GLUCOSE_BIOMASS   = 0.0200            # Glucose -> Biomass; Z. mobilis placeholder [2] Table 14
X_GLUCOSE_GLYCEROL  = 0.0040            # Glucose -> Glycerol; [2,3]
X_GLUCOSE_SUCCINATE = 0.0060            # Glucose -> SuccinicAcid; [2,3]

# Xylose fermentation
X_XYLOSE_ETHANOL    = 0.8500            # Xylose -> Ethanol; [1] Table S.2
X_XYLOSE_BIOMASS    = 0.0190            # Xylose -> Biomass; Z. mobilis placeholder [2] Table 14
X_XYLOSE_GLYCEROL   = 0.0030            # Xylose -> Glycerol; [2,3]
X_XYLOSE_XYLITOL    = 0.0460            # Xylose -> Xylitol; [2,3]
X_XYLOSE_SUCCINATE  = 0.0090            # Xylose -> SuccinicAcid; [2,3]

# ===========================================================================
# SECTION 13 — Nutrient Stoichiometric Coefficients
# ===========================================================================
# CSL decomposition pseudo-components (weight fractions).
# Basis: Humbird et al.[2] Appendix D / Cortes-Pena et al.[3].

CSL_H2O     = 0.50                      # water fraction in CSL
CSL_LACTIC  = 0.25                      # lactic acid fraction in CSL
CSL_PROTEIN = 0.25                      # protein fraction in CSL
CSL_CONV    = 1.00                      # CSL decomposition reaction conversion; [3] uses 1.0000
                                        # (biorefineries cellulosic/units.py:470). CHANGED 2026-12-08
                                        # (Kay Glass) from 0.50, which left half the CSL undecomposed.

# Growth reaction co-consumption: CSL and DAP per mol sugar consumed.
# Z. mobilis stoichiometry placeholder; Humbird et al.[2] Table 14.
CSL_COEFF_GLU = 0.047                   # mol CSL per mol Glucose for biomass growth
DAP_COEFF_GLU = 0.018                   # mol DAP per mol Glucose for biomass growth
CSL_COEFF_XYL = 0.039                   # mol CSL per mol Xylose for biomass growth
DAP_COEFF_XYL = 0.015                   # mol DAP per mol Xylose for biomass growth

# ===========================================================================
# SECTION 14 — Inflation Adjustment Multipliers (CBP streams, 2007 -> 2024)
# ===========================================================================
# Build_Flowsheet() applies a blanket WPU0613 (Basic Inorganic Chemicals)
# 2007->2024 factor of 1.8589 to all NREL template streams.  These multipliers
# correct individual streams to their own commodity-specific 2007->2024 PPI levels.
# Multiplier = (specific_2024_avg / specific_2007_avg) / 1.8589

DAP_INFL        = 1.0011  # PCU325312325312 Phosphatic Fertilizer Mfg; (479.0415/257.4250)/1.8589
CSL_INFL        = 0.6480  # WPU012202 Farm Products Corn; (170.3730/141.4417)/1.8589
                          # 170.3730 = 2024 avg, 141.4417 = 2007 avg; both verified against FRED 2026-11-17 [8]
NAOH_INFL       = 0.8632  # PCU3251803251804 Sodium Hydroxide; (432.2050/269.3667)/1.8589
DENATURANT_INFL = 0.5745  # WPU0571 Gasoline; (237.0268/221.9333)/1.8589

# ===========================================================================
# SECTION 15 — ETJ System Stream Prices (2024$, inflation-adjusted from 2022$)
# ===========================================================================

# Hydrogen input price
# Hafi Parameters.xlsx: "Hydrogen cost"
#   System: RCF, HDO, ETJ | Distribution: Uniform
#   Baseline: 3.7 USD/kg | Low: 2.74 USD/kg | High: 11.53 USD/kg
#   Ref: ATJ manuscript S13 and S14 (H2 ATR + compression + transport)
#   Note: Hafi baseline 3.7 USD/kg (delivered H2 ATR route); script uses 9.553
#   (ATR + compression + transport, 2022->2024 WPU06790309 ratio 94.5493/83.7323=1.1292).
#   Authoritative value: 9.553 USD/kg (2024$, ATR full value chain).
HYDROGEN_IN_PRICE = 9.553               # USD/kg; $8.46 x WPU06790309 ratio 1.1292

# Renewable naphtha co-product price
# Hafi Parameters.xlsx: "Renewable naphtha price"
#   System: Overall | Distribution: Uniform
#   Baseline: 0.57 USD/kg | Low: 0.505 USD/kg | High: 0.77 USD/kg
#   Ref: BASF price trends (2025 avg baseline; 2019 avg low; 2022 avg high)
#   Note: Hafi baseline 0.57 USD/kg (2025 avg); script uses 0.6049 USD/kg
#   (BASF naphtha 2022->2024 ratio 656/770=0.8519 applied to 2022 base $0.71).
#   Authoritative value: 0.6049 USD/kg (2024$).
RN_PRICE = 0.6049                       # USD/kg; $0.71 x BASF naphtha ratio 0.8519

# Renewable diesel co-product price
# Hafi Parameters.xlsx: "Renewable diesel price"
#   System: Overall | Distribution: Uniform
#   Baseline: 1.28 USD/kg | Low: 0.63 USD/kg | High: 1.48 USD/kg
#   Ref: Alternative Fuel Price report
#   Note: script uses 1.2725 USD/kg (DDFUELUSGULF spot 2024/2022 ratio 0.6740).
RD_PRICE = 1.2725                       # USD/kg; $1.888 x DDFUELUSGULF ratio 0.6740

# ETJ catalyst prices (2022->2024 adjusted via WPU061 / WPU102)

# Dehydration catalyst price (R201)
# Hafi Parameters.xlsx: "Dehydration catalyst price"
#   System: ETJ | Distribution: Uniform
#   Baseline: 36.8 USD/kg | Low: 18.4 USD/kg | High: 55.2 USD/kg
#   Note: Hafi baseline 36.8 USD/kg; script uses 31.40 USD/kg
#   (WPU061 Industrial Chemicals 2024/2022 ratio 301.6849/353.6253=0.8530).
#   Authoritative value: 31.40 USD/kg (2024$).
R201_CATALYST_PRICE = 31.40             # USD/kg; $36.81 x WPU061 ratio 0.8530

# Oligomerization catalyst price (R202)
# Hafi Parameters.xlsx: "Oligomerization catalyst price"
#   System: ETJ | Distribution: Uniform
#   Baseline: 133.8 USD/kg | Low: 66.9 USD/kg | High: 200.7 USD/kg
#   Note: Hafi baseline 133.8 USD/kg; script uses 158.20 USD/kg
#   (WPU102 Nonferrous Metals 2024/2022 ratio 342.3177/342.7577=0.9987 applied
#   to 2022 base $158.4).  Authoritative value: 158.20 USD/kg (2024$).
R202_CATALYST_PRICE = 158.20            # USD/kg; $158.4 x WPU102 ratio 0.9987

# Hydrogenation catalyst price (R203)
# Hafi Parameters.xlsx: "Hydrogenation catalyst price"
#   System: ETJ | Distribution: Uniform
#   Baseline: 53.17 USD/kg | Low: 26.585 USD/kg | High: 79.755 USD/kg
#   Note: script uses 59.04 USD/kg
#   (WPU102 Nonferrous Metals 2024/2022 ratio 342.3177/342.7577=0.9987).
#   Authoritative value: 59.04 USD/kg (2024$).
R203_CATALYST_PRICE = 59.04             # USD/kg; $59.12 x WPU102 ratio 0.9987

# ===========================================================================
# SECTION 16 — GSA / Uncertainty Analysis Parameters
# ===========================================================================

# Ethanol co-product selling price bounds [USD/gal]
ETHANOL_PRICE_BASELINE_GAL = 2.777      # USD/gal; $2.15/gal (2007$) inflated to 2024$
ETHANOL_PRICE_LB_GAL       = 1.50       # USD/gal; D3 RIN support fully collapses
ETHANOL_PRICE_UB_GAL       = 5.277      # USD/gal; Humbird baseline + full 2025 D3 RIN

# Hydrogen input price bounds (Hafi Parameters.xlsx — Uniform distribution)
# Ref: ATJ manuscript S13 and S14 (H2 ATR + compression + transport)
# Baseline 3.7 USD/kg (Hafi); script baseline 9.553 USD/kg (ATR full value chain, 2024$)
# Both baselines fall within [LB, UB]; Uniform used per Hafi note on ETJ parameters.
H2_IN_PRICE_LB = 2.74                   # USD/kg; low: ATR route, minimum cost scenario
H2_IN_PRICE_UB = 11.53                  # USD/kg; high: gasification + CCS + transport

# Renewable naphtha price bounds (Hafi Parameters.xlsx — Uniform distribution)
# Ref: BASF price trends (2025 avg baseline, 2019 avg low, 2022 avg high)
RN_PRICE_LB = 0.505                     # USD/kg; 2019 average (BASF)
RN_PRICE_UB = 0.770                     # USD/kg; 2022 average (BASF)

# Renewable diesel price bounds (Hafi Parameters.xlsx — Uniform distribution)
# Ref: Alternative Fuel Price report
RD_PRICE_LB = 0.63                      # USD/kg
RD_PRICE_UB = 1.48                      # USD/kg

# Ethanol split fraction bounds for GSA parameter
# Below SPLIT_LB, ETJ feed is negligible; above SPLIT_UB, ethanol revenue collapses.
SPLIT_LB = 0.10                         # hard lower bound on fraction to ETJ
SPLIT_UB = 0.90                         # hard upper bound on fraction to ETJ

# Morris OAT screening configuration
MORRIS_NUM_LEVELS     = 6               # grid levels; > default 4 for better nonlinear coverage
MORRIS_SPLIT_CLAMP_LO = 0.10            # clamp split_fraction lower bound in Morris
MORRIS_SPLIT_CLAMP_HI = 0.95            # clamp split_fraction upper bound in Morris

# LHS Monte Carlo sample count
LHS_N_SAMPLES = 2000                    # default Latin Hypercube sample count

# General uncertainty bound multipliers (±10%); applied to reaction conversions,
# stream prices, feedstock price, and feedstock throughput.
UNCERTAINTY_LB_MULT = 0.9              # lower bound multiplier (-10%)
UNCERTAINTY_UB_MULT = 1.1              # upper bound multiplier (+10%)

# Equipment cost uncertainty factors (AACE Class 4; Humbird et al. 2011)
EQUIP_COST_DEFAULT_FACTOR = 0.25        # ±factor in _widen_equipment_costs
EQUIP_COST_WIDEN_FACTOR   = 0.10        # ±factor used at call site in Construct_Model_At_Scales_SAF

# ===========================================================================
# SECTION 17 — Hafi Parameters.xlsx Cross-Reference Loader (documentation only)
# ===========================================================================
# Reads Hafi Parameters.xlsx using openpyxl and prints a confirmation that the
# file was found and all parameter rows were loaded.  Does NOT override any of
# the hardcoded module-level variables above.  The Python variables are the
# single authoritative source of truth.
# ---------------------------------------------------------------------------

def _load_hafi_parameters_for_reference():
    """
    Read Hafi Parameters.xlsx from the nearest ancestor directory that
    contains it and return a dict keyed by parameter name.

    Returns
    -------
    dict
        Keys are parameter name strings from column A of the spreadsheet.
        Values are dicts with keys: units, system, distribution, baseline,
        low, high.  An empty dict is returned on any failure.
    """
    from pathlib import Path
    try:
        import openpyxl
    except ImportError:
        print("  [parameters.py] openpyxl not installed; Hafi Parameters load skipped.")
        return {}

    _here = Path(__file__).resolve().parent
    search = _here
    xlsx_path = None
    for _ in range(8):
        candidate = search / 'Hafi Parameters.xlsx'
        if candidate.exists():
            xlsx_path = candidate
            break
        if search.parent == search:
            break
        search = search.parent

    if xlsx_path is None:
        print("  [parameters.py] Hafi Parameters.xlsx not found in ancestor directories.")
        return {}

    wb = openpyxl.load_workbook(str(xlsx_path), data_only=True)
    ws = wb.active

    hafi_params = {}
    header_found = False
    for row in ws.iter_rows(values_only=True):
        if not any(v is not None for v in row):
            continue
        if not header_found:
            if row[0] == 'Parameter':
                header_found = True
            continue
        # Columns: Parameter, Units, System, Distribution, Baseline, Low, High, (blank), Reference, Notes
        if len(row) < 7:
            continue
        name, units, system, dist, baseline, low, high = (row[i] for i in range(7))
        if name and isinstance(name, str) and not name.startswith('*'):
            hafi_params[name] = {
                'units'       : units,
                'system'      : system,
                'distribution': dist,
                'baseline'    : baseline,
                'low'         : low,
                'high'        : high,
            }

    n = len(hafi_params)
    print(f"  [parameters.py] Hafi Parameters.xlsx loaded: {n} parameters confirmed "
          f"from {xlsx_path.name}")
    print(f"  [parameters.py] NOTE: Hafi spreadsheet values are for reference/documentation "
          f"only. Python module variables above are authoritative.")
    return hafi_params


# Execute at import time so missing-file warnings surface early.
# Assign to a module-level private variable for optional inspection.
_HAFI_PARAMS_REF = _load_hafi_parameters_for_reference()
