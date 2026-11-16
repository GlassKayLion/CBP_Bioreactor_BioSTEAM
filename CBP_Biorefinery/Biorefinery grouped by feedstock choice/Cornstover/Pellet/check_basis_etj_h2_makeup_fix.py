#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_basis_etj_h2_makeup_fix.py  (independent checker, 2026-10-23)
=====================================================================
NOT EXECUTED against the real plant. It was written by the independent checker,
who did not have the project modules. It was only smoke-run against a toy
BioSTEAM 2.44.3 flowsheet with the same unit/stream IDs (mock runner module,
see smoke_check/ next to this file). Run it in your own environment, from the
Pellet folder (same place as diag_saf_restart_2026_10_23.py):

    python -u check_basis_etj_h2_makeup_fix.py --config saf_A
    python -u check_basis_etj_h2_makeup_fix.py --config saf_B
    (add --after-model to also register the UA parameters first and re-check that
     the fix is still installed after apply_ua_rules / add_etj_reaction_parameters)

What it checks (exit code 1 if any assert fails):
  1. The fix is installed exactly once: the sink of Hydrogen_In (T102) has the
     h2_flow spec (etj_no_facilities.py:147-151); its outlet's sink (M203) has
     exactly ONE specification, that specification is the bound method T102.run
     (etj_h2_makeup_fix_2026_10_23.py:87,120), and M203.run_after_specifications
     is True (thermosteam/network.py:1374, 1457).
  2. Reports the innermost subsystem of tea.system that contains M203, and
     whether T102 is in it (expected: not in it -> the fix is what keeps the
     make-up inside the loop).
  3. Restart test (same steps as diag_saf_restart_2026_10_23.py:69-71):
     S0 build state, S1 simulate, S2 empty_recycles+reset_cache+simulate,
     S3 simulate. Asserts:
       - no state raises (previously S3 raised InfeasibleRegion at R203);
       - MSSP of S0..S3 within 1 % of S1;
       - H2 recycle / fresh (mass) within 2 % of 1.7/1.3 = 1.3077
         (etj_no_facilities.py:145-146 comment; observed 437/333 = 1.312 in S1
         of the 2026-10-23 diag log);
       - (fresh + recycle) H2 [kmol/h] within 1 % of 3 x olefins out of R202
         (etj_no_facilities.py:149-151; R202 object taken from the h2_flow
         closure, i.e. exactly what the spec reads);
       - Hydrogen_In flow and T102 installed cost within 1 % of S1.
     Prints (does not assert) every unit whose installed cost moves > 1 %
     between S1 and S2 (the 2026-10-23 diag also showed H202, upstream of the H2
     loop, moving +1.26 %: this tells you whether that persists after the fix).
