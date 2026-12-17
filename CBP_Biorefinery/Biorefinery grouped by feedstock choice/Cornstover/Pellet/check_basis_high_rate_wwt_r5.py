# -*- coding: utf-8 -*-
"""
check_basis_high_rate_wwt_r5.py -- independent checker, round 5 (parallel digestion +
stoichiometric IC sludge), superseding check_basis_high_rate_wwt_r4.py.

EXECUTION STATUS: written by the checker 2026-12-17. It has NOT been executed in Kay's own
environment / live repo. The checker ran it on the SCRATCH Pellet copy (biosteam 2.44.3,
venv39) -- see log_exec_r5_*.txt next to this file -- and smoke-ran it against mock objects
(mock_smoke_r5.py). Run it yourself before relying on it.

Usage (from the Pellet folder; one build per process):
    python -B check_basis_high_rate_wwt_r5.py ethanol|saf_b [esc|noesc] [parallel|series]
Builds once with run_high_rate_wwt_2024.solve, then checks LIVE objects:
  A. price / TCI / WWT installed cost against the writer's numbers (EXPECT, tolerances below);
  B. round-4 Shoener-2014 escalation (unchanged from r4);
  C. round-5 reactions: parallel set structure, each set applied exactly once per _run,
     independent recomputation of the IC outlets, R601/R602 mass balance, thermo restored.

Traced objects / attributes (biosteam 2.44.3):
  * InternalCirculationRx._refresh_rxns builds two series sets: internal_circulation_rx.py:138-146;
    lumped _run applies them at :182-183 and :198-200, overwrites WWTsludge :205-206, decay :207-215;
    q_Qw default 0.01 :92; q_Qw setter :369-374 (plain validated property, takes effect).
  * AnMBR._refresh_rxns = InternalCirculationRx._refresh_rxns: membrane_bioreactor.py:183;
    called at :238 (init) and by the biodegradability setter (:1290; bd_fix.py:30 in Pellet);
    _run applies growth_rxns then biogas_rxns: :344-345; growth_rxns/biogas_rxns are read-only
    properties returning _growth_rxns/_biogas_rxns: :1314-1326 (instance attributes, so the
    splice's post-hoc assignment takes effect).
  * get_digestion_rxns(stream, BD, X_biogas, X_growth, biomass_ID): high_rate/utils.py:452-494
    (X = BD*X_biogas and BD*X_growth per chemical; returns [] if <= 1 reaction).
  * Splice: IC_WASTE_FRACTION, _NoReaction, _parallel_digestion_rxns, _make_digestion_parallel,
    _make_ic_stoichiometric: high_rate_wwt_splice.py:176-238; applied at :397-406 before
    _use_own_thermo (:158-173, wrapper keeps the original in __kwdefaults__['_method']).
  * Round-4 items: bst.CE (_settings.py:59-64), CEPCI_by_year[2014] = 576 (cost_index.py:50),
    AnMBR._cost / PolishingFilter._cost assign every line (membrane_bioreactor.py:700-759,
    polishing_filter.py:380-402), cost_pump (utils.py:192-225), Thickeners = 4000*N
    (sludge_handling.py:166), installed = Cpb*(F_BM+F-1) (_unit.py:740).
"""
import sys, io, contextlib, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, '.')

# (price USD/gal, TCI MM USD, live WWT installed MM USD) -- writer's numbers, reproduced by
# the checker on the scratch copy 2026-12-17 (ethanol/saf_b esc x parallel/series).
EXPECT = {
    ('ethanol', True, True): (1.2522, 427.0, 36.77),
    ('ethanol', True, False): (1.2667, 434.1, 41.10),   # = round-4 numbers
    ('saf_b', True, True): (4.1289, 500.7, 37.21),
    ('saf_b', True, False): (4.1673, 507.9, 41.56),     # = round-4 numbers
}
FAILS = []


