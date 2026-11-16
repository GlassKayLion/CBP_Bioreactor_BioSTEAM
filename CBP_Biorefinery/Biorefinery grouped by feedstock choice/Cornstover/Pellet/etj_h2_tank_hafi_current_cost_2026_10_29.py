# -*- coding: utf-8 -*-
"""
etj_h2_tank_hafi_current_cost_2026_10_29.py
============================================
!! SUPERSEDED 2026-10-30 -- NOT IMPORTED by any driver, the UA runner or ua_rules.
!! Splitting storage into 1,300 kg vessels is not Amos (1998)'s method (he costs one
!! item on the whole storage, App. A.1 p. A-4); T102 is now costed with Amos's own
!! method by etj_h2_tank_amos_cost_2026_10_30.py. CORRECTIONS to the text below:
!! 600 USD/lb and the 500 lb tank ARE in Amos (Table 10, p. 28; App. D.0, p. D-2);
!! 1,300 kg is also Amos's stated practical limit for compressed gas storage
!! (Sec. 5.3, p. 26, Taylor et al. 1986), not only the low-pressure sphere of p. 13.
!! Kept for the record only.

Cost the ETJ hydrogen storage tank T102 the way Hafi Wadgama costs his H2
storage tank in his CURRENT code (Kay Glass, decided 2026-10-29). Applied by
saf_config_a_2024_solids_bt_full_wwt.py and saf_config_b_2024_kubis_wwt_pellet.py
right after the ETJ H2 make-up fix (etj_h2_makeup_fix_2026_10_23.py).

Supersedes etj_h2_tank_escalated_cost_2026_10_28.py (no longer imported). That
module copied Hafi's OLD QSDsan baseline (atj_baseline/units/storage_tanks.py, one
item scaled on the whole capacity, divided by 5.04); his current code does neither.

Source copied (read 2026-10-29)
-------------------------------
github.com/H-Wadgama/ATJ, branch main, commit ee80062 (2026-10-20):
lignin_saf/ligsaf_units.py, class HydrogenStorageTank (:1271-1334). The costing
lines date from commits f754872 and eb082f6 (2026-05-20) and the 0.5-day default
from 0d2ede1 (2026-05-25). His class cannot be imported into this project (its
module imports lignin_saf.settings, which the pinned ATJ copy, commit 2fa6313 of
2026-05-11, does not have), so its arithmetic is reproduced here:

    _design:  capacity  = H2 kg/h x storage_period x 24
              D['Total Capacity'] = max_capacity           (per vessel, as Hafi writes it)
              N_vessels = ceil(capacity / max_capacity);  parallel['self'] = N_vessels
    _cost:    cost_update = 600 x (bst.CE / 381.1)          (USD/lb, 1995 -> bst.CE)
              'Total Cost' = (cost_update x 500) x (max_capacity / (500/2.2))**tank_exp
                                                             (per vessel; x N by BioSTEAM)
    defaults: storage_period 0.5 d, max_capacity 1,300 kg, tank_exp 0.75
    F_BM:     PressureVessel defaults, which have no 'Total Cost' key, so BioSTEAM
              uses 1 (installed = purchase; biosteam 2.44.3 _unit.py:741-748).
              Hafi's docstring calls the 300,000 USD an "installed cost".

The live T102 (pinned ATJ atj_bst/atj_bst_units.py:332-388, built by
etj_no_facilities.py:74 with defaults) uses the same per-vessel formula WITHOUT the
CEPCI escalation and with a 7-day storage period.

Differences from Hafi's class (disclosed; no effect on cost)
------------------------------------------------------------
* D['Storage Days'] and D['Total storage'] (kg) are recorded as design results;
  Hafi's _design does not set them.
* Hafi reads ins[0].imass['Hydrogen']; T102's inlet (Hydrogen_In) is pure H2, so
  this is the same flow. The module checks the inlet is pure hydrogen.
* The bare-module factor for 'Total Cost' is set to 1 explicitly (same value
  BioSTEAM falls back to for Hafi's class, without the warning).

Provenance (checked 2026-10-29)
-------------------------------
* CEPCI 381.1: 1995 annual average (Vatavuk, W. M. (2002), "Updating the Plant
  Cost Index", Chemical Engineering, January 2002, p. 62, Table 2). Amos 1998
  costs are 1995 USD (NREL/TP-570-25106, Table 1 footnote p. 17, same under
  Table 4 p. 20).
* 600 USD/lb x 500 lb: Hafi, cited to Amos. NOT stated in Amos 1998: Sec. 3.4
  (p. 19) gives 280-940 USD/lb; Table 4 (p. 20) lists 330 USD/lb at 550 lb and
  305 USD/lb at 2,750 lb (Taylor et al. 1986) and "Oy 1992: 8.9-890 kg (20-2,000 lb),
  $430-$640/lb", a size class and price band that contain 500 lb and 600 USD/lb
  (secondary citation in Amos; Oy 1992 itself not checked). MIS_SOURCED pending
  Kay's decision.
* 2.2 lb/kg (Hafi's 500/2.2) is approximate (exact 2.20462); +0.16 % on the vessel cost.
* 1,300 kg per vessel: Amos Sec. 2.3 (p. 13) gives 1,300 kg as the largest
  LOW-pressure (1.2-1.6 MPa) spherical tank; Hafi's docstring says 20 MPa
  compressed gas and his max_capacity_default comment says 5 MPa
  (ligsaf_units.py:1302). Pressure basis mismatch -- flagged. MIS_SOURCED.
* Exponent 0.75: top of Amos's 0.62-0.75 (Sec. 3.4, p. 19). Held fixed in the UA.
* Storage period 0.5 d: Hafi's current default. NO REFERENCE (his comment on that
  line, ligsaf_units.py:1299, reads "[days] 7 days of storage - assumed, as no good
  heuristic yet for hydrogen storage" -- it contradicts the 0.5; his parameter
  sheet gives 0.25-3 d, "No particular reference"). Hafi varies it
  Uniform(0.25, 3) d in lignin_saf/uncertainty.py:225-234; this project's UA does
  not vary it (not decided).

Effect (first-order, from the 2026-10-26 unit inventories, H2 ~332 kg/h, CEPCI 800):
0.5 d -> 3,988 kg -> 4 vessels x 2.33 M = about 9.3 M USD installed (was 47.7 M
on the live 43-vessel, 7-day, unescalated basis).
Vessel-count step: 4 vessels need H2 > 3 x 1300 / 12 = 325 kg/h at 0.5 d; the
inventories give 332.3 kg/h (2.3 % margin). Below 325 kg/h T102 drops to 3 vessels,
about 6.99 M USD: the 4th vessel holds ~2 % of the storage but carries 25 % of the
cost. UA samples that move the H2 make-up across 325 kg/h see this 2.33 M step.

Applied once per build; idempotent. The tank is re-designed and re-costed in
place (``_setup`` + ``_summary``) so the drivers' MSSP, solved right after
without a full re-simulation, uses the new cost; later simulate() calls use the
subclass methods directly.

Checks (fail loud): the sink of Hydrogen_In is the live
atj_bst_units.HydrogenStorageTank with an 'h2_flow' specification, a pure
hydrogen inlet, and no instance-level _design/_cost override; after the re-cost
there is one purchase line 'Total Cost' equal to the per-vessel formula and the
vessel count equals ceil(capacity / max_capacity).
"""
from __future__ import annotations

