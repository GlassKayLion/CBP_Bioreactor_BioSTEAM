#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fix_molsieve_pressure.py
==========================

Raises the molecular sieve (U401) to the distillation train's operating
pressure, so its recycle reject leaves at column pressure instead of
1.60 atm.

WHY -- this is faithful to Kubis, not a workaround
----------------------------------------------------
Kubis et al. 2023 state it directly (p. 4):

    "Increasing the operating pressure of the distillation train (both
     the beer and rectification columns) from 1 to 3.2 atm..."

    "Across both columns, the stages for the wet ethanol vapor and
     molecular sieve recycle loop were set to stages 16 and 10,
     respectively."

The molecular sieve recycle loop is PART of that distillation train.
In Kubis's design the sieve operates within the elevated-pressure train,
so its reject returns to stage 10 already at column pressure. There is no
compressor on the recycle in their flowsheet because none is needed.

In this model the train pressure was raised to 3.1-3.2 atm but U401 was
left at its original near-atmospheric condition. Its reject therefore
leaves at 1.60 atm and is injected at stage 10 of a >3.1 atm column -- a
1.5+ atm deficit. A stream cannot enter a vessel held above its own
pressure, which is what made the two-feed column behave inexplicably.
The single-feed adapter pooled both streams through a Mixer first, which
masked the inconsistency rather than fixing it.

WHY NOT A COMPRESSOR
---------------------
Adding a compressor to the recycle was considered and rejected: it would
model equipment Kubis's design does not contain, add real capital and
power cost, and deliver the recycle superheated (~159-180 C into a stage
running 110-135 C), disturbing the feed-stage energy balance. Raising
the sieve pressure fixes the root cause instead of compensating for it
downstream. RectificationColumn still accepts compress_recycle_feed=True
as a documented, disabled alternative.

USAGE
------
Inspect only (makes no changes)::

    python3 fix_molsieve_pressure.py

From the Tier A driver or splice, after the system is built::

    from fix_molsieve_pressure import apply_molsieve_pressure_fix
    apply_molsieve_pressure_fix(FE, P_target=3.2 * 101325.0)