No random numbers are drawn and no seed is set. Nothing is written to disk.
"""
import argparse
import importlib
import sys

DESIGN_RATIO = 1.7 / 1.3            # etj_no_facilities.py:145-146 (85 % PSA recovery, 3:1 H2:olefin)
RATIO_TOL = 0.02
MSSP_TOL = 0.01
OLEFINS = ('Butene', 'Hex-1-ene', 'Dec-1-ene', 'Octadec-1-ene')   # etj_no_facilities.py:149-150

failures = []


def check(cond, msg):
    print(('  [PASS] ' if cond else '  [FAIL] ') + msg)
    if not cond:
        failures.append(msg)


def closure_of(f):
    names = getattr(getattr(f, '__code__', None), 'co_freevars', ())
    cells = getattr(f, '__closure__', None) or ()
    return {n: c.cell_contents for n, c in zip(names, cells)}


def locate(FE):
    T102 = FE.stream.Hydrogen_In.sink                       # etj_no_facilities.py:73-74
    h2_specs = [ps for ps in T102.specifications if getattr(ps.f, '__name__', None) == 'h2_flow']
    check(len(h2_specs) == 1, f'{T102!r} (sink of Hydrogen_In) has exactly one h2_flow spec '
          f'(found {len(h2_specs)})')
    M203 = T102.outs[0].sink                                 # etj_no_facilities.py:154
    cl = closure_of(h2_specs[0].f) if h2_specs else {}
    R202 = cl.get('olig_1')                                  # etj_no_facilities.py:149 reads olig_1.outs[0]
    rec = cl.get('h2_recycle')                               # etj_no_facilities.py:151
    if R202 is None:
        R202 = FE.unit.R202
        print('  NOTE: h2_flow closure has no olig_1; using FE.unit.R202')
    if rec is None:
        rec = FE.stream.h2_recycle
        print('  NOTE: h2_flow closure has no h2_recycle; using FE.stream.h2_recycle')
    check(rec is FE.stream.h2_recycle, 'h2_flow reads the same h2_recycle object as FE.stream.h2_recycle')
    check(any(s is rec for s in M203.ins), f'{M203!r} takes h2_recycle as an inlet')
    return T102, M203, R202, rec


def check_installed(T102, M203):
    fix_specs = [ps for ps in M203.specifications if ps.f == T102.run]
    check(len(fix_specs) == 1, f'fix installed exactly once on {M203.ID} (found {len(fix_specs)})')
    check(len(M203.specifications) == 1, f'{M203.ID} has no other specification '
          f'({[getattr(ps.f, "__name__", ps.f) for ps in M203.specifications]})')
    check(M203.run_after_specifications is True, f'{M203.ID}.run_after_specifications is True')
    if fix_specs:
        check(not fix_specs[0].impacted_units, 'fix spec has no impacted_units (path = ())')


def innermost(system, unit):
    for sub in system.subsystems:
        if unit in sub.units:
            return innermost(sub, unit) or sub
    return None


def snapshot(b, T102, R202, rec):
    tea, product, density = b['tea'], b['product'], b['density']
    h2_in = T102.ins[0]
    olef = R202.outs[0]
    present = [c for c in OLEFINS if c in olef.chemicals]
    return dict(
        MSSP=tea.solve_price(product) * density,             # diag_saf_restart_2026_10_23.py:41
        fresh_kg=h2_in.F_mass, rec_kg=rec.F_mass,
        fresh_kmol=h2_in.imol['Hydrogen'], rec_kmol=rec.imol['Hydrogen'],
        olef_kmol=sum(olef.imol[c] for c in present), olefins_present=tuple(present),
        T102_cost=T102.installed_cost,
        unit_costs={u.ID: u.installed_cost for u in tea.system.units},
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', default='saf_A', choices=('saf_A', 'saf_B'))
    ap.add_argument('--after-model', action='store_true')
    ap.add_argument('--runner', default='ua_runner_2026_10_21')
    a = ap.parse_args()
    runner = importlib.import_module(a.runner)
    print(f'== building {a.config} with {a.runner}._build (its fix gate runs inside)')
    if a.after_model:
        model, reg, b = runner.build_model(a.config)
        print(f'  UA parameters registered: {len(model.parameters)}')
    else:
        b = runner._build(a.config)
    FE, system = b['FE'], b['tea'].system

    print('== 1. fix installation')
    T102, M203, R202, rec = locate(FE)
    check_installed(T102, M203)

    print('== 2. loop membership')
    loop = innermost(system, M203)
    print(f'  innermost subsystem containing {M203.ID}: {getattr(loop, "ID", None)} '
          f'(units: {[u.ID for u in loop.units] if loop is not None else None})')
    print(f'  {T102.ID} inside it: {loop is not None and T102 in loop.units}')
    print(f'  {R202.ID} inside it: {loop is not None and R202 in loop.units}')

    print('== 3. restart test')
    states = {'S0': snapshot(b, T102, R202, rec)}
    steps = (('S1', lambda: system.simulate()),
             ('S2', lambda: (system.empty_recycles(), system.reset_cache(), system.simulate())),
             ('S3', lambda: system.simulate()))
    for label, step in steps:
        try:
            step()
        except Exception as e:
            check(False, f'{label}: simulate raised {type(e).__name__}: {e}')
            continue
        states[label] = snapshot(b, T102, R202, rec)
    for k, s in states.items():
        ratio = s['rec_kg'] / s['fresh_kg'] if s['fresh_kg'] else float('nan')
        print(f'  {k}: MSSP {s["MSSP"]:.4f}  Hydrogen_In {s["fresh_kg"]:.2f} kg/h  h2_recycle '
              f'{s["rec_kg"]:.2f} kg/h  rec/fresh {ratio:.4f}  T102 installed {s["T102_cost"]:,.0f}')
    if 'S1' not in states:
        check(False, 'S1 missing; cannot compare')
    else:
        ref = states['S1']
        check(set(ref['olefins_present']) == set(OLEFINS),
              f'all four olefins present in R202 outlet ({ref["olefins_present"]})')
        for k, s in states.items():
            check(abs(s['MSSP'] - ref['MSSP']) <= MSSP_TOL * abs(ref['MSSP']),
                  f'{k} MSSP {s["MSSP"]:.4f} within 1 % of S1 {ref["MSSP"]:.4f}')
            if k == 'S0':
                continue   # S0 is the pre-fix Tier B state; only its MSSP is compared
            ratio = s['rec_kg'] / s['fresh_kg']
            check(abs(ratio / DESIGN_RATIO - 1) <= RATIO_TOL,
                  f'{k} H2 recycle/fresh {ratio:.4f} within 2 % of {DESIGN_RATIO:.4f}')
            tot = s['fresh_kmol'] + s['rec_kmol']
            check(abs(tot - 3 * s['olef_kmol']) <= 0.01 * 3 * s['olef_kmol'],
                  f'{k} fresh+recycle H2 {tot:.3f} kmol/h within 1 % of 3 x olefins {3 * s["olef_kmol"]:.3f}')
            check(abs(s['fresh_kg'] - ref['fresh_kg']) <= 0.01 * ref['fresh_kg'],
                  f'{k} Hydrogen_In {s["fresh_kg"]:.2f} within 1 % of S1')
            check(abs(s['T102_cost'] - ref['T102_cost']) <= 0.01 * max(ref['T102_cost'], 1.0),
                  f'{k} T102 installed cost within 1 % of S1')
        if 'S2' in states:
            moved = [(u, ref['unit_costs'][u], c) for u, c in states['S2']['unit_costs'].items()
                     if u in ref['unit_costs'] and abs(c - ref['unit_costs'][u]) > 0.01 * max(abs(ref['unit_costs'][u]), 1.0)]
            print(f'  units whose installed cost moves > 1 % from S1 to S2: {len(moved)}')
            for u, c1, c2 in moved:
                print(f'    {u}: {c1:,.0f} -> {c2:,.0f} ({(c2 - c1) / max(abs(c1), 1.0) * 100:+.2f} %)')
    print('== re-check installation after the restart test')
    check_installed(T102, M203)
    print(f'\nRESULT: {"ALL CHECKS PASSED" if not failures else f"{len(failures)} CHECK(S) FAILED"}')
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    main()
