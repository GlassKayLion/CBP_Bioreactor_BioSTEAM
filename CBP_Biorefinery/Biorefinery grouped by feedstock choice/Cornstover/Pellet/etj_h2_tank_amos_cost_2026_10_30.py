# -*- coding: utf-8 -*-
"""
etj_h2_tank_amos_cost_2026_10_30.py
===================================
Cost the ETJ hydrogen storage tank T102 with the compressed-gas storage method
of Amos (1998) (Kay Glass, decided 2026-10-30: "amos so that I have a source").
Applied by saf_config_a_2024_solids_bt_full_wwt.py and
saf_config_b_2024_kubis_wwt_pellet.py right after the ETJ H2 make-up fix
(etj_h2_makeup_fix_2026_10_23.py).

Supersedes etj_h2_tank_hafi_current_cost_2026_10_29.py (Hafi's current code:
storage split into 1,300 kg vessels, each costed with the formula and summed --
Amos's method does not do this; 1,300 kg appears in Amos as his stated practical
limit for compressed gas storage, p. 26, and as the largest low-pressure sphere,
p. 13, not as a vessel size for the formula) and
etj_h2_tank_escalated_cost_2026_10_28.py (Amos's method divided by an unsourced
5.04). Neither is imported any more. Nothing in the ATJ package is edited.

Source
------
Amos, W. A. (1998). Costs of Storing and Transporting Hydrogen.
NREL/TP-570-25106, National Renewable Energy Laboratory, Golden, CO.
doi:10.2172/6574. Page numbers are the printed ones (PDF page in brackets).

* Table 10 "Hydrogen Storage Capital Cost Assumptions", p. 28 [PDF 38]:
  Compressed Gas Vessel -- base size 227 kg (500 lb), base cost $1,323/kg
  ($600/lb), base pressure 20 MPa (2,900 psia), sizing exponent 0.75,
  pressure factor 0.44. The same inputs: Appendix A.0, p. A-2 [PDF 64];
  Appendix D.0, p. D-2 [PDF 102].
* Sec. 6.2, p. 29 [PDF 39]: "the storage requirements are calculated from the
  production rate and storage time ... Capital costs include the compressor and
  pressure vessel".
* Appendix A.1, p. A-4 [PDF 66], the tank capital cost:

      Storage = Flow x Time
      TankCap = (TankCost x TankSize)
                x ((Storage x TankPress / P) / TankSize)**TankExp
                x (P / TankPress)**TPExp

  i.e. ONE item scaled on the whole storage capacity; no vessel count.
  TankPress = 20 MPa (base), P = operating pressure. This module uses
  P = TankPress = 20 MPa (Amos's base case; Hafi's docstring also assumes
  20 MPa), so both pressure terms equal 1.
* Check against Amos's own table (Appendix D.1, English units, p. D-5 [PDF 105]):
  100 lb/h x 1 day = 2,400 lb -> Tank Cost $972,864; 100 lb/h x 7 days =
  16,800 lb -> $4,186,737. amos_tank_cost_1995 reproduces both to the dollar.

Year basis
----------
Treated as 1995 USD and escalated with bst.CE / 381.1 (CEPCI 1995 annual
average: Vatavuk, W. M. (2002), "Updating the Plant Cost Index", Chemical
Engineering, January 2002, Table 2; article begins p. 62). Amos's literature tables carry the
footnote "All costs are adjusted to 1995 dollars" (e.g. Table 1, p. 17; Table 4,
p. 20); Table 10 and Appendix D do not state a year themselves -- the 1995
basis for them is an inference (flagged).

Installed vs purchase
---------------------
Amos does not say. In Appendix A.1 TankCap goes straight into total capital and
depreciation with nothing added. Here: bare-module factor 1 (installed =
purchase), no Lang factor.

Engineering judgement calls (kept as is -- Kay Glass, 2026-11-02)
-----------------------------------------------------------------
Not taken from a source; recorded as ENGINEERING_JUDGEMENT in
parameters_provenance.csv. Details and effects in the bullets below.
  EJ-1  storage period 0.5 d                      (STORAGE_DEFAULT_DAYS)
  EJ-2  storage pressure 20 MPa (Amos base case; feed arrives at 3 MPa)
  EJ-3  Amos's 20 MPa compressor and its electricity not costed
  EJ-4  bare-module factor 1 for 'Total Cost' (installed = purchase)
  EJ-5  1995 cost year for Amos Table 10 / App. D (stated only on his
        literature tables)
  EJ-6  UA range: Amos's 280-940 USD/lb literature range applied to his
        600 USD/lb base cost (ua_rules_2026_10_21.py)
  EJ-7  storing ~3,990 kg as compressed gas, above Amos's "generally
        limited to 1,300 kg" (p. 26)

Not sourced (flagged)
---------------------
* Storage period: 0.5 d (Hafi's current default; NO REFERENCE). Amos tabulates
  1-30 days (App. D.1) and says only, qualitatively, that compressed gas "should
  be considered for storage times of several hours to several days" (Sec. 5.4,
  p. 26, citing Carpetis 1994 and Oy 1992). Not varied in the UA.
* Applicability: Amos, Sec. 5.3, p. 26: "Compressed gas storage is generally
  limited to 1,300 kg (2,800 lb) of hydrogen or less because of high capital
  costs (Taylor et al. 1986). Over this, liquid hydrogen storage or underground
  storage should be considered." T102 stores ~3,990 kg at 0.5 d (3x that limit)
  and ~55,800 kg at 7 d (43x). Amos's own App. D tables apply the same formula far
  beyond 1,300 kg, so the cost follows his method, but the storage choice is
  outside his stated range (flagged).
* Storage pressure: not modelled; Amos's 20 MPa base case is assumed. The
  Hydrogen_In feed arrives at 3 MPa (2026-10-26 unit inventories). Storing at
  3 MPa with Amos's pressure terms would multiply the tank cost by
  (20/3)**0.75 x (3/20)**0.44 = 1.80.
* Amos's storage capital also includes a compressor to 20 MPa (App. A.1,
  CompCap; Table 10: 1,000 USD/kW, 4,000 kW base, exponent 0.80). It is NOT
  costed here (only the tank, as in Hafi's T102), nor is its electricity.
  On Amos's 0.1 -> 20 MPa basis for 332 kg/h (732.5 lb/h -> 732.5 kW) it would be
  1.03 M USD (1995) = 2.16 M at CEPCI 800, plus electricity; a compressor from the
  3 MPa feed is not given by Amos.
* So 5.41 M (20 MPa, no compressor) is the LOW end of the consistent readings:
  storing at the 3 MPa feed pressure gives ~9.74 M; storing at 20 MPa plus Amos's
  compressor gives ~5.41 + 2.16 = ~7.57 M plus electricity.

Effect (first-order, 2026-10-26 unit inventories, H2 332.27 / 332.33 kg/h in
saf_A / saf_B, CEPCI 800): 0.5 d -> 3,987-3,988 kg -> 5.41 M USD; 7 d -> 55,822-
55,832 kg -> 39.13-39.14 M USD. (Hafi's current vessel split: 9.32 M / 100.2 M;
the pinned live class: 47.7 M at 7 d.)

Applied once per build; idempotent. The tank is re-designed and re-costed in
place (``_setup`` + ``_summary``) so the drivers' MSSP, solved right after
without a full re-simulation, uses the new cost; later simulate() calls use the
subclass methods directly.

Checks (fail loud): the sink of Hydrogen_In is the live
atj_bst_units.HydrogenStorageTank with an 'h2_flow' specification, a pure
hydrogen inlet and no instance-level _design/_cost override; after the re-cost
there is one purchase line 'Total Cost' equal to the formula and no parallel
vessels.
"""
from __future__ import annotations

