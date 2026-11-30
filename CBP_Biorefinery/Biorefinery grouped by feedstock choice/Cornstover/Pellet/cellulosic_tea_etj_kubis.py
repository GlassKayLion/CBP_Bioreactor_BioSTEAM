"""
cellulosic_tea_etj_kubis.py
============================
Kubis-corrected variant of ``atj_saf.atj_bst.cellulosic_tea_etj``'s
``create_cellulosic_ethanol_tea`` factory.

WHY THIS FILE EXISTS -- DO NOT EDIT cellulosic_tea_etj.py
-----------------------------------------------------------------------------
``atj_saf/atj_bst/cellulosic_tea_etj.py`` is SHARED across feedstocks --
``cbp_etj_biorefinery_poplar.py`` imports the exact same
``create_cellulosic_ethanol_tea`` function this corn stover Kubis validation
uses. Editing that file to fix a corn-stover-Kubis-specific assumption would
silently change poplar's TEA too. Per Kay's explicit instruction (2026-08-22):
keep the Kubis-basis corrections in a new, separate file instead, and point
only the corn stover Kubis-basis scripts at it.

This module does NOT redefine ``CellulosicEthanolTEA`` (the underlying cost-
accounting class with all its DPI/FCI/FOC logic) -- it imports that class
unchanged from ``cellulosic_tea_etj.py`` and only overrides the *default
kwarg values* passed to it, via a new factory function,
``create_cellulosic_ethanol_tea_kubis``. Everything else about how a TEA
object is built (capex_table/foc_table helpers, the OSBL/BoilerTurbogenerator
auto-detection logic) is reused verbatim.

VERIFICATION SOURCE (2026-08-22): every value below was checked directly
against TEA_Economics_6.22.23.xlsm (Kubis & Lynd's own internal TEA
workbook) -- see parameters_kubis_tea_economics.py Section 6 for the fuller
writeup and cross-checks. Full comparison against
``cellulosic_tea_etj.create_cellulosic_ethanol_tea``'s existing defaults:

  MATCH (unchanged, already correct -- copied through as-is):
    IRR=0.10, depreciation='MACRS7', income_tax=0.21,
    construction_schedule=(0.08,0.60,0.32), startup_months=3,
    startup_FOCfrac=1, startup_salesfrac=0.5, startup_VOCfrac=0.75,
    WC_over_FCI=0.05, finance_interest=0.08, finance_years=10,
    finance_fraction=0.6, labor_burden=0.90, property_insurance=0.007,
    maintenance=0.03, warehouse=0.04, site_development=0.09,
    additional_piping=0.045, proratable_costs=0.10, field_expenses=0.10,
    construction=0.20, contingency=0.10, other_indirect_costs=0.10.
    (The full CAPEX chain built from these reproduces Kubis's own
    Reference Case FCI, $271,806,600.10 (TCI!B42), exactly.)
    duration=(2023, 2053): 30-year plant life, CONFIRMED (2026-11-16).
      Kubis & Lynd (2023) state it in the paper text ("a 10% discount rate
      over a 30-year project lifetime"); it is not stated in the TEA
      workbook. Humbird et al. (2011) Table 33 also gives "Plant life
      30 years". The 2023 start year only sets the cash-flow array length
      in bst.TEA (not an escalation driver), so it does not need to match
      Kubis's 2019 cost year.

  CORRECTED here (see each kwarg below for the citation):
    operating_days: 330 -> 350.4167 (8410 hr/yr / 24)
    labor_cost: 2.5e6 -> 3049885.86 (Kubis's own 2019$ labor rollup)

  LEFT UNCHANGED, UNCONFIRMED (not verifiable from the workbook, not flagged
  as wrong -- do not "fix" these without new evidence):
    steam_power_depreciation='MACRS20': Kubis's DCFROI Ref. Case!B32
      ("Steam/Electricity System" depreciation period) is a BLANK cell in
      the source workbook -- cannot be verified either way.
"""
import biosteam as bst
import thermosteam as tmo

# Reuses the existing, unmodified cost-accounting class -- assumes the
# importing module (cbp_etj_biorefinery_cornstover_kubis.py) has already run
# its own sys.path bootstrap so that `atj_saf.atj_bst.cellulosic_tea_etj` is
# importable by the time this file is imported (this file is only ever
# imported as a sibling of that module, after its bootstrap block executes).
from atj_saf.atj_bst.cellulosic_tea_etj import CellulosicEthanolTEA

__all__ = ('create_cellulosic_ethanol_tea_kubis',)

# ---------------------------------------------------------------------------
# Corrected assumptions (see module docstring for the full comparison table)
# ---------------------------------------------------------------------------

