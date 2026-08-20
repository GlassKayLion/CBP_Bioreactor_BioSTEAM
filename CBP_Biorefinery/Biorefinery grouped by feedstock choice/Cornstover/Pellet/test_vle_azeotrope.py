#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_vle_azeotrope.py
=======================

ISOLATION TESTS -- do not assume, measure.

A stage-count sweep produced two-feed MESH columns reporting overhead
compositions ABOVE the ethanol/water azeotrope (y_top up to 1.0000) and
bottoms of exactly 0.000000 with 100.0% ethanol recovery at every single
stage count and operating point tested. That is suspicious, but it is NOT
proof of any particular cause. This script tests the candidate
explanations directly and separately, so the conclusion rests on
measurement rather than inference.

The tests, in order of what they isolate:

  TEST 1  Does the thermo package produce an ethanol/water azeotrope at
          all? Scans liquid composition and computes the equilibrium
          vapour composition via BubblePoint. If no azeotrope appears,
          the VLE model is the problem and nothing downstream matters.
          Also reports the azeotrope composition at the column's real
          pressure -- which is the correct value for max_y_top, replacing
          the conservative 0.95 guess currently in use.

  TEST 2  CONTROL. Can a minimal BinaryDistillation exceed the azeotrope
          on a clean two-component feed? It should not. If it does, the
          problem is not specific to MESH.

  TEST 3  THE KEY TEST. Can a minimal MESHDistillation exceed the
          azeotrope on the SAME clean feed, with no recycle, no second
          feed, no pressure profile, and no surrounding system? If yes,
          the fault is inside MESH itself. If no, then MESH is fine in
          isolation and something about THIS project's specific setup
          (feed pressures, extra components, two-feed staging) is
          responsible -- which is a completely different conclusion.

  TEST 4  Composition of the real feed streams. The sweep assumed a
          binary ethanol/water separation; if the real feeds carry other
          components, "ethanol mass fraction of the vapour" does not mean
          what the azeotrope argument assumes it means.

  TEST 5  Feed pressure consistency. The live sieve-recycle feed enters
          at 1.60 atm while the column runs at 3.10 atm. Feeding a stream
          BELOW column pressure is physically inconsistent and is a real
          candidate cause of strange stage behaviour, independent of any
          VLE issue.

Tests 1-3 are fast and need no biorefinery build. Tests 4-5 report the
already-observed live feed values for reference.

Usage
------
::

    python3 test_vle_azeotrope.py
