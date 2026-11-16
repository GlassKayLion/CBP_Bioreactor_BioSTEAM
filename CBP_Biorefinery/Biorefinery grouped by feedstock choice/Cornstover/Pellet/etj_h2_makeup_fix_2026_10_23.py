# -*- coding: utf-8 -*-
"""
etj_h2_makeup_fix_2026_10_23.py
===============================
Keep the ETJ fresh-hydrogen make-up inside the hydrogen recycle loop after the
Tier B rebuild (Kay Glass, approved 2026-10-23). Applied by
saf_config_a_2024_solids_bt_full_wwt.py and saf_config_b_2024_kubis_wwt_pellet.py
right after the Tier B live splice.

The defect
----------
The ETJ module sets the fresh H2 with a specification on the H2 storage tank
T102 (ATJ/atj_saf/atj_bst/etj_no_facilities.py:147-151, ``h2_flow``):

    fresh H2 = 3 x (butene + hexene + decene + octadecene out of R202) - h2_recycle

Hafi's own system lists T102 inside the explicit recycle path
(etj_no_facilities.py:228-233), so the specification is re-evaluated on every
pass of the loop and the loop converges to the design ratio (total H2 to R203 =
3 x olefins; recycle / fresh = 1.7 / 1.3 = 1.31 at 85 % PSA recovery, the
comment at etj_no_facilities.py:145-146).

The Tier B splice rebuilds the whole plant with ``bst.System.from_units``
(tier_b_live_splice_cornstover.py:406). That function infers recycle loops from
stream connections only. T102's only inlet is the fresh feed (Hydrogen_In), and
its specification's dependence on h2_recycle is not a stream connection, so
T102 is placed upstream of the subsystem that holds the H2 loop
(M203 -> H204 -> R203 -> H205 -> T202 -> S203 -> h2_recycle). For the real plant
this placement is inferred from the numbers below and reproduced on toys; the
helper prints the actual loop subsystem and T102's membership when it runs. The
specification then runs once per simulate(), with the recycle value from BEFORE
that simulation, and the loop converges around that frozen fresh flow. The result
depends on the starting recycle:

  diag_saf_restart_2026_10_23.py, saf_A, no UA parameters (2026-10-23):
    re-simulated from the build state:   fresh 333 kg/h, recycle 437 (ratio 1.31), MSSP 6.514
    re-simulated from empty recycles:    fresh 771 kg/h, recycle 2,910,            MSSP 8.975
    simulate() again from that state:    R203 'conversion of Hydrogen is over 100%'
  Toy reproduction with real BioSTEAM 2.44.3 System.from_units (writer's scratch
  test t_spec_outside_loop.py): path [U, T, SYS1(M, R, S), D]; from empty
  recycles fresh = 3 x olefins and the recycle inflates to 0.85 (fresh - consumed) / 0.15;
  the next simulate raises the same InfeasibleRegion.

The fix
-------
Add one specification to the mixer that receives T102's outlet (the ETJ M203,
found by connection, not by ID): it calls T102.run() -- which re-evaluates T102's
own h2_flow specification with the CURRENT recycle -- and then the mixer's own
mass balance runs (run=True). The mixer is inside the H2 loop, so the make-up is
recomputed on every pass, exactly as in Hafi's explicit path. Nothing in the
ETJ module, no parameter and no price changes. On the toy, the explicit path,
from_units with the fix, and every starting state give the design point.

The fix takes effect on the next simulate(); the drivers solve their MSSP from
the Tier B state without re-simulating, so their reported numbers are unchanged.

Checks (fail loud): Hydrogen_In has a sink (the H2 storage tank); that unit carries a
specification named 'h2_flow'; its outlet's sink is a bst.Mixer whose inlets
include the stream h2_recycle; the mixer has no other specification (adding one
with run=True sets run_after_specifications for the whole unit). Idempotent.
"""
from __future__ import annotations

import biosteam as bst

__all__ = ('apply_etj_h2_makeup_fix', 'etj_h2_makeup_fix_applied')


def _locate(F):
    h2_in = F.stream.Hydrogen_In
    storage = h2_in.sink
    if storage is None:
        raise RuntimeError('Hydrogen_In has no sink; cannot locate the ETJ H2 storage tank')
    names = [getattr(ps.f, '__name__', None) for ps in storage.specifications]
    if 'h2_flow' not in names:
        raise RuntimeError(f'{storage!r} (sink of Hydrogen_In) has no h2_flow specification '
                           f'(specifications: {names}); the ETJ module is not the one this fix '
                           'was written for (etj_no_facilities.py:147-151)')
    mixer = storage.outs[0].sink
    if not isinstance(mixer, bst.Mixer):
        raise RuntimeError(f'the sink of {storage!r} is {mixer!r}, not a bst.Mixer')
    h2_recycle = F.stream.h2_recycle
    if not any(s is h2_recycle for s in mixer.ins):
        raise RuntimeError(f'{mixer!r} does not take h2_recycle as an inlet; not the H2 loop mixer')
    return storage, mixer


def _has_fix(storage, mixer):
    return any(ps.f == storage.run for ps in mixer.specifications)


def etj_h2_makeup_fix_applied(F) -> bool:
    """True if the H2 loop mixer re-runs the H2 storage tank inside the loop."""
    storage, mixer = _locate(F)
    return _has_fix(storage, mixer)


def _loop_with(system, unit):
    """Innermost subsystem of `system` whose units include `unit` (None if only the top)."""
    for sub in system.subsystems:
        if unit in sub.units:
            return _loop_with(sub, unit) or sub
    return None


def apply_etj_h2_makeup_fix(F, system=None):
    """Install the fix on flowsheet F (idempotent). If `system` (the TEA's system)
    is given, print whether the H2 storage tank sits inside the H2 mixer's loop."""
    storage, mixer = _locate(F)
    if _has_fix(storage, mixer):
        print(f'  [H2 make-up fix] already applied ({mixer.ID} re-runs {storage.ID})')
        return
    if mixer.specifications:
        raise RuntimeError(f'{mixer!r} already has specifications '
                           f'{[getattr(ps.f, "__name__", ps.f) for ps in mixer.specifications]}; '
                           'adding one with run=True would change how they run')
    if system is not None:
        loop = _loop_with(system, mixer)
        inside = loop is not None and storage in loop.units
        print(f'  [H2 make-up fix] H2 loop subsystem: {getattr(loop, "ID", None)}; '
              f'{storage.ID} inside it: {inside}')
    mixer.add_specification(storage.run, run=True)
    print(f'  [H2 make-up fix] {mixer.ID} now re-runs {storage.ID} (h2_flow) before mixing, '
          'so the fresh-H2 make-up is recomputed on every pass of the H2 recycle loop')
