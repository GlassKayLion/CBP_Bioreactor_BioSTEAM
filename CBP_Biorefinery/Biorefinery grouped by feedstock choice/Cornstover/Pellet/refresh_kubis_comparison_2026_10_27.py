#!/usr/bin/env python3
"""
refresh_kubis_comparison_2026_10_27.py
======================================
Refresh the MODEL side of Kubis_vs_Model_Comparison_2026-10-20.xlsx to the
current 2019 ethanol validation build. Kubis values, Kubis cell references,
formulas and Kay's columns are left untouched.

Model basis (current build):
  rr.json   = Output/corn_stover_kubis_2019_wwt_fork/baseline_record_ethanol_2019_wwt_splice.json
              (ethanol_only_mesp_cornstover_kubis_wwt_fork.py run of 2026-10-20 13:43 EDT,
               MESP 1.44017 USD/gal; the same build the UA, breakdown and unit dumps use)
  run.log   = Pellet/run_2019_ethanol_2026-10-20.log (same run)
Cross-checked against unit_inventory_2019_ethanol.json and breakdown_2019_ethanol.json
(2026-10-26): every unit installed cost and power matches the run record exactly.

Every refreshed model cell keeps its row; the previous (2026-10-19 16:43 run)
value is copied to a new column at the right, with a 'Changed' flag.
"""
import json
import sys
from copy import copy

from openpyxl import load_workbook
from openpyxl.styles import PatternFill

SRC, RR, LOG, BD, INV, OUT = sys.argv[1:7]
RUN = 'run record 2026-10-20 13:43 EDT'
NEW = 'Model, current build (2026-10-20 13:43 run)'
PREV = 'Model, previous (2026-10-19 16:43 run)'
REFRESH_FILL = PatternFill('solid', fgColor='E2EFDA')   # light green = refreshed this pass

d = json.load(open(RR))
bd = json.load(open(BD))
log = open(LOG).read()
HOURS = d['tea']['operating_hours_per_year']
assert HOURS == 8410.0
S = {}
for s in d['streams']:
    if s['ID']:
        assert s['ID'] not in S, s['ID']
        S[s['ID']] = s
COMP = {}
for c in d['stream_components']:
    COMP.setdefault(c['stream'], {})[c['chemical']] = c['mass_kg_per_hr']
U = {u['ID']: u for u in d['units']}
DR = {}
for x in d['unit_design_results']:
    DR.setdefault(x['unit'], {})[x['item']] = x['value']
R = d['tea']['results']
K = d['kpis']
ELEC = d['system_electricity']


def F(sid):
    return S[sid]['F_mass_kg_per_hr']


def comp(sid, chem):
    return COMP[sid].get(chem, 0.)


def annual(sid):
    return S[sid]['annual_cost_or_sales_MM_USD'] * 1e6


def installed(*ids):
    return sum(U[i]['installed_cost_USD'] for i in ids)


def power(*ids):
    return sum(U[i]['power_consumption_kW'] for i in ids)


def steam_kW(uid):
    return sum(h['duty_kJ_per_hr'] for h in U[uid]['heat_utilities']
               if h['agent'] == 'low_pressure_steam' and h['duty_kJ_per_hr'] > 0) / 3600.


# ---------------------------------------------------------------- derived quantities
assert abs(K['MESP_USD_per_gal'] - bd['price_usd_gal']) < 1e-9
assert abs(R['installed_equipment_cost'] - bd['capital']['installed_equipment_cost']) < 1e-3
GAL = bd['flows']['product_gal_yr']   # the TEA's own gallons (2.98668849 kg/gal); ppm-level from the 0.789 x 3.7854 form
assert abs(GAL - F('ethanol_product') * HOURS / bd['density_kg_per_gal']) < 1e-3
DRY_TONS = F('corn_stover') * (1 - comp('corn_stover', 'Water') / F('corn_stover')) * HOURS / 907.18474
MW = {'Water': 18.01528, 'CH4': 16.04246, 'CO2': 44.0095, 'Ethanol': 46.06844, 'AceticAcid': 60.05196,
      'Furfural': 96.08406, 'Glycerol': 92.09382, 'LacticAcid': 90.07794, 'SuccinicAcid': 118.08804}
biogas_kmol = sum(m / MW[c] for c, m in COMP['biogas'].items() if m > 0)
assert all(c in MW for c, m in COMP['biogas'].items() if m > 0)
OSBL = ('WWTC', 'CWP', 'CT', 'PWC', 'ADP', 'T701', 'T702', 'P701', 'P702', 'M701', 'FWT',
        'CSL_storage', 'Urea_storage', 'BT')    # P029: kubis_anaerobic_only_wwt_splice.py:517-521 (14 units)
