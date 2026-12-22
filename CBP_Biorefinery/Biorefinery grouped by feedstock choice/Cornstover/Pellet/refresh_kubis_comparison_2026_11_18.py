#!/usr/bin/env python3
"""
refresh_kubis_comparison_2026_11_18.py
======================================
Second refresh of the Kubis Scenario II vs model comparison workbook.

1. Refreshes the MODEL side of Kubis_vs_Model_Comparison_2026-10-27.xlsx to the
   2026-11-09 2019 ethanol build (beer-stripper energy-balance fix + turbine
   exhaust heat recovery; MESP 1.3727 USD/gal). Kubis values, Kubis cell
   references, formulas and Kay's columns are left untouched. The previous
   model value (2026-10-20 13:43 run) is kept in the column to the right, with
   a 'Change vs previous' flag, exactly as refresh_kubis_comparison_2026_10_27.py did.
2. Adds six sheets with no costs: 'Section I-O', 'Composition', 'Carbon balance',
   'Energy balance', 'Water balance' and 'Boundary streams', and writes them (with
   their own Read me) as a separate mass and energy balance workbook. Kubis values are read live from his workbooks (cell
   references written next to each value); model values are computed from the
   run record.

Reporting only: no model code is changed.

Model basis
  RR   Output/corn_stover_kubis_2019_wwt_fork/baseline_record_ethanol_2019_wwt_splice.json
       (ethanol_only_mesp_cornstover_kubis_wwt_fork.py, recorded 2026-11-09 14:53 local)
  LOG  Pellet/logs/ua_2019_ethanol_2026-11-09.log (same build: tea.TCI and tea.VOC match the record)
  INV  Output/UA_2026-10-21/unit_inventory/unit_inventory_2019_ethanol.json (2026-10-26). Used
       ONLY for the disc-mill share of R337 and the U_PLT3 installation factor; the script
       asserts that R337 and U_PLT3 installed costs are unchanged in the 2026-11-09 record.
Kubis basis
  KMS  TEA_Mastersheet_6.22.23.xlsx (column E = Scenario 2 on 'Mastersheet')
  KEC  TEA_Economics_6.22.23.xlsm

Carbon content of model chemicals: element counts from the formulas in
Cellulosic_Ethanol_BioSTEAM/chemicals_new.py (create_cellulosic_ethanol_chemicals;
copied chemicals take their source's formula). Ash is biorefineries.cane
create_new_chemical('Ash', MW=1.) with no formula, so it carries no carbon.
Atomic weights: IUPAC abridged standard atomic weights (C 12.011, H 1.008,
N 14.007, O 15.999, S 32.06).

Usage
  python -u refresh_kubis_comparison_2026_11_18.py SRC RR LOG INV KMS KEC OUT OUT_ME
  OUT     refreshed full comparison workbook (TEA sheets + the new balance sheets)
  OUT_ME  mass and energy balance workbook only (no costs), for Dr. Shi
"""
import json
import re
import sys
from collections import defaultdict
from copy import copy

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

SRC, RR, LOG, INV, KMS, KEC, OUT, OUT_ME = sys.argv[1:9]
RUN = 'run record 2026-11-09 14:53'
NEW = 'Model, current build (2026-11-09 14:53 run)'
PREV = 'Model, previous (2026-10-20 13:43 run)'
REFRESH_FILL = PatternFill('solid', fgColor='E2EFDA')   # light green = refreshed this pass
NEW_SHEET_FILL = PatternFill('solid', fgColor='DDEBF7')  # light blue = header of the new sheets
KAY_FILL = PatternFill('solid', fgColor='FFF2CC')        # yellow = Kay's columns
BLUE = Font(color='0000FF')                               # value read from a source
BOLD = Font(bold=True)

d = json.load(open(RR))
assert d['meta']['recorded_at_local'].startswith('2026-11-09T14:53'), d['meta']['recorded_at_local']
log_lines = open(LOG).read().splitlines()
log = '\n'.join(log_lines)
HOURS = d['tea']['operating_hours_per_year']
# Disc-mill specific energy. HISTORY: hard-coded 0.5 until 2026-12-18; then imported
# live from cbp_reactor, which (a) silently became nan because the import failed from
# Pellet/ and (b) was wrong in principle -- this script compares a RECORDED run against
# Kubis, so taking the specific energy from today's source while taking the power from
# a month-old run record mixes two epochs and can report agreement that neither state
# had. FIXED 2026-12-21: everything about the mill is now derived from the run record
# itself, below, after DR is built. Nothing here is imported from the model.
assert HOURS == 8410.0
S, SI = {}, {}
for s in d['streams']:
    SI[s['index']] = s
    if s['ID']:
        assert s['ID'] not in S, s['ID']
        S[s['ID']] = s
COMP = {}       # stream ID -> chemical -> kg/h
COMPI = {}      # stream index -> chemical -> kg/h (some streams have no ID)
for c in d['stream_components']:
    COMP.setdefault(c['stream'], {})[c['chemical']] = c['mass_kg_per_hr']
    COMPI.setdefault(c['stream_index'], {})[c['chemical']] = c['mass_kg_per_hr']
U = {u['ID']: u for u in d['units']}
DR = {}
for x in d['unit_design_results']:
    DR.setdefault(x['unit'], {})[x['item']] = x['value']
# CHANGED 2026-12-21: the Kubis cotreatment-electricity line reconciles only if BOTH
# the specific energy AND the mass basis match theirs (0.5 MJ/kg applied to the CISOLID
# flow). Since 2026-12-21 the model applies it to dry biomass, so 0.5 MJ/kg alone no
# longer implies agreement -- compare the kW instead of the constant.
KUBIS_COTREATMENT_KW = 9789.35          # TEA_Mastersheet_6.22.23.xlsx, Elec.!AD22
_MILL_KW = DR['R337']['Disc mill power']
_MILL_MATCHES = abs(_MILL_KW - KUBIS_COTREATMENT_KW) <= 0.005 * KUBIS_COTREATMENT_KW
# Which mass basis the RECORDED run used, and the specific energy it implies. Both are
# read back out of the record so this file can never disagree with the run it reports.
if 'Disc mill dry solids' in DR['R337']:
    _MILL_BASIS, _MILL_BASIS_KG = 'dry biomass', DR['R337']['Disc mill dry solids']
else:
    _MILL_BASIS, _MILL_BASIS_KG = 'insoluble solids', DR['R337']['Disc mill insoluble solids']
_MILL_MJ_KG = round(_MILL_KW * 3.6 / _MILL_BASIS_KG, 6)
# The run record in the tree predates the 2026-12-21 basis change, so a refresh against
# it legitimately reports the OLD basis and a match. Re-record before citing the
# refreshed workbook as current -- see the recorded_at_local assert above.

R = d['tea']['results']
K = d['kpis']
ELEC = d['system_electricity']
PRICES = d['stream_utility_prices_USD_per_kg']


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


def duty_kW(uid, agent, sign):
    """Sum of one unit's heat-utility duties for one agent; sign +1 heating, -1 cooling (returns >= 0)."""
    return sum(abs(h['duty_kJ_per_hr']) for h in U[uid]['heat_utilities']
               if h['agent'] == agent and sign * h['duty_kJ_per_hr'] > 0) / 3600.


def log_line(text):
    """1-based line number of the single log line containing `text`."""
    hits = [i + 1 for i, line in enumerate(log_lines) if text in line]
    assert len(hits) == 1, (text, hits)
    return hits[0]


# ---------------------------------------------------------------- ties between record and log
assert abs(R['TCI'] - 301780196.0543587) < 1 and 'tea.TCI = 301,780,196' in log
assert 'tea.VOC = 75,799,810, tea.FOC(tea.FCI) = 11,302,885' in log
assert abs(R['VOC'] - 75799809.65) < 1 and abs(R['FOC'] - 11302885.28) < 1
L_COND = log_line('[pasteurization steam] T6_LiveRectification_condenser: condensing -109.8 GJ/hr, to steam 84.2, to cooling -25.6')
L_HX = log_line("'Heat recovery HX' capital (Kubis CAPEX!A157) on BT: 334,884 USD installed")
L_BT = log_line('boiler net steam duty 84,104 -> 46,048 kW; natural gas 4,670.7 -> 1,186.1 kg/hr')
L_STRIP = log_line('stripper reboiler: energy balance 36,854 kW (process side); supplied at efficiency 0.9 '
                   'by recovered steam 13,594 kW + utility steam 27,355 kW')
assert abs(duty_kW('T6_LiveRectification', 'cooling_water', -1) * 3.6 / 1000 - 25.6) < 0.05   # GJ/h, matches L_COND

# ---------------------------------------------------------------- derived quantities
DENS = K['MESP_USD_per_gal'] / S['ethanol_product']['price_USD_per_kg']   # kg/gal used by the TEA
assert abs(DENS - 2.98668849) < 1e-6, DENS
GAL = F('ethanol_product') * HOURS / DENS
DRY = F('corn_stover') - comp('corn_stover', 'Water')
DRY_TONS = DRY * HOURS / 907.18474
# 'CProtein' ADDED 2026-12-18: nitrogen-stripped protein from the growth reactions,
# ~520 kg/h in the pellets. Without it this comparison counts it as soluble and
# understates the pellet solids against Kubis (who carry CPROTEIN as a CISOLID too).
PEL_INSOL = ('Glucan', 'Xylan', 'Arabinan', 'Galactan', 'Mannan', 'Lignin', 'Acetate', 'Protein', 'CProtein', 'Ash', 'C_thermocellum', 'WWTsludge')
pel_insol = sum(comp('PLT_pellet_bagged', c) for c in PEL_INSOL)   # pellet insoluble solids (Kubis's 'dry' basis, LHVs!O7)
K_PEL, K_PEL_INSOL = 32300.413933104, 32300.413933104 * (1 - 0.117650521985904)   # Mastersheet!E75, E75 x (1 - E76); asserted below
MW = {'Water': 18.01528, 'CH4': 16.04246, 'CO2': 44.0095, 'Ethanol': 46.06844, 'AceticAcid': 60.05196,
      'Furfural': 96.08406, 'Glycerol': 92.09382, 'LacticAcid': 90.07794, 'SuccinicAcid': 118.08804}
assert all(c in MW for c, m in COMP['biogas'].items() if m > 0)
biogas_kmol = sum(m / MW[c] for c, m in COMP['biogas'].items() if m > 0)
OSBL = ('WWTC', 'CWP', 'CT', 'PWC', 'ADP', 'T701', 'T702', 'P701', 'P702', 'M701', 'FWT',
        'CSL_storage', 'Urea_storage', 'BT')    # P029: kubis_anaerobic_only_wwt_splice.py:517-521 (14 units)
ISBL = R['installed_equipment_cost'] - installed(*OSBL)
labor = d['tea']['inputs']['labor_cost']
assert labor == 3049885.86
ISBL_from_FOC = (R['FOC'] - labor * 1.9 - 0.007 * R['FCI']) / 0.03
assert abs(ISBL - ISBL_from_FOC) / ISBL < 1e-6, (ISBL, ISBL_from_FOC)   # P029 grouping reproduces the TEA's maintenance base
assert PRICES['Process water'] == PRICES['Reverse osmosis water']
pwc_water = (F('makeup_process_water') + F('makeup_RO_water')) * PRICES['Process water'] * HOURS
water_all = annual('water_for_solids_loading') + annual('makeup_water') + pwc_water
NG_PRICE = PRICES['Natural gas']
ELEC_PRICE = d['settings']['electricity_price_USD_per_kWh']
assert ELEC_PRICE == 0.0681
net_kW = ELEC['net_consumption_kWh_per_yr'] / HOURS
turb_comp = power('BiogasTurbine_AirComp', 'BiogasTurbine_FuelComp')
net_turbine = DR['BiogasTurbine_Expander']['Package net electric power']
ch4_turbine = comp('T6_BiogasTurbine_cleaned_fuel', 'CH4')
ch4_split = comp('BiogasSplit_to_turbine', 'CH4')
inv_I = {u['ID']: u for u in json.load(open(INV))['units']}
for uid in ('R337', 'U_PLT3'):   # the inventory is from the 2026-10-20 build; only use it where nothing changed
    assert abs(inv_I[uid]['installed_cost_USD'] - U[uid]['installed_cost_USD']) < 1e-6, uid
inv_dm = inv_I['R337']['installed_costs']['Disc mill']   # unit_inventory_2019_ethanol.json (2026-10-26)
assert abs(inv_dm - 18363362.535163205) < 1e-3
cap_charge_yr = R['sales'] - R['AOC']   # depreciation + income tax + ROI residual: the MESP build-up identity at NPV = 0
assert abs(R['NPV']) < 1.
HX = 334884.375   # turbine heat-recovery HX installed (2019$), booked inside BT (P157); log line L_HX
assert U['T6_TurbineExhaustHRX']['installed_cost_USD'] == 0 and U['T6_StripperRecoveredSteam']['installed_cost_USD'] == 0
q_rec = DR['T6_TurbineExhaustHRX']['Recovered heat']
cool_total_kW = sum(duty_kW(u, 'cooling_water', -1) for u in U if u != 'CT')
ct_kW = duty_kW('CT', 'cooling_water', +1)
assert abs(cool_total_kW - ct_kW) < 1e-6 * ct_kW, (cool_total_kW, ct_kW)
assert 'H201' not in U and 's12' not in S

