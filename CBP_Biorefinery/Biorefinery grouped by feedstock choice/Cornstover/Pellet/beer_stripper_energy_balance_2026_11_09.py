# -*- coding: utf-8 -*-
"""
beer_stripper_energy_balance_2026_11_09.py
==========================================
Two changes to the live beer stripper (T6_LiveStripper, built by Tier B from
beer_stripper_column.BeerStripperColumn), decided by Kay Glass on 2026-11-09.
beer_stripper_column.py itself is not edited; the live unit's class is swapped
to a subclass defined here (same pattern as gas_boiler_duty_scaling_cornstover.py).

1. Feed stage 20 -> 1 (stage 0 is the top; biosteam MESHDistillation puts the
   'Reflux' spec on stage 0 and the 'Boilup' spec on stage -1,
   units/distillation.py:2497-2498).
   Kubis & Lynd 2023 p. 3844 call the revised beer column "a conventional
   stripping column" with "wet ethanol vapor leaving the top stage" and do not
   give its feed stage ("stage number and feed stages were decided
   heuristically"). In a conventional stripping column the liquid feed enters
   at the top. SOURCE STILL NEEDED (Kay to confirm a textbook page; candidates
   not yet checked: Wankat, Separation Process Engineering, stripping columns
   in the McCabe-Thiele chapter; Seader, Henley & Roper, Separation Process
   Principles, reboiled stripping). Stage 0 itself is not used: with
   reflux=None the installed MESH solver returns a non-physical solution for a
   feed on stage 0 (stage temperatures 93-100 C, below the feed's 129.5 C
   bubble point at 3.2 atm, and a negative reboiler duty; writer's test 2026-11-09).
   The old feed_stage=20 had no source.

2. Reboiler duty from the whole-column energy balance.
   MESHDistillation sets the reboiler duty from the bottom stage alone
   (_simulate_condenser_and_reboiler, units/distillation.py:2707:
   reboiler.simulate_as_auxiliary_exchanger(bottom.ins, bottom.outs)). For
   this condenser-less column the stage enthalpy balances above the reboiler
   do not close, and the reported duty does not change with feed subcooling.
   Writer's test (water/ethanol at the 2019 beer flow, 3.2 atm, 109.8 C feed;
   all process-side, before any heat-transfer efficiency): feed stage 20,
   MESH 52.2 MW vs 64.7 MW by energy balance; stage 1, MESH 23.8 MW vs
   39.1 MW. This class sets the (process-side) duty to

       Q = H(overhead vapor) + H(stillage) - H(beer feed)        [kJ/hr]

   from the column's own inlet/outlet streams, i.e. the heat the reboiler must
   supply for the products the column reports. The stage profile (and so the
   tray count, diameter and column cost) is still the MESH solution.
   KNOWN LIMIT: in that MESH solution the separation does not respond to the
   feed enthalpy (checker, 2026-11-09: feed at 100, 109.8 and 120 C give the
   same overhead and boilup); only Q moves. So feed preheat changes the
   steam, not the vapour sent to the rectifier.

Recovered steam share (used by turbine_exhaust_heat_recovery_2026_11_09.py)
-------------------------------------------------------------------------
If ``stripper.recovered_steam_supply`` is set to a unit whose ins[0] is a
steam stream and outs[0] its condensate, the reboiler is one shell heated by
two steam sources: the real recovered steam, which condenses in it
(Q_rec = H(steam) - H(condensate), from those streams), and plant utility
steam for the rest. Both sources lose heat through the same shell, so the
reboiler's own heat-transfer efficiency eta (the utility agent's, as for any
BioSTEAM reboiler) applies to both: the shell must be supplied Q / eta, of
which the recovered steam supplies Q_rec and utility steam the rest,
Q / eta - Q_rec. No new efficiency parameter is introduced. The shell area is
the sum of two sections, each sized on the heat that source supplies at its
own temperature difference (BioSTEAM's LMTD/heuristic U, HX._design); with no
recovered steam this is exactly the stock reboiler area. It raises if the
recovered steam would supply all of Q / eta or more.

Interface
---------
apply_beer_stripper_feed_stage_and_energy_balance(pellet_result, resimulate=False) -> report
beer_stripper_energy_balance_applied(FE, tea=None) -> bool
assert_pasteurization_steam_current(FE, tea, required=True) -> dict (re-runs
    Tier B's rectifier-condenser shortfall guard after the stripper change)
assert_stripper_bracketed(stripper) (raises if the boilup search fell back)
"""
from __future__ import annotations

__all__ = ('STRIPPER_ID', 'FEED_STAGE', 'EnergyBalancedStripperMixin',
           'RecoveredSteamSharedReboiler',
           'apply_beer_stripper_feed_stage_and_energy_balance',
           'beer_stripper_energy_balance_applied', 'assert_pasteurization_steam_current',
           'assert_stripper_bracketed')

