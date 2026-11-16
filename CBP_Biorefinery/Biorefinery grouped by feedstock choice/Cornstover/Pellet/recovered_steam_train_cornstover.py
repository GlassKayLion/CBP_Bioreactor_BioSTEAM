"""
Demand-first recovered-steam train for the corn stover CBP-ETJ model.

WHAT THIS REPLACES AND WHY
--------------------------
The live splice currently runs (tier_b_live_splice_cornstover.py:1074-1117)::

    Q_recovered   = abs(rect.condenser.outs[0].H - rect.condenser.ins[0].H)
    clean_steam   = generate_clean_steam(Q_recovered, ...)      # SUPPLY-sized
    steam_compressor = compress_clean_steam(clean_steam, ...)
    feed_pump     = build_pasteurization_feed_pump(slurry_live, ...)
    steam_hx, required_steam_flow = build_pasteurization_steam_heater(
        steam_compressor.outs[0], feed_pump.outs[0], ...)

Three defects, all confirmed by reading the shared modules:

1. `clean_steam_generator.generate_clean_steam` (:97-111, :122-124) builds a
   standalone `bst.HXutility` over a fresh water stream and scales the flow
   until it absorbs `Q_recovered`. An `HXutility` BUYS its duty, so the
   condenser duty is used only as a number to size the flow while the energy
   comes from purchased utility steam -- and the rectification condenser
   separately dumps its real duty to cooling water.

2. The flow is scaled to the available SUPPLY, not to the pasteurization
   DEMAND. Hence ~86,220 kg/hr generated against a ~33,182 kg/hr requirement,
   and a compressor sized ~1,282 kW instead of ~493 kW.

3. `pasteurization_steam_heater.build_pasteurization_steam_heater` (:242-243)
   does::

       hot = compressed_steam_stream.copy(ID=f'{ID}_steam_in')
       hot.F_mass = required_steam_flow_kg_hr

   It copies the hot stream AND overwrites the copy's flow. So the real
   compressed-steam stream has no sink, and the heater fabricates its own
   steam mass. The model therefore buys steam it never uses and uses steam it
   never buys.

Net effect: the plant pays twice and recovers nothing, which is the bulk of
the ~$6.31M/yr (~$0.1058/gal) identified in the heat-recovery finding.

WHAT THIS DOES INSTEAD
----------------------
Inverts the order so the DEMAND is known first, then supplies it by an actual
thermal linkage:

    1. required_recovered_steam_flow(...)  -- threshold bisection, on COPIES
    2. feedwater pump, flow fixed to that demand
    3. SteamGeneratingCondenser installed on the column: the condenser duty
       boils the feedwater directly; only the surplus goes to cooling water
    4. compressor at the shared module's own 1.2 atm / eta 0.75
    5. a Cornstover-local HXprocess heater fed the REAL compressed stream

Per the owner's instruction -- "No crediting, actual linkage. Remember we're
doing UA on this. It has to be rigorous." -- no duty is booked as a credit.

WHY THIS FILE EXISTS AT ALL (project convention)
------------------------------------------------
The shared Poplar modules are not edited: `clean_steam_generator.py`,
`pasteurization_steam_heater.py`, `feedwater_preheater.py`,
`steam_recovery_compressor.py`, `cellulosic_tea_etj.py`. Defect 3 lives in a
shared file, so the heater is rebuilt here rather than patched there. Every
constant is imported from the shared modules so nothing can drift.

A NOTE ON THE BISECTION
-----------------------
The threshold bisection below is a faithful re-implementation of
`pasteurization_steam_heater.build_pasteurization_steam_heater`'s solver,
including its reason for not using brentq, quoted from its own :197-215::

    "Because T_lim1=T_PAST_K clips the cold-side outlet at exactly the
    target, T_out(m) is monotonically increasing for m below the
    physically-required flow and then EXACTLY FLAT (== T_PAST_K, not just
    close) for any m above it ... A root-find on T_out(m) - T_PAST_K
    therefore has an entire flat plateau of exact zeros, and
    scipy.optimize.brentq -- which special-cases an exact-zero endpoint --
    was empirically found to just return whichever endpoint of the search
    bracket happened to land in that plateau."

It is re-implemented rather than called because that function's :244 is
`cold = slurry_stream` -- the real stream, not a copy -- so calling it merely
to harvest the flow number would dock the live slurry into a throwaway
HXprocess. Every trial here uses copies.
"""

