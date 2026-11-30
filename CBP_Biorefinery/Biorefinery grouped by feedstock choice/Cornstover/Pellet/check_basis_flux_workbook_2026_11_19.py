#!/usr/bin/env python3
"""
Independent check of Kubis_vs_Model_Fluxes_and_Flags_2026-11-19.xlsx (checker script, round 2: updated for the round-2 fixes).

Re-derives from the raw sources (own parsing; does NOT import or run the writer's scripts):
  * whole-plant boundary stream lists (both models), plant rows, plant totals and closures (total, water, carbon)
  * every area closure (total, water, carbon) for both models
  * all plant energy rows
  * every Part A numeric value (Kubis and Model columns)
  * Part B membership
  * formula errors, Status vs delta, labels starting with '='
Records PASS/FAIL per check (does not stop at the first failure); exit code 1 if any FAIL.

Definitions copied (not computed) from the reviewed area script, because they ARE the user's area definitions:
  KAREA / MAREA block lists, CALC_STREAMS names, model chemical formulas (chemicals_new.py is not reachable here).

Usage: python3 -I check_basis_flux_workbook_2026_11_19.py OUT_XLSX ASPEN RR KMS KEC FINDINGS_XLSX [LOG]
"""
import json
import re
import sys

from openpyxl import load_workbook

OUT, ASPEN, RR, KMS, KEC, FINDINGS = sys.argv[1:7]
LOG = sys.argv[7] if len(sys.argv) > 7 else None
RESULTS = []
SKIPPED = []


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


def check(name, ok, detail=''):
    RESULTS.append((name, bool(ok), detail))


def close(a, b, rel=1e-6, abs_=1e-6):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= max(abs_, rel * max(abs(a), abs(b)))


# ------------------------------------------------------------------ Aspen (own parser)
aw = load_workbook(ASPEN, read_only=True, data_only=True)
rows = [list(r) for r in aw['Material'].iter_rows(values_only=True)]
hdr = [i for i, r in enumerate(rows) if r[2] == 'Stream Name'][0]
names = [str(n) for n in rows[hdr][4:] if n is not None]


def rowidx(label, units=None):
    return [i for i, r in enumerate(rows) if r[2] == label and (units is None or r[3] == units)][0]


iF, iT, iTemp, iM = rowidx('From'), rowidx('To'), rowidx('Temperature', 'C'), rowidx('Mass Flows', 'kg/hr')
iH = rowidx('Enthalpy Flow', 'MMkcal/hr')
comps = []
k = iM + 1
while rows[k][2] != 'Mass Fractions':
    comps.append(rows[k][2])
    k += 1
K = {}
for j, n in enumerate(names):
    c = 4 + j
    K[n] = dict(src=None if rows[iF][c] is None else str(rows[iF][c]), snk=None if rows[iT][c] is None else str(rows[iT][c]),
                F=rows[iM][c] or 0., T=rows[iTemp][c], H=rows[iH][c],
                comp={comps[q]: rows[iM + 1 + q][c] or 0. for q in range(len(comps))})


def side(sheet):
    rr = [list(r) for r in aw[sheet].iter_rows(values_only=True)]
    h = [i for i, r in enumerate(rr) if r[2] == 'Stream Name'][0]
    nm = [str(n) for n in rr[h][3:] if n is not None]
    return {n: rr[h + 1][3 + j] for j, n in enumerate(nm)}


QH = side('Heat')      # MMkcal/h
WW = side('Work')      # kW
KW_PER = 4.1868e6 / 3600.


def hq(n):
    return abs(QH[n]) * KW_PER


def wk(*ns):
    return sum(WW[n] for n in ns)


# ------------------------------------------------------------------ run record (own parser)
d = json.load(open(RR))
MS = {s['ID']: s for s in d['streams'] if s['ID']}
MCOMP = {}
for c in d['stream_components']:
    MCOMP.setdefault(c['stream_index'], {})[c['chemical']] = c['mass_kg_per_hr']
UN = {u['ID']: u for u in d['units']}
DRS = {}
for x in d['unit_design_results']:
    DRS.setdefault(x['unit'], {})[x['item']] = x['value']
HRS = d['tea']['operating_hours_per_year']


def mF(s):
    return MS[s]['F_mass_kg_per_hr']


def mcomp(s):
    return MCOMP.get(MS[s]['index'], {})


def mc(s, ch):
    return mcomp(s).get(ch, 0.)


def mT(s):
    return MS[s]['T_K'] - 273.15


def pw(*ids):
    return sum(UN[i]['power_consumption_kW'] for i in ids)


def hu(uid, agent, sign):
    return sum(abs(h['duty_kJ_per_hr']) for h in UN[uid]['heat_utilities'] if h['agent'] == agent and sign * h['duty_kJ_per_hr'] > 0) / 3600.


# ------------------------------------------------------------------ carbon
kms = load_workbook(KMS, read_only=True, data_only=True)
kec = load_workbook(KEC, read_only=True, data_only=True)
cf = kms['carbon fractions']
KCF = {}
for r in range(11, 75):
    if cf[f'G{r}'].value:
        KCF[cf[f'G{r}'].value] = cf[f'E{r}'].value or 0.
KCF.setdefault('C', 1.)


def kC(n):
    return sum(m * KCF[c] for c, m in K[n]['comp'].items() if m)


check('Kubis feed carbon reproduces carbon fractions!J7', close(kC('FEED'), cf['J7'].value, abs_=0.01))
AWT = {'C': 12.011, 'H': 1.008, 'N': 14.007, 'O': 15.999, 'S': 32.06}
FORM = {'Water': 'H2O', 'Ethanol': 'C2H6O', 'AceticAcid': 'C2H4O2', 'Acetate': 'C2H4O2', 'Furfural': 'C5H4O2', 'Glycerol': 'C3H8O3',
        'LacticAcid': 'C3H6O3', 'SuccinicAcid': 'C4H6O4', 'Urea': 'CH4N2O', 'HMF': 'C6H6O3', 'N2': 'N2', 'O2': 'O2', 'CH4': 'CH4',
        'CO2': 'CO2', 'Glucose': 'C6H12O6', 'Xylose': 'C5H10O5', 'Sucrose': 'C12H22O11', 'Mannose': 'C6H12O6', 'Galactose': 'C6H12O6',
        'Arabinose': 'C5H10O5', 'Extract': 'C6H12O6', 'Lignin': 'C8H8O3', 'SolubleLignin': 'C8H8O3', 'GlucoseOligomer': 'C6H10O5',
        'GalactoseOligomer': 'C6H10O5', 'MannoseOligomer': 'C6H10O5', 'XyloseOligomer': 'C5H8O4', 'ArabinoseOligomer': 'C5H8O4',
        'C_thermocellum': 'CH1.8O0.5N0.2', 'Protein': 'CH1.57O0.31N0.29S0.007', 'Glucan': 'C6H10O5', 'Xylan': 'C5H8O4',
        'Xylitol': 'C5H12O5', 'Arabitol': 'C5H12O5', 'CSL': 'H2.8925O1.3275C1N0.0725S0.00175', 'Arabinan': 'C5H8O4',
        'Mannan': 'C6H10O5', 'Galactan': 'C6H10O5', 'WWTsludge': 'CH1.64O0.39N0.23S0.0035'}


def cfrac(ch):
    if ch == 'Ash':
        return 0.
    at = {e: float(n) if n else 1. for e, n in re.findall(r'([A-Z][a-z]?)([0-9.]*)', FORM[ch])}
    return AWT['C'] * at.get('C', 0.) / sum(AWT[e] * n for e, n in at.items())


def mCi(idx):
    return sum(m * cfrac(ch) for ch, m in MCOMP.get(idx, {}).items())


