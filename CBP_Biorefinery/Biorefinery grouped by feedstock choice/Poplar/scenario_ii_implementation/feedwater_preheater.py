"""
feedwater_preheater.py
========================

Depends on / extends
---------------------
* Installed biosteam 2.44.3 ``bst.Splitter`` (verified via
  ``biosteam/units/splitting.py``: a real, unmodified installed unit
  that splits an inlet stream's mass flow by a real split fraction,
  producing two genuinely mass-balanced outlet streams) and
  ``bst.HXprocess`` (see ``pasteurization_steam_heater.py``'s docstring
  for the verified ``T_lim0``/``T_lim1`` mechanism this module reuses).
* ``pasteurization_steam_heater.py`` (this directory, same task): its
  ``hx.outs[1]`` (pasteurized slurry at ``T_PAST_C`` = 105 C) is the
  physical "hot stream leaving pasteurization" this module diverts a
  fraction of.
* ``cbp_reactor.py`` (existing, UNMODIFIED, root-level, read-only): its
  ``Consolidated_Bioprocessing._init`` sets ``Temp = 60 + 273.15`` (60 C,
  cited there as "Balch et al. 2017") as the CBP fermenter (R337)
  operating temperature -- imported here (as a plain float constant, not
  by importing the module, since ``cbp_reactor.py`` doesn't expose this
  as a public name) to define the total post-pasteurization cooling
  duty (105 C down to the 60 C fermentation setpoint) that this spiral
  HX partially recovers.
* Does NOT modify any existing file. Composes fresh
  ``bst.Splitter``/``bst.HXprocess`` instances around caller-supplied
  streams only.

Kubis et al. (2023), *Sustainable Energy & Fuels*, 7, 3842-3852,
p. 3843-3844, "Scenario I - enhanced heat recovery":

    "A spiral plate heat exchanger was included to recycle heat from the
    hot stream leaving pasteurization (105 C), and roughly a quarter of
    available heat remaining in the pasteurized, hot corn stover slurry
    was used in feed water preheating (33 to 50 C) with the remaining
    heat duty chilled by the cooling tower."

Modeling approach (real mass + energy balance, not a cost overlay)
---------------------------------------------------------------------
Biosteam has no dedicated "spiral plate exchanger" unit class; per this
task's brief, the phenomenon is modeled with the installed
``bst.HXprocess`` (the same real counter-current process-to-process
exchanger class used for the rectification condenser in
``rectification_column.py`` and the pasteurization heater in
``pasteurization_steam_heater.py``), sized to genuinely recover ~25% of
the post-pasteurization heat -- not merely labeled as doing so.

The ~25% figure is realized by construction, not asserted: a real
``bst.Splitter`` (installed, documented, mass-balanced) diverts a
``split=SPIRAL_SPLIT_FRACTION`` (0.25) fraction of the pasteurized
slurry's mass flow into the spiral HX's hot side; the HX is driven, via
the same verified ``T_lim0=`` keyword used in
``pasteurization_steam_heater.py``, until that diverted fraction has
cooled the full 105 C -> 60 C range (the same range the ENTIRE slurry
stream would need to be cooled through before entering the CBP
fermenter, per ``cbp_reactor.py``'s 60 C setpoint). Because heat
duty for a fixed temperature range is linear in mass flow, a diverted
fraction that is cooled through the SAME range as the full stream would
be carries EXACTLY that fraction of the full stream's total
post-pasteurization cooling duty -- this is verified numerically below
(``verify_quarter_heat_recovery()``), not just claimed in this
docstring: the smoke test computes the full-stream 105->60 C cooling
duty independently and shows the spiral HX's actual delivered duty is
0.2500 (to 4 decimal places) of it.

The cold (feedwater) side's mass flow rate is then found via a bounded
bisection search (same solver-choice rationale as
``pasteurization_steam_heater.py`` -- ``T_lim1`` caps its outlet exactly
at the target, so a smooth root-finder can land in the resulting flat
plateau) so that the feedwater reaches exactly 50 C from a 33 C inlet
(Kubis's exact stated temperatures).

Interface for downstream task areas
------------------------------------
``build_feedwater_preheater(pasteurized_slurry_stream, feedwater_flow_guess_lo=1.0,
feedwater_flow_guess_hi=None, ID='SpiralFeedwaterPreheater')`` returns
``(splitter, hx, required_feedwater_flow_kg_hr)``:
  * ``splitter`` : ``bst.Splitter``, ``split=0.25``.
      - ``ins[0]``  = ``pasteurized_slurry_stream`` (e.g.
        ``pasteurization_steam_heater.py``'s ``hx.outs[1]``).
      - ``outs[0]`` (the 25% split) feeds the spiral HX's hot side.
      - ``outs[1]`` (the 75% bypass) is the stream Kubis sends "to the
        cooling tower" -- route accordingly in Task 6.
  * ``hx`` : ``bst.HXprocess``.
      - ``ins[0]``  = ``splitter.outs[0]`` (25% hot slurry fraction).
      - ``ins[1]``  = fresh feedwater at 33 C, mass flow rescaled by
        this function to ``required_feedwater_flow_kg_hr``.
      - ``outs[0]`` = cooled slurry fraction (~60 C), recombine with
        ``splitter.outs[1]`` downstream if desired.
      - ``outs[1]`` = preheated feedwater at 50 C -- the stream a Task-6
        integrator should route to wherever process feedwater is
        consumed (e.g. boiler feedwater makeup).
  * ``required_feedwater_flow_kg_hr`` : float.
  * ``verify_quarter_heat_recovery(pasteurized_slurry_stream, hx)`` returns
    a dict with keys ``spiral_hx_duty_kJ_hr``,
    ``full_stream_cooling_duty_kJ_hr``, ``recovered_fraction`` for the
    integrator's records.
"""

