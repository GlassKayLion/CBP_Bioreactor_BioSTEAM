#!/usr/bin/env python3
"""
collate_kubis_model_fluxes_2026_11_19.py
========================================
Collates every mass and energy flux of Kubis & Lynd 2023 (Scenario II Aspen export + S2 workbooks) and of the 2019 ethanol
validation model (run record 2026-11-09) into one workbook:

  All fluxes        one flat, filterable list: whole-plant boundary streams and energy totals, then every area-boundary
                    stream and every area energy row, Kubis vs model, with delta, status, reason and flag ID
  By area           the same area rows grouped area by area: mass in, mass out, closure (total, water, carbon),
                    energy in, energy out, transfers, subsets and parameters
  Flagged differences   (A) every noteworthy difference with a proposed triage, mass/energy related or not;
                        (B) every comparison row that is a gap over 10%, has Kubis = 0, or is marked "to check" /
                            "not explained"

All area definitions, stream pairs, energy rows and the MESP bridge come from compare_kubis_areas_2026_11_18.py, which this
script runs first (unchanged) so the two workbooks cannot disagree.

Usage
  python -I collate_kubis_model_fluxes_2026_11_19.py COMPARE_SCRIPT ASPEN RR LOG KMS KEC FINDINGS_XLSX OUT
    COMPARE_SCRIPT  compare_kubis_areas_2026_11_18.py
    ASPEN           Kubis_et_al_stream_summary_from_Aspen_-_scenario_2.xlsx
    RR, LOG         baseline_record_ethanol_2019_wwt_splice.json, ua_2019_ethanol_2026-11-09.log
    KMS, KEC        TEA_Mastersheet_6.22.23.xlsx, TEA_Economics_6.22.23.xlsm
    FINDINGS_XLSX   Kubis_vs_Model_Comparison_2026-11-18.xlsx (its Findings sheet: earlier finding IDs F01-F24 and status)
    OUT             output .xlsx
"""
import contextlib
import io
import os
import runpy
import sys
import tempfile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

COMPARE, ASPEN, RR, LOG, KMS, KEC, FINDINGS, OUT = sys.argv[1:9]

# ---------------------------------------------------------------- run the area comparison (unchanged) and take its objects
_tmp = os.path.join(tempfile.mkdtemp(), 'area_comparison_tmp.xlsx')
_argv = sys.argv
sys.argv = [COMPARE, ASPEN, RR, LOG, KMS, KEC, _tmp]
with contextlib.redirect_stdout(io.StringIO()):
    G = runpy.run_path(COMPARE)
sys.argv = _argv
os.remove(_tmp)
os.rmdir(os.path.dirname(_tmp))
AREAS, AS, MS_, d, U, DR = G['AREAS'], G['AS'], G['MS_'], G['d'], G['U'], G['DR']
mF, mc, mT, mC, kC, mCi = G['mF'], G['mc'], G['mT'], G['mC'], G['kC'], G['mCi']
HQ, WK, power, duty, m_area_power = G['HQ'], G['WK'], G['power'], G['duty'], G['m_area_power']
CALC_STREAMS, MCLOSE, KCLOSE, M = G['CALC_STREAMS'], G['MCLOSE'], G['KCLOSE'], G['M']
HOURS = G['HOURS']

BOLD = Font(bold=True)
BLUE = Font(color='0000FF')
HEAD = PatternFill('solid', fgColor='DDEBF7')
SECT = PatternFill('solid', fgColor='E2EFDA')
KAY = PatternFill('solid', fgColor='FFF2CC')
WRAP = Alignment(wrap_text=True, vertical='top')


def rel(k, m):
    if k is None or m is None or k == 0:
        return None
    return (m - k) / k


def status_py(k, m, why=''):
    if k is None:
        return 'no Kubis counterpart' if m is not None else ''
    if m is None:
        return 'no model counterpart'
    if 'not comparable' in (why or ''):
        return 'not comparable'
    if k == 0:
        return 'MATCH' if m == 0 else 'Kubis 0'
    r = rel(k, m)
    if r is None:
        return ''
    return 'MATCH' if abs(r) <= 0.01 else ('WITHIN 10%' if abs(r) <= 0.1 else 'GAP >10%')


# ---------------------------------------------------------------- energy-row direction and units (explicit; every row must be listed)
DIRECTION = {
    'Feed handling': 'In',
    'Pasteurized-slurry cooling, gross (105 -> 55 C)': 'Out',
    'of which recovered: prewarming the slurry water (PREWARM1)': 'Transfer',
    'of which to cooling water (QSTRCOOL - STR43)': 'Subset',
    'Pasteurization steam (kg/h)': 'In',
    'MVR steam compressor': 'In', 'Pasteurization / feed pumps': 'In',
    'Fermentation + slurry cooling, gross process duty': 'Subset', 'Fermentation + slurry cooling, cooling-water part': 'Subset',
    'Cotreatment (wet disc mill)': 'In', 'Fermenter agitation (and model recirculation pumps)': 'In',
    'Beer column / stripper reboiler (process side)': 'In', 'Rectifier reboiler': 'In', 'Molecular sieve heating': 'In',
    'Molecular sieve recycle loop cooling': 'Out', 'Ethanol product cooling': 'Out', 'CO2 flash condenser recycle': 'Out',
    'Filter-press air cooler': 'Out', 'Beer, stillage and sieve pumps': 'In', 'Pressure filter': 'In',
    'Dryer heat input': 'In', 'Water evaporated (kg/h)': 'Parameter', 'Pellet production': 'In',
    'Digester feed cooling': 'Out', 'Biogas cooling': 'Out', 'Digester, centrifuges and pumps': 'In',
    'Boiler steam duty (Kubis S2 workbook)': 'Out', 'Boiler steam duty without the dryer superheat (Boil1 + Boil3)': 'Subset',
    'Biogas to the turbine (kg/h)': 'Transfer', 'CH4 to the turbine (kg/h)': 'Transfer', 'Turbine combustion air (kg/h)': 'Parameter',
    'Turbine compressors': 'Subset', 'Turbine inlet temperature (C)': 'Parameter', 'Turbine exhaust temperature (C)': 'Parameter',
    'Turbine net electric power': 'Out', 'Turbine exhaust heat recovered (B23 / T6_TurbineExhaustHRX)': 'Transfer',
    'Steam raised from the turbine exhaust (kg/h)': 'Transfer', 'Exhaust temperature after heat recovery (C)': 'Parameter',
    'Boiler combustion-air fan': 'In',
    'Total cooling-water duty (Aspen)': 'In', 'Cooling-water circulation (kg/h)': 'Parameter',
    'Cooling tower pumps and fans': 'In', 'Water pumps': 'In', 'Plant air compressor': 'In',
    'Storage pumps': 'In',
}
A3_OWN = 'Area 3 cooling flux (Kubis fermentation heat QCBP; model R337 cooling water)'
ALL_E = [e[1] for A_ in AREAS for e in A_['energy']]
assert set(ALL_E) == set(DIRECTION) and len(ALL_E) == len(set(ALL_E)), set(ALL_E) ^ set(DIRECTION)


def e_units(typ, item):
    if typ == 'Temp':
        return 'C'
    if typ in ('Mass', 'Steam') or '(kg/h)' in item:
        return 'kg/h'
    return 'kW'


E_KIND = {'Heat': 'Heat duty', 'Power': 'Power', 'Steam': 'Steam (mass)', 'Mass': 'Mass (derived)', 'Temp': 'Temperature'}
DIR_TEXT = {'In': 'In (energy into the area)', 'Out': 'Out (energy leaving the area)', 'Transfer': 'Transfer (within the plant)',
            'Parameter': 'Parameter (not a flux)',
            'Subset': 'subset of, alternative basis for, or netted inside another row (kept out of subtotals)'}

