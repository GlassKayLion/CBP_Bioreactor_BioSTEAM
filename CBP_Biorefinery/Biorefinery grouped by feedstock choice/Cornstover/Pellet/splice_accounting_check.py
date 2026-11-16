# -*- coding: utf-8 -*-
"""
splice_accounting_check.py
==========================

Read-only accounting check for a simulated BioSTEAM system, meant to be called
AFTER every live splice (Tier A, Tier B, WWT splice, pellet scenario) and after
the final simulation. It looks for the class of bug where a facility silently
stops "seeing" a unit, utility or stream after the flowsheet has been edited:

* Tier A Task 1 reassigned ``BT.agent`` to an agent no unit uses, so the
  boiler-turbogenerator (BT) stopped counting every unit's low-pressure steam
  draw (no natural gas bought, MESP understated).
* BioSTEAM 2.44.x ``CoolingTower._design`` sizes the tower from its own, initially
  empty, return stream, so its flow rate is ~0 (capital cost, power and chemicals
  all ~0) even with a large cooling load; fixed in 2.52.
* ``ProcessWaterCenter`` caches the list of water feeds it serves the first time it
  runs, so a water feed added by a later splice is never counted.

The check never simulates and never changes the system, units or streams.

Usage
-----
::

    from splice_accounting_check import check_facility_accounting
    report = check_facility_accounting(tea.system, tea=tea)               # prints a summary
    report = check_facility_accounting(tea.system, tea=tea, strict=True)  # raises on FAIL/ERROR

Levels: PASS, WARN (informational, never raises), FAIL, ERROR (the check itself
broke; treated like FAIL under ``strict``), SKIP (nothing to check).

Declaring intentionally purchased agents
----------------------------------------
A heating or cooling agent that is paid for per unit of duty (not generated or removed by
the BT / cooling tower / chilled-water package) is declared with
``purchased_agents=('agent_ID', ...)``; otherwise it is reported as BT_UNRECOGNIZED_AGENT /
COOLING_UNRECOGNIZED_AGENT (FAIL). ``KNOWN_PURCHASED_AGENTS`` below is always merged in.
"""
from __future__ import annotations

import biosteam as bst

__all__ = ('check_facility_accounting', 'KNOWN_PURCHASED_AGENTS')

_KJ_PER_HR_PER_MW = 3.6e6

# Priced utility agents of the ETJ upgrading section (seen in the A/B baseline records as
# 'cbp_etj_furnace', 'propane', 'chilled_brine', 'cbp_etj_refrigerant'). They are bought per unit of
# duty, so no BT / cooling tower balances them. Edit here if the ETJ section changes.
KNOWN_PURCHASED_AGENTS = ('cbp_etj_furnace', 'propane', 'chilled_brine', 'cbp_etj_refrigerant')
_MIN_DRAW_KJ_PER_HR = 3.6e3   # ignore draws below 1 kW (numerical noise)


# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------
def _is_instance(obj, name):
    cls = getattr(getattr(bst, 'facilities', None), name, None)
    if cls is None:
        raise AttributeError(f"bst.facilities.{name} does not exist in this BioSTEAM version")
    return isinstance(obj, cls)


def _hus(unit):
    return list(getattr(unit, 'heat_utilities', None) or ())


def _duty(hu):
    d = getattr(hu, 'duty', 0.0)
    return float(d) if d is not None else 0.0


def _agent_id(hu):
    ag = getattr(hu, 'agent', None)
    return getattr(ag, 'ID', None) if ag is not None else None


def _duty_by_agent(units):
    """{agent ID: {'net': kJ/hr, 'abs': kJ/hr, 'units': set(unit IDs)}} over ``units``."""
    out = {}
    for u in units:
        for hu in _hus(u):
            aid = _agent_id(hu)
            if aid is None:
                continue
            rec = out.setdefault(aid, {'net': 0.0, 'abs': 0.0, 'units': set()})
            d = _duty(hu)
            rec['net'] += d
            rec['abs'] += abs(d)
            rec['units'].add(u.ID)
    return out


def _mw(x):
    return x / _KJ_PER_HR_PER_MW