from math import ceil

import biosteam as bst
from atj_saf.atj_bst.atj_bst_units import HydrogenStorageTank as _LiveHydrogenStorageTank

__all__ = ('HafiCurrentHydrogenStorageTank', 'apply_etj_h2_tank_hafi_current_cost',
           'etj_h2_tank_hafi_current_cost_applied', 'hafi_vessel_cost',
           'HAFI_USD_PER_LB_1995', 'HAFI_REF_TANK_LB', 'LB_PER_KG_HAFI', 'CEPCI_1995',
           'HAFI_STORAGE_DEFAULT_DAYS', 'HAFI_MAX_CAPACITY_KG', 'HAFI_TANK_EXP')

#: USD/lb in 1995 USD (ligsaf_units.py, cost_update = 600 * ...). MIS_SOURCED (not in Amos 1998).
HAFI_USD_PER_LB_1995 = 600.
#: Reference tank size, lb (ligsaf_units.py: cost_update*500 and 500/2.2). Not in Amos 1998.
HAFI_REF_TANK_LB = 500.
#: lb per kg as Hafi writes it (500/2.2).
LB_PER_KG_HAFI = 2.2
#: CEPCI 1995 annual average (Vatavuk 2002, Chem. Eng., Table 2); Amos 1998 costs are 1995 USD.
CEPCI_1995 = 381.1
#: Hafi's current default storage period, days (ligsaf_units.py storage_default). NO REFERENCE.
HAFI_STORAGE_DEFAULT_DAYS = 0.5
#: Maximum H2 per vessel, kg (ligsaf_units.py max_capacity_default; Amos Sec. 2.3, low-pressure tank).
HAFI_MAX_CAPACITY_KG = 1300.
#: Vessel scale-up exponent (ligsaf_units.py tank_exp; top of Amos 0.62-0.75).
HAFI_TANK_EXP = 0.75