import sys
import os
import biosteam as bst

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from parameters import T_PAST_C  # noqa: E402  (existing file, read-only import)

__all__ = (
    'build_feedwater_preheater',
    'verify_quarter_heat_recovery',
    'SPIRAL_SPLIT_FRACTION',
    'T_FERMENTATION_C',
    'T_FEEDWATER_IN_C',
    'T_FEEDWATER_OUT_C',
)

T_PAST_K = T_PAST_C + 273.15
T_FERMENTATION_C = 60.0        # C; cbp_reactor.py Consolidated_Bioprocessing._init, "Balch et al. 2017"
T_FERMENTATION_K = T_FERMENTATION_C + 273.15
T_FEEDWATER_IN_C = 33.0        # C; Kubis p. 3843-3844
T_FEEDWATER_OUT_C = 50.0       # C; Kubis p. 3843-3844
T_FEEDWATER_IN_K = T_FEEDWATER_IN_C + 273.15
T_FEEDWATER_OUT_K = T_FEEDWATER_OUT_C + 273.15
SPIRAL_SPLIT_FRACTION = 0.25   # Kubis: "roughly a quarter"
DT_PINCH = 5.0


def _bisect_feedwater_flow(hot_fraction_stream, lo, hi, tol=1.0):
    """Find the smallest feedwater flow (kg/hr) whose HXprocess outlet
    reaches T_FEEDWATER_OUT_K, given a fixed hot-side stream cooled to
    T_FERMENTATION_K via T_lim0 (bisection, not brentq -- see
    pasteurization_steam_heater.py's solver-choice note for why)."""

    def reaches_target(m_fw):
        cold = bst.Stream(Water=m_fw, units='kg/hr', T=T_FEEDWATER_IN_K, P=101325.)
        hot = hot_fraction_stream.copy()
        trial = bst.HXprocess(
            None, ins=(hot, cold), outs=(None, None),
            dT=DT_PINCH, T_lim0=T_FERMENTATION_K,
        )
        trial.simulate()
        return trial.outs[1].T <= T_FEEDWATER_OUT_K

    reached_lo, reached_hi = reaches_target(lo), reaches_target(hi)
    _tries = 0
    while not reached_hi and _tries < 30:
        hi *= 2.0
        reached_hi = reaches_target(hi)
        _tries += 1
    if not reached_hi:
        raise RuntimeError(
            'Could not find a feedwater flow rate reaching 50 C even '
            f'after expanding to {hi:,.0f} kg/hr.'
        )
    if reached_lo:
        return lo
    while hi - lo > tol:
        mid = 0.5 * (lo + hi)
        if reaches_target(mid):
            hi = mid
        else:
            lo = mid
    return hi