# Results: ID -> (new value, model-source text, optional new note, optional hand status, optional triage)
RES = {
    'R001': (F('ethanol_product'), f'{RUN} ethanol_product'),
    'R002': (GAL / 1e6, f'{RUN} ethanol_product x 8410 / {DENS} kg/gal (MESP / ethanol price)'),
    'R003': (GAL / DRY_TONS, f'{RUN} gal/yr over dry short tons/yr of corn_stover'),
    'R004': (comp('s73', 'Ethanol') + comp('s74', 'Ethanol'), f'{RUN} Ethanol in s73 + s74'),
    'R005': (comp('vent', 'CO2'), f'{RUN} vent CO2'),
    'R006': (F('s33'), f'{RUN} s33'),
    'R007': (F('T6_live_rect_overhead'), f'{RUN} T6_live_rect_overhead'),
    'R008': (F('s39'), f'{RUN} s39 (U401 product)'),
    'R010': (F('PLT_pellet_bagged'), f'{RUN} PLT_pellet_bagged'),
    'R011': (pel_insol, f'{RUN} pellet insoluble solids (structural carbohydrates, lignin, acetate, protein, ash, cell mass, sludge)',
             'Kubis E75 x (1 - E76) is insoluble solids (his liquid fraction holds water + solubles); the model pellet also carries '
             f"{F('PLT_pellet_bagged') - comp('PLT_pellet_bagged', 'Water') - pel_insol:,.0f} kg/h solubles."),
    'R012': (F('s47'), f'{RUN} s47 (S401 retentate)'),
    'R020': (biogas_kmol * 22.414, f'{RUN} biogas components x 22.414 Nm3/kmol',
             f'Dry basis: {(biogas_kmol - comp("biogas", "Water") / MW["Water"]) * 22.414:,.0f} Nm3/h.'),
    'R021': (F('s50'), f'{RUN} s50 (WWTC -> R601)', 'See Carbon balance: R601 does not conserve carbon.'),
    'R022': (ch4_turbine, f'{RUN} T6_BiogasTurbine_cleaned_fuel CH4',
             f'See F10. The turbine burns a separate fuel feed carrying {ch4_turbine / ch4_split - 1:+.1%} CH4 vs the real '
             f'39% split (BiogasSplit_to_turbine, {ch4_split:,.0f} kg/h), which leaves the flowsheet unconnected.'),
    'R023': (F('natural_gas'), f'{RUN} natural_gas', 'Was 4,671 kg/h before the 2026-11-09 stripper fix and exhaust heat recovery.'),
    'R024': (F('PLT_dryer_natural_gas'), f'{RUN} PLT_dryer_natural_gas'),
    'R030': (F('BiogasTurbine_combustion_air') / 3600., f'{RUN} BiogasTurbine_combustion_air / 3600'),
    'R031': (S['BiogasTurbine_flue_gas']['T_K'], f'{RUN} BiogasTurbine_flue_gas T'),
    'R032': (S['BiogasTurbine_exhaust']['T_K'], f'{RUN} BiogasTurbine_exhaust T'),
    'R033': (F('BiogasTurbine_exhaust') / 3600., f'{RUN} BiogasTurbine_exhaust / 3600'),
    'R034': (net_turbine, f"{RUN} BiogasTurbine_Expander 'Package net electric power'"),
    'R035': (net_turbine * 3.6 / (ch4_turbine * 50.), f'{RUN} net kW x 3.6 / (CH4 kg/h x 50 MJ/kg)'),
    'R036': (comp('BiogasTurbine_exhaust', 'CO2'), f'{RUN} BiogasTurbine_exhaust CO2'),
    'R040': (DR['BT']['Boiler steam duty (cost basis)'], f"{RUN} BT 'Boiler steam duty (cost basis)'",
             f'Was 84,104 kW before the 2026-11-09 stripper fix and exhaust heat recovery (log line {L_BT}).'),
    'R041': (duty_kW('T6_LiveStripper', 'low_pressure_steam', +1), f'{RUN} T6_LiveStripper low_pressure_steam duty / 3600',
             f'Utility steam only. The reboiler also gets {q_rec:,.0f} kW recovered from the turbine exhaust '
             f'(T6_TurbineExhaustHRX); 36,854 kW process side at efficiency 0.9 (log line {L_STRIP}).'),
    'R042': (duty_kW('T6_LiveRectification', 'low_pressure_steam', +1), f'{RUN} T6_LiveRectification low_pressure_steam duty / 3600'),
    'R043': (duty_kW('U401', 'low_pressure_steam', +1), f'{RUN} U401 low_pressure_steam duty / 3600'),
    'R045': (109.8, f'ua_2019_ethanol_2026-11-09.log line {L_COND} (84.2 GJ/h to steam, 25.6 to cooling water)',
             'Post-fix rectifier condenser (was 221.6 GJ/h).'),
    'R046': (power('T6_LiveSteamRec_Compressor'), f'{RUN} T6_LiveSteamRec_Compressor power'),
    'R047': (DR['CT']['Flow rate'] * 18.015, f'{RUN} CT Flow rate (kmol/h) x 18.015',
             'Kubis has two S2 values: OPEX!D45 3,708,348 and Water!D5 3,356,190 kg/h. See Water balance.'),
    'R048': (comp('emissions', 'CO2'), f'{RUN} BT emissions CO2'),
    'R050': (ELEC['sum_unit_power_consumption_kW'] - turb_comp, f'{RUN} consumption minus AirComp and FuelComp',
             f"Includes the {DR['R337']['Disc mill power']:,.0f} kW disc mill and U101 feed handling ({power('U101'):,.0f} kW); Kubis's total (Elec.!X42) excludes his "
             f"859 kW feed handling. On Kubis's basis the model is {(ELEC['sum_unit_power_consumption_kW'] - turb_comp - power('U101')) / 17675.1814 - 1:+.0%} "
             '(Section I-O S70).'),
    'R051': (net_kW, f'{RUN} system_electricity net_consumption / 8410',
             'Above Kubis: disc mill charged, WWT power (F08) and turbine net power (F10).'),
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
    'R073': (water_all, f'{RUN} solids-loading water + BT make-up + PWC process & RO water (all at {PRICES["Process water"]} USD/kg)',
             f'PWC buys {F("makeup_process_water") + F("makeup_RO_water"):,.0f} kg/h. Solids-loading water is bought fresh; '
             'Kubis recycles. See Water balance.'),
    'R074': (annual('cooling_tower_chemicals'), f'{RUN} cooling_tower_chemicals'),
    'R075': (ELEC['net_consumption_kWh_per_yr'] * ELEC_PRICE, f'{RUN} net kWh x {ELEC_PRICE}'),
    'R076': ((F('natural_gas') + F('PLT_dryer_natural_gas')) * NG_PRICE * HOURS,
             f'{RUN} (natural_gas + PLT_dryer_natural_gas) x {NG_PRICE} x 8410'),
    'R077': (F('denaturant') if 'denaturant' in S else 0., f'{RUN} denaturant kg/h x price (M701.denaturant_fraction = 0)',
             None, 'MATCH', 'Fixed 2026-10-20 (F04)'),
    'R078': (annual('boiler_chemicals'), f'{RUN} boiler_chemicals'),
    'R079': (R['VOC'], f'{RUN} tea.results.VOC'),
    'R080': (labor, f'{RUN} tea.inputs.labor_cost (cellulosic_tea_etj_kubis.py)'),
    'R081': (0.9 * labor, '0.9 x labor'),
    'R082': (0.03 * ISBL, '0.03 x model ISBL'),
    'R083': (0.007 * R['FCI'], '0.007 x model FCI'),
    'R084': (R['FOC'], f'{RUN} tea.results.FOC'),
    'R090': (annual('ethanol_product'), f'{RUN} ethanol_product x MESP'),
    'R091': (annual('PLT_pellet_bagged'), f'{RUN} PLT_pellet_bagged x {S["PLT_pellet_bagged"]["price_USD_per_kg"]}'),
    'R092': (R['sales'], f'{RUN} tea.results.sales'),
    'R093': (K['MESP_USD_per_gal'], f'{RUN} kpis.MESP'),
    'R094': (K['MESP_USD_per_gal'], f'{RUN} kpis.MESP'),
    'R095': (K['payback_yr'], f'{RUN} kpis.payback_yr (BioSTEAM payback)'),
}
if 'denaturant' in S:
    assert F('denaturant') == 0.
assert abs(RES['R091'][0] - F('PLT_pellet_bagged') * 0.166 * HOURS) < 1

