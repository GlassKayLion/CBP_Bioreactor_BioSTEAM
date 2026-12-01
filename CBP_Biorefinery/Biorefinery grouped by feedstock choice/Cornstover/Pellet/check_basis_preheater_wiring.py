#!/usr/bin/env python3
"""
check_basis_preheater_wiring.py -- independent checker for the 2026-12-01
recycled-water preheater wiring in tier_b_live_splice_cornstover.py
(apply_tier_b_live_splice, lines 1046-1116 of the edited file,
md5 51ec32c810be384247379d173a9a4ba1).

EXECUTION STATUS: executed by the checker on the user's machine against a
scratch copy of the full tree ($HOME/work/new, SAF configuration B,
biosteam 2.44.3 / thermosteam 0.42.2); see the checker report for the output.
It writes no files.

Usage, after building (any configuration that runs apply_tier_b_live_splice):
    from check_basis_preheater_wiring import check
    check(system=tea.system, FE=F)                 # wiring + balances only
    check(system=tea.system, FE=F, perturb=True)   # also re-simulates with
                                                   # stover +/-10% and solids
                                                   # loading 0.15, then restores
Or standalone (builds SAF config B; run from the Pellet folder):
    python check_basis_preheater_wiring.py

Raises AssertionError listing every failed check. No random numbers are used.
"""
import sys

_ID = 'T6_LiveFeedwaterPreheater'
T_IN_K = 306.15    # recovered_steam_train_cornstover.py:281 (T_RECYCLED_WATER_IN)
T_OUT_K = 323.15   # recovered_steam_train_cornstover.py:286 (T_RECYCLED_WATER_OUT)


def _rel(a, b):
    return abs(a - b) / max(abs(a), abs(b), 1e-12)


