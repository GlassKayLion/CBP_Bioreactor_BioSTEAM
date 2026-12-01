"""
check_basis_biogas_turbine_reconnect.py
=======================================
NOT EXECUTED ON THE USER'S FLOWSHEET. Written by the independent checker on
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
        O2_exp = 2.0 * CH4 * EXCESS_AIR_RATIO           # turbine module 569
        expect(_rel(O2, O2_exp) < RTOL or (O2_exp == 0 and O2 == 0),
               f'[{tag}] air O2 {O2:.6g} == 2*CH4*{EXCESS_AIR_RATIO} = {O2_exp:.6g} kmol/h')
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
