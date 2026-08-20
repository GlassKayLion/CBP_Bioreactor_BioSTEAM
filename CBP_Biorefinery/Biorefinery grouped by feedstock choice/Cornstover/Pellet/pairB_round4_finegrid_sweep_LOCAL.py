#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pairB_round4_finegrid_sweep_LOCAL.py

Pair B follow-up, round 4 -- FOR YOU TO RUN LOCALLY, not the agent. This
is the same investigation as pairB_round3_dense_feedstage_sweep.py (see
outputs/RECTIFICATION_DUTY_MESH_REPORT.md, Pair B section) but with a
finer, fully parameterized grid so you control the runtime instead of an
agent burning tokens/wall-clock on it. When it's done, hand the resulting
.txt (and/or .json) file back and it can be read and analyzed directly --
no re-execution needed.

WHAT THIS TESTS
----------------
Whether the azeotrope-violating y_top=1.0000/x_bot=0.000000 pathology in
the two-feed MESHDistillation column is reproduced specifically by
TWO-FEED-STAGE topology (as opposed to pooling the same material into one
feed stage), across a denser sweep of both (a) which stage pair the two
feeds enter at and (b) the reflux/boilup operating point, than the
previous round tested.

GATE BASIS (stated up front, per MULTIAGENT_WORKFLOW_DESIGN.md checklist
item 4 -- this project has a documented history of mass/mole basis
confusion and this script deliberately does not repeat it):

    GATE BASIS = MASS fraction of ethanol in the overhead distillate
    col.outs[0] (the same quantity prior rounds call y_top). Gated,
    reported, and retried on this SAME basis everywhere in this script.
    Mole fraction is also recorded per point as a labeled diagnostic
    cross-check; it never feeds the gate.

PURITY VALIDITY GATE WITH RETRY (unchanged from round 3): for every grid
point, if MASS y_top < GATE_THRESHOLD (default 0.80) on an attempt, that
attempt is invalid -- not recorded as a normal successful point. Each
point gets up to 3 attempts total, escalating solver effort and warm-start
sophistication:

    Attempt 1: fresh column, baseline settings (maxiter=200,
               fallback_maxiter=50), single simulate() at the target.
    Attempt 2: fresh column, bigger iteration budget (maxiter=600,
               fallback_maxiter=200), ONE-STEP homotopy warm start
               (solve an interior point first, then step to target).
    Attempt 3: fresh column, biggest iteration budget (maxiter=1500,
               fallback_maxiter=400), TWO-STEP homotopy warm start.

Every attempt (or exception, or timeout) is recorded. A point that never
clears the gate in 3 attempts is recorded explicitly as
"gate-rejected after 3 attempts" -- it is NEVER silently dropped.

HARD WALL-CLOCK CEILING PER ATTEMPT (unchanged from round 3, and
important to keep -- some (stage-pair, reflux, boilup) combinations,
especially extreme single-stage splits at low reflux/boilup, can spend
many CPU-minutes on one non-converging numba-jitted MESH solve without
ever raising an exception). Each attempt runs in a forked child process;
the parent enforces ATTEMPT_WALLCLOCK_LIMITS_S via p.join(timeout) and
unconditionally SIGKILLs the child on expiry. This is a genuinely hard
bound (SIGKILL cannot be caught/deferred by Python or numba), unlike an
in-process signal.alarm() which was tested in round 3 and found to be
only a soft bound under this workload.