ISBL = R['installed_equipment_cost'] - installed(*OSBL)
labor = 3049885.86
ISBL_from_FOC = (R['FOC'] - labor * 1.9 - 0.007 * R['FCI']) / 0.03
assert abs(ISBL - ISBL_from_FOC) / ISBL < 1e-6, (ISBL, ISBL_from_FOC)   # P029 grouping reproduces the TEA's maintenance base
pwc_water = (F('makeup_process_water') + F('makeup_RO_water')) * d['stream_utility_prices_USD_per_kg']['Process water'] * HOURS
assert d['stream_utility_prices_USD_per_kg']['Process water'] == d['stream_utility_prices_USD_per_kg']['Reverse osmosis water']
water_all = annual('water_for_solids_loading') + annual('makeup_water') + pwc_water
NG_PRICE = d['stream_utility_prices_USD_per_kg']['Natural gas']
net_kW = ELEC['net_consumption_kWh_per_yr'] / HOURS
turb_comp = power('BiogasTurbine_AirComp', 'BiogasTurbine_FuelComp')
net_turbine = DR['BiogasTurbine_Expander']['Package net electric power']
ch4_turbine = comp('T6_BiogasTurbine_cleaned_fuel', 'CH4')
assert '[recovered steam] condenser duty -221.638 GJ/hr; to water 84.189; residual to cooling -137.450' in log
inv_I = {u['ID']: u for u in json.load(open(INV))['units']}
inv_dm = inv_I['R337']['installed_costs']['Disc mill']   # unit_inventory_2019_ethanol.json (2026-10-26)
assert abs(inv_dm - 18363362.535163205) < 1e-3
_rows = [row.split(',') for row in open(BD.replace('.json', '.csv')).read().splitlines()[1:]]
br = {r[0]: float(r[1]) for r in _rows}       # USD/yr
brg = {r[0]: float(r[2]) for r in _rows}      # USD/gal
cap_charge_yr = br['Capital depreciation'] + br['Average income tax'] + br['Average return on investment (residual)']

