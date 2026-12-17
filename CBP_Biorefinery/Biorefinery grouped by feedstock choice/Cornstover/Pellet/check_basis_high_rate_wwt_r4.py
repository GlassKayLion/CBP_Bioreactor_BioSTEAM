# -*- coding: utf-8 -*-
"""
check_basis_high_rate_wwt_r4.py -- independent checker, round 4 (Shoener 2014 escalation).

EXECUTION STATUS: written by the checker 2026-12-17. Executed by the checker on the SCRATCH
Pellet copy (biosteam 2.44.3, venv39) for: ethanol esc, ethanol noesc, saf_b esc (logs
log_exec_*.txt next to this file). Also smoke-run against mock objects (mock_smoke_r4.py).
It has NOT been run in Kay's own environment / live repo.

Usage (from the Pellet folder):  python -B check_basis_high_rate_wwt_r4.py ethanol|saf_b esc|noesc
Builds once (one build per process), then prints the basis table from LIVE objects and
asserts every value the round-4 change touched.

Traced objects / attributes (biosteam 2.44.3 unless noted):
  * bst.CE is the live CEPCI: _settings.py:59-64 (settings.CEPCI setter writes bst.CE).
  * CEPCI_by_year[2014] = 576: units/design_tools/cost_index.py:50.
  * AnMBR._cost assigns (not accumulates) every line: membrane_bioreactor.py:700-759.
  * PolishingFilter._cost assigns every line: polishing_filter.py:380-402.
  * cost_pump(unit) -> (pumps, building): wastewater/high_rate/utils.py:192-225.
  * BeltThickener 'Thickeners' = 4000*N: sludge_handling.py:166.
  * Unit._summary calls self._cost() then self._load_costs(): _unit.py:955-964;
    installed = Cpb*(F_BM+F-1): _unit.py:740; aux ' - ' lines added in _load_costs: _unit.py:772-800.
  * Unit._setup clears baseline_purchase_costs: _unit.py:805-817.
  * SHOENER_ITEMS / SHOENER_COST_YEAR / report['shoener_CE_ref']: high_rate_wwt_splice.py:116-120, 290-293.
"""
import sys, io, contextlib, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, '.')

EXPECT = {  # (price USD/gal, TCI MM USD, live WWT installed MM USD); tolerances below
    ('ethanol', True): (1.2667, 434.1, 41.10),
    ('ethanol', False): (1.2552, 428.5, 37.75),   # = round-3 numbers
    ('saf_b', True): (4.1673, 507.9, 41.56),
}
FAILS = []


def check(cond, msg):
    print(('  OK   ' if cond else '  FAIL ') + msg)
    if not cond:
        FAILS.append(msg)


def close(a, b, rtol=1e-6, atol=1e-6):
    return abs(a - b) <= max(atol, rtol * max(abs(a), abs(b)))


def raw_costs(u, cost_pump):
    """Unescalated BioSTEAM formulas, recomputed from design_results (file:line above)."""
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


