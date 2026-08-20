#!/usr/bin/env python3
"""
probe_mesh_unphysical_convergence.py
======================================

NEW evidence for Pair C (round 3). Tests whether biosteam 2.44.3's
MESHDistillation, at INCREASING stage counts and a HIGH reflux/boilup
push, will report converged=True (biosteam's own flag) while producing
a distillate composition that VIOLATES the ethanol/water azeotrope
(y_top mass fraction > ~0.956 at 1 atm, LOWER at the elevated pressure
this column runs at) -- i.e. a numerically "converged" fixed point that
is thermodynamically impossible given the real activity-coefficient VLE
this system is supposed to use.

This directly tests the mechanism rectification_column.py's own
docstring (_solve_composition_targets, "PHYSICAL PLAUSIBILITY GUARDS"
section) says was observed live: y_top = 0.9976/0.9997/1.0000 with
x_bot = 0.000000 at 30/40/50/60 stages. That guard REJECTS such trials
in the guarded search path -- but this script calls RectificationColumn
directly (bypassing the guard and the reflux/boilup grid search
entirely) to check whether the RAW MESH solve underneath still produces
this unphysical "converged" fixed point today, live, in-process.

Method: fixed high reflux=6.0, boilup=5.0 (deliberately aggressive, to
mimic what an unguarded grid search would try at its bounds), same
synthetic feeds at each stage count, N_stages swept 24/30/40/50/60,
maxiter=300 (>> biosteam's default 10), converged flag read directly.
"""
from __future__ import annotations
import os
import importlib.util
import biosteam as bst

print("biosteam version:", bst.__version__)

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

print()
print(f"{'N_stages':>9} {'converged':>10} {'y_top(mass)':>12} {'x_bot(mass)':>12} "
      f"{'recovery':>9}")
print('-' * 60)

for N in (24, 30, 40, 50, 60):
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
        reflux_guess=6.0, boilup_guess=5.0,
        maxiter=300,
    )
    col._specifications = []  # bypass the composition-target grid search
    col.simulate()
    conv = getattr(col, 'converged', None)
    y_top = col.outs[0].imass['Ethanol'] / col.outs[0].F_mass if col.outs[0].F_mass > 0 else float('nan')
    x_bot = col.outs[1].imass['Ethanol'] / col.outs[1].F_mass if col.outs[1].F_mass > 0 else float('nan')
    etoh_in = wet_vapor.imass['Ethanol'] + sieve_recycle.imass['Ethanol']
    recovery = col.outs[0].imass['Ethanol'] / etoh_in
    print(f"{N:>9} {str(conv):>10} {y_top:>12.6f} {x_bot:>12.8f} {recovery:>9.4f}")

print()
print("Ethanol/water azeotrope at 1 atm is ~0.956 mass fraction ethanol.")
print("Any 'converged=True' row above with y_top > 0.956 is a numerically")
print("converged but thermodynamically impossible result.")

print()
print("--- Mass balance check on the N=50 case (rebuilt) ---")
wet_vapor = bst.Stream('wv_check', Water=6800, Ethanol=2650, phase='g', T=356.0)
sieve_recycle = bst.Stream('sr_check', Water=1100, Ethanol=190, phase='l', T=320.0)
col = RectificationColumn(
    None, ins=[wet_vapor, sieve_recycle],
    outs=['.check_vap', '.check_liq'],
    wet_vapor_feed_stage=round(16*50/24), sieve_recycle_feed_stage=round(10*50/24),
    N_stages=50, reflux_guess=6.0, boilup_guess=5.0, maxiter=300,
)
col._specifications = []
col.simulate()
F_in = wet_vapor.F_mass + sieve_recycle.F_mass
F_top = col.outs[0].F_mass
F_bot = col.outs[1].F_mass
print(f"F_in total   = {F_in:.4f} kg/hr")
print(f"F_top (vap)  = {F_top:.6f} kg/hr  (ethanol frac reported: {col.outs[0].imass['Ethanol']/F_top if F_top>0 else float('nan'):.6f})")
print(f"F_bot (liq)  = {F_bot:.4f} kg/hr")
print(f"F_top + F_bot = {F_top + F_bot:.4f} kg/hr  vs F_in = {F_in:.4f} kg/hr")
print(f"converged flag = {col.converged}")