# Results: ID -> (new value, model-source text, optional new note, optional hand status, optional triage)
RES = {
    'R001': (F('ethanol_product'), f'{RUN} ethanol_product'),
    'R002': (GAL / 1e6, 'breakdown_2019_ethanol.json product_gal_yr (ethanol_product x 8410 / 2.98668849 kg/gal)'),
    'R003': (GAL / DRY_TONS, f'{RUN} gal/yr over dry short tons/yr of corn_stover'),
    'R004': (comp('s73', 'Ethanol') + comp('s74', 'Ethanol'), f'{RUN} Ethanol in s73 + s74'),
    'R005': (comp('vent', 'CO2'), f'{RUN} vent CO2'),
    'R006': (F('s33'), f'{RUN} s33'),
    'R007': (F('T6_live_rect_overhead'), f'{RUN} T6_live_rect_overhead'),
    'R008': (F('s39'), f'{RUN} s39 (U401 product)'),
    'R010': (F('PLT_pellet_bagged'), f'{RUN} PLT_pellet_bagged'),
    'R011': (F('PLT_pellet_bagged') - comp('PLT_pellet_bagged', 'Water'), f'{RUN} pellets minus water'),
    'R012': (F('s47'), f'{RUN} s47 (S401 retentate)'),
    'R020': (biogas_kmol * 22.414, f'{RUN} biogas components x 22.414 Nm3/kmol',
             f'Dry basis: {(biogas_kmol - comp("biogas", "Water") / MW["Water"]) * 22.414:,.0f} Nm3/h.'),
    'R021': (F('s50'), f'{RUN} s50 (WWTC -> R601)',
             'The ghost stream s12 is gone (F21 closed 2026-10-20), so AD feed fell from 313,448 kg/h.'),
    'R022': (ch4_turbine, f'{RUN} T6_BiogasTurbine_cleaned_fuel CH4',
             'See F10. The fuel copy still carries 3.4% more CH4 than 39% of the biogas (1,862 kg/h).'),
    'R023': (F('natural_gas'), f'{RUN} natural_gas'),
    'R024': (F('PLT_dryer_natural_gas'), f'{RUN} PLT_dryer_natural_gas'),
    'R030': (F('BiogasTurbine_combustion_air') / 3600., f'{RUN} BiogasTurbine_combustion_air / 3600'),
    'R031': (S['BiogasTurbine_flue_gas']['T_K'], f'{RUN} BiogasTurbine_flue_gas T'),
    'R032': (S['BiogasTurbine_exhaust']['T_K'], f'{RUN} BiogasTurbine_exhaust T'),
    'R033': (F('BiogasTurbine_exhaust') / 3600., f'{RUN} BiogasTurbine_exhaust / 3600'),
    'R034': (net_turbine, f"{RUN} BiogasTurbine_Expander 'Package net electric power'"),
    'R035': (net_turbine * 3.6 / (ch4_turbine * 50.), f'{RUN} net kW x 3.6 / (CH4 kg/h x 50 MJ/kg)'),
    'R036': (comp('BiogasTurbine_exhaust', 'CO2'), f'{RUN} BiogasTurbine_exhaust CO2'),
    'R040': (DR['BT']['Boiler steam duty (cost basis)'], f"{RUN} BT 'Boiler steam duty (cost basis)'"),
    'R041': (steam_kW('T6_LiveStripper'), f'{RUN} T6_LiveStripper low_pressure_steam duty / 3600'),
    'R042': (steam_kW('T6_LiveRectification'), f'{RUN} T6_LiveRectification low_pressure_steam duty / 3600'),
    'R043': (steam_kW('U401'), f'{RUN} U401 low_pressure_steam duty / 3600'),
    'R045': (221.638268, 'run_2019_ethanol_2026-10-20.log line 248 (84.189 GJ/h to steam, 137.450 to cooling)'),
    'R046': (power('T6_LiveSteamRec_Compressor'), f'{RUN} T6_LiveSteamRec_Compressor power'),
    'R047': (DR['CT']['Flow rate'] * 18.015, f'{RUN} CT Flow rate (kmol/h) x 18.015',
             'Lower than the previous run mainly because the H201 ghost condenser (17.4 MW of cooling) is gone.'),
    'R048': (comp('emissions', 'CO2'), f'{RUN} BT emissions CO2'),
    'R050': (ELEC['sum_unit_power_consumption_kW'] - turb_comp, f'{RUN} consumption minus AirComp and FuelComp',
             'Now includes the 9,795 kW disc mill (F02 closed). See Electricity sheet.'),
    'R051': (net_kW, f'{RUN} system_electricity net_consumption / 8410',
             'Now above Kubis: the disc mill is charged (F02 closed) and the turbine still nets more power (F10).'),
    'R060': (R['installed_equipment_cost'], f'{RUN} tea.results.installed_equipment_cost (U101 carries $0)'),
    'R061': (ISBL, f'{RUN} installed minus OSBL units (P029); equals (FOC - 1.9 labor - 0.007 FCI) / 0.03'),
    'R062': (R['DPI'] - R['installed_equipment_cost'], f'{RUN} DPI - installed'),
    'R063': (R['DPI'], f'{RUN} tea.results.DPI'),
    'R064': (R['FCI'] - R['DPI'], f'{RUN} FCI - DPI'),
    'R065': (R['FCI'], f'{RUN} tea.results.FCI'),
    'R066': (R['TCI'] - R['FCI'], f'{RUN} TCI - FCI'),
    'R067': (R['TCI'], f'{RUN} tea.results.TCI'),
    'R068': (R['TCI'] / GAL, f'{RUN} TCI / gal per yr'),
    'R070': (annual('corn_stover'), f'{RUN} corn_stover'),
    'R071': (annual('CSL'), f'{RUN} CSL'),
    'R072': (annual('Urea_purchased'), f'{RUN} Urea_purchased'),
    'R073': (water_all, f'{RUN} solids-loading water + BT make-up + PWC process & RO water (all at 0.000271215 USD/kg)',
             'Solids-loading water now on the Kubis price (F09 price part closed); PWC buys 139,440 kg/h.'),
    'R074': (annual('cooling_tower_chemicals'), f'{RUN} cooling_tower_chemicals'),
    'R075': (ELEC['net_consumption_kWh_per_yr'] * 0.0681, f'{RUN} net kWh x 0.0681'),
    'R076': ((F('natural_gas') + F('PLT_dryer_natural_gas')) * NG_PRICE * HOURS,
             f'{RUN} (natural_gas + PLT_dryer_natural_gas) x 0.127214388 x 8410'),
    'R077': (0., f'{RUN} denaturant = 0 kg/h (M701.denaturant_fraction = 0)', None, 'MATCH', 'Fixed 2026-10-20 (F04)'),
    'R078': (annual('boiler_chemicals'), f'{RUN} boiler_chemicals'),
    'R079': (R['VOC'], f'{RUN} tea.results.VOC'),
    'R080': (labor, 'cellulosic_tea_etj_kubis.py labor_cost; run record tea.inputs.labor_cost'),
    'R081': (0.9 * labor, '0.9 x labor'),
    'R082': (0.03 * ISBL, '0.03 x model ISBL'),
    'R083': (0.007 * R['FCI'], '0.007 x model FCI'),
    'R084': (R['FOC'], f'{RUN} tea.results.FOC'),
    'R090': (annual('ethanol_product'), f'{RUN} ethanol_product x MESP'),
    'R091': (annual('PLT_pellet_bagged'), f'{RUN} PLT_pellet_bagged x 0.166'),
    'R092': (R['sales'], f'{RUN} tea.results.sales'),
    'R093': (K['MESP_USD_per_gal'], f'{RUN} kpis.MESP'),
    'R094': (K['MESP_USD_per_gal'], f'{RUN} kpis.MESP'),
    'R095': (K['payback_yr'], f'{RUN} kpis.payback_yr (BioSTEAM payback)'),
}
assert abs(RES['R063'][0] - 180285692.04067534) < 1
assert abs(RES['R091'][0] - 40572002.29013935) < 1

