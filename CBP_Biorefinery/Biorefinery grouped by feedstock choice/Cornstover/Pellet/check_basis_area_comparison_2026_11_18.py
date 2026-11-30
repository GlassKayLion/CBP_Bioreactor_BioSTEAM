#!/usr/bin/env python3
"""Independent executable check of Kubis_vs_Model_Area_Comparison_2026-11-18.xlsx.

Usage: python3 -I check_basis_area_comparison_2026_11_18.py OUT_XLSX ASPEN RR KMS KEC [LOG]

Every expected value is re-derived here from the raw sources (Aspen export, run record, Kubis workbooks) with code
written independently of compare_kubis_areas_2026_11_18.py; the workbook (recalculated, data_only=True) is then read
and compared.  Hard assertions = the workbook is consistent with the sources.  'NOTE' lines report checks whose
result is a finding (they do not abort), so the full list is printed in one run.
"""
import json
import re
import sys

from openpyxl import load_workbook
from scipy.optimize import brentq

OUT, ASPEN, RR, KMS, KEC = sys.argv[1:6]
FAILS, NOTES = [], []
NCHK = [0]


def bst_lines(rel):
    """Lines of a BioSTEAM 2.44.3 source file: the installed package if it is 2.44.3, else a local 2.44.3 source copy; None if neither."""
    import importlib.util
    import os
    cands = []
    try:
        from importlib.metadata import version
        ver = version('biosteam')
    except Exception:
        ver = None
    spec = importlib.util.find_spec('biosteam')
    if ver == '2.44.3' and spec is not None and spec.submodule_search_locations:
        cands += [os.path.join(p, rel) for p in spec.submodule_search_locations]
    cands.append(os.path.join('/tmp/bst/biosteam-2.44.3/biosteam', rel))
    for c in cands:
        if os.path.exists(c):
            return open(c).read().splitlines()
    return None


def check(cond, msg):
    NCHK[0] += 1
    if not cond:
        FAILS.append(msg)


def close(a, b, rel=1e-6, ab=1e-6):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= max(ab, rel * max(abs(a), abs(b)))


# ------------------------------------------------------------------ Aspen (own parser)
aw = load_workbook(ASPEN, read_only=True, data_only=True)
mat = [list(r) for r in aw['Material'].iter_rows(values_only=True)]
hdr = 3
NAMES = [str(x) for x in mat[hdr][4:] if x is not None]


def rowidx(label, unit=None):
    return [i for i, r in enumerate(mat) if r[2] == label and (unit is None or r[3] == unit)][0]


rF, rT, rS, rD = rowidx('Mass Flows', 'kg/hr'), rowidx('Temperature', 'C'), rowidx('From'), rowidx('To')
rP, rH, rVF = rowidx('Pressure', 'atm'), rowidx('Enthalpy Flow', 'MMkcal/hr'), rowidx('Mass Vapor Fraction')
# vapor-phase total mass flow (third 'Mass Flows kg/hr' row, under the 'Vapor Phase' header)
rFall = [i for i, r in enumerate(mat) if r[2] == 'Mass Flows' and r[3] == 'kg/hr']
rVhdr = [i for i, r in enumerate(mat) if r[2] == 'Vapor Phase'][0]
rFvap = [i for i in rFall if i > rVhdr][0]
COMPS = []
k = rF + 1
while mat[k][2] != 'Mass Fractions':
    COMPS.append(mat[k][2])
    k += 1
A = {}
for j, n in enumerate(NAMES):
    c = 4 + j
    A[n] = dict(F=mat[rF][c] or 0., T=mat[rT][c], src=None if mat[rS][c] is None else str(mat[rS][c]),
                snk=None if mat[rD][c] is None else str(mat[rD][c]), P=mat[rP][c], H=mat[rH][c], VF=mat[rVF][c],
                Fvap=mat[rFvap][c] or 0.,
                comp={COMPS[i]: (mat[rF + 1 + i][c] or 0.) for i in range(len(COMPS))})


def side(sheet):
    rows = [list(r) for r in aw[sheet].iter_rows(values_only=True)]
    nm = [str(x) for x in rows[3][3:] if x is not None]
    return {n: [rows[i][3 + j] for i in range(4, len(rows))] for j, n in enumerate(nm)}


HEAT, WORK = side('Heat'), side('Work')
KCAL = 4.1868e3 / 3600.         # 1 MMkcal/h -> kW: IT calorie, 1163.0 kW (checked from the turbine identities below)
QKW = {n: abs(v[0]) * 1e6 * 4.1868 / 3600. for n, v in HEAT.items()}
check(abs(1e6 * 4.1868 / 3600. - 1163.0) < 1e-3, 'MMkcal/h conversion')

# ------------------------------------------------------------------ Kubis carbon fractions (row-wise, as his sheet multiplies I*E)
kms = load_workbook(KMS, read_only=True, data_only=True)
kec = load_workbook(KEC, read_only=True, data_only=True)
cf = kms['carbon fractions']
KCF = {}
for r in range(11, 75):
    g = cf.cell(r, 7).value
    if g:
        KCF[g] = cf.cell(r, 5).value or 0.
kfeedC = sum(v * KCF.get(c, 0.) for c, v in A['FEED']['comp'].items())
check(abs(kfeedC - cf['J7'].value) < 0.01, 'Kubis FEED carbon reproduces carbon fractions!J7')


def kC(n):
    return sum(v * KCF[c] for c, v in A[n]['comp'].items() if v)


# ------------------------------------------------------------------ run record (own lookups)
d = json.load(open(RR))
SID = {s['ID']: s for s in d['streams'] if s['ID']}
COMPM = {}
for c in d['stream_components']:
    COMPM.setdefault(c['stream_index'], {})[c['chemical']] = c['mass_kg_per_hr']
UN = {u['ID']: u for u in d['units']}
DRS = {}
for x in d['unit_design_results']:
    DRS.setdefault(x['unit'], {})[x['item']] = x['value']
H = d['tea']['operating_hours_per_year']


def F(s):
    return SID[s]['F_mass_kg_per_hr']


def comp(s):
    return COMPM.get(SID[s]['index'], {})


def TC(s):
    return SID[s]['T_K'] - 273.15


AWT = dict(C=12.011, H=1.008, O=15.999, N=14.007, S=32.06)
FORM = dict(Water='H2O', Ethanol='C2H6O', AceticAcid='C2H4O2', Acetate='C2H4O2', Furfural='C5H4O2', Glycerol='C3H8O3',
            LacticAcid='C3H6O3', SuccinicAcid='C4H6O4', Urea='CH4N2O', HMF='C6H6O3', N2='N2', O2='O2', CH4='CH4', CO2='CO2',
            Glucose='C6H12O6', Xylose='C5H10O5', Sucrose='C12H22O11', Mannose='C6H12O6', Galactose='C6H12O6',
            Arabinose='C5H10O5', Extract='C6H12O6', Lignin='C8H8O3', SolubleLignin='C8H8O3', GlucoseOligomer='C6H10O5',
            GalactoseOligomer='C6H10O5', MannoseOligomer='C6H10O5', XyloseOligomer='C5H8O4', ArabinoseOligomer='C5H8O4',
            C_thermocellum='CH1.8O0.5N0.2', Protein='CH1.57O0.31N0.29S0.007', Glucan='C6H10O5', Xylan='C5H8O4',
            Xylitol='C5H12O5', Arabitol='C5H12O5', CSL='CH2.8925O1.3275N0.0725S0.00175', Arabinan='C5H8O4',
            Mannan='C6H10O5', Galactan='C6H10O5', WWTsludge='CH1.64O0.39N0.23S0.0035')


def cfrac(ch):
    if ch == 'Ash':
        return 0.
    at = {}
    for el, n in re.findall(r'([A-Z][a-z]?)(\d*\.?\d*)', FORM[ch]):
        at[el] = at.get(el, 0.) + (float(n) if n else 1.)
    return AWT['C'] * at.get('C', 0.) / sum(AWT[e] * v for e, v in at.items())


def mC(s):
    return sum(v * cfrac(ch) for ch, v in comp(s).items() if v)


def power(*ids):
    return sum(UN[i]['power_consumption_kW'] for i in ids)


def hu(uid, agent, sign):
    return sum(abs(h['duty_kJ_per_hr']) for h in UN[uid]['heat_utilities'] if h['agent'] == agent
               and h['duty_kJ_per_hr'] * sign > 0) / 3600.


# ------------------------------------------------------------------ workbook
wb = load_workbook(OUT, data_only=True)
wf = load_workbook(OUT, data_only=False)
SHEETS = {'A1': 'A1 Feedstock', 'A2': 'A2 Pretreatment (slurry)', 'A3': 'A3 Bioconversion', 'A4': 'A4 Product recovery',
          'A5': 'A5 Pellets', 'A6': 'A6 Digestion', 'A7': 'A7 Steam and power', 'A8': 'A8 Cooling water air', 'A9': 'A9 Storage'}


def find_rows(ws, col, pred):
    return [r for r in range(1, ws.max_row + 1) if pred(ws.cell(r, col).value)]


def mass_row(ws, kname, mname, role):
    for r in range(1, ws.max_row + 1):
        if ws.cell(r, 1).value != role:
            continue
        c, f = ws.cell(r, 3).value, ws.cell(r, 6).value
        okk = (kname is None and c is None) or (kname is not None and isinstance(c, str) and c.startswith(kname + ' ('))
        okm = (mname is None and f is None) or (mname is not None and isinstance(f, str) and f.startswith(mname + ','))
        if okk and okm:
            return r
    raise KeyError((ws.title, kname, mname, role))


def label_row(ws, text, col=2):
    rows = find_rows(ws, col, lambda v: v == text)
    assert len(rows) == 1, (ws.title, text, rows)
    return rows[0]


def status_of(x):
    if x == '' or x is None:
        return None
    return 'MATCH' if abs(x) <= 0.01 else ('WITHIN 10%' if abs(x) <= 0.1 else 'GAP >10%')


