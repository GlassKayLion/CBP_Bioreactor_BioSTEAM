# -*- coding: utf-8 -*-
"""
test_splice_accounting.py
=========================

Toy-flowsheet tests for splice_accounting_check.check_facility_accounting.
They prove the detector (a) passes a stock system, (b) FAILS on the exact
Tier A Task 1 bug (BT.agent reassigned to an agent no unit uses), (c) passes
again with the fix, (d) agrees with the cooling tower's own numbers on the
installed BioSTEAM version, (e) catches a stale TEA, (f) does not mutate.

Run (no pytest needed)::

    python test_splice_accounting.py

or with pytest (``pytest test_splice_accounting.py``). Needs only biosteam and
``biorefineries.cellulosic`` (for a chemicals set), like the rest of the model.
"""
from __future__ import annotations

import warnings

warnings.filterwarnings('ignore')

import biosteam as bst
import thermosteam as tmo

from splice_accounting_check import check_facility_accounting


def _elevated_agent():
    P = 4.44 * 101325.0
    T = tmo.Chemical('Water').Tsat(P)
    return bst.UtilityAgent('elevated_toy_steam', phase='g', T=T, P=P,
                            heat_transfer_efficiency=0.95, regeneration_price=0.2378, Water=1)


def _build(with_cwp=True, chilled_user=False):
    """Toy plant: a steam user, a cooling-water user, optional chilled-water user, BT + CT (+ CWP) facilities."""
    from biorefineries.cellulosic import create_cellulosic_ethanol_chemicals
    bst.settings.set_thermo(create_cellulosic_ethanol_chemicals())
    bst.main_flowsheet.clear()
    solids = bst.Stream('solids', Lignin=3000, Water=500, units='kg/hr')
    gas = bst.Stream('gas', CH4=500, CO2=500, units='kg/hr')
    BT = bst.facilities.BoilerTurbogenerator('BT', ins=(solids, gas, 'mk', 'ng', 'lime', 'chem'))
    H = bst.HXutility('H_steam_user', ins=bst.Stream('feed', Water=100000, units='kg/hr', T=298.15),
                      outs='hot', T=393.15)
    C = bst.HXutility('H_cw_user', ins=bst.Stream('feed2', Water=100000, units='kg/hr', T=373.15),
                      outs='cold', T=330.0)
    CT = bst.facilities.CoolingTower('CT')
    path = [H, C]
    if chilled_user:
        path.append(bst.HXutility('H_chill_user', ins=bst.Stream('feed3', Water=50000, units='kg/hr', T=330.0),
                                  outs='chilled', T=300.0))
    facilities = [BT, CT]
    if with_cwp:
        facilities.append(bst.facilities.ChilledWaterPackage('CWP'))
    tea_sys = bst.System('toy', path=tuple(path), facilities=tuple(facilities))
    tea_sys.simulate()
    return tea_sys, BT, CT


def _levels(report, check):
    return [f['level'] for f in report['findings'] if f['check'] == check]


def test_stock_system_passes():
    sys_, BT, CT = _build()
    rep = check_facility_accounting(sys_, verbose=False)
    assert _levels(rep, 'BT_UNRECOGNIZED_AGENT') == ['PASS'], rep['findings']
    assert _levels(rep, 'BT_STEAM_CONSERVATION') == ['PASS'], rep['findings']
    assert _levels(rep, 'CT_CONSERVATION') == ['PASS'], rep['findings']
    assert _levels(rep, 'COOLING_UNRECOGNIZED_AGENT') == ['PASS'], rep['findings']


def test_reproduces_tier_a_task1_bug_and_detects_it():
    sys_, BT, CT = _build()
    agent = _elevated_agent()
    if agent.ID not in {a.ID for a in bst.HeatUtility.heating_agents}:
        bst.HeatUtility.heating_agents.append(agent)
    BT.agent = agent                      # exactly what Tier A Task 1 did
    BT.steam_demand = agent.to_stream()
    sys_.simulate()
    assert 'low_pressure_steam' not in [h.agent.ID for h in BT.heat_utilities if h.agent], \
        'precondition: the BT should have stopped counting low-pressure steam after the reassignment'
    rep = check_facility_accounting(sys_, verbose=False)
    assert 'FAIL' in _levels(rep, 'BT_UNRECOGNIZED_AGENT'), rep['findings']
    try:
        check_facility_accounting(sys_, strict=True, verbose=False)
    except AssertionError as e:
        assert 'low_pressure_steam' in str(e)
    else:
        raise AssertionError('strict=True did not raise on the Task 1 bug')


