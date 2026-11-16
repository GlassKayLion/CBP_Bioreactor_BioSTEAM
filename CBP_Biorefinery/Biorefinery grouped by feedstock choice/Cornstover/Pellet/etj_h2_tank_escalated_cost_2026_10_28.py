# -*- coding: utf-8 -*-
"""
etj_h2_tank_escalated_cost_2026_10_28.py
=========================================
!! SUPERSEDED 2026-10-29 -- NOT IMPORTED by any driver, the UA runner or ua_rules.
!! It copied Hafi's OLD QSDsan costing (one item, /5.04). Since 2026-10-30 T102 is
!! costed with Amos (1998)'s own method -- the same one-item formula WITHOUT the
!! unsourced /5.04 -- by etj_h2_tank_amos_cost_2026_10_30.py. Kept for the record only.

Re-cost the ETJ hydrogen storage tank T102 on Hafi Wadgama's CEPCI-escalated
basis (Kay Glass, decided 2026-10-28). Applied by
saf_config_a_2024_solids_bt_full_wwt.py and saf_config_b_2024_kubis_wwt_pellet.py
right after the ETJ H2 make-up fix (etj_h2_makeup_fix_2026_10_23.py).

Nothing in the ATJ package is edited (shared module rule). The live T102 instance
is moved to a local subclass of the live class.

The two costings of the same tank in Hafi's ATJ package
------------------------------------------------------
LIVE before this module -- atj_saf/atj_bst/atj_bst_units.py, HydrogenStorageTank
(:332-388; built by etj_no_facilities.py:74 as ``HydrogenStorageTank('T102',
ins=h2_in)``, so storage_period and tank_exp are the defaults 7 days and 0.75):

    _design:  capacity = H2 kg/h x storage_period x 24;
              N_vessels = ceil(capacity / 1300); parallel['self'] = N_vessels
    _cost:    'Total Cost' = (600 x 500) x (1300 / (500/2.2))**0.75 per vessel
              (no CEPCI escalation; the escalation lines are commented out, :384-387)

ESCALATED -- atj_saf/atj_baseline/units/storage_tanks.py, HydrogenStorageTank
(class :50, _design :83-87, _cost :89-96; the qsdsan version):

    _design:  capacity = H2 kg/h x storage_period x 24 (one item, no vessel count)
    _cost:    total = (600 x 500) x (capacity / (500/2.2))**tank_exp     (:92)
              total x (bst.CE / 381.1)                                    (:93)
              / 5.04  ->  'Total Cost'                                    (:94-96)

This module reproduces the ESCALATED basis's cost on the live instance:
same storage_period and tank_exp attributes (unchanged), same formula, same
'Total Cost' line, bare-module factor 1 for that line (neither of Hafi's
classes defines one for 'Total Cost', so BioSTEAM uses 1 in both,
biosteam 2.44.3 _unit.py:741-748). The only addition is the design result
D['Storage Days'] (no effect on cost).

Provenance of the constants (checked 2026-10-28)
------------------------------------------------
* Cost-year basis 1995 -> CEPCI 381.1: Amos, W. A. (1998), Costs of Storing and
  Transporting Hydrogen, NREL/TP-570-25106, Table 1 footnote (p. 17) and the
  other cost tables: "All costs are adjusted to 1995 dollars". 381.1 is the
  1995 annual-average CEPCI (Vatavuk, W. M. (2002), "Updating the Plant Cost
  Index", Chemical Engineering, January 2002, p. 62, Table 2).
* 600 USD/lb x 500 lb tank (300,000 USD) and 1,300 kg per vessel: Hafi's
  numbers, cited by him to Amos. Amos does NOT state 600 USD/lb or a 500 lb
  tank: Sec. 3.4 (p. 19) gives "$625-$2,080/kg ($280-$940/lb)" for compressed
  gas storage, and 1,300 kg is the largest LOW-pressure (1.2-1.6 MPa) spherical
  tank (Sec. 2.3, p. 13). 600 USD/lb lies inside Amos's range. Hafi's own live
  docstring calls the 300,000 USD an "Installed cost" (atj_bst_units.py:337-338),
  which bears on the 5.04 question below.
* Exponent 0.75: Amos Sec. 3.4 (p. 19), "Pressure vessel sizing exponents vary
  from 0.62 to 0.75" -- 0.75 is the top of that range.
* 5.04 ("remove Lang factor", storage_tanks.py:94): NO SOURCE in Hafi's code,
  and Amos does not say whether his costs are installed or purchase costs.
  UNSOURCED -- flagged to Kay 2026-10-28. It divides the tank cost by 5.04.
* Combined effect of /5.04 with a bare-module factor of 1 (disclosed): if 5.04
  really converts an installed or total cost back to a purchase cost, the
  installation cost is then dropped (F_BM = 1); if Amos's costs are already
  purchase costs, the /5.04 should not be applied. Either way the tank is
  likely under-counted relative to its own logic. Kept as Hafi wrote it, at
  Kay's request, pending a source for 5.04.

Effect (first-order, from the 2026-10-26 unit inventories, not re-run): the live
basis gives 43 vessels and 47.7 M USD installed; the escalated basis on the same
~55,800 kg of storage gives about 7.75 M USD (2024, CEPCI 800), in both SAF
configurations.

Applied once per build; idempotent. The tank is re-designed and re-costed in
place (``_setup`` + ``_summary``) so the drivers' MSSP, solved right after
without a full re-simulation, uses the new cost. Later simulate() calls (UA
samples) use the subclass methods directly.

Checks (fail loud): the sink of Hydrogen_In is the live
atj_bst_units.HydrogenStorageTank with an 'h2_flow' specification and no
instance-level _design/_cost override (which would shadow the new class); the
re-cost produces exactly one purchase line 'Total Cost' equal to the formula
and no parallel vessels.
"""
from __future__ import annotations

