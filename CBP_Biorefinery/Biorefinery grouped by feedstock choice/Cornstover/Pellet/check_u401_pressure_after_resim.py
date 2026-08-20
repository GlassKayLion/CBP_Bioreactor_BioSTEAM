#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_u401_pressure_after_resim.py
====================================

Settles one question: after the Tier B splice raises the distillation
train to 3.1 atm AND the system is fully resimulated, what pressure does
the molecular sieve (U401) and its recycle reject (s38) actually sit at?

WHY THIS MATTERS
-----------------
A diagnosis was drawn that the two-feed column misbehaves because its
sieve-recycle feed enters at 1.60 atm into a >3.1 atm column. That
measurement came from two scripts which both called::

    apply_tier_b_live_splice(..., run_resimulate=False)

With resimulation OFF, the streams read may simply have been STALE
pre-splice values that were never recomputed -- i.e. the 1.60 atm could
be a measurement artifact rather than the state the real two-feed run
actually uses. Before that diagnosis is written up or acted on, it has
to be checked against a fully resimulated system.

Two possible outcomes, both informative:

  s37/s38 come back at ~3.1-3.2 atm
      The pressure mismatch was an artifact of reading un-resimulated
      streams. The diagnosis is WRONG, the molecular-sieve "fix" must not
      be applied, and the two-feed column's behaviour is still
      unexplained.

  s37/s38 are still at 1.60 atm
      The mismatch is real and survives resimulation. The diagnosis
      stands and raising the sieve pressure is the right fix.

METHOD
-------
Uses the SINGLE-FEED path deliberately. It performs the same D402/D403
replacement with the 3.1 atm columns and the same
rect.outs[0] -> H402 -> U401 rewiring, so it answers the pressure
question identically -- but it is fast and is the known-good path, rather
than running an expensive two-feed grid search whose own results are the
thing in question.

Usage
------
::

    python3 check_u401_pressure_after_resim.py
