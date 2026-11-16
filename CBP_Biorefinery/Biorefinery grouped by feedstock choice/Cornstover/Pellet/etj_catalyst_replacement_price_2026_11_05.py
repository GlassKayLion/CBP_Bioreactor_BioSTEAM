# -*- coding: utf-8 -*-
"""
etj_catalyst_replacement_price_2026_11_05.py
============================================
Price the ETJ catalyst replacement streams (Kay Glass, approved 2026-11-05).
Applied by saf_config_a_2024_solids_bt_full_wwt.py and
saf_config_b_2024_kubis_wwt_pellet.py right after the T102 re-cost, before the
MSSP solve.

The defect
----------
Hafi's ETJ module creates three catalyst replacement streams and sets their
flows with reactor specifications (ATJ/atj_saf/atj_bst/etj_no_facilities.py:
65-67 and 97-101, 137-140, 166-169):

    replacement [kg/hr] = (reactor feed / WHSV) / catalyst lifetime [yr] / 8760

It does not price them; the calling script must (Hafi's notebook
ATJ/atj_saf/atj_bst/cost_breakdown.ipynb sets
``F.Dehyd_cat_replacement.price = price_data['dehydration_catalyst']`` and the
same for Olig_ and Hydgn_). The corn stover build
(cbp_etj_biorefinery_cornstover_kubis.py, both copies) sets prices on
Hydrogen_In, RN and RD only, so the replacement catalyst entered the TEA at
0 USD: only the initial charge ('Catalyst loading cost' purchase line,
atj_bst_units.py AdiabaticReactor/IsothermalReactor._cost) was costed.

The fix
-------
Each replacement stream gets its reactor's ``catalyst_price`` (the 2024$ value
the build sets, cbp_etj_biorefinery_cornstover_kubis.py section "INFLATION
ADJUSTMENT -- ETJ catalyst prices"; parameters.py R20x_CATALYST_PRICE = Hafi's
36.81 / 158.4 / 59.12 treated as 2022$ and adjusted with WPU061 / WPU102). OPEN
BASIS QUESTION (2026-11-05): Wadgama & Shi 2026 SI Tables S2-S4 give these prices
in 2023$, and 133.8 (not 158.4) and 53.17 (not 59.12) for oligomerization and
hydrogenation; to be settled with Hafi. R201 -> Dehyd_cat_replacement,
R202 -> Olig_cat_replacement, R203 -> Hydgn_cat_replacement. The stream is a
system feed, so the TEA counts price x flow x operating hours as a material
cost. The UA catalyst-price parameter (ua_rules_2026_10_21.py) moves the
reactor price and the stream price together.

Known simplification kept from Hafi's module (not changed here): the flow
divides the yearly need by 8760 h, while the TEA multiplies by its own
operating hours, so the yearly replacement cost is (operating hours / 8760) of
weight / lifetime x price.
"""
from __future__ import annotations

__all__ = ('REPLACEMENT_STREAMS', 'apply_etj_catalyst_replacement_price',
           'etj_catalyst_replacement_price_applied')

# reactor ID -> replacement stream ID (etj_no_facilities.py:65-67, 101, 140, 169)
REPLACEMENT_STREAMS = (('R201', 'Dehyd_cat_replacement'),
                       ('R202', 'Olig_cat_replacement'),
                       ('R203', 'Hydgn_cat_replacement'))
_FLAG = '_etj_catalyst_replacement_priced_2026_11_05'


def _pairs(FE):
    out = []
    for rid, sid in REPLACEMENT_STREAMS:
        reactor = getattr(FE.unit, rid, None)
        stream = getattr(FE.stream, sid, None)
        if reactor is None or stream is None:
            raise RuntimeError(f'ETJ catalyst replacement: {rid} or {sid} not in the flowsheet')
        if not hasattr(reactor, 'catalyst_price'):
            raise RuntimeError(f'{rid} has no catalyst_price attribute')
        out.append((reactor, stream))
    return out


def etj_catalyst_replacement_price_applied(FE):
    """True when every replacement stream carries its reactor's catalyst price."""
    try:
        pairs = _pairs(FE)
    except RuntimeError:
        return False
    return all(getattr(r, _FLAG, False) and s.price == r.catalyst_price and s.price > 0
               for r, s in pairs)


def apply_etj_catalyst_replacement_price(FE, verbose=True):
    """Set each replacement stream's price to its reactor's catalyst_price.
    Returns a report dict (per stream: price USD/kg and flow kg/hr at the
    current simulation state)."""
    report = {'applied': True, 'streams': {}}
    for reactor, stream in _pairs(FE):
        price = float(reactor.catalyst_price)
        if not price > 0.:
            raise ValueError(f'{reactor.ID}.catalyst_price is {price}; expected a positive price')
        if stream.price not in (0., price):
            raise RuntimeError(f'{stream.ID} already has price {stream.price}, not 0 or '
                               f'{reactor.ID}.catalyst_price {price}; refusing to overwrite')
        stream.price = price
        setattr(reactor, _FLAG, True)
        report['streams'][stream.ID] = {'reactor': reactor.ID, 'price_USD_per_kg': price,
                                        'flow_kg_per_hr': float(stream.F_mass)}
    if verbose:
        print('  [ETJ] catalyst replacement streams priced at the reactor catalyst prices:')
        for sid, d in report['streams'].items():
            print(f"    {sid:24s} {d['reactor']}  {d['price_USD_per_kg']:8.2f} USD/kg  "
                  f"{d['flow_kg_per_hr']:.4f} kg/hr  "
                  f"({d['price_USD_per_kg'] * d['flow_kg_per_hr']:,.2f} USD/hr)")
    return report