# ---- (1) boundary streams per area, my own lists read off the Aspen From/To rows (calc-only streams excluded)
KIN = {'A2': (['FEED', 'WATER1', 'STR1', 'WATER5'], ['STR4']),
       'A3': (['STR4', 'CSL1', 'CSL2', 'UREA'], ['106A', 'OFFGAS']),
       'A4': (['106A', 'OFFGAS', 'WATER2', 'AIR3', 'AIR4'], ['EXGAS', 'ETHANOL', 'SOLIDS', '122', 'STR39', '123C', 'SQZAIR']),
       'A5': (['SOLIDS', '623', 'STR24'], ['PELLETS', 'STR2', 'BLEED']),
       'A6': (['122', 'STR39', 'UREA2'], ['BIOGAS', 'RECWAT', '623']),
       # round 3 (Scenario II export): AIRA is the turbine air inlet, EXGAS3 the turbine exhaust; SURPLUS is internal (B12 -> B24)
       'A7': (['BIOGAS', 'AIR', 'AIRA', '123C', 'STR2', 'STEAM'], ['EXGAS2', 'EXGAS3', 'STR24', 'STR1', 'STR28']),
       'A8': (['MAKEUP', 'RECYCLE', 'WATER4', 'CTAIR'], ['EVAP', 'CTBLEED', 'W1', 'W2', 'W4', 'W5'])}
MUN = {
    'A1': 'U101', 'A2': 'M_slurry slurry_mixer T6_LivePastFeedPump T6_LivePastSteamHX PastTank1 PastTank2 T6_LiveFeedwaterPreheater '
                        'T6_LiveFeedwaterPreheater_Split T6_LiveSteamRec_Compressor T6_LiveCleanSteamFeedPump',
    'A3': 'R337', 'A4': 'D401 M401 T302 P401 H401 T6_LiveStripper P402 T6_LiveRectification_mixer T6_LiveRectification H402 U401 H403 '
                        'P403 M1 S401 T6_StripperRecoveredSteam M2',
    'A5': 'M_PLT_FEED D_PLT1 U_PLT1 U_PLT2 U_PLT3 U_PLT4 U_PLT5 U_PLT6', 'A6': 'M601 WWTC R601 M603 S603 M_KUBIS_AD_WW_DISCHARGE gas_mixer',
    'A7': 'BT BiogasSplit BiogasTurbine_AirComp BiogasTurbine_FuelComp BiogasTurbine_Combustor BiogasTurbine_Expander T6_TurbineExhaustHRX',
    'A8': 'CT CWP PWC ADP CIP', 'A9': 'T701 P701 T702 P702 M701 T703 Splitter_ETJ CSL_storage Urea_storage FWT'}
UA = {u: a for a, s in MUN.items() for u in s.split()}
check(set(UA) == set(UN), 'every model unit mapped exactly once')
CLOS = {}
for a in SHEETS:
    ws = wb[SHEETS[a]]
    rin, rout, rcl = label_row(ws, 'Total in'), label_row(ws, 'Total out'), label_row(ws, 'Area closure (out - in)')
    m_in = sum(s['F_mass_kg_per_hr'] for s in d['streams'] if UA.get(s['sink']) == a and UA.get(s['source']) != a)
    m_out = sum(s['F_mass_kg_per_hr'] for s in d['streams'] if UA.get(s['source']) == a and UA.get(s['sink']) != a)
    check(close(ws.cell(rin, 5).value, m_in, 1e-9, 1e-6), f'{a} model total in {ws.cell(rin, 5).value} vs {m_in}')
    check(close(ws.cell(rout, 5).value, m_out, 1e-9, 1e-6), f'{a} model total out')
    check(close(ws.cell(rcl, 5).value, m_out - m_in, 1e-9, 1e-6), f'{a} model closure')
    CLOS[a] = [None, m_out - m_in]
    if a in KIN:
        kin = sum(A[n]['F'] for n in KIN[a][0])
        kout = sum(A[n]['F'] for n in KIN[a][1])
        check(close(ws.cell(rin, 4).value, kin, 1e-9, 1e-6), f'{a} Kubis total in {ws.cell(rin, 4).value} vs {kin}')
        check(close(ws.cell(rout, 4).value, kout, 1e-9, 1e-6), f'{a} Kubis total out')
        check(close(ws.cell(rcl, 4).value, kout - kin, 1e-9, 1e-6), f'{a} Kubis closure')
        CLOS[a][0] = kout - kin
        # each listed Kubis stream really crosses the boundary of this area's block set, and all mass rows are present
        for role, lst in (('In', KIN[a][0]), ('Out', KIN[a][1])):
            for n in lst:
                hit = [r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == role and isinstance(ws.cell(r, 3).value, str)
                       and ws.cell(r, 3).value.startswith(n + ' (')]
                check(len(hit) == 1, f'{a} Kubis {role} stream {n} listed once in the mass table')
        listed_k = {ws.cell(r, 3).value.split(' (')[0] for r in range(1, rin) if ws.cell(r, 1).value in ('In', 'Out')
                    and isinstance(ws.cell(r, 3).value, str) and ' (' in ws.cell(r, 3).value}
        check(listed_k == set(KIN[a][0]) | set(KIN[a][1]), f'{a} Kubis mass rows = my boundary list: {listed_k ^ (set(KIN[a][0]) | set(KIN[a][1]))}')
    # formula cells of totals are SUMs of the role rows
    ff = wf[SHEETS[a]]
    for col in ('D', 'E'):
        v = ff[f'{col}{rin}'].value
        check(v is None or v == 0 or (isinstance(v, str) and v.startswith('=')), f'{a} {col} total in is a formula')

# ---- (2) stream cells: totals, water, carbon (>= 10 pairs) and Δ / Status formulas
PAIRS = [('A1', 'FEED', 'corn_stover', 'In'), ('A2', 'WATER1', 'water_for_solids_loading', 'In'), ('A2', 'STR4', 'past_tank2_out', 'Out'),
         ('A3', 'CSL1', 's19', 'In'), ('A3', '106A', 's74', 'Out'), ('A3', 'OFFGAS', 's73', 'Out'), ('A4', 'ETHANOL', 's40', 'Out'),
         ('A4', 'SOLIDS', 's47', 'Out'), ('A4', '122', 's48', 'Out'), ('A4', 'STR39', 's68', 'Out'), ('A4', 'EXGAS', 'vent', 'Out'),
         ('A5', 'PELLETS', 'PLT_pellet_bagged', 'Out'), ('A5', '623', 'sludge', 'In'), ('A6', 'BIOGAS', 's67', 'Out'),
         ('A6', 'RECWAT', 'AD_wastewater_discharge', 'Out'), ('A7', 'EXGAS2', 'emissions', 'Out'), ('A8', 'EVAP', 'cooling_tower_evaporation', 'Out'),
         ('A7', 'AIRA', 'BiogasTurbine_combustion_air', 'In'), ('A7', 'EXGAS3', 'BiogasTurbine_exhaust_cooled', 'Out'),
         ('A8', 'MAKEUP', 'makeup_process_water', 'In'), ('A9', 'UREA', 'Urea_purchased', 'In')]
for a, kn, mn, role in PAIRS:
    ws = wb[SHEETS[a]]
    r = mass_row(ws, kn, mn, role)
    v = [ws.cell(r, c).value for c in range(1, 13)]
    check(close(v[3], A[kn]['F']), f'{a} {kn} Kubis total')
    check(close(v[4], F(mn)), f'{a} {mn} model total')
    check(close(v[6], A[kn]['comp'].get('H2O', 0.)), f'{a} {kn} Kubis water')
    check(close(v[7], comp(mn).get('Water', 0.)), f'{a} {mn} model water')
    check(close(v[8], kC(kn), 1e-9, 1e-6), f'{a} {kn} Kubis carbon {v[8]} vs {kC(kn)}')
    check(close(v[9], mC(mn), 1e-9, 1e-6), f'{a} {mn} model carbon {v[9]} vs {mC(mn)}')
    dlt = (F(mn) - A[kn]['F']) / A[kn]['F']
    check(close(v[10], dlt, 1e-9, 1e-12), f'{a} {kn} delta formula')
    exp_st = 'not comparable' if 'not comparable' in (ws.cell(r, 13).value or '') else status_of(dlt)
    check(v[11] == exp_st, f'{a} {kn} status {v[11]} vs {exp_st}')

# ---- (3) energy rows: every row value, re-derived
MM = 1e6 * 4.1868 / 3600.


def Q(n):
    return abs(HEAT[n][0]) * MM


def W(*n):
    return sum(WORK[x][0] for x in n)


