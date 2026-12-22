#!/usr/bin/env python3
"""Independent checker (round 3: S26 electricity, S70 excl. U101, S11 dose ratio, S22 sign, E06 residual, Composition E75) for refresh_kubis_comparison_2026_11_18.py (does NOT import the target).

Opens the produced mass/energy workbook, the run record JSON and the two Kubis workbooks,
re-derives the numbers independently and asserts them (rel tol 1e-6 unless stated).
Also checks every Δ/Status formula references its own row, and reports basis problems.

Usage: python3 check_basis_refresh_2026_11_18.py ME_XLSX RUN_RECORD_JSON TEA_MASTERSHEET_XLSX TEA_ECONOMICS_XLSM
  (written by the independent checker; updated 2026-11-18 by the writer for the final note wording and for file arguments;
   last run in the cloud workspace: all checks OK. Not yet run on Kay's machine.)
"""
import json
import re
import sys
from collections import defaultdict

from openpyxl import load_workbook

ME, RR, KMS, KEC = (sys.argv[1:5] if len(sys.argv) >= 5 else
                     ('/home/claude/refresh/out/Kubis_vs_Model_Mass_Energy_Balance_2026-11-18.xlsx',
                      '/home/claude/refresh/in/baseline_record_ethanol_2019_wwt_splice.json',
                      '/home/claude/data2/kubis.xlsx', '/home/claude/data7/econ.xlsm'))

n_ok, fails = 0, []


def check(label, got, want, rtol=1e-6, atol=1e-9):
    global n_ok
    ok = got is not None and want is not None and abs(got - want) <= max(atol, rtol * abs(want))
    print(f"{'OK  ' if ok else 'FAIL'} {label:62s} workbook={got!r:>24}  independent={want!r}")
    if ok:
        n_ok += 1
    else:
        fails.append(label)


# ------------------------------------------------------------------ run record (own parsing)
d = json.load(open(RR))
streams = {s['ID']: s for s in d['streams'] if s['ID']}
byidx = {s['index']: s for s in d['streams']}
comp_i = defaultdict(dict)
for c in d['stream_components']:
    comp_i[c['stream_index']][c['chemical']] = c['mass_kg_per_hr']


def F(sid):
    return streams[sid]['F_mass_kg_per_hr']


def x(sid, chem):
    return comp_i[streams[sid]['index']].get(chem, 0.0)


units = {u['ID']: u for u in d['units']}
design = defaultdict(dict)
for r in d['unit_design_results']:
    design[r['unit']][r['item']] = r['value']

# own formula table (independent re-typing; cross-checked against biorefineries.cellulosic chemicals)
AWT = {'C': 12.011, 'H': 1.008, 'N': 14.007, 'O': 15.999, 'S': 32.06}
FORM = {
    'Water': 'H2O', 'Ethanol': 'C2H6O', 'AceticAcid': 'C2H4O2', 'Acetate': 'C2H4O2', 'Furfural': 'C5H4O2',
    'Glycerol': 'C3H8O3', 'LacticAcid': 'C3H6O3', 'SuccinicAcid': 'C4H6O4', 'Urea': 'CH4N2O', 'HMF': 'C6H6O3',
    'N2': 'N2', 'O2': 'O2', 'CH4': 'CH4', 'CO2': 'CO2', 'Glucose': 'C6H12O6', 'Xylose': 'C5H10O5',
    'Sucrose': 'C12H22O11', 'Mannose': 'C6H12O6', 'Galactose': 'C6H12O6', 'Arabinose': 'C5H10O5',
    'Extract': 'C6H12O6', 'Lignin': 'C8H8O3', 'SolubleLignin': 'C8H8O3', 'GlucoseOligomer': 'C6H10O5',
    'GalactoseOligomer': 'C6H10O5', 'MannoseOligomer': 'C6H10O5', 'XyloseOligomer': 'C5H8O4',
    'ArabinoseOligomer': 'C5H8O4', 'C_thermocellum': 'CH1.8O0.5N0.2', 'Protein': 'CH1.57O0.31N0.29S0.007',
    'Glucan': 'C6H10O5', 'Xylan': 'C5H8O4', 'Xylitol': 'C5H12O5', 'Arabitol': 'C5H12O5',
    'CSL': 'CH2.8925O1.3275N0.0725S0.00175', 'Arabinan': 'C5H8O4', 'Mannan': 'C6H10O5', 'Galactan': 'C6H10O5',
    'WWTsludge': 'CH1.64O0.39N0.23S0.0035', 'Ash': None,
}


def cfrac(chem):
    f = FORM[chem]
    if f is None:
        return 0.0
    tot = 0.0
    nC = 0.0
    for el, n in re.findall(r'([A-Z][a-z]?)(\d*\.?\d*)', f):
        n = float(n) if n else 1.0
        tot += AWT[el] * n
        if el == 'C':
            nC += n
    return AWT['C'] * nC / tot


def Cidx(i):
    return sum(m * cfrac(k) for k, m in comp_i[i].items())


def C(sid):
    return Cidx(streams[sid]['index'])


feeds = [s for s in d['streams'] if s['source'] is None and s['F_mass_kg_per_hr'] > 0]
prods = [s for s in d['streams'] if s['sink'] is None and s['F_mass_kg_per_hr'] > 0]

# ------------------------------------------------------------------ Kubis
kv = load_workbook(KMS, data_only=True, read_only=True)
ev = load_workbook(KEC, data_only=True, read_only=True)
MSv = kv['Mastersheet']
assert str(MSv['E3'].value).startswith('Scenario 2')