WHAT'S DIFFERENT FROM ROUND 3 (this is the "finer grid" you asked for)
-----------------------------------------------------------------------
Round 3 used a fixed 7-value stage set ({0,4,8,12,16,20,23}, 21 pairs)
and a fixed 4x4=16-point reflux/boilup grid, for 22 configs x 16 = 352
grid points total. This script makes BOTH axes configurable via
command-line flags (see "TUNING" below) and defaults to a denser grid:

    STAGE_STEP=3   -> stage set {0,3,6,9,12,15,18,21,23} (9 values,
                      C(9,2)=36 pairs) + pooled control = 37 configs
    REFLUX_N=6, BOILUP_N=6 (evenly spaced over the same ranges round 2/3
                      used: reflux in [1.67,4.83], boilup in [0.5,3.4])
                      -> 36 grid points per config

    DEFAULT TOTAL: 37 configs x 36 points/config = 1,332 grid points
    (3.8x denser than round 3's 352).

This default is a deliberate middle ground, not the finest possible grid,
because round 3's own log showed EVERY tested point being gate-rejected
(all 3 attempts exhausted) at an average of ~10-20s/point once retries are
included, and some pathological points needed close to the full 40s
worst-case (6+12+22s) ceiling. At that rate 1,332 points is realistically
several hours; the full C(13,2)=78-pair, step=2 grid at 7x7=49 points/config
(3,871 total) could be the better part of a day. RUN THE SMOKE TEST FIRST
(see below) before committing to an overnight run, and dial density up or
down with the flags below based on how fast the smoke test actually runs
on your machine.

TUNING
------
    --stage-step N       Spacing between candidate feed stages, 0..23.
                          Smaller = more stage-pairs = slower. Default 3.
    --reflux-n N         Number of reflux grid points. Default 6.
    --boilup-n N         Number of boilup grid points. Default 6.
    --configs-limit N    Only run the first N configs (for a quick test).
    --gate-threshold X   Purity gate threshold, mass fraction. Default 0.80.
    --out-prefix STR     Prefix for output files. Default
                          'pairB_round4_finegrid_sweep'.

SMOKE TEST (run this FIRST -- takes well under a minute, verifies the
script actually runs end-to-end on your machine before you commit to the
full grid):

    python3 pairB_round4_finegrid_sweep_LOCAL.py \\
        --configs-limit 2 --reflux-n 2 --boilup-n 2

FULL RUN (default grid, as described above):

    python3 pairB_round4_finegrid_sweep_LOCAL.py

FINER RUN (if the smoke test suggests you have time to spare):

    python3 pairB_round4_finegrid_sweep_LOCAL.py --stage-step 2 --reflux-n 7 --boilup-n 7

OUTPUT (this is the point -- hand these back for analysis, no re-run needed)
-----------------------------------------------------------------------
    <out-prefix>_output.txt    Full human-readable run transcript (every
                                print statement in this script, duplicated
                                to this file AND your terminal as it runs
                                -- this is the "resulting textfile").
    <out-prefix>_results.json  Same data, structured, for programmatic
                                reading. Written incrementally after EACH
                                config finishes (not just at the end), so
                                if you interrupt the run partway through,
                                both files still contain everything
                                completed so far -- nothing is lost.

Run
----
    python3 pairB_round4_finegrid_sweep_LOCAL.py [flags]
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
    """Duplicates everything written to it across multiple streams --
    used here to make every print() in this script land in BOTH the
    terminal and the output .txt file, live, as the run progresses."""

    def __init__(self, *streams):
        self._streams = streams

    def write(self, data):
        for s in self._streams:
            s.write(data)

    def flush(self):
        for s in self._streams:
            s.flush()


# --- CLI -------------------------------------------------------------------
parser = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument('--stage-step', type=int, default=3,
                     help='Spacing between candidate feed stages (0..23). Default 3.')
parser.add_argument('--reflux-n', type=int, default=6,
                     help='Number of reflux grid points over [1.67, 4.83]. Default 6.')
parser.add_argument('--boilup-n', type=int, default=6,
                     help='Number of boilup grid points over [0.5, 3.4]. Default 6.')
parser.add_argument('--configs-limit', type=int, default=None,
                     help='Only run the first N configs (smoke-test aid).')
parser.add_argument('--gate-threshold', type=float, default=0.80,
                     help='Purity validity gate, MASS fraction of ethanol. Default 0.80.')
parser.add_argument('--out-prefix', type=str, default='pairB_round4_finegrid_sweep',
                     help="Prefix for output files. Default 'pairB_round4_finegrid_sweep'.")
args = parser.parse_args()

# --- Output textfile, live-tee'd alongside the terminal ---------------------
_txt_path = f'{args.out_prefix}_output.txt'
_json_path = f'{args.out_prefix}_results.json'
_log_file = open(_txt_path, 'w')
sys.stdout = _Tee(sys.stdout, _log_file)

# --- Hard wall-clock ceiling via a forked, hard-killable subprocess --------
# (Unchanged from round 3 -- see docstring above for why this must be a
# real fork+SIGKILL rather than an in-process signal.alarm().)
_FORK_CTX = mp.get_context('fork')


def _subprocess_attempt_target(fn, fn_args, queue):
    try:
        result = fn(*fn_args)
        queue.put(('ok', result))
    except Exception as e:  # noqa: BLE001 -- deliberately broad: any
        # exception in the child must be reported back, not swallowed
        # (checklist item 2), and must not crash the child silently.
        queue.put(('error', repr(e)))


def run_with_hard_timeout(fn, seconds, *fn_args):
    q = _FORK_CTX.Queue()
    p = _FORK_CTX.Process(target=_subprocess_attempt_target, args=(fn, fn_args, q))
    p.start()
    p.join(seconds)
    if p.is_alive():
        p.terminate()
        p.join(1.0)
        if p.is_alive():
            p.kill()  # SIGKILL -- unconditional, unblockable hard kill
            p.join(2.0)
        raise _AttemptTimeout(
            f"hard-killed after {seconds}s wall-clock (subprocess pid {p.pid})")
    if not q.empty():
        status, payload = q.get()
        if status == 'ok':
            return payload
        raise RuntimeError(f"subprocess attempt raised: {payload}")
    raise RuntimeError(
        f"subprocess exited (code={p.exitcode}) without producing a result "
        f"-- likely crashed/segfaulted rather than timing out")


ATTEMPT_WALLCLOCK_LIMITS_S = [6, 12, 22]  # attempt 1, 2, 3 -- calibrated in
# round 3: a genuinely non-converging point is equally non-converging
# whether given 6s or 60s at maxiter=200, so a tight cap only affects how
# fast you DISCOVER that outcome, not the outcome itself; points that DO
# converge on attempt 1 (the common case) are unaffected. Raise these if
# your machine is slow and you see spurious TIMEOUT exceptions on points
# you'd expect to converge quickly.

print("biosteam version:", bst.__version__)
assert bst.__version__ == '2.44.3', "version mismatch -- evidence invalid, stop and report this"

GATE_BASIS = "mass fraction of ethanol in overhead distillate (col.outs[0])"
GATE_THRESHOLD = args.gate_threshold
AZEOTROPE_SUSPECT_SENTINEL = 0.999  # diagnostic only, not the gate

bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)
print("Gamma class (VLE activity model):", bst.settings.thermo.Gamma)
print(f"GATE BASIS (stated up front, used consistently): {GATE_BASIS}")
print(f"GATE THRESHOLD: mass y_top >= {GATE_THRESHOLD}")

