#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pairB_round2_split_vs_pooled_realfeed.py

Pair B, round 2 -- NEW evidence, superseding round 1's synthetic-feed
scripts (pairB_round1_convergence_check.py,
pairB_round1_singlefeed_check.py), which used placeholder streams
approximating the real feeds by order of magnitude only. This script
uses the REAL, fully-resimulated stripper-overhead vapor and REAL U401
mol-sieve reject streams (same construction as two_feed_diagnostic.py's
build_real_feeds()), and tests directly whether TWO SEPARATE FEED
STAGES (16 and 10, per Kubis, as RectificationColumn/two_feed_diagnostic
use) vs. POOLING the same two real streams into ONE feed at ONE stage
(mirroring the "clean binary feed, minimal MESH" seeded-fact
configuration) is what produces the azeotrope-violating y_top=1.0000/
x_bot=0.000000 result.

Both configurations here use:
  - the SAME real, fully-resimulated feed material (identical total
    mass and composition; only how it enters the column differs),
  - the SAME N_stages=24, same per-stage pressure profile,
  - the SAME MESH solver settings (maxiter=200, fallback_maxiter=50,
    molar_tolerance=1e-4, relative_molar_tolerance=1e-6) that
    RectificationColumn._trial_column uses in production,
  - the SAME (reflux, boilup) grid used in two_feed_diagnostic.py's own
    documented "best point" region, plus the seeded-fact invariant range
    (reflux 1.67-4.83, boilup 0.5-3.4),
  - biosteam's own `.converged` flag is read and printed for every
    trial; results are NOT filtered by it (both converged and
    non-converged points are shown, labeled), per checklist item 3.

Run
----
    python3 pairB_round2_split_vs_pooled_realfeed.py
