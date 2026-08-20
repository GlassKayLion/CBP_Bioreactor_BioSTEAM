#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_reflux_boilup_consistency.py
=====================================

Runs the FULL live Tier A + Tier B pipeline, with the two-feed
RectificationColumn's (reflux, boilup) FIXED at one specific point,
repeatedly, to check whether the SAME nominal inputs give the SAME
result every time or whether something in the model is non-deterministic.

Why this exists
-----------------
The two-feed column's own docstring (rectification_column.py) discloses
that composition-target convergence is NOT smoothly monotonic in
(reflux, boilup) -- confirmed directly via a 144-point diagnostic sweep
earlier in this project. This script tests a DIFFERENT, narrower
question: given the EXACT SAME (reflux, boilup) pair every time, is the
resulting MESP actually reproducible, or does something in the solve
path (initial guesses, iteration order, floating-point behavior) cause
the SAME nominal point to land differently across runs? If the model is
correctly deterministic, every run should give bit-identical results;
if not, that itself is an important, separate finding.

Default point: (reflux=0.50, boilup=2.00). CHANGED from an earlier
default of (0.55, 1.75) after a live run at that point showed
composition_converged=False (x_bot=0.023163 vs target 0.0005 -- ~46x
over) AND triggered an unresolvable numerical overflow in a downstream
solver (flexsolve/open_solvers.py) that never completed and had to be
interrupted manually. (0.50, 2.00) was the best point found in the
original diagnostic sweep -- y_top=0.9981, x_bot=0.000795, both close
to target -- and is a much safer choice for a repeated-run test: if a
badly-off point can't even complete ONE run reliably, running it 20 or
1000 more times mostly just reproduces the same failure, and tells you
little more than the first attempt already did.

Cost warning -- READ THIS FIRST
---------------------------------
Each run rebuilds the ENTIRE biorefinery from scratch (baseline -> pellet
scenario -> Tier A -> Tier B -> price solve) -- this is NOT the cheap
column-only evaluation two_feed_diagnostic.py uses. Expect each run to
take substantially longer. N_RUNS defaults to 20, NOT 1000, specifically
so you can see the actual per-run time before committing to a much
longer run. Once you see the timing printed after the first few runs,
raise --n-runs for the full 100-1000 if the time budget allows -- or
interrupt this script (Ctrl+C) at any point; it prints a partial summary
of whatever completed so far before exiting.

Usage
------
::

    python check_reflux_boilup_consistency.py
    python check_reflux_boilup_consistency.py --reflux 0.55 --boilup 1.75 --n-runs 5
    python check_reflux_boilup_consistency.py -r 0.5 -b 2.0 -n 100