# Parameters re-read from the run record (code constants not touched by the 2026-11-09 edits keep their earlier reading)
LP_T = [a['T_K'] for a in d['heat_utility_agents'] if a['ID'] == 'low_pressure_steam'][0]
SR = DR['T6_LiveRectification']
PAR = {
    'P001': (int(d['flags']['cost_year']), f'{RUN} flags.cost_year'),
    'P002': (d['settings']['CEPCI'], f'scenario_ii_integration_driver_cornstover.py:844; {RUN} settings.CEPCI'),
    'P003': (HOURS, f'{RUN} tea.operating_hours_per_year'),
    'P029': ('All units except ' + ', '.join(OSBL),
             'kubis_anaerobic_only_wwt_splice.py:517-521 (OSBL_units, 14 units)', None, 'DIFFERENT', 'Convention / accounting basis'),
    'P041': (ELEC_PRICE, f'cbp_etj_biorefinery_cornstover_kubis.py:232; {RUN} settings'),
    'P046': (PRICES['Process water'], f"{RUN} stream_utility_prices['Process water']"),
    'P047': (S['water_for_solids_loading']['price_USD_per_kg'],
             f'cbp_etj_biorefinery_cornstover_kubis.py:932 (KUBIS_MAKEUP_WATER_PRICE_USD_PER_KG, 2019 path); {RUN} stream price',
             None, None, 'Fixed 2026-10-20 (Matches)'),
    'P048': (PRICES['Reverse osmosis water'], f"{RUN} stream_utility_prices['Reverse osmosis water']"),
    'P051': ('0 kg/h bought (stream price 0.624 USD/kg never paid)',
             f'ethanol_only_mesp_cornstover_kubis_wwt_fork.py:344-371 (_axe_denaturant: M701.denaturant_fraction = 0); {RUN}',
             None, 'MATCH (none bought)', 'Fixed 2026-10-20 (F04)'),
    'P052': (DENS / 3.785411784, f'{RUN}: MESP / ethanol price = {DENS} kg/gal = 0.789 kg/L x 3.785411784 L/gal'),
    'P060': (F('corn_stover'), f'parameters.py:129; {RUN} corn_stover'),
    'P061': (comp('corn_stover', 'Water') / F('corn_stover'), f'{RUN} corn_stover water / total'),
    'P062': (comp('corn_stover', 'Glucan'), f'{RUN} corn_stover Glucan'),
    'P063': (comp('corn_stover', 'Xylan'), f'{RUN} corn_stover Xylan'),
    'P072': (DR['R337']['Number of reactors'], f"{RUN} R337 'Number of reactors'"),
    'P073': (DR['R337']['Reactor volume'] * 264.172, f'{RUN} R337 Reactor volume (m3) x 264.172'),
    'P076': (100. * F('CSL') / F('slurry_mixed'), f'{RUN} CSL / slurry_mixed x 100'),
    'P077': (F('Urea_purchased'), f'{RUN} Urea_purchased'),
    'P084': ((comp('s73', 'Ethanol') + comp('s74', 'Ethanol')) / (F('s73') + F('s74')) * 1000.,
             f'{RUN} (EtOH in s73+s74)/(s73+s74 mass), 1 kg/L'),
    'P096': (DR['R337']['Disc mill power'],
             f"cbp_reactor.py DISC_MILL_SPECIFIC_ENERGY_MJ_PER_KG ({_MILL_MJ_KG} MJ/kg x {_MILL_BASIS}); {RUN} R337 'Disc mill power'",
             f"Model charges {_MILL_MJ_KG} MJ/kg on {_MILL_BASIS_KG:,.0f} kg/h of {_MILL_BASIS}; Kubis 0.5 MJ/kg on 70,483 kg/h of insoluble solids = 9,789 kW.",
             'formula',
             # CHANGED 2026-12-21: 0.72 MJ/kg was reverted to 0.5, but the MASS BASIS moved
             # from insoluble solids to dry biomass, so the line still does not reconcile.
             # The test is on the kW now, not on the specific energy.
             ('Fixed 2026-10-20 (Matches)' if _MILL_MATCHES else
              f'DEPARTURE 2026-12-21: {_MILL_MJ_KG} MJ/kg on {_MILL_BASIS}, '
              f"{DR['R337']['Disc mill power']:,.0f} kW vs Kubis 9,789 kW on insoluble solids")),
    'P100': (S['T6_LivePastSteamHX_pasteurized_slurry']['T_K'], f'parameters.py:171; {RUN} T6_LivePastSteamHX_pasteurized_slurry T'),
    'P101': (S['T6_LivePastSteamHX_pasteurized_slurry']['P_Pa'] / 101325., f'parameters.py:172; {RUN} T6_LivePastSteamHX_pasteurized_slurry P'),
    'P105': (S['T6_LiveSteamRec_compressed_steam']['T_K'], f'{RUN} T6_LiveSteamRec_compressed_steam T'),
    'P106': (S['T6_LiveSteamRec_compressed_steam']['P_Pa'] / 101325., f'{RUN} T6_LiveSteamRec_compressed_steam P'),
    'P111': (DR['T6_LiveStripper']['Theoretical stages'],
             f"{RUN} T6_LiveStripper design ({DR['T6_LiveStripper']['Actual stages']:.0f} actual; feed stage 1 since 2026-11-09)"),
    'P113': (S['s33']['T_K'], f'{RUN} s33 (H401 outlet)'),
    'P116': (SR['Rectifier stages'] + SR['Stripper stages'],
             f"{RUN} design: {SR['Theoretical stages']:.0f} theoretical; {SR['Rectifier stages']:.0f} + {SR['Stripper stages']:.0f} actual",
             f"Kubis 24 are Aspen stages; model has {SR['Theoretical stages']:.0f} theoretical "
             f"({SR['Rectifier stages'] + SR['Stripper stages']:.0f} actual). Was 15 theoretical before 2026-11-09.",
             'NOT COMPARABLE'),
    'P117': (f"one pooled feed at theoretical stage {SR['Theoretical feed stage']:.0f}", f'{RUN} design', None, 'NOT MODELLED'),
    'P118': (comp('T6_live_rect_overhead', 'Ethanol') / F('T6_live_rect_overhead'), f'adapter.py:82; {RUN} T6_live_rect_overhead ethanol mass fraction'),
    'P119': (comp('recycle_process_water', 'Ethanol') / F('recycle_process_water'), f'adapter.py:83; {RUN} recycle_process_water ethanol mass fraction'),
    'P121': (SR['Reflux'], f"adapter.py:100 K_REFLUX = 1.2 x R_min; {RUN} design (R_min {SR['Minimum reflux']:.3f})",
             'K_REFLUX is Kay engineering judgement (provenance CSV). Was 8.87 before 2026-11-09.', 'NO KUBIS VALUE'),
    'P122': (LP_T, f"{RUN} heat_utility_agents: reboilers draw 'low_pressure_steam' ({LP_T} K)"),
    'P132': (S['T6_BiogasTurbine_cleaned_fuel']['T_K'], f'{RUN} T6_BiogasTurbine_cleaned_fuel T'),
    'P133': (S['T6_BiogasTurbine_cleaned_fuel']['P_Pa'] / 1e5, f'{RUN} T6_BiogasTurbine_cleaned_fuel P'),
    'P157': (HX, f'booked in BT; ua_2019_ethanol_2026-11-09.log line {L_HX}',
             f'Since 2026-11-09 the HX recovers {q_rec:,.0f} kW to the beer-stripper reboiler '
             '(turbine_exhaust_heat_recovery_2026_11_09.py). Cost unchanged, not rescaled.'),
    'P158': ('5 trains x Kubis per-train costs (CAPEX!I101:I107) x CE/575.4 x install 3.0',
             'pellet_train.py:476-522 (KUBIS_PELLET_PER_TRAIN_COST, KUBIS_PELLET_INSTALL_FACTOR = 3.0, KUBIS_PELLET_CE_BASE = 575.4)',
             None, 'MATCH', 'Fixed 2026-10-20 (Matches)'),
    'P159': (inv_I['U_PLT3']['installed_cost_USD'] / inv_I['U_PLT3']['purchase_cost_USD'],
             'pellet_train.py:479 KUBIS_PELLET_INSTALL_FACTOR = 3.0; unit_inventory_2019_ethanol.json U_PLT3 installed / purchase',
             None, 'formula', 'Fixed 2026-10-20 (Matches)'),
    'P160': (comp('PLT_pellet_bagged', 'Water') / F('PLT_pellet_bagged'),
             f'pellet_train.py:476-482 (Kubis liquid fraction for Kubis-aligned runs); {RUN} PLT_pellet_bagged water / total',
             "Kubis's E76 is a liquid fraction (water + solubles); the model sets its water alone to it and carries solubles on top "
             '(mass/energy sheets, S44).', 'NOT COMPARABLE', 'To check: pellet_train.py maps liquid fraction to water only'),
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
    22: (inv_dm, "R337 installed_costs['Disc mill'] (unit_inventory_2019_ethanol.json; R337 unchanged)"),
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
    5: (DR['R337']['Disc mill power'], "R337 'Disc mill power'"),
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
grouped = sum(v for r, (v, _) in ELEC_ROWS.items() if r not in (20, 22))
assert abs(grouped + turb_comp - ELEC['sum_unit_power_consumption_kW']) < 1e-6, (grouped + turb_comp, ELEC['sum_unit_power_consumption_kW'])

MESP_ROWS = {5: annual('corn_stover'), 6: R['VOC'] - annual('corn_stover'), 7: R['FOC'],
             8: -annual('PLT_pellet_bagged'), 11: R['TCI'], 13: GAL}

# ---------------------------------------------------------------- carbon content of model chemicals
AW = {'C': 12.011, 'H': 1.008, 'N': 14.007, 'O': 15.999, 'S': 32.06}
FORMULA = {  # chemicals_new.py; copies take the source chemical's formula
    'Water': 'H2O', 'Ethanol': 'C2H6O', 'AceticAcid': 'C2H4O2', 'Acetate': 'C2H4O2', 'Furfural': 'C5H4O2',
    'Glycerol': 'C3H8O3', 'LacticAcid': 'C3H6O3', 'SuccinicAcid': 'C4H6O4', 'Urea': 'CH4N2O', 'HMF': 'C6H6O3',
    'N2': 'N2', 'O2': 'O2', 'CH4': 'CH4', 'CO2': 'CO2', 'Glucose': 'C6H12O6', 'Xylose': 'C5H10O5',
    'Sucrose': 'C12H22O11', 'Mannose': 'C6H12O6', 'Galactose': 'C6H12O6', 'Arabinose': 'C5H10O5',
    'Extract': 'C6H12O6', 'Lignin': 'C8H8O3', 'SolubleLignin': 'C8H8O3', 'GlucoseOligomer': 'C6H10O5',
    'GalactoseOligomer': 'C6H10O5', 'MannoseOligomer': 'C6H10O5', 'XyloseOligomer': 'C5H8O4',
    'ArabinoseOligomer': 'C5H8O4', 'C_thermocellum': 'CH1.8O0.5N0.2', 'Protein': 'CH1.57O0.31N0.29S0.007',
    'Glucan': 'C6H10O5', 'Xylan': 'C5H8O4', 'Xylitol': 'C5H12O5', 'Arabitol': 'C5H12O5',
    'CSL': 'H2.8925O1.3275C1N0.0725S0.00175', 'Arabinan': 'C5H8O4', 'Mannan': 'C6H10O5', 'Galactan': 'C6H10O5',
    'WWTsludge': 'CH1.64O0.39N0.23S0.0035',
}
NO_CARBON = {'Ash'}   # biorefineries.cane: create_new_chemical('Ash', MW=1.), no formula


def carbon_fraction(chem):
    if chem in NO_CARBON:
        return 0.
    atoms = {el: float(n) if n else 1. for el, n in re.findall(r'([A-Z][a-z]?)([0-9.]*)', FORMULA[chem])}
    return AW['C'] * atoms.get('C', 0.) / sum(AW[el] * n for el, n in atoms.items())


chems_present = {c['chemical'] for c in d['stream_components'] if c['mass_kg_per_hr'] > 0}
assert chems_present <= set(FORMULA) | NO_CARBON, chems_present - set(FORMULA) - NO_CARBON
assert abs(carbon_fraction('Ethanol') - 24.022 / 46.069) < 1e-4


def carbon_i(idx):
    return sum(m * carbon_fraction(k) for k, m in COMPI.get(idx, {}).items())


def carbon(sid):
    return carbon_i(S[sid]['index'])


feeds = [s for s in d['streams'] if s['source'] is None and s['F_mass_kg_per_hr'] > 0]
prods = [s for s in d['streams'] if s['sink'] is None and s['F_mass_kg_per_hr'] > 0]
for s in feeds + prods:
    assert abs(sum(COMPI.get(s['index'], {}).values()) - s['F_mass_kg_per_hr']) < 1e-6 * max(1., s['F_mass_kg_per_hr']), s['ID']
    assert s['ID'], s
# per-unit conservation
m_in, m_out, c_in, c_out = (defaultdict(float) for _ in range(4))
for s in d['streams']:
    if s['sink']:
        m_in[s['sink']] += s['F_mass_kg_per_hr']
        c_in[s['sink']] += carbon_i(s['index'])
    if s['source']:
        m_out[s['source']] += s['F_mass_kg_per_hr']
        c_out[s['source']] += carbon_i(s['index'])
unit_gap = {u: (m_out[u] - m_in[u], c_out[u] - c_in[u]) for u in U}
mass_gap_total = sum(p['F_mass_kg_per_hr'] for p in prods) - sum(f['F_mass_kg_per_hr'] for f in feeds)
carbon_gap_total = sum(carbon_i(p['index']) for p in prods) - sum(carbon_i(f['index']) for f in feeds)
assert abs(sum(g[0] for g in unit_gap.values()) - mass_gap_total) < 1e-3
assert abs(sum(g[1] for g in unit_gap.values()) - carbon_gap_total) < 1e-3
# explanations for the units that do not conserve mass or carbon
ch4_bt = sum(comp(sid, 'CH4') for sid in ('BiogasSplit_to_boiler', 'natural_gas'))
o2_bt = ch4_bt / MW['CH4'] * 2 * 31.9988
o2_dryer = comp('PLT_dryer_natural_gas', 'CH4') / MW['CH4'] * 2 * 31.9988
assert abs(unit_gap['BT'][0] - o2_bt) < 0.01 * o2_bt, (unit_gap['BT'][0], o2_bt)
assert abs(unit_gap['D_PLT1'][0] - o2_dryer) < 0.01 * o2_dryer, (unit_gap['D_PLT1'][0], o2_dryer)
assert comp('PLT_dryer_hot_air', 'O2') == comp('PLT_dryer_air', 'O2')
s68_nonwater = F('s68') - comp('s68', 'Water')
assert abs(unit_gap['PWC'][0] + s68_nonwater) < 0.5 and abs(unit_gap['PWC'][1] + carbon('s68')) < 1e-6
o2_r337 = sum(COMPI.get(s['index'], {}).get('O2', 0.) for s in d['streams'] if s['source'] == 'R337') \
    - sum(COMPI.get(s['index'], {}).get('O2', 0.) for s in d['streams'] if s['sink'] == 'R337')
WHY = {
    'BT': (f'Combustion O2 is not drawn from any stream (the boiler has no air inlet); O2 for the {ch4_bt:,.0f} kg/h CH4 '
           f'burned = {o2_bt:,.0f} kg/h.', 'BioSTEAM boiler convention (mass only; carbon conserved)'),
    'D_PLT1': (f'Burner O2 for {comp("PLT_dryer_natural_gas", "CH4"):,.0f} kg/h CH4 ({o2_dryer:,.0f} kg/h) is added to the flue gas '
               'but not taken out of the dryer air (PLT_dryer_hot_air leaves with the same O2 as PLT_dryer_air).',
               'To check: pellet dryer code (mass only; carbon conserved)'),
    'PWC': (f"s68 (recycled rectifier bottoms, {F('s68'):,.0f} kg/h) enters with {s68_nonwater:,.1f} kg/h acetic acid, furfural, "
            f"ethanol etc. ({carbon('s68'):,.1f} kg C/h); only water leaves, so the organics disappear.",
            'To check: PWC treats recycled water as pure water'),
    'R337': (f'CBP reactions do not close carbon (and gain a little mass) with the chemical formulas used; R337 also makes '
             f'{o2_r337:,.1f} kg/h O2 that no inlet carries (it leaves in the vent).',
             'To check: cbp_reactor.py reaction stoichiometry'),
    'R601': ('Anaerobic-digestion reactions do not close carbon with the chemical formulas used (e.g. WWTsludge formula).',
             'To check: AD reaction stoichiometry'),
}

# ---------------------------------------------------------------- Kubis values for the new sheets
kms = load_workbook(KMS, read_only=True, data_only=True)
kec = load_workbook(KEC, read_only=True, data_only=True)
MS = kms['Mastersheet']
assert str(MS['E3'].value).startswith('Scenario 2'), MS['E3'].value


def ms(row, label):
    """Mastersheet column E (Scenario 2) value; checks the row label in column A or B."""
    lab = (MS.cell(row, 1).value or '') + ' ' + (MS.cell(row, 2).value or '')
    assert label.lower() in lab.lower(), (row, lab, label)
    return MS.cell(row, 5).value, f'TEA_Mastersheet_6.22.23.xlsx Mastersheet!E{row}'


def cell(wb, name, ref, label_ref=None, label=None, book='TEA_Mastersheet_6.22.23.xlsx'):
    ws = wb[name]
    if label_ref:
        assert label.lower() in str(ws[label_ref].value).lower(), (name, label_ref, ws[label_ref].value, label)
    q = f"'{name}'" if ' ' in name or '+' in name else name
    return ws[ref].value, f'{book} {q}!{ref}'


KECB = 'TEA_Economics_6.22.23.xlsm'
WS_W = kms['Water']
assert 'Scenario 2' in str(WS_W['K12'].value) and WS_W['C5'].value == 'S2'
MMKCAL_TO_KW = 1e6 * 4.184 / 3600.   # 1 MMkcal/h in kW


def wq(ref, tag):
    """Kubis Water sheet, Scenario 2 block (columns K:M), MMkcal/h -> kW."""
    row = int(ref[1:])
    assert WS_W[f'K{row}'].value == tag, (ref, WS_W[f'K{row}'].value, tag)
    return WS_W[ref].value * MMKCAL_TO_KW, f"TEA_Mastersheet_6.22.23.xlsx Water!{ref} ({WS_W[ref].value} MMkcal/h)"


# ---------------------------------------------------------------- write: refreshed sheets
wb = load_workbook(SRC)


def stamp(ws, row, col, value, prev_col, changed_col):
    """Write `value` to (row, col); keep the previous value in prev_col; flag the change."""
    c = ws.cell(row, col)
    old = c.value
    pc = ws.cell(row, prev_col)
    pc.value = old
    pc.number_format = c.number_format
    pc.font = copy(c.font)
    c.value = value
    c.fill = REFRESH_FILL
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


def swap(c, old, new):
    """Replace text in a cell; fail loudly if the old text is not there exactly once."""
    assert (c.value or '').count(old) == 1, (c.coordinate, old, c.value)
    c.value = c.value.replace(old, new)


A2_SWAP = {'Results': ('vs the 2026-10-20 13:43 EDT run (MESP $1.4402/gal)', 'vs the 2026-11-09 14:53 run (MESP $1.3727/gal)'),
           'Parameters': ('or the 2026-10-19 16:43 EDT run record.',
                          "or the 2026-11-09 14:53 run record (rows marked 'not refreshed' keep an earlier reading).")}
n_not_refreshed = {}
for sheet, table in (('Results', RES), ('Parameters', PAR)):
    ws = wb[sheet]
    header(ws, 4, 15, PREV, 7)
    header(ws, 4, 16, 'Change vs previous', 7)
    header(ws, 4, 7, NEW, 7)
    swap(ws.cell(2, 1), *A2_SWAP[sheet])
    seen = set()
    n_not_refreshed[sheet] = 0
    for r in range(5, ws.max_row + 1):
        ID = ws.cell(r, 1).value
        if ID not in table:
            if ID:   # a data row whose model value was not re-read in this pass
                ws.cell(r, 15).value = None
                ws.cell(r, 16).value = 'not refreshed'
                n_not_refreshed[sheet] += 1
            continue
        seen.add(ID)
        value, src, note, status, triage = table[ID] + (None,) * (5 - len(table[ID]))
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
    if sheet == 'Results':   # R011 changed basis this pass (pellets minus water -> insoluble solids)
        r011 = [r for r in range(5, ws.max_row + 1) if ws.cell(r, 1).value == 'R011']
        assert len(r011) == 1 and ws.cell(r011[0], 3).value == 'Fuel pellets, dry basis', ws.cell(r011[0], 3).value
        ws.cell(r011[0], 3).value = 'Fuel pellets, insoluble solids'
        ws.cell(r011[0], 16).value = 'basis changed (previous = pellets minus water)'
    missing = set(table) - seen
    assert not missing, (sheet, missing)

ws = wb['CAPEX by area']
header(ws, 4, 8, PREV, 4)
header(ws, 20, 8, PREV, 4)
for r, (v, units) in {**CAPEX_AREA, **CAPEX_ITEMS}.items():
    ws.cell(r, 8).value = ws.cell(r, 4).value
    ws.cell(r, 8).number_format = ws.cell(r, 4).number_format
    ws.cell(r, 4).value = v
    ws.cell(r, 4).fill = REFRESH_FILL
    ws.cell(r, 5).value = units
ws.cell(15, 4).value = R['installed_equipment_cost']
ws.cell(15, 7).value = f'Should be 0 (all {len(U)} units assigned once; T6_TurbineExhaustHRX and T6_StripperRecoveredSteam carry $0).'
ws.cell(37, 7).value = f'Costed in BT; recovers {q_rec:,.0f} kW to the beer-stripper reboiler since 2026-11-09.'

ws = wb['Electricity by area']
header(ws, 4, 8, PREV, 4)
for r, (v, units) in ELEC_ROWS.items():
    ws.cell(r, 8).value = ws.cell(r, 4).value
    ws.cell(r, 8).number_format = ws.cell(r, 4).number_format
    ws.cell(r, 4).value = v
    ws.cell(r, 4).fill = REFRESH_FILL
    ws.cell(r, 5).value = units
ws.cell(21, 5).value = f"run record sum_unit_power_consumption_kW = {ELEC['sum_unit_power_consumption_kW']:,.3f}"
ws.cell(23, 5).value = f'run record net = {net_kW:,.3f} kW'

ws = wb['MESP build-up']
header(ws, 4, 8, PREV, 4)
for r, v in MESP_ROWS.items():
    ws.cell(r, 8).value = ws.cell(r, 4).value
    ws.cell(r, 8).number_format = ws.cell(r, 4).number_format
    ws.cell(r, 4).value = v
    ws.cell(r, 4).fill = REFRESH_FILL
ws.cell(10, 8).value = ws.cell(10, 5).value
ws.cell(10, 5).value = K['MESP_USD_per_gal']
ws.cell(10, 5).fill = REFRESH_FILL
swap(ws.cell(2, 1), 'MESP contribution breakdown of the 2026-10-20 13:43 run (breakdown_2019_ethanol.csv, 2026-10-26)',
     'run-record totals of the 2026-11-09 14:53 run, capital-related line as the residual')
swap(ws.cell(5, 7), "model breakdown 'Feedstock'", 'model run record corn_stover')
swap(ws.cell(8, 7), "model breakdown 'Co-product credits'", 'model run record PLT_pellet_bagged')
ws.cell(9, 7).value = (f'Model check: capital charge = sales - AOC = {cap_charge_yr:,.0f} USD/yr = '
                       f'{cap_charge_yr / GAL:.4f} USD/gal (run record; NPV = 0). The split into depreciation, '
                       'tax and ROI needs the breakdown script re-run on this build.')
ws.cell(13, 7).value = 'Kubis DCFROI S2!B44 x 1e6; model run record ethanol_product x 8410 / 2.98668849'

ws = wb['Findings']
ws.cell(4, 2).value = GAL
ws.cell(4, 3).value = 'run record 2026-11-09: ethanol_product x 8410 / 2.98668849 kg/gal'
ws.cell(7, 2).value = cap_charge_yr / R['TCI']
ws.cell(7, 3).value = 'run record 2026-11-09: (sales - AOC) / TCI (capital charge at NPV = 0)'
EFF = {  # row -> new E formula (same structure as the original, current model numbers)
    15: '=0', 17: '=0', 18: f'=({24958811.261731}-{CAPEX_AREA[8][0]})*$B$8/$B$4',
    19: f'=-({K_PEL}-{F("PLT_pellet_bagged")})*0.166*$B$6/$B$4',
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
    assert ws.cell(r, 5).value is not None and str(ws.cell(r, 5).value).startswith('=')
    ws.cell(r, 5).value = f
pel_gap = (F('PLT_pellet_bagged') - K_PEL) / K_PEL
STATUS = {
    'F01': ('OPEN', 'Kubis-internal; unchanged.'),
    # CHANGED 2026-12-18, again 2026-12-21: F02 is the disc-mill-power finding, so it
    # cannot stay CLOSED once either the specific energy or the mass basis leaves the
    # basis that closed it. Gated on the kW.
    'F02': (('CLOSED 2026-10-20' if _MILL_MATCHES else 'REOPENED 2026-12-21'),
            f"R337 'Disc mill power' {DR['R337']['Disc mill power']:,.0f} kW vs Kubis 9,789 kW"
            + ('.' if _MILL_MATCHES else
               f'; {_MILL_MJ_KG} MJ/kg is now applied to {_MILL_BASIS}, not to the '
               'insoluble solids Kubis applied it to.')),
    'F03': ('OPEN', f'Disc mill capital {inv_dm:,.0f} vs Kubis 4,915,514 (unchanged).'),
    'F04': ('CLOSED 2026-10-20 (ethanol-only)', 'Denaturant 0 kg/h. Still bought in the SAF builds.'),
    'F05': ('CLOSED 2026-10-20', f'Pellet area {CAPEX_AREA[8][0]:,.0f} = Kubis TCI!F14.'),
    'F06': ('OPEN', f'Pellets {F("PLT_pellet_bagged"):,.0f} vs Kubis 32,300 kg/h ({pel_gap:+.1%} wet); insoluble solids '
                    f'{pel_insol:,.0f} vs {K_PEL_INSOL:,.0f} ({pel_insol / K_PEL_INSOL - 1:+.1%}). See Section I-O S42-S44.'),
    'F07': ('CHANGED 2026-11-09', f'Boiler steam {DR["BT"]["Boiler steam duty (cost basis)"]:,.0f} kW (was 84,104) vs Kubis 35,773; '
                                  f'natural gas {F("natural_gas"):,.0f} kg/h (was 4,671). Stripper fix + exhaust heat recovery.'),
    'F08': ('OPEN', f'WWT power {power("WWTC"):,.0f} kW vs Kubis 624.'),
    'F09': ('PARTLY CLOSED', f'Water {water_all:,.0f} USD/yr vs Kubis 123,948. Model buys solids-loading water fresh; Kubis recycles (Water balance sheet).'),
    'F10': ('OPEN', f'Net turbine power {net_turbine:,.0f} vs 8,830 kW; CH4 to turbine {ch4_turbine:,.0f} vs 1,715 kg/h '
                    f'(separate fuel feed {ch4_turbine / ch4_split - 1:+.1%} over the real 39% split).'),
    'F11': ('CHANGED 2026-11-09', f'Boiler {installed("BT") - HX:,.0f} vs Kubis 2,524,345 (duty-scaled; duty fell to 46 MW).'),
    'F12': ('OPEN', f'Dryer natural gas {F("PLT_dryer_natural_gas"):,.0f} kg/h (5 trains).'),
    'F13': ('OPEN', 'Desulfurizer not modelled.'),
    'F14': ('CHANGED 2026-11-09', f'CT power {power("CT"):,.0f} kW vs 747; circulation {DR["CT"]["Flow rate"] * 18.015:,.0f} kg/h vs '
                                  f'3,708,348 (OPEX) / 3,356,190 (Water); cooling duty {ct_kW:,.0f} kW vs Kubis {wq("L27", "QCOOL")[0]:,.0f}.'),
    'F15': ('OPEN', f'U101 {power("U101"):,.0f} kW charged.'),
    'F16': ('OPEN', f'WWTC {installed("WWTC"):,.0f} USD on AD feed {F("s50"):,.0f} kg/h.'),
    'F17': ('OPEN', f'Turbine package {installed("BiogasTurbine_Expander"):,.0f} vs 6,697,688 (follows F10).'),
    'F18': ('OPEN', 'Land not modelled.'),
    'F19': ('OPEN', 'AD urea not modelled.'),
    'F20': ('OPEN', f'MVR {power("T6_LiveSteamRec_Compressor"):,.0f} kW vs 407.'),
    'F21': ('CLOSED 2026-10-20', f'No s12 or H201 in the 2026-11-09 run record ({len(U)} units).'),
    'F22': ('OPEN', 'Fermentation still at 60 C.'),
    'F23': ('OPEN', 'Convention.'),
    'F24': ('OPEN', 'Convention.'),
}
header(ws, 13, 9, 'Status 2026-11-18 (2026-11-09 build)', 4)
header(ws, 13, 10, 'Evidence (2026-11-09 build)', 4)
for r in range(14, 38):
    fid = ws.cell(r, 1).value
    if fid in STATUS:
        ws.cell(r, 9).value, ws.cell(r, 10).value = STATUS[fid]
        ws.cell(r, 9).fill = REFRESH_FILL
assert sum(1 for r in range(14, 38) if ws.cell(r, 1).value in STATUS) == 24
swap(ws.cell(2, 1), 'Refreshed 2026-10-27: effects recomputed on the current build; closed findings set to 0.',
     'Refreshed 2026-11-18 on the 2026-11-09 build: effects recomputed; closed findings set to 0.')
ws.cell(19, 2).value = (f'Pellet output is {F("PLT_pellet_bagged"):,.0f} kg/h vs Kubis 32,300 ({pel_gap:+.1%}); insoluble solids '
                        f'{pel_insol / K_PEL_INSOL - 1:+.1%}. The model sets its pellet water to Kubis\'s liquid fraction (water + '
                        'solubles) and carries solubles on top (Section I-O S44).')


# ================================================================ mass and energy balance (no dollar figures)
# ---- model carbon by boundary stream
cin_model = {'corn_stover': carbon('corn_stover'), 'CSL': carbon('CSL'), 'Urea_purchased': carbon('Urea_purchased'),
             'natural_gas': carbon('natural_gas'), 'PLT_dryer_natural_gas': carbon('PLT_dryer_natural_gas'),
             'T6_BiogasTurbine_cleaned_fuel': carbon('T6_BiogasTurbine_cleaned_fuel')}
assert abs(sum(carbon_i(f['index']) for f in feeds) - sum(cin_model.values())) < 1e-6   # no other carbon-bearing feed
model_out_ids = [p['ID'] for p in prods if carbon_i(p['index']) > 1e-9 and p['ID'] != 'BiogasSplit_to_turbine']
cout_model = {sid: carbon(sid) for sid in model_out_ids}
assert set(cout_model) == {'ethanol_product', 'vent', 'PLT_pellet_bagged', 'emissions', 'BiogasTurbine_exhaust_cooled',
                           'AD_wastewater_discharge', 'PLT_dryer_emissions', 'PLT_dryer_hot_air'}, set(cout_model)
C_IN = sum(v for kk, v in cin_model.items() if kk != 'T6_BiogasTurbine_cleaned_fuel')   # the separate turbine fuel feed is left out ...
C_OUT = sum(cout_model.values())                                                         # ... and so is the unconnected real split
fuel_copy_excess = cin_model['T6_BiogasTurbine_cleaned_fuel'] - carbon('BiogasSplit_to_turbine')

# ---- Kubis Mastersheet (column E = Scenario 2) and other Kubis cells
k = {}
for key, row, lab in (('feedC', 12, 'Corn stover carbon'), ('feedCf', 11, 'carbon fract'), ('cslC', 103, 'CSL carbon'),
                      ('ureaC', 99, 'Urea carbon'), ('inC', 105, 'Carbon In'), ('ethC', 28, 'Ethanol carbon'),
                      ('fermC', 36, 'EXGAS carbon'), ('pelC', 78, 'Fuel pellet carbon:'), ('pelCf', 77, 'Fuel pellet carbon fraction'),
                      ('blrC', 41, 'EXGAS2 carbon'), ('turbC', 55, 'EXGAS3'), ('othC', 93, 'RECWATC carbon'),
                      ('outC', 106, 'Carbon Out'), ('ratio', 107, 'Out/In'),
                      ('feed', 6, 'Corn stover input'), ('dry', 7, 'dry kg/hr'), ('moist', 10, 'Moisture'),
                      ('eth', 23, 'Ethanol rate'), ('co2f', 33, 'fermentation CO2 stream EXGAS'), ('co2b', 38, 'Exhaust CO2 stream EXGAS2'),
                      ('split', 51, 'Turbine split fraction'), ('co2t', 52, 'Turbine exhaust stream EXGAS3 CO2 rate'),
                      ('pel', 75, 'Fuel pellets rate'), ('pelw', 76, 'Fuel pellet mass liquid fraction'), ('rec', 91, 'RECWATC'),
                      ('urea1', 95, 'UREA1'), ('urea2', 96, 'UREA2'), ('csl', 101, 'CSL input'),
                      ('edem', 16, 'Electricity demand'), ('eprod', 17, 'Electricity production'), ('enet', 18, 'Net electric demand')):
    k[key], k[key + '_src'] = ms(row, lab)
assert MS['E114'].value in (None, '', '-') and MS['E144'].value in (None, '', '-')   # no natural gas in Scenario 2
KC = {}   # other Kubis cells: key -> (value, source)
for key, wbk, book, sheet, ref, lref, lab in (
    ('ferm_flow', kec, KECB, 'Fermentors', 'G9', 'F9', 'Ferm mass flow rate'),
    ('ferm_eth', kec, KECB, 'Fermentors', 'G12', 'F12', 'EtOH mass flow rate'),
    ('titer', kec, KECB, 'Fermentors', 'G13', 'F13', 'EtOH titer'),
    ('n_ferm', kec, KECB, 'Fermentors', 'G19', 'F19', '# fermentors'),
    ('beer', kec, KECB, 'CAPEX', 'D26', 'F26', 'BEER'),
    ('dist', kec, KECB, 'CAPEX', 'D44', 'F44', 'DIST'),
    ('etoh', kec, KECB, 'CAPEX', 'D72', 'F72', 'ETOH'),
    ('offgas', kec, KECB, 'CAPEX', 'D79', 'F79', 'OFFGAS'),
    ('scrbot', kec, KECB, 'CAPEX', 'D80', 'F80', 'SCRBOT'),
    ('cake', kec, KECB, 'CAPEX', 'D81', 'F81', 'SOLIDS (total)'),
    ('biogas', kec, KECB, 'CAPEX', 'D127', 'F127', 'BIOGAS'),
    ('mvr', kms, 'TEA_Mastersheet_6.22.23.xlsx', 'Elec.', 'X40', 'W40', 'MVR'),
    ('adfeed', kec, KECB, 'AD', 'E27', 'D27', 'AD total feed flowrate'),
    ('adbod', kec, KECB, 'AD', 'E23', 'D23', 'AD BOD feed flowrate'),
    ('ch4pct', kec, KECB, 'AD table', 'E12', 'C12', 'Biomethane (vol.%)'),
    ('co2pct', kec, KECB, 'AD table', 'E13', 'C13', 'Carbon Dioxide (vol.'),
    ('boiler', kec, KECB, 'Boilers+Turbines', 'K6', 'J6', 'S2'),
    ('t_ch4', kms, 'TEA_Mastersheet_6.22.23.xlsx', 'Turbine Table', 'J3', 'H3', 'Scenario 2'),
    ('t_net', kms, 'TEA_Mastersheet_6.22.23.xlsx', 'Turbine Table', 'L3', 'H3', 'Scenario 2'),
    ('t_eff', kms, 'TEA_Mastersheet_6.22.23.xlsx', 'Turbine Table', 'N3', 'H3', 'Scenario 2'),
    ('t_air', kms, 'TEA_Mastersheet_6.22.23.xlsx', 'Turbine Table', 'E9', 'C9', 'Air Feed Rate'),
    ('t_tit', kms, 'TEA_Mastersheet_6.22.23.xlsx', 'Turbine Table', 'E26', 'C26', 'Inlet Temperature'),
    ('t_tex', kms, 'TEA_Mastersheet_6.22.23.xlsx', 'Turbine Table', 'E30', 'C30', 'Exhaust Temperature'),
    ('t_exh', kms, 'TEA_Mastersheet_6.22.23.xlsx', 'Turbine Table', 'E34', 'C34', 'Exhaust Gas Rate'),
    ('fw', kms, 'TEA_Mastersheet_6.22.23.xlsx', 'carbon fractions', 'I11', 'G11', 'H2O'),
    ('mu', kec, KECB, 'OPEX', 'D39', 'C39', 'S2'),
    ('cw', kec, KECB, 'OPEX', 'D45', 'C45', 'S2'),
    ('mu2', kms, 'TEA_Mastersheet_6.22.23.xlsx', 'Water', 'E5', 'C5', 'S2'),
    ('cw2', kms, 'TEA_Mastersheet_6.22.23.xlsx', 'Water', 'D5', 'C5', 'S2'),
    ('pel_lhv', kms, 'TEA_Mastersheet_6.22.23.xlsx', 'LHVs', 'C30', 'B30', 'LHV (dry)'),
    ('solids', kec, KECB, 'Fermentors', 'G42', 'F42', 'solid loading'),
    ('air2', kec, KECB, 'CAPEX', 'D82', 'F82', 'AIR2'),
    ('air3', kec, KECB, 'CAPEX', 'D83', 'F83', 'AIR3'),
    ('urea_ad', kec, KECB, 'AD table', 'E6', 'B6', 'Nitrogen Supplementati'),
    ('bodconv', kec, KECB, 'AD table', 'E9', 'C9', 'Total BOD Conversion'),
    ('bg_water', kec, KECB, 'BOD', 'N100', 'M100', 'Water Vapor'),
    ('wfeed', kms, 'TEA_Mastersheet_6.22.23.xlsx', 'Elec.', 'X25', 'W25', 'WFEED'),
    ('csl_w', kms, 'TEA_Mastersheet_6.22.23.xlsx', 'carbon fractions', 'X11', 'V11', 'H2O'),
):
    KC[key] = cell(wbk, sheet, ref, lref, lab, book)
# where a Scenario 2 cell is fed by another scenario's stream or an external link, say so next to the source
for key, note in (('ch4pct', "external link [6] 'Copy of July 2021 C to N ratio calculations 1.9.22.xlsx' BOD!N101; equals this "
                             "workbook's BOD!N101, Aspen stream BIOGAS of Scenario 1 (12.17.21)"),
                  ('co2pct', "external link [6] 'Copy of July 2021 C to N ratio calculations 1.9.22.xlsx' BOD!N102; equals this "
                             "workbook's BOD!N102, Aspen stream BIOGAS of Scenario 1 (12.17.21)"),
                  ('adfeed', 'external link in Kubis workbook; scenario not stated'),
                  ('adbod', 'external link in Kubis workbook; scenario not stated'),
                  ('pel_lhv', '= X7/W7, Scenario 5 HLFB stream; the S2 stream (P7/O7) differs by under 0.001%'),
                  ('ferm_flow', 'Aspen model dated 6.27.22'), ('ferm_eth', 'Aspen model dated 6.27.22'),
                  ('titer', 'Aspen model dated 6.27.22')):
    KC[key] = (KC[key][0], f'{KC[key][1]} ({note})')
for key in ('rec_src', 'othC_src'):
    k[key] += " (from the Scenario 5 RECWAT stream, 'carbon fractions'!AA:AD, which Kubis uses for S2)"
assert abs(k['edem'] - 17675.1814) < 1e-3 and KC['wfeed'][0] == 859   # constants used in the Results R050 note
assert 'all gas' in str(kec['Fermentors']['J4'].value) and abs(KC['solids'][0] - 0.195) < 0.001
assert 'Revised' in str(kec['AD table']['E3'].value) and kec['AD table']['B12'].value == 'Biogas Production'
assert 'Make-up water' in kec['OPEX']['A37'].value and 'Cooling tower water' in kec['OPEX']['A43'].value
ELEC_K = {}   # Kubis Scenario 2 electricity by area, TEA_Mastersheet 'Elec.' AC14:AD24
for row in range(14, 25):
    lab = kms['Elec.'][f'AC{row}'].value
    if lab:
        ELEC_K[lab] = (kms['Elec.'][f'AD{row}'].value, f"TEA_Mastersheet_6.22.23.xlsx 'Elec.'!AD{row}")
assert abs(sum(v for v, _ in ELEC_K.values()) - kms['Elec.']['AD26'].value) < 1e-6
cool = {key: wq(ref, tag) for key, ref, tag in (('tot', 'L27', 'QCOOL'), ('past', 'L24', 'STR20'), ('cbp', 'L26', 'QCBP'),
                                                 ('prod', 'L17', 'QPROD'), ('ms', 'L16', 'QMS1'), ('fp', 'L18', 'QH11'),
                                                 ('dgas', 'L19', 'QDGAS'), ('ptank', 'L20', 'STR53'), ('rw', 'L21', 'STR80'),
                                                 ('bg', 'L25', 'STR48'))}

# ---- model quantities used in the explanations
eth_made = comp('s73', 'Ethanol') + comp('s74', 'Ethanol')
co2_per_eth_m = comp('vent', 'CO2') / eth_made
co2_per_eth_k = k['co2f'] / KC['ferm_eth'][0]
r337_flow = m_in['R337']
assert abs(m_out['R337'] - m_in['R337']) < 50.
beer_gap = F('s33') - KC['beer'][0]
scrub_gap = F('s28') - KC['scrbot'][0]
ferm_liq_k = KC['ferm_flow'][0] - KC['offgas'][0]   # Kubis stream 106 includes the fermentation gas (Fermentors!J4)
ferm_liq_m = F('s74')
recyc_k = KC['dist'][0] - KC['etoh'][0]
recyc_m = F('T6_live_rect_overhead') - F('s39')
steam_strip = duty_kW('T6_LiveStripper', 'low_pressure_steam', +1)
steam_rect = duty_kW('T6_LiveRectification', 'low_pressure_steam', +1)
steam_sieve = duty_kW('U401', 'low_pressure_steam', +1)
steam_other = DR['BT']['Boiler steam duty (cost basis)'] - steam_strip - steam_rect - steam_sieve
CH4_LHV = 50.   # MJ/kg, Kubis Mastersheet!C71 (natural gas LHV)
fuel_need_kW = DR['BT']['Boiler steam duty (cost basis)'] / 0.8          # P124: model boiler efficiency 0.8 (BioSTEAM default)
biogas_fuel_kW = comp('BiogasSplit_to_boiler', 'CH4') * CH4_LHV / 3.6
h = COMP['PLT_dryer_hot_air']
dryer_loss = sum(v for kk, v in h.items() if kk not in ('Water', 'N2', 'O2'))
cake_dry = sum(v for kk, v in COMP['PLT_mixed_cake'].items() if kk != 'Water')
dry_pel = F('PLT_pellet_bagged') - comp('PLT_pellet_bagged', 'Water')
k_dry_pel = k['pel'] * (1 - k['pelw'])
BOD_F = {'Ethanol': 96 / 46, 'Glucose': 192 / 180, 'Galactose': 192 / 180, 'Mannose': 192 / 180, 'Xylose': 160 / 150,
         'Arabinose': 160 / 150, 'Sucrose': 384 / 342, 'Extract': 192 / 180, 'AceticAcid': 64 / 60, 'LacticAcid': 96 / 90}
# ^ Kubis TEA_Economics 'BOD' sheet rows 8-26 (BOD / MW for the components he counts); his other rows are blank
bod_m = sum(comp('s50', c) * f for c, f in BOD_F.items())
ad_out = defaultdict(float)
for sid in ('biogas', 's51', 's52'):
    for c, m in COMP[sid].items():
        ad_out[c] += m
assert {s['ID'] for s in d['streams'] if s['source'] == 'R601'} == {'biogas', 's51', 's52'}
assert {s['ID'] for s in d['streams'] if s['sink'] == 'R601'} == {'s50'}
ad_consumed = {c: comp('s50', c) - ad_out.get(c, 0.) for c in COMP['s50']}
ad_conv = ad_consumed['Extract'] / comp('s50', 'Extract')
assert all(abs(v / comp('s50', c) - ad_conv) < 0.01 for c, v in ad_consumed.items()
           if c not in ('Water', 'WWTsludge', 'CH4', 'CO2', 'Ash', 'Lignin', 'Glucan', 'Xylan', 'Arabinan', 'Mannan', 'Galactan')
           and comp('s50', c) > 1.), 'AD conversion of dissolved organics not uniform'
assert all(abs(ad_consumed.get(c, 0.)) < 1e-6 for c in ('Lignin', 'Glucan', 'Xylan', 'Arabinan', 'Mannan', 'Galactan', 'Ash'))
ad_other = sum(v for c, v in ad_consumed.items() if v > 0 and c not in BOD_F and c != 'Water')
bg_mol = {c: m / MW[c] for c, m in COMP['biogas'].items() if m > 0}
ch4_wet = 100 * bg_mol['CH4'] / sum(bg_mol.values())
co2_wet = 100 * bg_mol['CO2'] / sum(bg_mol.values())
ch4_dry = 100 * bg_mol['CH4'] / (sum(bg_mol.values()) - bg_mol['Water'])
k_ch4_total = KC['t_ch4'][0] / k['split']
elec_m = {'WWT (WWTC)': power('WWTC'), 'Pressure filter (S401)': power('S401'), 'Feed handling (U101)': power('U101'),
          'Pellet trains': power('D_PLT1', 'U_PLT1', 'U_PLT2', 'U_PLT3', 'U_PLT4', 'U_PLT5', 'U_PLT6'),
          'Fermenter agitation + pumps': U['R337']['power_consumption_kW'] - DR['R337']['Disc mill power']}
lig_sol = comp('s74', 'SolubleLignin')
lig_left = comp('s74', 'Lignin') / comp('corn_stover', 'Lignin')
FC = kms['carbon fractions']
k_feed = {FC[f'G{r}'].value: FC[f'I{r}'].value for r in range(11, 75) if FC[f'G{r}'].value}
LH = kms['LHVs']
assert 'Scenario 2' in LH['N3'].value
k_pel = {LH[f'N{r}'].value: LH[f'O{r}'].value for r in range(10, 26) if LH[f'N{r}'].value}
k_xyl_left = k_pel['XYLAN'] / k_feed['XYLAN']
k_gluc_left = k_pel['CELLULOS'] / k_feed['CELLULOS']
assert abs(k['pel'] - K_PEL) < 1e-6 and abs(k_dry_pel - K_PEL_INSOL) < 1e-6
pel_sol_m = dry_pel - pel_insol
pel_water_frac = comp('PLT_pellet_bagged', 'Water') / F('PLT_pellet_bagged')
liq_m = (comp('PLT_pellet_bagged', 'Water') + pel_sol_m) / F('PLT_pellet_bagged')
xyl_pel = comp('PLT_pellet_bagged', 'Xylan') / comp('corn_stover', 'Xylan')
split_m = ch4_split / comp('biogas', 'CH4')
beer_resid_k = ferm_liq_k + KC['scrbot'][0] - KC['beer'][0]
assert abs(F('s74') + F('s28') - F('s33')) < 1e-6   # model beer = fermenter liquid + scrubber bottoms exactly
kubis_dry_ch4 = 100 * KC['ch4pct'][0] / (100 - KC['bg_water'][0])
fresh = F('water_for_solids_loading') + F('makeup_process_water')
assert abs(F('makeup_RO_water') - F('cooling_tower_makeup_water') - F('makeup_water')) < 0.01
assert abs(F('s71') - F('makeup_process_water') - comp('s68', 'Water')) < 0.01   # process water = make-up + recycled s68 water
mvr_eff = DR['T6_LiveSteamRec_Compressor']['Driver efficiency']
mvr_shaft = power('T6_LiveSteamRec_Compressor') * mvr_eff
cin_csl_m = carbon('CSL')
dem_m = ELEC['sum_unit_power_consumption_kW'] - turb_comp - power('U101')
mass_other = mass_gap_total - unit_gap['BT'][0] - unit_gap['D_PLT1'][0]


def tri(kind):
    return {'match': 'Matches', 'sci': 'Works as intended; different input or design (science)',
            'code': 'To check: possible code issue', 'kubis': 'Kubis-internal', 'nk': 'No Kubis value'}.get(kind, kind)


# ---- the section-by-section input/output table (raw numbers)
M = RUN
SIO = [
    ('1. Feedstock and cotreatment', [
        ('S01', 'Corn stover (wet)', 'kg/h', k['feed'], k['feed_src'], F('corn_stover'), f'{M} corn_stover', 'Same feed.', 'match'),
        ('S02', 'Corn stover (dry)', 'kg/h', k['dry'], k['dry_src'], DRY, f'{M} corn_stover minus water', '', 'match'),
        ('S03', 'Feed moisture', '%', k['moist'], k['moist_src'], 100 * comp('corn_stover', 'Water') / F('corn_stover'),
         f'{M} corn_stover', '', 'match'),
        ('S04', 'Wet disc mill power', 'kW', *ELEC_K['Cotreatment'], DR['R337']['Disc mill power'], f"{M} R337 'Disc mill power'",
         f"Model: {_MILL_MJ_KG} MJ/kg x {_MILL_BASIS_KG:,.0f} kg/h {_MILL_BASIS} (cbp_reactor.py); Kubis used insoluble solids.",
         ('match' if _MILL_MATCHES else 'differs')),
    ]),
    ('2. Slurry and CBP fermentation', [
        ('S10', 'Fermenter throughput', 'kg/h', *KC['ferm_flow'], r337_flow, f'{M} R337 inlets',
         f'Model mixes the slurry to {DRY / F("slurry_mixed"):.1%} total solids ({DRY:,.0f} dry / {F("slurry_mixed"):,.0f} kg/h); '
         f'Kubis to {KC["solids"][0]:.2%} (Fermentors!G42; Appendix A.2, Table 2: 19.5%), so Kubis carries more water. '
         'Kubis stream 106 is the fermenter outlet including its gas (Fermentors!J4).', 'sci'),
        ('S11', 'CSL', 'kg/h', k['csl'], k['csl_src'], F('CSL'), f'{M} CSL',
         f'Both dose 0.64 wt% of the fermenter flow (Kubis {100 * k["csl"] / KC["ferm_flow"][0]:.3f}%, model '
         f'{100 * F("CSL") / F("slurry_mixed"):.3f}% of slurry). But the CSL itself differs: Kubis\'s CSL stream is '
         f'{KC["csl_w"][0]:,.0f} kg/h water ({KC["csl_w"][0] / k["csl"]:.0%}; {KC["csl_w"][1]}, stream STR27 of Scenario 1), while the '
         'model CSL is one lumped species whose formula already contains water (chemicals_new.py: Protein/4 + Water/2 + '
         f"LacticAcid/4 per mol C). By carbon the model doses {cin_csl_m / k['cslC']:.2f}x Kubis (C03).",
         'To check: CSL basis'),
        ('S12', 'Urea to fermentation (UREA1)', 'kg/h', k['urea1'], k['urea1_src'], F('Urea_purchased'), f'{M} Urea_purchased',
         'Same dose per kg of fermenter flow; follows S10.', 'sci'),
        ('S13', 'Urea to anaerobic digestion (UREA2)', 'kg/h', k['urea2'], k['urea2_src'], 0., f'{M}: no urea feed to WWTC/R601',
         f"Not modelled: no urea feed to the digester (Kubis {KC['urea_ad'][0]}, AD table!E6).", 'code', 'GAP'),
        ('S14', 'Ethanol made in the fermenters', 'kg/h', *KC['ferm_eth'], eth_made, f'{M} Ethanol in s73 + s74', '', 'match'),
        ('S15', 'Ethanol titer', 'g/L', *KC['titer'], eth_made / (F('s73') + F('s74')) * 1000., f'{M} ethanol / (s73 + s74), 1 kg/L',
         '', 'match'),
        ('S16', 'Fermentation CO2', 'kg/h', k['co2f'], k['co2f_src'], comp('vent', 'CO2'), f'{M} vent CO2',
         f'CO2 per kg ethanol: model {co2_per_eth_m:.3f}, Kubis {co2_per_eth_k:.3f}. Ethanol fermentation alone gives '
         f'{MW["CO2"] / MW["Ethanol"]:.3f} (one CO2 per ethanol), so the model is below that floor. R337 also loses '
         f'{-unit_gap["R337"][1]:,.0f} kg C/h and makes {o2_r337:,.0f} kg/h O2 that no inlet carries (Carbon balance).',
         'To check: R337 reaction stoichiometry'),
        ('S17', 'Number of fermenters', '-', *KC['n_ferm'], DR['R337']['Number of reactors'], f"{M} R337 'Number of reactors'", '', 'match'),
        ('S18', 'Fermenter agitation and pumps', 'kW', *ELEC_K['Agitation'], elec_m['Fermenter agitation + pumps'],
         f'{M} R337 power minus disc mill', 'Not explained yet. Model: BioSTEAM agitator and recirculation-pump correlations for '
         f"{DR['R337']['Number of reactors']:.0f} reactors. Kubis gives one Agitation line with no basis in the workbook.",
         'Not explained yet'),
        ('S19', 'Fermentation + pasteurized-slurry cooling', 'kW', cool['past'][0] + cool['cbp'][0],
         cool['past'][1] + ' + ' + cool['cbp'][1], duty_kW('R337', 'cooling_water', -1), f'{M} R337 cooling_water',
         'The model cools the pasteurized slurry inside R337; Kubis has a separate cooler (STR20). Total cooling matches (S33); '
         'only the split between items differs.', 'sci'),
    ]),
    ('3. Distillation and dehydration', [
        ('S20', 'Fermenter vent gas to scrubber', 'kg/h', *KC['offgas'], F('s73'), f'{M} s73', 'Follows the CO2 (S16).', 'sci'),
        ('S21', 'Scrubber bottoms (to the beer)', 'kg/h', *KC['scrbot'], F('s28'), f'{M} s28 (D401 bottoms)',
         f'Model scrubber water {F("stripping_water"):,.0f} kg/h; Kubis bottoms are {-scrub_gap:,.0f} kg/h larger.', 'sci'),
        ('S22', 'Beer to distillation', 'kg/h', *KC['beer'], F('s33'), f'{M} s33',
         f'Beer = fermenter liquid + scrubber bottoms. Of the {beer_gap:+,.0f} kg/h: scrubber bottoms {scrub_gap:+,.0f} (S21), '
         f'fermenter liquid {ferm_liq_m - ferm_liq_k:+,.0f} (model s74 {ferm_liq_m:,.0f} vs Kubis stream 106 minus vent gas '
         f'{ferm_liq_k:,.0f}). The remaining {beer_resid_k:+,.0f} kg/h is inside Kubis\'s own numbers: stream 106 minus '
         'OFFGAS plus SCRBOT does not equal his BEER. The model closes exactly (s74 + s28 = s33).', 'sci'),
        ('S23', 'Rectifier distillate (92.5 wt% ethanol)', 'kg/h', *KC['dist'], F('T6_live_rect_overhead'),
         f'{M} T6_live_rect_overhead',
         f'Distillate minus sieve product (the sieve regeneration recycle): model {recyc_m:,.0f}, Kubis {recyc_k:,.0f} kg/h.', 'sci'),
        ('S24', 'Molecular sieve product', 'kg/h', *KC['etoh'], F('s39'), f'{M} s39', '', 'match'),
        ('S25', 'Ethanol product', 'kg/h', k['eth'], k['eth_src'], F('ethanol_product'), f'{M} ethanol_product',
         f'Both lose about 1% of the ethanol made (model {eth_made - F("ethanol_product"):,.0f}, Kubis '
         f'{KC["ferm_eth"][0] - k["eth"]:,.0f} kg/h).', 'match'),
        ('S26', 'Steam-recompression (MVR) compressor electricity', 'kW', *KC['mvr'], power('T6_LiveSteamRec_Compressor'),
         f'{M} T6_LiveSteamRec_Compressor power',
         f'Kubis counts {KC["mvr"][0]:,.0f} kW as electricity with no drive loss (drive sized at the same 407 kW, CAPEX!D67). The model '
         f'shaft work is {mvr_shaft:,.0f} kW ({mvr_shaft / KC["mvr"][0] - 1:+.1%}); its electricity divides that by a driver '
         f'efficiency of {mvr_eff}, a BioSTEAM default with no reference (Parameters P107 in the full workbook).',
         'To check: MVR driver efficiency has no source'),
    ]),
    ('4. Steam', [
        ('S30', 'Boiler steam duty', 'kW', *KC['boiler'], DR['BT']['Boiler steam duty (cost basis)'],
         f"{M} BT design result 'Boiler steam duty' (= BT low-pressure steam duty)",
         f'Model users: beer stripper {steam_strip:,.0f} + rectifier {steam_rect:,.0f} + molecular sieve {steam_sieve:,.0f} '
         f'(+ other {steam_other:,.0f}) kW. Without the sieve steam the total is '
         f'{DR["BT"]["Boiler steam duty (cost basis)"] - steam_sieve:,.0f} kW '
         f'({(DR["BT"]["Boiler steam duty (cost basis)"] - steam_sieve) / KC["boiler"][0] - 1:+.1%} vs Kubis). '
         'The sieve steam is an open item (BioSTEAM MolecularSieve approx_duty).', 'code'),
        ('S31', 'Turbine exhaust heat recovered to process steam', 'kW', None, 'no separate duty in Kubis workbooks', q_rec,
         f"{M} T6_TurbineExhaustHRX 'Recovered heat'", 'Feeds the beer-stripper reboiler (Kubis & Lynd 2023 p. 3845).', 'nk',
         'NO KUBIS VALUE'),
        ('S32', 'Natural gas to boiler', 'kg/h', 0., 'Mastersheet!E114 blank: none in Scenario II', F('natural_gas'), f'{M} natural_gas',
         f'Fuel needed = {DR["BT"]["Boiler steam duty (cost basis)"]:,.0f} kW / 0.80 boiler efficiency (BioSTEAM default) = '
         f'{fuel_need_kW:,.0f} kW. Biogas to the boiler gives {biogas_fuel_kW:,.0f} kW ({comp("BiogasSplit_to_boiler", "CH4"):,.0f} '
         f'kg/h CH4 x 50 MJ/kg). Natural gas covers the rest. Kubis S2 buys none; his 0.97 boiler efficiency (OPEX!B12) is '
         'not used in S2.', 'sci', 'GAP'),
        ('S33', 'Total cooling-water duty', 'kW', *cool['tot'], ct_kW, f'{M} CT', '', 'match'),
        ('S34', 'Cooling-water circulation', 'kg/h', *KC['cw2'], DR['CT']['Flow rate'] * 18.015, f'{M} CT Flow rate x 18.015',
         f'Kubis OPEX!D45 gives {KC["cw"][0]:,.0f} kg/h for S2 (equal to his S1 value).', 'kubis'),
    ]),
    ('5. Solids separation and pellets', [
        ('S40', 'Press cake (pressure-filter solids)', 'kg/h', *KC['cake'], F('s47'), f'{M} s47',
         f'Model leaves less fibre unconverted: xylan in the pellets is {xyl_pel:.1%} of feed xylan (Kubis {k_xyl_left:.1%}); '
         f'{lig_sol:,.0f} kg/h lignin solubilized ({1 - lig_left:.1%}; Kubis none). See Composition.', 'sci'),
        ('S41', 'Solids lost to the dryer exhaust', 'kg/h', 0., 'not in Kubis', dryer_loss, f'{M} PLT_dryer_hot_air solids',
         f'{dryer_loss / cake_dry:.1%} of the dry solids fed to the dryer.', f'To check: source of the {dryer_loss / cake_dry:.0%} dryer loss', 'GAP'),
        ('S42', 'Fuel pellets (wet)', 'kg/h', k['pel'], k['pel_src'], F('PLT_pellet_bagged'), f'{M} PLT_pellet_bagged',
         'Less insoluble solids (S43) with more liquid per kg (S44).', 'sci'),
        ('S43', 'Fuel pellets, insoluble solids', 'kg/h', k_dry_pel,
         f"{k['pel_src']} x (1 - {k['pelw_src'].split()[-1]}) (insoluble solids; LHVs!O7 sums them to {LH['O7'].value:,.0f})", pel_insol,
         f'{M} PLT_pellet_bagged insolubles (structural carbohydrates, lignin, acetate, protein, ash, cell mass, sludge)',
         'Component by component on the Composition sheet.', 'sci'),
        ('S44', 'Pellet liquid fraction (water + solubles)', 'kg/kg', k['pelw'], k['pelw_src'], liq_m,
         f'{M} PLT_pellet_bagged (water + solubles) / total',
         f"The model sets the pellet's water fraction ({pel_water_frac:.4f}) equal to Kubis's liquid fraction, which also holds "
         f'solubles; the model then carries {pel_sol_m:,.0f} kg/h solubles on top.',
         'To check: pellet_train.py maps the Kubis liquid fraction to water only'),
        ('S45', 'Pellet dryer natural gas', 'kg/h', 0., 'no dryer fuel in Kubis', F('PLT_dryer_natural_gas'),
         f'{M} PLT_dryer_natural_gas', 'Model dryers burn natural gas; Kubis lists no dryer fuel (OPEX rows 34-64).', 'sci', 'GAP'),
        ('S46', 'Pellet production power', 'kW', *ELEC_K['Pellet Production'], elec_m['Pellet trains'], f'{M} D_PLT1, U_PLT1-6', '', 'sci'),
        ('S47', 'Pressure filter power', 'kW', *ELEC_K['Air-Filter Pressing'], elec_m['Pressure filter (S401)'], f'{M} S401',
         f"Not explained yet. Model: BioSTEAM pressure-filter power. Kubis: drying and pressing air compressors "
         f"({KC['air2'][0]:,.0f} and {KC['air3'][0]:,.0f} kg/h air, CAPEX!D82:D83).", 'Not explained yet'),
    ]),
    ('6. Anaerobic digestion', [
        ('S50', 'AD feed', 'kg/h', *KC['adfeed'], F('s50'), f'{M} s50',
         f'AD feed = stillage minus press cake; the smaller beer (S22, {beer_gap:+,.0f} kg/h, mostly water) carries through.', 'sci'),
        ('S51', "AD feed BOD (Kubis's method)", 'kg/h', *KC['adbod'], bod_m,
         f"{M} s50 x Kubis 'BOD' sheet factors (ethanol, sugars, extract, acetic, lactic)", '', 'sci'),
        ('S52', "Organics digested that Kubis's BOD list leaves out", 'kg/h', None, "not counted in Kubis 'BOD' sheet", ad_other,
         f'{M} s50 minus R601 outlets, components outside the BOD list',
         f'Model R601 converts {ad_conv:.0%} of every dissolved organic, including CSL, xylitol, soluble lignin, furfural and HMF.',
         'nk', 'NO KUBIS VALUE'),
        ('S53', 'Biogas (wet)', 'Nm3/h', *KC['biogas'], biogas_kmol * 22.414, f'{M} biogas, 22.414 Nm3/kmol',
         'More biogas from a smaller BOD load because of S52.', 'sci'),
        ('S54', 'CH4 in biogas (wet)', 'vol%', *KC['ch4pct'], ch4_wet, f'{M} biogas',
         f"Both wet. Water vapour: Kubis {KC['bg_water'][0]:.1f} vol% (BOD!N100), model {100 * bg_mol['Water'] / sum(bg_mol.values()):.1f}%. "
         f'Dry basis: Kubis CH4 {kubis_dry_ch4:.1f}%, model {ch4_dry:.1f}%.',
         'sci'),
        ('S55', 'CO2 in biogas (wet)', 'vol%', *KC['co2pct'], co2_wet, f'{M} biogas', '', 'sci'),
        ('S56', 'AD effluent', 'kg/h', k['rec'], k['rec_src'], F('AD_wastewater_discharge'), f'{M} AD_wastewater_discharge',
         'Kubis recycles it to the process (RECWATC); the model discharges it. See Water balance.', 'sci', 'DIFFERENT'),
        ('S57', 'WWT power', 'kW', *ELEC_K['Centrifugation'], elec_m['WWT (WWTC)'], f'{M} WWTC',
         "Model keeps BioSTEAM's power for the full NREL wastewater system, not re-derived for AD only (run log line "
         f"{log_line('was NOT independently re-derived for the anaerobic-only system')}); Kubis lists only centrifugation.", 'code'),
    ]),
    ('7. Gas turbine and boiler exhaust', [
        ('S60', 'Biogas fraction to the turbine', '-', k['split'], k['split_src'], split_m, f'{M} BiogasSplit_to_turbine CH4 / biogas CH4 (biogas_boiler_turbine_split.py:111)',
         'Kubis paper says 39%; his Mastersheet uses 0.38.', 'kubis'),
        ('S61', 'CH4 to the turbine', 'kg/h', *KC['t_ch4'], ch4_turbine, f'{M} T6_BiogasTurbine_cleaned_fuel',
         f'Model biogas holds {comp("biogas", "CH4"):,.0f} kg/h CH4 (Kubis {k_ch4_total:,.0f} = J3 / 0.38). 39% split = '
         f'{ch4_split:,.0f}; the turbine burns a separate fuel feed with {ch4_turbine:,.0f} ({ch4_turbine / ch4_split - 1:+.1%}).',
         'code'),
        ('S62', 'Turbine air feed', 'kg/s', *KC['t_air'], F('BiogasTurbine_combustion_air') / 3600., f'{M} BiogasTurbine_combustion_air', '', 'match'),
        ('S63', 'Turbine inlet temperature', 'C', *KC['t_tit'], S['BiogasTurbine_flue_gas']['T_K'] - 273.15, f'{M} BiogasTurbine_flue_gas',
         'More fuel in about the same air (S61, S62).', 'sci'),
        ('S64', 'Turbine exhaust temperature', 'C', *KC['t_tex'], S['BiogasTurbine_exhaust']['T_K'] - 273.15, f'{M} BiogasTurbine_exhaust',
         'Follows S63.', 'sci'),
        ('S65', 'Turbine exhaust gas', 'kg/s', *KC['t_exh'], F('BiogasTurbine_exhaust') / 3600., f'{M} BiogasTurbine_exhaust', '', 'sci'),
        ('S66', 'Turbine net power', 'kW', -KC['t_net'][0], KC['t_net'][1] + ' (sign flipped)', net_turbine,
         f"{M} BiogasTurbine_Expander 'Package net electric power'", 'Follows S61.', 'sci'),
        ('S67', 'Turbine thermal efficiency (50 MJ/kg CH4)', '-', *KC['t_eff'], net_turbine * 3.6 / (ch4_turbine * 50.),
         f'{M} net kW x 3.6 / (CH4 x 50)', '', 'match'),
        ('S68', 'Turbine exhaust CO2', 'kg/h', k['co2t'], k['co2t_src'], comp('BiogasTurbine_exhaust_cooled', 'CO2'),
         f'{M} BiogasTurbine_exhaust_cooled', 'Follows S61.', 'sci'),
        ('S69', 'Boiler exhaust CO2', 'kg/h', k['co2b'], k['co2b_src'], comp('emissions', 'CO2'), f'{M} emissions',
         f'Includes {F("natural_gas") / MW["CH4"] * MW["CO2"]:,.0f} kg/h from natural gas (S32).', 'sci'),
    ]),
    ('8. Plant electricity', [
        ('S70', 'Electricity demand (excl. turbine compressors and feed handling)', 'kW', k['edem'], k['edem_src'], dem_m,
         f'{M} consumption minus turbine compressors and U101',
         f'Kubis removes his {KC["wfeed"][0]:,.0f} kW feed handling from this total (Elec.!X42 = X41 - X25), so the model\'s '
         f'{elec_m["Feed handling (U101)"]:,.0f} kW U101 is left out too. Main differences: WWT {elec_m["WWT (WWTC)"]:,.0f} vs '
         f'{ELEC_K["Centrifugation"][0]:,.0f} kW (S57), pressure filter {elec_m["Pressure filter (S401)"]:,.0f} vs '
         f'{ELEC_K["Air-Filter Pressing"][0]:,.0f} (S47); fermenter agitation is lower in the model and offsets part of it (S18).', 'sci'),
        ('S71', 'Electricity production', 'kW', -k['eprod'], k['eprod_src'] + ' (sign flipped)', net_turbine, f'{M} turbine net', 'S66.', 'sci'),
        ('S72', 'Net electricity import', 'kW', k['enet'], k['enet_src'], net_kW, f'{M} net consumption / 8410',
         f'Model demand incl. U101 minus S71 (Kubis excludes feed handling, S70).', 'sci'),
    ]),
]
assert len({r[0] for _, rows_ in SIO for r in rows_}) == sum(len(rows_) for _, rows_ in SIO)

# ---- composition: feed and pellets (Kubis component -> model chemical, by role)
FEED_MAP = [('Cellulose / glucan', 'CELLULOS', 'Glucan'), ('Xylan', 'XYLAN', 'Xylan'), ('Arabinan', 'ARABINAN', 'Arabinan'),
            ('Galactan', 'GALACTAN', 'Galactan'), ('Mannan', 'MANNAN', 'Mannan'), ('Lignin', 'LIGNIN', 'Lignin'),
            ('Acetate', 'ACETATE', 'Acetate'), ('Protein', 'PROTEIN', 'Protein'), ('Ash', 'ASH', 'Ash'),
            ('Extractives', 'EXTRACT', 'Extract'), ('Sucrose', 'SUCROSE', 'Sucrose'), ('Water', 'H2O', 'Water')]
PEL_MAP = [('Cellulose / glucan', 'CELLULOS', 'Glucan'), ('Xylan', 'XYLAN', 'Xylan'), ('Arabinan', 'ARABINAN', 'Arabinan'),
           ('Galactan', 'GALACTAN', 'Galactan'), ('Mannan', 'MANNAN', 'Mannan'), ('Lignin', 'LIGNIN', 'Lignin'),
           ('Acetate', 'ACETATE', 'Acetate'), ('Protein', 'PROTEIN', 'Protein'), ('Ash', 'ASH', 'Ash'),
           ('CBP cell mass (Kubis ZYMO / model C_thermocellum)', 'ZYMO', 'C_thermocellum'),
           ('Kubis CPROTEIN (no model counterpart)', 'CPROTEIN', None), ('Model AD sludge (WWTsludge)', None, 'WWTsludge')]
pel_mapped = {m for _, _, m in PEL_MAP if m} | {'Water'}
pel_solubles = sum(v for c, v in COMP['PLT_pellet_bagged'].items() if c not in pel_mapped)
assert abs(sum(COMP['PLT_pellet_bagged'].get(m, 0.) for _, _, m in PEL_MAP if m) + pel_solubles
           + comp('PLT_pellet_bagged', 'Water') - F('PLT_pellet_bagged')) < 1e-6
assert abs(sum(v for kk, v in k_pel.items() if v) - LH['O7'].value) < 1e-6   # Kubis LHVs!O7 = sum of the listed solids


# ================================================================ sheet writers
def new_sheet(wbx, name, title, subtitle, widths):
    if name in wbx.sheetnames:
        del wbx[name]
    ws = wbx.create_sheet(name)
    ws['A1'] = title
    ws['A1'].font = Font(bold=True, size=13)
    ws['A2'] = subtitle
    ws['A2'].alignment = Alignment(wrap_text=True, vertical='top')
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(widths))
    ws.row_dimensions[2].height = 64
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + i)].width = w
    ws.freeze_panes = 'A5'
    return ws


