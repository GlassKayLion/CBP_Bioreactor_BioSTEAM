#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
phase4_sweep.py -- Phase 4 unit-level verification sweep against the
MIGRATED, PRODUCTION `RectificationColumn` class (BioSTEAM updated fork/
rectification_column.py), run in the reconstructed py312_biosteam_latest-
equivalent environment (biosteam 2.53.11).

Per the design doc's own Phase 4 scoping: `RectificationColumn._solve_
composition_targets()` already runs its own internal grid search (5x5
coarse + up to 5x5 refine = up to 50 real MESH trials) on every single
`.simulate()` call. So "one sweep point" here is one full `.simulate()`
call, not one MESH solve -- measured directly: 566.4s (~9.4 min) for the
baseline placeholder feed used in the module's own __main__ smoke test.
That is why this sweep varies FEED CONDITIONS / feed-stage placement
across a small number of points (design doc: "scoped small rather than
ambitious"), not a dense reflux/boilup grid (already covered internally).

Checkpointing: results are written to JSON after EVERY point, and this
script accepts --skip-configs to resume without redoing completed points,
matching the pattern already established in pairB_round6/7 (this session's
own earlier runs were killed at unpredictable durations for reasons
outside this investigation's visibility).

Per-point hard wall-clock ceiling: 900s (15 min), fork+SIGKILL, same
mechanism as pairB_round6_newsolver_dense_sweep_LOCAL.py.
"""
from __future__ import annotations
import argparse
import json
import sys
import time
import multiprocessing as mp

parser = argparse.ArgumentParser()
parser.add_argument('--configs-limit', type=int, default=None)
parser.add_argument('--skip-configs', type=int, default=0)
parser.add_argument('--timeout-s', type=float, default=900.0)
parser.add_argument('--out-prefix', type=str, default='phase4_sweep')
args = parser.parse_args()

_txt_path = f'{args.out_prefix}_output.txt'
_json_path = f'{args.out_prefix}_results.json'


class _Tee:
    def __init__(self, *streams):
        self._streams = streams
    def write(self, data):
        for s in self._streams:
            s.write(data); s.flush()
    def flush(self):
        for s in self._streams:
            s.flush()


_log_file = open(_txt_path, 'a')
sys.stdout = _Tee(sys.stdout, _log_file)

_FORK_CTX = mp.get_context('fork')


class _AttemptTimeout(Exception):
    pass


def _subprocess_target(fn_args, queue):
    try:
        queue.put(('ok', _solve(*fn_args)))
    except Exception as e:  # noqa: BLE001
        import traceback
        queue.put(('error', repr(e) + '\n' + traceback.format_exc()))


def run_with_hard_timeout(seconds, *fn_args):
    q = _FORK_CTX.Queue()
    p = _FORK_CTX.Process(target=_subprocess_target, args=(fn_args, q))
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


def _solve(label, wv_water, wv_ethanol, wv_T, sr_water, sr_ethanol, sr_T,
           wet_vapor_feed_stage, sieve_recycle_feed_stage):
    """Runs INSIDE the forked subprocess: build the real feed streams, build
    the real migrated RectificationColumn, and run its own internal
    composition-target grid search exactly as production code would."""
    import time as _t
    import biosteam as bst
    from rectification_column import RectificationColumn

    t0 = _t.time()
    bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)
    wet_vapor = bst.Stream(f'wv_{label}', Water=wv_water, Ethanol=wv_ethanol,
                            phase='g', T=wv_T)
    sieve_recycle = bst.Stream(f'sr_{label}', Water=sr_water, Ethanol=sr_ethanol,
                                phase='l', T=sr_T)
    total_feed_ethanol = wv_ethanol + sr_ethanol
    col = RectificationColumn(
        None, ins=[wet_vapor, sieve_recycle],
        outs=[f'.{label}_top', f'.{label}_bot'],
        wet_vapor_feed_stage=wet_vapor_feed_stage,
        sieve_recycle_feed_stage=sieve_recycle_feed_stage,
    )
    col.simulate()
    elapsed = _t.time() - t0
    dist, bot = col.outs
    y_mass = dist.imass['Ethanol'] / dist.F_mass if dist.F_mass > 0 else 0.0
    x_mass = bot.imass['Ethanol'] / bot.F_mass if bot.F_mass > 0 else 0.0
    recovery = (dist.imass['Ethanol'] / total_feed_ethanol) if total_feed_ethanol > 0 else 0.0
    m_in = wet_vapor.F_mass + sieve_recycle.F_mass
    m_out = dist.F_mass + bot.F_mass
    mb_err = abs(m_out - m_in) / m_in if m_in > 0 else float('nan')
    # Real, physically energy-balanced condenser duty via the vapor-side
    # enthalpy drop (verified equal to the water-side pickup in the module's
    # own __main__ smoke test).
    condenser_duty_kJ_hr = col.condenser.outs[0].H - col.condenser.ins[0].H
    cw_in, cw_out = col.condenser.ins[1], col.condenser.outs[1]
    guard_rejections = getattr(col, '_guard_rejections', [])
    from collections import Counter
    reject_reasons = dict(Counter(r[2] for r in guard_rejections))
    n_internal_trials = len(guard_rejections) + 1  # +1 for the winning trial itself (approx; refine grid may add more evaluated-but-not-rejected duplicates)
    return dict(
        label=label,
        elapsed_s=elapsed,
        composition_converged=bool(col.composition_converged),
        y_top_within_tol=bool(getattr(col, 'y_top_within_tol', False)),
        x_bot_within_tol=bool(getattr(col, 'x_bot_within_tol', False)),
        achieved_y_top=col.achieved_y_top,
        achieved_x_bot=col.achieved_x_bot,
        reflux=col.reflux,
        boilup=col.boilup,
        y_mass_recheck=y_mass,
        x_mass_recheck=x_mass,
        ethanol_recovery=recovery,
        mass_bal_err=mb_err,
        condenser_duty_kJ_hr=condenser_duty_kJ_hr,
        cw_in_T_C=cw_in.T - 273.15,
        cw_out_T_C=cw_out.T - 273.15,
        cw_out_phase=str(cw_out.phase),
        n_guard_rejections=len(guard_rejections),
        guard_reject_reasons=reject_reasons,
        biosteam_version=bst.__version__,
    )


# ---------------------------------------------------------------------
# Feed-condition sweep configs. Baseline = the module's own __main__
# smoke-test feed (Kubis-scale placeholder). Variants probe: throughput
# scale, wet-vapor dilution/concentration (the real upstream stream this
# class's own docstring flags as uncertain relative to this placeholder),
# larger sieve-recycle load, and feed-stage placement sensitivity.
# Fixed defaults: wet_vapor_feed_stage=15, sieve_recycle_feed_stage=9
# (0-indexed; Kubis's stages 16/10) unless noted.
# ---------------------------------------------------------------------
CONFIGS = [
    dict(label='baseline', wv_water=6800, wv_ethanol=2650, wv_T=356.0,
         sr_water=1100, sr_ethanol=190, sr_T=320.0,
         wet_vapor_feed_stage=15, sieve_recycle_feed_stage=9),
    dict(label='scale_2x', wv_water=13600, wv_ethanol=5300, wv_T=356.0,
         sr_water=2200, sr_ethanol=380, sr_T=320.0,
         wet_vapor_feed_stage=15, sieve_recycle_feed_stage=9),
    dict(label='scale_0p5x', wv_water=3400, wv_ethanol=1325, wv_T=356.0,
         sr_water=550, sr_ethanol=95, sr_T=320.0,
         wet_vapor_feed_stage=15, sieve_recycle_feed_stage=9),
    dict(label='dilute_wet_vapor', wv_water=6800, wv_ethanol=1500, wv_T=356.0,
         sr_water=1100, sr_ethanol=190, sr_T=320.0,
         wet_vapor_feed_stage=15, sieve_recycle_feed_stage=9),
    dict(label='concentrated_wet_vapor', wv_water=6800, wv_ethanol=3400, wv_T=356.0,
         sr_water=1100, sr_ethanol=190, sr_T=320.0,
         wet_vapor_feed_stage=15, sieve_recycle_feed_stage=9),
    dict(label='shifted_feed_stages', wv_water=6800, wv_ethanol=2650, wv_T=356.0,
         sr_water=1100, sr_ethanol=190, sr_T=320.0,
         wet_vapor_feed_stage=12, sieve_recycle_feed_stage=6),
]
CONFIGS = CONFIGS[args.skip_configs:]
if args.configs_limit is not None:
    CONFIGS = CONFIGS[:args.configs_limit]

print(f"Phase 4 sweep: {len(CONFIGS)} feed-condition point(s), "
      f"timeout-s={args.timeout_s}\n")

# Load any existing partial results so a resumed run appends rather than
# clobbers (skip-configs handles which points to (re)run; this handles
# preserving prior JSON content when out-prefix matches an earlier partial).
try:
    with open(_json_path) as f:
        _prior = json.load(f)
    results = _prior.get('results', [])
    print(f"[resume] loaded {len(results)} prior result(s) from {_json_path}\n")
except (FileNotFoundError, json.JSONDecodeError):
    results = []

t_start = time.time()
run_complete = False
try:
    for cfg in CONFIGS:
        label = cfg['label']
        fn_args = (label, cfg['wv_water'], cfg['wv_ethanol'], cfg['wv_T'],
                   cfg['sr_water'], cfg['sr_ethanol'], cfg['sr_T'],
                   cfg['wet_vapor_feed_stage'], cfg['sieve_recycle_feed_stage'])
        print("=" * 100)
        print(f"CONFIG: {label}  {cfg}")
        print("=" * 100)
        t0 = time.time()
        try:
            res = run_with_hard_timeout(args.timeout_s, *fn_args)
            status = 'ok'
        except _AttemptTimeout as e:
            res = dict(label=label, error=f'TIMEOUT: {e}')
            status = 'timeout'
        except Exception as e:
            res = dict(label=label, error=f'ERROR: {e!r}')
            status = 'error'
        dt = time.time() - t0
        print(f"  status={status}  wall={dt:.1f}s")
        if status == 'ok':
            print(f"  composition_converged={res['composition_converged']}  "
                  f"y_top={res['achieved_y_top']:.4f} x_bot={res['achieved_x_bot']:.6g}  "
                  f"reflux={res['reflux']:.3f} boilup={res['boilup']:.3f}  "
                  f"recovery={res['ethanol_recovery']:.3f}  "
                  f"duty={res['condenser_duty_kJ_hr']:,.0f} kJ/hr  "
                  f"guard_rejects={res['n_guard_rejections']} {res['guard_reject_reasons']}")
        else:
            print(f"  {res.get('error')}")
        res['wall_s'] = dt
        res['status'] = status
        res['config'] = cfg
        results.append(res)
        with open(_json_path, 'w') as f:
            json.dump(dict(results=results, n_configs_total=len(CONFIGS) + args.skip_configs,
                            run_complete=False), f, indent=1, default=str)
        elapsed = time.time() - t_start
        print(f"  [progress] {len(results)} point(s) done this run, "
              f"{elapsed:.1f}s elapsed\n")
    run_complete = True
except KeyboardInterrupt:
    print("\n*** INTERRUPTED -- partial results preserved. ***\n")

print("\n" + "=" * 100)
print(f"SUMMARY{' [PARTIAL]' if not run_complete else ''}")
print("=" * 100)
n_ok = sum(1 for r in results if r.get('status') == 'ok')
n_converged = sum(1 for r in results if r.get('status') == 'ok' and r.get('composition_converged'))
n_timeout = sum(1 for r in results if r.get('status') == 'timeout')
n_error = sum(1 for r in results if r.get('status') == 'error')
print(f"{len(results)} point(s) recorded: {n_ok} ran to completion, "
      f"{n_converged} composition_converged=True, {n_timeout} timeout, {n_error} error.")
for r in results:
    if r.get('status') == 'ok':
        print(f"  {r['label']:>26}: converged={r['composition_converged']!s:>5}  "
              f"y_top={r['achieved_y_top']:.4f}  x_bot={r['achieved_x_bot']:.6g}  "
              f"duty={r['condenser_duty_kJ_hr']:,.0f} kJ/hr  wall={r['wall_s']:.0f}s")
    else:
        print(f"  {r['label']:>26}: {r.get('status')} -- {r.get('error')}")

with open(_json_path, 'w') as f:
    json.dump(dict(results=results, n_configs_total=len(CONFIGS) + args.skip_configs,
                    run_complete=run_complete), f, indent=1, default=str)
print(f"\nFull results: {_json_path}")
print(f"Full transcript: {_txt_path}")

sys.stdout = sys.__stdout__
_log_file.close()