# ---------------------------------------------------------------- whole-plant boundary
K_TEAR = {'RECYCLE': 'RECWAT', 'WATER1': 'W1', 'WATER2': 'W2', 'WATER4': 'W4', 'WATER5': 'W5', 'STEAM': 'STR28'}
K_IN = [n for n, s in AS.items() if n not in CALC_STREAMS and s['src'] is None and s['F'] > 0]
K_OUT = [n for n, s in AS.items() if n not in CALC_STREAMS and s['snk'] is None and s['F'] > 0]
assert set(K_TEAR) <= set(K_IN) and set(K_TEAR.values()) <= set(K_OUT)
M_IN = [s['ID'] for s in d['streams'] if s['source'] is None and s['sink'] and s['F_mass_kg_per_hr'] > 0]
M_OUT = [s['ID'] for s in d['streams'] if s['sink'] is None and s['source'] and s['F_mass_kg_per_hr'] > 0]
# model streams that are not real plant feeds or products (BioSTEAM utility bookkeeping):
M_VIRTUAL = {
    'stripping_water': 'process water supplied by the PWC (its output s71 has no sink)',
    's46': 'process water supplied by the PWC', 'T6_live_process_water': 'process water supplied by the PWC',
    'fire_water': 'fire water (FWT) loop', 'CIP': 'clean-in-place loop', 'makeup_water': 'boiler make-up, also inside s71 and RO water',
    'cooling_tower_makeup_water': 'cooling-tower make-up, also inside s71 and RO water',
    'makeup_RO_water': 'RO water = cooling-tower + boiler make-up again (double count)',
    'T6_LiveFeedwaterPreheater_feedwater_in': 'diagnostic pass-through, not in the process path',
    'T6_BiogasTurbine_cleaned_fuel': 'sourceless turbine fuel feed standing in for the unconnected 39% biogas split (not equal to it; C09)',
    'plant_air': 'plant-air compressor loop',
    's70': 'PWC RO-water output, no sink', 's71': 'PWC process-water output, no sink', 's63': 'CIP loop output',
    's64': 'compressed plant air, no sink', 's65': 'fire water, no sink',
    'T6_LiveFeedwaterPreheater_feedwater_preheated': 'diagnostic pass-through',
    'BiogasSplit_to_turbine': 'real 39% biogas split, left unconnected (C09)',
}
M_DEFECT = {'BiogasSplit_to_turbine', 'T6_BiogasTurbine_cleaned_fuel'}   # classed as a model connection defect, not bookkeeping
assert M_DEFECT <= set(M_VIRTUAL)
assert set(M_VIRTUAL) <= set(M_IN) | set(M_OUT), set(M_VIRTUAL) - set(M_IN) - set(M_OUT)
PLANT_PAIRS_IN = [('FEED', 'corn_stover'), ('MAKEUP', 'makeup_process_water'), ('CSL1', 'CSL'), ('CSL2', None), ('UREA', 'Urea_purchased'),
                  ('UREA2', None), ('AIR', None), ('AIRA', 'BiogasTurbine_combustion_air'), ('AIR3', None), ('AIR4', None),
                  ('CTAIR', None), (None, 'water_for_solids_loading'), (None, 'PLT_dryer_air'), (None, 'PLT_dryer_natural_gas'),
                  (None, 'natural_gas'), (None, 'boiler_chemicals'), (None, 'cooling_tower_chemicals')]
PLANT_PAIRS_OUT = [('ETHANOL', 'ethanol_product'), ('PELLETS', 'PLT_pellet_bagged'), ('EXGAS', 'vent'), ('EXGAS2', 'emissions'),
                   ('EXGAS3', 'BiogasTurbine_exhaust_cooled'), ('EVAP', 'cooling_tower_evaporation'), ('CTBLEED', 'cooling_tower_blowdown'),
                   ('BLEED', None), ('SQZAIR', None), (None, 'AD_wastewater_discharge'), (None, 'PLT_dryer_hot_air'),
                   (None, 'PLT_dryer_emissions'), (None, 'T6_LivePastSteamHX_condensate'), (None, 'etj_feed'), (None, 'blowdown'),
                   (None, 'ash')]
PLANT_WHY = {
    'FEED': f"Same feed ({mF('corn_stover') / AS['FEED']['F'] - 1:+.2%}).",
    'MAKEUP': 'Scopes differ, not comparable: Kubis MAKEUP is all his fresh water; the model also buys slurry water directly '
              '(water_for_solids_loading row).',
    'CSL1': 'Not comparable alone: Kubis CSL is CSL1 + CSL2; the model CSL is one lumped species.', 'UREA2': 'Digester urea: not modelled.',
    'AIR': 'The model boiler has no air inlet (combustion O2 appears from nothing).', 'AIR3': 'Pressure-filter air: no model counterpart.',
    'AIR4': 'Pressure-filter air: no model counterpart.', 'CTAIR': 'Cooling-tower air: not tracked in the model.',
    'water_for_solids_loading': 'Kubis takes slurry water from his recycled-water header.',
    'PLT_dryer_air': 'Model air dryer; Kubis uses a superheated-steam dryer loop.', 'PLT_dryer_natural_gas': 'Kubis buys no dryer fuel.',
    'natural_gas': 'Kubis S2 buys no natural gas.', 'ETHANOL': '', 'PELLETS': 'See A5.',
    'EXGAS2': 'Kubis includes the combustion air; the model boiler has none (not comparable).',
    'EVAP': 'Kubis EVAP includes the cooling-tower air (not comparable).',
    'AD_wastewater_discharge': 'Kubis recycles his treated water (RECWAT, tear); the model discharges it.',
    'T6_LivePastSteamHX_condensate': 'Pasteurization condensate leaves the model; Kubis injects the steam into the slurry.',
    'etj_feed': 'Water split off the product.',
}
_pin = [x for p in PLANT_PAIRS_IN for x in p if x]
_pout = [x for p in PLANT_PAIRS_OUT for x in p if x]
assert sorted(_pin) == sorted(set(K_IN) - set(K_TEAR) | set(M_IN) - set(M_VIRTUAL)), \
    set(_pin) ^ (set(K_IN) - set(K_TEAR) | set(M_IN) - set(M_VIRTUAL))
assert sorted(_pout) == sorted(set(K_OUT) - set(K_TEAR.values()) | set(M_OUT) - set(M_VIRTUAL)), \
    set(_pout) ^ (set(K_OUT) - set(K_TEAR.values()) | set(M_OUT) - set(M_VIRTUAL))
# whole-plant closure equals the sum of the area closures (both models)
_k_all = sum(AS[n]['F'] for n in K_OUT) - sum(AS[n]['F'] for n in K_IN)
_m_all = sum(mF(n) for n in M_OUT) - sum(mF(n) for n in M_IN)
assert abs(_k_all - sum(KCLOSE.values())) < 1e-6 and abs(_m_all - sum(MCLOSE.values())) < 1e-6, (_k_all, _m_all)
M_C_AREA, K_C_AREA = {}, {}
for _A in AREAS:
    if _A['code'] in G['KAREA']:
        _ki, _ko = G['k_cross'](_A['code'])
        K_C_AREA[_A['code']] = sum(kC(n) for n in _ko) - sum(kC(n) for n in _ki)
    _i, _o = G['m_cross'](_A['code'])
    M_C_AREA[_A['code']] = sum(mCi(x['index']) for x in _o) - sum(mCi(x['index']) for x in _i)
K_C_IN = sum(kC(n) for n in K_IN)
K_C_OUT = sum(kC(n) for n in K_OUT)
M_C_IN = sum(mC(n) for n in M_IN)
M_C_OUT = sum(mC(n) for n in M_OUT)

# ---------------------------------------------------------------- whole-plant energy
K_WORK_ALL = WK(*sorted(G['used_work']))                  # every Kubis process work stream (WTOTAL + WCENTPMP)
assert abs(K_WORK_ALL - WK('WTOTAL', 'WCENTPMP')) < 0.01
M_TURB_COMP = power('BiogasTurbine_AirComp', 'BiogasTurbine_FuelComp')
M_CONS = d['system_electricity']['sum_unit_power_consumption_kW'] - M_TURB_COMP
M_GEN = DR['BiogasTurbine_Expander']['Package net electric power']
assert abs(d['system_electricity']['sum_unit_power_production_kW'] - M_TURB_COMP - M_GEN) < 1.
M_NET = d['system_electricity']['net_consumption_kWh_per_yr'] / HOURS
assert abs(M_CONS - M_GEN - M_NET) < 1.
K_GEN = -WK('WNET')
ELEC_X41 = G['kms']['Elec.']['X41'].value
assert G['kms']['Elec.']['W41'].value == 'WTOTAL' and G['kms']['Elec.']['W25'].value == 'WFEED'
_pw = {}
for _A in AREAS:
    for _e in _A['energy']:
        if _e[0] == 'Power' and DIRECTION[_e[1]] == 'In':
            _pw[(_A['code'], _e[1])] = (_e[4] or 0.) - (_e[2] or 0.)