def table_header(ws, row, labels):
    for i, lab in enumerate(labels, 1):
        c = ws.cell(row, i, lab)
        c.font = BOLD
        c.fill = KAY_FILL if lab.startswith('Kay') else NEW_SHEET_FILL
        c.alignment = Alignment(wrap_text=True, vertical='top')


WRAP = Alignment(wrap_text=True, vertical='top')
CMP_HEAD = ['ID', 'Item', 'Unit', 'Kubis Scenario II', 'Kubis source', 'Model (2026-11-09 run)', 'Model source',
            'Δ (model − Kubis) / Kubis', 'Status', 'Why they differ', 'Kay verdict', 'Kay note']


def cmp_row(ws, r, ID, item, unit, kv, ksrc, mv, msrc, note='', status=None, fmt='#,##0.0', c0=1):
    """Kubis vs model row starting at column c0: ID, item, unit, Kubis, source, model, source, Δ, status, note, Kay x2."""
    col = lambda i: c0 + i - 1
    L = lambda i: chr(64 + col(i))
    for i, v in enumerate([ID, item, unit, kv, ksrc, mv, msrc], 1):
        ws.cell(r, col(i), v)
    for i in (4, 6):
        if isinstance(ws.cell(r, col(i)).value, (int, float)):
            ws.cell(r, col(i)).number_format = fmt
            ws.cell(r, col(i)).font = BLUE
    D, Fc, H = f'{L(4)}{r}', f'{L(6)}{r}', f'{L(8)}{r}'
    ws.cell(r, col(8), f'=IF(AND(ISNUMBER({D}),ISNUMBER({Fc})),IF({D}=0,"",({Fc}-{D})/{D}),"")').number_format = '+0.0%;-0.0%;0.0%'
    ws.cell(r, col(9), status or f'=IF({H}="","n/a",IF(ABS({H})<=0.01,"MATCH",IF(ABS({H})<=0.1,"WITHIN 10%","GAP >10%")))')
    ws.cell(r, col(10), note)
    for i in (5, 7, 10):
        ws.cell(r, col(i)).alignment = WRAP


