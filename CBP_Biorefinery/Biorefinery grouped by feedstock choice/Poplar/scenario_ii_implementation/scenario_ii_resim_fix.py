#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scenario_ii_resim_fix.py
=========================
Task area: TaskB -- Wire Scenario II into the GSA/Monte Carlo sweep, for the
Scenario II GSA integration and hardening dispatch (poplar pellet-formation
CBP biorefinery, Kubis et al. 2023).

Generalizes ``pellet_scenario_resim_fix.resimulate_pellet_system`` (imported,
never edited -- see that module's own docstring for the original stale-
``_connections``-cache ``IndexError`` root cause) for the case Task 4's Tier
A biogas-split/turbine splice actually hits: NEW units being added to the
live system, not just an existing unit's ``ins``/``outs`` being rewired.

Bug found and fixed here (independently discovered while investigating
TaskB, verified live -- see conversation record)
-------------------------------------------------------------------------
``pellet_scenario_resim_fix.rebuild_system_connections`` calls::

    bst.System.from_units(sys_obj.ID + '_resim', units=sys_obj.units)

using ``sys_obj.units`` -- the units that were part of the system's ``_path``
*before* the splice being fixed. ``bst.System.from_units`` (verified by
reading ``biosteam._network.Network.from_units`` source directly) filters
its network trace to *only* the units passed in::

    unit_set = set(units)
    ...
    units = [u for u in units if u in unit_set]

so any brand-new unit created by a splice step (e.g. Task 4's
``BiogasSplit`` splitter + the gas-turbine train's compressors/combustor/
turbine, built by
``scenario_ii_integration_driver._apply_tier_a_task4_biogas_split_turbine``)
is silently EXCLUDED from the rebuilt system, even though a stream from that
new unit (``splitter.outs[0]``) is now wired into an existing unit's inlet
(``FE.BT.ins[1]``).

Verified live consequence (this is the actual bug, not a theoretical one):
after ``scenario_ii_integration_driver.apply_tier_a_live_splices()`` reports
``resimulate_ok: True``, the newly-spliced ``BiogasSplit``/turbine-train
units are NOT in ``pellet_result['sys'].units`` (confirmed:
``'BiogasSplit' in [u.ID for u in pellet_result['sys'].units]`` -> ``False``,
before and after the "successful" resimulate) and NOT in
``pellet_result['tea'].units`` either (``TEA.units`` is a property that
reads ``self.system.cost_units`` live -- confirmed by reading
``biosteam.TEA.units.fget`` source). Concretely this means:

  1. The turbine train's own installed cost never enters TCI/AOC via the
     TEA object -- Kubis's Scenario II gas-turbine CAPEX line item is
     silently dropped from the cost basis even though the unit objects
     exist in memory and the driver's own report claims success.
  2. Perturbing an upstream flow (e.g. feedstock throughput, exactly what
     a GSA coupled parameter does every sample) and re-simulating does
     NOT change the splitter's/turbine's outlet flows at all -- verified
     live: a 20% feedstock increase left ``splitter.outs[0].F_mass``
     bit-for-bit identical after a "successful" resimulate, because the
     rebuilt system's network trace never visits units outside the old
     unit list, so they are never called during ``.simulate()``.

This means Tier A's biogas-split/turbine splice, as delivered, is only
"live" for a single one-shot construction pass -- any GSA/Monte-Carlo
sample that requires a second simulate() call (which is every coupled
parameter, every sample) silently freezes those units at their
construction-time state while still reporting ``resimulate_ok: True``.
That is exactly the kind of "looks converged but isn't actually
re-simulating" failure mode this whole dispatch is trying to root out.

Fix (verified live: see this module's own ``if __name__ == '__main__'``
smoke test)
-------------------------------------------------------------------------
``resimulate_pellet_system_with_added_units(pellet_result, added_units)``
rebuilds the system from ``sys_obj.units | set(added_units)`` (the union,
not just the old list), so the new units' outlets are genuinely re-derived
on every subsequent ``.simulate()`` call. It ALSO reassigns
``pellet_result['tea'].system`` to the rebuilt system object -- necessary
because ``TEA.units``/``TEA.installed_equipment_cost``/``TEA.TCI`` all read
``self.system`` live, and ``System.from_units`` always returns a NEW system
object (never mutates ``sys_obj`` in place), so leaving ``tea.system``
pointed at the stale pre-rebuild object would keep silently excluding the
new units' CAPEX from every downstream ``tea.solve_price()`` call in a GSA
sweep, exactly as it does today.

