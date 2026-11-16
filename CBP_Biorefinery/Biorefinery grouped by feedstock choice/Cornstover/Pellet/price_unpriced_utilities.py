#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
price_unpriced_utilities.py
===========================

READ-ONLY. Reports what each utility agent in a saved baseline record costs
now, and what it would cost if the unpriced agents were given a price.

It reads a baseline_record_*.json or .xlsx that baseline_record.py already
wrote. It does NOT build, simulate or modify the biorefinery, and it does not
change any price -- it only shows the arithmetic, so the decision to edit the
model stays a separate, deliberate step.

Why this is needed
------------------
BioSTEAM charges a heat utility as (biosteam/_heat_utility.py:704):

    cost = heat_transfer_price * abs(duty) + regeneration_price * F_mol

An agent created with neither price therefore serves its whole duty for free.
In the corn stover ETJ build two such agents exist:

  cbp_etj_furnace      Methane=1, T=1500 K, T_limit=450 K, eff 0.85
                       (cbp_etj_biorefinery_cornstover_kubis.py:1318-1327)
  cbp_etj_refrigerant  Ethylene=1, T=170 K, T_limit=None, phase 'l',
                       no efficiency given, so it defaults to 1.0
                       (cbp_etj_biorefinery_cornstover_kubis.py:1342-1350)

Both are added with no regeneration_price and no heat_transfer_price.

Which price field to use, and why not the other one
---------------------------------------------------
The furnace sets T_limit, so biosteam/_heat_utility.py:682-698 takes the
SENSIBLE-heat path and F_mol is the flow of methane GAS COOLING from 1500 K to
the outlet temperature -- a heat-carrier flow, not a fuel combustion rate. At
the duties in these records that carrier flow is roughly 790 kmol/hr against
about 68 kmol/hr of fuel actually burned, so a natural-gas USD/kmol figure in
regeneration_price would overcharge by more than a factor of ten. Use
heat_transfer_price, which multiplies duty directly.

IMPORTANT, and the easy mistake here: the duty in the record is HeatUtility.duty
(baseline_record.py:238 reads float(h.duty)), and _heat_utility.py:681 defines
duty = unit_duty / heat_transfer_efficiency. The recorded duty is therefore
ALREADY grossed up by the agent's efficiency. Do not divide by the efficiency
again -- this script does not, and the cost formula above does not either.
Independently checkable without baseline_record.py: _heat_utility.py:703 sets
self.duty = duty, and Unit.net_duty (biosteam/_unit.py:412) sums the same
attribute, which is what the records' heat-exchanger areas reproduce.

Usage
------
::

    python price_unpriced_utilities.py --record <baseline_record_*.json|xlsx>
    python price_unpriced_utilities.py --record <...> --cost-year 2019
    python price_unpriced_utilities.py --record <...> --refrigerant-price 6e-5
    python price_unpriced_utilities.py --record <...> --out deltas.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys

# Natural gas prices already established elsewhere in this project, with their
# sources, so this script does not invent one:
#   2019 Kubis basis: TEA_Economics_6.22.23.xlsm OPEX!B8-B9, via
#     cbp_etj_biorefinery_cornstover_kubis.py:233
#   2024 basis: MHHNGSP 2024 annual avg, via parameters.py:90
GAS_PRICE_USD_PER_KG = {'2019': 0.127214388, '2024': 0.1099}

# Fuel heating value used to turn a USD/kg fuel price into USD/kJ of fired
# heat. This is a HIGHER heating value, not a lower one: pellet_train.py:478
# defines NG_HHV_MJ_KG = 52.2 and its note at :475 reads "NG HHV ~= 52.2 MJ/kg
# (methane-dominated pipeline gas)". An HHV denominator is also the CONSISTENT
# choice here, because both USD/kg prices above were themselves converted on an
# HHV basis: cbp_etj_biorefinery_cornstover_kubis.py:216-217 names 22,500 Btu/lb
# (= 52,335 kJ/kg) and parameters.py:91 implies 52,887 kJ/kg. For reference, a
# genuine pipeline-gas LHV is nearer 47,000-48,000 kJ/kg (methane's own LHV is
# 50,030 kJ/kg), and using one would raise every cost below by about 11%.
GAS_HHV_KJ_PER_KG = 52_200.0