def add_balance_sheets(wbx):
    # ---- Section I-O
    so = new_sheet(wbx, 'Section I-O', 'Section-by-section inputs and outputs: Kubis Scenario II vs model (raw numbers, no costs)',
                   'Kubis: TEA_Mastersheet_6.22.23.xlsx and TEA_Economics_6.22.23.xlsm (Scenario 2 cells; each source next to its value). '
                   'Model: 2019 ethanol run recorded 2026-11-09 14:53. Status: MATCH within 1%, WITHIN 10%, GAP over 10%. '
                   "Triage follows Kay's rule: either the code is not doing what it should (to check), or it is and the inputs or design "
                   'differ (science). Kubis has no full stream table outside Aspen, so only the flows his workbooks report are compared.',
                   [6, 42, 8, 15, 42, 15, 40, 11, 12, 70, 30, 12, 30])
    table_header(so, 4, ['ID', 'Item', 'Unit', 'Kubis Scenario II', 'Kubis source', 'Model (2026-11-09 run)', 'Model source',
                         'Δ (model − Kubis) / Kubis', 'Status', 'Why they differ', 'Proposed triage', 'Kay verdict', 'Kay note'])
    r = 5
    for section, rows_ in SIO:
        so.cell(r, 1, section).font = Font(bold=True, size=12)
        r += 1
        for row in rows_:
            ID, item, unit, kv, ksrc, mv, msrc, why, kind = row[:9]
            status = row[9] if len(row) > 9 else None
            fmt = '#,##0.000' if unit in ('-', 'kg/kg') else '#,##0.00' if unit in ('vol%', '%', 'g/L', 'kg/s') else '#,##0'
            cmp_row(so, r, ID, item, unit, kv, ksrc, mv, msrc, why, status, fmt)
            so.cell(r, 11, tri(kind)).alignment = WRAP
            for c in (12, 13):
                so.cell(r, c).fill = KAY_FILL
            r += 1
        r += 1

    # ---- Composition
    cs = new_sheet(wbx, 'Composition', 'Stream composition: feedstock and fuel pellets (kg/h)',
                   "Kubis feed: 'carbon fractions' column I (stream FEED, 6.28.22). Kubis pellets: 'LHVs' column O (stream 132, Scenario 2, "
                   "10.23.21); that list holds insoluble solids only, and LHVs!O7 is their sum. Model: run record 2026-11-09. Kubis and model "
                   'components are matched by role; the cell-mass and sludge rows are not one-to-one.',
                   [44, 14, 14, 14, 11, 60])
    table_header(cs, 4, ['Component', 'Kubis kg/h', 'Model kg/h', 'Model − Kubis', 'Δ %', 'Note'])
    r = 5
    cs.cell(r, 1, 'Feedstock').font = BOLD
    r += 1
    first = r
    for lab, kc, mc in FEED_MAP:
        cs.cell(r, 1, lab)
        cs.cell(r, 2, k_feed[kc])
        cs.cell(r, 3, comp('corn_stover', mc))
        r += 1
    cs.cell(r, 1, 'Total').font = BOLD
    cs.cell(r, 2, f'=SUM(B{first}:B{r - 1})')
    cs.cell(r, 3, f'=SUM(C{first}:C{r - 1})')
    cs.cell(r, 6, f"Kubis FEED total 'carbon fractions'!I6 = {FC['I6'].value:,.1f}; model corn_stover {F('corn_stover'):,.1f}")
    feed_rows = (first, r)
    r += 2
    cs.cell(r, 1, 'Fuel pellets').font = BOLD
    r += 1
    first = r
    notes = {
        'Glucan': f"Pellet glucan is {comp('PLT_pellet_bagged', 'Glucan') / comp('corn_stover', 'Glucan'):.1%} of feed glucan; "
                  f'Kubis pellets hold {k_gluc_left:.1%} of his feed cellulose.',
        'Xylan': f'Pellet xylan is {xyl_pel:.1%} of feed xylan; Kubis pellets hold {k_xyl_left:.1%} (88% solubilization, '
                 'Appendix A.2, Table 2).',
        'Lignin': f'Model solubilizes {lig_sol:,.0f} kg/h ({1 - lig_left:.1%}) of lignin in CBP; Kubis none (LGNSOL = 0).',
        'Acetate': f"Model releases all feed acetate as acetic acid in CBP; Kubis keeps {k_pel['ACETATE'] / k_feed['ACETATE']:.1%} in the solids.",
        'C_thermocellum': 'Cell mass made in CBP.',
        'WWTsludge': 'Model adds the AD sludge to the pellet line.',
    }
    for lab, kc, mc in PEL_MAP:
        cs.cell(r, 1, lab)
        cs.cell(r, 2, k_pel.get(kc) if kc else None)
        cs.cell(r, 3, COMP['PLT_pellet_bagged'].get(mc, 0.) if mc else None)
        cs.cell(r, 6, notes.get(mc, ''))
        r += 1
    cs.cell(r, 1, 'Insoluble solids, total').font = BOLD
    cs.cell(r, 2, f'=SUM(B{first}:B{r - 1})')
    cs.cell(r, 3, f'=SUM(C{first}:C{r - 1})')
    cs.cell(r, 6, f"Kubis LHVs!O7 = {LH['O7'].value:,.1f}; Kubis Mastersheet E75 x (1 - E76) = {k_dry_pel:,.1f}.")
    ins_row = r
    r += 1
    cs.cell(r, 1, 'Liquid: solubles (model)')
    cs.cell(r, 3, pel_solubles)
    cs.cell(r, 6, 'Extract, sugars, acids, urea, CSL and other dissolved species. Kubis gives only the total liquid (next row).')
    r += 1
    cs.cell(r, 1, 'Liquid: water (model) / water + solubles (Kubis)')
    cs.cell(r, 2, k['pel'] - k_dry_pel)
    cs.cell(r, 3, comp('PLT_pellet_bagged', 'Water'))
    cs.cell(r, 6, "Kubis: E75 x E76 (his liquid fraction, water + solubles). The model sets its water to that fraction (S44).")
    r += 1
    cs.cell(r, 1, 'Pellets, total').font = BOLD
    cs.cell(r, 2, k['pel'])
    cs.cell(r, 3, f'=C{ins_row}+C{r - 2}+C{r - 1}')
    cs.cell(r, 6, f"Kubis Mastersheet!E75. His insoluble-solids list (LHVs!O7) plus E75 x E76 gives "
                  f"{LH['O7'].value + k['pel'] - k_dry_pel:,.1f}.")
    pel_rows = (first, r)
    for a, b in (feed_rows, pel_rows):
        for rr in range(a, b + 1):
            if cs.cell(rr, 1).value:
                cs.cell(rr, 4, f'=IF(AND(ISNUMBER(B{rr}),ISNUMBER(C{rr})),C{rr}-B{rr},"")')
                cs.cell(rr, 5, f'=IF(AND(ISNUMBER(B{rr}),ISNUMBER(C{rr})),IF(B{rr}=0,"",(C{rr}-B{rr})/B{rr}),"")')
                for c in (2, 3, 4):
                    cs.cell(rr, c).number_format = '#,##0.0'
                cs.cell(rr, 5).number_format = '+0.0%;-0.0%;0.0%'
                cs.cell(rr, 6).alignment = WRAP
    r += 2
    cs.cell(r, 1, 'Where the model pellet line loses solids (kg/h, dry)').font = BOLD
    r += 1
    assert abs(F('s47') - comp('s47', 'Water') + F('sludge') - comp('sludge', 'Water') - cake_dry) < 1e-6
    for lab, v in (('Dry solids in the press cake (s47)', F('s47') - comp('s47', 'Water')),
                   ('+ AD sludge dry solids added', F('sludge') - comp('sludge', 'Water')),
                   ('Dry solids fed to the dryers (PLT_mixed_cake)', cake_dry),
                   ('- lost to the dryer exhaust air', -dryer_loss),
                   ('Dry pellets', dry_pel)):
        cs.cell(r, 1, lab)
        cs.cell(r, 3, v).number_format = '#,##0.0'
        r += 1

    # ---- Boundary streams
    bs = new_sheet(wbx, 'Boundary streams', 'Model boundary streams (2026-11-09 run)',
                   'Every stream that enters or leaves the 2019 ethanol flowsheet with non-zero flow (source or sink is None in the run '
                   'record). Carbon from chemicals_new.py formulas. Plant air, fire water, CIP and the feedwater-preheater diagnostic pass '
                   'through unchanged.', [42, 8, 16, 16, 16, 30])
    table_header(bs, 4, ['Stream', 'In/Out', 'Mass (kg/h)', 'Water (kg/h)', 'Carbon (kg C/h)', 'Connected unit'])
    r = 5
    tot = {}
    for tag, group in (('In', feeds), ('Out', prods)):
        first = r
        for s in sorted(group, key=lambda s: -s['F_mass_kg_per_hr']):
            for c, v in enumerate((s['ID'], tag, s['F_mass_kg_per_hr'], COMPI.get(s['index'], {}).get('Water', 0.),
                                   carbon_i(s['index']), s['sink'] if tag == 'In' else s['source']), 1):
                bs.cell(r, c, v)
            for c in (3, 4, 5):
                bs.cell(r, c).number_format = '#,##0.0'
            r += 1
        bs.cell(r, 1, f'Total {tag.lower()}').font = BOLD
        for c, L in ((3, 'C'), (4, 'D'), (5, 'E')):
            bs.cell(r, c, f'=SUM({L}{first}:{L}{r - 1})').number_format = '#,##0.0'
            bs.cell(r, c).font = BOLD
        tot[tag] = r
        r += 2
    bs.cell(r, 1, 'Out − In').font = BOLD
    for c, L in ((3, 'C'), (4, 'D'), (5, 'E')):
        bs.cell(r, c, f'={L}{tot["Out"]}-{L}{tot["In"]}').number_format = '#,##0.0'
    bs.cell(r, 6, 'Located unit by unit on the Carbon balance sheet. Water is made by combustion and used by hydrolysis, '
                  'so it is not expected to close.').alignment = WRAP

    # ---- Carbon balance
    cb = new_sheet(wbx, 'Carbon balance', 'Carbon balance: Kubis Scenario II vs model',
                   "Kubis: TEA_Mastersheet 'Mastersheet' column E (Scenario 2), rows 11-107 and 128-136; his carbon fractions come from the "
                   "Aspen streams on 'carbon fractions'. Model: run record 2026-11-09, carbon from chemicals_new.py formulas. The model turbine "
                   'burns a separate fuel feed (T6_BiogasTurbine_cleaned_fuel) while the real split (BiogasSplit_to_turbine) leaves '
                   'unconnected. Plant totals leave both out, so the turbine exhaust (C15) stands in for the split (row C07).',
                   [7, 40, 10, 16, 40, 16, 40, 12, 13, 60, 12, 30])
    table_header(cb, 4, CMP_HEAD)
    pel_cf_model = carbon('PLT_pellet_bagged') / F('PLT_pellet_bagged')
    rows = [
        ('C01', 'Feedstock carbon', 'kg C/h', k['feedC'], k['feedC_src'], cin_model['corn_stover'], f'{M} corn_stover'),
        ('C02', 'Feedstock carbon fraction (wet)', 'g C/g', k['feedCf'], k['feedCf_src'], cin_model['corn_stover'] / F('corn_stover'),
         f'{M} corn_stover', '', None, '0.00000'),
        ('C03', 'CSL carbon', 'kg C/h', k['cslC'], k['cslC_src'], cin_model['CSL'], f'{M} CSL',
         f"Carbon fraction of CSL: Kubis {k['cslC'] / k['csl']:.3f} ('carbon fractions'!Y8), model formula "
         f"{cin_model['CSL'] / F('CSL'):.3f} (chemicals_new.py CSL)."),
        ('C04', 'Urea carbon', 'kg C/h', k['ureaC'], k['ureaC_src'], cin_model['Urea_purchased'], f'{M} Urea_purchased',
         'Kubis also feeds 110 kg/h urea to AD (S13).'),
        ('C05', 'Natural gas carbon, boiler', 'kg C/h', 0., 'Mastersheet!E114 blank: none in Scenario II',
         cin_model['natural_gas'], f'{M} natural_gas', 'S32.', 'GAP'),
        ('C06', 'Natural gas carbon, pellet dryer', 'kg C/h', 0., 'no dryer fuel in Kubis', cin_model['PLT_dryer_natural_gas'],
         f'{M} PLT_dryer_natural_gas', 'S45.', 'GAP'),
        ('C07', 'Turbine fuel (separate feed in the model)', 'kg C/h', None, 'inside the plant in Kubis',
         cin_model['T6_BiogasTurbine_cleaned_fuel'], f'{M} T6_BiogasTurbine_cleaned_fuel',
         f"Not in the totals. The real split carries {carbon('BiogasSplit_to_turbine'):,.1f} kg C/h, so the exhaust overstates "
         f'carbon out by {fuel_copy_excess:,.1f} kg C/h.', 'NOT COMPARABLE'),
        ('C08', 'Total carbon in', 'kg C/h', k['inC'], k['inC_src'] + ' (CSL + urea + feedstock)', C_IN, 'C01 + C03 to C06',
         'The model also has fossil carbon in (C05, C06).'),
        ('C10', 'Ethanol', 'kg C/h', k['ethC'], k['ethC_src'], cout_model['ethanol_product'], f'{M} ethanol_product'),
        ('C11', 'Fermentation CO2 (vent)', 'kg C/h', k['fermC'], k['fermC_src'], cout_model['vent'], f'{M} vent', 'S16.'),
        ('C12', 'Fuel pellets', 'kg C/h', k['pelC'], k['pelC_src'], cout_model['PLT_pellet_bagged'], f'{M} PLT_pellet_bagged',
         'S42 to S43.'),
        ('C13', 'Pellet carbon fraction (wet)', 'g C/g', k['pelCf'], k['pelCf_src'] + " (= 'carbon fractions'!O8, Scenario 5 stream)",
         pel_cf_model, f'{M} PLT_pellet_bagged',
         f"The model pellets lost carbon-rich lignin and xylan (Composition); ash is {comp('PLT_pellet_bagged', 'Ash') / F('PLT_pellet_bagged'):.1%} "
         f"of the model pellet vs {k_pel['ASH'] / k['pel']:.1%} for Kubis.", None, '0.00000'),
        ('C14', 'Boiler exhaust CO2', 'kg C/h', k['blrC'], k['blrC_src'], cout_model['emissions'], f'{M} emissions (BT)', 'S69.'),
        ('C15', 'Turbine exhaust CO2', 'kg C/h', k['turbC'], k['turbC_src'], cout_model['BiogasTurbine_exhaust_cooled'],
         f'{M} BiogasTurbine_exhaust_cooled', 'S61.'),
        ('C16', 'Effluent water stream (Kubis RECWATC; model AD effluent)', 'kg C/h', k['othC'], k['othC_src'],
         cout_model['AD_wastewater_discharge'], f'{M} AD_wastewater_discharge',
         f"Kubis recycles it; the model discharges it (S56). The model digester converts {ad_conv:.0%} of each dissolved organic; Kubis "
         f"converts {KC['bodconv'][0]:.0f}% of BOD (AD table!E9)."),
        ('C17', 'Pellet dryer flue gas', 'kg C/h', 0., 'no dryer fuel in Kubis', cout_model['PLT_dryer_emissions'],
         f'{M} PLT_dryer_emissions', 'From C06.', 'GAP'),
        ('C18', 'Pellet dryer exhaust air (entrained solids)', 'kg C/h', 0., 'not in Kubis', cout_model['PLT_dryer_hot_air'],
         f'{M} PLT_dryer_hot_air', 'S41.', 'GAP'),
        ('C19', 'Total carbon out', 'kg C/h', k['outC'], k['outC_src'], C_OUT, 'C10 to C12, C14 to C18'),
        ('C20', 'Out / In', 'fraction', k['ratio'], k['ratio_src'], C_OUT / C_IN, 'C19 / C08',
         'The model gap is located unit by unit below.', None, '0.0000'),
    ]
    r = 5
    for row in rows:
        cmp_row(cb, r, *row)
        r += 1
    r += 1
    cb.cell(r, 1, 'Fractions of feedstock carbon (Kubis rows 128-136)').font = BOLD
    r += 1
    table_header(cb, r, CMP_HEAD)
    r += 1
    for ID, item, krow, klab, sid in (('C30', 'Ethanol', 129, 'Ethanol', 'ethanol_product'),
                                      ('C31', 'Fermentation CO2', 128, 'Ferm-CO2', 'vent'),
                                      ('C32', 'Fuel pellets', 130, 'Fuel Pellets', 'PLT_pellet_bagged'),
                                      ('C33', 'Boiler exhaust', 132, 'Boiler Exhaust', 'emissions'),
                                      ('C34', 'Turbine exhaust', 133, 'Turbine Exhaust', 'BiogasTurbine_exhaust_cooled'),
                                      ('C35', 'Effluent water stream', 136, 'Other', 'AD_wastewater_discharge')):
        assert MS.cell(krow, 2).value == klab, (krow, MS.cell(krow, 2).value, klab)
        cmp_row(cb, r, ID, item + ' / feedstock C', 'fraction', MS.cell(krow, 5).value, f'TEA_Mastersheet_6.22.23.xlsx Mastersheet!E{krow}',
                cout_model[sid] / cin_model['corn_stover'], f'{M} {sid} / corn_stover carbon', '', None, '0.0000')
        r += 1
    r += 1
    cb.cell(r, 1, 'Where the model does not conserve mass or carbon (unit inlets vs outlets, run record)').font = BOLD
    r += 1
    table_header(cb, r, ['Unit', 'Class', 'Mass out − in (kg/h)', 'Carbon out − in (kg C/h)', 'Why', 'Proposed triage', '', '', '', '',
                         'Kay verdict', 'Kay note'])
    r += 1
    first = r
    for uid, (dm, dc) in sorted(unit_gap.items(), key=lambda x: -abs(x[1][0]) - 100 * abs(x[1][1])):
        if abs(dm) < 0.5 and abs(dc) < 0.5:
            continue
        why, triage = WHY.get(uid, ('Small (under 2 kg/h).', 'Negligible'))
        for c, v in enumerate((uid, U[uid]['class'], dm, dc, why, triage), 1):
            cb.cell(r, c, v)
        cb.cell(r, 3).number_format = cb.cell(r, 4).number_format = '#,##0.0'
        cb.cell(r, 5).alignment = cb.cell(r, 6).alignment = WRAP
        for c in (11, 12):
            cb.cell(r, c).fill = KAY_FILL
        r += 1
    cb.cell(r, 1, 'Sum').font = BOLD
    cb.cell(r, 3, f'=SUM(C{first}:C{r - 1})').number_format = '#,##0.0'
    cb.cell(r, 4, f'=SUM(D{first}:D{r - 1})').number_format = '#,##0.0'
    cb.cell(r, 5, f'Equals plant out − in over all boundary streams: mass {mass_gap_total:+,.1f} kg/h, carbon '
                  f'{carbon_gap_total:+,.1f} kg C/h.').alignment = WRAP

    # ---- Energy balance
    eb = new_sheet(wbx, 'Energy balance', 'Energy balance: Kubis Scenario II vs model',
                   "Top: Kubis's LHV energy balance (Mastersheet rows 141-158, column E). The model side applies Kubis's own LHV factors to "
                   'the model flows (feedstock 15.526 MJ/dry kg, ethanol 26.7 MJ/kg, pellets 18.3939 MJ/kg of insoluble solids, natural gas 50 MJ/kg), so '
                   'it compares flows on one yardstick; it is not an enthalpy balance from the model. Bottom: process heat and cooling.',
                   [7, 44, 10, 16, 44, 16, 44, 12, 13, 60, 12, 30])
    table_header(eb, 4, CMP_HEAD)
    r = 5
    for row in E_ROWS:
        cmp_row(eb, r, *row)
        r += 1
    r += 1
    eb.cell(r, 1, 'Process heat (steam) and cooling duties').font = BOLD
    r += 1
    table_header(eb, r, CMP_HEAD)
    r += 1
    for row in H_ROWS:
        cmp_row(eb, r, *row, fmt='#,##0')
        r += 1

    # ---- Water balance
    wsb = new_sheet(wbx, 'Water balance', 'Water balance: Kubis Scenario II vs model',
                    "Kubis has no full water balance outside Aspen; these are the water flows his workbooks report. Model: run record "
                    "2026-11-09 (all boundary streams on 'Boundary streams').", [7, 44, 10, 16, 44, 16, 44, 12, 13, 60, 12, 30])
    table_header(wsb, 4, CMP_HEAD)
    r = 5
    for row in W_ROWS:
        cmp_row(wsb, r, *row, fmt='#,##0')
        r += 1
    r += 1
    wsb.cell(r, 1, 'Flags from the run record').font = BOLD
    r += 1
    for text in W_FLAGS:
        wsb.cell(r, 1, '•')
        wsb.cell(r, 2, text).alignment = WRAP
        wsb.merge_cells(start_row=r, start_column=2, end_row=r, end_column=10)
        wsb.row_dimensions[r].height = 34
        r += 1


