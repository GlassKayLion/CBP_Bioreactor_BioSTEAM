"""
pasteurization_feed_pump.py
=============================

Depends on / extends
---------------------
* Installed biosteam 2.44.3 ``bst.Pump`` (verified via
  ``biosteam/units/pump.py``: a real, unmodified installed unit that
  raises stream pressure via an energy balance and standard pump-power
  correlations -- the same class the existing, unmodified
  ``cbp_etj_biorefinery_poplar.py`` already uses for its own
  ``PastPump``, see that file's ``_insert_pasteurization_unit`` around
  line 374). This module does NOT import or touch that existing
  ``PastPump`` instance (it lives only inside that function's local
  scope and is not exported) -- it builds a brand-new, independent
  ``bst.Pump`` instance on whatever flowsheet/stream the caller supplies,
  purely by composition of the installed ``bst.Pump`` class.
* Intended to sit immediately upstream of ``pasteurization_steam_heater.py``
  (this same directory) in a Task-6 rewiring that swaps the existing
  generic-utility ``PastHX`` for the new steam-injection heat exchanger
  built there. The existing ``PastPump`` (which discharges to the same
  1.2 atm) is functionally superseded by this new pump in that rewiring,
  but this module does not delete or edit the existing one -- it is a
  new, standalone, composable replacement unit for Task 6 to wire in.

Kubis et al. (2023), *Sustainable Energy & Fuels*, 7, 3842-3852,
p. 3843-3844, "Scenario I - enhanced heat recovery":

    "Holding of the unfermented corn stover slurry was changed from
    100 C & 1 atm for an hour in the reference case to 105 C & 1.2 atm
    for thirty minutes in the revised scenarios (I-V). An additional
    pump discharging the slurry at 1.2 atm was used to feed the
    pasteurization tank."

This module implements exactly that "additional pump discharging the
slurry at 1.2 atm" sentence, as a real ``bst.Pump`` with a real
discharge-pressure energy balance (not a bare attribute assignment on a
stream) feeding into whatever pasteurization tank/heater the caller
connects downstream.

Interface for downstream task areas
------------------------------------
``build_pasteurization_feed_pump(slurry_stream, ID='PastFeedPump2')``
returns a single ``bst.Pump``:
  * ``ins[0]``  = the caller-supplied slurry stream (e.g. the same
    slurry stream currently feeding ``R337.ins[0]`` in
    ``cbp_etj_biorefinery_poplar.py``, or a standalone stand-in for
    isolated testing).
  * ``outs[0]`` (default ID ``'past_feed_pumped'``) = slurry discharged
    at 1.2 atm (``P_PASTEURIZATION_ATM`` module constant, shared value
    with ``pasteurization_steam_heater.py`` and
    ``steam_recovery_compressor.py``), ready to feed
    ``pasteurization_steam_heater.py``'s cold-side inlet.
"""

import biosteam as bst

__all__ = ('build_pasteurization_feed_pump', 'P_PASTEURIZATION_ATM')

P_PASTEURIZATION_ATM = 1.2


def build_pasteurization_feed_pump(slurry_stream, ID='PastFeedPump2'):
    """
    Build a fresh ``bst.Pump`` that discharges ``slurry_stream`` at
    1.2 atm (Kubis p. 3843-3844), suitable for feeding a pasteurization
    tank/heater.

    Parameters
    ----------
    slurry_stream : thermosteam.Stream
        Inlet slurry (e.g. the mixed feedstock + process water slurry
        that would otherwise feed R337.ins[0] directly).
    ID : str
        Unit ID to register on the active flowsheet.

    Returns
    -------
    pump : bst.Pump
    """
    pump = bst.Pump(
        ID,
        ins=slurry_stream,
        outs='past_feed_pumped',
        P=P_PASTEURIZATION_ATM * 101325.0,
    )
    return pump


if __name__ == '__main__':
    bst.settings.set_thermo(['Water'])
    slurry = bst.Stream('slurry_stub', Water=350000., units='kg/hr', T=333.15, P=101325.)
    pump = build_pasteurization_feed_pump(slurry)
    pump.simulate()
    print(pump.results())
    print(f'outlet P = {pump.outs[0].P / 101325.0:.3f} atm '
          f'(target {P_PASTEURIZATION_ATM} atm)')
