#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tier_b_ethanol_audit.py
========================

Locates where ethanol actually leaves the corn stover system across the
Tier B live splice, instead of inferring it from the rectification
column's composition targets.

Why this exists
---------------
The Tier B handoff attributes a 62.2% drop in ``ethanol_product.F_mass``
to the single-feed pooling approximation in ``RectificationColumnBD``.
That attribution cannot be correct, for a reason that needs no simulation:

    For ANY column, one feed or ten, the overall balance is

        F = D + B          F*z = D*x_D + B*x_B
        =>  D = F*(z - x_B) / (x_D - x_B)

    There is no feed-stage term. Feed location changes the reflux and
    stage count needed to REACH a pair of product compositions; it cannot
    change the split once they are reached.

``RectificationColumnBD._massfrac()`` computes ``achieved_y_top`` and
``achieved_x_bot`` as real MASS fractions from real post-simulation
streams. The reported values (0.9250 / 0.000495) are therefore genuine
mass fractions hitting Kubis's targets. Substituting them above gives an
ethanol recovery of 98-99.9% for any plausible beer-stripper overhead.

So the column is retaining essentially all the ethanol it is handed. The
62% must be lost somewhere else, and this module finds where.

Three prime suspects, all introduced by the Tier B splice and none of
them the rectification column:

  1. ``T6_live_co2_vapor`` -- ``co2_loop.outs[1]`` is constructed in
     ``tier_b_live_splice_cornstover.py`` (line ~386) and then never
     referenced again. It is a dead-end system outlet. Any ethanol
     flashed off the beer with the CO2 leaves the plant unrecovered.
     The pre-splice beer reaching D402 has already passed the upstream
     CO2 scrubber, so this is a SECOND flash on already-degassed beer.

  2. ``BeerStripperColumn`` overhead/stillage split. NREL's D402 recovers
     >99% of feed ethanol overhead. If the replacement stripper is
     specified by stage count or a fixed split rather than by an ethanol
     recovery spec, ethanol goes out the stillage into
     P402 -> H401 -> S401 -> wastewater. The splice already prints the
     numbers that settle this (line ~411).

  3. ``T6_live_stillage_preheat_seed`` -- a fabricated stream given the
     value of D402's last-converged stillage via ``copy_like``. It has no
     source, so ``System.from_units`` treats it as a plant FEED. It
     injects real mass (and its ethanol) into a mass-balance-scored
     system from nowhere.

Usage
-----
Call immediately after ``apply_tier_b_live_splice`` returns, before the
price solve, in ``ethanol_only_mesp_cornstover_full_scenario_ii.py``::

    from tier_b_ethanol_audit import run_full_audit
    tier_b_result = apply_tier_b_live_splice(pellet_result, report, ...)
    run_full_audit(pellet_result, tier_b_result)

``census_system_ethanol_sinks`` is the one to read first: it needs no
assumption about topology and will name the leak wherever it is.
"""

from __future__ import annotations

ETHANOL = 'Ethanol'


def _etoh(stream):
    """Ethanol mass flow (kg/hr), 0.0 if the stream can't carry it."""
    if stream is None:
        return 0.0
    try:
        if ETHANOL not in stream.chemicals:
            return 0.0
        return float(stream.imass[ETHANOL])
    except Exception:
        return 0.0


def _sid(stream):
    return getattr(stream, 'ID', '<none>') if stream is not None else '<none>'


# ---------------------------------------------------------------------
# 1. Overall plant ethanol balance + where ethanol leaves
# ---------------------------------------------------------------------

def census_system_ethanol_sinks(pellet_result, top_n=15):
    """
    Rank every system outlet by ethanol mass flow and close the overall
    plant ethanol balance.

    This makes no assumption about topology. If ethanol is leaving
    through the CO2 vent, the stripper stillage, or anywhere else, it
    appears here by name.
    """
    sys_obj = pellet_result['sys']
    feeds = list(sys_obj.feeds)
    products = list(sys_obj.products)

    etoh_in = sum(_etoh(s) for s in feeds)
    etoh_out = sum(_etoh(s) for s in products)

    print('\n' + '=' * 72)
    print('ETHANOL SINK CENSUS -- where ethanol leaves the live system')
    print('=' * 72)

    print(f'\n  Ethanol entering as system FEEDS:   {etoh_in:>12,.1f} kg/hr')
    for s in sorted(feeds, key=_etoh, reverse=True):
        if _etoh(s) > 1.0:
            print(f'      {_sid(s):<40} {_etoh(s):>12,.1f}')
    if etoh_in > 1.0:
        print('      ^ any nonzero entry here is ethanol appearing from')
        print('        nowhere -- e.g. a copy_like() seed stream with no source.')

    print(f'\n  Ethanol leaving as system PRODUCTS: {etoh_out:>12,.1f} kg/hr')
    for s in sorted(products, key=_etoh, reverse=True)[:top_n]:
        if _etoh(s) > 0.5:
            share = (_etoh(s) / etoh_out * 100) if etoh_out else 0.0
            print(f'      {_sid(s):<40} {_etoh(s):>12,.1f}  ({share:5.1f}%)')

    print('\n  Generated in-system (fermentation) = out - in')
    print(f'      {etoh_out - etoh_in:>12,.1f} kg/hr')
    print('\n  READ THIS: the ethanol_product stream should dominate the')
    print('  product list. Any other stream holding a large share is the')
    print('  leak. Check T6_live_co2_vapor and the stripper stillage path')
    print('  (P402 -> H401 -> S401) first.')

    return {
        'ethanol_in_feeds_kg_hr': etoh_in,
        'ethanol_out_products_kg_hr': etoh_out,
        'feeds': {_sid(s): _etoh(s) for s in feeds if _etoh(s) > 1.0},
        'products': {_sid(s): _etoh(s) for s in products if _etoh(s) > 0.5},
    }


