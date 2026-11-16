# -*- coding: utf-8 -*-
"""
check_basis_stripper_and_exhaust_loop.py  (independent checker, 2026-11-09, SPEC_V2 round 3)
===========================================================================================
NOT EXECUTED AGAINST THE REAL MODEL. Smoke-run only on synthetic BioSTEAM 2.44.3 flowsheets
(water/ethanol beer at the 2019 s33 flow; pass-through 'expander' with the 2019 exhaust
composition) with BOTH boiler kinds: Kay's gas boiler (GasFired -> Corrected -> DutyScaled ->
SteamOnly classes, which carry a 'Heat recovery HX' line) and a stock solids
bst.BoilerTurbogenerator (no such line), plus a SteamGeneratingCondenser case and negative
controls (stripper fix not applied; stale exhaust; capital booked twice). See
checker/v2r3/smoke_exec_script.py and run/smoke_exec_out.txt. Kay runs it in her own
environment AFTER a driver has built a configuration.

READ-ONLY: it never simulates, solves a price, creates a unit, or writes any attribute (the
pasteurization guard's checks are re-implemented instead of calling assert_water_side_current,
which writes a stamp). No random seed is set or used.

Usage (all four configurations now carry the turbine exhaust loop):
    from check_basis_stripper_and_exhaust_loop import check
    r = solve_ethanol_only_mesp_with_kubis_wwt_fork();          check(r)   # 2019 ethanol
    r = solve_ethanol_only_mesp_with_kubis_wwt_fork_2024cost(); check(r)   # 2024 ethanol
    r = solve_saf_mssp_config_b_2024();                         check(r)   # SAF B
    r = solve_saf_mssp_config_a_2024();                         check(r)   # SAF A
    check(FE=FE, tea=tea)
Raises AssertionError listing every FAIL at the end; prints every number it used.

What is checked (round-3 contract)
  S  stripper (work/beer_stripper_energy_balance_2026_11_09.py :165-202 mixin, :88-162 reboiler)
     class has EnergyBalancedStripperMixin; feed_stages == [1]; external feed on adopted stage 1;
     no condenser; boilup bracketed; Q_energy_balance == sum(outs H) - sum(ins H); reboiler is
     RecoveredSteamSharedReboiler with ONE heat utility of duty Q/eta - Q_rec; .Q == Q/eta;
     Area == utility share + recovered share, each recomputed from heat_transfer on its own
     stream pair; the reboiler heat utility is counted once in BT.steam_utilities.
  L  loop (work/turbine_exhaust_heat_recovery_2026_11_09.py :140-241)
     HRX and side in tea.system; HRX fed by the live expander exhaust; closed loop; supply link;
     steam saturated at 4.44 atm; cooled exhaust == T_sat + 10 K; water dew point (partial
     pressure) below it; loop closure; Q_exhaust == Q_water == Q_reboiler == stripper.Q_recovered;
     HRX/side carry no heat or power utility.
  C  capital once (Kubis TEA_Economics_6.22.23.xlsm CAPEX!A157: 25,000 x 4.9 = 122,500 USD
     purchase at CE 400, install 1.8): exactly ONE unit in tea.system carries a non-zero
     'Heat recovery HX' line; its TEA-counted installed cost (BT.installed_cost_breakdown()
     for the corrected gas boiler, else installed_costs) == 122,500 x CE/400 x 1.8 (1e-5);
     if the boiler has the line the HRX carries 0, otherwise the HRX carries it; the side
     unit carries 0; the driver report's hx_installed_cost_USD equals the TEA-counted value.
  V  a BiogasTurbine_Expander in tea.system without the loop is a FAIL (all four builds).
  E  INFO only: BT natural gas, steam duty, power production (SAF A's solids boiler turns the
     saved steam into turbogenerator electricity; the gas boilers into less natural gas).
  P  pasteurization steam (every unit whose .condenser is a SteamGeneratingCondenser):
     designed, shortfall <= 1 kJ/hr, steam fully vaporized, mass conserved along the steam path.
"""
from __future__ import annotations

__all__ = ('check',)

