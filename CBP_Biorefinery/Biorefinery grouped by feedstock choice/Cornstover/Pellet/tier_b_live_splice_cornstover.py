#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tier_b_live_splice_cornstover.py
=================================

Splices Tier B (Task 1 distillation redesign + Task 2 CO2 scrubber loop)
directly into the live, converged corn stover ethanol-only Kubis-basis
system -- BEFORE any TEA price solve -- replacing FE.D402/FE.M402/FE.D403
rather than running Tier B as a standalone diagnostic on copied streams
(see scenario_ii_integration_driver_cornstover.py's own module docstring
for why the ORIGINAL Tier B chain deliberately stayed standalone: risk of
masking a real non-convergence across multiple simultaneous recycle
loops). This module takes that risk on purpose, because Tier B is a
fundamental part of the Kubis Scenario II design, not an optional
refinement -- so it needs to actually feed MESP, not just print a
standalone diagnostic.

Topology assumed for the splice (NOT local code -- this is
biorefineries.ethanol.create_ethanol_purification_system, a stable public
BioSTEAM reference implementation that has never been directly inspected
in this codebase; inferred only indirectly via the `IDs={...}` mapping
dict in cellulosic_ethanol.py, and CORRECTED once by a real run -- see
below):

    raw beer --[P401]--[H401]--> D402 (beer/stripper column)
        D402.outs[0] (wet ethanol vapor overhead) -> M402 (mixer)
        D402.outs[1] (stillage bottoms) -> P402 (bottoms product pump)
            -> S401 (pressure filter)
    M402.outs[0] -> D403 (rectification column)
        D403.outs[0] (near-azeotrope vapor) -> H402 (superheat) -> U401
        D403.outs[1] (bottoms, "recycle_process_water") -> P403 (bottoms
            product pump) -> PWC (facility)
    U401.outs[0] (pure ethanol product) -> H403 -> M701
    U401.outs[1] (reject) -> M402 (closes the loop)

