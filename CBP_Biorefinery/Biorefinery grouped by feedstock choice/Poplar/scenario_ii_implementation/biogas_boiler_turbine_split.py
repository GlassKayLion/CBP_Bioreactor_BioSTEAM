"""
biogas_boiler_turbine_split.py
=================================

Task area: Task4 -- Biogas physical split (Scenario II's defining addition),
poplar pellet-formation CBP biorefinery, Kubis et al. 2023 Scenario II build.

Depends on / extends
---------------------
* Installed package ``biosteam`` (2.44.3), used through its already-public,
  unmodified constructor:
    * ``bst.Splitter`` (``biosteam/units/splitting.py``) -- verified directly
      by reading its source (``Splitter._run``: ``feed.split_to(*self.outs,
      isplit.data)``) that this is a REAL mass-balanced split: ``outs[0]``
      receives exactly ``split`` (a per-chemical or scalar fraction) of the
      feed's flow of every component, ``outs[1]`` receives the complement
      ``1 - split``. This is not a bare attribute assignment or cost overlay
      -- ``feed.split_to`` actually partitions ``feed``'s ``mol`` array
      between the two ``outs`` streams. No existing file is edited; this
      module only calls the installed, public ``bst.Splitter`` class to
      build a brand-new instance around a caller-supplied biogas stream.
* Does NOT modify ``cbp_etj_biorefinery_poplar_pellet_4_2.py``,
  ``pellet_scenario_poplar.py``, ``pellet_train.py``,
  ``cbp_etj_biorefinery_poplar.py``, ``CBP_Biorefinery_Poplar_BTR.py``,
  ``cbp_reactor.py``, ``Cellulosic_Ethanol_BioSTEAM/systems/
  cellulosic_ethanol.py``, or any other existing file. This module is a
  self-contained new unit that a future integration task should wire onto
  whatever "surplus biogas" stream Kubis's Scenario II model ultimately
  produces upstream (e.g. an anaerobic-digestion/biogas-generation module,
  which is a SEPARATE task area's deliverable, not built here -- see
  "Scope note" below).
* ``biogas_gas_turbine.py`` (this same directory, same task area) --
  consumes this module's ``outs[1]`` (the 39% turbine-bound split) as its
  fuel-gas inlet.

Kubis et al. (2023) citation
-------------------------------
Kubis & Lynd 2023, *Sustainable Energy & Fuels*, 7, 3842-3852, p. 3847
(Results and discussion, "Scenario II - biogas electricity generation"
paragraph), verified directly against the PDF text
(``/Users/kmg6685/Downloads/Kubis_Paper.pdf``, extracted via ``pdftotext
-layout``) rather than assumed from the task prompt:

    "In scenario II, surplus biogas was used to generate electricity onsite
    via a gas turbine, with 61% of the biogas fed to the steam boiler and
    39% fed to the turbine. Recovering heat from turbine exhaust enables a
    larger fraction of biogas (39% instead of 17.5%) to be routed towards
    the turbine for electricity generation."

This module implements exactly the "61% ... fed to the steam boiler and 39%
fed to the turbine" sentence as a real, mass-balanced ``bst.Splitter`` --
not a cost-allocation label on a single shared stream (the failure mode a
prior investigation found elsewhere in this codebase and which this build
must not repeat).

Scope note (what this module does NOT build)
-----------------------------------------------
This task area's brief is specifically the SPLIT plus the turbine's own
combustor+expander energy balance (see ``biogas_gas_turbine.py``). Where the
"surplus biogas" stream itself physically originates (i.e. an anaerobic
digester consuming stillage/residual solids, or some other Scenario-II
biogas-generation unit) is out of scope for this file and is left as a
caller-supplied ``bst.Stream`` -- the SAME "accept a generically-named,
caller-supplied stream" pattern already used by this directory's other
Task-area deliverables (e.g. ``co2_scrubber_flash_train.py``'s
``beer_or_scrubber_liquor`` parameter). No existing biogas-producing unit
was found anywhere in this codebase by direct grep of the entire repository
(``grep -rli biogas`` over ``CBP_Biorefinery``, excluding this task's own
new files, returned zero source-code hits outside of investigation/markdown
notes) -- i.e. Kubis's onsite anaerobic-digestion biogas source is not yet
modeled anywhere in the installed poplar pipeline, confirmed by direct
search, not assumed.

Interface for downstream task areas
--------------------------------------
``build_biogas_boiler_turbine_split(surplus_biogas, ID='BiogasSplit',
split_to_boiler=BOILER_SPLIT_FRACTION)`` returns a single ``bst.Splitter``
instance:
  * ``ins[0]`` = ``surplus_biogas`` (caller-supplied ``thermosteam.Stream``,
    any CH4/CO2/H2S biogas composition -- this module does not assume the
    composition, only the 61/39 mass split, which is composition-agnostic
    since ``bst.Splitter`` splits every chemical by the same fraction here).
  * ``outs[0]`` (``<ID>_to_boiler``, 61% of every component's flow) -- route
    this to the existing, UNMODIFIED
    ``Cellulosic_Ethanol_BioSTEAM/systems/cellulosic_ethanol.py``
    ``create_facilities(...)`` function's ``gas_to_boiler`` positional
    argument (verified by reading that file directly: ``BT =
    bst.facilities.BoilerTurbogenerator(..., ins=(solids_to_boiler,
    gas_to_boiler, ...))`` -- i.e. the installed ``BoilerTurbogenerator``
    already accepts a second, gaseous fuel inlet with exactly this role;
    this module does not call ``create_facilities`` itself, it only exposes
    a correctly-named, correctly-sized stream for a downstream integration
    task to pass through that existing, pre-built parameter).
  * ``outs[1]`` (``<ID>_to_turbine``, 39% of every component's flow) -- feed
    this directly into ``biogas_gas_turbine.py``'s
    ``build_biogas_gas_turbine(fuel_gas=this_stream, ...)``.

``BOILER_SPLIT_FRACTION = 0.61`` and ``TURBINE_SPLIT_FRACTION = 0.39`` are
exported constants (Kubis p. 3847, verbatim numbers, not re-derived).
"""

