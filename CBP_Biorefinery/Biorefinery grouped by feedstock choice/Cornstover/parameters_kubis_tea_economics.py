"""
parameters_kubis_tea_economics.py
==================================
Supplement to parameters.py — Kubis & Lynd (2023) authors' own TEA/DCFROI
cost basis (2019$), extracted directly from their internal calculation
workbook, "TEA_Economics_6.22.23.xlsm" (all sheet/row citations below refer
to that file).

WHY THIS FILE EXISTS
---------------------
parameters.py is the model's generic 2024$ cost basis (EIA/BLS PPI series,
inflated forward from Humbird et al. 2011 / BTR 2023). It is NOT the basis
Kubis & Lynd (2023) used for their own reported numbers. To validate against
Kubis Reference Case / Scenario I-V, the model needs Kubis's own 2019$
prices, not a 2024$ re-derivation. This file is that alternate cost basis —
it does not modify or override parameters.py; callers opt in explicitly by
importing KUBIS_* names from here (the same pattern already used by
cbp_etj_biorefinery_cornstover_kubis.py and
scenario_ii_integration_driver_cornstover.py).

Cost year for this entire file: 2019$ (DCFROI Ref. Case!B44, "Cost Year for
Analysis" = 2019). CEPCI basis: 607.5 (CAPEX!B2, "2019 CEPI"; matches
KUBIS_CEPCI_2019 already defined in scenario_ii_integration_driver_cornstover.py).

SOURCE WORKBOOK SHEETS USED
----------------------------
  OPEX               Feedstock/reagent/utility unit prices; Variable Opex
                      and Fixed Opex build-up tables (Reference Case + S1-S5).
  DCFROI Ref. Case    Discounted cash flow structural assumptions (financing,
                      depreciation, construction schedule, tax, discount rate)
                      and the Reference Case's own solved MESP.
  Revenues            Co-product (fuel pellet / RNG / CO2) selling prices and
                      the per-scenario revenue build-up.
  Labor               NREL 2011 Table 31 fixed labor cost roll-up, 2007$ ->
                      2019$ inflation-adjusted.
  Nitrogen Cost       Basis/citations for CSL, DAP, urea unit prices (cross-
                      checks the OPEX sheet's numbers; not re-transcribed
                      separately here since OPEX already carries the final
                      2019$ figures used in the model).

IMPORTANT — three findings relative to the CURRENT codebase are flagged
inline below with "*** DISCREPANCY ***" comments. These are not silently
auto-applied to any driver script; they are surfaced here with the exact
arithmetic so they can be reviewed and, if agreed, patched into
scenario_ii_integration_driver_cornstover.py / cbp_etj_biorefinery_cornstover_kubis.py.
"""

# ===========================================================================
# SECTION 1 — Cost Basis / Scaling Constants
# ===========================================================================

KUBIS_COST_YEAR = 2019                          # DCFROI Ref. Case!B44
KUBIS_CEPCI_2019 = 607.5                        # CAPEX!B2 "2019 CEPI"
                                                 # (already defined identically in
                                                 # scenario_ii_integration_driver_cornstover.py)

SHORT_TON_TO_KG = 907.18474                     # 1 US short ton = 907.18474 kg (exact)
METRIC_TONNE_TO_KG = 1000.0                     # 1 Mg (metric tonne) = 1000 kg (exact)

# ===========================================================================
# SECTION 2 — Corn Stover Feedstock (OPEX sheet)
# ===========================================================================

KUBIS_CORNSTOVER_MOISTURE = 0.20                # OPEX!B1 "Feedstock moisture"
KUBIS_CORNSTOVER_DRY_MASS_FRACTION = 1.0 - KUBIS_CORNSTOVER_MOISTURE  # = 0.80

# OPEX!B18 "Feed Cost", labeled "$/dry ton", 2019$.  OPEX!B19 independently
# lists 65.096 "$/ton" (2019$) directly below it; 81.37 * 0.80 = 65.096
# exactly, confirming B19 is the same price restated on a WET-ton basis
# (dry-ton price x dry mass fraction), not a second independent quote.
KUBIS_CORNSTOVER_PRICE_USD_PER_DRY_SHORT_TON = 81.37   # OPEX!B18, 2019$

