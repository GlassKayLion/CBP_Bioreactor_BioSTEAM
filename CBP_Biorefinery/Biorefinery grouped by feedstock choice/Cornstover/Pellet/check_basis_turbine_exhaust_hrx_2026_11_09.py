# -*- coding: utf-8 -*-
"""
check_basis_turbine_exhaust_hrx.py  (independent checker, round 2, 2026-11-09)
=============================================================================
NOT EXECUTED AGAINST THE REAL MODEL. The checker smoke-ran it only on a synthetic
BioSTEAM 2.44.3 flowsheet (consumer drawing 84.1 MW low-pressure steam + stand-in
expander with the 2019 exhaust composition/flow/T + the gas-fired boiler class from
pellet_scenario_poplar.py with the duty-scaling and steam-only mixins), plus a
negative control (unit wired by hand, expander outside the TEA system -> FAIL).
Run it yourself after a real build.

Usage (in the driver's Python session, after the driver returns):
    from check_basis_turbine_exhaust_hrx_2026_11_09 import check
    r = solve_ethanol_only_mesp_with_kubis_wwt_fork()     # or the 2024 / SAF B driver
    check(pellet_result=r['pellet_result'])                # or check(FE=..., tea=...)

No random seed is set or used. Read-only: it simulates nothing and changes nothing.

Every attribute read is traced to source (biosteam 2.44.3 unless stated):
  BT.steam_utilities          facilities/_boiler_turbogenerator.py:258-269 (rebuilt each _design)
  H_steam = sum(duty) (+side) facilities/_boiler_turbogenerator.py:289-293
  H_content = B_eff*LHV sum   facilities/_boiler_turbogenerator.py:313-324 (basis 'LHV')
  NG solve (ytol = 1 kW)      facilities/_boiler_turbogenerator.py:339-350
  reversed BT heat utilities  facilities/_boiler_turbogenerator.py:360-362
  hu.duty = unit_duty/eff     _heat_utility.py:680-681;  hu.flow = duty/Hvap  :698
  'Boiler steam duty (cost basis)'  gas_boiler_duty_scaling_cornstover.py:107-119
  hrx design_results keys     turbine_exhaust_heat_recovery_2026_11_09.py, TurbineExhaustHeatRecovery._design
  applied() contract          turbine_exhaust_heat_recovery_2026_11_09.py, turbine_exhaust_heat_recovery_applied (round 2: expander in
                              tea.system.units and exhaust.source is expander)
Kubis constants (re-read by the checker):
  approach 10 K, condensate 148 C, cooled exhaust 158 C  Kubis & Lynd 2023, Sustain. Energy Fuels 7,
                              p. 3845 ("Hot turbine exhaust (675-698 C) ...")
  4.44 atm process steam       same paper, p. 3844
"""
import biosteam as bst

HRX_ID = 'T6_TurbineExhaustHRX'
EXPANDER_ID = 'BiogasTurbine_Expander'
EXHAUST_ID = 'BiogasTurbine_exhaust'
AGENT_ID = 'turbine_exhaust_steam'
KUBIS_APPROACH_K = 10.0                 # Kubis & Lynd 2023 p. 3845
KUBIS_CONDENSATE_T_K = 148.0 + 273.15   # Kubis & Lynd 2023 p. 3845 (4.44 atm steam, p. 3844)


def _unit(FE, ID):
    return getattr(FE.unit, ID, None)


