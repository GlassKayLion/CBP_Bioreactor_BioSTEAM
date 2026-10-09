#!/usr/bin/env python3
"""
check_basis_T3.py -- basis table + assertions for
ethanol_only_uncertainty_cornstover_kubis_wwt_fork.py (T3, 2019-basis UA).

*** HEADER: THIS SCRIPT HAS NOT BEEN EXECUTED AGAINST THE PROJECT'S BIOSTEAM BUILD. ***
ROUND 2 (2026-10-06): line refs re-pointed to the round-2 T3/T1; Part A gains checks for the
round-2 comment claims (NG Triangle mean +4.3%, pellet -0.4%); Part C unchanged in logic.
Only the pure-python parts (Part A constants) and the helper functions in Part C were
exercised, in a scratch venv (biosteam 2.54.0, chaospy 4.3.21, numpy 2.3.5) on a toy
unit with a @cost item -- NOT on the real flowsheet. Part B (live objects) is
UNVERIFIED-BY-EXECUTION.

How to run (in your own BioSTEAM environment, with the same sys.path the T3 script
bootstraps, i.e. from the directory containing the T3 file):

    python check_basis_T3.py            # builds the model once (slow: runs the full
                                        # build + WWT splice + Tier A/B), prints the
                                        # table, asserts, and exits non-zero on failure.

What it can NOT determine (said here rather than guessed):
  * Which streams the tier A / tier B splices (scenario_ii_integration_driver_cornstover,
    tier_b_live_splice_cornstover, kubis_anaerobic_only_wwt_splice) re-price AFTER
    build_integrated_biorefinery(); their sources were not available to the checker.
    The live-value asserts below therefore also detect any post-build re-pricing.
  * NaOH / denaturant absolute 2019 values (they are Build_Flowsheet template price x
    PPI ratio; only printed, not asserted).
Every object path below cites file:line in the T3 file or in
cbp_etj_biorefinery_cornstover_kubis.py (T1) / cellulosic_tea_etj_kubis.py (TEA factory).
"""
import sys
import math

TOL = 1e-6
_fail = []


def check(label, got, want, rel=1e-6, abs_=0.0):
    ok = math.isclose(float(got), float(want), rel_tol=rel, abs_tol=abs_)
    print(f"  [{'OK ' if ok else 'FAIL'}] {label}: got {got!r}, expected {want!r}")
    if not ok:
        _fail.append(label)
    return ok


# ---------------------------------------------------------------------------
# Part A -- constants re-derived from the 12 monthly values (no BioSTEAM needed)
# ---------------------------------------------------------------------------
# EIA Monthly Densified Biomass Fuel Report 2024, Export sales, $/short ton
# (only Oct 204.22 and Dec 196.75 were re-read from EIA by the checker; others
# are the spec's values).
PELLET_2024 = [198.29, 196.77, 201.45, 193.58, 187.71, 193.92,
               184.03, 187.41, 198.67, 204.22, 202.24, 196.75]
# EIA MHHNGSP Henry Hub 2024 monthly, $/MMBtu (re-read from
# https://www.eia.gov/dnav/ng/hist/rngwhhdm.htm by the checker)
HH_2024 = [3.18, 1.72, 1.49, 1.60, 2.12, 2.54,
           2.07, 1.99, 2.28, 2.20, 2.12, 3.01]


def part_a(T3):
    print("\nPART A: constants (T3 lines 212-213, 233-234)")
    pm = sum(PELLET_2024) / 12
    gm = sum(HH_2024) / 12
    check("pellet 2024 mean $/short ton", pm, 195.42, rel=1e-9)
    check("pellet mean $/kg (907.185 kg/short ton)", pm / 907.185, 0.21541, rel=1e-4)
    check("T3._PELLET_PRICE_LB_MULT", T3._PELLET_PRICE_LB_MULT, min(PELLET_2024) / pm, rel=1e-12)
    check("T3._PELLET_PRICE_UB_MULT", T3._PELLET_PRICE_UB_MULT, max(PELLET_2024) / pm, rel=1e-12)
    check("HH 2024 mean $/MMBtu", gm, 2.1933333333, rel=1e-9)
    check("T3._NG_PRICE_LB_MULT", T3._NG_PRICE_LB_MULT, min(HH_2024) / gm, rel=1e-12)
    check("T3._NG_PRICE_UB_MULT", T3._NG_PRICE_UB_MULT, max(HH_2024) / gm, rel=1e-12)
    check("T3._EQUIP_COST_LB_FRAC", T3._EQUIP_COST_LB_FRAC, 0.15)
    check("T3._EQUIP_COST_UB_FRAC", T3._EQUIP_COST_UB_FRAC, 0.30)
    # Triangle(0.85,1,1.30) mean = (0.85+1+1.30)/3 = 1.05 (verified in chaospy by checker)
    check("equipment-cost triangle mean multiplier", (0.85 + 1 + 1.30) / 3, 1.05)
    ng_mean = (T3._NG_PRICE_LB_MULT + 1 + T3._NG_PRICE_UB_MULT) / 3
    pel_mean = (T3._PELLET_PRICE_LB_MULT + 1 + T3._PELLET_PRICE_UB_MULT) / 3
    check("T3 comment 'NG Triangle mean = baseline x 1.043 (+4.3%)'", round(ng_mean, 3), 1.043)
    check("T3 comment 'pellet Triangle mean = baseline x 0.9956 (-0.4%)'", round(pel_mean, 4), 0.9956)
    print("  [INFO] Triangle means (mean/baseline): pellet %.4f, NG %.4f -- NG mean sits "
          "%.1f%% above its baseline" % (
              (T3._PELLET_PRICE_LB_MULT + 1 + T3._PELLET_PRICE_UB_MULT) / 3,
              (T3._NG_PRICE_LB_MULT + 1 + T3._NG_PRICE_UB_MULT) / 3,
              ((T3._NG_PRICE_LB_MULT + 1 + T3._NG_PRICE_UB_MULT) / 3 - 1) * 100))


