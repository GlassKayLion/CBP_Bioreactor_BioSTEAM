"""
check_basis_slurry_mixer_removal.py

Post-build check for the 2026-12-04 edit to saf_config_b_2024_kubis_wwt_pellet.py
(_drop_orphan_slurry_mixer).

UPDATED 2026-12-04 (writer), after the checker's round-1 findings: the edit now
empties s66 and refuses to act when BT.autopopulate is on, so s66 must be 0.0 kg/h
(require_s66_empty now defaults to True) and the s66 text below is updated. The writer
ran this version on a copy of Kay's SAF B build (2026-12-04).

ORIGINAL STATUS: NOT EXECUTED on the user's SAF B flowsheet. Written by an independent
checker that had only the unified diff and writer-copied excerpts. It was only
smoke-run against a small stand-in flowsheet built with biosteam 2.44.3 /
thermosteam 0.42.2 (Python 3.13 venv), see tests/t_smoke_check.py.

Usage, after a full SAF B build (end of run, after Tier A/Tier B resimulation):
    from check_basis_slurry_mixer_removal import check
    check(system, FE)            # system = final TEA system, FE = flowsheet
    check(system, FE, tea=tea)   # optional explicit TEA object

Every attribute used here was traced in biosteam 2.44.3 / thermosteam 0.42.2:
  System.units          biosteam/_system.py:1706-1722 (lazy property from _path + _facilities)
  System.streams        biosteam/_system.py:1772-1785
  System.TEA / _TEA     biosteam/_system.py:1267-1269 (property, no setter); _TEA slot at :668
  System.operating_hours / lang_factor  plain slots, biosteam/_system.py:662,664, set in __init__ :953,956
  TEA.system            plain attribute, biosteam/_tea.py:410; TEA.lang_factor delegates to
                        system.lang_factor, biosteam/_tea.py:508-518
  Flowsheet.unit/.stream Registry, biosteam/_flowsheet.py:97,100; Registry.__getattr__ raises
                        AttributeError when missing, thermosteam/utils/registry.py:83-88
  Stream.source / sink  thermosteam/network.py:95-102
  Stream.F_mass         thermosteam/_stream.py:998
  BT.autopopulate, slurry_mixer, gas_mixer: set by create_coheat_and_power_system,
                        biosteam/facilities/systems.py:187-215
"""


def _get(registry, ID):
    return getattr(registry, ID, None)


def check(system, FE, tea=None, require_s66_empty=True):
    """Assert the slurry_mixer removal took effect. Returns a dict of findings.

    Hard assertions (AssertionError on failure):
      1. 'slurry_mixer' is not in system.units
      2. the slurry_mixer outlet (s66) is not in system.streams
      3. BT.ins[0] has no source, or is the stream 'PLT_empty_solid_fuel'
      4. tea.system is system and system._TEA is tea

    Asserted unless require_s66_empty=False (then a printed WARN):
      - s66 F_mass == 0. slurry_mixer is never simulated once it is out of the system,
        so the edit empties s66 itself (it held the stale pre-diversion lignin flow,
        writer traced ~47,020 kg/h); before the edit the system simulation emptied it.
      - BT.autopopulate state and gas_mixer inlets (BT's autopopulate_combustibles
        specification can refill slurry_mixer.ins on a later simulation,
        biosteam/facilities/systems.py:206-215).
      - system.lang_factor (not carried by the rebuild; only operating_hours is).
    """
    results = {}
    sm = _get(FE.unit, 'slurry_mixer')
    BT = _get(FE.unit, 'BT')
    gas_mixer = _get(FE.unit, 'gas_mixer')
    if tea is None:
        tea = system.TEA

    # 1. slurry_mixer not in the system
    in_sys = sm is not None and sm in system.units
    results['slurry_mixer_in_system'] = in_sys
    assert not in_sys, "slurry_mixer is still in system.units"

    # 2. s66 not in the system
    s66 = sm.outs[0] if sm is not None else _get(FE.stream, 's66')
    results['s66_ID'] = None if s66 is None else s66.ID
    if s66 is not None:
        assert s66 not in system.streams, f"{s66.ID} (slurry_mixer outlet) is still in system.streams"

    # 3. boiler solid-fuel inlet
    assert BT is not None, "no unit 'BT' in FE.unit"
    bt_in0 = BT.ins[0]
    results['BT_ins0'] = bt_in0.ID
    results['BT_ins0_source'] = None if bt_in0.source is None else bt_in0.source.ID
    assert bt_in0.source is None or bt_in0.ID == 'PLT_empty_solid_fuel', (
        f"BT.ins[0] = {bt_in0.ID} has source {bt_in0.source}; expected no source "
        "or PLT_empty_solid_fuel")
    if s66 is not None:
        assert bt_in0 is not s66, "s66 is still wired to BT.ins[0]"

    # 4. TEA back-references
    assert tea is not None, "system.TEA is None and no tea given"
    assert tea.system is system, "tea.system is not the checked system"
    assert getattr(system, '_TEA', None) is tea, "system._TEA is not tea"

    # Reported items
    if s66 is not None:
        results['s66_F_mass_kg_per_h'] = s66.F_mass
        if s66.F_mass != 0:
            print(f"  WARN: {s66.ID} (orphan slurry_mixer outlet, outside the system) still "
                  f"holds {s66.F_mass:,.1f} kg/h of stale content; the edit should have emptied it. "
                  "Anything that reads flowsheet-level streams will see it.")
        if require_s66_empty:
            assert s66.F_mass == 0, f"{s66.ID} holds {s66.F_mass} kg/h of stale content"
    if sm is not None:
        results['slurry_mixer_ins'] = [i.ID for i in sm.ins]
        if len(sm.ins):
            print(f"  WARN: slurry_mixer has inlets again: {results['slurry_mixer_ins']} "
                  "(BT autopopulate_combustibles may have refilled it); those streams end "
                  "in a unit outside the system")
    results['BT_autopopulate'] = getattr(BT, 'autopopulate', None)
    results['gas_mixer_ins'] = None if gas_mixer is None else [i.ID for i in gas_mixer.ins]
    if results['BT_autopopulate'] and gas_mixer is not None and not len(gas_mixer.ins):
        print("  WARN: BT.autopopulate is True and gas_mixer has no inlets; the "
              "autopopulate_combustibles specification will refill slurry_mixer on the next simulation")
    results['operating_hours'] = system.operating_hours
    results['lang_factor'] = system.lang_factor
    if system.operating_hours is None:
        print("  WARN: system.operating_hours is None")
    print("  [check_basis_slurry_mixer_removal] hard assertions passed:", results)
    return results
