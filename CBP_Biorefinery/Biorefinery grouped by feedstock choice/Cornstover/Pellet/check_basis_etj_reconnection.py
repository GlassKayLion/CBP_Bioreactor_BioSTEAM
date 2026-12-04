"""
check_basis_etj_reconnection.py
===============================
NOT EXECUTED ON KAY'S MODEL. Written 2026-12-03 by the independent checker of
the 2026-12-03 ETJ-reconnection / multi-fuel-combustion / Octadecane-Sfus patch.
Smoke-run ONLY against a toy BioSTEAM flowsheet in the checker's scratch venv
(biosteam 2.44.3 / thermosteam 0.42.2 / chemicals 1.5.2), see
smoke_check_etj_reconnection.py next to this file. Read-only: it never calls
simulate(), never rewires anything, and never changes a parameter.

Run it in Kay's session AFTER the full SAF B build (build_integrated_biorefinery
-> pellet scenario -> apply_tier_a_live_splices -> resimulation):

    from check_basis_etj_reconnection import check
    check(system=pellet_result['sys'], etj_sys=pellet_result.get('etj_sys'))

What it asserts (each line prints PASS/FAIL; AssertionError at the end if any fail):
  1. s99 (= FE.H602.outs[0], cbp_etj_biorefinery_cornstover_kubis.py:1230) has
     sink M_ETJ_WWT, and s99 is in system.streams.
  2. etj_waste_gases (stream 'etj_waste_gases' or FE.S203.outs[1], same file
     1244-1248) has sink gas_mixer (the unit that makes s67, same file 1276-1279).
  3. etj_sys's saved connection snapshot (System._connections, written by
     System._save_configuration, biosteam/_system.py:1137-1138) records the same
     sinks, so a later etj_sys.simulate() cannot undo them; and the top-level
     system's snapshot records them too, if it has one.
  4. The turbine combustor flue (BiogasTurbine_Combustor.outs[0]) and the boiler
     emissions (FE.BT.outs[0]; biosteam BoilerTurbogenerator outs order
     emissions, blowdown, ash, facilities/_boiler_turbogenerator.py:284) carry no
     unburned fuel: no chemical that has a thermosteam combustion reaction
     (Chemicals.get_combustion_reactions) and no C/H-bearing chemical other than
     CO2/H2O above ABS_TOL kmol/h. Chemicals with no atoms (pseudo-components) in
     either stream are LISTED (INFO), because neither test can see them.
  5. Octadecane.Sfus is not None and == Octadecane.Hfus / 301.32 (driver line 367).
"""
import biosteam as bst

ABS_TOL = 1e-9      # kmol/h; X = 1.0 combustion leaves exact zeros in thermosteam
RTOL = 1e-12
_PRODUCTS_OK = {'CO2', 'H2O', 'Water'}


def _find_stream(FE, ID):
    try:
        return FE.stream.search(ID)
    except Exception:
        return getattr(FE.stream, ID, None)


def _find_unit(FE, ID):
    return getattr(FE.unit, ID, None)


def _conn_for(snapshot, stream):
    for c in snapshot or ():
        if c.stream is stream:
            return c
    return None


def _unburned(stream):
    """Return (unburned, no_atom_species) for a stream."""
    chems = stream.chemicals
    try:
        combustible = set(chems.get_combustion_reactions().reactants)
    except Exception:          # no combustible chemicals at all
        combustible = set()
    unburned, no_atoms = {}, {}
    for c, n in zip(chems, stream.mol):
        if n <= ABS_TOL:
            continue
        a = c.atoms
        if not a:
            no_atoms[c.ID] = float(n)
            continue
        has_CH = bool(a.get('C') or a.get('H'))
        if c.ID in combustible or (has_CH and c.ID not in _PRODUCTS_OK):
            unburned[c.ID] = float(n)
    return unburned, no_atoms