TOP_POWER = [(a, it, dv) for (a, it), dv in sorted(_pw.items(), key=lambda kv: -abs(kv[1]))[:4]]
NG_LHV = 50.   # MJ/kg, Kubis Mastersheet!C71 (natural-gas LHV, Reference-Case column)
assert G['kms']['Mastersheet']['C71'].value == NG_LHV
PLANT_E = [
    ('Power', 'Electricity used by the process (turbine compressors excluded)', K_WORK_ALL, 'Aspen: all process work streams (WTOTAL + WCENTPMP)',
     M_CONS, f'{M} sum of unit power minus turbine compressors', 'Transfer', 'kW',
     'Largest power-row differences: ' + '; '.join(f'{a} {it} {dv:+,.0f} kW' for a, it, dv in TOP_POWER) + '. Power basis: see Read me.'),
    ('Power', 'Electricity generated (turbine net)', K_GEN, 'Aspen WNET (sign flipped)', M_GEN, f"{M} turbine package net", 'Transfer', 'kW',
     f"More CH4 to the turbine (A7). On the model's efficiency convention Kubis would be {G['k_net_model_basis']:,.0f} kW."),
    ('Power', 'Net electricity import', K_WORK_ALL - K_GEN, 'Aspen: process work - WNET', M_NET, f'{M} net consumption / 8410 h', 'In', 'kW',
     f"Kubis TEA net import {G['OP']['D60'].value:,.0f} kW (OPEX!D60) excludes feed handling (Elec.!X42 = X41 - WFEED {WK('WFEED'):,.0f} kW); "
     f"the remaining {K_WORK_ALL - K_GEN - WK('WFEED') - G['OP']['D60'].value:,.0f} kW is the difference between this Aspen export and his "
     f"Elec. sheet (Elec.!X41 {ELEC_X41:,.0f} kW)."),
    ('Heat', 'Cooling-water duty (process side)', HQ('QCOOL')[0], 'Aspen QCOOL (excludes ADCOOL)', duty('CT', 'cooling_water', +1),
     f'{M} CT (sum of cooling-water users)', 'Out', 'kW', 'Neither model charges digester-feed cooling to cooling water.'),
    ('Heat', 'Digester feed cooling (not in the cooling-water total)', HQ('ADCOOL')[0], 'Aspen ADCOOL', 0.,
     f'{M}: R601 has no heat utility', 'Out', 'kW', 'Model removes this heat without a utility (flag C02). Biogas cooling (QBIOGAS) is '
                                                    'inside QCOOL.'),
    ('Heat', 'Steam from the boiler (Kubis S2 workbook)', G['kb']['boiler'][0], G['kb']['boiler'][1], DR['BT']['Boiler steam duty (cost basis)'],
     f"{M} BT 'Boiler steam duty (cost basis)'", 'Transfer', 'kW', 'Model sieve and rectifier steam (A4); Kubis value includes the dryer superheat (A5).'),
    ('Heat', 'Purchased natural gas (LHV)', 0., 'Kubis S2 buys none', (mF('natural_gas') + mF('PLT_dryer_natural_gas')) * NG_LHV / 3.6,
     f"{M} natural_gas + PLT_dryer_natural_gas x {NG_LHV:g} MJ/kg (Mastersheet!C71)", 'In', 'kW',
     f"Boiler {mF('natural_gas'):,.0f} kg/h + pellet dryer {mF('PLT_dryer_natural_gas'):,.0f} kg/h."),
    ('Mass', 'Biogas CH4 made in digestion (kg/h)', AS['BIOGAS']['comp']['CH4'], 'Aspen BIOGAS CH4', mc('s67', 'CH4'), f'{M} s67 CH4',
     'Transfer', 'kg/h', 'Internal fuel for the boiler and turbine (A6, A7).'),
]

# ---------------------------------------------------------------- earlier findings (IDs and status)
fw = load_workbook(FINDINGS, read_only=True, data_only=True)['Findings']
FID = {}
for r in fw.iter_rows(values_only=True):
    if r and isinstance(r[0], str) and len(r[0]) == 3 and r[0][0] == 'F' and r[0][1:].isdigit():
        FID[r[0]] = dict(status=r[8], evidence=f'{r[2]} | 2026-11-09 build: {r[9]}')
assert set(FID) == {f'F{i:02d}' for i in range(1, 25)}, sorted(FID)


def F(fid):
    return f"{fid} ({FID[fid]['status']})"


# ---------------------------------------------------------------- curated flags (numbers computed here)
C_ETH = mc('s73', 'Ethanol') + mc('s74', 'Ethanol')
FERM_CO2 = mc('s73', 'CO2') / C_ETH
STOICH = 44.0095 / 46.06844
R337_O2 = sum(mc(s['ID'], 'O2') for s in d['streams'] if s['source'] == 'R337' and s['ID']) - \
    sum(mc(s['ID'], 'O2') for s in d['streams'] if s['sink'] == 'R337' and s['ID'])