BASE_MOLAR_TOL = 1e-4
BASE_RELMOLAR_TOL = 1e-6
N_STAGES = 24
P_TOP = 3.1 * 101325.0
DP = 0.006 * 101325.0

REFLUX_RANGE = (1.67, 4.83)   # same range rounds 2/3 used
BOILUP_RANGE = (0.5, 3.4)     # same range rounds 2/3 used
REFLUX_POINTS = list(np.round(np.linspace(*REFLUX_RANGE, args.reflux_n), 4))
BOILUP_POINTS = list(np.round(np.linspace(*BOILUP_RANGE, args.boilup_n), 4))

STAGE_SET = sorted(set(list(range(0, 24, max(args.stage_step, 1))) + [23]))


def massfrac(stream, chem='Ethanol'):
    F = stream.F_mass
    return (stream.imass[chem] / F) if F > 0 else 0.0


def molefrac(stream, chem='Ethanol'):
    F = stream.F_mol
    return (stream.imol[chem] / F) if F > 0 else 0.0


def build_clean_feeds(tag):
    """Identical clean binary streams used in rounds 2 and 3 -- same total
    mass/composition/phase/temperature, rebuilt fresh per call."""
    wet_vapor = bst.Stream(f'wet_ethanol_vapor_{tag}', Water=6800, Ethanol=2650,
                            phase='g', T=356.0)
    sieve_recycle = bst.Stream(f'sieve_recycle_{tag}', Water=1100, Ethanol=190,
                                phase='l', T=320.0)
    return wet_vapor, sieve_recycle