# ---------------------------------------------------------------------
# 2. Node-by-node walk of the new Tier B chain
# ---------------------------------------------------------------------

def audit_tier_b_chain(pellet_result, tier_b_result):
    """
    Ethanol in vs. out at each unit the splice introduced, in process
    order. The first unit whose outlets do not account for its inlets is
    the culprit.
    """
    if not tier_b_result.get('applied'):
        print('\n  [audit] Tier B splice did not apply -- nothing to walk.')
        return {}

    stripper = tier_b_result.get('stripper')
    rect = tier_b_result.get('rect')

    print('\n' + '=' * 72)
    print('TIER B CHAIN WALK -- ethanol kg/hr at each node')
    print('=' * 72)

    rows = []

    def _unit_row(label, unit):
        if unit is None:
            return
        ins_e = sum(_etoh(s) for s in unit.ins)
        outs_e = sum(_etoh(s) for s in unit.outs)
        gap = outs_e - ins_e
        flag = '' if abs(gap) < max(1.0, 0.001 * max(ins_e, 1.0)) else '   <== DOES NOT CLOSE'
        print(f'\n  {label}  ({getattr(unit, "ID", "?")})')
        for s in unit.ins:
            print(f'      in   {_sid(s):<38} {_etoh(s):>12,.1f}')
        for s in unit.outs:
            print(f'      out  {_sid(s):<38} {_etoh(s):>12,.1f}')
        print(f'      net  {"":<38} {gap:>+12,.1f}{flag}')
        rows.append((label, ins_e, outs_e, gap))

    # The CO2 loop is a mockup System, so walk its member units.
    units = getattr(tier_b_result.get('co2_loop', None), 'units', None)
    if units:
        for u in units:
            _unit_row('CO2 scrubber loop unit', u)
    else:
        print('\n  [note] co2_loop not returned by the splice -- add it to the')
        print('         result dict to include it in this walk. Until then,')
        print('         inspect T6_live_co2_vapor directly (see below).')

    _unit_row('Beer stripper (replaces D402)', stripper)

    if stripper is not None:
        oh, st = _etoh(stripper.outs[0]), _etoh(stripper.outs[1])
        tot = oh + st
        if tot > 0:
            print(f'\n  >>> STRIPPER ETHANOL RECOVERY TO OVERHEAD: '
                  f'{oh / tot * 100:.2f}%')
            print('      NREL D402 achieves >99%. Anything materially below')
            print('      that is the leak, and no column redesign fixes it.')

    if rect is not None:
        _unit_row('Rectification mixer', getattr(rect, '_mixer', None))
        _unit_row('Rectification column', getattr(rect, '_D', None))

    return {'rows': rows}


# ---------------------------------------------------------------------
# 3. Consistency check on the column's own reported numbers
# ---------------------------------------------------------------------

def audit_column_consistency(tier_b_result):
    """
    Cross-check the column's reported achieved compositions against the
    ethanol recovery those compositions imply by overall mass balance.

    If the implied recovery is ~99% while the plant lost 62%, the loss is
    provably NOT in this column.
    """
    rect = tier_b_result.get('rect')
    if rect is None:
        return {}

    D = getattr(rect, '_D', None)
    if D is None:
        return {}

    feed_e = sum(_etoh(s) for s in D.ins)
    dist_e = _etoh(D.outs[0])
    bot_e = _etoh(D.outs[1])

    x_D = getattr(rect, 'achieved_y_top', None)
    x_B = getattr(rect, 'achieved_x_bot', None)

    print('\n' + '=' * 72)
    print('RECTIFICATION COLUMN CONSISTENCY CHECK')
    print('=' * 72)
    print(f'  achieved_y_top (mass) : {x_D}')
    print(f'  achieved_x_bot (mass) : {x_B}')
    print(f'  ethanol into column   : {feed_e:>12,.1f} kg/hr')
    print(f'  ethanol to distillate : {dist_e:>12,.1f} kg/hr')
    print(f'  ethanol to bottoms    : {bot_e:>12,.1f} kg/hr')

    if feed_e > 0:
        actual = dist_e / feed_e * 100
        print(f'\n  ACTUAL ethanol recovery through this column: {actual:.2f}%')

        feed_m = sum(s.F_mass for s in D.ins)
        if feed_m > 0 and x_D and x_B is not None and x_D > x_B:
            z = feed_e / feed_m
            implied = x_D * (z - x_B) / (z * (x_D - x_B)) * 100
            print(f'  Recovery IMPLIED by the achieved compositions: '
                  f'{implied:.2f}%')
            if abs(implied - actual) > 1.0:
                print('\n  *** These disagree. achieved_x_bot is not being')
                print('      measured on the real connected bottoms stream. ***')
            else:
                print('\n  These agree -- the column is behaving as specified,')
                print('  and the plant-level ethanol loss is NOT here.')

    return {'feed': feed_e, 'distillate': dist_e, 'bottoms': bot_e}


def run_full_audit(pellet_result, tier_b_result):
    """Run all three audits in the order that isolates the leak fastest."""
    out = {}
    out['column'] = audit_column_consistency(tier_b_result)
    out['chain'] = audit_tier_b_chain(pellet_result, tier_b_result)
    out['census'] = census_system_ethanol_sinks(pellet_result)
    return out