# Parameters refreshed from the run record or re-read in code changed on 2026-10-20 (13:31 EDT edits)
PAR = {
    'P029': ('All units except ' + ', '.join(OSBL),
             'kubis_anaerobic_only_wwt_splice.py:517-521 (OSBL_units, 14 units; the 2026-10-20 text omitted FWT, CSL_storage, Urea_storage, BT)',
             None, 'DIFFERENT', 'Convention / accounting basis'),
    'P047': (S['water_for_solids_loading']['price_USD_per_kg'],
             f'cbp_etj_biorefinery_cornstover_kubis.py:932 (KUBIS_MAKEUP_WATER_PRICE_USD_PER_KG, 2019 path); {RUN} stream price',
             None, None, 'Fixed 2026-10-20 (Matches)'),
    'P051': ('0 kg/h bought (stream price 0.624 USD/kg never paid)',
             f'ethanol_only_mesp_cornstover_kubis_wwt_fork.py:344-371 (_axe_denaturant: M701.denaturant_fraction = 0); {RUN} denaturant 0 kg/h',
             'Flow is now 0 kg/h (unit = kg/h for this refresh; the stream keeps its 0.624 USD/kg price, which is never paid).',
             'MATCH (none bought)', 'Fixed 2026-10-20 (F04)'),
    'P061': (comp('corn_stover', 'Water') / F('corn_stover'), f'{RUN} corn_stover water / total'),
    'P062': (comp('corn_stover', 'Glucan'), f'{RUN} corn_stover Glucan'),
    'P063': (comp('corn_stover', 'Xylan'), f'{RUN} corn_stover Xylan'),
    'P073': (DR['R337']['Reactor volume'] * 264.172, f'{RUN} R337 Reactor volume (m3) x 264.172'),
    'P077': (F('Urea_purchased'), f'{RUN} Urea_purchased'),
    'P084': ((comp('s73', 'Ethanol') + comp('s74', 'Ethanol')) / (F('s73') + F('s74')) * 1000.,
             f'{RUN} (EtOH in s73+s74)/(s73+s74 mass), 1 kg/L'),
    'P096': (DR['R337']['Disc mill power'],
             f"cbp_reactor.py:486-489 (0.5 MJ/kg x insolubles, Lynd et al. 2017 Table S.2); {RUN} R337 'Disc mill power'",
             'Model charges 0.5 MJ/kg on 70,526 kg/h of insoluble solids; Kubis 9,789 kW.', 'formula', 'Fixed 2026-10-20 (Matches)'),
    'P105': (S['T6_LiveSteamRec_compressed_steam']['T_K'], f'{RUN} T6_LiveSteamRec_compressed_steam T'),
    'P113': (S['s33']['T_K'], f'{RUN} s33 (H401 outlet)'),
    'P132': (S['T6_BiogasTurbine_cleaned_fuel']['T_K'], f'{RUN} T6_BiogasTurbine_cleaned_fuel T'),
    'P133': (S['T6_BiogasTurbine_cleaned_fuel']['P_Pa'] / 1e5, f'{RUN} T6_BiogasTurbine_cleaned_fuel P'),
    'P158': ('5 trains x Kubis per-train costs (CAPEX!I101:I107) x CE/575.4 x install 3.0',
             'pellet_train.py:476-522 (KUBIS_PELLET_PER_TRAIN_COST, KUBIS_PELLET_INSTALL_FACTOR = 3.0, KUBIS_PELLET_CE_BASE = 575.4)',
             'Pellet-area installed now 24,958,811 USD = Kubis TCI!F14 (CAPEX by area).', 'MATCH', 'Fixed 2026-10-20 (Matches)'),
    'P159': (inv_I['U_PLT3']['installed_cost_USD'] / inv_I['U_PLT3']['purchase_cost_USD'],
             'pellet_train.py:479 KUBIS_PELLET_INSTALL_FACTOR = 3.0; unit_inventory_2019_ethanol.json U_PLT3 installed / purchase',
             None, 'formula', 'Fixed 2026-10-20 (Matches)'),
    'P160': (comp('PLT_pellet_bagged', 'Water') / F('PLT_pellet_bagged'),
             f'pellet_train.py:476-482 (Kubis liquid fraction for Kubis-aligned runs); {RUN} PLT_pellet_bagged water / total',
             None, 'formula', 'Matches (aligned 2026-10-20)'),
    'P161': (F('PLT_dryer_natural_gas'), f'{RUN} PLT_dryer_natural_gas'),
    'P174': (S['biogas']['T_K'], f'{RUN} biogas T'),
}

