#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pairB_round5_continuation_sweep_LOCAL.py -- FOR YOU TO RUN LOCALLY.

Tests whether K-seeded continuation (see below) can turn a mostly-degenerate
grid into a mostly-compliant one, and how far a single good seed actually
travels before the solver drifts back onto a bad fixed point -- this is an
empirical question, NOT something to assume. See the chat discussion before
this script for the two things it depends on, verified live before writing
any of this:

  1. bst.MESHDistillation's `use_cache=True` + live-object reuse is BROKEN
     for a standalone (ID=None) instance -- crashes with "no components
     present" even re-simulating the identical object with zero changes.
     NOT used here.
  2. The `partition_data={'K': K_array}` constructor kwarg IS a real,
     working path (goes through the normal, well-exercised hot_start()
     code, not the broken use_cache skip-branch) -- seeding a FRESH column
     with a neighbor's converged K changes which fixed point it lands on.
     This IS what's used here.

METHOD
------
1. BOOTSTRAP: scan the reflux/boilup grid, cold (unseeded), in row-major
   order, until ONE point is found that is COMPLIANT (see definition
   below). This is the anchor. If none is found, the script says so --
   it does NOT force a result.
2. CONTINUATION: breadth-first walk outward from the anchor across the
   grid's 4-connected neighbor graph. Each new point is a FRESH column
   (same safe build-per-point pattern as round 3/4 -- no live-object
   reuse, no use_cache) seeded with `partition_data={'K': K}` from
   whichever already-solved neighbor enqueued it. A point that fails
   (timeout/exception) is marked failed and does not propagate a seed;
   it does not block reaching its neighbors via a different path.
3. Every visited point is classified COMPLIANT or not and recorded.

COMPLIANT means, simultaneously:
  - biosteam's own `.converged` flag is True (checklist item 3: this
    alone is NOT sufficient, see below)
  - MASS y_top in [GATE_THRESHOLD, AZEO_SENTINEL) -- i.e. a real
    separation (>=80% purity) that does NOT hit the phantom-perfect-split
    ceiling (>=99.9% purity with 100% recovery, physically impossible
    per this project's own azeotrope calculation, ~95.9 wt% at 3 atm)
  - ethanol recovery (distillate ethanol / total feed ethanol) >=
    MIN_RECOVERY -- excludes the OTHER degenerate pattern found in round
    4 (near-zero distillate flow reporting a meaningless high "purity"
    ratio on a physically negligible trickle)

Both degenerate patterns found in round 4 pass biosteam's `converged`
check; COMPLIANT is a stricter, physically-motivated bar on top of it,
not a replacement for it.

WHAT THIS DOES NOT ASSUME: that a single seed, reused as a fixed default
for every future build regardless of target (reflux, boilup), would work
everywhere. It doesn't -- continuation here re-seeds from the NEAREST
already-solved neighbor at every step, precisely because a K-seeded test
in the chat discussion showed the SAME target spec converging to a
DIFFERENT answer depending on the seed. This script measures how far a
verified-good seed actually travels through parameter space before that
divergence catches up with it -- read the seed-radius numbers at the end
as evidence on that question, not as confirmation of it.

TUNING
------
    --feed-stages "23,21"   Vapor,liquid feed stage indices (or a single
                            index for the pooled config). Default "23,21"
                            -- round 4's WORST config (7/36 azeo-violating
                            at independent cold starts), the sharpest test.
    --pooled                Treat --feed-stages as a single pooled stage.
    --reflux-n / --boilup-n Grid density. Default 6x6=36 (matches round 4
                            per-config grid, for a direct comparison).
    --gate-threshold        Default 0.80 (mass fraction).
    --azeo-sentinel         Default 0.999 (mass fraction).
    --min-recovery          Default 0.50 (fraction of feed ethanol).
    --timeout-s             Per-point hard wall-clock cap. Default 20.
    --out-prefix            Output file prefix.

If round 4's own pairB_round4_finegrid_sweep_results.json is present in
the current directory, this script loads it (best-effort, skips silently
if missing/unparseable) and prints the SAME config's independent-cold-
start baseline numbers side by side with this run's continuation numbers,
so the comparison is real and immediate, not something you look up later.

Run
----
    python3 pairB_round5_continuation_sweep_LOCAL.py
    python3 pairB_round5_continuation_sweep_LOCAL.py --feed-stages "12,9"