tb = kec['Boilers+Turbines']
tt = kms['Turbine Table']
check(tb['J6'].value == 'S2' and tb['L6'].value == 'kJ/s', 'Boilers+Turbines row 6 is S2 in kJ/s')
check(tt['H3'].value == 'Scenario 2' and 'Net Electricity' in tt['L2'].value, 'Turbine Table row 3 is Scenario 2 net electricity')
check(tt['E3'].value == 'This Study' and tt['E4'].value == 'Biogas Turbine' and 'Exhaust' in tt['C30'].value, 'E30 is the biogas-turbine exhaust T')
strip_proc = (hu('T6_LiveStripper', 'low_pressure_steam', 1) + DRS['T6_TurbineExhaustHRX']['Recovered heat']) * 0.9
check(abs(strip_proc - 36854.) < 1.0, f'stripper process-side duty {strip_proc} reproduces 36,854 kW (log line 744)')
ENERGY = {
    'A1': {'Feed handling': (W('WFEED'), power('U101'))},
    'A2': {'Pasteurized-slurry cooling, gross (105 -> 55 C)': (Q('QSTRCOOL'), None),
           'of which recovered: prewarming the slurry water (PREWARM1)': (Q('STR43'), None),
           'of which to cooling water (QSTRCOOL - STR43)': (Q('STR20'), None),
           'Pasteurization steam (kg/h)': (A['STR87']['F'], F('T6_LiveSteamRec_compressed_steam')),
           'MVR steam compressor': (W('MVR'), power('T6_LiveSteamRec_Compressor')),
           'Pasteurization / feed pumps': (W('WPAST'), power('T6_LivePastFeedPump', 'T6_LiveCleanSteamFeedPump'))},
    'A3': {'Fermentation + slurry cooling, gross process duty': (Q('QCBP') + Q('QSTRCOOL'), abs(DRS['R337']['Reactor duty']) / 3600.),
           'Fermentation + slurry cooling, cooling-water part': (Q('QCBP') + Q('STR20'), abs(DRS['R337']['Reactor duty']) / 3600.),
           'Cotreatment (wet disc mill)': (W('WCOTREAT'), DRS['R337']['Disc mill power']),
           'Fermenter agitation (and model recirculation pumps)': (W('WCBP'), power('R337') - DRS['R337']['Disc mill power'])},
    'A4': {'Beer column / stripper reboiler (process side)': (Q('QREB1'), 36854.),
           'Rectifier reboiler': (Q('QREB2'), hu('T6_LiveRectification', 'low_pressure_steam', 1)),
           'Molecular sieve heating': (Q('QMS'), hu('U401', 'low_pressure_steam', 1)),
           'Molecular sieve recycle loop cooling': (Q('QMS1'), hu('U401', 'cooling_water', -1)),
           'Ethanol product cooling': (Q('QPROD'), hu('H403', 'cooling_water', -1)),
           'CO2 flash condenser recycle': (Q('QDGAS'), None), 'Filter-press air cooler': (Q('QH11'), None),
           'Beer, stillage and sieve pumps': (W('WBEER1', 'WBEER2', 'WSTILL', 'WMOLSV'),
                                              power('P401', 'P402', 'P403', 'T302', 'T6_LiveStripper', 'T6_LiveRectification', 'U401')),
           'Pressure filter': (W('WFP1', 'WFP2', 'WFPCNVY', 'WFPSCREW', 'WFILT1', 'WFILT2', 'WFILT3'), power('S401'))},
    'A5': {'Dryer heat input': (Q('STR30'), F('PLT_dryer_natural_gas') * kms['Mastersheet']['C71'].value / 3.6),
           'Water evaporated (kg/h)': (A['SOLIDS']['comp']['H2O'] + A['623']['comp']['H2O'] - A['PELLETS']['comp']['H2O'],
                                       comp('PLT_mixed_cake')['Water'] - comp('PLT_pellet_bagged')['Water']),
           'Pellet production': (W('WPELLLET'), power(*MUN['A5'].split()))},
    'A6': {'Digester feed cooling': (Q('ADCOOL'), 0.), 'Biogas cooling': (Q('QBIOGAS'), 0.),
           'Digester, centrifuges and pumps': (W('WCENT', 'WCENTPMP', 'WCENT1', 'WCENT2', 'WCENT3', 'WCENT4', 'WCENT5', 'WS611'),
                                               power(*MUN['A6'].split()))},
    'A7': {'Boiler steam duty (Kubis S2 workbook)': (tb['K6'].value, hu('BT', 'low_pressure_steam', -1)),
           'Boiler steam duty without the dryer superheat (Boil1 + Boil3)': (tb['E6'].value + tb['G6'].value,
                                                                             DRS['BT']['Boiler steam duty (cost basis)']),
           # round 3 rows (Scenario II Aspen export)
           'Biogas to the turbine (kg/h)': (A['SURPLUS']['F'], F('T6_BiogasTurbine_cleaned_fuel')),
           'CH4 to the turbine (kg/h)': (A['SURPLUS']['comp']['CH4'], comp('T6_BiogasTurbine_cleaned_fuel')['CH4']),
           'Turbine combustion air (kg/h)': (A['AIRA']['F'], F('BiogasTurbine_combustion_air')),
           'Turbine compressors': (W('WREQ'), power('BiogasTurbine_AirComp', 'BiogasTurbine_FuelComp')),
           'Turbine inlet temperature (C)': (A['STR36']['T'], TC('BiogasTurbine_flue_gas')),
           'Turbine exhaust temperature (C)': (A['STR40']['T'], TC('BiogasTurbine_exhaust')),
           'Turbine net electric power': (-W('WNET'), DRS['BiogasTurbine_Expander']['Package net electric power']),
           'Turbine exhaust heat recovered (B23 / T6_TurbineExhaustHRX)': ((A['STR66']['H'] - A['EXGAS3']['H']) * MM,
                                                                          DRS['T6_TurbineExhaustHRX']['Recovered heat']),
           'Steam raised from the turbine exhaust (kg/h)': (A['STR47']['Fvap'], DRS['T6_TurbineExhaustHRX']['Steam']),
           'Exhaust temperature after heat recovery (C)': (A['EXGAS3']['T'], TC('BiogasTurbine_exhaust_cooled')),
           'Boiler combustion-air fan': (W('WCMBFAN'), None)},
    'A8': {'Total cooling-water duty (Aspen)': (Q('QCOOL'), sum(hu(u, 'cooling_water', -1) for u in UN)),
           'Cooling-water circulation (kg/h)': (A['COOL']['F'], DRS['CT']['Flow rate'] * 18.015),
           'Cooling tower pumps and fans': (W('WCOOL1', 'WCOOL2', 'WCOOL3'), power('CT')),
           'Water pumps': (W('WPWATER', 'WFRESH', 'WCNDST'), power('PWC', 'CIP', 'CWP')),
           'Plant air compressor': (None, power('ADP'))},
    'A9': {'Storage pumps': (W('WSTOR'), power(*MUN['A9'].split()))}}
# identities used by the rows
check(abs(hu('CT', 'cooling_water', 1) - sum(hu(u, 'cooling_water', -1) for u in UN)) < 1e-6, 'CT duty = sum of user CW duties')
check(abs(DRS['BT']['Boiler steam duty (cost basis)'] - sum(hu(u, 'low_pressure_steam', 1) for u in UN)) < 1e-3,
      'BT design duty = sum of user LPS utility duties')
check(abs(abs(DRS['R337']['Reactor duty']) / 3600. - hu('R337', 'cooling_water', -1)) < 1e-6, 'R337 CW duty = Reactor duty')
check(abs(Q('QSTRCOOL') - Q('STR43') - Q('STR20')) < 0.5, 'STR20 = QSTRCOOL (105->55 C gross) - STR43 (PREWARM1 recovery)')
check(abs(sum(HEAT[n][0] for n in ('QCBP', 'QMS1', 'QPROD', 'QH11', 'QDGAS', 'STR20', 'QBIOGAS', 'STR80', 'STR53')) - HEAT['QCOOL'][0]) < 1e-3,
      'QCOOL identity')
TURB_W = ('STR44', 'STR52', 'WGEN', 'WNET', 'WREQ')
check(abs(sum(v[0] for n, v in WORK.items() if n not in ('WTOTAL', 'WCENTPMP') + TURB_W) - WORK['WTOTAL'][0]) < 0.01,
      'WTOTAL excludes only WCENTPMP (and the turbine work streams)')
nerow = 0
for a, rows in ENERGY.items():
    ws = wb[SHEETS[a]]
    for item, (kv, mv) in rows.items():
        r = label_row(ws, item)
        nerow += 1
        check(close(ws.cell(r, 4).value, kv, 1e-9, 1e-6), f'{a} energy {item}: Kubis {ws.cell(r, 4).value} vs {kv}')
        check(close(ws.cell(r, 5).value, mv, 1e-9, 1e-6), f'{a} energy {item}: model {ws.cell(r, 5).value} vs {mv}')
        why_ = ws.cell(r, 13).value or ''
        if mv is None:
            check(ws.cell(r, 12).value == 'no model counterpart', f'{a} energy {item} status (no model)')
        elif kv is None:
            check(ws.cell(r, 12).value == 'no Kubis counterpart', f'{a} energy {item} status (no Kubis)')
        elif 'not comparable' in why_:
            check(ws.cell(r, 12).value == 'not comparable', f'{a} energy {item} status (not comparable)')
        if mv is not None and kv and 'not comparable' not in why_:
            check(close(ws.cell(r, 11).value, (mv - kv) / kv, 1e-9, 1e-12), f'{a} energy {item} delta')
            check(ws.cell(r, 12).value == status_of((mv - kv) / kv), f'{a} energy {item} status')
# count all energy rows in workbook (every row covered)
tot_energy_rows = 0
for a in SHEETS:
    ws = wb[SHEETS[a]]
    h = label_row(ws, 'Energy: heat duties (kW) and power (kW)', 1)
    tot_energy_rows += sum(1 for r in range(h + 2, ws.max_row + 1) if ws.cell(r, 1).value in ('Heat', 'Power', 'Steam', 'Mass', 'Temp'))
check(tot_energy_rows == nerow, f'every energy row checked ({nerow} of {tot_energy_rows})')

# ---- (4) MESP: independent replica of the DCFROI S2 sheet (row by row, incl. year-30 land recovery AI53=-C53)
ds = kec['DCFROI S2']
FCI, land, ovar, foc = ds['B4'].value, ds['E6'].value, ds['B7'].value, ds['B8'].value
gal, mesp_k = ds['B44'].value * 1e6, ds['B46'].value
feed, byp = kec['OPEX']['I34'].value, kec['Revenues']['E30'].value + (kec['Revenues']['G30'].value or 0.)
eq, i_r, n_l, tax, irr = ds['B12'].value, ds['B15'].value, ds['B16'].value, ds['B43'].value, ds['B42'].value
spend = [ds['B35'].value, ds['B36'].value, ds['B37'].value]
st, prodf, varf, fixf = ds['B38'].value, ds['B39'].value, ds['B40'].value, ds['B41'].value
macrs = [ds.cell(68, c).value for c in range(6, 14)]
wc = ds['B27'].value * FCI
check(ds['AI53'].value == -land and abs(ds['AI54'].value + wc) < 1e-6, 'Kubis sheet recovers land and WC in year 30')