def build_column(tag, feed_stages, pooled, maxiter, fallback_maxiter):
    v, l = build_clean_feeds(tag)
    if pooled:
        pooled_feed = bst.Stream(f'pooled_{tag}')
        pooled_feed.mix_from([v, l])
        ins = [pooled_feed]
    else:
        ins = [v, l]
    col = bst.MESHDistillation(
        None, ins=ins, outs=[f'.{tag}_top', f'.{tag}_bot'],
        LHK=('Ethanol', 'Water'), N_stages=N_STAGES,
        feed_stages=feed_stages, reflux=REFLUX_POINTS[0], boilup=BOILUP_POINTS[0],
        P=P_TOP, maxiter=maxiter,
    )
    col.fallback_maxiter = fallback_maxiter
    col.molar_tolerance = BASE_MOLAR_TOL
    col.relative_molar_tolerance = BASE_RELMOLAR_TOL
    for i, stage in enumerate(col.stages):
        stage.P = P_TOP + i * DP
    col._specifications = []
    return col


def set_reflux_boilup(col, reflux, boilup):
    """Directly re-apply the top-stage Reflux / bottom-stage Boilup
    specifications via the documented StageEquilibrium.set_specification
    API -- this is how MESHDistillation._init itself installs reflux/boilup.
    Used here ONLY for the deliberate homotopy warm-starts in attempts 2/3.
    """
    B_top = float('inf') if reflux == 0 else 1.0 / reflux
    top_stage = col.stages[0]
    bot_stage = col.stages[-1]
    top_P = top_stage.partition.outs[0].P if top_stage.partition.outs else P_TOP
    bot_P = bot_stage.partition.outs[0].P if bot_stage.partition.outs else (
        P_TOP + (N_STAGES - 1) * DP)
    top_stage.set_specification(B=B_top, Q=None, T=None, P=top_P)
    bot_stage.set_specification(B=boilup, Q=None, T=None, P=bot_P)


def measure(col):
    y_mass = massfrac(col.outs[0])
    x_mass = massfrac(col.outs[1])
    y_mole = molefrac(col.outs[0])
    x_mole = molefrac(col.outs[1])
    conv = getattr(col, 'converged', None)
    F_in = sum(s.F_mass for s in col.ins)
    F_out = col.outs[0].F_mass + col.outs[1].F_mass
    mb_err = abs(F_out - F_in) / F_in if F_in > 0 else float('nan')
    azeo_suspect = y_mass >= AZEOTROPE_SUSPECT_SENTINEL
    return dict(y_mass=y_mass, x_mass=x_mass, y_mole=y_mole, x_mole=x_mole,
                converged=conv, mass_bal_err=mb_err,
                azeotrope_violation_suspect=azeo_suspect)


# Homotopy waypoints for attempts 2/3, interpolated within whatever ranges
# were actually requested (so --reflux-n/--boilup-n with a narrowed range
# still produce sensible interior warm-start points).
_REFLUX_MID = float(np.mean(REFLUX_RANGE))
_REFLUX_LOW = REFLUX_RANGE[0]
_BOILUP_MID = float(np.mean(BOILUP_RANGE))
_BOILUP_LOW = BOILUP_RANGE[0]