# CAPEX by area (row -> (value, units text))
GROUPS = {
    6: ('R337', 'T302', 'P401', 'PastTank1', 'PastTank2', 'T6_LivePastFeedPump', 'T6_LivePastSteamHX', 'T6_LiveFeedwaterPreheater'),
    7: ('T6_LiveStripper', 'T6_LiveRectification', 'H401', 'H402', 'H403', 'U401', 'P402', 'P403',
        'T6_LiveSteamRec_Compressor', 'T6_LiveCleanSteamFeedPump', 'D401', 'S401'),
    8: ('D_PLT1', 'U_PLT1', 'U_PLT2', 'U_PLT3', 'U_PLT4', 'U_PLT5', 'U_PLT6'),
    11: ('WWTC',),
    12: ('CT', 'PWC', 'ADP', 'CIP', 'CWP'),
    13: ('CSL_storage', 'Urea_storage', 'T701', 'P701', 'T702', 'P702', 'T703', 'FWT'),
}
HX = 334884.375   # turbine heat-recovery HX installed (2019$), booked inside BT (P157)
CAPEX_AREA = {r: (installed(*ids), ', '.join(ids)) for r, ids in GROUPS.items()}
CAPEX_AREA[5] = (installed('U101'), 'U101')
CAPEX_AREA[9] = (installed('BT') - HX, 'BT minus turbine HX')
CAPEX_AREA[10] = (installed('BiogasTurbine_Expander') + HX, 'BiogasTurbine_Expander + HX inside BT')
assigned = set(i for ids in GROUPS.values() for i in ids) | {'U101', 'BT', 'BiogasTurbine_Expander'}
unassigned_cost = [i for i in U if i not in assigned and U[i]['installed_cost_USD'] > 0]
assert not unassigned_cost, unassigned_cost
assert abs(sum(v for r, (v, _) in CAPEX_AREA.items() if r != 5) - R['installed_equipment_cost']) < 1e-3
CAPEX_ITEMS = {
    21: (installed('R337') - inv_dm, 'R337 minus disc mill (R337 installed_costs)'),
    22: (inv_dm, "R337 installed_costs['Disc mill'] (unit_inventory_2019_ethanol.json)"),
    23: (installed('T302'), 'T302'),
    24: (installed('PastTank1', 'PastTank2', 'T6_LivePastFeedPump', 'T6_LivePastSteamHX'),
         'PastTank1/2, T6_LivePastFeedPump, T6_LivePastSteamHX'),
    25: (installed('T6_LiveStripper', 'T6_LiveRectification', 'H401', 'H402', 'H403', 'P402', 'P403', 'T6_LiveSteamRec_Compressor'),
         'T6_LiveStripper, T6_LiveRectification, H401-H403, P402, P403, T6_LiveSteamRec_Compressor'),
    26: (installed('U401'), 'U401'), 27: (installed('D401'), 'D401'), 28: (installed('S401'), 'S401'),
    29: (installed('D_PLT1'), 'D_PLT1'), 30: (installed('U_PLT3'), 'U_PLT3'), 31: (installed('U_PLT4'), 'U_PLT4'),
    32: (installed('U_PLT5'), 'U_PLT5'), 33: (installed('U_PLT6'), 'U_PLT6'),
    34: (installed('U_PLT1', 'U_PLT2'), 'U_PLT1 + U_PLT2'),
    35: (installed('BT') - HX, 'BT minus HX'), 36: (installed('BiogasTurbine_Expander'), 'BiogasTurbine_Expander'),
    37: (HX, 'inside BT'), 38: (installed('WWTC'), 'WWTC'), 39: (0., 'none'), 40: (installed('CT'), 'CT'),
    41: (installed('T703'), 'T703'), 42: (installed('FWT'), 'FWT'),
}
assert abs(DR['R337']['Disc mill power'] - (U['R337']['power_consumption_kW'] - 597.876208134305)) < 1e-6
ELEC_ROWS = {
    5: (DR['R337']['Disc mill power'], "R337 'Disc mill power' (now charged)"),
    6: (U['R337']['power_consumption_kW'] - DR['R337']['Disc mill power'], 'R337 power minus disc mill (agitators + recirculation pumps)'),
    7: (power('S401'), 'S401'), 8: (power('S603'), 'S603'), 9: (power('WWTC'), 'WWTC'), 10: (power('BT'), 'BT'),
    11: (power('P401', 'P402', 'P403', 'T6_LiveStripper', 'T6_LiveRectification', 'U401'),
         'P401, P402, P403, T6_LiveStripper, T6_LiveRectification, U401'),
    12: (power('PWC', 'T6_LiveCleanSteamFeedPump'), 'PWC, T6_LiveCleanSteamFeedPump'),
    13: (power('CT'), 'CT'),
    14: (power('P701', 'P702', 'CSL_storage', 'Urea_storage', 'T302'), 'P701, P702, CSL_storage, Urea_storage, T302'),
    15: (power('T6_LiveSteamRec_Compressor', 'T6_LivePastFeedPump'), 'T6_LiveSteamRec_Compressor, T6_LivePastFeedPump'),
    16: (power('D_PLT1', 'U_PLT1', 'U_PLT2', 'U_PLT3', 'U_PLT4', 'U_PLT5', 'U_PLT6'), 'D_PLT1, U_PLT1, U_PLT2, U_PLT3, U_PLT4, U_PLT5, U_PLT6'),
    17: (power('ADP', 'FWT', 'CIP'), 'ADP, FWT, CIP'),
    18: (power('U101'), 'U101'),
    20: (turb_comp, 'BiogasTurbine_AirComp, BiogasTurbine_FuelComp'),
    22: (net_turbine, "Expander 'Package net electric power'"),
}
grouped = (sum(v for r, (v, _) in ELEC_ROWS.items() if r not in (20, 22)))
assert abs(grouped + turb_comp - ELEC['sum_unit_power_consumption_kW']) < 1e-6, (grouped + turb_comp, ELEC['sum_unit_power_consumption_kW'])

MESP_ROWS = {5: annual('corn_stover'), 6: R['VOC'] - annual('corn_stover'), 7: R['FOC'],
             8: -annual('PLT_pellet_bagged'), 11: R['TCI'], 13: bd['flows']['product_gal_yr']}
MESP_E10 = K['MESP_USD_per_gal']

# ---------------------------------------------------------------- write
wb = load_workbook(SRC)