Call it BEFORE the Tier B splice builds the rectification column, so the
column sees a recycle already at pressure.
"""

from __future__ import annotations

import sys
import os
import importlib.util
from pathlib import Path


P_TRAIN_DEFAULT = 3.2 * 101325.0   # Kubis's stated distillation train pressure


def inspect_molsieve(FE, unit_id='U401', verbose=True):
    """Report what U401 actually is and where its pressure comes from.

    Written because U401 is constructed inside the NREL template package,
    not in this project's own files -- so its interface should be
    measured rather than assumed before anything is changed.
    """
    u = getattr(FE.unit, unit_id, None)
    if u is None:
        if verbose:
            print(f"  {unit_id} not found in the flowsheet.")
        return None

    info = {'unit': u, 'class': type(u).__name__, 'P_attr': None,
            'ins': [], 'outs': []}
    if verbose:
        print(f"  {unit_id}: {type(u).__module__}.{type(u).__name__}")

    # Does the unit carry its own pressure specification?
    for attr in ('P', 'pressure', 'P_out'):
        if hasattr(u, attr):
            val = getattr(u, attr)
            if isinstance(val, (int, float)):
                info['P_attr'] = (attr, val)
                if verbose:
                    print(f"    unit.{attr} = {val:,.1f} Pa "
                          f"= {val/101325:.3f} atm")
                break
    if verbose and info['P_attr'] is None:
        print(f"    no scalar pressure attribute found -- this unit most "
              f"likely passes inlet pressure through to its outlets.")

    for label, streams in (('ins', u.ins), ('outs', u.outs)):
        for i, s in enumerate(streams):
            if s is None:
                continue
            rec = {'i': i, 'ID': s.ID, 'P': s.P, 'T': s.T,
                   'F_mass': s.F_mass, 'phase': s.phase}
            info[label].append(rec)
            if verbose:
                print(f"    {label}[{i}]: {s.ID:<22} "
                      f"{s.F_mass:>11,.1f} kg/hr  "
                      f"P={s.P/101325:>6.3f} atm  "
                      f"T={s.T-273.15:>6.1f} C  phase={s.phase}")
    return info


def apply_molsieve_pressure_fix(FE, P_target=P_TRAIN_DEFAULT,
                                unit_id='U401', verbose=True,
                                also_fix_upstream=True):
    """Set the molecular sieve and its streams to the train pressure.

    Returns a dict describing what was changed, so the caller can log or
    assert on it rather than trusting that it worked.

    Parameters
    ----------
    P_target : float
        Pa. Default 3.2 atm -- Kubis's stated distillation train pressure.
    also_fix_upstream : bool
        Also raise U401's INLET pressure if it is below target. The inlet
        comes from H402 (the superheater) fed by the rectification
        overhead; if the train really is at 3.2 atm this should already be
        at pressure, and a mismatch here means the inconsistency starts
        further upstream than U401 -- which is worth surfacing rather
        than silently patching only the outlet.
    """
    u = getattr(FE.unit, unit_id, None)
    if u is None:
        raise AttributeError(f"{unit_id} not found in the flowsheet.")

    changes = {'unit_attr': None, 'ins': [], 'outs': [], 'warnings': []}

    if verbose:
        print(f"\n  [molsieve fix] raising {unit_id} to "
              f"{P_target/101325:.3f} atm (Kubis distillation train "
              f"pressure)")

    # 1. The unit's own pressure specification, if it has one.
    for attr in ('P', 'pressure', 'P_out'):
        if hasattr(u, attr) and isinstance(getattr(u, attr), (int, float)):
            old = getattr(u, attr)
            if old < P_target:
                try:
                    setattr(u, attr, P_target)
                    changes['unit_attr'] = (attr, old, P_target)
                    if verbose:
                        print(f"    {unit_id}.{attr}: "
                              f"{old/101325:.3f} -> {P_target/101325:.3f} atm")
                except Exception as e:
                    changes['warnings'].append(
                        f"could not set {unit_id}.{attr}: "
                        f"{type(e).__name__}: {e}")
            break

    # 2. Inlets. If these are below target the problem starts upstream of
    #    the sieve, which is a different (and more important) finding.
    if also_fix_upstream:
        for i, s in enumerate(u.ins):
            if s is None:
                continue
            if s.P < P_target:
                old = s.P
                changes['warnings'].append(
                    f"{unit_id}.ins[{i}] ({s.ID}) was BELOW target at "
                    f"{old/101325:.3f} atm -- the pressure inconsistency "
                    f"starts UPSTREAM of the sieve, not at it.")
                s.P = P_target
                changes['ins'].append((i, s.ID, old, P_target))
                if verbose:
                    print(f"    {unit_id}.ins[{i}] {s.ID}: "
                          f"{old/101325:.3f} -> {P_target/101325:.3f} atm "
                          f"*** was below target -- see warning")

    # 3. Outlets -- including the reject stream that feeds stage 10.
    for i, s in enumerate(u.outs):
        if s is None:
            continue
        if s.P < P_target:
            old = s.P
            s.P = P_target
            changes['outs'].append((i, s.ID, old, P_target))
            if verbose:
                print(f"    {unit_id}.outs[{i}] {s.ID}: "
                      f"{old/101325:.3f} -> {P_target/101325:.3f} atm")

    if verbose:
        if changes['warnings']:
            print(f"\n    WARNINGS:")
            for w in changes['warnings']:
                print(f"      - {w}")
        if not (changes['unit_attr'] or changes['ins'] or changes['outs']):
            print(f"    nothing to change -- {unit_id} and its streams were "
                  f"already at or above {P_target/101325:.3f} atm.")
        else:
            print(f"\n    NOTE: setting stream P directly changes the "
                  f"declared state. Whether it STICKS depends on whether "
                  f"{unit_id} recomputes its outlets on the next simulate() "
                  f"-- verify by re-reading the reject stream's pressure "
                  f"AFTER the system resimulates, not just after this call.")

    return changes


# ----------------------------------------------------------------------
# Standalone inspection mode
# ----------------------------------------------------------------------

def _anc(start, sentinel):
    cur = start.resolve()
    for _ in range(12):
        if (cur / sentinel).exists():
            return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    raise FileNotFoundError(sentinel)


def _bootstrap():
    here = Path(__file__).resolve().parent
    cbp = _anc(here, 'cbp_reactor.py')
    paths = (here.parent, cbp, _anc(cbp.parent, 'ATJ') / 'ATJ', here,
             cbp / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation',
             cbp / 'Old Code')
    for p in reversed([str(x) for x in paths]):
        if p not in sys.path:
            sys.path.insert(0, p)
    return here


def _load(fn, tag, here):
    p = os.path.join(here, fn)
    if not os.path.isfile(p):
        for e in sys.path:
            c = os.path.join(e, fn)
            if os.path.isfile(c):
                p = c
                break
    spec = importlib.util.spec_from_file_location(f'fmp__{tag}', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main():
    here = _bootstrap()
    print("=" * 74)
    print("MOLECULAR SIEVE PRESSURE -- INSPECTION")
    print("=" * 74)
    print("  Kubis p.4: the distillation train (beer + rectification) runs")
    print("  at 3.2 atm, and the molecular sieve recycle loop is part of")
    print("  that train. Its reject should therefore already be at column")
    print("  pressure when it returns to stage 10.")
    print()
    print("  Building the system...\n")

    _pellet = _load('pellet_scenario_poplar.py', 'p', here)
    _driver = _load('scenario_ii_integration_driver_cornstover.py', 'd', here)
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

    print("=" * 74)
    print("BEFORE")
    print("=" * 74)
    info = inspect_molsieve(FE, verbose=True)

    print()
    print("=" * 74)
    print("APPLYING FIX")
    print("=" * 74)
    apply_molsieve_pressure_fix(FE, P_target=P_TRAIN_DEFAULT, verbose=True)

    print()
    print("=" * 74)
    print("AFTER (pre-resimulation)")
    print("=" * 74)
    inspect_molsieve(FE, verbose=True)

    print()
    print("=" * 74)
    print("NEXT")
    print("=" * 74)
    print("  Call apply_molsieve_pressure_fix(FE) from the Tier A driver")
    print("  (or the splice) BEFORE the Tier B two-feed column is built, so")
    print("  the column receives a recycle already at pressure. Then run")
    print("  the two-feed path with compress_recycle_feed=False and check")
    print("  whether the impossible results and the azeotrope-guard")
    print("  rejections disappear.")


if __name__ == '__main__':
    main()
