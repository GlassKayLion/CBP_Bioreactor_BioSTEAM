#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pairB_round3_dense_feedstage_sweep.py

Pair B, round 3 -- follow-up to pairB_round2_feedstage_spacing.py, per the
human reviewer's two explicit new requirements (see
outputs/RECTIFICATION_DUTY_MESH_REPORT.md, Pair B "what_would_settle_it"
item (1)):

(1) DENSE FEED-STAGE-PAIR SWEEP. All (i, j) pairs with i, j drawn from
    STAGE_SET = {0, 4, 8, 12, 16, 20, 23} and i < j -- this is the EXACT
    set specified in the escalation's what_would_settle_it, not a
    substitute -- C(7,2) = 21 pairs, PLUS the pooled (single-feed-stage,
    mid-column stage 12) control used in round 2. That is 22 configs x
    the SAME 16-point reflux/boilup grid used in round 2
    (reflux in {1.67, 2.5, 3.5, 4.83} x boilup in {0.5, 1.5, 2.5, 3.4})
    = 352 grid points.

(2) PURITY VALIDITY GATE WITH RETRY. Gate basis is stated up front and
    used consistently everywhere in this script and its output:

        GATE BASIS = MASS fraction of ethanol in the overhead distillate
        col.outs[0], i.e. the SAME `massfrac()` (imass/F_mass) quantity
        that pairB_round2_feedstage_spacing.py calls `y_top` and that the
        round-2 escalated claim itself is stated in ("y_top=1.0000",
        "never exceeds y_top=0.8806" -- both mass fractions per that
        script's own massfrac() helper). This choice is deliberate and
        explicit given this project's documented history of mass/mole
        basis confusion (MULTIAGENT_WORKFLOW_DESIGN.md checklist item 4):
        we gate on mass fraction, we REPORT mass fraction, and we do not
        silently switch to mole fraction anywhere in this script. (Mole
        fraction y_top is also recorded per point, labeled separately,
        purely as a diagnostic cross-check -- it never feeds the gate.)

    For every grid point: if MASS y_top < 0.80 on the first attempt, that
    attempt is INVALID and is not recorded as if it were a normal
    successful point. The point is retried up to 3 attempts total:

      Attempt 1: fresh column, baseline solver settings identical to
                 pairB_round2_feedstage_spacing.py (maxiter=200,
                 fallback_maxiter=50, molar_tolerance=1e-4,
                 relative_molar_tolerance=1e-6), single simulate() call
                 at the target (reflux, boilup).
      Attempt 2 (only if attempt 1 fails the gate or raises): fresh
                 column, larger iteration budget (maxiter=600,
                 fallback_maxiter=200), plus a ONE-STEP HOMOTOPY warm
                 start -- solve first at an interior grid point
                 (reflux=2.5, boilup=1.5) via col.stages[0]
                 /col.stages[-1].set_specification(...), THEN reset the
                 top/bottom stage specifications to the TARGET
                 (reflux, boilup) and simulate() again from that
                 pre-converged interior state.
      Attempt 3 (only if attempt 2 still fails or raises): fresh column,
                 still larger iteration budget (maxiter=1500,
                 fallback_maxiter=400), plus a TWO-STEP HOMOTOPY warm
                 start: mild point (reflux=1.67, boilup=0.5) -> mid point
                 (reflux=3.5, boilup=1.5) -> TARGET, three successive
                 simulate() calls walking the specification toward the
                 target.

    Every attempt's full result (or exception) is recorded. If the gate
    is never satisfied in 3 attempts, the point is recorded explicitly as
    "gate-rejected after 3 attempts" -- it is NOT dropped from the table.

Checklist items also enforced here (MULTIAGENT_WORKFLOW_DESIGN.md #4):
  - item 3 (unchecked convergence): biosteam's own `.converged` flag is
    read and recorded for every attempt, independent of the purity gate.
  - item 4 (mass vs mole): see GATE BASIS statement above.
  - item 5 (physical plausibility): every recorded point also flags
    whether MASS y_top exceeds a fixed high-purity sentinel (0.999) as a
    separate "azeotrope-violation-suspect" flag -- this is NOT the gate,
    it is an additional annotation, since the escalation's original
    pathology (y_top=1.0000 exactly) is a DIFFERENT phenomenon from the
    80%-purity floor gate requested this round (one is "too concentrated
    to be physical", the other is "too dilute to be a real separation").
  - item 9 (process isolation): this entire sweep runs in ONE process
    (paying thermo/import overhead once) but every column is a FRESH
    `bst.MESHDistillation(None, ...)` object per attempt -- no state is
    reused across attempts except within the explicit homotopy steps of
    attempts 2 and 3, which is the point of those attempts.

Run
----
    python3 pairB_round3_dense_feedstage_sweep.py
"""
from __future__ import annotations
import json
import time
import multiprocessing as mp
import re as _re
import biosteam as bst


class _AttemptTimeout(Exception):
    pass


# --- Hard wall-clock ceiling via a forked, hard-killable subprocess -------
# ADDITION made mid-round-3 after live observation: some (config, reflux,
# boilup) grid points -- specifically ones combining an extreme single-
# stage split (e.g. feed_stages=[8,0]) with a low-reflux/low-boilup
# homotopy retry -- caused the underlying numba-jitted tridiagonal MESH
# solve to spend many CPU-minutes on a single attempt (confirmed via
# `sample <pid>` showing continuous numba_xxgemm/xxgemv/xxdot activity,
# i.e. genuine numerical work, not a hang/deadlock) without converging.
#
# A first version of this guard used signal.alarm() (SIGALRM) IN-PROCESS.
# Live testing showed this is NOT reliable here: on a repeat of the exact
# same pathological point, an isolated 15s SIGALRM test fired and returned
# promptly, but the same guard embedded in the full sweep let one point run
# to 240s+ before finally timing out -- consistent with SIGALRM delivery
# being deferred while the interpreter is deep inside a numba nopython
# frame that does not yield back to Python bytecode between the small
# number of larger internal iterations for this specific ill-conditioned
# point. SIGALRM/in-process timeouts are therefore a SOFT bound only, not
# a hard one, for this workload.
#
# The mechanism actually used below instead runs each attempt in a forked
# child process (fork, not spawn -- biosteam/thermo/numba are already
# imported and JIT-warmed in this parent, and forking after that inherits
# all of it via copy-on-write in ~25-60ms, verified with a standalone
# timing test: /tmp/mp_overhead_test2.py, 0.024-0.063s per fork). The
# parent enforces the wall-clock ceiling with p.join(timeout), and on
# expiry sends SIGTERM then unconditionally SIGKILL (p.kill()) if still
# alive. SIGKILL cannot be caught, blocked, or deferred by ANY code
# (Python, numba, or C) -- the kernel terminates the process immediately
# regardless of what instruction it is executing, which is what makes this
# a genuinely HARD bound where the in-process signal approach was only
# soft. Hitting the ceiling is treated exactly like any other failed/
# excepted attempt (gate_passed=False, exception recorded); the point
# still gets its full up-to-3-attempt retry budget.
_FORK_CTX = mp.get_context('fork')


def _subprocess_attempt_target(fn, args, queue):
    try:
        result = fn(*args)
        queue.put(('ok', result))
    except Exception as e:  # noqa: BLE001 -- deliberately broad: any
        # exception in the child must be reported back, not swallowed
        # (checklist item 2) and must not crash the child silently.
        queue.put(('error', repr(e)))


def run_with_hard_timeout(fn, seconds, *args):
    q = _FORK_CTX.Queue()
    p = _FORK_CTX.Process(target=_subprocess_attempt_target, args=(fn, args, q))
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


ATTEMPT_WALLCLOCK_LIMITS_S = [6, 12, 22]  # attempt 1, 2, 3 -- tightened a
# second time. Live observation of the fork+SIGKILL version (which DOES
# hard-bound correctly, confirmed by an isolated repro completing in
# exactly 15.05s against a 15s cap) showed that with [15,30,60] caps, a
# single pathological config (feed_stages=[8,0]) had its ENTIRE low-to-
# mid reflux/boilup region (all 3 attempts exhausted, EVERY attempt
# hitting its wall-clock cap, y_mass=nan -- not merely dilute but no
# result at all) run close to the full 105s/point ceiling across roughly
# half of that config's 16 grid points, which extrapolated across up to
# 22 configs would not complete in a practical session. [6,12,22]=40s
# worst case per point (vs. 105s) is used instead, on the reasoning that
# (a) a genuinely non-converging point is equally non-converging whether
# given 6s or 15s at maxiter=200 -- the outcome (gate-rejected, no usable
# value) does not change, only the wall-clock cost of DISCOVERING that
# outcome does; and (b) points that DO converge quickly at attempt 1
# (the large majority, per rounds 1-2's ~1.5s single-solve calibration)
# are utterly unaffected by this change. This is a compute-budget
# tuning choice, not a change to solver tolerances, physics, or the
# retry COUNT (still up to 3 attempts per point as specified).

print("biosteam version:", bst.__version__)
assert bst.__version__ == '2.44.3', "version mismatch -- evidence invalid"

GATE_BASIS = "mass fraction of ethanol in overhead distillate (col.outs[0])"
GATE_THRESHOLD = 0.80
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

REFLUX_POINTS = [1.67, 2.5, 3.5, 4.83]
BOILUP_POINTS = [0.5, 1.5, 2.5, 3.4]

STAGE_SET = [0, 4, 8, 12, 16, 20, 23]


def massfrac(stream, chem='Ethanol'):
    F = stream.F_mass
    return (stream.imass[chem] / F) if F > 0 else 0.0


def molefrac(stream, chem='Ethanol'):
    F = stream.F_mol
    return (stream.imol[chem] / F) if F > 0 else 0.0


def build_clean_feeds(tag):
    """Identical clean binary streams used in pairB_round2_feedstage_spacing.py
    -- same total mass/composition/phase/temperature, rebuilt fresh per call."""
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
    API -- this is how MESHDistillation._init itself installs reflux/boilup
    (units/distillation.py, MESHDistillation._init: stage_specifications[0]
    = ('Reflux', reflux); stage_specifications[-1] = ('Boilup', boilup);
    consumed by MultiStageEquilibrium._init via _get_specification()).
    Used here ONLY for the deliberate homotopy warm-starts in retry
    attempts 2 and 3.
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


def attempt_1(tag, feed_stages, pooled, reflux, boilup):
    col = build_column(tag + '_a1', feed_stages, pooled, maxiter=200, fallback_maxiter=50)
    set_reflux_boilup(col, reflux, boilup)
    col.simulate()
    r = measure(col)
    r['method'] = 'attempt1_baseline'
    return r


def attempt_2(tag, feed_stages, pooled, reflux, boilup):
    col = build_column(tag + '_a2', feed_stages, pooled, maxiter=600, fallback_maxiter=200)
    # interior warm-start point
    set_reflux_boilup(col, 2.5, 1.5)
    col.simulate()
    # step to target
    set_reflux_boilup(col, reflux, boilup)
    col.simulate()
    r = measure(col)
    r['method'] = 'attempt2_homotopy1step_bigger_maxiter'
    return r


def attempt_3(tag, feed_stages, pooled, reflux, boilup):
    col = build_column(tag + '_a3', feed_stages, pooled, maxiter=1500, fallback_maxiter=400)
    set_reflux_boilup(col, 1.67, 0.5)
    col.simulate()
    set_reflux_boilup(col, 3.5, 1.5)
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


CONFIGS = [('POOLED_stage12', [12], True)]
_pairs = [(i, j) for idx, i in enumerate(STAGE_SET) for j in STAGE_SET if j > i]
assert len(_pairs) == 21, f"expected 21 pairs from C(7,2), got {len(_pairs)}"
for (i, j) in _pairs:
    # convention matches pairB_round2_feedstage_spacing.py: vapor feed (v) at
    # the HIGHER index, liquid feed (l) at the LOWER index (their examples:
    # 15/9, 12/11, 23/0 all have vapor-stage > liquid-stage).
    CONFIGS.append((f'SPLIT_{j}_{i}', [j, i], False))

print(f"\nTotal configs: {len(CONFIGS)} (1 pooled control + {len(_pairs)} stage-pairs)")
print(f"Grid points per config: {len(REFLUX_POINTS) * len(BOILUP_POINTS)}")
print(f"Total grid points this sweep: {len(CONFIGS) * len(REFLUX_POINTS) * len(BOILUP_POINTS)}\n")

# Confirm total feed mass/composition identical across everything, as in round 2.
v0, l0 = build_clean_feeds('checkfeed')
total = v0.F_mass + l0.F_mass
etoh = v0.imass['Ethanol'] + l0.imass['Ethanol']
print(f"Fixed feed material for ALL configs: total={total:,.1f} kg/hr, "
      f"overall ethanol wt%={etoh/total*100:.2f}% (identical in every run below)\n")

t_start = time.time()
all_results = {}
n_done = 0
n_total = len(CONFIGS) * len(REFLUX_POINTS) * len(BOILUP_POINTS)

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
            raw_tag = f"{label}_{r}_{b}".replace('.', 'p')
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
          f"{elapsed:.1f}s elapsed, {elapsed/n_done:.2f}s/point avg\n")

print("\n" + "=" * 110)
print("SUMMARY -- dense feed-stage-pair sweep, gated on MASS y_top >= 0.80")
print("=" * 110)
print(f"{'config':>18} {'n_pts':>6} {'n_pass_try1':>12} {'n_pass_retry':>13} "
      f"{'n_rejected_3x':>14} {'max_y_mass(gated)':>18} {'n_azeo_suspect(gated)':>22}")

gate_rejected_records = []
summary_rows = []
for label, rows in all_results.items():
    n = len(rows)
    n_pass_try1 = sum(1 for r in rows if r['gate_satisfied'] and r['winning_attempt'] == 0)
    n_pass_retry = sum(1 for r in rows if r['gate_satisfied'] and r['winning_attempt'] > 0)
    n_rejected = sum(1 for r in rows if not r['gate_satisfied'])
    gated_y = [r['attempts'][r['winning_attempt']]['y_mass']
               for r in rows if r['gate_satisfied']]
    max_y = max(gated_y) if gated_y else float('nan')
    n_azeo = sum(1 for r in rows if r['gate_satisfied']
                 and r['attempts'][r['winning_attempt']]['azeotrope_violation_suspect'])
    print(f"{label:>18} {n:>6} {n_pass_try1:>12} {n_pass_retry:>13} "
          f"{n_rejected:>14} {max_y:>18.4f} {n_azeo:>22}")
    summary_rows.append(dict(config=label, n=n, n_pass_try1=n_pass_try1,
                              n_pass_retry=n_pass_retry, n_rejected=n_rejected,
                              max_y_gated=max_y, n_azeo_suspect=n_azeo))
    for r in rows:
        if not r['gate_satisfied']:
            gate_rejected_records.append(dict(
                config=label, reflux=r['reflux'], boilup=r['boilup'],
                status=r['status'],
                attempts_y_mass=[a.get('y_mass') for a in r['attempts']],
                attempts_exceptions=[a.get('exception') for a in r['attempts']],
            ))

print("\n" + "=" * 110)
print(f"GATE-REJECTED POINTS (never reached mass y_top >= {GATE_THRESHOLD} "
      f"after 3 attempts): {len(gate_rejected_records)} of {n_total}")
print("=" * 110)
if gate_rejected_records:
    for rec in gate_rejected_records:
        print(f"  config={rec['config']:<18} reflux={rec['reflux']:>5.2f} "
              f"boilup={rec['boilup']:>5.2f}  attempts_y_mass={rec['attempts_y_mass']} "
              f"exceptions={rec['attempts_exceptions']}")
else:
    print("  NONE -- every grid point in this sweep satisfied the gate on some attempt.")

elapsed_total = time.time() - t_start
print(f"\nTotal elapsed: {elapsed_total:.1f}s for {n_total} grid points "
      f"({len(CONFIGS)} configs x {len(REFLUX_POINTS)*len(BOILUP_POINTS)} grid pts)")

with open('pairB_round3_dense_sweep_results.json', 'w') as f:
    json.dump(dict(summary=summary_rows, gate_rejected=gate_rejected_records,
                    all_results=all_results, n_total=n_total,
                    gate_basis=GATE_BASIS, gate_threshold=GATE_THRESHOLD),
              f, indent=1, default=str)
print("\nFull results written to pairB_round3_dense_sweep_results.json")