def stamp(ws, row, col, value, prev_col, changed_col):
    """Write `value` to (row, col); keep the previous value in prev_col; flag the change."""
    cell = ws.cell(row, col)
    old = cell.value
    pc = ws.cell(row, prev_col)
    pc.value = old
    pc.number_format = cell.number_format
    pc.font = copy(cell.font)
    cell.value = value
    cell.fill = REFRESH_FILL
    if isinstance(old, (int, float)) and isinstance(value, (int, float)):
        same = abs(value - old) <= 1e-9 * max(1., abs(old))
        ws.cell(row, changed_col).value = 'unchanged' if same else f'{(value - old) / old:+.2%}' if old else 'changed'
    else:
        ws.cell(row, changed_col).value = 'unchanged' if old == value else 'changed'


def header(ws, row, col, text, like):
    c = ws.cell(row, col)
    c.value = text
    c.font = copy(ws.cell(row, like).font)
    c.fill = copy(ws.cell(row, like).fill)
    c.alignment = copy(ws.cell(row, like).alignment)
    c.border = copy(ws.cell(row, like).border)


for sheet, table in (('Results', RES), ('Parameters', PAR)):
    ws = wb[sheet]
    header(ws, 4, 15, PREV, 7)
    header(ws, 4, 16, 'Change vs previous', 7)
    header(ws, 4, 7, NEW, 7)
    ws.column_dimensions['O'].width = 18
    ws.column_dimensions['P'].width = 14
    ws.cell(2, 1).value = (ws.cell(2, 1).value or '').replace(
        'vs the 2026-10-19 16:43 EDT run (MESP $1.3649/gal)', 'vs the 2026-10-20 13:43 EDT run (MESP $1.4402/gal)')
    seen = set()
    for r in range(5, ws.max_row + 1):
        ID = ws.cell(r, 1).value
        if ID not in table:
            continue
        seen.add(ID)
        spec = table[ID] + (None,) * (5 - len(table[ID]))
        value, src, note, status, triage = spec
        stamp(ws, r, 7, value, 15, 16)
        ws.cell(r, 8).value = src
        ws.cell(r, 8).fill = REFRESH_FILL
        if note:
            ws.cell(r, 12).value = note
        if status == 'formula':
            ws.cell(r, 10).value = (f'=IF(I{r}="","n/a",IF(ABS(I{r})<=0.01,"MATCH",'
                                    f'IF(ABS(I{r})<=0.1,"WITHIN 10%","GAP >10%")))')
        elif status:
            ws.cell(r, 10).value = status
        if triage:
            ws.cell(r, 11).value = triage
    missing = set(table) - seen
    assert not missing, (sheet, missing)

ws = wb['CAPEX by area']
header(ws, 4, 8, PREV, 4)
header(ws, 20, 8, PREV, 4)
ws.column_dimensions['H'].width = 18
for r, (v, units) in {**CAPEX_AREA, **CAPEX_ITEMS}.items():
    old = ws.cell(r, 4).value
    ws.cell(r, 8).value = old
    ws.cell(r, 8).number_format = ws.cell(r, 4).number_format
    ws.cell(r, 4).value = v
    ws.cell(r, 4).fill = REFRESH_FILL
    ws.cell(r, 5).value = units
ws.cell(15, 4).value = R['installed_equipment_cost']
ws.cell(15, 7).value = 'Should be 0 (all 64 units assigned once).'
ws.cell(7, 7).value = 'H201 (ghost-stream condenser) no longer exists (F21 closed).'
ws.cell(8, 7).value = 'Now on Kubis per-train basis (F05 closed); equals Kubis TCI!F14.'
ws.cell(11, 7).value = 'Desulfurizer missing (F13); scale basis (F16 still open).'
ws.cell(22, 7).value = 'F03 (unchanged).'
ws.cell(29, 7).value = 'Kubis per-train basis (F05 closed).'
ws.cell(37, 7).value = 'Costed; recovers nothing in the model.'

ws = wb['Electricity by area']
header(ws, 4, 8, PREV, 4)
ws.column_dimensions['H'].width = 18
for r, (v, units) in ELEC_ROWS.items():
    old = ws.cell(r, 4).value
    ws.cell(r, 8).value = old
    ws.cell(r, 8).number_format = ws.cell(r, 4).number_format
    ws.cell(r, 4).value = v
    ws.cell(r, 4).fill = REFRESH_FILL
    ws.cell(r, 5).value = units
ws.cell(5, 7).value = 'F02 closed 2026-10-20: 0.5 MJ/kg x insoluble solids (Lynd et al. 2017).'
ws.cell(21, 5).value = f"run record sum_unit_power_consumption_kW = {ELEC['sum_unit_power_consumption_kW']:,.3f}"
ws.cell(23, 5).value = f'run record net = {net_kW:,.3f} kW'

ws = wb['MESP build-up']
header(ws, 4, 8, PREV, 4)
ws.column_dimensions['H'].width = 18
for r, v in MESP_ROWS.items():
    ws.cell(r, 8).value = ws.cell(r, 4).value
    ws.cell(r, 8).number_format = ws.cell(r, 4).number_format
    ws.cell(r, 4).value = v
    ws.cell(r, 4).fill = REFRESH_FILL