# ---- energy rows
feed_lhv, feed_lhv_src = ms(13, 'Corn stover LHV')
eth_lhv, _ = ms(29, 'Ethanol LHV')
ng_lhv = MS['C71'].value
assert 'Natural gas LHV' in MS['A71'].value and ng_lhv == 50
kE = {key: ms(row, lab) for key, row, lab in (('feed', 143, 'Feedstock'), ('eth', 145, 'Ethanol'), ('pel', 146, 'Fuel Pellets'),
                                               ('elec', 149, 'Net Electricty'), ('fer', 158, 'Fractional Energy Recovery'))}
E_feed = feed_lhv * DRY
E_ng = (F('natural_gas') + F('PLT_dryer_natural_gas')) * ng_lhv
E_eth = eth_lhv * F('ethanol_product')
E_pel = KC['pel_lhv'][0] * pel_insol
E_elec = -net_kW * 3.6
FER = (E_eth + E_pel + E_elec - E_ng) / E_feed
fer_resid = FER - kE['fer'][0] - (-E_ng + E_pel - kE['pel'][0] + E_elec - kE['elec'][0] + E_eth - kE['eth'][0]) / E_feed
E_ROWS = [
    ('E01', 'Feedstock (LHV)', 'MJ/h', *kE['feed'], E_feed, f'{feed_lhv} MJ/dry kg ({feed_lhv_src}) x {DRY:,.1f} dry kg/h'),
    ('E02', 'Natural gas (boiler + pellet dryer; negative = used)', 'MJ/h', 0., 'Mastersheet!E144 blank: none in Scenario II', -E_ng,
     f'-{ng_lhv} MJ/kg (Mastersheet!C71) x (natural_gas + PLT_dryer_natural_gas)', 'S32, S45. Sign as in Kubis (Mastersheet!C144).', 'GAP'),
    ('E03', 'Ethanol', 'MJ/h', *kE['eth'], E_eth, f'{eth_lhv} MJ/kg (Mastersheet!E29) x ethanol_product', 'S25.'),
    ('E04', 'Fuel pellets', 'MJ/h', *kE['pel'], E_pel,
     f"{KC['pel_lhv'][0]:.4f} MJ/kg insoluble solids ({KC['pel_lhv'][1]}) x {pel_insol:,.1f} kg/h",
     "S43. Kubis sums component LHVs of his pellet's insoluble solids (LHVs!P7); solubles carry no LHV on either side."),
    ('E05', 'Net electricity (negative = import)', 'MJ/h', *kE['elec'], E_elec, f'-{net_kW:,.1f} kW x 3.6',
     f"S72. The model import includes U101 feed handling ({power('U101'):,.0f} kW); Kubis's excludes his {KC['wfeed'][0]:,.0f} kW."),
    ('E06', 'Fractional energy recovery', 'fraction', *kE['fer'], FER, '(E02 + E03 + E04 + E05) / E01',
     f'Of the {FER - kE["fer"][0]:+.4f}: natural gas {-E_ng / E_feed:+.4f}, pellets {(E_pel - kE["pel"][0]) / E_feed:+.4f}, '
     f'electricity {(E_elec - kE["elec"][0]) / E_feed:+.4f} (of which U101 {-power("U101") * 3.6 / E_feed:+.4f}), ethanol '
     f'{(E_eth - kE["eth"][0]) / E_feed:+.4f}, feed LHV difference {fer_resid:+.4f} (relative to feed).',
     None, '0.0000'),
]
assert abs(FER - kE['fer'][0] - (-E_ng / E_feed + (E_pel - kE['pel'][0]) / E_feed + (E_elec - kE['elec'][0]) / E_feed
                                  + (E_eth - kE['eth'][0]) / E_feed)) < 2e-3   # residual from the 0.06% feed difference