def mC(s):
    return mCi(MS[s]['index'])


# ------------------------------------------------------------------ area definitions (copied: user's definitions)
DATE_BLOCK = '2026-09-03 00:00:00'
KAREA = {
    'A2': 'M1 B35 INJ B30 B66 PREWARM2 B2 B67 PREWARM1 B64 B18 B62',
    'A3': 'Q914 CONSPLIT F300CONT B9 B43 FERMCSL B6 B41 B46 FL1',
    'A4': 'SCRUB M2 B8 HX2 FL2 HX8 FL3 B19 B5 DIST1 B7 DIST2 HX4 MOLSV HX5 P2 HX6- B10 HX6+ HX7 P3 SLDSEP C502 C501 FPRESS COMP3 HX11 COMP4 B14',
    'A5': 'M3 DRY B1',
    'A6': 'P581 T530 P530 B36 B44 B51 B40 B47 B50 ADUREA ADBIOGAS B45 AD6 S601 B11 DATE P609 P610 T609 P611 S611 P612 C614 M8',
    'A7': 'B12 M6 CMBFAN GASBOIL BOIL3 BOIL1 DRYSPLT B60 B13 M5 B37 P4 M4 CONDSPLT HXCALC DUPL1 B3 B15 B24 TURB B25 B55 B23',
    'A8': 'MWATER B48 P9A SWATER P8 M7 HX12 P6 CTOWER CTFAN HX13 P7 SPLTCW',
    'CALC': 'B65 B63 B38 B39'}
KB = {}
for a, s in KAREA.items():
    for b in s.split():
        KB[DATE_BLOCK if b == 'DATE' else b] = a
check('every Aspen block assigned to exactly one area', {x for s in K.values() for x in (s['src'], s['snk']) if x} == set(KB))
CALC = {'STR10', 'STR19', '137', 'STR101', 'STR103', 'STR97', 'STR98', 'STR56', 'STR58', 'STR59', 'STR60', 'STR91', 'STR92', 'STR93', 'STR94'}
MAREA = {
    'A1': 'U101',
    'A2': 'M_slurry slurry_mixer T6_LivePastFeedPump T6_LivePastSteamHX PastTank1 PastTank2 T6_LiveFeedwaterPreheater '
          'T6_LiveFeedwaterPreheater_Split T6_LiveSteamRec_Compressor T6_LiveCleanSteamFeedPump',
    'A3': 'R337',
    'A4': 'D401 M401 T302 P401 H401 T6_LiveStripper P402 T6_LiveRectification_mixer T6_LiveRectification H402 U401 H403 P403 M1 '
          'S401 T6_StripperRecoveredSteam M2',
    'A5': 'M_PLT_FEED D_PLT1 U_PLT1 U_PLT2 U_PLT3 U_PLT4 U_PLT5 U_PLT6',
    'A6': 'M601 WWTC R601 M603 S603 M_KUBIS_AD_WW_DISCHARGE gas_mixer',
    'A7': 'BT BiogasSplit BiogasTurbine_AirComp BiogasTurbine_FuelComp BiogasTurbine_Combustor BiogasTurbine_Expander T6_TurbineExhaustHRX',
    'A8': 'CT CWP PWC ADP CIP',
    'A9': 'T701 P701 T702 P702 M701 T703 Splitter_ETJ CSL_storage Urea_storage FWT'}
MB = {u: a for a, s in MAREA.items() for u in s.split()}
check('every model unit assigned to exactly one area', set(MB) == set(UN))


def kx(area):
    i = [n for n, s in K.items() if n not in CALC and KB.get(s['snk']) == area and KB.get(s['src']) != area and s['F'] > 0]
    o = [n for n, s in K.items() if n not in CALC and KB.get(s['src']) == area and KB.get(s['snk']) != area and s['F'] > 0]
    return i, o


def mx(area):
    i = [s for s in d['streams'] if MB.get(s['sink']) == area and MB.get(s['source']) != area and s['F_mass_kg_per_hr'] > 0]
    o = [s for s in d['streams'] if MB.get(s['source']) == area and MB.get(s['sink']) != area and s['F_mass_kg_per_hr'] > 0]
    return i, o


def kclose(area):
    i, o = kx(area)
    tot = sum(K[n]['F'] for n in o) - sum(K[n]['F'] for n in i)
    wat = sum(K[n]['comp'].get('H2O', 0.) for n in o) - sum(K[n]['comp'].get('H2O', 0.) for n in i)
    car = sum(kC(n) for n in o) - sum(kC(n) for n in i)
    return tot, wat, car, set(i), set(o)


def mclose(area):
    i, o = mx(area)
    tot = sum(s['F_mass_kg_per_hr'] for s in o) - sum(s['F_mass_kg_per_hr'] for s in i)
    wat = sum(MCOMP.get(s['index'], {}).get('Water', 0.) for s in o) - sum(MCOMP.get(s['index'], {}).get('Water', 0.) for s in i)
    car = sum(mCi(s['index']) for s in o) - sum(mCi(s['index']) for s in i)
    return tot, wat, car, {s['ID'] for s in i}, {s['ID'] for s in o}


# ------------------------------------------------------------------ plant boundary (own derivation)
K_IN = {n for n, s in K.items() if n not in CALC and s['src'] is None and s['F'] > 0}
K_OUT = {n for n, s in K.items() if n not in CALC and s['snk'] is None and s['F'] > 0}
M_IN = {s['ID'] for s in d['streams'] if s['source'] is None and s['sink'] and s['F_mass_kg_per_hr'] > 0}
M_OUT = {s['ID'] for s in d['streams'] if s['sink'] is None and s['source'] and s['F_mass_kg_per_hr'] > 0}
check('no unnamed model boundary stream with flow', all(s['ID'] for s in d['streams']
                                                        if (s['source'] is None) != (s['sink'] is None) and s['F_mass_kg_per_hr'] > 0))
# PWC: s71 = sum of the process-water feeds (justifies the 'utility bookkeeping' class of those feeds)
pw_feeds = ['stripping_water', 's46', 'T6_live_process_water', 'fire_water', 'CIP', 'makeup_water', 'cooling_tower_makeup_water']
check('s71 = sum of PWC process-water feeds', close(mF('s71'), sum(mF(s) for s in pw_feeds), abs_=0.01),
      f"{mF('s71'):.3f} vs {sum(mF(s) for s in pw_feeds):.3f}")
check('makeup_RO_water = CT make-up + boiler make-up', close(mF('makeup_RO_water'), mF('cooling_tower_makeup_water') + mF('makeup_water')))

# ------------------------------------------------------------------ workbook
wbv = load_workbook(OUT, data_only=True)
wbf = load_workbook(OUT, data_only=False)
AF, AFf = wbv['All fluxes'], wbf['All fluxes']
hdr_af = [c.value for c in AF[3]]
col = {h: i for i, h in enumerate(hdr_af)}
AFR = []
for r in range(4, AF.max_row + 1):
    v = [c.value for c in AF[r]]
    if v[0] is None:
        continue
    AFR.append(dict(row=r, area=v[col['Area']], kind=v[col['Kind']], dir=v[col['Direction']], cls=v[col['Class']], item=v[col['Item']],
                    kref=v[col['Kubis source']], k=v[col['Kubis value']], kw=v[col['Kubis water (kg/h)']], kc=v[col['Kubis carbon (kg C/h)']],
                    mref=v[col['Model source']], m=v[col['Model value']], mw=v[col['Model water (kg/h)']], mcarb=v[col['Model carbon (kg C/h)']],
                    delta=v[col['Δ (model vs Kubis)']], status=v[col['Status']], why=v[col['Why they differ']] or '', flag=v[col['Flag']],
                    u=v[col['Units']]))