def mse(r):
    return MSv.cell(r, 5).value


# ------------------------------------------------------------------ workbook
wb = load_workbook(ME)
wbv = load_workbook(ME, data_only=True)


def rows_by_id(ws):
    out = {}
    for r in range(1, ws.max_row + 1):
        v = ws.cell(r, 1).value
        if isinstance(v, str) and re.fullmatch(r'[SCEHW]\d\d', v):
            out[v] = r
    return out


so = wb['Section I-O']
S_ = rows_by_id(so)
cb = wb['Carbon balance']
C_ = rows_by_id(cb)
eb = wb['Energy balance']
E_ = rows_by_id(eb)
wsb = wb['Water balance']
W_ = rows_by_id(wsb)


def gv(ws, idx, ID, col):
    return ws.cell(idx[ID], col).value


print('=== Section I-O')
DRY = F('corn_stover') - x('corn_stover', 'Water')
check('S02 model dry stover', gv(so, S_, 'S02', 6), DRY)
check('S02 Kubis Mastersheet!E7', gv(so, S_, 'S02', 4), mse(7))
eth_made = x('s73', 'Ethanol') + x('s74', 'Ethanol')
check('S14 model ethanol made', gv(so, S_, 'S14', 6), eth_made)
check('S14 Kubis Fermentors!G12', gv(so, S_, 'S14', 4), ev['Fermentors']['G12'].value)
check('S15 model titer g/L', gv(so, S_, 'S15', 6), eth_made / (F('s73') + F('s74')) * 1000)
check('S19 Kubis (Water L24+L26) kW', gv(so, S_, 'S19', 4),
      (kv['Water']['L24'].value + kv['Water']['L26'].value) * 1e6 * 4.184 / 3600)
r337_cool = sum(-h['duty_kJ_per_hr'] for h in units['R337']['heat_utilities']
                if h['agent'] == 'cooling_water' and h['duty_kJ_per_hr'] < 0) / 3600
check('S19 model R337 cooling kW', gv(so, S_, 'S19', 6), r337_cool)
check('S30 Kubis Boilers+Turbines!K6', gv(so, S_, 'S30', 4), ev['Boilers+Turbines']['K6'].value)
check('S33 Kubis Water!L27 -> kW', gv(so, S_, 'S33', 4), kv['Water']['L27'].value * 1162.2222222222222)
ct = sum(h['duty_kJ_per_hr'] for h in units['CT']['heat_utilities'] if h['agent'] == 'cooling_water') / 3600
cool_sum = sum(-h['duty_kJ_per_hr'] for u in units.values() if u['ID'] != 'CT' for h in u['heat_utilities']
               if h['agent'] == 'cooling_water' and h['duty_kJ_per_hr'] < 0) / 3600
check('S33 model CT duty = sum unit cooling', gv(so, S_, 'S33', 6), cool_sum)
check('   CT facility duty equals sum', ct, cool_sum)
check('S34 Kubis Water!D5', gv(so, S_, 'S34', 4), kv['Water']['D5'].value)
check('S34 model CT flow x 18.015', gv(so, S_, 'S34', 6), design['CT']['Flow rate'] * 18.015)
# S42-S44 pellets (round 2: insoluble-solids basis). Insoluble set = BioSTEAM solid-phase species present in the pellet
dry_pel = F('PLT_pellet_bagged') - x('PLT_pellet_bagged', 'Water')
# 'CProtein' ADDED 2026-12-18 (see refresh_kubis_comparison_2026_11_18.py PEL_INSOL)
INSOL = {'Glucan', 'Xylan', 'Arabinan', 'Galactan', 'Mannan', 'Lignin', 'Acetate', 'Protein', 'CProtein', 'Ash', 'C_thermocellum', 'WWTsludge'}
pel = comp_i[streams['PLT_pellet_bagged']['index']]
insol = sum(v for k, v in pel.items() if k in INSOL)
solub = sum(v for k, v in pel.items() if k not in INSOL and k != 'Water')
check('S42 model pellets wet', gv(so, S_, 'S42', 6), F('PLT_pellet_bagged'))
check('S42 Kubis E75', gv(so, S_, 'S42', 4), mse(75))
check('S43 model pellet insolubles', gv(so, S_, 'S43', 6), insol)
check('S43 Kubis E75*(1-E76)', gv(so, S_, 'S43', 4), mse(75) * (1 - mse(76)))
lh = kv['LHVs']
O7 = sum(lh[f'O{r}'].value or 0 for r in range(10, 26))
check('   LHVs!O7 recomputed vs cached', O7, lh['O7'].value)
print(f'     Kubis E75*(1-E76) {mse(75) * (1 - mse(76)):,.2f} vs LHVs!O7 {O7:,.2f} (rel {mse(75) * (1 - mse(76)) / O7 - 1:+.5%})')
check('S44 model liquid fraction', gv(so, S_, 'S44', 6), (x('PLT_pellet_bagged', 'Water') + solub) / F('PLT_pellet_bagged'))
check('S44 Kubis E76', gv(so, S_, 'S44', 4), mse(76))
s44n = gv(so, S_, 'S44', 10)
for w in (f"{x('PLT_pellet_bagged', 'Water') / F('PLT_pellet_bagged'):.4f}", f'{solub:,.0f}'):
    (n_ok := n_ok + 1) if w in s44n else fails.append(f'S44 note missing {w}')
