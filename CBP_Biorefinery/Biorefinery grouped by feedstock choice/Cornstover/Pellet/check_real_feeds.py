#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_real_feeds.py
=====================

Tests the TWO alternative explanations that isolation testing promoted to
leading candidates, after a minimal MESH column on a CLEAN BINARY feed
was shown NOT to cross the azeotrope (max y_top ~0.496 across 10/24/40
stages) -- which undercuts the earlier claim that MESH ignores the
activity-coefficient VLE.

If MESH behaves correctly on a clean binary feed but produces y_top=1.0000
on THIS project's real feeds, the difference is in the feeds or the
configuration, not the solver. The two candidates:

  A) THE FEED IS NOT BINARY. The azeotrope constrains ethanol/water. If
     the real feeds carry other components, then "ethanol mass fraction
     of the vapour" is simply not the quantity a binary azeotrope bounds,
     and comparing the two -- as the earlier conclusion did -- is an
     error. Light non-condensables would be especially significant.

  B) A FEED ENTERS BELOW COLUMN PRESSURE. The sieve recycle arrives at
     1.60 atm into a column whose top stage is at 3.10 atm. That stream
     cannot physically enter without compression. Solver behaviour for
     such a feed is undefined.

This script measures both against the live system. It draws no conclusion
on its own -- it reports what is there.

Usage
------
::

    python3 check_real_feeds.py
"""
from __future__ import annotations
import sys, os, importlib.util
from pathlib import Path

def _anc(start, sentinel):
    cur = start.resolve()
    for _ in range(12):
        if (cur / sentinel).exists(): return cur
        if cur.parent == cur: break
        cur = cur.parent
    raise FileNotFoundError(sentinel)

_HERE = Path(__file__).resolve().parent
_CBP = _anc(_HERE, 'cbp_reactor.py')
_CORN = _HERE.parent
_ATJ = _anc(_CBP.parent, 'ATJ') / 'ATJ'
_SHARED = _CBP / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation'
_OLD = _CBP / 'Old Code'
for _p in reversed((str(_CORN), str(_CBP), str(_ATJ), str(_HERE), str(_SHARED), str(_OLD))):
    if _p not in sys.path: sys.path.insert(0, _p)

def _load(fn, tag):
    p = os.path.join(_HERE, fn)
    if not os.path.isfile(p):
        for e in sys.path:
            c = os.path.join(e, fn)
            if os.path.isfile(c): p = c; break
    spec = importlib.util.spec_from_file_location(f'crf__{tag}', p)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

SEP = "=" * 76

def main():
    print(SEP); print("REAL FEED COMPOSITION + PRESSURE CHECK"); print(SEP)
    print("  Building the live system (a couple of minutes)...\n")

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
    tb = _splice.apply_tier_b_live_splice(pel, rep, run_resimulate=False)
    FE = pel['F']

    rect = FE.unit.T6_LiveRectification
    mixer = getattr(FE.unit, 'T6_LiveRectification_mixer', None)
    feeds = list(rect.ins) if len(rect.ins) >= 2 else (list(mixer.ins) if mixer else [])
    if len(feeds) < 2:
        print("  ABORT: could not locate both feeds."); return

    names = ('wet vapor (stripper overhead)', 'sieve recycle')
    P_COL_TOP = 3.1

    print(SEP); print("A) FULL COMPOSITION OF EACH REAL FEED"); print(SEP)
    for nm, s in zip(names, feeds):
        print(f"\n  --- {nm}: {s.ID} ---")
        print(f"  total {s.F_mass:,.2f} kg/hr   T={s.T-273.15:.2f} C   "
              f"P={s.P/101325:.3f} atm   phase={s.phase}")
        total = s.F_mass
        rows = []
        for chem in s.chemicals:
            m = float(s.imass[chem.ID])
            if m > 1e-9:
                rows.append((chem.ID, m, m/total*100 if total else 0.0))
        rows.sort(key=lambda r: -r[1])
        print(f"  {'component':<22} {'kg/hr':>14} {'wt%':>9}")
        for cid, m, pct in rows:
            print(f"  {cid:<22} {m:>14,.3f} {pct:>8.4f}%")
        non_bin = sum(m for cid, m, _ in rows if cid not in ('Ethanol', 'Water'))
        print(f"\n  components OTHER than Ethanol/Water: "
              f"{non_bin:,.3f} kg/hr = {non_bin/total*100 if total else 0:.4f} wt%")
        if total and non_bin/total > 0.01:
            print("  *** MORE THAN 1 wt% non-binary. The binary ethanol/water")
            print("      azeotrope does NOT bound 'ethanol mass fraction' for")
            print("      this stream. Any conclusion that compared the two is")
            print("      invalid as stated.")
        else:
            print("  -> effectively binary; the azeotrope comparison is valid")
            print("     for this stream.")

    print()
    print(SEP); print("B) FEED PRESSURE vs COLUMN PRESSURE"); print(SEP)
    print(f"  Column top stage pressure: {P_COL_TOP:.2f} atm "
          f"(rising toward the bottom)\n")
    problem = False
    for nm, s in zip(names, feeds):
        P = s.P / 101325
        ok = P >= P_COL_TOP
        print(f"  {nm:<32} P = {P:>6.3f} atm   "
              f"{'OK' if ok else '*** BELOW COLUMN PRESSURE ***'}")
        if not ok:
            problem = True
            print(f"      deficit {P_COL_TOP - P:.3f} atm. This stream cannot")
            print(f"      physically enter the column without compression.")
    if problem:
        print("\n  At least one feed is below column pressure. This is a real,")
        print("  independent defect regardless of the VLE question, and it is a")
        print("  plausible cause of the strange stage profiles -- the two-feed")
        print("  column injects this stream directly at a stage, whereas the")
        print("  single-feed adapter pools it through a Mixer first, which may")
        print("  be why only the two-feed path misbehaves.")
    else:
        print("\n  Both feeds at or above column pressure -- this explanation")
        print("  does not hold, and the cause lies elsewhere.")

if __name__ == '__main__':
    main()