import biosteam as bst
from atj_saf.atj_bst.atj_bst_units import HydrogenStorageTank as _LiveHydrogenStorageTank

__all__ = ('AmosHydrogenStorageTank', 'apply_etj_h2_tank_amos_cost',
           'etj_h2_tank_amos_cost_applied', 'amos_tank_cost_1995',
           'AMOS_TANK_COST_USD_PER_LB', 'AMOS_TANK_SIZE_LB', 'AMOS_TANK_EXP',
           'AMOS_TANK_PRESSURE_PA', 'AMOS_TANK_PRESSURE_EXP', 'CEPCI_1995',
           'KG_PER_LB', 'STORAGE_DEFAULT_DAYS')

#: Base cost, USD per lb of H2 stored (Amos 1998 Table 10 p.28; App. A.0 p.A-2; App. D.0 p.D-2).
AMOS_TANK_COST_USD_PER_LB = 600.
#: Base tank size, lb H2 (= 227 kg) (same places).
AMOS_TANK_SIZE_LB = 500.
#: Sizing exponent (Table 10 p.28; App. A.0 "TankExp 0.75"; App. D.0 "Comp. Gas Tank Scale-Up 0.75").
AMOS_TANK_EXP = 0.75
#: Base tank pressure, Pa (20 MPa = 2,900 psia; Table 10 p.28, App. A.0 "TankPress").
#: Also used as the storage pressure P: ENGINEERING JUDGEMENT EJ-2.
AMOS_TANK_PRESSURE_PA = 20e6
#: Pressure factor exponent (Table 10 p.28; App. A.0 "TPExp 0.44").
AMOS_TANK_PRESSURE_EXP = 0.44
#: CEPCI 1995 annual average (Vatavuk 2002, Chem. Eng. Jan 2002, Table 2; article from p.62).
CEPCI_1995 = 381.1
#: kg per lb, exact by definition (international avoirdupois pound).
KG_PER_LB = 0.45359237
#: Storage period default, days. ENGINEERING JUDGEMENT EJ-1 (Hafi's current default; not in Amos).
STORAGE_DEFAULT_DAYS = 0.5