PWC_ORG = mF('s68') - mc('s68', 'Water')
RO_COST = mF('makeup_RO_water') * G['PR']['Reverse osmosis water'] * HOURS
BOIL_MU_COST = MS_['makeup_water']['annual_cost_or_sales_MM_USD'] * 1e6
DRYER_LOSS = sum(v for k_, v in G['MCOMP'][MS_['PLT_dryer_hot_air']['index']].items() if k_ not in ('Water', 'N2', 'O2'))
K_SOL = 1 - G['kgroup']('106A', G['STRUCT'][1]) / G['kgroup']('STR4', G['STRUCT'][1])
M_SOL = 1 - G['mgroup']('s74', G['STRUCT'][2]) / G['mgroup']('past_tank2_out', G['STRUCT'][2])
BR = {b[1]: b for b in G['BRIDGE']}
SIEVE = duty('U401', 'low_pressure_steam', +1)
RECT = duty('T6_LiveRectification', 'low_pressure_steam', +1)
FUEL_FRAC = mc('T6_BiogasTurbine_cleaned_fuel', 'CH4') / mc('s67', 'CH4')
SPLIT_FRAC = mF('BiogasSplit_to_turbine') / mF('s67')
_adt = G['kec']['AD table']
assert _adt['C9'].value == 'Total BOD Conversion (%)' and str(_adt['E3'].value).startswith('Revised Case')
AD_X_K = _adt['E9'].value / 100
K_TURB_FRAC = AS['SURPLUS']['comp']['CH4'] / AS['BIOGAS']['comp']['CH4']
CAP = {r_[0]: r_[3] / r_[1] - 1 for r_ in G['cap_rows']}
MW_WATER = 2 * G['AW_']['H'] + G['AW_']['O']
CODE = 'Code not working as intended (proposed)'
SCI = 'Code working as intended, different result (science) (proposed)'
BASIS = 'Basis / convention difference'
PROV = 'Missing provenance'
OPEN = 'Not explained yet: to check'
KUB = 'Kubis-internal (his model or workbook)'
# columns: id, area, category, item, kubis, model, units, triage, what/evidence, why noteworthy, earlier finding
FLAGS = [
    ('C01', 'A6', 'Mass / energy', 'Digester converts 91%, not Kubis\'s 95%, of the organics', AD_X_K, G['R601_X'], 'fraction', CODE,
     f"Splice sets 0.921 to biogas + 0.029 to cells (log line {G['R601_LOG']}); BioSTEAM 2.44.3 anaerobic_digestion_reactions() hard-codes "
     'the conversion at 0.91 (biosteam/wastewater/conventional.py:118) and uses the two numbers only to split the products.',
     f"Kubis 'AD table'!E9 (Revised Case). Fixing it raises model biogas further (already {mF('s67') / AS['BIOGAS']['F'] - 1:+.0%}).", ''),
    ('C02', 'A6', 'Energy', 'Digester feed cooled with no utility', HQ('ADCOOL')[0], 0., 'kW', CODE,
     f"s50 ({mF('s50'):,.0f} kg/h) enters R601 at {mT('s50'):.1f} C and leaves at {mT('s51'):.1f} C; R601 has no heat utility. Kubis "
     f"charges ADCOOL {HQ('ADCOOL')[0]:,.0f} kW and biogas cooling {HQ('QBIOGAS')[0]:,.0f} kW.",
     'Uncharged cooling-water duty, cooling-tower power and capital.', ''),
    ('C03', 'A7', 'Mass', 'Boiler creates combustion O2 (no air inlet)', 0., MCLOSE['A7'], 'kg/h closure', CODE,
     'BioSTEAM BoilerTurbogenerator has no air inlet (6 inlets); the combustion O2 appears inside the CO2 and water of its emissions, '
     'which carry no N2 or O2. Area 7 closure '
     f"(Kubis {KCLOSE['A7']:+.2f} kg/h).",
     'Mass is not conserved at plant level; no cost effect.', ''),
    ('C04', 'A5', 'Mass', 'Pellet dryer burner creates combustion O2', 0., MCLOSE['A5'], 'kg/h closure', CODE,
     'D_PLT1 burns natural gas but does not take the combustion O2 from the dryer air. Area 5 closure.', 'Mass not conserved.', ''),
    ('C05', 'A8', 'Mass / carbon', 'Process-water center deletes the organics in the rectifier bottoms', 0., -PWC_ORG, 'kg/h',
     CODE, f"s68 carries {PWC_ORG:,.1f} kg/h of non-water ({mC('s68'):,.1f} kg C/h); the PWC outputs pure water. Kubis returns them "
           'with the digester effluent (Area 6).', 'Carbon leaves the model without a sink.', ''),
    ('C06', 'A8 / MESP', 'Cost', 'Water bought twice (RO water = cooling-tower + boiler make-up again)', 0., RO_COST + BOIL_MU_COST, 'USD/yr',
     CODE, f"RO water {RO_COST:,.0f} USD/yr double counts the make-up already in s71; the boiler make-up is also priced directly "
           f"({BOIL_MU_COST:,.0f} USD/yr). Run-record splice_accounting WARN.", 'Small cost effect; clean bookkeeping.', F('F09')),
    ('C07', 'A3', 'Mass / carbon', 'Fermentation CO2 per kg ethanol below the stoichiometric floor', STOICH, FERM_CO2, 'kg/kg', CODE,
     f"Model CO2/ethanol {FERM_CO2:.3f}; ethanol fermentation alone gives {STOICH:.3f} (44.0095/46.06844). Kubis "
     f"{AS['BROTH']['comp']['CO2'] / AS['BROTH']['comp']['ETHANOL']:.3f}. To check: R337 reaction stoichiometry.", 'Carbon and CO2 balance.', ''),
    ('C08', 'A3', 'Mass', 'CBP reactor creates O2', 0., R337_O2, 'kg/h', CODE,
     f"R337 outlets carry {R337_O2:,.1f} kg/h O2 that no inlet supplies; Area 3 closure {MCLOSE['A3']:+,.1f} kg/h. To check: R337 reactions.",
     'Mass not conserved.', ''),
    ('C09', 'A7', 'Mass / provenance', 'Turbine burns a separate fuel feed, not the biogas split', K_TURB_FRAC, FUEL_FRAC, 'fraction of digester CH4',
     PROV, f"T6_BiogasTurbine_cleaned_fuel ({mF('T6_BiogasTurbine_cleaned_fuel'):,.0f} kg/h) carries {FUEL_FRAC:.2%} of the digester CH4; the "
           f"real split BiogasSplit_to_turbine ({mF('BiogasSplit_to_turbine'):,.0f} kg/h, {SPLIT_FRAC:.0%} of the biogas) has no sink. Kubis "
           f"sends {K_TURB_FRAC:.1%} of his digester CH4 (SURPLUS). Source of the fuel feed composition not found.", 'Turbine power and fuel balance.', F('F10')),
    ('C10', 'A4', 'Energy', 'Molecular sieve steam', HQ('QMS')[0], SIEVE, 'kW', OPEN,
     f"{SIEVE / HQ('QMS')[0]:.0f}x Kubis. Model is utility side, Kubis process side; that does not explain the gap. To check: BioSTEAM "
     'MolecularSieve duty on a vapor feed.', 'Drives the boiler duty (C12) and the natural-gas purchase.', F('F07')),
    ('C11', 'A4', 'Energy', 'Rectifier reboiler', HQ('QREB2')[0], RECT, 'kW', OPEN,
     f"{RECT / HQ('QREB2')[0]:.1f}x Kubis (model utility side). Rectifier feed state and reflux differ.", 'Boiler duty.', F('F07')),
    ('C12', 'A7', 'Energy', 'Boiler steam duty and natural-gas purchase', G['kb']['boiler'][0], DR['BT']['Boiler steam duty (cost basis)'], 'kW',
     OPEN + ' (follows C10, C11)', f"Model burns {mF('natural_gas'):,.0f} kg/h natural gas in the boiler; Kubis S2 none. Without the dryer "
                                  f"superheat Kubis is {G['kb']['boiler'][0] - G['kb']['boil2'][0]:,.0f} kW.",
     'Natural-gas cost and boiler capital.', F('F07') + '; ' + F('F11')),
    ('C13', 'A3 / A5', 'Mass', 'More structural carbohydrate solubilized, so fewer pellets', K_SOL, M_SOL, 'fraction', PROV,
     f"Solubilized: Kubis {K_SOL:.1%} (his Table A.2: 88%), model {M_SOL:.1%}. Pellets {mF('PLT_pellet_bagged'):,.0f} vs "
     f"{AS['PELLETS']['F']:,.0f} kg/h ({mF('PLT_pellet_bagged') / AS['PELLETS']['F'] - 1:+.1%}). Source of the model value: to check against "
     'the CBP reaction set.', f"Pellet revenue step in the MESP bridge {BR['Pellet revenue'][3]:+.4f} USD/gal.", F('F06')),
    ('C14', 'A5', 'Mass', 'Pellet water basis and dryer solids loss', AS['PELLETS']['comp']['H2O'], mc('PLT_pellet_bagged', 'Water'), 'kg/h water',
     PROV, f"No reference found for the dryer loss: 5% of the dryer solids leave with the exhaust air (pellet_train.py _DRYER_SPLIT; {DRYER_LOSS:,.0f} kg/h); the model sets pellet water to Kubis's "
           'liquid fraction (water + solubles).', 'Pellet mass and revenue.', F('F06')),
    ('C15', 'A2 / A8', 'Mass / structure', 'Plant fresh water', AS['MAKEUP']['F'], G['M_FRESH'], 'kg/h', SCI,
     f"Model buys slurry water fresh ({mF('water_for_solids_loading'):,.0f} kg/h) plus PWC make-up; Kubis recycles his digester effluent "
     f"through the water header and buys only MAKEUP. {G['M_FRESH'] / AS['MAKEUP']['F']:.1f}x Kubis.", 'Water cost (C06) and discharge volume.',
     F('F09')),
    ('C16', 'A6', 'Structure', 'Treated water discharged (model) vs recycled (Kubis)', AS['RECWAT']['F'], mF('AD_wastewater_discharge'), 'kg/h',
     SCI, 'Kubis RECWAT (effluent + rectifier bottoms) returns to the water header; the model discharges AD_wastewater_discharge.',
     'Explains C15.', ''),
    ('C17', 'A2 / A3', 'Structure / energy', 'Pasteurization: direct steam (Kubis) vs indirect (model); no slurry heat recovery in the model',
     HQ('STR43')[0], 0., 'kW recovered', SCI, f"Kubis injects {AS['STR87']['F']:,.0f} kg/h steam, cools the slurry to 55 C and recovers "
                                              f"{HQ('STR43')[0]:,.0f} kW into the slurry water (PREWARM1). The model heats with "
                                              f"{mF('T6_LiveSteamRec_compressed_steam'):,.0f} kg/h MVR steam and sends 105 C slurry to R337.",
     'Cooling-water duty and slurry water content.', ''),
    ('C18', 'A3', 'Energy / parameter', 'Fermentation temperature', AS['BROTH']['T'], mT('s74'), 'C', BASIS,
     'Model 60 C (cbp_reactor.py:129, parameters.py:149, Balch et al. 2017); Kubis App. A Table A.2: 55 C.', 'Cooling duty.', F('F22')),
    ('C19', 'A4', 'Structure', 'No CO2 flash before the beer column; scrubber water', AS['WATER2']['F'], mF('stripping_water'), 'kg/h scrubber water',
     SCI, f"Kubis FL2/HX8/FL3 flash the beer and scrubs with {AS['WATER2']['F'] / mF('stripping_water'):.2f}x the model's water; that water "
          'ends up in his beer and stillage.', f"Stillage: model {mF('s48'):,.0f} vs Kubis {AS['122']['F']:,.0f} kg/h.", ''),
    ('C20', 'A5', 'Structure / energy', 'Pellet dryer: natural-gas air dryer (model) vs superheated-steam loop (Kubis)', 0.,
     mF('PLT_dryer_natural_gas'), 'kg/h natural gas', SCI, 'Kubis heats his dryer steam in the boiler system (B13, STR30); the model buys fuel.',
     'Natural-gas cost.', F('F12')),
    ('C21', 'A6', 'Energy', 'Digestion / wastewater power', WK('WCENT', 'WCENTPMP', 'WCENT1', 'WCENT2', 'WCENT3', 'WCENT4', 'WCENT5', 'WS611'),
     m_area_power('A6'), 'kW', OPEN, "Model keeps BioSTEAM's power for the full NREL wastewater system (WWTC), not re-derived for digestion only.",
     'Largest single electricity gap.', F('F08')),
    ('C22', 'A4', 'Energy', 'Pressure-filter power', WK('WFP1', 'WFP2', 'WFPCNVY', 'WFPSCREW', 'WFILT1', 'WFILT2', 'WFILT3'), power('S401'), 'kW',
     OPEN, 'BioSTEAM pressure-filter correlation vs Kubis compressors, conveyors and pumps.', 'Electricity.', ''),
    ('C23', 'A3', 'Energy', 'Fermenter agitation power', WK('WCBP'), power('R337') - DR['R337']['Disc mill power'], 'kW', OPEN,
     'Kubis gives no basis; the model uses BioSTEAM agitator and pump correlations.', 'Electricity.', ''),
    ('C24', 'A2', 'Provenance', 'MVR compressor driver efficiency', None, DR['T6_LiveSteamRec_Compressor']['Driver efficiency'], '-', PROV,
     "BioSTEAM default electric-motor efficiency (compressor.py:94,107), from a table labelled 'Heuristic efficiencies at 1,000 hp' "
     '(compressor.py:54) with no reference; Seider et al. 2017 is cited in that file for costs only.',
     f"MVR power {power('T6_LiveSteamRec_Compressor'):,.0f} vs Kubis {WK('MVR'):,.0f} kW.", F('F20')),
    ('C25', 'A7', 'Energy', 'Turbine net power', K_GEN, M_GEN, 'kW', OPEN + ' (follows C09 and C26)',
     f"On the model's efficiency convention Kubis would be {G['k_net_model_basis']:,.0f} kW. Model CH4 to the turbine "
     f"{mc('T6_BiogasTurbine_cleaned_fuel', 'CH4'):,.0f} vs {AS['SURPLUS']['comp']['CH4']:,.0f} kg/h.", 'Power credit.', F('F10') + '; ' + F('F17')),
    ('C26', 'A6', 'Mass', 'Biogas', AS['BIOGAS']['F'], mF('s67'), 'kg/h', SCI,
     "The model digests organics that Kubis's BOD basis leaves out (mass/energy workbook S52), at 91% conversion (C01).",
     'Turbine fuel and boiler fuel.', ''),
    ('C27', 'A6', 'Mass / not modelled', 'Digester urea (UREA2)', AS['UREA2']['F'], None, 'kg/h', BASIS, 'Not modelled.', 'Small cost.', F('F19')),
    ('C28', 'A2 / A3', 'Carbon (Kubis)', "Kubis carbon bookkeeping does not close by area", K_C_AREA['A2'], None, 'kg C/h (A2, out - in)', KUB,
     f"A2 {K_C_AREA['A2']:+,.0f} kg C/h: B2 converts PROTEIN into CPROTEIN + NITRO-01 ({kC('104B') - kC('STR4'):,.0f} kg C/h lost), and his "
     f"carbon-fraction table gives CPROTEIN less carbon and NITRO-01 none. A3 {K_C_AREA['A3']:+,.0f} kg C/h (fermentation products on his "
     'fractions). His Aspen mass balance closes; only the carbon fractions disagree.', 'Bookkeeping artifact in his carbon balance.', ''),
    ('C29', 'A6', 'Energy (Kubis)', 'Aspen WTOTAL omits WCENTPMP', WK('WCENTPMP'), None, 'kW', KUB,
     'The sum of the other 32 work streams in the Aspen export equals its WTOTAL. His TEA does include it (Elec.!AD15 = WCENT + WCENTPMP).',
     f"Only the Aspen export total is {WK('WCENTPMP'):,.0f} kW low; this workbook adds it back.", ''),
    ('C30', 'A8', 'Mass (Kubis)', "Kubis's recycle tear drops the non-water in RECWAT", AS['RECWAT']['F'] - AS['RECYCLE']['F'], None, 'kg/h', KUB,
     f"RECYCLE (feed) is a water-only copy of RECWAT (product). The STEAM tear also carries {AS['STR28']['F'] - AS['STEAM']['F']:,.0f} kg/h "
     'less than STR28.', 'Dissolved matter leaves his loop.', ''),
    ('C31', 'All', 'Basis', 'Aspen heat in IT calories; Aspen work-stream basis unverified', 1163.0, None, 'kW per MMkcal/h', BASIS,
     'Checked: the turbine expander enthalpy change converts exactly to WGEN at 1,163.0. Whether non-turbine work streams are shaft or '
     'electric power is not stated in the export.', 'Small power gaps carry this caveat.', ''),
    ('C32', 'MESP', 'Cost (Kubis)', "Kubis's DCF counts the loan interest twice", BR['Construction interest'][3], None, 'USD/gal', KUB,
     "DCFROI S2 adds the whole life-of-loan interest at construction (B19) and charges the loan payments in years 1-10. Alone on Kubis inputs: "
     f"MESP {G['ALONE'][0][1]:.4f} vs {G['k_rep']:.4f}.", 'Changes the validation target.', F('F01')),
    ('C33', 'MESP', 'Cost', 'Other variable operating cost', G['KUBIS_X']['other_var'], G['MODEL_X']['other_var'], 'USD/yr',
     OPEN + ' (follows C06, C10-C12, C20, C21)',
     'Electricity import, natural gas (C12, C20) and water (C06, C15). By-item table on the MESP sheet of the area workbook.',
     f"MESP bridge step {BR['Other variable operating cost'][3]:+.4f} USD/gal (largest input step).", ''),
    ('C34', 'MESP', 'Cost', 'Fixed capital', G['KUBIS_X']['FCI'], G['MODEL_X']['FCI'], 'USD', SCI,
     f"Biological conversion {CAP['Biological conversion (incl. pasteurization)']:+.0%} (disc-mill capital basis C35); digestion "
     f"{CAP['Anaerobic digestion']:+.0%} and product recovery {CAP['Product recovery (incl. scrubber and pressure filter)']:+.0%}.",
     f"MESP bridge step {BR['Fixed capital (and working capital)'][3]:+.4f} USD/gal.", ''),
    ('C35', 'A3', 'Cost / basis', 'Disc-mill capital scaling basis', None, None, 'USD', BASIS,
     'Model scales on the diluted slurry; Kubis on the wet feed. Earlier finding evidence: ' + str(FID['F03']['evidence']),
     'Capital.', F('F03')),
    ('C36', 'A6', 'Cost / basis', 'Digester capital scale reference', None, None, 'USD', CODE,
     'Earlier finding evidence: ' + str(FID['F16']['evidence']), 'Capital.', F('F16')),
    ('C37', 'A6', 'Cost / not modelled', 'Desulfurizer in Kubis digestion capital', None, None, 'USD', BASIS,
     'Earlier finding evidence: ' + str(FID['F13']['evidence']), 'Capital.', F('F13')),
    ('C38', 'MESP', 'Cost / not modelled', 'Land', G['KUBIS_X']['land'], 0., 'USD', BASIS, 'Kubis TCI!F45.',
     f"MESP bridge step {BR['Land'][3]:+.4f} USD/gal.", F('F18')),
    ('C39', 'A1', 'Cost / convention', 'Feed-handling power charged in the model', 0., power('U101'), 'kW', BASIS,
     f"Kubis's TEA leaves feed handling out of his electricity total (Elec.!X42 = X41 - WFEED) and capital (TCI!F23); his Aspen export "
     f"does include WFEED {WK('WFEED'):,.0f} kW, so the A1 row shows MATCH.", 'Electricity.', F('F15')),
    ('C40', 'MESP', 'Cost / convention', 'ISBL scope: turbine package, T703 and CIP inside the model ISBL', None, None, '-', BASIS,
     'Earlier finding evidence: ' + str(FID['F23']['evidence']), 'Maintenance and add-ons.', F('F23')),
    ('C41', 'MESP', 'Cost', 'Steam/power plant depreciation (MACRS20) set but not applied', None, None, '-', CODE,
     f"The run record sets depreciation = {d['tea']['inputs']['depreciation']} and steam_power_depreciation = "
     f"{d['tea']['inputs']['steam_power_depreciation']}, but a replica that depreciates all depreciable capital with MACRS7 reproduces the "
     f"run MESP to {abs(G['m_rep'] - d['kpis']['MESP_USD_per_gal']):.1e} USD/gal. The MACRS20 setting does not reach the cash flows. "
     'Cause to confirm in the model TEA class.',
     f"MESP effect small: the boiler ({U['BT']['installed_cost_USD']:,.0f} USD installed) is "
     f"{U['BT']['installed_cost_USD'] / G['MODEL_X']['DC']:.1%} of the depreciable capital.", F('F24')),
    ('C43', 'All', 'Carbon', 'Plant carbon balance', K_C_OUT - K_C_IN, M_C_OUT - M_C_IN, 'kg C/h (out - in)',
     'Mixed: A8 is C05 (code); A6 is a BioSTEAM limitation; A3 to check (C07)',
     f"Carbon out/in: Kubis {K_C_OUT / K_C_IN:.4f}, model {M_C_OUT / M_C_IN:.4f}. Model by area: "
     + ', '.join(f"{a} {v:+,.0f}" for a, v in M_C_AREA.items() if abs(v) >= 1) + ' kg C/h. A6: all in R601, whose BioSTEAM digestion '
     'reaction is written on a mass basis (biosteam/wastewater/conventional.py:116-118) and does not conserve carbon. Model carbon uses the '
     'chemical formulas copied into the area script from chemicals_new.py (that file was not checked here).',
     'Carbon is the basis of the LCA.', ''),
    ('C44', 'A4', 'Energy', 'Molecular sieve recycle-loop cooling', HQ('QMS1')[0], duty('U401', 'cooling_water', -1), 'kW', OPEN,
     f"Kubis QMS1 vs model U401 cooling water ({duty('U401', 'cooling_water', -1) / HQ('QMS1')[0]:.0%} of Kubis). Not explained yet.",
     'Cooling duty.', ''),
    ('C45', 'A4', 'Energy', 'Beer, stillage and sieve pumps', WK('WBEER1', 'WBEER2', 'WSTILL', 'WMOLSV'),
     power('P401', 'P402', 'P403', 'T302', 'T6_LiveStripper', 'T6_LiveRectification', 'U401'), 'kW', OPEN,
     'Model includes the stripper and rectifier internals and the beer tank; Kubis lists four pumps.', 'Electricity (small).', ''),
    ('C46', 'A9', 'Energy', 'Storage power', WK('WSTOR'), m_area_power('A9'), 'kW', OPEN,
     'Model storage area includes CSL/urea storage, product tanks and the fire-water tank.', 'Electricity (small).', ''),
    ('C47', 'A6', 'Mass', 'Digester sludge to pellets', AS['623']['F'], mF('sludge'), 'kg/h', OPEN,
     f"Model sludge {mF('sludge'):,.0f} vs Kubis {AS['623']['F']:,.0f} kg/h although the model digests more. Not explained yet.",
     'Pellet mass (C13).', ''),
    ('C42', 'A8', 'Energy', 'Cooling tower power', WK('WCOOL1', 'WCOOL2', 'WCOOL3'), power('CT'), 'kW', OPEN,
     f"Circulation {DR['CT']['Flow rate'] * MW_WATER:,.0f} vs {AS['COOL']['F']:,.0f} kg/h "
     f"({DR['CT']['Flow rate'] * MW_WATER / AS['COOL']['F'] - 1:+.1%}) and duty "
     f"{duty('CT', 'cooling_water', +1):,.0f} vs {HQ('QCOOL')[0]:,.0f} kW, yet power differs: BioSTEAM cooling-tower power vs Kubis "
     'WCOOL1-3. Not explained yet.', 'Electricity.', F('F14')),
]
_ids = [f[0] for f in FLAGS]
assert len(_ids) == len(set(_ids))
OPEN_F = {k for k, v in FID.items() if not str(v['status']).startswith('CLOSED')}
COVERED_F = {x.split(' ')[0] for f in FLAGS for x in f[10].split('; ') if x}
assert OPEN_F <= COVERED_F, OPEN_F - COVERED_F