_REL = 1e-6
_LOOP_REL = 1e-3
STEAM_P_PA = 4.44 * 101325.     # Kubis & Lynd 2023 p. 3844 (process steam 4.44 atm)
APPROACH_K = 10.0               # Kubis & Lynd 2023 p. 3845 (hot/cold outlet approach 10 C)
KUBIS_HRX_PURCHASE_CE400 = 25_000 * 4.9   # CAPEX!E157 x F157 = G157 (2004$, CE 400 = L157)
KUBIS_HRX_INSTALL = 1.8                    # CAPEX!H157


def _resolve(obj=None, FE=None, tea=None):
    report = None
    if isinstance(obj, dict):
        report = obj.get('report')
        for k in ('pellet_result', 'plant'):
            if isinstance(obj.get(k), dict) and 'F' in obj[k]:
                obj = obj[k]
                break
        FE = FE or obj.get('F')
        tea = tea or obj.get('tea')
    if FE is None or tea is None:
        raise ValueError('pass the driver result dict, the pellet_result/plant dict, or FE= and tea=')
    return FE, tea, report


def _has_base(obj, name):
    return any(b.__name__ == name for b in type(obj).__mro__)


def _area_ft2(ci, hi, co, ho, Q_kJ_hr, U=None, ft=None, N_shells=2):
    from biosteam.units.design_tools import heat_transfer as ht
    ci, hi, co, ho = ht.order_streams(ci, hi, co, ho)
    LMTD = ht.compute_LMTD(hi.T, ho.T, ci.T, co.T)
    ft = ft or ht.compute_Fahkeri_LMTD_correction_factor(ci.T, hi.T, co.T, ho.T, N_shells)
    U = U or ht.heuristic_overall_heat_transfer_coefficient(ci, hi, co, ho)
    return 10.763 * ht.compute_heat_transfer_area(abs(LMTD), U, abs(Q_kJ_hr) / 3600., ft), LMTD


def _tea_counted_line(u, line):
    """Installed cost of one line as the TEA counts it (System.installed_equipment_cost sums
    u.installed_cost; Kay's corrected gas boiler overrides that property and exposes the
    per-line figures as installed_cost_breakdown(); its installed_costs dict is NOT CE-scaled)."""
    if hasattr(u, 'installed_cost_breakdown'):
        return u.installed_cost_breakdown().get(line, 0.)
    return u.installed_costs.get(line, 0.)