# Composition sheet totals
cs = wb['Composition']
csv_ = wbv['Composition']
crow = {cs.cell(r, 1).value: r for r in range(1, cs.max_row + 1) if cs.cell(r, 1).value}
r_ins, r_tot = crow['Insoluble solids, total'], crow['Pellets, total']
check('Comp insoluble total (model)', csv_.cell(r_ins, 3).value, insol)
check('Comp insoluble total (Kubis) = LHVs!O7', csv_.cell(r_ins, 2).value, O7)
check('Comp solubles (model)', csv_.cell(crow['Liquid: solubles (model)'], 3).value, solub)
check('Comp label has no trailing space', float('Liquid: solubles (model) ' in crow), 0.0, atol=0)
check('Comp pellets total (model) = PLT_pellet_bagged', csv_.cell(r_tot, 3).value, F('PLT_pellet_bagged'))
check('Comp pellets total (Kubis) = Mastersheet!E75 exactly', csv_.cell(r_tot, 2).value, mse(75), rtol=1e-12)
check('Comp Kubis liquid row = E75*E76', csv_.cell(crow['Liquid: water (model) / water + solubles (Kubis)'], 2).value, mse(75) * mse(76))
w = f"{O7 + mse(75) * mse(76):,.1f}"
(n_ok := n_ok + 1) if w in (cs.cell(r_tot, 6).value or '') else fails.append(f'Comp total note missing {w}')
gl = x('PLT_pellet_bagged', 'Glucan') / x('corn_stover', 'Glucan'); xy = x('PLT_pellet_bagged', 'Xylan') / x('corn_stover', 'Xylan')
FCv = kv['carbon fractions']; kfeed = {FCv[f'G{r}'].value: FCv[f'I{r}'].value for r in range(11, 75) if FCv[f'G{r}'].value}
kpel = {lh[f'N{r}'].value: lh[f'O{r}'].value for r in range(10, 26) if lh[f'N{r}'].value}
for lab, want_ in (('Cellulose / glucan', (f'Pellet glucan is {gl:.1%}', f"hold {kpel['CELLULOS'] / kfeed['CELLULOS']:.1%}")),
                   ('Xylan', (f'Pellet xylan is {xy:.1%}', f"hold {kpel['XYLAN'] / kfeed['XYLAN']:.1%}"))):
    rows_ = [r for r in range(1, cs.max_row + 1) if cs.cell(r, 1).value == lab]
    nt = cs.cell(rows_[-1], 6).value or ''
    for w in want_:
        (n_ok := n_ok + 1) if w in nt else fails.append(f'Comp {lab} note missing {w}')
print(f'     Comp Kubis pellets total {csv_.cell(r_tot, 2).value:,.3f} vs Mastersheet!E75 {mse(75):,.3f} '
      f'(diff {csv_.cell(r_tot, 2).value - mse(75):+,.3f}: O7 basis + E75*E76 basis mixed)')
# S41 dryer loss
hot = comp_i[streams['PLT_dryer_hot_air']['index']]
loss = sum(v for k, v in hot.items() if k not in ('Water', 'N2', 'O2'))
check('S41 dryer solids loss', gv(so, S_, 'S41', 6), loss)
cake = comp_i[streams['PLT_mixed_cake']['index']]
cake_dry = sum(v for k, v in cake.items() if k != 'Water')
print(f'     dryer loss fraction = {loss / cake_dry:.4f} (note says 5.0%)')
# S51 BOD (Kubis BOD sheet factors re-read from the sheet, not typed)
B = ev['BOD']
kfac = {}
for r in range(8, 27):
    name, f = B.cell(r, 1).value, B.cell(r, 9).value
    if f:
        kfac[str(name).strip().lower()] = f
MAP = {'ethanol': ['Ethanol'], 'glucose': ['Glucose'], 'galactose': ['Galactose'], 'mannose': ['Mannose'],
       'xylose': ['Xylose'], 'arabinose': ['Arabinose'], 'sucrose': ['Sucrose'], 'extract': ['Extract'],
       'acetic acid': ['AceticAcid'], 'lactic acid': ['LacticAcid']}
assert set(kfac) == set(MAP), set(kfac) ^ set(MAP)
bod = sum(x('s50', m) * kfac[k] for k, ms in MAP.items() for m in ms)
check('S51 model BOD (Kubis method)', gv(so, S_, 'S51', 6), bod)
check('S51 Kubis AD!E23', gv(so, S_, 'S51', 4), ev['AD']['E23'].value)
# S52 organics digested outside the BOD list
ad_out = defaultdict(float)
for sid in ('biogas', 's51', 's52'):
    for k, v in comp_i[streams[sid]['index']].items():
        ad_out[k] += v
bod_set = {m for ms in MAP.values() for m in ms}
other = sum(v - ad_out.get(k, 0.) for k, v in comp_i[streams['s50']['index']].items()
            if k not in bod_set and k != 'Water' and v - ad_out.get(k, 0.) > 0)
check('S52 organics digested outside BOD list', gv(so, S_, 'S52', 6), other)
# S53-S55 biogas
MWs = {'Water': 18.01528, 'CH4': 16.04246, 'CO2': 44.0095, 'Ethanol': 46.06844, 'AceticAcid': 60.05196,
       'Furfural': 96.08406, 'Glycerol': 92.09382, 'LacticAcid': 90.07794, 'SuccinicAcid': 118.08804}