# formula errors / '=' labels
errs = [(ws.title, c.coordinate, c.value) for ws in wbv for row in ws.iter_rows() for c in row
        if isinstance(c.value, str) and (re.match(r'^#(VALUE|REF|DIV/0|NAME|N/A|NUM|NULL)', c.value) or c.value.startswith('Err:'))]
check('no formula error values (recalculated workbook)', not errs, str(errs[:5]))
FORMULA_PAT = re.compile(r'^=(IF\(|SUM\(|SUMIF\(|[A-Z]+\d+-[A-Z]+\d+$)')
bad_eq = [(ws.title, c.coordinate) for ws in wbf for row in ws.iter_rows() for c in row
          if isinstance(c.value, str) and c.value.startswith('=') and not FORMULA_PAT.match(c.value)]
check("no text label starting with '='", not bad_eq, str(bad_eq[:5]))
uncached = [(ws.title, c.coordinate) for ws in wbf for row in ws.iter_rows() for c in row
            if isinstance(c.value, str) and c.value.startswith('=') and wbv[ws.title][c.coordinate].value is None
            and not (c.value.startswith('=IF('))]
check('SUM/closure formulas have cached values (recalculated)', not uncached, str(uncached[:5]))

# ---- plant mass rows
plant = [x for x in AFR if x['area'] == 'Plant']
pm = [x for x in plant if x['kind'] == 'Mass stream']
k_listed_in = {x['item'] for x in pm if x['dir'] == 'In' and x['k'] is not None for _ in [0]}
kin_rows = {x['kref'].split(' ')[0] for x in pm if x['dir'] == 'In' and x['kref']}
kout_rows = {x['kref'].split(' ')[0] for x in pm if x['dir'] == 'Out' and x['kref']}
min_rows = {x['mref'].split(',')[0] for x in pm if x['dir'] == 'In' and x['mref']}
mout_rows = {x['mref'].split(',')[0] for x in pm if x['dir'] == 'Out' and x['mref']}
check('Plant Kubis In rows = every Kubis plant feed (incl. tears), once', kin_rows == K_IN and
      sum(1 for x in pm if x['dir'] == 'In' and x['kref']) == len(K_IN), str(kin_rows ^ K_IN))
check('Plant Kubis Out rows = every Kubis plant product (incl. tears), once', kout_rows == K_OUT and
      sum(1 for x in pm if x['dir'] == 'Out' and x['kref']) == len(K_OUT), str(kout_rows ^ K_OUT))
check('Plant model In rows = every model plant feed, once', min_rows == M_IN and
      sum(1 for x in pm if x['dir'] == 'In' and x['mref']) == len(M_IN), str(min_rows ^ M_IN))
check('Plant model Out rows = every model plant product, once', mout_rows == M_OUT and
      sum(1 for x in pm if x['dir'] == 'Out' and x['mref']) == len(M_OUT), str(mout_rows ^ M_OUT))
bad = []
for x in pm:
    if x['kref']:
        n = x['kref'].split(' ')[0]
        if not (close(x['k'], K[n]['F']) and close(x['kw'], K[n]['comp'].get('H2O', 0.)) and close(x['kc'], kC(n), abs_=1e-4)):
            bad.append(('K', n))
    if x['mref']:
        n = x['mref'].split(',')[0]
        if not (close(x['m'], mF(n)) and close(x['mw'], mc(n, 'Water')) and close(x['mcarb'], mC(n), abs_=1e-4)):
            bad.append(('M', n))
check('Plant mass-row values (flow, water, carbon) re-derived', not bad, str(bad))

# ---- area mass rows: every crossing stream present, values right
bad, miss = [], []
for a in ['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7', 'A8', 'A9']:
    ar = [x for x in AFR if x['area'] == a and x['kind'] == 'Mass stream']
    _, _, _, mi, mo = mclose(a)
    got_mi = {x['mref'].split(',')[0] for x in ar if x['dir'] == 'In' and x['mref']}
    got_mo = {x['mref'].split(',')[0] for x in ar if x['dir'] == 'Out' and x['mref']}
    if got_mi != mi or got_mo != mo:
        miss.append((a, 'model', got_mi ^ mi, got_mo ^ mo))
    if a in KAREA:
        _, _, _, ki, ko = kclose(a)
        got_ki = {x['kref'].split(' ')[0] for x in ar if x['dir'] == 'In' and x['kref']}
        got_ko = {x['kref'].split(' ')[0] for x in ar if x['dir'] == 'Out' and x['kref']}
        if got_ki != ki or got_ko != ko:
            miss.append((a, 'kubis', got_ki ^ ki, got_ko ^ ko))
    for x in ar:
        if x['kref'] and not close(x['k'], K[x['kref'].split(' ')[0]]['F']):
            bad.append((a, x['item']))
        if x['mref'] and not close(x['m'], mF(x['mref'].split(',')[0])):
            bad.append((a, x['item']))
check('every area-boundary stream listed exactly where it should be (both models)', not miss, str(miss))
check('area mass-row values re-derived', not bad, str(bad))

# ---- By area totals and closures
BA = wbv['By area']
sect, closures, energy_sub, BA_ROWS, cursec = None, {}, {}, [], None
cur = None
for r in range(1, BA.max_row + 1):
    a1, b = BA.cell(r, 1).value, BA.cell(r, 2).value
    if isinstance(a1, str) and (a1.startswith('Whole plant') or re.match(r'^A\d: ', a1)):
        cur = 'Plant' if a1.startswith('Whole plant') else a1[:2]
    if isinstance(b, str) and b.startswith('Closure (out - in)'):
        closures[cur] = [BA.cell(r, c).value for c in (4, 5, 7, 8, 9, 10)]
    if isinstance(b, str) and b.startswith('Subtotal energy'):
        energy_sub[(cur, b)] = (BA.cell(r, 4).value, BA.cell(r, 5).value)
    if isinstance(a1, str) and b == 'Item':
        cursec = a1
    elif a1 in ('Power', 'Heat duty', 'Steam (mass)', 'Mass (derived)', 'Temperature'):
        _x = [x for x in AFR if x['area'] == cur and x['item'] == b]
        BA_ROWS.append((cur, b, cursec, _x[0]['dir'] if _x else None))
ksum, msum = [0., 0., 0.], [0., 0., 0.]
for a in ['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7', 'A8', 'A9']:
    kt, kwat, kcar = kclose(a)[:3] if a in KAREA else (None, None, None)
    mt, mwat, mcar = mclose(a)[:3]
    got = closures.get(a)
    exp = [kt, mt, kwat, mwat, kcar, mcar]
    ok = got is not None and all((e is None and g is None) or close(g, e, abs_=1e-3) for g, e in zip(got, exp))
    check(f'By area closure {a} (total, water, carbon; both models)', ok, f'got {got} expected {exp}')
    if a in KAREA:
        ksum = [ksum[0] + kt, ksum[1] + kwat, ksum[2] + kcar]
    msum = [msum[0] + mt, msum[1] + mwat, msum[2] + mcar]
kpt = sum(K[n]['F'] for n in K_OUT) - sum(K[n]['F'] for n in K_IN)
mpt = sum(mF(n) for n in M_OUT) - sum(mF(n) for n in M_IN)
kpw = sum(K[n]['comp'].get('H2O', 0.) for n in K_OUT) - sum(K[n]['comp'].get('H2O', 0.) for n in K_IN)
mpw = sum(mc(n, 'Water') for n in M_OUT) - sum(mc(n, 'Water') for n in M_IN)
kpc = sum(kC(n) for n in K_OUT) - sum(kC(n) for n in K_IN)
mpc = sum(mC(n) for n in M_OUT) - sum(mC(n) for n in M_IN)
got = closures.get('Plant')
check('Plant closure (total, water, carbon) re-derived from boundary', got and all(close(g, e, abs_=1e-3) for g, e in
                                                                                 zip(got, [kpt, mpt, kpw, mpw, kpc, mpc])),
      f'got {got} expected {[kpt, mpt, kpw, mpw, kpc, mpc]}')
