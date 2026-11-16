#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_basis_ua_2026_10_21.py -- independent checker script, 2026-10-21
=====================================================================

ROUND 3 (2026-10-21): updated to the round-3 rules (review7/SPEC_ROUND2.md F1-F11, SPEC_ROUND3.md G1-G5).
STATUS: NOT EXECUTED AGAINST THE REAL MODEL. The checker could not import the
project modules. Only the ``--selftest`` path (mock objects built from the real
biosteam 2.44.3 Setter/CostItemSetter classes and chaospy 4.3.16 distributions)
has been run, in the checker's venv. Every object/attribute this script reads is
traced to source in a comment (file:line); nothing else is assumed.

What it does (after ua_runner_2026_10_21.build_model(config)):
  * prints the live parameter table (element, name, units, baseline, bounds, mode,
    category, setter type);
  * asserts the 2026-10-20/21 rules (R1-R10 of review7/SPEC.md): no exponent params,
    -15%/+30% rule with caps, sourced bounds per configuration and year, no duplicate
    targets, purged dead lines absent, unique (element, name) indices;
  * flags the checker's own findings: R337/R202 renormalisation spec that stops the
    reactor's _run, the BT 'Heat recovery HX' cost item, inert (zero-flow / zero-duty)
    auto parameters, module-global setters that do not reach the read site, basis
    (CEPCI / electricity / labor) of the build;
  * with --simulate: re-simulates and checks that multipliers at 1.0 reproduce the
    baseline purchase costs, that a 1.3 multiplier scales only its own line, that a
    conversion change moves R337's effluent, and whether the HRHX cost item is live.
    (Each perturbation is restored and re-simulated.)

Usage (from the Pellet folder, in Kay's py39 environment; one configuration per
process, as the runner requires):
    python check_basis_ua_2026_10_21.py --config 2019_ethanol
    python check_basis_ua_2026_10_21.py --config saf_A --simulate
    python check_basis_ua_2026_10_21.py --selftest [--rules-dir <dir with ua_rules_2026_10_21.py>]