def verify(FE, report, esc, bst, CEPCI_by_year, cost_pump, SHOENER_ITEMS):
    print('\nBASIS (live objects)')
    print(f'  bst.CE = {bst.CE}   CEPCI_by_year[2014] = {CEPCI_by_year[2014]}')
    check(close(CEPCI_by_year[2014], 576), 'CEPCI_by_year[2014] == 576 (CE mag. annual 2014 = 576.1)')
    check(report.get('escalate_shoener_2014') is esc, f"report escalate flag == {esc}")
    if esc:
        check(report.get('shoener_CE_ref') == CEPCI_by_year[2014], "report['shoener_CE_ref'] == 576")
    factor = bst.CE / CEPCI_by_year[2014] if esc else 1.0
    print(f'  escalation factor applied = {factor:.6f}')
    for uid in ('R602', 'R603'):
        u = FE.unit[uid]
        C = u.baseline_purchase_costs
        raw = raw_costs(u, cost_pump)
        for k, v in raw.items():
            exp = v * (factor if k in SHOENER_ITEMS[uid] else 1.0)
            print(f'  {uid:5} {k:22} raw {v:14,.1f}  live {C[k]:14,.1f}  F_BM {u.F_BM.get(k)}')
            check(close(C[k], exp), f'{uid} {k} == raw x {factor if k in SHOENER_ITEMS[uid] else 1.0:.6f}')
        for k in ('Pump building', 'Pump excavation'):
            check(C.get(k, 0.) == 0., f'{uid} {k} == 0 (switched off; not escalated)')
        for k, Cpb in C.items():  # F_BM applied AFTER escalation (_unit.py:740)
            if ' - ' in k:
                continue
            F = u.F_D.get(k, 1.) * u.F_P.get(k, 1.) * u.F_M.get(k, 1.)
            check(close(u.installed_costs[k], Cpb * (u.F_BM[k] + F - 1.)), f'{uid} installed[{k}] = Cpb*(F_BM+F-1)')
        for name, aux in u.get_auxiliary_units_with_names():  # aux lines untouched
            for i, v in aux.baseline_purchase_costs.items():
                j = ' - '.join([name.capitalize().replace('_', ' '), i])
                if j in C:
                    check(close(C[j], v), f'{uid} aux line {j!r} == aux unit value (not escalated)')
    s602 = FE.unit['S602']
    check(close(s602.baseline_purchase_costs['Thickeners'], 4000 * s602.design_results['Number of thickeners']),
          'S602 Thickeners == 4000*N (not escalated)')
    # No compounding: extra _cost calls without _setup must not change the escalated lines.
    for uid in ('R602', 'R603'):
        u = FE.unit[uid]
        before = dict(u.baseline_purchase_costs)
        u._cost(); u._cost()
        check(all(close(u.baseline_purchase_costs[k], before[k]) for k in SHOENER_ITEMS[uid] if k in before),
              f'{uid}: two extra _cost() calls do not compound the escalation')


def main():
    cfg = sys.argv[1] if len(sys.argv) > 1 else 'ethanol'
    esc = (sys.argv[2] if len(sys.argv) > 2 else 'esc') == 'esc'
    import biosteam as bst
    from biosteam.units.design_tools.cost_index import CEPCI_by_year
    from biosteam.wastewater.high_rate.utils import cost_pump
    import run_high_rate_wwt_2024 as d
    import high_rate_wwt_splice as hr
    with contextlib.redirect_stdout(io.StringIO()):
        r = d.solve(cfg, escalate_shoener_2014=esc)
    pr = r['pellet_result']
    FE, tea, w = pr['F'], pr['tea'], r['wwt_splice_report']
    price = r['ethanol_MESP_gal_after_full_scenario_ii'] if cfg == 'ethanol' else r['MSSP_gal']
    units = set(tea.system.units)
    wwt_live = sum(FE.unit[i].installed_cost for i in w['new_unit_ids'] if FE.unit[i] in units) / 1e6
    print(f'{cfg} esc={esc}: price {price:.4f}  TCI {tea.TCI/1e6:.2f}  WWT installed (live) {wwt_live:.2f} MM USD')
    exp = EXPECT.get((cfg, esc))
    if exp:
        check(abs(price - exp[0]) <= 6e-4, f'price {price:.4f} ~ {exp[0]} (writer)')
        check(abs(tea.TCI / 1e6 - exp[1]) <= 0.15, f'TCI {tea.TCI/1e6:.2f} ~ {exp[1]} (writer)')
        check(abs(wwt_live - exp[2]) <= 0.02, f'WWT installed {wwt_live:.2f} ~ {exp[2]} (writer)')
    verify(FE, w, esc, bst, CEPCI_by_year, cost_pump, hr.SHOENER_ITEMS)
    print('\nRESULT:', 'ALL OK' if not FAILS else f'{len(FAILS)} FAIL(S)')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