def _facilities(system):
    """system.facilities plus any Facility instance found in system.units (e.g. inside subsystems)."""
    seen, out = set(), []
    for f in (*system.facilities, *[u for u in system.units if isinstance(u, bst.Facility)]):
        if id(f) not in seen:
            seen.add(id(f))
            out.append(f)
    return out


def _add(findings, check, level, message):
    findings.append({'check': check, 'level': level, 'message': message})


def _guard(findings, check, fn, *args):
    try:
        fn(findings, *args)
    except Exception as e:  # the check itself broke: never pass silently
        _add(findings, check, 'ERROR', f"check could not run: {e!r}")


def _conservation(findings, check, label, agent_id, by_agent, rel_tol):
    rec = by_agent.get(agent_id)
    if rec is None or rec['abs'] <= 0.0:
        _add(findings, check, 'PASS', f"{label}: no '{agent_id}' duty in the system (nothing to balance).")
        return
    half = rec['abs'] / 2.0  # one-sided magnitude: users' demand == facility's supply
    rel = abs(rec['net']) / half
    msg = (f"{label}: '{agent_id}' net duty over all units incl. facility = {_mw(rec['net']):+.3f} MW "
           f"vs one-sided {_mw(half):.3f} MW (relative {rel * 100:.3f}%, tol {rel_tol * 100:.2f}%).")
    _add(findings, check, 'PASS' if rel <= rel_tol else 'FAIL', msg)


def _process_draws(system, sign):
    """Duty drawn by non-facility units: sign=+1 heating draws (duty>0), -1 cooling draws (duty<0).
    Returns {agent ID: {'kJ': total magnitude, 'units': set of unit IDs}}; draws below 1 kW are ignored."""
    facility_ids = {id(f) for f in _facilities(system)}
    heating_ids = {a.ID for a in bst.HeatUtility.heating_agents}
    out = {}
    for u in system.units:
        if id(u) in facility_ids:
            continue
        for hu in _hus(u):
            aid = _agent_id(hu)
            d = _duty(hu) * sign
            if aid is None or d <= _MIN_DRAW_KJ_PER_HR:
                continue
            if sign < 0 and aid in heating_ids:   # a unit that PRODUCES steam is not a cooling draw
                continue
            rec = out.setdefault(aid, {'kJ': 0.0, 'units': set()})
            rec['kJ'] += d
            rec['units'].add(u.ID)
    return out


# ----------------------------------------------------------------------------
# individual checks
# ----------------------------------------------------------------------------
def _check_bt(findings, system, by_agent, rel_tol, purchased, required):
    bts = [f for f in _facilities(system) if hasattr(f, 'other_agents') and hasattr(f, 'agent')]
    if not bts:
        heating = _process_draws(system, +1)
        unserved = {a: r for a, r in heating.items() if a not in purchased}
        if 'BT' in required and unserved:
            _add(findings, 'BT_UNRECOGNIZED_AGENT', 'FAIL',
                 f"no boiler-turbogenerator-like facility (has .agent/.other_agents) in system.facilities, but units "
                 f"draw heating agents {sorted(unserved)} ({_mw(sum(r['kJ'] for r in unserved.values())):.3f} MW) "
                 f"that nothing supplies.")
        else:
            _add(findings, 'BT_UNRECOGNIZED_AGENT', 'SKIP', 'no boiler-turbogenerator-like facility in system.facilities.')
        return
    for bt in bts:
        recognized = {bt.agent.ID} | {a.ID for a in (bt.other_agents or ())}
        demand = _process_draws(system, +1)
        bad = {a: r for a, r in demand.items() if a not in recognized and a not in purchased}
        if bad:
            for a, r in sorted(bad.items()):
                _add(findings, 'BT_UNRECOGNIZED_AGENT', 'FAIL',
                     f"{bt.ID}: {len(r['units'])} unit(s) draw {_mw(r['kJ']):.3f} MW of heating agent '{a}' that "
                     f"{bt.ID} does not recognize (agent '{bt.agent.ID}', other_agents "
                     f"{sorted(recognized - {bt.agent.ID})}); it is neither supplied by the BT nor declared in "
                     f"purchased_agents. Units: {sorted(r['units'])[:6]}.")
        else:
            _add(findings, 'BT_UNRECOGNIZED_AGENT', 'PASS',
                 f"{bt.ID}: every heating agent drawn by process units ({sorted(demand)}) is recognized by the BT "
                 f"or declared purchased.")
        for a in sorted(recognized):
            if a in demand:
                _conservation(findings, 'BT_STEAM_CONSERVATION', f"{bt.ID} steam", a, by_agent, rel_tol)


