#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pairB_round6_newsolver_dense_sweep_LOCAL.py -- FOR YOU TO RUN LOCALLY, in the
NEW virtual environment (py312_biosteam_latest / biosteam >= 2.50), NOT the
pinned 2.44.3 environment every earlier round in this investigation used.

PURPOSE: a direct, apples-to-apples rerun of round 4's dense feed-stage-pair
sweep (pairB_round4_finegrid_sweep_LOCAL.py), same grid, same feeds, same
gate definitions, on the current biosteam release -- to get a real
quantitative before/after, not just the 3 anecdotal points already checked
live in the chat (which did fix both known degenerate patterns: the pooled
"phantom perfect split" and the split-feed near-zero-distillate collapse).

WHAT CHANGED FROM ROUND 4 (verified live before writing this, not assumed):
  - `col.converged` no longer exists on MultiStageEquilibrium/MESHDistillation
    in the new biosteam -- it was REMOVED, not renamed. Replaced here with
    `col.residual()`, a real callable that returns the sum-of-squared
    governing-equation residuals (verified: ~1e-7 on a normal solve). This
    is reported as a diagnostic; it is NOT used as a hard pass/fail gate on
    its own here, since round 4's evidence trail never calibrated what
    residual value should be considered "too high" for THIS system --
    the physical-plausibility checks (gate threshold, azeotrope sentinel,
    recovery floor) remain the actual compliance gate, as in round 5.
  - `fallback_maxiter`, `molar_tolerance`, `relative_molar_tolerance` no
    longer exist either -- verified via hasattr() checks live. Replaced
    with `tolerance` / `relative_tolerance`. There is no more separate
    "fallback" solver concept to configure -- the new default algorithm
    cascade (`inside out` -> `phenomena` -> `simultaneous correction` ->
    `sequential modular`) handles that internally.
  - Round 3/4's 3-attempt homotopy escalation (attempt_1/2/3, each with a
    bigger maxiter and a manual warm-start) is REMOVED here, not just
    simplified -- the new solver's own multi-algorithm cascade is a more
    principled version of exactly that idea, run automatically on every
    single call. Round 5 also showed our own hand-rolled neighbor-seeded
    continuation made things WORSE on the old solver; there is no reason
    to assume a hand-rolled per-point homotopy would do better here, and
    every earlier round's evidence argues for trusting the solver's own
    internal robustness over reinventing it. This is also why this script
    is much smaller than round 4's version.
  - The hard fork+SIGKILL wall-clock ceiling per point is KEPT. The new
    solver being more robust does not mean it cannot still hang on some
    pathological (feed_stages, reflux, boilup) combination; the safety
    net costs nothing when unused and prevents an unbounded hang when it
    is needed.
  - `ethanol_recovery` is now tracked per point (round 4 did not track
    this; round 5 added it and found it essential for catching the
    near-zero-distillate collapse pattern, which a purity ratio alone
    cannot distinguish from a real high-purity result).

GATE (same definitions as rounds 4/5, for direct comparability):
  - GATE_THRESHOLD = 0.80 mass fraction ethanol in distillate
  - AZEOTROPE_SUSPECT_SENTINEL = 0.999 mass fraction (this project's own
    live calculation put the real ethanol-water azeotrope at ~0.959 mass
    fraction at 3.1 atm; 0.999 is a deliberately generous sentinel so this
    flag only fires on the clearly-impossible cases, not near-azeotrope
    legitimate results)
  - MIN_RECOVERY = 0.50 (fraction of feed ethanol reaching the distillate)

Run
----
    python3 pairB_round6_newsolver_dense_sweep_LOCAL.py
    (same --stage-step/--reflux-n/--boilup-n/--configs-limit flags as round 4)