check('Plant closure = sum of area closures (total, water, carbon)',
      all(close(a_, b_, abs_=1e-3) for a_, b_ in zip([kpt, kpw, kpc, mpt, mpw, mpc], ksum + msum)))
rm = wbv['Read me']
rtxt = ' '.join(str(rm.cell(r, 2).value) for r in range(1, rm.max_row + 1))
check('Read me plant-closure numbers', f'{kpt:+,.1f}' in rtxt and f'{mpt:+,.1f}' in rtxt and
      f'{(kpc + sum(kC(n) for n in K_IN)) / sum(kC(n) for n in K_IN):.4f}' in rtxt and
      f'{(mpc + sum(mC(n) for n in M_IN)) / sum(mC(n) for n in M_IN):.4f}' in rtxt)
check('Read me MESP 1.3727', f"{d['kpis']['MESP_USD_per_gal']:.4f}" in rtxt)

# ---- plant energy rows (re-derived)
used = ['WFEED', 'MVR', 'WPAST', 'WCOTREAT', 'WCBP', 'WBEER1', 'WBEER2', 'WSTILL', 'WMOLSV', 'WFP1', 'WFP2', 'WFPCNVY', 'WFPSCREW',
        'WFILT1', 'WFILT2', 'WFILT3', 'WPELLLET', 'WCENT', 'WCENTPMP', 'WCENT1', 'WCENT2', 'WCENT3', 'WCENT4', 'WCENT5', 'WS611',
        'WCMBFAN', 'WCOOL1', 'WCOOL2', 'WCOOL3', 'WPWATER', 'WFRESH', 'WCNDST', 'WSTOR']
k_work = wk(*used)
turb_comp = pw('BiogasTurbine_AirComp', 'BiogasTurbine_FuelComp')
m_cons = d['system_electricity']['sum_unit_power_consumption_kW'] - turb_comp
m_gen = DRS['BiogasTurbine_Expander']['Package net electric power']
ng_lhv = kms['Mastersheet']['C71'].value
EXP_E = {
    'Electricity used by the process (turbine compressors excluded)': (k_work, m_cons),
    'Electricity generated (turbine net)': (-wk('WNET'), m_gen),
    'Net electricity import': (k_work + wk('WNET'), d['system_electricity']['net_consumption_kWh_per_yr'] / HRS),
    'Cooling-water duty (process side)': (hq('QCOOL'), sum(-h['duty_kJ_per_hr'] for u in d['units'] if u['ID'] != 'CT'
                                                             for h in u['heat_utilities'] if h['agent'] == 'cooling_water') / 3600.),
    'Digester feed cooling (not in the cooling-water total)': (hq('ADCOOL'), 0.),
    'Steam from the boiler (Kubis S2 workbook)': (kec['Boilers+Turbines']['K6'].value, DRS['BT']['Boiler steam duty (cost basis)']),
    'Purchased natural gas (LHV)': (0., (mF('natural_gas') + mF('PLT_dryer_natural_gas')) * ng_lhv / 3.6),
    'Biogas CH4 made in digestion (kg/h)': (K['BIOGAS']['comp']['CH4'], mc('s67', 'CH4')),
}
pe = {x['item']: x for x in plant if x['kind'] != 'Mass stream'}
check('Plant energy rows: exactly the 8 expected', set(pe) == set(EXP_E), str(set(pe) ^ set(EXP_E)))
for it, (kv, mv) in EXP_E.items():
    x = pe.get(it)
    check(f'Plant energy row values: {it}', x and close(x['k'], kv, abs_=0.01) and close(x['m'], mv, abs_=0.01),
          f"got {x and (x['k'], x['m'])} expected {(kv, mv)}")
check('cross-check: model net import = consumption - generation', close(m_cons - m_gen, d['system_electricity']['net_consumption_kWh_per_yr'] / HRS, abs_=1.))
check('Kubis OPEX!D60 quoted in the net-import row', f"{kec['OPEX']['D60'].value:,.0f}" in pe['Net electricity import']['why'])
_el = kms['Elec.']
_kf = load_workbook(KMS, read_only=False, data_only=False)['Elec.']
_resid = k_work + wk('WNET') - wk('WFEED') - kec['OPEX']['D60'].value
check('FIX12 net-import text: X42 = X41 - WFEED, numbers re-derived, OPEX!D60 = Elec.!X44',
      _kf['X42'].value == '=X41-X25' and _el['W25'].value == 'WFEED' and abs(kec['OPEX']['D60'].value - _el['X44'].value) < 1e-6
      and all(t in pe['Net electricity import']['why'] for t in (f"WFEED {wk('WFEED'):,.0f} kW", f"remaining {_resid:,.0f} kW",
                                                                f"Elec.!X41 {_el['X41'].value:,.0f} kW")),
      pe['Net electricity import']['why'])
check('FIX12 the residual = (Aspen process work - Elec.!X41) + (Aspen WNET - Elec.!X43)',
      close(_resid, (k_work - _el['X41'].value) + (wk('WNET') - _el['X43'].value), abs_=1e-3),
      f"resid {_resid:.2f}; work diff {k_work - _el['X41'].value:.2f}; WNET diff {wk('WNET') - _el['X43'].value:.2f}")
check('LOW generation row mentions the model-convention Kubis value', '8,949 kW' in pe['Electricity generated (turbine net)']['why'])
# basis test: QBIOGAS is a component of QCOOL, so it cannot be 'not in the cooling-water total'
qcool_parts = ['QCBP', 'QMS1', 'QPROD', 'QH11', 'QDGAS', 'STR20', 'QBIOGAS', 'STR80', 'STR53']
check('QCOOL = sum of its 9 parts (incl. QBIOGAS)', close(sum(QH[n] for n in qcool_parts), QH['QCOOL'], abs_=1e-3))
_dfc = pe['Digester feed cooling (not in the cooling-water total)']
check("FIX1 BASIS: plant row 'Digester feed cooling (not in the cooling-water total)' = ADCOOL only (QBIOGAS is inside QCOOL)",
      close(_dfc['k'], hq('ADCOOL'), abs_=0.01) and 'ADCOOL' not in [n for n in qcool_parts], f"row {_dfc['k']:.1f}")
check("FIX1 why-text says QBIOGAS is inside QCOOL", 'QBIOGAS' in _dfc['why'] and 'inside QCOOL' in _dfc['why'], _dfc['why'])
check("FIX1 plant energy-out rows do not share a Kubis heat stream", 'QBIOGAS' not in str(_dfc['kref']))

# ---- energy subtotals must not add a gross row and its own subset
overlap = {'A2': ('Pasteurized-slurry cooling, gross (105 -> 55 C)', 'of which to cooling water (QSTRCOOL - STR43)'),
           'A3': ('Fermentation + slurry cooling, gross process duty', 'Fermentation + slurry cooling, cooling-water part'),
           'A7': ('Boiler steam duty (Kubis S2 workbook)', 'Boiler steam duty without the dryer superheat (Boil1 + Boil3)')}
