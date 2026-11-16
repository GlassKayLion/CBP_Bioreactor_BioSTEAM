#!/usr/bin/env python3
"""
check_reflux.py
================
Reads the ACTUAL reflux ratio the rectification column converged to, plus
the Underwood minimum it was computed from -- to test the hypothesis that
the 2.63x condenser-duty gap vs. Kubis is caused by the column running at
a much higher reflux ratio than the separation requires.

Hand calculation (independent of BioSTEAM) implies:
    model's 223.4M kJ/hr duty  -> R ~ 7.9
    Lynd 2017's 84.9M kJ/hr duty  -> R ~ 2.38
R ~ 2.4 is normal for ethanol/water to 92.5 wt%; R ~ 7.9 is very high.
This script checks what R actually is, and what R_min it came from.

Usage:  python3 check_reflux.py
"""
import sys, os, importlib.util
from pathlib import Path

def _find_ancestor_with_file(start, sentinel):
    cur = start.resolve()
    for _ in range(10):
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
for _p in reversed((str(_CORNSTOVER), str(_CBP), str(_ATJ), str(_HERE), str(_SHARED))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

def _load(fn, tag):
    p = os.path.join(_HERE, fn)
    if not os.path.isfile(p):
        for e in sys.path:
            c = os.path.join(e, fn)
            if os.path.isfile(c):
                p = c; break
    spec = importlib.util.spec_from_file_location(f'checkreflux__{tag}', p)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m

from cbp_etj_biorefinery_cornstover_kubis import (
    build_integrated_biorefinery, KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG)
_pellet = _load('pellet_scenario_poplar.py', 'pellet')
_driver = _load('scenario_ii_integration_driver_cornstover.py', 'driver')
_splice = _load('tier_b_live_splice_cornstover.py', 'splice')

print("Building (this takes a couple of minutes)...")
baseline = build_integrated_biorefinery(
    cepci=_driver.KUBIS_CEPCI_2019,
    cornstover_price=_driver.KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
    build_etj=False)
pellet = _pellet.apply_pellet_scenario(
    baseline, pellet_price=_driver.KUBIS_PELLET_PRICE_USD_PER_KG,
    natural_gas_price=KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG)
report = {}
report.update(_driver.apply_tier_a_live_splices(pellet, run_resimulate=True))
tb = _splice.apply_tier_b_live_splice(pellet, report, run_resimulate=True)

FE = pellet['F']
D = FE.unit.T6_LiveRectification   # the real BinaryDistillation object

print("\n" + "="*70)
print("ACTUAL REFLUX / DUTY STATE OF THE RECTIFICATION COLUMN")
print("="*70)
for attr in ('k', 'R', 'Rmin', 'reflux', 'y_top', 'x_bot', 'P',
             'is_divided', 'partial_condenser', 'feed_stage', 'N_stages'):
    print(f"  {attr:22} = {getattr(D, attr, '<not present>')}")

print("\n  --- design_results ---")
for k, v in (getattr(D, 'design_results', {}) or {}).items():
    print(f"  {k:22} = {v}")

print("\n  --- condenser / reboiler duties ---")
for name in ('condenser', 'reboiler'):
    u = getattr(D, name, None)
    if u is None:
        print(f"  {name}: <none>")
        continue
    Q = getattr(u, 'Q', None)
    if Q is None and getattr(u, 'outs', None) and getattr(u, 'ins', None):
        try:
            Q = abs(u.outs[0].H - u.ins[0].H)
        except Exception:
            Q = '<could not compute>'
    print(f"  {name}: {u} -> Q = {Q}")

print("\n  --- overhead / bottoms streams ---")
for i, s in enumerate(D.outs):
    print(f"  outs[{i}]: {s.ID}, {s.F_mass:,.1f} kg/hr, "
          f"T={s.T-273.15:.1f} C, P={s.P/101325:.2f} atm, phase={s.phase}")

print("\n" + "="*70)
print("INTERPRETATION")
print("="*70)
R = getattr(D, 'R', None)
if isinstance(R, (int, float)):
    print(f"  Actual R = {R:.3f}")
    print(f"  Hand-calc R implied by 223.4M kJ/hr duty: ~7.9")
    print(f"  Hand-calc R implied by Lynd 2017's 84.9M:     ~2.38")
    if R > 5:
        print("  -> CONFIRMS the high-reflux hypothesis. Next question is WHY")
        print("     Rmin came out so high (feed quality? thermo? LHK choice?).")
    elif R < 3.5:
        print("  -> Does NOT confirm it. R is normal, so the duty must be")
        print("     coming from somewhere other than reflux -- e.g. the")
        print("     condenser is being asked to desuperheat/subcool, or the")
        print("     duty being reported includes more than latent heat.")
    else:
        print("  -> Intermediate; inconclusive, worth digging further.")
