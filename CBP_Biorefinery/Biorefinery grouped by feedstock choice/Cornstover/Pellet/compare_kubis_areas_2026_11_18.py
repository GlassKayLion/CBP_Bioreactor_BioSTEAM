#!/usr/bin/env python3
"""
compare_kubis_areas_2026_11_18.py
=================================
Area-by-area comparison of Kubis & Lynd 2023 (Aspen Plus stream summary + Scenario II workbooks)
with the 2019 ethanol validation model (run record 2026-11-09), plus an MESP comparison table.

For every process area:
  * equipment (Kubis TEA_Economics CAPEX sheet rows; model units and classes)
  * unit structure (how each model arranges the area, from the stream connections)
  * mass balance: every stream crossing the area boundary on each side, found automatically from the
    flowsheet connections, paired by role where a counterpart exists, with area closure (out - in)
  * energy: heat and work streams (Kubis Aspen) vs model utility duties and power
MESP sheet: Kubis S2 DCFROR replica, model replica, step-by-step bridge, by-item operating cost,
installed capital by Kubis TCI area.

Kubis sources
  ASPEN  Kubis_et_al_stream_summary_from_Aspen_-_scenario_2.xlsx (Material, Heat, Work sheets): Kubis's Scenario II
         run (38% of the biogas to a gas turbine with exhaust heat recovery; asserted against his Turbine Table).
  KMS    TEA_Mastersheet_6.22.23.xlsx      KEC  TEA_Economics_6.22.23.xlsm
Model sources
  RR     baseline_record_ethanol_2019_wwt_splice.json (recorded 2026-11-09 14:53)
  LOG    logs/ua_2019_ethanol_2026-11-09.log (same build)
Carbon: Kubis components use Kubis's own carbon fractions ('carbon fractions' sheet, column E against
the component names in column G, as his sheet applies them); model chemicals use the formulas in
Cellulosic_Ethanol_BioSTEAM/chemicals_new.py (Ash has no carbon) with IUPAC abridged atomic weights.

Usage
  python -u compare_kubis_areas_2026_11_18.py ASPEN RR LOG KMS KEC OUT
"""
import json
import re
import sys

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from scipy.optimize import brentq

ASPEN, RR, LOG, KMS, KEC, OUT = sys.argv[1:7]
BOLD = Font(bold=True)
BLUE = Font(color='0000FF')
HEAD_FILL = PatternFill('solid', fgColor='DDEBF7')
KAY_FILL = PatternFill('solid', fgColor='FFF2CC')
WRAP = Alignment(wrap_text=True, vertical='top')
MMKCAL_KW = 1e6 * 4.1868 / 3600.         # 1 MMkcal/h in kW (IT calorie; checked: B25 enthalpy change x this = WGEN, asserted below)

# ================================================================ Kubis Aspen stream summary
aw = load_workbook(ASPEN, read_only=True, data_only=True)
mrows = [list(r) for r in aw['Material'].iter_rows(values_only=True)]
assert mrows[3][2] == 'Stream Name'
ANAMES = [str(n) for n in mrows[3][4:] if n is not None]


def mlab(label, units=None):
    hits = [i for i, r in enumerate(mrows) if r[2] == label and (units is None or r[3] == units)]
    return hits[0]


R_FROM, R_TO, R_T, R_P = mlab('From'), mlab('To'), mlab('Temperature', 'C'), mlab('Pressure', 'atm')
R_H, R_VF = mlab('Enthalpy Flow', 'MMkcal/hr'), mlab('Mass Vapor Fraction')
R_MASS = mlab('Mass Flows', 'kg/hr')
assert R_T < R_MASS < mlab('MIXED Substream') and mrows[R_T][2] == 'Temperature'
ACOMPS = []
i = R_MASS + 1
while mrows[i][2] != 'Mass Fractions':
    assert mrows[i][3] == 'kg/hr', mrows[i]
    ACOMPS.append(mrows[i][2])
    i += 1


def _blk(v):
    if v is None:
        return None
    return str(v)


AS = {}
for j, n in enumerate(ANAMES):
    c = 4 + j
    comp = {ACOMPS[k]: (mrows[R_MASS + 1 + k][c] or 0.) for k in range(len(ACOMPS))}
    F = mrows[R_MASS][c] or 0.
    assert abs(sum(comp.values()) - F) <= 1e-6 * max(1., F), n
    AS[n] = dict(src=_blk(mrows[R_FROM][c]), snk=_blk(mrows[R_TO][c]), F=F, T=mrows[R_T][c], P=mrows[R_P][c], H=mrows[R_H][c],
                 VF=mrows[R_VF][c], comp=comp)
DATE_BLOCK = '2026-09-03 00:00:00'   # an Aspen block name that Excel converted to a date (between TOC3 and L3/SS3)
assert AS['TOC3']['snk'] == DATE_BLOCK


def side_table(sheet):
    rows = [list(r) for r in aw[sheet].iter_rows(values_only=True)]
    assert rows[3][2] == 'Stream Name'
    names = [str(n) for n in rows[3][3:] if n is not None]
    out = {}
    for j, n in enumerate(names):
        out[n] = [rows[k][3 + j] for k in range(4, len(rows))]
    return out, [rows[k][2] for k in range(4, len(rows))]


HEAT, hlab = side_table('Heat')
assert hlab[:3] == ['QCALC MMkcal/hr', 'TBEGIN C', 'TEND C'], hlab
WORK, wlab = side_table('Work')
assert wlab[0] == 'POWER kW', wlab


def HQ(name):
    """Kubis heat stream: (|duty| kW, text with sign and temperatures)."""
    q, tb, te = HEAT[name][:3]
    temps = '' if tb is None or te is None else f', {tb:.1f} -> {te:.1f} C'
    return abs(q) * MMKCAL_KW, f'Aspen heat stream {name}: {q:+.4f} MMkcal/h{temps}'


def WK(*names):
    return sum(WORK[n][0] for n in names)


# Aspen calculation-only streams: copies made by duplicator blocks and outputs of stand-alone calculation blocks
CALC_STREAMS = {'STR10': 'B5 duplicate of STR33 (STR11 is the real beer-column feed)',
                'STR19': 'B10 duplicate of 119B (STR29 is the real rectifier feed)',
                '137': 'DUPL1 duplicate of STEAM (137B is the real path)',
                'STR101': 'B66 duplicate of 104 (STR100 is the real path); feeds calculation block B65',
                'STR103': 'B67 duplicate of WATER1 (STR102 is the real path); feeds calculation block B65',
                'STR97': 'output of calculation block B65', 'STR98': 'output of calculation block B65',
                'STR56': 'B37 duplicate of 141 (STR55 is the real path); feeds calculation blocks B38/B39',
                'STR58': 'feed of calculation block B38', 'STR59': 'calculation block B38 -> B39',
                'STR60': 'output of calculation block B39',
                'STR91': 'output of calculation block B63', 'STR92': 'output of calculation block B63',
                'STR93': 'feed of calculation block B63', 'STR94': 'feed of calculation block B63'}
for dup, real in (('STR10', 'STR11'), ('STR19', 'STR29'), ('137', '137B'), ('STR101', 'STR100'), ('STR103', 'STR102'),
                  ('STR56', 'STR55')):
    assert abs(AS[dup]['F'] - AS[real]['F']) < 1e-6 and AS[dup]['src'] == AS[real]['src'], (dup, real)
KAREA = {
    'A2': 'M1 B35 INJ B30 B66 PREWARM2 B2 B67 PREWARM1 B64 B18 B62',
    'A3': 'Q914 CONSPLIT F300CONT B9 B43 FERMCSL B6 B41 B46 FL1',
    'A4': 'SCRUB M2 B8 HX2 FL2 HX8 FL3 B19 B5 DIST1 B7 DIST2 HX4 MOLSV HX5 P2 HX6- B10 HX6+ HX7 P3 SLDSEP C502 C501 FPRESS '
          'COMP3 HX11 COMP4 B14',
    'A5': 'M3 DRY B1',
    'A6': f'P581 T530 P530 B36 B44 B51 B40 B47 B50 ADUREA ADBIOGAS B45 AD6 S601 B11 {DATE_BLOCK.replace(" ", "_")} P609 P610 '
          'T609 P611 S611 P612 C614 M8',
    'A7': 'B12 M6 CMBFAN GASBOIL BOIL3 BOIL1 DRYSPLT B60 B13 M5 B37 P4 M4 CONDSPLT HXCALC DUPL1 B3 B15 B24 TURB B25 B55 B23',
    'A8': 'MWATER B48 P9A SWATER P8 M7 HX12 P6 CTOWER CTFAN HX13 P7 SPLTCW',
    'CALC': 'B65 B63 B38 B39',
}
KB = {}
for a, s in KAREA.items():
    for b in s.split():
        b = b.replace('_', ' ')
        assert b not in KB, b
        KB[b] = a
assert {x for s in AS.values() for x in (s['src'], s['snk']) if x} == set(KB)


def k_cross(area):
    fin = [n for n, s in AS.items() if n not in CALC_STREAMS and KB.get(s['snk']) == area and KB.get(s['src']) != area and s['F'] > 0]
    fout = [n for n, s in AS.items() if n not in CALC_STREAMS and KB.get(s['src']) == area and KB.get(s['snk']) != area and s['F'] > 0]
    return fin, fout


# ================================================================ model run record
d = json.load(open(RR))
assert d['meta']['recorded_at_local'].startswith('2026-11-09T14:53')
log = open(LOG).read().splitlines()
MS_ = {}
MSI = {}
for s in d['streams']:
    MSI[s['index']] = s
    if s['ID']:
        MS_[s['ID']] = s
MCOMP = {}
for c in d['stream_components']:
    MCOMP.setdefault(c['stream_index'], {})[c['chemical']] = c['mass_kg_per_hr']
U = {u['ID']: u for u in d['units']}
DR = {}
for x in d['unit_design_results']:
    DR.setdefault(x['unit'], {})[x['item']] = x['value']
RES = d['tea']['results']
HOURS = d['tea']['operating_hours_per_year']
assert HOURS == 8410.


def mF(sid):
    return MS_[sid]['F_mass_kg_per_hr']


def mc(sid, chem):
    return MCOMP.get(MS_[sid]['index'], {}).get(chem, 0.)


def mT(sid):
    return MS_[sid]['T_K'] - 273.15


def power(*ids):
    return sum(U[i]['power_consumption_kW'] for i in ids)


def duty(uid, agent, sign):
    return sum(abs(h['duty_kJ_per_hr']) for h in U[uid]['heat_utilities']
               if h['agent'] == agent and sign * h['duty_kJ_per_hr'] > 0) / 3600.


def log_line(text):
    hits = [i + 1 for i, line in enumerate(log) if text in line]
    assert len(hits) == 1, (text, hits)
    return hits[0]


MAREA = {
    'A1': 'U101',
    'A2': 'M_slurry slurry_mixer T6_LivePastFeedPump T6_LivePastSteamHX PastTank1 PastTank2 T6_LiveFeedwaterPreheater '
          'T6_LiveFeedwaterPreheater_Split T6_LiveSteamRec_Compressor T6_LiveCleanSteamFeedPump',
    'A3': 'R337',
    'A4': 'D401 M401 T302 P401 H401 T6_LiveStripper P402 T6_LiveRectification_mixer T6_LiveRectification H402 U401 H403 P403 M1 '
          'S401 T6_StripperRecoveredSteam M2',
    'A5': 'M_PLT_FEED D_PLT1 U_PLT1 U_PLT2 U_PLT3 U_PLT4 U_PLT5 U_PLT6',
    'A6': 'M601 WWTC R601 M603 S603 M_KUBIS_AD_WW_DISCHARGE gas_mixer',
    'A7': 'BT BiogasSplit BiogasTurbine_AirComp BiogasTurbine_FuelComp BiogasTurbine_Combustor BiogasTurbine_Expander '
          'T6_TurbineExhaustHRX',
    'A8': 'CT CWP PWC ADP CIP',
    'A9': 'T701 P701 T702 P702 M701 T703 Splitter_ETJ CSL_storage Urea_storage FWT',
}
MB = {}
for a, s in MAREA.items():
    for u in s.split():
        assert u not in MB, u
        MB[u] = a
assert set(MB) == set(U)


def m_cross(area):
    fin = [s for s in d['streams'] if MB.get(s['sink']) == area and MB.get(s['source']) != area and s['F_mass_kg_per_hr'] > 0]
    fout = [s for s in d['streams'] if MB.get(s['source']) == area and MB.get(s['sink']) != area and s['F_mass_kg_per_hr'] > 0]
    return fin, fout


def m_area_power(area):
    return sum(U[u]['power_consumption_kW'] for u in U if MB[u] == area)


# ================================================================ carbon
kms = load_workbook(KMS, read_only=True, data_only=True)
kec = load_workbook(KEC, read_only=True, data_only=True)
FCS = kms['carbon fractions']
K_CFRAC = {}
for r in range(11, 75):
    name = FCS[f'G{r}'].value
    if name:
        K_CFRAC[name] = FCS[f'E{r}'].value or 0.
assert set(ACOMPS) <= set(K_CFRAC) | {'C'}, set(ACOMPS) - set(K_CFRAC)
K_CFRAC.setdefault('C', 1.)


assert K_CFRAC['CPROTEIN'] < K_CFRAC['PROTEIN'] and K_CFRAC.get('NITRO-01', 0.) == 0.


def kC(n):
    return sum(m * K_CFRAC[c] for c, m in AS[n]['comp'].items())


