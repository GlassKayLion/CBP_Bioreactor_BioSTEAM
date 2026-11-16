#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
unit_inventory_2026_10_26.py
============================
Reporting only (changes nothing in the model and does not re-simulate).
Builds one configuration exactly as the UA runner does
(ua_runner_2026_10_21._build: same drivers, same cost-year assertions, same
gamma guard and ETJ H2 make-up fix) and writes, for EVERY unit in the TEA
system (path and facilities, in path order):

  * ID, class, line, path position, number in parallel;
  * every inlet and outlet: stream ID, source and sink unit IDs, mass and
    molar flow, T, P, phase(s), price, and the 8 largest components by mass;
  * design_results, baseline_purchase_costs, purchase_costs, installed_costs,
    F_BM, purchase cost, installed cost, utility cost;
  * power (rate, consumption, production) and each heat utility (agent,
    duty, flow, cost).

It also lists units registered in the flowsheet that are NOT in the TEA
system (built but neither simulated nor costed with the plant).

Output: Output/UA_2026-10-21/unit_inventory/unit_inventory_<config>.json
Run each configuration in its own process (the builds refuse a second cost
year in one process):

    python -u unit_inventory_2026_10_26.py --config 2019_ethanol
    python -u unit_inventory_2026_10_26.py --config 2024_ethanol
    python -u unit_inventory_2026_10_26.py --config saf_A
    python -u unit_inventory_2026_10_26.py --config saf_B
"""
import argparse
import importlib
import json

import numpy as np

# Importing the runner applies its sys.path bootstrap, faulthandler and the
# Dortmund gamma guard (ua_runner_2026_10_21.py module level).
runner = importlib.import_module('ua_runner_2026_10_21')

TOP_COMPONENTS = 8


def _num(x):
    """float if it can be one, else its string form (JSON-safe)."""
    if isinstance(x, str):
        return x
    try:
        return float(x)
    except (TypeError, ValueError):
        return str(x)


def _clean(d):
    out = {}
    for k, v in dict(d).items():
        if isinstance(v, np.ndarray):
            out[str(k)] = [_num(i) for i in v.ravel()]
        elif isinstance(v, (list, tuple)):
            out[str(k)] = [_num(i) for i in v]
        else:
            out[str(k)] = _num(v)
    return out


def _safe(f):
    """Run one field's getter; record the error instead of stopping the dump."""
    try:
        return f()
    except Exception as e:  # reporting only: a custom unit may not support a field
        return {'error': f'{type(e).__name__}: {e}'}


def _stream(s):
    if not s:  # unconnected inlet/outlet slot
        return None
    mass = np.asarray(s.mass, dtype=float).ravel()  # MultiStream: summed over phases
    IDs = s.chemicals.IDs
    order = np.argsort(-mass)[:TOP_COMPONENTS]
    return {
        'ID': s.ID,
        'source': getattr(s.source, 'ID', None),
        'sink': getattr(s.sink, 'ID', None),
        'F_mass_kg_hr': float(s.F_mass),
        'F_mol_kmol_hr': float(s.F_mol),
        'T_K': float(s.T),
        'P_Pa': float(s.P),
        'phases': ''.join(s.phases),
        'price_USD_kg': float(s.price),
        'top_components_kg_hr': {IDs[i]: float(mass[i]) for i in order if mass[i] > 0.},
    }


def _unit(u, position):
    pu = u.power_utility
    return {
        'ID': u.ID,
        'class': type(u).__name__,
        'line': getattr(u, 'line', ''),
        'path_position': position,
        'parallel': _safe(lambda: _clean(u.parallel)),
        'ins': [_safe(lambda s=s: _stream(s)) for s in u.ins],
        'outs': [_safe(lambda s=s: _stream(s)) for s in u.outs],
        'design_results': _safe(lambda: _clean(u.design_results)),
        'baseline_purchase_costs': _safe(lambda: _clean(u.baseline_purchase_costs)),
        'purchase_costs': _safe(lambda: _clean(u.purchase_costs)),
        'installed_costs': _safe(lambda: _clean(u.installed_costs)),
        'F_BM': _safe(lambda: _clean(u.F_BM)),
        'purchase_cost_USD': _safe(lambda: float(u.purchase_cost)),
        'installed_cost_USD': _safe(lambda: float(u.installed_cost)),
        'utility_cost_USD_hr': _safe(lambda: float(u.utility_cost or 0.)),
        'power_kW': _safe(lambda: {'rate': float(pu.rate),
                                   'consumption': float(pu.consumption),
                                   'production': float(pu.production)}),
        'heat_utilities': _safe(lambda: [
            {'agent': getattr(hu.agent, 'ID', None),
             'duty_kJ_hr': float(hu.duty),
             'flow_kmol_hr': float(hu.flow),
             'cost_USD_hr': float(hu.cost)} for hu in u.heat_utilities]),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', required=True, choices=runner.CONFIGS)
    a = ap.parse_args()

    b = runner._build(a.config)
    tea, FE = b['tea'], b['FE']
    system = tea.system

    units = system.units  # path order, facilities last, no repeats
    in_system = set(units)
    not_in_system = sorted(u.ID for u in FE.unit if u not in in_system)

    summary = {
        'config': a.config, 'metric': b['metric'], 'reported_usd_gal': b['reported'],
        'system_ID': system.ID, 'operating_hours': system.operating_hours,
        'n_units': len(units),
        'facilities': [f.ID for f in system.facilities],
        'flowsheet_units_not_in_system': not_in_system,
        'units': [_unit(u, i) for i, u in enumerate(units)],
    }
    out = runner._CBP_BIOREFINERY / 'Output' / 'UA_2026-10-21' / 'unit_inventory'
    out.mkdir(parents=True, exist_ok=True)
    path = out / f'unit_inventory_{a.config}.json'
    with open(path, 'w') as f:
        json.dump(summary, f, indent=1)
    n_err = sum(1 for u in summary['units'] for v in u.values()
                if isinstance(v, dict) and 'error' in v)
    print(f'\n  [inventory] {a.config}: {len(units)} units in the TEA system, '
          f'{len(not_in_system)} flowsheet units outside it, {n_err} unit fields not readable')
    print(f'  [inventory] wrote {path}')


if __name__ == '__main__':
    main()