from biosteam.units.heat_exchange import HX, HXutility

STRIPPER_ID = 'T6_LiveStripper'   # tier_b_live_splice_cornstover.py:877-880
#: Feed stage chosen by Kay Glass 2026-11-09 (0 = top). Source pending, see docstring.
FEED_STAGE = 1
_OLD_FEED_STAGE = 20              # beer_stripper_column.py:130 default
_DUTY_EPS = 1.0                   # kJ/hr


class RecoveredSteamSharedReboiler(HXutility):
    """Reboiler shell shared by recovered steam (a real stream) and utility
    steam. Set by EnergyBalancedStripperMixin on the column's reboiler each time
    the column is designed (the column adopts a fresh reboiler object from its
    final trial column every run, beer_stripper_column.py:264-269)."""
    line = 'Heat exchanger'
    recovered_duty = 0.0          # kJ/hr supplied by the recovered-steam stream
    recovered_streams = None      # (steam_in, condensate_out) or None
    _sizing_duty = None
    _lmtd_pair = 'utility'

    @property
    def total_heat_transfer(self):
        """kJ/hr used by HX._design: the heat supplied to the shell (one shell)."""
        if self._sizing_duty is None:
            return abs(self.net_duty)
        return abs(self._sizing_duty)

    # HXutility binds Q = total_heat_transfer at class level; rebind so .Q agrees.
    Q = total_heat_transfer

    def get_streams(self):
        if self._lmtd_pair == 'recovered' and self.recovered_streams is not None:
            steam, condensate = self.recovered_streams
            return self.ins[0], steam, self.outs[0], condensate
        return HXutility.get_streams(self)

    def _design(self, duty=None):
        if duty is None:
            raise ValueError(f'{self.ID}: the column must pass the reboiler duty explicitly')
        inlet, outlet = self.ins[0], self.outs[0]
        T_in, T_out = inlet.T, outlet.T
        if T_out < T_in:
            T_out = T_in   # heating branch of HXutility._design's clamp (heat_exchange.py:618-621)
        # Select the utility agent and its efficiency exactly as the stock
        # reboiler would (HXutility._design, heat_exchange.py:622-624).
        hu = self.add_heat_utility(duty, T_in, T_out,
                                   heat_transfer_efficiency=self.heat_transfer_efficiency,
                                   hxn_ok=True)
        eta = hu.heat_transfer_efficiency or hu.agent.heat_transfer_efficiency
        supplied = duty / eta                       # heat the shell must be supplied
        utility_supplied = supplied - self.recovered_duty
        if utility_supplied <= _DUTY_EPS:
            raise ValueError(
                f'{self.ID}: recovered steam supplies {self.recovered_duty / 3.6e6:,.2f} MW but '
                f'the shell needs only {supplied / 3.6e6:,.2f} MW; surplus recovered steam has '
                'nowhere to go in this design')
        # Re-run the same heat utility on the reduced process-side duty, same agent:
        # its utility duty becomes (duty - eta*Q_rec)/eta = Q/eta - Q_rec.
        hu(duty - eta * self.recovered_duty, T_in, T_out, agent=hu.agent)
        self.heat_transfer_efficiency_used = eta
        # Area: each source's supplied heat at its own temperature difference, summed.
        self._lmtd_pair = 'utility'
        self._sizing_duty = utility_supplied
        HX._design(self)
        area_u = self.design_results.get('Area', 0.0)
        results = dict(self.design_results)
        area_r = 0.0
        if self.recovered_streams is not None and self.recovered_duty > _DUTY_EPS:
            self._lmtd_pair = 'recovered'
            self._sizing_duty = self.recovered_duty
            self.design_results.clear()
            try:
                HX._design(self)
                area_r = self.design_results.get('Area', 0.0)
                results['Log-mean temperature difference, recovered steam'] = \
                    self.design_results.get('Log-mean temperature difference')
            finally:
                self._lmtd_pair = 'utility'
        self._sizing_duty = supplied
        self.design_results.clear()
        self.design_results.update(results)
        self.design_results['Area'] = area_u + area_r
        self.area_utility_share = area_u
        self.area_recovered_share = area_r


