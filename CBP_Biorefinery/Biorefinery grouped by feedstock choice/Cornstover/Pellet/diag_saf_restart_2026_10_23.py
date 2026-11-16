#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
diag_saf_restart_2026_10_23.py
==============================
Diagnostic only (changes nothing on disk except one CSV in the output folder).

Question: does the SAF plant, with NO uncertainty parameters registered and
every input at its baseline, converge to the same MSSP when it is re-simulated
from empty recycles as it does after the build?

Why: in the 2026-10-23 saf_A 20-sample trial the MSSP re-simulated at baseline
after emptying the recycles was 8.975 USD/gal vs 6.514 before sampling, and the
sampled MSSPs drifted up from sample 3 on. If a fresh start alone gives the
higher value, the cause is in the plant model's convergence (path dependence /
a second steady state), not in the UA parameters.

States recorded:
  S0  right after the build (the driver's own converged state)
  S1  simulate() again from S0
  S2  empty_recycles() + reset_cache() + simulate()   (what BioSTEAM's Model does
      before retrying a failed sample, evaluation/_model.py:882-884)
  S3  simulate() again from S2
For each state: MSSP, TEA totals, every feed/product stream (flow, price, cost),
every unit (installed cost, utility cost, power), every recycle stream.
Writes diag_restart_<config>_2026-10-23.csv next to the UA outputs and prints
the items that differ by more than 1% between S1 and S2.

Usage (Pellet folder):  python -u diag_saf_restart_2026_10_23.py --config saf_A
"""
import argparse
import importlib

import pandas as pd

# Importing the runner applies its sys.path bootstrap, faulthandler and the
# Dortmund gamma guard (ua_runner_2026_10_21.py module level).
runner = importlib.import_module('ua_runner_2026_10_21')

def snapshot(label, b):
    tea, system, product, density = b['tea'], b['tea'].system, b['product'], b['density']
    rows = []

    def add(kind, ID, field, value):
        # Some attributes are None for units without that cost (e.g. utility_cost).
        rows.append((label, kind, ID, field, float('nan') if value is None else float(value)))

    add('TEA', '-', 'MSSP [USD/gal]', tea.solve_price(product) * density)
    for name in ('sales', 'AOC', 'TCI', 'utility_cost', 'material_cost', 'FOC', 'VOC'):
        add('TEA', '-', name, getattr(tea, name))
    for s in system.feeds:
        add('feed', s.ID, 'F_mass [kg/hr]', s.F_mass)
        add('feed', s.ID, 'cost [USD/hr]', s.F_mass * s.price)
    for s in system.products:
        add('product', s.ID, 'F_mass [kg/hr]', s.F_mass)
        add('product', s.ID, 'value [USD/hr]', s.F_mass * s.price)
    for u in system.units:
        add('unit', u.ID, 'installed_cost [USD]', u.installed_cost)
        add('unit', u.ID, 'utility_cost [USD/hr]', u.utility_cost)
        add('unit', u.ID, 'power [kW]', u.power_utility.rate)
    for s in system.get_all_recycles():
        add('recycle', s.ID, 'F_mass [kg/hr]', s.F_mass)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', default='saf_A', choices=('saf_A', 'saf_B', '2019_ethanol', '2024_ethanol'))
    a = ap.parse_args()
    b = runner._build(a.config)
    system = b['tea'].system
    rows = snapshot('S0', b)

    steps = (('S1', lambda: system.simulate()),
             ('S2', lambda: (system.empty_recycles(), system.reset_cache(), system.simulate())),
             ('S3', lambda: system.simulate()))
    for label, step in steps:
        try:
            step()
        except Exception as e:
            print(f'  [diag] {label}: simulate raised {type(e).__name__}: {e}')
            continue
        rows += snapshot(label, b)

    df = pd.DataFrame(rows, columns=['state', 'kind', 'ID', 'field', 'value'])
    wide = df.pivot_table(index=['kind', 'ID', 'field'], columns='state', values='value', aggfunc='first')
    out = (runner._CBP_BIOREFINERY / 'Output' / 'UA_2026-10-21' / a.config
           / f'diag_restart_{a.config}_2026-10-23.csv')
    out.parent.mkdir(parents=True, exist_ok=True)
    wide.to_csv(out)
    print(f'\n  [diag] wrote {out}')

    mssp = wide.loc[('TEA', '-', 'MSSP [USD/gal]')]
    print('  [diag] MSSP by state [USD/gal]:', {k: round(v, 4) for k, v in mssp.items()})
    if {'S1', 'S2'} <= set(wide.columns):
        d = wide[['S1', 'S2']].dropna()
        base = d['S1'].abs().where(d['S1'].abs() > 1e-9)
        d = d.assign(rel=(d['S2'] - d['S1']) / base, absdiff=(d['S2'] - d['S1']).abs())
        big = d[(d['rel'].abs() > 0.01) | (base.isna() & (d['absdiff'] > 1e-6))]
        big = big.sort_values('absdiff', ascending=False)
        print(f'  [diag] {len(big)} items differ by > 1% between S1 (re-simulated from the build) '
              'and S2 (re-simulated from empty recycles); largest first:')
        with pd.option_context('display.width', 200, 'display.max_rows', 80):
            print(big.head(60).to_string())


if __name__ == '__main__':
    main()
