# -*- coding: utf-8 -*-
"""
check_basis_h2_tank_etj_multipliers.py  (independent checker, 2026-10-30)
=========================================================================
!! NOT EXECUTED AGAINST THE REAL PROJECT. Smoke-run only against a toy flowsheet
!! (real biosteam 2.44.3 + a copy of Hafi's pinned atj_bst_units.py in a fake
!! atj_saf package). Run it yourself after a build; every assertion reads LIVE objects.

2026-10-30: rewritten for T102 costed with Amos (1998) compressed-gas storage
(etj_h2_tank_amos_cost_2026_10_30.py; Amos NREL/TP-570-25106 Table 10 p.28 and
App. A.1 p.A-4): one item, 600 USD/lb x 500 lb x (storage/500 lb)^0.75 at 20 MPa,
x bst.CE/381.1. Fails if T102 is still on the 2026-10-28 (/5.04) or 2026-10-29
(1,300 kg vessels) basis.

Usage (in your project environment, from the folder with the UA runner):

    python check_basis_h2_tank_etj_multipliers.py saf_B            # basis + UA registration
    python check_basis_h2_tank_etj_multipliers.py saf_A --effect   # + set every ETJ multiplier,
                                                                   #   re-simulate, check it acts
    ... --inventory ua_parameter_inventory_2026-10-20.csv          # + compare with the CSV rows
or from Python:
    from ua_runner_2026_10_21 import build_model
    model, reg, b = build_model('saf_B')
    import check_basis_h2_tank_etj_multipliers as C
    C.run(b['FE'], b['tea'], model=model, reg=reg, effect=True,
          inventory_csv='ua_parameter_inventory_2026-10-20.csv')

What is traced: etj_h2_tank_amos_cost_2026_10_30.py (_find_tank, constants,
amos_tank_cost_1995, AmosHydrogenStorageTank._design/_cost, apply guards and
asserts); ua_rules_2026_10_21.py (AMOS_H2_STORAGE_USD_PER_LB,
ETJ_LINES_NOT_SCALED, _RESCALE_REASSIGNED, _cost_factors wrapper,
_add_cost_multiplier key label 'all new lines', _target, _check,
add_etj_equipment_cost_multipliers); etj_h2_makeup_fix_2026_10_23.py (spec
ps.f == storage.run on the H2 mixer); biosteam 2.44.3 _unit.py (_setup :805-819,
_summary :955-965, _load_costs :656-748), _tea.py:632-634, _system.py:3200-3206.
Random seeds: none are set.
"""
from __future__ import annotations

import csv
import re
import sys

import biosteam as bst

# Values re-derived independently of the module from Amos (1998) NREL/TP-570-25106:
# Table 10 p.28 (base size 500 lb, base cost $600/lb, 20 MPa, sizing exponent 0.75,
# pressure factor 0.44); App. A.1 p.A-4 TankCap formula; App. D.1 p.D-5 tank costs
# $972,864 (2,400 lb) and $4,186,737 (16,800 lb); Sec. 3.4 p.19 range $280-$940/lb.
# CEPCI 1995 = 381.1 (Vatavuk 2002, Chem. Eng. Jan 2002 p.62 Table 2).
EXPECTED = {
    'AMOS_TANK_COST_USD_PER_LB': 600.,
    'AMOS_TANK_SIZE_LB': 500.,
    'AMOS_TANK_EXP': 0.75,
    'AMOS_TANK_PRESSURE_PA': 20e6,
    'AMOS_TANK_PRESSURE_EXP': 0.44,
    'CEPCI_1995': 381.1,
    'KG_PER_LB': 0.45359237,
    'STORAGE_DEFAULT_DAYS': 0.5,
    'CEPCI_2024': 800.,
    'AMOS_H2_STORAGE_USD_PER_LB': (280., 940.),
    'H2_MULT': (280. / 600., 940. / 600.),
    'ETJ_RULE': (0.85, 1.30),
    'ETJ_LINES_NOT_SCALED': ('Catalyst loading cost',),
}
# Amos App. D.1 (English units) p.D-5, "Tank Cost ($)" column, 20 MPa.
AMOS_TABLE_D5 = ((2400., 972864.), (16800., 4186737.), (240000., 30764664.), (720000., 70128270.))
KEY_LABEL = 'all new lines'          # ua_rules_2026_10_21.py _add_cost_multiplier key
OLD_KEY_LABEL = 'all column lines'
BASELINE_LABEL = ('1.0 x baseline purchase cost (BioSTEAM baseline_purchase_costs, '
                  'before F_D/F_P/F_M and installation factors; ')