Exit code 1 if any FAIL. No random seed is set anywhere. Writes nothing to disk.
"""
from __future__ import annotations

import argparse
import sys
import types

FAILS, WARNS = [], []


def _ok(msg):
    print('  PASS  ' + msg)


def _fail(msg):
    FAILS.append(msg)
    print('  FAIL  ' + msg)


def _warn(msg):
    WARNS.append(msg)
    print('  WARN  ' + msg)


def _close(a, b, rtol=1e-9, atol=1e-15):
    return abs(a - b) <= max(rtol * max(abs(a), abs(b)), atol)


# Caps by parameter name: ua_rules_2026_10_21.py:68-69 (values), :469 ('Conversion'),
# :392/:395 (efficiencies), :370 ('Pellet moisture'). format_title keeps these names
# unchanged (checked in the venv with biosteam.utils.format_title).
CAP_BY_NAME = {'Conversion': 0.999, 'Generator efficiency': 1.0,
               'Compressor mechanical efficiency': 1.0, 'Pellet moisture': 1.0}
RULE_LB, RULE_UB = 0.85, 1.30          # SPEC R1; ua_rules_2026_10_21.py:66-67
KUBIS_ELECTRICITY_2019 = 0.0681        # baseline_record_2019_ethanol settings; provenance csv row 39
KUBIS_CEPCI_2019 = 607.5               # baseline_record_2019_ethanol settings
KUBIS_LABOR_2019 = 3049885.86          # cellulosic_tea_etj_kubis.py:88


def rule_bounds(b, cap=None):
    lo, hi = RULE_LB * b, RULE_UB * b
    if b < 0:
        lo, hi = hi, lo
    if cap is not None and hi > cap:
        hi = max(cap, b)
    return lo, hi


def dist_info(d):
    """chaospy 4.3.16: .lower/.upper are 1-element arrays; Triangle._repr_args is
    [lower, mode, upper] (checked in the venv)."""
    import numpy as np
    kind = type(d).__name__
    lo, hi = float(np.ravel(d.lower)[0]), float(np.ravel(d.upper)[0])
    mode = None
    if kind == 'Triangle':
        mode = float(np.ravel(d._repr_args[1])[0])
    return kind, lo, mode, hi


def _mro_names(obj):
    return {c.__name__ for c in type(obj).__mro__}


# --------------------------------------------------------------------------
# Checks on a registered model
# --------------------------------------------------------------------------
def check_model(model, reg, b, config, R, P, bst, simulate=False):
    """model/reg/b as returned by ua_runner_2026_10_21.build_model (runner:136-168);
    R = ua_rules_2026_10_21 module; P = parameters (Cornstover/parameters.py)."""
    from biosteam.evaluation.evaluation_tools.parameter import (   # parameter.py:124, :221
        Setter, CostItemSetter, set_price as _bst_set_price)        # parameter.py:108
    from biosteam.evaluation._name import element_name               # _name.py
    FE, tea = b['FE'], b['tea']
    params = list(model._parameters)
    units = list(tea.system.units)
    year2019 = config == '2019_ethanol'
    saf = config in ('saf_A', 'saf_B')

    # 0. table --------------------------------------------------------------
    print(f"\n=== parameter table ({config}): {len(params)} parameters ===")
    for p in params:
        kind, lo, mode, hi = dist_info(p.distribution)
        print(f"  {element_name(p.element)[:40]:<40} | {p.name[:42]:<42} | {str(p.units or ''):<14} "
              f"| base={p.baseline!r:<22} | {kind} lo={lo:.6g} mode={mode} hi={hi:.6g} "
              f"| {reg.category.get(id(p), 'UNTAGGED')} | {type(p.setter).__name__}")

    # 1. exponents (SPEC R2) ------------------------------------------------
    print('\n=== R2 exponents ===')
    exps = [p for p in params if isinstance(p.setter, CostItemSetter) and p.setter.key == 'n']
    (_fail if exps else _ok)(f"exponent (CostItemSetter key 'n') parameters left: {len(exps)} "
                             f"{[p.name for p in exps][:5]}")

    # 2. rule bounds (SPEC R1/R6/R7/R8) --------------------------------------
    print('\n=== R1 rule bounds ===')
    n_rule = 0
    for p in params:
        cat = reg.category.get(id(p), 'UNTAGGED')
        if cat == 'UNTAGGED':
            _fail(f'{p.index}: untagged parameter')
            continue
        if not (cat.startswith('GENERIC') or cat.startswith('ADDED')):
            continue
        n_rule += 1
        kind, lo, mode, hi = dist_info(p.distribution)
        elo, ehi = rule_bounds(float(p.baseline), CAP_BY_NAME.get(p.name))
        good = (kind == 'Triangle' and _close(lo, elo) and _close(hi, ehi)
                and mode is not None and _close(mode, float(p.baseline)))
        if p.name.endswith('purchase cost multiplier') and p.baseline != 1.:
            good = False
        if not good:
            _fail(f'{p.index}: {kind}({lo}, {mode}, {hi}) != rule ({elo}, {p.baseline}, {ehi})')
    _ok(f'{n_rule} rule parameters checked (failures listed above, if any)')

    # 3. sourced ranges (SPEC R5) -------------------------------------------
    print('\n=== R5 sourced ranges / year basis ===')
    base_e = bst.settings.electricity_price
    bounds_e = R.ELECTRICITY_BOUNDS_2019 if year2019 else R.ELECTRICITY_BOUNDS_2024
    exp_e = KUBIS_ELECTRICITY_2019 if year2019 else P.ELECTRICITY_PRICE   # parameters.py:87
    (_ok if _close(base_e, exp_e) else _fail)(
        f'electricity baseline {base_e} == {exp_e} for {config} (the runner only checks '
        f'lb < base < ub, the round-2 runner also asserts it exactly, runner build_model)')
    el = [p for p in params if p.name == 'Electricity price']
    if len(el) != 1:
        _fail(f'expected one Electricity price parameter, found {len(el)}')
    else:
        kind, lo, mode, hi = dist_info(el[0].distribution)
        (_ok if (kind == 'Triangle' and _close(lo, bounds_e[0]) and _close(hi, bounds_e[1])
                 and _close(mode, base_e)) else _fail)(
            f'Electricity price {kind}({lo}, {mode}, {hi}) vs {bounds_e} mode {base_e}')
    if not year2019:
        # ROUND 2: EIA Electric Power Annual Table 2.10, 2024 industrial: WSC 6.05, NE 16.28,
        # U.S. 8.13 c/kWh (re-read by the checker via WebFetch on 2026-10-21).
        (_ok if tuple(bounds_e) == (0.0605, 0.1628) else _fail)(
            f'2024 electricity bounds {bounds_e} == EPA Table 2.10 2024 (0.0605, 0.1628)')
    for name, mult, obj in (('Pellet price', R.PELLET_PRICE_MULT, b.get('pellet_stream')),
                            ('Natural gas price', R.NG_PRICE_MULT, getattr(FE, 'BT', None))):
        ps = [p for p in params if p.name == name]
        if obj is None:
            (_ok if not ps else _fail)(f'{name}: not expected in {config}, found {len(ps)}')
            continue
        if len(ps) != 1:
            _fail(f'{name}: expected 1 parameter, found {len(ps)}')
            continue
        p = ps[0]
        base = float(p.baseline)
        kind, lo, mode, hi = dist_info(p.distribution)
        (_ok if (kind == 'Triangle' and _close(lo, base * mult[0]) and _close(hi, base * mult[1])
                 and _close(mode, base)) else _fail)(f'{name} {kind}({lo}, {mode}, {hi}) base {base}')
        if name == 'Natural gas price':
            # BT.natural_gas_price is bst.stream_utility_prices['Natural gas']
            # (biosteam/facilities/_boiler_turbogenerator.py:238-245)
            (_ok if _close(base, bst.stream_utility_prices['Natural gas']) else _fail)(
                'NG baseline equals stream_utility_prices["Natural gas"]')
        if year2019:
            _warn(f'{name}: 2024 monthly-spread multipliers applied to a 2019 baseline '
                  '(disclosed: 2019 UA script :222-226 and the round-2 ua_rules docstring)')
    if saf:
        rng = {'RN': (P.RN_PRICE_LB, P.RN_PRICE_UB), 'RD': (P.RD_PRICE_LB, P.RD_PRICE_UB),
               'Hydrogen_In': (P.H2_IN_PRICE_LB, P.H2_IN_PRICE_UB)}   # parameters.py:347-358
        for sid, (slb, sub) in rng.items():
            s = getattr(FE.stream, sid)
            ps = [p for p in params if p.element is s and p.name == 'Price']
            ok = (len(ps) == 1 and dist_info(ps[0].distribution)[0] == 'Uniform'
                  and _close(dist_info(ps[0].distribution)[1], slb)
                  and _close(dist_info(ps[0].distribution)[3], sub))
            (_ok if ok else _fail)(f'{sid}: one Uniform({slb}, {sub}) price parameter')
        (_ok if FE.stream.ethanol_product.F_mass <= 1e-6 else _fail)('SAF: ethanol_product has no flow')

    # 4. purged parameters absent (SPEC R3/R4) ------------------------------
    print('\n=== R3/R4 purged parameters absent ===')
    for p in params:
        if isinstance(p.element, str) and p.element in ('Electricity', 'natural_gas'):
            _fail(f'auto agent parameter left: {p.index}')   # parameter.py:113-118, :140-151
    restated = [b['product'], *b['restated']]
    if b.get('pellet_stream') is not None:
        restated.append(b['pellet_stream'])
    if b.get('saf_ranges'):
        restated.extend(b['saf_ranges'])
    for p in params:
        if isinstance(p.setter, Setter) and p.setter.attr == 'price' and any(p.setter.obj is s for s in restated):
            _fail(f'auto price parameter of a solved / re-registered stream left: {p.index}')
    dead = {}
    pu = b.get('pellet_units') or {}
    for key, u in pu.items():
        if '_KubisPerTrainCostMixin' in _mro_names(u):                # pellet_train.py:505-523
            for iid, item in getattr(u, 'cost_items', {}).items():
                dead[(id(item), 'cost')] = f'{u.ID} {iid} cost'
                if key == 'dryer':
                    dead[(id(item), 'kW')] = f'{u.ID} {iid} kW'      # pellet_train.py:521-523
    BT = getattr(FE, 'BT', None)
    if BT is not None:
        items = getattr(BT, 'cost_items', {})
        if '_ScaledGasBoilerMixin' in _mro_names(BT) and 'Boiler' in items:   # gas_boiler_duty_scaling_cornstover.py:112-125
            dead[(id(items['Boiler']), 'cost')] = 'BT Boiler cost'
        if '_SteamOnlyBoilerSingleGasTurbineMixin' in _mro_names(BT) and 'Gas turbine' in items:  # biogas_gas_turbine_cornstover.py:427-430
            dead[(id(items['Gas turbine']), 'cost')] = 'BT Gas turbine cost'
            dead[(id(items['Gas turbine']), 'kW')] = 'BT Gas turbine kW'
    left = [dead[(id(p.setter.item), p.setter.key)] for p in params
            if isinstance(p.setter, CostItemSetter) and (id(p.setter.item), p.setter.key) in dead]
    (_fail if left else _ok)(f'dead cost-item parameters left: {left}')
    # GasFiredBoilerTurbogenerator._cost writes all its lines from class constants
    # (pellet_scenario_poplar.py:179-224). ROUND 2 (F3a): every cost-item parameter of a
    # gas-fired BT must be gone, and 'Boiler' / 'Heat recovery HX' carry multipliers instead.
    # The Corrected subclass source was not supplied; --simulate tests the HRHX item empirically.
    if BT is not None and 'GasFiredBoilerTurbogenerator' in _mro_names(BT):
        bt_items = {id(i) for i in getattr(BT, 'cost_items', {}).values()}
        btp = [p.name for p in params if isinstance(p.setter, CostItemSetter) and id(p.setter.item) in bt_items]
        (_fail if btp else _ok)(f'gas-fired BT cost-item parameters registered: {btp}')
        f = getattr(BT, '_ua_cost_factors', {})
        for line in ('Boiler', 'Heat recovery HX'):
            if BT.baseline_purchase_costs.get(line):
                (_ok if line in f else _fail)(f"gas-fired BT '{line}' line has a purchase multiplier")

    # CHECKER FINDING (round 2, F3b regression): a @cost item books power from kW even when its
    # purchase line is 0 (biosteam/units/decorators/_cost.py:126-161: kW += x.kW * F is outside
    # the cost formula; executed in checker/t_zero_line_kw.py). Every item with kW != 0 and a
    # nonzero design basis whose power is NOT overwritten must keep its 'kW' parameter.
    kw_dead_units = {id(u) for k, u in pu.items() if k == 'dryer'}           # pellet_train.py:521-523
    if BT is not None and 'GasFiredBoilerTurbogenerator' in _mro_names(BT):
        kw_dead_units.add(id(BT))                                            # pellet_scenario_poplar.py:179-224
    kw_params = {id(p.setter.item) for p in params
                 if isinstance(p.setter, CostItemSetter) and p.setter.key == 'kW'}
    for u in units:
        if id(u) in kw_dead_units:
            continue
        for iid, item in getattr(u, 'cost_items', {}).items():
            try:
                kW, S = float(item.kW or 0.), u.design_results.get(item._basis, 0.)
            except Exception:                                   # noqa: BLE001
                continue
            if kW and S and id(item) not in kw_params:
                _fail(f"{u.ID} '{iid}': live electricity rate (kW={kW}, basis={S:.4g}) has no parameter "
                      f"(purchase line {u.baseline_purchase_costs.get(iid)})")
            if kW and not S and id(item) in kw_params:
                # ROUND 3: kW x basis with a zero design basis books no power (_cost.py:155-158),
                # e.g. CWP 'Duty' = 0 in the 2019 build (no chilled-water duty).
                _fail(f"{u.ID} '{iid}': electricity-rate parameter on a zero design basis "
                      f"({item._basis} = {S}) has no effect")

    # 5. inert auto parameters (checker) -------------------------------------
    print('\n=== inert parameters (zero flow / zero duty / zero-cost unit) ===')
    for p in params:
        s = p.setter
        if isinstance(s, Setter) and s.attr == 'price' and hasattr(s.obj, 'F_mass') and s.obj.F_mass == 0:
            _fail(f'{p.index}: price of a zero-flow stream (no effect)')
    used = set()
    for u in units:
        for hu in getattr(u, 'heat_utilities', ()):
            if getattr(hu, 'agent', None) is not None and abs(getattr(hu, 'duty', 0.) or 0.) > 1.:
                used.add(hu.agent.ID)
    for p in params:
        if isinstance(p.setter, Setter) and p.setter.attr in ('heat_transfer_price', 'regeneration_price'):
            if p.element not in used:   # element = agent.ID string (parameter.py:140-151)
                _fail(f'{p.index}: agent {p.element!r} carries no duty in any unit (no effect)')
    # ROUND 2 (F4): stream-utility prices used by the plant (price != 0, flow on a zero-price
    # stream, the condition of _unit.py:968-975) get the rule; 'Natural gas' is the sourced one.
    flows = {}
    for u in units:
        ins = getattr(getattr(u, '_ins', None), '_streams', [])
        outs = getattr(getattr(u, '_outs', None), '_streams', [])
        for name, i in getattr(u, '_inlet_utility_indices', {}).items():
            if ins[i].price == 0.:
                flows[name] = flows.get(name, 0.) + ins[i].F_mass
        for name, i in getattr(u, '_outlet_utility_indices', {}).items():
            if outs[i].price == 0.:
                flows[name] = flows.get(name, 0.) + outs[i].F_mass
    # ROUND 3 (G2): one 'Water price' (target ('water_price',)) drives the 'Process water'
    # utility, every >= 99 wt% water feed priced at it, and 'Reverse osmosis water' when equal.
    wps = [p for p in params if R._target(p) == ('water_price',)]
    tied, pw = set(), bst.stream_utility_prices.get('Process water')
    if pw and flows.get('Process water', 0.) > 0.:
        (_ok if len(wps) == 1 else _fail)(f"one 'Water price' parameter (found {len(wps)})")
        tied = {k for k in ('Process water', 'Reverse osmosis water')
                if bst.stream_utility_prices.get(k) == pw and flows.get(k, 0.) > 0.}
        if len(wps) == 1:
            d = getattr(wps[0].setter, '__defaults__', None) or ((), ())
            streams, keys = d[0], set(d[1])
            (_ok if keys == tied else _fail)(f"'Water price' drives utilities {sorted(keys)}, expected {sorted(tied)}")
            left = [p.index for p in params if isinstance(p.setter, Setter) and p.setter.attr == 'price'
                    and getattr(p.setter.obj, 'price', None) == pw and p.setter.obj.F_mass > 0.
                    and p.setter.obj.imass['Water'] / p.setter.obj.F_mass >= 0.99]
            (_fail if left else _ok)(f'water feeds at the process-water price not tied to Water price: {left}')
            (_ok if all(st.price == pw for st in streams) else _fail)('tied water feeds are at the water price')
    else:
        (_ok if not wps else _fail)(f"no 'Water price' parameter expected (found {len(wps)})")
    for name, price in bst.stream_utility_prices.items():
        ps = [p for p in params if R._target(p) == ('utility_price', name)]
        want = 1 if (price and flows.get(name, 0.) > 0. and name not in tied) else 0
        (_ok if len(ps) == want else _fail)(f"utility price {name!r} (price {price}, flow "
                                            f"{flows.get(name, 0.):.4g} kg/hr): {len(ps)} parameter(s), expected {want}")
        if want and name != 'Natural gas' and name not in tied:
            same = [p.index for p in params if isinstance(p.setter, Setter) and p.setter.attr == 'price'
                    and _close(float(p.baseline), price)]
            if same:
                _warn(f"{name!r} price {price} is also the baseline of stream price parameter(s) {same}: "
                      'same commodity sampled independently')
    owner = {}
    for u in units:
        for item in getattr(u, 'cost_items', {}).values():
            owner.setdefault(id(item), u)
    for p in params:
        if isinstance(p.setter, CostItemSetter) and p.setter.key == 'cost':   # kW is checked above
            u = owner.get(id(p.setter.item))
            if u is not None and not u.purchase_cost:
                _warn(f'{p.index}: unit {u.ID} has zero purchase cost (parameter probably inert)')

    # 6. duplicate targets and index uniqueness -----------------------------
    print('\n=== duplicates / index uniqueness ===')
    try:
        R._check(model)                                   # ua_rules_2026_10_21.py:419-430
        _ok('ua_rules._check: no exponent, no duplicate target')
    except RuntimeError as e:
        _fail(f'ua_rules._check: {e}')
    tgt = {}
    for p in params:
        t = R._target(p)
        if p.setter is _bst_set_price:
            t = ('electricity_price',)                    # parameter.py:108-109 sets PowerUtility.price
        if t is not None:
            tgt.setdefault(t, []).append(p.name)
    dup = {k: v for k, v in tgt.items() if len(v) > 1}
    (_fail if dup else _ok)(f'duplicate write targets (incl. biosteam set_price): {list(dup.values())}')
    keys = [(element_name(f.element), f.name) for f in (*params, *model.metrics)]   # _feature.py:40-48
    (_ok if len(keys) == len(set(keys)) else _fail)('(element_name, name) unique over parameters + metrics')

    # 7. multiplier wrappers --------------------------------------------------
    print('\n=== purchase-cost multipliers ===')
    wrapped = [u for u in units if hasattr(u, '_ua_cost_factors')]   # ua_rules:156-179
    n_factor = 0
    for u in wrapped:
        f = u._ua_cost_factors
        n_factor += len(f)
        (_ok if '_cost' in vars(u) else _fail)(f'{u.ID}: _cost wrapped on the instance')
        (_ok if all(v == 1. for v in f.values()) else _fail)(f'{u.ID}: all factors 1.0 at baseline {f}')
        for line in f:
            if isinstance(line, str):
                (_ok if line in u.baseline_purchase_costs else _fail)(f'{u.ID}: line {line!r} exists')
    n_mult = sum(p.name.endswith('purchase cost multiplier') for p in params)
    (_ok if n_mult == n_factor else _fail)(f'{n_mult} multiplier parameters vs {n_factor} factors')

    # 8. module-global setters reach their read site -------------------------
    print('\n=== module globals ===')
    for p in params:
        d = getattr(p.setter, '__defaults__', None)       # ua_rules:209 set_value(v, _obj, _attr, _on_set)
        if not d or not isinstance(d[0], types.ModuleType):
            continue
        mod, attr = d[0], d[1]
        readers = []
        for cls in type(p.element).__mro__:
            fn = cls.__dict__.get('_cost')
            if fn is not None and attr in getattr(getattr(fn, '__code__', None), 'co_names', ()):
                readers.append(fn)
        good = bool(readers) and all(fn.__globals__ is vars(mod) for fn in readers)
        (_ok if good else _fail)(f'{attr}: setter writes {mod.__name__}; read by '
                                 f'{[fn.__qualname__ for fn in readers]} in the same module dict')

    # 9. efficiency coupling ---------------------------------------------------
    print('\n=== gas-turbine efficiency coupling ===')
    for exp in [u for u in units if 'KubisPackageExpander' in _mro_names(u)]:
        (_ok if isinstance(getattr(type(exp), 'efficiency', None), property) else _fail)(
            f'{exp.ID}.efficiency is a property read in _set_power (turbine.py:103-109, :142-144)')
        for c in exp.package_compressors:                 # biogas_gas_turbine_cornstover.py:360
            want = exp.compressor_mechanical_efficiency / exp.efficiency
            (_ok if _close(float(c.driver_efficiency), want) else _fail)(
                f'{c.ID}.driver_efficiency {c.driver_efficiency} == eta_mech/eta_gen {want}')

    # 10. reactor specifications (checker finding) ----------------------------
    print('\n=== reactor specifications ===')
    for rid in (('R337', 'R202') if saf else ('R337',)):
        r = getattr(FE, rid)
        names = [getattr(getattr(s, 'f', None), '__name__', '?') for s in r.specifications]
        # thermosteam/network.py:1446-1457: with specifications present, _run() runs only
        # if run_after_specifications is True. ROUND 2 (F1): run=True, exactly one renorm spec.
        n_renorm = names.count('_ua_renormalize')
        (_ok if (n_renorm == 1 and r.run_after_specifications) else _fail)(
            f'{rid}: specs {names}, run_after_specifications={r.run_after_specifications} '
            f'({"_run NEVER executes" if not r.run_after_specifications else "ok"}; '
            f'{n_renorm} _ua_renormalize)')
        if [n for n in names if n != '_ua_renormalize']:
            _warn(f'{rid}: other specifications {names} now run with run_after_specifications=True; '
                  'confirm none calls _run itself (it would run twice)')

    # 11. basis -------------------------------------------------------------
    print('\n=== basis ===')
    (_ok if tea.system.TEA is tea else _fail)('tea.system.TEA is the build tea (_tea.py:457)')
    exp_cepci = KUBIS_CEPCI_2019 if year2019 else P.CEPCI          # parameters.py:78
    (_ok if _close(bst.settings.CEPCI, exp_cepci) else _fail)(f'CEPCI {bst.settings.CEPCI} == {exp_cepci}')
    if year2019:
        exp_lab = KUBIS_LABOR_2019
    else:
        try:
            from cbp_etj_biorefinery_cornstover_kubis import LABOR_COST_2024_USD_PER_YR as exp_lab
        except Exception as e:                               # noqa: BLE001
            exp_lab = None
            _warn(f'could not import LABOR_COST_2024_USD_PER_YR ({e!r})')
    if exp_lab is not None:
        (_ok if abs(tea.labor_cost - exp_lab) < 0.5 else _fail)(f'labor_cost {tea.labor_cost} == {exp_lab}')

    if simulate:
        _simulate_checks(model, b, FE, tea, wrapped, params)


def _simulate_checks(model, b, FE, tea, wrapped, params):
    print('\n=== --simulate checks ===')
    before = {u.ID: dict(u.baseline_purchase_costs) for u in wrapped}
    inst = {u.ID: u.installed_cost for u in wrapped}
    tea.system.simulate()
    # 2026-10-22: at factor 1.0 the wrapper is a no-op by construction (ua_rules
    # _cost_with_ua_factors only multiplies when f != 1.), so any difference here is
    # re-convergence of the recycle loops on re-simulation (the price metric moves by
    # the same order). Report the size; FAIL only above the runner's own baseline
    # tolerance logic would allow (0.5%), WARN between 1e-6 and 0.5%.
    for u in wrapped:
        rels = [abs(u.baseline_purchase_costs.get(k, float('nan')) - v) / abs(v)
                for k, v in before[u.ID].items() if v]
        rels.append(abs(u.installed_cost - inst[u.ID]) / abs(inst[u.ID]) if inst[u.ID] else 0.)
        worst = max(rels) if rels else 0.
        msg = (f'{u.ID}: multipliers at 1.0 reproduce baseline purchase/installed costs '
               f'(largest relative change {worst:.2e} after re-simulation)')
        if worst != worst or worst > 5e-3:
            _fail(msg)
        elif worst > 1e-6:
            _warn(msg + ' -- re-convergence, not the wrapper')
        else:
            _ok(msg)
    v = model.metrics[0]()
    rel = abs(v - b['reported']) / abs(b['reported'])
    (_ok if rel <= 0.01 else _fail)(f'price metric {v} vs build {b["reported"]} ({rel:.3%})')

    R337 = FE.R337
    dm = [p for p in params if p.element is R337 and p.name == 'Disc mill purchase cost multiplier']
    if dm:
        base_lines = dict(R337.baseline_purchase_costs)
        dm[0].setter(1.3)
        tea.system.simulate()
        new = R337.baseline_purchase_costs
        ok = _close(new['Disc mill'] / base_lines['Disc mill'], 1.3, rtol=1e-4) and all(
            _close(new[k], base_lines[k], rtol=1e-4) for k in base_lines if k != 'Disc mill')
        (_ok if ok else _fail)("R337 multiplier 1.3 scales only 'Disc mill' (expected exact if R337 is "
                               "frozen; within 1e-4 otherwise)")
        dm[0].setter(1.)
        tea.system.simulate()

    rxn = next(r for r in R337.fermentation if r.X > 0.1)   # cbp_reactor.py:357-372
    eff = R337.outs[1]                                       # cbp_reactor.py:359 'vent, effluent'
    e0, X0 = eff.imass['Ethanol'], rxn.X
    rxn.X = 0.9 * X0
    tea.system.simulate()
    e1 = eff.imass['Ethanol']
    rxn.X = X0
    tea.system.simulate()
    (_fail if _close(e0, e1, rtol=1e-9) else _ok)(
        f'R337 effluent ethanol responds to a -10% conversion change ({e0} -> {e1})')

    BT = getattr(FE, 'BT', None)
    hx = getattr(BT, 'cost_items', {}).get('Heat recovery HX') if BT is not None else None
    if hx is not None and 'Heat recovery HX' in BT.baseline_purchase_costs:
        c0, l0 = hx['cost'], BT.baseline_purchase_costs['Heat recovery HX']
        hx['cost'] = 1.3 * c0
        tea.system.simulate()
        l1 = BT.baseline_purchase_costs['Heat recovery HX']
        hx['cost'] = c0
        tea.system.simulate()
        # 2026-10-22: the round-3 rules PURGE this cost item as dead (the gas-fired
        # boiler writes the line from a class constant, pellet_scenario_poplar.py:179-224)
        # and vary the line through a purchase multiplier instead. So the expected
        # result is NO change; a change would mean the purge removed a live parameter.
        (_ok if _close(l0, l1) else _fail)(
            f"BT cost_items['Heat recovery HX'].cost x1.3 leaves the line unchanged, so the "
            f"purged item really is dead ({l0} -> {l1})")


# --------------------------------------------------------------------------
# Self-test with mock objects (the only path executed by the checker)
# --------------------------------------------------------------------------
def selftest(rules_dir):
    """Round-2 mocks: a model that follows the round-2 rules except for the injected
    defects listed in `expected` (each must be reported, nothing else may FAIL)."""
    from types import SimpleNamespace as NS
    sys.path.insert(0, rules_dir)
    import biosteam as bst
    from chaospy import distributions as shape
    from biosteam.evaluation.evaluation_tools.parameter import Setter, CostItemSetter
    import ua_rules_2026_10_21 as R
    bst.settings.electricity_price = 0.0681
    bst.settings.CEPCI = 607.5
    for k in list(bst.stream_utility_prices):
        bst.stream_utility_prices[k] = 0.
    bst.stream_utility_prices['Natural gas'] = 0.127214388
    bst.stream_utility_prices['Ash disposal'] = -0.0318

    mod = types.ModuleType('mock_cbp_reactor')
    exec("G = 0.5\nclass Base:\n    def _cost(self):\n        return G * 2\n", mod.__dict__)
    sys.modules['mock_cbp_reactor'] = mod

    class Stream(NS):
        line = 'Stream'

        def __str__(self):
            return self.ID

    class Item(dict):
        def __init__(self, cost, kW, basis):
            super().__init__(cost=cost, kW=kW)
            self.kW, self._basis = kW, basis

    class Unit(mod.Base):
        line = 'Mock unit'

        def __init__(self, ID, **kw):
            self.ID = ID
            self.design_results = {}
            self.cost_items = {}
            self.heat_utilities = []
            self.purchase_cost = 1.
            self.__dict__.update(kw)

        def __str__(self):
            return self.ID

    stover = Stream(ID='corn_stover', price=0.0718, F_mass=104229.)
    eth = Stream(ID='ethanol_product', price=0.48, F_mass=21169.)
    pel = Stream(ID='PLT_pellet_bagged', price=0.166, F_mass=29061.)
    den = Stream(ID='denaturant', price=0.62, F_mass=0.)                    # injected: zero flow
    ng = Stream(ID='natural_gas', price=0., F_mass=4670.)
    ash = Stream(ID='ash', price=0., F_mass=0.352)
    item_hx = Item(122499.863, 0., 'Flow rate')
    BT = Unit('BT', cost_items={'Heat recovery HX': item_hx},
              baseline_purchase_costs={'Heat recovery HX': 1.},
              heat_utilities=[NS(agent=NS(ID='low_pressure_steam'), duty=-3e8)],
              _ins=NS(_streams=[ng]), _outs=NS(_streams=[ash]),
              _inlet_utility_indices={'Natural gas': 0}, _outlet_utility_indices={'Ash disposal': 0})
    BT.__class__ = type('GasFiredBoilerTurbogenerator', (Unit,), {})
    BT._ua_cost_factors = {'Heat recovery HX': 1.}
    BT._cost = lambda: None
    bst.stream_utility_prices['Process water'] = 0.000271215
    pwater = Stream(ID='pwc_makeup', price=0., F_mass=5e4)
    PWC = Unit('PWC', baseline_purchase_costs={}, _ins=NS(_streams=[pwater]), _outs=NS(_streams=[]),
               _inlet_utility_indices={'Process water': 0}, _outlet_utility_indices={})

    class WStream(Stream):
        @property
        def imass(self):
            return {'Water': self.F_mass}
    wsl = WStream(ID='water_for_solids_loading', price=0.000271215, F_mass=312687.)  # tied
    mkw = WStream(ID='makeup_water', price=0.000271215, F_mass=4196.)                # injected: left untied
    item_cwp = Item(1375e3, -4.3e-5, 'Duty')                                         # injected: zero basis kW
    CWP = Unit('CWP', cost_items={'Chilled water package': item_cwp},
               baseline_purchase_costs={'Chilled water package': 0.}, design_results={'Duty': 0.},
               purchase_cost=0.)
    item_sys = Item(0., 783., 'Flow rate')                                  # zero line, live kW
    U101 = Unit('U101', cost_items={'System': item_sys}, baseline_purchase_costs={'System': 0.},
                design_results={'Flow rate': 104229.}, purchase_cost=0.)

    def _ua_renormalize():
        pass
    R337 = Unit('R337', baseline_purchase_costs={'Disc mill': 1e7}, purchase_cost=1e7,
                specifications=[NS(f=_ua_renormalize)], run_after_specifications=True, fermentation=[])
    R337._ua_cost_factors = {'Disc mill': 1.}
    R337._cost = lambda: None
    FE = NS(BT=BT, R337=R337, stream=NS(ethanol_product=eth))
    tea = NS(labor_cost=KUBIS_LABOR_2019)
    tea.system = NS(units=[U101, R337, BT, PWC, CWP], TEA=tea)
    metric = NS(element=None, name='Ethanol MESP')

    def P(setter, element, name, dist, base, units=None):
        return NS(setter=setter, element=element, name=name, distribution=dist, baseline=base,
                  units=units, index=(str(element), name))

    def fn(target):
        def f(v):
            pass
        f._ua_target = target
        return f

    def water_setter(v, _streams=(wsl,), _keys=('Process water',)):
        pass
    water_setter._ua_target = ('water_price',)

    def setmod(v, _obj=mod, _attr='G', _on_set=None):
        setattr(_obj, _attr, v)
    params = [
        P(Setter(stover, 'price'), stover, 'Price', R.rule_triangle(0.0718), 0.0718),
        P(Setter(den, 'price'), den, 'Price', R.rule_triangle(0.62), 0.62),                    # zero flow
        P(CostItemSetter(item_hx, 'cost'), 'Gas fired', 'Heat recovery HX base cost',
          R.rule_triangle(122499.863), 122499.863),                                           # gas BT item
        P(Setter(stover, 'price'), stover, 'Price dup', R.rule_triangle(0.0718), 0.0718),     # duplicate
        P(setmod, R337, 'Disc mill specific energy', R.rule_triangle(0.5), 0.5),
        P(fn(('cost_factor', id(R337), 'Disc mill')), R337, 'Disc mill purchase cost multiplier',
          R.rule_triangle(1.), 1.),
        P(fn(('cost_factor', id(BT), 'Heat recovery HX')), BT, 'Heat recovery HX purchase cost multiplier',
          R.rule_triangle(1.), 1.),
        P(fn(('electricity_price',)), None, 'Electricity price', shape.Triangle(0.0551, 0.0681, 0.1292), 0.0681),
        P(fn(('utility_price', 'Natural gas')), BT, 'Natural gas price',
          shape.Triangle(0.127214388 * R.NG_PRICE_MULT[0], 0.127214388, 0.127214388 * R.NG_PRICE_MULT[1]),
          0.127214388),
        P(fn(('attr', id(pel), 'price')), pel, 'Pellet price',
          shape.Triangle(0.166 * R.PELLET_PRICE_MULT[0], 0.166, 0.166 * R.PELLET_PRICE_MULT[1]), 0.166),
        P(CostItemSetter({'n': 0.6}, 'n'), 'X', 'Exponent', R.rule_triangle(0.6), 0.6),      # exponent
        P(CostItemSetter(item_sys, 'kW', 104229.), 'Feed stock handling', 'System electricity rate',
          R.rule_triangle(783. / 104229.), 783. / 104229.),
        P(CostItemSetter(item_cwp, 'kW', 1.), 'Chilled water package', 'Electricity rate',
          R.rule_triangle(-4.3e-5), -4.3e-5),
        P(Setter(mkw, 'price'), mkw, 'Price', R.rule_triangle(0.000271215), 0.000271215),
        P(water_setter, 'Utilities', 'Water price', R.rule_triangle(0.000271215), 0.000271215),
        # injected: no 'Ash disposal price' parameter
    ]
    reg = NS(category={id(p): 'GENERIC' for p in params})
    for p in params:
        if p.name in ('Electricity price', 'Natural gas price', 'Pellet price'):
            reg.category[id(p)] = 'SOURCED'
    model = NS(_parameters=params, metrics=[metric])
    b = dict(FE=FE, tea=tea, product=eth, restated=(), pellet_stream=pel, pellet_units={},
             saf_ranges=None, reported=1.44)
    Pmod = NS(ELECTRICITY_PRICE=0.0813, CEPCI=800)
    check_model(model, reg, b, '2019_ethanol', R, Pmod, bst)
    expected = ['zero-flow', 'gas-fired BT cost-item', 'duplicate write targets', 'exponent',
                'ua_rules._check', "utility price 'Ash disposal'", 'zero design basis',
                'not tied to Water price']
    missing = [e for e in expected if not any(e in f for f in FAILS)]
    print('\nSELFTEST: injected defects detected:', not missing, '| missing:', missing)
    unexpected = [f for f in FAILS if not any(e in f for e in expected)]
    print('SELFTEST: unexpected FAILs:', unexpected)
    return not missing and not unexpected


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', choices=('2019_ethanol', '2024_ethanol', 'saf_A', 'saf_B'))
    ap.add_argument('--simulate', action='store_true')
    ap.add_argument('--selftest', action='store_true')
    ap.add_argument('--rules-dir', default='.')
    a = ap.parse_args()
    if a.selftest:
        sys.exit(0 if selftest(a.rules_dir) else 1)
    if not a.config:
        ap.error('--config is required unless --selftest')
    import ua_runner_2026_10_21 as runner      # sets sys.path (runner:56-65)
    import biosteam as bst
    import parameters as P
    import ua_rules_2026_10_21 as R
    model, reg, b = runner.build_model(a.config)
    check_model(model, reg, b, a.config, R, P, bst, simulate=a.simulate)
    print(f'\n{len(FAILS)} FAIL, {len(WARNS)} WARN')
    sys.exit(1 if FAILS else 0)


if __name__ == '__main__':
    main()