def check(cond, msg):
    print(('  OK   ' if cond else '  FAIL ') + msg)
    if not cond:
        FAILS.append(msg)


def close(a, b, rtol=1e-6, atol=1e-6):
    return abs(a - b) <= max(atol, rtol * max(abs(a), abs(b)))


# ----------------------------------------------------------------- B. round-4 escalation
def raw_costs(u, cost_pump):
    D = u.design_results
    r = {'Wall concrete': D['Wall concrete [ft3]'] / 27 * 650,
         'Slab concrete': D['Slab concrete [ft3]'] / 27 * 350,
         'Pumps': cost_pump(u)[0],
         'Degassing membrane': 10000 * D['Degassing membrane']}
    if 'Packing LDPE [m3]' in D:
        r['Packing LDPE'] = 195 * D['Packing LDPE [m3]']
        r['Packing HDPE'] = 195 * D['Packing HDPE [m3]']
    if type(u).__name__ == 'AnMBR':
        r['Membrane'] = u.membrane_unit_cost * D['Membrane [m3]'] / 0.09290
    return r


def verify_escalation(FE, report, esc, bst, CEPCI_by_year, cost_pump, SHOENER_ITEMS):
    print('\nB. ESCALATION (live objects)')
    check(close(CEPCI_by_year[2014], 576), 'CEPCI_by_year[2014] == 576')
    check(report.get('escalate_shoener_2014') is esc, f'report escalate flag == {esc}')
    factor = bst.CE / CEPCI_by_year[2014] if esc else 1.0
    print(f'  bst.CE {bst.CE}; escalation factor {factor:.6f}')
    for uid in ('R602', 'R603'):
        u = FE.unit[uid]
        C = u.baseline_purchase_costs
        for k, v in raw_costs(u, cost_pump).items():
            f = factor if k in SHOENER_ITEMS[uid] else 1.0
            check(close(C[k], v * f), f'{uid} {k}: live {C[k]:,.1f} == raw {v:,.1f} x {f:.6f}')
        for k, Cpb in C.items():
            if ' - ' in k:
                continue
            F = u.F_D.get(k, 1.) * u.F_P.get(k, 1.) * u.F_M.get(k, 1.)
            check(close(u.installed_costs[k], Cpb * (u.F_BM[k] + F - 1.)), f'{uid} installed[{k}] = Cpb*(F_BM+F-1)')
    s602 = FE.unit['S602']
    check(close(s602.baseline_purchase_costs['Thickeners'], 4000 * s602.design_results['Number of thickeners']),
          'S602 Thickeners == 4000*N (not escalated)')
    for uid in ('R602', 'R603'):
        u = FE.unit[uid]
        before = dict(u.baseline_purchase_costs)
        u._cost(); u._cost()
        check(all(close(u.baseline_purchase_costs[k], before[k]) for k in SHOENER_ITEMS[uid] if k in before),
              f'{uid}: two extra _cost() calls do not compound the escalation')


# ----------------------------------------------------------------- C. round-5 reactions
class Counter:
    """Counts calls of a reaction set (or of the splice's rxn factory) without changing it."""
    def __init__(self, inner, key, calls):
        self.inner, self.key, self.calls = inner, key, calls

    def __call__(self, *a, **k):
        self.calls[self.key] = self.calls.get(self.key, 0) + 1
        return self.inner(*a, **k)

    def __getattr__(self, n):
        return getattr(self.inner, n)


def parallel_set_table(rx, bd, Y_biomass, Y_biogas):
    """{reactant: {'growth': X, 'biogas': X, 'n': count}} from a ParallelReaction."""
    iS = rx.chemicals.index('WWTsludge')
    out = {}
    for i, (k, X) in enumerate(zip(rx.reactants, rx.X)):
        kind = 'growth' if rx._stoichiometry[i][iS] > 0 else 'biogas'
        d = out.setdefault(k, {'n': 0})
        d['n'] += 1
        d[kind] = float(X)
    bad = [k for k, d in out.items()
           if d['n'] != 2 or not close(d.get('growth', -1), bd[k] * Y_biomass, 1e-12, 1e-12)
           or not close(d.get('biogas', -1), bd[k] * Y_biogas, 1e-12, 1e-12)]
    return out, bad