import biosteam as bst

__all__ = (
    'build_biogas_boiler_turbine_split',
    'BOILER_SPLIT_FRACTION',
    'TURBINE_SPLIT_FRACTION',
)

BOILER_SPLIT_FRACTION = 0.61   # Kubis p. 3847: "61% of the biogas fed to the steam boiler"
TURBINE_SPLIT_FRACTION = 0.39  # Kubis p. 3847: "39% fed to the turbine"
assert abs(BOILER_SPLIT_FRACTION + TURBINE_SPLIT_FRACTION - 1.0) < 1e-12


def build_biogas_boiler_turbine_split(
    surplus_biogas, ID='BiogasSplit', split_to_boiler=BOILER_SPLIT_FRACTION,
):
    """
    Build a real ``bst.Splitter`` dividing ``surplus_biogas`` 61%/39%
    between the boiler and the onsite gas turbine, per Kubis p. 3847.

    Parameters
    ----------
    surplus_biogas : thermosteam.Stream
        Caller-supplied biogas stream (any CH4/CO2/H2S composition).
    ID : str
        Base ID used to name the splitter and its two outlet streams.
    split_to_boiler : float
        Fraction of every component's flow sent to ``outs[0]``. Defaults
        to Kubis's 0.61.

    Returns
    -------
    splitter : bst.Splitter
        ``outs[0]`` = ``<ID>_to_boiler`` (61% by default).
        ``outs[1]`` = ``<ID>_to_turbine`` (39% by default).
    """
    splitter = bst.Splitter(
        ID, ins=surplus_biogas,
        outs=(f'{ID}_to_boiler', f'{ID}_to_turbine'),
        split=split_to_boiler,
    )
    splitter.simulate()
    return splitter


if __name__ == '__main__':
    # Self-contained smoke test / verification, mirroring the pattern used
    # by the other new files in this directory (e.g. feedwater_preheater.py):
    # sets up a standalone thermo context using the SAME chemicals factory
    # the live poplar pathway uses (read-only import, not a copy), builds a
    # representative biogas stream, and verifies the split is a real,
    # component-wise mass balance rather than a label.
    import sys
    import os

    sys.path.insert(
        0,
        os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))
        ))),
    )
    from Cellulosic_Ethanol_BioSTEAM.chemicals_new import (  # noqa: E402
        create_cellulosic_ethanol_chemicals,
    )

    chems = create_cellulosic_ethanol_chemicals()
    bst.settings.set_thermo(chems)

    biogas = bst.Stream(
        'surplus_biogas', CH4=1000.0, CO2=666.7, H2S=2.0,
        units='kmol/hr', phase='g', T=308.15, P=101325.,
    )
    split = build_biogas_boiler_turbine_split(biogas)
    to_boiler, to_turbine = split.outs

    print('Feed CH4 (kmol/hr):', biogas.imol['CH4'])
    print('to_boiler CH4 (kmol/hr):', to_boiler.imol['CH4'],
          '(expect 61% =', 0.61 * biogas.imol['CH4'], ')')
    print('to_turbine CH4 (kmol/hr):', to_turbine.imol['CH4'],
          '(expect 39% =', 0.39 * biogas.imol['CH4'], ')')
    assert abs(to_boiler.F_mol - 0.61 * biogas.F_mol) < 1e-6
    assert abs(to_turbine.F_mol - 0.39 * biogas.F_mol) < 1e-6
    assert abs(to_boiler.F_mol + to_turbine.F_mol - biogas.F_mol) < 1e-6
    print('Mass balance verified: to_boiler + to_turbine == feed, exactly '
          '61%/39% per component.')
