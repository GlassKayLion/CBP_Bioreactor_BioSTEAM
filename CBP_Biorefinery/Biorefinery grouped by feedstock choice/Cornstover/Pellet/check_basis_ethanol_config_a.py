# -*- coding: utf-8 -*-
"""
check_basis_ethanol_config_a.py  (independent checker, 2026-11-16)

NOT EXECUTED AGAINST THE REAL MODEL. It was only smoke-run against simple mock
objects (checker/r1/smoke_mock.py). Every object/attribute it reads was traced in the
source; the file:line is given next to each read.

Usage, in Kay's own environment, AFTER the driver has run in the SAME process:

    from ethanol_config_a_2024_solids_bt_full_wwt import print_ethanol_config_a_report_2024
    r = print_ethanol_config_a_report_2024()
    from check_basis_ethanol_config_a import check
    check(r)

It prints the basis table read from the live objects, then raises AssertionError
listing every failed expectation (all checks run before it raises). It never
simulates, solves, samples or sets a seed.
"""
from __future__ import annotations

import biosteam as bst

# Expected values, each re-derived by the checker from its source this session.
EXP_CEPCI = 800                         # parameters.py:78
EXP_ELECTRICITY = 0.0813                # parameters.py:87 (USD/kWh)
EXP_NG = 0.1099                         # parameters.py:90 (USD/kg), set by
                                        # cbp_etj_biorefinery_cornstover_kubis.py:1020-1021
EXP_STOVER = 70 / 907.15 * 0.80         # parameters.py:99-100 x saf_config_a...py:203-208
                                        # = 0.0617318 USD/kg wet
EXP_LABOR = 9 * 120824 + 51 * 69824     # cbp_etj_biorefinery_cornstover_kubis.py:339-346
                                        # = 4,648,440 USD/yr
EXP_KG_PER_GAL = 3.78541 * 0.789        # parameters.py:47,51 = 2.98669 kg/gal
EXP_HOURS = 8410                        # parameters.py:72; build sets tea.operating_days
                                        # = 8410/24 (cbp_etj...kubis.py:1481)

# Unit IDs that must NOT be in the system (from ref/, which the spec marks as possibly
# stale for these two modules):
KUBIS_WWT_SPLICE_UNIT_IDS = ('M_KUBIS_AD_WW_DISCHARGE',)   # kubis_anaerobic_only_wwt_splice.py:412-416
FULL_NREL_WWT_UNIT_IDS = ('R602', 'S604')                  # removed by that splice (:428); must be PRESENT here
PELLET_PREFIXES = ('PLT', 'M_PLT')                         # pellet_train.py:240, pellet_scenario_poplar.py:596


def _close(a, b, rtol=1e-9, atol=0.0):
    return a is not None and abs(a - b) <= max(atol, rtol * abs(b))


