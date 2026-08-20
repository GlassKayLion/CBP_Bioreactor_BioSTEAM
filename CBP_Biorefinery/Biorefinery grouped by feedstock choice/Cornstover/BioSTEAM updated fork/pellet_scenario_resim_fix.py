"""
pellet_scenario_resim_fix.py
=============================
Fix for the "consistency re-sim" IndexError in
``cbp_etj_biorefinery_poplar_pellet_4_2.py``'s ``run_pellet_scenario()``
(see its "2b. Consistency re-simulation (BUGFIX)" comment block, currently
around line 778-813).

Depends on / extends (imports only, never edits):
  - cbp_etj_biorefinery_poplar_pellet_4_2.py (apply_pellet_scenario's
    ``pellet_result['sys']``/``pellet_result['F']``)
  - biosteam (bst.System.from_units)

Root cause (independently diagnosed and reproduced, see conversation record)
-----------------------------------------------------------------------------
``apply_pellet_scenario()`` diverts the S401 lignin press cake away from the
boiler's ``slurry_mixer`` (a ``bst.Mixer`` auto-populated by biosteam's own,
unmodified ``create_boiler_turbogenerator_system``'s ``autopopulate_combustibles``
BT specification, which calls ``slurry_mixer.ins.extend(...)`` at
simulation-time based on which combustible streams are currently "free" in
the system). Before diversion, that autopopulate step found 2 free
combustible-slurry streams and gave ``slurry_mixer`` 2 inlets; after
diversion, only 1 remains. The System object's cached ``_connections`` list
(computed once, at an earlier ``simulate()`` call, before the diversion)
still contains an entry recorded as ``sink=slurry_mixer, sink_index=1`` from
when the mixer had 2 inlets. Any later ``System.simulate()`` call replays
that stale cache via ``_load_configuration()`` -> ``reconnect()`` ->
``sink.ins[1] = stream``, which raises
``IndexError: list index out of range`` because ``slurry_mixer.ins`` now has
only 1 element.

This is NOT introduced by anything Scenario-II-specific -- it reproduces on
a bare, unmodified ``apply_pellet_scenario()`` result with a second
``simulate()`` call and no other changes. It silently fires today inside
``run_pellet_scenario()``'s "consistency re-sim" step (wrapped in a bare
``try/except Exception as e: print(f"WARNING: consistency re-sim failed
{e}")``), meaning that step's entire stated purpose -- forcing one full
re-simulation so the boiler's ``_design`` reflects the post-diversion state
before any ``solve_price()`` call -- currently never happens. Per that
function's own comment, the effect is a silently-stale, "artificially low"
MSSP for every consumer of the non-GSA code path (Step 3's ``solve_price``,
the breakeven sweep, and the Step-3 2024-price comparison).

The existing GSA branch of the same function (further down in
``run_pellet_scenario``, guarded by ``if run_gsa:``) already works around an
equivalent instance of this same root cause by manually rebuilding
``integrated_sys_pellet._connections`` in place from the units' live
``ins``/``outs`` state, right before constructing GSA models. This module
generalizes that same idea into a reusable, independently-verified helper,
using ``bst.System.from_units()`` (a documented, public biosteam
constructor) instead of hand-rolling a replacement ``_connections`` list,
so it can be dropped in at the "consistency re-sim" call site too (and
anywhere else in the pellet pathway a full re-simulation is needed after a
divert/rewire step that changes some unit's ``ins``/``outs`` length).

Usage (drop-in replacement for the failing call site)
------------------------------------------------------
Current code (cbp_etj_biorefinery_poplar_pellet_4_2.py, ~line 806-813)::

    try:
        integrated_sys_pellet.simulate(update_configuration=False)
        ...
    except Exception as e:
        print(f"  WARNING: consistency re-sim failed — {e}")

Suggested one-line replacement at that call site (not applied here -- this
module only provides and verifies the fix; the call-site edit is left to
the maintainer, per this build's no-modification-of-existing-files
constraint)::

    from pellet_scenario_resim_fix import resimulate_pellet_system
    try:
        resimulate_pellet_system(pellet_result)
        ...
    except Exception as e:
        print(f"  WARNING: consistency re-sim failed — {e}")
"""

