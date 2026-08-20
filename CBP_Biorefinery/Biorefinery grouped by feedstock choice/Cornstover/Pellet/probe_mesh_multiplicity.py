#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
probe_mesh_multiplicity.py
============================

NEW evidence for Pair C (round 2): tests whether, at a SINGLE FIXED
(reflux, boilup) operating point, the installed biosteam 2.44.3
MESHDistillation fixed-point solver converges to the SAME stage
composition profile regardless of initial guess (reflux_guess /
boilup_guess only change the STARTING iterate, not the fixed reflux/
boilup actually applied to the column once constructed) -- or whether,
even after biosteam itself reports `converged=True` and maxiter is
raised far above the biosteam default (200 vs default 10), the solver
lands on genuinely different composition profiles depending on where
the iteration started.

This is a DIFFERENT test from the "under-convergence" hypothesis
already ruled out by the grid-search gating (~95% convergence at
maxiter=200). Here every single trial in this script is required to
report `converged=True` via biosteam's own flag before its result is
used at all -- any trial that fails this gate is printed and excluded,
not silently averaged in.

Method
-------
Two synthetic feed streams (same order of magnitude / same phase as
the module's own __main__ smoke test, so this is not testing some
pathological corner case) are built ONCE. Two *separate*
RectificationColumn instances are then constructed with IDENTICAL
ins, IDENTICAL N_stages/feed stages, IDENTICAL reflux=2.2, boilup=2.2
(i.e. NOT going through the grid search -- reflux/boilup are set
directly as fixed operating variables so this isolates the MESH solve
itself), but DIFFERENT `reflux_guess`/`boilup_guess` construction
kwargs, which biosteam's MultiStageEquilibrium uses only to seed the
initial stage-composition/temperature profile before Newton-like
iteration begins (see cited source below). maxiter=300, well above the
default 10, is used for both, and both trials' `.converged` flag is
read after `.simulate()`.

Run
----
    python3 probe_mesh_multiplicity.py
"""
from __future__ import annotations
import importlib.util
import os
import numpy as np
import biosteam as bst

print("biosteam version:", bst.__version__)

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load(fn, tag):
    p = os.path.join(_HERE, fn)
    spec = importlib.util.spec_from_file_location(f'probe__{tag}', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)
_rect = _load('rectification_column.py', 'rect')
RectificationColumn = _rect.RectificationColumn


def build_trial(tag, reflux_guess, boilup_guess, reflux=2.2, boilup=2.2, maxiter=300):
    wet_vapor = bst.Stream(f'wet_ethanol_vapor_{tag}', Water=6800, Ethanol=2650,
                            phase='g', T=356.0)
    sieve_recycle = bst.Stream(f'sieve_recycle_{tag}', Water=1100, Ethanol=190,
                                phase='l', T=320.0)
    col = RectificationColumn(
        None,
        ins=[wet_vapor, sieve_recycle],
        outs=[f'.{tag}_vap', f'.{tag}_liq'],
        reflux_guess=reflux_guess,
        boilup_guess=boilup_guess,
        maxiter=maxiter,
    )
    # Bypass the composition-target grid search entirely: fix reflux/boilup
    # directly as operating variables and let MultiStageEquilibrium's own
    # _run() iterate the MESH equations from the seeded initial guess.
    col._specifications = []
    col.reflux = reflux
    col.boilup = boilup
    col.simulate()
    return col


trials = [
    ('lowstart', 0.3, 0.3),
    ('midstart', 2.2, 2.2),
    ('highstart', 8.0, 8.0),
    ('asymstart', 0.3, 8.0),
]

print()
print(f"{'trial':>12} {'converged':>10} {'y_top':>10} {'x_bot':>12} "
      f"{'stage1 T(C)':>12} {'stage_N T(C)':>13}")
print('-' * 75)

results = []
for tag, rg, bg in trials:
    col = build_trial(tag, rg, bg)
    conv = getattr(col, 'converged', None)
    y_top = col.outs[0].imass['Ethanol'] / col.outs[0].F_mass if col.outs[0].F_mass > 0 else float('nan')
    x_bot = col.outs[1].imass['Ethanol'] / col.outs[1].F_mass if col.outs[1].F_mass > 0 else float('nan')
    try:
        stage_Ts = [s.T - 273.15 for s in col.stages]
        t1, tN = stage_Ts[0], stage_Ts[-1]
    except Exception:
        t1 = tN = float('nan')
    print(f"{tag:>12} {str(conv):>10} {y_top:>10.5f} {x_bot:>12.7f} "
          f"{t1:>12.2f} {tN:>13.2f}")
    results.append((tag, conv, y_top, x_bot, t1, tN))

print()
converged_results = [r for r in results if r[1] is True]
print(f"Trials reporting converged=True: {len(converged_results)} / {len(results)}")
if len(converged_results) >= 2:
    y_vals = [r[2] for r in converged_results]
    x_vals = [r[3] for r in converged_results]
    y_spread = max(y_vals) - min(y_vals)
    x_spread = max(x_vals) - min(x_vals)
    print(f"Among CONVERGED-ONLY trials: y_top spread = {y_spread:.6f}, "
          f"x_bot spread = {x_spread:.8f}")
    print(f"y_top values: {y_vals}")
    print(f"x_bot values: {x_vals}")
else:
    print("Fewer than 2 trials converged -- cannot assess multiplicity from "
          "converged solutions alone; see per-trial table above.")