def check(pellet_result=None, FE=None, tea=None, verbose=True):
    if pellet_result is not None:
        FE, tea = pellet_result['F'], pellet_result['tea']
    if FE is None or tea is None:
        raise ValueError('give pellet_result, or FE and tea')
    fails = []

    def need(cond, msg):
        if not cond:
            fails.append(msg)
        return cond

    BT = _unit(FE, 'BT'); hrx = _unit(FE, HRX_ID); expander = _unit(FE, EXPANDER_ID)
    exhaust = getattr(FE.stream, EXHAUST_ID, None)
    if not (need(BT is not None, 'no FE.unit.BT') and need(hrx is not None, f'no {HRX_ID}')
            and need(expander is not None, f'no {EXPANDER_ID}') and need(exhaust is not None, f'no {EXHAUST_ID}')):
        raise AssertionError('; '.join(fails))
    units = set(tea.system.units)
    out = hrx.outs[0]
    D = hrx.design_results

    # 0. the module's own gate must agree
    try:
        from turbine_exhaust_heat_recovery_2026_11_09 import turbine_exhaust_heat_recovery_applied
        need(turbine_exhaust_heat_recovery_applied(FE, tea), 'module applied() returns False')
    except ImportError:
        need(False, 'turbine_exhaust_heat_recovery_2026_11_09 not importable')

    # 1. topology: the unit AND the turbine that feeds it are in the TEA system
    need(hrx in units, f'{HRX_ID} not in tea.system.units')
    need(expander in units, f'{EXPANDER_ID} not in tea.system.units (exhaust would be stale)')
    need(BT in units, 'BT not in tea.system.units')
    need(exhaust.sink is hrx and hrx.ins[0] is exhaust, f'{EXHAUST_ID} does not feed {HRX_ID}')
    need(exhaust.source is expander, f'{EXHAUST_ID} is not produced by {EXPANDER_ID}')
    need(sum(u.ID == HRX_ID for u in units) == 1, f'{HRX_ID} not exactly once in the TEA system')

    # 2. temperatures
    need(abs(BT.agent.T - KUBIS_CONDENSATE_T_K) <= 1.5, f'BT.agent T {BT.agent.T - 273.15:.2f} C not ~148 C')
    agent = hrx.steam_agent
    need(abs(out.T - (agent.T + KUBIS_APPROACH_K)) < 1e-6, f'cooled exhaust T {out.T} != agent T + 10 K')
    need(exhaust.T > out.T, 'exhaust inlet not hotter than outlet')
    T_dew = out.dew_point_at_P().T
    need(T_dew < out.T, f'cooled exhaust {out.T - 273.15:.1f} C at/below dew point {T_dew - 273.15:.1f} C')

    # 3. heat balance of the unit
    Q_kJ_hr = exhaust.H - out.H
    need(Q_kJ_hr > 0., 'Q not positive')
    need(abs(D['Recovered heat'] * 3600. / Q_kJ_hr - 1.) < 1e-9, 'design Recovered heat != H_in - H_out')
    need(abs(out.F_mass - exhaust.F_mass) <= 1e-9 * max(exhaust.F_mass, 1.), 'mass not conserved across HRX')

    # 4. the single heat utility
    need(len(hrx.heat_utilities) == 1, f'{HRX_ID} has {len(hrx.heat_utilities)} heat utilities')
    hu = hrx.heat_utilities[0]
    need(hu.agent is agent and agent.ID == AGENT_ID, 'heat utility agent is not turbine_exhaust_steam')
    need(abs(hu.duty / -Q_kJ_hr - 1.) < 1e-9, f'hu.duty {hu.duty:.6g} != -Q {-Q_kJ_hr:.6g} (efficiency not 1?)')
    need(hu.flow < 0. and hu.cost == 0., 'hu flow not negative or cost not zero')
    need(agent.regeneration_price == 0. and agent.heat_transfer_price == 0., 'agent prices not zero')
    need(agent.T == BT.agent.T and agent.P == BT.agent.P, 'agent T/P differ from BT.agent')
    need(all(a is not agent and a.ID != AGENT_ID for a in bst.HeatUtility.heating_agents),
         'turbine_exhaust_steam is in HeatUtility.heating_agents (would add a UA price parameter)')
    need(sum(a.ID == AGENT_ID for a in BT.other_agents) == 1, 'turbine_exhaust_steam not exactly once in BT.other_agents')
    need(BT.agent.ID != AGENT_ID, 'BT.agent was replaced by the recovery agent')

    # 5. the boiler counts it exactly once
    need(sum(h is hu for h in BT.steam_utilities) == 1, 'HRX heat utility not in BT.steam_utilities')
    H_steam = sum([h.duty for h in BT.steam_utilities])
    side = getattr(BT, 'side_steam', None)
    if side:
        H_steam += side.H
    H_consumers = H_steam - hu.duty
    reversed_ = [h for h in BT.heat_utilities if h.agent is not None and h.agent.ID == AGENT_ID]
    need(len(reversed_) == 1 and abs(reversed_[0].duty / Q_kJ_hr - 1.) < 1e-9,
         'BT does not carry the reversed turbine_exhaust_steam utility (+Q)')

    # 6. natural gas closes the boiler balance on the NET steam duty
    eff = BT.boiler_efficiency
    NG = BT.natural_gas
    feeds = [s for s in BT.ins[:2] if not s.isempty()]
    if BT.boiler_efficiency_basis == 'LHV':
        H_comb = NG.LHV + sum(s.LHV for s in feeds)
    else:
        H_comb = NG.HHV + sum(s.HHV for s in feeds)
    work = BT.design_results.get('Work', 0.)
    if NG.F_mass > 0. and not getattr(BT, 'satisfy_system_electricity_demand', True):
        # solver ytol = 1 kW of work (:350) -> allow 1 kW / TG_eff of heat, plus 1e-6 relative
        tol = 3600. / BT.turbogenerator_efficiency + 1e-6 * abs(H_steam)
        need(abs(eff * H_comb - H_steam - work * 3600. / BT.turbogenerator_efficiency) <= tol + 3600.,
             f'boiler fuel heat {eff * H_comb / 3600:,.0f} kW does not match net steam duty {H_steam / 3600:,.0f} kW')
    LHV_CH4_kJ_kg = NG.chemicals.CH4.LHV / NG.chemicals.CH4.MW
    dNG_pred = Q_kJ_hr / (eff * LHV_CH4_kJ_kg)

    # 7. capital: Boiler line on the net duty; HRX unit carries none; HX line not rescaled
    cost_basis = BT.design_results.get('Boiler steam duty (cost basis)')
    if cost_basis is not None:
        need(abs(cost_basis * 3600. - (H_steam - (side.H if side else 0.))) <= 1e-6 * abs(H_steam) + 1.,
             'Boiler cost basis is not the net steam duty')
    need(hrx.installed_cost == 0. and hrx.purchase_cost == 0., f'{HRX_ID} carries capital (double count)')
    hx_line = BT.baseline_purchase_costs.get('Heat recovery HX')
    HX_ref = getattr(type(BT), 'HX_PURCHASE_2004', None)
    if HX_ref is not None:
        need(hx_line is not None and abs(hx_line - HX_ref) <= 1e-9 * HX_ref,
             f"BT 'Heat recovery HX' line {hx_line} != fixed Kubis reference {HX_ref}")

    rep = {
        'exhaust_kg_hr': exhaust.F_mass, 'exhaust_in_C': exhaust.T - 273.15, 'exhaust_out_C': out.T - 273.15,
        'dew_point_C': T_dew - 273.15, 'Q_kW': Q_kJ_hr / 3600., 'steam_kg_hr': -hu.flow * agent.MW,
        'steam_agent_T_C': agent.T - 273.15, 'steam_agent_P_atm': agent.P / 101325.,
        'BT_consumer_steam_kW': H_consumers / 3600., 'BT_net_steam_kW': H_steam / 3600.,
        'natural_gas_kg_hr': NG.F_mass, 'NG_saving_predicted_kg_hr (only if NG>0 with and without)': dNG_pred,
        'BT_Work_kW': work, 'Boiler_cost_basis_kJ_s': cost_basis,
        'BT_Heat_recovery_HX_baseline_purchase': hx_line,
    }
    if verbose:
        print('[check_basis_turbine_exhaust_hrx] (NOT validated against the real model by the checker)')
        for k, v in rep.items():
            print(f'  {k:<60} {v:,.3f}' if isinstance(v, float) else f'  {k:<60} {v}')
        print('  RESULT:', 'PASS' if not fails else f'FAIL ({len(fails)})')
        for f in fails:
            print('   -', f)
    if fails:
        raise AssertionError('; '.join(fails))
    return rep