"""

from __future__ import annotations

import sys
import os
from pathlib import Path

import numpy as np


def _find_ancestor_with_file(start, sentinel):
    cur = start.resolve()
    for _ in range(12):
        if (cur / sentinel).exists():
            return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


_HERE = Path(__file__).resolve().parent
_CBP = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
if _CBP:
    _CORNSTOVER = _HERE.parent
    _OLDCODE = _CBP / 'Old Code'
    _SHARED = _CBP / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation'
    for _p in reversed((str(_CORNSTOVER), str(_CBP), str(_HERE),
                        str(_SHARED), str(_OLDCODE))):
        if _p not in sys.path:
            sys.path.insert(0, _p)

import biosteam as bst
import thermosteam as tmo

P_COLUMN = 3.1 * 101325.0
P_ATM = 101325.0

SEP = "=" * 76


def _get_thermo_variants():
    """Return (label, thermo) pairs to test. Testing BOTH a plain
    ethanol/water thermo AND this project's actual chemicals package
    matters: if they disagree, that difference IS the finding."""
    variants = []

    # (a) Plain, default thermosteam ethanol/water.
    try:
        chems = tmo.Chemicals(['Ethanol', 'Water'])
        variants.append(('default thermosteam (Ethanol, Water)',
                         tmo.Thermo(chems), chems))
    except Exception as e:
        print(f"  could not build default thermo: {type(e).__name__}: {e}")

    # (b) This project's real chemicals package, if importable.
    try:
        from Cellulosic_Ethanol_BioSTEAM import chemicals_new
        proj_chems = getattr(chemicals_new, 'chems', None) or chemicals_new
        sub = tmo.Chemicals([proj_chems.Ethanol, proj_chems.Water])
        variants.append(("project chemicals_new (Ethanol, Water subset)",
                         tmo.Thermo(sub), sub))
    except Exception as e:
        print(f"  note: could not load project chemicals_new "
              f"({type(e).__name__}: {e}); testing default thermo only.")

    return variants


def test1_azeotrope(thermo, chems, label):
    """Scan liquid composition; compute equilibrium vapour composition.
    An azeotrope exists where y crosses x."""
    print(SEP)
    print(f"TEST 1 -- azeotrope check: {label}")
    print(SEP)

    from thermosteam.equilibrium import BubblePoint
    results = {}
    for P, pname in ((P_ATM, '1.00 atm'), (P_COLUMN, '3.10 atm')):
        try:
            bp = BubblePoint(chemicals=chems, thermo=thermo)
        except Exception as e:
            print(f"  {pname}: BubblePoint construction failed: "
                  f"{type(e).__name__}: {e}")
            continue

        xs = np.linspace(0.02, 0.98, 49)
        rows = []
        first_error = None
        for x in xs:
            z = np.array([x, 1.0 - x])
            try:
                # BubblePoint.__call__ returns a values OBJECT with .T/.y
                # attributes, NOT a (T, y) tuple. Unpacking it raised, and
                # a bare `except: continue` silently ate every failure --
                # which is why this test reported "no successful
                # evaluations" instead of the real error.
                r = bp(z=z, P=P)
                T = getattr(r, 'T', None)
                y = getattr(r, 'y', None)
                if T is None or y is None:
                    T, y = r  # fall back to tuple form if that is the API
                rows.append((x, float(y[0]), float(T)))
            except Exception as e:
                if first_error is None:
                    first_error = f"{type(e).__name__}: {e}"
                continue
        if not rows:
            print(f"  {pname}: no successful bubble-point evaluations.")
            if first_error:
                print(f"    first error was: {first_error}")
            continue

        # Azeotrope: sign change in (y - x).
        az_x = None
        for i in range(1, len(rows)):
            d0 = rows[i-1][1] - rows[i-1][0]
            d1 = rows[i][1] - rows[i][0]
            if d0 > 0 >= d1 or d0 >= 0 > d1:
                # linear interpolation to the crossing
                x0, x1 = rows[i-1][0], rows[i][0]
                az_x = x0 + (x1 - x0) * d0 / (d0 - d1) if (d0 - d1) != 0 else x1
                break

        print(f"\n  --- {pname} ---")
        print(f"  {'x(EtOH,mol)':>12} {'y(EtOH,mol)':>12} {'y-x':>9} {'T(C)':>8}")
        for x, y, T in rows[::6]:
            print(f"  {x:>12.4f} {y:>12.4f} {y-x:>9.4f} {T-273.15:>8.2f}")

        if az_x is None:
            print(f"\n  *** NO AZEOTROPE FOUND at {pname}. y > x across the "
                  f"whole range, i.e. this VLE behaves ideally for this "
                  f"pair. If that is what the column solver sees, then "
                  f"arbitrarily pure ethanol IS reachable in the model and "
                  f"the MESH results are self-consistent -- the fault would "
                  f"be in the property setup, not the column.")
            results[pname] = None
        else:
            # Convert azeotrope mole fraction to mass fraction.
            MW_E, MW_W = 46.068, 18.015
            az_mass = (az_x * MW_E) / (az_x * MW_E + (1 - az_x) * MW_W)
            print(f"\n  AZEOTROPE FOUND at {pname}: "
                  f"x = {az_x:.4f} mol frac = {az_mass:.4f} MASS frac EtOH")
            print(f"  -> a real column at this pressure cannot exceed "
                  f"{az_mass:.4f} mass fraction overhead.")
            results[pname] = az_mass

    return results


def _clean_feed(thermo, F_mass=100000.0, etoh_mass_frac=0.21):
    """A clean, unambiguous two-component feed at column pressure --
    same rough composition as the real stripper overhead, but with
    nothing else in it and no pressure inconsistency."""
    s = tmo.Stream('test_feed', thermo=thermo)
    s.imass['Ethanol'] = F_mass * etoh_mass_frac
    s.imass['Water'] = F_mass * (1 - etoh_mass_frac)
    s.P = P_COLUMN
    s.phase = 'l'
    s.vle(P=P_COLUMN, V=0.5)
    return s


def _massfrac(stream, chemical='Ethanol'):
    F = stream.F_mass
    return (stream.imass[chemical] / F) if F > 0 else 0.0


def test2_binary_control(thermo, az_mass):
    """CONTROL: BinaryDistillation on a clean feed. Should not exceed
    the azeotrope."""
    print(SEP)
    print("TEST 2 (CONTROL) -- BinaryDistillation on a clean binary feed")
    print(SEP)
    try:
        bst.settings.set_thermo(thermo)
        feed = _clean_feed(thermo)
        # NOTE: BinaryDistillation y_top/x_bot specs are MOLAR. An earlier
        # version of this test used y_top=0.90 MOLAR, which is ABOVE the
        # ethanol/water azeotrope (~0.894 mol) -- so its "cannot meet
        # specifications! stages > 100" failure was CORRECT behaviour and
        # is itself evidence the azeotrope IS modelled. Both cases are now
        # probed deliberately.
        for y_spec, expectation in ((0.80, 'below azeotrope -- should succeed'),
                                    (0.93, 'ABOVE azeotrope -- should REFUSE')):
            try:
                bst.settings.set_thermo(thermo)
                feed = _clean_feed(thermo)
                D = bst.units.BinaryDistillation(
                    f'test_BD_{y_spec}', ins=feed, outs=('d', 'b'),
                    LHK=('Ethanol', 'Water'),
                    y_top=y_spec, x_bot=0.0001, k=1.2, P=P_COLUMN,
                )
                D.simulate()
                y = _massfrac(D.outs[0])
                x = _massfrac(D.outs[1])
                note = ''
                if az_mass and y > az_mass + 1e-6:
                    note = f'  <-- EXCEEDS azeotrope {az_mass:.4f}!'
                print(f"  y_top spec={y_spec:.2f} mol ({expectation})")
                print(f"    -> SUCCEEDED: y_top={y:.6f} mass, x_bot={x:.6f} "
                      f"mass, ovhd={D.outs[0].F_mass:,.0f} kg/hr{note}")
                if y_spec > 0.894:
                    print(f"    *** It accepted a spec above the azeotrope. "
                          f"That would mean the azeotrope is NOT constraining "
                          f"BinaryDistillation either.")
            except Exception as e:
                print(f"  y_top spec={y_spec:.2f} mol ({expectation})")
                print(f"    -> REFUSED: {type(e).__name__}: {str(e)[:80]}")
                if y_spec < 0.894:
                    print(f"    *** Refused a spec BELOW the azeotrope -- "
                          f"unexpected; investigate before drawing "
                          f"conclusions from this control.")
                else:
                    print(f"    This is the CORRECT result: the azeotrope is "
                          f"being modelled and blocks the separation.")
        return
    except Exception as e:
        import traceback
        print(f"  FAILED: {type(e).__name__}: {e}")
        traceback.print_exc()


def test3_mesh_minimal(thermo, az_mass):
    """THE KEY TEST: minimal MESHDistillation, clean binary feed, single
    feed stage, no recycle, uniform pressure. If this exceeds the
    azeotrope, the fault is inside MESH itself."""
    print(SEP)
    print("TEST 3 (KEY) -- minimal MESHDistillation on the SAME clean feed")
    print(SEP)
    for N in (10, 24, 40):
        for reflux, boilup in ((2.0, 2.0), (4.0, 2.0)):
            try:
                bst.settings.set_thermo(thermo)
                feed = _clean_feed(thermo)
                col = bst.units.MESHDistillation(
                    f'test_MESH_{N}_{reflux}_{boilup}',
                    ins=[feed], outs=('vap', 'liq', ''),
                    N_stages=N,
                    feed_stages=[N // 2],
                    P=P_COLUMN,
                    reflux=reflux, boilup=boilup,
                    LHK=('Ethanol', 'Water'),
                )
                col.simulate()
                vap, liq = col.outs[0], col.outs[1]
                y, x = _massfrac(vap), _massfrac(liq)
                conv = getattr(col, 'converged', None)
                flag = ''
                if az_mass and y > az_mass + 1e-6:
                    flag = f'  <-- EXCEEDS AZEOTROPE ({az_mass:.4f})'
                print(f"  N={N:<3} reflux={reflux:<4} boilup={boilup:<4} "
                      f"y_top={y:.6f} x_bot={x:.6f} "
                      f"ovhd={vap.F_mass:>10,.0f} kg/hr conv={conv}{flag}")
            except Exception as e:
                print(f"  N={N:<3} reflux={reflux:<4} boilup={boilup:<4} "
                      f"FAILED: {type(e).__name__}: {str(e)[:70]}")
    print()
    print("  READ THIS CAREFULLY:")
    print("   - If NO row exceeds the azeotrope, MESH is fine in isolation.")
    print("     The earlier sweep's impossible results would then come from")
    print("     something specific to THIS project's setup (feed pressures,")
    print("     extra components, two-feed staging) -- NOT from MESH being")
    print("     fundamentally broken. That would invalidate the conclusion")
    print("     drawn from the sweep.")
    print("   - If rows DO exceed it, the fault is inside MESH, and the")
    print("     sweep's conclusion stands.")


def test4_real_feeds():
    print(SEP)
    print("TEST 4 -- what is actually IN the real feed streams?")
    print(SEP)
    print("  From the live sweep run (recorded, not re-derived here):")
    print("    wet vapor  : 103,140.5 kg/hr, EtOH 21.01 wt%, "
          "T=133.0 C, P=3.20 atm, phase=g")
    print("    sieve recyc:   6,462.7 kg/hr, EtOH 65.36 wt%, "
          "T=115.0 C, P=1.60 atm, phase=g")
    print()
    print("  The azeotrope argument assumes a BINARY ethanol/water system.")
    print("  If these streams carry meaningful amounts of anything else,")
    print("  'ethanol mass fraction of the vapour' is not the quantity the")
    print("  binary azeotrope constrains, and comparing it to a binary")
    print("  azeotrope value would be an error on my part.")
    print()
    print("  TO CHECK THIS PROPERLY, run in a session that has the live")
    print("  system built (e.g. inside stage_count_sweep.py after the")
    print("  feeds are pulled):")
    print("      for s in (vapor_feed_real, recycle_feed_real):")
    print("          print(s.ID); s.show(composition=True, flow='kg/hr')")


def test5_feed_pressure():
    print(SEP)
    print("TEST 5 -- feed pressure consistency")
    print(SEP)
    print("  Column operates at 3.10 atm (top), rising down the column.")
    print("    wet vapor feed  : 3.20 atm  -- at/above column pressure, OK")
    print("    sieve recycle   : 1.60 atm  -- BELOW column pressure")
    print()
    print("  Feeding a stream at 1.60 atm into a stage held at >= 3.10 atm")
    print("  is physically inconsistent: that stream cannot enter without")
    print("  being compressed or pumped first. How a solver handles such a")
    print("  feed is undefined behaviour, and it is a REAL alternative")
    print("  explanation for strange stage profiles -- independent of any")
    print("  VLE question. The single-feed BinaryDistillation path pools")
    print("  both streams in a Mixer first, which may mask this.")
    print()
    print("  This is worth resolving regardless of the VLE outcome.")


def main():
    print(SEP)
    print("VLE / AZEOTROPE ISOLATION TESTS")
    print(SEP)
    print("  Purpose: test the claim that the two-feed MESH column is")
    print("  producing thermodynamically impossible separations, rather")
    print("  than assuming it from indirect evidence.")
    print()

    variants = _get_thermo_variants()
    if not variants:
        print("  ABORT: no usable thermo package could be constructed.")
        return

    az_by_variant = {}
    for label, thermo, chems in variants:
        res = test1_azeotrope(thermo, chems, label)
        az_by_variant[label] = res.get('3.10 atm')
        print()

    # Run the column tests against the FIRST usable variant.
    label, thermo, chems = variants[0]
    az_mass = az_by_variant.get(label)
    print(f"  (column tests below use: {label}; "
          f"azeotrope at 3.10 atm = "
          f"{az_mass if az_mass is None else format(az_mass, '.4f')} mass frac)")
    print()

    test2_binary_control(thermo, az_mass)
    print()
    test3_mesh_minimal(thermo, az_mass)
    print()
    test4_real_feeds()
    print()
    test5_feed_pressure()

    print()
    print(SEP)
    print("SUMMARY OF WHAT THESE TESTS CAN AND CANNOT SETTLE")
    print(SEP)
    print("  Settled by TEST 1: whether the VLE model has an azeotrope at")
    print("  all, and what its real value is at 3.1 atm (the correct")
    print("  max_y_top, replacing the conservative 0.95 placeholder).")
    print()
    print("  Settled by TEST 3: whether MESH alone can cross it. This is")
    print("  the test that either supports or refutes the earlier claim.")
    print()
    print("  NOT settled here: tests 4 and 5 raise two alternative")
    print("  explanations -- non-binary feed composition, and a feed")
    print("  entering below column pressure -- that were NOT accounted for")
    print("  when the azeotrope conclusion was drawn. Either could produce")
    print("  the same symptoms. They need checking against the live system")
    print("  before any conclusion is reported.")


if __name__ == '__main__':
    main()