# auto flags: every comparison row that is a gap over 10% or says "to check" / "not explained"
FLAG_OF_ROW = {   # (area, item) -> curated flag
    ('A6', 'Biogas'): 'C26', ('A6', 'Digester feed cooling'): 'C02', ('A6', 'Biogas cooling'): 'C02',
    ('A6', 'Digester, centrifuges and pumps'): 'C21', ('A4', 'Molecular sieve heating'): 'C10', ('A4', 'Rectifier reboiler'): 'C11',
    ('A4', 'Pressure filter'): 'C22', ('A3', 'Fermenter agitation (and model recirculation pumps)'): 'C23',
    ('A7', 'Boiler steam duty (Kubis S2 workbook)'): 'C12', ('A7', 'Boiler steam duty without the dryer superheat (Boil1 + Boil3)'): 'C12',
    ('A7', 'Turbine net electric power'): 'C25', ('A7', 'CH4 to the turbine (kg/h)'): 'C09', ('A7', 'Biogas to the turbine (kg/h)'): 'C09',
    ('A7', 'Biogas'): 'C26', ('A5', 'Fuel pellets'): 'C13', ('A5', 'Press cake'): 'C13', ('A4', 'Press cake (to pellets)'): 'C13',
    ('A8', 'Fresh make-up water'): 'C15', ('A2', 'Slurry water'): 'C15', ('A4', 'Scrubber water'): 'C19',
    ('A2', 'MVR steam compressor'): 'C24', ('A8', 'Cooling tower pumps and fans'): 'C42',
    ('A3', 'Fermentation + slurry cooling, gross process duty'): 'C17', ('A3', 'Fermentation + slurry cooling, cooling-water part'): 'C17',
    ('A4', 'Molecular sieve recycle loop cooling'): 'C44', ('A4', 'Beer, stillage and sieve pumps'): 'C45', ('A9', 'Storage pumps'): 'C46',
    ('A5', 'Digester sludge'): 'C47', ('A6', 'Sludge to pellets'): 'C47',
    ('A5', 'Drying medium (Kubis superheated steam; model air)'): 'C20',
    ('A5', 'Dryer exhaust (Kubis vapor back to the boiler loop; model exhaust air)'): 'C20', ('A5', 'Dryer heat input'): 'C20',
    ('A5', 'Water evaporated (kg/h)'): 'C14', ('A6', 'Treated water (Kubis recycled; model discharged)'): 'C16',
    ('A7', 'Turbine exhaust heat recovered (B23 / T6_TurbineExhaustHRX)'): 'C25', ('A7', 'Steam raised from the turbine exhaust (kg/h)'): 'C25',
    ('A8', 'Recycled water'): 'C16', ('A8', 'Cooling-tower make-up'): 'C42', ('A8', 'Cooling-tower blowdown'): 'C42',
    ('Plant', 'CTBLEED'): 'C42', ('Plant', 'Electricity used by the process (turbine compressors excluded)'): 'C21',
    ('Plant', 'Electricity generated (turbine net)'): 'C25', ('Plant', 'Net electricity import'): 'C33',
    ('Plant', 'Digester feed cooling (not in the cooling-water total)'): 'C02',
    ('Plant', 'Steam from the boiler (Kubis S2 workbook)'): 'C12', ('Plant', 'water_for_solids_loading'): 'C15',
    ('Plant', 'AD_wastewater_discharge'): 'C16', ('Plant', 'natural_gas'): 'C12', ('Plant', 'PLT_dryer_natural_gas'): 'C20',
    ('Plant', 'Purchased natural gas (LHV)'): 'C12', ('A3', A3_OWN): 'C17', ('A2', 'Pasteurization / feed pumps'): 'C31', ('A8', 'Water pumps'): 'C31',
}
# rows whose scopes differ although both values exist
NOT_COMPARABLE = {('A5', 'Dryer heat input'), ('A8', 'Cooling-tower evaporation (Kubis value includes the air)'), ('A5', 'Drying medium (Kubis superheated steam; model air)'),
                  ('A5', 'Dryer exhaust (Kubis vapor back to the boiler loop; model exhaust air)'),
                  ('A3', 'CSL (Kubis: water + lactic acid part)'), ('A9', 'CSL purchased (Kubis: CSL1 water + lactic acid part)'),
                  ('Plant', 'CSL1')}