# Heat-rejection temperature for the Carnot floor on low-temperature
# refrigeration. THIS IS AN ASSUMPTION, not a project value: 303.15 K is a
# conventional ambient-sink figure. The records' own cooling_water agent sits
# at 301.15 K. The floor scales with it, so change it with --sink-T and see.
DEFAULT_SINK_T_K = 303.15

# Agents this project adds with no price of any kind. Verified by reading the
# two constructor calls cited in the module docstring.
UNPRICED_PROJECT_AGENTS = ('cbp_etj_furnace', 'cbp_etj_refrigerant')

# ASTM D7566 Annex A5 ATJ-SPK density midpoint, as parameters.py:56 and :51.
SAF_KG_PER_GAL = 0.755 * 3.78541

# Facilities that are supposed to carry a utility's cost instead of the agent.
# Section 2 reads these out of the record rather than assuming they do.
COST_CARRYING_FACILITIES = {
    'BT': 'boiler/turbogenerator -- should show a fuel utility cost',
    'CT': 'cooling tower -- should show installed cost and fan power',
    'CWP': 'chilled water package -- should show installed cost and power',
    'PWC': 'process water center',
}

UNIT_FIELDS = ('ID', 'class', 'installed_cost_USD', 'utility_cost_USD_per_hr',
               'power_consumption_kW', 'power_production_kW')


def _read_json_record(path):
    try:
        with open(path, encoding='utf-8') as fh:
            rec = json.load(fh)
    except ValueError as exc:
        raise SystemExit(
            f"{os.path.basename(path)} is not valid JSON ({exc}). If this is a "
            f"partially written record, re-record it, or point --record at the "
            f".xlsx instead.")
    if not isinstance(rec, dict):
        raise SystemExit(f"{os.path.basename(path)} is JSON but not an object.")
    agents = []
    for a in rec.get('heat_utility_agents', ()):
        agents.append({
            'kind': a.get('kind'),
            'ID': a.get('ID'),
            'regeneration_price': a.get('regeneration_price_USD_per_kmol'),
            'heat_transfer_price': a.get('heat_transfer_price_USD_per_kJ'),
            'T': a.get('T_K'),
        })
    totals, process, facility, facility_duty = {}, {}, {}, {}
    absduty = {}
    facility_ids = set(COST_CARRYING_FACILITIES)
    for u in rec.get('units', ()):
        uid = u.get('ID')
        is_facility = uid in facility_ids
        bucket = facility if is_facility else process
        for h in (u.get('heat_utilities') or ()):
            aid = h.get('agent')
            if aid is None:
                continue
            duty = h.get('duty_kJ_per_hr') or 0.0
            bucket[aid] = bucket.get(aid, 0.0) + duty
            absduty[aid] = absduty.get(aid, 0.0) + abs(duty)
            if is_facility:
                facility_duty[uid] = facility_duty.get(uid, 0.0) + abs(duty)
    for aid, t in (rec.get('heat_utility_totals_by_agent') or {}).items():
        totals[aid] = {'duty': t.get('duty_kJ_per_hr') or 0.0,
                       'cost': t.get('cost_USD_per_hr') or 0.0,
                       'absduty': absduty.get(aid, 0.0)}
    units = [{k: u.get(k) for k in UNIT_FIELDS} for u in rec.get('units', ())]
    return {'agents': agents, 'totals': totals, 'process': process,
            'facility': facility, 'facility_duty': facility_duty,
            'units': units, 'parse_failures': 0,
            'kpis': rec.get('kpis') or {},
            'flags': rec.get('flags') or {},
            'meta': rec.get('meta') or {},
            'tea': rec.get('tea') or {},
            'settings': rec.get('settings') or {}}


def _rows(ws):
    return list(ws.iter_rows(values_only=True))