bg = {k: v / MWs[k] for k, v in comp_i[streams['biogas']['index']].items() if v > 0}
check('S53 biogas Nm3/h (wet, 22.414)', gv(so, S_, 'S53', 6), sum(bg.values()) * 22.414)
check('S54 CH4 vol% wet', gv(so, S_, 'S54', 6), 100 * bg['CH4'] / sum(bg.values()))
check('S55 CO2 vol% wet', gv(so, S_, 'S55', 6), 100 * bg['CO2'] / sum(bg.values()))
check('S54 Kubis AD table!E12', gv(so, S_, 'S54', 4), ev['AD table']['E12'].value)
B_ = ev['BOD']
kw = B_['N96'].value / (B_['N96'].value + B_['N97'].value + B_['N98'].value) * 100
check('S54 Kubis water vapour BOD!N100 recomputed', B_['N100'].value, kw)
k_dry = 100 * ev['AD table']['E12'].value / (100 - kw)
m_dry = 100 * bg['CH4'] / (sum(bg.values()) - bg['Water'])
m_wv = 100 * bg['Water'] / sum(bg.values())
s54n = gv(so, S_, 'S54', 10)
for w in (f'{kw:.1f} vol%', f'model {m_wv:.1f}%', f'Kubis CH4 {k_dry:.1f}%', f'model {m_dry:.1f}%'):
    (n_ok := n_ok + 1) if w in s54n else fails.append(f'S54 note missing {w}')
print(f'     S54 Kubis wet sum N100+N101+N102 = {B_["N100"].value + B_["N101"].value + B_["N102"].value:.6f}')
# S16
eth_made_ = x('s73', 'Ethanol') + x('s74', 'Ethanol')
r337_o2 = sum(comp_i[s['index']].get('O2', 0.) for s in d['streams'] if s['source'] == 'R337') \
    - sum(comp_i[s['index']].get('O2', 0.) for s in d['streams'] if s['sink'] == 'R337')
r337_c = sum(Cidx(s['index']) for s in d['streams'] if s['source'] == 'R337') \
    - sum(Cidx(s['index']) for s in d['streams'] if s['sink'] == 'R337')
s16n = gv(so, S_, 'S16', 10)
for w in (f"model {x('vent', 'CO2') / eth_made_:.3f}", f"Kubis {mse(33) / ev['Fermentors']['G12'].value:.3f}",
          f'{44.0095 / 46.06844:.3f}', f'loses {-r337_c:,.0f} kg C/h', f'makes {r337_o2:,.0f} kg/h O2'):
    (n_ok := n_ok + 1) if w in s16n else fails.append(f'S16 note missing {w}')
print(f'     S16: vent CO2/EtOH {x("vent", "CO2") / eth_made_:.4f} < floor {44.0095 / 46.06844:.4f}; R337 C {r337_c:+.1f}, O2 {r337_o2:.1f}; '
      f"CO2 in s74 {x('s74', 'CO2')}")
# S26 compressor work without drive
mvr_p = units['T6_LiveSteamRec_Compressor']['power_consumption_kW']
check('S26 model electricity = T6_LiveSteamRec_Compressor power', gv(so, S_, 'S26', 6), mvr_p)
shaft = mvr_p * design['T6_LiveSteamRec_Compressor']['Driver efficiency']
check('   shaft = Ideal power / 0.75 isentropic (cross-check)', shaft, design['T6_LiveSteamRec_Compressor']['Ideal power'] / 0.75)
s26n = gv(so, S_, 'S26', 10)
for w in (f'{shaft:,.0f} kW', f"({shaft / kv['Elec.']['X40'].value - 1:+.1%})", 'CAPEX!D67', 'P107',
          f"{design['T6_LiveSteamRec_Compressor']['Driver efficiency']}"):
    (n_ok := n_ok + 1) if w in s26n else fails.append(f'S26 note missing {w}')
check('Kubis Elec.!X40 ~ CAPEX!D66 (no drive loss)', kv['Elec.']['X40'].value, ev['CAPEX']['D66'].value, rtol=1e-3)
check('Kubis CAPEX!D67 drive kW = D66', ev['CAPEX']['D67'].value, ev['CAPEX']['D66'].value)
(n_ok := n_ok + 1) if gv(so, S_, 'S26', 11).startswith('To check') else fails.append('S26 triage')
check('S26 Kubis Elec.!X40', gv(so, S_, 'S26', 4), kv['Elec.']['X40'].value)
(n_ok := n_ok + 1) if 'Elec.' in str(gv(so, S_, 'S26', 5)) and 'X40' in str(gv(so, S_, 'S26', 5)) else fails.append('S26 source not Elec.!X40')
print(f"     Kubis Elec.!X40 (MVR, counted as electricity in WTOTAL) = {kv['Elec.']['X40'].value}")
# S60 model split
check('S60 model split CH4', gv(so, S_, 'S60', 6), x('BiogasSplit_to_turbine', 'CH4') / x('biogas', 'CH4'))
# S70 note
s70n = gv(so, S_, 'S70', 10)
tc = units['BiogasTurbine_AirComp']['power_consumption_kW'] + units['BiogasTurbine_FuelComp']['power_consumption_kW']
dem = d['system_electricity']['sum_unit_power_consumption_kW'] - tc - units['U101']['power_consumption_kW']
check('S70 model demand excl. turbine comps and U101', gv(so, S_, 'S70', 6), dem)
for w in (f"{units['U101']['power_consumption_kW']:,.0f} kW U101", f"his {kv['Elec.']['X25'].value:,.0f} kW"):
    (n_ok := n_ok + 1) if w in s70n else fails.append(f'S70 note missing {w}')
