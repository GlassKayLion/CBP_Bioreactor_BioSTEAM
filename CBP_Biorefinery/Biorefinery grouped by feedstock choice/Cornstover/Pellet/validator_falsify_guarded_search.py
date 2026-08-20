#!/usr/bin/env python3
"""
Validator C falsification test for Pair C round 3.

The inspector's claim explains the *raw, unguarded* RectificationColumn
attractor-multiplicity phenomenon (reflux=6.0/boilup=5.0, OUTSIDE the
production default bounds reflux_bounds=(1.0,5.0), boilup_bounds=(0.5,4.0)).
But the question is about the actual guarded production pipeline
(_solve_composition_targets, guards active, default bounds), which is what
produces the "~95% converge yet non-monotonic/irreproducible" observation.

This script runs the GUARDED search itself, sweeping N_stages with default
bounds/guards, to see whether degenerate/non-monotonic results survive
after the guard is applied -- i.e. whether the inspector's mechanism
actually explains the phenomenon as it appears at the point where the
question is being asked, not just one level below it.

If the guarded search returns clean, monotonic, guard-passing results at
every N, that would REJECT (or narrow) the inspector's explanation of the
specific observed pattern, even though the underlying attractor-multiplicity
fact is real.
"""
from __future__ import annotations
import os
import importlib.util
import biosteam as bst

print("biosteam version:", bst.__version__)

_HERE = os.path.dirname(os.path.abspath(__file__))

def _load(fn, tag):
    p = os.path.join(_HERE, fn)
    spec = importlib.util.spec_from_file_location(f'valC__{tag}', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)
_rect = _load('rectification_column.py', 'rect')
RectificationColumn = _rect.RectificationColumn

print()
print(f"{'N_stages':>9} {'comp_conv':>10} {'ach_y_top':>10} {'ach_x_bot':>12} {'reflux':>8} {'boilup':>8}")
print('-' * 70)

for N in (24, 50):
    wet_vapor = bst.Stream(f'wv_{N}', Water=6800, Ethanol=2650, phase='g', T=356.0)
    sieve_recycle = bst.Stream(f'sr_{N}', Water=1100, Ethanol=190, phase='l', T=320.0)
    vapor_fs = max(1, round(16 * N / 24))
    recycle_fs = max(1, round(10 * N / 24))
    col = RectificationColumn(
        None, ins=[wet_vapor, sieve_recycle],
        outs=[f'.{N}_vap', f'.{N}_liq'],
        wet_vapor_feed_stage=vapor_fs,
        sieve_recycle_feed_stage=recycle_fs,
        N_stages=N,
    )
    try:
        col._solve_composition_targets(n_coarse=3, n_refine=2)
        conv = col.composition_converged
        y = col.achieved_y_top
        x = col.achieved_x_bot
        r = getattr(col, '_best_reflux', None)
        b = getattr(col, '_best_boilup', None)
        print(f"{N:>9} {str(conv):>10} {y:>10.6f} {x:>12.8f} {str(r):>8} {str(b):>8}")
    except Exception as e:
        print(f"{N:>9}  EXCEPTION: {e!r}")