def check(r):
    fails = []

    def expect(ok, msg):
        print(("  PASS  " if ok else "  FAIL  ") + msg)
        if not ok:
            fails.append(msg)

    # r = print_ethanol_config_a_report_2024() return dict
    # (ethanol_config_a_2024_solids_bt_full_wwt.py:387-388)
    tea = r['tea']
    plant = r['plant']
    res = r['result']                                   # :388 -> solve_... return (:251-260)
    FE = plant['F']                                     # cbp_etj...kubis.py:1560
    sysm = tea.system                                   # tier_b_live_splice...py:413 re-points it
    units = list(sysm.units)
    unit_ids = [u.ID for u in units]
    eth = res['ethanol_product']                        # :207, :256 (FE.stream.ethanol_product)

    print("=" * 72)
    print("BASIS TABLE (live objects) -- ethanol configuration A, 2024$")
    print("=" * 72)
    rows = [
        ('bst.settings.CEPCI', bst.settings.CEPCI, EXP_CEPCI),
        ('bst.settings.electricity_price [USD/kWh]', bst.settings.electricity_price, EXP_ELECTRICITY),
        # BoilerTurbogenerator.natural_gas_price -> bst.stream_utility_prices['Natural gas']
        # (biosteam 2.44.3 facilities/_boiler_turbogenerator.py:238-245)
        ("bst.stream_utility_prices['Natural gas'] [USD/kg]",
         bst.stream_utility_prices.get('Natural gas'), EXP_NG),
        ('FE.stream.corn_stover.price [USD/kg wet]', FE.stream.corn_stover.price, EXP_STOVER),
        ('tea.labor_cost [USD/yr]', tea.labor_cost, EXP_LABOR),
        ('tea.system.operating_hours [h/yr]', sysm.operating_hours, EXP_HOURS),
        ('FE.unit.M701.denaturant_fraction', getattr(FE.unit.M701, 'denaturant_fraction', None), 0.0),
        ('FE.stream.denaturant.F_mass [kg/h]', FE.stream.denaturant.F_mass, 0.0),
    ]
    for name, val, exp in rows:
        print(f"  {name:<52} {val!r:>22}   expected {exp!r}")
    print("  -- other utility prices (template / BioSTEAM defaults on the 2024 path, NOT rebased;"
          " cbp_etj...kubis.py:705-708) --")
    for k, v in sorted(dict(bst.stream_utility_prices).items()):
        print(f"  stream_utility_prices[{k!r}] = {v!r}")
    print("  -- priced feeds of tea.system (USD/kg) --")
    for s in sysm.feeds:
        if s.price:
            print(f"  feed {s.ID:<34} price {s.price:<14.6g} F_mass {s.F_mass:,.3f} kg/h")
    print("=" * 72)

    expect(_close(bst.settings.CEPCI, EXP_CEPCI), f"CEPCI == {EXP_CEPCI}")
    expect(_close(bst.settings.electricity_price, EXP_ELECTRICITY, rtol=1e-12),
           f"electricity price == {EXP_ELECTRICITY}")
    expect(_close(bst.stream_utility_prices.get('Natural gas'), EXP_NG, rtol=1e-9),
           f"natural gas price == {EXP_NG} USD/kg")
    expect(_close(FE.stream.corn_stover.price, EXP_STOVER, rtol=1e-9),
           f"corn stover price == 70/907.15*0.80 = {EXP_STOVER:.7f}")
    stover = FE.stream.corn_stover
    expect(any(s is stover for s in sysm.feeds), "corn_stover is a feed of tea.system")
    # cbp_etj...kubis.py:1044 also writes the stover price onto cbp_sys.feeds[0]; flag any
    # OTHER feed that carries exactly the stover price.
    others = [s.ID for s in sysm.feeds if s is not stover and s.F_mass > 0
              and _close(s.price, stover.price, rtol=1e-12)]
    expect(not others, f"no other feed carries the stover price (found: {others})")
    expect(_close(tea.labor_cost, EXP_LABOR, atol=0.5), f"labor_cost == {EXP_LABOR:,}")
    expect(_close(sysm.operating_hours, EXP_HOURS, atol=1e-6), f"operating hours == {EXP_HOURS}")

    # denaturant (driver :102-119)
    expect(getattr(FE.unit.M701, 'denaturant_fraction', None) == 0.,
           "M701.denaturant_fraction == 0")
    expect(FE.stream.denaturant.F_mass <= 1e-6, "denaturant purchase ~0 kg/h")

    # boiler: solids-fired, never gas-fired (driver :160-184; pellet_scenario_poplar.py:438)
    bt_mro = [c.__name__ for c in type(FE.BT).__mro__]
    print(f"  BT class {type(FE.BT).__name__}; MRO {bt_mro}")
    expect(not any('GasFired' in n for n in bt_mro), "BT is not a GasFired* boiler class")
    expect(type(FE.BT).__name__ == res.get('BT_class'), "BT class unchanged since the build")
    expect(FE.BT in set(units), "BT is in tea.system")
    t5 = (res['tier_a_report'].get('task5_capex_fix') or {})       # saf_config_a...py:437-442
    expect(t5.get('skipped') is True, "Tier A Task 5 recorded as skipped")
    t1 = res['tier_a_report'].get('task1_elevated_steam') or {}     # scenario_ii...py:264-271
    print(f"  INFO  BT steam agent {t1.get('agent_ID')!r} P={t1.get('P_atm')!r} atm "
          "(Kubis 4.44 atm; agent module not available to the checker)")

    # cooling tower class (corrected_cooling_tower.py:94, :195-210, :237)
    ct = getattr(FE, 'CT', None)
    expect(ct is not None and type(ct).__name__ == 'CorrectedCoolingTower',
           f"FE.CT class is CorrectedCoolingTower (got {type(ct).__name__ if ct is not None else None})")
    expect(ct is not None and ct in set(units), "cooling tower is in tea.system")

    # stripper fix + exhaust loop, using the modules' own predicates
    try:
        from beer_stripper_energy_balance_2026_11_09 import beer_stripper_energy_balance_applied
        sb = beer_stripper_energy_balance_applied(FE, tea)          # :211-219
    except ImportError as e:
        sb = None
        print(f"  WARN  could not import stripper predicate: {e!r}")
    expect(sb is True, "beer stripper energy balance applied (feed stage 1, in system, designed)")
    try:
        from turbine_exhaust_heat_recovery_2026_11_09 import turbine_exhaust_heat_recovery_applied
        hx = turbine_exhaust_heat_recovery_applied(FE, tea)         # :274-294
    except ImportError as e:
        hx = None
        print(f"  WARN  could not import exhaust-loop predicate: {e!r}")
    expect(hx is True, "turbine exhaust heat recovery loop applied and in system")

    # WWT: full NREL train, no Kubis splice
    expect(not any(i in unit_ids for i in KUBIS_WWT_SPLICE_UNIT_IDS),
           "no Kubis anaerobic-only WWT splice units in tea.system")
    expect(all(i in unit_ids for i in FULL_NREL_WWT_UNIT_IDS),
           f"full NREL WWT units {FULL_NREL_WWT_UNIT_IDS} present in tea.system")
    # no pellets
    pel = [i for i in unit_ids if any(str(i).startswith(p) for p in PELLET_PREFIXES)]
    expect(not pel, f"no pellet units in tea.system (found {pel})")
    # no ETJ section (build_etj=False -> etj_sys None, cbp_etj...kubis.py:1156-1157)
    expect(plant.get('etj_sys') is None, "plant['etj_sys'] is None (no ETJ section)")

    # ethanol product
    expect(any(s is eth for s in sysm.products), "ethanol_product is a product of tea.system")
    expect(eth is FE.stream.ethanol_product, "result ethanol_product is FE.stream.ethanol_product")
    mesp_kg = r['MESP_gal'] / EXP_KG_PER_GAL
    expect(_close(eth.price, mesp_kg, rtol=1e-9),
           f"ethanol_product.price == MESP_gal/2.98669 ({eth.price!r} vs {mesp_kg!r})")
    expect(_close(eth.imass['Ethanol'], eth.F_mass, rtol=1e-3),
           "ethanol_product is (near) pure ethanol (Splitter_ETJ splits only 'Ethanol')")
    print(f"  MESP {r['MESP_gal']:.4f} USD/gal; ethanol {eth.F_mass:,.1f} kg/h")

    if fails:
        raise AssertionError(f"{len(fails)} basis check(s) failed:\n  - " + "\n  - ".join(fails))
    print("ALL BASIS CHECKS PASSED")
    return True
