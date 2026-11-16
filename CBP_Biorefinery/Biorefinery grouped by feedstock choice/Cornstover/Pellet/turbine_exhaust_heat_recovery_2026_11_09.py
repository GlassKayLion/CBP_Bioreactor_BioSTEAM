# -*- coding: utf-8 -*-
"""
turbine_exhaust_heat_recovery_2026_11_09.py  (v2, closed steam loop)
====================================================================
Recover gas-turbine exhaust heat as REAL steam that heats the beer stripper's
reboiler, in a closed condensate loop (Kay Glass, 2026-11-09: "route it to a
specific unit as a stream"; target unit and closed loop chosen by Kay). v1 of
this file booked the heat as a utility credit on the boiler; it was replaced
the same day and is not used.

Applied by all four builds, which all carry the biogas gas turbine (Tier A
Task 4): 2019 ethanol, 2024 ethanol, SAF config A and SAF config B (SAF A
added on Kay's decision, 2026-11-09). It runs after Tier B and after
beer_stripper_energy_balance_2026_11_09 (which this module requires), before
the price solve.

Source
------
Kubis & Lynd (2023), Sustainable Energy & Fuels 7, 3842-3852, p. 3845:

    "Heat recovery from turbine exhaust is common in combined cycle gas
    turbine platforms, and heat-to-process-steam was implemented here rather
    than generating additional electricity via steam turbines. Hot turbine
    exhaust (675-698 C) was used to partially vaporize process condensate
    (148 C) from distillation in a spiral plate heat exchanger using a
    hot/cold outlet temperature approach of 10 C, and the cooled exhaust
    (158 C) was vented to the environment."

Process steam is saturated at 4.44 atm (p. 3844), i.e. 147.9 C.

The loop
--------
                 exhaust (in)                         cooled exhaust (vented)
                      |                                        ^
                      v                                        |
    condensate --> [T6_TurbineExhaustHRX] --> steam --> [T6_StripperRecoveredSteam]
        ^                                                       |
        +------------------- condensate return -----------------+

* T6_TurbineExhaustHRX (TurbineExhaustSteamGenerator): ins = (exhaust,
  condensate return); outs = (cooled exhaust, steam). The exhaust is cooled
  to T_sat(P_steam) + 10 K (Kubis: condensate 148 C, approach 10 C, exhaust
  out 158 C). Q = H(exhaust in) - H(exhaust out), sensible heat only (raises
  if the cooled exhaust would be at or below its water dew point, computed
  from the water partial pressure: T_sat(Water) at y_H2O * P). All of Q boils
  the condensate to saturated steam at P_steam; the steam flow is
  Q / (h_sat,vap - h_condensate in). The loop is closed: at convergence the
  condensate returned equals the steam made (checked in _design).
* T6_StripperRecoveredSteam (StripperRecoveredSteamSide): the steam side of
  the stripper reboiler shell. It condenses the steam to saturated liquid at
  the same pressure (pressure drop neglected) and returns it. It carries no
  heat utility and no cost: the heat goes into the stripper reboiler shell
  (beer_stripper_energy_balance_2026_11_09.RecoveredSteamSharedReboiler),
  which loses the same fraction (1 - eta, the reboiler's own heat-transfer
  efficiency) of every source's heat and buys utility steam only for the
  rest: Q_reb / eta - Q.

How the steam reaches the reboiler: the steam and condensate are real
streams of the side unit; the reboiler (an auxiliary of the stripper column,
re-created by the column on every run) reads their enthalpy difference
through ``stripper.recovered_steam_supply``. The steam is not an inlet of the
reboiler object itself (unlike the rectifier condenser's clean water,
steam_generating_condenser_cornstover.py), because the stripper replaces its
reboiler object every run (beer_stripper_column.py:264-269).

Kubis "partially vaporize[s]" condensate that then goes to his boiler; here
the loop is closed on one reboiler, so the condensate is fully vaporized and
fully condensed. The heat moved is the same Q.

Capital
-------
Kubis's exchanger line (TEA_Economics_6.22.23.xlsm CAPEX!A157 'Heat Recovery -
Gas Turbine': 110 m2, 25,000 x 4.9 = 122,500 USD purchase at CE 400 (2004$),
install factor 1.8; 334,884 USD installed in 2019$), costed ONCE:
* gas-boiler builds (2019/2024 ethanol, SAF B): the line already sits in the
  boiler unit (pellet_scenario_poplar.py GasFiredBoilerTurbogenerator._cost,
  'Heat recovery HX'); the new units carry no capital.
* SAF A (solids boiler, no such line): the steam generator carries the same
  line itself ('Heat recovery HX', 122,500 x CE/400, F_BM 1.8).
Which case applies is decided from the live boiler's purchase costs. The line
is NOT rescaled to the model's recovered duty (~13.6 MW for the 2019 exhaust
vs Kubis's exhaust at 675-698 C). In the gas-boiler builds the 'Boiler' line
(scaled on its steam duty, gas_boiler_duty_scaling_cornstover.py) falls because
the stripper draws less utility steam. The stripper reboiler's area grows,
because the recovered-steam share runs at a small temperature difference
(synthetic test: 10,258 -> 19,424 ft2).

Where the saving shows up
-------------------------
* Gas-boiler builds (2019/2024 ethanol, SAF B): less boiler natural gas.
* SAF A (solids boiler with a steam turbogenerator, satisfying plant
  electricity): the boiler burns the same solids, so the saved steam goes to
  the turbogenerator as extra electricity (round-3 checker, synthetic: power
  +0.85 x Q_rec, plus a larger turbogenerator capital), not less fuel. This is
  how that boiler works; it differs from Kubis's intent ("heat-to-process-
  steam ... rather than generating additional electricity via steam
  turbines", p. 3845). The report prints boiler power before and after.

Known limits
------------
* Loop pressure drop and condensate pump are not modelled.
* The model's exhaust (~734 C in the 2019 run) is hotter than Kubis's.
* Heat losses on the exhaust side of the steam generator are not modelled
  beyond the 158 C stack (all of Q reaches the steam). On the reboiler side
  the reboiler's own efficiency applies (see above).
* DT_APPROACH_MIN (5 K) is a gate copied from the project's other heat
  linkage; it has no textbook/journal source yet (flagged to Kay 2026-11-09).
  It does not change any result unless it raises.
* After the change, Tier B's pasteurization-steam guard is re-run
  (beer_stripper_energy_balance_2026_11_09.assert_pasteurization_steam_current).

Interface
---------
apply_turbine_exhaust_heat_recovery(pellet_result, verbose=True,
    require_pasteurization_condenser=True) -> report dict
turbine_exhaust_heat_recovery_applied(FE, tea) -> bool
"""
from __future__ import annotations