# Kubis states 8,410 hr/yr uptime ("96% annual"; TEA_Economics_6.22.23.xlsm
# OPEX!B4, Revenues!D2) -- NOT the generic Hafi-basis 330 days/yr that
# cellulosic_tea_etj.py's operating_days default silently carries. This also
# matches parameters.py's own stated intent (OPERATING_HOURS=8410 documented
# there as "the primary variable... authoritative"; OPERATING_DAYS=330 is
# explicitly marked "retained for documentation" only, not for live use).
KUBIS_OPERATING_DAYS = 8410 / 24  # = 350.41666... days/yr

# Kubis's own NREL-2011-Table-31 labor rollup, inflated 2007$ -> 2019$ via
# the 1.23 factor stated on the Labor sheet: 2,479,582 * 1.23 = 3,049,885.86
# (TEA_Economics_6.22.23.xlsm, Labor!D25, "2019 wt. sum" -- this exact figure
# is also what feeds OPEX!D77's "Labor" fixed-cost line). The stock
# cellulosic_tea_etj.py default (2.5e6) is a generic, un-inflated round
# number, ~18.0% below this.
KUBIS_LABOR_COST_USD_PER_YR = 3049885.86  # 2019$


def create_cellulosic_ethanol_tea_kubis(sys, OSBL_units=None, cls=None):
    """
    Same as ``atj_saf.atj_bst.cellulosic_tea_etj.create_cellulosic_ethanol_tea``,
    with ``operating_days`` and ``labor_cost`` corrected to Kubis et al.
    (2023)'s own stated/derived 2019$ values. See module docstring for the
    full verification table and citations.
    """
    if OSBL_units is None: OSBL_units = bst.get_OSBL(sys.cost_units)
    try:
        BT = tmo.utils.get_instance(OSBL_units, (bst.BoilerTurbogenerator, bst.Boiler))
    except Exception:
        BT = None
    if cls is None: cls = CellulosicEthanolTEA
    tea = cls(
        system=sys,
        IRR=0.10,
        duration=(2023, 2053),                 # 30-yr plant life: Kubis & Lynd 2023 text; Humbird 2011 Table 33
        depreciation='MACRS7',                 # matches Kubis DCFROI Ref. Case!B31 (IRS Pub 946, 7yr)
        income_tax=0.21,                       # matches Kubis DCFROI Ref. Case!B42
        operating_days=KUBIS_OPERATING_DAYS,   # CORRECTED: was 330; see constant above
        lang_factor=None,
        construction_schedule=(0.08, 0.60, 0.32),  # matches Kubis DCFROI Ref. Case!B34-36
        startup_months=3,                      # matches Kubis DCFROI Ref. Case!B37 (0.25 yr)
        startup_FOCfrac=1,                     # matches Kubis DCFROI Ref. Case!B40
        startup_salesfrac=0.5,                 # matches Kubis DCFROI Ref. Case!B38
        startup_VOCfrac=0.75,                  # matches Kubis DCFROI Ref. Case!B39
        WC_over_FCI=0.05,                      # matches Kubis DCFROI Ref. Case!B26
        finance_interest=0.08,                 # matches Kubis DCFROI Ref. Case!B14
        finance_years=10,                      # matches Kubis DCFROI Ref. Case!B15
        finance_fraction=0.6,                  # matches Kubis DCFROI Ref. Case!B13 (debt fraction)
        OSBL_units=OSBL_units,
        warehouse=0.04,                        # matches Kubis TCI!B28 ("of ISBL")
        site_development=0.09,                 # matches Kubis TCI!B29 ("of ISBL")
        additional_piping=0.045,               # matches Kubis TCI!B30 ("of ISBL")
        proratable_costs=0.10,                 # matches Kubis TCI!B35 "Prorateable Expenses" ("of TDC")
        field_expenses=0.10,                   # matches Kubis TCI!B36 ("of TDC")
        construction=0.20,                     # matches Kubis TCI!B37 "Home Office & Construction Fee" ("of TDC")
        contingency=0.10,                      # matches Kubis TCI!B38 "Project Contingency" ("of TDC")
        other_indirect_costs=0.10,             # matches Kubis TCI!B39 "Other Costs (Start-Up, Permits, etc.)" ("of TDC")
        labor_cost=KUBIS_LABOR_COST_USD_PER_YR,  # CORRECTED: was 2.5e6; see constant above
        labor_burden=0.90,                     # matches Kubis OPEX!E76 ("90% of Labor")
        property_insurance=0.007,              # matches Kubis OPEX!G76 ("0.7% of FCI")
        maintenance=0.03,                      # matches Kubis OPEX!F76 ("3% of ISBL")
        steam_power_depreciation='MACRS20',    # unconfirmed vs. Kubis; see docstring
        boiler_turbogenerator=BT)
    return tea
