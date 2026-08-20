#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
stage_count_sweep.py
======================

Tests whether the two-feed RectificationColumn can reach Kubis's
composition targets (92.5 wt% overhead / 0.05 wt% bottoms) if given MORE
STAGES than the 24 Kubis specifies.

Why this exists
-----------------
With solver convergence now actually being checked (see
rectification_column._assert_converged), a live run showed ~95% of grid
points converging cleanly -- yet the search still could not get near the
targets, pinning at reflux=19.5/boilup=15.7 (the upper bounds) and
returning y_top=0.2367 against a 0.925 target. That rules out
"under-converged MESH solve" as the explanation and points instead at a
SPECIFICATION problem: 24 stages may simply be too few to reach 92.5 wt%
from this system's real feed (stripper overhead is only ~21 wt% ethanol).

This script tests that directly, and cheaply: it builds the real system
ONCE, pulls the REAL feed streams, then evaluates standalone columns at
different stage counts. No TEA solve, no live splice, no system
resimulation -- so each point is seconds, not minutes.

IMPORTANT -- what this does NOT do
------------------------------------
It does not modify the production model, and it does not tell you whether
a higher stage count is a legitimate representation of Kubis's design.
Kubis specifies 24 stages. If a much higher count is needed to hit their
stated targets, that is itself a finding worth reporting -- it means
either the targets, the feed composition, or the stage count in the
source cannot all be simultaneously true as this model represents them.
Do not silently adopt a different stage count and present it as a
reproduction of Kubis.

Usage
------
::

    python3 stage_count_sweep.py
    python3 stage_count_sweep.py --stages 24 30 40 50 60
    python3 stage_count_sweep.py --stages 40 --scale-feeds
    python3 stage_count_sweep.py --stages 40 --vapor-stage 25 --recycle-stage 15
