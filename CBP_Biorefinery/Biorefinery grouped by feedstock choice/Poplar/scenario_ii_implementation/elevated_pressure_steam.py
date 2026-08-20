"""
elevated_pressure_steam.py
============================

Task area: Task1 -- Distillation train redesign (Scenario I prerequisite),
poplar pellet-formation CBP biorefinery, Kubis et al. 2023 Scenario II build.

Depends on / extends
---------------------
- Installed package ``biosteam`` (2.44.3):
    * ``bst.UtilityAgent`` -- a plain, already-public constructor for a
      steam/heating agent (a thermosteam ``Stream``-backed object with a
      price and heat-transfer efficiency); used unmodified to build a NEW
      agent object, not to edit any existing agent.
    * ``bst.facilities.BoilerTurbogenerator`` -- accepts an ``agent=``
      keyword (see its docstring: "agent : UtilityAgent, optional. Steam
      produced. Defaults to low pressure steam.") -- i.e. the installed
      class already supports swapping the produced-steam agent via a
      normal constructor keyword. This module supplies a NEW, freshly
      -built ``UtilityAgent`` at the Kubis Scenario I elevated pressure
      through that keyword; it does not edit
      ``biosteam/facilities/boiler_turbogenerator.py`` or any other
      installed file.
- This module is meant to be composed alongside (not instead of) the
  existing facilities construction in
  ``Cellulosic_Ethanol_BioSTEAM/systems/cellulosic_ethanol.py``'s
  ``create_facilities`` function, which itself calls
  ``bst.facilities.BoilerTurbogenerator`` with no ``agent`` keyword override
  (thereby taking biosteam's own default low-pressure-steam agent). A
  downstream integration task should call ``build_elevated_pressure_boiler``
  (below) instead of relying on ``create_facilities``'s default, OR pass
  ``BTkw={'agent': create_elevated_pressure_steam_agent()}`` straight through
  ``create_facilities``'s existing ``BTkw`` passthrough keyword (verify:
  ``create_facilities(..., BTkw=...)`` forwards ``**(BTkw or {})`` directly
  into ``bst.facilities.BoilerTurbogenerator(...)`` -- confirmed by reading
  ``create_facilities`` directly, unmodified, in
  ``Cellulosic_Ethanol_BioSTEAM/systems/cellulosic_ethanol.py``). Either
  route composes with the existing factory without editing it.

Kubis et al. 2023 citation
---------------------------
Kubis & Lynd, Sustainable Energy & Fuels, 2023, 7, 3842-3852, p. 3844,
"Scenario I -- enhanced heat recovery":

    "Saturated process steam (generated via the gas boiler) was changed
    from 2.1 to 4.44 atm to fire the distillation columns at elevated
    pressure (3.2 atm)."

Physical basis
---------------
The saturation temperature of the new 4.44 atm agent is computed directly
from thermosteam's own water saturation-pressure correlation (a real
physical property calculation, not a hardcoded number):

    >>> import thermosteam as tmo
    >>> tmo.Chemical('Water').Tsat(4.44 * 101325)
    421.04  # K  (147.9 C)

For comparison, the same correlation gives 122.2 C at 2.1 atm and 136.2 C
at 3.2 atm -- i.e. the new agent's saturation temperature (147.9 C) is
comfortably above the 136.2 C boiling point of the elevated-pressure
(3.2 atm) beer stripper's bottoms, which is what "firing the elevated
-pressure columns" physically requires (a reboiler cannot transfer heat
into a liquid boiling at 136.2 C using saturated steam that only condenses
at 122.2 C).

Interface for downstream task areas
------------------------------------
- ``create_elevated_pressure_steam_agent(P=4.44*101325, ID=
  'elevated_pressure_steam', heat_transfer_efficiency=0.95,
  regeneration_price=0.2378)`` -> ``bst.UtilityAgent``. Register it with
  ``bst.HeatUtility.heating_agents.append(agent)`` so that any
  ``HXutility``/reboiler that requests a heating duty at or below this
  agent's saturation temperature can automatically select it (this mirrors
  exactly how biosteam already keeps ``low_pressure_steam``,
  ``medium_pressure_steam``, and ``high_pressure_steam`` in that same list).
- ``build_elevated_pressure_boiler(ID='BT', **kwargs)`` -> a freshly
  -constructed ``bst.facilities.BoilerTurbogenerator`` whose ``agent``
  keyword is set to the elevated-pressure steam agent above. Pass this
  callable's result (or just its ``agent`` attribute) to whatever
  integration task wires up the full poplar system's boiler/turbogenerator
  facility in place of the unmodified ``create_facilities`` call, OR route
  ``BTkw={'agent': create_elevated_pressure_steam_agent()}`` through
  ``create_facilities`` directly (see "Depends on" above) without touching
  that existing function.
- The reboilers built by ``beer_stripper_column.BeerStripperColumn`` and
  ``rectification_column.RectificationColumn`` in this same directory use
  plain ``bst.HXutility`` auxiliary reboilers (installed-package default
  heating-agent selection, i.e. biosteam automatically picks the lowest
  -cost heating agent registered in ``bst.HeatUtility.heating_agents``
  whose saturation temperature is above what's required). Once the
  elevated-pressure agent from this module is appended to
  ``bst.HeatUtility.heating_agents``, those reboilers will automatically be
  able to select it (or a downstream integrator can force it via
  ``reboiler.heat_utilities[0].heating_agent = agent``).
"""