check('Kubis Elec.!X42 = X41 - X25', kv['Elec.']['X42'].value, kv['Elec.']['X41'].value - kv['Elec.']['X25'].value)
check('Kubis Mastersheet!E16 = Elec.!X42', mse(16), kv['Elec.']['X42'].value)
# S11 note
s11n = gv(so, S_, 'S11', 10)
w = f"{kv['carbon fractions']['X11'].value:,.0f} kg/h water ({kv['carbon fractions']['X11'].value / mse(101):.0%}; "
(n_ok := n_ok + 1) if w in s11n else fails.append(f'S11 note missing {w}')
w = f"{C('CSL') / mse(103):.2f}x Kubis (C03)"
(n_ok := n_ok + 1) if w in s11n else fails.append(f'S11 note missing {w}')
(n_ok := n_ok + 1) if 'Protein/4 + Water/2 + LacticAcid/4' in s11n else fails.append('S11 note missing CSL lump formula')
(n_ok := n_ok + 1) if 'STR27' in str(kv['carbon fractions']['V3'].value) and 'Scenario 1' in str(kv['carbon fractions']['V3'].value) else fails.append('carbon fractions V3 not STR27 S1')
csl_water_mass = 0.5 * 18.01528 / (12.011 + 2.8925 * 1.008 + 1.3275 * 15.999 + 0.0725 * 14.007 + 0.00175 * 32.06)
print(f"     S11: model CSL lumped formula = Protein/4 + H2O/2 + LacticAcid/4 per mol C (biorefineries cellulosic/chemicals.py:276-280);"
      f" embedded water {csl_water_mass:.1%} by mass -> non-water dose ratio {F('CSL') * (1 - csl_water_mass) / (mse(101) - kv['carbon fractions']['X11'].value):.2f}x"
      f" (NREL ref basis 50 wt% water -> {F('CSL') * 0.5 / (mse(101) - kv['carbon fractions']['X11'].value):.2f}x)")
print(f"     S11: model CSL water = {x('CSL', 'Water')}; Kubis CSL stream X6 = {kv['carbon fractions']['X6'].value}")
# S66/S67 turbine
net = design['BiogasTurbine_Expander']['Package net electric power']
ch4t = x('T6_BiogasTurbine_cleaned_fuel', 'CH4')
check('S66 Kubis -Turbine Table!L3', gv(so, S_, 'S66', 4), -kv['Turbine Table']['L3'].value)
check('S67 model thermal eff', gv(so, S_, 'S67', 6), net * 3.6 / (ch4t * 50))
check('S70 Kubis Mastersheet!E16', gv(so, S_, 'S70', 4), mse(16))
check('S72 model net import kW', gv(so, S_, 'S72', 6), d['system_electricity']['net_consumption_kWh_per_yr'] / 8410)

# S22 beer-gap decomposition (re-derived, compare against the printed note)
K_beer, K_scr, K_ferm, K_off = (ev['CAPEX']['D26'].value, ev['CAPEX']['D80'].value,
                                ev['Fermentors']['G9'].value, ev['CAPEX']['D79'].value)
beer_gap = F('s33') - K_beer
scr_gap = F('s28') - K_scr
liq_gap = F('s74') - (K_ferm - K_off)
rest = beer_gap - scr_gap - liq_gap
note = gv(so, S_, 'S22', 10)
want = f'{beer_gap:+,.0f}', f'{scr_gap:+,.0f}', f'{liq_gap:+,.0f}', f'{rest:+,.0f}'
print('     S22 independent decomposition', want, '| model s74+s28-s33 =', round(F('s74') + F('s28') - F('s33'), 3),
      '| Kubis (106-vent)+SCRBOT-BEER =', round(K_ferm - K_off + K_scr - K_beer, 1))
m_rest = re.search(r'The remaining ([+-][\d,]+) kg/h', note)
if m_rest:
    printed = float(m_rest.group(1).replace(',', ''))
    print(f'     S22 printed parts sum: {scr_gap:+,.0f} {liq_gap:+,.0f} {printed:+,.0f} = {scr_gap + liq_gap + printed:+,.0f} '
          f'vs stated total {beer_gap:+,.0f}')
    check('S22 printed parts sum to beer gap (atol 2)', scr_gap + liq_gap + printed, beer_gap, rtol=0, atol=2)
for w in want:
    if w not in note:
        fails.append(f'S22 note missing {w}')
        print('FAIL S22 note missing', w)
    else:
        n_ok += 1
# S32 fuel arithmetic
duty = design['BT']['Boiler steam duty (cost basis)']
bfuel = x('BiogasSplit_to_boiler', 'CH4') * 50 / 3.6
ng_kW = x('natural_gas', 'CH4') * 50 / 3.6
print(f'     S32: need {duty / 0.8:,.0f} kW, biogas {bfuel:,.0f}, NG {ng_kW:,.0f}, biogas+NG {bfuel + ng_kW:,.0f} '
      f'(BioSTEAM boiler burns fuel to meet duty/eff; gap {duty / 0.8 - bfuel - ng_kW:,.0f} kW = trace organics/LHV basis)')

for ID, ws_, idx in (('S30', so, S_), ('H01', eb, E_)):
    t = gv(ws_, idx, ID, 7)
    (n_ok := n_ok + 1) if "'Boiler steam duty' (= BT low-pressure steam duty)" in t and 'cost basis' not in t else fails.append(f'{ID} source text')