def _check_cooling_agents(findings, system, purchased, required):
    """Every cooling agent drawn by process units must be served by a CT / CWP / other facility
    (a facility's .agent) or be declared purchased."""
    served = {f.agent.ID for f in _facilities(system)
              if getattr(f, 'agent', None) is not None and not hasattr(f, 'other_agents')}
    if 'CT' not in required:        # caller says no cooling tower is expected: cooling water is not a finding
        served = served | {'cooling_water'}
    draws = _process_draws(system, -1)
    if not draws:
        _add(findings, 'COOLING_UNRECOGNIZED_AGENT', 'SKIP', 'no cooling draws by process units.')
        return
    bad = {a: r for a, r in draws.items() if a not in served and a not in purchased}
    if bad:
        for a, r in sorted(bad.items()):
            _add(findings, 'COOLING_UNRECOGNIZED_AGENT', 'FAIL',
                 f"{len(r['units'])} unit(s) draw {_mw(r['kJ']):.3f} MW of cooling agent '{a}' that no facility serves "
                 f"(facility agents: {sorted(served)}) and that is not declared in purchased_agents. "
                 f"Units: {sorted(r['units'])[:6]}.")
    else:
        _add(findings, 'COOLING_UNRECOGNIZED_AGENT', 'PASS',
             f"every cooling agent drawn by process units ({sorted(draws)}) is served by a facility or declared purchased.")


def _check_ct(findings, system, by_agent, rel_tol, required):
    cts = [f for f in _facilities(system) if _is_instance(f, 'CoolingTower')]
    if not cts:
        if 'CT' in required and 'cooling_water' in _process_draws(system, -1):
            _add(findings, 'CT_CONSERVATION', 'FAIL',
                 "no CoolingTower in system.facilities, but process units draw 'cooling_water'.")
        else:
            _add(findings, 'CT_CONSERVATION', 'SKIP', 'no CoolingTower in system.facilities.')
        return
    for ct in cts:
        aid = ct.agent.ID
        _conservation(findings, 'CT_CONSERVATION', f"{ct.ID} cooling", aid, by_agent, rel_tol)
        flow = sum(abs(float(h.flow)) for h in _hus(ct) if _agent_id(h) == aid)  # kmol/hr (sign flips on reverse)
        fr = ct.design_results.get('Flow rate')
        if flow <= 0.0:
            _add(findings, 'CT_FLOW_RATE', 'PASS', f"{ct.ID}: no cooling-water flow to size against.")
            continue
        if fr is None:
            _add(findings, 'CT_FLOW_RATE', 'ERROR', f"{ct.ID}: design_results has no 'Flow rate'.")
            continue
        rel = abs(float(fr) - flow) / flow
        level = 'PASS' if rel <= 0.01 else 'FAIL'
        _add(findings, 'CT_FLOW_RATE', level,
             f"{ct.ID}: design 'Flow rate' {float(fr):,.4g} kmol/hr vs cooling-water flow {flow:,.4g} kmol/hr "
             f"(relative difference {rel * 100:.2f}%); installed cost ${ct.installed_cost:,.0f}, "
             f"power {ct.power_utility.consumption:,.1f} kW."
             + ("" if level == 'PASS' else
                f" The tower is not sized to the cooling load it serves (BioSTEAM {bst.__version__}; in 2.44.x/2.45 the "
                f"flow rate is taken from the tower's own empty return stream; fixed in 2.52)."))


def _check_cwp(findings, system, by_agent, rel_tol):
    cwps = [f for f in _facilities(system) if _is_instance(f, 'ChilledWaterPackage')]
    if not cwps:
        _add(findings, 'CWP_CONSERVATION', 'SKIP', 'no ChilledWaterPackage in system.facilities.')
        return
    for cwp in cwps:
        _conservation(findings, 'CWP_CONSERVATION', f"{cwp.ID} chilled water", cwp.agent.ID, by_agent, rel_tol)