def kubis_npv(p, recover_land=True):
    P = (1 - eq) * FCI
    pay = P * i_r / (1 - (1 + i_r) ** -n_l)
    tint = pay * n_l - P
    npv = 0.
    for yr, f in zip((-2, -1, 0), spend):
        npv -= (FCI * f * eq + tint * f + (land if yr == -2 else 0.) + (wc if yr == 0 else 0.)) * (1 + irr) ** -yr
    prin, loss = P, 0.
    for y in range(1, 31):
        fr = (1 - st) + st * prodf if y == 1 else 1.
        sales = gal * p * fr + byp * fr
        cost = feed * fr + ovar * (((1 - st) + st * varf) if y == 1 else 1.) + foc * (((1 - st) + st * fixf) if y == 1 else 1.)
        intr = i_r * prin if y <= n_l else 0.
        lp = pay if y <= n_l else 0.
        prin = prin - lp + intr if y <= n_l else 0.
        dep = FCI * macrs[y - 1] if y <= 8 else 0.
        ti = sales - cost - dep - intr + loss
        loss = ti if ti < 0 else 0.
        tx = tax * ti if ti > 0 else 0.
        npv += (sales - cost - tx - lp) * (1 + irr) ** -y
    npv += (wc + (land if recover_land else 0.)) * (1 + irr) ** -30
    return npv


k_exact = brentq(kubis_npv, 0, 10, xtol=1e-12)
k_noland = brentq(lambda p: kubis_npv(p, False), 0, 10, xtol=1e-12)
check(abs(k_exact - mesp_k) < 1e-6, f'independent Kubis replica {k_exact} reproduces B46 {mesp_k}')
NOTES.append(f'Kubis replica with year-30 land recovery = {k_exact:.6f} (sheet B46 {mesp_k:.6f}); without land recovery = '
             f'{k_noland:.6f}; workbook replica = {wb["MESP"]["C5"].value:.6f}')
mw = wb['MESP']
check(close(mw['C4'].value, mesp_k) and close(mw['D4'].value, d['kpis']['MESP_USD_per_gal']), 'MESP as reported')
check(abs(mw['C5'].value - k_exact) < 1e-5 and abs(mw['C5'].value - mesp_k) < 1e-5, 'round 2: workbook Kubis replica (with land recovery) = B46 within 1e-5')
check(ds['C53'].value == land and ds['AI53'].value == -ds['C53'].value, "DCFROI S2 AI53 = -C53 (land recovered in year 30), C53 = E6")


# model replica, BioSTEAM convention (own implementation from _tea.py:154-211, 716)
def bst_npv(p, x):
    FCI_, TDC_ = x['FCI'], x['TDC']
    loan = [(1 - eq) * FCI_ * f for f in spend]
    P = sum(loan)
    pay = P * i_r / (1 - (1 + i_r) ** -n_l)
    npv = 0.
    for yr, f, L in zip((-2, -1, 0), spend, loan):
        npv += (L - FCI_ * f - L * i_r - (0.05 * FCI_ if yr == 0 else 0.)) * (1 + irr) ** -yr
    loss = 0.
    for y in range(1, 31):
        w0 = 0.25
        C = (w0 * 0.75 * x['VOC'] + (1 - w0) * x['VOC'] + x['FOC']) if y == 1 else x['VOC'] + x['FOC']
        S = (w0 * 0.5 + (1 - w0)) * (x['gal'] * p + x['byp']) if y == 1 else x['gal'] * p + x['byp']
        D = TDC_ * macrs[y - 1] if y <= 8 else 0.
        LP = pay if y <= n_l else 0.
        t = S - C - D - LP + loss
        loss = t if t < 0 else 0.
        T = tax * t if t > 0 else 0.
        cf_ = S - C - LP - T + (0.05 * FCI_ if y == 30 else 0.)
        npv += cf_ * (1 + irr) ** -y
    return npv


res = d['tea']['results']
dens = 0.789 * 3.785411784
X = dict(FCI=res['FCI'], TDC=res['TDC'], VOC=res['VOC'], FOC=res['FOC'], byp=SID['PLT_pellet_bagged']['annual_cost_or_sales_MM_USD'] * 1e6,
         gal=F('ethanol_product') * H / dens)
m_ind = brentq(lambda p: bst_npv(p, X), 0, 10, xtol=1e-12)
check(abs(m_ind - d['kpis']['MESP_USD_per_gal']) < 5e-4, f'independent BioSTEAM-convention replica {m_ind} vs run {d["kpis"]["MESP_USD_per_gal"]}')
NOTES.append(f'independent model replica {m_ind:.6f} vs run MESP {d["kpis"]["MESP_USD_per_gal"]:.6f} '
             f'(diff {m_ind - d["kpis"]["MESP_USD_per_gal"]:+.2e}); workbook D5 {mw["D5"].value:.6f}')
check(abs(mw['D5'].value - m_ind) < 5e-5, 'workbook model replica agrees with the independent replica')
# bridge arithmetic
r0 = label_row(mw, 'Kubis S2 (Kubis inputs, Kubis cash-flow method)')
rend = label_row(mw, 'Model (model inputs, BioSTEAM cash-flow method)')
steps = [(mw.cell(r, 1).value, mw.cell(r, 3).value, mw.cell(r, 4).value) for r in range(r0 + 1, rend)]
check(len(steps) == 11, 'bridge has 7 input + 4 method steps')
prev = mw.cell(r0, 3).value
for typ, v, dv in steps:
    check(abs((v - prev) - dv) < 1e-12, 'bridge step delta')
    prev = v
check(abs(prev - mw.cell(rend, 3).value) < 1e-12 and abs(prev - mw['D5'].value) < 1e-9, 'bridge ends at the model replica')
si = mw.cell(label_row(mw, 'Sum of input changes'), 4).value
sm = mw.cell(label_row(mw, 'Sum of method changes'), 4).value
check(abs(mw.cell(r0, 3).value + si + sm - prev) < 1e-12, 'bridge sums close')
# cash-flow inputs
ri = label_row(mw, 'Input (USD/yr unless stated)')
inp = {mw.cell(r, 2).value: (mw.cell(r, 3).value, mw.cell(r, 4).value) for r in range(ri + 1, ri + 9)}
check(close(inp['FCI'][0], FCI) and close(inp['FCI'][1], res['FCI']), 'FCI inputs')
check(close(inp['Depreciable capital'][1], res['TDC']), 'TDC input')
check(close(inp['Ethanol, gal/yr'][1], X['gal']) and close(inp['Ethanol, gal/yr'][0], gal), 'gal inputs')
check(close(inp['other_var'][1], res['VOC'] - SID['corn_stover']['annual_cost_or_sales_MM_USD'] * 1e6), 'other VOC input')

# ---- (5) other VOC by item
op = kec['OPEX']
check(op['C39'].value == 'S2' and op['C51'].value == 'S2' and op['C60'].value == 'S2', 'OPEX S2 rows')
items_k = {'CSL': op['I35'].value, 'Urea': op['I36'].value, 'Make-up water': op['I39'].value, 'Cooling-tower chemicals': op['I51'].value,
           'Electricity (net import)': op['G60'].value, 'Natural gas': 0., 'Boiler chemicals': 0.}
check(abs(sum(items_k.values()) - ovar) < 1e-3, 'Kubis items sum to DCFROI S2!B7 (= OPEX!F69)')
pw = d['stream_utility_prices_USD_per_kg']
items_m = {'CSL': SID['CSL']['annual_cost_or_sales_MM_USD'] * 1e6, 'Urea': SID['Urea_purchased']['annual_cost_or_sales_MM_USD'] * 1e6,
           'Make-up water': (SID['water_for_solids_loading']['annual_cost_or_sales_MM_USD'] + SID['makeup_water']['annual_cost_or_sales_MM_USD']) * 1e6
           + (F('makeup_process_water') + F('makeup_RO_water')) * pw['Process water'] * H,
           'Cooling-tower chemicals': SID['cooling_tower_chemicals']['annual_cost_or_sales_MM_USD'] * 1e6,
           'Electricity (net import)': d['system_electricity']['net_consumption_kWh_per_yr'] * 0.0681,
           'Natural gas': (F('natural_gas') + F('PLT_dryer_natural_gas')) * pw['Natural gas'] * H,
           'Boiler chemicals': SID['boiler_chemicals']['annual_cost_or_sales_MM_USD'] * 1e6}
check(abs(sum(items_m.values()) - (res['VOC'] - SID['corn_stover']['annual_cost_or_sales_MM_USD'] * 1e6)) < 100., 'model items sum to VOC - feed')
for it in items_k:
    r = [rr for rr in range(1, mw.max_row + 1) if mw.cell(rr, 2).value == it]
    check(len(r) == 1, f'VOC item row {it}')
    check(close(mw.cell(r[0], 3).value, items_k[it]) and close(mw.cell(r[0], 4).value, items_m[it]), f'VOC item {it}')

# ---- (6) installed capital by TCI area
tci = kec['TCI']
check('Scenario 2' in tci['F9'].value, 'TCI column F is Scenario 2')
CAP = {'Biological conversion (incl. pasteurization)': (11, 'R337 T302 P401 PastTank1 PastTank2 T6_LivePastFeedPump T6_LivePastSteamHX T6_LiveFeedwaterPreheater'),
       'Product recovery (incl. scrubber and pressure filter)': (12, 'T6_LiveStripper T6_LiveRectification H401 H402 H403 U401 P402 P403 '
                                                                 'T6_LiveSteamRec_Compressor T6_LiveCleanSteamFeedPump D401 S401'),
       'Pellet production': (14, 'D_PLT1 U_PLT1 U_PLT2 U_PLT3 U_PLT4 U_PLT5 U_PLT6'), 'Boiler': (15, 'BT'),
       'Turbine': (16, 'BiogasTurbine_Expander'), 'Anaerobic digestion': (17, 'WWTC'), 'Cooling, water, and air': (18, 'CT PWC ADP CIP CWP'),
       'Storage': (19, 'CSL_storage Urea_storage T701 P701 T702 P702 T703 FWT')}
HXc = 334884.375
inst = {u: UN[u]['installed_cost_USD'] for u in UN}
listed = {u for _, s in CAP.values() for u in s.split()}
check(sum(v for u, v in inst.items() if u not in listed) < 1e-6, 'no costed model unit left out of the capital groups')
for lab, (row, ids) in CAP.items():
    r = [rr for rr in range(1, mw.max_row + 1) if mw.cell(rr, 2).value == lab][0]
    mv = sum(inst[u] for u in ids.split()) + (-HXc if lab == 'Boiler' else HXc if lab == 'Turbine' else 0.)
    check(close(mw.cell(r, 3).value, tci[f'F{row}'].value) and close(mw.cell(r, 4).value, mv, 1e-9, 1e-3), f'capital {lab}')