for a, (g1, g2) in overlap.items():
    r1 = [x for x in AFR if x['area'] == a and x['item'] == g1][0]
    r2 = [x for x in AFR if x['area'] == a and x['item'] == g2][0]
    # writer edit after round 2: in A3 both same-basis rows are Subset and the area's own flux is a separate Out row
    _ok = (r1['dir'] == 'Out' and r2['dir'] == 'Subset') if a != 'A3' else (r1['dir'] == 'Subset' and r2['dir'] == 'Subset' and any(
        x['area'] == 'A3' and x['dir'] == 'Out' and x['item'].startswith('Area 3 cooling flux') for x in AFR))
    check(f'FIX2 By area {a}: overlapping row is Subset (kept out of subtotals)', _ok,
          f"{r1['dir']} / {r2['dir']}")
_tc = [x for x in AFR if x['area'] == 'A7' and x['item'] == 'Turbine compressors'][0]
check('FIX2 A7 turbine compressors (inside the net) are Subset', _tc['dir'] == 'Subset', _tc['dir'])
# every energy subtotal re-derived from the All fluxes rows (kW, In / Out only)
bad_sub = []
for (a, lab), (kv, mv) in energy_sub.items():
    dirn = 'In' if 'energy in' in lab else 'Out'
    sel = [x for x in AFR if x['area'] == a and x['kind'] != 'Mass stream' and x['dir'] == dirn and x['u'] == 'kW']
    ek, em = sum(x['k'] or 0. for x in sel), sum(x['m'] or 0. for x in sel)
    if not (close(kv, ek, abs_=1e-6) and close(mv, em, abs_=1e-6)):
        bad_sub.append((a, lab, kv, mv, ek, em))
check('FIX2 every By-area energy subtotal = sum of its kW In/Out rows (Subset/Transfer/Parameter excluded)', not bad_sub and energy_sub, str(bad_sub))
# rows of each By-area section: Subset rows sit under 'Transfers, subsets and parameters'
bad_sec = [(a, it, sec) for (a, it, sec, d_) in BA_ROWS if d_ == 'Subset' and sec != 'Transfers, subsets and parameters']
check('FIX2 Subset rows listed under "Transfers, subsets and parameters"', not bad_sec and any(d_ == 'Subset' for *_, d_ in BA_ROWS), str(bad_sec))
# REGRESSION: the same Kubis heat/work stream must not be in two In/Out subtotal rows of different areas
_uses = {}
for x in AFR:
    if x['kind'] == 'Mass stream' or x['area'] == 'Plant' or x['dir'] not in ('In', 'Out') or x['u'] != 'kW':
        continue
    for n_ in set(re.findall(r'heat stream (\w+)', str(x['kref']))):
        _uses.setdefault(n_, []).append((x['area'], x['dir'], x['item'], round(hq(n_), 1)))
dup = {n_: v for n_, v in _uses.items() if len(v) > 1}
check('REGRESSION: no Kubis heat stream counted in two area energy subtotals', not dup, str(dup))

# ---- earlier findings
fw = load_workbook(FINDINGS, read_only=True, data_only=True)['Findings']
FID = {r[0]: r for r in fw.iter_rows(values_only=True) if r and isinstance(r[0], str) and re.match(r'^F\d\d$', r[0])}
check('Findings sheet has F01-F24', set(FID) == {f'F{i:02d}' for i in range(1, 25)})

# ---- Part A (re-derived)
WF = wbv['Flagged differences']
PA, PB = {}, {}
part = None
for r in range(1, WF.max_row + 1):
    a1 = WF.cell(r, 1).value
    if isinstance(a1, str) and a1.startswith('Part A'):
        part = 'A'
    elif isinstance(a1, str) and a1.startswith('Part B'):
        part = 'B'
    elif isinstance(a1, str) and part == 'A' and re.match(r'^C\d\d$', a1):
        PA[a1] = [WF.cell(r, c).value for c in range(1, 15)]
    elif isinstance(a1, str) and part == 'B' and re.match(r'^R\d\d$', a1):
        PB[a1] = [WF.cell(r, c).value for c in range(1, 15)]
check('Part A has C01-C47', set(PA) == {f'C{i:02d}' for i in range(1, 48)}, str(sorted(PA)))
open_f = {k_ for k_, r in FID.items() if not str(r[8]).startswith('CLOSED')}
cov = {m_.group(0) for v in PA.values() for m_ in re.finditer(r'F\d\d', str(v[11] or ''))}
check('every non-closed F01-F24 covered in Part A', open_f <= cov, str(open_f - cov))
stat_ok = all(f"{f} ({FID[f][8]})" in str(v[11]) for v in PA.values() for f in re.findall(r'F\d\d', str(v[11] or '')))
check('Part A earlier-finding status matches Findings sheet', stat_ok)


def r601_x(ch):
    i = sum(MCOMP.get(s['index'], {}).get(ch, 0.) for s in d['streams'] if s['sink'] == 'R601')
    o = sum(MCOMP.get(s['index'], {}).get(ch, 0.) for s in d['streams'] if s['source'] == 'R601')
    return 1 - o / i


def struct(n, model):
    if model:
        return sum(mc(n, c) for c in ('Glucan', 'Galactan', 'Mannan', 'Xylan', 'Arabinan'))
    return sum(K[n]['comp'].get(c, 0.) for c in ('CELLULOS', 'GALACTAN', 'MANNAN', 'XYLAN', 'ARABINAN'))


eth = mc('s73', 'Ethanol') + mc('s74', 'Ethanol')
_tci = kec['TCI']
_ic = lambda *ids: sum(UN[i]['installed_cost_USD'] for i in ids)
CAPC = {'bio': _ic('R337', 'T302', 'P401', 'PastTank1', 'PastTank2', 'T6_LivePastFeedPump', 'T6_LivePastSteamHX', 'T6_LiveFeedwaterPreheater') / _tci['F11'].value - 1,
        'pr': _ic('T6_LiveStripper', 'T6_LiveRectification', 'H401', 'H402', 'H403', 'U401', 'P402', 'P403', 'T6_LiveSteamRec_Compressor',
                  'T6_LiveCleanSteamFeedPump', 'D401', 'S401') / _tci['F12'].value - 1,
        'ad': _ic('WWTC') / _tci['F17'].value - 1}
r337_o2 = sum(mc(s['ID'], 'O2') for s in d['streams'] if s['source'] == 'R337') - \
    sum(mc(s['ID'], 'O2') for s in d['streams'] if s['sink'] == 'R337')