def hafi_vessel_cost(max_capacity_kg, tank_exp, CE):
    """Per-vessel 'Total Cost' in Hafi's current HydrogenStorageTank._cost, USD at index CE."""
    cost_update = HAFI_USD_PER_LB_1995 * (CE / CEPCI_1995)
    return (cost_update * HAFI_REF_TANK_LB) * (
        max_capacity_kg / (HAFI_REF_TANK_LB / LB_PER_KG_HAFI)) ** tank_exp


class HafiCurrentHydrogenStorageTank(_LiveHydrogenStorageTank):
    """Hafi's current H2 storage costing (ligsaf_units.py:1271-1334, commit ee80062)
    on the live atj_bst class: vessels of max_capacity kg, per-vessel cost escalated
    from 1995 USD with bst.CE, times the number of vessels."""

    _units = {'Storage Days': 'days', 'Total Capacity': 'kg', 'Total storage': 'kg'}
    _F_BM_default = {'Total Cost': 1.}
    line = _LiveHydrogenStorageTank.line   # keep the live class's report label

    def _design(self):
        D = self.design_results
        capacity = self.ins[0].imass['Hydrogen'] * self.storage_period * 24.
        D['Storage Days'] = self.storage_period
        D['Total storage'] = capacity
        D['Total Capacity'] = self.max_capacity          # per vessel, as in Hafi's _design
        self.parallel['self'] = ceil(capacity / self.max_capacity)

    def _cost(self):
        self.baseline_purchase_costs['Total Cost'] = hafi_vessel_cost(
            self.max_capacity, self.tank_exp, bst.CE)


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


def etj_h2_tank_hafi_current_cost_applied(FE):
    """True if the ETJ H2 storage tank is on Hafi's current costing."""
    return type(_find_tank(FE)) is HafiCurrentHydrogenStorageTank