bt_lp = sum(-h['duty_kJ_per_hr'] for h in units['BT']['heat_utilities'] if h['agent'] == 'low_pressure_steam') / 3600
check('BT Boiler steam duty = BT low-pressure steam duty', design['BT']['Boiler steam duty (cost basis)'], bt_lp)
t = gv(so, S_, 'S43', 5)
(n_ok := n_ok + 1) if f"LHVs!O7 sums them to {lh['O7'].value:,.0f}" in t and '(= LHVs!O7' not in t else fails.append('S43 source text')
for ID, n in (('S54', 'N101'), ('S55', 'N102')):
    t = gv(so, S_, ID, 5)
    (n_ok := n_ok + 1) if f"external link [6] 'Copy of July 2021 C to N ratio calculations 1.9.22.xlsx' BOD!{n}" in t else fails.append(f'{ID} provenance')
check('AD table E12 = BOD!N101 (this workbook)', ev['AD table']['E12'].value, ev['BOD']['N101'].value)
check('AD table E13 = BOD!N102 (this workbook)', ev['AD table']['E13'].value, ev['BOD']['N102'].value)
(n_ok := n_ok + 1) if 'Stream BIOGAS Scenario 1 12.17.21' == ev['BOD']['M83'].value else fails.append('BOD!M83 stream label')
eb_a2 = eb['A2'].value
(n_ok := n_ok + 1) if 'pellets 18.3939 MJ/kg of insoluble solids' in eb_a2 else fails.append('Energy A2 pellets basis')

print('=== Carbon balance')
for sid in ('corn_stover', 'CSL', 'Urea_purchased', 'natural_gas', 'PLT_dryer_natural_gas'):
    pass
C_IN = C('corn_stover') + C('CSL') + C('Urea_purchased') + C('natural_gas') + C('PLT_dryer_natural_gas')
outs = ['ethanol_product', 'vent', 'PLT_pellet_bagged', 'emissions', 'BiogasTurbine_exhaust_cooled',
        'AD_wastewater_discharge', 'PLT_dryer_emissions', 'PLT_dryer_hot_air']
C_OUT = sum(C(s) for s in outs)
other_c = [p['ID'] for p in prods if Cidx(p['index']) > 1e-9 and p['ID'] not in outs]
print('     carbon-bearing products not in C_OUT:', other_c)
check('C01 feedstock carbon', gv(cb, C_, 'C01', 6), C('corn_stover'))
check('C03 CSL carbon', gv(cb, C_, 'C03', 6), C('CSL'))
check('C08 total carbon in', gv(cb, C_, 'C08', 6), C_IN)
check('C19 total carbon out', gv(cb, C_, 'C19', 6), C_OUT)
check('C20 out/in', gv(cb, C_, 'C20', 6), C_OUT / C_IN)
check('C20 Kubis Mastersheet!E107', gv(cb, C_, 'C20', 4), mse(107))
check('C08 Kubis Mastersheet!E105', gv(cb, C_, 'C08', 4), mse(105))
check('C07 fuel feed carbon', gv(cb, C_, 'C07', 6), C('T6_BiogasTurbine_cleaned_fuel'))
# per-unit gaps
m_in, m_out, c_in, c_out = (defaultdict(float) for _ in range(4))
for s in d['streams']:
    if s['sink']:
        m_in[s['sink']] += s['F_mass_kg_per_hr']
        c_in[s['sink']] += Cidx(s['index'])
    if s['source']:
        m_out[s['source']] += s['F_mass_kg_per_hr']
        c_out[s['source']] += Cidx(s['index'])
not_in_units = (set(m_in) | set(m_out)) - set(units)
print('     stream endpoints that are not in units:', not_in_units)
ws_rows = {}
for r in range(1, cb.max_row + 1):
    v = cb.cell(r, 1).value
    if v in units:
        ws_rows[v] = r
for u in ('BT', 'D_PLT1', 'PWC', 'R337', 'R601'):
    r = ws_rows[u]
    check(f'{u} mass gap', cb.cell(r, 3).value, m_out[u] - m_in[u], rtol=1e-6, atol=1e-6)
    check(f'{u} carbon gap', cb.cell(r, 4).value, c_out[u] - c_in[u], rtol=1e-6, atol=1e-6)
o2_bt = (x('BiogasSplit_to_boiler', 'CH4') + x('natural_gas', 'CH4')) / 16.04246 * 2 * 31.9988
o2_dr = x('PLT_dryer_natural_gas', 'CH4') / 16.04246 * 2 * 31.9988
print(f'     BT gap {m_out["BT"] - m_in["BT"]:,.2f} vs O2 for CH4 {o2_bt:,.2f}; dryer gap '
      f'{m_out["D_PLT1"] - m_in["D_PLT1"]:,.3f} vs O2 {o2_dr:,.3f}; dryer air O2 in/out '
      f'{x("PLT_dryer_air", "O2"):.3f}/{x("PLT_dryer_hot_air", "O2"):.3f}')
s68_org = F('s68') - x('s68', 'Water')
check('PWC mass gap = -(s68 non-water)', m_out['PWC'] - m_in['PWC'], -s68_org, rtol=1e-3)