import biosteam as bst
from atj_saf.atj_bst.atj_bst_units import HydrogenStorageTank as _LiveHydrogenStorageTank

__all__ = ('EscalatedHydrogenStorageTank', 'apply_etj_h2_tank_escalated_cost',
           'etj_h2_tank_escalated_cost_applied',
           'HAFI_TANK_COST_USD', 'HAFI_TANK_CAPACITY_KG', 'AMOS_CEPCI_1995',
           'LANG_FACTOR_REMOVED', 'escalated_tank_cost')

#: 600 USD/lb x 500 lb (Hafi, storage_tanks.py:92; NOT stated in Amos 1998, whose Sec. 3.4
#: range is 280-940 USD/lb). MIS_SOURCED in parameters_provenance.csv.
HAFI_TANK_COST_USD = 600. * 500.
#: 500 lb in kg as Hafi writes it (500/2.2), storage_tanks.py:92. MIS_SOURCED (no 500 lb tank in Amos).
HAFI_TANK_CAPACITY_KG = 500. / 2.2
#: CEPCI 1995 annual average (Vatavuk 2002, Chem. Eng., Table 2); Amos 1998 costs are 1995 USD
#: (Table 1 footnote p. 17, same footnote under Table 4 p. 20).
AMOS_CEPCI_1995 = 381.1
#: Hafi's "remove Lang factor" divisor, storage_tanks.py:94. UNSOURCED (flagged 2026-10-28).
LANG_FACTOR_REMOVED = 5.04


def escalated_tank_cost(capacity_kg, tank_exp, CE):
    """Hafi's escalated 'Total Cost' (storage_tanks.py:92-94), USD at index CE."""
    total = HAFI_TANK_COST_USD * (capacity_kg / HAFI_TANK_CAPACITY_KG) ** tank_exp
    return total * (CE / AMOS_CEPCI_1995) / LANG_FACTOR_REMOVED


class EscalatedHydrogenStorageTank(_LiveHydrogenStorageTank):
    """Hafi's escalated costing (atj_baseline/units/storage_tanks.py: _design :83-87,
    _cost :89-96) on
    the live atj_bst class: one 'Total Cost' line scaled on the whole storage
    capacity, escalated from 1995 USD with bst.CE, divided by 5.04."""

    _units = {'Storage Days': 'days', 'Total Capacity': 'kg'}
    _F_BM_default = {'Total Cost': 1.}
    line = _LiveHydrogenStorageTank.line   # keep the live class's report label

    def _design(self):
        D = self.design_results
        D['Storage Days'] = self.storage_period
        D['Total Capacity'] = self.ins[0].F_mass * self.storage_period * 24.
        # No parallel vessels: the escalated basis costs the capacity as one item.

    def _cost(self):
        self.baseline_purchase_costs['Total Cost'] = escalated_tank_cost(
            self.design_results['Total Capacity'], self.tank_exp, bst.CE)


