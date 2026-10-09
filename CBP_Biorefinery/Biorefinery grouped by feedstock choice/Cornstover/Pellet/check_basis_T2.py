#!/usr/bin/env python3
"""
check_basis_T2.py -- basis/constant check for
  ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost.py   (target T2)

*** HEADER: THIS SCRIPT HAS NOT BEEN EXECUTED AGAINST BIOSTEAM. ***
Only part A (pure-Python constant recomputation) and a mock-object smoke test of
part B were executed by the checker (BioSTEAM is not installed in the checker's
sandbox).  Part B is UNVERIFIED-BY-EXECUTION against real BioSTEAM objects.
ROUND 2 (2026-10-06): line refs re-pointed to the round-2 files; NG expectation text updated
(T1's 2024 else-branch now ALSO sets BT.natural_gas_price, T1:980); stover 'x0.80 vs original
fork' is a disclosed departure DECIDED by Kay 2026-10-06 (keep x0.80 on the BTR 2024-scaled price) (the script prints the % difference, it does not
assert it away).

HOW TO RUN (in your BioSTEAM env, from the Cornstover/Pellet directory so the
T2 module and its sys.path bootstrap import cleanly):

    python check_basis_T2.py            # part A, then builds the system (slow), then part B
    python check_basis_T2.py --static   # part A only (no BioSTEAM needed)

Programmatic use after you have already built it:

    import ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost as T2
    res = T2.solve_ethanol_only_mesp_with_kubis_wwt_fork_2024cost()
    import check_basis_T2 as C; C.live_checks(res, T2)

HOW OBJECTS ARE REACHED (traced; file:line in the audited sources)
  res                      = dict returned by solve_ethanol_only_mesp_with_kubis_wwt_fork_2024cost
                             (T2:511-520); res['pellet_result'] is apply_pellet_scenario's
                             result (pellet_scenario_poplar.py:838-843, shallow copy of the
                             build dict so it keeps 'F' and 'tea').
  FE = pr['F']             = Build_Flowsheet() flowsheet (T1 build dict key 'F', T1:1476-1491)
  tea = pr['tea']          = CellulosicEthanolTEA built by cellulosic_tea_etj_kubis (T1:1400-1401)
  tea.labor_cost           = plain __slots__ attribute (cellulosic_tea_etj.py:~28,56), read in
                             _FOC (cellulosic_tea_etj.py:~137) -> the post-hoc assignment at
                             T1:1408 takes effect (FOC is recomputed on each use).
  tea.operating_days       = set at T1:1402 (bst.TEA.operating_days property/setter mapping to
                             system.operating_hours: biosteam 2.52.17 _tea.py:526-540, re-read round 2).
  FE.BT.natural_gas_price  = set at T1:980 (2024 else-branch) AND again in
                             pellet_scenario_poplar.py:407 via natural_gas_price=0.1099 (T2:414-416).
                             BT.natural_gas_price is an alias of the fuel_price property that
                             writes the GLOBAL bst.stream_utility_prices['Fuel']
                             (biosteam 2.52.17 _boiler_turbogenerator.py:312-317, re-read).
  FE.stream.<ID>.price     = Stream registry; IDs 'corn_stover','CSL','NaOH','denaturant',
                             'Urea_purchased' (renamed at CBP_Modified_Biorefinery.py:255-257; a UA param table
                             in _claude_ua1_params_after.csv lists Stream CSL and Urea_purchased as feeds).
  pr['pellet_streams']['pellet_bagged'] = pellet_scenario_poplar.py:~744; its price is set by
                             pellet_train.set_pellet_price (SOURCE NOT AVAILABLE to checker:
                             asserting the live value is the only way to confirm it).
  FE.PWC.reverse_osmosis_water_price / process_water_price = BioSTEAM properties writing
                             global bst.stream_utility_prices (_process_water_center.py:96-109,
                             re-read); printed only, guarded by getattr.
CANNOT DETERMINE (so printed, not asserted): the absolute CSL/NaOH/denaturant prices -- they
  equal Build_Flowsheet's template price x 1.8589 x {CSL,NAOH,DENATURANT}_INFL and the
  template prices are not in the audited sources.  Use compare_to_orig2024() with a build of
  orig2024fork_cbp_etj_biorefinery_cornstover.py to assert equality instead.
"""
import math
import sys

# ----------------------------------------------------------------------------
# Part A: independent recomputation (no BioSTEAM).  Literals below were re-read
# from the web sources by the checker on 2026-10-06 (see checker report).
# ----------------------------------------------------------------------------
EIA_EXPORT_2024 = (198.29, 196.77, 201.45, 193.58, 187.71, 193.92,
                   184.03, 187.41, 198.67, 204.22, 202.24, 196.75)   # $/ton, EIA monthly reports
