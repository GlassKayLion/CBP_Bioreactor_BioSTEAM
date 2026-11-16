#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
baseline_record.py
==================

Shared recorder for the Kubis / CBP-ETJ study scripts (written 2026-10-06).

WHAT IT DOES
------------
After a baseline system has been built, simulated and priced, ``record_baseline``
reads the live BioSTEAM objects and writes two files side by side:

    baseline_record_<label>.json   canonical, machine-readable (the later comparison
                                   script reads these)
    baseline_record_<label>.xlsx   the same content as sheets, for people

It records, for that one system: run metadata and software versions, the flags that
define the configuration, the headline KPIs you pass in, global settings and utility
prices, every TEA parameter and result, every unit process (costs, power, heat duty,
design results), every stream (flow, price, cost, source, sink, role) and every
stream's component flows. It does NOT change the system. (Added 2026-10-09: it also runs
the read-only ``splice_accounting_check`` and records its findings under
``splice_accounting`` / the 'SpliceAccounting' sheet; FAIL/ERROR findings also appear in
the warnings.)

WHAT IT NEVER DOES
------------------
* It never calls ``simulate()``, ``solve_price()``, or anything with side effects.
  It only reads attributes.
* It never sets or fixes a random seed and never samples.

HOW IT FAILS
------------
Reading one attribute can fail (for example a TEA subclass that lacks a property).
The failure is NOT swallowed silently: the value is stored as null, a message is
added to the "Warnings" sheet / ``warnings`` list in the JSON, and the number of
warnings is printed. Callers should wrap the call in try/except and print the
traceback so a recorder bug cannot destroy a long run's printed results.

Usage (after the system is simulated and the price solved)::

    from baseline_record import record_baseline
    record_baseline(
        label='ethanol_2019',
        system=tea.system,
        tea=tea,
        out_dir=Path('results'),
        flags={'cost_year': '2019', 'wwt_splice': True, 'pellet_scenario': True},
        kpis={'MESP_USD_per_gal': 1.23},
        script=__file__,
    )