def _find_tank(FE):
    feed = FE.stream.Hydrogen_In
    tank = feed.sink
    if tank is None:
        raise RuntimeError('Hydrogen_In has no sink; cannot find the ETJ H2 storage tank')
    if not isinstance(tank, _LiveHydrogenStorageTank):
        raise RuntimeError(f'Hydrogen_In feeds {tank.ID} ({type(tank).__name__}), '
                           'not the ATJ HydrogenStorageTank')
    names = [getattr(getattr(s, 'f', None), '__name__', '') for s in tank.specifications]
    if 'h2_flow' not in names:
        raise RuntimeError(f'{tank.ID} has no h2_flow specification (found {names}); '
                           'this is not the ETJ make-up tank this module was written for')
    return tank


def etj_h2_tank_escalated_cost_applied(FE):
    """True if the ETJ H2 storage tank is on the escalated basis."""
    return type(_find_tank(FE)) is EscalatedHydrogenStorageTank


def apply_etj_h2_tank_escalated_cost(FE, verbose=True):
    """Move T102 to the escalated costing and re-cost it in place.
    Returns a report dict (before/after costs, capacity, settings)."""
    tank = _find_tank(FE)
    if type(tank) is EscalatedHydrogenStorageTank:
        return {'applied': True, 'already_applied': True, 'unit': tank.ID}
    if type(tank) is not _LiveHydrogenStorageTank:
        raise RuntimeError(f'{tank.ID} is a {type(tank).__name__}, a subclass this module '
                           'does not know; refusing to replace its costing')
    shadowing = [m for m in ('_design', '_cost') if m in vars(tank)]
    if shadowing:
        raise RuntimeError(f'{tank.ID} has instance-level {shadowing} (a wrapper installed '
                           'before the re-cost); they would shadow the new class. Apply this '
                           'module before any UA wrapping or System debug/profile mode.')
    before = {
        'purchase_cost_USD': float(tank.purchase_cost),
        'installed_cost_USD': float(tank.installed_cost),
        'n_vessels': int(tank.parallel.get('self', 1)),
    }
    tank.__class__ = EscalatedHydrogenStorageTank
    tank.F_BM['Total Cost'] = 1.
    tank._setup()        # clears parallel, purchase/installed costs, _costs_loaded (_unit.py:805-819)
    tank._summary()      # _design, _cost, _load_costs (_unit.py:955-965)
    bpc = tank.baseline_purchase_costs
    if list(bpc) != ['Total Cost'] or not bpc['Total Cost'] > 0.:
        raise RuntimeError(f'{tank.ID}: unexpected purchase lines after re-cost: {dict(bpc)}')
    expected = escalated_tank_cost(tank.design_results['Total Capacity'], tank.tank_exp, bst.CE)
    if abs(bpc['Total Cost'] - expected) > 1e-9 * expected:
        raise RuntimeError(f"{tank.ID}: 'Total Cost' {bpc['Total Cost']} != formula {expected}")
    if int(tank.parallel.get('self', 1)) != 1:
        raise RuntimeError(f'{tank.ID}: parallel vessels left after re-cost: {tank.parallel}')
    report = {
        'applied': True, 'already_applied': False, 'unit': tank.ID,
        'storage_period_days': tank.storage_period, 'tank_exp': tank.tank_exp,
        'capacity_kg': float(tank.design_results['Total Capacity']),
        'CEPCI': float(bst.CE),
        'before': before,
        'after': {'purchase_cost_USD': float(tank.purchase_cost),
                  'installed_cost_USD': float(tank.installed_cost)},
    }
    if verbose:
        b, a = before, report['after']
        print(f"  [H2 tank] {tank.ID} re-costed on Hafi's escalated basis "
              f"(storage_tanks.py; CEPCI {bst.CE:g}/381.1, /5.04): "
              f"{b['n_vessels']} vessels, {b['installed_cost_USD']/1e6:,.2f} M installed -> "
              f"one item, {a['installed_cost_USD']/1e6:,.2f} M installed "
              f"(capacity {report['capacity_kg']:,.0f} kg, {tank.storage_period} days)")
    return report