ws.cell(10, 8).value = ws.cell(10, 5).value
ws.cell(10, 5).value = MESP_E10
ws.cell(10, 5).fill = REFRESH_FILL
ws.cell(2, 1).value = (ws.cell(2, 1).value or '').replace('printed by the 2026-10-19 run', 'of the 2026-10-20 13:43 run (breakdown_2019_ethanol.csv, 2026-10-26)')
ws.cell(9, 7).value = (f"Model check: depreciation {brg['Capital depreciation']:.4f} + tax {brg['Average income tax']:.4f}"
                       f" + ROI {brg['Average return on investment (residual)']:.4f} = "
                       f"{brg['Capital depreciation'] + brg['Average income tax'] + brg['Average return on investment (residual)']:.4f}"
                       ' USD/gal (breakdown_2019_ethanol.csv)')
ws.cell(13, 7).value = 'Kubis DCFROI S2!B44 x 1e6; model breakdown_2019_ethanol.json product_gal_yr'

# Findings: constants, effect estimates, and a status column for this refresh
ws = wb['Findings']
ws.cell(4, 2).value = GAL
ws.cell(7, 2).value = cap_charge_yr / R['TCI']
ws.cell(7, 3).value = 'breakdown_2019_ethanol.csv: depreciation + income tax + ROI residual (USD/yr), divided by TCI (current build)'
EFF = {  # row -> new E formula (same structure as the original, current model numbers)
    15: '=0', 17: '=0', 18: f'=({24958811.261731}-{CAPEX_AREA[8][0]})*$B$8/$B$4',
    19: f'=-({32300.413933104}-{F("PLT_pellet_bagged")})*0.166*$B$6/$B$4',
    20: f'=-{F("natural_gas")}*$B$10*$B$6/$B$4',
    21: f'=-({power("WWTC")}-623.932539)*$B$5*$B$6/$B$4',
    22: f'=-({water_all}-123947.70676844)/$B$4',
    23: f'=({net_turbine}+-8830.46194)*$B$5*$B$6/$B$4',
    24: f'=(2524344.75-{installed("BT") - HX})*$B$9/$B$4',
    25: f'=-{F("PLT_dryer_natural_gas")}*$B$10*$B$6/$B$4',
    27: f'=-({power("CT")}-746.9312938)*$B$5*$B$6/$B$4',
    28: f'=-{power("U101")}*$B$5*$B$6/$B$4',
    29: f'=(35128901.3173373*({F("s50")}/359423.988873924)^0.6-{installed("WWTC")})*$B$9/$B$4',
    30: f'=(6697687.5-{installed("BiogasTurbine_Expander")})*$B$8/$B$4',
    33: f'=-({power("T6_LiveSteamRec_Compressor")}-406.96771)*$B$5*$B$6/$B$4',
}
for r, f in EFF.items():
    ws.cell(r, 5).value = f
STATUS = {
    'F01': ('OPEN', 'Kubis-internal; unchanged.'),
    'F02': ('CLOSED 2026-10-20', f"Disc mill now charged: R337 'Disc mill power' {DR['R337']['Disc mill power']:,.0f} kW (cbp_reactor.py:486-489) vs Kubis 9,789 kW."),
    'F03': ('OPEN', f'Disc mill capital {inv_dm:,.0f} vs Kubis 4,915,514 (unchanged).'),
    'F04': ('CLOSED 2026-10-20 (ethanol-only)', 'Denaturant 0 kg/h (_axe_denaturant). Still bought in the SAF builds.'),
    'F05': ('CLOSED 2026-10-20', f'Pellet area {CAPEX_AREA[8][0]:,.0f} = Kubis TCI!F14 (Kubis per-train basis, pellet_train.py:476-522).'),
    'F06': ('CHANGED', f'Pellets {F("PLT_pellet_bagged"):,.0f} vs Kubis 32,300 kg/h ({(F("PLT_pellet_bagged") - 32300.413933104) / 32300.413933104:+.1%}); moisture now Kubis 0.1177, so the gap is dry solids.'),
    'F07': ('OPEN', f'Boiler steam {DR["BT"]["Boiler steam duty (cost basis)"]:,.0f} kW; natural gas {F("natural_gas"):,.0f} kg/h.'),
    'F08': ('OPEN', f'WWT power {power("WWTC"):,.0f} kW (lower with the ghost stream gone).'),
    'F09': ('PARTLY CLOSED', f'Solids-loading water now 0.000271215 USD/kg; PWC buys {F("makeup_process_water") + F("makeup_RO_water"):,.0f} kg/h; total water {water_all:,.0f} USD/yr vs Kubis 123,948.'),
    'F10': ('CHANGED', f'Net turbine power {net_turbine:,.0f} vs 8,830 kW; CH4 to turbine {ch4_turbine:,.0f} vs 1,715 kg/h (fuel copy +3.4% over 39% of biogas).'),
    'F11': ('OPEN', f'Boiler {installed("BT") - HX:,.0f} vs Kubis 2,524,345.'),
    'F12': ('CHANGED', f'Dryer natural gas {F("PLT_dryer_natural_gas"):,.0f} kg/h (5 trains).'),
    'F13': ('OPEN', 'Desulfurizer not modelled.'),
    'F14': ('CHANGED', f'CT power {power("CT"):,.0f} kW vs 747; circulation {DR["CT"]["Flow rate"] * 18.015:,.0f} kg/h vs 3,708,348.'),
    'F15': ('OPEN', f'U101 {power("U101"):,.0f} kW charged.'),
    'F16': ('OPEN', f'WWTC {installed("WWTC"):,.0f} USD on AD feed {F("s50"):,.0f} kg/h; same scale reference and CE as before.'),
    'F17': ('CHANGED', f'Turbine package {installed("BiogasTurbine_Expander"):,.0f} vs 6,697,688 (follows F10).'),
    'F18': ('OPEN', 'Land not modelled.'),
    'F19': ('OPEN', 'AD urea not modelled.'),
    'F20': ('OPEN', f'MVR {power("T6_LiveSteamRec_Compressor"):,.0f} kW vs 407.'),
    'F21': ('CLOSED 2026-10-20', 'No WasteVaporCondenser; s12 and H201 gone (run log line 382-383 PASS; 64 units).'),
    'F22': ('OPEN', 'Fermentation still at 60 C.'),
    'F23': ('OPEN', 'Convention.'),
    'F24': ('OPEN', 'Convention.'),
}
header(ws, 13, 9, 'Status 2026-10-27 (current build)', 4)
header(ws, 13, 10, 'Evidence (current build)', 4)
ws.column_dimensions['I'].width = 24
ws.column_dimensions['J'].width = 70
for r in range(14, 38):
    fid = ws.cell(r, 1).value
    if fid in STATUS:
        ws.cell(r, 9).value, ws.cell(r, 10).value = STATUS[fid]
        ws.cell(r, 9).fill = REFRESH_FILL