# ---------------------------------------------------------------------------
# Part C helpers -- distribution inspection (chaospy 4.x: .lower/.upper are 1-element arrays;
# biosteam/evaluation/_parameter.py itself uses distribution.lower[0])
# ---------------------------------------------------------------------------
def lo_mode_up(dist):
    import numpy as np
    import chaospy
    lo = float(np.ravel(dist.lower)[0])
    up = float(np.ravel(dist.upper)[0])
    mean = float(np.ravel(chaospy.E(dist))[0])
    mode = 3 * mean - lo - up          # valid for Triangle only
    return lo, mode, up


def find_params(model, name_substr):
    return [p for p in model.parameters if name_substr.lower() in str(p.name).lower()]


def part_c(model, baseline_result, T3):
    print("\nPART C: distributions actually installed on the model (T3 lines 510-562, 640)")
    FE = baseline_result['pellet_result']['F']                       # T3:452
    pellet = baseline_result['pellet_result']['pellet_streams']['pellet_bagged']   # T3:456
    ng_base = FE.BT.natural_gas_price                                # T3:461
    for name, base, lbm, ubm in (
        ('Pellet price', pellet.price, T3._PELLET_PRICE_LB_MULT, T3._PELLET_PRICE_UB_MULT),
        ('Natural gas price', ng_base, T3._NG_PRICE_LB_MULT, T3._NG_PRICE_UB_MULT),
    ):
        ps = find_params(model, name)
        assert len(ps) == 1, f"expected exactly one '{name}' parameter, found {len(ps)}"
        lo, mode, up = lo_mode_up(ps[0].distribution)
        print(f"  {name}: baseline={base:.6g}  lower={lo:.6g}  mode={mode:.6g}  upper={up:.6g}")
        check(f"{name} mode == baseline", mode, base)
        check(f"{name} lower", lo, base * lbm)
        check(f"{name} upper", up, base * ubm)

    ps = find_params(model, 'Electricity price')
    assert len(ps) == 1
    lo, mode, up = lo_mode_up(ps[0].distribution)
    import biosteam as bst
    print(f"  Electricity price: lower={lo} mode={mode} upper={up} "
          f"(2019 bounds rebuilt 2026-10-06 from EIA EPM Table 5.6.B YTD Oct 2019: 0.0551/0.1292; mode should be Kubis 2019 0.0681 -> "
          f"upper = {up / mode:.2f}x mode)")
    check("Electricity mode == bst.settings.electricity_price", mode, bst.settings.electricity_price)

    ps = find_params(model, 'CEPCI')
    assert len(ps) == 1
    lo = float(ps[0].distribution.lower[0]); up = float(ps[0].distribution.upper[0])
    check("CEPCI lower", lo, bst.settings.CEPCI * 0.9)
    check("CEPCI upper", up, bst.settings.CEPCI * 1.1)

    bc = find_params(model, 'base cost')
    print(f"  base-cost parameters: {len(bc)}")
    assert len(bc) > 0, "no 'base cost' parameters -- _widen_equipment_costs would be a no-op"
    nbad = 0
    for p in bc:
        lo, mode, up = lo_mode_up(p.distribution)
        b = float(p.baseline)
        if not (math.isclose(mode, b, rel_tol=1e-6) and math.isclose(lo, 0.85 * b, rel_tol=1e-6)
                and math.isclose(up, 1.30 * b, rel_tol=1e-6)):
            nbad += 1
            print(f"  [FAIL] {p.element} / {p.name}: lo={lo} mode={mode} up={up} baseline={b}")
    check("base-cost params with exact (0.85,1,1.30)*baseline", len(bc) - nbad, len(bc))
    # Baseline defaults were symmetric +-10% around baseline, so midpoint == baseline:
    # (checked implicitly above because mode must equal p.baseline)