def amos_tank_cost_1995(storage_lb, P=AMOS_TANK_PRESSURE_PA):
    """Amos (1998) App. A.1 p.A-4 TankCap, USD (1995 basis), for ``storage_lb`` lb of
    H2 stored at pressure ``P`` [Pa]. One item, no vessel count."""
    base = AMOS_TANK_COST_USD_PER_LB * AMOS_TANK_SIZE_LB
    volume_ratio = (storage_lb * AMOS_TANK_PRESSURE_PA / P) / AMOS_TANK_SIZE_LB
    return base * volume_ratio ** AMOS_TANK_EXP * (P / AMOS_TANK_PRESSURE_PA) ** AMOS_TANK_PRESSURE_EXP


class AmosHydrogenStorageTank(_LiveHydrogenStorageTank):
    """Amos (1998) compressed-gas storage costing on the live atj_bst class:
    one 'Total Cost' item scaled on the whole storage capacity at 20 MPa,
    escalated from 1995 USD with bst.CE."""

    _units = {'Storage Days': 'days', 'Total Capacity': 'kg'}
    _F_BM_default = {'Total Cost': 1.}
    line = _LiveHydrogenStorageTank.line   # keep the live class's report label

    def _design(self):
        D = self.design_results
        D['Storage Days'] = self.storage_period
        D['Total Capacity'] = self.ins[0].imass['Hydrogen'] * self.storage_period * 24.
        # No parallel vessels: Amos costs the whole capacity as one item.

    def _cost(self):
        storage_lb = self.design_results['Total Capacity'] / KG_PER_LB
        self.baseline_purchase_costs['Total Cost'] = (
            amos_tank_cost_1995(storage_lb) * bst.CE / CEPCI_1995)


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


def etj_h2_tank_amos_cost_applied(FE):
    """True if the ETJ H2 storage tank is on the Amos (1998) costing."""
    return type(_find_tank(FE)) is AmosHydrogenStorageTank


def apply_etj_h2_tank_amos_cost(FE, storage_period=STORAGE_DEFAULT_DAYS, verbose=True):
    """Move T102 to the Amos (1998) costing and re-cost it in place.
    ``storage_period`` [d] defaults to 0.5 (unsourced). Returns a report dict."""
    tank = _find_tank(FE)
    if type(tank) is AmosHydrogenStorageTank:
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
    tank.__class__ = AmosHydrogenStorageTank
    tank.storage_period = float(storage_period)
    tank.F_BM['Total Cost'] = 1.      # F_BM is an instance dict copied at init
    tank._setup()        # clears parallel, purchase/installed costs, _costs_loaded (_unit.py:805-819)
    tank._summary()      # _design, _cost, _load_costs (_unit.py:955-965)
    D = tank.design_results
    expected = amos_tank_cost_1995(D['Total Capacity'] / KG_PER_LB) * bst.CE / CEPCI_1995
    bpc = tank.baseline_purchase_costs
    if list(bpc) != ['Total Cost'] or abs(bpc['Total Cost'] - expected) > 1e-9 * expected:
        raise RuntimeError(f"{tank.ID}: purchase lines {dict(bpc)} != one 'Total Cost' of {expected}")
    if int(tank.parallel.get('self', 1)) != 1:
        raise RuntimeError(f'{tank.ID}: parallel vessels left after re-cost: {tank.parallel}')
    report = {
        'applied': True, 'already_applied': False, 'unit': tank.ID,
        'source': 'Amos 1998 NREL/TP-570-25106 Table 10 p.28, App. A.1 p.A-4',
        'storage_period_days': tank.storage_period,
        'capacity_kg': float(D['Total Capacity']),
        'CEPCI': float(bst.CE),
        'before': before,
        'after': {'purchase_cost_USD': float(tank.purchase_cost),
                  'installed_cost_USD': float(tank.installed_cost)},
    }
    if verbose:
        b, a = before, report['after']
        print(f"  [H2 tank] {tank.ID} costed with Amos (1998) compressed-gas storage "
              f"(600 USD/lb x 500 lb x (storage/500 lb)^0.75, 20 MPa, CEPCI {bst.CE:g}/381.1): "
              f"{b['n_vessels']} vessels, {b['storage_period_days']:g} d, "
              f"{b['installed_cost_USD']/1e6:,.2f} M installed -> one item, "
              f"{tank.storage_period:g} d, {a['installed_cost_USD']/1e6:,.2f} M installed "
              f"(storage {report['capacity_kg']:,.0f} kg)")
    return report
