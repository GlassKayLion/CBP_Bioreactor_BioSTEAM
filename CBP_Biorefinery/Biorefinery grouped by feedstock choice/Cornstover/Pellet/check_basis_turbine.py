"""
check_basis_turbine.py -- independent electrical-basis check for the
Scenario II biogas Brayton train (``build_biogas_gas_turbine_cornstover``).

Usage in your own environment, AFTER building / re-simulating Scenario II:

    from check_basis_turbine import check_basis_turbine
    # any ONE of these works:
    check_basis_turbine(turbine_train)              # the builder's result dict
    check_basis_turbine(pellet_result['sys'])       # a bst.System
    check_basis_turbine(tea.units)                  # any iterable of units
    check_basis_turbine(bst.main_flowsheet)         # whole flowsheet

Units are located by ID suffix '_Expander', '_AirComp', '_FuelComp'
(prefix default 'BiogasTurbine'; pass prefix=None to accept any prefix
as long as exactly one of each is found).

What it checks (it does NOT trust the builder's own float keys):
  * shaft work per unit recomputed NOW from stream enthalpies,
    W = (outs[0].H - ins[0].H)/3600 kW, and cross-checked against
    design_results['Ideal power'] (x eta for the expander, / eta for the
    compressors) -- i.e. both of BioSTEAM's code paths agree;
  * reported/shaft ratio: expander == eta_gen, each compressor ==
    eta_gen/eta_mech (and NOT 1.0 -- the 'tempting shortcut');
  * the unit attributes that produce those ratios are actually set:
    turbine.efficiency == eta_gen, compressor driver 'Electric motor',
    driver_efficiency == eta_mech/eta_gen, design_results agree;
  * net identity: sum(power_utility.rate) == eta_gen*(W_t + sum W_c/eta_mech);
  * sign convention: expander < 0, compressors > 0, net < 0 (export).

No random numbers are used anywhere.
"""

GENERATOR_EFFICIENCY_KUBIS = 0.985        # Kubis & Lynd 2023 ESI A.3 Table 3, 98.5 %
COMPRESSOR_MECH_EFFICIENCY_KUBIS = 0.99   # Kubis & Lynd 2023 ESI A.3 Table 3, 99 %

_SUFFIXES = {'turbine': '_Expander', 'air_compressor': '_AirComp',
             'fuel_compressor': '_FuelComp'}


def _units_from(obj):
    if isinstance(obj, dict):
        return [u for u in obj.values() if hasattr(u, 'ID')]
    if hasattr(obj, 'unit') and hasattr(obj, 'stream'):   # Flowsheet
        return list(obj.unit)
    if hasattr(obj, 'units'):                            # System / TEA
        return list(obj.units)
    return list(obj)


def _locate(obj, prefix):
    units = _units_from(obj)
    found = {}
    for key, suf in _SUFFIXES.items():
        hits = [u for u in units
                if u.ID.endswith(suf) and (prefix is None or u.ID == prefix + suf)]
        if len(hits) != 1:
            raise LookupError(f'expected exactly one unit with ID ending {suf!r} '
                              f'(prefix={prefix!r}); found {[u.ID for u in hits]}')
        found[key] = hits[0]
    return found


def _shaft_kW(u):
    return (u.outs[0].H - u.ins[0].H) / 3600.


def _close(a, b, rtol):
    return abs(a - b) <= rtol * max(abs(a), abs(b), 1e-12)


