#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
probe_mesh_reflux_sweep.py
=============================

NEW evidence for Pair C (round 2), superseding probe_mesh_multiplicity.py
(which used a post-construction .reflux/.boilup override that does not
match how the production grid search actually builds trials, and is
therefore withdrawn as evidence).

This script reproduces EXACTLY the trial-construction pattern used by
``RectificationColumn._trial_column`` (rectification_column.py, read
directly, quoted below) -- i.e. ``reflux_guess=reflux, boilup_guess=boilup``
with NO post-construction reassignment -- and:

  (A) Repeats the IDENTICAL (reflux=2.2, boilup=2.2) trial 5 times, each
      as a fresh column object (as production does per grid point), all
      in the SAME process, to test same-input reproducibility with no
      confound from separate-process global state (ruled out per
      checklist item 9).

  (B) Sweeps reflux over a fine grid (2.0, 2.05, 2.10, ..., 2.40) at fixed
      boilup=2.2, gating every point on biosteam's own `.converged` flag
      (checklist item 3) before it is plotted/reported, to test whether
      the achieved y_top is monotonic in reflux among CONVERGED-ONLY
      points.

Quoted source this mimics (rectification_column.py, this repo, read at
time of writing):

    trial = RectificationColumn(
        None, ins=[vapor_feed, liquid_feed], ...,
        reflux_guess=reflux, boilup_guess=boilup,
        maxiter=self._trial_maxiter,
        fallback_maxiter=self._trial_fallback_maxiter,
        molar_tolerance=self._trial_molar_tolerance,
        relative_molar_tolerance=self._trial_relative_molar_tolerance,
    )
    trial._specifications = []
    trial.simulate()
    trial_converged = trial._assert_converged(...)