__all__ = ('KUBIS_APPROACH_K', 'KUBIS_STEAM_P_PA', 'HRX_ID', 'SIDE_ID', 'EXHAUST_ID',
           'TurbineExhaustSteamGenerator', 'StripperRecoveredSteamSide',
           'apply_turbine_exhaust_heat_recovery', 'turbine_exhaust_heat_recovery_applied')

import biosteam as bst

#: Kubis & Lynd 2023 p. 3845: "hot/cold outlet temperature approach of 10 C".
KUBIS_APPROACH_K = 10.0
#: Kubis & Lynd 2023 p. 3844: saturated process steam at 4.44 atm.
KUBIS_STEAM_P_PA = 4.44 * 101325.
#: Minimum approach between condensing recovered steam and the boiling
#: stripper bottoms, K. Same value as steam_generating_condenser_cornstover.
#: DT_APPROACH_MIN (pasteurization_steam_heater.DT_PINCH, BioSTEAM HXprocess default).
DT_APPROACH_MIN = 5.0
#: Loop closure tolerance (relative), checked after the system converges.
_LOOP_RTOL = 1e-3

EXPANDER_ID = 'BiogasTurbine_Expander'     # biogas_gas_turbine_cornstover.py:564-571
EXHAUST_ID = 'BiogasTurbine_exhaust'
HRX_ID = 'T6_TurbineExhaustHRX'
SIDE_ID = 'T6_StripperRecoveredSteam'
STRIPPER_ID = 'T6_LiveStripper'
COOLED_EXHAUST_ID = 'BiogasTurbine_exhaust_cooled'
STEAM_ID = 'T6_recovered_steam'
CONDENSATE_ID = 'T6_recovered_condensate'


