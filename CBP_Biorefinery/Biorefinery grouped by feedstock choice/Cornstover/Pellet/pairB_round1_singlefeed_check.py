#!/usr/bin/env python3
"""
pairB_round1_singlefeed_check.py

Companion to pairB_round1_convergence_check.py. Builds a SINGLE-FEED
bst.MESHDistillation (mimicking the "minimal MESH, clean binary feed"
seeded test) on the SAME pooled clean binary Water/Ethanol mass as the
two-feed test, same N_stages=24, same P_top/dP profile, same solver
settings (maxiter=200, fallback_maxiter=50, molar_tolerance=1e-4,
relative_molar_tolerance=1e-6) as RectificationColumn uses for its
two-feed trials, and sweeps the SAME (reflux, boilup) grid, printing
`.converged` for each point. Purpose: isolate whether azeotrope-violating
results are a property of "MESH on this feed" in general, or specific to
the two-feed (two feed_stages) configuration.
"""
from __future__ import annotations
import biosteam as bst

bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)

# Same two clean streams as the two-feed test, but here we POOL them into
# one single feed stream (mirroring a single-feed minimal MESH test) --
# same total mass and overall composition, no pre-existing internal
# molecular-sieve-reject-style split.
wet_vapor = bst.Stream('wet_ethanol_vapor', Water=6800, Ethanol=2650, phase='g', T=356.0)
sieve_recycle = bst.Stream('sieve_recycle', Water=1100, Ethanol=190, phase='l', T=320.0)
pooled = bst.Stream('pooled_feed')
pooled.mix_from([wet_vapor, sieve_recycle])
print(f"Pooled feed: F_mass={pooled.F_mass:,.1f} kg/hr, "
      f"ethanol wt%={pooled.imass['Ethanol']/pooled.F_mass*100:.2f}%")

N_stages = 24
P_top = 3.1 * 101325.0
dP = 0.006 * 101325.0

REFLUX_POINTS = [1.67, 2.5, 3.5, 4.83]
BOILUP_POINTS = [0.5, 1.5, 2.5, 3.4]

def massfrac(stream, chem='Ethanol'):
    F = stream.F_mass
    return (stream.imass[chem] / F) if F > 0 else 0.0

print()
print("=" * 78)
print("Sweep: SINGLE-feed MESHDistillation, same clean binary pooled feed, "
      "same solver settings/N_stages/pressure profile as RectificationColumn")
print("=" * 78)
print(f"{'reflux':>8} {'boilup':>8} {'y_top':>10} {'x_bot':>12} "
      f"{'converged':>10}")

rows = []
for r in REFLUX_POINTS:
    for b in BOILUP_POINTS:
        feed = pooled.copy()
        dist = bst.Stream('.d')
        bot = bst.Stream('.b')
        try:
            D = bst.MESHDistillation(
                None, ins=[feed], outs=[dist, bot],
                LHK=('Ethanol', 'Water'),
                feed_stages=[12],  # single mid-column feed, analogous to a
                                   # minimal single-feed setup
                reflux=r, boilup=b,
                N_stages=N_stages, P=P_top,
                maxiter=200,
            )
            D.fallback_maxiter = 50
            D.molar_tolerance = 1e-4
            D.relative_molar_tolerance = 1e-6
            for i, stage in enumerate(D.stages):
                stage.P = P_top + i * dP
            D._specifications = []
            D.simulate()
        except Exception as e:
            print(f"{r:>8.2f} {b:>8.2f}   FAILED: {e!r}")
            continue
        y = massfrac(dist)
        x = massfrac(bot)
        conv = getattr(D, 'converged', None)
        rows.append((r, b, y, x, conv))
        print(f"{r:>8.2f} {b:>8.2f} {y:>10.4f} {x:>12.6f} {str(conv):>10}")

if rows:
    max_y = max(row[2] for row in rows)
    print(f"\nMax y_top across single-feed sweep: {max_y:.4f}")