def verify_reactions(FE, report, par, bst, hr, np):
    print('\nC. REACTIONS (live objects)')
    ic, an = FE.unit['R601'], FE.unit['R602']
    plant = bst.settings.thermo
    check(report.get('parallel_digestion') is par, f"report['parallel_digestion'] == {par}")
    print(f"  report['ic_run'] = {report.get('ic_run')!r}")
    gain = lambda u: sum(s.F_mass for s in u.outs) - sum(s.F_mass for s in u.ins)
    g601, g602 = gain(ic), gain(an)
    print(f'  mass out-in: R601 {g601:.4f}  R602 {g602:.4f} kg/h')
    check(abs(g602) < 5., 'R602 |out-in| < 5 kg/h (pre-existing -2.9 kg/h, unchanged by round 5)')
    run_fn = ic.__dict__.get('_run')
    inner = (getattr(run_fn, '__kwdefaults__', None) or {}).get('_method', run_fn)
    print(f'  R601 instance _run -> {getattr(inner, "__qualname__", inner)}')
    if not par:
        check('_fix_ic_double_biogas' in getattr(run_fn, '__qualname__', ''), 'series: R601 _run = duplicate-biogas fix wrapper')
        check(type(an._growth_rxns).__name__ == 'ParallelReaction', 'series: AnMBR growth set is BioSTEAM\'s')
        return
    check('_make_ic_stoichiometric' in getattr(inner, '__qualname__', ''), 'R601 _run = stoichiometric run, thermo-wrapped')
    check(ic.method == 'lumped' and close(ic.q_Qw, hr.IC_WASTE_FRACTION) and close(hr.IC_WASTE_FRACTION, 0.01),
          'R601 method lumped, q_Qw == IC_WASTE_FRACTION == 0.01')
    check(abs(g601) <= 1e-6 * sum(s.F_mass for s in ic.ins), 'R601 conserves mass (|out-in| <= 1e-6 relative)')
    bst.settings.set_thermo(ic.thermo)
    try:
        rx = hr._parallel_digestion_rxns(ic)
        tab, bad = parallel_set_table(rx, ic.biodegradability, ic.Y_biomass, ic.Y_biogas)
        print(f'  parallel set: {len(tab)} reactants, {len(rx.X)} reactions; e.g. {list(tab.items())[:2]}')
        check(not bad, f'every reactant: one growth (BD*Y_biomass) + one biogas (BD*Y_biogas) reaction; bad={bad[:5]}')
        check(type(an._growth_rxns) is hr._NoReaction, 'AnMBR _growth_rxns is the no-op _NoReaction')
        b = an._biogas_rxns
        check(tuple(b.reactants) == tuple(rx.reactants) and np.allclose(b.X, rx.X)
              and np.allclose(b._stoichiometry, rx._stoichiometry), 'AnMBR _biogas_rxns == the parallel set')
        # Independent recomputation of the IC outlets (copy -> parallel set -> degas -> 1%/99%).
        inf = ic.ins[0].copy()
        rx(inf.mol)
        gases = [c.ID for c in inf.chemicals if c.locked_state == 'g']
        gas = inf.imass[gases].copy()
        inf.imass[gases] = 0.
        check(np.allclose(gas, ic.outs[0].imass[gases]), 'R601 biogas == independent recomputation')
        check(np.allclose(inf.mol * hr.IC_WASTE_FRACTION, ic.outs[2].mol), 'R601 waste == 1% of reacted, degassed influent')
        check(np.allclose(inf.mol * (1 - hr.IC_WASTE_FRACTION), ic.outs[1].mol), 'R601 effluent == 99%')
    finally:
        bst.settings.set_thermo(plant)
    # Exactly-once application: re-run both units with counters (re-running is idempotent).
    calls = {}
    orig = hr._parallel_digestion_rxns
    og, ob = ic._growth_rxns, ic._biogas_rxns
    ag, ab = an._growth_rxns, an._biogas_rxns
    before = [s.mol.copy() for u in (ic, an) for s in u.outs]
    try:
        hr._parallel_digestion_rxns = lambda unit: Counter(orig(unit), 'ic_parallel', calls)
        ic._growth_rxns, ic._biogas_rxns = Counter(og, 'ic_series_growth', calls), Counter(ob, 'ic_series_biogas', calls)
        an._growth_rxns, an._biogas_rxns = Counter(ag, 'an_noop', calls), Counter(ab, 'an_parallel', calls)
        ic._run(); an._run()
    finally:
        hr._parallel_digestion_rxns = orig
        ic._growth_rxns, ic._biogas_rxns, an._growth_rxns, an._biogas_rxns = og, ob, ag, ab
    after = [s.mol.copy() for u in (ic, an) for s in u.outs]
    print(f'  calls during one re-run of R601 and R602: {calls}')
    check(calls.get('ic_parallel') == 1 and not calls.get('ic_series_growth') and not calls.get('ic_series_biogas'),
          'R601: parallel set applied once, BioSTEAM series sets not applied')
    check(calls.get('an_parallel') == 1 and calls.get('an_noop', 0) <= 1, 'R602: parallel set applied once (+ no-op growth)')
    check(all(np.allclose(a, b) for a, b in zip(before, after)), 're-run reproduces the solved outlets')
    check(bst.settings.thermo is plant, 'global thermo is the plant thermo after the checks')