pwc_org = mF('s68') - mc('s68', 'Water')
PR = d['stream_utility_prices_USD_per_kg']
kecB = kec['Boilers+Turbines']
k_ad = [kclose(a) for a in KAREA if a != 'CALC']
EXP_A = {
    'C01': (kec['AD table']['E9'].value / 100., r601_x('Extract')),
    'C02': (hq('ADCOOL'), 0.),
    'C03': (0., mclose('A7')[0]),
    'C04': (0., mclose('A5')[0]),
    'C05': (0., -pwc_org),
    'C06': (0., mF('makeup_RO_water') * PR['Reverse osmosis water'] * HRS + MS['makeup_water']['annual_cost_or_sales_MM_USD'] * 1e6),
    'C07': (44.0095 / 46.06844, mc('s73', 'CO2') / eth),
    'C08': (0., r337_o2),
    'C09': (K['SURPLUS']['comp']['CH4'] / K['BIOGAS']['comp']['CH4'], mc('T6_BiogasTurbine_cleaned_fuel', 'CH4') / mc('s67', 'CH4')),
    'C10': (hq('QMS'), hu('U401', 'low_pressure_steam', +1)),
    'C11': (hq('QREB2'), hu('T6_LiveRectification', 'low_pressure_steam', +1)),
    'C12': (kecB['K6'].value, DRS['BT']['Boiler steam duty (cost basis)']),
    'C13': (1 - struct('106A', False) / struct('STR4', False), 1 - struct('s74', True) / struct('past_tank2_out', True)),
    'C14': (K['PELLETS']['comp']['H2O'], mc('PLT_pellet_bagged', 'Water')),
    'C15': (K['MAKEUP']['F'], mF('water_for_solids_loading') + mF('makeup_process_water')),
    'C16': (K['RECWAT']['F'], mF('AD_wastewater_discharge')),
    'C17': (hq('STR43'), 0.),
    'C18': (K['BROTH']['T'], mT('s74')),
    'C19': (K['WATER2']['F'], mF('stripping_water')),
    'C20': (0., mF('PLT_dryer_natural_gas')),
    'C21': (wk('WCENT', 'WCENTPMP', 'WCENT1', 'WCENT2', 'WCENT3', 'WCENT4', 'WCENT5', 'WS611'), pw('M601', 'WWTC', 'R601', 'M603', 'S603',
                                                                                                  'M_KUBIS_AD_WW_DISCHARGE', 'gas_mixer')),
    'C22': (wk('WFP1', 'WFP2', 'WFPCNVY', 'WFPSCREW', 'WFILT1', 'WFILT2', 'WFILT3'), pw('S401')),
    'C23': (wk('WCBP'), pw('R337') - DRS['R337']['Disc mill power']),
    'C24': (None, DRS['T6_LiveSteamRec_Compressor']['Driver efficiency']),
    'C25': (-wk('WNET'), m_gen),
    'C26': (K['BIOGAS']['F'], mF('s67')),
    'C27': (K['UREA2']['F'], None),
    'C28': (kclose('A2')[2], None),
    'C29': (wk('WCENTPMP'), None),
    'C30': (K['RECWAT']['F'] - K['RECYCLE']['F'], None),
    'C31': (KW_PER, None),
    'C38': (kec['TCI']['F45'].value, 0.),
    'C39': (0., pw('U101')),
    'C42': (wk('WCOOL1', 'WCOOL2', 'WCOOL3'), pw('CT')),
    'C43': (kpc, mpc),
    'C44': (hq('QMS1'), hu('U401', 'cooling_water', -1)),
    'C45': (wk('WBEER1', 'WBEER2', 'WSTILL', 'WMOLSV'), pw('P401', 'P402', 'P403', 'T302', 'T6_LiveStripper', 'T6_LiveRectification', 'U401')),
    'C46': (wk('WSTOR'), pw(*MAREA['A9'].split())),
    'C47': (K['623']['F'], mF('sludge')),
}
dcf = kec['DCFROI S2']
EXP_A['C33'] = (dcf['B7'].value, d['tea']['results']['VOC'] - MS['corn_stover']['annual_cost_or_sales_MM_USD'] * 1e6)
EXP_A['C34'] = (dcf['B4'].value, d['tea']['results']['FCI'])
for cid, (kv, mv) in sorted(EXP_A.items()):
    got = PA.get(cid)
    ok = got is not None and close(got[4], kv, rel=1e-6, abs_=1e-6) and close(got[5], mv, rel=1e-6, abs_=1e-6)
    check(f'Part A {cid} Kubis/Model values re-derived', ok, f"got {got and (got[4], got[5])} expected {(kv, mv)}")
for cid in ('C35', 'C36', 'C37', 'C40', 'C41'):
    check(f'Part A {cid} has no numeric values', PA[cid][4] is None and PA[cid][5] is None)
# C32: Kubis-only step (needs the DCF replica; checked against DCFROI S2!B46 only)
check('C32 text quotes Kubis DCFROI S2!B46 MESP', f"{dcf['B46'].value:.4f}" in str(PA['C32'][9]))
# C41: what the run record itself says about steam/power depreciation
check('FIX4 C41 evidence quotes run-record depreciation and steam_power_depreciation', f"depreciation = {d['tea']['inputs']['depreciation']}" in str(PA['C41'][9])
      and f"steam_power_depreciation = {d['tea']['inputs']['steam_power_depreciation']}" in str(PA['C41'][9]),
      f"run record tea.inputs: depreciation={d['tea']['inputs']['depreciation']}, steam_power_depreciation="
      f"{d['tea']['inputs'].get('steam_power_depreciation')}; C41 text: {PA['C41'][9]!r}")
# text numbers
txt = {c: str(v[9]) for c, v in PA.items()}
TEXT_NUMS = {
    'C01': [f"log line {[i + 1 for i, line in enumerate(open(LOG).read().splitlines()) if 'R601 reactions rebuilt' in line][0]}" if LOG else 'log line'],
    'C02': [f"{mF('s50'):,.0f} kg/h", f"{mT('s50'):.1f} C", f"{mT('s51'):.1f} C", f"{hq('ADCOOL'):,.0f} kW", f"{hq('QBIOGAS'):,.0f} kW"],
    'C09': [f"{mF('T6_BiogasTurbine_cleaned_fuel'):,.0f} kg/h", f"{mc('T6_BiogasTurbine_cleaned_fuel', 'CH4') / mc('s67', 'CH4'):.2%}",
            f"{mF('BiogasSplit_to_turbine'):,.0f} kg/h", f"{mF('BiogasSplit_to_turbine') / mF('s67'):.0%} of the biogas",
            f"{K['SURPLUS']['comp']['CH4'] / K['BIOGAS']['comp']['CH4']:.1%} of his digester CH4"],
    'C30': [f"{K['STR28']['F'] - K['STEAM']['F']:,.0f} kg/h"],
    'C39': [f"WFEED {wk('WFEED'):,.0f} kW"],
    'C42': [f"Circulation {DRS['CT']['Flow rate'] * (2 * 1.008 + 15.999):,.0f} vs {K['COOL']['F']:,.0f}",
            f"duty {sum(-h['duty_kJ_per_hr'] for u in d['units'] if u['ID'] != 'CT' for h in u['heat_utilities'] if h['agent'] == 'cooling_water') / 3600.:,.0f} vs {hq('QCOOL'):,.0f} kW"],
    'C44': [f"({hu('U401', 'cooling_water', -1) / hq('QMS1'):.0%} of Kubis)"],
    'C34': [f"Biological conversion {CAPC['bio']:+.0%}", f"digestion {CAPC['ad']:+.0%}", f"product recovery {CAPC['pr']:+.0%}"],
    'C05': [f'{pwc_org:,.1f} kg/h', f"{mC('s68'):,.1f} kg C/h"],
    'C06': [f"{mF('makeup_RO_water') * PR['Reverse osmosis water'] * HRS:,.0f}", f"{MS['makeup_water']['annual_cost_or_sales_MM_USD'] * 1e6:,.0f}"],
    'C07': [f"{mc('s73', 'CO2') / eth:.3f}", f"{K['BROTH']['comp']['CO2'] / K['BROTH']['comp']['ETHANOL']:.3f}"],
    'C08': [f'{r337_o2:,.1f} kg/h', f"{mclose('A3')[0]:+,.1f} kg/h"],
    'C10': [f"{hu('U401', 'low_pressure_steam', +1) / hq('QMS'):.0f}x"],
    'C11': [f"{hu('T6_LiveRectification', 'low_pressure_steam', +1) / hq('QREB2'):.1f}x"],
    'C12': [f"{mF('natural_gas'):,.0f} kg/h", f"{kecB['K6'].value - kecB['F6'].value:,.0f} kW"],
    'C13': [f"{mF('PLT_pellet_bagged'):,.0f} vs {K['PELLETS']['F']:,.0f}", f"{mF('PLT_pellet_bagged') / K['PELLETS']['F'] - 1:+.1%}"],
    'C15': [f"{mF('water_for_solids_loading'):,.0f}", f"{(mF('water_for_solids_loading') + mF('makeup_process_water')) / K['MAKEUP']['F']:.1f}x"],
    'C17': [f"{K['STR87']['F']:,.0f} kg/h", f"{hq('STR43'):,.0f} kW", f"{mF('T6_LiveSteamRec_compressed_steam'):,.0f} kg/h"],
    'C19': [f"{K['WATER2']['F'] / mF('stripping_water'):.2f}x"],
    'C25': [f"{mc('T6_BiogasTurbine_cleaned_fuel', 'CH4'):,.0f} vs {K['SURPLUS']['comp']['CH4']:,.0f}"],
    'C28': [f"A2 {kclose('A2')[2]:+,.0f}", f"A3 {kclose('A3')[2]:+,.0f}", f"({kC('104B') - kC('STR4'):,.0f} kg C/h lost)"],
    'C43': [f"Kubis {(kpc + sum(kC(n) for n in K_IN)) / sum(kC(n) for n in K_IN):.4f}",
            f"model {(mpc + sum(mC(n) for n in M_IN)) / sum(mC(n) for n in M_IN):.4f}"]
           + [f"{a} {mclose(a)[2]:+,.0f}" for a in MAREA if abs(mclose(a)[2]) >= 1],
}
for cid, nums in TEXT_NUMS.items():
    miss_ = [n for n in nums if n not in txt[cid]]
    check(f'Part A {cid} text numbers re-derived', not miss_, f'missing {miss_} in {txt[cid]!r}')