"""

from __future__ import annotations

import sys
import os
import time
import argparse
import importlib.util
from pathlib import Path


def _parse_args():
    p = argparse.ArgumentParser(
        description="Sweep MESH column stage count against Kubis's "
                    "composition targets (column-only, no TEA).")
    p.add_argument('--stages', type=int, nargs='+',
                   default=[24, 30, 40, 50, 60],
                   help="Stage counts to test (default: 24 30 40 50 60). "
                        "24 is Kubis's stated value and is the baseline.")
    p.add_argument('--scale-feeds', action='store_true',
                   help="Scale feed stage positions proportionally with "
                        "stage count, preserving Kubis's RELATIVE feed "
                        "placement (16/24 and 10/24 down the column). "
                        "Without this, feeds stay at absolute stages 16/10 "
                        "regardless of column height, which pushes them "
                        "proportionally nearer the top as stages increase.")
    p.add_argument('--vapor-stage', type=int, default=None,
                   help="Override the wet-vapor feed stage (1-indexed from "
                        "top, as Kubis numbers them). Applies to ALL stage "
                        "counts tested; overrides --scale-feeds.")
    p.add_argument('--recycle-stage', type=int, default=None,
                   help="Override the sieve-recycle feed stage (1-indexed "
                        "from top). Overrides --scale-feeds.")
    p.add_argument('--reflux-bounds', type=float, nargs=2,
                   default=[1.0, 5.0], metavar=('LO', 'HI'),
                   help="Reflux search range (default: 1.0 5.0 -- a "
                        "physically reasonable range for ethanol/water. A "
                        "first-principles check implies Kubis's own duty "
                        "corresponds to reflux ~2.4. The earlier wide "
                        "(0.5, 20) range let the search pin at 19.5, which "
                        "is not a realistic operating point.)")
    p.add_argument('--boilup-bounds', type=float, nargs=2,
                   default=[0.5, 4.0], metavar=('LO', 'HI'),
                   help="Boilup search range (default: 0.5 4.0).")
    p.add_argument('--y-rtol', type=float, default=0.10,
                   help="Relative tolerance on the overhead target "
                        "(default: 0.10 = +/-10%%).")
    p.add_argument('--x-rtol', type=float, default=0.25,
                   help="Relative tolerance on the bottoms target "
                        "(default: 0.25 = +/-25%%).")
    p.add_argument('--x-two-sided', action='store_true',
                   help="Treat the bottoms target as two-sided. By default "
                        "it is ONE-SIDED: a bottoms purer than target passes, "
                        "since that means less ethanol lost to stillage.")
    p.add_argument('--prefer-low-reflux', action='store_true',
                   help="LEXICOGRAPHIC selection: among points meeting BOTH "
                        "composition tolerances, pick the one with the LOWEST "
                        "reflux -- i.e. the lowest condenser duty that still "
                        "meets spec. Composition can never be traded away for "
                        "reflux, so unlike --reflux-penalty there is no weight "
                        "to calibrate. Recommended over --reflux-penalty.")
    p.add_argument('--reflux-penalty', type=float, default=0.0,
                   help="Optional tie-breaker weight preferring lower reflux "
                        "(and therefore lower condenser duty) among points "
                        "that meet the composition tolerances. Default 0 "
                        "(off). Try 0.01-0.1 to bias toward lower duty.")
    p.add_argument('--max-y-top', type=float, default=0.95,
                   help="Reject trials whose overhead exceeds this MASS "
                        "fraction. Ethanol/water azeotropes near 95.6 wt%% at "
                        "1 atm and LOWER at pressure, so simple distillation "
                        "cannot cross it. Default 0.95 is deliberately "
                        "conservative and is NOT the true azeotrope at 3.1 "
                        "atm -- set it to the real value for this thermo "
                        "package once determined.")
    p.add_argument('--min-recovery', type=float, default=0.50,
                   help="Reject trials sending less than this fraction of "
                        "fed ethanol to the overhead (default 0.50).")
    p.add_argument('--n-coarse', type=int, default=7)
    p.add_argument('--n-refine', type=int, default=5)
    return p.parse_args()


def _find_ancestor_with_file(start, sentinel):
    cur = start.resolve()
    for _ in range(12):
        if (cur / sentinel).exists():
            return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    raise FileNotFoundError(f"no '{sentinel}' above {start}")


_HERE = Path(__file__).resolve().parent
_CORNSTOVER = _HERE.parent
_CBP = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ = _find_ancestor_with_file(_CBP.parent, 'ATJ') / 'ATJ'
_SHARED = _CBP / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation'
_OLDCODE = _CBP / 'Old Code'   # gsa.py lives here after the repo reorg
for _p in reversed((str(_CORNSTOVER), str(_CBP), str(_ATJ), str(_HERE),
                    str(_SHARED), str(_OLDCODE))):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load(fn, tag):
    """Cache-bypassing direct file load -- same pattern used throughout
    this project after repeated stale-sys.modules bugs."""
    p = os.path.join(_HERE, fn)
    if not os.path.isfile(p):
        p = None
        for e in sys.path:
            c = os.path.join(e, fn)
            if os.path.isfile(c):
                p = c
                break
        if p is None:
            raise FileNotFoundError(f"could not find {fn}")
    spec = importlib.util.spec_from_file_location(f'stagesweep__{tag}', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main():
    args = _parse_args()

    print("=" * 74)
    print("STAGE COUNT SWEEP -- can more stages reach Kubis's targets?")
    print("=" * 74)
    print(f"  stage counts   : {args.stages}")
    print(f"  reflux bounds  : {tuple(args.reflux_bounds)}")
    print(f"  boilup bounds  : {tuple(args.boilup_bounds)}")
    print(f"  y_top tol      : +/-{args.y_rtol*100:.0f}%  "
          f"-> [{0.925*(1-args.y_rtol):.4f}, {0.925*(1+args.y_rtol):.4f}]")
    if args.x_two_sided:
        print(f"  x_bot tol      : +/-{args.x_rtol*100:.0f}% (two-sided)")
    else:
        print(f"  x_bot tol      : <= {0.0005*(1+args.x_rtol):.6f} "
              f"(ONE-SIDED -- purer than target passes)")
    if args.prefer_low_reflux:
        print(f"  selection      : LEXICOGRAPHIC -- among points meeting both")
        print(f"                   tolerances, the LOWEST-REFLUX (lowest duty)")
        print(f"                   point wins")
    if args.reflux_penalty:
        print(f"  reflux penalty : {args.reflux_penalty} "
              f"(weighted tie-breaker; --prefer-low-reflux is better behaved)")
    print(f"  azeotrope guard: reject y_top > {args.max_y_top} (mass frac)")
    print(f"  recovery guard : reject EtOH recovery < {args.min_recovery*100:.0f}%")
    print(f"  grid           : {args.n_coarse} coarse / {args.n_refine} refine")
    if args.vapor_stage or args.recycle_stage:
        print(f"  feed stages    : EXPLICIT override "
              f"(vapor={args.vapor_stage}, recycle={args.recycle_stage})")
    elif args.scale_feeds:
        print(f"  feed stages    : scaled proportionally (Kubis 16/24, 10/24)")
    else:
        print(f"  feed stages    : fixed at Kubis's absolute 16 / 10")
    print()
    print("  Building the real system once to get REAL feed streams...")
    print("  (this takes a couple of minutes; the sweep itself is fast)")
    print()

    _rect_mod = _load('rectification_column.py', 'rect')
    RectificationColumn = _rect_mod.RectificationColumn
    _pellet = _load('pellet_scenario_poplar.py', 'pellet')
    _driver = _load('scenario_ii_integration_driver_cornstover.py', 'driver')
    _splice = _load('tier_b_live_splice_cornstover.py', 'splice')
    from cbp_etj_biorefinery_cornstover_kubis import (
        build_integrated_biorefinery, KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG)

    baseline = build_integrated_biorefinery(
        cepci=_driver.KUBIS_CEPCI_2019,
        cornstover_price=_driver.KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
        build_etj=False)
    pellet = _pellet.apply_pellet_scenario(
        baseline, pellet_price=_driver.KUBIS_PELLET_PRICE_USD_PER_KG,
        natural_gas_price=KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG)
    report = {}
    report.update(_driver.apply_tier_a_live_splices(pellet, run_resimulate=True))

    FE = pellet['F']

    # The two real feeds this column sees, taken live from the system.
    # Beer stripper overhead: build it the same way the splice does, so the
    # vapor feed is the real post-stripper stream, not an assumption.
    tb = _splice.apply_tier_b_live_splice(pellet, report, run_resimulate=False)
    if not tb.get('applied'):
        print("  ABORT: Tier B splice did not apply; cannot get real feeds.")
        print(f"  reason: {report.get('tier_b_live_splice_abort_reason')}")
        return

    # Get the TWO real feeds. Two places they can live:
    #
    #  (a) the two-feed RectificationColumn takes them as ins[0]/ins[1]
    #      directly; or
    #  (b) the single-feed RectificationColumnBD adapter pools them through
    #      an internal Mixer first, so the column itself has one inlet but
    #      the MIXER has both -- which is exactly the two streams we want.
    #
    # (b) is the cheaper path and is what a default (non---two-feed) splice
    # produces, so prefer it rather than forcing an expensive two-feed
    # splice (which would run a full grid search just to hand us streams).
    rect_live = FE.unit.T6_LiveRectification
    vapor_feed_real = recycle_feed_real = None

    if len(rect_live.ins) >= 2:
        vapor_feed_real, recycle_feed_real = rect_live.ins[0], rect_live.ins[1]
        src = 'two-feed column ins[0]/ins[1]'
    else:
        mixer = None
        for candidate_id in ('T6_LiveRectification_mixer',):
            mixer = getattr(FE.unit, candidate_id, None)
            if mixer is not None:
                break
        if mixer is None:
            mixer = getattr(rect_live, '_mixer', None)
        if mixer is not None and len(mixer.ins) >= 2:
            vapor_feed_real, recycle_feed_real = mixer.ins[0], mixer.ins[1]
            src = f'single-feed adapter mixer ({mixer.ID}) ins[0]/ins[1]'

    if vapor_feed_real is None or recycle_feed_real is None:
        print("  ABORT: could not locate the two real feed streams. The live "
              "rectification column has "
              f"{len(rect_live.ins)} inlet(s) and no usable upstream mixer "
              "was found. Inspect FE.unit for the mixer's real ID.")
        return
    print(f"  (feeds taken from: {src})")

    print("=" * 74)
    print("REAL FEED STREAMS (pulled live, not assumed)")
    print("=" * 74)
    for label, s in (('wet vapor  ', vapor_feed_real),
                     ('sieve recyc', recycle_feed_real)):
        ef = (s.imass['Ethanol'] / s.F_mass) if s.F_mass > 0 else 0.0
        print(f"  {label}: {s.ID:<28} {s.F_mass:>12,.1f} kg/hr  "
              f"EtOH {ef*100:>5.2f} wt%  T={s.T-273.15:>6.1f} C  "
              f"P={s.P/101325:.2f} atm  phase={s.phase}")
    print()

    y_target, x_target = 0.925, 0.0005
    print("=" * 74)
    print(f"SWEEP  (targets: y_top={y_target} wt%, x_bot={x_target} wt%)")
    print("=" * 74)
    header = (f"{'stages':>7} {'vfeed':>6} {'rfeed':>6} {'reflux':>8} "
              f"{'boilup':>8} {'y_top':>9} {'x_bot':>10} {'ovhd kg/hr':>11} "
              f"{'EtOHrec':>8} {'hit?':>6} {'sec':>6}")
    print(header)
    print("-" * len(header))

    results = []
    for N in args.stages:
        # Decide feed stages (Kubis numbers 1-indexed from top; the class
        # takes 0-indexed).
        if args.vapor_stage or args.recycle_stage:
            v1 = args.vapor_stage or 16
            r1 = args.recycle_stage or 10
        elif args.scale_feeds:
            v1 = max(2, round(N * 16 / 24))
            r1 = max(1, round(N * 10 / 24))
        else:
            v1 = 16
            r1 = 10
        if v1 >= N or r1 >= N or r1 >= v1:
            print(f"{N:>7} {v1:>6} {r1:>6}   SKIPPED -- invalid feed stages "
                  f"for this stage count (need recycle < vapor < N).")
            continue

        t0 = time.time()
        try:
            col = RectificationColumn(
                None,
                ins=[vapor_feed_real.copy(), recycle_feed_real.copy()],
                outs=['.sweep_vap', '.sweep_liq'],
                wet_vapor_feed_stage=v1 - 1,
                sieve_recycle_feed_stage=r1 - 1,
                N_stages=N,
                y_top_target=y_target,
                x_bot_target=x_target,
            )
            col._specifications = []       # we drive the search explicitly
            col._solve_composition_targets(
                reflux_bounds=tuple(args.reflux_bounds),
                boilup_bounds=tuple(args.boilup_bounds),
                n_coarse=args.n_coarse,
                n_refine=args.n_refine,
                y_top_rtol=args.y_rtol,
                x_bot_rtol=args.x_rtol,
                x_bot_one_sided=not args.x_two_sided,
                reflux_penalty_weight=args.reflux_penalty,
                prefer_low_reflux=args.prefer_low_reflux,
                max_y_top=args.max_y_top,
                min_ethanol_recovery=args.min_recovery,
            )
            y = col.achieved_y_top
            x = col.achieved_x_bot
            hit = col.composition_converged
            elapsed = time.time() - t0
            ys = f"{y:.4f}" if y is not None else "   --  "
            xs = f"{x:.6f}" if x is not None else "    --   "
            # Overhead flow and ethanol recovery -- without these, a
            # "perfect" composition can hide a physically meaningless split.
            try:
                ovhd = col.outs[0].F_mass
                etoh_in = sum(st.imass['Ethanol'] for st in col.ins)
                rec = (col.outs[0].imass['Ethanol'] / etoh_in * 100
                       if etoh_in > 0 else 0.0)
                ovhd_s, rec_s = f"{ovhd:,.0f}", f"{rec:.1f}%"
            except Exception:
                ovhd_s, rec_s = "   --   ", "   --  "
            print(f"{N:>7} {v1:>6} {r1:>6} {col.reflux:>8.3f} "
                  f"{col.boilup:>8.3f} {ys:>9} {xs:>10} {ovhd_s:>11} "
                  f"{rec_s:>8} {'YES' if hit else 'no':>6} {elapsed:>6.1f}")
            results.append((N, v1, r1, col.reflux, col.boilup, y, x, hit))
        except Exception as e:
            elapsed = time.time() - t0
            print(f"{N:>7} {v1:>6} {r1:>6}   FAILED: "
                  f"{type(e).__name__}: {str(e)[:60]}  ({elapsed:.1f}s)")

    print()
    print("=" * 74)
    print("INTERPRETATION")
    print("=" * 74)
    hits = [r for r in results if r[7]]
    if hits:
        print(f"  {len(hits)} of {len(results)} stage counts HIT both targets:")
        for N, v1, r1, refl, boil, y, x, _ in hits:
            print(f"    - {N} stages (feeds {v1}/{r1}): reflux={refl:.3f}, "
                  f"boilup={boil:.3f}, y_top={y:.4f}, x_bot={x:.6f}")
        print()
        print("  IMPORTANT: Kubis specifies 24 stages. If 24 is NOT among the")
        print("  hits above but a larger count is, that is a real finding to")
        print("  report -- not a parameter to quietly adopt. It would mean the")
        print("  stated stage count, the stated targets, and this system's")
        print("  actual feed composition cannot all be simultaneously true as")
        print("  currently modeled.")
    else:
        print("  NO stage count tested hit both targets.")
        print()
        print("  If y_top climbs steadily with stage count but plateaus below")
        print("  0.925, that is the azeotrope asserting itself -- no number of")
        print("  equilibrium stages gets past it, and the targets would need")
        print("  revisiting (including the mass-vs-mole-fraction question on")
        print("  y_top that is still open).")
        print()
        print("  If y_top does NOT climb with stage count at all, the problem")
        print("  is upstream of stage count -- feed placement, feed thermal")
        print("  condition, or the reflux/boilup bounds.")
    print()
    print("  Reminder: this sweep is column-only. Any promising configuration")
    print("  still has to survive the full live splice + system resimulation")
    print("  before it means anything for MESP.")


if __name__ == '__main__':
    main()