# *** DISCREPANCY (feedstock unit price) ***
# scenario_ii_integration_driver_cornstover.py currently defines:
#     KUBIS_CORNSTOVER_PRICE_USD_PER_KG = 81.37 / 1000.0 = 0.08137 $/kg
# i.e. it treats $81.37 as a $/dry-METRIC-TONNE price applied directly to
# BioSTEAM's wet-basis feed stream (no dry/wet conversion, no short-ton
# conversion). The OPEX sheet's own internal, self-consistent arithmetic
# (row 34 of the Variable Operating Costs table) proves this is wrong on
# BOTH counts:
#     OPEX!D34 "kg/hr"            = 104166.25   (WET/as-received feed rate)
#     OPEX!E34 "Cost $/metric ton"= 65.096       (mislabeled; see below)
#     OPEX!G34 "Cost $/kg"        = 0.07176834
# Reproducing ~0.0718 $/kg from 65.096 requires dividing by the SHORT-ton
# factor, not 1000:  65.096 / 907.18474 = 0.0717561 $/kg, matching G34
# (0.07176834) to within 0.02% (the small residual is consistent with
# floating-point/intermediate-rounding noise inside the workbook's own
# formula chain, not a different conversion factor). Dividing by 1000
# instead gives 0.065096 $/kg, which is off from G34 by ~10% — clearly
# wrong. So OPEX's "$/metric ton" column header is itself a mislabel — the
# underlying number is a $/short-ton figure.
# The correct wet-basis price for the stream BioSTEAM actually prices is:
#     81.37 [$/dry short ton] / 907.18474 [kg/short ton] * 0.80 [dry mass frac]
#   = 0.0717561 $/kg   <-- matches OPEX!G34 (0.07176834) to within 0.02%
# Current code (0.08137 $/kg) is therefore ~13.4% too high
# (0.08137 / 0.0717561 = 1.1339). Since feedstock price is the single
# dominant MESP driver (Spearman rho ~0.80 in prior GSA work), this is a
# real, first-order lever for reducing MESP toward the Kubis target.
KUBIS_CORNSTOVER_PRICE_USD_PER_KG = (
    KUBIS_CORNSTOVER_PRICE_USD_PER_DRY_SHORT_TON
    / SHORT_TON_TO_KG
    * KUBIS_CORNSTOVER_DRY_MASS_FRACTION
)  # = 0.0717561 $/kg wet-basis; cross-checked against OPEX!G34 = 0.07176834 (agrees to 0.02%)

# ===========================================================================
# SECTION 3 — Fermentation Nutrients / Reagents (OPEX sheet, 2019$)
# ===========================================================================
# Basis/citations for these four figures live on the "Nitrogen Cost" sheet;
# the OPEX sheet (rows 20-23) carries the same final 2019$ numbers used in
# the model's Variable Opex table (rows 35-36), so those are what's used here.

KUBIS_CSL_PRICE_USD_PER_KG   = 0.06833440152    # OPEX!B20; basis: Humbird et al. 2011
                                                 # 3.64% g-N/mL, $50/ton (2007$) x 1.23
                                                 # 2007->2019 inflation factor (Nitrogen Cost sheet)
KUBIS_DAP_PRICE_USD_PER_KG   = 0.306355         # OPEX!B21; indexmundi DAP fertilizer,
                                                 # 2019 monthly avg
KUBIS_UREA_PRICE_USD_PER_KG  = 0.245281667      # OPEX!B22; indexmundi urea, 2019 monthly avg
KUBIS_COOLING_TOWER_CHEMICALS_PRICE_USD_PER_KG = 1.67034   # OPEX!B23
KUBIS_MAKEUP_WATER_PRICE_USD_PER_LB = 0.000123  # OPEX!B25, 2019$
KUBIS_MAKEUP_WATER_PRICE_USD_PER_KG = 0.000271215  # OPEX!B25 restated (row37 "Cost $/kg" col)

# *** OBSERVATION (fermentation nitrogen source — not a pricing bug, a
# process-formulation question; NOT auto-fixed here) ***
# OPEX's Variable Operating Costs table (rows 33-42) charges "Urea" (stream
# 'UREA1+UREA2') as a consumed cost line item in EVERY scenario, including
# the Reference Case. "DAP" never appears as a consumed stream anywhere in
# that table — DAP's unit price (row 21) is listed only as a reference
# figure, not tied to a consumption row. This corroborates the Kubis paper
# text (Table 2): the modeled biorefinery's actual fermentation nitrogen
# source is UREA, not DAP, in all scenarios. The user's model currently
# wires R337 (CBP_Modified_Biorefinery.py) to DAP via FE.DAP_storage — a
# genuine process mismatch, separate from any pricing question, and outside
# this file's scope (cbp_reactor.py is a shared file requiring sign-off
# before editing per the two-tier file rule).

# ===========================================================================
# SECTION 4 — Utilities (OPEX sheet, 2019$)
# ===========================================================================