def apply_etj_h2_tank_hafi_current_cost(FE, storage_period=HAFI_STORAGE_DEFAULT_DAYS,
                                        verbose=True):
    """Move T102 to Hafi's current costing and re-cost it in place.
    ``storage_period`` defaults to Hafi's current default (0.5 d, unsourced).
    Returns a report dict (before/after costs, vessels, settings)."""
    tank = _find_tank(FE)
    if type(tank) is HafiCurrentHydrogenStorageTank:
        if tank.storage_period != storage_period:
            raise ValueError(f'{tank.ID} is already re-costed with storage_period '
                             f'{tank.storage_period} d; refusing to ignore {storage_period} d '
                             '(set tank.storage_period and re-simulate instead)')
        return {'applied': True, 'already_applied': True, 'unit': tank.ID}
    if type(tank) is not _LiveHydrogenStorageTank:
        raise RuntimeError(f'{tank.ID} is a {type(tank).__name__}, a subclass this module '
                           'does not know; refusing to replace its costing')
    shadowing = [m for m in ('_design', '_cost') if m in vars(tank)]
    if shadowing:
        raise RuntimeError(f'{tank.ID} has instance-level {shadowing} (a wrapper installed '
                           'before the re-cost); they would shadow the new class. Apply this '
                           'module before any UA wrapping or System debug/profile mode.')
    feed = tank.ins[0]
    if feed.F_mass <= 0. or abs(feed.imass['Hydrogen'] - feed.F_mass) > 1e-9 * feed.F_mass:
        raise RuntimeError(f'{tank.ID} inlet is not pure hydrogen ({feed.F_mass} kg/h total, '
                           f"{feed.imass['Hydrogen']} kg/h H2)")
    if not storage_period > 0.:
        raise ValueError(f'storage_period must be positive, got {storage_period}')
    before = {
        'purchase_cost_USD': float(tank.purchase_cost),
        'installed_cost_USD': float(tank.installed_cost),
        'n_vessels': int(tank.parallel.get('self', 1)),
        'storage_period_days': float(tank.storage_period),
    }
    tank.__class__ = HafiCurrentHydrogenStorageTank
    tank.storage_period = float(storage_period)
    tank.max_capacity = HAFI_MAX_CAPACITY_KG
    tank.tank_exp = HAFI_TANK_EXP
    tank.F_BM['Total Cost'] = 1.
    tank._setup()        # clears parallel, purchase/installed costs, _costs_loaded (_unit.py:805-819)
    tank._summary()      # _design, _cost, _load_costs (_unit.py:955-965)
    D = tank.design_results
    n = ceil(D['Total storage'] / tank.max_capacity)
    per = hafi_vessel_cost(tank.max_capacity, tank.tank_exp, bst.CE)
    if int(tank.parallel.get('self', 1)) != n:
        raise RuntimeError(f'{tank.ID}: {tank.parallel} vessels, expected {n}')
    if list(tank.purchase_costs) != ['Total Cost'] or \
            abs(tank.purchase_cost - per * n) > 1e-9 * per * max(n, 1):
        raise RuntimeError(f'{tank.ID}: purchase {dict(tank.purchase_costs)} != {n} x {per}')
    report = {
        'applied': True, 'already_applied': False, 'unit': tank.ID,
        'source': 'H-Wadgama/ATJ ee80062 lignin_saf/ligsaf_units.py HydrogenStorageTank',
        'storage_period_days': tank.storage_period, 'max_capacity_kg': tank.max_capacity,
        'tank_exp': tank.tank_exp, 'total_storage_kg': float(D['Total storage']),
        'n_vessels': n, 'per_vessel_USD': per, 'CEPCI': float(bst.CE),
        'before': before,
        'after': {'purchase_cost_USD': float(tank.purchase_cost),
                  'installed_cost_USD': float(tank.installed_cost)},
    }
    if verbose:
        b, a = before, report['after']
        print(f"  [H2 tank] {tank.ID} costed as Hafi's current HydrogenStorageTank "
              f"(ligsaf_units.py, ee80062; 600 USD/lb x CEPCI {bst.CE:g}/381.1): "
              f"{b['n_vessels']} vessels, {b['storage_period_days']:g} d, "
              f"{b['installed_cost_USD']/1e6:,.2f} M installed -> {n} vessels, "
              f"{tank.storage_period:g} d, {a['installed_cost_USD']/1e6:,.2f} M installed "
              f"(storage {report['total_storage_kg']:,.0f} kg)")
    return report