def check(obj=None, *, FE=None, tea=None, verbose=True):
    import biosteam as bst
    FE, tea, report = _resolve(obj, FE, tea)
    fails, warns = [], []

    def out(tag, msg):
        if verbose:
            print(f'  {tag:<5} {msg}')

    def ok(cond, msg):
        out('PASS' if cond else 'FAIL', msg)
        if not cond:
            fails.append(msg)
        return cond

    def warn(msg):
        out('WARN', msg); warns.append(msg)

    def rel(a, b, tol=_REL):
        return abs(a - b) <= tol * max(abs(a), abs(b), 1.)

    print('=' * 94)
    print('check_basis_stripper_and_exhaust_loop r3 (independent checker; NOT validated on the real model)')
    print('=' * 94)
    units = set(tea.system.units)
    BT = getattr(FE.unit, 'BT', None)
    st = getattr(FE.unit, 'T6_LiveStripper', None)
    # ---------------------------------------------------------------- S: stripper
    if ok(st is not None and st in units, 'T6_LiveStripper exists and is in tea.system'):
        ok(_has_base(st, 'EnergyBalancedStripperMixin'),
           f'stripper class {type(st).__name__} has EnergyBalancedStripperMixin')
        ok(list(st.feed_stages) == [1], f'feed_stages = {list(st.feed_stages)} (expected [1])')
        ss = set(st.stages)
        fidx = [i for i, s in enumerate(st.stages)
                if any(f.F_mass > 0 and (f.source is None or f.source not in ss) for f in s.ins)]
        ok(fidx == [1], f'external feed enters adopted MESH stage(s) {fidx} (expected [1])')
        ok(st.condenser is None, 'no condenser on the stripper')
        ok(getattr(st, 'boilup_bracket_failed', None) is False,
           f'boilup bracketed (boilup_bracket_failed={getattr(st, "boilup_bracket_failed", None)}, '
           f'boilup {st.boilup:.4f}, stillage EtOH {getattr(st, "stillage_ethanol_massfrac", float("nan")):.6f})')
        out('INFO', f'column ins {len(st.ins)}, outs {len(st.outs)}; overhead {st.outs[0].F_mass:,.0f} kg/hr '
                    f'({st.outs[0].imass["Ethanol"] / max(st.outs[0].F_mass, 1e-12):.4f} EtOH mass)')
        Q_eb = getattr(st, 'Q_energy_balance', None)
        Q_ind = sum(s.H for s in st.outs) - sum(s.H for s in st.ins)
        if ok(Q_eb is not None, 'Q_energy_balance computed'):
            ok(rel(Q_eb, Q_ind), f'Q_energy_balance {Q_eb / 3600:,.1f} kW == sum(outs H)-sum(ins H) {Q_ind / 3600:,.1f} kW')
            out('INFO', f'MESH bottom-stage duty {st.Q_MESH_reported / 3600:,.1f} kW (replaced; process side)')
        rb = st.reboiler
        if ok(type(rb).__name__ == 'RecoveredSteamSharedReboiler', f'reboiler class {type(rb).__name__}') and Q_eb:
            hus = [h for h in rb.heat_utilities if h.duty]
            if ok(len(hus) == 1, f'reboiler carries {len(hus)} heat utility (expected 1)'):
                hu = hus[0]
                eta = hu.heat_transfer_efficiency or hu.agent.heat_transfer_efficiency
                Q_rec = getattr(st, 'Q_recovered', 0.) or 0.
                ok(rel(hu.duty, Q_eb / eta - Q_rec),
                   f'utility duty {hu.duty / 3600:,.1f} kW on {hu.agent.ID} == Q/eta - Q_rec = '
                   f'{Q_eb / 3600:,.1f}/{eta} - {Q_rec / 3600:,.1f} = {(Q_eb / eta - Q_rec) / 3600:,.1f} kW')
                ok(rel(rb.Q, Q_eb / eta), f'reboiler .Q {rb.Q / 3600:,.1f} kW == Q/eta (stock basis)')
                A = rb.design_results.get('Area', float('nan'))
                Au, Ar = getattr(rb, 'area_utility_share', float('nan')), getattr(rb, 'area_recovered_share', float('nan'))
                ok(rel(A, Au + Ar), f'Area {A:,.1f} ft2 == utility share {Au:,.1f} + recovered share {Ar:,.1f}')
                Au_ind, L_u = _area_ft2(rb.ins[0], hu.inlet_utility_stream, rb.outs[0], hu.outlet_utility_stream,
                                        Q_eb / eta - Q_rec, rb.U, rb.ft, rb.N_shells)
                ok(rel(Au, Au_ind, 1e-6), f'utility share recomputed {Au_ind:,.1f} ft2 (LMTD {L_u:.2f} K)')
                if rb.recovered_streams is not None and Q_rec > 1.:
                    stm, cnd = rb.recovered_streams
                    Ar_ind, L_r = _area_ft2(rb.ins[0], stm, rb.outs[0], cnd, Q_rec, rb.U, rb.ft, rb.N_shells)
                    ok(rel(Ar, Ar_ind, 1e-6), f'recovered share recomputed {Ar_ind:,.1f} ft2 (LMTD {L_r:.2f} K)')
                else:
                    ok(Ar == 0., 'no recovered share without recovered steam')
                if BT is not None and hasattr(BT, 'steam_utilities'):
                    n = sum(1 for h in BT.steam_utilities if h is hu)
                    ok(n == 1, f'reboiler heat utility counted {n}x in BT.steam_utilities (expected 1)')
    # ---------------------------------------------------------------- E: boiler (info)
    if BT is not None:
        out('INFO', f'BT {type(BT).__name__}: natural gas {BT.natural_gas.F_mass:,.1f} kg/hr; steam duty served '
                    f'{sum(h.duty for h in BT.steam_utilities) / 3600:,.1f} kW; power production '
                    f'{BT.power_utility.production:,.1f} kW; satisfy_system_electricity_demand='
                    f'{getattr(BT, "satisfy_system_electricity_demand", None)}')
    # ---------------------------------------------------------------- L / V: exhaust loop
    exp = getattr(FE.unit, 'BiogasTurbine_Expander', None)
    hrx = getattr(FE.unit, 'T6_TurbineExhaustHRX', None)
    side = getattr(FE.unit, 'T6_StripperRecoveredSteam', None)
    turbine_live = exp is not None and exp in units
    loop_live = hrx is not None and side is not None and hrx in units and side in units
    if turbine_live and not loop_live:
        ok(False, 'a gas turbine (BiogasTurbine_Expander) is in tea.system but its exhaust is vented '
                  f'({exp.outs[0].T - 273.15:.0f} C, {exp.outs[0].F_mass:,.0f} kg/hr): the loop is required in all four builds')
    elif not turbine_live:
        ok(False, 'no gas turbine in tea.system (all four builds run Tier A Task 4)')
    if loop_live:
        ex, cnd_ret = hrx.ins
        cooled, steam = hrx.outs
        ok(ex is exp.outs[0], 'HRX fed by the live expander exhaust')
        ok(side.ins[0] is steam and hrx.ins[1] is side.outs[0], 'closed loop steam -> side -> condensate -> HRX')
        ok(st is not None and st.recovered_steam_supply is side, 'stripper.recovered_steam_supply is the side unit')
        sat = bst.Stream(None, Water=1., units='kg/hr', thermo=steam.thermo); sat.vle(V=1., P=STEAM_P_PA)
        ok(abs(steam.P - STEAM_P_PA) < 1. and abs(steam.T - sat.T) < 1e-3 and steam.vapor_fraction > 0.999,
           f'steam {steam.P / 101325:.3f} atm, {steam.T - 273.15:.2f} C, V={steam.vapor_fraction:.4f} '
           f'(saturated at 4.44 atm = {sat.T - 273.15:.2f} C)')
        ok(abs(cooled.T - (sat.T + APPROACH_K)) < 1e-6, f'cooled exhaust {cooled.T - 273.15:.2f} C == T_sat + 10 K')
        y = cooled.imol['Water'] / cooled.F_mol
        T_dew = cooled.chemicals.Water.Tsat(y * cooled.P) if y > 0 else 0.
        ok(T_dew < cooled.T, f'water dew point (partial pressure) {T_dew - 273.15:.2f} C < cooled exhaust')
        ok(rel(cnd_ret.F_mass, steam.F_mass, _LOOP_REL), f'loop closure: return {cnd_ret.F_mass:,.2f} vs steam {steam.F_mass:,.2f} kg/hr')
        Qex, Qw, Qreb = ex.H - cooled.H, steam.H - cnd_ret.H, side.ins[0].H - side.outs[0].H
        ok(rel(Qex, Qw, _LOOP_REL) and rel(Qex, Qreb, _LOOP_REL),
           f'Q exhaust {Qex / 3600:,.1f} == Q water {Qw / 3600:,.1f} == Q to reboiler {Qreb / 3600:,.1f} kW')
        ok(st is not None and st.Q_recovered is not None and rel(st.Q_recovered, Qreb),
           f'stripper.Q_recovered {(st.Q_recovered or 0) / 3600:,.1f} kW is the current loop heat (no lag)')
        ok(not any(h.duty for h in hrx.heat_utilities) and not any(h.duty for h in side.heat_utilities)
           and hrx.power_utility.rate == 0 and side.power_utility.rate == 0,
           'HRX and side carry no heat or power utility (no utility credit)')
        ok(getattr(st, 'recovered_steam_approach_K', -1) >= side.dT_approach_min,
           f'reboiler approach {getattr(st, "recovered_steam_approach_K", float("nan")):.2f} K >= {side.dT_approach_min} K')
        out('INFO', f'exhaust {ex.F_mass:,.0f} kg/hr at {ex.T - 273.15:.1f} C (Kubis 675-698 C); steam {steam.F_mass:,.0f} kg/hr')
        # ------------------------------------------------------------ C: capital once
        expected = KUBIS_HRX_PURCHASE_CE400 * bst.CE / 400. * KUBIS_HRX_INSTALL
        carriers = [(u.ID, _tea_counted_line(u, 'Heat recovery HX')) for u in tea.system.units
                    if u.baseline_purchase_costs.get('Heat recovery HX', 0.) > 0.]
        ok(len(carriers) == 1, f"'Heat recovery HX' carried by {len(carriers)} unit(s) in tea.system {carriers} (expected 1)")
        bt_has = BT is not None and BT.baseline_purchase_costs.get('Heat recovery HX', 0.) > 0.
        if bt_has:
            ok(hrx.installed_cost == 0. and not getattr(hrx, 'own_capital', True),
               f'boiler carries the line -> HRX carries 0 (HRX installed {hrx.installed_cost:,.1f}, own_capital {getattr(hrx, "own_capital", None)})')
        else:
            ok(getattr(hrx, 'own_capital', False)
               and rel(hrx.baseline_purchase_costs.get('Heat recovery HX', 0.), KUBIS_HRX_PURCHASE_CE400 * bst.CE / 400.)
               and hrx.F_BM.get('Heat recovery HX') == KUBIS_HRX_INSTALL,
               f"boiler has no line -> HRX carries 122,500 x CE/400 = {hrx.baseline_purchase_costs.get('Heat recovery HX', 0.):,.1f} "
               f"purchase, F_BM {hrx.F_BM.get('Heat recovery HX')}")
        ok(side.installed_cost == 0., f'side unit carries no capital ({side.installed_cost:,.1f})')
        if carriers:
            ok(rel(carriers[0][1], expected, 1e-5),
               f"TEA-counted 'Heat recovery HX' {carriers[0][1]:,.1f} USD == 122,500 x {bst.CE}/400 x 1.8 = {expected:,.1f}")
        rep_hrx = (report or {}).get('turbine_exhaust_heat_recovery') if isinstance(report, dict) else None
        if isinstance(rep_hrx, dict) and carriers:
            v = rep_hrx.get('hx_installed_cost_USD')
            ok(v is not None and rel(v, carriers[0][1], 1e-5),
               f"driver report hx_installed_cost_USD {v if v is None else format(v, ',.1f')} == TEA-counted {carriers[0][1]:,.1f}")
    # ---------------------------------------------------------------- P: pasteurization steam
    sgcs = [u.condenser for u in units if type(getattr(u, 'condenser', None)).__name__ == 'SteamGeneratingCondenser']
    if not sgcs:
        warn('no SteamGeneratingCondenser in tea.system (two-feed column or synthetic flowsheet): '
             'pasteurization steam not checked')
    for c in sgcs:
        ok(c.design_count > 0, f'{c.ID} designed ({c.design_count}x)')
        ok((c.shortfall or 0.) <= 1., f'{c.ID} shortfall {(c.shortfall or 0.) / 1e6:,.3f} GJ/hr (condensing '
                                      f'{(c.Q_residual - c.Q_to_water) / 1e6:,.1f}, to steam {c.Q_to_water / 1e6:,.1f} GJ/hr)')
        s = c.outs[1]
        ok(s.F_mass == 0. or s.vapor_fraction >= 0.999, f'{c.ID} steam V={s.vapor_fraction:.4f}')
        stream, seen = s, set()
        while stream is not None and stream.sink is not None and id(stream.sink) not in seen:
            u = stream.sink; seen.add(id(u))
            try:
                o = u.outs[u.ins.index(stream)]
            except (ValueError, IndexError):
                break
            ok(rel(o.F_mass, stream.F_mass), f'steam path {u.ID}: in {stream.F_mass:,.1f} == out {o.F_mass:,.1f} kg/hr')
            stream = o
    # ---------------------------------------------------------------- driver report
    if isinstance(report, dict):
        ok(bool(report.get('beer_stripper_energy_balance')), "driver report has 'beer_stripper_energy_balance'")
        ok(bool(report.get('turbine_exhaust_heat_recovery')), "driver report has 'turbine_exhaust_heat_recovery'")
    print('=' * 94)
    print(f'  {len(fails)} FAIL, {len(warns)} WARN')
    if fails:
        raise AssertionError('check_basis_stripper_and_exhaust_loop FAILED:\n  - ' + '\n  - '.join(fails))
    return {'fails': fails, 'warns': warns}