import os
import sys

import biosteam as bst

from steam_generating_condenser_cornstover import (
    install_steam_generating_condenser,
)

__all__ = (
    'required_recovered_steam_flow',
    'build_recycled_water_preheater',
    'build_recovered_steam_heater',
    'wire_recovered_steam_train',
)


def _shared(module_filename, unique_tag):
    """
    Load a shared module by absolute path, searching this file's own
    directory first and then sys.path -- the same search order as
    `tier_b_live_splice_cornstover._load_local_module` (:272-312).

    Like that function, this does NOT register the module in ``sys.modules``;
    its docstring is explicit that it "bypass[es] sys.modules entirely", and
    writing there would reintroduce exactly the stale-shadowing problem it
    exists to avoid.

    SIDE EFFECT, disclosed: importing ``pasteurization_steam_heater.py``
    executes its module-level ``sys.path.insert(0, <parent dir>)`` (:132) and
    its ``from parameters import T_PAST_C, P_PAST_ATM`` (:133). So merely
    importing THIS module mutates ``sys.path``. That is inherited from the
    shared module, not introduced here, but it is global state and callers
    should know.
    """
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, module_filename)
    if not os.path.isfile(path):
        path = None
        for entry in sys.path:
            candidate = os.path.join(entry, module_filename)
            if os.path.isfile(candidate):
                path = candidate
                break
        if path is None:
            raise FileNotFoundError(
                f"{module_filename} not found in {here} or on sys.path."
            )
    spec = importlib.util.spec_from_file_location(unique_tag, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_compressor_mod = _shared('steam_recovery_compressor.py', '_rst_compressor')
#: 1.2 atm -- steam_recovery_compressor.py:116, from Kubis et al. (2023),
#: Sustainable Energy & Fuels 7, 3842-3852, p. 3843-3844.
P_PASTEURIZATION_ATM = _compressor_mod.P_PASTEURIZATION_ATM
#: 0.75 -- steam_recovery_compressor.py:117, same source.
ETA_ISENTROPIC = _compressor_mod.ETA_ISENTROPIC

_heater_mod = _shared('pasteurization_steam_heater.py', '_rst_heater')
#: 378.15 K (105 C) -- Cornstover/parameters.py:171 via
#: pasteurization_steam_heater.py:140.
T_PAST_K = _heater_mod.T_PAST_K
#: 1.2 atm in Pa -- Cornstover/parameters.py:172 via :141.
P_PAST_PA = _heater_mod.P_PAST_PA
#: 5.0 K counter-current pinch -- pasteurization_steam_heater.py:142.
DT_PINCH = _heater_mod.DT_PINCH

#: Clean steam is produced at 1 atm, matching
#: clean_steam_generator.P_LOW_DEFAULT_ATM = 1.0.
P_CLEAN_STEAM_PA = 101325.0


def _compressed_steam_seed(ID_prefix, seed_flow_kg_hr=1000.0):
    """
    A throwaway stream carrying the compressor's real outlet STATE
    (composition, T, P, phase), for the bisection to rescale copies of.

    The state is derived by compressing saturated 1 atm steam at the shared
    module's own ``P_PASTEURIZATION_ATM``/``ETA_ISENTROPIC`` rather than
    asserting a temperature, so it cannot drift from the real train. The
    flow is arbitrary: :func:`required_recovered_steam_flow` overwrites it on
    every trial copy.

    Everything built here is DISPOSABLE and must not reach the caller's
    flowsheet. An earlier version registered its streams in the main
    flowsheet, and a live run's own accounting check then found
    ``T6_Live_seed_saturated`` (1,000 kg/hr) listed among the plant's
    unpriced pure-water feeds -- a phantom process-water stream that was
    never part of the process. The work is therefore done inside a
    temporary flowsheet, and only an unregistered copy of the result is
    returned.
    """
    _original_flowsheet = bst.main_flowsheet.get_flowsheet()
    _tmp = bst.Flowsheet(f'_sgc_seed_tmp_{ID_prefix}')
    bst.main_flowsheet.set_flowsheet(_tmp)
    try:
        sat = bst.Stream(
            f'{ID_prefix}_seed_saturated', Water=seed_flow_kg_hr,
            units='kg/hr', P=P_CLEAN_STEAM_PA,
        )
        sat.vle(V=1.0, P=P_CLEAN_STEAM_PA)
        trial = bst.units.IsentropicCompressor(
            None, ins=sat, outs=None,
            P=P_PASTEURIZATION_ATM * 101325.0, eta=ETA_ISENTROPIC, vle=True,
        )
        trial.simulate()
        # ID='' keeps the copy out of whichever flowsheet is active.
        seed = trial.outs[0].copy(ID='')
    finally:
        bst.main_flowsheet.set_flowsheet(_original_flowsheet)
    if seed.vapor_fraction < 0.999:
        raise RuntimeError(
            f"The derived compressor-outlet seed is not pure vapor "
            f"(V={seed.vapor_fraction:.4f}) at "
            f"{P_PASTEURIZATION_ATM} atm. A wet seed pins the heater's hot "
            f"inlet to the saturation temperature and the 105 C target "
            f"becomes unreachable; investigate before trusting any sizing."
        )
    return seed


def _trial_slurry_out_T(steam_flow_kg_hr, compressed_steam_stream,
                        slurry_stream):
    """Cold-started HXprocess trial on COPIES. Returns cold-outlet T, K."""
    hot = compressed_steam_stream.copy()
    hot.F_mass = steam_flow_kg_hr
    cold = slurry_stream.copy()
    trial = bst.HXprocess(
        None, ins=(hot, cold), outs=(None, None),
        dT=DT_PINCH, T_lim1=T_PAST_K,
    )
    trial.simulate()
    return trial.outs[1].T


def required_recovered_steam_flow(compressed_steam_stream, slurry_stream,
                                  flow_search_lo=1.0, flow_search_hi=None,
                                  tol_kg_hr=1.0, max_expansions=30):
    """
    Smallest compressed-steam flow (kg/hr) that brings the slurry to
    ``T_PAST_K``. Threshold bisection; see the module docstring on why not
    brentq. Operates entirely on copies.
    """
    if slurry_stream.F_mass <= 0.0:
        raise ValueError(
            f"slurry stream '{slurry_stream.ID}' has zero flow, so no "
            f"pasteurization demand can be computed. Simulate the slurry "
            f"path before sizing the recovered-steam train."
        )
    if compressed_steam_stream.F_mass <= 0.0:
        raise ValueError(
            f"steam stand-in '{compressed_steam_stream.ID}' has zero flow. "
            f"The bisection rescales a COPY of it, so it needs a non-zero "
            f"seed to define composition, T and P."
        )
    if flow_search_hi is None:
        flow_search_hi = max(slurry_stream.F_mass * 2.0, 1.0e6)

    lo, hi = flow_search_lo, flow_search_hi
    reached_lo = _trial_slurry_out_T(lo, compressed_steam_stream,
                                     slurry_stream) >= T_PAST_K
    reached_hi = _trial_slurry_out_T(hi, compressed_steam_stream,
                                     slurry_stream) >= T_PAST_K
    expansions = 0
    while not reached_hi and expansions < max_expansions:
        hi *= 2.0
        reached_hi = _trial_slurry_out_T(hi, compressed_steam_stream,
                                         slurry_stream) >= T_PAST_K
        expansions += 1
    if not reached_hi:
        raise RuntimeError(
            f"No steam flow up to {hi:,.0f} kg/hr brings this slurry to "
            f"{T_PAST_K - 273.15:.1f} C. The slurry flow or inlet "
            f"temperature may be out of range for a single compressed-steam "
            f"stream."
        )
    if reached_lo:
        return lo
    while hi - lo > tol_kg_hr:
        mid = 0.5 * (lo + hi)
        if _trial_slurry_out_T(mid, compressed_steam_stream,
                               slurry_stream) >= T_PAST_K:
            hi = mid
        else:
            lo = mid
    return hi



#: Recycled-water inlet temperature, K (33 C). Kubis et al. (2023) Fig. 1
#: (p.3844) labels this stream "Recycled Water, 5 atm, 33 C".
T_RECYCLED_WATER_IN = 306.15
#: Recycled-water outlet temperature, K (50 C). Fig. 1: "5 atm, 50 C", then
#: into a mixer with "Corn Stover, 1 atm, 25 C" to make "1 atm, 50 C,
#: Slurry". Text, p.3844: "it became necessary to feed the recycled water at
#: 50 C instead of 33 C to reach pasteurization temperature."
T_RECYCLED_WATER_OUT = 323.15
#: Fraction of the pasteurized slurry routed to recycled-water preheating.
#: Kubis p.3844: "roughly a quarter of available heat remaining in the
#: pasteurized, hot corn stover slurry was used in feed water preheating
#: (33 to 50 C) with the remaining heat duty chilled by the cooling tower."
#:
#: The paper gives a fraction of HEAT, not a mass split.
#:
#: IMPORTANT, measured: this split does NOT change the duty. At 0.19, 0.25,
#: 0.50 and 1.00 the duty is 22.2187 GJ/hr and the heat fraction 17.65% --
#: identical to six figures. That is correct HXprocess behaviour, not a bug:
#: `T_lim1` plus a fixed cold-side flow pin the duty, so routing more hot
#: stream only makes it leave warmer (38.12 / 54.23 / 79.67 / 92.35 C) and
#: sends less mass to the cooling tower. An earlier version of this comment
#: called the split "a design variable chosen to reproduce the paper's heat
#: fraction"; it cannot do that, and that claim is withdrawn.
#:
#: So the split is a TOPOLOGY choice, not a calibration. Note that Fig. 1
#: shows no splitter at all -- the whole 1.2 atm / 105 C stream passes
#: through the exchanger and on to fermentation -- so `split=1.0` reproduces
#: the figure exactly and transfers the same heat.
#:
#: Sanity check on the stream assignment, measured on the stub scale
#: (slurry 416,916 kg/hr at 105 C, recycled water 312,687 kg/hr): the preheat
#: moves 22.22 GJ/hr out of 125.9 GJ/hr available in cooling the slurry to
#: 33 C, i.e. 17.7%. That floor is a choice, not a given: measured against
#: cooling to the cold stream's own 50 C exit the fraction is 23.1%, and
#: against 55 C (50 + DT_PINCH, the limit of what this cold stream can
#: absorb) it is 25.4%. Both are "roughly a quarter", so the paper is NOT
#: irreconcilable -- an earlier version of this comment said it was, on the
#: unexamined 33 C floor alone. The paper's own 23.4 MMkcal/hr (97.9 GJ/hr) is the HEATING
#: duty to reach 105 C, not the recoverable heat, so it is not the right
#: denominator and is NOT used as one here.
#:
#: The earlier version of this module preheated the CLEAN-STEAM FEEDWATER
#: instead (~33,000 kg/hr, 2.36 GJ/hr, ~2% of available heat) and could not
#: reconcile the paper at all. Fig. 1 settles the assignment: "Recycled
#: Water" goes 33 -> 50 C and on to the slurry mixer, while "Process Water"
#: reaches the steam generator unpreheated.
SLURRY_SPLIT_TO_PREHEAT = 0.25


def build_recycled_water_preheater(pasteurized_slurry, feedwater,
                                    ID='T6_RecycledWaterPreheater',
                                    T_out=T_RECYCLED_WATER_OUT,
                                    split=SLURRY_SPLIT_TO_PREHEAT,
                                    verbose=True):
    """
    Preheat the RECYCLED WATER from 33 C to 50 C against part of the hot
    pasteurized slurry, per Kubis et al. (2023) p.3844.

    This water is the slurry-making water, NOT the clean-steam feedwater.
    Fig. 1 shows "Recycled Water, 5 atm, 33 C" entering a spiral-plate
    exchanger whose hot side is the 105 C stream leaving the hold tank,
    leaving at "5 atm, 50 C", and joining "Corn Stover, 1 atm, 25 C" at a
    mixer to make "1 atm, 50 C, Slurry". The clean-steam feed is a separate
    stream, "Process Water, 1 atm, 33 C", and is NOT preheated.

    This is not a nicety: "it became necessary to feed the recycled water at
    50 C instead of 33 C to reach pasteurization temperature." The mechanism
    is on the COLD side of pasteurization -- a slurry starting at 50 C rather
    than 33 C needs less steam to reach 105 C, so the recovered steam suffices.

    The hot side is a split of the 105 C pasteurized slurry; the remainder is
    "chilled by the cooling tower" (ibid.), so it is returned as a separate
    outlet for the caller to route there. Kubis used a spiral plate exchanger;
    this uses `bst.HXprocess`, which is what the rest of this model uses, and
    the unit's heat_exchanger_type can be set by the caller if the cost
    correlation matters.

    Parameters
    ----------
    split : float
        Mass fraction of the pasteurized slurry routed to preheating.
        Defaults to ``SLURRY_SPLIT_TO_PREHEAT`` (0.25, the paper's figure);
        see that constant for the disclosed discrepancy with this model's
        scale. ``T_lim1`` clips the feedwater at ``T_out`` regardless, so a
        larger split gives a gentler approach, not a hotter feedwater.

    Returns
    -------
    splitter : bst.Splitter
        ``outs[0]`` to the preheater, ``outs[1]`` to the cooling tower.
    hx : bst.HXprocess
        ``ins[1]``/``outs[1]`` are the feedwater, cold side.
    info : dict
        ``split_used``, ``split_minimum`` (smallest split that reaches
        ``T_out``) and ``split_source``.
    """
    if feedwater.F_mass <= 0.0:
        raise ValueError(
            f"recycled water '{feedwater.ID}' has zero flow; it is the "
            f"slurry-making water, so size it from the slurry before "
            f"building the preheater.")
    if pasteurized_slurry.F_mass <= 0.0:
        raise ValueError(
            f"pasteurized slurry '{pasteurized_slurry.ID}' has zero flow; "
            f"simulate the pasteurization heater first.")

    def _trial_T(split):
        hot = pasteurized_slurry.copy(); hot.F_mass = pasteurized_slurry.F_mass * split
        cold = feedwater.copy()
        tr = bst.HXprocess(None, ins=(hot, cold), outs=(None, None),
                           dT=DT_PINCH, T_lim1=T_out)
        tr.simulate()
        return tr.outs[1].T

    if not 0.0 < split <= 1.0:
        raise ValueError(f"split must be in (0, 1]; got {split!r}.")

    # Threshold bisection for the MINIMUM workable split -- reported, not
    # imposed. Same shape as the steam-flow solve and for the same reason
    # (T_lim1 makes the cold outlet exactly flat at the target above the
    # required split, so a smooth root-find would land anywhere on the
    # plateau).
    lo, hi = 1e-6, 1.0
    if _trial_T(hi) < T_out - 1e-9:
        achieved = _trial_T(hi)
        raise RuntimeError(
            f"Even routing ALL of the pasteurized slurry reaches only "
            f"{achieved - 273.15:.2f} C of feedwater, short of the "
            f"{T_out - 273.15:.1f} C target. Kubis p.3844 needed roughly a "
            f"quarter of it; check the slurry flow and temperature.")
    while hi - lo > 1e-6:
        mid = 0.5 * (lo + hi)
        if _trial_T(mid) >= T_out - 1e-9:
            hi = mid
        else:
            lo = mid
    split_minimum = hi

    if split < split_minimum:
        raise ValueError(
            f"split={split:.4f} is below the minimum {split_minimum:.4f} "
            f"needed to bring the feedwater to {T_out - 273.15:.1f} C at "
            f"this slurry flow and temperature. Kubis p.3844 preheats to "
            f"50 C because the pasteurization target cannot otherwise be "
            f"met, so silently under-preheating is not safe.")

    splitter = bst.units.Splitter(
        f'{ID}_Splitter', ins=pasteurized_slurry,
        outs=(f'{ID}_slurry_to_preheat', f'{ID}_slurry_to_cooling_tower'),
        split=split)
    hx = bst.HXprocess(
        ID, ins=(splitter.outs[0], feedwater),
        outs=(f'{ID}_slurry_out', f'{ID}_feedwater_out'),
        dT=DT_PINCH, T_lim1=T_out)

    # The splitter MUST run first: without it the hot side is empty and the
    # duty below reads 0.00 GJ/hr, which is how this was caught.
    splitter.simulate()
    hx.simulate()
    q_transferred = hx.outs[1].H - hx.ins[1].H
    # "available heat" read as cooling the WHOLE pasteurized slurry to the
    # recycled water's own inlet temperature. Stated explicitly so the
    # denominator can be argued with rather than guessed at.
    _spent = pasteurized_slurry.copy()
    _spent.T = feedwater.T
    q_available = pasteurized_slurry.H - _spent.H
    info = {
        'split_used': split,
        'split_minimum': split_minimum,
        'split_source': ('module default; the paper states no mass split, '
                         'and the split does not change the duty -- see '
                         'SLURRY_SPLIT_TO_PREHEAT'
                         if split == SLURRY_SPLIT_TO_PREHEAT
                         else 'caller-supplied'),
        'duty_kJ_per_hr': q_transferred,
        'heat_available_kJ_per_hr': q_available,
        'heat_fraction_used': (q_transferred / q_available
                               if q_available else float('nan')),
    }
    if verbose:
        print(f"  [recycled water preheater] split {split:.4f} of the "
              f"{pasteurized_slurry.F_mass:,.0f} kg/hr pasteurized slurry to "
              f"preheat {feedwater.F_mass:,.0f} kg/hr of feedwater "
              f"{feedwater.T - 273.15:.1f} -> {T_out - 273.15:.1f} C; "
              f"remainder to the cooling tower")
        print(f"  [recycled water preheater] split source: "
              f"{info['split_source']}; minimum workable split "
              f"{split_minimum:.4f}")
        print(f"  [recycled water preheater] duty "
              f"{info['duty_kJ_per_hr'] / 1e6:,.2f} GJ/hr = "
              f"{info['heat_fraction_used']:.1%} of the "
              f"{info['heat_available_kJ_per_hr'] / 1e6:,.1f} GJ/hr available "
              f"in the pasteurized slurry (Kubis p.3844: 'roughly a quarter')")
    return splitter, hx, info

def build_recovered_steam_heater(compressed_steam_stream, slurry_stream,
                                 ID='T6_RecoveredSteamPastHX'):
    """
    Counter-current heater on the REAL compressed-steam stream.

    Unlike `pasteurization_steam_heater.build_pasteurization_steam_heater`
    (:242-243) this takes ``compressed_steam_stream`` itself as ``ins[0]``
    rather than a rescaled copy, so the stream has a real sink and the mass
    balance closes. Same class and same kwargs as the shared module
    (``dT=DT_PINCH``, ``T_lim1=T_PAST_K``), so the thermal behaviour is
    identical; only the stream identity differs.

    The flow is NOT set here. Size the steam train to
    :func:`required_recovered_steam_flow` first -- that is the whole point of
    the inversion.

    Returns
    -------
    hx : bst.HXprocess
        ``outs[0]`` condensate, ``outs[1]`` pasteurized slurry at 105 C.
    """
    hx = bst.HXprocess(
        ID, ins=(compressed_steam_stream, slurry_stream),
        outs=(f'{ID}_condensate', f'{ID}_pasteurized_slurry'),
        dT=DT_PINCH, T_lim1=T_PAST_K,
    )
    return hx


def wire_recovered_steam_train(column, slurry_stream, ID_prefix='T6_Recovered',
                               feedwater_T=306.15, feedwater_P=None,
                               verbose=True):
    """
    Build the whole demand-first train and install the steam-generating
    condenser on ``column``.

    Order matters and is the inversion this module exists for: the
    pasteurization demand is computed BEFORE any steam is generated.

    Parameters
    ----------
    column : BinaryDistillation
        The rectification column whose condenser duty is to be recovered.
    slurry_stream : Stream
        Pumped slurry to be pasteurized (the feed pump's outlet). Must
        already be simulated, i.e. carry a real flow.
    feedwater_T : float
        Clean makeup water temperature, K. Default 306.15 K (33 C), the
        figure the owner confirmed for the makeup water.
    feedwater_P : float, optional
        Feedwater pump discharge, Pa. Defaults to ``P_PAST_PA`` (1.2 atm) so
        the water side is at the pasteurization pressure; the clean steam
        itself is produced at ``P_CLEAN_STEAM_PA`` (1 atm) to match
        `clean_steam_generator`.

    Returns
    -------
    dict with keys:
        ``required_steam_flow_kg_hr``, ``feedwater``, ``pump``,
        ``condenser``, ``compressor``, ``heater``, ``guarded_units``,
        ``post_column_order``.

        The recycled-water preheater is NOT built here. It sits on the
        slurry-making water, upstream of pasteurization, not on this steam
        train -- see :func:`build_recycled_water_preheater`, which the splice
        calls separately.

    Notes
    -----
    Nothing here is simulated except the throwaway bisection trials. The
    caller must simulate, in this order:

        pump.simulate()
        column.simulate()          # the boil happens in the SUMMARY phase
        compressor.simulate()      # the required post-column pass
        heater.simulate()
        condenser.stamp_downstream(compressor)
        condenser.assert_water_side_current(compressor)

    See constraint (a) in `steam_generating_condenser_cornstover`: the
    auxiliary condenser's `_run` is never called, so the water-side train
    MUST run after the column. The guard enforces it.
    """
    if feedwater_P is None:
        feedwater_P = P_PAST_PA

    # 1. DEMAND FIRST. The bisection needs a seed at the compressor's real
    #    outlet state. That state is SUPERHEATED (~122.6 C at 1.2 atm), not
    #    saturated: a seed flashed with vle(V=1.0, P=1.2 atm) sits at the
    #    1.2 atm saturation point, 105.16 C, and with dT=DT_PINCH the slurry
    #    could then never exceed 100.16 C -- below the 105 C target -- so the
    #    bisection would run away to its expansion limit and raise.
    #    `pasteurization_steam_heater.py:323` hardcodes T=395.73 K for this.
    #    Deriving it by actually compressing saturated 1 atm steam keeps it
    #    self-consistent with the real train and with
    #    steam_recovery_compressor.py's documented 122.59 C.
    seed = _compressed_steam_seed(ID_prefix)
    if verbose:
        print(f"  [recovered steam] seed state derived by compression: "
              f"T={seed.T - 273.15:.2f} C at "
              f"{seed.P / 101325:.2f} atm, phase={seed.phase} "
              f"(steam_recovery_compressor.py documents 122.59 C)")
    required = required_recovered_steam_flow(seed, slurry_stream)
    if verbose:
        print(f"  [recovered steam] pasteurization demand = {required:,.1f} "
              f"kg/hr of steam at {P_PASTEURIZATION_ATM} atm "
              f"(slurry {slurry_stream.F_mass:,.0f} kg/hr, "
              f"{slurry_stream.T - 273.15:.1f} C -> "
              f"{T_PAST_K - 273.15:.1f} C)")

    # 2. Feedwater, fixed to that demand -- constraint (b).
    feedwater = bst.Stream(
        f'{ID_prefix}_clean_water', Water=required, units='kg/hr',
        T=feedwater_T, P=feedwater_P,
    )
    pump = bst.units.Pump(
        f'{ID_prefix}_CleanSteamFeedPump', ins=feedwater,
        outs=f'{ID_prefix}_clean_water_pumped', P=feedwater_P,
    )

    # 3. The actual linkage.
    condenser = install_steam_generating_condenser(
        # No ID= : let install_...() use its f'{column.ID}_condenser'
        # default. Passing column.condenser.ID here handed it the stock
        # auxiliary's bare 'condenser', which is a top-level REGISTERED id for
        # the replacement -- two patched columns then collided in the
        # flowsheet and both answered to the same name.
        column, pump.outs[0],
        steam_ID=f'{ID_prefix}_clean_steam', P_steam=P_CLEAN_STEAM_PA,
        verbose=verbose,
    )

    # 4. Compressor at the shared module's own constants. The PhaseSplitter
    #    that `steam_recovery_compressor.build_steam_recovery_compressor`
    #    uses is omitted for the same reason `compress_clean_steam` omits it
    #    (:136-141): this steam is 100% vapor by construction (V=1.0 from the
    #    condenser's own VLE flash), so a phase split has nothing to do and
    #    raises 'number of phases in feed must equal number of outlets'.
    compressor = bst.units.IsentropicCompressor(
        f'{ID_prefix}_SteamRecCompressor', ins=condenser.outs[1],
        outs=f'{ID_prefix}_compressed_steam',
        P=P_PASTEURIZATION_ATM * 101325.0, eta=ETA_ISENTROPIC, vle=True,
    )

    # 5. The heater, on the real stream.
    heater = build_recovered_steam_heater(
        compressor.outs[0], slurry_stream, ID=f'{ID_prefix}_PastHX',
    )

    if verbose:
        print(f"  [recovered steam] train built: {pump.ID} -> "
              f"{condenser.ID} -> {compressor.ID} -> {heater.ID}")
        print(f"  [recovered steam] simulate pump, column, compressor, "
              f"heater IN THAT ORDER, then call "
              f"condenser.assert_water_side_current(compressor)")

    return {
        'required_steam_flow_kg_hr': required,
        'feedwater': feedwater,
        'pump': pump,
        'condenser': condenser,
        'compressor': compressor,
        'heater': heater,
        # Only units fed DIRECTLY by condenser.outs[1] may be passed to the
        # guard; it refuses anything else. The pump is upstream and the heater
        # is fed by the compressor, so neither belongs here.
        'guarded_units': [compressor],
        # Everything that must be re-simulated after the column, in order.
        'post_column_order': [compressor, heater],
    }