def _saturated_water(thermo, P, V):
    s = bst.Stream(None, Water=1., units='kg/hr', thermo=thermo)
    s.P = P
    s.vle(V=V, P=P)
    return s


class TurbineExhaustSteamGenerator(bst.Unit):
    """Exhaust-heated steam generator in a closed condensate loop."""
    _N_ins = 2
    _N_outs = 2
    _units = {'Recovered heat': 'kW', 'Steam': 'kg/hr',
              'Exhaust inlet temperature': 'K', 'Exhaust outlet temperature': 'K'}

    #: Kubis CAPEX!A157: 25,000 USD x 4.9 = 122,500 USD purchase, CE 400 (2004$); install 1.8.
    HX_PURCHASE_CE400 = 25_000 * 4.9
    HX_CE = 400.
    _F_BM_default = {'Heat recovery HX': 1.8}

    def _init(self, P_steam=KUBIS_STEAM_P_PA, approach_K=KUBIS_APPROACH_K, own_capital=False):
        self.P_steam = P_steam
        self.approach_K = approach_K
        #: True only where the boiler unit has no 'Heat recovery HX' line (SAF A).
        self.own_capital = own_capital

    def _run(self):
        exhaust, condensate = self.ins
        cooled, steam = self.outs
        if exhaust.F_mass <= 0.:
            raise RuntimeError(f'{self.ID}: the turbine exhaust is empty (no biogas to the '
                               'turbine?); nothing to recover')
        cooled.copy_like(exhaust)
        liq = _saturated_water(steam.thermo, self.P_steam, 0.)
        T_out = liq.T + self.approach_K
        if exhaust.T <= T_out:
            raise RuntimeError(f'{self.ID}: exhaust inlet {exhaust.T - 273.15:.1f} C is not above '
                               f'{T_out - 273.15:.1f} C; no heat can be recovered')
        cooled.T = T_out
        cooled.phase = 'g'
        Q = exhaust.H - cooled.H
        if condensate.F_mass > 0.:
            if abs(condensate.imass['Water'] - condensate.F_mass) > 1e-9 * condensate.F_mass:
                raise RuntimeError(f'{self.ID}: condensate return is not pure water')
            h_in = condensate.H / condensate.F_mass
        else:   # first pass of the loop: saturated liquid at P_steam
            h_in = liq.H / liq.F_mass
        vap = _saturated_water(steam.thermo, self.P_steam, 1.)   # 1 kg/hr saturated steam
        dh = vap.H / vap.F_mass - h_in            # kJ/kg to make saturated steam
        vap.scale(Q / dh / vap.F_mass)
        steam.copy_like(vap)
        self._Q = Q

    def _design(self):
        exhaust, condensate = self.ins
        cooled, steam = self.outs
        # Water dew point from the partial pressure. thermosteam's dew_point_at_P
        # returns pure-water T_sat when the permanent gases are phase-locked
        # to gas (checker 2026-11-09: 99.97 vs 45.04 C), so it is not used.
        y_w = cooled.imol['Water'] / cooled.F_mol
        T_dew = cooled.chemicals.Water.Tsat(y_w * cooled.P) if y_w > 0. else 0.
        if T_dew >= cooled.T:
            raise RuntimeError(f'{self.ID}: cooled exhaust at {cooled.T - 273.15:.1f} C is at or '
                               f'below its water dew point {T_dew - 273.15:.1f} C')
        # Closed loop: condensate returned == steam made (after convergence).
        if abs(condensate.F_mass - steam.F_mass) > _LOOP_RTOL * max(steam.F_mass, 1.):
            raise RuntimeError(f'{self.ID}: condensate loop not closed (return '
                               f'{condensate.F_mass:,.1f} vs steam {steam.F_mass:,.1f} kg/hr)')
        # Energy: heat released by the exhaust == heat taken by the water.
        Q_water = steam.H - condensate.H
        if abs(Q_water - self._Q) > 1e-3 * abs(self._Q):
            raise RuntimeError(f'{self.ID}: exhaust heat {self._Q:.6g} != water heat '
                               f'{Q_water:.6g} kJ/hr')
        D = self.design_results
        D['Recovered heat'] = self._Q / 3600.
        D['Steam'] = steam.F_mass
        D['Exhaust inlet temperature'] = exhaust.T
        D['Exhaust outlet temperature'] = cooled.T
        self.exhaust_dew_point_K = T_dew

    def _cost(self):
        if self.own_capital:
            self.baseline_purchase_costs['Heat recovery HX'] = (
                self.HX_PURCHASE_CE400 * bst.CE / self.HX_CE)
        # else: the boiler unit's 'Heat recovery HX' line carries it (Kubis CAPEX!A157)


