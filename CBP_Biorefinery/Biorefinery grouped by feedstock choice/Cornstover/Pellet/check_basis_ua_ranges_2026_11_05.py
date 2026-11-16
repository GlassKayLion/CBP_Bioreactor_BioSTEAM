#!/usr/bin/env python3
"""
check_basis_ua_ranges_2026_11_05.py -- independent check of the 2026-11-05 UA range change.

UPDATED 2026-11-05 evening by the writer (Hafi's ETJ reaction-condition ranges; the 4 R202
product conversions replaced by one total conversion): HAFI ETJ class below. Not yet re-run
against live builds either.

*** NOT EXECUTED against live builds. Smoke-run only (by the checker, 2026-11-05) against
    (a) the four ref/ua_parameters_<config>_OLDRULES.csv files (expected: FAIL) and
    (b) synthetic new-rule CSVs built from them (expected: PASS).
    It has never seen a CSV written by the edited ua_rules_2026_10_21.py. ***

What it reads: the parameter list the runner writes with --params-only,
    CBP_Biorefinery/Output/UA_2026-11-05/<config>/ua_parameters_<config>.csv
(ua_runner_2026_10_21.py:308 output dir, :317 dump_parameters call; columns written by
ua_rules_2026_10_21.py:944-954: element, parameter, units, baseline, lower, upper,
distribution, mean_over_baseline, category). lower/upper are distribution.lower[0] /
distribution.upper[0] (:939), i.e. what Model.sample() draws from
(biosteam/evaluation/_model.py:183, :374).

What it asserts, row by row (expected range computed from the row's own baseline,
classified by parameter name / element first, category text second):
  CAPITAL Triangle(0.85b, b, 1.30b): '... base cost' rows (load_default @cost 'cost',
      evaluation_tools/parameter.py:201-209), 'Kubis pellet install factor'
      (ua_rules:701-703); purchase-cost multipliers Triangle(0.85, 1, 1.30) (ua_rules:389);
      T102 H2 tank multiplier Triangle(280/600, 1, 940/600) (ua_rules:908-913).
  CATALYST Uniform(0.5b, 1.5b): 'Catalyst price' rows (ua_rules:856-862).
  CORN STOVER Uniform(50, 130 USD/dry short ton x 0.80 / 907.15) (ua_rules:188-193, 509-514);
      baseline 2019 = 81.37/907.18474*0.80 (parameters_kubis_tea_economics.py:57,71,99-103),
      2024 builds = 70/907.15*0.80 (parameters.py:99-100; 2024 drivers :295-300).
  SOURCED kept: electricity Triangle(bounds, mode = baseline) (ua_rules:202, 211, 605-607),
      pellet Triangle(b*0.9417.., b, b*1.0450..) (:214, :614-617), natural gas
      Triangle(b*0.6793.., b, b*1.4498..) (:217, :628-631), RN/RD/H2 Uniform from
      parameters.py:347-358 (ua_rules:640-642; ranges passed by ua_runner:203-205).
  CONVERSIONS Uniform(0.8b, min(1.2b, max(0.999, b))) (ua_rules:180, 252-267, 827-830).
  EFFICIENCIES / PELLET MOISTURE Uniform(0.8b, min(1.2b, max(1.0, b))) (ua_rules:707-740).
  EVERY OTHER row: NON-CAPITAL Uniform(0.8|b|.., 1.2|b|..) on the magnitude (ua_rules:252-267,
      495-502, 673-686, 693-755).
Also: no 'GENERIC', 'UNTAGGED' or 'exponent' category left; categories consistent with the
class; mean_over_baseline consistent; optionally (--old-dir) the set of (element, parameter,
units) rows equals the OLDRULES list, except (SAF builds, 2026-11-05 evening) the 4 R202
product conversions removed and Hafi's 10 ETJ rows added (their count is checked separately).

Usage:
  python check_basis_ua_ranges_2026_11_05.py --dir <CBP_Biorefinery>/Output/UA_2026-11-05 \
         [--old-dir <folder with ua_parameters_<config>_OLDRULES.csv>] [--configs ...]
  (a CSV per config at <dir>/<config>/ua_parameters_<config>.csv, or <dir>/ua_parameters_<config>.csv)
Exit code 0 = all PASS, 1 = any FAIL.
No random numbers are drawn here.
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
from pathlib import Path

CONFIGS = ('2019_ethanol', '2024_ethanol', 'saf_A', 'saf_B')
RTOL = 1e-9

# --- constants, each re-read from its source (file:line) -----------------------------
CAP_LB, CAP_UB = 0.15, 0.30                     # ua_rules_2026_10_21.py:178-179
NONCAP = 0.20                                   # ua_rules:184 (spec item 2)
CATALYST = 0.50                                 # ua_rules:185 (spec item 3)
CONVERSION_CAP, EFFICIENCY_CAP = 0.999, 1.0     # ua_rules:180-181
STOVER_DRY_TON = (50., 130.)                    # ua_rules:188; BT23 Ch.5 Table 5.4 p.110
KG_PER_SHORT_TON_DRIVERS = 907.15               # parameters.py:100 (used by 2024 drivers)
DRY_FRAC = 0.80                                 # 2024 drivers :295; parameters_kubis_tea_economics.py:64-65
STOVER_LB = STOVER_DRY_TON[0] / KG_PER_SHORT_TON_DRIVERS * DRY_FRAC
STOVER_UB = STOVER_DRY_TON[1] / KG_PER_SHORT_TON_DRIVERS * DRY_FRAC
STOVER_BASE = {'2019_ethanol': 81.37 / 907.18474 * 0.80,   # parameters_kubis_tea_economics.py:57,71,99-103
               '2024_ethanol': 70. / 907.15 * 0.80,         # parameters.py:99-100
               'saf_A': 70. / 907.15 * 0.80, 'saf_B': 70. / 907.15 * 0.80}
ELEC_BOUNDS = {'2019_ethanol': (0.0551, 0.1292)}            # ua_rules:202 (ua_runner:154)
ELEC_BOUNDS_2024 = (0.0605, 0.1628)                         # ua_rules:211 (ua_runner:159, :208)
ELEC_BASE = {'2019_ethanol': 0.0681}                        # ua_rules:201 comment; OLDRULES CSV
ELEC_BASE_2024 = 0.0813                                     # parameters.py:87
PELLET_MULT = (0.9417152799099376, 1.0450312148193635)      # ua_rules:214
NG_MULT = (0.6793313069908814, 1.4498480243161094)          # ua_rules:217
SAF_RANGES = {'RN': (0.505, 0.770), 'RD': (0.63, 1.48),     # parameters.py:352-353, 357-358
              'Hydrogen_In': (2.74, 11.53)}                 # parameters.py:347-348
AMOS = (280. / 600., 940. / 600.)                           # ua_rules:227; etj_h2_tank AMOS 600 USD/lb


def close(a, b):
    return math.isclose(a, b, rel_tol=RTOL, abs_tol=1e-15)


def uniform_band(b, frac, cap=None):
    lo, hi = (1 - frac) * b, (1 + frac) * b
    if b < 0:
        lo, hi = hi, lo
    if cap is not None and hi > cap:
        hi = max(cap, b)
    return lo, hi


# 2026-11-05 evening: Hafi's ETJ ranges (atj_parameters_ranges.txt, Hafi's ATJ UA code;
# Wadgama & Shi 2026 SI Table S9), as registered by ua_rules add_etj_reaction_parameters.
HAFI_FIXED = {
    'Dehydration pressure': ('Triangle', 980665., 1569064.),
    'Dehydration temperature (reactor inlet, H202 outlet)': ('Triangle', 743.15, 758.15),
    'Dehydration WHSV': ('Triangle', 0.25, 0.35),
    'Dehydration catalyst lifetime': ('Triangle', 1., 3.),
    'Oligomerization catalyst lifetime': ('Uniform', 0.5, 2.),
    'Hydrogenation catalyst lifetime': ('Triangle', 2.5, 3.5),
}
HAFI_REL = ('Oligomerization pressure', 'Oligomerization temperature', 'Oligomerization WHSV')
HAFI_OLIG_FRAC = 0.20
N_HAFI_SAF = len(HAFI_FIXED) + len(HAFI_REL) + 1     # + the total conversion = 10


def expected(row, config):
    """-> (class, distribution, lo, hi, category_must_contain)"""
    name, el, b = row['parameter'], row['element'], float(row['baseline'])
    nl = name.lower()
    if name == 'Electricity price' and el in ('None', ''):
        lo, hi = ELEC_BOUNDS.get(config, ELEC_BOUNDS_2024)
        return 'SOURCED electricity', 'Triangle', lo, hi, 'SOURCED (EIA)'
    if name == 'Pellet price':
        return 'SOURCED pellet', 'Triangle', b * PELLET_MULT[0], b * PELLET_MULT[1], 'SOURCED (EIA 2024'
    if name == 'Natural gas price':
        return 'SOURCED natural gas', 'Triangle', b * NG_MULT[0], b * NG_MULT[1], 'SOURCED (Henry Hub'
    if name == 'Price' and el in SAF_RANGES:
        lo, hi = SAF_RANGES[el]
        return 'SOURCED RN/RD/H2', 'Uniform', lo, hi, 'SOURCED (parameters.py'
    if name == 'Price' and el == 'corn_stover':
        return 'SOURCED corn stover BT23', 'Uniform', STOVER_LB, STOVER_UB, 'Billion-Ton'
    if nl.endswith('purchase cost multiplier'):
        if 'h2 storage tank' in nl:     # format_title lower-cases it (biosteam/utils)
            return 'CAPITAL T102 Amos', 'Triangle', AMOS[0], AMOS[1], 'Amos 1998'
        return 'CAPITAL multiplier', 'Triangle', 1 - CAP_LB, 1 + CAP_UB, 'purchase-cost multiplier'
    if nl.endswith('base cost') or name == 'Kubis pellet install factor':
        lo, hi = (1 - CAP_LB) * b, (1 + CAP_UB) * b
        if b < 0:
            lo, hi = hi, lo
        return 'CAPITAL base cost/install', 'Triangle', lo, hi, 'CAPITAL ->'
    if name == 'Catalyst price':
        return 'CATALYST', 'Uniform', (1 - CATALYST) * b, (1 + CATALYST) * b, '+/-50% Uniform'
    if name in HAFI_FIXED:          # 2026-11-05 evening: Hafi's ETJ reaction-condition ranges
        dist, lo, hi = HAFI_FIXED[name]
        return 'HAFI ETJ', dist, lo, hi, 'Hafi Wadgama ATJ UA ranges'
    if name in HAFI_REL:
        lo, hi = (1 - HAFI_OLIG_FRAC) * b, (1 + HAFI_OLIG_FRAC) * b
        return 'HAFI ETJ', 'Triangle', lo, hi, 'Hafi Wadgama ATJ UA ranges'
    if name == 'Oligomerization total conversion':
        return 'HAFI ETJ', 'Triangle', 0.80, b, 'Hafi Wadgama ATJ UA ranges'
    if name == 'Conversion':
        lo, hi = uniform_band(b, NONCAP, CONVERSION_CAP)
        return 'NON-CAPITAL conversion', 'Uniform', lo, hi, 'NON-CAPITAL ->'
    if name in ('Generator efficiency', 'Compressor mechanical efficiency', 'Pellet moisture'):
        lo, hi = uniform_band(b, NONCAP, EFFICIENCY_CAP)
        return 'NON-CAPITAL capped fraction', 'Uniform', lo, hi, 'NON-CAPITAL ->'
    lo, hi = uniform_band(b, NONCAP)
    return 'NON-CAPITAL', 'Uniform', lo, hi, 'NON-CAPITAL ->'


def check_csv(path, config, old_path=None):
    rows = list(csv.DictReader(open(path, newline='')))
    fails, counts = [], {}
    if not rows:
        return [f'{path}: empty'], counts
    for i, r in enumerate(rows, start=2):
        cls, dist, lo, hi, must = expected(r, config)
        counts[cls] = counts.get(cls, 0) + 1
        b = float(r['baseline'])
        L, U = float(r['lower']), float(r['upper'])
        tag = f"{path.name}:{i} [{r['element']} | {r['parameter']}] ({cls})"
        cat = r['category']
        for bad in ('GENERIC', 'UNTAGGED', 'exponent'):
            if bad in cat:
                fails.append(f'{tag}: category still {cat!r}')
        if must not in cat:
            fails.append(f'{tag}: category {cat!r} lacks {must!r}')
        if r['distribution'] != dist:
            fails.append(f"{tag}: distribution {r['distribution']} != {dist}")
        if not (close(L, lo) and close(U, hi)):
            fails.append(f'{tag}: bounds ({L:.6g}, {U:.6g}) != expected ({lo:.6g}, {hi:.6g})')
        if not (L <= b <= U) and cls != 'SOURCED RN/RD/H2':
            fails.append(f'{tag}: baseline {b:.6g} outside its bounds')
        mean = (L + b + U) / 3 if r['distribution'] == 'Triangle' else (L + U) / 2
        mob = float(r['mean_over_baseline'])
        if b and not math.isclose(mob, mean / b, rel_tol=1e-6):
            fails.append(f'{tag}: mean_over_baseline {mob} != {mean / b}')
        if cls == 'SOURCED corn stover BT23' and not close(b, STOVER_BASE[config]):
            fails.append(f'{tag}: stover baseline {b} != expected {STOVER_BASE[config]} for {config}')
        if cls == 'SOURCED electricity' and not close(b, ELEC_BASE.get(config, ELEC_BASE_2024)):
            fails.append(f'{tag}: electricity baseline {b} != {ELEC_BASE.get(config, ELEC_BASE_2024)}')
    n_stover = counts.get('SOURCED corn stover BT23', 0)
    if n_stover != 1:
        fails.append(f'{path.name}: {n_stover} corn stover price rows (expected 1)')
    if counts.get('CATALYST', 0) != (3 if config.startswith('saf') else 0):
        fails.append(f"{path.name}: {counts.get('CATALYST', 0)} catalyst rows")
    if counts.get('HAFI ETJ', 0) != (N_HAFI_SAF if config.startswith('saf') else 0):
        fails.append(f"{path.name}: {counts.get('HAFI ETJ', 0)} Hafi ETJ rows (expected "
                     f"{N_HAFI_SAF if config.startswith('saf') else 0})")
    r202_split = [r for r in rows if r['parameter'] == 'Conversion' and '(R202)' in r['element']]
    if r202_split:
        fails.append(f'{path.name}: {len(r202_split)} separate R202 product conversions left '
                     '(replaced by the total conversion on 2026-11-05)')
    if old_path is not None and old_path.exists():
        key = lambda r: (r['element'], r['parameter'], r['units'])
        old = [key(r) for r in csv.DictReader(open(old_path, newline=''))]
        if config.startswith('saf'):
            # expected 2026-11-05 evening change: 4 R202 product conversions out, Hafi's 10 in
            old = [k for k in old if not (k[1] == 'Conversion' and '(R202)' in k[0])]
            old += [(r['element'], r['parameter'], r['units']) for r in rows
                    if r['parameter'] in HAFI_FIXED or r['parameter'] in HAFI_REL
                    or r['parameter'] == 'Oligomerization total conversion']
        old = sorted(old)
        new = sorted(key(r) for r in rows)
        if old != new:
            so, sn = set(old), set(new)
            fails.append(f'{path.name}: parameter set changed vs {old_path.name}: '
                         f'removed {sorted(so - sn)[:10]}, added {sorted(sn - so)[:10]}, '
                         f'counts old {len(old)} new {len(new)}')
    return fails, counts


def find_csv(d, config):
    for p in (d / config / f'ua_parameters_{config}.csv', d / f'ua_parameters_{config}.csv'):
        if p.exists():
            return p
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--old-dir', default=None)
    ap.add_argument('--configs', nargs='*', default=list(CONFIGS))
    a = ap.parse_args(argv)
    d = Path(a.dir)
    ok = True
    print(f'corn stover bounds: {STOVER_LB:.7f} - {STOVER_UB:.7f} USD/kg wet '
          f'(= {STOVER_DRY_TON} USD/dry short ton x {DRY_FRAC} / {KG_PER_SHORT_TON_DRIVERS})')
    for c in a.configs:
        p = find_csv(d, c)
        if p is None:
            print(f'FAIL {c}: no ua_parameters_{c}.csv under {d}')
            ok = False
            continue
        old = Path(a.old_dir) / f'ua_parameters_{c}_OLDRULES.csv' if a.old_dir else None
        fails, counts = check_csv(p, c, old)
        print(f"\n== {c}: {p}  rows by class: {dict(sorted(counts.items()))}")
        if fails:
            ok = False
            print(f'FAIL {c}: {len(fails)} problem(s); first 15:')
            for f in fails[:15]:
                print('   ', f)
        else:
            print(f'PASS {c}')
    print('\nOVERALL', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