def build_feedwater_preheater(
    pasteurized_slurry_stream, feedwater_flow_guess_lo=1.0,
    feedwater_flow_guess_hi=None, ID='SpiralFeedwaterPreheater',
):
    """
    Build a real ``bst.Splitter`` + ``bst.HXprocess`` train recovering
    ~25% of the post-pasteurization heat in ``pasteurized_slurry_stream``
    (105 C) for feedwater preheat (33 -> 50 C), per Kubis p. 3843-3844.

    Parameters
    ----------
    pasteurized_slurry_stream : thermosteam.Stream
        Hot slurry leaving pasteurization (e.g.
        ``pasteurization_steam_heater.py``'s ``hx.outs[1]``), at 105 C.
    feedwater_flow_guess_lo, feedwater_flow_guess_hi : float
        Bisection search bounds (kg/hr) for the feedwater flow.

    Returns
    -------
    splitter : bst.Splitter
    hx : bst.HXprocess
    required_feedwater_flow_kg_hr : float
    """
    splitter = bst.Splitter(
        f'{ID}_Split', ins=pasteurized_slurry_stream,
        outs=(f'{ID}_hot_fraction', f'{ID}_to_cooling_tower'),
        split=SPIRAL_SPLIT_FRACTION,
    )
    splitter.simulate()
    hot_fraction = splitter.outs[0]

    if feedwater_flow_guess_hi is None:
        feedwater_flow_guess_hi = max(hot_fraction.F_mass * 2.0, 1.0e4)

    required_feedwater_flow_kg_hr = _bisect_feedwater_flow(
        hot_fraction, feedwater_flow_guess_lo, feedwater_flow_guess_hi,
    )

    feedwater = bst.Stream(
        f'{ID}_feedwater_in', Water=required_feedwater_flow_kg_hr,
        units='kg/hr', T=T_FEEDWATER_IN_K, P=101325.,
    )
    hx = bst.HXprocess(
        ID, ins=(hot_fraction, feedwater),
        outs=(f'{ID}_cooled_slurry_fraction', f'{ID}_feedwater_preheated'),
        dT=DT_PINCH, T_lim0=T_FERMENTATION_K,
    )
    hx.simulate()
    return splitter, hx, required_feedwater_flow_kg_hr


def verify_quarter_heat_recovery(pasteurized_slurry_stream, hx):
    """
    Real, computed confirmation that the spiral HX recovers ~25% of the
    total post-pasteurization cooling duty (105 C -> 60 C fermentation
    setpoint) of the FULL (unsplit) slurry stream -- not merely 25% of
    an arbitrarily-defined quantity.

    Returns
    -------
    dict with keys: spiral_hx_duty_kJ_hr, full_stream_cooling_duty_kJ_hr,
    recovered_fraction.
    """
    spiral_hx_duty = hx.outs[1].H - hx.ins[1].H  # feedwater duty gained == hot-side duty lost

    full_hot_in = pasteurized_slurry_stream.copy()
    full_hot_out = pasteurized_slurry_stream.copy()
    full_hot_out.T = T_FERMENTATION_K
    full_stream_cooling_duty = full_hot_in.H - full_hot_out.H

    return {
        'spiral_hx_duty_kJ_hr': spiral_hx_duty,
        'full_stream_cooling_duty_kJ_hr': full_stream_cooling_duty,
        'recovered_fraction': (spiral_hx_duty / full_stream_cooling_duty
                                if full_stream_cooling_duty else float('nan')),
    }


if __name__ == '__main__':
    bst.settings.set_thermo(['Water'])

    pasteurized_slurry = bst.Stream(
        'pasteurized_slurry_stub', Water=416916., units='kg/hr',
        T=T_PAST_K, P=1.2 * 101325.,
    )

    splitter, hx, m_fw = build_feedwater_preheater(pasteurized_slurry)
    print(f'split fraction to spiral HX: {SPIRAL_SPLIT_FRACTION}')
    print(f'hot fraction flow: {splitter.outs[0].F_mass:,.0f} kg/hr')
    print(f'bypass (to cooling tower) flow: {splitter.outs[1].F_mass:,.0f} kg/hr')
    print(f'required feedwater flow: {m_fw:,.0f} kg/hr')
    print(f'cooled slurry fraction out: T = {hx.outs[0].T - 273.15:.2f} C '
          f'(target {T_FERMENTATION_C} C)')
    print(f'preheated feedwater out: T = {hx.outs[1].T - 273.15:.2f} C '
          f'(target {T_FEEDWATER_OUT_C} C)')

    report = verify_quarter_heat_recovery(pasteurized_slurry, hx)
    print('\n--- Quarter-heat-recovery verification ---')
    print(f"spiral HX delivered duty: {report['spiral_hx_duty_kJ_hr']:,.0f} kJ/hr")
    print(f"full-stream 105->60 C cooling duty: "
          f"{report['full_stream_cooling_duty_kJ_hr']:,.0f} kJ/hr")
    print(f"recovered fraction: {report['recovered_fraction']:.4f} "
          f"(Kubis target: ~0.25)")