class StripperRecoveredSteamSide(bst.Unit):
    """Steam side of the stripper reboiler shell: condenses the recovered steam
    to saturated liquid at its own pressure. Its heat is charged to the
    stripper reboiler (beer_stripper_energy_balance_2026_11_09)."""
    _N_ins = 1
    _N_outs = 1
    _units = {'Heat to stripper reboiler': 'kW'}
    dT_approach_min = DT_APPROACH_MIN

    def _run(self):
        steam, = self.ins
        condensate, = self.outs
        condensate.copy_like(steam)
        if condensate.F_mass > 0.:
            condensate.vle(V=0., P=steam.P)

    def _design(self):
        steam, = self.ins
        condensate, = self.outs
        self.design_results['Heat to stripper reboiler'] = (steam.H - condensate.H) / 3600.

    def _cost(self):
        pass   # the shell is the stripper reboiler, sized on its full duty


def _bt_line_installed(BT, name):
    """Installed cost of one boiler cost line as the TEA counts it: baseline
    purchase x CE / item CE x F_BM (the gas boiler's installed_cost override,
    capex_installation_factor_fix.py; BT.installed_costs is NOT CE-scaled for
    these 2004$ lines)."""
    base = BT.baseline_purchase_costs.get(name)
    item = BT.cost_items.get(name)
    if base is None or item is None:
        return None
    return base * bst.CE / item.CE * BT.F_BM.get(name, 1.)


def _get(FE, kind, ID):
    return getattr(getattr(FE, kind), ID, None)


def turbine_exhaust_heat_recovery_applied(FE, tea):
    """True when the closed loop is in the TEA system, fed by the live turbine
    exhaust, and its heat is charged to the stripper reboiler."""
    from beer_stripper_energy_balance_2026_11_09 import beer_stripper_energy_balance_applied
    hrx, side = _get(FE, 'unit', HRX_ID), _get(FE, 'unit', SIDE_ID)
    expander, stripper = _get(FE, 'unit', EXPANDER_ID), _get(FE, 'unit', 'T6_LiveStripper')
    exhaust = _get(FE, 'stream', EXHAUST_ID)
    if any(x is None for x in (hrx, side, expander, stripper, exhaust)):
        return False
    units = set(tea.system.units)
    if not {hrx, side, expander, stripper} <= units:
        return False
    if exhaust.source is not expander or hrx.ins[0] is not exhaust:
        return False
    if side.ins[0] is not hrx.outs[1] or hrx.ins[1] is not side.outs[0]:
        return False
    if not beer_stripper_energy_balance_applied(FE) or stripper.recovered_steam_supply is not side:
        return False
    Q_side = side.ins[0].H - side.outs[0].H
    return (stripper.Q_recovered is not None and Q_side > 0.
            and abs(stripper.Q_recovered - Q_side) <= 1e-6 * Q_side + 1.)