def test_fix_passes_again():
    sys_, BT, CT = _build()
    agent = _elevated_agent()
    if agent.ID not in {a.ID for a in bst.HeatUtility.heating_agents}:
        bst.HeatUtility.heating_agents.append(agent)
    previous = BT.agent
    BT.agent = agent
    BT.steam_demand = agent.to_stream()
    other = [a for a in BT.other_agents if a.ID != agent.ID]
    if previous.ID not in {a.ID for a in other}:
        other.append(previous)
    BT.other_agents = other               # the fix in the driver
    sys_.simulate()
    rep = check_facility_accounting(sys_, verbose=False)
    bt_bad = [f for f in rep['findings'] if f['check'].startswith('BT') and f['level'] in ('FAIL', 'ERROR')]
    assert not bt_bad, bt_bad     # the CT check is covered separately (it FAILs on BioSTEAM 2.44.x/2.45 by design)
    assert _levels(rep, 'BT_UNRECOGNIZED_AGENT') == ['PASS']
    assert 'low_pressure_steam' in [h.agent.ID for h in BT.heat_utilities if h.agent]


def test_purchased_agent_declaration():
    sys_, BT, CT = _build()
    agent = _elevated_agent()
    if agent.ID not in {a.ID for a in bst.HeatUtility.heating_agents}:
        bst.HeatUtility.heating_agents.append(agent)
    BT.agent = agent
    sys_.simulate()
    rep = check_facility_accounting(sys_, purchased_agents=('low_pressure_steam',), verbose=False)
    assert _levels(rep, 'BT_UNRECOGNIZED_AGENT') == ['PASS'], rep['findings']


def test_cooling_tower_verdict_matches_its_own_numbers():
    sys_, BT, CT = _build()
    rep = check_facility_accounting(sys_, verbose=False)
    flow = abs(CT.heat_utilities[0].flow)
    assert flow > 0, 'toy has no cooling load'
    fr = CT.design_results['Flow rate']
    sized_ok = abs(fr - flow) / flow <= 0.01
    assert _levels(rep, 'CT_FLOW_RATE') == (['PASS'] if sized_ok else ['FAIL']), (fr, flow, rep['findings'])
    if sized_ok:
        assert CT.installed_cost > 0 and CT.power_utility.consumption > 0
    else:  # BioSTEAM 2.44.x/2.45 bug: tower sized at ~0 flow
        assert CT.installed_cost < 1.0 and CT.power_utility.consumption < 1e-3


def test_cooling_agent_version_of_the_bug_is_detected():
    sys_, BT, CT = _build()
    CT.agent = bst.settings.get_cooling_agent('chilled_water')     # the CT no longer serves cooling_water
    rep = check_facility_accounting(sys_, verbose=False)
    fails = [f for f in rep['findings'] if f['check'] == 'COOLING_UNRECOGNIZED_AGENT' and f['level'] == 'FAIL']
    assert fails and "'cooling_water'" in fails[0]['message'], rep['findings']


def test_missing_required_facility_is_a_fail_not_a_skip():
    sys_, BT, CT = _build()
    bare = bst.System('bare', path=sys_.path)          # same units, no facilities
    bare.simulate()
    rep = check_facility_accounting(bare, verbose=False)
    assert 'FAIL' in _levels(rep, 'BT_UNRECOGNIZED_AGENT'), rep['findings']
    assert 'FAIL' in _levels(rep, 'CT_CONSERVATION'), rep['findings']
    assert not rep['ok']


def test_stale_duty_fails_conservation():
    """A process unit resimulated WITHOUT the facilities leaves the BT / CT / CWP behind."""
    sys_, BT, CT = _build(chilled_user=True)
    rep = check_facility_accounting(sys_, verbose=False)
    assert _levels(rep, 'CWP_CONSERVATION') == ['PASS'], rep['findings']      # chilled-water user is balanced
    for u in sys_.units:
        if u.ID in ('H_steam_user', 'H_cw_user', 'H_chill_user'):
            u.ins[0].F_mass = u.ins[0].F_mass * 1.2            # same agents, larger duties
            u.simulate()
    rep = check_facility_accounting(sys_, verbose=False)
    for chk in ('BT_STEAM_CONSERVATION', 'CT_CONSERVATION', 'CWP_CONSERVATION'):
        assert 'FAIL' in _levels(rep, chk), (chk, rep['findings'])


def test_pwc_with_bt_and_ct_does_not_report_false_stale_streams():
    from biorefineries.cellulosic import create_cellulosic_ethanol_chemicals
    bst.settings.set_thermo(create_cellulosic_ethanol_chemicals())
    bst.main_flowsheet.clear()
    BT = bst.facilities.BoilerTurbogenerator('BT', ins=(bst.Stream('s', Lignin=3000, Water=500, units='kg/hr'),
                                                        bst.Stream('g', CH4=500, CO2=500, units='kg/hr'), 'mk', 'ng', 'lime', 'chem'))
    H = bst.HXutility('H1', ins=bst.Stream('f', Water=100000, units='kg/hr', T=298.15), outs='h', T=393.15)
    C = bst.HXutility('H2', ins=bst.Stream('f2', Water=100000, units='kg/hr', T=373.15), outs='c', T=330.0)
    sys_ = bst.System('toy_pwc', path=(H, C), facilities=(BT, bst.facilities.CoolingTower('CT'),
                                                         bst.facilities.ProcessWaterCenter('PWC', None, None)))
    sys_.simulate()
    rep = check_facility_accounting(sys_, verbose=False)
    warns = [f for f in rep['findings'] if f['check'] == 'PWC_CACHE' and f['level'] == 'WARN']
    for f in warns:       # the only WARN allowed here is BioSTEAM 2.44/2.45's known makeup double count
        assert 'double count' in f['message'], f
    assert rep['ok'] or all(f['check'] == 'CT_FLOW_RATE' for f in rep['findings'] if f['level'] in ('FAIL', 'ERROR')), rep['findings']