def check_basis_turbine(obj, prefix='BiogasTurbine',
                        eta_gen=GENERATOR_EFFICIENCY_KUBIS,
                        eta_mech=COMPRESSOR_MECH_EFFICIENCY_KUBIS,
                        rtol=1e-6, verbose=True):
    u = _locate(obj, prefix)
    T, A, F = u['turbine'], u['air_compressor'], u['fuel_compressor']
    errors = []

    def req(cond, msg):
        if not cond:
            errors.append(msg)

    # --- attributes that drive _set_power (turbine.py:142-144, compressor.py:223-232)
    req(_close(T.efficiency, eta_gen, 1e-12), f'turbine.efficiency={T.efficiency} != {eta_gen}')
    req(_close(T.design_results.get('Motor efficiency', float('nan')), eta_gen, 1e-12),
        f"turbine design_results['Motor efficiency']={T.design_results.get('Motor efficiency')}")
    for C in (A, F):
        req(C.design_results.get('Driver') == 'Electric motor',
            f"{C.ID} Driver={C.design_results.get('Driver')!r} (must be 'Electric motor': "
            "other branches zero net electricity or raise)")
        req(not isinstance(C.driver_efficiency, str)
            and _close(C.driver_efficiency, eta_mech / eta_gen, 1e-12),
            f'{C.ID} driver_efficiency={C.driver_efficiency!r} != eta_mech/eta_gen={eta_mech/eta_gen}')
        req(_close(C.design_results.get('Driver efficiency', float('nan')), eta_mech / eta_gen, 1e-12),
            f"{C.ID} design_results['Driver efficiency']={C.design_results.get('Driver efficiency')}")

    # --- shaft work, two independent BioSTEAM code paths
    rows = []
    for key, unit, expected in (('turbine', T, eta_gen),
                                ('air_compressor', A, eta_gen / eta_mech),
                                ('fuel_compressor', F, eta_gen / eta_mech)):
        W = _shaft_kW(unit)
        ideal = unit.design_results['Ideal power']
        W_from_design = ideal * unit.eta if key == 'turbine' else ideal / unit.eta
        req(_close(W, W_from_design, rtol),
            f'{unit.ID}: stream dH {W} vs design-path shaft {W_from_design}')
        rate = unit.power_utility.rate
        ratio = rate / W
        req(_close(ratio, expected, rtol), f'{unit.ID}: reported/shaft {ratio} != {expected}')
        if key != 'turbine':
            req(not _close(ratio, 1.0, 1e-9), f'{unit.ID}: ratio is 1.0 -- tempting shortcut used')
        hp = unit.power_utility.get_property('consumption', 'hp') if key != 'turbine' else float('nan')
        rows.append((unit.ID, W, rate, ratio, expected, hp))

    W_t = rows[0][1]
    W_c = rows[1][1] + rows[2][1]
    net_reported = T.power_utility.rate + A.power_utility.rate + F.power_utility.rate
    net_expected = eta_gen * (W_t + W_c / eta_mech)
    req(_close(net_reported, net_expected, rtol),
        f'net identity: reported {net_reported} vs eta_gen*(W_t+W_c/eta_mech) {net_expected}')
    shortcut = eta_gen * W_t + W_c          # turbine*eta_gen, compressors /1.0
    req(not _close(net_reported, shortcut, 1e-6), 'net equals the tempting-shortcut value')
    req(W_t < 0 and rows[1][1] > 0 and rows[2][1] > 0, 'shaft sign convention violated')
    req(T.power_utility.rate < 0 and A.power_utility.rate > 0 and F.power_utility.rate > 0,
        'power_utility sign convention violated')
    req(net_reported < 0, f'net {net_reported} kW is not an export (negative)')

    if verbose:
        print(f"{'unit':28s} {'shaft kW':>12s} {'reported kW':>12s} {'ratio':>9s} {'expected':>9s} {'costed hp':>10s}")
        for ID, W, rate, ratio, exp, hp in rows:
            print(f'{ID:28s} {W:12.2f} {rate:12.2f} {ratio:9.6f} {exp:9.6f} {hp:10.1f}')
        print(f"{'NET':28s} {W_t + W_c/eta_mech:12.2f} {net_reported:12.2f} "
              f"{net_reported/(W_t + W_c/eta_mech):9.6f} {eta_gen:9.6f}   (shaft = W_t + W_c/eta_mech)")
        print(f'net identity reported/expected = {net_reported/net_expected:.12f}; '
              f'tempting-shortcut value would be {shortcut:.2f} kW; '
              f'shared-builder defaults would be {0.65*W_t + W_c/0.80:.2f} kW')
        print('RESULT:', 'PASS' if not errors else 'FAIL')
        for e in errors:
            print('  -', e)
    if errors:
        raise AssertionError('; '.join(errors))
    return {'W_t_kW': W_t, 'W_c_kW': W_c, 'net_reported_kW': net_reported,
            'net_expected_kW': net_expected, 'rows': rows}


if __name__ == '__main__':
    import sys
    print('Import this module and call check_basis_turbine(<result dict | System | units>).',
          file=sys.stderr)