def _check_pwc(findings, system):
    pwcs = [f for f in _facilities(system) if _is_instance(f, 'ProcessWaterCenter')]
    if not pwcs:
        _add(findings, 'PWC_CACHE', 'SKIP', 'no ProcessWaterCenter in system.facilities.')
        return
    mol = lambda s: float(s.imol['7732-18-5']) * 18.015  # kg/hr of water
    for pwc in pwcs:
        cached_makeup = pwc.makeup_water_streams
        expected_makeup = [f.makeup_water for f in _facilities(system)
                           if f is not pwc and hasattr(f, 'makeup_water')]
        if cached_makeup is None:
            _add(findings, 'PWC_CACHE', 'WARN', f"{pwc.ID}: makeup_water_streams not cached yet (PWC has not run).")
        else:
            c, e = {s.ID for s in cached_makeup}, {s.ID for s in expected_makeup}
            if c == e:
                _add(findings, 'PWC_CACHE', 'PASS', f"{pwc.ID}: cached makeup-water streams match the facilities' (n={len(c)}).")
            else:
                _add(findings, 'PWC_CACHE', 'WARN',
                     f"{pwc.ID}: cached makeup-water streams differ from the system's facilities: "
                     f"only cached {sorted(c - e)}, only expected {sorted(e - c)}.")
        cached_pw = pwc.process_water_streams
        if cached_pw is None:
            _add(findings, 'PWC_CACHE', 'WARN', f"{pwc.ID}: process_water_streams not cached yet (PWC has not run).")
            continue
        own = {id(s) for s in (*pwc.ins, *pwc.outs)}
        makeup_ids = {id(s) for s in (*(cached_makeup or ()), *expected_makeup)}
        # BioSTEAM 2.44/2.45 leaves facility makeup streams in the PWC's process-water list; 2.52+ removes them.
        # Scan the way the installed PWC does: exclude makeup streams only if its cache already omits them.
        pwc_counts_makeup = any(id(s) in makeup_ids for s in cached_pw)
        skip = own if pwc_counts_makeup else (own | makeup_ids)
        fresh = [s for s in bst.get_fresh_process_water_streams() if id(s) not in skip]
        cached_ids = {id(s) for s in cached_pw}
        fresh_ids = {id(s) for s in fresh}
        stale = [s for s in cached_pw if id(s) not in fresh_ids]
        missing = [s for s in fresh if id(s) not in cached_ids]
        if not stale and not missing:
            _add(findings, 'PWC_CACHE', 'PASS',
                 f"{pwc.ID}: cached process-water streams match a fresh scan of the flowsheet registry (n={len(cached_pw)}).")
        else:
            _add(findings, 'PWC_CACHE', 'WARN',
                 f"{pwc.ID}: process_water_streams cache differs from a fresh scan of unpriced pure-water feeds. "
                 f"Cached but no longer matching (stale): {[(s.ID, round(mol(s))) for s in stale][:8]}; "
                 f"fresh but not cached (missing): {[(s.ID, round(mol(s))) for s in missing][:8]} (water kg/hr). "
                 f"Informational: confirm which set the PWC should use.")
        dbl = [s for s in cached_pw if id(s) in makeup_ids]
        if dbl:
            _add(findings, 'PWC_CACHE', 'WARN',
                 f"{pwc.ID}: facility makeup-water streams are also counted as process water (double count; BioSTEAM "
                 f"{bst.__version__}, fixed upstream in 2.52): {[(s.ID, round(mol(s))) for s in dbl][:6]} (water kg/hr).")


def _check_tea(findings, system, tea):
    if tea is None:
        _add(findings, 'TEA_COVERAGE', 'SKIP', 'no tea passed.')
        return
    if getattr(tea, 'system', None) is not system:
        _add(findings, 'TEA_COVERAGE', 'FAIL',
             f"tea.system ({getattr(getattr(tea, 'system', None), 'ID', None)!r}) is not the checked system "
             f"({getattr(system, 'ID', None)!r}); the TEA may be pricing a stale system.")
    else:
        _add(findings, 'TEA_COVERAGE', 'PASS', f"tea.system is the checked system ({system.ID!r}).")
    cost_ids = {id(u) for u in system.cost_units}
    missing = []
    for u in system.units:
        ic = getattr(u, 'installed_cost', 0.0) or 0.0
        if (ic != ic or ic > 0.0) and id(u) not in cost_ids:   # NaN (ic != ic) counts as missing too
            missing.append(u)
    if missing:
        _add(findings, 'TEA_COVERAGE', 'FAIL',
             f"{len(missing)} unit(s) with installed cost > 0 (or NaN) are not in system.cost_units: "
             f"{[(u.ID, getattr(u, 'installed_cost', None)) for u in missing][:8]}.")
    else:
        _add(findings, 'TEA_COVERAGE', 'PASS', "every unit with an installed cost is in system.cost_units.")