def main():
    args = sys.argv[1:]
    cfg = args[0] if args else 'ethanol'
    esc = 'noesc' not in args
    par = 'series' not in args
    import numpy as np
    import biosteam as bst
    from biosteam.units.design_tools.cost_index import CEPCI_by_year
    from biosteam.wastewater.high_rate.utils import cost_pump
    import run_high_rate_wwt_2024 as d
    import high_rate_wwt_splice as hr
    with contextlib.redirect_stdout(io.StringIO()):
        r = d.solve(cfg, escalate_shoener_2014=esc, parallel_digestion=par)
    pr = r['pellet_result']
    FE, tea, w = pr['F'], pr['tea'], r['wwt_splice_report']
    price = r['ethanol_MESP_gal_after_full_scenario_ii'] if cfg == 'ethanol' else r['MSSP_gal']
    units = set(tea.system.units)
    wwt_live = sum(FE.unit[i].installed_cost for i in w['new_unit_ids'] if FE.unit[i] in units) / 1e6
    print(f'{cfg} esc={esc} parallel={par}: price {price:.4f}  TCI {tea.TCI/1e6:.2f}  WWT installed {wwt_live:.2f} MM USD')
    print('\nA. HEADLINE NUMBERS')
    exp = EXPECT.get((cfg, esc, par))
    if exp:
        check(abs(price - exp[0]) <= 6e-4, f'price {price:.4f} ~ {exp[0]}')
        check(abs(tea.TCI / 1e6 - exp[1]) <= 0.15, f'TCI {tea.TCI/1e6:.2f} ~ {exp[1]}')
        check(abs(wwt_live - exp[2]) <= 0.02, f'WWT installed {wwt_live:.2f} ~ {exp[2]}')
    else:
        print('  (no expected numbers for this combination)')
    verify_escalation(FE, w, esc, bst, CEPCI_by_year, cost_pump, hr.SHOENER_ITEMS)
    verify_reactions(FE, w, par, bst, hr, np)
    print('\nRESULT:', 'ALL OK' if not FAILS else f'{len(FAILS)} FAIL(S)')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