Depends on / extends (imports only, never edits)
-------------------------------------------------
- ``pellet_scenario_resim_fix.py`` (``resimulate_pellet_system``, used
  as-is for the no-new-units case -- kept as the single source of truth
  for the original stale-cache fix).
- ``biosteam`` (``bst.System.from_units``).
"""

import sys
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
_POPLAR_DIR = _HERE.parent
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ') / 'ATJ'

for _p in (str(_POPLAR_DIR), str(_CBP_BIOREFINERY), str(_ATJ_ROOT), str(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import biosteam as bst  # noqa: E402
from pellet_scenario_resim_fix import resimulate_pellet_system  # noqa: E402

__all__ = [
    'resimulate_pellet_system_with_added_units',
    'resimulate_pellet_system',  # re-exported for caller convenience
]


def resimulate_pellet_system_with_added_units(
    pellet_result, added_units=None, update_configuration=False,
):
    """
    Re-simulate ``pellet_result['sys']`` after a splice step that may have
    added brand-new units (not just rewired an existing unit's ins/outs
    lengths -- for that narrower case, plain ``resimulate_pellet_system``
    already suffices and is used here when ``added_units`` is empty).

    Parameters
    ----------
    pellet_result : dict
        Must contain keys ``'sys'`` and (optionally) ``'tea'``.
    added_units : iterable of bst.Unit or None
        Any units created by a splice step that are not yet part of
        ``pellet_result['sys'].units`` (e.g. a newly-built splitter or
        gas-turbine train). If None or empty, this is equivalent to
        ``resimulate_pellet_system`` (delegated directly).
    update_configuration : bool
        Forwarded to the rebuilt system's ``.simulate()`` call.

    Returns
    -------
    The rebuilt system's ``simulate()`` return value.

    Side effects
    -------------
    ``pellet_result['sys']`` is replaced with the rebuilt system object.
    ``pellet_result['tea'].system`` (if a 'tea' key is present) is ALSO
    reassigned to the same rebuilt object, so ``tea.solve_price()``/
    ``tea.TCI``/``tea.installed_equipment_cost`` all read costs that
    include the added units -- see module docstring for why this second
    reassignment is necessary and was NOT part of the original
    ``resimulate_pellet_system`` fix (which never needed it, since it never
    changes the live unit *set*, only reconnects existing units).
    """
    added_units = list(added_units) if added_units else []
    if not added_units:
        return resimulate_pellet_system(
            pellet_result, update_configuration=update_configuration,
        )

    sys_obj = pellet_result['sys']
    existing = set(sys_obj.units)
    all_units = list(sys_obj.units) + [u for u in added_units if u not in existing]

    # bst.System.from_units() does NOT carry over operating_hours from the
    # units/old system -- it is a plain attribute (verified: TEA.system's
    # operating_hours setter just forwards to `self.system.operating_hours`,
    # and a freshly-built System leaves it unset/None). Capture it from the
    # pre-rebuild system BEFORE constructing fixed_sys, and restore it
    # immediately after, so that reassigning tea.system to fixed_sys (below)
    # does not silently break tea.solve_price()/_price2cost() (which reads
    # system.operating_hours and raises
    # `TypeError: unsupported operand type(s) for *: 'float' and 'NoneType'`
    # if it is None -- verified live while building this fix).
    #
    # Prefer tea.system.operating_hours (if a 'tea' key is present) over
    # sys_obj.operating_hours: verified live that sys_obj can ALREADY be
    # None here even before this function's own rebuild -- e.g. when a
    # PRIOR plain ``resimulate_pellet_system`` call (which does not preserve
    # operating_hours either, and also never reassigns ``tea.system``) has
    # already replaced ``pellet_result['sys']`` with an operating_hours-None
    # object while ``tea.system`` still points at the original, correctly-
    # configured System. ``tea.system`` is the authoritative source of the
    # design basis in that case.
    tea = pellet_result.get('tea')
    if tea is not None and getattr(tea.system, 'operating_hours', None) is not None:
        _operating_hours = tea.system.operating_hours
    else:
        _operating_hours = sys_obj.operating_hours

    fixed_sys = bst.System.from_units(sys_obj.ID + '_resim', units=all_units)
    if _operating_hours is not None:
        fixed_sys.operating_hours = _operating_hours
    outputs = fixed_sys.simulate(update_configuration=update_configuration)

    pellet_result['sys'] = fixed_sys
    if tea is not None:
        tea.system = fixed_sys
        # ``TEA.system`` is a plain instance attribute (verified: no
        # property/setter defined on biosteam.TEA), so reassigning it does
        # NOT reciprocally set the new system's own back-reference. The
        # ONLY back-reference biosteam maintains is ``System._TEA`` (set by
        # ``TEA.__init__``: ``system._TEA = self``), read by the public
        # ``System.TEA`` property. Downstream code that reads
        # ``some_system.TEA`` (e.g. biosteam's own
        # ``add_basic_TEA_params``, used by
        # ``Model.load_default_parameters`` -- verified live: omitting this
        # line raises ``AttributeError: 'NoneType' object has no attribute
        # 'income_tax'`` because ``fixed_sys.TEA`` reads back as None
        # without it) needs this set explicitly.
        fixed_sys._TEA = tea

    return outputs


if __name__ == '__main__':
    print("=" * 70)
    print("Smoke test: reproduce the added-units bug, then verify the fix")
    print("=" * 70)

    import scenario_ii_integration_driver as drv

    baseline_result = drv.build_integrated_biorefinery()
    pellet_result = drv.apply_pellet_scenario(
        baseline_result, pellet_price=drv.PELLET_PRICE_2024,
    )
    resimulate_pellet_system(pellet_result)

    FE = pellet_result['F']
    report = {}
    drv._apply_tier_a_task5_capex_fix(FE, report)
    drv._apply_tier_a_task1_elevated_steam(FE, report)
    splitter, turbine_train = drv._apply_tier_a_task4_biogas_split_turbine(FE, report)

    print("\n--- Reproducing the bug: plain resimulate_pellet_system() drops "
          "the new units (dry-run copy, not applied to pellet_result) ---")
    import copy as _copy
    _sys_snapshot_id = pellet_result['sys'].ID
    _dryrun_sys = bst.System.from_units(
        _sys_snapshot_id + '_dryrun', units=pellet_result['sys'].units,
    )
    print(f"  'BiogasSplit' in a from_units() rebuild using the OLD units "
          f"list only: {'BiogasSplit' in [u.ID for u in _dryrun_sys.units]} "
          f"(expected False -- reproduces the bug; this rebuild is NOT "
          f"assigned back to pellet_result, so it does not disturb the "
          f"live system state used by the fix test below)")

    print("\n--- Applying the fix ---")
    added = [splitter] + [
        u for u in turbine_train.values() if hasattr(u, 'ID')
    ] if isinstance(turbine_train, dict) else [splitter]
    resimulate_pellet_system_with_added_units(pellet_result, added)
    sys_fixed = pellet_result['sys']
    print(f"  'BiogasSplit' in sys.units: "
          f"{'BiogasSplit' in [u.ID for u in sys_fixed.units]} (expected True)")
    print(f"  tea.system is sys_fixed: {pellet_result['tea'].system is sys_fixed} "
          f"(expected True)")

    before_flow2 = splitter.outs[0].F_mass
    FE.stream.poplar.F_mass *= 1.05
    resimulate_pellet_system_with_added_units(pellet_result, added)
    after_flow2 = splitter.outs[0].F_mass
    print(f"  splitter.outs[0].F_mass before/after a 5% feedstock "
          f"bump: {before_flow2:.1f} -> {after_flow2:.1f} "
          f"(expected DIFFERENT -- fixed, genuinely re-simulated)")