def test_require_facilities_validation():
    sys_, BT, CT = _build()
    try:
        check_facility_accounting(sys_, require_facilities=('BT', 'XX'), verbose=False)
    except ValueError:
        pass
    else:
        raise AssertionError('unknown require_facilities name was accepted')
    bare = bst.System('bare2', path=sys_.path)
    bare.simulate()
    rep = check_facility_accounting(bare, require_facilities='BT', verbose=False)       # bare string must mean ('BT',)
    assert 'FAIL' in _levels(rep, 'BT_UNRECOGNIZED_AGENT'), rep['findings']


def test_tea_coverage_fail_on_unlisted_costed_unit():
    import types
    unit = types.SimpleNamespace(ID='U_stray', installed_cost=5.0e6, heat_utilities=[])
    fake = types.SimpleNamespace(ID='fake', units=[unit], facilities=(), cost_units=set())
    tea = types.SimpleNamespace(system=fake)
    rep = check_facility_accounting(fake, tea=tea, verbose=False)
    assert 'FAIL' in _levels(rep, 'TEA_COVERAGE'), rep['findings']


def test_process_water_center_stale_cache_is_reported():
    """BioSTEAM's ProcessWaterCenter caches its water-stream list on first run; a water
    consumer added by a later splice is never counted. The check must report it (WARN)."""
    bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)
    bst.main_flowsheet.clear()
    w1 = bst.Stream('water1', Water=1000, units='kg/hr')
    e = bst.Stream('etoh', Ethanol=500, units='kg/hr', price=1.0)
    M1 = bst.Mixer('M1', ins=(w1, e), outs='mix1')
    PWC = bst.facilities.ProcessWaterCenter('PWC', None, None)
    s1 = bst.System('s1', path=(M1,), facilities=(PWC,))
    s1.simulate()
    rep = check_facility_accounting(s1, verbose=False)
    assert 'WARN' not in _levels(rep, 'PWC_CACHE'), rep['findings']
    w2 = bst.Stream('water2', Water=2000, units='kg/hr')            # the "splice"
    M2 = bst.Mixer('M2', ins=(M1 - 0, w2), outs='mix2')
    s2 = bst.System('s2', path=(M1, M2), facilities=(PWC,))
    s2.simulate()
    assert round(PWC.process_water.F_mass) == 1000                   # PWC still thinks 1000, real fresh water is 3000
    rep = check_facility_accounting(s2, verbose=False)
    warns = [f for f in rep['findings'] if f['check'] == 'PWC_CACHE' and f['level'] == 'WARN']
    assert warns and 'water2' in warns[0]['message'], rep['findings']


def test_tea_system_identity():
    sys_, BT, CT = _build()

    class _FakeTEA:
        system = None

    rep = check_facility_accounting(sys_, tea=_FakeTEA(), verbose=False)
    assert 'FAIL' in _levels(rep, 'TEA_COVERAGE'), rep['findings']
    _FakeTEA.system = sys_
    rep = check_facility_accounting(sys_, tea=_FakeTEA(), verbose=False)
    assert 'FAIL' not in _levels(rep, 'TEA_COVERAGE'), rep['findings']


def test_check_is_read_only():
    sys_, BT, CT = _build()

    def snap():
        return (BT.agent.ID, [a.ID for a in BT.other_agents], len(sys_.units),
                round(BT.design_results['Work'], 9), round(CT.design_results['Flow rate'], 9),
                [(u.ID, len(u.heat_utilities)) for u in sys_.units])

    before = snap()
    check_facility_accounting(sys_, verbose=False)
    assert snap() == before


def test_check_errors_are_not_silent():
    import types
    bad = types.SimpleNamespace(ID='bad')          # no .units / .facilities: every check must ERROR, not pass
    rep = check_facility_accounting(bad, verbose=False)
    assert rep['n_error'] >= 1 and not rep['ok'], rep['findings']
    try:
        check_facility_accounting(bad, strict=True, verbose=False)
    except AssertionError:
        pass
    else:
        raise AssertionError('strict=True did not raise when the checks could not run')


if __name__ == '__main__':
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_') and callable(v)]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS  {t.__name__}")
        except Exception as e:
            failed += 1
            print(f"FAIL  {t.__name__}: {type(e).__name__}: {e}")
    print(f"biosteam {bst.__version__}: {len(tests) - failed}/{len(tests)} passed")
    raise SystemExit(1 if failed else 0)