"""
from __future__ import annotations
import argparse
import json
import re as _re
import sys
import time
import multiprocessing as mp
from collections import deque
import biosteam as bst
import numpy as np


class _AttemptTimeout(Exception):
    pass


class _Tee:
    def __init__(self, *streams):
        self._streams = streams

    def write(self, data):
        for s in self._streams:
            s.write(data)

    def flush(self):
        for s in self._streams:
            s.flush()


parser = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument('--feed-stages', type=str, default='23,21')
parser.add_argument('--pooled', action='store_true')
parser.add_argument('--reflux-n', type=int, default=6)
parser.add_argument('--boilup-n', type=int, default=6)
parser.add_argument('--gate-threshold', type=float, default=0.80)
parser.add_argument('--azeo-sentinel', type=float, default=0.999)
parser.add_argument('--min-recovery', type=float, default=0.50)
parser.add_argument('--timeout-s', type=float, default=20.0)
parser.add_argument('--out-prefix', type=str, default='pairB_round5_continuation_sweep')
args = parser.parse_args()

FEED_STAGES = [int(x) for x in args.feed_stages.split(',')]
CONFIG_LABEL = (f"POOLED_stage{FEED_STAGES[0]}" if args.pooled
                else f"SPLIT_{FEED_STAGES[0]}_{FEED_STAGES[1]}")

_txt_path = f'{args.out_prefix}_output.txt'
_json_path = f'{args.out_prefix}_results.json'
_log_file = open(_txt_path, 'w')
sys.stdout = _Tee(sys.stdout, _log_file)

_FORK_CTX = mp.get_context('fork')


def _subprocess_target(fn, fn_args, queue):
    try:
        queue.put(('ok', fn(*fn_args)))
    except Exception as e:  # noqa: BLE001 -- must report, not swallow (checklist item 2)
        queue.put(('error', repr(e)))


def run_with_hard_timeout(fn, seconds, *fn_args):
    q = _FORK_CTX.Queue()
    p = _FORK_CTX.Process(target=_subprocess_target, args=(fn, fn_args, q))
    p.start()
    p.join(seconds)
    if p.is_alive():
        p.terminate(); p.join(1.0)
        if p.is_alive():
            p.kill(); p.join(2.0)  # SIGKILL -- unconditional, unblockable
        raise _AttemptTimeout(f"hard-killed after {seconds}s (pid {p.pid})")
    if not q.empty():
        status, payload = q.get()
        if status == 'ok':
            return payload
        raise RuntimeError(f"subprocess raised: {payload}")
    raise RuntimeError(f"subprocess exited (code={p.exitcode}) with no result")


print("biosteam version:", bst.__version__)
assert bst.__version__ == '2.44.3', "version mismatch -- evidence invalid, stop and report this"

bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)
print("Gamma class:", bst.settings.thermo.Gamma)
print(f"CONFIG: {CONFIG_LABEL}  feed_stages={FEED_STAGES}  pooled={args.pooled}")
print(f"COMPLIANT = converged AND {args.gate_threshold} <= y_mass < {args.azeo_sentinel} "
      f"AND ethanol_recovery >= {args.min_recovery}")

N_STAGES = 24
P_TOP = 3.1 * 101325.0
DP = 0.006 * 101325.0
REFLUX_RANGE = (1.67, 4.83)
BOILUP_RANGE = (0.5, 3.4)
REFLUX_POINTS = list(np.round(np.linspace(*REFLUX_RANGE, args.reflux_n), 4))
BOILUP_POINTS = list(np.round(np.linspace(*BOILUP_RANGE, args.boilup_n), 4))


def build_clean_feeds(tag):
    """Identical clean binary streams used in rounds 2-4."""
    wet_vapor = bst.Stream(f'wv_{tag}', Water=6800, Ethanol=2650, phase='g', T=356.0)
    sieve_recycle = bst.Stream(f'sr_{tag}', Water=1100, Ethanol=190, phase='l', T=320.0)
    return wet_vapor, sieve_recycle


_v0, _l0 = build_clean_feeds('checkfeed')
TOTAL_FEED_ETHANOL = _v0.imass['Ethanol'] + _l0.imass['Ethanol']
print(f"Total feed ethanol (fixed, identical every point): {TOTAL_FEED_ETHANOL:,.2f} kg/hr\n")


def set_reflux_boilup(col, reflux, boilup):
    B_top = float('inf') if reflux == 0 else 1.0 / reflux
    top_stage, bot_stage = col.stages[0], col.stages[-1]
    top_stage.set_specification(B=B_top, Q=None, T=None, P=P_TOP)
    bot_stage.set_specification(B=boilup, Q=None, T=None, P=P_TOP + (N_STAGES - 1) * DP)


def solve_point(tag, reflux, boilup, K_seed):
    """Fresh column every call -- no use_cache, no live-object reuse (both
    confirmed broken for this class/version). K_seed (or None) goes through
    the officially-supported partition_data constructor path."""
    v, l = build_clean_feeds(tag)
    if args.pooled:
        pooled = bst.Stream(f'pooled_{tag}')
        pooled.mix_from([v, l])
        ins = [pooled]
    else:
        ins = [v, l]
    partition_data = {'K': np.asarray(K_seed)} if K_seed is not None else None
    col = bst.MESHDistillation(
        None, ins=ins, outs=[f'.{tag}_top', f'.{tag}_bot'],
        LHK=('Ethanol', 'Water'), N_stages=N_STAGES, feed_stages=FEED_STAGES,
        reflux=REFLUX_POINTS[0], boilup=BOILUP_POINTS[0], P=P_TOP, maxiter=300,
        partition_data=partition_data,
    )
    for i, stage in enumerate(col.stages):
        stage.P = P_TOP + i * DP
    set_reflux_boilup(col, reflux, boilup)
    col.simulate()
    dist, bot = col.outs
    y_mass = dist.imass['Ethanol'] / dist.F_mass if dist.F_mass > 0 else 0.0
    recovery = dist.imass['Ethanol'] / TOTAL_FEED_ETHANOL
    F_in = sum(s.F_mass for s in col.ins)
    mb_err = abs(dist.F_mass + bot.F_mass - F_in) / F_in if F_in > 0 else float('nan')
    K_out = col.stages[0].partition.K
    return dict(y_mass=y_mass, converged=bool(col.converged), ethanol_recovery=recovery,
                mass_bal_err=mb_err, K=list(map(float, K_out)))


def classify(r):
    if r is None:
        return 'FAILED'
    if not r['converged']:
        return 'not_converged'
    if r['y_mass'] < args.gate_threshold:
        return 'below_gate'
    if r['y_mass'] >= args.azeo_sentinel:
        return 'phantom_split_suspect'
    if r['ethanol_recovery'] < args.min_recovery:
        return 'near_zero_collapse_suspect'
    return 'COMPLIANT'


ni, nj = len(REFLUX_POINTS), len(BOILUP_POINTS)
grid_status = [[None] * nj for _ in range(ni)]  # 'COMPLIANT'/other label/None=unvisited
grid_result = [[None] * nj for _ in range(ni)]
n_timeout = 0

print("=" * 100)
print("STEP 1: BOOTSTRAP -- cold scan for one compliant anchor point")
print("=" * 100)
anchor = None
t0 = time.time()
for i, r in enumerate(REFLUX_POINTS):
    for j, b in enumerate(BOILUP_POINTS):
        tag = _re.sub(r'[^A-Za-z0-9_]', '', f"boot_{i}_{j}")
        try:
            res = run_with_hard_timeout(solve_point, args.timeout_s, tag, r, b, None)
        except Exception as e:
            res = None
            n_timeout += 1
        label = classify(res)
        grid_status[i][j] = label
        grid_result[i][j] = res
        print(f"  reflux={r:.3f} boilup={b:.3f} -> {label}"
              + (f"  y_mass={res['y_mass']:.4f} recovery={res['ethanol_recovery']:.4f}" if res else ""))
        if label == 'COMPLIANT':
            anchor = (i, j)
            break
    if anchor:
        break

if anchor is None:
    print("\nNO COMPLIANT POINT FOUND IN COLD BOOTSTRAP SCAN. Stopping -- this is a real "
          "result (this config/grid may simply have no compliant cold-start anywhere in "
          "range), not a bug to paper over. No continuation to run without an anchor.")
else:
    ai, aj = anchor
    print(f"\nANCHOR FOUND at reflux={REFLUX_POINTS[ai]}, boilup={BOILUP_POINTS[aj]} "
          f"after {time.time()-t0:.1f}s bootstrap scan.\n")

    print("=" * 100)
    print("STEP 2: CONTINUATION -- BFS outward from anchor, each point seeded from the "
          "nearest already-solved neighbor's K")
    print("=" * 100)
    visited = {anchor}
    queue = deque([anchor])
    n_compliant = 1  # the anchor itself
    n_visited = 1
    while queue:
        i, j = queue.popleft()
        seed_K = grid_result[i][j]['K'] if grid_result[i][j] else None
        for di, dj in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            ni_, nj_ = i + di, j + dj
            if not (0 <= ni_ < ni and 0 <= nj_ < nj) or (ni_, nj_) in visited:
                continue
            visited.add((ni_, nj_))
            r, b = REFLUX_POINTS[ni_], BOILUP_POINTS[nj_]
            tag = _re.sub(r'[^A-Za-z0-9_]', '', f"cont_{ni_}_{nj_}")
            try:
                res = run_with_hard_timeout(solve_point, args.timeout_s, tag, r, b, seed_K)
            except Exception:
                res = None
                n_timeout += 1
            label = classify(res)
            grid_status[ni_][nj_] = label
            grid_result[ni_][nj_] = res
            n_visited += 1
            if label == 'COMPLIANT':
                n_compliant += 1
            # PROPAGATE_FROM_ANY_CONVERGED: unlike the first version of this
            # script (which only continued the walk from COMPLIANT points --
            # confirmed to die after one ring on SPLIT_23_21's default grid,
            # 5/36 visited), this propagates from ANY converged point,
            # compliant or not, so the walk can actually cross a
            # non-compliant patch instead of stopping at it. This tests
            # whether the earlier result was "continuation genuinely can't
            # reach further" or just "this BFS gave up too early."
            if res is not None and res['converged']:
                queue.append((ni_, nj_))
            print(f"  reflux={r:.3f} boilup={b:.3f} (seeded from [{i},{j}]) -> {label}"
                  + (f"  y_mass={res['y_mass']:.4f} recovery={res['ethanol_recovery']:.4f}" if res else ""))

    n_total = ni * nj
    print("\n" + "=" * 100)
    print("SUMMARY -- continuation from a verified anchor")
    print("=" * 100)
    print(f"Grid: {n_total} points ({ni} reflux x {nj} boilup)")
    print(f"Reached by continuation from the anchor: {n_visited}/{n_total}")
    print(f"COMPLIANT (via continuation): {n_compliant}/{n_total} "
          f"({n_compliant/n_total*100:.1f}%)")
    print(f"Timeouts hit: {n_timeout}")
    label_counts = {}
    for row in grid_status:
        for lab in row:
            if lab is not None:
                label_counts[lab] = label_counts.get(lab, 0) + 1
    print("Label breakdown:", label_counts)

    # Best-effort comparison against round 4's independent-cold-start baseline
    # for this SAME config, if that file happens to be sitting in cwd.
    try:
        with open('pairB_round4_finegrid_sweep_results.json') as f:
            r4 = json.load(f)
        row = next((s for s in r4['summary'] if s['config'] == CONFIG_LABEL), None)
        if row:
            baseline_pass = row['n_pass_try1'] + row['n_pass_retry']
            print(f"\nROUND 4 BASELINE for this same config ({CONFIG_LABEL}), independent "
                  f"cold starts, no continuation: {baseline_pass}/{row['n']} passed the 80% "
                  f"gate ({baseline_pass/row['n']*100:.1f}%), of which {row['n_azeo_suspect']} "
                  f"were azeotrope-violation-suspect (not the same as COMPLIANT here, but the "
                  f"closest comparable number).")
        else:
            print(f"\n(No round-4 baseline row found for config '{CONFIG_LABEL}' -- "
                  f"skip comparison.)")
    except (FileNotFoundError, json.JSONDecodeError, KeyError):
        print("\n(pairB_round4_finegrid_sweep_results.json not found or unreadable in this "
              "directory -- skipping baseline comparison. Not an error, just no reference "
              "point available.)")

with open(_json_path, 'w') as f:
    json.dump(dict(config=CONFIG_LABEL, feed_stages=FEED_STAGES, pooled=args.pooled,
                    reflux_points=REFLUX_POINTS, boilup_points=BOILUP_POINTS,
                    anchor=anchor, grid_status=grid_status, grid_result=grid_result,
                    gate_threshold=args.gate_threshold, azeo_sentinel=args.azeo_sentinel,
                    min_recovery=args.min_recovery),
              f, indent=1, default=str)
print(f"\nFull structured results written to {_json_path}")
print(f"This full transcript written to {_txt_path}")
print("\nHand either file back for analysis -- no re-run needed.")

sys.stdout = sys.__stdout__
_log_file.close()
