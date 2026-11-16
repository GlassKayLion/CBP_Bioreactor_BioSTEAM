#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
compare_unit_inventories_2026_10_26.py
======================================
Reporting only. Reads the unit dumps written by unit_inventory_2026_10_26.py

    Output/UA_2026-10-21/unit_inventory/unit_inventory_<config>.json

for 2019_ethanol, 2024_ethanol, saf_A and saf_B (any two or more), and writes
ONE workbook comparing every unit, stream, design result, cost item and heat
utility side by side:

    Output/UA_2026-10-21/unit_inventory/unit_comparison_2026-10-26.xlsx

Every number sheet is in long format: key columns, then one value column per
configuration (Ethanol 2019 | Ethanol 2024 | SAF A | SAF B), then LIVE Excel
formulas:
    Spread, all four       (max - min) / max|value| over the four columns
    Spread, 2024 basis     the same over Ethanol 2024, SAF A, SAF B
    2024/2019              Ethanol 2024 / Ethanol 2019
    Expected 2024/2019     the CEPCI ratio for capital-cost rows, else 1
    B/A                    SAF B / SAF A
    Distinct values        for text rows (e.g. vessel type, material)
Spreads and 2024/2019 deviations above the tolerance on 'Read me' are
highlighted; change the tolerance there and the highlights follow.
The 'Flags' sheet is a static list made when the script runs, with the
tolerance in force then (the script's --tol).

Usage (from the Pellet folder, or pass --dir):
    python -u compare_unit_inventories_2026_10_26.py
    python -u compare_unit_inventories_2026_10_26.py --tol 0.005
"""
import argparse
import datetime as _dt
import json
import sys
from collections import OrderedDict
from pathlib import Path

try:
    from openpyxl import Workbook
    from openpyxl.formatting.rule import CellIsRule, FormulaRule
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
except ImportError:  # pragma: no cover
    sys.exit('openpyxl is required: conda install openpyxl  (or pip install openpyxl)')

CONFIGS = ('2019_ethanol', '2024_ethanol', 'saf_A', 'saf_B')
LABELS = {'2019_ethanol': 'Ethanol 2019', '2024_ethanol': 'Ethanol 2024',
          'saf_A': 'SAF A', 'saf_B': 'SAF B'}
# Unit order in the sheets: path position in the first of these configurations
# that has the unit (normalised to 0-1 so units from different plants interleave).
ORDER_PREFERENCE = ('2024_ethanol', 'saf_B', 'saf_A', '2019_ethanol')
# Fixed cost-year CEPCI values used by the drivers (ua_rules_2026_10_21.py:
# CEPCI held fixed by cost year, Kay Glass 2026-10-24).
CEPCI_2019, CEPCI_2024 = 607.5, 800.0

FONT = 'Arial'
HEADER_FILL = PatternFill('solid', fgColor='D9D9D9')
FLAG_FILL = PatternFill('solid', fgColor='FFF2CC')
README = 'Read me'
TOL_CELL = f"'{README}'!$B$4"
CEPCI_CELL = f"'{README}'!$B$5"


# ---------------------------------------------------------------- reading
def _is_err(x):
    return isinstance(x, dict) and set(x) == {'error'}


def load(directory):
    data, errors = OrderedDict(), []
    for c in CONFIGS:
        p = directory / f'unit_inventory_{c}.json'
        if not p.exists():
            continue
        with open(p) as f:
            d = json.load(f)
        d['_path'], d['_mtime'] = str(p), _dt.datetime.fromtimestamp(p.stat().st_mtime)
        d['_units'] = OrderedDict((u['ID'], u) for u in d['units'])
        for u in d['units']:
            for k, v in u.items():
                if _is_err(v):
                    errors.append((c, u['ID'], k, v['error']))
            for direction in ('ins', 'outs'):
                if _is_err(u[direction]):
                    continue
                for i, s in enumerate(u[direction]):
                    if _is_err(s):
                        errors.append((c, u['ID'], f'{direction}[{i}]', s['error']))
        data[c] = d
    if len(data) < 2:
        sys.exit(f'need at least two unit_inventory_<config>.json files in {directory}; '
                 f'found {list(data)}')
    return data, errors


def unit_order(data):
    key = {}
    for rank, c in enumerate(ORDER_PREFERENCE):
        if c not in data:
            continue
        n = max(1, data[c]['n_units'])
        for u in data[c]['units']:
            key.setdefault(u['ID'], (u['path_position'] / n, rank))
    return sorted(key, key=lambda ID: key[ID])


# ---------------------------------------------------------------- tables
class Table:
    """Long-format table: OrderedDict key-tuple -> {'vals': [4], 'capital': bool}."""

    def __init__(self, name, key_headers, unit=''):
        self.name, self.key_headers, self.rows = name, key_headers, OrderedDict()
        self.unit = unit  # appended to the value-column headers, e.g. 'kg/hr'

    def put(self, key, config, value, capital=False):
        row = self.rows.setdefault(key, {'vals': [None] * len(CONFIGS), 'capital': capital})
        row['vals'][CONFIGS.index(config)] = value
        row['capital'] = row['capital'] or capital


def _val(x):
    if x is None or _is_err(x):
        return None
    if isinstance(x, list):  # a design result stored as a list
        return ', '.join(str(i) for i in x)
    return x


def build_tables(data, order):
    units = Table('Units', ('Unit', 'Measure'))
    totals = Table('Unit totals', ('Unit', 'Class', 'Measure'))
    streams = Table('Streams', ('Unit', 'In/out', 'Slot', 'Stream ID', 'Measure'))
    comp = Table('Composition', ('Unit', 'In/out', 'Slot', 'Stream ID', 'Component'), unit='kg/hr')
    frac = Table('Mass fractions', ('Unit', 'In/out', 'Slot', 'Stream ID', 'Component'),
                 unit='mass fraction')
    design = Table('Design', ('Unit', 'Class', 'Design result'))
    costs = Table('Costs', ('Unit', 'Class', 'Cost table', 'Item'))
    heat = Table('Heat utilities', ('Unit', 'Agent', 'Measure'))
    facilities = set()
    for d in data.values():
        facilities.update(d.get('facilities', []))

    for ID in order:
        cls = OrderedDict()
        for d in data.values():
            u = d['_units'].get(ID)
            if u is not None:
                cls.setdefault(u['class'], None)
        cls_txt = ' / '.join(cls)
        for c, d in data.items():
            u = d['_units'].get(ID)
            units.put((ID, 'Class'), c, None if u is None else u['class'])
            units.put((ID, 'Path position'), c, None if u is None else u['path_position'])
            if u is None:
                continue
            pw = u['power_kW']
            hus = [] if _is_err(u['heat_utilities']) else u['heat_utilities']
            for m, v, cap in (
                    ('Installed cost (USD)', u['installed_cost_USD'], True),
                    ('Purchase cost (USD)', u['purchase_cost_USD'], True),
                    ('Utility cost (USD/hr)', u['utility_cost_USD_hr'], False),
                    ('Power, net (kW)', None if _is_err(pw) else pw['rate'], False),
                    ('Power consumed (kW)', None if _is_err(pw) else pw['consumption'], False),
                    ('Power produced (kW)', None if _is_err(pw) else pw['production'], False),
                    ('Heating duty (kJ/hr)', sum(h['duty_kJ_hr'] for h in hus if h['duty_kJ_hr'] > 0), False),
                    ('Cooling duty (kJ/hr)', sum(h['duty_kJ_hr'] for h in hus if h['duty_kJ_hr'] < 0), False)):
                totals.put((ID, cls_txt, m), c, _val(v), cap)
            agg = OrderedDict()
            for h in hus:
                a = agg.setdefault(h['agent'] or '(none)', [0., 0., 0.])
                a[0] += h['duty_kJ_hr']; a[1] += h['flow_kmol_hr']; a[2] += h['cost_USD_hr']
            for agent, (duty, flow, cost) in agg.items():
                heat.put((ID, agent, 'Duty (kJ/hr)'), c, duty)
                heat.put((ID, agent, 'Flow (kmol/hr)'), c, flow)
                heat.put((ID, agent, 'Cost (USD/hr)'), c, cost)
            for direction, label in (('ins', 'in'), ('outs', 'out')):
                if _is_err(u[direction]):
                    continue
                for i, s in enumerate(u[direction]):
                    if s is None or _is_err(s):
                        continue
                    sid = s['ID']
                    for m, k in (('Mass flow (kg/hr)', 'F_mass_kg_hr'), ('Molar flow (kmol/hr)', 'F_mol_kmol_hr'),
                                 ('T (K)', 'T_K'), ('P (Pa)', 'P_Pa'), ('Phases', 'phases'),
                                 ('Price (USD/kg)', 'price_USD_kg'),
                                 ('Connected to', 'sink' if direction == 'outs' else 'source')):
                        streams.put((ID, label, i, sid, m), c, _val(s[k]))
                    for chem, kg in s['top_components_kg_hr'].items():
                        comp.put((ID, label, i, sid, chem), c, kg)
                        if s['F_mass_kg_hr'] > 0:
                            frac.put((ID, label, i, sid, chem), c, kg / s['F_mass_kg_hr'])
            if not _is_err(u['parallel']):
                for k, v in u['parallel'].items():
                    design.put((ID, cls_txt, f'Number in parallel ({k})'), c, _val(v))
            if not _is_err(u['design_results']):
                for k, v in u['design_results'].items():
                    design.put((ID, cls_txt, k), c, _val(v))
            for table, cap in (('baseline_purchase_costs', True), ('purchase_costs', True),
                               ('installed_costs', True), ('F_BM', False)):
                if _is_err(u[table]):
                    continue
                for k, v in u[table].items():
                    costs.put((ID, cls_txt, table, k), c, _val(v), cap)
    return units, totals, streams, comp, frac, design, costs, heat, facilities


# ---------------------------------------------------------------- metrics (Python mirror of the formulas, for Flags)
def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def spread(vals):
    xs = [v for v in vals if _num(v)]
    if len(xs) < 2:
        return None
    big = max(max(xs), -min(xs))
    return 0. if big == 0 else (max(xs) - min(xs)) / big


def flag_reasons(row, tol, cepci_ratio):
    v = row['vals']
    reasons = []
    s24 = spread(v[1:])
    if s24 is not None and s24 > tol:
        reasons.append(f'2024-basis spread {s24:.2%}')
    if _num(v[0]) and _num(v[1]) and v[0] != 0:
        expected = cepci_ratio if row['capital'] else 1.
        r = v[1] / v[0]
        if abs(r / expected - 1) > tol:
            reasons.append(f'2024/2019 = {r:.4f} (expected {expected:.4f})')
    texts = {str(x) for x in v if x is not None and not _num(x)}
    if len(texts) > 1:
        reasons.append('text differs')
    return reasons  # a unit missing from a configuration shows on the Units sheet ('Present in')


# ---------------------------------------------------------------- writing
def _font(bold=False, color=None):
    return Font(name=FONT, bold=bold, color=color)


def write_readme(wb, data, errors, tol, out_path):
    ws = wb.active
    ws.title = README
    rows = [
        ('Unit-by-unit comparison of the four Kubis-basis configurations', None),
        (f'Written {_dt.datetime.now():%Y-%m-%d %H:%M} by compare_unit_inventories_2026_10_26.py', None),
        (None, None),
        ('Tolerance (relative) for highlights', tol),
        ('Expected 2024/2019 ratio for capital-cost rows (CEPCI 800 / 607.5)', f'={CEPCI_2024}/{CEPCI_2019}'),
        (None, None),
    ]
    for r in rows:
        ws.append(list(r))
    ws['B4'].font = _font(color='0000FF')
    ws['B4'].number_format = '0.00%'
    ws['B5'].number_format = '0.0000'
    ws.cell(row=4, column=3, value='Edit this cell; every highlight in the workbook follows it. '
            'The Flags sheet is fixed at the value used when the script ran (--tol).').font = _font()
    ws.cell(row=5, column=3, value='Fixed cost-year CEPCI values used by the drivers '
            '(ua_rules_2026_10_21.py; CEPCI held fixed by cost year, Kay Glass 2026-10-24).').font = _font()

    r = 7
    ws.cell(row=r, column=1, value='Source dumps').font = _font(bold=True)
    hdr = ['Configuration', 'File', 'File modified', 'Reported price (USD/gal)', 'Units in TEA system',
           'Flowsheet units outside the system', 'Sum of unit installed costs (USD)',
           'TEA installed equipment cost from breakdown_<config>.json (USD)']
    for j, h in enumerate(hdr, 1):
        ws.cell(row=r + 1, column=j, value=h).font = _font(bold=True)
    for i, c in enumerate(CONFIGS):
        rr = r + 2 + i
        ws.cell(row=rr, column=1, value=LABELS[c])
        d = data.get(c)
        if d is None:
            ws.cell(row=rr, column=2, value='(not found)')
            continue
        ws.cell(row=rr, column=2, value=d['_path'])
        ws.cell(row=rr, column=3, value=d['_mtime']).number_format = 'yyyy-mm-dd hh:mm'
        ws.cell(row=rr, column=4, value=d['reported_usd_gal']).number_format = '0.0000'
        ws.cell(row=rr, column=5, value=d['n_units'])
        ws.cell(row=rr, column=6, value=', '.join(d['flowsheet_units_not_in_system']) or '(none)')
        col = get_column_letter(4 + i)  # value column of this configuration on 'Unit totals' (3 key columns)
        ws.cell(row=rr, column=7,
                value=f"=SUMIFS('Unit totals'!{col}:{col},'Unit totals'!$C:$C,\"Installed cost (USD)\")"
                ).number_format = '#,##0'
        bd = Path(out_path).parent.parent / 'breakdown' / f'breakdown_{c}.json'
        if bd.exists():
            with open(bd) as f:
                ws.cell(row=rr, column=8, value=json.load(f)['capital']['installed_equipment_cost']
                        ).number_format = '#,##0'
        else:
            ws.cell(row=rr, column=8, value='(breakdown file not found)')

    r = r + 2 + len(CONFIGS) + 1
    ws.cell(row=r, column=1, value='Sheets').font = _font(bold=True)
    notes = [
        ('Units', 'Every unit in any configuration: class and path position in each. A blank cell = the unit '
                  'is not in that configuration.'),
        ('Unit totals', 'Installed and purchase cost, utility cost, power, heating and cooling duty per unit.'),
        ('Streams', 'Every inlet and outlet slot of every unit: stream ID, mass and molar flow, T, P, phases, '
                    'price, and the unit it connects to.'),
        ('Composition', 'kg/hr of the 8 largest components of each stream. A blank cell means the component '
                        'is not among that stream\'s 8 largest in that configuration, not that it is zero.'),
        ('Mass fractions', 'The same components as a fraction of the stream\'s total mass flow (kg/hr of the '
                           'component / kg/hr of the stream, computed by the script from the dumps). Each '
                           'stream\'s listed fractions sum to at most 100%; less when it has more than 8 components.'),
        ('Spread columns', 'Spread = how far apart the configurations are, NOT a composition: (max - min) / '
                           'max|value| across the configuration columns. 0% = identical; 100% = present in one '
                           'configuration and zero or absent in another.'),
        ('Design', 'design_results and number in parallel. Text results (vessel type, material) get a '
                   'distinct-values count instead of a spread.'),
        ('Costs', 'baseline_purchase_costs, purchase_costs, installed_costs and F_BM, item by item.'),
        ('Heat utilities', 'Duty, flow and cost per utility agent, summed per unit.'),
        ('Flags', 'Static list of rows whose 2024-basis spread or 2024/2019 ratio is off by more than the '
                  'tolerance, or whose text values differ. Made with the tolerance in force when the script ran.'),
        ('Formulas', 'Spread = (max - min) / max|value|. 2024 basis = Ethanol 2024, SAF A, SAF B (same cost '
                     'year). Expected 2024/2019 = the CEPCI ratio for capital-cost rows, 1 otherwise.'),
    ]
    for i, (k, v) in enumerate(notes):
        ws.cell(row=r + 1 + i, column=1, value=k).font = _font(bold=True)
        ws.cell(row=r + 1 + i, column=2, value=v).font = _font()

    r = r + 2 + len(notes)
    ws.cell(row=r, column=1, value=f'Fields the dump could not read ({len(errors)})').font = _font(bold=True)
    for i, e in enumerate(errors):
        for j, v in enumerate((LABELS[e[0]],) + e[1:], 1):
            ws.cell(row=r + 1 + i, column=j, value=v).font = _font()

    for row in ws.iter_rows():
        for cell in row:
            if cell.font is None or cell.font.name != FONT:
                cell.font = _font(bold=bool(cell.font and cell.font.bold),
                                  color=cell.font.color.rgb if cell.font and cell.font.color
                                  and isinstance(cell.font.color.rgb, str) else None)
    ws.column_dimensions['A'].width = 62
    ws.column_dimensions['B'].width = 70
    for col in 'CDEFGH':
        ws.column_dimensions[col].width = 22


def number_format_for(table_name, key):
    measure = str(key[-1])
    if table_name == 'Costs':
        return '0.00' if key[2] == 'F_BM' else '#,##0'
    if table_name in ('Design', 'Units'):
        return 'General'
    if table_name == 'Mass fractions':
        return '0.00%'
    if table_name == 'Composition':
        return '#,##0.000'
    if 'USD/hr' in measure:
        return '#,##0.00'
    if '(USD)' in measure:
        return '#,##0'
    if measure == 'T (K)':
        return '0.00'
    if measure == 'P (Pa)':
        return '#,##0'
    if measure.startswith('Price'):
        return '0.0000'
    return '#,##0.000'


def write_table(wb, table):
    ws = wb.create_sheet(table.name)
    k = len(table.key_headers)
    vcols = [k + 1 + i for i in range(len(CONFIGS))]
    v0, v1, vA, vB = (get_column_letter(c) for c in vcols)
    suffix = f' ({table.unit})' if table.unit else ''
    headers = list(table.key_headers) + [LABELS[c] + suffix for c in CONFIGS] + [
        'Spread, all four', 'Spread, 2024 basis', '2024/2019', 'Expected 2024/2019', 'B/A', 'Distinct values']
    ws.append(headers)
    for cell in ws[1]:
        cell.font = _font(bold=True)
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(wrap_text=True, vertical='top')
    c_sall, c_s24, c_r, c_exp, c_ba, c_dist = (get_column_letter(k + len(CONFIGS) + i) for i in range(1, 7))
    for n, (key, row) in enumerate(table.rows.items(), start=2):
        vals = row['vals']
        line = list(key) + vals
        ws.append(line)
        fmt = number_format_for(table.name, key)
        for c in vcols:
            ws.cell(row=n, column=c).number_format = fmt
        is_text = any(v is not None and not _num(v) for v in vals)
        all_r, r24 = f'{v0}{n}:{vB}{n}', f'{v1}{n}:{vB}{n}'
        sp = ('=IF(COUNT({r})<2,"",IF(MAX(MAX({r}),-MIN({r}))=0,0,'
              '(MAX({r})-MIN({r}))/MAX(MAX({r}),-MIN({r}))))')
        ws[f'{c_sall}{n}'] = sp.format(r=all_r)
        ws[f'{c_s24}{n}'] = sp.format(r=r24)
        ws[f'{c_r}{n}'] = f'=IF(AND(ISNUMBER({v0}{n}),ISNUMBER({v1}{n})),IF({v0}{n}<>0,{v1}{n}/{v0}{n},""),"")'
        ws[f'{c_exp}{n}'] = f'={CEPCI_CELL}' if row['capital'] else 1
        ws[f'{c_ba}{n}'] = f'=IF(AND(ISNUMBER({vA}{n}),ISNUMBER({vB}{n})),IF({vA}{n}<>0,{vB}{n}/{vA}{n},""),"")'
        if is_text:
            ws[f'{c_dist}{n}'] = f'=SUMPRODUCT(({all_r}<>"")/COUNTIF({all_r},{all_r}&""))'
        for col in (c_sall, c_s24):
            ws[f'{col}{n}'].number_format = '0.00%'
        for col in (c_r, c_exp, c_ba):
            ws[f'{col}{n}'].number_format = '0.0000'
    last = ws.max_row
    for row in ws.iter_rows(min_row=2, max_row=last):
        for cell in row:
            cell.font = _font()
    if last >= 2:
        for col in (c_sall, c_s24):
            ws.conditional_formatting.add(f'{col}2:{col}{last}', CellIsRule(
                operator='greaterThan', formula=[TOL_CELL], fill=FLAG_FILL))
        ws.conditional_formatting.add(f'{c_r}2:{c_r}{last}', FormulaRule(
            formula=[f'AND(ISNUMBER({c_r}2),ABS({c_r}2/{c_exp}2-1)>{TOL_CELL})'], fill=FLAG_FILL))
        ws.conditional_formatting.add(f'{c_dist}2:{c_dist}{last}', CellIsRule(
            operator='greaterThan', formula=['1'], fill=FLAG_FILL))
    ws.freeze_panes = ws.cell(row=2, column=k + 1)
    ws.auto_filter.ref = f'A1:{c_dist}{max(last, 1)}'
    for i in range(1, k + 1):
        ws.column_dimensions[get_column_letter(i)].width = 24
    for c in vcols:
        ws.column_dimensions[get_column_letter(c)].width = 16
    for col in (c_sall, c_s24, c_r, c_exp, c_ba, c_dist):
        ws.column_dimensions[col].width = 12
    return ws


def write_flags(wb, tables, tol, cepci_ratio):
    ws = wb.create_sheet('Flags')
    ws.append(['Sheet', 'Key', 'Ethanol 2019', 'Ethanol 2024', 'SAF A', 'SAF B', 'Reason'])
    for cell in ws[1]:
        cell.font = _font(bold=True)
        cell.fill = HEADER_FILL
    for t in tables:
        for key, row in t.rows.items():
            if t.name == 'Units' and key[1] != 'Class':
                continue  # path positions differ legitimately between plants
            reasons = flag_reasons(row, tol, cepci_ratio)
            if reasons:
                ws.append([t.name, ' | '.join(str(k) for k in key)] + row['vals'] + ['; '.join(reasons)])
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.font = _font()
        for cell in row[2:6]:
            if _num(cell.value):
                cell.number_format = '#,##0.000'
    ws.freeze_panes = 'C2'
    ws.auto_filter.ref = f'A1:G{max(ws.max_row, 1)}'
    ws.column_dimensions['A'].width = 14
    ws.column_dimensions['B'].width = 70
    for col in 'CDEF':
        ws.column_dimensions[col].width = 16
    ws.column_dimensions['G'].width = 60
    return ws.max_row - 1


def write_presence(ws, units_table):
    """Add a presence pattern column to the Units sheet (formula over the Class rows)."""
    col = ws.max_column + 1
    ws.cell(row=1, column=col, value='Present in').font = _font(bold=True)
    ws.cell(row=1, column=col).fill = HEADER_FILL
    v0, v1, vA, vB = (get_column_letter(3 + i) for i in range(4))
    for n, (key, _) in enumerate(units_table.rows.items(), start=2):
        if key[1] != 'Class':
            continue
        ws.cell(row=n, column=col, value=(
            f'=TRIM(IF({v0}{n}<>"","E2019 ","")&IF({v1}{n}<>"","E2024 ","")'
            f'&IF({vA}{n}<>"","A ","")&IF({vB}{n}<>"","B",""))')).font = _font()
    ws.column_dimensions[get_column_letter(col)].width = 18


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', type=Path, default=None,
                    help='folder with unit_inventory_<config>.json (default: '
                         'CBP_Biorefinery/Output/UA_2026-10-21/unit_inventory)')
    ap.add_argument('--tol', type=float, default=0.001, help='relative tolerance (default 0.001 = 0.1%%)')
    a = ap.parse_args()
    directory = a.dir
    if directory is None:
        cbp = next((p for p in [here, *here.parents] if (p / 'cbp_reactor.py').exists()), None)
        if cbp is None:
            sys.exit('could not find CBP_Biorefinery (folder with cbp_reactor.py); pass --dir')
        directory = cbp / 'Output' / 'UA_2026-10-21' / 'unit_inventory'
    data, errors = load(directory)
    order = unit_order(data)
    units, totals, streams, comp, frac, design, costs, heat, facilities = build_tables(data, order)

    out_path = directory / 'unit_comparison_2026-10-26.xlsx'
    wb = Workbook()
    write_readme(wb, data, errors, a.tol, out_path)
    ws_units = write_table(wb, units)
    write_presence(ws_units, units)
    tables = [units, totals, streams, comp, frac, design, costs, heat]
    for t in tables[1:]:
        write_table(wb, t)
    n_flags = write_flags(wb, tables, a.tol, CEPCI_2024 / CEPCI_2019)
    wb.calculation.fullCalcOnLoad = True  # Excel computes the formulas on open
    wb.save(out_path)
    print(f'  [compare] configurations: {", ".join(LABELS[c] for c in data)}')
    print(f'  [compare] {len(order)} units; rows: ' + ', '.join(f'{t.name} {len(t.rows)}' for t in tables))
    print(f'  [compare] {n_flags} flagged rows at tolerance {a.tol:g}; {len(errors)} unreadable fields; '
          f'facilities: {", ".join(sorted(facilities)) or "(none)"}')
    print(f'  [compare] wrote {out_path}')


if __name__ == '__main__':
    main()