# ---------------------------------------------------------------- collect rows
ROWS = []   # dicts for All fluxes / By area


def add_mass(area, role, item, k, m, why, cls=''):
    ROWS.append(dict(area=area, kind='Mass stream', dir=role, item=item, units='kg/h',
                     kref=(f"{k} ({AS[k]['src']} -> {AS[k]['snk']}), {AS[k]['T']:.1f} C" if k else None),
                     kval=(AS[k]['F'] if k else None), kw=(AS[k]['comp'].get('H2O', 0.) if k else None), kc=(kC(k) if k else None),
                     mref=(f'{m}, {mT(m):.1f} C' if m else None), mval=(mF(m) if m else None), mw=(mc(m, 'Water') if m else None),
                     mcarb=(mC(m) if m else None), why=why, cls=cls))


for k, m in PLANT_PAIRS_IN:
    add_mass('Plant', 'In', (k or m), k, m, PLANT_WHY.get(k or m, '') or PLANT_WHY.get(m or '', ''), 'Real feed')
for k, m in PLANT_PAIRS_OUT:
    add_mass('Plant', 'Out', (k or m), k, m, PLANT_WHY.get(k or m, '') or PLANT_WHY.get(m or '', ''), 'Real product')
for k, v in K_TEAR.items():
    add_mass('Plant', 'In', k, k, None, f'Aspen tear stream: copy of {v} (next rows).', 'Kubis tear (internal)')
    add_mass('Plant', 'Out', v, v, None, f'Aspen tear stream: returns as {k}.', 'Kubis tear (internal)')
for m, why in M_VIRTUAL.items():
    add_mass('Plant', 'In' if m in M_IN else 'Out', m, None, m, why,
             'Model connection defect (C09)' if m in M_DEFECT else 'Model utility bookkeeping (internal)')
for typ, item, kval, ksrc, mval, msrc, dirn, units, why in PLANT_E:
    ROWS.append(dict(area='Plant', kind=E_KIND[typ], dir=dirn, item=item, units=units, kref=ksrc, kval=kval, kw=None, kc=None,
                     mref=msrc, mval=mval, mw=None, mcarb=None, why=why, cls='Energy'))
ITEM_LABEL = {}
for A_ in AREAS:
    for k, m, role, item, why in A_['pairs']:
        add_mass(A_['code'], role, item, k, m, why)
    for typ, item, kval, ksrc, mval, msrc, why in A_['energy']:
        ROWS.append(dict(area=A_['code'], kind=E_KIND[typ], dir=DIRECTION[item], item=item, units=e_units(typ, item), kref=ksrc, kval=kval,
                         kw=None, kc=None, mref=msrc, mval=mval, mw=None, mcarb=None, why=why, cls='Energy'))
    if A_['code'] == 'A3':
        # the area's own cooling flux: Kubis cools the slurry in A2 (QSTRCOOL), so A3 carries only the fermentation heat QCBP;
        # the model cools slurry and broth together in R337. The same-basis comparison is the gross row (Subset).
        ROWS.append(dict(area='A3', kind='Heat duty', dir='Out', item=A3_OWN, units='kW', kref=HQ('QCBP')[1], kval=HQ('QCBP')[0],
                         kw=None, kc=None, mref=f'{M} R337 cooling_water', mval=duty('R337', 'cooling_water', -1), mw=None, mcarb=None,
                         why='Scopes differ, not comparable: the model R337 duty includes cooling the 105 C slurry, which Kubis does in A2 '
                             '(QSTRCOOL). Same-basis comparison: "Fermentation + slurry cooling, gross process duty".', cls='Energy'))