rt = [rr for rr in range(1, mw.max_row + 1) if mw.cell(rr, 2).value == 'Total' and mw.cell(rr, 5).value and 'TCI!F23' in str(mw.cell(rr, 5).value)][0]
check(close(mw.cell(rt, 3).value, tci['F23'].value, 1e-9, 1e-3) and close(mw.cell(rt, 4).value, res['installed_equipment_cost'], 1e-9, 1e-3),
      'capital totals')

# ---- (7) formula-injection / label scan: '=' strings only in computed columns
for ws in wf:
    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, str) and c.value.startswith('='):
                ok = (ws.title != 'MESP' and c.column_letter in 'DEKL') or (ws.title == 'MESP' and c.column_letter in 'CDF')
                check(ok, f'formula-like text in {ws.title}!{c.coordinate}: {c.value[:40]}')

# ---- (8) findings recorded as NOTES (facts re-derived here)
pwc_users = F('stripping_water') + F('T6_live_process_water') + F('fire_water') + F('CIP') + F('cooling_tower_makeup_water') + F('makeup_water')
NOTES.append(f"PWC process water s71 {F('s71'):,.1f} = makeup_process_water {F('makeup_process_water'):,.1f} + s68 water "
             f"{comp('s68')['Water']:,.1f}; PWC users stripping+T6_live+fire+CIP+CT make-up+boiler make-up = {pwc_users:,.1f}")
m_fresh_wb = F('water_for_solids_loading') + F('stripping_water') + F('makeup_process_water') + F('cooling_tower_makeup_water') + F('makeup_water')
m_fresh_phys = F('water_for_solids_loading') + F('makeup_process_water')
NOTES.append(f'model fresh water: workbook {m_fresh_wb:,.0f} kg/h ({m_fresh_wb / A["MAKEUP"]["F"]:.1f}x); without the PWC-user double '
             f'count {m_fresh_phys:,.0f} kg/h ({m_fresh_phys / A["MAKEUP"]["F"]:.1f}x)')
NOTES.append(f"A8 'Water pumps' model side: PWC {power('PWC'):.1f} + ADP (plant air) {power('ADP'):.1f} + CIP {power('CIP'):.1f} + CWP {power('CWP'):.1f} kW")
NOTES.append(f"STR20 {Q('STR20'):,.1f} kW = QSTRCOOL {Q('QSTRCOOL'):,.1f} kW (TBEGIN {HEAT['QSTRCOOL'][1]} -> TEND {HEAT['QSTRCOOL'][2]} C) "
             f"- STR43 {Q('STR43'):,.1f} kW (PREWARM1)")
NOTES.append(f"Boilers+Turbines S2: Boil1 {tb['E6'].value:,.1f} + Boil2 {tb['F6'].value:,.1f} + Boil3 {tb['G6'].value:,.1f} kJ/s; "
             f"Aspen STR30 (B13 dryer superheat) {Q('STR30'):,.1f} kW")
r601_in = comp('s50')
r601_out = {}
for s in ('s51', 's52', 'biogas'):
    for ch, v in comp(s).items():
        r601_out[ch] = r601_out.get(ch, 0.) + v
convs = sorted({round(1 - r601_out.get(ch, 0.) / v, 4) for ch, v in r601_in.items() if v > 1 and ch not in ('Water', 'Ash')})
NOTES.append(f'R601 per-component conversions in the run record: {convs}')
NOTES.append(f"Kubis carbon FEED {kC('FEED'):,.1f} -> STR4 {kC('STR4'):,.1f} kg C/h across B2 (PROTEIN {KCF['PROTEIN']:.4f} -> "
             f"CPROTEIN {KCF['CPROTEIN']:.4f}, NITRO-01 {KCF.get('NITRO-01', 0.)})")
ms = kms['Mastersheet']
for lab, kv, av in (('ethanol', ms['E23'].value, A['ETHANOL']['comp']['ETHANOL']), ('EXGAS CO2', ms['E33'].value, A['EXGAS']['comp']['CO2']),
                    ('pellets', ms['E75'].value, A['PELLETS']['F']), ('RECWATC vs RECWAT', ms['E91'].value, A['RECWAT']['F']),
                    ('urea', ms['E97'].value, A['UREA']['F'] + A['UREA2']['F']), ('CSL', ms['E101'].value, A['CSL1']['F'] + A['CSL2']['F'])):
    NOTES.append(f'Read me "within 3%": {lab}: S2 workbook {kv:,.1f} vs Aspen {av:,.1f} ({av / kv - 1:+.2%})')
NOTES.append(f'Kubis closures (out-in): ' + ', '.join(f'{a} {v[0]:+.2f}' for a, v in CLOS.items() if v[0] is not None))
NOTES.append(f"Kubis FL2 imbalance: 108A {A['108A']['F']:,.2f} vs 108C+BEER2 {A['108C']['F'] + A['BEER2']['F']:,.2f}; "
             f"CTOWER: 147+CTAIR {A['147']['F'] + A['CTAIR']['F']:,.1f} vs 148+149 {A['148']['F'] + A['149']['F']:,.1f}")


# ================================================================ ROUND 2: claimed fixes, new rows, new numbers in text
import os


def cell_text(ws, col, startswith):
    rows = [r for r in range(1, ws.max_row + 1) if isinstance(ws.cell(r, col).value, str) and ws.cell(r, col).value.startswith(startswith)]
    assert len(rows) == 1, (ws.title, startswith, rows)
    return rows[0]


def fmt0(x):
    return f'{x:,.0f}'


# -- HIGH-1 A8 plant fresh water
ws8 = wb[SHEETS['A8']]
r_pf = cell_text(ws8, 1, 'Plant fresh water')
t_pf = ws8.cell(r_pf, 2).value
pwc_users1 = F('stripping_water') + F('T6_live_process_water') + F('fire_water') + F('CIP') + F('cooling_tower_makeup_water') + F('makeup_water') + F('s46')
check(abs(F('s71') - pwc_users1) < 1e-3, f's71 {F("s71")} = sum of PWC process-water users incl. CT + boiler make-up and s46 ({pwc_users1})')
check(abs(F('s71') - F('makeup_process_water') - comp('s68')['Water']) < 1e-3, 's71 = makeup_process_water + s68 water')
check(abs(F('s70') - F('cooling_tower_makeup_water') - F('makeup_water')) < 1e-3 and abs(F('makeup_RO_water') - F('s70')) < 1e-3,
      'RO water s70 = makeup_RO_water = CT + boiler make-up')
check(SID['s70']['sink'] is None and SID['s71']['sink'] is None, 'PWC outputs s70/s71 go nowhere (accounting streams)')
mfresh = F('water_for_solids_loading') + F('makeup_process_water')
# alternative attribution (RO legit, CT+BT removed from process water): same total
alt = F('water_for_solids_loading') + (F('s71') - F('cooling_tower_makeup_water') - F('makeup_water') - comp('s68')['Water']) + F('makeup_RO_water')
check(abs(alt - mfresh) < 1e-3, 'fresh-water total invariant to which side of the double count is dropped')
for num in (fmt0(F('water_for_solids_loading')), fmt0(F('makeup_process_water')), fmt0(mfresh), f"{mfresh / A['MAKEUP']['F']:.1f}x",
            fmt0(F('makeup_RO_water')), fmt0(A['MAKEUP']['F'])):
    check(num in t_pf, f'A8 Plant fresh water text contains {num}')
wa = [f for f in d['splice_accounting']['findings'] if f['level'] == 'WARN' and 'double count' in f['message']]
check(len(wa) == 1 and 'cooling_tower_makeup_water' in wa[0]['message'] and "'makeup_water'" in wa[0]['message'],
      'run-record splice_accounting WARN on CT + boiler make-up double count exists')
NOTES.append('splice WARN wording: ' + wa[0]['message'])
r_mk = mass_row(ws8, 'MAKEUP', 'makeup_process_water', 'In')
check('outside the PWC' in (ws8.cell(r_mk, 13).value or ''), 'MAKEUP pair why-text added')
NOTES.append(f"A8 MAKEUP pair status {ws8.cell(r_mk, 12).value} (Kubis MAKEUP incl. slurry water vs model PWC make-up excl. slurry water)")
# boiler make-up stream is also priced at the stream (third charge)
bt_mk_cost = SID['makeup_water']['annual_cost_or_sales_MM_USD'] * 1e6
NOTES.append(f'boiler makeup_water stream-price charge {bt_mk_cost:,.0f} USD/yr (also inside s71 process-water make-up and RO water)')

# -- HIGH-2 A8 water pumps / plant air
check(power('CIP') == 0 and power('CWP') == 0, 'CIP and CWP draw no power')
r_pa = label_row(ws8, 'Plant air compressor')
check('CAPEX!A164' in ws8.cell(r_pa, 3).value and kec['CAPEX']['A164'].value == 'Plant Air Compressor', 'CAPEX!A164 is Plant Air Compressor')
check(not any(('AIR' in n.upper() and 'FAN' not in n.upper()) for n in WORK), 'no Aspen work stream named for plant air')