# ---------------------------------------------------------------------------
# Part B -- live basis table (cost / year basis inputs that reach the TEA)
# ---------------------------------------------------------------------------
def part_b(baseline_result):
    import biosteam as bst
    print("\nPART B: live basis table (2019 Kubis basis expected)")
    pr = baseline_result['pellet_result']                            # T3:451
    FE = pr['F']                                                     # T3:452
    tea = pr['tea']                                                  # T3:453
    pellet = pr['pellet_streams']['pellet_bagged']                   # T3:456
    rows = []

    def row(label, val, basis, src, want=None, rel=1e-6):
        rows.append((label, val, basis, src))
        print(f"  {label:<38} {val!r:<22} {basis:<12} {src}")
        if want is not None:
            check(label, val, want, rel=rel)

    row('CEPCI', bst.settings.CEPCI, '2019', 'T3:462 / KUBIS_CEPCI_2019', 607.5)
    row('Electricity $/kWh', bst.settings.electricity_price, '2019', 'T1:232,690', 0.0681)
    row('Natural gas $/kg (BT)', FE.BT.natural_gas_price, '2019', 'T1:233,941', 0.127214388)
    row('Corn stover $/kg', FE.stream.corn_stover.price, '2019', 'driver: 81.37/907.18474*0.80',
        81.37 / 907.18474 * 0.80)
    row('Pellet (pellet_bagged) $/kg', pellet.price, '2019', 'driver: KUBIS_PELLET 166/1000', 0.166)
    row('Urea_purchased $/kg', FE.stream.Urea_purchased.price, '2019', 'T1:875', 0.245281667)
    row('CSL $/kg', FE.stream.CSL.price, '2019', 'T1:894', 0.06833440152)
    row('Makeup water $/kg', FE.stream.makeup_water.price, '2019', 'T1:908', 0.000271215)
    row('Cooling tower chem $/kg', FE.stream.cooling_tower_chemicals.price, '2019', 'T1:924', 1.67034)
    row('RO water price (PWC)', FE.PWC.reverse_osmosis_water_price, '2019', 'T1:934', 0.000271215)
    row('Process water price (PWC)', FE.PWC.process_water_price, '2019', 'T1:935', 0.000271215)
    row('NaOH $/kg (template x PPI)', FE.stream.NaOH.price, '2019 (indirect)', 'T1:898')
    row('Denaturant $/kg (template x PPI)', FE.stream.denaturant.price, '2019 (indirect)', 'T1:903')
    row('Operating days', tea.operating_days, 'Kubis', 'T1:1402; TEA factory', 8410 / 24)
    row('Labor cost $/yr', tea.labor_cost, '2019', 'cellulosic_tea_etj_kubis.py:130', 3049885.86)
    row('Labor burden', tea.labor_burden, '-', 'cellulosic_tea_etj_kubis.py:131', 0.90)
    row('IRR', tea.IRR, '-', 'cellulosic_tea_etj_kubis.py:106', 0.10)
    row('Income tax', tea.income_tax, '-', 'cellulosic_tea_etj_kubis.py:109', 0.21)
    row('WC_over_FCI', tea.WC_over_FCI, '-', 'cellulosic_tea_etj_kubis.py:117', 0.05)
    row('finance_interest', tea.finance_interest, '-', 'cellulosic_tea_etj_kubis.py:118', 0.08)
    row('finance_fraction', tea.finance_fraction, '-', 'cellulosic_tea_etj_kubis.py:120', 0.6)
    row('ethanol_product price (solved)', FE.stream.ethanol_product.price, 'solved', 'driver MESP solve')
    return rows


def main():
    import os
    # run from the folder holding the T3 script so its sys.path bootstrap works
    sys.path.insert(0, os.getcwd())
    import ethanol_only_uncertainty_cornstover_kubis_wwt_fork as T3
    part_a(T3)
    model, baseline_result = T3.build_model()                        # T3:425 (def build_model); it calls the 2019 fork driver at T3:446
    part_b(baseline_result)
    part_c(model, baseline_result, T3)
    print("\nRESULT:", "FAIL -> " + ", ".join(_fail) if _fail else "all assertions passed")
    sys.exit(1 if _fail else 0)


if __name__ == '__main__':
    main()