_keys = {(x['area'], x['item']) for x in ROWS}
assert set(FLAG_OF_ROW) <= _keys, set(FLAG_OF_ROW) - _keys
assert set(v for v in FLAG_OF_ROW.values() if v) <= set(_ids)
assert NOT_COMPARABLE <= _keys, NOT_COMPARABLE - _keys
for r in ROWS:
    r['status'] = status_py(r['kval'], r['mval'], r['why'])
    if (r['area'], r['item']) in NOT_COMPARABLE and r['status'] not in ('no Kubis counterpart', 'no model counterpart'):
        r['status'] = 'not comparable'
    r['flag'] = FLAG_OF_ROW.get((r['area'], r['item']), '')
AUTO = [r for r in ROWS if r['area'] != 'Plant' and (r['status'] in ('GAP >10%', 'Kubis 0') or 'to check' in (r['why'] or '').lower()
                                                     or 'not explained' in (r['why'] or '').lower())]
AUTO += [r for r in ROWS if r['area'] == 'Plant' and r['status'] in ('GAP >10%', 'Kubis 0')]
for i, r in enumerate(AUTO, 1):
    r['auto'] = f'R{i:02d}'
AREA_TITLE = {A_['code']: A_['title'] for A_ in AREAS}
AREA_TITLE['Plant'] = 'Whole plant (plant boundary)'

# ================================================================ workbook
wb = Workbook()
rm = wb.active
rm.title = 'Read me'


def header(ws, r, labels):
    for i, lab in enumerate(labels, 1):
        c = ws.cell(r, i, lab)
        c.font = BOLD
        c.fill = KAY if lab.startswith('Kay') else HEAD
        c.alignment = WRAP