SHORT_TON_KG = 907.185
PELLET_EXPECT = sum(EIA_EXPORT_2024) / 12 / SHORT_TON_KG               # 0.215414
CORNSTOVER_EXPECT = 70 / 907.15 * (170.3730 / 289.6091) * 0.80         # 0.036316 (T2 formula)
CORNSTOVER_ORIG2024 = 70 / 907.15 * (170.3730 / 289.6091)              # 0.045395 (orig2024fork:564, no 0.80)
UREA_2024 = (335.38, 351.25, 330.00, 320.00, 284.80, 336.25,
             342.50, 342.50, 337.50, 374.75, 352.30, 352.00)           # IndexMundi $/MT
UREA_EXPECT = sum(UREA_2024) / 12 / 1000.0                             # 0.338269
LABOR_EXPECT = 9 * 120824 + 51 * 69824                                 # 4,648,440
NG_EXPECT = 0.1099                                                     # parameters.py:90
ELEC_EXPECT = 0.0813                                                   # parameters.py:87
CEPCI_EXPECT = 800                                                     # parameters.py:78
OP_HOURS = 8410                                                        # parameters.py:72

def _approx(a, b, rel=1e-6, abs_=0.0):
    return math.isclose(a, b, rel_tol=rel, abs_tol=abs_)

def static_checks():
    assert _approx(PELLET_EXPECT, 0.21541361, 1e-6), PELLET_EXPECT
    assert _approx(sum(EIA_EXPORT_2024) / 12, 195.42, 1e-9), sum(EIA_EXPORT_2024) / 12
    assert _approx(CORNSTOVER_EXPECT, 0.0363160, 1e-4), CORNSTOVER_EXPECT
    assert _approx(UREA_EXPECT, 0.33826917, 1e-7), UREA_EXPECT
    assert LABOR_EXPECT == 4648440
    print("[A] static recomputation OK: pellet mean $%.4f/ton -> $%.6f/kg ; stover(T2) $%.6f/kg "
          "[orig2024fork would be $%.6f/kg, T2 is %.1f%% lower] ; urea $%.6f/kg ; labor $%s"
          % (sum(EIA_EXPORT_2024) / 12, PELLET_EXPECT, CORNSTOVER_EXPECT, CORNSTOVER_ORIG2024,
             (1 - CORNSTOVER_EXPECT / CORNSTOVER_ORIG2024) * 100, UREA_EXPECT, f"{LABOR_EXPECT:,}"))

# ----------------------------------------------------------------------------
# Part B: live-object checks
# ----------------------------------------------------------------------------
def _p(label, value, basis, source):
    print(f"  {label:<46} {value!s:<16} {basis:<22} {source}")