"""
from __future__ import annotations
import argparse
import json
import re as _re
import sys
import time
import multiprocessing as mp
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
parser.add_argument('--stage-step', type=int, default=6)
parser.add_argument('--reflux-n', type=int, default=4)
parser.add_argument('--boilup-n', type=int, default=4)
parser.add_argument('--residual-threshold', type=float, default=1e-2,
                     help='Max acceptable col.residual() for COMPLIANT, given the stark bimodal '
                          'gap observed (good solves ~1e-5 to 1e-7, bad ones >>1, some >1e5).')
parser.add_argument('--configs-limit', type=int, default=None)
parser.add_argument('--skip-configs', type=int, default=0,
                     help='Skip the first N configs (resume after a killed run without redoing completed configs).')
parser.add_argument('--gate-threshold', type=float, default=0.80)
parser.add_argument('--azeo-sentinel', type=float, default=0.999)
parser.add_argument('--min-recovery', type=float, default=0.50)
parser.add_argument('--timeout-s', type=float, default=25.0)
parser.add_argument('--out-prefix', type=str, default='pairB_round6_newsolver_dense_sweep')
args = parser.parse_args()

_txt_path = f'{args.out_prefix}_output.txt'
_json_path = f'{args.out_prefix}_results.json'
_log_file = open(_txt_path, 'w')
sys.stdout = _Tee(sys.stdout, _log_file)

_FORK_CTX = mp.get_context('fork')


def _subprocess_target(fn, fn_args, queue):
    try:
        queue.put(('ok', fn(*fn_args)))
    except Exception as e:  # noqa: BLE001 -- must report, not swallow
        queue.put(('error', repr(e)))


def run_with_hard_timeout(fn, seconds, *fn_args):
    q = _FORK_CTX.Queue()
    p = _FORK_CTX.Process(target=_subprocess_target, args=(fn, fn_args, q))
    p.start()
    p.join(seconds)
    if p.is_alive():
        p.terminate(); p.join(1.0)
        if p.is_alive():
            p.kill(); p.join(2.0)
        raise _AttemptTimeout(f"hard-killed after {seconds}s (pid {p.pid})")
    if not q.empty():
        status, payload = q.get()
        if status == 'ok':
            return payload
        raise RuntimeError(f"subprocess raised: {payload}")
    raise RuntimeError(f"subprocess exited (code={p.exitcode}) with no result")


print("biosteam version:", bst.__version__)
_v = tuple(int(x) for x in bst.__version__.split('.')[:2])
assert _v >= (2, 50), (
    f"This script targets the NEW biosteam API (>=2.50; 2.44.3's API is "
    f"materially different -- no .residual(), has .converged, different "
    f"tolerance attribute names). Got {bst.__version__}. If you meant to "
    f"run the OLD-API sweep, use pairB_round4_finegrid_sweep_LOCAL.py in "
    f"the original pinned environment instead.")

GATE_THRESHOLD = args.gate_threshold
AZEOTROPE_SUSPECT_SENTINEL = args.azeo_sentinel
MIN_RECOVERY = args.min_recovery

bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)
print("Gamma class:", bst.settings.thermo.Gamma)
print(f"GATE: {GATE_THRESHOLD} <= y_mass < {AZEOTROPE_SUSPECT_SENTINEL} "
      f"AND ethanol_recovery >= {MIN_RECOVERY}")

N_STAGES = 24
P_TOP = 3.1 * 101325.0
DP = 0.006 * 101325.0
REFLUX_RANGE = (1.67, 4.83)
BOILUP_RANGE = (0.5, 3.4)
REFLUX_POINTS = list(np.round(np.linspace(*REFLUX_RANGE, args.reflux_n), 4))
BOILUP_POINTS = list(np.round(np.linspace(*BOILUP_RANGE, args.boilup_n), 4))
STAGE_SET = sorted(set(list(range(0, 24, max(args.stage_step, 1))) + [23]))


def build_clean_feeds(tag):
    """Identical clean binary streams used in every prior round."""
    wet_vapor = bst.Stream(f'wv_{tag}', Water=6800, Ethanol=2650, phase='g', T=356.0)
    sieve_recycle = bst.Stream(f'sr_{tag}', Water=1100, Ethanol=190, phase='l', T=320.0)
    return wet_vapor, sieve_recycle


_v0, _l0 = build_clean_feeds('checkfeed')
TOTAL_FEED_ETHANOL = _v0.imass['Ethanol'] + _l0.imass['Ethanol']
print(f"Fixed feed ethanol (identical every point): {TOTAL_FEED_ETHANOL:,.2f} kg/hr\n")


def solve_point(tag, feed_stages, pooled, reflux, boilup):
    v, l = build_clean_feeds(tag)
    if pooled:
        pooled_feed = bst.Stream(f'pooled_{tag}')
        pooled_feed.mix_from([v, l])
        ins = [pooled_feed]
    else:
        ins = [v, l]
    col = bst.MESHDistillation(
        None, ins=ins, outs=[f'.{tag}_top', f'.{tag}_bot'],
        LHK=('Ethanol', 'Water'), N_stages=N_STAGES, feed_stages=feed_stages,
        reflux=reflux, boilup=boilup, P=P_TOP, maxiter=300,
    )
    col.tolerance = 1e-4          # was molar_tolerance in the old API
    col.relative_tolerance = 1e-6  # was relative_molar_tolerance in the old API
    for i, stage in enumerate(col.stages):
        stage.P = P_TOP + i * DP
    col.simulate()
    dist, bot = col.outs
    y_mass = dist.imass['Ethanol'] / dist.F_mass if dist.F_mass > 0 else 0.0
    x_mass = bot.imass['Ethanol'] / bot.F_mass if bot.F_mass > 0 else 0.0
    recovery = dist.imass['Ethanol'] / TOTAL_FEED_ETHANOL
    F_in = sum(s.F_mass for s in col.ins)
    mb_err = abs(dist.F_mass + bot.F_mass - F_in) / F_in if F_in > 0 else float('nan')
    return dict(y_mass=y_mass, x_mass=x_mass, ethanol_recovery=recovery,
                mass_bal_err=mb_err, residual=col.residual(),
                azeotrope_violation_suspect=y_mass >= AZEOTROPE_SUSPECT_SENTINEL)


def classify(r):
    if r is None:
        return 'FAILED'
    if r['y_mass'] < GATE_THRESHOLD:
        return 'below_gate'
    if r['y_mass'] >= AZEOTROPE_SUSPECT_SENTINEL:
        return 'phantom_split_suspect'
    if r['ethanol_recovery'] < MIN_RECOVERY:
        return 'near_zero_collapse_suspect'
    # NEW in this revision: a physically-plausible output is NOT sufficient --
    # the round-6 full run found 208/576 (36%) of points that passed every
    # check above still had col.residual() many orders of magnitude above a
    # genuinely converged solve (~1e-5 to 1e-7 normally; some rejected ones
    # were >1e5). An unconverged intermediate state can coincidentally land
    # on a plausible-looking composition; this check catches that directly
    # rather than trusting the output alone.
    if r['residual'] > args.residual_threshold:
        return 'high_residual_suspect'
    return 'COMPLIANT'


CONFIGS = [('POOLED_stageMid', [STAGE_SET[len(STAGE_SET) // 2]], True)]
_pairs = [(i, j) for idx, i in enumerate(STAGE_SET) for j in STAGE_SET if j > i]
for (i, j) in _pairs:
    CONFIGS.append((f'SPLIT_{j}_{i}', [j, i], False))
CONFIGS = CONFIGS[args.skip_configs:]
if args.configs_limit is not None:
    CONFIGS = CONFIGS[:args.configs_limit]

n_total = len(CONFIGS) * len(REFLUX_POINTS) * len(BOILUP_POINTS)
print(f"STAGE_SET={STAGE_SET} -> {len(CONFIGS)} configs "
      f"x {len(REFLUX_POINTS)}x{len(BOILUP_POINTS)} grid = {n_total} points\n")

all_results = {}
summary_rows = []
n_done = 0
n_timeout = 0
t_start = time.time()

try:
    for label, feed_stages, pooled in CONFIGS:
        print("=" * 100)
        print(f"CONFIG: {label}  feed_stages={feed_stages}  pooled={pooled}")
        print("=" * 100)
        rows = []
        for r in REFLUX_POINTS:
            for b in BOILUP_POINTS:
                tag = _re.sub(r'[^A-Za-z0-9_]', '', f"{label}_{r}_{b}".replace('.', 'p'))
                try:
                    res = run_with_hard_timeout(solve_point, args.timeout_s, tag, feed_stages, pooled, r, b)
                except Exception as e:
                    res = None
                    n_timeout += 1
                label_ = classify(res)
                n_done += 1
                print(f"  reflux={r:.3f} boilup={b:.3f} -> {label_:>26}"
                      + (f"  y_mass={res['y_mass']:.4f} recovery={res['ethanol_recovery']:.4f} "
                         f"residual={res['residual']:.2e}" if res else "  (failed/timeout)"))
                rows.append(dict(reflux=r, boilup=b, result=res, classification=label_))
        all_results[label] = rows
        n_compliant = sum(1 for row in rows if row['classification'] == 'COMPLIANT')
        n_azeo = sum(1 for row in rows if row['classification'] == 'phantom_split_suspect')
        n_collapse = sum(1 for row in rows if row['classification'] == 'near_zero_collapse_suspect')
        n_below = sum(1 for row in rows if row['classification'] == 'below_gate')
        n_highresid = sum(1 for row in rows if row['classification'] == 'high_residual_suspect')
        summary_rows.append(dict(config=label, n=len(rows), n_compliant=n_compliant,
                                  n_azeo_suspect=n_azeo, n_near_zero_collapse=n_collapse,
                                  n_below_gate=n_below, n_high_residual=n_highresid))
        elapsed = time.time() - t_start
        print(f"  [progress] {n_done}/{n_total} done, {elapsed:.1f}s elapsed, "
              f"{elapsed/n_done:.2f}s/point avg, est. total {elapsed/n_done*n_total/60:.1f} min\n")
        with open(_json_path, 'w') as f:
            json.dump(dict(summary=summary_rows, all_results=all_results, n_total=n_total,
                            gate_threshold=GATE_THRESHOLD, azeo_sentinel=AZEOTROPE_SUSPECT_SENTINEL,
                            min_recovery=MIN_RECOVERY, residual_threshold=args.residual_threshold, biosteam_version=bst.__version__,
                            run_complete=False),
                      f, indent=1, default=str)
    run_complete = True
except KeyboardInterrupt:
    print("\n*** INTERRUPTED -- partial results preserved in both output files. ***\n")
    run_complete = False

print("\n" + "=" * 100)
print(f"SUMMARY (biosteam {bst.__version__}){' [PARTIAL]' if not run_complete else ''}")
print("=" * 100)
print(f"{'config':>18} {'n':>4} {'COMPLIANT':>10} {'phantom':>9} {'near_zero':>10} {'below_gate':>11} {'high_resid':>11}")
for row in summary_rows:
    print(f"{row['config']:>18} {row['n']:>4} {row['n_compliant']:>10} {row['n_azeo_suspect']:>9} "
          f"{row['n_near_zero_collapse']:>10} {row['n_below_gate']:>11} {row['n_high_residual']:>11}")

total_compliant = sum(r['n_compliant'] for r in summary_rows)
total_azeo = sum(r['n_azeo_suspect'] for r in summary_rows)
total_collapse = sum(r['n_near_zero_collapse'] for r in summary_rows)
total_highresid = sum(r['n_high_residual'] for r in summary_rows)
print(f"\nTOTAL: {total_compliant}/{n_done} COMPLIANT ({total_compliant/max(n_done,1)*100:.1f}%), "
      f"{total_azeo} phantom-split-suspect, {total_collapse} near-zero-collapse-suspect, "
      f"{total_highresid} high-residual-suspect (residual > {args.residual_threshold}), "
      f"{n_timeout} timeouts, out of {n_done}/{n_total} points completed.")

# Best-effort side-by-side comparison against round 4's OLD-solver baseline,
# if that file is sitting in this same directory.
try:
    with open('pairB_round4_finegrid_sweep_results.json') as f:
        r4 = json.load(f)
    r4_total_pass = sum(row['n_pass_try1'] + row['n_pass_retry'] for row in r4['summary'])
    r4_total_azeo = sum(row['n_azeo_suspect'] for row in r4['summary'])
    print(f"\nROUND 4 BASELINE (biosteam 2.44.3, old solver, same grid): "
          f"{r4_total_pass}/{r4['n_total']} passed the 80% gate "
          f"({r4_total_pass/r4['n_total']*100:.1f}%), {r4_total_azeo} azeotrope-violation-suspect. "
          f"NOTE: round 4 had no recovery check, so its 'pass' count is not identical to "
          f"COMPLIANT here (COMPLIANT also excludes the near-zero-collapse pattern round 4 "
          f"couldn't separately detect) -- treat this as directionally comparable, not exact.")
except (FileNotFoundError, json.JSONDecodeError, KeyError):
    print("\n(pairB_round4_finegrid_sweep_results.json not found here -- skipping baseline "
          "comparison. Not an error.)")

with open(_json_path, 'w') as f:
    json.dump(dict(summary=summary_rows, all_results=all_results, n_total=n_total,
                    gate_threshold=GATE_THRESHOLD, azeo_sentinel=AZEOTROPE_SUSPECT_SENTINEL,
                    min_recovery=MIN_RECOVERY, residual_threshold=args.residual_threshold, biosteam_version=bst.__version__,
                    run_complete=run_complete),
              f, indent=1, default=str)
print(f"\nFull results: {_json_path}")
print(f"Full transcript: {_txt_path}")
print("\nHand either file back for analysis -- no re-run needed.")

sys.stdout = sys.__stdout__
_log_file.close()