NOT RUN AGAINST THE PROJECT'S FLOWSHEETS. Tested only on small toy BioSTEAM systems
(see the writer's test notes). Please run it on your real baseline and read the
"Warnings" sheet first.
"""

from __future__ import annotations

import datetime as _dt
import json
import math
import os
import platform
import re
import sys
from collections import Counter
from pathlib import Path

__all__ = ['record_baseline', 'collect_baseline']

# ---------------------------------------------------------------------------
# Names read from the TEA object. Generic BioSTEAM TEA attributes first, then
# the ones that exist on the project's CellulosicEthanolTEA. A name in
# _TEA_OPTIONAL that does not exist on a given TEA class is recorded as null
# WITHOUT a warning (it simply is not part of that class); every other name that
# fails to read produces a warning.
# ---------------------------------------------------------------------------
_TEA_INPUTS = (
    'IRR', 'duration', 'depreciation', 'income_tax', 'operating_days',
    'lang_factor', 'construction_schedule', 'startup_months', 'startup_FOCfrac',
    'startup_VOCfrac', 'startup_salesfrac', 'WC_over_FCI', 'finance_interest',
    'finance_years', 'finance_fraction',
)
_TEA_OPTIONAL = (
    'warehouse', 'site_development', 'additional_piping', 'proratable_costs',
    'field_expenses', 'construction', 'contingency', 'other_indirect_costs',
    'labor_cost', 'labor_burden', 'property_insurance', 'maintenance',
    'steam_power_depreciation',
)
_TEA_RESULTS = (
    'installed_equipment_cost', 'DPI', 'TDC', 'FCI', 'TCI', 'VOC', 'FOC', 'AOC',
    'sales', 'utility_cost', 'material_cost', 'NPV',
)


def _jsonable(x):
    """Convert numpy scalars / small arrays / tuples to plain JSON types."""
    if x is None or isinstance(x, (bool, str)):
        return x
    if isinstance(x, int):
        return x
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    # numpy scalar or array (checked by duck typing so numpy is not imported here)
    if hasattr(x, 'tolist'):
        return _jsonable(x.tolist())
    if isinstance(x, (list, tuple)):
        return [_jsonable(i) for i in x]
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    return str(x)


class _Collector:
    def __init__(self):
        self.warnings = []

    def warn(self, where, exc):
        self.warnings.append(f"{where}: {type(exc).__name__}: {exc}")

    def get(self, where, fn, default=None):
        """Call fn(); on any exception record a warning and return default."""
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 -- recorded, never silent
            self.warn(where, exc)
            return default

    def attr(self, obj, name, where, optional=False):
        """Read obj.<name>; AttributeError on an optional name is not a warning."""
        try:
            return _jsonable(getattr(obj, name))
        except AttributeError as exc:
            if not optional:
                self.warn(f"{where}.{name}", exc)
            return None
        except Exception as exc:  # noqa: BLE001
            self.warn(f"{where}.{name}", exc)
            return None


def _safe_label(label):
    return re.sub(r'[^A-Za-z0-9_.-]', '_', str(label))


def collect_baseline(label, system, tea, flags=None, kpis=None, script=None):
    """Read the live objects into one JSON-serializable dict (no files written)."""
    import biosteam as bst

    c = _Collector()
    rec = {}

    # ---- run metadata -----------------------------------------------------
    versions = {'python': sys.version.split()[0], 'platform': platform.platform(),
                'biosteam': getattr(bst, '__version__', None)}
    try:
        import thermosteam as tmo
        versions['thermosteam'] = getattr(tmo, '__version__', None)
    except Exception as exc:  # noqa: BLE001
        c.warn('versions.thermosteam', exc)
    try:
        import numpy as np
        versions['numpy'] = np.__version__
    except Exception as exc:  # noqa: BLE001
        c.warn('versions.numpy', exc)
    now = _dt.datetime.now().astimezone()
    rec['meta'] = {
        'label': str(label),
        'recorded_at_local': now.isoformat(timespec='seconds'),
        'script': None if script is None else str(script),
        'working_directory': os.getcwd(),
        'system_ID': c.get('system.ID', lambda: system.ID),
        'versions': versions,
    }
    rec['flags'] = _jsonable(dict(flags or {}))
    rec['kpis'] = _jsonable(dict(kpis or {}))

    # ---- global settings / utility prices ----------------------------------
    settings = {
        'CEPCI': c.get('settings.CEPCI', lambda: _jsonable(bst.settings.CEPCI)),
        'electricity_price_USD_per_kWh': c.get(
            'settings.electricity_price', lambda: _jsonable(bst.settings.electricity_price)),
    }
    rec['settings'] = settings
    rec['stream_utility_prices_USD_per_kg'] = c.get(
        'stream_utility_prices', lambda: _jsonable(dict(bst.stream_utility_prices)), {})
    agents = []
    for kind, getter in (('heating', lambda: bst.HeatUtility.heating_agents),
                         ('cooling', lambda: bst.HeatUtility.cooling_agents)):
        for a in c.get(f'HeatUtility.{kind}_agents', getter, []):
            where = f"heat_agent[{getattr(a, 'ID', '?')}]"
            agents.append({
                'kind': kind,
                'ID': c.attr(a, 'ID', where),
                'regeneration_price_USD_per_kmol': c.attr(a, 'regeneration_price', where),
                'heat_transfer_price_USD_per_kJ': c.attr(a, 'heat_transfer_price', where),
                'T_K': c.attr(a, 'T', where),
            })
    rec['heat_utility_agents'] = agents

    # ---- TEA ----------------------------------------------------------------
    tea_rec = {'class': type(tea).__name__, 'inputs': {}, 'results': {}}
    for n in _TEA_INPUTS:
        tea_rec['inputs'][n] = c.attr(tea, n, 'tea')
    for n in _TEA_OPTIONAL:
        tea_rec['inputs'][n] = c.attr(tea, n, 'tea', optional=True)
    for n in _TEA_RESULTS:
        tea_rec['results'][n] = c.attr(tea, n, 'tea')
    op_days = tea_rec['inputs'].get('operating_days')
    tea_rec['operating_hours_per_year'] = (
        None if op_days is None else _jsonable(float(op_days) * 24.0))
    rec['tea'] = tea_rec
    op_hours = tea_rec['operating_hours_per_year']

    # ---- units ---------------------------------------------------------------
    units = c.get('system.units', lambda: list(system.units), [])
    # compared by object identity, so duplicate unit IDs cannot mislabel each other
    cost_ids = c.get('system.cost_units',
                     lambda: {id(u) for u in system.cost_units}, None)
    seen = Counter(u.ID for u in units)
    for uid, k in seen.items():
        if k > 1:
            c.warn('units', ValueError(f"duplicate unit ID {uid!r} appears {k} times"))
    unit_rows, design_rows = [], []
    n_design_skipped = 0
    agent_totals = {}
    for u in units:
        where = f"unit[{u.ID}]"
        heats = c.get(f'{where}.heat_utilities', lambda: list(u.heat_utilities), [])
        hu = []
        for h in heats:
            # A HeatUtility with zero duty has agent=None in BioSTEAM (idle exchanger):
            # that is normal, not a warning.
            agent = c.get(f'{where}.heat_utility.agent',
                          lambda h=h: None if h.agent is None else h.agent.ID)
            duty = c.get(f'{where}.heat_utility.duty', lambda h=h: float(h.duty))
            cost = c.get(f'{where}.heat_utility.cost', lambda h=h: float(h.cost))
            hu.append({'agent': agent, 'duty_kJ_per_hr': _jsonable(duty),
                       'cost_USD_per_hr': _jsonable(cost)})
            if agent is not None:
                tot = agent_totals.setdefault(agent, [0.0, 0.0])
                tot[0] += duty or 0.0
                tot[1] += cost or 0.0
        power = c.get(f'{where}.power_utility', lambda: u.power_utility)
        row = {
            'ID': u.ID,
            'class': type(u).__name__,
            'line': c.attr(u, 'line', where, optional=True),
            'in_tea_cost_units': None if cost_ids is None else (id(u) in cost_ids),
            'purchase_cost_USD': c.attr(u, 'purchase_cost', where),
            'installed_cost_USD': c.attr(u, 'installed_cost', where),
            'utility_cost_USD_per_hr': c.attr(u, 'utility_cost', where),
            'power_consumption_kW': None if power is None else c.attr(power, 'consumption', where),
            'power_production_kW': None if power is None else c.attr(power, 'production', where),
            'heat_utilities': hu,
        }
        unit_rows.append(row)
        dr = c.get(f'{where}.design_results', lambda: dict(u.design_results), {})
        for k, v in dr.items():
            jv = _jsonable(v)
            if isinstance(jv, (int, float)) and not isinstance(jv, bool):
                design_rows.append({'unit': u.ID, 'item': str(k), 'value': jv})
            else:
                n_design_skipped += 1   # arrays/strings/dicts are not recorded; counted below
    rec['units'] = unit_rows
    rec['unit_design_results'] = design_rows
    rec['unit_design_results_non_numeric_skipped'] = n_design_skipped
    rec['unit_type_counts'] = dict(Counter(r['class'] for r in unit_rows))
    rec['heat_utility_totals_by_agent'] = _jsonable({
        a: {'duty_kJ_per_hr': t[0], 'cost_USD_per_hr': t[1]} for a, t in agent_totals.items()})
    rec['unit_totals'] = {
        'n_units': len(unit_rows),
        'sum_purchase_cost_USD': _jsonable(sum(r['purchase_cost_USD'] or 0.0 for r in unit_rows)),
        'sum_installed_cost_USD': _jsonable(sum(r['installed_cost_USD'] or 0.0 for r in unit_rows)),
        'sum_installed_cost_USD_tea_cost_units_only': (
            None if cost_ids is None else _jsonable(sum(
                (r['installed_cost_USD'] or 0.0) for r in unit_rows if r['in_tea_cost_units']))),
        'sum_utility_cost_USD_per_hr': _jsonable(sum(
            r['utility_cost_USD_per_hr'] or 0.0 for r in unit_rows)),
    }
    # system.get_electricity_consumption()/production() return kWh PER YEAR
    # (system.operating_hours x power_utility.consumption / .production), not kW -- checked against the
    # BioSTEAM source. Unit-level values (kW) are summed separately below.
    elec_cons = c.get('system.get_electricity_consumption',
                      lambda: _jsonable(system.get_electricity_consumption()))
    elec_prod = c.get('system.get_electricity_production',
                      lambda: _jsonable(system.get_electricity_production()))
    rec['system_electricity'] = {
        'consumption_kWh_per_yr': elec_cons,
        'production_kWh_per_yr': elec_prod,
        # computed here (consumption - production); > 0 means net import
        'net_consumption_kWh_per_yr': (
            None if elec_cons is None or elec_prod is None
            else _jsonable(elec_cons - elec_prod)),
        'system_operating_hours_per_yr': c.attr(system, 'operating_hours', 'system'),
        'sum_unit_power_consumption_kW': _jsonable(sum(
            r['power_consumption_kW'] or 0.0 for r in unit_rows)),
        'sum_unit_power_production_kW': _jsonable(sum(
            r['power_production_kW'] or 0.0 for r in unit_rows)),
    }

    # ---- streams ---------------------------------------------------------------
    streams = c.get('system.streams', lambda: list(system.streams), [])
    stream_rows, comp_rows = [], []
    _sid = Counter(s.ID for s in streams)
    for sid, k in _sid.items():
        if k > 1 or sid == '':
            c.warn('streams', ValueError(
                f"stream ID {sid!r} appears {k} time(s); rows are also keyed by "
                f"'index' (position in system.streams) because IDs are not unique"))
    for s_index, s in enumerate(streams):
        where = f"stream[{s.ID}]"
        src = c.get(f'{where}.source', lambda s=s: None if s.source is None else s.source.ID)
        snk = c.get(f'{where}.sink', lambda s=s: None if s.sink is None else s.sink.ID)
        is_feed = c.get(f'{where}.isfeed', lambda s=s: bool(s.isfeed()))
        is_prod = c.get(f'{where}.isproduct', lambda s=s: bool(s.isproduct()))
        role = 'feed' if is_feed else ('product' if is_prod else 'internal')
        cost_hr = c.attr(s, 'cost', where)
        stream_rows.append({
            'index': s_index,
            'ID': s.ID,
            'source': src,
            'sink': snk,
            'role': role,
            'F_mass_kg_per_hr': c.attr(s, 'F_mass', where),
            'T_K': c.attr(s, 'T', where),
            'P_Pa': c.attr(s, 'P', where),
            'price_USD_per_kg': c.attr(s, 'price', where),
            'cost_or_sales_USD_per_hr': cost_hr,
            'annual_cost_or_sales_MM_USD': (
                None if (cost_hr is None or op_hours is None)
                else _jsonable(cost_hr * op_hours / 1e6)),
        })
        ids = c.get(f'{where}.chemicals', lambda s=s: list(s.chemicals.IDs), [])
        mass = c.get(f'{where}.mass', lambda s=s: [float(m) for m in s.mass], [])
        if len(ids) == len(mass):
            for cid, m in zip(ids, mass):
                if m and abs(m) > 1e-9:
                    comp_rows.append({'stream_index': s_index, 'stream': s.ID,
                                      'chemical': str(cid),
                                      'mass_kg_per_hr': _jsonable(m)})
        else:
            c.warn(where, ValueError(
                f"chemical ID count {len(ids)} != mass vector length {len(mass)}"))
    rec['streams'] = stream_rows
    rec['stream_components'] = comp_rows
    feed_sum = _jsonable(sum(
        r['annual_cost_or_sales_MM_USD'] or 0.0 for r in stream_rows if r['role'] == 'feed'))
    prod_sum = _jsonable(sum(
        r['annual_cost_or_sales_MM_USD'] or 0.0 for r in stream_rows if r['role'] == 'product'))
    tea_mat = tea_rec['results'].get('material_cost')
    tea_sales = tea_rec['results'].get('sales')
    rec['stream_totals'] = {
        'n_streams': len(stream_rows),
        'feed_cost_MM_USD_per_yr': feed_sum,
        'product_sales_MM_USD_per_yr': prod_sum,
        'tea_material_cost_MM_USD_per_yr': None if tea_mat is None else _jsonable(tea_mat / 1e6),
        'tea_sales_MM_USD_per_yr': None if tea_sales is None else _jsonable(tea_sales / 1e6),
        'tea_material_cost_minus_stream_feed_sum_MM_USD_per_yr': (
            None if tea_mat is None or feed_sum is None else _jsonable(tea_mat / 1e6 - feed_sum)),
        'tea_sales_minus_stream_product_sum_MM_USD_per_yr': (
            None if tea_sales is None or prod_sum is None else _jsonable(tea_sales / 1e6 - prod_sum)),
        'note': ("Streams priced through BioSTEAM utility prices (e.g. natural gas 'Fuel', "
                 "'Ash disposal', process / reverse-osmosis water) have stream.price = 0, so "
                 "their cost is inside the units' utility costs, not in stream cost; "
                 "BioSTEAM also adds unit-level inlet costs / outlet revenues to "
                 "material_cost / sales. The two difference rows above are mainly those, "
                 "plus any mismatch between system.feeds / system.products and the live "
                 "isfeed() / isproduct() roles recorded here."),
    }

    # ---- splice accounting check (ADDED 2026-10-09; read-only) --------------------
    # Verifies that the facilities (boiler-turbogenerator, cooling tower, chilled water,
    # process water) and the TEA still account for every unit's utilities after the live
    # splices. FAIL / ERROR findings are copied into the warnings list so they are printed
    # and land on the 'Warnings' sheet; the full list is on the 'SpliceAccounting' sheet.
    # Never raises (a problem is recorded as a warning) and never simulates.
    def _splice_accounting():
        from splice_accounting_check import check_facility_accounting
        return check_facility_accounting(system, tea=tea, verbose=False)
    acc = c.get('splice_accounting_check', _splice_accounting, None)
    rec['splice_accounting'] = _jsonable(acc)
    if acc is not None:
        for f in acc['findings']:
            if f['level'] in ('FAIL', 'ERROR'):
                c.warnings.append(f"splice_accounting {f['check']} [{f['level']}]: {f['message']}")

    rec['warnings'] = list(c.warnings)
    return rec


# ---------------------------------------------------------------------------
# Excel writer
# ---------------------------------------------------------------------------
def _write_xlsx(rec, path):
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    body = Font(name='Arial', size=12)
    head = Font(name='Arial', size=12, bold=True)
    wb = Workbook()
    wb.remove(wb.active)

    def sheet(name, header, rows):
        ws = wb.create_sheet(name[:31])
        ws.append(list(header))
        for r in rows:
            ws.append([_cell(v) for v in r])
        for row in ws.iter_rows():
            for cell in row:
                cell.font = body
                # openpyxl would store a string starting with '=' as a FORMULA; force text
                if isinstance(cell.value, str) and cell.value.startswith('='):
                    cell.data_type = 's'
        for cell in ws[1]:
            cell.font = head
        ws.freeze_panes = 'A2'
        for i, col in enumerate(ws.columns, start=1):
            width = max((len(str(c.value)) for c in col if c.value is not None), default=8)
            ws.column_dimensions[get_column_letter(i)].width = min(max(width + 2, 10), 70)
        return ws

    def _cell(v):
        if isinstance(v, (list, dict)):
            v = json.dumps(v)
        if isinstance(v, str):
            v = ILLEGAL_CHARACTERS_RE.sub('', v)   # control chars make openpyxl raise
        return v

    meta = rec['meta']
    sheet('Run', ('item', 'value'),
          [(k, v) for k, v in meta.items() if k != 'versions']
          + [(f'version: {k}', v) for k, v in meta['versions'].items()])
    sheet('Flags', ('flag', 'value'), list(rec['flags'].items()))
    sheet('KPIs', ('kpi', 'value'), list(rec['kpis'].items()))
    settings_rows = list(rec['settings'].items())
    settings_rows += [(f'stream_utility_price[{k}] USD/kg', v)
                      for k, v in rec['stream_utility_prices_USD_per_kg'].items()]
    sheet('Settings', ('item', 'value'), settings_rows)
    sheet('Heat agents', ('kind', 'ID', 'regeneration_price_USD_per_kmol',
                          'heat_transfer_price_USD_per_kJ', 'T_K'),
          [(a['kind'], a['ID'], a['regeneration_price_USD_per_kmol'],
            a['heat_transfer_price_USD_per_kJ'], a['T_K'])
           for a in rec['heat_utility_agents']])
    tea = rec['tea']
    sheet('TEA', ('group', 'item', 'value'),
          [('class', 'class', tea['class'])]
          + [('input', k, v) for k, v in tea['inputs'].items()]
          + [('result', k, v) for k, v in tea['results'].items()]
          + [('derived', 'operating_hours_per_year', tea['operating_hours_per_year'])]
          + [('unit totals', k, v) for k, v in rec['unit_totals'].items()]
          + [('stream totals', k, v) for k, v in rec['stream_totals'].items()]
          + [('electricity', k, v) for k, v in rec['system_electricity'].items()]
          + [('heat utility by agent', f'{a} {k}', v)
             for a, d in rec['heat_utility_totals_by_agent'].items() for k, v in d.items()])
    sheet('Units', ('ID', 'class', 'line', 'in_tea_cost_units', 'purchase_cost_USD',
                    'installed_cost_USD', 'utility_cost_USD_per_hr',
                    'power_consumption_kW', 'power_production_kW', 'heat_utilities'),
          [(u['ID'], u['class'], u['line'], u['in_tea_cost_units'], u['purchase_cost_USD'],
            u['installed_cost_USD'], u['utility_cost_USD_per_hr'],
            u['power_consumption_kW'], u['power_production_kW'], u['heat_utilities'])
           for u in rec['units']])
    sheet('Unit design', ('unit', 'item', 'value'),
          [(d['unit'], d['item'], d['value']) for d in rec['unit_design_results']])
    sheet('Streams', ('index', 'ID', 'source', 'sink', 'role', 'F_mass_kg_per_hr', 'T_K', 'P_Pa',
                      'price_USD_per_kg', 'cost_or_sales_USD_per_hr',
                      'annual_cost_or_sales_MM_USD'),
          [(s['index'], s['ID'], s['source'], s['sink'], s['role'], s['F_mass_kg_per_hr'], s['T_K'],
            s['P_Pa'], s['price_USD_per_kg'], s['cost_or_sales_USD_per_hr'],
            s['annual_cost_or_sales_MM_USD']) for s in rec['streams']])
    sheet('Stream components', ('stream_index', 'stream', 'chemical', 'mass_kg_per_hr'),
          [(r['stream_index'], r['stream'], r['chemical'], r['mass_kg_per_hr'])
           for r in rec['stream_components']])
    sheet('Unit type counts', ('class', 'count'), list(rec['unit_type_counts'].items()))
    sheet('Warnings', ('warning',), [(w,) for w in rec['warnings']])
    _acc = rec.get('splice_accounting') or {}
    sheet('SpliceAccounting', ('check', 'level', 'message'),
          [(f['check'], f['level'], f['message']) for f in _acc.get('findings', [])])
    wb.save(path)


def record_baseline(label, system, tea, out_dir, flags=None, kpis=None, script=None):
    """Collect and write ``baseline_record_<label>.json`` and ``.xlsx`` into out_dir.

    Returns ``{'json': Path, 'xlsx': Path, 'n_warnings': int}``.
    """
    rec = collect_baseline(label, system, tea, flags=flags, kpis=kpis, script=script)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"baseline_record_{_safe_label(label)}"
    json_path = out_dir / f"{stem}.json"
    xlsx_path = out_dir / f"{stem}.xlsx"
    with open(json_path, 'w', encoding='utf-8') as fh:
        json.dump(rec, fh, indent=2)
    _write_xlsx(rec, xlsx_path)
    n_warn = len(rec['warnings'])
    print(f"  [baseline_record] wrote {json_path}")
    print(f"  [baseline_record] wrote {xlsx_path}")
    print(f"  [baseline_record] {len(rec['units'])} units, {len(rec['streams'])} streams, "
          f"{n_warn} warning(s)" + (" -- read the 'Warnings' sheet" if n_warn else ""))
    for w in rec['warnings'][:10]:
        print(f"    WARNING: {w}")
    if n_warn > 10:
        print(f"    ... {n_warn - 10} more in the Warnings sheet")
    _acc = rec.get('splice_accounting')
    if _acc is None:
        print("  [splice accounting check] did not run (see Warnings).")
    else:
        print(f"  [splice accounting check] {_acc['n_fail']} FAIL, {_acc['n_error']} ERROR, "
              f"{_acc['n_warn']} WARN -- full list on the 'SpliceAccounting' sheet")
        for f in _acc['findings']:
            if f['level'] in ('FAIL', 'ERROR', 'WARN'):
                print(f"    [{f['level']}] {f['check']}: {f['message']}")
    return {'json': json_path, 'xlsx': xlsx_path, 'n_warnings': n_warn}