def live_checks(res, mod=None):
    import biosteam as bst
    pr = res['pellet_result']
    FE = pr['F']
    tea = pr['tea']
    print("\n[B] LIVE BASIS TABLE (value / year basis / source)")
    print(f"  {'input':<46} {'value':<16} {'basis':<22} source")

    # --- constants in the T2 module itself (if module passed) ---
    if mod is not None:
        assert _approx(mod.PELLET_PRICE_2024_USD_PER_KG, PELLET_EXPECT, 1e-9), mod.PELLET_PRICE_2024_USD_PER_KG
        assert _approx(mod.CORNSTOVER_PRICE_2024_USD_PER_KG, CORNSTOVER_EXPECT, 1e-9), mod.CORNSTOVER_PRICE_2024_USD_PER_KG
        assert tuple(mod._PELLET_2024_EIA_EXPORT_MONTHLY_USD_PER_SHORT_TON) == EIA_EXPORT_2024
        assert mod._SHORT_TON_TO_KG == SHORT_TON_KG

    # --- globals set via bst.settings ---
    _p("CEPCI", bst.settings.CEPCI, "2024 annual avg", "T1:820 <- T2:~385 <- parameters.py:78")
    assert _approx(bst.settings.CEPCI, CEPCI_EXPECT), bst.settings.CEPCI
    _p("electricity $/kWh", bst.settings.electricity_price, "2024 annual avg", "T1:821,1001 <- parameters.py:87")
    assert _approx(bst.settings.electricity_price, ELEC_EXPECT), bst.settings.electricity_price

    # --- natural gas (set at T1:980 AND by apply_pellet_scenario; both 0.1099; Build_Flowsheet:282 left 0.110) ---
    ng = FE.BT.natural_gas_price
    _p("natural gas $/kg (BT)", ng, "2024 (MHHNGSP avg)", "T1:980 + pellet_scenario_poplar.py:407 <- T2:416")
    assert _approx(ng, NG_EXPECT), ng

    # --- feedstock ---
    cs = FE.stream.corn_stover
    _p("corn stover $/kg wet", cs.price, "2024, x0.80 dry frac", "T1:990 <- T2:~311-319")
    assert _approx(cs.price, CORNSTOVER_EXPECT, 1e-4), cs.price
    print(f"      NOTE: orig2024fork uses {CORNSTOVER_ORIG2024:.6f} $/kg (no 0.80); "
          f"T2 differs by {cs.price / CORNSTOVER_ORIG2024 - 1:+.1%}")

    # --- pellet co-product (the SOLD stream) ---
    pb = pr['pellet_streams']['pellet_bagged']
    _p("pellet_bagged $/kg (sold)", pb.price, "2024 EIA export mean", "pellet_train.set_pellet_price <- T2:415")
    assert _approx(pb.price, PELLET_EXPECT, 1e-6), pb.price
    assert pb.sink is None  # product, not pass-through (pellet_scenario_poplar.py:745-748)

    # --- reagents ---
    ur = FE.stream.Urea_purchased
    _p("Urea_purchased $/kg (purchased feed)", ur.price, "2024 IndexMundi mean", "T1:972")
    assert _approx(ur.price, UREA_EXPECT, 1e-6), ur.price
    assert ur.sink is not None and ur.source is None  # purchased inlet of Urea_storage
    for sid in ("CSL", "NaOH", "denaturant"):
        try:
            _p(f"{sid} $/kg", getattr(FE.stream, sid).price, "2007x1.8589xINFL", "T1:958-966 (absolute value not asserted)")
        except AttributeError:
            print(f"  !! stream {sid} NOT FOUND -- the try/except in T1 silently skipped its correction")
    for sid in ("makeup_water", "cooling_tower_chemicals"):
        try:
            _p(f"{sid} $/kg", getattr(FE.stream, sid).price, "TEMPLATE (see report)", "not set for 2024 path")
        except AttributeError:
            print(f"  (stream {sid} not found)")
    for attr in ("reverse_osmosis_water_price", "process_water_price"):
        _p(f"PWC.{attr}", getattr(FE.PWC, attr, "n/a"), "TEMPLATE 2011 default?", "not set for 2024 path")

    # --- TEA ---
    _p("labor_cost $/yr (pre-burden)", tea.labor_cost, "2024 (assumed wages)", "T1:1408")
    assert _approx(tea.labor_cost, LABOR_EXPECT), tea.labor_cost
    _p("labor_burden", tea.labor_burden, "Kubis OPEX!E76", "cellulosic_tea_etj_kubis.py")
    assert _approx(tea.labor_burden, 0.90)
    _p("operating_days", tea.operating_days, "Kubis 8410 h", "T1:1402")
    assert _approx(tea.operating_days, OP_HOURS / 24, 1e-9), tea.operating_days
    _p("system.operating_hours", tea.system.operating_hours, "", "")
    assert _approx(tea.system.operating_hours, OP_HOURS, 1e-9), tea.system.operating_hours
    for a, v in (("IRR", 0.10), ("income_tax", 0.21), ("WC_over_FCI", 0.05),
                 ("finance_interest", 0.08), ("finance_fraction", 0.6),
                 ("maintenance", 0.03), ("property_insurance", 0.007)):
        _p(f"tea.{a}", getattr(tea, a), "template/Kubis", "cellulosic_tea_etj_kubis.py")
        assert _approx(getattr(tea, a), v), (a, getattr(tea, a))
    print("\n[B] all live assertions passed")

def compare_to_orig2024(FE_new, FE_orig):
    """Pass FE (flowsheet) of a build from orig2024fork_cbp_etj_biorefinery_cornstover.py
    and FE of this script's build.  CSL/NaOH/denaturant must match exactly; Urea_purchased
    is EXPECTED to differ (orig leaves the blanket-inflated template price)."""
    for sid in ("CSL", "NaOH", "denaturant", "makeup_water", "cooling_tower_chemicals"):
        a = getattr(FE_new.stream, sid).price
        b = getattr(FE_orig.stream, sid).price
        print(f"  {sid:<26} new={a:.6g} orig2024={b:.6g}")
        assert _approx(a, b, 1e-9), sid
    print("  Urea_purchased new=%.6g orig2024=%.6g (expected to differ)" %
          (FE_new.stream.Urea_purchased.price, FE_orig.stream.Urea_purchased.price))

if __name__ == "__main__":
    static_checks()
    if "--static" in sys.argv:
        sys.exit(0)
    import importlib
    T2 = importlib.import_module("ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost")
    res = T2.solve_ethanol_only_mesp_with_kubis_wwt_fork_2024cost()
    live_checks(res, T2)