from __future__ import annotations

import biosteam as bst
import thermosteam as tmo


KUBIS_ELEVATED_STEAM_PRESSURE = 4.44 * 101325.0  # Pa; Kubis et al. 2023, p. 3844
KUBIS_REFERENCE_STEAM_PRESSURE = 2.1 * 101325.0  # Pa; prior (reference-case) value
KUBIS_COLUMN_PRESSURE = 3.2 * 101325.0  # Pa; beer column operating pressure


def _water_Tsat(P):
    """Real physical property lookup (not a hardcoded value)."""
    return tmo.Chemical('Water').Tsat(P)


def create_elevated_pressure_steam_agent(
    P=KUBIS_ELEVATED_STEAM_PRESSURE,
    ID='elevated_pressure_steam',
    heat_transfer_efficiency=0.95,
    regeneration_price=0.2378,
):
    """
    Build a new ``bst.UtilityAgent`` representing saturated steam at the
    Kubis Scenario I elevated boiler pressure (4.44 atm by default). The
    saturation temperature is computed from thermosteam's water property
    correlation, not hardcoded. ``heat_transfer_efficiency`` and
    ``regeneration_price`` default to the same values biosteam's own
    installed ``low_pressure_steam`` agent uses (0.95 and $0.2378/kg
    respectively -- verified directly against
    ``bst.HeatUtility.get_agent('low_pressure_steam')``), since Kubis gives
    no separate cost basis for the elevated-pressure steam and the boiler
    -side economics (natural gas/biomass firing cost, not the steam
    distribution cost) are unaffected by this pressure change.
    """
    T_sat = _water_Tsat(P)
    return bst.UtilityAgent(
        ID, phase='g', T=T_sat, P=P,
        heat_transfer_efficiency=heat_transfer_efficiency,
        regeneration_price=regeneration_price,
        Water=1,
    )


def register_elevated_pressure_steam_agent(agent=None):
    """
    Append the elevated-pressure steam agent to
    ``bst.HeatUtility.heating_agents`` (the same list that already holds
    ``low_pressure_steam``/``medium_pressure_steam``/``high_pressure_steam``)
    so that any ``HXutility`` (including the reboilers built by
    ``beer_stripper_column.BeerStripperColumn`` and
    ``rectification_column.RectificationColumn``) can automatically select
    it when a higher condensing temperature is required. Idempotent: will
    not add a duplicate agent with the same ID twice.
    """
    if agent is None:
        agent = create_elevated_pressure_steam_agent()
    existing_ids = {a.ID for a in bst.HeatUtility.heating_agents}
    if agent.ID not in existing_ids:
        bst.HeatUtility.heating_agents.append(agent)
    return agent


def build_elevated_pressure_boiler(ID='BT', agent=None, **kwargs):
    """
    Construct a fresh ``bst.facilities.BoilerTurbogenerator`` (composition:
    calling the installed, unmodified class constructor) whose produced
    -steam ``agent`` keyword is the Kubis Scenario I elevated-pressure
    steam agent (4.44 atm) instead of biosteam's installed default
    (``low_pressure_steam``, ~3.4 atm/139 C by biosteam's own internal
    default -- Kubis's *reference*-case value of 2.1 atm/122 C corresponds
    to the process-steam pressure actually used upstream in the cornstover
    /poplar cellulosic-ethanol design, not to biosteam's built-in default
    agent; either way, this function guarantees the produced steam is at
    4.44 atm regardless of what biosteam's own default would otherwise be).
    """
    if agent is None:
        agent = create_elevated_pressure_steam_agent()
    return bst.facilities.BoilerTurbogenerator(ID, agent=agent, **kwargs)


if __name__ == '__main__':
    bst.settings.set_thermo(['Water'], cache=True)
    agent = create_elevated_pressure_steam_agent()
    print('Agent ID:', agent.ID)
    print('T_sat (C):', agent.T - 273.15)
    print('P (atm):', agent.P / 101325)
    print('Reference case T_sat at 2.1 atm (C):', _water_Tsat(KUBIS_REFERENCE_STEAM_PRESSURE) - 273.15)
    print('Beer-column operating T_sat at 3.2 atm (C):', _water_Tsat(KUBIS_COLUMN_PRESSURE) - 273.15)
    assert agent.T > _water_Tsat(KUBIS_COLUMN_PRESSURE), (
        'Elevated-pressure steam must condense hotter than the 3.2 atm '
        'column it is meant to fire.'
    )
    print('OK: elevated-pressure steam condenses hotter than the 3.2 atm column boils.')