def _read_xlsx_record(path):
    try:
        import openpyxl
    except ImportError:
        raise SystemExit(
            "openpyxl is needed to read an .xlsx record. Either install it or "
            "point --record at the .json sidecar baseline_record.py writes "
            "alongside it.")
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    names = set(wb.sheetnames)
    for required in ('Heat agents', 'Units'):
        if required not in names:
            raise SystemExit(
                f"{os.path.basename(path)} has no {required!r} sheet; sheets "
                f"present: {sorted(names)}. This does not look like a "
                f"baseline_record workbook.")

    agents = []
    for row in _rows(wb['Heat agents'])[1:]:
        if not row or row[1] is None:
            continue
        agents.append({'kind': row[0], 'ID': row[1],
                       'regeneration_price': row[2],
                       'heat_transfer_price': row[3],
                       'T': row[4]})

    unit_rows = _rows(wb['Units'])
    header = [str(c) if c is not None else '' for c in (unit_rows[0] or ())]
    idx = {name: header.index(name) for name in UNIT_FIELDS if name in header}
    if 'ID' not in idx:
        raise SystemExit(
            f"the 'Units' sheet has no 'ID' column; header was {header}.")

    totals, process, facility, units = {}, {}, {}, []
    facility_duty = {}
    n_parsed = n_failed = 0
    facility_ids = set(COST_CARRYING_FACILITIES)
    for row in unit_rows[1:]:
        if not row:
            continue
        uid = row[idx['ID']] if idx['ID'] < len(row) else None
        units.append({k: (row[i] if i < len(row) else None)
                      for k, i in idx.items()})
        is_facility = uid in facility_ids
        bucket = facility if is_facility else process
        for cell in row:
            if not (isinstance(cell, str) and cell.startswith('[{')
                    and 'agent' in cell):
                continue
            try:
                hus = json.loads(cell)
            except (ValueError, TypeError) as exc:
                n_failed += 1
                print(f"  [n/a] unit {uid!r}: could not parse its "
                      f"heat_utilities cell: {type(exc).__name__}: {exc}")
                continue
            n_parsed += 1
            for h in hus:
                aid = h.get('agent')
                if aid is None:
                    continue
                duty = h.get('duty_kJ_per_hr') or 0.0
                t = totals.setdefault(aid, {'duty': 0.0, 'cost': 0.0,
                                            'absduty': 0.0})
                t['duty'] += duty
                t['absduty'] += abs(duty)
                t['cost'] += h.get('cost_USD_per_hr') or 0.0
                bucket[aid] = bucket.get(aid, 0.0) + duty
                if is_facility:
                    facility_duty[uid] = (facility_duty.get(uid, 0.0)
                                          + abs(duty))
    if not n_parsed:
        raise SystemExit(
            "No heat_utilities cell could be read from the 'Units' sheet, so "
            "there is nothing to price. Check that this record was written by "
            "a baseline_record.py version that serializes heat utilities.")

    def _pairs(sheet):
        """Read a sheet as {item: value}.

        Two shapes occur in these records: two columns (item, value), and
        three columns (group, item, value) -- the TEA sheet is the latter,
        written by baseline_record.py:450 as ('group', 'item', 'value'). Key on
        the second-to-last column so both work; a two-column read of a
        three-column sheet would silently key on the group and lose every
        value.
        """
        out = {}
        if sheet not in names:
            return out
        rows = _rows(wb[sheet])
        header = [c for c in (rows[0] or ()) if c is not None]
        wide = len(header) >= 3
        for row in rows[1:]:
            if not row:
                continue
            key_i, val_i = (1, 2) if wide else (0, 1)
            if len(row) <= val_i or row[key_i] is None:
                continue
            out[str(row[key_i])] = row[val_i]
        return out

    return {'agents': agents, 'totals': totals, 'process': process,
            'facility': facility, 'facility_duty': facility_duty,
            'units': units, 'parse_failures': n_failed,
            'kpis': _pairs('KPIs'), 'flags': _pairs('Flags'),
            'meta': _pairs('Run'), 'tea': _pairs('TEA'),
            'settings': _pairs('Settings')}


def _fmt(x, width=14, prec=6):
    if x is None:
        return 'n/a'.rjust(width)
    if isinstance(x, (int, float)):
        if x and abs(x) < 1e-3:
            return f"{x:>{width}.{prec}e}"
        return f"{x:>{width},.{prec}g}"
    return str(x).rjust(width)


def _T(x, width=8):
    """Temperatures, with no thousands separator (1500 K, not 1,500 K)."""
    if x is None:
        return 'n/a'.rjust(width)
    try:
        return f"{float(x):>{width}.2f}"
    except (TypeError, ValueError):
        return str(x).rjust(width)