class EnergyBalancedStripperMixin:
    """Mixed in front of the live stripper's class (see module docstring)."""
    recovered_steam_supply = None
    Q_MESH_reported = None        # kJ/hr, bottom-stage duty MESH computed
    Q_energy_balance = None       # kJ/hr, whole-column duty used
    Q_recovered = None            # kJ/hr, recovered steam condensed in the reboiler

    def _simulate_condenser_and_reboiler(self):
        # Fail loudly on every simulate (UA samples included), not only at build
        # time: a boilup that fell back to a bound would price a wrong stillage.
        assert_stripper_bracketed(self)
        super()._simulate_condenser_and_reboiler()
        reb = self.reboiler
        self.Q_MESH_reported = sum([hu.unit_duty for hu in reb.heat_utilities])
        Q = sum([s.H for s in self.outs]) - sum([s.H for s in self.ins])
        if not Q > 0.:
            raise RuntimeError(f'{self.ID}: whole-column energy balance gives a reboiler duty '
                               f'of {Q:.4g} kJ/hr')
        supply = self.recovered_steam_supply
        if supply is not None:
            steam, condensate = supply.ins[0], supply.outs[0]
            Q_rec = steam.H - condensate.H
            approach = condensate.T - reb.outs[0].T
            if approach < supply.dT_approach_min:
                raise RuntimeError(
                    f'{self.ID}: recovered steam condenses at {condensate.T - 273.15:.2f} C but '
                    f'the reboiler boils at {reb.outs[0].T - 273.15:.2f} C (approach '
                    f'{approach:+.2f} K < {supply.dT_approach_min} K)')
            self.recovered_steam_approach_K = approach
        else:
            steam = condensate = None
            Q_rec = 0.0
        if type(reb) is not RecoveredSteamSharedReboiler:
            if type(reb) is not HXutility:
                raise TypeError(f'{self.ID}: unexpected reboiler class {type(reb).__name__}')
            reb.__class__ = RecoveredSteamSharedReboiler
        reb.recovered_duty = Q_rec
        reb.recovered_streams = (steam, condensate) if supply is not None else None
        reb.simulate(run=False, design_kwargs=dict(duty=Q))
        self.Q_energy_balance = Q
        self.Q_recovered = Q_rec


_EB_CLASSES = {}


def beer_stripper_energy_balance_applied(FE, tea=None):
    """True when the live stripper is the energy-balanced class at the new feed
    stage; with ``tea``, also that it is in tea.system and has been designed."""
    s = getattr(FE.unit, STRIPPER_ID, None)
    ok = (s is not None and isinstance(s, EnergyBalancedStripperMixin)
          and list(s.feed_stages) == [FEED_STAGE])
    if ok and tea is not None:
        ok = s in set(tea.system.units) and s.Q_energy_balance is not None
    return ok


def assert_stripper_bracketed(s):
    """Raise if the stripper's boilup search fell back to a bound
    (beer_stripper_column.py:236-243 sets boilup_bracket_failed) at the new
    feed stage. The drivers' own Tier B check only saw the stage-20 state."""
    if getattr(s, 'boilup_bracket_failed', False):
        raise RuntimeError(f'{s.ID}: the boilup search did not bracket the 0.05% stillage '
                           f'target at feed stage {FEED_STAGE}; it fell back to a bound '
                           f'(boilup={s.boilup})')


def assert_pasteurization_steam_current(FE, tea, required=True):
    """Re-run Tier B's guard on the rectifier's steam-generating condenser
    (steam_generating_condenser_cornstover.SteamGeneratingCondenser.
    assert_water_side_current, which raises on a shortfall or a stale steam
    path; first called in tier_b_live_splice_cornstover.py:1178). The stripper
    change makes the rectifier overhead drier and its condenser smaller, so the
    pasteurization steam it raises must be re-checked after every change here."""
    found = [u.condenser for u in tea.system.units
             if type(getattr(u, 'condenser', None)).__name__ == 'SteamGeneratingCondenser']
    if not found:
        if required:
            raise RuntimeError('no SteamGeneratingCondenser in the TEA system, so the '
                               'pasteurization steam cannot be re-checked (Tier B installs it '
                               'unless use_two_feed_column=True)')
        return {'checked': False, 'reason': 'no SteamGeneratingCondenser in the TEA system'}
    out = {'checked': True}
    for c in found:
        c.assert_water_side_current()
        out[c.ID] = {'condensing_duty_GJ_hr': (c.Q_residual - c.Q_to_water) / 1e6,
                     'to_water_GJ_hr': c.Q_to_water / 1e6,
                     'residual_to_cooling_GJ_hr': c.Q_residual / 1e6,
                     'shortfall_GJ_hr': c.shortfall / 1e6}
    return out