print('=== Energy balance')
lhv_feed, lhv_eth, lhv_pel, lhv_ng = mse(13), mse(29), kv['LHVs']['C30'].value, MSv['C71'].value
E_feed = lhv_feed * DRY
E_ng = (F('natural_gas') + F('PLT_dryer_natural_gas')) * lhv_ng
E_eth = lhv_eth * F('ethanol_product')
E_pel = lhv_pel * insol   # round 2: Kubis LHVs!C30 = X7/W7 is MJ per kg of insoluble solids
E_el = -d['system_electricity']['net_consumption_kWh_per_yr'] / 8410 * 3.6
FER = (E_eth + E_pel + E_el - E_ng) / E_feed
check('E01 feed LHV', gv(eb, E_, 'E01', 6), E_feed)
check('E02 natural gas (negative = used, Kubis C144 = -C72)', gv(eb, E_, 'E02', 6), -E_ng)
check('E06 formula text (E02+E03+E04+E05)/E01 reproduces FER', sum(gv(eb, E_, i, 6) for i in ('E02', 'E03', 'E04', 'E05'))
      / gv(eb, E_, 'E01', 6), FER)
check('Kubis E158 = sum E152:E157', mse(158), sum(mse(r) or 0 for r in range(152, 158)))
check('Kubis E146 = LHVs!P7', mse(146), lh['P7'].value)
check('LHVs!C30 = X7/W7', lh['C30'].value, lh['X7'].value / lh['W7'].value)
print(f"     LHVs P7/O7 (S2) {lh['P7'].value / lh['O7'].value:.8f} vs C30 (S5) {lh['C30'].value:.8f} "
      f"rel {lh['P7'].value / lh['O7'].value / lh['C30'].value - 1:+.6%}")
kE = {r: mse(r) for r in (143, 145, 146, 149)}
dec = {'natural gas': -E_ng / E_feed, 'pellets': (E_pel - kE[146]) / E_feed, 'electricity': (E_el - kE[149]) / E_feed,
       'ethanol': (E_eth - kE[145]) / E_feed}
e06n = gv(eb, E_, 'E06', 10)
for kk, vv in dec.items():
    w = f'{kk} {vv:+.4f}'
    (n_ok := n_ok + 1) if w in e06n else fails.append(f'E06 note missing {w}')
fr = FER - mse(158) - sum(dec.values())
check('E06 residual = kFER*(kfeed/E_feed - 1) (feed LHV difference)', fr, mse(158) * (kE[143] / E_feed - 1))
w = f'feed LHV difference {fr:+.4f}'
(n_ok := n_ok + 1) if w in e06n else fails.append(f'E06 note missing {w}')
print(f'     E06 printed parts sum {sum(round(v, 3) for v in list(dec.values()) + [fr]):+.3f} vs printed total {FER - mse(158):+.3f}')
w = f'{FER - mse(158):+.4f}'
(n_ok := n_ok + 1) if w in e06n else fails.append(f'E06 note missing {w}')
check('E04 pellets', gv(eb, E_, 'E04', 6), E_pel)
check('E05 net electricity', gv(eb, E_, 'E05', 6), E_el)
check('E06 FER model', gv(eb, E_, 'E06', 6), FER)
check('E06 Kubis Mastersheet!E158', gv(eb, E_, 'E06', 4), mse(158))
kf = load_workbook(KMS, read_only=True)['Mastersheet']
print('     Kubis E158 formula:', kf['E158'].value, '| E152 (NG) =', mse(152), '| C144 ref-case NG sign:', MSv['C144'].value)
check('H10 model CT', gv(eb, E_, 'H10', 6), cool_sum)
check('H14 rectifier condenser to CW kW', gv(eb, E_, 'H14', 6), 25613776.859766677 / 3600)
u401_cw = sum(-h['duty_kJ_per_hr'] for h in units['U401']['heat_utilities'] if h['agent'] == 'cooling_water') / 3600
print(f'     H13 U401 cooling {u401_cw * 3600 / F("s39"):.3f} kJ/kg of s39 (BioSTEAM molecular_sieve.py:109 -55.51 x outs[1].F_mass)')

print('=== Water balance')
fresh = F('water_for_solids_loading') + F('makeup_process_water')   # round 2: RO purchase excluded (double count)
check('W02 model fresh = solids loading + process make-up', gv(wsb, W_, 'W02', 6), fresh)
check('   makeup_RO_water = CT make-up + BT make-up', F('makeup_RO_water'), F('cooling_tower_makeup_water') + F('makeup_water'), rtol=1e-6)
check('   s71 = makeup_process_water + s68 water', F('s71'), F('makeup_process_water') + x('s68', 'Water'), rtol=1e-6)
check('W02 Kubis OPEX!D39', gv(wsb, W_, 'W02', 4), ev['OPEX']['D39'].value)
# boundary feeds carrying the CT/BT make-up water
bfeeds = {s['ID'] for s in feeds}
print('     CT/BT make-up are boundary feeds:', {'cooling_tower_makeup_water', 'makeup_water'} <= bfeeds,
      '| s71 and s70 are boundary products:', {s['ID'] for s in prods} >= {'s71', 's70'})
pw_users = ['stripping_water', 'T6_live_process_water', 'cooling_tower_makeup_water', 'makeup_water', 'fire_water', 'CIP', 's46']
print(f'     PWC process-water users {sum(F(s) for s in pw_users):,.1f} vs s71 {F("s71"):,.1f}; '
      f'makeup_process_water + s68 water = {F("makeup_process_water") + x("s68", "Water"):,.1f}')
print(f'     physical fresh water (no RO double count) = {F("water_for_solids_loading") + F("makeup_process_water"):,.1f} '
      f'vs W02 {fresh:,.1f} (diff {F("makeup_RO_water"):,.1f})')