KUBIS_ELECTRICITY_PRICE_2019_USD_PER_KWH = 0.0681   # OPEX!B24, "EIA - 2019 US total average"
                                                     # (matches value already used in
                                                     # cbp_etj_biorefinery_cornstover_kubis.py — no change)

KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_MMBTU = 2.56416  # OPEX!B8, EIA Henry Hub 2019 annual avg
KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG = 0.127214388  # OPEX!B9 (Kubis's own final $/kg figure,
                                                        # derived from Methane HHV 23811 Btu/lb vs
                                                        # NG HHV 22500 Btu/lb, OPEX!B10-B11)
KUBIS_BOILER_EFFICIENCY = 0.97                      # OPEX!B12, "NREL"

# *** MINOR DISCREPANCY (natural gas price) ***
# cbp_etj_biorefinery_cornstover_kubis.py currently hardcodes
# KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG = 0.128328, derived via the
# codebase's generic 0.050128 $/kg-per-($/MMBtu) conversion factor applied
# to a rounded $2.56/MMBtu. That is ~0.87% higher than Kubis's own directly
# stated final figure (0.127214388 $/kg, OPEX!B9) — small, but using their
# own number directly (as captured above) is strictly more accurate than
# re-deriving it.

# ===========================================================================
# SECTION 5 — Co-Products (Revenues sheet, 2019$)
# ===========================================================================

# *** DISCREPANCY (pellet price unit — RESOLVED below with evidence) ***
# Two candidate numbers exist in the workbook:
#   (a) Revenues!D4 "Fuel Pellet Price" = 166  "$/ton"  ("average selling
#       price in US according to EIA"), explicitly re-labeled "$/Mg" over on
#       DCFROI Ref. Case!E33.
#   (b) OPEX!I4 "pellet price" = 180 "$/Mg", inside a small side block
#       (OPEX!G2:J6, headed "pellet production") that also cites an
#       $84.45/dry-ton "NREL 2014" feedstock cost distinct from OPEX!B18's
#       $81.37/dry-ton 2019$ figure used everywhere else in the sheet.
# Reconciliation: reproducing the Reference Case's actual Fuel Pellets
# Revenue figure (Revenues!D28 = $45,140,818.59/yr, off pellet flow
# Revenues!D19 = 32,334.44 kg/hr x 8410 hr/yr) requires the $166 figure
# treated as $/Mg (metric tonne):
#     32,334.44 kg/hr x 8,410 hr/yr / 1000 kg/Mg x $166/Mg = $45,140,818.9/yr
#   (matches D28 to <0.001%). The $180/Mg + $84.45/dry-ton side block never
#   feeds OPEX's own Variable/Fixed Opex totals (rows 32-92) and does not
#   appear anywhere in the Revenues or DCFROI sheets — it looks like a
#   vestigial reference calc from an earlier NREL-2014-basis pellet-economics
#   estimate, not part of the authoritative Kubis (2023) Reference Case.
# CONCLUSION: $166/Mg is the value actually used in Kubis's DCFROI model.
# scenario_ii_integration_driver_cornstover.py currently defines
#     KUBIS_PELLET_PRICE_USD_PER_KG = 166.0 / 907.185 = 0.18298 $/kg
# (treating $166 as a $/short-ton price) — this should instead be:
KUBIS_PELLET_PRICE_USD_PER_KG = 166.0 / METRIC_TONNE_TO_KG   # = 0.166 $/kg
# ...about 9.3% lower than the currently-coded 0.18298 $/kg.

KUBIS_RNG_PRICE_USD_PER_KG = 0.83898            # Revenues!D5; "based on selling RNG as a
                                                 # D3 RIN in 2019" (S3-S5 scenarios only;
                                                 # not used by Reference Case/Scenario I/II)
KUBIS_CO2_PRICE_USD_PER_SHORT_TON = 50.0        # Revenues!D6, "at the biorefinery gate";
                                                 # note whole CCS incentive is $85/ton,
                                                 # split across CCS logistics (S3-S5 only)

# ===========================================================================
# SECTION 6 — DCFROI / TEA Structural Assumptions (DCFROI Ref. Case sheet)
# ===========================================================================
# These describe HOW Kubis discounts cash flows (financing, depreciation,
# construction schedule, tax) — not equipment costs. BioSTEAM already
# computes CAPEX bottom-up from unit sizing; KUBIS_FCI_REFERENCE_CASE_USD
# below is a validation TARGET, not a value to force into the TEA object.

KUBIS_FCI_REFERENCE_CASE_USD = 271806600.10     # DCFROI Ref. Case!B4/B5, "General Plant"
                                                 # Fixed Capital Investment, 2019$, CEPCI 607.5
                                                 # (validation target only — do not hardcode
                                                 # into TEA.FCI; let BioSTEAM sum equipment)