def apply_beer_stripper_feed_stage_and_energy_balance(pellet_result, resimulate=False,
                                                      verbose=True,
                                                      require_pasteurization_condenser=True):
    """Swap the live stripper to the energy-balanced class and set its feed
    stage. With resimulate=True, re-simulate pellet_result['tea'].system (no
    unit-set change, so no rebuild is needed). Returns a report dict."""
    FE = pellet_result['F']
    tea = pellet_result['tea']
    s = getattr(FE.unit, STRIPPER_ID, None)
    if s is None:
        raise RuntimeError(f'{STRIPPER_ID} not in the flowsheet (Tier B not applied?)')
    if s not in set(tea.system.units):
        raise RuntimeError(f'{STRIPPER_ID} is not in the TEA system')
    if isinstance(s, EnergyBalancedStripperMixin):
        raise RuntimeError(f'{STRIPPER_ID} is already energy-balanced; apply once per build')
    if list(s.feed_stages) != [_OLD_FEED_STAGE]:
        raise RuntimeError(f'{STRIPPER_ID}.feed_stages is {list(s.feed_stages)}, expected '
                           f'[{_OLD_FEED_STAGE}] (beer_stripper_column.py default)')
    if s.condenser is not None:
        raise RuntimeError(f'{STRIPPER_ID} has a condenser; this module is for the '
                           'condenser-less stripper')
    before = {'overhead_kg_hr': s.outs[0].F_mass,
              'overhead_ethanol_wt': s.outs[0].imass['Ethanol'] / s.outs[0].F_mass,
              'reboiler_utility_kW': sum([hu.duty for hu in s.heat_utilities
                                          if hu.duty > 0.]) / 3600.}
    cls = type(s)
    new_cls = _EB_CLASSES.get(cls)
    if new_cls is None:
        new_cls = type('EnergyBalanced' + cls.__name__, (EnergyBalancedStripperMixin, cls), {})
        _EB_CLASSES[cls] = new_cls
    s.__class__ = new_cls
    s.feed_stages = type(s.feed_stages)([FEED_STAGE])
    report = {'applied': True, 'feed_stage': FEED_STAGE, 'before': before}
    if resimulate:
        tea.system.simulate()
        assert_stripper_bracketed(s)
        report['after'] = _state(s)
        report['pasteurization_steam'] = assert_pasteurization_steam_current(
            FE, tea, required=require_pasteurization_condenser)
    if verbose:
        print(f'  [stripper] {STRIPPER_ID}: feed stage {_OLD_FEED_STAGE} -> {FEED_STAGE}; reboiler '
              'duty from the whole-column energy balance'
              + ('' if resimulate else ' (takes effect on the next simulate)'))
        if resimulate:
            _print_state(s)
            _print_pasteurization(report['pasteurization_steam'])
    return report


def _print_pasteurization(d):
    if not d.get('checked'):
        print(f"    [pasteurization steam] not checked: {d.get('reason')}")
        return
    for k, v in d.items():
        if k == 'checked':
            continue
        print(f"    [pasteurization steam] {k}: condensing {v['condensing_duty_GJ_hr']:,.1f} GJ/hr, "
              f"to steam {v['to_water_GJ_hr']:,.1f}, to cooling {v['residual_to_cooling_GJ_hr']:,.1f}, "
              f"shortfall {v['shortfall_GJ_hr']:,.3f} (guard passed)")


def _state(s):
    return {'overhead_kg_hr': s.outs[0].F_mass,
            'overhead_ethanol_wt': s.outs[0].imass['Ethanol'] / s.outs[0].F_mass,
            'stillage_ethanol_wt': s.outs[1].imass['Ethanol'] / s.outs[1].F_mass,
            'boilup': s.boilup,
            'Q_MESH_reported_kW': s.Q_MESH_reported / 3600.,
            'Q_energy_balance_kW': s.Q_energy_balance / 3600.,
            'Q_recovered_kW': s.Q_recovered / 3600.,
            'reboiler_utility_kW': sum([hu.duty for hu in s.heat_utilities
                                        if hu.duty > 0.]) / 3600.,
            'heat_transfer_efficiency': getattr(s.reboiler, 'heat_transfer_efficiency_used', None),
            'boilup_bracket_failed': getattr(s, 'boilup_bracket_failed', None)}


def _print_state(s):
    d = _state(s)
    print(f"    overhead {d['overhead_kg_hr']:,.0f} kg/hr at {100 * d['overhead_ethanol_wt']:.1f} wt% "
          f"ethanol; stillage {100 * d['stillage_ethanol_wt']:.4f} wt%; boilup {d['boilup']:.3f}")
    print(f"    reboiler duty: MESH bottom stage {d['Q_MESH_reported_kW']:,.0f} kW, energy balance "
          f"{d['Q_energy_balance_kW']:,.0f} kW, recovered steam {d['Q_recovered_kW']:,.0f} kW, "
          f"utility steam {d['reboiler_utility_kW']:,.0f} kW (supplied; shell efficiency "
          f"{d['heat_transfer_efficiency']})")