print('=== formula row references (every sheet)')
bad = 0
nform = 0
for ws in wb:
    for row in ws.iter_rows():
        for c in row:
            v = c.value
            if isinstance(v, str) and v.startswith('=IF(') and ('ISNUMBER' in v or 'MATCH' in v):
                nform += 1
                refs = set(int(n) for n in re.findall(r'[A-Z](\d+)', v))
                if refs != {c.row}:
                    bad += 1
                    print('  BAD row ref', ws.title, c.coordinate, v)
                if ws.title in ('Section I-O', 'Carbon balance', 'Energy balance', 'Water balance'):
                    cols = set(re.findall(r'([A-Z])\d+', v))
                    if c.column_letter == 'H' and cols != {'D', 'F'}:
                        bad += 1
                        print('  BAD Δ cols', ws.title, c.coordinate, v)
                    if c.column_letter == 'I' and cols != {'H'}:
                        bad += 1
                        print('  BAD status cols', ws.title, c.coordinate, v)
print(f'  {nform} Δ/Status formulas checked, {bad} bad')
if bad:
    fails.append('formula refs')
else:
    n_ok += 1
cached = sum(1 for ws in wbv for row in ws.iter_rows() for c in row
             if isinstance(wb[ws.title][c.coordinate].value, str) and str(wb[ws.title][c.coordinate].value).startswith('=')
             and c.value is not None)
print(f'  cached formula values present: {cached}')
for ws in wbv:
    for row in ws.iter_rows():
        for c in row:
            f_ = wb[ws.title][c.coordinate].value
            if isinstance(f_, str) and f_.startswith('=') and c.value is None:
                print('  no cached value:', ws.title, c.coordinate, f_[:70])

print('=== no-dollar check')
dollar = []
for ws in wb:
    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, str) and re.search(r'\$|USD|MESP|cost|price|capital|TCI', c.value, re.I):
                dollar.append((ws.title, c.coordinate, c.value[:90]))
for t in dollar:
    print('  money-word:', t)
bad_money = [t for t in dollar if re.search(r'\$|USD|MESP|price|capital|TCI', t[2], re.I)]
check('no $/USD/MESP/price/capital/TCI strings in ME workbook', len(bad_money), 0, rtol=0, atol=0)

print('=== Read me headline (ME workbook)')
rmv = wbv['Read me']
hl = {rmv.cell(r, 1).value: rmv.cell(r, 2).value for r in range(1, rmv.max_row + 1)}
H = hl['Headline']
K_beer = ev['CAPEX']['D26'].value
mm = max(abs(F('corn_stover') / mse(6) - 1), abs(F('ethanol_product') / mse(23) - 1), abs(ct / (kv['Water']['L27'].value * 1162.2222222222222) - 1))
pg = (F('PLT_pellet_bagged') - mse(75)) / mse(75)
ig = (insol - mse(75) * (1 - mse(76))) / (mse(75) * (1 - mse(76)))
want_h = [f'within {mm:.1%}', f'{C_OUT / C_IN:.3f} in the model', f'{mse(107):.3f} in Kubis', f'Pellets {pg:+.1%} wet',
          f'insoluble solids {ig:+.1%}', f'{loss / cake_dry:.0%} dryer loss', f'Beer {(F("s33") - K_beer) / K_beer:+.1%}',
          f"AD feed {(F('s50') - ev['AD']['E27'].value) / ev['AD']['E27'].value:+.1%}",
          f'explains {(F("s28") - ev["CAPEX"]["D80"].value) / (F("s33") - K_beer):.0%}',
          f"Boiler steam {duty / ev['Boilers+Turbines']['K6'].value - 1:+.0%}", f"{F('natural_gas'):,.0f} kg/h natural gas",
          f"Electricity demand {dem / mse(16) - 1:+.0%} on Kubis's basis"]
MC = hl['Model conservation']
feeds_m = sum(s['F_mass_kg_per_hr'] for s in feeds); prods_m = sum(s['F_mass_kg_per_hr'] for s in prods)
gap = prods_m - feeds_m
oth = gap - (m_out['BT'] - m_in['BT']) - (m_out['D_PLT1'] - m_in['D_PLT1'])
for w in (f'{gap:+,.0f} kg/h', f"({m_out['BT'] - m_in['BT']:,.0f})", f"({m_out['D_PLT1'] - m_in['D_PLT1']:,.0f})",
          f'other units {oth:+,.0f}', f"PWC {m_out['PWC'] - m_in['PWC']:+,.0f}", f"R337 {m_out['R337'] - m_in['R337']:+,.0f}"):
    (n_ok := n_ok + 1) if w in MC else (fails.append(f'Model conservation missing {w}'), print('FAIL MC missing', w))
print(f"     other units besides PWC+R337: {oth - (m_out['PWC'] - m_in['PWC']) - (m_out['R337'] - m_in['R337']):+.2f} kg/h")
for w in want_h:
    (n_ok := n_ok + 1) if w in H else (fails.append(f'ME headline missing {w}'), print('FAIL headline missing', w))
print('     tab order:', wb.sheetnames, '| Sheets row:', hl['Sheets'][:200])
order_in_text = [n for n in ('Section I-O', 'Composition', 'Boundary streams', 'Carbon balance', 'Energy balance', 'Water balance')]
check('ME Read me sheet list order = tab order', float([n for n in wb.sheetnames if n != 'Read me'] == order_in_text), 1.0)
check('ME Section I-O row count in Read me', float(re.search(r'Section I-O \((\d+) rows', hl['Sheets']).group(1)), float(len(S_)))

print(f'\n{n_ok} checks OK, {len(fails)} failed: {fails}')
sys.exit(1 if fails else 0)