# -- HIGH-3 A2 heat rows: temperatures and the PREWARM1/PREWARM2 topology
check(HEAT['QSTRCOOL'][1] == 105 and HEAT['QSTRCOOL'][2] == 55, 'QSTRCOOL is 105 -> 55 C')
check(HEAT['STR43'][1] == 33 and HEAT['STR43'][2] == 50, 'STR43 is 33 -> 50 C')
check(A['104']['T'] == 105 and A['104B']['T'] == 55 and A['STR100']['snk'] == 'PREWARM2' and A['104B']['src'] == 'PREWARM2', 'PREWARM2 cools 105 -> 55')
check(A['STR102']['snk'] == 'PREWARM1' and A['STR102']['T'] == 33 and A['STR42']['src'] == 'PREWARM1' and A['STR42']['T'] == 50, 'PREWARM1 heats WATER1 33 -> 50')
cp_chk = A['STR42']['F'] * 4.18 * 17 / 3600.
NOTES.append(f'PREWARM1 sensible-heat sanity: {cp_chk:,.0f} kW vs STR43 {Q("STR43"):,.0f} kW')
check(abs(cp_chk / Q('STR43') - 1) < 0.02, 'STR43 consistent with water 33 -> 50 C at 277,646 kg/h')
check(SID['T6_LiveFeedwaterPreheater_hot_fraction']['F_mass_kg_per_hr'] == 0., 'model feedwater preheater carries no slurry (recovers none)')
# -- MED A3 rows: basis facts in text
check(abs(TC('past_tank2_out') - 105) < 0.01 and abs(TC('s74') - 60) < 0.01, 'model slurry enters R337 at 105 C, broth leaves at 60 C')
ws3 = wb[SHEETS['A3']]
r3 = label_row(ws3, 'Fermentation + slurry cooling, cooling-water part')
check(fmt0(Q('STR43')) in ws3.cell(r3, 13).value, 'A3 CW-part text quotes the STR43 recovery')

# -- MED A4 sieve
ws4 = wb[SHEETS['A4']]
r4 = label_row(ws4, 'Molecular sieve heating')
check('(utility side)' in ws4.cell(r4, 6).value, 'sieve row labelled utility side')
NOTES.append(f"sieve model/Kubis ratio {hu('U401', 'low_pressure_steam', 1) / Q('QMS'):.1f}x (text says 100x)")

# -- MED A7 Boil1 + Boil3
check(tb['F3'].value == 'Boil2' and tb['E3'].value == 'Boil1' and tb['G3'].value == 'Boil3', 'Boilers+Turbines E3:G3 are Boil1..3')
check(abs(tb['K6'].value - tb['E6'].value - tb['F6'].value - tb['G6'].value) < 1e-6, 'K6 = E6 + F6 + G6')
check(abs(tb['F6'].value - Q('STR30')) < 10., f"Boil2 S2 {tb['F6'].value} vs STR30 {Q('STR30')}")
ws7 = wb[SHEETS['A7']]
r7 = label_row(ws7, 'Boiler steam duty without the dryer superheat (Boil1 + Boil3)')
check(fmt0(Q('STR30')) in ws7.cell(r7, 3).value, 'A7 Boil2 text quotes STR30 kW')
NOTES.append(f"A7 Boil1+Boil3 row: model BT duty excludes T6_TurbineExhaustHRX recovered heat {DRS['T6_TurbineExhaustHRX']['Recovered heat']:,.0f} kW "
             f"supplied to the stripper; why-text: {ws7.cell(r7, 13).value}")

# -- MED Kubis carbon across B2
ws2 = wb[SHEETS['A2']]
r2k = cell_text(ws2, 1, 'Kubis')
dC = kC('104B') - kC('STR4')
check(A['104B']['snk'] == 'B2' and A['STR4']['src'] == 'B2', '104B -> B2 -> STR4')
check(KCF['CPROTEIN'] < KCF['PROTEIN'] and KCF.get('NITRO-01', 0.) == 0., 'Kubis CPROTEIN cf < PROTEIN cf; NITRO-01 0')
check(f'drops by {fmt0(dC)} kg C/h' in ws2.cell(r2k, 2).value, f'A2 carbon drop {dC:.1f} quoted')
check(abs(A['104B']['comp']['PROTEIN'] - A['STR4']['comp']['CPROTEIN'] - A['STR4']['comp']['NITRO-01']) < 1e-3, 'B2 mass: PROTEIN = CPROTEIN + NITRO-01')

# -- MED R601
ws6 = wb[SHEETS['A6']]
r6m, r6f = cell_text(ws6, 1, 'Model'), cell_text(ws6, 1, 'Finding (code)')
check(convs == [0.0, 0.91] or convs == [0.91], f'R601 conversions all 0.91 (or 0 for non-digestibles): {convs}')
check('(91.0% of each dissolved organic' in ws6.cell(r6m, 2).value, 'A6 model text 91.0%')
ft = ws6.cell(r6f, 2).value
logl = open(sys.argv[6]).read().splitlines() if len(sys.argv) > 6 else []
if logl:
    hits = [i + 1 for i, l in enumerate(logl) if 'R601 reactions rebuilt: organics_to_biogas=0.921, organics_to_biomass=0.029' in l]
    check(hits == [156] and 'biogas_CH4_fraction=0.4892' in logl[155], 'log line 156: 0.921/0.029/0.4892')
    check('log line 156' in ft, 'finding cites log line 156')
L = bst_lines('wastewater/conventional.py')
if L is None:
    NOTES.append('SKIPPED conventional.py:118 source check (BioSTEAM 2.44.3 source not found)')
else:
    check('0.91' in L[117] and 'reactant, 0.91' in L[117], 'conventional.py:118 hard-codes 0.91')
    check(any('conversion = organics_to_biogas + organics_to_biomass' in x for x in L[85:110]), 'conversion only used to normalise the split')
ch4 = sum(comp(s).get('CH4', 0.) for s in ('biogas', 's51', 's52'))
co2 = sum(comp(s).get('CO2', 0.) for s in ('biogas', 's51', 's52'))
xch4 = (ch4 / 16.04246) / (ch4 / 16.04246 + co2 / 44.0095)
check(abs(xch4 - 0.4892) < 1e-6, f'biogas CH4 mole fraction {xch4} = 0.4892 applied')
adt = kec['AD table']
check(adt['E9'].value == 95 and abs(adt['E10'].value - 2.9) < 1e-9 and abs(adt['E11'].value - 92.1) < 1e-9, "Kubis 'AD table'!E9:E11 = 95 / 2.9 / 92.1 (S1-5)")
NOTES.append(f"finding cites Kubis 'AD table' cell for the 95%: {'AD table' in ft}")

# -- MED make-up water driver
r_mw = [rr for rr in range(1, mw.max_row + 1) if mw.cell(rr, 2).value == 'Make-up water'][0]
ro_cost = F('makeup_RO_water') * pw['Reverse osmosis water'] * H
check(fmt0(ro_cost) in mw.cell(r_mw, 6).value, f'RO double charge {ro_cost:,.0f} USD/yr quoted (RO price)')
check(pw['Reverse osmosis water'] == pw['Process water'], 'RO price = process-water price in this run')

# -- LOW: closure notes, feed text, C71, status 'not comparable', Read me lines
for a_, frag in (('A5', f"Model {CLOS['A5'][1]:+,.0f} kg/h"), ('A7', f"Model {CLOS['A7'][1]:+,.0f} kg/h"), ('A8', f"Model {CLOS['A8'][1]:+,.1f} kg/h"),
                 ('A8', f"Kubis {CLOS['A8'][0]:+,.1f} kg/h"), ('A4', f"Kubis {CLOS['A4'][0]:+,.1f} kg/h"), ('A3', f"Model {CLOS['A3'][1]:+,.0f} kg/h")):
    ws_ = wb[SHEETS[a_]]
    rc = label_row(ws_, 'Area closure (out - in)')
    check(frag in (ws_.cell(rc, 13).value or ''), f'{a_} closure note contains {frag}')
fl2 = A['108C']['F'] + A['BEER2']['F'] - A['108A']['F']
check(abs(fl2 - CLOS['A4'][0]) < 0.5, f'A4 Kubis closure = FL2 imbalance {fl2}')
ctw = A['148']['F'] + A['149']['F'] - A['147']['F'] - A['CTAIR']['F']
check(abs(ctw - CLOS['A8'][0]) < 0.5, f'A8 Kubis closure = CTOWER imbalance {ctw}')
pwc_drop = SID['s68']['F_mass_kg_per_hr'] - comp('s68')['Water']
NOTES.append(f"A8 model closure {CLOS['A8'][1]:+.3f} = -PWC organics {pwc_drop:.3f} - CT chemicals {F('cooling_tower_chemicals'):.3f} "
             f"(residual {CLOS['A8'][1] + pwc_drop + F('cooling_tower_chemicals'):+.4f})")
o2_need = F('PLT_dryer_natural_gas') * 2 * 31.998 / 16.04246
NOTES.append(f"A5 model closure {CLOS['A5'][1]:+.1f} vs stoichiometric O2 for dryer CH4 {o2_need:.1f}")
r_fd = [rr for rr in range(1, mw.max_row + 1) if mw.cell(rr, 2).value == 'Feedstock cost'][0]
feed_ratio = SID['corn_stover']['annual_cost_or_sales_MM_USD'] * 1e6 / op['I34'].value - 1
rate_ratio = F('corn_stover') / A['FEED']['F'] - 1
check(f'{feed_ratio:+.2%}' in mw.cell(r_fd, 5).value and f'{rate_ratio:+.2%}' in mw.cell(r_fd, 5).value, 'feed text numbers')
kprice = op['I34'].value / (A['FEED']['F'] * ms['C4'].value * 8760)
NOTES.append(f"feed: cost {feed_ratio:+.4%}, rate {rate_ratio:+.4%}, hours 8410 vs {ms['C4'].value * 8760:.1f}; model price "
             f"{SID['corn_stover']['price_USD_per_kg']:.6f} vs Kubis I34/(FEED*0.96*8760) {kprice:.6f} USD/kg")
check(str(ms['C3'].value).startswith('Reference Case') and ms['C71'].value == 50 and 'LHV' in ms['A71'].value, 'Mastersheet C71 = NG LHV 50, Reference Case column')
nc = 0
for ws_ in wb.worksheets:
    for rr in range(1, ws_.max_row + 1):
        w_ = ws_.cell(rr, 13).value
        if isinstance(w_, str) and 'not comparable' in w_ and ws_.cell(rr, 1).value in ('In', 'Out', 'Heat', 'Power', 'Steam', 'Mass', 'Temp'):
            k_, m_ = ws_.cell(rr, 4).value, ws_.cell(rr, 5).value
            if k_ not in (None, 0) and m_ not in (None, 0):
                nc += 1
                check(ws_.cell(rr, 12).value == 'not comparable', f'{ws_.title}!L{rr} not comparable status')
        if ws_.cell(rr, 12).value == 'not comparable':
            check(isinstance(w_, str) and 'not comparable' in w_, f'{ws_.title}!L{rr} not-comparable status without text')