def apply_turbine_exhaust_heat_recovery(pellet_result, verbose=True,
                                        require_pasteurization_condenser=True):
    """Build the closed steam loop on the live turbine exhaust, link it to the
    energy-balanced stripper, and re-simulate the plant. Returns a report."""
    from scenario_ii_resim_fix import resimulate_pellet_system_with_added_units
    from beer_stripper_energy_balance_2026_11_09 import (
        STRIPPER_ID, beer_stripper_energy_balance_applied, _state as stripper_state)
    FE = pellet_result['F']
    tea = pellet_result['tea']
    BT = _get(FE, 'unit', 'BT')
    expander = _get(FE, 'unit', EXPANDER_ID)
    stripper = _get(FE, 'unit', STRIPPER_ID)
    if BT is None or expander is None:
        raise RuntimeError(f'turbine exhaust heat recovery: BT or {EXPANDER_ID} missing '
                           '(Tier A Task 4 not applied?)')
    if expander not in set(tea.system.units):
        raise RuntimeError(f'{EXPANDER_ID} is not in the TEA system (Tier A re-simulation '
                           'failed?); its exhaust would be stale')
    if not beer_stripper_energy_balance_applied(FE):
        raise RuntimeError('apply beer_stripper_energy_balance_2026_11_09 first')
    if stripper.recovered_steam_supply is not None:
        raise RuntimeError(f'{STRIPPER_ID} already has a recovered steam supply')
    exhaust = expander.outs[0]
    if exhaust.ID != EXHAUST_ID:
        raise RuntimeError(f'{EXPANDER_ID}.outs[0] is {exhaust.ID!r}, expected {EXHAUST_ID!r}')
    if exhaust.sink is not None:
        raise RuntimeError(f'{EXHAUST_ID} already feeds {exhaust.sink.ID}; refusing to rewire')

    NG_before = BT.natural_gas.F_mass
    BT_power_before = BT.power_utility.production
    BT_steam_kW_before = sum([h.duty for h in BT.steam_utilities]) / 3600.

    own_capital = not BT.baseline_purchase_costs.get('Heat recovery HX', 0.) > 0.
    # Create the units in the build's own flowsheet, whatever the active one is.
    previous_flowsheet = bst.main_flowsheet.get_flowsheet()
    bst.main_flowsheet.set_flowsheet(FE)
    try:
        condensate = bst.Stream(CONDENSATE_ID, thermo=exhaust.thermo)
        hrx = TurbineExhaustSteamGenerator(HRX_ID, ins=(exhaust, condensate),
                                           outs=(COOLED_EXHAUST_ID, STEAM_ID),
                                           own_capital=own_capital)
        side = StripperRecoveredSteamSide(SIDE_ID, ins=hrx-1, outs=condensate)
    finally:
        bst.main_flowsheet.set_flowsheet(previous_flowsheet)
    stripper.recovered_steam_supply = side
    try:
        resimulate_pellet_system_with_added_units(pellet_result, [hrx, side])
    except Exception:
        # Undo the links so a caller that catches this does not keep them. The
        # old system and TEA are untouched; BT and the stripper keep the failed
        # run's results until the next simulate.
        stripper.recovered_steam_supply = None
        hrx.ins[0] = None
        raise
    tea = pellet_result['tea']
    from beer_stripper_energy_balance_2026_11_09 import (
        assert_pasteurization_steam_current, assert_stripper_bracketed)
    assert_stripper_bracketed(stripper)
    pasteurization = assert_pasteurization_steam_current(
        FE, tea, required=require_pasteurization_condenser)
    if not turbine_exhaust_heat_recovery_applied(FE, tea):
        raise RuntimeError('turbine exhaust heat recovery: loop not in the TEA system or its '
                           'heat not charged to the stripper reboiler after re-simulation')
    D = hrx.design_results
    report = {
        'applied': True,
        'exhaust_kg_hr': exhaust.F_mass,
        'exhaust_in_C': D['Exhaust inlet temperature'] - 273.15,
        'exhaust_out_C': D['Exhaust outlet temperature'] - 273.15,
        'exhaust_water_dew_point_C': hrx.exhaust_dew_point_K - 273.15,
        'recovered_heat_kW': D['Recovered heat'],
        'steam_kg_hr': D['Steam'],
        'steam_T_C': hrx.outs[1].T - 273.15,
        'steam_P_atm': hrx.outs[1].P / 101325.,
        'reboiler_approach_K': stripper.recovered_steam_approach_K,
        'stripper': stripper_state(stripper),
        'BT_net_steam_duty_kW_before': BT_steam_kW_before,
        'BT_net_steam_duty_kW_after': sum([h.duty for h in BT.steam_utilities]) / 3600.,
        'natural_gas_kg_hr_before': NG_before,
        'natural_gas_kg_hr_after': BT.natural_gas.F_mass,
        'note': ('natural_gas_kg_hr_before is the state before this re-simulation; if the '
                 'stripper fix was applied without its own re-simulation, the change also '
                 'includes the stripper fix'),
        'pasteurization_steam': pasteurization,
        'hx_capital_on': HRX_ID if own_capital else 'BT',
        'hx_installed_cost_USD': (hrx.installed_cost if own_capital else
                                  _bt_line_installed(BT, 'Heat recovery HX')),
        'BT_power_production_kW_before': BT_power_before,
        'BT_power_production_kW_after': BT.power_utility.production,
    }
    if verbose:
        print('  [exhaust HRX] turbine exhaust -> steam -> beer stripper reboiler (closed loop; '
              'Kubis & Lynd 2023 p. 3845):')
        print(f"    exhaust {report['exhaust_kg_hr']:,.0f} kg/hr, {report['exhaust_in_C']:.1f} C -> "
              f"{report['exhaust_out_C']:.1f} C (water dew point {report['exhaust_water_dew_point_C']:.1f} C)")
        print(f"    recovered {report['recovered_heat_kW']:,.0f} kW = {report['steam_kg_hr']:,.0f} kg/hr "
              f"steam at {report['steam_P_atm']:.2f} atm, {report['steam_T_C']:.1f} C; reboiler "
              f"approach {report['reboiler_approach_K']:.1f} K")
        st = report['stripper']
        print(f"    stripper reboiler: energy balance {st['Q_energy_balance_kW']:,.0f} kW (process side); "
              f"supplied at efficiency {st['heat_transfer_efficiency']} by recovered steam "
              f"{st['Q_recovered_kW']:,.0f} kW + utility steam {st['reboiler_utility_kW']:,.0f} kW; "
              f"MESH bottom stage alone {st['Q_MESH_reported_kW']:,.0f} kW")
        from beer_stripper_energy_balance_2026_11_09 import _print_pasteurization
        _print_pasteurization(pasteurization)
        print(f"    'Heat recovery HX' capital (Kubis CAPEX!A157) on {report['hx_capital_on']}: "
              f"{report['hx_installed_cost_USD']:,.0f} USD installed")
        print(f"    boiler net steam duty {BT_steam_kW_before:,.0f} -> "
              f"{report['BT_net_steam_duty_kW_after']:,.0f} kW; natural gas {NG_before:,.1f} -> "
              f"{report['natural_gas_kg_hr_after']:,.1f} kg/hr; boiler power production "
              f"{BT_power_before:,.0f} -> {report['BT_power_production_kW_after']:,.0f} kW "
              "(both include the stripper changes if they were not yet simulated)")
    return report