# C29 claim 'His electricity total is 255 kW low': Kubis's own electricity total (Elec.!AD26 -> OPEX!D60) includes WCENTPMP via AD15
el = kms['Elec.']
inc = abs(el['AD15'].value - (el['X35'].value + el['X34'].value)) < 1e-6 and el['W34'].value == 'WCENTPMP'
_elsum = sum(el[f'X{r_}'].value for r_ in range(14, 41) if isinstance(el[f'X{r_}'].value, (int, float)))
check("FIX5 C29: his TEA includes WCENTPMP (Elec.!AD15 = WCENT + WCENTPMP; Elec.!X41 = sum of all 27 work streams incl. WCENTPMP)",
      inc and el['W35'].value == 'WCENT' and abs(_elsum - el['X41'].value) < 1e-3 and 'His TEA does include it (Elec.!AD15 = WCENT + WCENTPMP)' in str(PA['C29'][9])
      and f"Only the Aspen export total is {wk('WCENTPMP'):,.0f} kW low" in str(PA['C29'][10]),
      f"Elec.!AD15 {el['AD15'].value:.3f} = WCENT {el['X35'].value} + WCENTPMP {el['X34'].value}; AD26 {el['AD26'].value:.2f}")
# C03 claim 'emissions carry the combustion O2 and N2'
check("FIX5 C03 claim: emissions carry no N2 or O2", 'carry no N2 or O2' in str(PA['C03'][9]) and mc('emissions', 'N2') == 0. and mc('emissions', 'O2') == 0.,
      f"emissions comp {dict((k_, round(v, 1)) for k_, v in mcomp('emissions').items() if v)}")
# Plant electricity row 'largest area gaps' text vs re-derived area power gaps
apg = {'A3 agitation': (pw('R337') - DRS['R337']['Disc mill power']) - wk('WCBP'), 'A4 pressure filter': pw('S401') - wk('WFP1', 'WFP2', 'WFPCNVY', 'WFPSCREW', 'WFILT1', 'WFILT2', 'WFILT3'),
       'A8 plant air': pw('ADP')}
txt64 = pe['Electricity used by the process (turbine compressors excluded)']['why']
_prow = sorted([((x['m'] or 0.) - (x['k'] or 0.), x['area'], x['item']) for x in AFR if x['kind'] == 'Power' and x['area'] != 'Plant'
                and x['dir'] == 'In'], key=lambda t: -abs(t[0]))
_top = '; '.join(f'{a} {it} {dv:+,.0f} kW' for dv, a, it in _prow[:4])
check("FIX6 plant electricity row lists the four largest power-row differences (re-derived)", _top in txt64, f"expected {_top!r}; text {txt64!r}")
check("FIX6 area power In rows sum to the plant electricity row (both models)",
      close(sum(x['k'] or 0. for x in AFR if x['kind'] == 'Power' and x['area'] != 'Plant' and x['dir'] == 'In'), k_work, abs_=0.01)
      and close(sum(x['m'] or 0. for x in AFR if x['kind'] == 'Power' and x['area'] != 'Plant' and x['dir'] == 'In'), m_cons, abs_=0.01))
check("Plant electricity row 'see Read me, Power basis' resolves in this workbook", 'Power basis' not in txt64 or 'Power basis' in
      ' '.join(str(rm.cell(r, 1).value) for r in range(1, rm.max_row + 1)))

# ---- Status vs delta, Part B membership
NOTCOMP = {('A8', 'Cooling-tower evaporation (Kubis value includes the air)'), ('A5', 'Drying medium (Kubis superheated steam; model air)'),
           ('A5', 'Dryer exhaust (Kubis vapor back to the boiler loop; model exhaust air)'), ('A3', 'CSL (Kubis: water + lactic acid part)'),
           ('A9', 'CSL purchased (Kubis: CSL1 water + lactic acid part)'), ('Plant', 'CSL1'), ('A5', 'Dryer heat input')}


def my_status(x):
    kv, mv = x['k'], x['m']
    if kv is None:
        return 'no Kubis counterpart' if mv is not None else ''
    if mv is None:
        return 'no model counterpart'
    if 'not comparable' in x['why'] or (x['area'], x['item']) in NOTCOMP:
        return 'not comparable'
    if kv == 0:
        return 'MATCH' if mv == 0 else 'Kubis 0'
    r = (mv - kv) / kv
    return 'MATCH' if abs(r) <= 0.01 else ('WITHIN 10%' if abs(r) <= 0.1 else 'GAP >10%')


bad = [(x['row'], x['status'], my_status(x)) for x in AFR if (x['status'] or '') != my_status(x)]
check('Status consistent with Δ / counterpart / not-comparable rules (All fluxes)', not bad, str(bad[:10]))
badd = [x['row'] for x in AFR if x['k'] not in (None, 0) and x['m'] is not None and not close(x['delta'], (x['m'] - x['k']) / x['k'], abs_=1e-9)]
check('Δ = (model - Kubis)/Kubis on every row with both values', not badd, str(badd[:10]))
blank = [(x['area'], x['item'], x['k'], round(x['m'], 1)) for x in AFR if x['k'] == 0 and x['m']]
check('FIX7 every row with Kubis 0 and model non-zero has status "Kubis 0"', all(x['status'] == 'Kubis 0' for x in AFR if x['k'] == 0 and x['m']), str(blank))
expB = [x for x in AFR if (x['area'] != 'Plant' and (my_status(x) in ('GAP >10%', 'Kubis 0') or 'to check' in x['why'].lower()
                                                     or 'not explained' in x['why'].lower()))
        or (x['area'] == 'Plant' and my_status(x) in ('GAP >10%', 'Kubis 0'))]
gotB = {(v[1], v[3], v[10]) for v in PB.values()}
expBk = {(x['area'], x['item'], f"'All fluxes' row {x['row']}") for x in expB}
check('FIX7 Part B = every GAP >10% / Kubis 0 / to check / not explained row, nothing else', gotB == expBk and len(PB) == len(expB), str(gotB ^ expBk))
badB = [k_ for k_, v in PB.items() if v[11] not in ('none: see Why',) and not re.match(r'^C\d\d$', str(v[11]))]
check('Part B Part-A links are valid IDs', not badB, str(badB))
badBv = [k_ for k_, v in PB.items() for x in AFR if (x['area'], x['item']) == (v[1], v[3]) and not (close(v[4], x['k']) and close(v[5], x['m']))]
check('Part B values equal All fluxes values', not badBv, str(badBv))