EXPECTED_ETJ_UNITS = ('P201', 'H201', 'H202', 'R201', 'T201', 'K201', 'K202', 'H203', 'R202',
                      'T102', 'H204', 'R203', 'H205', 'T202', 'H301', 'H302', 'H303',
                      'T501', 'T502', 'T503', 'H602')
# Sanity band only (2026-10-26 inventories: H2 ~332 kg/h -> 0.5 d x 24 = ~3,988 kg ->
# ~5.40 M USD at CEPCI 800); the tight check is the formula below. 0.5-day default only.
BASELINE_BAND_USD = (4.5e6, 6.5e6)

_failures = []


def _check(ok, msg):
    print(('  PASS  ' if ok else '  FAIL  ') + msg)
    if not ok:
        _failures.append(msg)


def _close(a, b, rel=1e-9):
    return abs(a - b) <= rel * max(abs(a), abs(b), 1e-300)


def _independent_tank_cost(storage_kg, CE):
    """Amos App. A.1 p.A-4 TankCap at P = TankPress = 20 MPa, written out here
    independently of the module, escalated 1995 -> CE."""
    storage_lb = storage_kg / 0.45359237
    return (600 * 500) * ((storage_lb * 20e6 / 20e6) / 500) ** 0.75 * (20e6 / 20e6) ** 0.44 * CE / 381.1