def check(system, etj_sys=None, FE=None, turbine_ID='BiogasTurbine'):
    FE = FE or bst.main_flowsheet
    fails = []

    def expect(cond, msg):
        print(('  PASS  ' if cond else '  FAIL  ') + msg)
        if not cond:
            fails.append(msg)

    sys_streams = set(system.streams)
    sys_units = set(system.units)

    # 1. ETJ wastewater
    H602 = _find_unit(FE, 'H602')
    M = _find_unit(FE, 'M_ETJ_WWT')
    expect(H602 is not None, 'unit H602 exists')
    expect(M is not None, 'unit M_ETJ_WWT exists')
    s99 = H602.outs[0] if H602 is not None else None
    if s99 is not None:
        print(f'  INFO  H602.outs[0].ID = {s99.ID!r} (expected s99), F_mass {s99.F_mass:,.1f} kg/h')
        expect(s99.sink is M and M is not None,
               f'{s99.ID}.sink is M_ETJ_WWT (got {getattr(s99.sink, "ID", None)})')
        expect(s99 in sys_streams, f'{s99.ID} is in system.streams')
    if M is not None:
        expect(M in sys_units, 'M_ETJ_WWT is in system.units')
        WWTC = _find_unit(FE, 'WWTC')
        expect(WWTC is not None and M.outs[0].sink is WWTC,
               f'M_ETJ_WWT.outs[0].sink is WWTC (got {getattr(M.outs[0].sink, "ID", None)})')

    # 2. ETJ waste gases
    wg = _find_stream(FE, 'etj_waste_gases')
    if wg is None:
        S203 = _find_unit(FE, 'S203')
        wg = S203.outs[1] if S203 is not None else None
    s67 = _find_stream(FE, 's67')
    gas_mixer = s67.source if s67 is not None else None
    expect(wg is not None, 'etj_waste_gases stream found')
    expect(gas_mixer is not None, 'gas_mixer (source of s67) found')
    if wg is not None:
        print(f'  INFO  {wg.ID}: F_mass {wg.F_mass:,.1f} kg/h; '
              f'composition kmol/h { {c.ID: round(float(n), 6) for c, n in zip(wg.chemicals, wg.mol) if n} }')
        expect(wg.sink is gas_mixer and gas_mixer is not None,
               f'{wg.ID}.sink is gas_mixer (got {getattr(wg.sink, "ID", None)})')
        expect(wg in sys_streams, f'{wg.ID} is in system.streams')
    if gas_mixer is not None:
        print(f'  INFO  s67.sink = {getattr(s67.sink, "ID", None)} (BiogasSplit after Tier A)')

    # 3. snapshots
    for label, S in (('etj_sys', etj_sys), ('system', system)):
        snap = getattr(S, '_connections', None) if S is not None else None
        if snap is None:
            print(f'  INFO  {label}: no saved connection snapshot to check')
            continue
        for st, sink in ((s99, M), (wg, gas_mixer)):
            if st is None:
                continue
            c = _conn_for(snap, st)
            if c is None:
                print(f'  INFO  {label} snapshot does not contain {st.ID}')
                continue
            expect(c.sink is sink,
                   f'{label} snapshot: {st.ID} -> {getattr(c.sink, "ID", None)} '
                   f'(must be {getattr(sink, "ID", None)}; else {label}.simulate() undoes the wiring)')

    # 4. no unburned fuel
    cb = _find_unit(FE, f'{turbine_ID}_Combustor')
    BT = _find_unit(FE, 'BT')
    for label, st in (('turbine combustor flue', cb.outs[0] if cb is not None else None),
                      ('boiler emissions', BT.outs[0] if BT is not None else None)):
        if st is None:
            expect(False, f'{label}: unit not found')
            continue
        unb, no_atoms = _unburned(st)
        expect(not unb, f'{label} ({st.ID}) carries no unburned fuel (got {unb})')
        if no_atoms:
            print(f'  INFO  {label}: chemicals with no atoms (invisible to this test): {no_atoms}')

    # 5. Octadecane Sfus
    chems = (cb.outs[0] if cb is not None else system.streams[0]).chemicals
    oc = getattr(chems, 'Octadecane', None)
    expect(oc is not None, 'Octadecane is in the chemical set')
    if oc is not None:
        expect(oc.Sfus is not None and abs(oc.Sfus / (oc.Hfus / 301.32) - 1.) < RTOL,
               f'Octadecane.Sfus == Hfus/301.32 (Sfus={oc.Sfus}, Hfus={oc.Hfus}, Tm={oc.Tm}) J/mol/K')
        print(f'  INFO  Octadecane.Hfus = {oc.Hfus} J/mol (chemicals 1.5.2 CRC: 61700.0)')

    if fails:
        raise AssertionError(f'{len(fails)} check(s) failed: {fails}')
    print('\nALL ETJ-RECONNECTION CHECKS PASSED')
    return True
