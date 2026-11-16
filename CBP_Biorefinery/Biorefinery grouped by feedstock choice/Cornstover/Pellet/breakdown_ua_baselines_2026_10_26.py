#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
breakdown_ua_baselines_2026_10_26.py
====================================
Reporting only (changes nothing in the model). Builds one configuration
exactly as the UA runner does (ua_runner_2026_10_21._build: same drivers,
same cost-year basis assertions, same gamma guard and ETJ H2 make-up fix),
solves the product price, and writes:

  * the Humbird-style per-gallon contribution breakdown from the project's own
    mesp_contribution_report.mesp_contribution_breakdown (feedstock, each other
    priced feed, co-product credits, utilities, fixed operating costs,
    depreciation, average income tax, average return on investment as the
    residual) and decompose_utilities (net electricity vs other utilities);
  * the per-stream co-product credits [USD/gal];
  * capital: TCI, FCI, installed equipment cost, and the 15 largest units by
    installed cost;
  * key flows: main product, co-products, H2, net electricity, utility-stream
    flows (natural gas, process water, ash) and the operating hours.

Output: Output/UA_2026-10-21/breakdown/breakdown_<config>.csv and
breakdown_<config>.json. Run each configuration in its own process (the builds
refuse a second cost year in one process):

    python -u breakdown_ua_baselines_2026_10_26.py --config 2019_ethanol
    python -u breakdown_ua_baselines_2026_10_26.py --config 2024_ethanol
    python -u breakdown_ua_baselines_2026_10_26.py --config saf_A
    python -u breakdown_ua_baselines_2026_10_26.py --config saf_B

The state reported is the driver's own converged build (the reported baseline),
not a re-simulation.
"""
import argparse
import importlib
import json

# Importing the runner applies its sys.path bootstrap, faulthandler and the
# Dortmund gamma guard (ua_runner_2026_10_21.py module level).
runner = importlib.import_module('ua_runner_2026_10_21')
from mesp_contribution_report import (  # noqa: E402
    mesp_contribution_breakdown, decompose_utilities,
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', required=True, choices=runner.CONFIGS)
    a = ap.parse_args()

    b = runner._build(a.config)
    tea, product, density, FE = b['tea'], b['product'], b['density'], b['FE']
    system = tea.system
    hours = system.operating_hours

    price_kg = tea.solve_price(product)
    product.price = price_kg   # mesp_contribution_breakdown reports on the solved state
    print(f'\n  [breakdown] {a.config}: {b["metric"]} = {price_kg * density:.4f} USD/gal '
          f'(build reported {b["reported"]:.4f})')

    df = mesp_contribution_breakdown(tea, product, FE.stream.corn_stover, density, verbose=True)
    util = decompose_utilities(tea, verbose=True)
    gal = df.attrs['gal_per_yr']

    credits = {s.ID: system.get_market_value(s) / gal for s in system.products
               if s is not product and s.price and not s.isempty()}

    pu = system.power_utility
    flows = {'product_kg_hr': product.F_mass, 'product_gal_yr': gal,
             'net_power_kW': pu.rate, 'power_consumption_kW': pu.consumption,
             'power_production_kW': pu.production,
             'inlet_utility_stream_flows_kg_hr': dict(system.get_inlet_cost_flows())}
    for ID in ('Hydrogen_In', 'RN', 'RD', 'SAF', 'ethanol_product', 'corn_stover'):
        try:
            flows[f'{ID}_kg_hr'] = getattr(FE.stream, ID).F_mass
        except AttributeError:
            pass
    if b.get('pellet_stream') is not None:
        flows['pellet_kg_hr'] = b['pellet_stream'].F_mass

    units = sorted(system.cost_units, key=lambda u: -(u.installed_cost or 0))
    capital = {'TCI': tea.TCI, 'FCI': tea.FCI,
               'installed_equipment_cost': tea.installed_equipment_cost,
               'annual_depreciation': tea.annual_depreciation,
               'top_units_installed_cost': [(u.ID, type(u).__name__, u.installed_cost)
                                            for u in units[:15]]}

    out = runner._CBP_BIOREFINERY / 'Output' / 'UA_2026-10-21' / 'breakdown'
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / f'breakdown_{a.config}.csv', index=False)
    summary = {'config': a.config, 'metric': b['metric'],
               'price_usd_gal': price_kg * density, 'reported_usd_gal': b['reported'],
               'residual_usd_gal': df.attrs['residual_usd_per_gal'],
               'operating_hours': hours, 'density_kg_per_gal': density,
               'AOC': tea.AOC, 'sales': tea.sales, 'VOC': tea.VOC, 'FOC': tea.FOC,
               'material_cost': tea.material_cost, 'utility_cost': tea.utility_cost,
               'electricity_usd_gal': util['electricity_usd_yr'] / gal,
               'other_utilities_usd_gal': util['other_utilities_usd_yr'] / gal,
               'coproduct_credits_usd_gal': credits,
               'flows': flows, 'capital': capital}
    with open(out / f'breakdown_{a.config}.json', 'w') as f:
        json.dump(summary, f, indent=1, default=float)
    print(f'  [breakdown] wrote {out}/breakdown_{a.config}.csv and .json')


if __name__ == '__main__':
    main()
