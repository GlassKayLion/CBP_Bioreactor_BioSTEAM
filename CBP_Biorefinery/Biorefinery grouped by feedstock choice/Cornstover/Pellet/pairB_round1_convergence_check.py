#!/usr/bin/env python3
"""
pairB_round1_convergence_check.py

Round-1 investigation script for Pair B ("MESH comparison: real feed vs
clean binary feed"). Tests the hypothesis that the differentiator between
- clean binary feed, minimal MESH (y_top ~0.355-0.496, never near azeotrope)
- real feeds, two-feed MESH (y_top up to 1.0000, x_bot 0.000000)
is NOT feed composition/pressure/VLE (already ruled out, per seed facts)
but rather that the real-feed sweep script (two_feed_diagnostic.py) never
checks biosteam's own `.converged` flag on each trial, while any
convergence-respecting evaluation of the SAME two-feed configuration
never reports azeotrope-violating results.

This script builds `RectificationColumn` (rectification_column.py, this
directory) TWICE with the SAME clean binary Water/Ethanol composition/flow
approximating the real beer-stripper vapor + sieve-recycle streams, and
sweeps (reflux, boilup) the same way two_feed_diagnostic.py does via
`_trial_column`, but THIS script explicitly prints and gates on
`trial.mesh_converged` for every point, which two_feed_diagnostic.py's
`_eval()` function does not do (it discards the third element of
`_trial_column`'s return, `trial`, without ever reading
`trial.mesh_converged`).
"""
from __future__ import annotations
import sys, os, importlib.util
from pathlib import Path

_HERE = Path(__file__).resolve().parent

def _load(fn, tag):
    p = os.path.join(_HERE, fn)
    spec = importlib.util.spec_from_file_location(f'pairB_r1__{tag}', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

import biosteam as bst

bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)

_rect_mod = _load('rectification_column.py', 'rect')
RectificationColumn = _rect_mod.RectificationColumn

# Clean binary streams, same order-of-magnitude flow/T as the real
# wet-vapor / sieve-recycle streams referenced in rectification_column.py's
# own __main__ smoke test (module docstring / bottom of file), which are
# themselves stated to approximate the real plant streams.
wet_vapor = bst.Stream('wet_ethanol_vapor', Water=6800, Ethanol=2650, phase='g', T=356.0)
sieve_recycle = bst.Stream('sieve_recycle', Water=1100, Ethanol=190, phase='l', T=320.0)

print("=" * 78)
print("Feed check (clean binary, Water/Ethanol only)")
print("=" * 78)
for s in (wet_vapor, sieve_recycle):
    print(f"  {s.ID}: F_mass={s.F_mass:,.1f} kg/hr, "
          f"ethanol wt%={s.imass['Ethanol']/s.F_mass*100:.2f}%, "
          f"chemicals present: {[c.ID for c in s.chemicals if s.imass[c.ID] > 0]}")

rect = RectificationColumn(
    'PAIRB_rect', ins=[wet_vapor, sieve_recycle],
    outs=('PAIRB_overhead', 'PAIRB_bottoms'),
)

REFLUX_POINTS = [1.67, 2.5, 3.5, 4.83]
BOILUP_POINTS = [0.5, 1.5, 2.5, 3.4]

def massfrac(stream, chem='Ethanol'):
    F = stream.F_mass
    return (stream.imass[chem] / F) if F > 0 else 0.0

print()
print("=" * 78)
print("Sweep: two-feed MESH, CLEAN binary feed, "
      "reflux/boilup range matching seeded real-feed 'invariant' range")
print("=" * 78)
print(f"{'reflux':>8} {'boilup':>8} {'y_top':>10} {'x_bot':>12} "
      f"{'mesh_converged':>15} {'recovery%':>10}")

rows = []
for r in REFLUX_POINTS:
    for b in BOILUP_POINTS:
        try:
            trial, vap, liq = rect._trial_column(r, b)
        except Exception as e:
            print(f"{r:>8.2f} {b:>8.2f}   FAILED: {e!r}")
            continue
        y = massfrac(vap)
        x = massfrac(liq)
        etoh_in = sum(s.imass['Ethanol'] for s in trial.ins)
        etoh_top = vap.imass['Ethanol']
        recovery = (etoh_top / etoh_in * 100) if etoh_in > 0 else float('nan')
        conv = getattr(trial, 'mesh_converged', None)
        rows.append((r, b, y, x, conv, recovery))
        print(f"{r:>8.2f} {b:>8.2f} {y:>10.4f} {x:>12.6f} {str(conv):>15} {recovery:>9.1f}%")

print()
print("=" * 78)
print("Cross-tab: does y_top >= 0.99 (near/above-azeotrope) correlate with "
      "mesh_converged is False?")
print("=" * 78)
near_azeo = [row for row in rows if row[2] >= 0.99]
print(f"  {len(near_azeo)}/{len(rows)} points at y_top >= 0.99")
for row in near_azeo:
    r, b, y, x, conv, rec = row
    print(f"    reflux={r:.2f} boilup={b:.2f} y_top={y:.4f} x_bot={x:.6f} "
          f"mesh_converged={conv} recovery={rec:.1f}%")
converged_rows = [row for row in rows if row[4] is True]
print(f"\n  Of the {len(rows)} points evaluated, {len(converged_rows)} had "
      f"mesh_converged=True.")
if converged_rows:
    max_y_converged = max(row[2] for row in converged_rows)
    print(f"  Maximum y_top among CONVERGED points only: {max_y_converged:.4f}")
non_converged_rows = [row for row in rows if row[4] is False]
if non_converged_rows:
    max_y_nonconverged = max(row[2] for row in non_converged_rows)
    print(f"  Maximum y_top among NON-CONVERGED points: {max_y_nonconverged:.4f}")
