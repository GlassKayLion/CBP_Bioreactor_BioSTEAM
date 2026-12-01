"""
check_basis_pasteurization_steam.py  (checker script, 2026-12-01)

Checks the "_resize_pasteurization_steam" specification added to
T6_LivePastSteamHX in tier_b_live_splice_cornstover.py (recovered-steam branch,
use_two_feed_column=False).

Builds SAF config B (saf_config_b_2024_kubis_wwt_pellet.solve_saf_mssp_config_b_2024),
then, at the build state, after corn stover +10 % and after restoring it:

  1. the specification is installed on the heater (run_after_specifications True);
  2. steam chain mass is consistent:
       T6_live_process_water = clean-steam pump out = condenser steam outs[1]
       = compressor in = compressor out = heater steam in = heater condensate;
  3. the steam is fully vaporized at the condenser outlet, compressor outlet and
     heater inlet, and the compressor inlet is the SATURATED vapour the condenser's
     _design makes from the pumped water (fresh flash of a copy at _sgc.P_steam),
     compared on specific enthalpy, and the compressor OUTLET equals the seed state
     (saturated 1 atm steam compressed with the same settings) -- the outlet check
     and check 5 are what catch a wet state carried over from an earlier shortfall
     run (the inlet is re-flashed by the condenser's _design after the compressor
     has run, so it cannot show it);
  4. the flow equals an independent recomputation of the demand
     (required_recovered_steam_flow on a fresh _compressed_steam_seed and the
     heater's live slurry inlet), within the bisection tolerance (1 kg/hr);
  5. the pasteurized slurry leaves the heater at T_PAST_K (105 C);
  6. condenser shortfall is 0 and assert_water_side_current() passes.

Optional --shortfall: drives solids loading to 0.06 (beyond the condenser's spare
duty in the 2026-12-01 build), then back to 0.20, and applies the same checks to
the run AFTER the shortfall. On the code as checked this is expected to FAIL
(measured 2026-12-01: heater 104.88 C, compressor outlet 120.0 C instead of
122.6 C because it compressed the previous run's wet steam; the guard
assert_water_side_current still passes).

No random seed is set; nothing is written to disk.

Usage (from the Pellet folder, or pass --pellet):
    python check_basis_pasteurization_steam.py [--pellet PATH] [--shortfall]
Exit code 0 = all checks passed, 1 = at least one failed.
"""
import argparse
import contextlib
import io
import os
import sys
import warnings

warnings.filterwarnings('ignore')

ap = argparse.ArgumentParser()
ap.add_argument('--pellet', default=os.path.dirname(os.path.abspath(__file__)))
ap.add_argument('--shortfall', action='store_true')
ap.add_argument('--verbose', action='store_true')
args = ap.parse_args()
os.chdir(args.pellet)
sys.path.insert(0, args.pellet)

_quiet = (lambda: contextlib.nullcontext()) if args.verbose else \
    (lambda: contextlib.redirect_stdout(io.StringIO()))

with _quiet():
    import saf_config_b_2024_kubis_wwt_pellet as cfgB
    r = cfgB.solve_saf_mssp_config_b_2024()
import parameters  # SAF_DENSITY_KGGAL, used only for the printed MSSP
from recovered_steam_train_cornstover import (
    required_recovered_steam_flow, _compressed_steam_seed, T_PAST_K, P_CLEAN_STEAM_PA)

F = r['plant']['F']
tea = r['plant']['tea']
S = tea.system
U = {u.ID: u for u in S.units}
hx = U['T6_LivePastSteamHX']
comp = U['T6_LiveSteamRec_Compressor']
pump = U['T6_LiveCleanSteamFeedPump']
pw = F.stream.T6_live_process_water
_found = [u.condenser for u in S.units
          if type(getattr(u, 'condenser', None)).__name__ == 'SteamGeneratingCondenser']
if len(_found) != 1:
    sys.exit(f'expected exactly one SteamGeneratingCondenser in the TEA system, found {len(_found)}')
sgc = _found[0]
seed = _compressed_steam_seed('chk_past_steam')   # unregistered copy, see its docstring

# Numerical tolerances of this check (not model parameters).
REL_MASS_TOL = 1e-6      # same relative tolerance as assert_water_side_current
DEMAND_TOL_KG_HR = 1.0   # = required_recovered_steam_flow's default tol_kg_hr
T_TOL_K = 0.01
V_FULL = 0.999           # = steam_generating_condenser_cornstover._V_FULL
H_REL_TOL = 1e-6

failures = []


def _check(tag, name, ok, detail):
    print(f"  [{'PASS' if ok else 'FAIL'}] {tag}: {name} -- {detail}")
    if not ok:
        failures.append(f'{tag}: {name}')