"""

from __future__ import annotations

import sys
import os
import importlib.util
from pathlib import Path


def _anc(start, sentinel):
    cur = start.resolve()
    for _ in range(12):
        if (cur / sentinel).exists():
            return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    raise FileNotFoundError(sentinel)


_HERE = Path(__file__).resolve().parent
_CBP = _anc(_HERE, 'cbp_reactor.py')
for _p in reversed([str(x) for x in (
        _HERE.parent, _CBP, _anc(_CBP.parent, 'ATJ') / 'ATJ', _HERE,
        _CBP / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation',
        _CBP / 'Old Code')]):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load(fn, tag):
    p = os.path.join(_HERE, fn)
    if not os.path.isfile(p):
        for e in sys.path:
            c = os.path.join(e, fn)
            if os.path.isfile(c):
                p = c
                break
    spec = importlib.util.spec_from_file_location(f'cup__{tag}', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


SEP = "=" * 74


def _report(FE, label):
    print(f"\n{SEP}\n{label}\n{SEP}")
    u = getattr(FE.unit, 'U401', None)
    if u is None:
        print("  U401 not found.")
        return {}
    out = {}
    print(f"  {'stream':<8} {'role':<26} {'kg/hr':>12} {'P (atm)':>9} {'T (C)':>8}")
    for i, s in enumerate(u.ins):
        if s is None:
            continue
        out[s.ID] = s.P
        print(f"  {s.ID:<8} {'U401 inlet (from H402)':<26} "
              f"{s.F_mass:>12,.1f} {s.P/101325:>9.3f} {s.T-273.15:>8.1f}")
    roles = ('U401 reject -> stage 10', 'U401 product -> H403')
    for i, s in enumerate(u.outs):
        if s is None:
            continue
        out[s.ID] = s.P
        role = roles[i] if i < len(roles) else f'outs[{i}]'
        print(f"  {s.ID:<8} {role:<26} "
              f"{s.F_mass:>12,.1f} {s.P/101325:>9.3f} {s.T-273.15:>8.1f}")

    # The rectification overhead is what feeds H402 -> U401, so its
    # pressure is the reference the sieve loop should have inherited.
    for cand in ('T6_live_rect_overhead',):
        s = getattr(FE.stream, cand, None)
        if s is not None:
            out[cand] = s.P
            print(f"  {cand[:8]:<8} {'rect overhead (reference)':<26} "
                  f"{s.F_mass:>12,.1f} {s.P/101325:>9.3f} {s.T-273.15:>8.1f}")
    return out


def main():
    print(SEP)
    print("U401 PRESSURE AFTER FULL TIER B SPLICE + RESIMULATION")
    print(SEP)
    print("  Testing whether the 1.60 atm recycle pressure survives a real")
    print("  resimulation, or was an artifact of reading streams from a")
    print("  splice called with run_resimulate=False.")
    print("\n  Building (a few minutes)...\n")

    _pellet = _load('pellet_scenario_poplar.py', 'p')
    _driver = _load('scenario_ii_integration_driver_cornstover.py', 'd')
    _splice = _load('tier_b_live_splice_cornstover.py', 's')
    from cbp_etj_biorefinery_cornstover_kubis import (
        build_integrated_biorefinery, KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG)

    base = build_integrated_biorefinery(
        cepci=_driver.KUBIS_CEPCI_2019,
        cornstover_price=_driver.KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
        build_etj=False)
    pel = _pellet.apply_pellet_scenario(
        base, pellet_price=_driver.KUBIS_PELLET_PRICE_USD_PER_KG,
        natural_gas_price=KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG)
    rep = {}
    rep.update(_driver.apply_tier_a_live_splices(pel, run_resimulate=True))
    FE = pel['F']

    before = _report(FE, "1. AFTER TIER A ONLY (train still at original pressure)")

    # THE KEY DIFFERENCE from the earlier scripts: run_resimulate=True.
    print(f"\n{SEP}\n2. APPLYING TIER B WITH run_resimulate=True\n{SEP}")
    tb = _splice.apply_tier_b_live_splice(pel, rep, run_resimulate=True)
    print(f"\n  applied={tb.get('applied')}  "
          f"resimulate_ok={tb.get('resimulate_ok')}")
    if tb.get('resimulate_ok') is False:
        print("  *** Resimulation FAILED -- pressures below are not a "
              "converged state and prove nothing. Investigate the failure "
              "before drawing any conclusion.")

    after = _report(FE, "3. AFTER TIER B + FULL RESIMULATION")

    print(f"\n{SEP}\nVERDICT\n{SEP}")
    s38 = after.get('s38')
    s37 = after.get('s37')
    if s38 is None:
        print("  Could not read s38. Inspect FE.unit.U401.outs manually.")
        return
    print(f"  s37 (U401 inlet):  "
          f"{before.get('s37', float('nan'))/101325:.3f} -> "
          f"{s37/101325:.3f} atm" if s37 else "  s37 unavailable")
    print(f"  s38 (recycle to stage 10): "
          f"{before.get('s38', float('nan'))/101325:.3f} -> "
          f"{s38/101325:.3f} atm")
    print()
    if s38 >= 3.0 * 101325:
        print("  >>> The recycle IS at train pressure after resimulation.")
        print("      The earlier 1.60 atm reading was a STALE-VALUE ARTIFACT")
        print("      of calling the splice with run_resimulate=False.")
        print()
        print("      CONSEQUENCES:")
        print("        - The pressure-mismatch diagnosis is WRONG.")
        print("        - Do NOT apply fix_molsieve_pressure.py.")
        print("        - Leave compress_recycle_feed=False on the column.")
        print("        - The two-feed column's behaviour remains UNEXPLAINED;")
        print("          the write-up must say so rather than claim a cause.")
    else:
        print("  >>> The recycle is STILL below train pressure after a full")
        print("      resimulation. The mismatch is real, not an artifact.")
        print()
        print("      CONSEQUENCES:")
        print("        - The pressure-mismatch diagnosis STANDS.")
        print("        - Raising the sieve loop to train pressure is the")
        print("          correct, Kubis-faithful fix (their p.4 puts the")
        print("          whole distillation train, sieve loop included, at")
        print("          3.2 atm).")


if __name__ == '__main__':
    main()