"""
from __future__ import annotations
import sys, os, importlib.util
from pathlib import Path

def _find_ancestor_with_file(start: Path, sentinel: str) -> Path:
    current = start.resolve()
    for _ in range(10):
        if (current / sentinel).exists():
            return current
        if current.parent == current:
            break
        current = current.parent
    raise FileNotFoundError(sentinel)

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
    local_path = os.path.join(_HERE, module_filename)
    path = local_path if os.path.isfile(local_path) else None
    if path is None:
        for entry in sys.path:
            candidate = os.path.join(entry, module_filename)
            if os.path.isfile(candidate):
                path = candidate
                break
        if path is None:
            raise FileNotFoundError(module_filename)
    spec = importlib.util.spec_from_file_location(
        f'pairB_r2__{unique_tag}_LOCAL', path,
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    print(f"  [LOAD] {module_filename} -> {mod.__file__}")
    return mod


import biosteam as bst  # noqa: E402
print("biosteam version:", bst.__version__)
assert bst.__version__ == '2.44.3', "version mismatch -- evidence invalid"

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

_rect_mod = _load_local_module('rectification_column.py', 'rect')
RectificationColumn = _rect_mod.RectificationColumn

_P_TO_STRIPPER_ATM = 3.2


def build_real_feeds():
    print("=" * 70)
    print("Building real system up through Tier A + beer stripper "
          "(run_resimulate=True)...")
    print("=" * 70)
    baseline_result = build_integrated_biorefinery(
        cepci=KUBIS_CEPCI_2019,
        cornstover_price=KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
        build_etj=False,
    )
    pellet_result = apply_pellet_scenario(
        baseline_result, pellet_price=KUBIS_PELLET_PRICE_USD_PER_KG,
    )
    resim_report = apply_tier_a_live_splices(pellet_result, run_resimulate=True)
    resimulate_ok = None
    if isinstance(resim_report, dict):
        resimulate_ok = resim_report.get('resimulate_ok', resim_report.get('ok'))
    print(f"  apply_tier_a_live_splices report keys: "
          f"{list(resim_report.keys()) if isinstance(resim_report, dict) else type(resim_report)}")
    print(f"  resimulate_ok (if reported): {resimulate_ok}")

    FE = pellet_result['F']
    raw_beer = FE.D402.ins[0]
    print(f"  Real raw beer: {raw_beer.ID}, {raw_beer.F_mass:,.0f} kg/hr, "
          f"T={raw_beer.T - 273.15:.1f} C, P={raw_beer.P / 101325:.3f} atm")

    _P_target = _P_TO_STRIPPER_ATM * 101325.0
    _P_beer = float(raw_beer.P)
    if _P_beer < _P_target:
        P_final = bst.Pump('DIAG2_P_final', ins=raw_beer, P=_P_target)
        P_final.simulate()
        stripper_feed = P_final.outs[0]
    else:
        stripper_feed = raw_beer

    stripper = BeerStripperColumn(
        'DIAG2_stripper', ins=[stripper_feed],
        outs=('DIAG2_wet_vapor', 'DIAG2_stillage'),
    )
    stripper.simulate()
    vapor_feed = stripper.outs[0]
    print(f"  Real stripper overhead: {vapor_feed.F_mass:,.1f} kg/hr, "
          f"T={vapor_feed.T-273.15:.2f} C, P={vapor_feed.P/101325:.3f} atm, "
          f"EtOH wt%={vapor_feed.imass['Ethanol']/vapor_feed.F_mass*100:.3f}%, "
          f"phase={vapor_feed.phase}")

    reject_candidates = [s for s in FE.U401.outs if s.sink is FE.M402]
    if len(reject_candidates) != 1:
        raise RuntimeError(
            f"Expected exactly one U401 outlet feeding M402, found "
            f"{len(reject_candidates)}."
        )
    sieve_recycle = reject_candidates[0]
    print(f"  Real U401 reject: {sieve_recycle.F_mass:,.1f} kg/hr, "
          f"T={sieve_recycle.T-273.15:.2f} C, P={sieve_recycle.P/101325:.3f} atm, "
          f"EtOH wt%={sieve_recycle.imass['Ethanol']/sieve_recycle.F_mass*100:.3f}%, "
          f"phase={sieve_recycle.phase}")

    return vapor_feed, sieve_recycle


def massfrac(stream, chem='Ethanol'):
    F = stream.F_mass
    return (stream.imass[chem] / F) if F > 0 else 0.0


MAXITER = 200
FALLBACK_MAXITER = 50
MOLAR_TOL = 1e-4
RELMOLAR_TOL = 1e-6
N_STAGES = 24
P_TOP = 3.1 * 101325.0
DP = 0.006 * 101325.0

REFLUX_POINTS = [0.50, 1.67, 3.5, 4.83]
BOILUP_POINTS = [0.5, 2.00, 3.4]


def run_split(vapor_feed, sieve_recycle, reflux, boilup):
    """TWO separate feeds at stages 15/9 (0-indexed) -- production config."""
    v = vapor_feed.copy(f'split_v_{reflux}_{boilup}')
    l = sieve_recycle.copy(f'split_l_{reflux}_{boilup}')
    col = bst.MESHDistillation(
        None, ins=[v, l], outs=[f'.split_top_{reflux}_{boilup}',
                                  f'.split_bot_{reflux}_{boilup}'],
        LHK=('Ethanol', 'Water'), N_stages=N_STAGES,
        feed_stages=[15, 9], reflux=reflux, boilup=boilup,
        P=P_TOP, maxiter=MAXITER,
    )
    col.fallback_maxiter = FALLBACK_MAXITER
    col.molar_tolerance = MOLAR_TOL
    col.relative_molar_tolerance = RELMOLAR_TOL
    for i, stage in enumerate(col.stages):
        stage.P = P_TOP + i * DP
    col._specifications = []
    col.simulate()
    return col


def run_pooled(vapor_feed, sieve_recycle, reflux, boilup):
    """SAME real feed material, POOLED into ONE stream entering at ONE
    mid-column stage (stage 12), mirroring the seeded-fact 'clean binary
    feed, minimal MESH' configuration -- but using the REAL feed
    material, not a synthetic clean binary substitute."""
    pooled = bst.Stream(f'pooled_{reflux}_{boilup}')
    pooled.mix_from([vapor_feed, sieve_recycle])
    col = bst.MESHDistillation(
        None, ins=[pooled], outs=[f'.pool_top_{reflux}_{boilup}',
                                    f'.pool_bot_{reflux}_{boilup}'],
        LHK=('Ethanol', 'Water'), N_stages=N_STAGES,
        feed_stages=[12], reflux=reflux, boilup=boilup,
        P=P_TOP, maxiter=MAXITER,
    )
    col.fallback_maxiter = FALLBACK_MAXITER
    col.molar_tolerance = MOLAR_TOL
    col.relative_molar_tolerance = RELMOLAR_TOL
    for i, stage in enumerate(col.stages):
        stage.P = P_TOP + i * DP
    col._specifications = []
    col.simulate()
    return col


def main():
    vapor_feed, sieve_recycle = build_real_feeds()

    non_bin_v = sum(vapor_feed.imass[c.ID] for c in vapor_feed.chemicals
                     if c.ID not in ('Ethanol', 'Water'))
    non_bin_l = sum(sieve_recycle.imass[c.ID] for c in sieve_recycle.chemicals
                     if c.ID not in ('Ethanol', 'Water'))
    print(f"\n  Non-binary content: vapor_feed {non_bin_v/vapor_feed.F_mass*100:.4f} wt%, "
          f"sieve_recycle {non_bin_l/sieve_recycle.F_mass*100:.4f} wt%")
    print(f"  Feed pressures: vapor_feed {vapor_feed.P/101325:.4f} atm, "
          f"sieve_recycle {sieve_recycle.P/101325:.4f} atm (column top: 3.100 atm)")

    print("\n" + "=" * 100)
    print(f"{'reflux':>8} {'boilup':>8} | {'SPLIT y_top':>12} {'SPLIT x_bot':>13} {'SPLIT conv':>11} | "
          f"{'POOLED y_top':>13} {'POOLED x_bot':>13} {'POOLED conv':>12}")
    print("=" * 100)

    rows = []
    for r in REFLUX_POINTS:
        for b in BOILUP_POINTS:
            try:
                sc = run_split(vapor_feed, sieve_recycle, r, b)
                sy, sx = massfrac(sc.outs[0]), massfrac(sc.outs[1])
                sconv = getattr(sc, 'converged', None)
            except Exception as e:
                sy = sx = float('nan'); sconv = f'FAILED:{e!r}'
            try:
                pc = run_pooled(vapor_feed, sieve_recycle, r, b)
                py, px = massfrac(pc.outs[0]), massfrac(pc.outs[1])
                pconv = getattr(pc, 'converged', None)
            except Exception as e:
                py = px = float('nan'); pconv = f'FAILED:{e!r}'
            print(f"{r:>8.2f} {b:>8.2f} | {sy:>12.4f} {sx:>13.6f} {str(sconv):>11} | "
                  f"{py:>13.4f} {px:>13.6f} {str(pconv):>12}")
            rows.append((r, b, sy, sx, sconv, py, px, pconv))

    print()
    split_azeo = [row for row in rows if isinstance(row[2], float) and row[2] >= 0.999]
    pooled_azeo = [row for row in rows if isinstance(row[5], float) and row[5] >= 0.999]
    print(f"SPLIT-feed points with y_top >= 0.999: {len(split_azeo)}/{len(rows)}")
    print(f"POOLED-feed points (same real material, one entry stage) with y_top >= 0.999: "
          f"{len(pooled_azeo)}/{len(rows)}")


if __name__ == '__main__':
    main()
