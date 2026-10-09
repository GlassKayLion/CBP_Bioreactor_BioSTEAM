#!/usr/bin/env python3
"""
check_basis_T1.py -- basis-table printer + assertions for
    cbp_etj_biorefinery_cornstover_kubis.py   (T1), cost_year='2024'

*** STATUS: HAS NOT BEEN EXECUTED AGAINST REAL BIOSTEAM. *** BioSTEAM and the project
modules are not installed where this was written. Every object path below was traced by
reading source (cited as file:line next to each use). ROUND-2 (2026-10-06): line references
re-pointed to the round-2 version of T1, and section G (guard tests) added. The script was
smoke-run ONLY against MOCK objects (scratch _mock_run_T1.py) -- that shows it is
self-consistent, NOT that it works on real BioSTEAM. If a line raises AttributeError in your
environment, that is information, not a script bug to hide.

HOW TO RUN (one configuration per Python process -- Build_Flowsheet() registers
units in the main flowsheet, so building twice in one process is not safe):

    python check_basis_T1.py --build-etj 1 --wage-csv /path/State_Cost_Summary.csv
    python check_basis_T1.py --build-etj 0 --wage-csv /path/State_Cost_Summary.csv

Run from the directory that makes `cbp_etj_biorefinery_cornstover_kubis` and
`parameters` importable (same place you normally run the model). Optional:
  --cornstover-price X   (default: the value the checker expects, see EXPECTED_CORNSTOVER)
  --ng 0.1099            (expected natural-gas $/kg; default 0.1099 = parameters.NATURAL_GAS_PRICE)

Exit code 0 only if every hard assertion passes. Soft items (template defaults whose
true value cannot be derived from the code) are PRINTED and labelled, not asserted.

WHAT IS NOT KNOWN (could not be traced; not guessed):
  * The NREL template prices of CSL / NaOH / denaturant / H2SO4 / ammonia / etc. before
    the x1.8589 blanket (Cellulosic_Ethanol_BioSTEAM source is not in the reference dir).
    The script prints the IMPLIED 2007 base price (price / (1.8589 * *_INFL)) so you can
    compare it with Humbird Table (2007$) yourself.
  * Whether create_etj_system_no_facilities() resets bst.settings.CEPCI after T1 sets it
    (T1:820 sets it once; nothing re-sets it afterwards). The CEPCI assertion below is
    the live test of that.
  * Section G exercises the cost_year guard (T1:765-789). The module-level flag
    _COST_YEAR_BUILT_IN_PROCESS is process-global by design, so run this script in a
    FRESH Python process.
"""
import argparse
import csv
import sys

# ----------------------------------------------------------------------------------
# Independent re-derivations (hard-coded from sources, NOT imported from T1)
# ----------------------------------------------------------------------------------
# IndexMundi urea (Black Sea) US$/MT, https://www.indexmundi.com/commodities/?commodity=urea&months=120
UREA_2019 = [260.00, 250.63, 247.50, 247.50, 247.50, 247.50, 263.50, 262.50, 237.75, 237.00, 224.50, 217.50]
UREA_2024 = [335.38, 351.25, 330.00, 320.00, 284.80, 336.25, 342.50, 342.50, 337.50, 374.75, 352.30, 352.00]
# Humbird et al. 2011 NREL/TP-5100-47764 Table 31 (printed p.64)
SUPERVISORY = {'plant manager': 1, 'plant engineer': 2, 'maintenance supervisor': 1,
               'lab manager': 1, 'shift supervisor': 4}
HOURLY = {'maintenance technician': 12, 'lab technician': 2, 'lab tech-enzyme': 2,
          'shift operators': 20, 'shift oper-enzyme': 8, 'yard employees': 4,
          'clerks/secretaries': 3}
EXPECTED_CORNSTOVER = None   # set via --cornstover-price; T1 default (0.0717561) is a 2019 value

FAILS = []