def basis_table(FE, tea):
    import etj_h2_tank_amos_cost_2026_10_30 as M
    import ua_rules_2026_10_21 as R
    print('\n=== T102 basis (live objects) ===')
    tank = M._find_tank(FE)
    D = tank.design_results
    bpc = dict(tank.baseline_purchase_costs)
    for k, v in [
        ('class', type(tank).__name__),
        ('line (report label)', getattr(tank, 'line', None)),
        ('storage_period [d]', tank.storage_period),
        ('H2 in [kg/h]', tank.ins[0].imass['Hydrogen']),
        ('Total Capacity [kg]', D.get('Total Capacity')),
        ('parallel', dict(tank.parallel)),
        ('bst.CE', bst.CE),
        ('baseline_purchase_costs', bpc),
        ('F_BM[Total Cost]', tank.F_BM.get('Total Cost')),
        ('purchase_cost [USD]', tank.purchase_cost),
        ('installed_cost [USD]', tank.installed_cost),
        ('instance-level _cost / _design', ('_cost' in vars(tank), '_design' in vars(tank))),
    ]:
        print(f'  {k:34s} {v}')

    print('\n=== checks ===')
    _check(type(tank) is M.AmosHydrogenStorageTank, 'T102 is AmosHydrogenStorageTank')
    _check(type(tank).__mro__[1] is M._LiveHydrogenStorageTank, 'subclass of the live atj_bst class')
    for name in ('AMOS_TANK_COST_USD_PER_LB', 'AMOS_TANK_SIZE_LB', 'AMOS_TANK_EXP',
                 'AMOS_TANK_PRESSURE_PA', 'AMOS_TANK_PRESSURE_EXP', 'CEPCI_1995', 'KG_PER_LB',
                 'STORAGE_DEFAULT_DAYS'):
        _check(hasattr(M, name) and _close(getattr(M, name), EXPECTED[name]),
               f'{name} = {getattr(M, name, None)!r} (expected {EXPECTED[name]!r})')
    for old in ('LANG_FACTOR_REMOVED', 'HAFI_MAX_CAPACITY_KG', 'hafi_vessel_cost', 'escalated_tank_cost'):
        _check(not hasattr(M, old), f'superseded name {old} is not in the module')
    _check(not hasattr(R, 'H2_TANK_COST_MULT'), 'H2_TANK_COST_MULT is gone from ua_rules')
    for lb, usd in AMOS_TABLE_D5:
        got = M.amos_tank_cost_1995(lb)
        _check(abs(got - usd) <= 1.0, f'amos_tank_cost_1995({lb:,.0f} lb) = {got:,.2f} == Amos p.D-5 {usd:,.0f} (+/-1 USD)')
    for kg in (1., 3988., 55826.):
        _check(_close(M.amos_tank_cost_1995(kg / 0.45359237) * 800. / 381.1, _independent_tank_cost(kg, 800.)),
               f'module formula == independent formula at {kg} kg')
    _check(_close(tank.storage_period, EXPECTED['STORAGE_DEFAULT_DAYS']),
           f'storage_period {tank.storage_period} == 0.5 d default (NO REFERENCE)')
    _check(_close(bst.CE, EXPECTED['CEPCI_2024']), f'bst.CE {bst.CE} == 800 (2024 basis)')
    feed = tank.ins[0]
    _check(_close(feed.imass['Hydrogen'], feed.F_mass), 'T102 inlet is pure hydrogen')
    storage = feed.imass['Hydrogen'] * tank.storage_period * 24.
    _check(_close(D.get('Total Capacity', float('nan')), storage), 'Total Capacity = H2 kg/h x days x 24')
    _check(int(tank.parallel.get('self', 1)) == 1, 'no parallel vessels (one item, as in Amos)')
    _check(list(bpc) == ['Total Cost'], f"one purchase line 'Total Cost' (lines: {list(bpc)})")
    _check(tank.F_BM.get('Total Cost') == 1., "F_BM['Total Cost'] == 1")
    _check('_design' not in vars(tank), 'no instance-level _design shadowing the new class')
    if '_cost' in vars(tank):
        fn = vars(tank)['_cost']
        ok = getattr(tank, '_ua_cost_factors', None) is not None and fn.__name__ == '_cost_with_ua_factors'
        _check(ok, 'instance-level _cost is only the ua_rules wrapper')
    factors = getattr(tank, '_ua_cost_factors', None) or {}
    f = factors.get(R._ALL_NEW_LINES, 1.)       # explicit sentinel lookup
    exp = _independent_tank_cost(storage, bst.CE) * f
    _check(_close(bpc.get('Total Cost', float('nan')), exp),
           f"'Total Cost' {bpc.get('Total Cost', float('nan')):,.2f} == formula x {f} = {exp:,.2f}")
    _check(_close(tank.installed_cost, tank.purchase_cost), 'installed == purchase for T102 (F_BM 1)')
    if f == 1. and _close(tank.storage_period, 0.5):
        lo, hi = BASELINE_BAND_USD
        _check(lo <= tank.installed_cost <= hi,
               f'baseline installed {tank.installed_cost / 1e6:.3f} M inside sanity band {lo / 1e6}-{hi / 1e6} M')
    cost_units = getattr(tea.system, 'cost_units', tea.system.units)
    _check(tank in cost_units, 'T102 is in tea.system.cost_units (what the TEA sums)')
    lang = getattr(tea.system, 'lang_factor', None)
    _check(not lang, f'no system Lang factor (lang_factor={lang})')
    total = sum(u.installed_cost for u in cost_units)
    _check(_close(tea.installed_equipment_cost, total), 'tea.installed_equipment_cost == live sum of unit installed costs')
    mixer = tank.outs[0].sink
    _check(any(ps.f == tank.run for ps in mixer.specifications),
           f'H2 make-up fix still matches on {mixer.ID} after the class swap')
    names = [getattr(getattr(s, 'f', None), '__name__', '') for s in tank.specifications]
    _check('h2_flow' in names, f'T102 keeps its h2_flow specification ({names})')
    return tank