assert sum(1 for r in range(14, 38) if ws.cell(r, 1).value in STATUS) == 24
ws.cell(2, 1).value = (ws.cell(2, 1).value or '') + ' Refreshed 2026-10-27: effects recomputed on the current build; closed findings set to 0.'
ws.cell(19, 2).value = ('Pellet output is {:,.0f} kg/h vs Kubis 32,300 ({:+.1%}). Moisture is now Kubis 0.1177 (aligned 2026-10-20), '
                        'so the remaining gap is dry solids.').format(F('PLT_pellet_bagged'), (F('PLT_pellet_bagged') - 32300.413933104) / 32300.413933104)

ws = wb['Read me']
ws.cell(3, 2).value = ('2026-10-20 for Kay Glass; model side refreshed 2026-10-27 to the current build. '
                       'Read-only comparison: no model code was changed.')
ws.cell(5, 2).value = ('ethanol_only_mesp_cornstover_kubis_wwt_fork.py run of 2026-10-20 13:43 EDT (MESP $1.4402/gal): '
                       'baseline_record_ethanol_2019_wwt_splice.json and run_2019_ethanol_2026-10-20.log; the same build used by the '
                       'UA, breakdown_2019_ethanol and unit_inventory_2019_ethanol (2026-10-26), which match it unit for unit. '
                       'The previous model column (2026-10-19 16:43 run, MESP $1.3649/gal) is kept to the right of each sheet; '
                       'green cells were refreshed. Code-constant rows not touched by the 2026-10-20 edits keep their 2026-10-20 reading.')
ws.cell(12, 2).value = ('Current build: MESP 1.4402 vs Kubis 1.3355 (+7.8% against the workbook value; +7.5% against the paper\'s 1.34). '
                        'Installed equipment 159.8M vs 155.8M (+2.6%) and TCI 302.9M vs 292.3M (+3.6%) are close. '
                        'Operating cost is higher (other VOC 0.28 vs 0.12 USD/gal: grid power, natural gas, water), and the pellet credit is '
                        'lower (0.68 vs 0.75). Kubis carries more capital charge per dollar of TCI, which the DCF replica traces to F01.')
ws.cell(13, 2).value = ('Open: F01 (Kubis DCF double-counts loan interest; against 1.149-1.200 the model is 20-25% high), F03 disc mill capital 3.7x Kubis, '
                        'F06 pellets 10% low, F07 boiler steam 84 MW vs 36 MW (natural gas), F10 turbine net power +14%. '
                        'Closed since 2026-10-20: F02, F04, F05, F21; F09 partly.')
ws.cell(14, 2).value = ('Fixed 2026-10-20 (Kay approved): F02 disc-mill power, F04 denaturant (ethanol-only), F05 pellet basis, '
                        'F09 solids-loading water price, F21 ghost stream s12/H201. Still open code-basis items: F16 AD cost scale reference.')
ws.cell(17, 2).value = 'Formulas recalculated with LibreOffice after the 2026-10-27 refresh (see delivery note).'

wb.save(OUT)
print('wrote', OUT)
print(f'GAL {GAL:,.1f}  ISBL {ISBL:,.0f}  water {water_all:,.0f}  biogas Nm3 {biogas_kmol * 22.414:,.1f}  cap charge/TCI {cap_charge_yr / R["TCI"]:.6f}')