NOTES.append(f'rows with "not comparable" status: {nc}')
rm = wb['Read me']
rmt = {rm.cell(rr, 1).value: rm.cell(rr, 2).value for rr in range(1, rm.max_row + 1)}
check('Power basis' in rmt and 'Heat basis' in rmt and '"not comparable"' in rmt['Status'], 'Read me lines added')
check(not any(isinstance(c.value, str) and c.value.startswith('=') for ws_ in wf for row in ws_.iter_rows() for c in row
              if hasattr(c, 'column_letter') and ws_.title != 'MESP' and c.column_letter in 'ABCFM'), 'no label/text cell starts with =')
# A7 turbine fuel text: separate feed, 39% split
check(SID['T6_BiogasTurbine_cleaned_fuel']['source'] is None and SID['BiogasSplit_to_turbine']['sink'] is None and
      abs(F('BiogasSplit_to_turbine') / F('s67') - 0.39) < 0.005, 'turbine fuel is a separate feed; split 39% goes nowhere')

# ================================================================ ROUND 3: Scenario II Aspen export, Area 7 rewrite
IT = 1e6 * 4.1868 / 3600.      # IT calorie
# -- S2 identification
check(A['SURPLUS']['snk'] == 'B24' and tt['H3'].value == 'Scenario 2', 'SURPLUS feeds B24; Turbine Table row 3 is Scenario 2')
check(abs(A['SURPLUS']['comp']['CH4'] / tt['J3'].value - 1) < 1e-3, 'SURPLUS CH4 = Turbine Table J3 (0.1%)')
check(abs(W('WNET') / tt['L3'].value - 1) < 1e-3, 'WNET = Turbine Table L3 (0.1%)')
check(abs(A['EXGAS2']['comp']['CO2'] / ms['E38'].value - 1) < 0.01 and 'EXGAS2' in ms['A38'].value, 'EXGAS2 CO2 = Mastersheet E38 (S2, 1%)')
check(abs(A['SURPLUS']['F'] / A['BIOGAS']['F'] - ms['E51'].value) < 1e-9 and ms['E51'].value == 0.38, 'SURPLUS/BIOGAS = Mastersheet E51 0.38')
check(abs(A['SURPLUS']['comp']['CH4'] / ms['D59'].value - 1) > 0.5, 'SURPLUS CH4 is not the Scenario I D59 value')
# -- optional: S1 export (rounds 1-2) differs only inside Area 7
S1P = '/home/claude/aspen/aspen.xlsx'
if os.path.exists(S1P):
    m1 = [list(r) for r in load_workbook(S1P, read_only=True, data_only=True)['Material'].iter_rows(values_only=True)]
    n1 = {str(x): c for c, x in enumerate(m1[3]) if c >= 4 and x is not None}
    changed = set()
    for n, c in n1.items():
        c2 = 4 + NAMES.index(n)
        for i in range(4, len(mat)):
            x, y = m1[i][c] if c < len(m1[i]) else None, mat[i][c2] if c2 < len(mat[i]) else None
            if x != y and not (isinstance(x, (int, float)) and isinstance(y, (int, float)) and abs(x - y) <= 1e-9 * max(1., abs(x))):
                changed.add(n)
                break
    A7B = set('B12 M6 CMBFAN GASBOIL BOIL3 BOIL1 DRYSPLT B60 B13 M5 B37 P4 M4 CONDSPLT HXCALC DUPL1 B3 B15 B24 TURB B25 B55 B23 B38 B39'.split())
    outside = sorted(n for n in changed if A[n]['src'] not in A7B and A[n]['snk'] not in A7B)
    check(not outside, f'S1 -> S2 changed streams all touch Area 7 blocks (outside: {outside})')
    claimed = {'AIR', 'CMBIN', 'CNDST', 'EXGAS2', 'EXHAUST', 'GAS', 'STR5', 'SURPLUS'}
    NOTES.append(f'S1 -> S2 changed common streams: {sorted(changed)}; not in the SPEC_ROUND3 list: {sorted(changed - claimed)}; '
                 f'new in S2: {sorted(set(NAMES) - set(n1))}')
    totals_changed = sorted(n for n in changed if abs(A[n]['F'] - (m1[rF][n1[n]] or 0.)) > 1e-6)
    NOTES.append(f'S1 -> S2 streams whose total flow changed: {totals_changed}')
# -- A7 boundary: my own block set, crossing streams with flow > 0 (calc streams 137, STR56 excluded)
A7_BLOCKS = set('B12 M6 CMBFAN GASBOIL BOIL3 BOIL1 DRYSPLT B60 B13 M5 B37 P4 M4 CONDSPLT HXCALC DUPL1 B3 B15 B24 TURB B25 B55 B23'.split())
calc7 = {'137', 'STR56'}
k7in = sorted(n for n, s in A.items() if n not in calc7 and s['snk'] in A7_BLOCKS and s['src'] not in A7_BLOCKS and s['F'] > 0)
k7out = sorted(n for n, s in A.items() if n not in calc7 and s['src'] in A7_BLOCKS and s['snk'] not in A7_BLOCKS and s['F'] > 0)
check(k7in == sorted(KIN['A7'][0]) and k7out == sorted(KIN['A7'][1]), f'A7 Kubis boundary from topology: in {k7in} out {k7out}')
check(abs(CLOS['A7'][0]) < 0.05, f"A7 Kubis closure {CLOS['A7'][0]}")
rc7 = label_row(ws7, 'Area closure (out - in)')
check('Kubis closes' in ws7.cell(rc7, 13).value, 'A7 closure note: Kubis closes')
# -- block roles from the topology
check(A['AIRA']['snk'] == 'B3' and A['AIRB']['src'] == 'B3' and A['AIRB']['snk'] == 'B15' and A['STR31']['src'] == 'B15' and A['STR31']['snk'] == 'B24',
      'AIRA -> B3 -> AIRB -> B15 -> STR31 -> B24')
check(abs(A['STR31']['T'] - 25) < 1e-6 and A['STR31']['P'] == 1 and abs(A['STR31']['H'] - A['AIRA']['H']) < 1e-9, 'B3/B15 change nothing (pass-through)')
check(A['STR63']['src'] == 'B24' and A['STR63']['snk'] == 'TURB' and A['STR36']['src'] == 'TURB' and A['STR36']['snk'] == 'B25'
      and A['STR40']['src'] == 'B25' and A['STR40']['snk'] == 'B55' and A['STR66']['src'] == 'B55' and A['STR66']['snk'] == 'B23'
      and A['EXGAS3']['src'] == 'B23' and A['EXGAS3']['snk'] is None and A['CNDST']['snk'] == 'B23' and A['STR47']['src'] == 'B23'
      and A['STR47']['snk'] == 'BOIL3', 'turbine train topology B24 -> TURB -> B25 -> B55 -> B23; CNDST -> B23 -> STR47 -> BOIL3')
dB24 = (A['STR63']['H'] - A['SURPLUS']['H'] - A['STR31']['H'])
check(A['STR63']['P'] == 15.4 and abs(dB24 * IT / 0.99 - W('WREQ')) < 0.01, 'B24 compressor: 1 -> 15.4 atm; WREQ = dH (IT cal) / mech. eff. 0.99 (Turbine Table E18)')
check(abs(A['STR36']['H'] - A['STR63']['H']) < 1e-4 and abs(1 - A['STR36']['comp']['CH4'] / A['STR63']['comp']['CH4'] - 0.995) < 1e-9,
      'TURB adiabatic combustor, 99.5% CH4 conversion (Turbine Table E23)')
check(abs((A['STR36']['H'] - A['STR40']['H']) * IT + W('WGEN')) < 0.01, 'B25 expander: dH (IT cal) = -WGEN')
check(abs(A['STR66']['H'] - A['STR40']['H']) < 1e-6 and abs(A['STR66']['T'] - A['STR40']['T']) < 1e-6 and A['STR66']['P'] == A['STR40']['P'], 'B55 pass-through')
check(abs(W('STR52') / W('WGEN') - 0.015) < 1e-6 and tt['E39'].value == 98.5, 'STR52 = 1.5% of WGEN = generator loss (Turbine Table E39 98.5%)')
check(abs(W('STR44', 'WREQ') - W('WNET')) < 0.01 and abs(W('STR44', 'STR52') - W('WGEN')) < 0.01, 'WNET = STR44 + WREQ; WGEN = STR44 + STR52')
hot, cold = (A['STR66']['H'] - A['EXGAS3']['H']), (A['STR47']['H'] - A['CNDST']['H'])
check(abs(hot - cold) < 1e-6, 'B23 hot side = cold side')
check(A['CNDST']['VF'] == 0 and A['CNDST']['comp']['H2O'] == A['CNDST']['F'] and abs(A['STR47']['F'] * A['STR47']['VF'] - A['STR47']['Fvap']) < 1e-3,
      'CNDST all liquid water; STR47 vapor = F x VF')
NOTES.append(f"Aspen energy unit: B25 dH x 1163.0 = WGEN to {abs((A['STR36']['H'] - A['STR40']['H']) * IT + W('WGEN')):.1e} kW and "
             f"B24 dH x 1163.0 / 0.99 = WREQ to {abs(dB24 * IT / 0.99 - W('WREQ')):.1e} kW: Aspen kcal = IT kcal (4.1868 kJ); the script's "
             f"1162.22 understates every Aspen heat duty by {1 - MM / IT:.4%} (B23 {hot * MM:,.1f} vs {hot * IT:,.1f} kW)")
# status flips if the IT calorie were used (every Kubis heat value from Q() scales by IT/MM)
flips = []
for a, rows in ENERGY.items():
    ws = wb[SHEETS[a]]
    for item, (kv, mv) in rows.items():
        r = label_row(ws, item)
        csrc = str(ws.cell(r, 3).value or '')
        if kv and mv is not None and ('heat stream' in csrc or 'enthalpy flow' in csrc or csrc.startswith('Aspen QREB') or 'QCBP' in csrc):
            s0, s1 = status_of((mv - kv) / kv), status_of((mv - kv * IT / MM) / (kv * IT / MM))
            if s0 != s1:
                flips.append((a, item, s0, s1))