def ua_table(FE, tea, model, reg=None, expected_units=EXPECTED_ETJ_UNITS):
    import ua_rules_2026_10_21 as R
    import etj_h2_tank_amos_cost_2026_10_30 as M
    print('\n=== ETJ purchase-cost multipliers (live model) ===')
    _check(tuple(R.AMOS_H2_STORAGE_USD_PER_LB) == EXPECTED['AMOS_H2_STORAGE_USD_PER_LB'],
           f'AMOS_H2_STORAGE_USD_PER_LB {R.AMOS_H2_STORAGE_USD_PER_LB}')
    _check(_close(M.AMOS_TANK_COST_USD_PER_LB, 600.), 'tank base cost USD/lb = 600 (Amos Table 10)')
    _check(tuple(R.ETJ_LINES_NOT_SCALED) == EXPECTED['ETJ_LINES_NOT_SCALED'], f'ETJ_LINES_NOT_SCALED {R.ETJ_LINES_NOT_SCALED}')
    params = {}
    for p in model._parameters:
        n = p.name.lower()       # BioSTEAM may lower-case parts of the name ('H2' -> 'h2')
        if n.endswith('purchase cost multiplier') and (' etj equipment ' in n or ' h2 storage tank ' in n):
            params.setdefault(p.element.ID, []).append(p)
    for uid, ps in params.items():
        own = [k for k, v in ps[0].element.baseline_purchase_costs.items()
               if v and ' - ' not in k and k not in EXPECTED['ETJ_LINES_NOT_SCALED']]
        _check(bool(own), f'{uid} has at least one own, non-pinned line the multiplier scales ({own})')
    got = sorted(params)
    _check(got == sorted(expected_units), f'units with an ETJ multiplier: {got}')
    _check(all(len(v) == 1 for v in params.values()), 'exactly one ETJ multiplier per unit')
    for uid, (p,) in sorted(params.items()):
        d = p.distribution
        lo, hi = float(d.lower[0]), float(d.upper[0])
        u = p.element
        cat = reg.category.get(id(p), '?') if reg is not None else '?'
        print(f'  {uid:6s} {type(d).__name__:9s} ({lo:.6f}, {p.baseline}, {hi:.6f})  {cat[:60]}')
        elo, ehi = EXPECTED['H2_MULT'] if type(u) is M.AmosHydrogenStorageTank else EXPECTED['ETJ_RULE']
        _check(_close(lo, elo, 1e-12) and _close(hi, ehi, 1e-12) and p.baseline == 1.,
               f'{uid} bounds ({lo:.6f}, {hi:.6f}) == ({elo:.6f}, {ehi:.6f}), mode 1')
        fac = getattr(u, '_ua_cost_factors', None)
        _check(fac is not None and vars(u).get('_cost') is not None, f'{uid} carries the instance _cost wrapper')
        _check(fac is not None and fac.get(R._RESCALE_REASSIGNED) is True, f'{uid} carries the rescale flag')
        if 'Catalyst loading cost' in u.baseline_purchase_costs:
            _check(fac.get('Catalyst loading cost') == 1., f"{uid} 'Catalyst loading cost' pinned at 1")
    # Pre-existing multipliers (disc mill, pellet per-train, gas boiler, gas-turbine package,
    # columns) must NOT carry the flag: their behavior is meant to be exactly as before.
    etj_ids = set(params)
    others = [u for u in tea.system.units
              if getattr(u, '_ua_cost_factors', None) is not None and u.ID not in etj_ids]
    for u in others:
        _check(R._RESCALE_REASSIGNED not in u._ua_cost_factors,
               f'{u.ID} (pre-existing multiplier) has NO rescale flag')
    # Round 3: duplicate-detection key label and _check.
    for uid, (p,) in sorted(params.items()):
        t = R._target(p)
        _check(t == ('cost_factor', id(p.element), KEY_LABEL),
               f"{uid} _target == ('cost_factor', id(unit), {KEY_LABEL!r}) (got {t!r})")
    old = [p.name for p in model._parameters
           if isinstance(R._target(p), tuple) and OLD_KEY_LABEL in R._target(p)]
    _check(not old, f'no parameter still uses the old key label {OLD_KEY_LABEL!r} ({old})')
    try:
        R._check(model)
        _check(True, 'ua_rules._check(model): no exponents, no duplicate targets')
    except RuntimeError as e:
        _check(False, f'ua_rules._check(model) raised: {e}')
    for hid in ('H302', 'H303'):
        u = next((x for x in tea.system.units if x.ID == hid), None)
        if u is not None:
            print(f'  [diag] {hid}: {len(u.heat_utilities)} heat utilities, specifications '
                  f'{[getattr(getattr(s, "f", None), "__name__", "") for s in u.specifications]} '
                  '(2+ utilities => Hafi\'s run=False spec re-designs/re-costs inside run)')
    return params