def attempt_1(tag, feed_stages, pooled, reflux, boilup):
    col = build_column(tag + '_a1', feed_stages, pooled, maxiter=200, fallback_maxiter=50)
    set_reflux_boilup(col, reflux, boilup)
    col.simulate()
    r = measure(col)
    r['method'] = 'attempt1_baseline'
    return r


def attempt_2(tag, feed_stages, pooled, reflux, boilup):
    col = build_column(tag + '_a2', feed_stages, pooled, maxiter=600, fallback_maxiter=200)
    set_reflux_boilup(col, _REFLUX_MID, _BOILUP_MID)  # interior warm-start
    col.simulate()
    set_reflux_boilup(col, reflux, boilup)  # step to target
    col.simulate()
    r = measure(col)
    r['method'] = 'attempt2_homotopy1step_bigger_maxiter'
    return r


def attempt_3(tag, feed_stages, pooled, reflux, boilup):
    col = build_column(tag + '_a3', feed_stages, pooled, maxiter=1500, fallback_maxiter=400)
    set_reflux_boilup(col, _REFLUX_LOW, _BOILUP_LOW)
    col.simulate()
    set_reflux_boilup(col, _REFLUX_MID, _BOILUP_MID)
    col.simulate()
    set_reflux_boilup(col, reflux, boilup)
    col.simulate()
    r = measure(col)
    r['method'] = 'attempt3_homotopy2step_biggest_maxiter'
    return r


ATTEMPT_FUNCS = [attempt_1, attempt_2, attempt_3]


def run_point_with_gate(tag, feed_stages, pooled, reflux, boilup):
    attempts = []
    gate_satisfied = False
    winning_index = None
    for i, fn in enumerate(ATTEMPT_FUNCS):
        rec = dict(attempt=i + 1)
        limit_s = ATTEMPT_WALLCLOCK_LIMITS_S[i]
        try:
            res = run_with_hard_timeout(
                fn, limit_s, tag, feed_stages, pooled, reflux, boilup)
            rec.update(res)
            rec['exception'] = None
            passed = res['y_mass'] >= GATE_THRESHOLD
            rec['gate_passed'] = passed
        except _AttemptTimeout as e:
            rec['exception'] = f'TIMEOUT after {limit_s}s wall-clock cap: {e!r}'
            rec['gate_passed'] = False
            passed = False
        except Exception as e:
            rec['exception'] = repr(e)
            rec['gate_passed'] = False
            passed = False
        attempts.append(rec)
        if passed:
            gate_satisfied = True
            winning_index = i
            break
    status = ('gate_passed' if gate_satisfied
              else f'gate-rejected after {len(attempts)} attempts')
    return dict(attempts=attempts, gate_satisfied=gate_satisfied,
                winning_attempt=winning_index, status=status)


def _dump_json(all_results, summary_rows, gate_rejected_records, n_total, done=False):
    """Written after EVERY config, not just at the end, so an interrupted
    run still leaves complete, readable output for everything finished
    so far."""
    with open(_json_path, 'w') as f:
        json.dump(dict(summary=summary_rows, gate_rejected=gate_rejected_records,
                        all_results=all_results, n_total=n_total,
                        gate_basis=GATE_BASIS, gate_threshold=GATE_THRESHOLD,
                        stage_step=args.stage_step, reflux_n=args.reflux_n,
                        boilup_n=args.boilup_n, run_complete=done),
                  f, indent=1, default=str)


