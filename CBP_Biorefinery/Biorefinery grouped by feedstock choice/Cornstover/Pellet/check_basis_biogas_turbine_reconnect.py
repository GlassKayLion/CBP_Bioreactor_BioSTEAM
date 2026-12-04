"""
check_basis_biogas_turbine_reconnect.py
=======================================
UPDATED 2026-12-03 (writer): expected combustion air is now the stoichiometric
O2 of every combustible in the fuel (atom balance), not 2*CH4, and the flue
gas must carry no unburned C/H species; see _air_checks. The writer ran this
version on a copy of Kay's SAF B build (2026-12-03); line references below to
biogas_gas_turbine_cornstover.py predate that day's edits and may be off by ~30.
ORIGINAL NOTE: NOT EXECUTED ON THE USER'S FLOWSHEET. Written by the independent checker on
2026-11-30; smoke-run only against a stand-in BioSTEAM flowsheet (oilcane /
cellulosic stand-in chemicals, 2026-11-19 s67 composition) in the checker's
venv (biosteam 2.44.3 / thermosteam 0.42.2). Run it in your own environment
AFTER apply_tier_a_live_splices(...) (and the resimulation) has finished.

Usage (in the same Python session that built the system):
    from check_basis_biogas_turbine_reconnect import check
    check(system=pellet_result['sys'])            # read-only checks
    check(system=pellet_result['sys'], perturb=True)  # also re-simulates
        # the system once with s67 CH4 x1.10, checks air follows, restores

Every attribute read below is traced to a file:line in the checked code.
Units/streams are found by ID in bst.main_flowsheet (IDs from
biogas_boiler_turbine_split.py build_biogas_boiler_turbine_split and
biogas_gas_turbine_cornstover.py:543-556, 581-585).
"""
import biosteam as bst

# Module constants, imported (not retyped) so the check uses the same objects
# the builder used:
#   biogas_gas_turbine.py:184,189,190 (EXCESS_AIR_RATIO 2.0, AIR_O2 0.21, AIR_N2 0.79)
#   biogas_gas_turbine_cornstover.py:302-303 (eta_gen 0.985, eta_mech 0.99)
#   biogas_boiler_turbine_split.py TURBINE_SPLIT_FRACTION 0.39
from biogas_gas_turbine import EXCESS_AIR_RATIO, AIR_O2_MOL_FRAC, AIR_N2_MOL_FRAC
from biogas_gas_turbine_cornstover import (
    GENERATOR_EFFICIENCY, COMPRESSOR_MECHANICAL_EFFICIENCY,
)
from biogas_boiler_turbine_split import TURBINE_SPLIT_FRACTION

RTOL = 1e-9


def _rel(a, b):
    return abs(a - b) / max(abs(b), 1e-12)


def _get_unit(ID):
    return getattr(bst.main_flowsheet.unit, ID)