H_ROWS = [
    ('H01', 'Boiler steam duty', 'kW', *KC['boiler'], DR['BT']['Boiler steam duty (cost basis)'], f"{M} BT design result 'Boiler steam duty' (= BT low-pressure steam duty)",
     'S30.'),
    ('H02', 'Turbine exhaust heat recovered to process steam', 'kW', None, 'no separate duty in Kubis workbooks', q_rec,
     f"{M} T6_TurbineExhaustHRX 'Recovered heat'", 'S31.', 'NO KUBIS VALUE'),
    ('H03', 'Beer stripper reboiler, utility steam', 'kW', None, 'Kubis gives only the total (Boilers+Turbines!E6:G6, labelled Boil1 to Boil3)',
     steam_strip, f'{M} T6_LiveStripper', f'Plus {q_rec:,.0f} kW recovered (H02).', 'NO KUBIS VALUE'),
    ('H04', 'Rectifier reboiler steam', 'kW', None, 'total only', steam_rect, f'{M} T6_LiveRectification', '', 'NO KUBIS VALUE'),
    ('H05', 'Molecular sieve steam', 'kW', None, 'total only', steam_sieve, f'{M} U401', 'Open item (S30).', 'NO KUBIS VALUE'),
    ('H10', 'Total cooling-water duty', 'kW', *cool['tot'], ct_kW, f'{M} CT (= sum of unit cooling duties)'),
    ('H11', 'Fermentation + pasteurized-slurry cooling', 'kW', cool['past'][0] + cool['cbp'][0], cool['past'][1] + ' + ' + cool['cbp'][1],
     duty_kW('R337', 'cooling_water', -1), f'{M} R337', 'S19.'),
    ('H12', 'Ethanol product cooler', 'kW', *cool['prod'], duty_kW('H403', 'cooling_water', -1), f'{M} H403 (s39 -> s40)'),
    ('H13', 'Molecular sieve recycle loop', 'kW', *cool['ms'], duty_kW('U401', 'cooling_water', -1), f'{M} U401 cooling_water',
     f"Model U401 cooling is {duty_kW('U401', 'cooling_water', -1) * 3600 / F('s39'):.2f} kJ/kg of sieve product (BioSTEAM "
     'MolecularSieve approx_duty); Kubis cools the regeneration recycle loop. Pairs with the sieve steam (S30).'),
    ('H14', 'Rectifier condenser, to cooling water', 'kW', None, 'Scenario II block has no condenser item (Water!K15 empty)',
     duty_kW('T6_LiveRectification', 'cooling_water', -1), f'{M} T6_LiveRectification cooling_water',
     f'The other 84.2 GJ/h of the condenser makes pasteurization steam (log line {L_COND}).', 'NO KUBIS VALUE'),
    ('H15', 'Filter press air cooler', 'kW', *cool['fp'], 0., 'no counterpart', '', 'NOT MODELLED'),
    ('H16', 'Gas scrubber CO2 flash recycle', 'kW', *cool['dgas'], 0., 'no counterpart', 'Model has no CO2 flash and scrubber recycle loop.', 'NOT MODELLED'),
    ('H17', 'Pasteurization tank', 'kW', *cool['ptank'], 0., 'no counterpart', '', 'NOT MODELLED'),
    ('H18', 'Recycle water cooler', 'kW', *cool['rw'], 0., 'no counterpart (no effluent recycle)', '', 'NOT MODELLED'),
    ('H19', 'Biogas cooler', 'kW', *cool['bg'], 0., 'no counterpart', '', 'NOT MODELLED'),
]
model_cool_units = {u for u in U if u != 'CT' and duty_kW(u, 'cooling_water', -1) > 0}
assert model_cool_units == {'R337', 'H403', 'U401', 'T6_LiveRectification'}, model_cool_units