assert abs(kC('FEED') - FCS['J7'].value) < 0.01, (kC('FEED'), FCS['J7'].value)   # reproduces Kubis's own feed carbon
AW_ = {'C': 12.011, 'H': 1.008, 'N': 14.007, 'O': 15.999, 'S': 32.06}
FORMULA = {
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


def m_cfrac(chem):
    if chem == 'Ash':
        return 0.
    atoms = {el: float(n) if n else 1. for el, n in re.findall(r'([A-Z][a-z]?)([0-9.]*)', FORMULA[chem])}
    return AW_['C'] * atoms.get('C', 0.) / sum(AW_[el] * n for el, n in atoms.items())


assert {c['chemical'] for c in d['stream_components'] if c['mass_kg_per_hr'] > 0} <= set(FORMULA) | {'Ash'}


def mCi(idx):
    return sum(m * m_cfrac(k) for k, m in MCOMP.get(idx, {}).items())


def mC(sid):
    return mCi(MS_[sid]['index'])


# ================================================================ component groups (Kubis Aspen names / model names)
GROUPS = [
    ('Water', ['H2O'], ['Water']),
    ('Ethanol', ['ETHANOL'], ['Ethanol']),
    ('Sugars (mono-, oligo-, sucrose, cellobiose)',
     ['GLUCOSE', 'GALACTOS', 'MANNOSE', 'XYLOSE', 'ARABINOS', 'CELLOB', 'SUCROSE', 'GLUCOLIG', 'GALAOLIG', 'MANOLIG', 'XYLOLIG', 'ARABOLIG'],
     ['Glucose', 'Galactose', 'Mannose', 'Xylose', 'Arabinose', 'Sucrose', 'GlucoseOligomer', 'GalactoseOligomer',
      'MannoseOligomer', 'XyloseOligomer', 'ArabinoseOligomer']),
    ('Structural carbohydrates (glucan, xylan, arabinan, galactan, mannan)', ['CELLULOS', 'GALACTAN', 'MANNAN', 'XYLAN', 'ARABINAN'],
     ['Glucan', 'Galactan', 'Mannan', 'Xylan', 'Arabinan']),
    ('Lignin (insoluble)', ['LIGNIN'], ['Lignin']),
    ('Soluble lignin', ['LGNSOL'], ['SolubleLignin']),
    ('Extractives', ['EXTRACT'], ['Extract']),
    ('Acetate (bound)', ['ACETATE'], ['Acetate']),
    ('Organic acids and by-products (acetic, lactic, succinic, glycerol, xylitol/arabitol, HMF, furfural)',
     ['AACID', 'LACID', 'SUCCACID', 'GLYCEROL', 'XYLITOL', 'HMF', 'FURFURAL'],
     ['AceticAcid', 'LacticAcid', 'SuccinicAcid', 'Glycerol', 'Xylitol', 'Arabitol', 'HMF', 'Furfural']),
    # 'CProtein' ADDED 2026-12-18: the model now carries Kubis's CPROTEIN explicitly,
    # so it belongs on the model side of this pair too.
    ('Protein and CSL (Kubis PROTEIN, CPROTEIN; model Protein, CProtein, lumped CSL)',
     ['PROTEIN', 'CPROTEIN'], ['Protein', 'CProtein', 'CSL']),
    ('Cell mass (Kubis ZYMO etc.; model C_thermocellum, WWTsludge)', ['ZYMO', 'TRICHO', 'ENZYME', 'DENZ'],
     ['C_thermocellum', 'WWTsludge']),
    ('Ash', ['ASH'], ['Ash']),
    ('Nitrogen species (Kubis UREA, NITRO-01 etc.; model Urea)', ['UREA', 'NH3', 'DAP', 'NH4SO4', 'NH4ACET', 'CNUTR', 'WNUTR', 'NITRO-01', 'HNO3', 'NANO3'],
     ['Urea']),
    ('Gases (CO2, CH4, O2, N2, other)', ['CO2', 'CH4', 'O2', 'N2', 'NO', 'NO2', 'CO', 'H2S', 'SO2'], ['CO2', 'CH4', 'O2', 'N2']),
]
_kg = [c for _, kk, _ in GROUPS for c in kk]
_mg = [c for _, _, mm in GROUPS for c in mm]
assert len(_kg) == len(set(_kg)) and len(_mg) == len(set(_mg))
K_OTHER = [c for c in ACOMPS if c not in _kg]
assert all(sum(AS[n]['comp'].get(c, 0.) for n in AS) < 1e-6 for c in K_OTHER), [c for c in K_OTHER if sum(AS[n]['comp'].get(c, 0.) for n in AS) >= 1e-6]
assert {c['chemical'] for c in d['stream_components'] if c['mass_kg_per_hr'] > 0} <= set(_mg)


STRUCT = [g for g in GROUPS if g[0].startswith('Structural')][0]


def kgroup(n, cols):
    return sum(AS[n]['comp'].get(c, 0.) for c in cols)


def mgroup(sid, cols):
    return sum(mc(sid, c) for c in cols)


# ================================================================ Kubis workbook cells (Scenario 2)
MSH = kms['Mastersheet']
assert str(MSH['E3'].value).startswith('Scenario 2') and str(MSH['D3'].value).startswith('Scenario 1')


def kcell(wb, sheet, ref, lref=None, lab=None, book='TEA_Mastersheet_6.22.23.xlsx'):
    ws = wb[sheet]
    if lref:
        assert lab.lower() in str(ws[lref].value).lower(), (sheet, lref, ws[lref].value, lab)
    q = f"'{sheet}'" if (' ' in sheet or '+' in sheet) else sheet
    return ws[ref].value, f'{book} {q}!{ref}'


KECB = 'TEA_Economics_6.22.23.xlsm'
# Scenario II markers in the Aspen run (for the Read me): SURPLUS biogas feeds the turbine train; CH4 and net power match
# Kubis's Turbine Table (Scenario 2 row); boiler exhaust CO2 matches Mastersheet E38 (Scenario 2)
TT = kms['Turbine Table']
assert TT['H3'].value == 'Scenario 2' and AS['SURPLUS']['snk'] == 'B24'
S2_CH4, S2_NET = TT['J3'].value, TT['L3'].value
assert abs(AS['SURPLUS']['comp']['CH4'] / S2_CH4 - 1) < 1e-3 and abs(WORK['WNET'][0] / S2_NET - 1) < 1e-3
assert 'EXGAS2' in MSH['A38'].value
S2_EXGAS2 = MSH['E38'].value
assert abs(AS['EXGAS2']['comp']['CO2'] / S2_EXGAS2 - 1) < 0.01

# ================================================================ helper rows
M = 'run record 2026-11-09 14:53'


def kv(n):
    return AS[n]['F'], f"Aspen {n} ({AS[n]['src']} -> {AS[n]['snk']})"


# ---- area definitions: pairs (Kubis Aspen stream, model stream, role, why)
AREAS = []


def area(code, title, kubis_capex_rows, structure, pairs, energy, comp_pairs=(), extra_notes=()):
    AREAS.append(dict(code=code, title=title, capex=kubis_capex_rows, structure=structure, pairs=pairs, energy=energy,
                      comp_pairs=comp_pairs, notes=extra_notes))


# ---------------------------------------------------------------- A1 Feedstock handling
area('A1', 'Area 1: Feedstock handling', [(10, 17)],
     [('Kubis', 'Not simulated in Aspen: FEED enters the slurry mixer M1 directly. Equipment and power come from the TEA '
                'workbook (CAPEX rows 10-17; Aspen work stream WFEED).'),
      ('Model', 'U101 (FeedStockHandling) passes corn_stover through unchanged; installed cost USD 0 (excluded from the '
                'installed total on both sides, as Kubis excludes his feedstock handling from TCI!F23).')],
     [('FEED', 'corn_stover', 'In', 'Corn stover, wet', f"Model feed rate {mF('corn_stover') / AS['FEED']['F'] - 1:+.2%} vs Kubis."),
      (None, 's1', 'Out', 'Corn stover to the slurry mixer (model)', 'Kubis FEED goes straight to M1 (Area 2).')],
     [('Power', 'Feed handling', WK('WFEED'), 'Aspen work stream WFEED', power('U101'), f'{M} U101 power',
       'Both ~860 kW.')])

# ---------------------------------------------------------------- A2 Pretreatment equivalent
k_solids_A2 = 1 - AS['STR4']['comp']['H2O'] / AS['STR4']['F']
m_solids_A2 = 1 - mc('past_tank2_out', 'Water') / mF('past_tank2_out')
area('A2', 'Area 2: "Pretreatment": slurry make-up and pasteurization', [(34, 37)],
     [('Both', 'Consolidated bioprocessing has no thermochemical pretreatment in either model: the stover is slurried with water and '
               'pasteurized at 105 C; size reduction happens by wet disc milling during fermentation (Area 3).'),
      ('Kubis', f"Water WATER1 ({AS['WATER1']['F']:,.0f} kg/h, {AS['WATER1']['T']:.0f} C, from the recycled-water header) is prewarmed "
                f"to {AS['STR42']['T']:.0f} C (PREWARM1) and mixed with FEED and steam condensate STR1 ({AS['STR1']['F']:,.0f} kg/h) in M1. "
                f"Steam ({AS['STR87']['F']:,.0f} kg/h at {AS['STR87']['T']:.1f} C, raised from water W5 in B64/B18/B62) is injected "
                f"directly (INJ), the slurry is held at {AS['104']['T']:.0f} C (B30), then cooled to {AS['STR4']['T']:.0f} C "
                f"(PREWARM2). Block B2 then converts the feed protein (PROTEIN {AS['104B']['comp']['PROTEIN']:,.0f} kg/h) into CPROTEIN "
                f"({AS['STR4']['comp']['CPROTEIN']:,.0f}) and NITRO-01 ({AS['STR4']['comp']['NITRO-01']:,.0f}) before fermentation. The heat "
                'exchange is computed with duplicated streams in B65-B67. Carbon: Kubis\'s carbon-fraction table gives CPROTEIN a lower '
                f"carbon fraction than PROTEIN and NITRO-01 none, so his carbon drops by {kC('104B') - kC('STR4'):,.0f} kg C/h across B2 "
                '(a bookkeeping artifact, not a real loss).'),
      ('Model', f"Feed and fresh water ({mF('water_for_solids_loading'):,.0f} kg/h at {mT('water_for_solids_loading'):.0f} C) are mixed "
                f"(M_slurry, {mT('slurry_mixed'):.1f} C), pumped, heated indirectly to {mT('past_tank2_out'):.0f} C with "
                f"{mF('T6_LiveSteamRec_compressed_steam'):,.0f} kg/h of compressed steam (T6_LivePastSteamHX; the condensate leaves), "
                'and held in two 15-min tanks. The slurry leaves at 105 C and is cooled inside the fermenters (Area 3). The steam '
                'is raised from clean water in the rectifier condenser (Area 4) and compressed by the MVR '
                '(T6_LiveSteamRec_Compressor).'),
      ('Difference', f'Direct (Kubis) vs indirect (model) steam: Kubis\'s slurry gains the {AS["STR87"]["F"]:,.0f} kg/h of steam as '
                     f'water. Total solids leaving the area: Kubis {k_solids_A2:.1%}, model {m_solids_A2:.1%}.')],
     [('FEED', 's1', 'In', 'Corn stover', ''),
      ('WATER1', 'water_for_solids_loading', 'In', 'Slurry water',
       'Kubis draws it from the recycled-water header (Area 8) and adds less, because condensate and injected steam also '
       'end up in his slurry; the model uses fresh water.'),
      ('STR1', None, 'In', 'Steam condensate to the slurry (Kubis)', 'Model has no condensate return to the slurry.'),
      ('WATER5', 'T6_live_process_water', 'In', 'Water raised to pasteurization steam', ''),
      (None, 'T6_LiveRectification_condenser_clean_steam', 'In', 'Steam from the rectifier condenser (model)',
       'Kubis raises the injection steam inside this area.'),
      (None, 'T6_LiveFeedwaterPreheater_feedwater_in', 'In', 'Feedwater preheater (model diagnostic pass-through)',
       'Diagnostic only, not in the slurry path; leaves unchanged.'),
      ('STR4', 'past_tank2_out', 'Out', 'Pasteurized slurry to fermentation',
       'Kubis slurry includes the injected steam and is cooled to 55 C here; the model slurry leaves at 105 C.'),
      (None, 'T6_LivePastSteamHX_condensate', 'Out', 'Pasteurization steam condensate (model)', 'Indirect heating: condensate leaves.'),
      (None, 'T6_live_process_water_pumped', 'Out', 'Clean water to the rectifier condenser (model)', ''),
      (None, 'T6_LiveFeedwaterPreheater_feedwater_preheated', 'Out', 'Feedwater preheater (model diagnostic pass-through)', '')],
     [('Heat', 'Pasteurized-slurry cooling, gross (105 -> 55 C)', *HQ('QSTRCOOL'), None, 'model cools the slurry in R337 (Area 3)',
       'See Area 3 for the combined fermentation + slurry cooling.'),
      ('Heat', 'of which recovered: prewarming the slurry water (PREWARM1)', *HQ('STR43'), None, 'no counterpart',
       'Kubis recovers part of the slurry heat; the model recovers none (T6_LiveFeedwaterPreheater hot side carries 0 kg/h).'),
      ('Heat', 'of which to cooling water (QSTRCOOL - STR43)', *HQ('STR20'), None, 'model cools the slurry in R337 (Area 3)',
       'Cooling-water remainder after the PREWARM1 recovery; this is the part inside Kubis QCOOL.'),
      ('Steam', 'Pasteurization steam (kg/h)', AS['STR87']['F'], f"Aspen STR87 ({AS['STR87']['T']:.1f} C, injected)",
       mF('T6_LiveSteamRec_compressed_steam'), f"{M} T6_LiveSteamRec_compressed_steam ({mT('T6_LiveSteamRec_compressed_steam'):.1f} C, indirect)",
       'Same steam rate within 1.5%.'),
      ('Power', 'MVR steam compressor', WK('MVR'), 'Aspen work stream MVR', power('T6_LiveSteamRec_Compressor'),
       f'{M} T6_LiveSteamRec_Compressor',
       f"Model shaft work = {power('T6_LiveSteamRec_Compressor') * DR['T6_LiveSteamRec_Compressor']['Driver efficiency']:,.0f} kW; the "
       f"electricity divides by a driver efficiency of {DR['T6_LiveSteamRec_Compressor']['Driver efficiency']} (run-record design result; "
       'reference for this value not yet found: flag). Aspen MVR is shaft work as reported by Aspen.'),
      ('Power', 'Pasteurization / feed pumps', WK('WPAST'), 'Aspen work stream WPAST', power('T6_LivePastFeedPump', 'T6_LiveCleanSteamFeedPump'),
       f'{M} T6_LivePastFeedPump + T6_LiveCleanSteamFeedPump', '')],
     comp_pairs=[('STR4', 'past_tank2_out')])

# ---------------------------------------------------------------- A3 Biological conversion
k_eth_made = AS['BROTH']['comp']['ETHANOL']
m_eth_made = mc('s73', 'Ethanol') + mc('s74', 'Ethanol')
k_closs = AS['CLOSS']['F'] / AS['105']['F']
area('A3', 'Area 3: Biological conversion (CBP fermentation with cotreatment)', [(22, 28)],
     [('Kubis', f"Q914 solubilizes the carbohydrates; CONSPLIT sends {k_closs:.1%} of the broth (CLOSS) to a contamination reactor "
                f"(F300CONT) that returns it as lactic acid; CSL (CSL1 water + lactic acid, CSL2 protein, mixed in B41/B46) and urea join "
                f"in B9; fermentation reactions B43/FERMCSL/B6 at {AS['BROTH']['T']:.0f} C; FL1 separates the gas (OFFGAS) from the "
                'liquid broth (106A). Cotreatment (wet disc milling) is charged as power (WCOTREAT), not simulated as a block.'),
      ('Model', f"One CBP unit R337 ({DR['R337']['Number of reactors']:.0f} batch reactors, {mT('s74'):.0f} C) with the disc mill inside "
                f"({DR['R337']['Disc mill power'] * 3.6 / DR['R337'].get('Disc mill dry solids', DR['R337']['Disc mill insoluble solids']):.2f} MJ/kg of "
                f"{'dry biomass' if 'Disc mill dry solids' in DR['R337'] else 'insoluble solids'}, the basis since 2026-12-21; Kubis applied 0.5 MJ/kg to insoluble solids); "
                f"outlets s73 (gas) and s74 (broth). The model has no separate "
                'contamination reactor.'),
      ('Difference', f"Temperature {AS['BROTH']['T']:.0f} C (Kubis) vs {mT('s74'):.0f} C (model); the model slurry arrives at 105 C and "
                     'is cooled in R337, Kubis\'s at 55 C.')],
     [('STR4', 'past_tank2_out', 'In', 'Pasteurized slurry', ''),
      ('CSL1', 's19', 'In', 'CSL (Kubis: water + lactic acid part)',
       f"Kubis splits CSL into CSL1 + CSL2 ({AS['CSL1']['F'] + AS['CSL2']['F']:,.0f} kg/h together, model "
       f"{mF('s19') / (AS['CSL1']['F'] + AS['CSL2']['F']) - 1:+.1%}); the model CSL is one lumped species, so its water column is 0."),
      ('CSL2', None, 'In', 'CSL (Kubis: protein part)', ''),
      ('UREA', 'Urea', 'In', 'Urea', f"Per kg of slurry: Kubis {AS['UREA']['F'] / AS['STR4']['F'] * 1e3:.2f} g/kg, model "
                                    f"{mF('Urea') / mF('past_tank2_out') * 1e3:.2f} g/kg."),
      ('106A', 's74', 'Out', 'Broth (liquid)', ''),
      ('OFFGAS', 's73', 'Out', 'Fermentation gas', '')],
     [('Heat', 'Fermentation + slurry cooling, gross process duty', HQ('QCBP')[0] + HQ('QSTRCOOL')[0], HQ('QCBP')[1] + '; ' + HQ('QSTRCOOL')[1],
       duty('R337', 'cooling_water', -1), f'{M} R337 cooling_water',
       'Same basis (all heat removed from the slurry and broth). The model cools the 105 C slurry to 60 C inside R337; Kubis cools '
       'it to 55 C in Area 2 (QSTRCOOL) and removes the fermentation heat in QCBP.'),
      ('Heat', 'Fermentation + slurry cooling, cooling-water part', HQ('QCBP')[0] + HQ('STR20')[0], HQ('QCBP')[1] + '; ' + HQ('STR20')[1],
       duty('R337', 'cooling_water', -1), f'{M} R337 cooling_water',
       f"Kubis is net of {HQ('STR43')[0]:,.0f} kW recovered by PREWARM1 (Area 2); the model recovers none of this heat."),
      ('Power', 'Cotreatment (wet disc mill)', WK('WCOTREAT'), 'Aspen work stream WCOTREAT', DR['R337']['Disc mill power'],
       f"{M} R337 'Disc mill power'", ''),
      ('Power', 'Fermenter agitation (and model recirculation pumps)', WK('WCBP'), 'Aspen work stream WCBP',
       power('R337') - DR['R337']['Disc mill power'], f'{M} R337 power minus disc mill',
       'Not explained yet: Kubis gives the agitation power without a basis; the model uses BioSTEAM agitator and pump correlations.')],
     comp_pairs=[('106A', 's74'), ('OFFGAS', 's73')],
     extra_notes=[f'Ethanol made: Kubis {k_eth_made:,.0f} kg/h (BROTH), model {m_eth_made:,.0f} kg/h (s73 + s74).',
                  f"Structural carbohydrate solubilized: Kubis {1 - kgroup('106A', STRUCT[1]) / kgroup('STR4', STRUCT[1]):.1%}, model "
                  f"{1 - mgroup('s74', STRUCT[2]) / mgroup('past_tank2_out', STRUCT[2]):.1%}; insoluble lignin solubilized: Kubis "
                  f"{1 - AS['106A']['comp']['LIGNIN'] / AS['STR4']['comp']['LIGNIN']:.1%}, model "
                  f"{1 - mc('s74', 'Lignin') / mc('past_tank2_out', 'Lignin'):.1%}. This sets how much fibre reaches the pellets "
                  '(Area 5). Source of the model value: to check against the CBP reaction set.',
                  f"CO2 per kg ethanol: Kubis {AS['BROTH']['comp']['CO2'] / k_eth_made:.3f}, model {mc('s73', 'CO2') / m_eth_made:.3f}; "
                  f"ethanol stoichiometry alone gives {44.0095 / 46.06844:.3f}. The model is below that floor (to check: R337 reaction "
                  'stoichiometry; see the mass/energy workbook, Carbon balance).'])

# ---------------------------------------------------------------- A4 Product recovery
qreb1_kW = HQ('QREB1')[0]
strip_line = log_line('stripper reboiler: energy balance 36,854 kW (process side)')
area('A4', 'Area 4: Product recovery (scrubber, distillation, dehydration, solids separation)', [(44, 58), (62, 67), (72, 74), (79, 96)],
     [('Kubis', f"Vent scrubber SCRUB ({AS['WATER2']['F']:,.0f} kg/h water). Beer (M2: broth + scrubber bottoms + flash condensate) is "
                f"preheated to {AS['108A']['T']:.1f} C against the beer-column bottoms (HX2), CO2-flashed (FL2, condenser HX8, FL3: "
                'condensate back to the beer, gas to the scrubber), then fed to the beer column DIST1 (reboiler QREB1). Its vapor STR7 '
                'feeds the rectifier DIST2 (reboiler QREB2) together with the sieve regenerate (STR29). Distillate DIST goes through '
                f"HX4 to the molecular sieve MOLSV; product 117 is cooled (HX6+, HX7) to {AS['ETHANOL']['T']:.0f} C. Beer-column bottoms "
                'go through HX2 and P3 to SLDSEP: the liquid (122) goes to digestion, the cake (123) to the pressure filter FPRESS '
                '(drying air AIR3 via COMP3/HX11, pressing air AIR4 via COMP4). Rectifier bottoms (STR18 -> B14 -> STR39) join the '
                'digester effluent for recycle (Area 6).'),
      ('Model', f"Vent scrubber D401 ({mF('stripping_water'):,.0f} kg/h water); beer mixer M401, beer tank T302, pump P401; beer preheater "
                f"H401 against the stillage ({mT('s33'):.1f} C); energy-balanced beer stripper ({DR['T6_LiveStripper']['Theoretical stages']:.0f} "
                'theoretical stages, feed on stage 1) heated by utility steam plus turbine-exhaust steam (T6_StripperRecoveredSteam); '
                f"rectifier ({DR['T6_LiveRectification']['Theoretical stages']:.0f} theoretical stages) fed with the stripper vapor and the "
                f"sieve regenerate s38; H402 heats the distillate to {mT('s37'):.0f} C; molecular sieve U401; product cooler H403 "
                f"({mT('s40'):.1f} C). Rectifier bottoms go to the process-water center (Area 8). Stillage goes to one pressure filter "
                'S401 (cake s47, filtrate s48).'),
      ('Difference', 'The model has no CO2 flash before the beer column and no separate liquid/solid split before the filter; '
                     'Kubis\'s beer storage tank sits in his biological-conversion capital (here in Area 4 by flow).')],
     [('106A', 's74', 'In', 'Broth (liquid)', ''),
      ('OFFGAS', 's73', 'In', 'Fermentation gas', ''),
      ('WATER2', 'stripping_water', 'In', 'Scrubber water',
       f"Kubis scrubs with {AS['WATER2']['F'] / mF('stripping_water'):.2f}x the model's water; it ends up in the beer."),
      ('AIR3', None, 'In', 'Pressure-filter drying air (Kubis)', 'The model filter has no air streams.'),
      ('AIR4', None, 'In', 'Pressure-filter pressing air (Kubis)', ''),
      (None, 's46', 'In', 'Filter wash water (model)', ''),
      (None, 'T6_recovered_steam', 'In', 'Turbine-exhaust steam to the stripper reboiler (model, closed loop)', 'Returns as condensate.'),
      ('EXGAS', 'vent', 'Out', 'Scrubbed vent gas', ''),
      ('ETHANOL', 's40', 'Out', 'Ethanol product (to storage)',
       f"Kubis product carries {AS['ETHANOL']['comp']['H2O']:,.0f} kg/h water and {AS['ETHANOL']['comp']['CO2']:,.0f} kg/h CO2; "
       f"the model's carries {mc('s40', 'Water'):,.0f} kg/h water."),
      ('SOLIDS', 's47', 'Out', 'Press cake (to pellets)', 'Less unconverted fibre in the model (Area 3 composition).'),
      ('122', 's48', 'Out', 'Stillage liquid / filtrate (to digestion)',
       'The model\'s beer carries less water (scrubber water, slurry solids), so its stillage is smaller.'),
      ('STR39', 's68', 'Out', 'Rectifier bottoms (recycled)', 'Kubis sends them to the digester effluent; the model to the process-water center.'),
      ('123C', None, 'Out', 'Filter-press exhaust air (Kubis, to the boiler air)', ''),
      ('SQZAIR', None, 'Out', 'Pressing air (Kubis)', ''),
      (None, 'T6_recovered_condensate', 'Out', 'Condensate back to the exhaust heat recovery (model)', '')],
     [('Heat', 'Beer column / stripper reboiler (process side)', qreb1_kW, HQ('QREB1')[1], 36854., f'log line {strip_line} (process side)',
       f"Model: {duty('T6_LiveStripper', 'low_pressure_steam', +1):,.0f} kW utility steam + {DR['T6_TurbineExhaustHRX']['Recovered heat']:,.0f} "
       f'kW recovered exhaust heat, supplied at heat-transfer efficiency 0.9 (log line {strip_line}).'),
      ('Heat', 'Rectifier reboiler', HQ('QREB2')[0], HQ('QREB2')[1], duty('T6_LiveRectification', 'low_pressure_steam', +1),
       f'{M} T6_LiveRectification low_pressure_steam (utility side)', 'Not explained yet (rectifier feed state and reflux differ).'),
      ('Heat', 'Molecular sieve heating', HQ('QMS')[0], HQ('QMS')[1], duty('U401', 'low_pressure_steam', +1), f'{M} U401 low_pressure_steam (utility side)',
       f"Model value is utility side (process duty / heat-transfer efficiency); Kubis is process side. The {duty('U401', 'low_pressure_steam', +1) / HQ('QMS')[0]:.0f}x gap is not explained by "
       'that: to check (BioSTEAM MolecularSieve duty on a vapor feed).'),
      ('Heat', 'Molecular sieve recycle loop cooling', *HQ('QMS1'), duty('U401', 'cooling_water', -1), f'{M} U401 cooling_water', ''),
      ('Heat', 'Ethanol product cooling', *HQ('QPROD'), duty('H403', 'cooling_water', -1), f'{M} H403',
       f"Kubis cools to {AS['ETHANOL']['T']:.0f} C, the model to {mT('s40'):.1f} C."),
      ('Heat', 'CO2 flash condenser recycle', *HQ('QDGAS'), None, 'no CO2 flash in the model', ''),
      ('Heat', 'Filter-press air cooler', *HQ('QH11'), None, 'no filter air in the model', ''),
      ('Power', 'Beer, stillage and sieve pumps', WK('WBEER1', 'WBEER2', 'WSTILL', 'WMOLSV'), 'Aspen WBEER1 + WBEER2 + WSTILL + WMOLSV',
       power('P401', 'P402', 'P403', 'T302', 'T6_LiveStripper', 'T6_LiveRectification', 'U401'),
       f'{M} P401, P402, P403, T302, stripper, rectifier, U401', ''),
      ('Power', 'Pressure filter', WK('WFP1', 'WFP2', 'WFPCNVY', 'WFPSCREW', 'WFILT1', 'WFILT2', 'WFILT3'),
       'Aspen WFP1 + WFP2 + WFPCNVY + WFPSCREW + WFILT1-3', power('S401'), f'{M} S401',
       'Not explained yet: the model uses the BioSTEAM pressure-filter correlation; Kubis sums his compressors, conveyors and pumps.')],
     comp_pairs=[('ETHANOL', 's40'), ('SOLIDS', 's47'), ('122', 's48'), ('STR39', 's68')])

# ---------------------------------------------------------------- A5 Pellets
k_evap = AS['SOLIDS']['comp']['H2O'] + AS['623']['comp']['H2O'] - AS['PELLETS']['comp']['H2O']
m_evap = mc('PLT_mixed_cake', 'Water') - mc('PLT_pellet_bagged', 'Water')
area('A5', 'Area 5: Pellet production', [(101, 107)],
     [('Kubis', f"Superheated-steam dryer DRY: cake + sludge + {AS['STR24']['F']:,.0f} kg/h steam at {AS['STR24']['T']:.0f} C (reheated "
                'by B13 in the steam system) -> pellets + vapor 134; B1 purges BLEED and returns STR2 to the boiler loop. Pellet milling, '
                'cooling, screening and bagging are not simulated in Aspen (capital rows 101-107; power WPELLLET).'),
      ('Model', f"Air drum dryer D_PLT1 burning {mF('PLT_dryer_natural_gas'):,.0f} kg/h natural gas with {mF('PLT_dryer_air'):,.0f} kg/h air; "
                f"{(sum(v for k, v in MCOMP[MS_['PLT_dryer_hot_air']['index']].items() if k not in ('Water', 'N2', 'O2'))):,.0f} kg/h of "
                'solids (5%) leave with the exhaust air; grinder, hammer mill, pellet mill, cooler, screen and bagging units.'),
      ('Difference', 'Steam-loop dryer heated from the biogas boiler (Kubis, no purchased fuel) vs natural-gas-fired air dryer (model).')],
     [('SOLIDS', 's47', 'In', 'Press cake', ''),
      ('623', 'sludge', 'In', 'Digester sludge', ''),
      ('STR24', 'PLT_dryer_air', 'In', 'Drying medium (Kubis superheated steam; model air)', 'Different dryer types.'),
      (None, 'PLT_dryer_natural_gas', 'In', 'Dryer fuel (model)', 'Kubis heats the dryer steam in the boiler system.'),
      ('PELLETS', 'PLT_pellet_bagged', 'Out', 'Fuel pellets', 'See the composition table.'),
      ('STR2', 'PLT_dryer_hot_air', 'Out', 'Dryer exhaust (Kubis vapor back to the boiler loop; model exhaust air)', ''),
      ('BLEED', None, 'Out', 'Steam-loop purge (Kubis)', ''),
      (None, 'PLT_dryer_emissions', 'Out', 'Dryer flue gas (model)', '')],
     [('Heat', 'Dryer heat input', *HQ('STR30'), mF('PLT_dryer_natural_gas') * 50. / 3.6,
       f'{M} PLT_dryer_natural_gas x 50 MJ/kg (natural-gas LHV, Kubis Mastersheet!C71, Reference-Case column; property constant)',
       'Kubis: superheating the dryer steam from 148 to 200 C (heat stream STR30, identified by B13\'s inlet and outlet '
       'temperatures). Model: fuel energy, not a process duty.'),
      ('Mass', 'Water evaporated (kg/h)', k_evap, 'Aspen water: SOLIDS + 623 - PELLETS', m_evap,
       f'{M} water: PLT_mixed_cake - PLT_pellet_bagged', 'Model cake and sludge carry less water (Areas 4 and 6).'),
      ('Power', 'Pellet production', WK('WPELLLET'), 'Aspen work stream WPELLLET', m_area_power('A5'), f'{M} D_PLT1 + U_PLT1-6', '')],
     comp_pairs=[('PELLETS', 'PLT_pellet_bagged'), ('SOLIDS', 's47')])

# ---------------------------------------------------------------- A6 Anaerobic digestion
_r601_in = [x for x in d['streams'] if x['sink'] == 'R601']
_r601_out = [x for x in d['streams'] if x['source'] == 'R601']


def _r601_conv(chem):
    i = sum(MCOMP.get(x['index'], {}).get(chem, 0.) for x in _r601_in)
    return 1 - sum(MCOMP.get(x['index'], {}).get(chem, 0.) for x in _r601_out) / i


R601_X = _r601_conv('Extract')
assert all(abs(_r601_conv(c) - R601_X) < 1e-6 for c in ('AceticAcid', 'LacticAcid', 'Glucose', 'CSL'))
R601_LOG = log_line('R601 reactions rebuilt: organics_to_biogas=0.921, organics_to_biomass=0.029')

area('A6', 'Area 6: Anaerobic digestion (wastewater)', [(112, 120), (127, 129)],
     [('Kubis', f"Stillage liquid (122) is pumped (P581, tank T530, P530), dosed with urea (UREA2, B44) and cooled to "
                f"{AS['ADFEED']['T']:.0f} C (B51; heat stream ADCOOL). B40 splits off inert solids (INERT); the organics are digested "
                '(B47, B50, ADUREA, ADBIOGAS, B45, AD6) into BIOGAS and treated water; centrifuges and clarifiers (S601, S611, C614, '
                'T609 and pumps) separate the sludge (623, to the pellets); the water (REH2O2) joins the rectifier bottoms (M8) as '
                'RECWAT, which is recycled to the process (Area 8).'),
      ('Model', f'M601 -> WWTC (cost and power) -> R601 AnaerobicDigestion ({R601_X:.1%} of each dissolved organic converted in this run) -> sludge '
                'centrifuge S603 (sludge to pellets) -> M_KUBIS_AD_WW_DISCHARGE (effluent discharged).'),
      ('Finding (code)', f'The splice intends Kubis\'s 95% BOD conversion (TEA_Economics \'AD table\'!E9:E11: 92.1% to biogas + 2.9% to cells; build log line {R601_LOG}), but '
                         f'this run converts {R601_X:.0%}: BioSTEAM 2.44.3 anaerobic_digestion_reactions() hard-codes the reaction '
                         'conversion at 0.91 (biosteam/wastewater/conventional.py:118) and uses organics_to_biogas/organics_to_biomass '
                         'only to split the products. The CH4 fraction (0.4892) is applied. Code not working as intended.'),
      ('Difference', 'Effluent recycled (Kubis) vs discharged (model). Kubis cools the digester feed and the biogas; the model '
                     f"charges no utility for either (s50 enters R601 at {mT('s50'):.1f} C and leaves at {mT('s51'):.1f} C).")],
     [('122', 's48', 'In', 'Stillage liquid / filtrate', ''),
      ('STR39', None, 'In', 'Rectifier bottoms (Kubis, joins the effluent for recycle)', 'The model sends them to the process-water center.'),
      ('UREA2', None, 'In', 'Urea to digestion (Kubis)', 'Not modelled.'),
      ('BIOGAS', 's67', 'Out', 'Biogas', 'The model digests organics that Kubis\'s BOD basis leaves out (mass/energy workbook S52).'),
      ('RECWAT', 'AD_wastewater_discharge', 'Out', 'Treated water (Kubis recycled; model discharged)', ''),
      ('623', 'sludge', 'Out', 'Sludge to pellets', '')],
     [('Heat', 'Digester feed cooling', *HQ('ADCOOL'), 0., f"{M}: R601 has no heat utility (s50, {mF('s50'):,.0f} kg/h, enters at "
       f"{mT('s50'):.1f} C and leaves at {mT('s51'):.1f} C)",
       'To check: the model cools the digester feed without a utility.'),
      ('Heat', 'Biogas cooling', *HQ('QBIOGAS'), 0., f'{M}: no biogas cooler', ''),
      ('Power', 'Digester, centrifuges and pumps', WK('WCENT', 'WCENTPMP', 'WCENT1', 'WCENT2', 'WCENT3', 'WCENT4', 'WCENT5', 'WS611'),
       'Aspen WCENT + WCENTPMP + WCENT1-5 + WS611 (WCENTPMP, 255 kW, is not in Aspen WTOTAL)', m_area_power('A6'), f'{M} WWTC',
       "To check: the model keeps BioSTEAM's power for the full NREL wastewater system (not re-derived for digestion only).")],
     comp_pairs=[('BIOGAS', 'biogas'), ('RECWAT', 'AD_wastewater_discharge')])

# ---------------------------------------------------------------- A7 Steam and power
kb = {key: kcell(kec, 'Boilers+Turbines', ref, lref, lab, KECB) for key, ref, lref, lab in
      (('boiler', 'K6', 'J6', 'S2'), ('boil2', 'F6', 'D6', 'S2'))}
assert kec['Boilers+Turbines']['F3'].value == 'Boil2' and abs(kb['boil2'][0] - HQ('STR30')[0]) < 10.
kt = {key: kcell(kms, 'Turbine Table', ref, lref, lab) for key, ref, lref, lab in
      (('ch4', 'J3', 'H3', 'Scenario 2'), ('net', 'L3', 'H3', 'Scenario 2'), ('tex', 'E30', 'C30', 'Exhaust Temperature'),
       )}
B23_KW = (AS['EXGAS3']['H'] - AS['STR66']['H']) * -MMKCAL_KW          # exhaust side of B23
B23_COLD_KW = (AS['STR47']['H'] - AS['CNDST']['H']) * MMKCAL_KW      # condensate side of B23
assert abs(B23_KW - B23_COLD_KW) < 0.01 * B23_KW, (B23_KW, B23_COLD_KW)
assert set(AS['CNDST']['comp']) and abs(AS['CNDST']['comp']['H2O'] - AS['CNDST']['F']) < 1e-6
K_EXH_STEAM = AS['STR47']['F'] * AS['STR47']['VF']
# Kubis Aspen work streams of the turbine: WGEN = expander fluid work; STR44 = generator output (98.5%, Turbine Table!E39);
# STR52 = generator loss (1.5%); WREQ = compressor fluid work / mechanical efficiency 0.99 (Turbine Table!E18); WNET = STR44 + WREQ
assert abs(WK('STR44', 'WREQ') - WK('WNET')) < 0.01 and abs(WK('STR44', 'STR52') - WK('WGEN')) < 0.01
_b25_in = [n for n in AS if AS[n]['snk'] == 'B25']
_b25_out = [n for n in AS if AS[n]['src'] == 'B25']
assert abs((sum(AS[n]['H'] for n in _b25_out) - sum(AS[n]['H'] for n in _b25_in)) * MMKCAL_KW - WK('WGEN')) < 0.01
assert abs(WK('STR52') / WK('WGEN') - (1 - TT['E39'].value / 100)) < 1e-6 and TT['E18'].value == 99
K_MECH, K_GEN = TT['E18'].value / 100, TT['E39'].value / 100
M_DRV = DR['BiogasTurbine_AirComp']['Driver efficiency']
assert abs(M_DRV - DR['BiogasTurbine_FuelComp']['Driver efficiency']) < 1e-12
m_comp_kubis_basis = power('BiogasTurbine_AirComp', 'BiogasTurbine_FuelComp') * M_DRV / K_MECH   # model fluid work / 0.99
k_net_model_basis = K_GEN * (-WK('WGEN') - WK('WREQ'))   # 0.985 x (expander fluid work - compressor fluid work/0.99)
m_comp_kW = power('BiogasTurbine_AirComp', 'BiogasTurbine_FuelComp')
area('A7', 'Area 7: Steam and power (boiler, gas turbine, heat recovery)', [(144, 144), (152, 152), (157, 157)],
     [('Kubis', f"Biogas splitter B12 sends {AS['STR5']['F'] / AS['BIOGAS']['F']:.0%} of the biogas (STR5) with combustion air (AIR) and the "
                'filter-press air (123C) to the gas boiler GASBOIL (fan CMBFAN); BOIL3 raises steam from the hot boiler exhaust; BOIL1 '
                'reheats the dryer vapor loop and makes process steam; B13 superheats the dryer steam. The other '
                f"{AS['SURPLUS']['F'] / AS['BIOGAS']['F']:.0%} (SURPLUS, {AS['SURPLUS']['comp']['CH4']:,.0f} kg/h CH4) goes to the gas "
                f"turbine: air AIRA through B3/B15 (pass-through), compression and mixing with the fuel in B24 ({AS['STR63']['T']:.0f} C, "
                f"{AS['STR63']['P']:.1f} atm), combustor TURB ({AS['STR36']['T']:,.0f} C), expander B25 ({AS['STR40']['T']:.0f} C exhaust; "
                "B55 passes it on unchanged), "
                f"then the exhaust heat-recovery exchanger B23 heats the condensate CNDST into a {AS['STR47']['VF']:.0%} vapor stream "
                f"STR47 that goes to BOIL3; exhaust EXGAS3 leaves at {AS['EXGAS3']['T']:.0f} C."),
      ('Model', f"Biogas splitter BiogasSplit sends {mF('BiogasSplit_to_boiler') / mF('s67'):.0%} to the gas-fired steam-only boiler BT "
                f"(plus {mF('natural_gas'):,.0f} kg/h natural gas). The {mF('BiogasSplit_to_turbine') / mF('s67'):.0%} turbine split is left "
                'unconnected; the turbine package (air compressor, fuel compressor, combustor, expander) burns a separate fuel feed '
                f"T6_BiogasTurbine_cleaned_fuel ({mF('T6_BiogasTurbine_cleaned_fuel'):,.0f} kg/h). T6_TurbineExhaustHRX raises steam "
                'from the turbine exhaust for the beer stripper (Area 4).'),
      ('Difference', 'Kubis returns the exhaust-heat steam to his boiler steam system (BOIL3); the model sends it straight to the stripper '
                     'reboiler. The model boiler has no air inlet (BioSTEAM convention) and buys natural gas; Kubis S2 buys none.')],
     [('BIOGAS', 's67', 'In', 'Biogas', ''),
      ('AIR', None, 'In', 'Boiler combustion air (Kubis)', 'The model boiler has no air stream.'),
      ('AIRA', 'BiogasTurbine_combustion_air', 'In', 'Turbine combustion air', ''),
      ('123C', None, 'In', 'Filter-press exhaust air to the boiler (Kubis)', ''),
      ('STR2', None, 'In', 'Dryer vapor returned for reheating (Kubis)', ''),
      ('STEAM', None, 'In', 'Process steam (Kubis tear stream; see Read me)', ''),
      (None, 'T6_BiogasTurbine_cleaned_fuel', 'In', 'Turbine fuel feed (model; separate feed, not connected to the turbine split)', ''),
      (None, 'T6_recovered_condensate', 'In', 'Condensate to the exhaust heat recovery (model)', ''),
      (None, 'makeup_water', 'In', 'Boiler make-up water (model)', ''),
      (None, 'natural_gas', 'In', 'Natural gas to the boiler (model)', 'Kubis S2 buys none.'),
      (None, 'boiler_chemicals', 'In', 'Boiler chemicals (model)', ''),
      ('EXGAS2', 'emissions', 'Out', 'Boiler exhaust', 'Kubis includes the combustion air; the model boiler has none (not comparable).'),
      ('EXGAS3', 'BiogasTurbine_exhaust_cooled', 'Out', 'Turbine exhaust after heat recovery', 'The model turbine burns more fuel (Area 7 energy rows).'),
      ('STR24', None, 'Out', 'Superheated dryer steam (Kubis)', ''),
      ('STR1', None, 'Out', 'Condensate to the slurry (Kubis)', ''),
      ('STR28', None, 'Out', 'Process steam (Kubis tear stream)', ''),
      (None, 'BiogasSplit_to_turbine', 'Out', 'Turbine biogas split (model; left unconnected)', ''),
      (None, 'T6_recovered_steam', 'Out', 'Exhaust steam to the stripper (model)', ''),
      (None, 'blowdown', 'Out', 'Boiler blowdown (model)', ''),
      (None, 'ash', 'Out', 'Boiler ash (model)', '')],
     [('Heat', 'Boiler steam duty (Kubis S2 workbook)', kb['boiler'][0], kb['boiler'][1], DR['BT']['Boiler steam duty (cost basis)'],
       f"{M} BT design result 'Boiler steam duty'",
       f"Model users: stripper {duty('T6_LiveStripper', 'low_pressure_steam', +1):,.0f} + rectifier "
       f"{duty('T6_LiveRectification', 'low_pressure_steam', +1):,.0f} + molecular sieve {duty('U401', 'low_pressure_steam', +1):,.0f} kW "
       '(sieve: to check, Area 4). Kubis\'s boiler also heats the pellet-dryer steam loop (Area 5).'),
      ('Heat', 'Boiler steam duty without the dryer superheat (Boil1 + Boil3)', kb['boiler'][0] - kb['boil2'][0],
       f"{kb['boiler'][1]} - {kb['boil2'][1]} (Boil2 = dryer superheat, matches Aspen STR30 {HQ('STR30')[0]:,.0f} kW)",
       DR['BT']['Boiler steam duty (cost basis)'], f"{M} BT design result 'Boiler steam duty'",
       f"Basis to check: Kubis Boil1/Boil3 scope is not stated in the workbook (BOIL3 also receives the turbine-exhaust steam STR47); "
       f"the model BT duty excludes the {DR['T6_TurbineExhaustHRX']['Recovered heat']:,.0f} kW of turbine-exhaust heat that serves the "
       'stripper. Model values are utility side.'),
      ('Mass', 'Biogas to the turbine (kg/h)', AS['SURPLUS']['F'], 'Aspen SURPLUS', mF('T6_BiogasTurbine_cleaned_fuel'),
       f'{M} T6_BiogasTurbine_cleaned_fuel', f"Kubis SURPLUS is wet biogas ({AS['SURPLUS']['comp']['H2O']:,.0f} kg/h water); the model "
                                             f"fuel carries {mc('T6_BiogasTurbine_cleaned_fuel', 'Water'):,.0f} kg/h water. Split fraction Kubis {AS['SURPLUS']['F'] / AS['BIOGAS']['F']:.1%} (Mastersheet!E51), model "
                                             f"{mF('BiogasSplit_to_turbine') / mF('s67'):.1%} of a {mF('s67') / AS['BIOGAS']['F'] - 1:+.0%} larger biogas stream; the model "
                                             'turbine burns its separate fuel feed, not the split.'),
      ('Mass', 'CH4 to the turbine (kg/h)', AS['SURPLUS']['comp']['CH4'], f"Aspen SURPLUS CH4 (Turbine Table!J3: {kt['ch4'][0]:,.1f})",
       mc('T6_BiogasTurbine_cleaned_fuel', 'CH4'), f'{M} T6_BiogasTurbine_cleaned_fuel CH4',
       f"Two factors: the model digester makes {mc('s67', 'CH4') / AS['BIOGAS']['comp']['CH4'] - 1:+.1%} more CH4 (Area 6), and its "
       f"separate turbine fuel feed carries {mc('T6_BiogasTurbine_cleaned_fuel', 'CH4') / mc('s67', 'CH4'):.2%} of the digester CH4 "
       f"(Kubis {AS['SURPLUS']['comp']['CH4'] / AS['BIOGAS']['comp']['CH4']:.0%}; model split {mF('BiogasSplit_to_turbine') / mF('s67'):.0%}). "
       'Source of the fuel-feed fraction: to check.'),
      ('Mass', 'Turbine combustion air (kg/h)', AS['AIRA']['F'], 'Aspen AIRA', mF('BiogasTurbine_combustion_air'),
       f'{M} BiogasTurbine_combustion_air', ''),
      ('Power', 'Turbine compressors', WK('WREQ'), 'Aspen work stream WREQ (compressor)', m_comp_kW,
       f'{M} BiogasTurbine_AirComp + BiogasTurbine_FuelComp power',
       f"Bases differ: Kubis WREQ = compressor fluid work / {K_MECH} mechanical efficiency (Turbine Table!E18); the model reports fluid "
       f"work / driver efficiency {M_DRV:.6f} (= 0.99/0.985, greater than 1). On Kubis's basis the model is {m_comp_kubis_basis:,.0f} kW "
       f"({m_comp_kubis_basis / WK('WREQ') - 1:+.1%}). The model compresses the fuel separately; Kubis compresses air and fuel in B24."),
      ('Temp', 'Turbine inlet temperature (C)', AS['STR36']['T'], f"Aspen STR36 (Turbine Table!E26: {kms['Turbine Table']['E26'].value})",
       mT('BiogasTurbine_flue_gas'), f'{M} BiogasTurbine_flue_gas',
       f"Fuel per kg of air: Kubis {AS['SURPLUS']['F'] / AS['AIRA']['F']:.3f}, model "
       f"{mF('T6_BiogasTurbine_cleaned_fuel') / mF('BiogasTurbine_combustion_air'):.3f}."),
      ('Temp', 'Turbine exhaust temperature (C)', AS['STR40']['T'], f"Aspen STR40 ({kt['tex'][1]}: {kt['tex'][0]})",
       mT('BiogasTurbine_exhaust'), f'{M} BiogasTurbine_exhaust', ''),
      ('Power', 'Turbine net electric power', -WK('WNET'), f"Aspen WNET (sign flipped) = STR44 + WREQ (Turbine Table!L3: {-kt['net'][0]:,.1f})",
       DR['BiogasTurbine_Expander']['Package net electric power'], f"{M} BiogasTurbine_Expander 'Package net electric power'",
       f"Model burns {mc('T6_BiogasTurbine_cleaned_fuel', 'CH4') / AS['SURPLUS']['comp']['CH4'] - 1:.0%} more CH4. Conventions differ: "
       f"Kubis WNET = {K_GEN} x expander work - compressor work/{K_MECH}; the model applies {K_GEN} to (expander - compressor/{K_MECH}). On "
       f"the model's convention Kubis would be {k_net_model_basis:,.0f} kW (model {DR['BiogasTurbine_Expander']['Package net electric power'] / k_net_model_basis - 1:+.1%}). "
       f"STR52 ({WK('STR52'):,.0f} kW) is the generator loss ({1 - K_GEN:.1%} of WGEN)."),
      ('Heat', 'Turbine exhaust heat recovered (B23 / T6_TurbineExhaustHRX)', B23_KW,
       f"Aspen enthalpy flow STR66 - EXGAS3 ({AS['STR66']['T']:.0f} -> {AS['EXGAS3']['T']:.0f} C)",
       DR['T6_TurbineExhaustHRX']['Recovered heat'], f"{M} T6_TurbineExhaustHRX 'Recovered heat'",
       f"Model exhaust is hotter ({mT('BiogasTurbine_exhaust'):.0f} vs {AS['STR66']['T']:.0f} C) and larger "
       f"({mF('BiogasTurbine_exhaust'):,.0f} vs {AS['STR66']['F']:,.0f} kg/h), and both leave at about 158 C."),
      ('Mass', 'Steam raised from the turbine exhaust (kg/h)', K_EXH_STEAM, f"Aspen STR47 x mass vapor fraction {AS['STR47']['VF']:.3f}",
       DR['T6_TurbineExhaustHRX']['Steam'], f"{M} T6_TurbineExhaustHRX 'Steam'",
       f"Kubis heats {AS['CNDST']['F']:,.0f} kg/h of condensate to a {AS['STR47']['VF']:.0%}-vapor mixture; the model heats "
       f"{mF('T6_recovered_condensate'):,.0f} kg/h."),
      ('Temp', 'Exhaust temperature after heat recovery (C)', AS['EXGAS3']['T'], 'Aspen EXGAS3', mT('BiogasTurbine_exhaust_cooled'),
       f'{M} BiogasTurbine_exhaust_cooled', ''),
      ('Power', 'Boiler combustion-air fan', WK('WCMBFAN'), 'Aspen work stream WCMBFAN', None, 'no counterpart',
       'The model boiler has no air stream or fan.')],
     comp_pairs=[('BIOGAS', 'biogas')])

# ---------------------------------------------------------------- A8 Cooling, water and air
rec_drop = AS['RECWAT']['F'] - AS['RECYCLE']['F']
M_FRESH = mF('water_for_solids_loading') + mF('makeup_process_water')
# every process-water user (scrubber, pasteurization steam water, fire water, CIP, cooling-tower and boiler make-up, filter wash) is
# supplied from the PWC, whose output s71 = make-up + recycled water: so the plant's fresh water is solids-loading water + PWC make-up
assert abs(mF('s71') - mF('makeup_process_water') - mc('s68', 'Water')) < 1.
assert abs(mF('makeup_RO_water') - mF('cooling_tower_makeup_water') - mF('makeup_water')) < 1e-6
area('A8', 'Area 8: Cooling water, process water and air', [(163, 171)],
     [('Kubis', f"Water header MWATER: recycled water RECYCLE ({AS['RECYCLE']['F']:,.0f} kg/h; the tear copy of RECWAT carries only its "
                f"water, so {rec_drop:,.0f} kg/h of dissolved matter is dropped) + make-up MAKEUP ({AS['MAKEUP']['F']:,.0f} kg/h) -> "
                'SWATER distributes W1 (slurry), W2 (scrubber), W4 (cooling-tower make-up), W5 (pasteurization steam). Cooling tower '
                'loop COOL/CTOWER with evaporation EVAP and bleed CTBLEED.'),
      ('Model', 'Process-water center PWC (make-up, RO water and the recycled rectifier bottoms s68 -> process water; the organics '
                'in s68 are dropped), cooling tower CT, plant air ADP, clean-in-place CIP, chilled-water package CWP (no duty).'),
      ('Difference', 'Kubis recycles the digester effluent through this header; the model recycles only the rectifier bottoms and '
                     'buys fresh slurry water directly (Area 2).'),
      ('Plant fresh water', f"Kubis MAKEUP {AS['MAKEUP']['F']:,.0f} kg/h is all the fresh water the plant buys. Model: slurry water "
                            f"{mF('water_for_solids_loading'):,.0f} + PWC make-up {mF('makeup_process_water'):,.0f} = {M_FRESH:,.0f} kg/h "
                            f"({M_FRESH / AS['MAKEUP']['F']:.1f}x Kubis). The PWC make-up already covers the scrubber, cooling-tower and boiler "
                            f"make-up (PWC output s71 = make-up + recycled water). RO water {mF('makeup_RO_water'):,.0f} kg/h equals the "
                            'cooling-tower + boiler make-up again (BioSTEAM 2.44.3 double count, run-record splice_accounting WARN).')],
     [('MAKEUP', 'makeup_process_water', 'In', 'Fresh make-up water',
       'Scopes differ, not comparable: Kubis MAKEUP is all his fresh water; the model buys its slurry water outside the PWC (Area 2). '
       'See "Plant fresh water" above.'),
      ('RECYCLE', 's68', 'In', 'Recycled water', 'Kubis: digester effluent + rectifier bottoms; model: rectifier bottoms only.'),
      ('WATER4', 'cooling_tower_makeup_water', 'In', 'Cooling-tower make-up', ''),
      ('CTAIR', None, 'In', 'Cooling-tower air (Kubis)', ''),
      (None, 'makeup_RO_water', 'In', 'RO water (model; equals cooling-tower + boiler make-up, a double count)', ''),
      (None, 'plant_air', 'In', 'Plant air (model)', ''),
      (None, 'CIP', 'In', 'Clean-in-place (model)', ''),
      (None, 'cooling_tower_chemicals', 'In', 'Cooling-tower chemicals (model)', ''),
      ('EVAP', 'cooling_tower_evaporation', 'Out', 'Cooling-tower evaporation (Kubis value includes the air)', ''),
      ('CTBLEED', 'cooling_tower_blowdown', 'Out', 'Cooling-tower blowdown', ''),
      ('W1', None, 'Out', 'Water to the slurry (Kubis)', 'The model buys slurry water directly in Area 2.'),
      ('W2', None, 'Out', 'Water to the scrubber (Kubis)', 'The model buys scrubber water directly in Area 4.'),
      ('W4', None, 'Out', 'Cooling-tower make-up (Kubis)', ''),
      ('W5', None, 'Out', 'Water to the pasteurization steam (Kubis)', ''),
      (None, 's70', 'Out', 'RO water to users (model)', ''),
      (None, 's71', 'Out', 'Process water to users (model)', ''),
      (None, 's64', 'Out', 'Plant air (model)', ''),
      (None, 's63', 'Out', 'Clean-in-place (model)', '')],
     [('Heat', 'Total cooling-water duty (Aspen)', *HQ('QCOOL'), duty('CT', 'cooling_water', +1), f'{M} CT',
       'Kubis QCOOL = QCBP + QMS1 + QPROD + QH11 + QDGAS + STR20 + QBIOGAS + STR80 + STR53 (STR80 and STR53: blocks not identified '
       'in the export); it excludes ADCOOL. The model has no digester cooling either (Area 6).'),
      ('Mass', 'Cooling-water circulation (kg/h)', AS['COOL']['F'], 'Aspen COOL', DR['CT']['Flow rate'] * 18.015, f'{M} CT Flow rate x 18.015', ''),
      ('Power', 'Cooling tower pumps and fans', WK('WCOOL1', 'WCOOL2', 'WCOOL3'), 'Aspen WCOOL1-3', power('CT'), f'{M} CT', ''),
      ('Power', 'Water pumps', WK('WPWATER', 'WFRESH', 'WCNDST'), 'Aspen WPWATER + WFRESH + WCNDST', power('PWC', 'CIP', 'CWP'),
       f'{M} PWC + CIP + CWP', 'Not explained yet (see Read me, Power basis).'),
      ('Power', 'Plant air compressor', None, 'not in the Aspen work streams (Kubis has plant-air equipment, CAPEX!A164)', power('ADP'),
       f'{M} ADP', '')])

# ---------------------------------------------------------------- A9 Storage
area('A9', 'Area 9: Storage', [(176, 186)],
     [('Kubis', 'Not simulated in Aspen; equipment from CAPEX rows 176-186, power WSTOR.'),
      ('Model', 'Ethanol product tanks T701/T703 and pump P701; denaturant tank T702/P702 (empty); CSL and urea storage; fire-water tank.')],
     [('ETHANOL', 's40', 'In', 'Ethanol to storage', ''),
      ('CSL1', 'CSL', 'In', 'CSL purchased (Kubis: CSL1 water + lactic acid part)', 'Compare the model with CSL1 + CSL2 (next row).'),
      ('CSL2', None, 'In', 'CSL purchased (Kubis: CSL2 protein part)', ''),
      ('UREA', 'Urea_purchased', 'In', 'Urea purchased', ''),
      (None, 'fire_water', 'In', 'Fire water (model)', ''),
      (None, 'ethanol_product', 'Out', 'Ethanol product (model)', ''),
      (None, 'etj_feed', 'Out', 'Water split off the product (model)', ''),
      (None, 's19', 'Out', 'CSL to fermentation (model)', ''),
      (None, 'Urea', 'Out', 'Urea to fermentation (model)', ''),
      (None, 's65', 'Out', 'Fire water (model)', '')],
     [('Power', 'Storage pumps', WK('WSTOR'), 'Aspen work stream WSTOR', m_area_power('A9'), f'{M} T701, P701, CSL/urea storage, FWT', '')])

assert abs(sum(HEAT[n][0] for n in ('QCBP', 'QMS1', 'QPROD', 'QH11', 'QDGAS', 'STR20', 'QBIOGAS', 'STR80', 'STR53')) - HEAT['QCOOL'][0]) < 1e-3
# ---- every Kubis Aspen work stream is placed in exactly one area row (plus WTOTAL)
used_work = {'WFEED', 'MVR', 'WPAST', 'WCOTREAT', 'WCBP', 'WBEER1', 'WBEER2', 'WSTILL', 'WMOLSV', 'WFP1', 'WFP2', 'WFPCNVY', 'WFPSCREW',
             'WFILT1', 'WFILT2', 'WFILT3', 'WPELLLET', 'WCENT', 'WCENTPMP', 'WCENT1', 'WCENT2', 'WCENT3', 'WCENT4', 'WCENT5', 'WS611',
             'WCMBFAN', 'WCOOL1', 'WCOOL2', 'WCOOL3', 'WPWATER', 'WFRESH', 'WCNDST', 'WSTOR'}
turbine_work = {'STR44', 'STR52', 'WGEN', 'WNET', 'WREQ'}   # gas turbine (A7); not part of WTOTAL
assert used_work | turbine_work | {'WTOTAL'} == set(WORK), set(WORK) - used_work - turbine_work - {'WTOTAL'}
# Aspen's WTOTAL omits WCENTPMP (the sum of the other 32 work streams equals WTOTAL); it is still counted in Area 6
assert abs(sum(WORK[n][0] for n in used_work - {'WCENTPMP'}) - WORK['WTOTAL'][0]) < 0.01, (sum(WORK[n][0] for n in used_work), WORK['WTOTAL'][0])
assert abs(sum(m_area_power(a) for a in MAREA) - d['system_electricity']['sum_unit_power_consumption_kW']) < 1e-6

# ---- every crossing stream appears in its area's pair list (model and Kubis), and only crossing streams appear
for A_ in AREAS:
    code = A_['code']
    kin, kout = k_cross(code) if code in KAREA else ([], [])
    min_, mout = m_cross(code)
    kp = {(k, role) for k, m, role, *_ in A_['pairs'] if k}
    mp = {(m, role) for k, m, role, *_ in A_['pairs'] if m}
    if code not in ('A1', 'A9'):
        assert kp == {(n, 'In') for n in kin} | {(n, 'Out') for n in kout}, (code, kp ^ ({(n, 'In') for n in kin} | {(n, 'Out') for n in kout}))
    assert mp == {(s['ID'], 'In') for s in min_} | {(s['ID'], 'Out') for s in mout}, \
        (code, mp ^ ({(s['ID'], 'In') for s in min_} | {(s['ID'], 'Out') for s in mout}))


MCLOSE, KCLOSE = {}, {}
for A_ in AREAS:
    _mi, _mo = m_cross(A_['code'])
    MCLOSE[A_['code']] = sum(x['F_mass_kg_per_hr'] for x in _mo) - sum(x['F_mass_kg_per_hr'] for x in _mi)
    if A_['code'] in KAREA:
        _ki, _ko = k_cross(A_['code'])
        KCLOSE[A_['code']] = sum(AS[n]['F'] for n in _ko) - sum(AS[n]['F'] for n in _ki)
assert abs(KCLOSE['A7']) < 0.5, KCLOSE['A7']
_fl2 = [n for n in AS if AS[n]['snk'] == 'FL2'], [n for n in AS if AS[n]['src'] == 'FL2']
assert abs(sum(AS[n]['F'] for n in _fl2[1]) - sum(AS[n]['F'] for n in _fl2[0]) - KCLOSE['A4']) < 0.5
_ct = [n for n in AS if AS[n]['snk'] == 'CTOWER'], [n for n in AS if AS[n]['src'] == 'CTOWER']
assert abs(sum(AS[n]['F'] for n in _ct[1]) - sum(AS[n]['F'] for n in _ct[0]) - KCLOSE['A8']) < 0.5

# ================================================================ MESP: replica of Kubis's S2 DCFROR and the BioSTEAM convention
R_, TAX, LOAN_R, LOAN_N, EQUITY = 0.10, 0.21, 0.08, 10, 0.40
SPEND = [0.08, 0.60, 0.32]
MACRS7 = [0.1429, 0.2449, 0.1749, 0.1249, 0.0893, 0.0892, 0.0893, 0.0446]
NYR = 30
START_T, START_PROD, START_VAR = 0.25, 0.5, 0.75
ti = d['tea']['inputs']
assert (ti['IRR'], ti['income_tax'], ti['finance_interest'], ti['finance_years'], ti['finance_fraction'], ti['construction_schedule'],
        ti['depreciation'], ti['startup_months'], ti['startup_salesfrac'], ti['startup_VOCfrac'], ti['WC_over_FCI']) == \
    (R_, TAX, LOAN_R, LOAN_N, 1 - EQUITY, SPEND, 'MACRS7', 3.0, START_PROD, START_VAR, 0.05)


def npv(price, x, m):
    FCI, WC = x['FCI'], 0.05 * x['FCI']
    P = (1 - EQUITY) * FCI
    A = P * LOAN_R / (1 - (1 + LOAN_R) ** -LOAN_N)
    total_int = A * LOAN_N - P
    dep_base = x['DC'] if m['dep_on_DC'] else FCI
    pv = 0.
    for yr, f in zip((-2, -1, 0), SPEND):
        out = EQUITY * FCI * f + (total_int * f if m['constr_interest'] == 'kubis_total' else LOAN_R * P * f)
        if yr == -2:
            out += x['land']
        if yr == 0:
            out += WC
        pv -= out * (1 + R_) ** -yr
    principal, loss = P, 0.
    first_frac = (1 - START_T) + START_T * START_PROD
    var_frac = (1 - START_T) + START_T * START_VAR
    for k in range(1, NYR + 1):
        sales = (x['gal'] * price + x['byp']) * (first_frac if k == 1 else 1.)
        if k == 1:
            feed = x['feed'] * (var_frac if m['startup_feed_as_var'] else first_frac)
            other = x['other_var'] * var_frac
        else:
            feed, other = x['feed'], x['other_var']
        cost = feed + other + x['FOC']
        pay = A if k <= LOAN_N else 0.
        interest = LOAN_R * principal if k <= LOAN_N else 0.
        principal = principal - pay + interest if k <= LOAN_N else 0.
        dep = dep_base * MACRS7[k - 1] if k <= len(MACRS7) else 0.
        net = sales - cost - dep - (interest if m['tax_deducts'] == 'interest' else pay)
        taxable = net + loss
        loss = taxable if taxable < 0 else 0.
        tax = TAX * taxable if taxable > 0 else 0.
        cash = sales - cost - tax - pay
        if k == NYR:
            cash += WC + x['land']   # Kubis DCFROI S2 recovers land in year 30 ('DCFROI S2'!AI53 = -C53)
        pv += cash * (1 + R_) ** -k
    return pv


def solve(x, m):
    return brentq(lambda p: npv(p, x, m), 0., 10., xtol=1e-10)


KUBIS_M = dict(constr_interest='kubis_total', tax_deducts='interest', dep_on_DC=False, startup_feed_as_var=False)
BST_M = dict(constr_interest='bst_draw', tax_deducts='loan_payment', dep_on_DC=True, startup_feed_as_var=True)
D2 = 'DCFROI S2'
KIN = {key: kcell(kec, D2, ref, lref, lab, KECB) for key, ref, lref, lab in (
    ('FCI', 'B4', 'A4', 'Fixed Capital'), ('land', 'E6', None, None), ('other_var', 'B7', 'A7', 'other variable'),
    ('FOC', 'B8', 'A8', 'Fixed OpEx'), ('gal_MM', 'B44', None, None), ('mesp', 'B46', None, None))}
KIN['feed'] = kcell(kec, D2, 'G62', None, None, KECB)
KIN['byp'] = kcell(kec, D2, 'G59', None, None, KECB)
assert abs(KIN['feed'][0] - kec['OPEX']['I34'].value) < 1e-6 and abs(KIN['byp'][0] - kec['Revenues']['E30'].value) < 1e-6
assert abs(KIN['land'][0] - kec['TCI']['F45'].value) < 1e-6
assert abs(KIN['FCI'][0] - kec['TCI']['F42'].value) < 1e-6 and abs(KIN['gal_MM'][0] - kec['Revenues']['D21'].value) < 1e-9
KUBIS_X = dict(FCI=KIN['FCI'][0], DC=KIN['FCI'][0], land=KIN['land'][0], feed=KIN['feed'][0], other_var=KIN['other_var'][0],
               FOC=KIN['FOC'][0], byp=KIN['byp'][0], gal=KIN['gal_MM'][0] * 1e6)
DENS = d['kpis']['MESP_USD_per_gal'] / MS_['ethanol_product']['price_USD_per_kg']
assert abs(DENS - 2.98668849) < 1e-6
m_feed = MS_['corn_stover']['annual_cost_or_sales_MM_USD'] * 1e6
MODEL_X = dict(FCI=RES['FCI'], DC=RES['TDC'], land=0., feed=m_feed, other_var=RES['VOC'] - m_feed, FOC=RES['FOC'],
               byp=MS_['PLT_pellet_bagged']['annual_cost_or_sales_MM_USD'] * 1e6, gal=mF('ethanol_product') * HOURS / DENS)
k_rep = solve(KUBIS_X, KUBIS_M)
m_rep = solve(MODEL_X, BST_M)
assert abs(k_rep - KIN['mesp'][0]) < 1e-5, (k_rep, KIN['mesp'][0])
assert abs(m_rep - d['kpis']['MESP_USD_per_gal']) < 5e-4, (m_rep, d['kpis']['MESP_USD_per_gal'])
BRIDGE = []
x, m = dict(KUBIS_X), dict(KUBIS_M)
prev = k_rep
for label, key, why in (
        ('Ethanol output', 'gal', f"Area 4: ethanol gal/yr {MODEL_X['gal'] / KUBIS_X['gal'] - 1:+.1%}."),
        ('Pellet revenue', 'byp', f"Area 5: pellet revenue {MODEL_X['byp'] / KUBIS_X['byp'] - 1:+.1%} (less unconverted fibre "
                                  'reaches the press cake; 5% of dryer solids lost to the exhaust air, pellet_train.py _DRYER_SPLIT).'),
        ('Feedstock cost', 'feed', f"Area 1: feed cost {MODEL_X['feed'] / KUBIS_X['feed'] - 1:+.2%} (feed rate {mF('corn_stover') / AS['FEED']['F'] - 1:+.2%}; the "
                                  'rest is small differences in unit price and hours).'),
        ('Other variable operating cost', 'other_var', 'See the by-item table: electricity, natural gas, water, CSL, urea.'),
        ('Fixed operating cost', 'FOC', f"FOC {MODEL_X['FOC'] / KUBIS_X['FOC'] - 1:+.1%}; the itemized FOC comparison is in the refreshed "
                                        'comparison workbook (Results sheet).'),
        ('Fixed capital (and working capital)', 'FCI', 'See installed capital by area.'),
        ('Land', 'land', 'The model TCI has no land; Kubis TCI!F45 includes USD 1,848,000.')):
    x[key] = MODEL_X[key]
    if key == 'FCI':
        x['DC'] = MODEL_X['FCI']
    v = solve(x, m)
    BRIDGE.append(('Input', label, v, v - prev, why))
    prev = v
x['DC'] = MODEL_X['DC']
for label, key, val, why in (
        ('Construction interest', 'constr_interest', 'bst_draw',
         "Kubis's DCFROI S2 adds the whole life-of-loan interest at construction (B19) and also charges the loan payments in years "
         '1-10, so interest is counted twice; BioSTEAM charges 8% on each year\'s loan draw.'),
        ('Tax deduction', 'tax_deducts', 'loan_payment', 'BioSTEAM deducts the full loan payment (interest and principal) from taxable '
                                                         'income (_tea.py:208); Kubis deducts interest only.'),
        ('Depreciation base', 'dep_on_DC', True, 'BioSTEAM depreciates the depreciable capital (TDC); Kubis depreciates FCI.'),
        ('Start-up year', 'startup_feed_as_var', True, 'BioSTEAM treats feedstock as variable cost in the start-up year (75%).')):
    m[key] = val
    v = solve(x, m)
    BRIDGE.append(('Method', label, v, v - prev, why))
    prev = v
assert abs(prev - m_rep) < 1e-9
ALONE = []
for label, key, val in (('Construction interest only', 'constr_interest', 'bst_draw'), ('Tax deduction only', 'tax_deducts', 'loan_payment')):
    mm = dict(KUBIS_M)
    mm[key] = val
    ALONE.append((label, solve(KUBIS_X, mm)))

# ---- other variable operating cost by item
OP = kec['OPEX']
K_ITEMS = [('CSL', OP['I35'].value, 'OPEX!I35'), ('Urea', OP['I36'].value, 'OPEX!I36'), ('Make-up water', OP['I39'].value, 'OPEX!I39 (S2)'),
           ('Cooling-tower chemicals', OP['I51'].value, 'OPEX!I51 (S2)'), ('Electricity (net import)', OP['G60'].value, 'OPEX!G60 (S2)'),
           ('Natural gas', 0., 'none in S2'), ('Boiler chemicals', 0., 'no line')]
assert (OP['C39'].value, OP['C51'].value, OP['C60'].value, OP['A35'].value, OP['A36'].value) == ('S2', 'S2', 'S2', 'Corn steep liquor', 'Urea')
assert abs(sum(v for _, v, _ in K_ITEMS) - KIN['other_var'][0]) < 10., (sum(v for _, v, _ in K_ITEMS), KIN['other_var'][0])
PR = d['stream_utility_prices_USD_per_kg']
m_water = (MS_['water_for_solids_loading']['annual_cost_or_sales_MM_USD'] + MS_['makeup_water']['annual_cost_or_sales_MM_USD']) * 1e6 \
    + mF('makeup_process_water') * PR['Process water'] * HOURS + mF('makeup_RO_water') * PR['Reverse osmosis water'] * HOURS
M_ITEMS = [('CSL', MS_['CSL']['annual_cost_or_sales_MM_USD'] * 1e6, f'{M} CSL'),
           ('Urea', MS_['Urea_purchased']['annual_cost_or_sales_MM_USD'] * 1e6, f'{M} Urea_purchased'),
           ('Make-up water', m_water, f'{M} solids-loading water + boiler make-up + PWC process and RO water'),
           ('Cooling-tower chemicals', MS_['cooling_tower_chemicals']['annual_cost_or_sales_MM_USD'] * 1e6, f'{M} cooling_tower_chemicals'),
           ('Electricity (net import)', d['system_electricity']['net_consumption_kWh_per_yr'] * d['settings']['electricity_price_USD_per_kWh'],
            f'{M} net kWh x {d["settings"]["electricity_price_USD_per_kWh"]}'),
           ('Natural gas', (mF('natural_gas') + mF('PLT_dryer_natural_gas')) * PR['Natural gas'] * HOURS,
            f'{M} (natural_gas + PLT_dryer_natural_gas) x {PR["Natural gas"]} x 8410'),
           ('Boiler chemicals', MS_['boiler_chemicals']['annual_cost_or_sales_MM_USD'] * 1e6, f'{M} boiler_chemicals')]
m_items_sum = sum(v for _, v, _ in M_ITEMS)
m_items_resid = MODEL_X['other_var'] - m_items_sum

# ---- installed capital by Kubis TCI area (S2 = column F)
TCI = kec['TCI']
assert 'Scenario 2' in TCI['F9'].value
CAP_GROUPS = [('Biological conversion (incl. pasteurization)', 11,
               ('R337', 'T302', 'P401', 'PastTank1', 'PastTank2', 'T6_LivePastFeedPump', 'T6_LivePastSteamHX', 'T6_LiveFeedwaterPreheater')),
              ('Product recovery (incl. scrubber and pressure filter)', 12,
               ('T6_LiveStripper', 'T6_LiveRectification', 'H401', 'H402', 'H403', 'U401', 'P402', 'P403', 'T6_LiveSteamRec_Compressor',
                'T6_LiveCleanSteamFeedPump', 'D401', 'S401')),
              ('Pellet production', 14, ('D_PLT1', 'U_PLT1', 'U_PLT2', 'U_PLT3', 'U_PLT4', 'U_PLT5', 'U_PLT6')),
              ('Boiler', 15, ('BT',)), ('Turbine', 16, ('BiogasTurbine_Expander',)), ('Anaerobic digestion', 17, ('WWTC',)),
              ('Cooling, water, and air', 18, ('CT', 'PWC', 'ADP', 'CIP', 'CWP')),
              ('Storage', 19, ('CSL_storage', 'Urea_storage', 'T701', 'P701', 'T702', 'P702', 'T703', 'FWT'))]
HX = 334884.375   # turbine heat-recovery HX installed cost, booked inside BT in the model (ua_2019_ethanol_2026-11-09.log)
assert any("'Heat recovery HX' capital (Kubis CAPEX!A157) on BT: 334,884 USD installed" in line for line in log)
cap_rows = []
for lab, trow, ids in CAP_GROUPS:
    mv = sum(U[i]['installed_cost_USD'] for i in ids)
    if lab == 'Boiler':
        mv -= HX
    if lab == 'Turbine':
        mv += HX
    cap_rows.append((lab, TCI[f'F{trow}'].value, f"TCI!F{trow} ('{TCI[f'A{trow}'].value}')", mv, ', '.join(ids)))
assert abs(sum(r[3] for r in cap_rows) + U['U101']['installed_cost_USD'] - RES['installed_equipment_cost']) < 1e-3
assert abs(sum(r[1] for r in cap_rows) - TCI['F23'].value) < 1e-3

# ================================================================ write the workbook
wb = Workbook()
rm = wb.active
rm.title = 'Read me'


def header(ws, r, labels, widths=None):
    for i, lab in enumerate(labels, 1):
        c = ws.cell(r, i, lab)
        c.font = BOLD
        c.fill = KAY_FILL if lab.startswith('Kay') else HEAD_FILL
        c.alignment = WRAP
    if widths:
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[chr(64 + i)].width = w


def pct_formula(r, a, b):
    return f'=IF(AND(ISNUMBER({a}{r}),ISNUMBER({b}{r})),IF({a}{r}=0,"",({b}{r}-{a}{r})/{a}{r}),"")'


def status_formula(r, col):
    return f'=IF({col}{r}="","",IF(ABS({col}{r})<=0.01,"MATCH",IF(ABS({col}{r})<=0.1,"WITHIN 10%","GAP >10%")))'


capex = kec['CAPEX']


def write_area(A_):
    ws = wb.create_sheet({'A1': 'A1 Feedstock', 'A2': 'A2 Pretreatment (slurry)', 'A3': 'A3 Bioconversion',
                          'A4': 'A4 Product recovery', 'A5': 'A5 Pellets', 'A6': 'A6 Digestion',
                          'A7': 'A7 Steam and power', 'A8': 'A8 Cooling water air', 'A9': 'A9 Storage'}[A_['code']])
    widths = [10, 44, 24, 14, 14, 12, 13, 13, 13, 13, 11, 11, 60, 14, 26]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + i)].width = w
    ws['A1'] = A_['title']
    ws['A1'].font = Font(bold=True, size=13)
    r = 3
    ws.cell(r, 1, 'Unit structure').font = Font(bold=True, size=12)
    r += 1
    for who, text in A_['structure']:
        ws.cell(r, 1, who).font = BOLD
        ws.cell(r, 2, text).alignment = WRAP
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=13)
        ws.row_dimensions[r].height = max(30, 15 * (len(text) // 150 + 1))
        r += 1
    for note in A_['notes']:
        ws.cell(r, 1, 'Note').font = BOLD
        ws.cell(r, 2, note).alignment = WRAP
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=13)
        ws.row_dimensions[r].height = 30
        r += 1
    r += 1
    # ---- equipment
    ws.cell(r, 1, 'Equipment').font = Font(bold=True, size=12)
    r += 1
    header(ws, r, ['', 'Kubis equipment (TEA_Economics CAPEX sheet)', 'Kubis number / sizing stream (CAPEX col B / F)', '', '', 'Model unit',
                   'Model class'])
    ws.merge_cells(start_row=r, start_column=7, end_row=r, end_column=10)
    r += 1
    keq = []
    for a, b in A_['capex']:
        for rr in range(a, b + 1):
            name = capex[f'A{rr}'].value
            if name and str(name).strip():
                keq.append((str(name).strip(), capex[f'B{rr}'].value, capex[f'F{rr}'].value, rr))
    meq = [(u, U[u]['class']) for u in MAREA.get(A_['code'], '').split()]
    for k in range(max(len(keq), len(meq))):
        if k < len(keq):
            nm, num, strm, rr = keq[k]
            ws.cell(r, 2, f'{nm} (CAPEX!A{rr})')
            if isinstance(num, (int, float)):
                ws.cell(r, 3, f'{num:g}' + (f' / {strm}' if strm and not isinstance(strm, (int, float)) else ''))
            elif num:
                ws.cell(r, 3, str(num))
        if k < len(meq):
            ws.cell(r, 6, meq[k][0])
            ws.cell(r, 7, meq[k][1])
            ws.merge_cells(start_row=r, start_column=7, end_row=r, end_column=10)
        r += 1
    r += 1
    # ---- mass balance
    ws.cell(r, 1, 'Mass balance: every stream crossing the area boundary (kg/h)').font = Font(bold=True, size=12)
    r += 1
    header(ws, r, ['In/Out', 'Item', 'Kubis Aspen stream (from -> to)', 'Kubis total', 'Model total', 'Model stream',
                   'Kubis water', 'Model water', 'Kubis carbon', 'Model carbon', 'Δ total', 'Status', 'Why they differ',
                   'Kay verdict', 'Kay note'])
    r += 1
    sums = {('In', 'K'): [], ('In', 'M'): [], ('Out', 'K'): [], ('Out', 'M'): []}
    for role in ('In', 'Out'):
        for k, mm, rl, item, why in A_['pairs']:
            if rl != role:
                continue
            ws.cell(r, 1, role)
            ws.cell(r, 2, item).alignment = WRAP
            if k:
                s = AS[k]
                ws.cell(r, 3, f"{k} ({s['src']} -> {s['snk']}), {s['T'] if s['T'] is None else round(s['T'], 1)} C")
                ws.cell(r, 4, s['F'])
                ws.cell(r, 7, s['comp'].get('H2O', 0.))
                ws.cell(r, 9, kC(k))
                if A_['code'] in KAREA:
                    sums[(role, 'K')].append(f'D{r}')
            if mm:
                ms = MS_[mm]
                ws.cell(r, 6, f"{mm}, {mT(mm):.1f} C")
                ws.cell(r, 5, ms['F_mass_kg_per_hr'])
                ws.cell(r, 8, mc(mm, 'Water'))
                ws.cell(r, 10, mC(mm))
                sums[(role, 'M')].append(f'E{r}')
            ws.cell(r, 11, pct_formula(r, 'D', 'E')).number_format = '+0.0%;-0.0%;0.0%'
            ws.cell(r, 12, ('not comparable' if 'not comparable' in why else status_formula(r, 'K')) if (k and mm)
                    else ('no model counterpart' if k else 'no Kubis counterpart'))
            ws.cell(r, 13, why).alignment = WRAP
            for c in (4, 5, 7, 8, 9, 10):
                if isinstance(ws.cell(r, c).value, (int, float)):
                    ws.cell(r, c).number_format = '#,##0'
                    ws.cell(r, c).font = BLUE
            for c in (14, 15):
                ws.cell(r, c).fill = KAY_FILL
            r += 1
    for role in ('In', 'Out'):
        ws.cell(r, 2, f'Total {role.lower()}').font = BOLD
        for side, col in (('K', 4), ('M', 5)):
            cells = sums[(role, side)]
            ws.cell(r, col, '=' + '+'.join(cells) if cells else (None if side == 'K' and A_['code'] not in KAREA else 0)).number_format = '#,##0'
        r += 1
    ws.cell(r, 2, 'Area closure (out - in)').font = BOLD
    ws.cell(r, 4, f'=D{r - 1}-D{r - 2}' if A_['code'] in KAREA else None).number_format = '#,##0.0'
    ws.cell(r, 5, f'=E{r - 1}-E{r - 2}').number_format = '#,##0.0'
    mcl = MCLOSE[A_['code']]
    kcl = KCLOSE.get(A_['code'], 0.)
    note = {'A5': f'Model {mcl:+,.0f} kg/h: the dryer burner adds combustion O2 that it does not take from the dryer air.',
            'A7': f'Model {mcl:+,.0f} kg/h: the boiler has no air inlet (BioSTEAM convention), so combustion O2 appears from nothing. '
                  'Kubis closes (combustion air is a real inlet in Aspen).',
            'A8': f'Model {mcl:+,.1f} kg/h: the PWC drops the organics that arrive in s68 (it outputs pure water), and the CT consumes its '
                  f"{mF('cooling_tower_chemicals'):.1f} kg/h of chemicals. Kubis {kcl:+,.1f} kg/h: "
                  'Aspen cooling-tower block CTOWER does not close exactly.',
            'A4': f'Kubis {kcl:+,.1f} kg/h: Aspen flash FL2 does not close exactly (in vs out of the block).',
            'A3': f'Model {mcl:+,.0f} kg/h: CBP reactions do not close mass exactly.',
            'A1': 'Feed handling is not simulated in Aspen.', 'A9': 'Storage is not simulated in Aspen.'}.get(A_['code'], '')
    ws.cell(r, 13, note).alignment = WRAP
    r += 2
    # ---- composition
    for k, mm in A_['comp_pairs']:
        ws.cell(r, 1, f'Composition: Kubis {k} vs model {mm} (kg/h)').font = Font(bold=True, size=12)
        r += 1
        header(ws, r, ['', 'Component group', '', 'Kubis', 'Model', '', '', '', '', '', 'Δ', 'Status'])
        r += 1
        for lab, kk, mmc in GROUPS:
            kvv, mvv = kgroup(k, kk), mgroup(mm, mmc)
            if kvv < 0.5 and mvv < 0.5:
                continue
            ws.cell(r, 2, lab).alignment = WRAP
            ws.cell(r, 4, kvv).number_format = '#,##0.0'
            ws.cell(r, 5, mvv).number_format = '#,##0.0'
            ws.cell(r, 11, pct_formula(r, 'D', 'E')).number_format = '+0.0%;-0.0%;0.0%'
            ws.cell(r, 12, status_formula(r, 'K'))
            r += 1
        ws.cell(r, 2, 'Total').font = BOLD
        ws.cell(r, 4, AS[k]['F']).number_format = '#,##0.0'
        ws.cell(r, 5, mF(mm)).number_format = '#,##0.0'
        r += 2
    # ---- energy
    ws.cell(r, 1, 'Energy: heat duties (kW) and power (kW)').font = Font(bold=True, size=12)
    r += 1
    header(ws, r, ['Type', 'Item', 'Kubis source', 'Kubis', 'Model', 'Model source', '', '', '', '', 'Δ', 'Status', 'Why they differ',
                   'Kay verdict', 'Kay note'])
    r += 1
    for typ, item, kval, ksrc, mval, msrc, why in A_['energy']:
        ws.cell(r, 1, typ)
        ws.cell(r, 2, item).alignment = WRAP
        ws.cell(r, 3, ksrc).alignment = WRAP
        ws.cell(r, 4, kval).number_format = '#,##0'
        ws.cell(r, 5, mval).number_format = '#,##0'
        ws.cell(r, 6, msrc).alignment = WRAP
        ws.merge_cells(start_row=r, start_column=6, end_row=r, end_column=10)
        ws.cell(r, 11, pct_formula(r, 'D', 'E')).number_format = '+0.0%;-0.0%;0.0%'
        ws.cell(r, 12, 'no model counterpart' if mval is None else ('no Kubis counterpart' if kval is None else
                       ('not comparable' if 'not comparable' in why else status_formula(r, 'K'))))
        ws.cell(r, 13, why).alignment = WRAP
        for c in (4, 5):
            if isinstance(ws.cell(r, c).value, (int, float)):
                ws.cell(r, c).font = BLUE
        for c in (14, 15):
            ws.cell(r, c).fill = KAY_FILL
        ws.row_dimensions[r].height = 45
        r += 1


for A_ in AREAS:
    write_area(A_)

# ---- MESP sheet
ws = wb.create_sheet('MESP')
for i, w in enumerate([10, 46, 16, 16, 70, 40], 1):
    ws.column_dimensions[chr(64 + i)].width = w
ws['A1'] = 'Minimum ethanol selling price: Kubis Scenario II vs model'
ws['A1'].font = Font(bold=True, size=13)
r = 3
header(ws, r, ['', 'Item', 'Kubis S2', 'Model', 'Source / note'])
r += 1
for lab, kvl, mvl, note in (
        ('MESP, USD/gal (as reported)', KIN['mesp'][0], d['kpis']['MESP_USD_per_gal'], f"Kubis {KIN['mesp'][1]}; model {M} kpis.MESP"),
        ('MESP, USD/gal (replica of each cash-flow method)', k_rep, m_rep,
         'This script re-solves both cash flows: Kubis inputs with his DCFROI S2 method; model inputs with the BioSTEAM method.'),
        ('Difference vs Kubis', None, d['kpis']['MESP_USD_per_gal'] / KIN['mesp'][0] - 1, 'Model relative to Kubis.')):
    ws.cell(r, 2, lab)
    ws.cell(r, 3, kvl)
    ws.cell(r, 4, mvl)
    ws.cell(r, 5, note).alignment = WRAP
    for c in (3, 4):
        ws.cell(r, c).number_format = '0.0000' if lab != 'Difference vs Kubis' else '+0.0%;-0.0%'
    r += 1
r += 1
ws.cell(r, 1, 'Bridge from Kubis to the model, one change at a time (USD/gal)').font = Font(bold=True, size=12)
r += 1
header(ws, r, ['Type', 'Step', 'MESP after step', 'Change', 'Justification'])
r += 1
ws.cell(r, 2, 'Kubis S2 (Kubis inputs, Kubis cash-flow method)')
ws.cell(r, 3, k_rep).number_format = '0.0000'
r += 1
for typ, lab, v, dv, why in BRIDGE:
    ws.cell(r, 1, typ)
    ws.cell(r, 2, lab)
    ws.cell(r, 3, v).number_format = '0.0000'
    ws.cell(r, 4, dv).number_format = '+0.0000;-0.0000'
    ws.cell(r, 5, why).alignment = WRAP
    ws.row_dimensions[r].height = 30
    r += 1
ws.cell(r, 2, 'Model (model inputs, BioSTEAM cash-flow method)').font = BOLD
ws.cell(r, 3, prev).number_format = '0.0000'
r += 1
ws.cell(r, 2, 'Sum of input changes')
ws.cell(r, 4, sum(b[3] for b in BRIDGE if b[0] == 'Input')).number_format = '+0.0000;-0.0000'
r += 1
ws.cell(r, 2, 'Sum of method changes')
ws.cell(r, 4, sum(b[3] for b in BRIDGE if b[0] == 'Method')).number_format = '+0.0000;-0.0000'
r += 1
for lab, v in ALONE:
    ws.cell(r, 2, f"Kubis inputs, Kubis method except: {lab.lower()}")
    ws.cell(r, 3, v).number_format = '0.0000'
    ws.cell(r, 4, v - k_rep).number_format = '+0.0000;-0.0000'
    r += 1
ws.cell(r, 5, 'Steps are path-dependent: the order is inputs first, then methods. Each input step replaces one Kubis input with the '
              'model value.').alignment = WRAP
r += 2
ws.cell(r, 1, 'Cash-flow inputs').font = Font(bold=True, size=12)
r += 1
header(ws, r, ['', 'Input (USD/yr unless stated)', 'Kubis S2', 'Model', 'Kubis source / model source'])
r += 1
src_m = {'FCI': f'{M} tea.results.FCI', 'DC': f'{M} tea.results.TDC (depreciable)', 'land': 'not in the model',
         'feed': f'{M} corn_stover', 'other_var': f'{M} VOC - feedstock', 'FOC': f'{M} tea.results.FOC',
         'byp': f'{M} PLT_pellet_bagged', 'gal': f'{M} ethanol_product x 8410 / 2.98668849 kg/gal'}
src_k = {'FCI': KIN['FCI'][1], 'DC': KIN['FCI'][1] + ' (Kubis depreciates FCI)', 'land': KIN['land'][1], 'feed': KIN['feed'][1],
         'other_var': KIN['other_var'][1], 'FOC': KIN['FOC'][1], 'byp': KIN['byp'][1], 'gal': KIN['gal_MM'][1] + ' x 1e6'}
for key in ('FCI', 'DC', 'land', 'feed', 'other_var', 'FOC', 'byp', 'gal'):
    ws.cell(r, 2, {'gal': 'Ethanol, gal/yr', 'byp': 'Pellet revenue', 'DC': 'Depreciable capital'}.get(key, key))
    ws.cell(r, 3, KUBIS_X[key]).number_format = '#,##0'
    ws.cell(r, 4, MODEL_X[key]).number_format = '#,##0'
    ws.cell(r, 5, f'{src_k[key]} / {src_m[key]}').alignment = WRAP
    r += 1
r += 1
ws.cell(r, 1, 'Other variable operating cost by item (USD/yr)').font = Font(bold=True, size=12)
r += 1
header(ws, r, ['', 'Item', 'Kubis S2', 'Model', 'Kubis source / model source', 'Physical driver'])
r += 1
drivers = {'Electricity (net import)': f"Net import: Kubis {OP['D60'].value:,.0f} kW (OPEX!D60), model "
                                       f"{d['system_electricity']['net_consumption_kWh_per_yr'] / HOURS:,.0f} kW (WWT and pressure-filter power).",
           'Natural gas': f"Model boiler {mF('natural_gas'):,.0f} kg/h + pellet dryer {mF('PLT_dryer_natural_gas'):,.0f} kg/h; Kubis none.",
           'Make-up water': f"The model buys slurry water fresh; Kubis recycles (Areas 2 and 8). The model figure also includes RO water "
                            f"{mF('makeup_RO_water') * PR['Reverse osmosis water'] * HOURS:,.0f} USD/yr that double counts the cooling-tower and "
                            f"boiler make-up, and the boiler make-up is charged a third time at its own stream price "
                            f"({MS_['makeup_water']['annual_cost_or_sales_MM_USD'] * 1e6:,.0f} USD/yr) (BioSTEAM 2.44.3 process-water "
                            'center; run-record splice_accounting WARN).',
           'CSL': f"CSL {mF('CSL') / (AS['CSL1']['F'] + AS['CSL2']['F']) - 1:+.1%} by mass; the model CSL is a lumped species (see Area 3).",
           'Urea': f"Kubis buys urea for fermentation and digestion (UREA {AS['UREA']['F']:,.0f} + UREA2 {AS['UREA2']['F']:,.0f} kg/h); "
                   f"the model for fermentation only ({mF('Urea_purchased'):,.0f} kg/h)."}
for (lab, kvl, ks), (_, mvl, msr) in zip(K_ITEMS, M_ITEMS):
    ws.cell(r, 2, lab)
    ws.cell(r, 3, kvl).number_format = '#,##0'
    ws.cell(r, 4, mvl).number_format = '#,##0'
    ws.cell(r, 5, f'{ks} / {msr}').alignment = WRAP
    ws.cell(r, 6, drivers.get(lab, '')).alignment = WRAP
    r += 1
ws.cell(r, 2, 'Total (model residual vs VOC - feedstock shown)')
ws.cell(r, 3, KIN['other_var'][0]).number_format = '#,##0'
ws.cell(r, 4, m_items_sum).number_format = '#,##0'
ws.cell(r, 5, f'Model items sum to VOC - feedstock within {m_items_resid:,.0f} USD/yr.')
r += 2
ws.cell(r, 1, 'Installed equipment by Kubis TCI area (USD, 2019; feedstock handling excluded on both sides)').font = Font(bold=True, size=12)
r += 1
header(ws, r, ['', 'Kubis TCI area', 'Kubis S2', 'Model', 'Kubis source / model units', 'Δ'])
r += 1
first = r
for lab, kvl, ks, mvl, ids in cap_rows:
    ws.cell(r, 2, lab)
    ws.cell(r, 3, kvl).number_format = '#,##0'
    ws.cell(r, 4, mvl).number_format = '#,##0'
    ws.cell(r, 5, f'{ks} / {ids}' + (' (turbine HX moved from BT)' if lab in ('Boiler', 'Turbine') else '')).alignment = WRAP
    ws.cell(r, 6, pct_formula(r, 'C', 'D')).number_format = '+0.0%;-0.0%;0.0%'
    r += 1
ws.cell(r, 2, 'Total').font = BOLD
ws.cell(r, 3, f'=SUM(C{first}:C{r - 1})').number_format = '#,##0'
ws.cell(r, 4, f'=SUM(D{first}:D{r - 1})').number_format = '#,##0'
ws.cell(r, 5, 'Kubis TCI!F23 / model installed_equipment_cost')
ws.cell(r, 6, pct_formula(r, 'C', 'D')).number_format = '+0.0%;-0.0%;0.0%'

# ---- Read me
lines = [
    ('Title', 'Area-by-area comparison: Kubis & Lynd 2023 vs the 2019 ethanol validation model, with the MESP comparison'),
    ('Prepared', '2026-11-18 for Kay Glass.'),
    ('Kubis sources', 'Aspen Scenario II stream summary (Material, Heat and Work sheets) for every area including steam and power; '
                      'TEA_Mastersheet_6.22.23.xlsx and TEA_Economics_6.22.23.xlsm (Scenario 2 cells) for the boiler duty, equipment '
                      'lists and the MESP.'),
    ('Aspen scenario', f"Kubis's Scenario II Aspen run: SURPLUS biogas ({AS['SURPLUS']['comp']['CH4']:,.1f} kg/h CH4) feeds the gas "
                       f"turbine (Turbine Table!J3, Scenario 2: {S2_CH4:,.1f}); net turbine power {-WORK['WNET'][0]:,.1f} kW "
                       f"(Turbine Table!L3: {-S2_NET:,.1f}); boiler exhaust CO2 {AS['EXGAS2']['comp']['CO2']:,.0f} kg/h (Mastersheet!E38: "
                       f"{S2_EXGAS2:,.0f}). A Scenario I export was compared first: all its process streams are identical; only the steam "
                       'and power streams (biogas split, boiler air and exhaust, turbine train) differ.'),
    ('Model', f'2019 ethanol build, run recorded 2026-11-09 14:53 (MESP {d["kpis"]["MESP_USD_per_gal"]:.4f} USD/gal).'),
    ('Areas', 'A1 Feedstock handling | A2 "Pretreatment" (slurry and pasteurization; CBP has no thermochemical pretreatment) | '
              'A3 Biological conversion | A4 Product recovery | A5 Pellet production | A6 Anaerobic digestion | A7 Steam and power | '
              'A8 Cooling, water and air | A9 Storage | MESP.'),
    ('Mass balance rows', 'Every stream crossing an area boundary on each side, found from the flowsheet connections (the script '
                          'asserts that each list is complete), paired by role. Area closure = out - in.'),
    ('Aspen calculation streams', 'Excluded: ' + '; '.join(f'{k} ({v})' for k, v in CALC_STREAMS.items())
     + '. Tear streams: RECYCLE (feed) is the water-only copy of RECWAT (product); WATER1-5 (feeds) copy W1-W5 (products); '
       'STEAM (feed) is process steam whose source stream STR28 leaves Area 7.'),
    ('Aspen block names', f"One separator block appears as '{DATE_BLOCK}' because Excel converted its name to a date."),
    ('Carbon', "Kubis: his own carbon fractions ('carbon fractions' column E by component); model: chemical formulas."),
    ('Status', 'MATCH within 1%, WITHIN 10%, GAP over 10%; "not comparable" where the bases differ; Kay columns for your verdict.'),
    ('Power basis', 'Model power is electricity (BioSTEAM pump efficiency includes the motor; compressors divide shaft work by the '
                    'driver efficiency). Whether each Aspen work stream is shaft or electric power is not stated in the export and is '
                    'UNVERIFIED (WFEED, for example, comes from the TEA workbook). Treat small power gaps with that caveat. Exception, '
                    'checked from the turbine identities: WREQ is compressor fluid work / 0.99 mechanical efficiency, WGEN is expander '
                    'fluid work, STR44 is generator output (98.5%) and STR52 the generator loss.'),
    ('Heat basis', 'Aspen heat streams are process-side duties, converted at 1 MMkcal/h = 1,163.0 kW (IT calorie; checked: the '
                   'expander enthalpy change converts exactly to WGEN). Model cooling-water duties equal process duties; model steam duties '
                   'are utility side (process duty / heat-transfer efficiency) unless a row says "process side".'),
]
rm.column_dimensions['A'].width = 24
rm.column_dimensions['B'].width = 130
for i, (a, b) in enumerate(lines, 1):
    rm.cell(i, 1, a).font = BOLD
    rm.cell(i, 2, b).alignment = WRAP

wb.save(OUT)
print('wrote', OUT)
print(f'Kubis MESP replica {k_rep:.5f} (sheet {KIN["mesp"][0]:.5f}); model replica {m_rep:.5f} (run {d["kpis"]["MESP_USD_per_gal"]:.5f})')
for b in BRIDGE:
    print(f'  {b[0]:6s} {b[1]:38s} {b[2]:.4f} {b[3]:+.4f}')
print(f'model other-VOC items residual {m_items_resid:,.0f} USD/yr')