def main():
    ap = argparse.ArgumentParser(
        description="Report current and proposed utility-agent costs from a "
                    "saved baseline record. Read-only.")
    ap.add_argument('--record', required=True,
                    help="path to a baseline_record_*.json or .xlsx")
    ap.add_argument('--cost-year', default=None, choices=('2019', '2024'),
                    help="which natural gas price to use for the furnace. "
                         "Default: read the record's own cost_year flag.")
    ap.add_argument('--gas-price', type=float, default=None,
                    help="natural gas price in USD/kg, overriding --cost-year.")
    ap.add_argument('--gas-hhv', type=float, default=GAS_HHV_KJ_PER_KG,
                    help=f"fuel HIGHER heating value in kJ/kg for the furnace "
                         f"(default {GAS_HHV_KJ_PER_KG:,.0f}, from "
                         f"pellet_train.py:478). HHV is the consistent basis "
                         f"because the USD/kg prices were converted on it; see "
                         f"the module docstring.")
    ap.add_argument('--refrigerant-price', type=float, default=None,
                    help="heat_transfer_price for cbp_etj_refrigerant in "
                         "USD/kJ. Default: a Carnot FLOOR scaled from the "
                         "coldest priced cold agent in the record. Replace it "
                         "with an Ulrich and Vasudevan refrigeration figure.")
    ap.add_argument('--sink-T', type=float, default=DEFAULT_SINK_T_K,
                    help=f"heat-rejection temperature in K for the Carnot "
                         f"floor (default {DEFAULT_SINK_T_K}, an assumption).")
    ap.add_argument('--operating-hours', type=float, default=None,
                    help="hours per year for annualizing. Default: the "
                         "record's own TEA operating_hours_per_year, else "
                         "derived from its SAF KPIs, else 8410.")
    ap.add_argument('--out', default=None,
                    help="also write the per-agent table to this CSV path, "
                         "with columns: agent, kind, T_K, duty_kJ_per_hr, "
                         "current_price, current_USD_per_hr, proposed_price, "
                         "proposed_USD_per_hr, delta_USD_per_hr, "
                         "delta_USD_per_yr, basis.")
    args = ap.parse_args()

    path = args.record
    if not os.path.isfile(path):
        raise SystemExit(f"no such file: {path}")
    ext = os.path.splitext(path)[1].lower()
    if ext == '.json':
        rec = _read_json_record(path)
    elif ext in ('.xlsx', '.xlsm'):
        rec = _read_xlsx_record(path)
    else:
        raise SystemExit(f"--record must be .json or .xlsx, got {ext!r}")

    incomplete = rec['parse_failures'] > 0
    warn = ('  *** INCOMPLETE: %d heat_utilities cell(s) failed to parse, so '
            'the duties and\n  costs below are missing those units. '
            'Treat every figure as a lower bound.'
            % rec['parse_failures']) if incomplete else ''

    # ------------------------------------------------------------------
    print("=" * 78)
    print("RECORD")
    print("=" * 78)
    print(f"  file         : {os.path.basename(path)}")
    for key in ('label', 'recorded_at_local', 'version: biosteam'):
        if key in rec['meta']:
            print(f"  {key:13s}: {rec['meta'][key]}")
    for key in ('product', 'cost_year', 'build_etj', 'configuration',
                'pellet_scenario', 'tier_b_applied'):
        if key in rec['flags']:
            print(f"  {key:13s}: {rec['flags'][key]}")
    if warn:
        print(warn)

    cost_year = args.cost_year or str(rec['flags'].get('cost_year') or '2024')
    if cost_year not in GAS_PRICE_USD_PER_KG:
        raise SystemExit(
            f"cost_year {cost_year!r} has no gas price in this script; pass "
            f"--gas-price explicitly.")
    gas_price = args.gas_price if args.gas_price is not None \
        else GAS_PRICE_USD_PER_KG[cost_year]

    hours, hours_note = args.operating_hours, 'from --operating-hours'
    if hours is None:
        rec_hours = rec['tea'].get('operating_hours_per_year')
        gal = rec['kpis'].get('SAF_gal_per_yr')
        kg_hr = rec['kpis'].get('SAF_kg_per_hr')
        if rec_hours:
            hours = float(rec_hours)
            hours_note = "the record's own tea.operating_hours_per_year"
        elif gal and kg_hr:
            hours = gal / (kg_hr / SAF_KG_PER_GAL)
            hours_note = (f"derived from the record's SAF KPIs: SAF_gal_per_yr "
                          f"/ (SAF_kg_per_hr / {SAF_KG_PER_GAL:.5f} kg/gal)")
        else:
            hours = 8410.0
            hours_note = ("8410 default (Lynd et al. 2017 Table S.1); this "
                          "record stated no operating hours")
    print(f"  operating hr : {hours:,.1f}  ({hours_note})")

    # ------------------------------------------------------------------
    print("\n" + "=" * 78)
    print("1. AGENTS AS THE RECORD HAS THEM, WITH THE NET DUTY THEY CARRY")
    print("=" * 78)
    print("  Net duty sums every unit, facilities included, so an agent whose")
    print("  consumers are exactly offset by its producing facility nets to ~0.")
    print("  The process and facility columns are shown separately for that")
    print("  reason. Cost follows the net, which is what the TEA charges.\n")
    print(f"  {'agent':26s} {'kind':8s} {'T (K)':>8s} "
          f"{'process':>11s} {'facility':>11s} {'net':>10s} "
          f"{'regen $/kmol':>13s} {'htp $/kJ':>13s} {'$/hr':>10s}")
    print(f"  {'':26s} {'':8s} {'':>8s} {'GJ/hr':>11s} {'GJ/hr':>11s} "
          f"{'GJ/hr':>10s}")
    by_id = {a['ID']: a for a in rec['agents']}
    seen = set()
    for a in rec['agents']:
        aid = a['ID']
        t = rec['totals'].get(aid, {'duty': 0.0, 'cost': 0.0})
        seen.add(aid)
        print(f"  {str(aid):26s} {str(a['kind'] or ''):8s} {_T(a['T'])} "
              f"{rec['process'].get(aid, 0.0) / 1e6:>11,.2f} "
              f"{rec['facility'].get(aid, 0.0) / 1e6:>11,.2f} "
              f"{t['duty'] / 1e6:>10,.2f} "
              f"{_fmt(a['regeneration_price'], 13)} "
              f"{_fmt(a['heat_transfer_price'], 13)} {t['cost']:>10,.2f}")
    orphan = sorted(set(rec['totals']) - seen)
    for aid in orphan:
        t = rec['totals'][aid]
        print(f"  {aid:26s} {'?':8s} {'?':>8s} "
              f"{rec['process'].get(aid, 0.0) / 1e6:>11,.2f} "
              f"{rec['facility'].get(aid, 0.0) / 1e6:>11,.2f} "
              f"{t['duty'] / 1e6:>10,.2f} {'?':>13s} {'?':>13s} "
              f"{t['cost']:>10,.2f}")
    if orphan:
        print(f"\n  WARNING: {len(orphan)} agent(s) carry duty but are absent "
              f"from the record's\n  agent list, so their current prices are "
              f"unknown here: {orphan}")

    # ------------------------------------------------------------------
    print("\n" + "=" * 78)
    print("2. WHICH AGENTS ARE UNPRICED, AND WHETHER A FACILITY PAYS INSTEAD")
    print("=" * 78)
    if not rec['agents']:
        print("  *** This record lists NO utility agents at all, so nothing "
              "here can be\n  checked. That is a problem with the record, not "
              "a finding about prices.")
    unpriced = []
    for a in rec['agents']:
        if not a['regeneration_price'] and not a['heat_transfer_price']:
            duty = rec['totals'].get(a['ID'], {'duty': 0.0})['duty']
            unpriced.append((a, duty))
    if rec['agents'] and not unpriced:
        print("  Every agent in this record carries a price.")
    for a, duty in sorted(unpriced, key=lambda t: -abs(t[1])):
        proc = rec['process'].get(a['ID'], 0.0)
        flag = ''
        if a['ID'] in UNPRICED_PROJECT_AGENTS:
            flag = '  <== added by this project with no price'
        print(f"  {str(a['ID']):26s} T={_T(a['T'])} K  "
              f"process={proc / 1e6:>10,.2f} GJ/hr  net={duty / 1e6:>10,.2f} "
              f"GJ/hr{flag}")

    print("\n  An unpriced agent need not be a bug: a facility unit can hold "
          "the cost\n  instead. So here is what the facilities in THIS record "
          "actually show.\n")
    units_by_id = {u.get('ID'): u for u in rec['units']}
    print(f"  {'facility':6s} {'class':30s} {'installed $':>15s} "
          f"{'utility $/hr':>13s} {'kW used':>10s} {'kW made':>10s}")
    suspect, unknown = [], []
    for fid, what in COST_CARRYING_FACILITIES.items():
        u = units_by_id.get(fid)
        if u is None:
            continue
        inst = u.get('installed_cost_USD')
        util = u.get('utility_cost_USD_per_hr')
        used = u.get('power_consumption_kW')
        made = u.get('power_production_kW')
        print(f"  {fid:6s} {str(u.get('class'))[:30]:30s} "
              f"{_fmt(inst, 15)} {_fmt(util, 13)} {_fmt(used, 10)} "
              f"{_fmt(made, 10)}")
        # Only an essentially-zero INSTALLED COST is unambiguous evidence that
        # a facility is not carrying its cost. Zero power consumption is normal
        # for a turbogenerator, and a facility can legitimately have no utility
        # cost of its own, so neither of those alone is flagged.
        handled = rec['facility_duty'].get(fid, 0.0)
        if inst is None:
            unknown.append((fid, 'its installed cost is not in this record'))
        elif abs(inst) < 1.0 and handled > 1e3:
            others = [n for n, v in (('utility cost', util), ('kW used', used))
                      if v is not None and abs(v) < 1.0]
            suspect.append((fid, what, others, handled))
        elif abs(inst) < 1.0 and incomplete:
            unknown.append(
                (fid, 'its installed cost is ~0 and a heat_utilities cell '
                      'failed to parse, so whether it handles duty is unknown'))
    print("\n  A facility with no installed cost is flagged only when it is "
          "also actually\n  handling duty; one sized at zero because it has "
          "nothing to do is fine.")
    for fid, what, others, handled in suspect:
        amount = (f"{handled / 1e6:,.2f} GJ/hr" if handled >= 1e4
                  else f"{handled:,.0f} kJ/hr")
        print(f"\n  *** {fid} ({what})")
        print(f"      is handling {amount} of duty, yet it")
        print(f"      has an installed cost of essentially zero"
              + (f", and also no {', no '.join(others)}" if others else "")
              + ".")
        print(f"      So it is NOT carrying a cost. Any duty its agent serves "
              f"is free in this\n      record. That is a finding about the "
              f"model, separate from the two agents\n      this script prices, "
              f"and probably a larger one.")
    for fid, why in unknown:
        print(f"\n  ??? {fid}: CANNOT TELL -- {why}. Check it by hand; do not "
              f"read this\n      as a pass.")
    if 'installed_cost_USD' not in {k for u in rec['units'] for k in u}:
        print("\n  ??? CANNOT TELL for any facility: this record carries no "
              "installed_cost_USD\n      column at all, so nothing above was "
              "actually checked.")
    elif not suspect and not unknown:
        print("\n  Every facility above has a real installed cost, so an "
              "unpriced agent whose\n  duty that facility produces is "
              "accounted for.")
    elif not suspect and unknown:
        print("\n  No facility was shown to be uncosted, but the ??? entries "
              "above were not\n  checked, so this is not a clean pass.")

    # ------------------------------------------------------------------
    print("\n" + "=" * 78)
    print("3. PROPOSED PRICES AND THEIR DERIVATION")
    print("=" * 78)
    proposed = {}

    furnace_htp = gas_price / args.gas_hhv
    proposed['cbp_etj_furnace'] = (
        furnace_htp,
        f"natural gas {gas_price:.9g} USD/kg ({cost_year} basis) / "
        f"{args.gas_hhv:,.0f} kJ/kg HHV")
    print(f"  cbp_etj_furnace     heat_transfer_price = "
          f"{furnace_htp:.6e} USD/kJ")
    print(f"      = {proposed['cbp_etj_furnace'][1]}")
    print("      Fuel cost only. It does NOT include the fired heater's")
    print("      capital or O&M, and a 57 GJ/hr (16 MW) fired heater is a real")
    print("      multi-million-dollar item. Check whether the ETJ module")
    print("      already carries a furnace cost item; if not, the honest fix is")
    print("      a real fired-heater unit with its own fuel stream, and this")
    print("      agent price is a labeled stopgap for a sensitivity table.")
    print("      The recorded duty already contains the agent's")
    print("      heat_transfer_efficiency, so it is NOT applied again here.")
    print("      That assumes the 0.85 at kubis.py:1326 is the furnace's")
    print("      thermal efficiency. Nothing at that line says so; if it is")
    print("      only an agent-to-process transfer efficiency, the fuel bill is")
    print("      higher than this.")

    ref_id = 'cbp_etj_refrigerant'
    ref_agent = by_id.get(ref_id)
    if args.refrigerant_price is not None:
        proposed[ref_id] = (args.refrigerant_price,
                            'given with --refrigerant-price')
    elif ref_agent is None:
        proposed[ref_id] = (None, f'{ref_id} is not in this record')
    else:
        T_ref = ref_agent.get('T')
        cold = [a for a in rec['agents']
                if a['ID'] != ref_id and a['heat_transfer_price']
                and a['T'] and a['T'] < args.sink_T]
        if not T_ref or T_ref >= args.sink_T:
            proposed[ref_id] = (
                None, f'{ref_id} is at T={T_ref} K, not below the '
                      f'{args.sink_T} K sink, so no Carnot floor applies')
        elif not cold:
            proposed[ref_id] = (
                None, 'no OTHER priced cold agent below the sink temperature '
                      'was found, so no floor could be scaled')
        else:
            base = min(cold, key=lambda a: a['T'])
            T_b = base['T']
            margin = args.sink_T - T_b
            if margin < 5.0:
                proposed[ref_id] = (
                    None, f"reference agent {base['ID']} at {T_b} K is within "
                          f"{margin:.2f} K of the {args.sink_T} K sink, so the "
                          f"Carnot ratio is numerically meaningless; pass "
                          f"--refrigerant-price or a different --sink-T")
            else:
                cop_b = T_b / margin
                cop_r = T_ref / (args.sink_T - T_ref)
                ratio = cop_b / cop_r
                proposed[ref_id] = (
                    base['heat_transfer_price'] * ratio,
                    f"Carnot FLOOR: {base['ID']} "
                    f"{base['heat_transfer_price']:.6e} USD/kJ at "
                    f"{T_b:.2f} K, scaled by COP ratio {ratio:.3f} to "
                    f"{T_ref:.2f} K against a {args.sink_T:.2f} K sink")
    ref_price, ref_basis = proposed[ref_id]
    print(f"\n  {ref_id} heat_transfer_price = "
          f"{'n/a' if ref_price is None else format(ref_price, '.6e')} USD/kJ")
    print(f"      = {ref_basis}")
    print("      A FLOOR, not an estimate: refrigeration at this temperature")
    print("      needs a cascade cycle, which costs more per unit than Carnot")
    print("      work implies, and this covers no compressor capital either.")
    print("      Replace it with an Ulrich and Vasudevan refrigeration figure")
    print("      before quoting. There is no spot market for refrigeration.")

    # ------------------------------------------------------------------
    print("\n" + "=" * 78)
    print("4. WHAT CHANGES")
    print("=" * 78)
    print(f"  {'agent':26s} {'charged GJ/hr':>14s} {'now $/hr':>11s} "
          f"{'then $/hr':>11s} {'delta $/hr':>11s} {'delta $M/yr':>12s}")
    print("  'charged' is the sum of absolute per-utility duties, which is "
          "what biosteam\n  bills; it differs from the net in section 1 "
          "wherever a facility offsets a\n  process consumer.\n")
    rows_out, total_delta, skipped = [], 0.0, []
    for aid, (price, basis) in proposed.items():
        a = by_id.get(aid)
        if a is None:
            print(f"  {aid:26s} not in this record -- skipped")
            skipped.append(f'{aid} (absent from the record)')
            continue
        duty = rec['totals'].get(aid, {'duty': 0.0})['duty']
        now = rec['totals'].get(aid, {'cost': 0.0})['cost']
        if price is None:
            print(f"  {aid:26s} "
                  f"{rec['totals'].get(aid, {}).get('absduty', abs(duty)) / 1e6:>14,.2f} "
                  f"{now:>11,.2f} {'n/a':>11s} {'n/a':>11s} {'n/a':>12s}")
            skipped.append(f'{aid} (no price could be proposed)')
            continue
        # cost = heat_transfer_price * abs(duty) + regeneration_price * F_mol
        # (biosteam/_heat_utility.py:704), charged PER UTILITY, so the cost of
        # an agent is sum(htp * abs(duty_i)) + sum(regen * F_mol_i). F_mol is
        # not in the record, but the regeneration term can be recovered as a
        # residual from the recorded cost, so changing only
        # heat_transfer_price preserves it exactly. The sum of ABSOLUTE
        # per-utility duties is used, not abs(net): for an agent whose
        # utilities have mixed signs -- which is every agent whose producing
        # facility offsets its consumers here -- those two differ, and only
        # the first matches what biosteam charged.
        htp_now = a['heat_transfer_price'] or 0.0
        absduty_a = rec['totals'].get(aid, {}).get('absduty')
        if absduty_a is None:
            absduty_a = abs(duty)
        regen_contribution = now - htp_now * absduty_a
        then = price * absduty_a + regen_contribution
        delta = then - now
        total_delta += delta
        print(f"  {aid:26s} {absduty_a / 1e6:>14,.2f} {now:>11,.2f} "
              f"{then:>11,.2f} {delta:>11,.2f} "
              f"{delta * hours / 1e6:>12,.3f}")
        rows_out.append({
            'agent': aid, 'kind': a['kind'], 'T_K': a['T'],
            'duty_kJ_per_hr': duty, 'current_price': htp_now,
            'current_USD_per_hr': now, 'proposed_price': price,
            'proposed_USD_per_hr': then, 'delta_USD_per_hr': delta,
            'delta_USD_per_yr': delta * hours, 'basis': basis})

    print(f"\n  TOTAL added operating cost: ${total_delta:,.2f}/hr = "
          f"${total_delta * hours / 1e6:,.3f}M/yr")
    if skipped:
        print(f"  This total EXCLUDES: {'; '.join(skipped)}.")
    if incomplete:
        print("  It also excludes the units whose heat_utilities failed to "
              "parse (see above).")
    if suspect:
        print(f"  It does NOT include the zero-cost facilities flagged in "
              f"section 2 "
              f"({', '.join(f for f, _, _, _ in suspect)}), which are a "
              f"separate and\n  probably larger problem.")

    gal = rec['kpis'].get('SAF_gal_per_yr')
    if gal:
        per_gal = total_delta * hours / gal
        mssp = rec['kpis'].get('MSSP_USD_per_gal')
        print(f"\n  LOWER BOUND on the MSSP effect: ${per_gal:,.4f}/gal"
              + (f" on the record's ${mssp:,.4f}/gal "
                 f"({per_gal / mssp:.1%})" if mssp else ""))
        print("    Fuel and shaft work only: no fired-heater or refrigeration")
        print("    capital or O&M, which would add to it. The refrigerant term")
        print("    is a Carnot floor. It is a pass-through at constant capital,")
        print("    not a re-solved MSSP. Do not quote it without a rerun.")

    # ------------------------------------------------------------------
    print("\n" + "=" * 78)
    print("WHAT THIS DOES NOT DO")
    print("=" * 78)
    print("  - It changes nothing. No price was set and no model was built.")
    print("  - It does not decide whether these agents SHOULD be priced. The")
    print("    furnace burns methane with no offsetting unit, so it probably")
    print("    should; confirm nothing else already pays for that duty.")
    print("  - It prices fuel for the furnace and work for the refrigerant.")
    print("    Neither includes that equipment's capital or O&M, so every")
    print("    figure above is a lower bound.")
    print("  - The duties come from a saved record, not a fresh run. If the")
    print("    model has changed since, re-record before relying on this.")

    if args.out:
        fields = ['agent', 'kind', 'T_K', 'duty_kJ_per_hr', 'current_price',
                  'current_USD_per_hr', 'proposed_price',
                  'proposed_USD_per_hr', 'delta_USD_per_hr',
                  'delta_USD_per_yr', 'basis']
        with open(args.out, 'w', newline='', encoding='utf-8') as fh:
            w = csv.DictWriter(fh, fieldnames=fields, extrasaction='ignore')
            w.writeheader()
            for r in rows_out:
                w.writerow(r)
        print(f"\n  Written: {args.out}")


if __name__ == '__main__':
    sys.exit(main())