def check_state(tag):
    _check(tag, 'spec installed',
           any(getattr(ps.f, '__name__', '') == '_resize_pasteurization_steam'
               for ps in hx.specifications) and hx.run_after_specifications,
           f'{hx.specifications}, run_after={hx.run_after_specifications}')
    chain = [('T6_live_process_water', pw), ('pump out', pump.outs[0]),
             ('condenser steam', sgc.outs[1]), ('compressor in', comp.ins[0]),
             ('compressor out', comp.outs[0]), ('heater steam in', hx.ins[0]),
             ('heater condensate', hx.outs[0])]
    ref = pw.F_mass
    bad = [(n, s.F_mass) for n, s in chain
           if abs(s.F_mass - ref) > REL_MASS_TOL * max(ref, 1.0)]
    _check(tag, 'steam chain mass', not bad,
           f'{ref:,.2f} kg/hr' + (f'; mismatched {bad}' if bad else ''))
    for n, s in [('condenser steam', sgc.outs[1]), ('compressor out', comp.outs[0]),
                 ('heater steam in', hx.ins[0])]:
        _check(tag, f'{n} vaporized', s.vapor_fraction >= V_FULL,
               f'V={s.vapor_fraction:.5f}')
    sat = pump.outs[0].copy()
    sat.P = sgc.P_steam
    sat.vle(V=1.0, P=sgc.P_steam)
    h_sat = sat.H / sat.F_mass
    h_in = comp.ins[0].H / comp.ins[0].F_mass
    _check(tag, 'compressor inlet = saturated vapour from the pumped water',
           abs(h_in - h_sat) <= H_REL_TOL * abs(h_sat),
           f'h_in={h_in:,.4f} vs h_sat={h_sat:,.4f} kJ/kg; T_in={comp.ins[0].T - 273.15:.3f} C, '
           f'P_in={comp.ins[0].P:,.0f} Pa')
    # The compressor INLET is the same object the condenser's _design re-flashes
    # after the compressor has run, so it cannot show staleness. The compressor
    # OUTLET can: it must equal the seed, which is saturated steam at
    # P_CLEAN_STEAM_PA compressed by the same IsentropicCompressor settings
    # (recovered_steam_train_cornstover._compressed_steam_seed). Valid while
    # sgc.P_steam equals that pressure, which is checked too.
    _check(tag, 'condenser P_steam = seed basis', sgc.P_steam == P_CLEAN_STEAM_PA,
           f'{sgc.P_steam} vs {P_CLEAN_STEAM_PA} Pa')
    h_out = comp.outs[0].H / comp.outs[0].F_mass
    h_seed = seed.H / seed.F_mass
    _check(tag, 'compressor outlet = compressed saturated steam (seed state)',
           abs(h_out - h_seed) <= H_REL_TOL * abs(h_seed) and abs(comp.outs[0].T - seed.T) <= T_TOL_K,
           f'h_out={h_out:,.4f} vs h_seed={h_seed:,.4f} kJ/kg; '
           f'T_out={comp.outs[0].T - 273.15:.3f} vs {seed.T - 273.15:.3f} C')
    demand = required_recovered_steam_flow(seed, hx.ins[1])
    _check(tag, 'flow = independent demand', abs(hx.ins[0].F_mass - demand) <= DEMAND_TOL_KG_HR,
           f'heater steam {hx.ins[0].F_mass:,.2f} vs demand {demand:,.2f} kg/hr')
    T_out = hx.outs[1].T
    _check(tag, 'pasteurized at T_PAST_K', abs(T_out - T_PAST_K) <= T_TOL_K,
           f'{T_out - 273.15:.3f} C (target {T_PAST_K - 273.15:.2f} C)')
    _check(tag, 'condenser shortfall 0', (sgc.shortfall or 0.0) <= 1.0,
           f'{(sgc.shortfall or 0.0) / 1e6:.4f} GJ/hr')
    try:
        sgc.assert_water_side_current()
        ok, msg = True, 'passed'
    except Exception as e:  # report, do not hide
        ok, msg = False, repr(e)[:200]
    _check(tag, 'assert_water_side_current', ok, msg)
    mssp = tea.solve_price(F.stream.SAF) * parameters.SAF_DENSITY_KGGAL
    print(f'  [info] {tag}: MSSP {mssp:.5f} USD/gal; compressor {comp.power_utility.rate:,.1f} kW; '
          f'slurry {hx.ins[1].F_mass:,.0f} kg/hr at {hx.ins[1].T - 273.15:.2f} C')


def resim():
    with _quiet():
        S.simulate()


print(f"build: MSSP {r['MSSP_gal']:.5f} USD/gal")
check_state('build')
stover = F.stream.corn_stover
F0 = stover.F_mass
stover.F_mass = F0 * 1.10
resim()
check_state('stover +10%')
stover.F_mass = F0
resim()
check_state('restored')

if args.shortfall:
    M = U['M_slurry']
    sl0 = M.solids_loading
    M.solids_loading = 0.06
    resim()
    print(f"  [info] solids 0.06: shortfall {(sgc.shortfall or 0) / 1e6:.4f} GJ/hr, "
          f"heater {hx.outs[1].T - 273.15:.3f} C, condenser steam V={sgc.outs[1].vapor_fraction:.5f}")
    M.solids_loading = sl0
    resim()
    check_state('first run after a shortfall run')

print('\nRESULT:', 'ALL PASSED' if not failures else f'{len(failures)} FAILED: {failures}')
sys.exit(1 if failures else 0)