NOTES.append(f'status flips with the IT calorie: {flips}')
# -- text numbers in the A7 rows
def _t(item):
    return ws7.cell(label_row(ws7, item), 13).value or ''


def _c(item):
    return ws7.cell(label_row(ws7, item), 3).value or ''


ks = ws7.cell(cell_text(ws7, 1, 'Kubis'), 2).value
for frag in (f"{A['STR5']['F'] / A['BIOGAS']['F']:.0%} of the biogas", f"other {A['SURPLUS']['F'] / A['BIOGAS']['F']:.0%}",
             f"{A['SURPLUS']['comp']['CH4']:,.0f} kg/h CH4", f"B24 ({A['STR63']['T']:.0f} C, {A['STR63']['P']:.1f} atm)",
             f"TURB ({A['STR36']['T']:,.0f} C)", f"B25 ({A['STR40']['T']:.0f} C exhaust", f"a {A['STR47']['VF']:.0%} vapor stream",
             f"EXGAS3 leaves at {A['EXGAS3']['T']:.0f} C"):
    check(frag in ks, f'A7 Kubis structure text contains {frag!r}')
check({x['src'] for x in A.values() if x['snk'] == 'M6' and x['F'] > 0} == {None, 'FPRESS'} and A['GAS']['snk'] == 'CMBFAN' and A['STR5']['snk'] == 'CMBFAN'
      and A['CMBIN']['snk'] == 'GASBOIL' and A['EXHAUST']['snk'] == 'BOIL3' and A['NG']['F'] == 0, 'AIR + 123C -> M6 -> CMBFAN (+STR5) -> GASBOIL -> BOIL3; NG 0')
mstr = ws7.cell(cell_text(ws7, 1, 'Model'), 2).value
for frag in (f"sends {F('BiogasSplit_to_boiler') / F('s67'):.0%} to", f"{F('natural_gas'):,.0f} kg/h natural gas",
             f"The {F('BiogasSplit_to_turbine') / F('s67'):.0%} turbine split", f"({F('T6_BiogasTurbine_cleaned_fuel'):,.0f} kg/h)"):
    check(frag in mstr, f'A7 model structure text contains {frag!r}')
check(SID['T6_recovered_steam']['sink'] == 'T6_StripperRecoveredSteam' and abs(DRS['T6_StripperRecoveredSteam']['Heat to stripper reboiler']
      - DRS['T6_TurbineExhaustHRX']['Recovered heat']) < 1e-6, 'model exhaust steam -> stripper reboiler')
t = _t('Biogas to the turbine (kg/h)')
check(f"Kubis {A['SURPLUS']['F'] / A['BIOGAS']['F']:.1%} (Mastersheet!E51)" in t and f"model {F('BiogasSplit_to_turbine') / F('s67'):.1%}" in t
      and f"{F('s67') / A['BIOGAS']['F'] - 1:+.0%} larger" in t, 'turbine biogas text numbers')
check(f"{tt['J3'].value:,.1f}" in _c('CH4 to the turbine (kg/h)'), 'CH4 row quotes J3')
fuel_frac = comp('T6_BiogasTurbine_cleaned_fuel')['CH4'] / comp('s67')['CH4']
NOTES.append(f"model turbine fuel CH4 = {fuel_frac:.4%} of digester CH4 (split {F('BiogasSplit_to_turbine') / F('s67'):.2%}, Kubis 38%); "
             f"digester CH4 ratio model/Kubis {comp('s67')['CH4'] / A['BIOGAS']['comp']['CH4']:.4f}; turbine CH4 ratio "
             f"{comp('T6_BiogasTurbine_cleaned_fuel')['CH4'] / A['SURPLUS']['comp']['CH4']:.4f}; why-text: {_t('CH4 to the turbine (kg/h)')!r}")
check(f"Kubis {A['SURPLUS']['F'] / A['AIRA']['F']:.3f}, model {F('T6_BiogasTurbine_cleaned_fuel') / F('BiogasTurbine_combustion_air'):.3f}"
      in _t('Turbine inlet temperature (C)'), 'fuel/air ratios')
check(f"E26: {tt['E26'].value}" in _c('Turbine inlet temperature (C)') and 'Inlet Temperature' in tt['C26'].value, 'E26 = turbine inlet T 1342')
check(f"E30: {tt['E30'].value}" in _c('Turbine exhaust temperature (C)'), 'E30 quoted')
check(f"L3: {-tt['L3'].value:,.1f}" in _c('Turbine net electric power'), 'L3 quoted')
t = _t('Turbine net electric power')
check(f"{comp('T6_BiogasTurbine_cleaned_fuel')['CH4'] / A['SURPLUS']['comp']['CH4'] - 1:.0%} more CH4" in t and f"STR52 ({W('STR52'):,.0f} kW" in t,
      'net power text numbers')
NOTES.append(f'net power text: {t!r}')
t = _t('Turbine exhaust heat recovered (B23 / T6_TurbineExhaustHRX)')
check(f"({TC('BiogasTurbine_exhaust'):.0f} vs {A['STR66']['T']:.0f} C)" in t and f"({F('BiogasTurbine_exhaust'):,.0f} vs {A['STR66']['F']:,.0f} kg/h)" in t,
      'B23 text numbers')
check(abs(A['EXGAS3']['T'] - 158) < 0.5 and abs(TC('BiogasTurbine_exhaust_cooled') - 158) < 0.5
      and abs(DRS['T6_TurbineExhaustHRX']['Exhaust outlet temperature'] - 273.15 - TC('BiogasTurbine_exhaust_cooled')) < 1e-6, 'both leave at about 158 C')
check(f"{A['STR66']['T']:.0f} -> {A['EXGAS3']['T']:.0f} C" in _c('Turbine exhaust heat recovered (B23 / T6_TurbineExhaustHRX)'), 'B23 source temps')
t = _t('Steam raised from the turbine exhaust (kg/h)')
check(f"{A['CNDST']['F']:,.0f} kg/h of condensate" in t and f"{A['STR47']['VF']:.0%}-vapor" in t and f"{F('T6_recovered_condensate'):,.0f} kg/h" in t,
      'steam text numbers')
check(f"{A['STR47']['VF']:.3f}" in _c('Steam raised from the turbine exhaust (kg/h)'), 'STR47 VF quoted')
check(abs(F('T6_recovered_steam') - DRS['T6_TurbineExhaustHRX']['Steam']) < 1e-6, 'model Steam = recovered steam flow')
cmp_drv = [DRS[u]['Driver efficiency'] for u in ('BiogasTurbine_AirComp', 'BiogasTurbine_FuelComp')]
check(all(abs(x - 0.99 / 0.985) < 1e-9 for x in cmp_drv), f'model turbine compressor driver efficiency = 0.99/0.985 ({cmp_drv})')
m_fluid = sum(DRS[u]['Ideal power'] for u in ('BiogasTurbine_AirComp', 'BiogasTurbine_FuelComp')) / 0.88
NOTES.append(f"compressor basis: Kubis WREQ {W('WREQ'):,.1f} = fluid {dB24 * IT:,.1f} / 0.99; model {power('BiogasTurbine_AirComp', 'BiogasTurbine_FuelComp'):,.1f} = "
             f"fluid {m_fluid:,.1f} x 0.985/0.99 (driver efficiency {cmp_drv[0]:.6f} > 1); same-basis model value {m_fluid / 0.99:,.1f} "
             f"({m_fluid / 0.99 / W('WREQ') - 1:+.2%}); why-text: {_t('Turbine compressors')!r}")
exp_prod = UN['BiogasTurbine_Expander']['power_production_kW']
check(abs(exp_prod - power('BiogasTurbine_AirComp', 'BiogasTurbine_FuelComp') - DRS['BiogasTurbine_Expander']['Package net electric power']) < 1e-6,
      'model package net = expander electric production - compressor power')
NOTES.append(f"net basis: Kubis WNET = 0.985 x expander - compressor/0.99; model = 0.985 x (expander - compressor/0.99); Kubis on the model "
             f"convention {-(W('STR44') + W('WREQ') * 0.985):,.1f} kW vs reported {-W('WNET'):,.1f}")
# Read me scenario line
rs = rmt['Aspen scenario']
for frag in (f"{A['SURPLUS']['comp']['CH4']:,.1f} kg/h CH4", f"Scenario 2: {tt['J3'].value:,.1f}", f"{-W('WNET'):,.1f} kW", f"L3: {-tt['L3'].value:,.1f}",
             f"CO2 {A['EXGAS2']['comp']['CO2']:,.0f} kg/h", f"E38: {ms['E38'].value:,.0f}"):
    check(frag in rs, f'Read me scenario line contains {frag!r}')
check(label_row(ws8, 'Total cooling-water duty (Aspen)') > 0, 'A8 QCOOL label')

# ---- post-round-3 writer edits (added by the writer after round 3; not independently re-checked)
_a7 = wb['A7 Steam and power']
_txt = ' '.join(str(c.value) for row in _a7.iter_rows() for c in row if isinstance(c.value, str))
_drv = [x['value'] for x in d['unit_design_results'] if x['unit'] == 'BiogasTurbine_AirComp' and x['item'] == 'Driver efficiency'][0]
_mpow = sum(u['power_consumption_kW'] for u in d['units'] if u['ID'] in ('BiogasTurbine_AirComp', 'BiogasTurbine_FuelComp'))
_kb = _mpow * _drv / 0.99
_kn = 0.985 * (-W('WGEN') - W('WREQ'))
check(f'{_kb:,.0f} kW' in _txt, f'A7 compressor text quotes model on Kubis basis {_kb:,.0f} kW')
check(f'{_kn:,.0f} kW' in _txt, f'A7 net-power text quotes Kubis on model convention {_kn:,.0f} kW')
check('generator loss' in _txt and 'B55 passes it on unchanged' in _txt, 'A7 STR52 and B55 text')

print(f'checks run: {NCHK[0]}; failures: {len(FAILS)}')
for f_ in FAILS:
    print('FAIL', f_)
for n_ in NOTES:
    print('NOTE', n_)
sys.exit(1 if FAILS else 0)