def check(system=None, perturb=False, ID='BiogasTurbine', split_ID='BiogasSplit'):
    fails = []

    def expect(cond, msg):
        print(('  PASS  ' if cond else '  FAIL  ') + msg)
        if not cond:
            fails.append(msg)

    # Spec-pinned constants (values the spec says are unchanged).
    expect(EXCESS_AIR_RATIO == 2.0, f'EXCESS_AIR_RATIO == 2.0 (got {EXCESS_AIR_RATIO})')
    expect(AIR_O2_MOL_FRAC == 0.21 and AIR_N2_MOL_FRAC == 0.79,
           f'air O2/N2 = 0.21/0.79 (got {AIR_O2_MOL_FRAC}/{AIR_N2_MOL_FRAC})')
    expect(GENERATOR_EFFICIENCY == 0.985 and COMPRESSOR_MECHANICAL_EFFICIENCY == 0.99,
           'eta_gen/eta_mech = 0.985/0.99')
    expect(TURBINE_SPLIT_FRACTION == 0.39, 'TURBINE_SPLIT_FRACTION == 0.39')

    split = _get_unit(split_ID)
    fc = _get_unit(f'{ID}_FuelComp')
    ac = _get_unit(f'{ID}_AirComp')
    cb = _get_unit(f'{ID}_Combustor')
    ex = _get_unit(f'{ID}_Expander')

    # Spec item 1: driver line 364, turbine built on splitter.outs[1].
    expect(fc.ins[0] is split.outs[1],
           f'{fc.ID}.ins[0] is {split_ID}.outs[1] ({fc.ins[0].ID})')
    expect(fc.ins[0].source is split, f'fuel source is {split_ID}')
    # The removed cleaned-fuel stream forced phase='g' (orig driver 353-356);
    # the split now inherits its phase from gas_mixer's outlet (s67). The
    # compressor runs with vle=False (compressor.py:546-558), so a liquid or
    # multi-phase fuel would be compressed with the wrong phase's properties.
    expect(getattr(fc.ins[0], 'phase', None) == 'g' and not getattr(fc.ins[0], 'phases', ('g',))[1:],
           f'turbine fuel is single-phase gas (phase={getattr(fc.ins[0], "phase", None)!r})')
    # Spec item 1: removed driver lines (orig 353-358) -> no cleaned-fuel stream.
    expect(not hasattr(bst.main_flowsheet.stream, 'T6_BiogasTurbine_cleaned_fuel'),
           "no stream 'T6_BiogasTurbine_cleaned_fuel' in main_flowsheet")
    # Unchanged driver line 352: SuccinicAcid Sfus = Hfus / 458.15.
    SA = split.outs[1].chemicals.SuccinicAcid
    expect(SA.Sfus is not None and _rel(SA.Sfus, SA.Hfus / 458.15) < RTOL,
           f'SuccinicAcid.Sfus == Hfus/458.15 (Sfus={SA.Sfus}, Hfus={SA.Hfus})')
    # Split fraction (every component 39%).
    if split.ins[0].F_mol > 0:
        expect(_rel(split.outs[1].F_mol, TURBINE_SPLIT_FRACTION * split.ins[0].F_mol) < 1e-6,
               'turbine split = 39% of combined gas (mol)')
    print(f'  INFO  water in turbine fuel: {fc.ins[0].imass["Water"]:.3f} kg/h '
          '(spec: ~214 kg/h in the 2026-11-19 run)')

    # Spec item 4: specification on the combustor (turbine module 568-574;
    # thermosteam/network.py:1331-1376 add_specification, 1429-1460 run).
    names = [getattr(ps.f, '__name__', None) for ps in cb.specifications]
    expect(names.count('_resize_combustion_air') == 1,
           f'{cb.ID} has exactly one _resize_combustion_air spec (specs: {names})')
    expect(cb.run_after_specifications is True, f'{cb.ID}.run_after_specifications is True')
    if system is not None:
        uids = {u.ID for u in system.units}
        for u in (split, fc, ac, cb, ex):
            expect(u.ID in uids, f'{u.ID} is in system.units')

    def _air_checks(tag):
        CH4 = fc.ins[0].imol['CH4']
        O2 = ac.ins[0].imol['O2']
        N2 = ac.ins[0].imol['N2']
        # UPDATED 2026-12-03: the combustor burns every combustible species, so the
        # expected air is re-derived INDEPENDENTLY of the code's reaction objects,
        # from an atom balance for complete combustion to CO2 / H2O / SO2 / N2:
        # O2 per kmol of a species = C + H/4 + S - O/2 (CO2 and H2O give 0).
        # For CH4 alone this is the old 2*CH4 rule.
        # Valid for species made only of C, H, O, N, S (N -> N2, S -> SO2); it equals
        # thermosteam's own combustion O2 for NH3, glycine, H2S, urea and CH4 (checked
        # 2026-12-03). Species with other elements (Cl, P, metals) or no atoms at all
        # are not counted and are listed instead.
        fuel = fc.ins[0]
        O2_stoich = 0.0
        not_counted = {}
        for chem, n in zip(fuel.chemicals, fuel.mol):
            a_ = chem.atoms
            if n <= 0:
                continue
            if not a_ or set(a_) - {'C', 'H', 'O', 'N', 'S'}:
                not_counted[chem.ID] = n
                continue
            if not (a_.get('C') or a_.get('H')):
                continue
            O2_stoich += n * (a_.get('C', 0) + a_.get('H', 0) / 4. + a_.get('S', 0) - a_.get('O', 0) / 2.)
        if not_counted:
            print(f'  INFO  [{tag}] fuel species outside the C/H/O/N/S atom balance (not counted): {not_counted}')
        O2_exp = O2_stoich * EXCESS_AIR_RATIO
        expect(_rel(O2, O2_exp) < RTOL or (O2_exp == 0 and O2 == 0),
               f'[{tag}] air O2 {O2:.6g} == stoichiometric O2 (atom balance) x {EXCESS_AIR_RATIO} '
               f'= {O2_exp:.6g} kmol/h (2*CH4*{EXCESS_AIR_RATIO} alone would be {2.0 * CH4 * EXCESS_AIR_RATIO:.6g})')
        unburned = {c.ID: n for c, n in zip(cb.outs[0].chemicals, cb.outs[0].mol)
                    if n > 1e-9 and c.atoms and (c.atoms.get('C') or c.atoms.get('H'))
                    and not set(c.atoms) - {'C', 'H', 'O', 'N', 'S'}
                    and c.ID not in ('CO2', 'H2O', 'Water')}
        no_atoms = {c.ID: n for c, n in zip(cb.outs[0].chemicals, cb.outs[0].mol) if n > 1e-9 and not c.atoms}
        if no_atoms:
            print(f'  INFO  [{tag}] flue species with no atoms (invisible to the unburned test): {no_atoms}')
        expect(not unburned, f'[{tag}] no unburned C/H species in the flue gas (got {unburned})')
        expect(_rel(N2, O2 * AIR_N2_MOL_FRAC / AIR_O2_MOL_FRAC) < RTOL or (O2 == 0 and N2 == 0),
               f'[{tag}] air N2 == O2*0.79/0.21')
        expect(_rel(cb.ins[1].F_mol, ac.ins[0].F_mol) < RTOL or ac.ins[0].F_mol == 0,
               f'[{tag}] combustor sees the re-sized air (air_hp F_mol == air F_mol)')
        # compressor.py:565-567 (_design -> _set_power), 223-232: rate = W/driver_eff
        W_ac = (ac.outs[0].H - ac.ins[0].H) / 3600.
        if abs(W_ac) > 0:
            expect(_rel(ac.power_utility.rate,
                        W_ac * GENERATOR_EFFICIENCY / COMPRESSOR_MECHANICAL_EFFICIENCY) < 1e-6,
                   f'[{tag}] AirComp power_utility.rate from live streams '
                   f'({ac.power_utility.rate:.3f} kW)')
        net = ex.power_utility.rate + ac.power_utility.rate + fc.power_utility.rate
        Pnet = ex.design_results.get('Package net electric power')  # cornstover 376
        if Pnet is not None:
            expect(_rel(Pnet, -net) < 1e-6,
                   f'[{tag}] expander cost basis P_net {Pnet:.3f} == -(sum power) {-net:.3f} kW')
        print(f'  INFO  [{tag}] CH4 {CH4:.4f} kmol/h, O2 {O2:.4f} kmol/h, net {net:.2f} kW '
              f'(negative = export), flue T {cb.outs[0].T - 273.15:.1f} C')
        return CH4, O2, net

    base = _air_checks('as built/resimulated')

    if perturb:
        if system is None:
            raise ValueError('perturb=True needs system=')
        feed = split.ins[0]
        # s67 is an internal stream; perturb its source's CH4 production would be
        # model-specific, so scale the combined gas directly and re-run only the
        # turbine side via the system (the splitter re-reads its inlet).
        saved = feed.imol['CH4']
        try:
            feed.imol['CH4'] = saved * 1.10
            # _setup clears results (biosteam/_unit.py _check_run would
            # otherwise raise); AirComp is only RUN by the combustor spec
            # (turbine module 572), so set it up first and summarize after.
            ac._setup()
            split.simulate(); fc.simulate()
            cb.simulate()          # spec: re-size air + air_compressor.run()
            ac._summary()          # compressor.py:565-567 power from new streams
            ex.simulate()
            p = _air_checks('CH4 x1.10 (turbine side only)')
            expect(p[1] != base[1], '[CH4 x1.10] air O2 changed with the fuel')
        finally:
            feed.imol['CH4'] = saved
            system.simulate()
        _air_checks('restored after system.simulate()')

    # Basis table (inputs this change can affect).
    air = ac.ins[0]
    print('\nBASIS (live):')
    print(f'  bst.CE (CEPCI)                     = {bst.CE}  (2026-11-19 run record: 607.5)')
    print(f'  bst.PowerUtility.price $/kWh       = {bst.PowerUtility.price}  (run record: 0.0681)')
    print(f'  {air.ID}.price $/kg = {air.price}  (expected 0)')
    print(f'  {split.outs[1].ID}.price $/kg     = {split.outs[1].price}  (internal; expected 0)')
    print(f'  {ex.ID} Gas turbine package USD    = {ex.baseline_purchase_costs.get("Gas turbine package")}')
    if fails:
        raise AssertionError(f'{len(fails)} check(s) failed: {fails}')
    print('\nALL CHECKS PASSED')
    return True