biosteam version used: printed below; must be 2.44.3 to be valid.
"""
from __future__ import annotations
import importlib.util
import os
import biosteam as bst

print("biosteam version:", bst.__version__)
assert bst.__version__ == '2.44.3', "version mismatch -- evidence invalid"

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load(fn, tag):
    p = os.path.join(_HERE, fn)
    spec = importlib.util.spec_from_file_location(f'probe2__{tag}', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)
_rect = _load('rectification_column.py', 'rect')
RectificationColumn = _rect.RectificationColumn

MAXITER = 200
FALLBACK_MAXITER = 50
MOLAR_TOL = 1e-4
RELMOLAR_TOL = 1e-6


def trial_column(tag, reflux, boilup):
    """Exact mirror of RectificationColumn._trial_column's construction
    call, with the same solver-settings propagation."""
    vapor_feed = bst.Stream(f'wet_ethanol_vapor_{tag}', Water=6800, Ethanol=2650,
                             phase='g', T=356.0)
    sieve_recycle = bst.Stream(f'sieve_recycle_{tag}', Water=1100, Ethanol=190,
                                phase='l', T=320.0)
    trial = RectificationColumn(
        None, ins=[vapor_feed, sieve_recycle],
        outs=[f'.{tag}_vap', f'.{tag}_liq'],
        reflux_guess=reflux, boilup_guess=boilup,
        maxiter=MAXITER,
        fallback_maxiter=FALLBACK_MAXITER,
        molar_tolerance=MOLAR_TOL,
        relative_molar_tolerance=RELMOLAR_TOL,
    )
    trial._specifications = []
    trial.simulate()
    conv = trial._assert_converged(context=f'{tag} reflux={reflux} boilup={boilup}')
    y_top = trial.outs[0].imass['Ethanol'] / trial.outs[0].F_mass if trial.outs[0].F_mass > 0 else float('nan')
    x_bot = trial.outs[1].imass['Ethanol'] / trial.outs[1].F_mass if trial.outs[1].F_mass > 0 else float('nan')
    return conv, y_top, x_bot


print()
print("=" * 70)
print("(A) 5 repeats of IDENTICAL (reflux=2.2, boilup=2.2), same process")
print("=" * 70)
print(f"{'rep':>4} {'converged':>10} {'y_top':>12} {'x_bot':>14}")
repeat_results = []
for i in range(5):
    conv, y, x = trial_column(f'rep{i}', 2.2, 2.2)
    print(f"{i:>4} {str(conv):>10} {y:>12.8f} {x:>14.10f}")
    repeat_results.append((conv, y, x))

y_vals_A = [r[1] for r in repeat_results]
print(f"\ny_top range across 5 identical-input repeats: "
      f"{max(y_vals_A) - min(y_vals_A):.2e}")
print(f"all converged=True: {all(r[0] is True for r in repeat_results)}")

print()
print("=" * 70)
print("(B) reflux sweep at fixed boilup=2.2, converged-only gate applied")
print("=" * 70)
print(f"{'reflux':>8} {'converged':>10} {'y_top':>12} {'x_bot':>14}")
sweep_results = []
for r10 in range(200, 241, 5):
    reflux = r10 / 100.0
    conv, y, x = trial_column(f'sw{r10}', reflux, 2.2)
    flag = 'OK' if conv is True else 'REJECTED(not converged)'
    print(f"{reflux:>8.2f} {str(conv):>10} {y:>12.8f} {x:>14.10f}  {flag}")
    sweep_results.append((reflux, conv, y, x))

converged_sweep = [(r, y) for (r, conv, y, x) in sweep_results if conv is True]
print(f"\nConverged points: {len(converged_sweep)} / {len(sweep_results)}")
if len(converged_sweep) >= 3:
    ys = [y for _, y in converged_sweep]
    diffs = [ys[i+1] - ys[i] for i in range(len(ys) - 1)]
    monotonic = all(d >= -1e-9 for d in diffs) or all(d <= 1e-9 for d in diffs)
    print(f"y_top values at converged reflux points: {ys}")
    print(f"consecutive differences: {diffs}")
    print(f"monotonic across converged-only points: {monotonic}")
else:
    print("Fewer than 3 converged points in the sweep -- cannot assess "
          "monotonicity from converged points alone.")

print()
print("=" * 70)
print("(C) sensitivity to a tiny (1e-6 relative) feed perturbation at a")
print("    reflux point from (B) known to sit between two very different")
print("    converged branches (reflux=2.20 -> x_bot=0.0072 vs 2.25 -> ~0)")
print("=" * 70)


def trial_column_perturbed(tag, reflux, boilup, eps):
    vapor_feed = bst.Stream(f'wet_ethanol_vapor_{tag}', Water=6800,
                             Ethanol=2650 * (1 + eps), phase='g', T=356.0)
    sieve_recycle = bst.Stream(f'sieve_recycle_{tag}', Water=1100, Ethanol=190,
                                phase='l', T=320.0)
    trial = RectificationColumn(
        None, ins=[vapor_feed, sieve_recycle],
        outs=[f'.{tag}_vap', f'.{tag}_liq'],
        reflux_guess=reflux, boilup_guess=boilup,
        maxiter=MAXITER, fallback_maxiter=FALLBACK_MAXITER,
        molar_tolerance=MOLAR_TOL, relative_molar_tolerance=RELMOLAR_TOL,
    )
    trial._specifications = []
    trial.simulate()
    conv = trial._assert_converged(context=f'{tag} eps={eps}')
    y_top = trial.outs[0].imass['Ethanol'] / trial.outs[0].F_mass if trial.outs[0].F_mass > 0 else float('nan')
    x_bot = trial.outs[1].imass['Ethanol'] / trial.outs[1].F_mass if trial.outs[1].F_mass > 0 else float('nan')
    return conv, y_top, x_bot


print(f"{'eps':>12} {'converged':>10} {'y_top':>12} {'x_bot':>14}")
for i, eps in enumerate((0.0, 1e-8, 1e-6, 1e-5, 1e-4)):
    conv, y, x = trial_column_perturbed(f'pert{i}', 2.20, 2.2, eps)
    print(f"{eps:>12.1e} {str(conv):>10} {y:>12.8f} {x:>14.10f}")

print()
print("=" * 70)
print("(D) mass-balance sanity check on the eps=1e-6 anomalous branch")
print("=" * 70)
vapor_feed = bst.Stream('mb_vapor', Water=6800, Ethanol=2650*(1+1e-6), phase='g', T=356.0)
sieve_recycle = bst.Stream('mb_liquid', Water=1100, Ethanol=190, phase='l', T=320.0)
trial = RectificationColumn(
    None, ins=[vapor_feed, sieve_recycle], outs=['.mb_vap', '.mb_liq'],
    reflux_guess=2.20, boilup_guess=2.2, maxiter=MAXITER,
    fallback_maxiter=FALLBACK_MAXITER, molar_tolerance=MOLAR_TOL,
    relative_molar_tolerance=RELMOLAR_TOL,
)
trial._specifications = []
trial.simulate()
F_in = sum(s.F_mass for s in trial.ins)
F_out = sum(s.F_mass for s in trial.outs)
print(f"converged: {trial._assert_converged(context='mb check')}")
print(f"F_in total kg/hr: {F_in:.3f}, F_out total kg/hr: {F_out:.3f}, "
      f"balance error: {abs(F_in - F_out):.6f}")
print(f"outs[0] (overhead) F_mass: {trial.outs[0].F_mass:.3f}, EtOH massfrac: "
      f"{trial.outs[0].imass['Ethanol']/trial.outs[0].F_mass:.6f}")
print(f"outs[1] (bottoms)  F_mass: {trial.outs[1].F_mass:.3f}, EtOH massfrac: "
      f"{trial.outs[1].imass['Ethanol']/trial.outs[1].F_mass:.6f}")