def hard(name, ok, detail=''):
    print(f"  [{'PASS' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        FAILS.append(name)


def close(a, b, rel=1e-6, abs_=1e-9):
    return abs(a - b) <= max(abs_, rel * abs(b))


def wage_means(csv_path):
    rows = list(csv.reader(open(csv_path)))
    data = rows[3:]                      # row 0 title, row 1 note, row 2 (multi-line) header
    ce = [float(r[5]) for r in data if len(r) > 6 and r[5].strip()]
    mm = [float(r[6]) for r in data if len(r) > 6 and r[6].strip()]
    return len(ce), sum(ce) / len(ce), len(mm), sum(mm) / len(mm)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build-etj', type=int, required=True, choices=(0, 1))
    ap.add_argument('--wage-csv', default=None)
    ap.add_argument('--cornstover-price', type=float, required=True,
                    help='USD/kg wet; the value you pass for the 2024 basis (T2 derives it)')
    ap.add_argument('--ng', type=float, default=None)
    a = ap.parse_args()
    build_etj = bool(a.build_etj)

    import biosteam as bst
    import parameters as P                                   # constants module (reference dir copy)
    import cbp_etj_biorefinery_cornstover_kubis as T1

    # ------------------------------------------------------------------ 1. constants (no build needed)
    print("\n== A. Constants added in T1 (independent re-derivation) ==")
    u24 = sum(UREA_2024) / 12 / 1000.0
    u19 = sum(UREA_2019) / 12 / 1000.0
    hard("urea 2019 mean reproduces Kubis OPEX!B22 (T1:302 KUBIS_UREA_PRICE_USD_PER_KG)",
         close(u19, T1.KUBIS_UREA_PRICE_USD_PER_KG, 1e-8), f"{u19:.9f} vs {T1.KUBIS_UREA_PRICE_USD_PER_KG}")
    hard("UREA_PRICE_2024_USD_PER_KG (T1:318-319)", close(T1.UREA_PRICE_2024_USD_PER_KG, u24, 1e-9),
         f"{T1.UREA_PRICE_2024_USD_PER_KG:.9f} vs {u24:.9f}")
    hard("supervisory headcount 9 (Humbird T31)", T1._HUMBIRD_SUPERVISORY_HEADCOUNT == sum(SUPERVISORY.values()) == 9)
    hard("hourly headcount 51 (Humbird T31)", T1._HUMBIRD_HOURLY_HEADCOUNT == sum(HOURLY.values()) == 51)
    if a.wage_csv:
        nce, ce, nmm, mm = wage_means(a.wage_csv)
        hard("chem-eng wage mean (rounded)", T1._BLS_ALLSTATE_MEAN_CHEM_ENG_WAGE_USD == round(ce),
             f"n={nce} mean={ce:.4f}")
        hard("mach-mech wage mean (rounded)", T1._BLS_ALLSTATE_MEAN_MACH_MECH_WAGE_USD == round(mm),
             f"n={nmm} mean={mm:.4f}")
    else:
        print("  [SKIP] wage means: pass --wage-csv to re-derive")
    # Humbird Table 31 (printed p.64): salary column x headcount column. NOTE the table's own
    # '2007 Cost' column sums to 2,476,974 because two enzyme rows use 38,522 instead of the
    # 38,771 shown in the salary column; T1's comment quotes the salary-x-headcount sum.
    sal = {'plant manager': (141569, 1), 'plant engineer': (67414, 2), 'maintenance supervisor': (54894, 1),
           'maintenance technician': (38522, 12), 'lab manager': (53931, 1), 'lab technician': (38522, 2),
           'lab tech-enzyme': (38771, 2), 'shift supervisor': (46227, 4), 'shift operators': (38522, 20),
           'shift oper-enzyme': (38771, 8), 'yard employees': (26966, 4), 'clerks/secretaries': (34670, 3)}
    h_sum = sum(x * n for x, n in sal.values())
    hard("Humbird T31 salary x headcount = 2,479,462 (T1:321-322 comment)", h_sum == 2479462, f"{h_sum}")
    hard("Kubis Labor!D25 2,479,582 x 1.23 = 3,049,885.86 (T1:321 comment)", close(2479582 * 1.23, 3049885.86, 1e-12))
    hard("2024 labor / 2.5e6 = +86% ; / 3,049,886 = +52% (T2 docstring)",
         round((T1.LABOR_COST_2024_USD_PER_YR / 2.5e6 - 1) * 100) == 86
         and round((T1.LABOR_COST_2024_USD_PER_YR / 3049885.86 - 1) * 100) == 52)
    try:
        import cellulosic_tea_etj_kubis as K
        hard("Kubis TEA factory labor const (cellulosic_tea_etj_kubis.py:90)", close(K.KUBIS_LABOR_COST_USD_PER_YR, 3049885.86, 1e-12))
    except ImportError as e:
        print("  [SKIP] cellulosic_tea_etj_kubis not importable:", e)
    hard("LABOR_COST_2024_USD_PER_YR == 4,648,440", T1.LABOR_COST_2024_USD_PER_YR == 9 * 120824 + 51 * 69824 == 4648440,
         f"{T1.LABOR_COST_2024_USD_PER_YR}")

    # ------------------------------------------------------------------ G. guard (T1:765-789), pre-build
    print("\n== G. cost_year guard (must raise BEFORE building; flag must stay None) ==")
    hard("flag starts None (fresh process)", T1._COST_YEAR_BUILT_IN_PROCESS is None)
    for label, kw, exc in (
        ("cost_year='2023' -> ValueError", dict(cost_year='2023'), ValueError),
        ("cost_year='2024' with all-2019 defaults -> ValueError", dict(cost_year='2024'), ValueError),
        ("cost_year='2024', only cepci passed -> ValueError (elec/stover stale)", dict(cost_year='2024', cepci=800), ValueError),
    ):
        try:
            T1.build_integrated_biorefinery(**kw)
            hard(label, False, "no exception raised")
        except exc as e:
            hard(label, True, str(e)[:90])
        except Exception as e:                      # any other exception means the guard did not fire first
            hard(label, False, f"wrong exception {type(e).__name__}: {e}")
    hard("flag still None after rejected calls", T1._COST_YEAR_BUILT_IN_PROCESS is None)

    # ------------------------------------------------------------------ 2. build
    print(f"\n== B. Build cost_year='2024', build_etj={build_etj} ==")
    res = T1.build_integrated_biorefinery(          # signature: T1:686-; guard T1:765-789; return dict: T1:1476-1491
        cost_year='2024',
        cepci=800,                                   # explicit: T1 default is 607.5 (2019)  [T1:689]
        electricity_price=0.0813,                    # explicit: T1 default is 0.0681 (2019) [T1:690]
        cornstover_price=a.cornstover_price,         # explicit: T1 default is 0.0717561 (2019) [T1:691]
        build_etj=build_etj,
    )
    hard("flag set to '2024' after build (T1:789)", T1._COST_YEAR_BUILT_IN_PROCESS == '2024')
    try:
        T1.build_integrated_biorefinery(cost_year='2019')       # guard fires before Build_Flowsheet is imported
        hard("2019 build after 2024 build -> RuntimeError", False, "no exception raised")
    except RuntimeError as e:
        hard("2019 build after 2024 build -> RuntimeError", True, str(e)[:80])
    tea, FE, sysm = res['tea'], res['F'], res['sys']
    ng_expected = a.ng if a.ng is not None else P.NATURAL_GAS_PRICE

    # ------------------------------------------------------------------ 3. live values
    print("\n== C. Live basis table ==")
    rows = []

    def row(name, live, expect=None, year='?', src='', rel=1e-6, hard_assert=True):
        rows.append((name, live, expect, year, src))
        if expect is None:
            print(f"  {name:46s} live={live!s:>22}  (not asserted)  [{year}] {src}")
        elif hard_assert:
            hard(f"{name} [{year}] {src}", close(float(live), float(expect), rel), f"live={live} expect={expect}")
        else:
            ok = close(float(live), float(expect), rel)
            print(f"  [{'ok  ' if ok else 'DIFF'}] {name} [{year}] live={live} expect={expect} {src}")

    # financial / TEA (cellulosic_tea_etj_kubis.py:99-130; slots/attrs: biosteam _tea.py:325-330,462-480)
    row('CEPCI (bst.settings.CEPCI)', bst.settings.CEPCI, 800, '2024', 'T1:820 sets; may be reset later (see header)')
    row('electricity $/kWh (bst.settings.electricity_price)', bst.settings.electricity_price, 0.0813, '2024', 'T1:821/1001/1316')
    row('operating_days', tea.operating_days, 8410 / 24, 'n/a', 'T1:1402')
    row('labor_cost $/yr', tea.labor_cost, 4648440, '2024', 'T1:1408 post-creation override (slot attr: cellulosic_tea_etj.py:43,73; used in _FOC :159)')
    row('labor_burden', tea.labor_burden, 0.90, 'n/a', 'kubis factory')
    row('IRR', tea.IRR, 0.10, 'n/a', 'kubis factory')
    row('income_tax', tea.income_tax, 0.21, 'n/a', 'kubis factory')
    row('finance_fraction', tea.finance_fraction, 0.6, 'n/a', 'kubis factory')
    row('WC_over_FCI', tea.WC_over_FCI, 0.05, 'n/a', 'kubis factory')

    # natural gas: global bst.stream_utility_prices['Fuel'] via BT.fuel_price alias (biosteam 2.52.17 _boiler_turbogenerator.py:312-317, re-read round 2)
    row('natural gas $/kg (FE.BT.natural_gas_price)', FE.BT.natural_gas_price, ng_expected, '2024',
        'T1:980 (cost_year!=2019 else-branch, ROUND-2 fix) = parameters.NATURAL_GAS_PRICE; orig2024fork:557; Build_Flowsheet:282 leaves 0.110',
        rel=1e-6)

    # purchased feeds priced in the 2024 branch (T1:958-981)
    blanket = 345.7345 / 185.9916667
    for sid, infl in (('CSL', P.CSL_INFL), ('NaOH', P.NAOH_INFL), ('denaturant', P.DENATURANT_INFL)):
        try:
            p = getattr(FE.stream, sid).price
            print(f"  {sid:46s} live={p:.6f} $/kg  implied 2007 base = {p/(blanket*infl):.6f} "
                  f"(compare with Humbird 2007$; NOT asserted)  [2024]")
            rows.append((sid, p, None, '2024', 'x1.8589 x INFL'))
        except AttributeError as e:
            hard(f"stream {sid} exists", False, str(e))
    row('Urea_purchased $/kg (FE.stream.Urea_purchased)', FE.stream.Urea_purchased.price,
        sum(UREA_2024) / 12 / 1000.0, '2024', 'T1:972 / Build_Flowsheet:256 rename')
    print(f"  {'FE.stream.Urea (internal pass-through)':46s} live={FE.stream.Urea.price:.6f}  (no TEA effect: not a feed)")
    # ETJ-side prices (T1:1094-1104, 1367-1377) -- only exist when ETJ is built
    row('Hydrogen_In $/kg', FE.stream.Hydrogen_In.price, P.HYDROGEN_IN_PRICE, '2024', 'T1:1367') if build_etj else None
    row('RN $/kg', FE.stream.RN.price, P.RN_PRICE, '2024', 'T1:1372') if build_etj else None
    row('RD $/kg', FE.stream.RD.price, P.RD_PRICE, '2024', 'T1:1377') if build_etj else None
    if build_etj:
        row('R201 catalyst $/kg', FE.R201.catalyst_price, P.R201_CATALYST_PRICE, '2024', 'T1:1094')
        row('R202 catalyst $/kg', FE.R202.catalyst_price, P.R202_CATALYST_PRICE, '2024', 'T1:1099')
        row('R203 catalyst $/kg', FE.R203.catalyst_price, P.R203_CATALYST_PRICE, '2024', 'T1:1104')
        eth_kg = (P.ETHANOL_COPRODUCT_PRICE_2007_GAL * P.PCU325193325193_2024 / P.PCU325193325193_2007
                  / (P.LITER_PER_GALLON * P.ETHANOL_DENSITY_KGL))
        row('ethanol co-product $/kg', res['ethanol_product'].price, eth_kg, '2024', 'T1:1067 (co-product, fixed)')
    else:
        row('ethanol_product $/kg (= solved MESP)', res['ethanol_product'].price, None, 'solved', 'T1:1437-1439')

    # template-default utility/process-water prices left untouched in the 2024 path (SOFT: true base unknown)
    for nm in ('reverse_osmosis_water_price', 'process_water_price'):
        v = getattr(FE.PWC, nm)                      # _process_water_center.py:97-106 properties; set T1:934-935 (2019 only)
        print(f"  FE.PWC.{nm:38s} live={v}  [template default, 2011$ per T1 comment @T1:262-282]  NOT 2024-adjusted")
    for nm in ('makeup_water', 'cooling_tower_chemicals'):
        try:
            print(f"  stream {nm:39s} live price={getattr(FE.stream, nm).price}  [template x blanket? unknown]")
        except AttributeError:
            print(f"  stream {nm:39s} not found in FE.stream")

    # corn stover (T1:990 sets FE.stream['corn_stover'].price = cornstover_price)
    row('corn_stover $/kg wet', FE.stream['corn_stover'].price, a.cornstover_price, '2024?', 'argument; T1 default is 2019')

    # ------------------------------------------------------------------ 4. feed table: any priced/unpriced feed
    print("\n== D. All system feeds (price x flow); flags feeds with flow but price 0 ==")
    tot = 0.0
    for s in sysm.feeds:                              # System.feeds: biosteam _system.py:2008
        cost = s.price * s.F_mass * tea.operating_days * 24
        tot += cost
        flag = '  <-- ZERO PRICE with flow' if (s.price == 0 and s.F_mass > 0) else ''
        print(f"  {s.ID:28s} price={s.price:12.6f} $/kg  flow={s.F_mass:12.3f} kg/hr  cost={cost/1e6:9.3f} MM$/yr{flag}")
    print(f"  sum(feeds) = {tot/1e6:.3f} MM$/yr ; tea.material_cost = {tea.material_cost/1e6:.3f} MM$/yr (BT fuel is utility, not here)")

    # ------------------------------------------------------------------ 5. labor takes effect in FOC
    print("\n== E. Does tea.labor_cost feed FOC? (perturb +1e6, expect FOC +1.9e6, then restore) ==")
    foc0 = tea.FOC                                    # biosteam _tea.py:687-689 -> _FOC(FCI) live; cellulosic_tea_etj.py:156-159
    old = tea.labor_cost
    tea.labor_cost = old + 1e6
    foc1 = tea.FOC
    tea.labor_cost = old
    hard("FOC responds to labor_cost*(1+burden)", close(foc1 - foc0, 1e6 * (1 + tea.labor_burden), 1e-9),
         f"dFOC={foc1 - foc0:.2f}")
    hard("labor_cost restored", tea.labor_cost == old)

    print("\n== RESULT ==")
    if FAILS:
        print("FAILED:", *FAILS, sep='\n  - ')
        sys.exit(1)
    print("all hard assertions passed")


if __name__ == '__main__':
    main()