The P402/P403 pumps were originally missed -- the first real run's
topology check correctly aborted rather than guess, catching that D402's
and D403's bottoms don't feed S401/PWC directly, they go through these
pumps first (named "Beer/Distillation column bottoms product pump" in
cellulosic_ethanol.py's own IDs dict -- a detail that was there to be
caught and wasn't until the check caught it live). `_rewire()`'s dynamic
sink lookup handled this correctly without any change once the check's
expectations were fixed; the pumps themselves stay in the system
untouched, only what feeds into them changes.

`_verify_topology()` checks every one of these connections against the
REAL live system before anything is touched. Only ONE check is critical
enough to abort on (the U401 reject-stream identification -- its result
is used directly as a real input, so ambiguity there has no safe
fallback); everything else is printed for auditability but does not
block the splice, because `_rewire()` looks up each stream's real sink
dynamically at the moment it runs rather than trusting any assumption
made here. This distinction was added after a real run: two "downstream
of the pump" checks (P402->S401, P403->PWC) turned out to be wrong
(P402 actually feeds a beer-stillage economizer H401 first; P403 feeds
an intermediate mixer before PWC) but neither affected correctness,
since nothing in this module's rewiring depends on what's two hops
downstream of the stream actually being replaced. Downstream rewiring
also never hardcodes an `ins` index -- it looks up the real sink
unit and the real index of the stream being replaced at runtime (see
`_rewire`), specifically because one candidate index (PWC.ins[2] for
D403's bottoms, suggested by a same-file but UNUSED local `create_
facilities` helper in cellulosic_ethanol.py) turned out not to be
trustworthy -- the actual system factory calls the separate, not-yet-seen
`bst.create_all_facilities()` instead.

Pasteurization heat recovery (Task 3) IS included, correcting an earlier
mistake -- FE.PastHX was confirmed by direct inspection (cbp_etj_
biorefinery_cornstover_kubis.py, `_insert_pasteurization_unit`) to be a
plain `bst.HXutility(..., T=105 C, rigorous=False)`: a generic utility-
agent-heated exchanger, NOT already using any recovered condenser duty.
The real topology there:

    slurry --[PastPump: pressurize to 1.2 atm]--> PastHX (T=105 C,
        generic utility agent) --> PastTank1 --> PastTank2 --> R337

This splice replaces PastPump -> PastHX with the real Kubis mechanism,
using the SAME Task 3 functions (`build_pasteurization_feed_pump`,
`build_pasteurization_steam_heater`, `generate_clean_steam`/
`compress_clean_steam`) already proven working in the standalone Tier B
chain (`scenario_ii_integration_driver.py`'s `build_tier_b_pasteurization_
chain`) -- called the same way, just pointed at the live streams instead
of extracted copies:

    slurry --[feed_pump]--> [steam_heater, injected with clean steam
        generated from rect.condenser.Q]--> PastTank1 --> PastTank2 --> R337

(SUPERSEDED 2026-12-01: the paragraph below describes the old diagnostic.
The recycled-water preheater is now wired into the plant, Kubis layout:
PastTank2 -> T6_LiveFeedwaterPreheater -> R337 on the hot side and
water_for_solids_loading (33 C) -> T6_LiveFeedwaterPreheater (50 C) ->
M_slurry on the cold side. See 'RECYCLED-WATER PREHEATER' in
apply_tier_b_live_splice.)

`build_feedwater_preheater` is ALSO called (Kubis's design recovers a
further fraction of the pasteurized slurry's heat into feedwater), but
its output is NOT spliced back into the slurry path feeding PastTank1 --
its exact recombination semantics (does the split rejoin before or after
some other step?) were never directly inspected in this codebase, unlike
everything else in this module. It runs as a real, live diagnostic
against the actual pasteurized slurry stream (not a copy) and its numbers
are reported, but PastTank1 is fed directly from the steam heater's
outlet, skipping the preheater split -- a disclosed, narrower scope
limit than the rest of this splice, not a silent omission.

====================================================================
ROOT CAUSE FIX (2026-07) -- read before changing the beer path
====================================================================

Symptom: ``ethanol_product.F_mass`` fell 21,831.60 -> 8,257.01 kg/hr
(62.2%) across this splice, and MESP went from $1.587/gal (Tier A only)
to $4.006/gal. This was previously attributed to the single-feed pooling
approximation in ``RectificationColumnBD`` and a two-feed column rebuild
was proposed.

That attribution was wrong. For ANY column, one feed or ten:

    F = D + B      F*z = D*x_D + B*x_B   =>   D = F*(z - x_B)/(x_D - x_B)

There is no feed-stage term. Feed location changes the reflux and stages
needed to REACH a pair of product compositions; it cannot change the
split once they are reached. ``RectificationColumnBD._massfrac()`` reports
real MASS fractions off real post-simulation streams, so the reported
y_top=0.9250 / x_bot=0.000495 are genuine. Running that adapter unmodified at
feed compositions of 15%, 25% and 65% wt ethanol gives ethanol recovery of
99.89%, 99.95% and 99.99%. NOTE: at 35%, 45% and 55% it did not converge at
all (McCabe-Thiele "cannot meet specifications! stages > 100"), so those
points are untested rather than passing -- a separate defect worth its own
look, since a stripper overhead lands in that range. Where it converges it
does not lose ethanol. The column was never the leak.

The leak was ``create_co2_scrubber_loop`` applied to the RAW BEER.

That factory is a decreasing-pressure flash train: adiabatic flashes at
114 C at 2 atm -> 1 atm -> 0.5 atm, whose three vapor draws are mixed into
``outs[1]``. This splice wired that outlet to ``T6_live_co2_vapor`` and
then never referenced it again, making it a dead-end system outlet under
``System.from_units``. The numbers below are from a STANDALONE RECONSTRUCTION of that train
(three bst.Flash units at the same pressures, feed forced to 114 C / 2 atm),
NOT from running create_co2_scrubber_loop itself -- its elevated_pressure_
steam dependency was unavailable. Beer taken as 60.36% water / 14.21%
ethanol, scaled to 21,832 kg/hr ethanol:

    stage 1 @ 2.0 atm ->  1,487 kg/hr ethanol to vapor  ( 6.8%)
    stage 2 @ 1.0 atm -> 16,707 kg/hr ethanol to vapor  (76.5%)
    stage 3 @ 0.5 atm ->  3,638 kg/hr ethanol to vapor  (16.7%)

Ethanol boils at 78.4 C at 1 atm and 61.8 C at 0.5 atm (checked). Flashing
114 C beer down to 0.5 atm strips essentially all of it, and the vapor left
the plant.

CALIBRATION CAVEAT: this reconstruction predicts a ~100% ethanol loss, while
the observed loss is 62.2%. So the mechanism is right in kind but the
reconstruction is more aggressive than the live loop -- most likely because
H901's economizer does not actually reach the 114 C cap against real
stillage, so less flashes than modelled here. Treat the stage-by-stage
numbers as an upper bound illustrating the mechanism, not as a reproduction
of the live run. The audit in tier_b_ethanol_audit.py measures the real
split.

``co2_scrubber_flash_train.py``'s own docstring already says the beer
carries no CO2 to remove -- the CBP reactor vent takes it upstream
("Stream table" sheet, ``beer`` column, CO2 = 0) -- and that ``ins[0]`` is
meant for "a future scrubber-liquor stream", not the raw beer. Running raw
beer through it destroyed ethanol recovery to strip CO2 that was not there.

Fix applied here:
  * ``enable_co2_scrubber_loop`` now defaults to False. The raw beer goes
    straight to ``P_final`` -> ``BeerStripperColumn``. ``raw_beer`` is
    already P401-pumped and already preheated against stillage by the live
    H401 economizer, which still gets hot stillage because P402 is repointed
    at the new stripper's bottoms. No second economizer is needed.
  * The fabricated ``T6_live_stillage_preheat_seed`` stream is gone with it.
    It had no source, so ``System.from_units`` treated it as a plant FEED --
    real mass and its ethanol entering a mass-balance-scored TEA from
    nowhere.
  * If the loop is re-enabled for a genuine scrubber-liquor stream, the
    splice now ABORTS when its vent carries more than
    ``_MAX_VENT_ETHANOL_FRACTION`` of the feed's ethanol.
  * ``stripper.boilup_bracket_failed`` is now read and reported. The
    original splice never checked it, so a stripper that fell back to a
    boilup bound instead of solving x_bot looked like a clean run.
  * Ethanol balances are printed across the stripper and the column.

The rectification column is UNCHANGED. It was working.
"""

import sys
import os
import importlib.util

# THE REAL FIX (confirmed by exhausting the alternatives): sys.path
# ordering was never the actual problem on its own. Python caches
# imported modules by name in sys.modules BEFORE ever consulting
# sys.path again -- if `scenario_ii_integration_driver_cornstover`
# (imported earlier in the top-level script, before this file) already
# does its own `from rectification_column_binarydistillation_adapter
# import ...` internally (highly likely -- confirmed present in the
# analogous Poplar driver), that import runs and gets cached under the
# name 'rectification_column_binarydistillation_adapter' BEFORE this
# file's own sys.path fix ever has a chance to matter. This file's later
# `from rectification_column_binarydistillation_adapter import
# RectificationColumnBD` then just returns the SAME cached (stale, wrong-
# file) module object -- no re-resolution against sys.path happens at
# all. Confirmed live: even after forcing sys.path[0] correctly in this
# file, the diagnostic still showed the stale Poplar copy loaded.
#
# Fix: bypass the module cache entirely. Load the exact file at this
# file's own directory by absolute path, under a name that cannot
# collide with whatever's already cached under the shared module name.
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ADAPTER_PATH = os.path.join(_THIS_DIR, 'rectification_column_binarydistillation_adapter.py')
_spec = importlib.util.spec_from_file_location(
    'tier_b_live_splice_cornstover__rect_adapter_LOCAL', _ADAPTER_PATH,
)
_rect_adapter_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_rect_adapter_mod)
RectificationColumnBD = _rect_adapter_mod.RectificationColumnBD
print(f"  [DIAGNOSTIC] RectificationColumnBD loaded (direct file load, "
      f"bypassing sys.modules cache) from: {_rect_adapter_mod.__file__}")
print(f"  [DIAGNOSTIC] has _mixer in source: "
      f"{'_mixer' in open(_rect_adapter_mod.__file__).read()}")

# Two-feed real column (opt-in, see use_two_feed_column param below). Same
# cache-bypass loading pattern as RectificationColumnBD above, for the
# same reason -- this file is also a plausible Pellet/Poplar duplication
# risk, not yet confirmed one way or the other, so loaded defensively
# rather than assumed safe.
_TWOFEED_PATH = os.path.join(_THIS_DIR, 'rectification_column.py')
if os.path.isfile(_TWOFEED_PATH):
    _twofeed_local_path = _TWOFEED_PATH
else:
    _twofeed_local_path = None
    for _entry in sys.path:
        _candidate = os.path.join(_entry, 'rectification_column.py')
        if os.path.isfile(_candidate):
            _twofeed_local_path = _candidate
            break
if _twofeed_local_path is not None:
    _twofeed_spec = importlib.util.spec_from_file_location(
        'tier_b_live_splice_cornstover__rect_twofeed_LOCAL', _twofeed_local_path,
    )
    _twofeed_mod = importlib.util.module_from_spec(_twofeed_spec)
    _twofeed_spec.loader.exec_module(_twofeed_mod)
    RectificationColumn = _twofeed_mod.RectificationColumn
    print(f"  [DIAGNOSTIC] RectificationColumn (two-feed) loaded (direct "
          f"file load, bypassing sys.modules cache) from: "
          f"{_twofeed_mod.__file__}")
else:
    RectificationColumn = None
    print(f"  [DIAGNOSTIC] RectificationColumn (two-feed) NOT FOUND on "
          f"{_THIS_DIR} or sys.path -- use_two_feed_column=True will "
          f"raise if selected.")

import biosteam as bst

# SAME FIX, SAME REASON, applied to the second file that turned out to need
# it: confirmed live that widening boilup_bounds in beer_stripper_column.py
# had ZERO effect on a real run -- the warning still reported the OLD
# lower bound (0.5) verbatim, proving this plain `from beer_stripper_column
# import BeerStripperColumn` was serving a stale sys.modules-cached copy,
# not the file actually on disk. Same mechanism as the RectificationColumnBD
# case above (something imported earlier in the chain -- most likely
# scenario_ii_integration_driver_cornstover.py -- already imported this
# module under its plain name before this file's own import ran).
_STRIPPER_PATH = os.path.join(_THIS_DIR, 'beer_stripper_column.py')
_stripper_spec = importlib.util.spec_from_file_location(
    'tier_b_live_splice_cornstover__beer_stripper_LOCAL', _STRIPPER_PATH,
)
_stripper_mod = importlib.util.module_from_spec(_stripper_spec)
_stripper_spec.loader.exec_module(_stripper_mod)
BeerStripperColumn = _stripper_mod.BeerStripperColumn
print(f"  [DIAGNOSTIC] BeerStripperColumn loaded (direct file load, "
      f"bypassing sys.modules cache) from: {_stripper_mod.__file__}")
print(f"  [DIAGNOSTIC] boilup_bounds default in source: "
      f"{_stripper_mod.BeerStripperColumn._init.__defaults__}")

def _load_local_module(module_filename, unique_tag):
    """
    Load a .py file by direct absolute path, under a private module name,
    bypassing sys.modules entirely.

    Checks THIS file's own directory first (where the known-duplicated
    files -- RectificationColumnBD, BeerStripperColumn -- live and where
    a stale Poplar copy has twice silently shadowed a real local fix).
    If the file isn't there, falls back to searching sys.path for the
    first directory that actually has it, rather than assuming every
    local import lives next to this file -- confirmed wrong live:
    clean_steam_generator.py raised FileNotFoundError under the
    THIS_DIR-only assumption, meaning it was never duplicated into
    Pellet at all and only ever existed in the shared Poplar directory.
    The plain `from X import Y` imports worked before precisely because
    they searched all of sys.path; only the local-directory-only version
    of this fix broke that for files that were never duplicated.
    """
    local_path = os.path.join(_THIS_DIR, module_filename)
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
                f"Could not find {module_filename} in {_THIS_DIR} or "
                f"anywhere on sys.path. sys.path = {sys.path}"
            )
    spec = importlib.util.spec_from_file_location(
        f'tier_b_live_splice_cornstover__{unique_tag}_LOCAL', path,
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    print(f"  [DIAGNOSTIC] {module_filename} loaded (direct file load, "
          f"bypassing sys.modules cache) from: {mod.__file__}")
    return mod


_co2_mod = _load_local_module('co2_scrubber_flash_train.py', 'co2_scrubber')
create_co2_scrubber_loop = _co2_mod.create_co2_scrubber_loop

_steam_mod = _load_local_module('clean_steam_generator.py', 'clean_steam')
generate_clean_steam = _steam_mod.generate_clean_steam
compress_clean_steam = _steam_mod.compress_clean_steam

_feedpump_mod = _load_local_module('pasteurization_feed_pump.py', 'past_feed_pump')
build_pasteurization_feed_pump = _feedpump_mod.build_pasteurization_feed_pump

_steamheater_mod = _load_local_module('pasteurization_steam_heater.py', 'past_steam_heater')
build_pasteurization_steam_heater = _steamheater_mod.build_pasteurization_steam_heater

_fwpreheat_mod = _load_local_module('feedwater_preheater.py', 'feedwater_preheater')
build_feedwater_preheater = _fwpreheat_mod.build_feedwater_preheater

_P_TO_STRIPPER_ATM = 3.2  # matches Task 2's own re-pressurization pump
                          # target, mirrored from
                          # scenario_ii_integration_driver_cornstover.py

# Any unconsumed vent carrying more than this fraction of the beer's
# ethanol aborts the splice rather than silently destroying MESP.
_MAX_VENT_ETHANOL_FRACTION = 0.005

# Subcooling tolerance for the raw beer at stripper pressure. Calibrated
# against real behaviour rather than guessed: a beer preheated to ~95 C
# (the usual post-economizer condition) sits ~29 C below its bubble point
# at 3.2 atm, so a 30 C threshold would flag a perfectly normal feed. An
# unpreheated 60 C beer sits ~64 C below. 40 C separates the two with
# margin on both sides.
_MAX_BEER_SUBCOOLING_C = 40.0


def _etoh(stream):
    """Ethanol mass flow (kg/hr); 0.0 if the stream cannot carry it."""
    if stream is None:
        return 0.0
    try:
        if 'Ethanol' not in stream.chemicals:
            return 0.0
        return float(stream.imass['Ethanol'])
    except Exception:
        return 0.0


def _report_split(label, ins, outs, overhead=None):
    """
    Print the ethanol balance across a unit and, when an overhead stream is
    named, the fraction of inlet ethanol it captures.

    This is the number that actually matters for MESP and the one whose
    absence let a 62% ethanol loss be misattributed to the rectification
    column's feed staging.
    """
    e_in = sum(_etoh(s) for s in ins)
    e_out = sum(_etoh(s) for s in outs)
    print(f"  [ethanol] {label}: in {e_in:,.0f} kg/hr, out {e_out:,.0f} kg/hr, "
          f"net {e_out - e_in:+,.0f}")
    if overhead is not None and e_in > 0:
        rec = _etoh(overhead) / e_in * 100.0
        print(f"  [ethanol] {label} recovery to overhead: {rec:.2f}% "
              f"(expected >99%; compare vs your pre-splice D402)")
        return rec
    return None


def _resimulate_with_replaced_units(pellet_result, removed_units, added_units,
                                     update_configuration=False):
    """
    Same pattern as scenario_ii_resim_fix.resimulate_pellet_system_with_
    added_units, extended to also REMOVE units -- that helper only ever
    adds (verified by reading its source: `all_units = list(sys_obj.units)
    + [new units not already present]`, no removal path exists).
    bst.System.from_units() filters its network trace to exactly the unit
    list passed in (verified against biosteam._network.Network.from_units),
    so removal is just a matter of excluding `removed_units` when building
    that list -- the same mechanism, applied both directions.
    """
    sys_obj = pellet_result['sys']
    tea = pellet_result.get('tea')

    removed_set = set(removed_units)
    kept = [u for u in sys_obj.units if u not in removed_set]
    existing = set(kept)
    all_units = kept + [u for u in added_units if u not in existing]

    if tea is not None and getattr(tea.system, 'operating_hours', None) is not None:
        _operating_hours = tea.system.operating_hours
    else:
        _operating_hours = sys_obj.operating_hours

    fixed_sys = bst.System.from_units(sys_obj.ID + '_tierb_resim', units=all_units)
    if _operating_hours is not None:
        fixed_sys.operating_hours = _operating_hours
    outputs = fixed_sys.simulate(update_configuration=update_configuration)

    pellet_result['sys'] = fixed_sys
    if tea is not None:
        tea.system = fixed_sys
        # Same back-reference requirement documented in scenario_ii_resim_fix.py:
        # System.TEA is read by biosteam internals (e.g. Model.load_default_parameters)
        # and is NOT set automatically by `tea.system = fixed_sys`.
        fixed_sys._TEA = tea

    return outputs


def _verify_topology(FE, report, beer_path_load_bearing=True):
    """
    Print and check the real, live wiring around D402/M402/D403/H402/U401
    against what this splice assumes. Most checks are informational only
    -- printed for auditability, but not required to be correct, because
    `_rewire()` looks up each stream's real sink dynamically at the moment
    it runs rather than trusting any assumption made here. Only the U401
    reject-stream identification is marked critical: its result is used
    directly as a real physical input to the new rectification column, so
    there's no safe way to proceed if it's ambiguous.

    Returns
    -------
    (ok, u401_reject_stream) : (bool, bst.Stream or None)
        ok is False only if a CRITICAL check failed -- caller must abort,
        not proceed. u401_reject_stream is the real stream feeding back
        into M402, or None if that check itself failed.
    """
    checks = {}
    ok = True

    def _check(name, condition, detail, critical=False):
        nonlocal ok
        checks[name] = {'ok': bool(condition), 'critical': critical, 'detail': detail}
        tag = 'OK' if condition else ('MISMATCH-CRITICAL' if critical else 'MISMATCH (informational)')
        print(f"  [{tag}] {name}: {detail}")
        if not condition and critical:
            ok = False

    # NOTE on critical=False below: _rewire() looks up each stream's real
    # sink dynamically at the moment it runs (see _rewire) -- it never
    # actually depends on these particular connections being exactly what
    # this module assumed. These checks exist purely so a wrong assumption
    # is visible and auditable, not because the splice logic breaks if
    # they're wrong. Confirmed by a real run: P402.outs[0] turned out to
    # feed H401 (a beer-stillage economizer), not S401 directly, and
    # P403.outs[0] feeds an intermediate mixer 'M1', not PWC directly --
    # neither broke anything, because nothing in this module's actual
    # rewiring depends on what's two hops downstream of the stream being
    # replaced.
    _check(
        'D402.outs[0] (overhead) -> M402',
        FE.D402.outs[0].sink is FE.M402,
        f"D402.outs[0].sink = {FE.D402.outs[0].sink}",
    )
    _check(
        'D402.outs[1] (stillage) -> P402 (bottoms product pump)',
        FE.D402.outs[1].sink is FE.P402,
        f"D402.outs[1].sink = {FE.D402.outs[1].sink}",
    )
    _check(
        'P402.outs[0] -> S401 (downstream of the pump)',
        FE.P402.outs[0].sink is FE.S401,
        f"P402.outs[0].sink = {FE.P402.outs[0].sink}",
    )
    _check(
        'M402.outs[0] -> D403',
        FE.M402.outs[0].sink is FE.D403,
        f"M402.outs[0].sink = {FE.M402.outs[0].sink}",
    )
    _check(
        'D403.outs[0] (overhead) -> H402',
        FE.D403.outs[0].sink is FE.H402,
        f"D403.outs[0].sink = {FE.D403.outs[0].sink}",
    )
    _check(
        'D403.outs[1] (bottoms) -> P403 (bottoms product pump)',
        FE.D403.outs[1].sink is FE.P403,
        f"D403.outs[1].sink = {FE.D403.outs[1].sink}",
    )
    p403_out_sink = FE.P403.outs[0].sink
    _check(
        'P403.outs[0] -> PWC (downstream of the pump)',
        p403_out_sink is not None and getattr(p403_out_sink, 'ID', '') == 'PWC',
        f"P403.outs[0].sink = {p403_out_sink}",
    )
    # CRITICAL: this is the one check the splice logic actually depends on
    # the result of -- reject_candidates[0] is used directly as a real
    # physical input to rect's construction. If this isn't exactly one
    # stream, there's no safe choice to make automatically.
    reject_candidates = [s for s in FE.U401.outs if s.sink is FE.M402]
    _check(
        'U401 has an outlet feeding back into M402 (reject/recycle)',
        len(reject_candidates) == 1,
        f"U401.outs sinks = {[s.sink for s in FE.U401.outs]}",
        critical=True,
    )

    # --- beer feed path -------------------------------------------------
    # These matter only when enable_co2_scrubber_loop=False, i.e. when the
    # raw beer is fed straight to the new stripper. That path's correctness
    # argument is "raw_beer is ALREADY pumped by P401 and ALREADY preheated
    # against stillage by H401, so no second pump/economizer is needed".
    # That claim was inherited from this module's own docstring and was NOT
    # previously checked anywhere. It is checked here.
    raw_beer = FE.D402.ins[0]
    beer_source = raw_beer.source
    _check(
        'D402.ins[0] (raw beer) has an upstream source unit',
        beer_source is not None,
        f"D402.ins[0].source = {beer_source}",
        critical=beer_path_load_bearing,
    )
    _check(
        'D402.ins[0] is fed by the H401 beer/stillage economizer',
        beer_source is not None and getattr(beer_source, 'ID', '') == 'H401',
        f"D402.ins[0].source = {beer_source} "
        f"(expected H401; if this is not H401 the beer may not be preheated)",
    )
    _check(
        'H401 is downstream of the P401 beer pump',
        any(getattr(getattr(sX, 'source', None), 'ID', '') == 'P401'
            for sX in getattr(FE.H401, 'ins', ())),
        f"H401.ins sources = "
        f"{[getattr(getattr(sX, 'source', None), 'ID', None) for sX in getattr(FE.H401, 'ins', ())]}",
    )

    # Physical state check -- the one that actually protects the energy
    # balance. A beer that is far below its bubble point at the stripper's
    # operating pressure is NOT preheated, whatever the topology says, and
    # the stripper will silently absorb the difference as reboiler duty.
    try:
        beer_bp = raw_beer.bubble_point_at_P(P=_P_TO_STRIPPER_ATM * 101325.0).T
        subcool = beer_bp - raw_beer.T
        print(f"  [state] raw beer: T = {raw_beer.T - 273.15:.1f} C, "
              f"P = {raw_beer.P / 101325:.2f} atm; bubble point at "
              f"{_P_TO_STRIPPER_ATM:.1f} atm = {beer_bp - 273.15:.1f} C "
              f"(subcooled by {subcool:.1f} C)")
        _check(
            'raw beer is preheated to within 40 C of its bubble point at '
            'stripper pressure',
            subcool <= _MAX_BEER_SUBCOOLING_C,
            f"subcooling = {subcool:.1f} C -- if this is large the beer is "
            f"NOT preheated and the stripper reboiler will absorb the "
            f"difference; re-examine the H401 path before trusting duties",
        )
    except Exception as e:
        print(f"  [state] raw beer bubble-point check unavailable: {e!r}")

    # --- pasteurization section (confirmed by direct inspection of
    # cbp_etj_biorefinery_cornstover_kubis.py's _insert_pasteurization_unit) ---
    _check(
        'PastPump.outs[0] -> PastHX',
        FE.PastPump.outs[0].sink is FE.PastHX,
        f"PastPump.outs[0].sink = {FE.PastPump.outs[0].sink}",
    )
    _check(
        'PastHX.outs[0] -> PastTank1',
        FE.PastHX.outs[0].sink is FE.PastTank1,
        f"PastHX.outs[0].sink = {FE.PastHX.outs[0].sink}",
    )

    report['tier_b_live_splice_topology_check'] = checks
    u401_reject = reject_candidates[0] if checks[
        'U401 has an outlet feeding back into M402 (reject/recycle)'
    ]['ok'] else None
    return ok, u401_reject



def _traces_upstream_to(stream, target_unit, max_hops=6):
    """
    Walk upstream from ``stream`` and report whether ``target_unit`` is
    reached within ``max_hops``.

    Deliberately a real graph walk rather than a hardcoded "source is
    P402" test: bug history #7 was exactly the mistake of assuming a
    single hop where the live system had a pump in between. Returns
    ``(found, path_of_unit_IDs)``.
    """
    path = []
    seen = set()
    frontier = [(stream, 0)]
    while frontier:
        st, hops = frontier.pop(0)
        if st is None or hops > max_hops:
            continue
        src = getattr(st, 'source', None)
        if src is None or id(src) in seen:
            continue
        seen.add(id(src))
        path.append(getattr(src, 'ID', '?'))
        if src is target_unit:
            return True, path
        for up in getattr(src, 'ins', ()):
            frontier.append((up, hops + 1))
    return False, path


def _verify_stillage_loop_closed(FE, stripper, report):
    """
    Confirm, AFTER the rewire, that the H401 beer/stillage economizer's
    hot side really does trace back to the new stripper's bottoms.

    This cannot be checked in ``_verify_topology`` because it is only true
    once ``_rewire`` has repointed P402 at ``stripper.outs[1]``. It matters
    because the corrected beer path's whole argument is "no second
    economizer is needed, H401 still preheats the beer" -- if H401's hot
    side is no longer fed, the beer arrives cold, the stripper absorbs the
    difference as reboiler duty, and the condenser duty and pasteurization
    steam sizing derived from it are both wrong without anything looking
    like an error.

    Reports rather than aborts: by this point the live system has already
    been mutated, so there is no clean rollback. A failure here means the
    run's duties should not be trusted.
    """
    checks = {}
    all_ok = True

    def _c(name, condition, detail):
        nonlocal all_ok
        checks[name] = {'ok': bool(condition), 'detail': detail}
        print(f"  [{'OK' if condition else 'MISMATCH'}] {name}: {detail}")
        if not condition:
            all_ok = False

    stillage = stripper.outs[1]
    H401 = getattr(FE, 'H401', None)

    if H401 is None:
        _c('H401 economizer exists', False, 'FE.H401 not found on the flowsheet')
        report['tier_b_live_splice_stillage_loop_check'] = checks
        return False

    h401_ins = list(getattr(H401, 'ins', ()))
    _c(
        'H401 is a two-stream process exchanger (i.e. has a hot side at '
        'all -- a utility-heated exchanger has no stillage loop to close)',
        len(h401_ins) >= 2,
        f"H401 has {len(h401_ins)} inlet(s)",
    )

    found_any = False
    for i, hs in enumerate(h401_ins):
        found, path = _traces_upstream_to(hs, stripper)
        if found:
            found_any = True
            _c(
                "H401's hot side traces back to the new stripper's bottoms",
                True,
                f"H401.ins[{i}] ({getattr(hs, 'ID', '?')}) <- "
                f"{' <- '.join(path)}",
            )
            break
    if not found_any:
        _c(
            "H401's hot side traces back to the new stripper's bottoms",
            False,
            f"no H401 inlet reaches T6_LiveStripper within 6 hops; inlet "
            f"sources = "
            f"{[getattr(getattr(x, 'source', None), 'ID', None) for x in h401_ins]} "
            f"-- the beer may no longer be preheated",
        )

    _c(
        'new stripper bottoms is consumed by a downstream unit',
        getattr(stillage, 'sink', None) is not None,
        f"{getattr(stillage, 'ID', '?')}.sink = {getattr(stillage, 'sink', None)}",
    )

    report['tier_b_live_splice_stillage_loop_check'] = checks
    if not all_ok:
        print("  *** Stillage/economizer loop did NOT verify. The beer may "
              "arrive cold at the stripper; treat this run's condenser duty "
              "and pasteurization steam flow as unreliable. ***")
    return all_ok


def _rewire(old_stream, new_stream, context):
    """
    Point old_stream's real sink at new_stream instead, at whatever index
    old_stream actually occupies -- looked up live, never assumed. Prints
    what it did so the splice's effect on the network is auditable.
    """
    sink = old_stream.sink
    idx = list(sink.ins).index(old_stream)
    sink.ins[idx] = new_stream
    print(f"  Rewired {context}: {sink.ID}.ins[{idx}] "
          f"{old_stream.ID} -> {new_stream.ID}")


def apply_tier_b_live_splice(pellet_result, report, run_resimulate=True,
                             enable_co2_scrubber_loop=False,
                             use_two_feed_column=False,
                             fixed_reflux_boilup=None):
    """
    Disconnect FE.D402/FE.M402/FE.D403 from the live, converged corn
    stover ethanol-only system and replace them with a real
    BeerStripperColumn -> RectificationColumnBD (or, if
    use_two_feed_column=True, the genuine two-feed RectificationColumn
    from rectification_column.py) chain, BEFORE any TEA price solve.

    use_two_feed_column (default False, opt-in): swaps the single-feed
    BinaryDistillation-based RectificationColumnBD for the real two-feed
    bst.MESHDistillation-based RectificationColumn -- feeds the wet
    ethanol vapor and mol-sieve reject at their own real Kubis stages
    (16/10) instead of pooling them, with a genuine water-cooled HXprocess
    condenser instead of a synthetic clean-steam workaround. Defaults to
    False because this class's OWN docstring discloses a real, unresolved
    risk: composition-target convergence for this two-feed, elevated-
    pressure, near-azeotrope configuration is NOT smoothly monotonic in
    (reflux, boilup), and has never been tested at this system's real
    production-scale flows -- only small placeholder smoke-test streams.
    If it fails to converge (rect.composition_converged is False), this
    function does NOT silently fall back to the single-feed adapter --
    it reports the failure honestly via result['composition_converged']
    and lets the caller decide, consistent with this module's abort-
    loudly-not-guess ethos throughout.

    fixed_reflux_boilup (default None, requires use_two_feed_column=True):
    tuple (reflux, boilup). When provided, SKIPS the automated grid
    search entirely and evaluates the column at exactly this one point
    instead -- for consistency/repeatability testing across many full
    live runs, or once a good operating point has already been found by
    a diagnostic sweep and doesn't need re-searching every time. Uses
    the same "build one fresh trial, adopt its real simulated objects"
    pattern _solve_composition_targets() itself uses for its winning
    grid point (see rectification_column.py) -- not a shortcut that
    skips real simulation, just skips the search over many points.

    Verifies the assumed topology first (see `_verify_topology`) and
    ABORTS -- returns {'applied': False} -- rather than guessing if
    anything doesn't match. See module docstring for what this does NOT
    cover (pasteurization heat recovery).

    IMPORTANT: after this runs, FE.D402/FE.M402/FE.D403/FE.PastPump/
    FE.PastHX are all orphaned (disconnected, no longer part of
    pellet_result['sys']). Do not reference them again -- use the
    returned 'stripper'/'rect' objects, or re-fetch from
    pellet_result['F'] under their NEW unit IDs ('T6_LiveStripper' /
    'T6_LiveRectification' / 'T6_LivePastFeedPump' / 'T6_LivePastSteamHX').

    Returns
    -------
    dict with keys:
        'applied' : bool
        'stripper', 'rect' : the live replacement unit objects (only if
            applied=True)
        'resimulate_ok' : bool or None (None if run_resimulate=False)
        'composition_converged' : bool (only meaningful when
            use_two_feed_column=True -- the single-feed adapter always
            converges by construction, see its own docstring)
    """
    print("\n" + "=" * 70)
    print("TIER B LIVE SPLICE -- replacing D402/M402/D403 before TEA solve")
    print("=" * 70)

    FE = pellet_result['F']

    print("  Verifying assumed topology against the real live system...")
    topology_ok, u401_reject = _verify_topology(
        FE, report, beer_path_load_bearing=not enable_co2_scrubber_loop,
    )
    if not topology_ok:
        report['tier_b_live_splice_aborted'] = True
        report['tier_b_live_splice_abort_reason'] = (
            "Live topology did not match the assumed "
            "D402->M402->D403->H402->U401 wiring -- see "
            "report['tier_b_live_splice_topology_check'] for exactly "
            "which check failed. ABORTING rather than splicing against a "
            "wrong assumption."
        )
        print(f"  ABORTED: {report['tier_b_live_splice_abort_reason']}")
        return {'applied': False}

    print("  Topology verified -- proceeding with splice.")

    # --- capture real live streams before disconnecting anything ---------
    raw_beer = FE.D402.ins[0]
    old_stillage = FE.D402.outs[1]        # currently feeds P402 -> S401
    old_rect_overhead = FE.D403.outs[0]   # currently feeds H402
    old_rect_bottoms = FE.D403.outs[1]    # currently feeds P403 -> PWC

    print(f"  Real live beer feed: {raw_beer.ID}, {raw_beer.F_mass:,.0f} kg/hr, "
          f"T={raw_beer.T-273.15:.1f} C")

    # --- Task 2: CO2 scrubber loop on the real beer, before stripping ----
    # DISCLOSED APPROXIMATION (same limitation as the standalone chain,
    # arguably improved here): Task 2's own interface wants a hot stillage
    # stream to preheat the beer against, but that stillage is itself the
    # OUTPUT of the stripper this loop feeds -- a genuine internal recycle.
    # Since the stripper hasn't run yet at this point in the splice, seed
    # the preheat stream with a COPY of D402's last-converged stillage
    # (the best real value available at splice time) rather than the
    # standalone chain's separate representative-stripper pass. Unlike the
    # standalone chain, this version is embedded in the live system's own
    # iterative solver, so subsequent resimulate() passes can actually
    # correct this seed toward a real fixed point -- the standalone chain
    # had no such opportunity (it never re-simulates after its one pass).
    co2_loop = None
    if enable_co2_scrubber_loop:
        # DISABLED BY DEFAULT -- see the ROOT CAUSE block in the module
        # docstring. Left reachable only for a future scrubber-liquor
        # stream that genuinely carries CO2, and guarded so it can never
        # again silently vent ethanol out of the plant.
        co2_loop = create_co2_scrubber_loop(
            ins=[raw_beer, bst.Stream('T6_live_stillage_preheat_seed',
                                      thermo=raw_beer.thermo)],
            outs=['T6_live_degassed_beer', 'T6_live_co2_vapor'],
            mockup=True,
        )
        co2_loop.ins[1].copy_like(old_stillage)
        for _u in co2_loop.units:
            _u.simulate()

        vent = co2_loop.outs[1]
        vent_etoh = _etoh(vent)
        feed_etoh = _etoh(raw_beer)
        if feed_etoh > 0 and vent_etoh / feed_etoh > _MAX_VENT_ETHANOL_FRACTION:
            raise RuntimeError(
                f"CO2 scrubber loop would vent {vent_etoh:,.0f} kg/hr ethanol "
                f"({vent_etoh / feed_etoh * 100:.1f}% of the beer's ethanol) "
                f"into {vent.ID}, which no unit consumes. Refusing to splice. "
                f"Recover this vapor before re-enabling the loop."
            )
        P_final = bst.Pump('T6_live_P_final', ins=co2_loop.outs[0],
                           P=_P_TO_STRIPPER_ATM * 101325.0)
    else:
        # CORRECTED PATH: the raw beer goes straight to the stripper.
        # raw_beer is already D402's feed, i.e. already pumped by P401 and
        # already preheated against stillage by the live H401 economizer --
        # which still receives hot stillage after the rewire below, because
        # P402 (H401's source) is repointed at the new stripper's bottoms.
        # No second economizer and no fabricated preheat-seed stream are
        # needed; both are removed.
        print("  CO2 scrubber loop SKIPPED on the raw beer "
              "(enable_co2_scrubber_loop=False) -- see module docstring.")
        # PRESSURE-DIRECTION GUARD. bst.Pump does NOT raise when asked to
        # discharge BELOW its inlet pressure -- verified directly: a 6 atm
        # inlet with P=3.2 atm returns outlet P=3.2 atm, positive power
        # (0.094 kW) and positive head (102 m). That is the same class of
        # silent backwards-machine bug as the steam-recovery compressor
        # (bug history #2), and it is a live risk here: the installed
        # create_beer_distillation_system pumps the beer to 6 atm at
        # P401, so raw_beer may already sit ABOVE the stripper's 3.2 atm.
        _P_target = _P_TO_STRIPPER_ATM * 101325.0
        _P_beer = float(raw_beer.P)
        if _P_beer < _P_target:
            P_final = bst.Pump('T6_live_P_final', ins=raw_beer, P=_P_target)
            print(f"  Beer pump: {_P_beer/101325:.2f} atm -> "
                  f"{_P_target/101325:.2f} atm")
        else:
            # Already at or above column pressure. Feeding it directly is
            # correct -- MESHDistillation sets its own stage pressures, and
            # the feed flashes at its feed stage. Inserting a "pump" here
            # would invent shaft work for a pressure LETDOWN.
            P_final = None
            print(f"  Beer already at {_P_beer/101325:.2f} atm "
                  f">= stripper {_P_target/101325:.2f} atm -- no pump "
                  f"inserted (a pump here would be a backwards machine). "
                  f"If a real letdown device is wanted, add a valve.")

    # --- Task 1: BeerStripperColumn replaces D402 -------------------------
    _stripper_feed = raw_beer if P_final is None else P_final - 0
    stripper = BeerStripperColumn(
        'T6_LiveStripper', ins=[_stripper_feed],
        outs=('T6_live_wet_vapor', 'T6_live_stillage'),
    )

    # bst.Unit.__init__ never auto-simulates -- units are graph nodes until
    # explicitly run (confirmed by the standalone chain's own code, which
    # needs the identical `for _u in co2_loop.units: _u.simulate()` pattern
    # after construction). Simulating this chain now (rather than relying
    # on rect's own _solve_composition_targets() to do it) makes the
    # diagnostic print below reflect real values, and keeps this step
    # explicit rather than implicit.
    if P_final is not None:
        P_final.simulate()
    stripper.simulate()
    print(f"  Live stripper simulated: overhead vapor "
          f"{stripper.outs[0].F_mass:,.0f} kg/hr, "
          f"stillage {stripper.outs[1].F_mass:,.0f} kg/hr")

    # BeerStripperColumn sets this flag when brentq could not bracket the
    # x_bot target within boilup_bounds and it fell back to a bound. The
    # original splice never read it, so a stripper running at a fallback
    # boilup -- and dumping ethanol into the stillage -- was reported as a
    # clean solve. Surface it.
    if getattr(stripper, 'boilup_bracket_failed', False):
        print(f"  *** WARNING: stripper boilup did NOT bracket the x_bot "
              f"target; it fell back to a bound (boilup={stripper.boilup}). "
              f"Achieved stillage ethanol mass frac = "
              f"{stripper.stillage_ethanol_massfrac}. Widen boilup_bounds.")

    _report_split('Beer stripper', stripper.ins, stripper.outs,
                  overhead=stripper.outs[0])

    # --- Task 1: rectification column replaces M402 + D403 ----------------
    two_feed_composition_converged = None
    if use_two_feed_column:
        if RectificationColumn is None:
            report['tier_b_live_splice_aborted'] = True
            report['tier_b_live_splice_abort_reason'] = (
                "use_two_feed_column=True but rectification_column.py "
                "could not be found on disk or sys.path -- see the "
                "[DIAGNOSTIC] line printed at import time."
            )
            print(f"  ABORTED: {report['tier_b_live_splice_abort_reason']}")
            return {'applied': False}

        print("  Building the REAL two-feed RectificationColumn "
              "(bst.MESHDistillation, 24 stages, feeds at Kubis's real "
              "stages 16/10) -- opt-in, untested at this system's real "
              "scale; see this function's own docstring.")
        rect = RectificationColumn(
            'T6_LiveRectification',
            ins=[stripper.outs[0], u401_reject],
            outs=('T6_live_rect_overhead', 'T6_live_rect_bottoms'),
        )
        if fixed_reflux_boilup is not None:
            _fixed_reflux, _fixed_boilup = fixed_reflux_boilup
            print(f"  Two-feed column: FIXED point requested "
                  f"(reflux={_fixed_reflux}, boilup={_fixed_boilup}) -- "
                  f"skipping the automated search, evaluating this one "
                  f"point directly (still a real, fully-simulated trial, "
                  f"not a shortcut).")
            _trial, _vap, _liq = rect._trial_column(_fixed_reflux, _fixed_boilup)
            _y = rect._massfrac(_vap)
            _x = rect._massfrac(_liq)
            rect.reflux = _fixed_reflux
            rect.boilup = _fixed_boilup
            rect.achieved_y_top = _y
            rect.achieved_x_bot = _x
            rect.composition_converged = (
                abs(_y - rect.y_top_target) < 0.02
                and abs(_x - rect.x_bot_target) < 0.001
            )
            # Same real-object adoption _solve_composition_targets() itself
            # does for its winning grid point -- see rectification_column.py.
            rect.stages = _trial.stages
            rect.condenser = _trial.condenser
            rect.reflux_drum = _trial.reflux_drum
            rect.condensate = _trial.condensate
            rect.pump = _trial.pump
            rect.reboiler = _trial.reboiler
            rect.bottoms_split = _trial.bottoms_split
            rect.outs[0].copy_like(_trial.outs[0])
            rect.outs[1].copy_like(_trial.outs[1])
            # CRITICAL FIX, confirmed via a real hang + full traceback:
            # RectificationColumn._run() checks `if self._specifications:
            # self.run()` -- and self.run() re-executes the REGISTERED
            # specification (_solve_composition_targets, the full grid
            # search), unconditionally, every single time _run() is
            # called. That happens automatically, many times, during
            # BioSTEAM's own system-level recycle convergence -- NOT just
            # once at construction. Without this, the manually-adopted
            # fixed point above only survives until the very next system
            # iteration, at which point the expensive search silently
            # restarts and (given the confirmed chaotic response surface)
            # can land on a numerically extreme trial point that hangs
            # scipy's quad() computing a heat-capacity integral -- exactly
            # what a live run showed via a forced stack-trace dump.
            # Clearing _specifications makes _run() fall through to
            # super()._run() instead -- the normal, cheap, NON-searching
            # rigorous MESH simulate at whatever reflux/boilup are
            # currently set (the fixed point adopted above), every time.
            rect._specifications = []
        else:
            # Explicit, widened bounds for this first real-scale attempt.
            # DISCLOSED GUESS, not a validated choice: the class's own
            # defaults (reflux_bounds=(0.5,12.0), boilup_bounds=(0.5,12.0),
            # n_coarse=5) were sized for the file's own small placeholder
            # smoke-test streams. The exact same class of failure just
            # happened with BeerStripperColumn's default boilup_bounds being
            # too narrow for this system's real production-scale flows --
            # widening these preemptively rather than waiting to rediscover
            # the same lesson a third time. If this still doesn't bracket the
            # targets, widen further based on where rect.reflux/rect.boilup
            # land relative to these bounds (printed below).
            rect._solve_composition_targets(
                reflux_bounds=(0.5, 20.0), boilup_bounds=(0.5, 20.0),
                n_coarse=7, n_refine=7,
            )
        two_feed_composition_converged = rect.composition_converged
        print(f"  Two-feed column: reflux={rect.reflux:.3f}, "
              f"boilup={rect.boilup:.3f}, achieved y_top="
              f"{rect.achieved_y_top:.4f} (target 0.925), "
              f"achieved x_bot={rect.achieved_x_bot:.6f} (target 0.0005), "
              f"composition_converged={rect.composition_converged}")
        if not rect.composition_converged:
            print("  *** WARNING: two-feed column composition search did "
                  "NOT converge within tolerance (see this function's "
                  "docstring -- a real, disclosed risk for this class near "
                  "the ethanol/water azeotrope, not a code bug). The "
                  "achieved values above are the grid search's best "
                  "attempt, not a validated operating point. Proceeding "
                  "with the splice regardless (no rollback mechanism "
                  "exists in this codebase for a partially-applied "
                  "splice), but treat any resulting MESP as unreliable "
                  "until this is resolved -- check "
                  "result['composition_converged'] before trusting it.")
    else:
        # The original FE.M402 is fully removed (see removed_units below),
        # not repurposed -- the adapter builds its own internal bst.Mixer
        # (rect._mixer) instead, which is what actually closes the
        # mol-sieve recycle loop now.
        rect = RectificationColumnBD(
            'T6_LiveRectification',
            ins=[stripper.outs[0], u401_reject],
            outs=('T6_live_rect_overhead', 'T6_live_rect_bottoms'),
        )

    # --- rewire downstream consumers to the new units' real outputs -------
    _rewire(old_stillage, stripper.outs[1], 'stillage (D402 -> P402 -> S401)')
    _rewire(old_rect_overhead, rect.outs[0], 'rectification overhead (D403 -> H402)')
    _rewire(old_rect_bottoms, rect.outs[1], 'rectification bottoms (D403 -> P403 -> PWC)')

    # Only checkable now -- it becomes true as a RESULT of the rewire above.
    stillage_loop_ok = _verify_stillage_loop_closed(FE, stripper, report)

    # --- Task 3: replace PastPump/PastHX's generic utility duty with the
    # real Kubis mechanism -- clean steam generated from THIS rect
    # instance's own real condenser duty (not a copy, not a fallback) -----
    slurry_live = FE.PastPump.ins[0]
    old_past_hx_outlet = FE.PastHX.outs[0]  # currently feeds PastTank1

    # --- RECYCLED-WATER PREHEATER (ADDED 2026-12-01, approved by Kay Glass) ---
    # Wiring only, Kubis layout. Kubis et al. (2023) Fig. 1 and his Aspen
    # Scenario II file: the WHOLE pasteurized slurry leaving the hold tanks
    # heats the slurry-making water from 33 to 50 C, and that water goes to
    # the slurry mixer. In the Aspen file the exchanger is a rating block, B65,
    # fed by duplicates of the slurry (B66: 104, 105 C) and the water (B67:
    # WATER1, 33 C); B65 gives slurry out 93.2 C (STR97) and water out 50 C
    # (STR98). The process path itself uses separate heaters: PREWARM1
    # (WATER1 -> STR42, 33 -> 50 C, to M1) and PREWARM2 (104 -> 104B, 105 -> 55 C,
    # which also includes the cooling-water duty down to fermentation). Here: PastTank2 -> preheater (hot side) -> R337,
    # and water_for_solids_loading -> preheater (cold side) -> M_slurry.
    # Built with the same class and settings as recovered_steam_train_
    # cornstover.build_recycled_water_preheater (bst.HXprocess, dT=DT_PINCH,
    # T_lim1=T_RECYCLED_WATER_OUT) without its splitter (Fig. 1 shows none;
    # that module's own note says split=1.0 reproduces the figure). Wired
    # BEFORE the steam demand below, so the demand is computed for the slurry
    # made with the 50 C water. Replaces the former unconnected diagnostic
    # T6_LiveFeedwaterPreheater / _Split pair.
    from recovered_steam_train_cornstover import (
        T_RECYCLED_WATER_IN, T_RECYCLED_WATER_OUT, DT_PINCH as _PREHEAT_DT,
    )
    _M_slurry = FE.M_slurry
    _slurry_water = _M_slurry.ins[1]          # the slurry-making water feed
    if _slurry_water.ID != 'water_for_solids_loading' or _slurry_water.source is not None:
        raise RuntimeError(
            f"recycled-water preheater: expected M_slurry.ins[1] to be the "
            f"'water_for_solids_loading' feed, found {_slurry_water.ID!r} "
            f"(source {getattr(_slurry_water.source, 'ID', None)!r})")
    _hot_slurry = FE.PastTank2.outs[0]        # 105 C, currently -> R337
    _slurry_sink = _hot_slurry.sink
    _slurry_sink_idx = list(_slurry_sink.ins).index(_hot_slurry)
    # Kubis Fig. 1 / Aspen WATER1: 33 C (was 55 C, the CBP temperature, in
    # CBP_Modified_Biorefinery.py; that file is not edited -- the feed's
    # temperature is set here only where the preheater exists to heat it).
    _slurry_water.T = T_RECYCLED_WATER_IN
    # Cost basis (disclosed, not changed): the preheater is costed with
    # BioSTEAM's default HXprocess correlation (floating head, carbon steel,
    # heuristic U). Kubis costs a spiral plate exchanger instead
    # (TEA_Economics CAPEX row 37: 110 m2, 122,500 USD purchase, 2004 basis,
    # factor 1.8), which this model's other code assigns to the turbine-exhaust
    # exchanger. Which item that Kubis line belongs to is still open.
    fw_hx = bst.HXprocess(
        'T6_LiveFeedwaterPreheater', ins=(None, None),
        outs=('T6_LiveFeedwaterPreheater_slurry_out',
              'T6_LiveFeedwaterPreheater_water_out'),
        dT=_PREHEAT_DT, T_lim1=T_RECYCLED_WATER_OUT)
    # Each downstream slot is replaced IN PLACE first, then the old stream is
    # docked on the preheater. Docking first would undock it from a unit
    # whose inlet list can shrink (a Mixer such as M_slurry), shifting the
    # other inlets. This keeps M_slurry's (feed, water) order, which its
    # specification unpacks, and every other inlet of the slurry's sink.
    _slurry_sink.ins[_slurry_sink_idx] = fw_hx.outs[0]
    fw_hx.ins[0] = _hot_slurry
    _M_slurry.ins[1] = fw_hx.outs[1]
    fw_hx.ins[1] = _slurry_water

    # Keep the water FEED sized on every run. M_slurry's own specification
    # (CBP_Modified_Biorefinery.py, _set_solids_loading_water) now writes the
    # preheater's outlet, not the feed, so the feed (which carries the water
    # price) would otherwise stay at its build-time flow. Same formula as
    # that specification; no new parameter.
    def _size_recycled_water():
        _feed = _M_slurry.ins[0]
        _dry = _feed.F_mass - _feed.imass['Water']
        _slurry_water.imass['Water'] = _dry / _M_slurry.solids_loading - _feed.F_mass
    fw_hx.add_specification(_size_recycled_water, run=True)
    fw_hx.simulate()
    _M_slurry.simulate()
    print(f"  [recycled-water preheater] {_slurry_water.F_mass:,.0f} kg/hr water "
          f"{_slurry_water.T - 273.15:.1f} -> {fw_hx.outs[1].T - 273.15:.1f} C; "
          f"slurry {_hot_slurry.T - 273.15:.1f} -> {fw_hx.outs[0].T - 273.15:.1f} C "
          f"-> {_slurry_sink.ID}; slurry to pasteurization now "
          f"{slurry_live.T - 273.15:.1f} C")
    feedwater_preheater_units = [fw_hx]
    feedwater_preheater_report = {
        'water_kg_hr': _slurry_water.F_mass,
        'water_in_T_C': _slurry_water.T - 273.15,
        'water_out_T_C': fw_hx.outs[1].T - 273.15,
        'slurry_out_T_C': fw_hx.outs[0].T - 273.15,
        'duty_kJ_per_hr': fw_hx.outs[1].H - fw_hx.ins[1].H,
    }

    print(f"\n  Pasteurization: real live slurry feed "
          f"{slurry_live.ID}, {slurry_live.F_mass:,.0f} kg/hr")

    # rect.condenser is only populated after rect's own .simulate()/
    # _solve_composition_targets() has run at least once -- force that
    # here rather than assuming the system resimulate below will have run
    # it first (order matters: this pasteurization splice needs Q before
    # the final resimulate, not after). For the two-feed path this is
    # already guaranteed by the explicit widened-bounds call made above,
    # so this only ever fires for the single-feed adapter path.
    if getattr(rect, 'condenser', None) is None:
        rect._solve_composition_targets()

    # FIXED: this ethanol-balance diagnostic previously ran immediately
    # after construction, BEFORE rect (or rect._D, for the single-feed
    # path) had ever been simulated -- meaning ins/outs were still at
    # their initial zero-flow state and always printed "in 0 kg/hr, out
    # 0 kg/hr, net +0", which looked like a real problem but wasn't one
    # (confirmed live: a real run's y_top/x_bot came out correct despite
    # this misleading zero). Moved here, after the solve above is
    # guaranteed to have run, so it reports the column's real state.
    if not use_two_feed_column:
        _report_split('Rectification column (single-feed)', rect._D.ins, rect._D.outs,
                      overhead=rect._D.outs[0])
    else:
        _report_split('Rectification column (two-feed)', rect.ins, rect.outs,
                      overhead=rect.outs[0])

    if use_two_feed_column:
        # RectificationColumn's condenser is a real bst.HXprocess -- it has
        # NO .Q attribute (confirmed directly against rectification_
        # column.py's own smoke test, which computes duty as an enthalpy
        # difference instead: condenser.outs[0].H - condenser.ins[0].H on
        # the vapor side, matched by the water side per its own real energy
        # balance). Using rect.condenser.Q here would raise AttributeError.
        Q_recovered = abs(rect.condenser.outs[0].H - rect.condenser.ins[0].H)
    else:
        Q_recovered = abs(rect.condenser.Q)
    print(f"  Tier B condenser duty available for recovery: "
          f"{Q_recovered:,.0f} kJ/hr")

    # --- DEMAND-FIRST RECOVERED STEAM (patched) -------------------------
    # The pasteurization demand is computed BEFORE any steam is generated,
    # and the condenser duty is transferred to the water through a real
    # exchanger energy balance rather than bought from a utility. See
    # steam_generating_condenser_cornstover.py and
    # recovered_steam_train_cornstover.py for the full rationale and for the
    # two constraints this ordering exists to satisfy.
    feed_pump = build_pasteurization_feed_pump(slurry_live, ID='T6_LivePastFeedPump')
    feed_pump.simulate()

    _use_recovered_steam = not use_two_feed_column
    if _use_recovered_steam:
        from recovered_steam_train_cornstover import (
            required_recovered_steam_flow, build_recovered_steam_heater,
            _compressed_steam_seed, P_PASTEURIZATION_ATM, ETA_ISENTROPIC,
            T_RECYCLED_WATER_IN,
        )
        from steam_generating_condenser_cornstover import (
            install_steam_generating_condenser,
        )

        # 1. DEMAND. A seed at the compressor's real outlet state, derived by
        #    compressing saturated 1 atm steam rather than hardcoded.
        _seed = _compressed_steam_seed('T6_Live')
        required_steam_flow = required_recovered_steam_flow(
            _seed, feed_pump.outs[0])
        print(f"  [recovered steam] pasteurization demand = "
              f"{required_steam_flow:,.1f} kg/hr "
              f"(supply-sized would have been "
              f"{Q_recovered / 2.4e3:,.0f} kg/hr order-of-magnitude)")

        # 2. Clean water fixed to that demand, with a real source so it is
        #    registered as a system feed.
        _process_water = bst.Stream(
            'T6_live_process_water', Water=required_steam_flow,
            units='kg/hr', T=T_RECYCLED_WATER_IN, P=101325.)
        _fw_pump = bst.units.Pump(
            'T6_LiveCleanSteamFeedPump', ins=_process_water,
            outs='T6_live_process_water_pumped', P=101325.)
        _fw_pump.simulate()

        # Price this water like any other process water. The PWC scans for
        # unpriced pure-water feeds ONCE and caches the list
        # (biosteam/facilities/_process_water_center.py:145-148), so a
        # stream created after that first scan is invisible to it -- which
        # is why the accounting check reported T6_live_process_water as
        # "fresh but not cached". Registering it here makes the PWC draw it
        # at FE.PWC.process_water_price (Kubis OPEX!B25, 2019 basis, set at
        # cbp_etj_biorefinery_cornstover_kubis.py:827). No price is
        # hardcoded.
        _pwc = getattr(bst.main_flowsheet.unit, 'PWC', None)
        if _pwc is None:
            print("  [recovered steam] WARNING: no PWC on the flowsheet, so "
                  "the clean-steam feedwater stays UNPRICED. Check this "
                  "before trusting the MESP.")
            _water_priced = False
        else:
            if _pwc.process_water_streams is None:
                _pwc.process_water_streams = bst.get_fresh_process_water_streams()
            if not any(s is _process_water
                       for s in _pwc.process_water_streams):
                _pwc.process_water_streams.append(_process_water)
            _water_priced = True
            print(f"  [recovered steam] {_process_water.ID} "
                  f"({_process_water.F_mass:,.0f} kg/hr) registered with "
                  f"{_pwc.ID} at "
                  f"{getattr(_pwc, 'process_water_price', float('nan')):.6g} "
                  f"USD/kg")

        # The feedwater pump is a REAL unit and must join the system's unit
        # list. The steam-generating condenser does NOT: it is an auxiliary
        # of rect._D, which is already added via rect_units.
        _steam_source_units = [_fw_pump]

        # 3. THE LINKAGE. rect._D is the real BinaryDistillation;
        #    rect.condenser is only a _CondenserProxy (adapter :211).
        _sgc = install_steam_generating_condenser(rect._D, _fw_pump.outs[0])
        rect._D.simulate()
        # Refresh the adapter's proxy so rect.condenser reflects the new unit.
        try:
            rect.simulate()
        except Exception as _e:
            print(f"  [recovered steam] NOTE: rect.simulate() after the swap "
                  f"raised {_e!r}; rect._D was simulated directly.")

        steam_compressor = bst.units.IsentropicCompressor(
            'T6_LiveSteamRec_Compressor', ins=_sgc.outs[1],
            outs='T6_LiveSteamRec_compressed_steam',
            P=P_PASTEURIZATION_ATM * 101325., eta=ETA_ISENTROPIC, vle=True)
        steam_compressor.simulate()

        # DOCUMENTED DIFFERENCE FROM KUBIS (2026-12-03, decided by Kay Glass; no
        # code change). Kubis injects the recovered steam directly into the
        # slurry: Kubis & Lynd 2023, Sustainable Energy Fuels 7, p. 3844
        # ("Injection of the steam generated by condensing distillation vapor
        # ... was the primary supply of heat"); Aspen Scenario II block INJ mixes
        # slurry STR57 (394,009 kg/h, 50.5 C) with steam STR87 (33,681 kg/h,
        # 122.7 C, 1.2 atm) into CHARGE (427,690 kg/h, 103.2 C; Material sheet
        # of Kubis_et_al_stream_summary_from_Aspen_-_scenario_2.xlsx). This model
        # heats the slurry indirectly (bst.HXprocess below): the slurry is not
        # diluted by the steam water, and the condensate
        # (T6_LivePastSteamHX_condensate, ~35,600 kg/h) leaves the plant while
        # the same amount of clean water is drawn through the PWC. Kept on
        # purpose: it is a difference in how the heat transfer and the dilution
        # are modelled, the effect is minor, and direct injection (or returning
        # the condensate) would add a recycle that slows convergence and
        # lengthens uncertainty-analysis runs.
        steam_hx = build_recovered_steam_heater(
            steam_compressor.outs[0], feed_pump.outs[0],
            ID='T6_LivePastSteamHX')

        # ADDED 2026-12-01 (approved by Kay Glass): re-size the pasteurization
        # steam on every run. The demand above is computed once, at build
        # time, so in a re-simulation with a different slurry (e.g. an
        # uncertainty sample changing the stover flow or the solids loading)
        # the steam stayed fixed and the slurry left this heater below 105 C.
        # Same calculation as at build (required_recovered_steam_flow on the
        # same compressed-steam seed), now on the heater's live slurry inlet;
        # no new parameter. It is a specification on this heater, the unit
        # the slurry pump feeds directly, so the slurry is current whatever
        # position the system path gives the steam train.
        # The steam train is carried forward here as well, because the system
        # does not do it: the steam-generating condenser is an AUXILIARY of
        # rect._D, not a system unit, so the clean-water pump's outlet and the
        # compressor's inlet both end at a unit outside the system graph; no
        # recycle links the column to this heater, and the condenser only
        # boils the water in rect._D's design step (after the heater has run).
        # Without this, the heater received stale steam (the build-time flow
        # before 2026-12-01; measured: stover +10% -> 99.7 C). So: the clean
        # water is set to the demand and its pump re-run; the condenser's
        # steam outlet is rebuilt from that water as saturated vapour at the
        # condenser's steam pressure, exactly as
        # SteamGeneratingCondenser._design does when its duty suffices
        # (copy_like, P_steam, vle(V=1.0)); the condenser recomputes it, and
        # records any shortfall, at the system's design step; the compressor
        # is re-run. A shortfall is NOT caught here: the steam train and the
        # heater then report the full demand (compressor power, 105 C) for
        # that run. It is flagged by _sgc.shortfall and by the existing
        # guard (assert_water_side_current), which runs at build and in the
        # 2026-11-09 splices, not per uncertainty sample.
        def _resize_pasteurization_steam():
            _demand = required_recovered_steam_flow(_seed, steam_hx.ins[1])
            _process_water.imass['Water'] = _demand
            _fw_pump.run()
            _steam_out = _sgc.outs[1]
            _steam_out.copy_like(_fw_pump.outs[0])
            _steam_out.P = _sgc.P_steam
            _steam_out.vle(V=1.0, P=_sgc.P_steam)
            steam_compressor.run()

        steam_hx.add_specification(_resize_pasteurization_steam, run=True)
        steam_hx.simulate()

        # The water-side train MUST be simulated after the column; this
        # raises if any unit on the steam path ran against a stale state.
        _sgc.assert_water_side_current()

        print(f"  [recovered steam] condenser duty "
              f"{(_sgc.Q_residual - _sgc.Q_to_water) / 1e6:,.3f} GJ/hr; "
              f"to water {_sgc.Q_to_water / 1e6:,.3f}; residual to cooling "
              f"{_sgc.Q_residual / 1e6:,.3f}; shortfall "
              f"{_sgc.shortfall / 1e6:,.3f}; approach "
              f"{_sgc.approach_K:+.2f} K")
        print(f"  [recovered steam] compressor {steam_compressor.outs[0].T - 273.15:.2f} C, "
              f"{steam_compressor.power_utility.rate:,.1f} kW "
              f"(was ~1,282 kW supply-sized)")
        print(f"  [recovered steam] pasteurization heater heat_utilities = "
              f"{steam_hx.heat_utilities} (empty = no utility steam bought)")
        report['tier_b_recovered_steam'] = {
            'required_steam_flow_kg_hr': required_steam_flow,
            'Q_to_water_kJ_per_hr': _sgc.Q_to_water,
            'Q_residual_kJ_per_hr': _sgc.Q_residual,
            'shortfall_kJ_per_hr': _sgc.shortfall,
            'approach_K': _sgc.approach_K,
            'compressor_kW': steam_compressor.power_utility.rate,
            'condenser_area_ft2': _sgc.design_results.get('Area'),
            'process_water_kg_hr': _process_water.F_mass,
            'process_water_priced': _water_priced,
            'condensate_loop_closed': False,
        }
    else:
        # Two-feed path: RectificationColumn's condenser is a real
        # bst.HXprocess, not a BinaryDistillation auxiliary HXutility, so the
        # steam-generating swap does not apply. Original behaviour, stated
        # plainly rather than silently.
        print("  [recovered steam] SKIPPED: use_two_feed_column=True uses an "
              "HXprocess condenser, which this patch does not handle. Falling "
              "back to the ORIGINAL supply-sized generate_clean_steam(), "
              "which buys its duty from a utility.")
        clean_steam = generate_clean_steam(Q_recovered, ID='T6_live_clean_steam')
        _steam_source_units = [clean_steam.source]
        steam_compressor = compress_clean_steam(clean_steam, ID_prefix='T6_LiveSteamRec')
        steam_compressor.simulate()
        steam_hx, required_steam_flow = build_pasteurization_steam_heater(
            steam_compressor.outs[0], feed_pump.outs[0], ID='T6_LivePastSteamHX',
        )
    # --- end demand-first recovered steam -------------------------------
    print(f"  Live pasteurization steam heater: required steam flow = "
          f"{required_steam_flow:,.0f} kg/hr; slurry out T = "
          f"{steam_hx.outs[1].T-273.15:.1f} C")

    # Feedwater preheater: CHANGED 2026-12-01 -- no longer a diagnostic. It is
    # wired into the plant above (Kubis layout), before the steam demand is
    # computed; see 'RECYCLED-WATER PREHEATER' there.

    _rewire(old_past_hx_outlet, steam_hx.outs[1], 'pasteurized slurry (PastHX -> PastTank1)')

    result = {'applied': True, 'stripper': stripper, 'rect': rect,
              'co2_loop': co2_loop, 'P_final': P_final}
    report['tier_b_live_splice_pasteurization'] = {
        'Q_recovered_kJ_per_hr': Q_recovered,
        'required_steam_flow_kg_hr': required_steam_flow,
        'pasteurized_slurry_T_C': steam_hx.outs[1].T - 273.15,
        'feedwater_preheater': feedwater_preheater_report,
    }

    if run_resimulate:
        removed_units = [FE.D402, FE.M402, FE.D403, FE.PastPump, FE.PastHX]
        if use_two_feed_column:
            # RectificationColumn IS itself a real bst.Unit (a
            # bst.MESHDistillation subclass) -- unlike RectificationColumnBD,
            # there's no internal _mixer/_D pair to add separately. Its two
            # feed stages are handled internally by the real MESH cascade,
            # not by a separate live Mixer unit.
            rect_units = [rect]
        else:
            # rect wraps TWO real bst.Unit objects internally --
            # rect._mixer (replaces M402, now required for the mol-sieve
            # recycle loop to actually reconverge -- see the LIVE-RECYCLE
            # FIX in rectification_column_binarydistillation_adapter.py)
            # and rect._D (the BinaryDistillation itself). rect itself is
            # a plain Python wrapper, NOT a bst.Unit -- both real units
            # need to be in the system's unit list, not just one.
            rect_units = [rect._mixer, rect._D]
        added_units = (
            (list(co2_loop.units) if co2_loop is not None else [])
            + ([P_final] if P_final is not None else [])
            + [stripper] + rect_units
            + _steam_source_units + [steam_compressor, feed_pump, steam_hx]
            + feedwater_preheater_units
        )

        try:
            _resimulate_with_replaced_units(pellet_result, removed_units, added_units)
            result['resimulate_ok'] = True
            print("  [Tier B live splice] Full system re-simulation: SUCCESS")
        except Exception as e:
            result['resimulate_ok'] = False
            result['resimulate_error'] = repr(e)
            print(f"  [Tier B live splice] Full system re-simulation FAILED "
                  f"(reported honestly, not hidden): {e!r}")
    else:
        result['resimulate_ok'] = None

    # --- report Tier B's own real physics, regardless of resim outcome ---
    # (rect.condenser is already populated -- forced above, before the
    # pasteurization splice needed the condenser duty -- so nothing extra
    # to trigger here.)
    if getattr(rect, 'condenser', None) is not None:
        if use_two_feed_column:
            # Same reason as the Q_recovered branch above: HXprocess has
            # no .Q attribute.
            _condenser_Q = rect.condenser.outs[0].H - rect.condenser.ins[0].H
        else:
            _condenser_Q = rect.condenser.Q
    else:
        _condenser_Q = None

    result['composition_converged'] = two_feed_composition_converged
    report['tier_b_live_splice'] = {
        'applied': True,
        'stillage_loop_ok': stillage_loop_ok,
        'resimulate_ok': result.get('resimulate_ok'),
        'achieved_y_top': getattr(rect, 'achieved_y_top', None),
        'achieved_x_bot': getattr(rect, 'achieved_x_bot', None),
        'composition_converged': getattr(rect, 'composition_converged', None),
        'condenser_Q_kJ_per_hr': _condenser_Q,
        'pasteurization': report.get('tier_b_live_splice_pasteurization'),
    }
    return result