def check(system, FE, perturb=False, verbose=True):
    import biosteam as bst
    fails, notes = [], []

    def ok(cond, msg):
        (notes if cond else fails).append(('PASS ' if cond else 'FAIL ') + msg)

    units = list(system.units)
    T = {}
    for u in units:
        T.setdefault(u.ID, []).append(u)
    # --- presence / absence (tier_b_live_splice_cornstover.py:1077-1081, :1109, :1342)
    ok(len(T.get(_ID, [])) == 1, f'{_ID} appears exactly once in system.units '
       f'(found {len(T.get(_ID, []))})')
    ok(len(units) == len(set(map(id, units))), 'no duplicate unit objects in system.units')
    ok(f'{_ID}_Split' not in T, 'old diagnostic splitter T6_LiveFeedwaterPreheater_Split absent')
    for old in ('PastPump', 'PastHX'):
        ok(old not in T, f'removed unit {old} absent from system')
    if fails and len(T.get(_ID, [])) != 1:
        raise AssertionError('\n'.join(fails))
    hx = T[_ID][0]
    ok(isinstance(hx, bst.HXprocess), 'preheater is a bst.HXprocess (:1077)')
    M = T['M_slurry'][0]; P2 = T['PastTank2'][0]; R = T['R337'][0]
    w = FE.stream.water_for_solids_loading
    # --- wiring (:1088-1091)
    ok(hx.ins[0] is P2.outs[0], 'hot in: PastTank2.outs[0] -> preheater.ins[0]')
    ok(R.ins[0] is hx.outs[0], 'hot out: preheater.outs[0] -> R337.ins[0]')
    ok(len(R.ins) == 3 and all(s.source is not None for s in R.ins),
       f'R337 keeps 3 inlets, all with a source: {[(s.ID, getattr(s.source, "ID", None)) for s in R.ins]}')
    ok(hx.ins[1] is w and w.source is None, 'cold in: water_for_solids_loading (a feed) -> preheater.ins[1]')
    ok(any(s is w for s in system.feeds), 'water_for_solids_loading is a system feed')
    ok(M.ins[1] is hx.outs[1], 'cold out: preheater.outs[1] -> M_slurry.ins[1]')
    ok(len(M.ins) == 2 and M.ins[0].source is not None and M.ins[0].source.ID == 'U101',
       f'M_slurry.ins == (U101 feedstock, preheated water): {[(s.ID, getattr(s.source, "ID", None)) for s in M.ins]}')
    fp = T.get('T6_LivePastFeedPump', [None])[0]
    ok(fp is not None and fp.ins[0] is M.outs[0], 'M_slurry.outs[0] feeds T6_LivePastFeedPump directly')
    # --- prices: only the purchased feed is priced
    ok(w.price > 0, f'water feed priced ({w.price:.6g} USD/kg)')
    ok(hx.outs[1].price == 0, 'internal preheated-water stream carries no price')
    # --- temperatures (:1072, :1081)
    ok(abs(w.T - T_IN_K) < 1e-6, f'water feed T = {w.T - 273.15:.3f} C (expect 33)')
    ok(abs(hx.outs[1].T - T_OUT_K) < 1e-3, f'preheated water T = {hx.outs[1].T - 273.15:.3f} C (expect 50)')
    # --- flows: priced feed == water actually mixed == solids-loading formula
    feed = M.ins[0]
    expect = (feed.F_mass - feed.imass['Water']) / M.solids_loading - feed.F_mass
    ok(_rel(w.F_mass, M.ins[1].F_mass) < 1e-9,
       f'priced feed {w.F_mass:,.3f} == water into M_slurry {M.ins[1].F_mass:,.3f} kg/h')
    ok(_rel(w.F_mass, expect) < 1e-6,
       f'feed flow == solids-loading formula {expect:,.3f} kg/h (solids_loading={M.solids_loading})')
    # --- mass and energy balances
    for i in (0, 1):
        ok(_rel(hx.ins[i].F_mass, hx.outs[i].F_mass) < 1e-9 and
           max(abs(a - b) for a, b in zip(hx.ins[i].mass, hx.outs[i].mass)) < 1e-6,
           f'preheater side {i} mass balance closes ({hx.ins[i].F_mass:,.1f} kg/h)')
    q_hot = hx.ins[0].H - hx.outs[0].H; q_cold = hx.outs[1].H - hx.ins[1].H
    ok(q_cold > 0 and _rel(q_hot, q_cold) < 1e-6,
       f'preheater energy balance: hot gives {q_hot/1e6:.4f}, cold takes {q_cold/1e6:.4f} GJ/h')
    m_in = sum(s.F_mass for s in M.ins); m_out = sum(s.F_mass for s in M.outs)
    ok(_rel(m_in, m_out) < 1e-9, f'M_slurry mass balance {m_in:,.1f} -> {m_out:,.1f} kg/h')
    h_in = sum(s.H for s in M.ins); h_out = sum(s.H for s in M.outs)
    ok(_rel(h_in, h_out) < 1e-6, f'M_slurry enthalpy balance {h_in/1e6:.4f} -> {h_out/1e6:.4f} GJ/h')
    # --- pinch: does dT (DT_PINCH) bind?  approaches at both ends
    hot_end = hx.ins[0].T - hx.outs[1].T; cold_end = hx.outs[0].T - hx.ins[1].T
    ok(min(hot_end, cold_end) >= hx.dT - 1e-6,
       f'approaches hot end {hot_end:.2f} K, cold end {cold_end:.2f} K >= dT {hx.dT} K')
    notes.append(f'INFO dT binds? {min(hot_end, cold_end) - hx.dT < 0.5} '
                 f'(min approach {min(hot_end, cold_end):.2f} K)')
    notes.append(f'INFO preheater duty {q_cold/1e6:.3f} GJ/h; installed cost {hx.installed_cost:,.0f} USD; '
                 f'area {hx.design_results.get("Area")} ft2; slurry {hx.ins[0].T-273.15:.2f} -> '
                 f'{hx.outs[0].T-273.15:.2f} C; M_slurry out {M.outs[0].T-273.15:.2f} C; '
                 f'R337 HU duty {sum(h.duty for h in R.heat_utilities)/1e6:.3f} GJ/h')
    # --- recycle membership
    rec = []
    def _walk(s, depth=0):
        r = s.recycle
        if r is not None:
            rs = r if isinstance(r, (list, tuple, set)) else [r]
            if any(u is hx for u in s.units) or any(u is M for u in s.units):
                rec.append((s.ID, [x.ID for x in rs], getattr(s, 'converged', None),
                            getattr(s, '_iter', None) if hasattr(s, '_iter') else getattr(s, 'iter', None)))
        for sub in getattr(s, 'subsystems', []):
            _walk(sub, depth + 1)
    _walk(system)
    notes.append(f'INFO recycle systems containing preheater/M_slurry: {rec}')

    if perturb:
        import biosteam as bst  # noqa
        stover = FE.stream.corn_stover
        F0 = stover.F_mass; sl0 = M.solids_loading
        past = T['T6_LivePastSteamHX'][0]
        def snap(tag):
            return (tag, round(w.F_mass, 2), round(M.ins[1].F_mass, 2), round(hx.outs[1].T - 273.15, 3),
                    round(hx.outs[0].T - 273.15, 3), round(M.outs[0].T - 273.15, 3),
                    round(past.outs[1].T - 273.15, 3), round(past.ins[0].F_mass, 2),
                    round(sum(h.duty for h in R.heat_utilities)/1e6, 4))
        rows = [snap('as built')]
        system.simulate(); rows.append(snap('2nd simulate'))
        ok(_rel(rows[0][1], rows[1][1]) < 1e-6 and abs(rows[0][4] - rows[1][4]) < 1e-3,
           'second simulate() reproduces water flow and preheater slurry outlet T')
        for tag, f, sl in (('stover -10%', 0.9, sl0), ('stover +10%', 1.1, sl0),
                           ('solids 0.15', 1.0, 0.15)):
            stover.F_mass = F0 * f; M.solids_loading = sl
            try:
                system.simulate(); rows.append(snap(tag))
                feed = M.ins[0]
                exp = (feed.F_mass - feed.imass['Water']) / M.solids_loading - feed.F_mass
                ok(_rel(w.F_mass, M.ins[1].F_mass) < 1e-6 and _rel(w.F_mass, exp) < 1e-6,
                   f'{tag}: priced feed {w.F_mass:,.1f} == mixed {M.ins[1].F_mass:,.1f} == formula {exp:,.1f}')
                ok(abs(hx.outs[1].T - T_OUT_K) < 1e-3, f'{tag}: preheated water stays at 50 C')
            except Exception as e:
                fails.append(f'FAIL {tag}: simulate raised {e!r}')
        stover.F_mass = F0; M.solids_loading = sl0
        system.simulate(); rows.append(snap('restored'))
        notes.append('INFO perturb rows (tag, feed, mixed, waterT, slurry_outT, M_slurryT, pastT, steam, R337GJ):')
        notes.extend('INFO   ' + repr(r) for r in rows)

    if verbose:
        print('\n'.join(notes + fails))
    if fails:
        raise AssertionError('\n'.join(fails))
    return True


if __name__ == '__main__':
    import io, contextlib, os
    sys.path.insert(0, os.getcwd())
    with contextlib.redirect_stdout(io.StringIO()):
        import saf_config_b_2024_kubis_wwt_pellet as cfgB
        r = cfgB.solve_saf_mssp_config_b_2024()
    plant = r['plant']
    check(system=plant['tea'].system, FE=plant['F'], perturb='--perturb' in sys.argv)
