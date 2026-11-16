#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_parameters_2019.py
========================

READ-ONLY basis audit. Builds the corn stover Kubis biorefinery, then compares
every parameter declared in ``parameters_2019.csv`` against the value the live
model actually holds, and prints a table plus a PASS/FAIL verdict.

Why a registry and not just a dump: the YEAR BASIS of a parameter exists only
in comments, never in the model, so no script can read it off the objects. The
CSV is the declaration (value, unit, year, source, file:line); this script is
the comparison. A dump alone cannot tell you a year is wrong.

It also lists every priced stream in the flowsheet that the CSV does NOT
declare, so a price nobody has vouched for cannot hide.

It does NOT set any attribute, re-simulate, or write to the model. The only
file it writes is the optional --out CSV report.

Rows whose ``year_basis`` contains "NOT 2019" are parameters this audit found
set on a 2024 basis with no cost_year gate (see the CSV's set_at column). They
are reported under their own heading rather than as failures: in a
``build_etj=False`` run the ETJ ones do not exist at all.

STATUS: written without being executed against the real model (BioSTEAM is not
available where this was authored). Lines marked [n/a] mean the locator could
not be read, which is information, not a pass.

Usage
------
::

    conda activate py39
    cd <this folder>
    python check_parameters_2019.py                 # ethanol-only, cost_year 2019
    python check_parameters_2019.py --build-etj     # include the ETJ section
    python check_parameters_2019.py --out report.csv

"""

from __future__ import annotations

import sys
import os
from pathlib import Path


def _find_ancestor_with_file(start: Path, sentinel: str) -> Path:
    current = start.resolve()
    for _ in range(10):
        if (current / sentinel).exists():
            return current
        if current.parent == current:
            break
        current = current.parent
    raise FileNotFoundError(
        f"Could not find a directory containing '{sentinel}' "
        f"while walking up from {start}."
    )


_HERE = Path(__file__).resolve().parent
_CORNSTOVER_DIR = _HERE.parent
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ') / 'ATJ'
_SHARED_MODULES_DIR = _CBP_BIOREFINERY / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation'

for _p in reversed((str(_CORNSTOVER_DIR), str(_CBP_BIOREFINERY), str(_ATJ_ROOT),
                    str(_HERE), str(_SHARED_MODULES_DIR))):
    if _p not in sys.path:
        sys.path.insert(0, _p)






import argparse  # noqa: E402
import csv as _csv  # noqa: E402

import biosteam as bst  # noqa: E402

from cbp_etj_biorefinery_cornstover_kubis import (  # noqa: E402
    build_integrated_biorefinery,
)

REGISTRY_FILENAME = 'parameters_2019.csv'

# Streams whose price is 0 by design because their cost is carried through a
# BioSTEAM utility price rather than Stream.price. Traced in
# cbp_etj_biorefinery_cornstover_kubis.py:363-372 (RO/process water via
# ProcessWaterCenter) and :956-962 (natural gas via BT.natural_gas_price).
# Both are properties over the module-global bst.stream_utility_prices, so
# the Stream.price of those streams stays 0 by design. 'Ash disposal' is in
# the same global dict (biosteam/_settings.py:203, default -0.0318).
_UTILITY_PRICED_STREAM_IDS = frozenset((
    'natural_gas', 'ash_disposal', 'process_water', 'RO_water',
    'reverse_osmosis_water',
))


def _try(label, fn):
    """Evaluate fn(); on failure print why (never fail silently), return None."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - must report, never hide
        print(f"  [n/a] {label}: {type(exc).__name__}: {exc}")
        return None


def _read_registry(path):
    with open(path, newline='', encoding='utf-8') as fh:
        rows = list(_csv.DictReader(fh))
    required = {'parameter', 'locator', 'expected', 'unit', 'year_basis',
                'tolerance_rel', 'gated', 'source', 'set_at'}
    if not rows:
        raise SystemExit(f"{path} has no data rows.")
    missing = required - set(rows[0])
    if missing:
        raise SystemExit(f"{path} is missing column(s): {sorted(missing)}")
    return rows


def _resolve(locator, namespace):
    """Read a dotted locator such as 'FE.stream.CSL.price' from `namespace`.

    Walks attributes one at a time instead of using eval(), so nothing in the
    CSV can execute code. Raises on anything it cannot walk.
    """
    parts = locator.split('.')
    root = parts[0]
    if root not in namespace:
        raise KeyError(
            f"locator root {root!r} is not one of {sorted(namespace)}")
    obj = namespace[root]
    for attr in parts[1:]:
        if attr.startswith('_'):
            raise ValueError(
                f"refusing private attribute {attr!r} in locator {locator!r}")
        obj = getattr(obj, attr)
    return obj


def _fmt(value):
    if isinstance(value, float):
        if value and (abs(value) < 1e-3 or abs(value) >= 1e7):
            return f"{value:.6e}"
        return f"{value:,.9g}"
    return str(value)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--build-etj', action='store_true',
                    help="build the ETJ section too, so the ETJ-side "
                         "locators resolve (default: ethanol-only).")
    ap.add_argument('--cost-year', default='2019', choices=('2019', '2024'),
                    help="cost_year to pass to build_integrated_biorefinery "
                         "(default 2019). NOTE: cost_year='2024' is REFUSED "
                         "by the build itself unless --cepci, "
                         "--electricity-price and --cornstover-price are all "
                         "given too (its guard at "
                         "cbp_etj_biorefinery_cornstover_kubis.py:774-786). "
                         "This registry declares 2019 values either way.")
    ap.add_argument('--cepci', type=float, default=None,
                    help="forwarded as cepci= (needed with --cost-year 2024).")
    ap.add_argument('--electricity-price', type=float, default=None,
                    help="forwarded as electricity_price=, USD/kWh "
                         "(needed with --cost-year 2024).")
    ap.add_argument('--cornstover-price', type=float, default=None,
                    help="forwarded as cornstover_price=, USD/kg wet basis "
                         "(needed with --cost-year 2024).")
    ap.add_argument('--registry', default=None,
                    help=f"path to the registry CSV (default: "
                         f"{REGISTRY_FILENAME} beside this script).")
    ap.add_argument('--out', default=None,
                    help="also write the table to this CSV path, with "
                         "columns: parameter, locator, expected, live, "
                         "unit, year_basis, tolerance_rel, gated, verdict, "
                         "note, source, set_at.")
    args = ap.parse_args()

    build_kwargs = {}
    if args.cepci is not None:
        build_kwargs['cepci'] = args.cepci
    if args.electricity_price is not None:
        build_kwargs['electricity_price'] = args.electricity_price
    if args.cornstover_price is not None:
        build_kwargs['cornstover_price'] = args.cornstover_price
    if args.cost_year == '2024':
        # The build refuses cost_year='2024' while any of these is still
        # AT its 2019 default value, not merely absent -- so compare
        # values, as its guard does.
        _defaults_2019 = {'cepci': 607.5,
                          'electricity_price': 0.0681,
                          'cornstover_price': 0.0717561}
        _need = sorted(name for name, default in _defaults_2019.items()
                       if build_kwargs.get(name, default) == default)
        if _need:
            raise SystemExit(
                "--cost-year 2024 also needs "
                + ', '.join('--' + n.replace('_', '-') for n in _need)
                + " set to something OTHER than the 2019 defaults "
                  "(cepci 607.5, electricity_price 0.0681, "
                  "cornstover_price 0.0717561). "
                  "build_integrated_biorefinery refuses cost_year='2024' "
                  "while any of them is still at its 2019 value (its guard "
                  "at cbp_etj_biorefinery_cornstover_kubis.py:774-786).")

    registry_path = args.registry or os.path.join(_HERE, REGISTRY_FILENAME)
    rows = _read_registry(registry_path)

    print("=" * 78)
    print(f"Building: cost_year={args.cost_year!r}, "
          f"build_etj={args.build_etj}")
    print(f"Registry: {registry_path}")
    print("=" * 78)
    if build_kwargs:
        print(f"Forwarded to the build: {build_kwargs}")
    result = build_integrated_biorefinery(build_etj=args.build_etj,
                                          cost_year=args.cost_year,
                                          **build_kwargs)
    FE = result['F']
    tea = result['tea']
    BT = getattr(FE, 'BT', None)
    namespace = {'FE': FE, 'tea': tea, 'BT': BT, 'bst': bst}

    checked, flagged, declared_only = [], [], []
    for row in rows:
        locator = (row['locator'] or '').strip()
        target = flagged if 'NOT 2019' in row['year_basis'] else checked
        if not locator:
            declared_only.append(row)
            continue
        try:
            live = _resolve(locator, namespace)
            err = None
        except Exception as exc:  # noqa: BLE001 - must report, never hide
            live, err = None, f"{type(exc).__name__}: {exc}"
        target.append((row, live, err))

    n_pass = n_fail = n_na = 0

    def _restore(p, f, n):
        nonlocal n_pass, n_fail, n_na
        n_pass, n_fail, n_na = p, f, n

    def _verdict(row, live, err):
        """Return (tag, note). Compares live against the declared expected."""
        nonlocal n_pass, n_fail, n_na
        if err is not None:
            n_na += 1
            return '[n/a]', err
        try:
            expected = float(row['expected'])
            tol = float(row['tolerance_rel'] or 0)
        except ValueError:
            n_na += 1
            return '[n/a]', 'expected/tolerance_rel is not a number'
        try:
            live_f = float(live)
        except (TypeError, ValueError):
            n_na += 1
            return '[n/a]', f'live value {live!r} is not a number'
        if expected == 0:
            ok = live_f == 0
            rel = 0.0 if ok else float('inf')
        else:
            rel = abs(live_f - expected) / abs(expected)
            ok = rel <= tol
        if ok:
            n_pass += 1
            return 'PASS', ''
        n_fail += 1
        return 'FAIL', f'off by {rel:.3%} (tolerance {tol:.3%})'

    def _table(title, entries, count=True):
        print("\n" + "=" * 78)
        print(title)
        print("=" * 78)
        if not entries:
            print("  (none)")
            return []
        out = []
        for row, live, err in entries:
            if count:
                tag, note = _verdict(row, live, err)
            else:
                # Section 3 is reported, never counted: snapshot the
                # tallies, run the same comparison, then restore them.
                _p, _f, _n = n_pass, n_fail, n_na
                tag, note = _verdict(row, live, err)
                _restore(_p, _f, _n)
                if tag == 'FAIL':
                    tag = 'DIFFER'
            print(f"  {tag:6s} {row['parameter']:34s} "
                  f"live={_fmt(live):>16s}  "
                  f"declared={row['expected']:>16s}  {row['unit']}")
            print(f"         year={row['year_basis']}  |  {row['gated']}")
            print(f"         set_at={row['set_at']}")
            if note:
                print(f"         -> {note}")
            out.append(dict(row, live=_fmt(live), verdict=tag, note=note))
        return out

    report = _table("1. DECLARED PARAMETERS (2019-basis and year-independent)", checked)

    print("\n" + "=" * 78)
    print("2. DECLARED-ONLY (no live locator; value lives in a constant)")
    print("=" * 78)
    for row in declared_only:
        print(f"  ----   {row['parameter']:34s} "
              f"declared={row['expected']:>16s}  {row['unit']}")
        print(f"         year={row['year_basis']}  |  {row['gated']}")
        print(f"         set_at={row['set_at']}")
        report.append(dict(row, live='', verdict='DECLARED-ONLY', note=''))

    flag_report = _table(
        "3. PARAMETERS SET ON A 2024 BASIS WITH NO cost_year GATE", flagged,
        count=False)
    report += flag_report
    print("\n  These are reported, not counted as failures. In a "
          "build_etj=False run\n  the ETJ ones do not exist, so [n/a] there is "
          "expected. They matter only\n  if a cost_year='2019' build is ever "
          "run with build_etj=True.")

    # ------------------------------------------------------------------
    print("\n" + "=" * 78)
    print("4. PRICED STREAMS THE REGISTRY DOES NOT DECLARE")
    print("=" * 78)
    declared_ids = set()
    for row in rows:
        loc = (row['locator'] or '')
        if loc.startswith('FE.stream.') and loc.endswith('.price'):
            declared_ids.add(loc[len('FE.stream.'):-len('.price')])
    undeclared = []
    for s in FE.stream:
        try:
            price = s.price
            flow = s.F_mass
        except Exception as exc:  # noqa: BLE001 - report, never hide
            print(f"  [n/a] {getattr(s, 'ID', '<no ID>')}: "
                  f"{type(exc).__name__}: {exc}")
            continue
        if price and s.ID not in declared_ids:
            undeclared.append((s.ID, price, flow))
    if not undeclared:
        print("  (none -- every priced stream is declared)")
    for sid, price, flow in sorted(undeclared, key=lambda t: -abs(t[1] * t[2])):
        note = ' [utility-priced by design]' if sid in _UTILITY_PRICED_STREAM_IDS else ''
        print(f"  {sid:34s} price={price:>14,.6g} USD/kg  "
              f"flow={flow:>12,.1f} kg/hr{note}")
        report.append({'parameter': f'UNDECLARED stream {sid}',
                       'locator': f'FE.stream.{sid}.price',
                       'expected': '', 'unit': 'USD/kg',
                       'year_basis': 'UNDECLARED', 'tolerance_rel': '',
                       'gated': '', 'source': '', 'set_at': '',
                       'live': _fmt(price), 'verdict': 'UNDECLARED',
                       'note': f'flow {flow:,.1f} kg/hr'})
    print(f"\n  {len(undeclared)} priced stream(s) carry a price that no "
          f"registry row vouches for.\n  Each needs a value, a year and a "
          f"source added to {REGISTRY_FILENAME}, or an\n  explicit note that "
          f"it is intentionally at a template default.")

    # ------------------------------------------------------------------
    # Section 4 scans Stream.price, which structurally cannot see a cost that
    # arrives through a utility agent instead: BioSTEAM charges heating and
    # cooling through UtilityAgent.regeneration_price (USD/kmol) and
    # heat_transfer_price (USD/kJ), and charges a few streams through the
    # module-global bst.stream_utility_prices. Those reach the TEA with no
    # Stream.price anywhere, so they get their own section.
    print("\n" + "=" * 78)
    print("5. UTILITY AGENT AND UTILITY-STREAM PRICES")
    print("=" * 78)
    agents = []
    for kind, attr in (('heating', 'heating_agents'), ('cooling', 'cooling_agents')):
        got = _try(f'bst.settings.{attr}', lambda a=attr: list(getattr(bst.settings, a)))
        for agent in (got or ()):
            agents.append((kind, agent))
    if not agents:
        print("  (no agents readable)")
    for kind, agent in agents:
        regen = getattr(agent, 'regeneration_price', None)
        htp = getattr(agent, 'heat_transfer_price', None)
        temp = getattr(agent, 'T', None)
        free = (not regen) and (not htp)
        note = '   <== FREE: no regeneration or heat-transfer price' if free else ''
        print(f"  {kind:8s} {str(getattr(agent, 'ID', '?')):26s} "
              f"T={temp if temp is None else f'{temp:,.1f}'} K  "
              f"regeneration_price={regen}  heat_transfer_price={htp}{note}")
        report.append({'parameter': f'agent[{getattr(agent, "ID", "?")}]',
                       'locator': '', 'expected': '', 'unit': 'USD/kmol',
                       'year_basis': 'UNDECLARED utility agent',
                       'tolerance_rel': '', 'gated': '', 'source': '',
                       'set_at': '', 'live': str(regen),
                       'verdict': 'FREE-AGENT' if free else 'UNDECLARED',
                       'note': f'{kind}, T={temp}'})
    sup = _try('bst.stream_utility_prices',
               lambda: dict(bst.stream_utility_prices))
    if sup:
        print("\n  bst.stream_utility_prices (USD/kg):")
        for k, v in sorted(sup.items()):
            print(f"    {k:34s} {v:>16,.9g}")
            report.append({'parameter': f'stream_utility_prices[{k}]',
                           'locator': '', 'expected': '', 'unit': 'USD/kg',
                           'year_basis': 'UNDECLARED utility stream price',
                           'tolerance_rel': '', 'gated': '', 'source': '',
                           'set_at': '', 'live': _fmt(v),
                           'verdict': 'UNDECLARED', 'note': ''})
    n_free = sum(1 for kind, a in agents
                 if not getattr(a, 'regeneration_price', None)
                 and not getattr(a, 'heat_transfer_price', None))
    print(f"\n  {n_free} agent(s) carry no price at all. Any duty served by a "
          f"free agent is\n  free heat or free cooling in the TEA. Decide for "
          f"each whether that is\n  intended, and declare it either way.")

    # ------------------------------------------------------------------
    # NOT CHECKED HERE: whether any equipment cost is still on a stale CEPCI.
    # An earlier draft of this script tried to back the index out of each unit
    # with purchase_costs / baseline_purchase_costs * cost_items[k].CE. That is
    # wrong and was removed: BioSTEAM already folds the live index INTO
    # baseline_purchase_costs (biosteam/units/decorators/_cost.py:131,
    # I = bst.CE / x.CE), and purchase_costs = Cpb * F_D*F_P*F_M with no index
    # at all (biosteam/_unit.py:748). The ratio is therefore just the
    # design/pressure/material factor product, identical for a fresh unit and a
    # stale one.
    #
    # What IS established, from BioSTEAM 2.44.3 source: Unit._setup
    # (biosteam/_unit.py:815-818) clears baseline_purchase_costs,
    # purchase_costs and installed_costs and resets _costs_loaded=False at the
    # start of every unit simulation, and the @cost decorator re-applies
    # bst.CE / item.CE fresh. So every unit inside a system simulated AFTER
    # bst.settings.CEPCI is set is re-costed on the live index. In
    # cbp_etj_biorefinery_cornstover_kubis.py the index is set at :826 and every
    # simulate() (:1065, 1075, 1354, 1361, 1369, 1370, 1447) and solve_price()
    # (:1469, 1481) runs after it.
    #
    # The residual risk that needs a real check: Build_Flowsheet() is called at
    # :811, BEFORE :826, so a unit costed in there and absent from every system
    # simulated afterwards would keep the earlier index. Settling that means
    # re-deriving each item's correlation value the way _decorated_cost does
    # (S = design_results[item.basis], honouring magnitude/lb/ub/N/f/cost/n) and
    # checking baseline_purchase_costs[k] / correlation == bst.CE / item.CE,
    # against installed_costs as well, since that is what the TEA capitalizes.
    # Not implemented; do not read this script's silence as a pass on it.

    # ------------------------------------------------------------------
    print("\n" + "=" * 78)
    print("VERDICT")
    print("=" * 78)
    print(f"  declared rows: {n_pass} PASS, {n_fail} FAIL, "
          f"{n_na} not readable")
    print(f"  ungated-2024 rows reported: {len(flagged)}")
    print(f"  undeclared priced streams: {len(undeclared)}")
    print(f"  unpriced (free) utility agents: {n_free}")
    if n_fail:
        print("\n  FAIL: at least one declared parameter does not match the "
              "live model.\n  Either the model is wrong or the registry is "
              "out of date -- fix whichever\n  is actually wrong, and do not "
              "quote a result until this reads 0 FAIL.")
    elif n_na:
        print("\n  INCOMPLETE: some locators could not be read; see [n/a] "
              "rows above.")
    else:
        print("\n  Every declared parameter matches the live model.")

    if args.out:
        fields = ['parameter', 'locator', 'expected', 'live', 'unit',
                  'year_basis', 'tolerance_rel', 'gated', 'verdict', 'note',
                  'source', 'set_at']
        with open(args.out, 'w', newline='', encoding='utf-8') as fh:
            w = _csv.DictWriter(fh, fieldnames=fields, extrasaction='ignore')
            w.writeheader()
            for r in report:
                w.writerow(r)
        print(f"\n  Report written: {args.out}")

    print("\n  Read-only: no model attribute was set and nothing was "
          "re-simulated.")


if __name__ == '__main__':
    main()