"""

from __future__ import annotations

import sys
import os
import time
import warnings
import argparse
import statistics
import importlib.util
from pathlib import Path

# Turn the specific "overflow encountered in scalar multiply" RuntimeWarning
# from flexsolve into a raised exception instead of a silent warning. Found
# live: this warning precedes a hang with no traceback, most likely from an
# unbounded `while f(ub) < 0.: ub *= 2` bracket-search loop inside
# bst.facilities.BoilerTurbogenerator._design() (confirmed via its actual
# source -- see this project's own notes) that has no iteration cap. Scoped
# narrowly (module + message text) so unrelated flexsolve warnings don't
# also start crashing the script.
warnings.filterwarnings(
    'error', category=RuntimeWarning, module='flexsolve',
    message='overflow encountered',
)

# HARD TIMEOUT SAFETY NET -- found live: a real run hung for over an hour
# with NO warning ever printed, meaning the warnings-filter fix above
# didn't apply (the actual stuck loop -- most likely the `while f(ub) <
# 0.: ub *= 2` bracket search itself, which never warns; only a later
# IQ_interpolation call on an already-blown-up bound would) never gets
# far enough to trigger it. This is a different, more robust mechanism:
# faulthandler dumps a full stack trace of every thread directly from
# the C level after PER_RUN_TIMEOUT_S seconds, regardless of what kind
# of loop or call is actually stuck -- Python-level warning/exception
# handling can't help if the stuck code never raises anything, but this
# works unconditionally since it inspects the real call stack from
# outside the stuck code entirely.
import faulthandler
PER_RUN_TIMEOUT_S = 180  # generous vs. a normal run's real per-run time;
                          # lower this once you know a real run's actual
                          # duration from a run that completes cleanly


def _parse_args():
    p = argparse.ArgumentParser(
        description="Run the full live Tier A+B pipeline repeatedly at a "
                    "FIXED (reflux, boilup) point, checking for "
                    "consistency/reproducibility of the resulting MESP.",
    )
    p.add_argument('-r', '--reflux', type=float, default=0.50,
                    help="Fixed reflux value (default: 0.50 -- the best "
                         "point found in the original diagnostic sweep).")
    p.add_argument('-b', '--boilup', type=float, default=2.00,
                    help="Fixed boilup value (default: 2.00).")
    p.add_argument('-n', '--n-runs', type=int, default=20,
                    help="Number of independent full-pipeline runs "
                         "(default: 20 -- see the cost warning in this "
                         "file's module docstring before raising this "
                         "toward 100-1000).")
    return p.parse_args()


def _find_ancestor_with_file(start: Path, sentinel: str) -> Path:
    current = start.resolve()
    for _ in range(10):
        if (current / sentinel).exists():
            return current
        if current.parent == current:
            break
        current = current.parent
    raise FileNotFoundError(
        f"Could not find a directory containing '{sentinel}' "
        f"while walking up from {start}."
    )


_HERE = Path(__file__).resolve().parent
_CORNSTOVER_DIR = _HERE.parent
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ') / 'ATJ'
_SHARED_MODULES_DIR = _CBP_BIOREFINERY / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation'

for _p in reversed((str(_CORNSTOVER_DIR), str(_CBP_BIOREFINERY), str(_ATJ_ROOT),
                    str(_HERE), str(_SHARED_MODULES_DIR))):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load_local_module(module_filename, unique_tag):
    """Same cache-bypass pattern used throughout this project."""
    local_path = os.path.join(_HERE, module_filename)
    if os.path.isfile(local_path):
        path = local_path
    else:
        path = None
        for entry in sys.path:
            candidate = os.path.join(entry, module_filename)
            if os.path.isfile(candidate):
                path = candidate
                break
        if path is None:
            raise FileNotFoundError(
                f"Could not find {module_filename} in {_HERE} or "
                f"anywhere on sys.path."
            )
    spec = importlib.util.spec_from_file_location(
        f'check_reflux_boilup_consistency__{unique_tag}_LOCAL', path,
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


import biosteam as bst  # noqa: E402

from cbp_etj_biorefinery_cornstover_kubis import (  # noqa: E402
    build_integrated_biorefinery,
    KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG,
)
_pellet_mod = _load_local_module('pellet_scenario_poplar.py', 'pellet')
apply_pellet_scenario = _pellet_mod.apply_pellet_scenario

_driver_mod = _load_local_module('scenario_ii_integration_driver_cornstover.py', 'driver')
apply_tier_a_live_splices = _driver_mod.apply_tier_a_live_splices
KUBIS_CEPCI_2019 = _driver_mod.KUBIS_CEPCI_2019
KUBIS_CORNSTOVER_PRICE_USD_PER_KG = _driver_mod.KUBIS_CORNSTOVER_PRICE_USD_PER_KG
KUBIS_PELLET_PRICE_USD_PER_KG = _driver_mod.KUBIS_PELLET_PRICE_USD_PER_KG

_splice_mod = _load_local_module('tier_b_live_splice_cornstover.py', 'splice')
apply_tier_b_live_splice = _splice_mod.apply_tier_b_live_splice

from parameters import ETHANOL_DENSITY_KGL, LITER_PER_GALLON  # noqa: E402
_ETHANOL_DENSITY_KGGAL = LITER_PER_GALLON * ETHANOL_DENSITY_KGL


def run_once(run_number, reflux, boilup):
    """One full, real, independent pipeline run at the fixed point.
    Returns a dict of results, or a dict with 'error' set if it failed."""
    t0 = time.time()

    # FIXED: found live -- run 1 of a 5-run sweep succeeded (build-wise),
    # but every subsequent run failed within 0.2s with
    # "AttributeError: no registered item 'H2SO4_storage'", before any
    # real simulation even started. Root cause: BioSTEAM's flowsheet
    # registry (bst.main_flowsheet) is GLOBAL, shared across the whole
    # Python process -- calling build_integrated_biorefinery() a second
    # time in the same process reuses (and gets confused by) leftover
    # units/streams from the previous run's registry instead of starting
    # clean. Fix: switch to a genuinely fresh, uniquely-named flowsheet
    # before every single run, so each one gets an isolated registry with
    # no leftover state from any previous run in this loop.
    bst.main_flowsheet.set_flowsheet(f'consistency_check_run_{run_number}')

    # Arm the hard-timeout stack dumper for this run; cancelled in the
    # `finally` block below regardless of how the run ends, so it never
    # fires spuriously on a later, unrelated run.
    faulthandler.dump_traceback_later(PER_RUN_TIMEOUT_S, exit=False)
    try:
        baseline_result = build_integrated_biorefinery(
            cepci=KUBIS_CEPCI_2019,
            cornstover_price=KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
            build_etj=False,
        )
        pellet_result = apply_pellet_scenario(
            baseline_result, pellet_price=KUBIS_PELLET_PRICE_USD_PER_KG,
            natural_gas_price=KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG,
        )
        report = {}
        report.update(apply_tier_a_live_splices(pellet_result, run_resimulate=True))

        tier_b_result = apply_tier_b_live_splice(
            pellet_result, report, run_resimulate=True,
            use_two_feed_column=True,
            fixed_reflux_boilup=(reflux, boilup),
        )
        if not tier_b_result.get('applied'):
            return {'error': f"Tier B did not apply: "
                              f"{report.get('tier_b_live_splice_abort_reason')}",
                    'elapsed_s': time.time() - t0}

        # FIXED: this previously only checked 'applied', which stays True
        # even when the resimulation inside apply_tier_b_live_splice
        # genuinely failed (confirmed live: a real run reported
        # "Full system re-simulation FAILED" with a real ValueError, yet
        # this function still went on to call tea.solve_price() against
        # the broken, half-converged system and returned a clean-looking
        # but meaningless MESP). apply_tier_b_live_splice itself already
        # sets resimulate_ok=False correctly on this path -- this was
        # never checked here.
        if tier_b_result.get('resimulate_ok') is False:
            return {'error': f"Tier B applied but resimulation FAILED "
                              f"-- any MESP from this state would be "
                              f"meaningless, not returning one. "
                              f"resimulate_ok={tier_b_result.get('resimulate_ok')}",
                    'elapsed_s': time.time() - t0}

        tea = pellet_result['tea']
        ethanol_product = pellet_result['F'].stream.ethanol_product
        MESP_kg = tea.solve_price(ethanol_product)
        ethanol_product.price = MESP_kg
        mesp_gal = MESP_kg * _ETHANOL_DENSITY_KGGAL

        tb = report.get('tier_b_live_splice', {})
        return {
            'run': run_number,
            'mesp_gal': mesp_gal,
            'achieved_y_top': tb.get('achieved_y_top'),
            'achieved_x_bot': tb.get('achieved_x_bot'),
            'composition_converged': tb.get('composition_converged'),
            'condenser_Q_kJ_per_hr': tb.get('condenser_Q_kJ_per_hr'),
            'resimulate_ok': tier_b_result.get('resimulate_ok'),
            'elapsed_s': time.time() - t0,
        }
    except Exception as e:
        import traceback
        return {
            'error': f"{type(e).__name__}: {e}",
            'traceback': traceback.format_exc(),
            'elapsed_s': time.time() - t0,
        }
    finally:
        # Always cancel, whether this run succeeded, failed, or is about
        # to be interrupted -- otherwise a stale timer from THIS run could
        # fire spuriously partway through a later, unrelated run.
        faulthandler.cancel_dump_traceback_later()


def main():
    args = _parse_args()
    reflux, boilup, n_runs = args.reflux, args.boilup, args.n_runs

    print("=" * 70)
    print(f"Consistency check: reflux={reflux}, boilup={boilup}, "
          f"n_runs={n_runs}")
    print("Each run is a FULL, independent pipeline rebuild -- watch the "
          "per-run timing below before deciding whether to scale up.")
    print(f"Hard timeout: if any single run is still going after "
          f"{PER_RUN_TIMEOUT_S}s, Python will forcibly print a full stack "
          f"trace of exactly where it's stuck -- this does NOT stop the "
          f"run automatically (that trace could print in the middle of "
          f"other output, don't worry, it's just informational). Once you "
          f"see it, that tells us exactly where the hang is -- Ctrl+C at "
          f"that point and send the trace.")
    print("=" * 70)

    results = []
    try:
        for i in range(1, n_runs + 1):
            r = run_once(i, reflux, boilup)
            results.append(r)
            if 'error' in r:
                print(f"  run {i:>4}: FAILED ({r['elapsed_s']:.1f}s) -- {r['error']}")
                if r.get('traceback') and i == 1:
                    print("\n  --- FULL TRACEBACK (first failure only, to "
                          "pin down exactly where this happens) ---")
                    print(r['traceback'])
                    print("  --- end traceback ---\n")
            else:
                print(f"  run {i:>4}: MESP=${r['mesp_gal']:.6f}/gal  "
                      f"y_top={r['achieved_y_top']}  x_bot={r['achieved_x_bot']}  "
                      f"converged={r['composition_converged']}  "
                      f"({r['elapsed_s']:.1f}s)")
    except KeyboardInterrupt:
        print("\n  Interrupted -- summarizing what completed so far.")

    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    ok = [r for r in results if 'error' not in r]
    failed = [r for r in results if 'error' in r]
    print(f"  Completed: {len(ok)} / {len(results)} attempted "
          f"({len(failed)} failed)")

    if ok:
        mesps = [r['mesp_gal'] for r in ok]
        unique_mesps = sorted(set(round(m, 8) for m in mesps))
        print(f"\n  MESP across {len(mesps)} successful runs:")
        print(f"    mean   = ${statistics.mean(mesps):.8f}/gal")
        print(f"    stdev  = ${statistics.pstdev(mesps):.10f}/gal" if len(mesps) > 1 else "    stdev  = n/a (only 1 run)")
        print(f"    min    = ${min(mesps):.8f}/gal")
        print(f"    max    = ${max(mesps):.8f}/gal")
        print(f"    unique values (rounded to 8 decimals): {len(unique_mesps)}")
        if len(mesps) < 3:
            # FIXED: previously claimed "PERFECTLY CONSISTENT" off a
            # single run -- a single data point can't demonstrate
            # consistency at all, it can only fail to contradict it.
            print(f"    -> ONLY {len(mesps)} successful run(s) -- not "
                  f"enough to claim consistency either way. Re-run with "
                  f"more attempts (or fix whatever is causing the others "
                  f"to fail, see above) before drawing any conclusion.")
        elif len(unique_mesps) == 1:
            print("    -> PERFECTLY CONSISTENT: every run gave the identical "
                  "result. The model is deterministic at this point.")
        else:
            print("    -> NOT CONSISTENT: runs gave different results at the "
                  "SAME nominal (reflux, boilup). This is a real finding "
                  "worth investigating further -- print the full per-run "
                  "list above and look for a pattern (e.g. does it "
                  "cluster into a small number of distinct values, "
                  "suggesting multiple solution branches, or is it "
                  "continuous noise?).")

        converged_count = sum(1 for r in ok if r['composition_converged'])
        print(f"\n  composition_converged=True in {converged_count}/{len(ok)} runs")

    if failed:
        print(f"\n  {len(failed)} runs failed outright -- see error messages above.")


if __name__ == '__main__':
    main()