# ---- water rows
W_ROWS = [
    ('W01', 'Water in the feedstock', 'kg/h', *KC['fw'], comp('corn_stover', 'Water'), f'{M} corn_stover water'),
    ('W02', 'Fresh water drawn', 'kg/h', *KC['mu'], fresh, f'{M} water_for_solids_loading + makeup_process_water',
     f"Kubis Water!E5 gives {KC['mu2'][0]:,.0f} kg/h for S2. Model: solids loading {F('water_for_solids_loading'):,.0f} + process "
     f"make-up {F('makeup_process_water'):,.0f}. Process water already supplies the cooling-tower and boiler make-up, so the "
     f"model's RO purchase ({F('makeup_RO_water'):,.0f} kg/h, equal to those make-ups) is a double count and is left out. The "
     'model draws fresh water for solids loading where Kubis uses recycled water (W03).'),
    ('W03', 'Water recycled to the process', 'kg/h', k['rec'], k['rec_src'], F('recycle_process_water'),
     f'{M} recycle_process_water (rectifier bottoms -> PWC)',
     'Kubis recycles the AD effluent (RECWATC); the model recycles only the rectifier bottoms.', 'DIFFERENT'),
    ('W04', 'Wastewater discharged', 'kg/h', None, 'none: Kubis recycles RECWATC', F('AD_wastewater_discharge'),
     f'{M} AD_wastewater_discharge', 'S56.', 'DIFFERENT'),
    ('W05', 'Cooling-water circulation', 'kg/h', *KC['cw2'], DR['CT']['Flow rate'] * 18.015, f'{M} CT Flow rate x 18.015', 'S34.'),
    ('W06', 'Cooling-tower make-up', 'kg/h', None, 'not reported', F('cooling_tower_makeup_water'), f'{M} cooling_tower_makeup_water',
     f"Evaporation {F('cooling_tower_evaporation'):,.0f} + blowdown {F('cooling_tower_blowdown'):,.0f} kg/h.", 'NO KUBIS VALUE'),
    ('W07', 'Vent-scrubber water', 'kg/h', None, 'not reported (scrubber bottoms S21)', F('stripping_water'), f'{M} stripping_water',
     '', 'NO KUBIS VALUE'),
]
W_FLAGS = [
    f'PWC_CACHE WARN in the run record: cooling-tower and boiler make-up are also counted as process water (BioSTEAM 2.44.3). '
    f"makeup_RO_water ({F('makeup_RO_water'):,.1f} kg/h) equals their sum, so that water appears three times among the boundary feeds (as its own feed, inside process water, and as RO water).",
    f'PWC deletes the {s68_nonwater:,.1f} kg/h of organics that arrive in s68 (Carbon balance).',
    'T6_LiveFeedwaterPreheater_feedwater_in / _preheated (241,329 kg/h) is a diagnostic pass-through, not plant water use.',
]

# ---- full comparison workbook: add the sheets after 'Findings'
add_balance_sheets(wb)
ws = wb['Read me']
ws.cell(3, 2).value = ('2026-10-20 for Kay Glass; model side refreshed 2026-10-27 and again 2026-11-18 (2026-11-09 build). '
                       'Read-only comparison: no model code was changed.')
ws.cell(5, 2).value = ('ethanol_only_mesp_cornstover_kubis_wwt_fork.py run recorded 2026-11-09 14:53 (MESP '
                       f'${K["MESP_USD_per_gal"]:.4f}/gal): baseline_record_ethanol_2019_wwt_splice.json and '
                       'logs/ua_2019_ethanol_2026-11-09.log (same build: TCI and VOC match). The previous model column (2026-10-20 13:43 '
                       'run, MESP $1.4402/gal) is kept to the right of each sheet; green cells were refreshed. Code-constant rows not '
                       "touched by the 2026-11-09 edits keep their earlier reading ('not refreshed' in the change column). Code edited "
                       'after 2026-11-09 (cbp_etj_biorefinery_cornstover_kubis.py 11-17, cellulosic_tea_etj_kubis.py 11-16) is not '
                       'reflected until the 2019 build is re-run.')
ws.cell(12, 2).value = (f'Current build: MESP {K["MESP_USD_per_gal"]:.4f} vs Kubis 1.3355 '
                        f'({(K["MESP_USD_per_gal"] - 1.33547) / 1.33547:+.1%} against the workbook value; '
                        f'{(K["MESP_USD_per_gal"] - 1.34) / 1.34:+.1%} against the paper\'s 1.34). Installed equipment '
                        f'{R["installed_equipment_cost"] / 1e6:.1f}M vs 155.8M ({(R["installed_equipment_cost"] - 155.81e6) / 155.81e6:+.1%}); '
                        f'TCI {R["TCI"] / 1e6:.1f}M vs 292.3M ({(R["TCI"] - 292.31e6) / 292.31e6:+.1%}). Carbon closes at '
                        f'{C_OUT / C_IN:.3f} (Kubis {k["ratio"]:.3f}); cooling duty {ct_kW / 1000:.1f} vs {cool["tot"][0] / 1000:.1f} MW.')
ws.cell(13, 2).value = ('Open: F01 (Kubis DCF double-counts loan interest), F03 disc mill capital, F06 pellets '
                        f'{pel_gap:+.0%}, F07 boiler steam {DR["BT"]["Boiler steam duty (cost basis)"] / 1000:.0f} vs {KC["boiler"][0] / 1000:.0f} MW, F08 WWT power, '
                        'F10 turbine fuel. New: carbon lost in PWC, R337 and R601; combustion O2 created in BT and the pellet dryer; '
                        'fresh solids-loading water where Kubis recycles (Section I-O, Carbon balance, Water balance).')
ws.cell(15, 2).value = 'GHG, Scenarios I and III-V, the 2024-cost fork, saf_config_a/b, uncertainty inputs, enthalpy balance (Kubis has only LHV).'
ws.cell(17, 2).value = 'Formulas recalculated with LibreOffice after the 2026-11-18 refresh.'
for name in ('Boundary streams', 'Water balance', 'Energy balance', 'Carbon balance', 'Composition', 'Section I-O'):
    wb.move_sheet(name, offset=wb.sheetnames.index('Findings') + 1 - wb.sheetnames.index(name))
NEW_SHEETS = ('Section I-O', 'Composition', 'Carbon balance', 'Energy balance', 'Water balance', 'Boundary streams')
ws.cell(6, 2).value = ' | '.join(n + (' (new 2026-11-18, no costs)' if n in NEW_SHEETS else '') for n in wb.sheetnames if n != 'Read me')
assert n_not_refreshed['Results'] == 1 and n_not_refreshed['Parameters'] == 87, n_not_refreshed
wb.save(OUT)

# ---- mass and energy workbook for Dr. Shi (no costs)
from openpyxl import Workbook
me = Workbook()
rm = me.active
rm.title = 'Read me'
rm.column_dimensions['A'].width = 22
rm.column_dimensions['B'].width = 120
cb_sum = sum(1 for _, rows_ in SIO for _ in rows_)
match_max = max(abs(F('corn_stover') / k['feed'] - 1), abs(F('ethanol_product') / k['eth'] - 1), abs(ct_kW / cool['tot'][0] - 1))
for i, (a, b) in enumerate((
    ('Title', 'Mass and energy balance check: Kubis & Lynd 2023 Scenario II vs the 2019 ethanol validation model'),
    ('Prepared', '2026-11-18 for Kay Glass. Raw flows and duties only; no costs.'),
    ('Kubis basis', 'TEA_Mastersheet_6.22.23.xlsx and TEA_Economics_6.22.23.xlsm (Scenario 2 cells). His full stream table and enthalpy '
                    'balance are only in the Aspen file; these workbooks report only selected flows and duties. Each value used is cited next to it.'),
    ('Model basis', f'2019 ethanol build, run recorded 2026-11-09 14:53 (baseline_record_ethanol_2019_wwt_splice.json; '
                    'logs/ua_2019_ethanol_2026-11-09.log).'),
    ('Sheets', f'Section I-O ({cb_sum} rows, 8 plant sections) | Composition (feed and pellets) | Boundary streams (every model '
               'stream entering or leaving) | Carbon balance | Energy balance | Water balance'),
    ('Status', 'MATCH within 1%; WITHIN 10%; GAP over 10%; or set by hand (NO KUBIS VALUE, NOT MODELLED, DIFFERENT, NOT COMPARABLE).'),
    ('Triage', 'Works as intended, different input or design (science) | To check: possible code issue | Kubis-internal | Matches.'),
    ('Headline', f'Feed, ethanol and cooling match within {match_max:.1%}. Carbon closes at {C_OUT / C_IN:.3f} in the model vs '
                 f'{k["ratio"]:.3f} in Kubis. Pellets {pel_gap:+.1%} wet; insoluble solids {(pel_insol - k_dry_pel) / k_dry_pel:+.1%} '
                 f'(more xylan and lignin solubilized, {dryer_loss / cake_dry:.0%} dryer loss). Beer '
                 f'{beer_gap / KC["beer"][0]:+.1%} and AD feed {(F("s50") - KC["adfeed"][0]) / KC["adfeed"][0]:+.1%} (scrubber water explains '
                 f'{scrub_gap / beer_gap:.0%} of the beer gap). Fermentation CO2 is below the ethanol stoichiometric floor (S16, to check). '
                 f'Boiler steam {DR["BT"]["Boiler steam duty (cost basis)"] / KC["boiler"][0] - 1:+.0%} (molecular sieve steam) and '
                 f'{F("natural_gas"):,.0f} kg/h natural gas. Electricity demand '
                 f'{dem_m / k["edem"] - 1:+.0%} on Kubis\'s basis (WWT and pressure-filter power).'),
    ('Model conservation', f'Plant mass out − in {mass_gap_total:+,.0f} kg/h: combustion O2 not drawn from a stream in the boiler '
                           f'({unit_gap["BT"][0]:,.0f}) and the pellet dryer ({unit_gap["D_PLT1"][0]:,.0f}); other units {mass_other:+,.0f} '
                           f'(PWC {unit_gap["PWC"][0]:+,.0f}, R337 {unit_gap["R337"][0]:+,.0f}). Carbon out − in '
                           f'{carbon_gap_total:+,.0f} kg C/h: PWC deletes recycled organics ({unit_gap["PWC"][1]:,.0f}), AD '
                           f'({unit_gap["R601"][1]:,.0f}) and CBP ({unit_gap["R337"][1]:,.0f}) reactions do not close carbon.'),
    ('Colours', 'Blue numbers are read from a source (Kubis cell or run record); yellow columns are for Kay.'),
), 1):
    rm.cell(i, 1, a).font = BOLD
    rm.cell(i, 2, b).alignment = WRAP
add_balance_sheets(me)
me.save(OUT_ME)

print('wrote', OUT)
print('wrote', OUT_ME)
print(f'MESP {K["MESP_USD_per_gal"]:.4f}  carbon out/in {C_OUT / C_IN:.4f} (Kubis {k["ratio"]:.4f})  FER {FER:.4f} (Kubis {kE["fer"][0]:.4f})')
print(f'mass gap {mass_gap_total:+,.1f} kg/h  carbon gap {carbon_gap_total:+,.1f} kg C/h  cooling {ct_kW:,.0f} vs {cool["tot"][0]:,.0f} kW')
