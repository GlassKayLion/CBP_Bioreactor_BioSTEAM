#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
two_feed_diagnostic.py
========================

Maps the REAL response surface of RectificationColumn's two composition
targets (y_top, x_bot) over (reflux, boilup), using the REAL beer-stripper
overhead vapor and REAL U401 mol-sieve reject streams from a fully
converged Tier A system -- WITHOUT ever running the expensive automated
grid search, WITHOUT rewiring anything into the live plant, and WITHOUT
resimulating the live system.

Why this exists
----------------
The first real attempt at use_two_feed_column=True found the automated
7x7 grid search landing on a BOUNDARY point of its own search bounds
(reflux=19.458, boilup=15.667, right at the edge of (0.5, 20.0)) with a
badly wrong y_top (0.2367 vs target 0.925) -- composition_converged=False
-- and the run subsequently hit a numerical overflow in a downstream
solver (flexsolve/open_solvers.py, "overflow encountered in scalar
multiply") that never resolved and had to be interrupted manually.

Blindly widening the search bounds again risks repeating the same
failure with a bigger, slower, equally-blind grid. This script instead
evaluates a small, explicit, hand-picked set of (reflux, boilup) points
directly via RectificationColumn._trial_column() -- the SAME method the
class's own internal grid search uses per-point, just called manually
here on a much smaller, chosen set -- so the real shape of the response
surface can be inspected before trying another automated search, and so
any point that itself blows up can be caught and skipped (not left to
crash or hang the whole run).

What this does NOT do
----------------------
- Does not call rect.simulate() or rect._solve_composition_targets() on
  the "main" RectificationColumn instance -- that's the expensive/risky
  full search this script exists to avoid running blind.
- Does not rewire D402/M402/D403 or resimulate the live system. The real
  beer-stripper (BeerStripperColumn) IS built and simulated here (that
  part was never implicated in the failure and is needed to get REAL
  vapor_feed/sieve_recycle streams), but nothing downstream of it is
  touched.
- Does not run Tier B's pasteurization splice.

Usage
------
::

    python two_feed_diagnostic.py

Edit REFLUX_POINTS / BOILUP_POINTS below to explore a different region
once the first sweep shows where the real response surface actually
lives.
"""

from __future__ import annotations

import sys
import os
import importlib.util
from pathlib import Path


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
    """Same cache-bypass pattern as tier_b_live_splice_cornstover.py --
    see that file for why this is necessary rather than a plain import."""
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
        f'two_feed_diagnostic__{unique_tag}_LOCAL', path,
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    print(f"  [DIAGNOSTIC] {module_filename} loaded from: {mod.__file__}")
    return mod


import biosteam as bst  # noqa: E402

from cbp_etj_biorefinery_cornstover_kubis import build_integrated_biorefinery  # noqa: E402
from pellet_scenario_poplar import apply_pellet_scenario  # noqa: E402
from scenario_ii_integration_driver_cornstover import (  # noqa: E402
    apply_tier_a_live_splices,
    KUBIS_CEPCI_2019,
    KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
    KUBIS_PELLET_PRICE_USD_PER_KG,
)

_beer_stripper_mod = _load_local_module('beer_stripper_column.py', 'stripper')
BeerStripperColumn = _beer_stripper_mod.BeerStripperColumn

_twofeed_mod = _load_local_module('rectification_column.py', 'twofeed')
RectificationColumn = _twofeed_mod.RectificationColumn

_P_TO_STRIPPER_ATM = 3.2

# --- Points to evaluate. Edit these based on what the previous sweep shows. ---
# SECOND REVISION after the 9x7 grid confirmed a genuinely CHAOTIC response
# surface -- not just coarse sampling missing a smooth region. Adjacent
# points routinely land on completely different solution branches (e.g.
# reflux=0.500 boilup=1.750 -> y_top=0.2623, but boilup=2.000 one step
# later -> y_top=0.9981, then boilup=2.250 -> y_top=0.4311). This matches
# rectification_column.py's own documented warning about multiple
# distinct converged solutions near the ethanol/water azeotrope with an
# internal recycle -- now confirmed directly, not just theoretical.
#
# Best candidate from that grid, close on BOTH targets simultaneously:
#   reflux=0.500  boilup=2.000  -> y_top=0.9981  x_bot=0.000795
#   (target: y_top=0.925, x_bot=0.0005)
# This finer grid centers tightly on that point to see whether it sits in
# a genuine (if narrow) locally-stable region, or whether the chaos
# persists even at fine resolution -- itself a real, useful answer either
# way.
REFLUX_POINTS = [0.46, 0.47, 0.48, 0.49, 0.50, 0.51, 0.52, 0.53, 0.54]
BOILUP_POINTS = [1.80, 1.85, 1.90, 1.95, 2.00, 2.05, 2.10, 2.15, 2.20]
_MID_REFLUX = 0.50   # unused by the 2D grid sweep below; kept for reference
_MID_BOILUP = 2.00    # unused by the 2D grid sweep below; kept for reference


def build_real_feeds():
    """
    Build up through Tier A + the real beer stripper, exactly as
    tier_b_live_splice_cornstover.py does, and return the REAL
    vapor_feed (stripper overhead) and sieve_recycle (U401 reject)
    streams -- WITHOUT touching D402/M402/D403 or the live system beyond
    what's needed to read these two streams.
    """
    print("=" * 70)
    print("Building real system up through Tier A + beer stripper...")
    print("=" * 70)

    baseline_result = build_integrated_biorefinery(
        cepci=KUBIS_CEPCI_2019,
        cornstover_price=KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
        build_etj=False,
    )
    pellet_result = apply_pellet_scenario(
        baseline_result, pellet_price=KUBIS_PELLET_PRICE_USD_PER_KG,
    )
    report = {}
    apply_tier_a_live_splices(pellet_result, run_resimulate=True)

    FE = pellet_result['F']
    raw_beer = FE.D402.ins[0]
    print(f"  Real raw beer: {raw_beer.ID}, {raw_beer.F_mass:,.0f} kg/hr, "
          f"T={raw_beer.T - 273.15:.1f} C, P={raw_beer.P / 101325:.2f} atm")

    _P_target = _P_TO_STRIPPER_ATM * 101325.0
    _P_beer = float(raw_beer.P)
    if _P_beer < _P_target:
        P_final = bst.Pump('DIAG_P_final', ins=raw_beer, P=_P_target)
        P_final.simulate()
        stripper_feed = P_final.outs[0]
    else:
        stripper_feed = raw_beer
        print(f"  Beer already at {_P_beer / 101325:.2f} atm >= stripper "
              f"{_P_target / 101325:.2f} atm -- no pump inserted (same "
              f"real finding as the live splice).")

    stripper = BeerStripperColumn(
        'DIAG_stripper', ins=[stripper_feed],
        outs=('DIAG_wet_vapor', 'DIAG_stillage'),
    )
    stripper.simulate()
    print(f"  Real stripper overhead (vapor_feed): "
          f"{stripper.outs[0].F_mass:,.0f} kg/hr, "
          f"ethanol mass frac = "
          f"{stripper.outs[0].imass['Ethanol'] / stripper.outs[0].F_mass:.4f}")

    reject_candidates = [s for s in FE.U401.outs if s.sink is FE.M402]
    if len(reject_candidates) != 1:
        raise RuntimeError(
            f"Expected exactly one U401 outlet feeding M402, found "
            f"{len(reject_candidates)}. Cannot proceed safely."
        )
    u401_reject = reject_candidates[0]
    print(f"  Real U401 reject (sieve_recycle): "
          f"{u401_reject.F_mass:,.0f} kg/hr, "
          f"ethanol mass frac = "
          f"{u401_reject.imass['Ethanol'] / u401_reject.F_mass:.4f}")

    return stripper.outs[0], u401_reject


def _massfrac(stream, chem='Ethanol'):
    F = stream.F_mass
    return (stream.imass[chem] / F) if F > 0 else 0.0


def sweep(vapor_feed, sieve_recycle, reflux_points, boilup_points,
          mid_reflux=None, mid_boilup=None):
    """
    Build ONE RectificationColumn instance (cheap -- just builds the
    stage skeleton, does not run the search) against the real feeds,
    then evaluate a real 2D grid of (reflux, boilup) points via
    ._trial_column(), which builds a fresh disposable column PER POINT
    -- exactly the class's own internal per-point evaluation, just
    called manually on a small, targeted grid instead of an automated
    wide/coarse one.

    Each point is wrapped in try/except so one blown-up point can't take
    down the whole sweep -- reported as a failure, not a crash.
    """
    print("\n" + "=" * 70)
    print("Constructing base RectificationColumn (skeleton only, no "
          "search triggered)...")
    print("=" * 70)
    rect = RectificationColumn(
        'DIAG_rect', ins=[vapor_feed, sieve_recycle],
        outs=('DIAG_rect_overhead', 'DIAG_rect_bottoms'),
    )
    # Never call rect.simulate() or rect._solve_composition_targets() on
    # this instance -- that's the expensive/risky automated search this
    # script exists to avoid running blind.

    results = []

    def _eval(reflux, boilup):
        try:
            trial, vap, liq = rect._trial_column(reflux, boilup)
            y = _massfrac(vap)
            x = _massfrac(liq)
            print(f"    reflux={reflux:>6.3f}  boilup={boilup:>6.3f}  "
                  f"-> y_top={y:.4f}  x_bot={x:.6f}")
            return (reflux, boilup, y, x, None)
        except Exception as e:
            print(f"    reflux={reflux:>6.3f}  boilup={boilup:>6.3f}  "
                  f"-> FAILED: {e!r}")
            return (reflux, boilup, None, None, repr(e))

    n_total = len(reflux_points) * len(boilup_points)
    print(f"\n  2D grid: {len(reflux_points)} reflux x "
          f"{len(boilup_points)} boilup = {n_total} points "
          f"(target y_top=0.925, x_bot=0.0005)")
    for r in reflux_points:
        for b in boilup_points:
            results.append(_eval(r, b))

    print("\n" + "=" * 70)
    print("SUMMARY -- closest points to target (y_top=0.925, x_bot=0.0005)")
    print("=" * 70)
    scored = [
        (abs(y - 0.925) + abs(x - 0.0005) * 100, r, b, y, x)
        for (r, b, y, x, err) in results if y is not None
    ]
    scored.sort(key=lambda t: t[0])
    for score, r, b, y, x in scored[:15]:
        print(f"  reflux={r:>6.3f}  boilup={b:>6.3f}  y_top={y:.4f}  "
              f"x_bot={x:.6f}  (score={score:.4f})")

    n_failed = sum(1 for row in results if row[4] is not None)
    if n_failed:
        print(f"\n  {n_failed} of {len(results)} points FAILED outright "
              f"(see FAILED lines above) -- those regions are numerically "
              f"unreachable for this configuration, not just off-target.")

    return results


if __name__ == '__main__':
    vapor_feed, sieve_recycle = build_real_feeds()
    sweep(vapor_feed, sieve_recycle, REFLUX_POINTS, BOILUP_POINTS,
          _MID_REFLUX, _MID_BOILUP)