KUBIS_EQUITY_FRACTION = 0.40                    # DCFROI Ref. Case!B11
KUBIS_DEBT_FRACTION   = 0.60                    # DCFROI Ref. Case!B13 (= 1 - equity)
KUBIS_LOAN_INTEREST_RATE = 0.08                 # DCFROI Ref. Case!B14
KUBIS_LOAN_TERM_YEARS = 10                      # DCFROI Ref. Case!B15

KUBIS_WORKING_CAPITAL_FRACTION_OF_FCI = 0.05    # DCFROI Ref. Case!B26

KUBIS_SALVAGE_VALUE_USD = 0.0                   # DCFROI Ref. Case!B28/B29,
                                                 # "Not permitted since 2002" (both General
                                                 # Plant and Steam Plant)

KUBIS_DEPRECIATION_PERIOD_GENERAL_PLANT_YEARS = 7   # DCFROI Ref. Case!B31, "IRS Pub 946"
# NOTE: DCFROI Ref. Case!B32 ("Steam/Electricity System" depreciation
# period) is a blank cell in the source workbook — not captured; do not
# assume a value for it.

KUBIS_CONSTRUCTION_PERIOD_YEARS = 3             # DCFROI Ref. Case!B33
KUBIS_CONSTRUCTION_SPEND_FRACTION_YEAR_MINUS2 = 0.08   # DCFROI Ref. Case!B34
KUBIS_CONSTRUCTION_SPEND_FRACTION_YEAR_MINUS1 = 0.60   # DCFROI Ref. Case!B35
KUBIS_CONSTRUCTION_SPEND_FRACTION_YEAR_0      = 0.32   # DCFROI Ref. Case!B36

KUBIS_STARTUP_TIME_YEARS = 0.25                 # DCFROI Ref. Case!B37
KUBIS_STARTUP_PRODUCTION_FRACTION = 0.50        # DCFROI Ref. Case!B38, EtOH production /
                                                 # feedstock use, % of normal during startup
KUBIS_STARTUP_VARIABLE_COST_FRACTION = 0.75     # DCFROI Ref. Case!B39
KUBIS_STARTUP_FIXED_COST_FRACTION = 1.00        # DCFROI Ref. Case!B40

KUBIS_DISCOUNT_RATE_IRR = 0.10                  # DCFROI Ref. Case!B41,
                                                 # "Discount Rate (Internal Rate of Return)"
KUBIS_INCOME_TAX_RATE = 0.21                    # DCFROI Ref. Case!B42

# Validation targets (Kubis's own solved outputs, Reference Case)
KUBIS_REFERENCE_CASE_MESP_USD_PER_GAL = 1.4284884931339548  # DCFROI Ref. Case!B45 /
                                                              # Revenues!D10, "Manipulated Value"
KUBIS_REFERENCE_CASE_ETHANOL_PRODUCTION_MMGAL_YR = 60.02672297297363  # DCFROI Ref. Case!B43

# Confirmed consistent with parameters.py — no change needed, listed here only
# for cross-reference against this workbook's own copies of the same figures:
#   OPERATING_HOURS (parameters.py)   == 8410       hr/yr   (OPEX!B4)
#   ETHANOL_DENSITY_KGL (parameters.py) == 0.789     kg/L    (OPEX!B7)

# ===========================================================================
# SECTION 7 — Fixed O&M Labor (Labor sheet; NREL 2011 Table 31 basis)
# ===========================================================================

KUBIS_LABOR_COST_2007_USD_PER_YR = 2479582.0    # Labor!D18, "sum"; NREL 2011 Table 31
                                                 # Fixed Operation Cost roll-up (2007$)
KUBIS_LABOR_INFLATION_2007_TO_2019 = 1.23       # Labor!B22, usinflationcalculator.com
KUBIS_LABOR_COST_2019_USD_PER_YR = 3049885.86   # Labor!D25, "2019 wt. sum"
                                                 # (= 2479582 * 1.23, and matches the value
                                                 # actually used in OPEX!D77 "Labor")

# Fixed Opex build-up formula (OPEX rows 75-77), for reference:
KUBIS_LABOR_OVERHEAD_FRACTION_OF_LABOR = 0.90        # OPEX!E76, "90% of Labor"
KUBIS_MAINTENANCE_FRACTION_OF_ISBL = 0.03            # OPEX!F76, "3% of ISBL"
KUBIS_PROPERTY_INSURANCE_TAX_FRACTION_OF_FCI = 0.007 # OPEX!G76, "0.7% of FCI"