CONFIGS = [('POOLED_stageMid', [STAGE_SET[len(STAGE_SET) // 2]], True)]
_pairs = [(i, j) for idx, i in enumerate(STAGE_SET) for j in STAGE_SET if j > i]
for (i, j) in _pairs:
    # Convention matches rounds 2/3: vapor feed (v) at the HIGHER index,
    # liquid feed (l) at the LOWER index.
    CONFIGS.append((f'SPLIT_{j}_{i}', [j, i], False))

if args.configs_limit is not None:
    CONFIGS = CONFIGS[:args.configs_limit]

n_total = len(CONFIGS) * len(REFLUX_POINTS) * len(BOILUP_POINTS)

print(f"\nSTAGE_STEP={args.stage_step} -> STAGE_SET={STAGE_SET} "
      f"({len(_pairs)} pairs total, {len(CONFIGS)} configs after any --configs-limit)")
print(f"REFLUX_POINTS ({len(REFLUX_POINTS)}): {REFLUX_POINTS}")
print(f"BOILUP_POINTS ({len(BOILUP_POINTS)}): {BOILUP_POINTS}")
print(f"Grid points per config: {len(REFLUX_POINTS) * len(BOILUP_POINTS)}")
print(f"TOTAL GRID POINTS THIS RUN: {n_total}\n")
print("Rough time estimate: round 3's fully-gate-rejected points averaged "
      "~10-20s/point including retries (some pathological points closer to "
      "the ~40s worst case). This run's actual rate will be printed live "
      "below as '[progress]' lines -- watch the first one or two configs to "
      "extrapolate a real estimate for YOUR machine before deciding whether "
      "to let the rest run unattended.\n")

# Confirm total feed mass/composition identical across everything.
v0, l0 = build_clean_feeds('checkfeed')
total = v0.F_mass + l0.F_mass
etoh = v0.imass['Ethanol'] + l0.imass['Ethanol']
print(f"Fixed feed material for ALL configs: total={total:,.1f} kg/hr, "
      f"overall ethanol wt%={etoh/total*100:.2f}% (identical in every run below)\n")

t_start = time.time()
all_results = {}
summary_rows = []
gate_rejected_records = []
n_done = 0

try:
    for label, feed_stages, pooled in CONFIGS:
        print("=" * 110)
        print(f"CONFIG: {label}  feed_stages={feed_stages}  pooled={pooled}")
        print("=" * 110)
        print(f"{'reflux':>7} {'boilup':>7} {'status':>28} {'win_att':>8} "
              f"{'y_mass':>9} {'x_mass':>10} {'y_mole':>9} {'converged':>10} "
              f"{'mb_err':>10} {'azeo_susp':>10}")
        rows = []
        for r in REFLUX_POINTS:
            for b in BOILUP_POINTS:
                raw_tag = f"{label}_{r}_{b}".replace('.', 'p').replace('-', 'm')
                tag = _re.sub(r'[^A-Za-z0-9_]', '', raw_tag)
                res = run_point_with_gate(tag, feed_stages, pooled, r, b)
                n_done += 1
                if res['gate_satisfied']:
                    w = res['attempts'][res['winning_attempt']]
                    print(f"{r:>7.2f} {b:>7.2f} {res['status']:>28} "
                          f"{res['winning_attempt']+1:>8} {w['y_mass']:>9.4f} "
                          f"{w['x_mass']:>10.6f} {w['y_mole']:>9.4f} "
                          f"{str(w['converged']):>10} {w['mass_bal_err']:>10.2e} "
                          f"{str(w['azeotrope_violation_suspect']):>10}")
                else:
                    last = res['attempts'][-1]
                    y_last = last.get('y_mass', float('nan'))
                    print(f"{r:>7.2f} {b:>7.2f} {res['status']:>28} "
                          f"{'-':>8} {y_last:>9.4f} {'--':>10} {'--':>9} "
                          f"{str(last.get('converged')):>10} "
                          f"{last.get('mass_bal_err', float('nan')):>10.2e} "
                          f"{str(last.get('azeotrope_violation_suspect')):>10}")
                rows.append(dict(reflux=r, boilup=b, **res))
        all_results[label] = rows
        elapsed = time.time() - t_start
        print(f"  [progress] {n_done}/{n_total} grid points done, "
              f"{elapsed:.1f}s elapsed, {elapsed/n_done:.2f}s/point avg, "
              f"est. total {elapsed/n_done*n_total/60:.1f} min at this rate\n")

        n = len(rows)
        n_pass_try1 = sum(1 for row in rows if row['gate_satisfied'] and row['winning_attempt'] == 0)
        n_pass_retry = sum(1 for row in rows if row['gate_satisfied'] and row['winning_attempt'] > 0)
        n_rejected = sum(1 for row in rows if not row['gate_satisfied'])
        gated_y = [row['attempts'][row['winning_attempt']]['y_mass']
                   for row in rows if row['gate_satisfied']]
        max_y = max(gated_y) if gated_y else float('nan')
        n_azeo = sum(1 for row in rows if row['gate_satisfied']
                     and row['attempts'][row['winning_attempt']]['azeotrope_violation_suspect'])
        summary_rows.append(dict(config=label, n=n, n_pass_try1=n_pass_try1,
                                  n_pass_retry=n_pass_retry, n_rejected=n_rejected,
                                  max_y_gated=max_y, n_azeo_suspect=n_azeo))
        for row in rows:
            if not row['gate_satisfied']:
                gate_rejected_records.append(dict(
                    config=label, reflux=row['reflux'], boilup=row['boilup'],
                    status=row['status'],
                    attempts_y_mass=[a.get('y_mass') for a in row['attempts']],
                    attempts_exceptions=[a.get('exception') for a in row['attempts']],
                ))

        _dump_json(all_results, summary_rows, gate_rejected_records, n_total, done=False)

    run_complete = True
except KeyboardInterrupt:
    print("\n\n*** INTERRUPTED BY USER (Ctrl+C) -- writing partial results, "
          "everything completed so far is preserved in both output files. ***\n")
    run_complete = False

print("\n" + "=" * 110)
print(f"SUMMARY -- fine-grid feed-stage-pair sweep, gated on MASS y_top >= {GATE_THRESHOLD}"
      + ("" if run_complete else "  [PARTIAL -- interrupted before completion]"))
print("=" * 110)
print(f"{'config':>18} {'n_pts':>6} {'n_pass_try1':>12} {'n_pass_retry':>13} "
      f"{'n_rejected_3x':>14} {'max_y_mass(gated)':>18} {'n_azeo_suspect(gated)':>22}")
for row in summary_rows:
    print(f"{row['config']:>18} {row['n']:>6} {row['n_pass_try1']:>12} "
          f"{row['n_pass_retry']:>13} {row['n_rejected']:>14} "
          f"{row['max_y_gated']:>18.4f} {row['n_azeo_suspect']:>22}")

print("\n" + "=" * 110)
print(f"GATE-REJECTED POINTS (never reached mass y_top >= {GATE_THRESHOLD} "
      f"after 3 attempts): {len(gate_rejected_records)} of {n_done} completed")
print("=" * 110)
if gate_rejected_records:
    for rec in gate_rejected_records:
        print(f"  config={rec['config']:<18} reflux={rec['reflux']:>5.2f} "
              f"boilup={rec['boilup']:>5.2f}  attempts_y_mass={rec['attempts_y_mass']} "
              f"exceptions={rec['attempts_exceptions']}")
else:
    print("  NONE -- every grid point completed so far satisfied the gate on some attempt.")

elapsed_total = time.time() - t_start
print(f"\nTotal elapsed: {elapsed_total:.1f}s for {n_done}/{n_total} grid points "
      f"({len(CONFIGS)} configs x {len(REFLUX_POINTS)*len(BOILUP_POINTS)} grid pts each)")

_dump_json(all_results, summary_rows, gate_rejected_records, n_total, done=run_complete)
print(f"\nFull structured results written to {_json_path}")
print(f"This full transcript written to {_txt_path}")
print("\nHand either file back for analysis -- no re-run needed.")

# Restore real stdout BEFORE closing the log file -- otherwise the
# interpreter's shutdown-time flush of sys.stdout (still pointing at the
# _Tee) tries to flush() the now-closed file handle and prints a spurious
# (harmless, but ugly) "Exception ignored" traceback on exit.
sys.stdout = sys.__stdout__
_log_file.close()