# ------------------------------------------------------------------ round-2 claimed fixes (text, triage, provenance)
TRI = {c: str(v[8]) for c, v in PA.items()}
OPEN_T = 'Not explained yet: to check'
exp_tri = {'C09': 'Missing provenance', 'C14': 'Missing provenance', 'C41': 'Code not working as intended (proposed)',
           'C43': 'Mixed: A8 is C05 (code); A6 is a BioSTEAM limitation; A3 to check (C07)',
           'C12': OPEN_T + ' (follows C10, C11)', 'C25': OPEN_T + ' (follows C09 and C26)',
           'C33': OPEN_T + ' (follows C06, C10-C12, C20, C21)', 'C42': OPEN_T, 'C44': OPEN_T, 'C47': OPEN_T}
badt = {c: (TRI[c], t) for c, t in exp_tri.items() if TRI[c] != t}
check('FIX8/9/10/14 triage strings as claimed (C09, C12, C14, C25, C33, C41, C42, C43, C44, C47)', not badt, str(badt))
check('FIX3 C09 Kubis value = SURPLUS CH4 / BIOGAS CH4 (0.380) and text gives both fractions',
      close(PA['C09'][4], K['SURPLUS']['comp']['CH4'] / K['BIOGAS']['comp']['CH4']) and '39.50% of the digester CH4' in txt['C09']
      and '38.0% of his digester CH4' in txt['C09'])
check('FIX13 C43 cites conventional.py:116-118 and chemicals_new.py; no C08 among carbon causes',
      'conventional.py:116-118' in txt['C43'] and 'chemicals_new.py' in txt['C43'] and 'C08' not in txt['C43'] + TRI['C43'])
_bst = bst_lines('wastewater/conventional.py')
if _bst is None:
    SKIPPED.append('conventional.py:116-118 source check (BioSTEAM 2.44.3 source not found)')
else:
    check('FIX13 conventional.py:116-118 is the mass-basis anaerobic reaction (1/MW reactant -> CH4 + CO2 + sludge, X = 0.91)',
          'MW_inv = 1. / chemical.MW' in _bst[115] and "Rxn(f'{MW_inv}{reactant} -> {f_CH4}CH4" in _bst[116] and '0.91' in _bst[117])
check('FIX13 A6 model carbon change is all in R601 (other A6 units 0)',
      all(abs(sum(mCi(s_['index']) for s_ in d['streams'] if s_['source'] == u) - sum(mCi(s_['index']) for s_ in d['streams'] if s_['sink'] == u)) < 0.01
          for u in ('WWTC', 'M603', 'S603', 'M601', 'M_KUBIS_AD_WW_DISCHARGE', 'gas_mixer')))
_cmp = bst_lines('units/compressor.py')
if _cmp is None:
    SKIPPED.append('compressor.py:54/94/107 source check (BioSTEAM 2.44.3 source not found)')
else:
    check('FIX-LOW C24: compressor.py:54 heuristic table, :94/:107 electric motor 0.80; Seider ref [1] is the cost reference',
          'Heuristic efficiencies at 1,000 hp' in _cmp[53] and "'Electric motor': 0.80" in _cmp[93] and "'Electric motor': 0.80" in _cmp[106]
          and 'Cost Accounting and Capital Cost Estimation' in _cmp[20] and "compressor.py:54" in txt['C24'])
check('FIX-PROV C02 has no water-cp estimate; C14 says no reference found', '4.184' not in txt['C02'] and 'No reference found' in txt['C14'])
check('FIX-PROV C42 circulation uses 2xH + O = 18.015 (area-script atomic weights)', f"{DRS['CT']['Flow rate'] * 18.015:,.0f}" in txt['C42'])
_adt = kec['AD table']
check('FIX-LOW C01 Kubis = AD table!E9 (Revised Case) / 100; "+15%" computed',
      _adt['E3'].value.startswith('Revised Case') and close(PA['C01'][4], _adt['E9'].value / 100)
      and f"already {mF('s67') / K['BIOGAS']['F'] - 1:+.0%}" in str(PA['C01'][10]))
check('FIX-LOW C41 replica gap text = |m_rep - run MESP| formatted .1e', re.search(r'run MESP to \d\.\de-\d\d USD/gal', txt['C41']) is not None, txt['C41'])
check('FIX-LOW C19 order model vs Kubis', f"Stillage: model {mF('s48'):,.0f} vs Kubis {K['122']['F']:,.0f} kg/h" in str(PA['C19'][10]))
# earlier-finding evidence = col C | 2026-11-09 build: col J
_ev = {'C35': 'F03', 'C36': 'F16', 'C37': 'F13', 'C40': 'F23'}
check('FIX-MED earlier-finding evidence = Findings col C + col J', all(f"{FID[f][2]} | 2026-11-09 build: {FID[f][9]}" in txt[c] for c, f in _ev.items()))
# Read me
rmk = {str(rm.cell(r_, 1).value): str(rm.cell(r_, 2).value) for r_ in range(1, rm.max_row + 1)}
check('FIX6 Read me has "Power basis" and Subset direction text', 'Power basis' in rmk and 'Subset' in rmk.get('Energy rows', '')
      and '"Kubis 0"' in rmk.get('Status', ''))
# plant class text for the turbine fuel feed / split
_cls = {x['item']: x['why'] for x in plant if x['kind'] == 'Mass stream'}
check('FIX-MED turbine fuel feed / split class text mentions C09', 'C09' in _cls['T6_BiogasTurbine_cleaned_fuel'] and 'C09' in _cls['BiogasSplit_to_turbine'])
check('LOW MAKEUP why-text names the water_for_solids_loading row', 'water_for_solids_loading row' in _cls['MAKEUP'])
check('LOW FEED why-text number', f"{mF('corn_stover') / K['FEED']['F'] - 1:+.2%}" in _cls['FEED'])
# temp file cleanup (the writer's run must leave no area_comparison_tmp.xlsx under the temp dir)
import glob, tempfile
left = glob.glob(tempfile.gettempdir() + '/*/area_comparison_tmp.xlsx')
check('FIX-LOW writer temp file removed after the run', not left, str(left))
# MESP sensitivity of the MACRS20 claim (C41): computed by macrs/macrs20_sens.py; recorded here from its output if present
import os
_msp = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'macrs', 'macrs20_out.txt')
try:
    _ms = open(_msp).read()
    check('C41 MACRS20-not-applied is detectable: BT-on-MACRS20 shifts the replica MESP by >> the replica-vs-run gap',
          float(re.search(r'delta ([-0-9.e]+)', _ms.splitlines()[-1]).group(1)) > 1e3 * abs(float(re.search(r'diff ([-0-9.e]+)', _ms).group(1))), _ms)
except FileNotFoundError:
    SKIPPED.append('C41 MACRS20 sensitivity (needs macrs/macrs20_out.txt from the review run; replica-vs-run gap is still checked above)')

# ------------------------------------------------------------------ report
nfail = 0
for name, ok, det in RESULTS:
    print(('PASS ' if ok else 'FAIL ') + name + ('' if ok or not det else '  -- ' + det))
    nfail += not ok
for s_ in SKIPPED:
    print('SKIP ' + s_)
print(f'\n{len(RESULTS)} checks, {nfail} FAIL, {len(SKIPPED)} skipped')
sys.exit(1 if nfail else 0)