import biosteam as bst

__all__ = ['resimulate_pellet_system', 'rebuild_system_connections']


def rebuild_system_connections(sys_obj):
    """
    Return a fresh ``bst.System`` built from ``sys_obj``'s current live
    units, with a ``_connections`` cache recomputed from the units'
    *current* ``ins``/``outs`` state (rather than whatever state existed
    the last time the system was constructed/simulated).

    This is the same fix already used, in a hand-rolled form, by
    ``run_pellet_scenario``'s own ``run_gsa`` branch -- generalized here to
    use ``bst.System.from_units``, a public/documented biosteam
    constructor, instead of a bespoke ``_Conn`` shim class.
    """
    return bst.System.from_units(sys_obj.ID + '_resim', units=sys_obj.units)


def resimulate_pellet_system(pellet_result, update_configuration=False):
    """
    Safely re-simulate ``pellet_result['sys']`` after
    ``apply_pellet_scenario()`` has diverted/rewired unit inlets in a way
    that can shrink or grow a downstream unit's ``ins``/``outs`` list
    (e.g. biosteam's own ``autopopulate_combustibles`` BT specification
    reacting to fewer free combustible streams post-diversion).

    Rebuilds the system's ``_connections`` cache in-place from live
    topology before calling ``.simulate()``, avoiding the stale-index
    ``IndexError`` that a direct
    ``pellet_result['sys'].simulate(update_configuration=False)`` call can
    raise.

    Parameters
    ----------
    pellet_result : dict
        Return value of ``apply_pellet_scenario()`` (must contain key
        ``'sys'``).
    update_configuration : bool
        Forwarded to the rebuilt system's ``.simulate()`` call. Kept as a
        parameter (default False) to preserve the original call site's
        intent -- re-run balances along the existing path without
        re-deriving the network topology from scratch -- now that the
        rebuild step has already given ``_connections`` a consistent,
        non-stale value to preserve.

    Returns
    -------
    The rebuilt system's ``simulate()`` return value.

    Side effects
    -------------
    ``pellet_result['sys']`` is replaced in-place with the rebuilt system
    object (so callers using ``pellet_result['sys']`` afterward see the
    fixed object, matching the original call site's assumption that
    ``integrated_sys_pellet`` stays consistent with ``pellet_result``).
    """
    sys_obj = pellet_result['sys']
    fixed_sys = rebuild_system_connections(sys_obj)
    outputs = fixed_sys.simulate(update_configuration=update_configuration)
    pellet_result['sys'] = fixed_sys
    return outputs


if __name__ == '__main__':
    import sys
    sys.path.insert(0, str(__file__).rsplit('/', 1)[0])
    import cbp_etj_biorefinery_poplar_pellet_4_2 as drv

    print("=" * 70)
    print("Smoke test: reproduce the bug, then verify the fix")
    print("=" * 70)

    baseline_result = drv.build_integrated_biorefinery()
    pellet_result = drv.apply_pellet_scenario(
        baseline_result, pellet_price=drv.PELLET_PRICE_2024,
    )

    print("\n--- Reproducing the ORIGINAL bug (direct .simulate() call) ---")
    try:
        pellet_result['sys'].simulate(update_configuration=False)
        print("UNEXPECTED: direct simulate() succeeded (bug may already be "
              "fixed upstream, or topology differs from the diagnosed case)")
    except IndexError as e:
        print(f"Reproduced as expected: IndexError: {e}")

    print("\n--- Applying the fix ---")
    resimulate_pellet_system(pellet_result)
    print("resimulate_pellet_system(): SUCCESS, no IndexError")

    print("\n--- Re-running the fix a second time (checking it's not "
          "a one-shot fluke) ---")
    resimulate_pellet_system(pellet_result)
    print("Second resimulate_pellet_system(): SUCCESS")

    tea = pellet_result['tea']
    SAF_stream = pellet_result['SAF_stream']
    MSSP_kg = tea.solve_price(SAF_stream)
    print(f"\nPost-fix MSSP: {MSSP_kg:.4f} $/kg SAF")
