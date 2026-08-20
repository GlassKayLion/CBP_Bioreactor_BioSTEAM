#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pairB_round3_postprocess.py

Post-processes pairB_round3_dense_sweep_results.json (produced by
pairB_round3_dense_feedstage_sweep.py). Does NOT re-run any column --
pure analysis of already-solved, already-gated data.

Adds one corrected annotation beyond what the sweep script printed live:
the sweep script's live "azeotrope_violation_suspect" flag used a
deliberately-conservative sentinel of MASS y_top >= 0.999. Supplementary
evidence (pairB_round3_azeotrope_ceiling_recheck.py) shows the actual
azeotrope crossing for this exact Gamma model at 3.1 atm is close to
MASS y ~ 0.960 (mole ~0.9046), matching the codebase's own conservative
production guard (RectificationColumn/rectification_column.py,
max_y_top=0.95 mass, documented as deliberately conservative). This
script re-flags azeotrope violation at MASS y_top >= 0.96 as well, purely
as a re-annotation of already-recorded y_mass values -- no new column
solves happen here.

Run
----
    python3 pairB_round3_postprocess.py
"""
from __future__ import annotations
import json

REAL_AZEOTROPE_MASS_THRESHOLD = 0.96  # from pairB_round3_azeotrope_ceiling_recheck.py
CODEBASE_CONSERVATIVE_THRESHOLD = 0.95  # rectification_column.py max_y_top default

with open('pairB_round3_dense_sweep_results.json') as f:
    data = json.load(f)

all_results = data['all_results']
gate_threshold = data['gate_threshold']
gate_basis = data['gate_basis']

print(f"Gate basis: {gate_basis}")
print(f"Gate threshold: {gate_threshold}")
print(f"Re-annotation azeotrope threshold (mass): {REAL_AZEOTROPE_MASS_THRESHOLD} "
      f"(from pairB_round3_azeotrope_ceiling_recheck.py)\n")

n_total = 0
n_gate_passed = 0
n_gate_rejected = 0
n_azeo_violation_real = 0
n_azeo_violation_conservative = 0
per_config_summary = []

for label, rows in all_results.items():
    n = len(rows)
    n_total += n
    n_pass = sum(1 for r in rows if r['gate_satisfied'])
    n_reject = n - n_pass
    n_gate_passed += n_pass
    n_gate_rejected += n_reject
    azeo_real = 0
    azeo_cons = 0
    max_y_gated = float('-inf')
    for r in rows:
        if r['gate_satisfied']:
            w = r['attempts'][r['winning_attempt']]
            y = w['y_mass']
            if y is not None:
                if y > max_y_gated:
                    max_y_gated = y
                if y >= REAL_AZEOTROPE_MASS_THRESHOLD:
                    azeo_real += 1
                if y >= CODEBASE_CONSERVATIVE_THRESHOLD:
                    azeo_cons += 1
    n_azeo_violation_real += azeo_real
    n_azeo_violation_conservative += azeo_cons
    per_config_summary.append(dict(
        config=label, n=n, n_pass=n_pass, n_reject=n_reject,
        azeo_real=azeo_real, azeo_cons=azeo_cons,
        max_y_gated=(max_y_gated if max_y_gated != float('-inf') else None),
    ))

print(f"{'config':>18} {'n':>4} {'pass':>5} {'reject':>7} "
      f"{'max_y(gated)':>13} {'azeo>=0.96':>11} {'azeo>=0.95':>11}")
for row in per_config_summary:
    my = f"{row['max_y_gated']:.4f}" if row['max_y_gated'] is not None else "  n/a"
    print(f"{row['config']:>18} {row['n']:>4} {row['n_pass']:>5} {row['n_reject']:>7} "
          f"{my:>13} {row['azeo_real']:>11} {row['azeo_cons']:>11}")

print(f"\nTOTALS: n={n_total}  gate_passed={n_gate_passed}  "
      f"gate_rejected={n_gate_rejected}")
print(f"Of gate-PASSED points: {n_azeo_violation_real} exceed the corrected "
      f"real azeotrope mass ceiling (>=0.96); {n_azeo_violation_conservative} "
      f"exceed the codebase's own conservative production guard (>=0.95).")

# Pooled vs split comparison
pooled_rows = all_results.get('POOLED_stage12', [])
split_labels = [k for k in all_results if k != 'POOLED_stage12']
pooled_max = max((r['attempts'][r['winning_attempt']]['y_mass']
                   for r in pooled_rows if r['gate_satisfied']), default=float('nan'))
split_max_by_config = {}
for lbl in split_labels:
    rows = all_results[lbl]
    vals = [r['attempts'][r['winning_attempt']]['y_mass']
            for r in rows if r['gate_satisfied']]
    split_max_by_config[lbl] = max(vals) if vals else float('nan')

print(f"\nPOOLED max gated y_mass: {pooled_max:.4f}")
print(f"\nSPLIT configs ranked by max gated y_mass (descending):")
for lbl, v in sorted(split_max_by_config.items(), key=lambda kv: -kv[1] if kv[1]==kv[1] else 1e9):
    print(f"  {lbl:>18}  max_y_mass={v}")

n_split_exceed_pooled = sum(1 for v in split_max_by_config.values()
                             if v == v and v > pooled_max)
print(f"\n{n_split_exceed_pooled} of {len(split_max_by_config)} split configs "
      f"have a higher max gated y_mass than the pooled control "
      f"({pooled_max:.4f}).")

with open('pairB_round3_postprocess_summary.json', 'w') as f:
    json.dump(dict(per_config_summary=per_config_summary,
                    pooled_max=pooled_max, split_max_by_config=split_max_by_config,
                    n_total=n_total, n_gate_passed=n_gate_passed,
                    n_gate_rejected=n_gate_rejected,
                    n_azeo_violation_real=n_azeo_violation_real,
                    n_azeo_violation_conservative=n_azeo_violation_conservative),
              f, indent=1, default=str)
print("\nWritten pairB_round3_postprocess_summary.json")