def widths(ws, ws_):
    for i, w in enumerate(ws_, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def dfx(r, a, b):
    return f'=IF(AND(ISNUMBER({a}{r}),ISNUMBER({b}{r})),IF({a}{r}=0,"",({b}{r}-{a}{r})/{a}{r}),"")'


def stfx(r, col):
    return f'=IF({col}{r}="","",IF(ABS({col}{r})<=0.01,"MATCH",IF(ABS({col}{r})<=0.1,"WITHIN 10%","GAP >10%")))'


NUMF = '#,##0.0'
PCT = '+0.0%;-0.0%;0.0%'

# ---------------------------------------------------------------- All fluxes
ws = wb.create_sheet('All fluxes')
cols = ['#', 'Area', 'Kind', 'Direction', 'Class', 'Item', 'Units', 'Kubis source', 'Kubis value', 'Kubis water (kg/h)',
        'Kubis carbon (kg C/h)', 'Model source', 'Model value', 'Model water (kg/h)', 'Model carbon (kg C/h)', 'Δ (model vs Kubis)',
        'Status', 'Why they differ', 'Flag', 'Kay verdict', 'Kay note']
widths(ws, [5, 7, 14, 12, 18, 40, 9, 34, 13, 12, 12, 34, 13, 12, 12, 10, 16, 60, 8, 12, 24])
ws['A1'] = 'Every mass and energy flux, Kubis Scenario II vs model (plant boundary first, then every area boundary)'
ws['A1'].font = Font(bold=True, size=13)
header(ws, 3, cols)
ws.freeze_panes = 'G4'
r = 4
for i, x in enumerate(ROWS, 1):
    vals = [i, x['area'], x['kind'], x['dir'], x['cls'] or ('Area boundary' if x['kind'] == 'Mass stream' else 'Energy'), x['item'],
            x['units'], x['kref'], x['kval'], x['kw'], x['kc'], x['mref'], x['mval'], x['mw'], x['mcarb']]
    for c, v in enumerate(vals, 1):
        cell = ws.cell(r, c, v)
        if c in (9, 10, 11, 13, 14, 15) and isinstance(v, (int, float)):
            cell.number_format = NUMF
            cell.font = BLUE
        if c in (6, 8, 12):
            cell.alignment = WRAP
    ws.cell(r, 16, dfx(r, 'I', 'M')).number_format = PCT
    st = x['status']
    ws.cell(r, 17, stfx(r, 'P') if st in ('MATCH', 'WITHIN 10%', 'GAP >10%') else st)
    ws.cell(r, 18, x['why']).alignment = WRAP
    ws.cell(r, 19, x['flag'] or x.get('auto', ''))
    for c in (20, 21):
        ws.cell(r, c).fill = KAY
    r += 1
ws.auto_filter.ref = f'A3:{get_column_letter(len(cols))}{r - 1}'
ALL_LAST = r - 1

# ---------------------------------------------------------------- By area
wa = wb.create_sheet('By area')
widths(wa, [12, 44, 34, 13, 13, 34, 12, 12, 12, 12, 10, 16, 60, 8])
wa['A1'] = 'Area by area: every mass and energy influx and outflux, Kubis Scenario II vs model'
wa['A1'].font = Font(bold=True, size=13)
wa['A2'] = ('Energy subtotals add only the kW rows listed in each section; they are not a full energy balance (the model run record '
            'has no stream enthalpies). Rows that are a subset or an alternative basis of another row, temperatures and derived '
            'masses are listed under "Transfers, subsets and parameters" and kept out of the subtotals.')
wa['A2'].alignment = WRAP
wa.merge_cells('A2:M2')
wa.row_dimensions[2].height = 30
r = 4
AREA_ORDER = ['Plant'] + [A_['code'] for A_ in AREAS]
SUMMARY = []
for code in AREA_ORDER:
    rows = [x for x in ROWS if x['area'] == code]
    c = wa.cell(r, 1, f'{code}: {AREA_TITLE[code]}' if code != 'Plant' else AREA_TITLE[code])
    c.font = Font(bold=True, size=12)
    for cc in range(1, 15):
        wa.cell(r, cc).fill = SECT
    r += 1
    sec_rows = {}
    for sec, pred in (('Mass in', lambda x: x['kind'] == 'Mass stream' and x['dir'] == 'In'),
                      ('Mass out', lambda x: x['kind'] == 'Mass stream' and x['dir'] == 'Out'),
                      ('Energy in', lambda x: x['kind'] != 'Mass stream' and x['dir'] == 'In'),
                      ('Energy out', lambda x: x['kind'] != 'Mass stream' and x['dir'] == 'Out'),
                      ('Transfers, subsets and parameters',
                       lambda x: x['kind'] != 'Mass stream' and x['dir'] in ('Transfer', 'Parameter', 'Subset'))):
        sel = [x for x in rows if pred(x)]
        if not sel:
            continue
        mass = sec.startswith('Mass')
        wa.cell(r, 1, sec).font = BOLD
        header(wa, r, [sec, 'Item', 'Kubis source', 'Kubis', 'Model', 'Model source',
                       'Kubis water' if mass else 'Units', 'Model water' if mass else '', 'Kubis carbon' if mass else '',
                       'Model carbon' if mass else '', 'Δ', 'Status', 'Why they differ', 'Flag'])
        r += 1
        first = r
        for x in sel:
            wa.cell(r, 1, x['cls'] if code == 'Plant' and mass else x['kind'])
            wa.cell(r, 2, x['item']).alignment = WRAP
            wa.cell(r, 3, x['kref']).alignment = WRAP
            wa.cell(r, 4, x['kval'])
            wa.cell(r, 5, x['mval'])
            wa.cell(r, 6, x['mref']).alignment = WRAP
            if mass:
                for cc, v in ((7, x['kw']), (8, x['mw']), (9, x['kc']), (10, x['mcarb'])):
                    wa.cell(r, cc, v).number_format = NUMF
            else:
                wa.cell(r, 7, x['units'])
            for cc in (4, 5):
                if isinstance(wa.cell(r, cc).value, (int, float)):
                    wa.cell(r, cc).number_format = NUMF
                    wa.cell(r, cc).font = BLUE
            wa.cell(r, 11, dfx(r, 'D', 'E')).number_format = PCT
            wa.cell(r, 12, stfx(r, 'K') if x['status'] in ('MATCH', 'WITHIN 10%', 'GAP >10%') else x['status'])
            wa.cell(r, 13, x['why']).alignment = WRAP
            wa.cell(r, 14, x['flag'] or x.get('auto', ''))
            r += 1
        last = r - 1
        if mass:
            # totals over all rows of the section (plant: real, tear and bookkeeping rows), so the closure is complete
            wa.cell(r, 2, f'Total {sec.lower()} (all rows)').font = BOLD
            for cc in (4, 5, 7, 8, 9, 10):
                if cc in (4, 7, 9) and code in ('A1', 'A9'):
                    continue   # Kubis does not simulate these areas in Aspen
                L = get_column_letter(cc)
                wa.cell(r, cc, f'=SUM({L}{first}:{L}{last})').number_format = NUMF
            sec_rows[sec] = r
            r += 1
        elif sec in ('Energy in', 'Energy out'):
            wa.cell(r, 2, f'Subtotal {sec.lower()} (kW rows only)').font = BOLD
            for cc, L in ((4, 'D'), (5, 'E')):
                wa.cell(r, cc, f'=SUMIF(G{first}:G{last},"kW",{L}{first}:{L}{last})').number_format = NUMF
            r += 1
    if 'Mass in' in sec_rows and 'Mass out' in sec_rows:
        a, b = sec_rows['Mass in'], sec_rows['Mass out']
        wa.cell(r, 2, 'Closure (out - in): total, water, carbon').font = BOLD
        for cc in (4, 5, 7, 8, 9, 10):
            if cc in (4, 7, 9) and code in ('A1', 'A9'):
                continue
            L = get_column_letter(cc)
            wa.cell(r, cc, f'={L}{b}-{L}{a}').number_format = NUMF
        note = {'Plant': 'Equals the sum of the area closures. Kubis tear and model utility-bookkeeping rows are included so that the '
                         'closure is complete.',
                'A1': 'Feed handling is not simulated in Aspen.', 'A9': 'Storage is not simulated in Aspen.'}.get(code, '')
        wa.cell(r, 13, note).alignment = WRAP
        SUMMARY.append((code, a, b, r))
        r += 1
    r += 1

# ---------------------------------------------------------------- Flagged differences
wf = wb.create_sheet('Flagged differences')
widths(wf, [7, 10, 18, 40, 14, 14, 14, 10, 30, 70, 34, 22, 12, 24])
wf['A1'] = 'Every flagged difference worth examining (mass and energy related or not)'
wf['A1'].font = Font(bold=True, size=13)
wf['A2'] = ('Part A: noteworthy findings with a proposed triage, using your two categories (code not working as intended vs code working '
            'as intended with a different result) plus basis, provenance, open and Kubis-internal items. Part B: every comparison row on '
            'the All fluxes sheet that is a gap over 10%, has Kubis = 0, or is marked "to check" / "not explained", with the Part A '
            'finding it belongs to.')
wf['A2'].alignment = WRAP
wf.merge_cells('A2:N2')
wf.row_dimensions[2].height = 45
r = 4
wf.cell(r, 1, 'Part A: noteworthy findings').font = Font(bold=True, size=12)
r += 1
header(wf, r, ['ID', 'Area', 'Category', 'Finding', 'Kubis', 'Model', 'Units', 'Δ', 'Proposed triage', 'What it is / evidence',
               'Why it matters', 'Earlier finding (status)', 'Kay verdict', 'Kay note'])
wf.freeze_panes = wf.cell(r + 1, 5)
r += 1
TRIAGE_ORDER = [CODE, PROV, OPEN, SCI, BASIS, KUB]


def _rank(t):
    for i, p in enumerate(TRIAGE_ORDER):
        if t.startswith(p):
            return i
    return len(TRIAGE_ORDER)


for f in sorted(FLAGS, key=lambda f: (_rank(f[7]), f[0])):
    fid, area, cat, item, kv, mv, units, tri, what, why, earlier = f
    for c, v in enumerate([fid, area, cat, item, kv, mv, units], 1):
        cell = wf.cell(r, c, v)
        cell.alignment = WRAP
        if c in (5, 6) and isinstance(v, (int, float)):
            cell.number_format = '#,##0.000' if abs(v) < 10 else '#,##0'
    wf.cell(r, 8, dfx(r, 'E', 'F')).number_format = PCT
    for c, v in ((9, tri), (10, what), (11, why), (12, earlier)):
        wf.cell(r, c, v).alignment = WRAP
    for c in (13, 14):
        wf.cell(r, c).fill = KAY
    wf.row_dimensions[r].height = 60
    r += 1
r += 1
wf.cell(r, 1, 'Part B: every comparison row flagged on the All fluxes sheet').font = Font(bold=True, size=12)
r += 1
header(wf, r, ['Row ID', 'Area', 'Kind', 'Item', 'Kubis', 'Model', 'Units', 'Δ', 'Status', 'Why they differ', 'All fluxes row',
               'Part A finding', 'Kay verdict', 'Kay note'])
r += 1
idx_of = {id(x): i for i, x in enumerate(ROWS, 1)}
for x in AUTO:
    for c, v in enumerate([x['auto'], x['area'], x['kind'], x['item'], x['kval'], x['mval'], x['units']], 1):
        cell = wf.cell(r, c, v)
        cell.alignment = WRAP
        if c in (5, 6) and isinstance(v, (int, float)):
            cell.number_format = NUMF
    wf.cell(r, 8, dfx(r, 'E', 'F')).number_format = PCT
    wf.cell(r, 9, x['status'])
    wf.cell(r, 10, x['why']).alignment = WRAP
    wf.cell(r, 11, f"'All fluxes' row {idx_of[id(x)] + 3}")
    wf.cell(r, 12, x['flag'] or 'none: see Why')
    for c in (13, 14):
        wf.cell(r, c).fill = KAY
    r += 1

# ---------------------------------------------------------------- Read me
lines = [
    ('Title', 'Kubis & Lynd 2023 (Scenario II) vs the 2019 ethanol validation model: every mass and energy flux, area by area, '
              'and every flagged difference'),
    ('Prepared', '2026-11-19 for Kay Glass.'),
    ('Sheets', 'All fluxes: one filterable list (plant boundary, then every area). By area: the same rows grouped by area with '
               'totals and closures. Flagged differences: Part A noteworthy findings with proposed triage; Part B every row that '
               'is a gap over 10%, has Kubis = 0, or is marked to check.'),
    ('Sources', 'Kubis: Aspen Scenario II stream summary (Material, Heat, Work), TEA_Mastersheet_6.22.23.xlsx, TEA_Economics_6.22.23.xlsm '
                '(Scenario 2 cells). Model: run record 2026-11-09 14:53 (MESP 1.3727 USD/gal) and its build log. Area definitions, '
                'stream pairs and energy rows are produced by compare_kubis_areas_2026_11_18.py, which this script runs unchanged.'),
    ('Areas', 'Plant = whole-plant boundary. A1 Feedstock handling | A2 "Pretreatment" (slurry and pasteurization) | A3 Biological '
              'conversion | A4 Product recovery | A5 Pellets | A6 Anaerobic digestion | A7 Steam and power | A8 Cooling, water and air '
              '| A9 Storage.'),
    ('Mass rows', 'Every stream crossing each boundary, found from the flowsheet connections (the area script asserts each list is '
                  'complete). An internal stream appears twice: out of one area and into the next. Plant rows are classed as real '
                  'feeds/products, Kubis Aspen tear streams, or model utility bookkeeping (process water supplied by the PWC, RO water, '
                  'diagnostic pass-throughs), and the two turbine-fuel streams are classed as a model connection defect (C09).'),
    ('Energy rows', 'Direction: ' + '; '.join(f'{k} = {v}' for k, v in DIR_TEXT.items()) + '.'),
    ('Power basis', 'Model power is electricity (BioSTEAM pump efficiency includes the motor; compressors divide shaft work by the driver '
                    'efficiency). Whether each Aspen work stream is shaft or electric power is not stated in the export (unverified); for '
                    'the turbine, WREQ is compressor fluid work / 0.99 and WNET is generator output minus WREQ.'),
    ('Status', 'MATCH within 1%, WITHIN 10%, GAP over 10%; "Kubis 0" where Kubis has none; "not comparable" where the scopes differ; "no Kubis/model counterpart" '
               'where only one model has the item. Kay columns for your verdict.'),
    ('Triage', 'Proposed only: "Code not working as intended" (a step does not do what it should) vs "Code working as intended, '
               'different result (science)"; also Basis / convention difference, Missing provenance, Not explained yet, and '
               'Kubis-internal. Your verdict decides.'),
    ('Units', 'kg/h, kW (Aspen MMkcal/h x 1,163.0), C, kg C/h. Kubis carbon from his carbon-fraction sheet; model carbon from the '
              'chemical formulas.'),
    ('Plant closure', f"Kubis {_k_all:+,.1f} kg/h; model {_m_all:+,.1f} kg/h (= sum of the area closures; mostly combustion O2 that the "
                      f"model boiler and dryer create, flags C03/C04). Carbon out/in: Kubis {K_C_OUT / K_C_IN:.4f}, model "
                      f"{M_C_OUT / M_C_IN:.4f}."),
]
rm.column_dimensions['A'].width = 18
rm.column_dimensions['B'].width = 130
for i, (a, b) in enumerate(lines, 1):
    rm.cell(i, 1, a).font = BOLD
    rm.cell(i, 2, b).alignment = WRAP

wb.save(OUT)
print('wrote', OUT)
print(f'rows {len(ROWS)} (plant {sum(1 for x in ROWS if x["area"] == "Plant")}); flags {len(FLAGS)}; auto-flagged rows {len(AUTO)}')
print(f'plant closure Kubis {_k_all:+.2f}, model {_m_all:+.2f}; carbon out/in Kubis {K_C_OUT / K_C_IN:.4f}, model {M_C_OUT / M_C_IN:.4f}')
