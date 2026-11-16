#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
probe_etj_connections_2026_10_26.py
===================================
Diagnostic only (changes nothing in the model). The unit dumps of 2026-10-26
show that in BOTH SAF builds two connections that
cbp_etj_biorefinery_cornstover_kubis.build_integrated_biorefinery makes
(lines ~1217-1290) are gone by the end of the driver:

  * ETJ wastewater: H602.outs[0] -> M_ETJ_WWT.ins[1] -> WWTC
    (final state: H602's outlet has no sink; M_ETJ_WWT has one inlet)
  * ETJ waste gases: S203.outs[1] (etj_waste_gases) -> gas_mixer -> BT
    (final state: etj_waste_gases has no sink; gas_mixer has only biogas)

This script runs the SAF driver exactly as the UA runner does, but wraps
every build/apply_* step the driver calls and prints the state of those two
connections after each step, so the step that drops them is identified.

    python -u probe_etj_connections_2026_10_26.py --config saf_A
    python -u probe_etj_connections_2026_10_26.py --config saf_B
"""
import argparse
import functools
import importlib
import inspect

# Importing the runner applies its sys.path bootstrap, faulthandler and the
# Dortmund gamma guard, exactly as for the UA runs.
runner = importlib.import_module('ua_runner_2026_10_21')
import biosteam as bst  # noqa: E402

DRIVERS = {'saf_A': 'saf_config_a_2024_solids_bt_full_wwt',
           'saf_B': 'saf_config_b_2024_kubis_wwt_pellet'}
# Modules whose apply_* functions the drivers call (directly or through each other).
HELPER_MODULES = ('scenario_ii_integration_driver_cornstover', 'tier_b_live_splice_cornstover',
                  'kubis_anaerobic_only_wwt_splice', 'pellet_scenario_poplar',
                  'corrected_cooling_tower', 'etj_h2_makeup_fix_2026_10_23')


def _unit(ID):
    try:
        return getattr(bst.main_flowsheet.unit, ID)
    except AttributeError:
        return None


def _src(s):
    return getattr(s.source, 'ID', None)


def _snk(s):
    return getattr(s.sink, 'ID', None)


def state(tag):
    H602, M, GM, S203, BT = (_unit(i) for i in ('H602', 'M_ETJ_WWT', 'gas_mixer', 'S203', 'BT'))
    parts = []
    if H602 is not None:
        s = H602.outs[0]
        parts.append(f'H602.outs[0]={s.ID} -> {_snk(s)}')
    if M is not None:
        parts.append(f'M_ETJ_WWT.ins={[(s.ID, _src(s)) for s in M.ins]} -> {_snk(M.outs[0])}')
    if S203 is not None:
        s = S203.outs[1]
        parts.append(f'S203.outs[1]={s.ID} -> {_snk(s)}')
    if GM is not None:
        parts.append(f'gas_mixer(id {id(GM):x}).ins={[(s.ID, _src(s)) for s in GM.ins]} -> '
                     f'{_snk(GM.outs[0])}')
    if BT is not None:
        parts.append(f'BT({type(BT).__name__}).ins[1]={BT.ins[1].ID} <- {_src(BT.ins[1])}')
    print(f'\n  [probe] after {tag}:')
    for p in parts:
        print(f'  [probe]     {p}')


def _wrap(module, name):
    f = getattr(module, name)
    if getattr(f, '_probe_wrapped', False):
        return

    @functools.wraps(f)
    def wrapper(*args, **kwargs):
        out = f(*args, **kwargs)
        state(f'{module.__name__}.{name}')
        return out

    wrapper._probe_wrapped = True
    setattr(module, name, wrapper)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', required=True, choices=tuple(DRIVERS))
    a = ap.parse_args()
    modules = [importlib.import_module(DRIVERS[a.config])]
    for m in HELPER_MODULES:
        try:
            modules.append(importlib.import_module(m))
        except ImportError:
            pass
    wrapped = []
    for mod in modules:
        for name in list(vars(mod)):
            obj = getattr(mod, name)
            if inspect.isfunction(obj) and (name.startswith('apply_') or name == 'build_integrated_biorefinery'):
                _wrap(mod, name)
                wrapped.append(f'{mod.__name__}.{name}')
    print('  [probe] wrapped: ' + ', '.join(wrapped))
    runner._build(a.config)
    state('the whole driver (runner._build)')


if __name__ == '__main__':
    main()