def inventory_check(params, path):
    print(f'\n=== inventory CSV rows vs live registration ({path}) ===')
    with open(path, newline='', encoding='utf-8') as fh:
        rows = list(csv.reader(fh))
    with open(path, 'rb') as fh:
        raw = fh.read()
    _check(raw.count(b'\r\n') == raw.count(b'\n'), 'inventory CSV is CRLF throughout')
    hdr = rows[0]
    _check(all(len(r) == len(hdr) for r in rows[1:]), f'every row has {len(hdr)} columns')
    csv_ids = sorted(r[0] for r in rows[1:]
                     if r[1].endswith('ETJ equipment purchase cost multiplier')
                     or r[1] == 'T102 H2 storage tank purchase cost multiplier')
    _check(csv_ids == sorted(params), f'CSV ETJ rows {csv_ids} == live multipliers {sorted(params)}')
    import ua_rules_2026_10_21 as R
    for r in rows[1:]:
        if not r[1].endswith('ETJ equipment purchase cost multiplier'):
            continue
        _check(r[3].startswith(BASELINE_LABEL), f'{r[0]} baseline column carries the round-3 label')
        m = re.search(r'; ([\d,]+) USD in saf_B', r[3])
        p = params.get(r[0])
        if m and p:
            u = p[0].element
            own = sum(v for k, v in u.baseline_purchase_costs.items()
                      if v and ' - ' not in k and k not in EXPECTED['ETJ_LINES_NOT_SCALED'])
            f = (u._ua_cost_factors or {}).get(R._ALL_NEW_LINES, 1.)
            print(f'  [diag] {r[0]}: CSV {m.group(1)} USD (saf_B 2026-10-26) vs live own lines '
                  f'{own / f:,.0f} USD at factor 1 (current factor {f})')


def effect_test(tea, params):
    """Set every ETJ multiplier to its upper bound, re-simulate, check each own line scaled
    by that factor (aux ' - ' and 'Catalyst loading cost' unchanged); then call each unit's
    _cost once more WITHOUT _setup and check nothing is scaled twice (rescale flag).
    Restores the baseline afterwards (re-simulates)."""
    print('\n=== effect test (re-simulates the plant twice) ===')
    sysm = tea.system
    base = {uid: dict(p.element.baseline_purchase_costs) for uid, (p,) in params.items()}
    targets = {}
    for uid, (p,) in params.items():
        targets[uid] = float(p.distribution.upper[0])
        p.setter(targets[uid])

    def compare(stage):
        for uid, (p,) in params.items():
            if uid not in base:
                continue
            u, f = p.element, targets[uid]
            for line, v0 in base[uid].items():
                if not v0:
                    continue
                v1 = u.baseline_purchase_costs.get(line, float('nan'))
                aux = ' - ' in line
                pinned = line in EXPECTED['ETJ_LINES_NOT_SCALED']
                want = 1. if (aux or pinned) else f
                r = v1 / v0
                _check(abs(r - want) <= 0.02 * want,     # 2 %: re-simulation moves the state slightly
                       f'[{stage}] {uid} {line!r}: ratio {r:.4f} (expected {want:.4f}{" aux/pinned" if aux or pinned else ""})')
    try:
        sysm.simulate()
        compare('simulate')
        # Second _cost call without _setup, as Hafi's H302/H303 run=False specs do
        # (etj_no_facilities.py:198-212). Only _cost (not _summary: _check_run would raise,
        # _unit.py:833-842, and _load_costs multiplies parallel lines in place, :732-733).
        par = {}
        for uid, (p,) in params.items():
            u = p.element
            par[uid] = int(u.parallel.get('self', 1))
            u._cost()
        for uid in list(base):
            if par[uid] != 1:
                print(f'  [skip 2nd-_cost compare] {uid}: parallel {par[uid]}')
                base.pop(uid)
        compare('2nd _cost')
    finally:
        for uid, (p,) in params.items():
            p.setter(p.baseline)
        sysm.simulate()


def run(FE, tea, model=None, reg=None, effect=False, expected_units=EXPECTED_ETJ_UNITS,
        inventory_csv=None):
    _failures.clear()
    basis_table(FE, tea)
    if model is not None:
        params = ua_table(FE, tea, model, reg, expected_units)
        if inventory_csv:
            inventory_check(params, inventory_csv)
        if effect:
            effect_test(tea, params)
    print('\n' + ('ALL CHECKS PASSED' if not _failures else f'{len(_failures)} CHECK(S) FAILED:'))
    for m in _failures:
        print('   - ' + m)
    return not _failures


if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] not in ('saf_A', 'saf_B'):
        raise SystemExit('usage: python check_basis_h2_tank_etj_multipliers.py saf_A|saf_B '
                         '[--effect] [--inventory <csv>]')
    inv = sys.argv[sys.argv.index('--inventory') + 1] if '--inventory' in sys.argv else None
    from ua_runner_2026_10_21 import build_model
    model, reg, b = build_model(sys.argv[1])
    ok = run(b['FE'], b['tea'], model=model, reg=reg, effect='--effect' in sys.argv,
             inventory_csv=inv)
    raise SystemExit(0 if ok else 1)