# ----------------------------------------------------------------------------
# public entry point
# ----------------------------------------------------------------------------
def check_facility_accounting(system, tea=None, *, rel_tol=0.005, purchased_agents=(),
                              require_facilities=('BT', 'CT'), strict=False, verbose=True):
    """Check that facilities account for every unit's utilities in ``system`` (read-only).

    Parameters
    ----------
    system : bst.System
        Already-simulated system (this function does not simulate).
    tea : TEA, optional
        If given, TEA coverage is checked too.
    rel_tol : float
        Relative imbalance allowed in the per-agent duty balances (default 0.5 %).
    purchased_agents : iterable of str
        Heating/cooling agent IDs that are intentionally paid for per unit of duty rather than
        supplied/removed by a facility. ``KNOWN_PURCHASED_AGENTS`` is always merged in.
    require_facilities : iterable of {'BT', 'CT'}
        A missing required facility is a FAIL when process units draw the agents it serves.
    strict : bool
        Raise AssertionError listing every FAIL/ERROR finding.
    verbose : bool
        Print one line per finding.

    Returns
    -------
    dict with 'findings' (list of dicts), 'n_fail', 'n_error', 'n_warn', 'ok' (no FAIL/ERROR),
    and 'net_duty_MW_by_agent'.
    """
    if isinstance(purchased_agents, str):
        purchased_agents = (purchased_agents,)
    purchased = set(purchased_agents or ()) | set(KNOWN_PURCHASED_AGENTS)
    if isinstance(require_facilities, str):
        require_facilities = (require_facilities,)
    required = set(require_facilities or ())
    unknown = required - {'BT', 'CT'}
    if unknown:
        raise ValueError(f"require_facilities accepts only 'BT' and 'CT'; got {sorted(unknown)}")
    findings = []
    by_agent = None
    try:
        by_agent = _duty_by_agent(system.units)
    except Exception as e:
        _add(findings, 'SETUP', 'ERROR', f"could not tabulate heat utilities: {e!r}")
    if by_agent is not None:    # later checks are meaningless without the duty table
        _guard(findings, 'BT', _check_bt, system, by_agent, rel_tol, purchased, required)
        _guard(findings, 'COOLING_UNRECOGNIZED_AGENT', _check_cooling_agents, system, purchased, required)
        _guard(findings, 'CT', _check_ct, system, by_agent, rel_tol, required)
        _guard(findings, 'CWP', _check_cwp, system, by_agent, rel_tol)
        _guard(findings, 'PWC_CACHE', _check_pwc, system)
        _guard(findings, 'TEA_COVERAGE', _check_tea, system, tea)

    n = {lvl: sum(1 for f in findings if f['level'] == lvl) for lvl in ('FAIL', 'ERROR', 'WARN')}
    report = {
        'findings': findings,
        'n_fail': n['FAIL'], 'n_error': n['ERROR'], 'n_warn': n['WARN'],
        'ok': n['FAIL'] == 0 and n['ERROR'] == 0,
        'net_duty_MW_by_agent': {a: _mw(r['net']) for a, r in (by_agent or {}).items()},
    }
    if verbose:
        print(f"  [splice accounting check] system {getattr(system, 'ID', '?')!r}: "
              f"{n['FAIL']} FAIL, {n['ERROR']} ERROR, {n['WARN']} WARN")
        for f in findings:
            print(f"    [{f['level']:5s}] {f['check']}: {f['message']}")
    if strict and not report['ok']:
        bad = [f"{f['check']}: {f['message']}" for f in findings if f['level'] in ('FAIL', 'ERROR')]
        raise AssertionError("splice accounting check failed:\n  " + "\n  ".join(bad))
    return report
