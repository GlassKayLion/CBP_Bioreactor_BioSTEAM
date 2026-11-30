#!/usr/bin/env python3
"""
state_scenarios_2026_11_17.py
=============================
State-by-state baseline MSSP for SAF A (solids boiler, full NREL WWT) and SAF B (Kubis
WWT, pellets, gas boiler): every input at its baseline except three, set per state:
  electricity price  -> bst.settings.electricity_price (buys AND sells, as in the baseline)
  natural gas price  -> BT.natural_gas_price (EIA 2024 delivered industrial, $/kg)
  labor cost         -> tea.labor_cost (model formula with BLS OEWS May 2025 state wages)
Inputs: state_scenario_inputs/state_inputs_2024.csv (sources in build_state_inputs.py).
Kay Glass, 2026-11-17: delivered state NG prices (not scaled Henry Hub); all-state mean
chemical-engineer wage where BLS publishes none.

Each configuration is built exactly as the UA runner builds it (ua_runner_2026_10_21._build,
with all its guards), then only prices/labor change, so no state re-simulates: these three
inputs do not enter the mass and energy balance. BUT biosteam 2.44.3 stores each unit's
utility cost (power x price, natural gas x price) when the unit is simulated
(Unit._load_operation_costs, _unit.py:967-975), so after the prices change every cost
unit's operating costs are reloaded (no re-simulation). Checked at the end by
re-simulating two states and comparing (see CHECK lines in the log).

Usage (Pellet folder, py39 env), one process per configuration:
    python -u state_scenarios_2026_11_17.py --config saf_A
    python -u state_scenarios_2026_11_17.py --config saf_B
Output: CBP_Biorefinery/Output/state_scenarios_2026-11-17/state_mssp_<config>.csv
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import ua_runner_2026_10_21 as R          # sys.path bootstrap + gamma guard + _build
import biosteam as bst
import pandas as pd

HERE = Path(__file__).resolve().parent
INPUTS = HERE / 'state_scenario_inputs' / 'state_inputs_2024.csv'
OUT_DIR = R._CBP_BIOREFINERY / 'Output' / 'state_scenarios_2026-11-17'
CHECK_STATES = ('TX', 'CA')               # re-simulated at the end to test the shortcut


def _net_power_kW(system):
    """Net electricity, kW (+ = bought, - = sold); PowerUtility.power = consumption -
    production, the quantity PowerUtility.cost multiplies by the price."""
    return sum(u.power_utility.power for u in system.cost_units)


def _ng_kg_hr(BT):
    ng = getattr(BT, 'natural_gas', None)
    return float(ng.F_mass) if ng is not None else float('nan')


def run(config):
    b = R._build(config)
    FE, tea, product, density = b['FE'], b['tea'], b['product'], b['density']
    BT = FE.BT
    system = tea.system
    if not b['saf']:
        raise ValueError('state scenarios are for the SAF configurations only')

    base = dict(elec=bst.settings.electricity_price, ng=BT.natural_gas_price,
                labor=tea.labor_cost)

    def apply(elec, ng, labor):
        bst.settings.electricity_price = elec
        BT.natural_gas_price = ng
        tea.labor_cost = labor
        for u in system.cost_units:     # re-price the stored utility costs (see docstring)
            u._load_operation_costs()

    def mssp():
        price = tea.solve_price(product)
        product.price = price
        return price * density

    m_built = mssp()
    apply(**base)                       # reload at the baseline: must not move the MSSP
    m0 = mssp()
    if abs(m0 / m_built - 1) > 1e-9:
        raise RuntimeError(f'reloading operating costs at the baseline moved the MSSP '
                           f'{m_built:.6f} -> {m0:.6f}; the price-only shortcut is unsafe')
    print(f"\n[{config}] baseline MSSP (no re-simulation) {m0:.4f} USD/gal vs driver "
          f"{b['reported']:.4f} ({(m0 / b['reported'] - 1) * 100:+.4f}%)")
    print(f"[{config}] baseline inputs: electricity {base['elec']:.4f} USD/kWh, NG "
          f"{base['ng']:.4f} USD/kg, labor {base['labor']:,.0f} USD/yr; net power "
          f"{_net_power_kW(system):,.0f} kW, NG {_ng_kg_hr(BT):,.0f} kg/hr")

    S = pd.read_csv(INPUTS)
    rows = []
    ng_kg_hr = _ng_kg_hr(BT)
    net_kW = _net_power_kW(system)
    for _, s in S.iterrows():
        if pd.isna(s.ng_usd_per_kg):
            rows.append(dict(state=s.state, abbr=s.abbr, MSSP=float('nan'),
                             note='no EIA industrial NG price'))
            continue
        apply(s.electricity_usd_per_kwh, s.ng_usd_per_kg, s.labor_cost_usd_per_yr)
        m = mssp()
        rows.append(dict(state=s.state, abbr=s.abbr, MSSP=m, note='',
                         net_power_kW=net_kW, ng_kg_hr=ng_kg_hr))
        print(f"  {s.abbr:5s} elec {s.electricity_usd_per_kwh:.4f}  NG {s.ng_usd_per_kg:.4f}  "
              f"labor {s.labor_cost_usd_per_yr:,.0f}  ->  MSSP {m:.4f}")
    apply(**base)

    # CHECK: does skipping the re-simulation change anything? Re-simulate at the baseline
    # first (to measure the plain re-simulation drift), then at two states.
    print(f"\n[{config}] CHECK (re-simulated vs price-only):")
    by_abbr = {r['abbr']: r for r in rows}
    system.simulate()
    m_base_sim = mssp()
    print(f"  CHECK BASE: price-only {m0:.4f}, re-simulated {m_base_sim:.4f} "
          f"({(m_base_sim / m0 - 1) * 100:+.3f}%  = re-simulation drift alone)")
    for ab in CHECK_STATES:
        s = S[S.abbr == ab].iloc[0]
        apply(s.electricity_usd_per_kwh, s.ng_usd_per_kg, s.labor_cost_usd_per_yr)
        system.simulate()
        m_sim = mssp()
        m_po = by_abbr[ab]['MSSP']
        print(f"  CHECK {ab}: price-only {m_po:.4f}, re-simulated {m_sim:.4f} "
              f"({(m_sim / m_po - 1) * 100:+.3f}%)")
    apply(**base)
    system.simulate()
    print(f"  restored baseline (re-simulated): MSSP {mssp():.4f}")

    out = S.merge(pd.DataFrame(rows), on=['state', 'abbr'], how='left')
    out.insert(2, 'config', config)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f'state_mssp_{config}.csv'
    out.to_csv(path, index=False)
    print(f"\n[{config}] wrote {path}")


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--config', required=True, choices=('saf_A', 'saf_B'))
    run(ap.parse_args().config)
