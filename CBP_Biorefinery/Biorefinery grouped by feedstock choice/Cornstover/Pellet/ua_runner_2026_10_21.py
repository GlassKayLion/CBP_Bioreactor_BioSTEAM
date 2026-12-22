#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ua_runner_2026_10_21.py
=======================
Monte Carlo uncertainty analysis (Latin hypercube) and Spearman sensitivity for
the four corn stover Kubis-basis configurations, using the parameter rules in
ua_rules_2026_10_21.py (Kay Glass, 2026-10-20/21; ranges changed 2026-11-05).

Configurations (run each in its OWN Python process -- the builds refuse a
second cost year in one process):
  2019_ethanol  ethanol-only, Kubis 2019 basis      (ethanol_only_mesp_cornstover_kubis_wwt_fork.py)
  2024_ethanol  ethanol-only, 2024 basis, full NREL WWT incl. aerobic digestion
                (ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost.py, apply_wwt_splice=False)
  2024_ethanol_kubis_wwt  same, with the Kubis anaerobic-only WWT splice (apply_wwt_splice=True)
  saf_A         SAF, 2024, solids boiler, full NREL WWT, no pellets (saf_config_a_2024_solids_bt_full_wwt.py)
  saf_B         SAF, 2024, pellets, full NREL WWT incl. aerobic digestion
                (saf_config_b_2024_kubis_wwt_pellet.py, apply_wwt_splice=False)
  saf_B_kubis_wwt  same, with the Kubis anaerobic-only WWT splice (apply_wwt_splice=True)
  (CHANGED 2026-12-14: 2024_ethanol and saf_B now use the full WWT train; the
  *_kubis_wwt configs keep the earlier anaerobic-only splice.)

Usage (from the Pellet folder)
------------------------------
  python ua_runner_2026_10_21.py --config 2019_ethanol --params-only   # build + list parameters, no sampling
  python ua_runner_2026_10_21.py --config 2019_ethanol --n 20          # trial run
  python ua_runner_2026_10_21.py --config 2019_ethanol                 # full run, N = 5000 (default)

Outputs go to CBP_Biorefinery/Output/UA_<today's date>/<config>/, or to
Output/<--out-dir>/<config>/ if that is given. Earlier runs are kept in their own dated
folders (UA_2026-11-09 after the stripper fix and turbine exhaust heat recovery,
UA_2026-11-05, UA_2026-10-21). Each run writes:
the parameter list
(ua_parameters_<config>.csv), the baseline TEA report, and everything the
project's existing visualization functions write (copied verbatim into
ua_visualization_2026_10_21.py): Visualization() for the ethanol configs and
Visualization_SAF() for the SAF configs -- Uncertainty_* and Description_*
workbooks, Spearman_RHO_* workbook, KDE PDF/CDF plots, CVaR prints and Spearman
tornados. The cross-configuration figures are made afterwards with
Output/UA_2026-10-21/fig3_gsa_tornado_ua_2026_10_21.py and
fig5_kde_overlay_ua_2026_10_21.py (adapted copies of Output/fig3_gsa_tornado_3_4.py
and Output/fig5_mssp_kde_overlay.py).

Before sampling, the script (1) checks the cost-year basis of the build
(CEPCI and electricity price exactly as each driver sets them), and (2)
re-simulates the baseline once with every parameter registered and stops if
the price metric differs from the build's own value by more than 1%. This
catches a parameter or wrapper that changes the system at its baseline value.
After sampling, every parameter is set back to its baseline and the system is
re-simulated, so no sampled value (module globals, bst.settings, prices) is
left behind. If that re-simulation fails from the last sample's recycle state,
the recycles are emptied and it is retried once (as BioSTEAM's Model does for a
failed sample); if it still fails, a warning is printed and the outputs, which
come only from the sample table, are written anyway (2026-10-23).

BioSTEAM 2.44.3 workaround (carried over from the existing UA scripts):
ConvergenceModel.load_responses is replaced by a stub during model.evaluate()
and restored afterwards.

thermosteam 0.42.2 guard (added 2026-10-23): Dortmund UNIFAC segfaults when
every chemical with Dortmund groups in a liquid is at zero mole fraction
(consistent with the 2026-10-22 saf_A / saf_B crashes in their first
samples; a guarded run reporting fallbacks > 0 confirms it). At
import, dortmund_gamma_guard_2026_10_23.apply_dortmund_gamma_guard() makes
that one case return gamma = 1 (Kay's decision, 2026-10-23); every other
composition gives the original result bit for bit. The runner prints how many
times the fallback was used during the build/baseline and during sampling.
faulthandler is enabled so any other crash in compiled code prints the
Python call stack to the log.

ETJ H2 make-up (added 2026-10-23): the SAF builds must come with
etj_h2_makeup_fix_2026_10_23 applied by their drivers (after Tier B); the
runner stops otherwise. Without it the fresh H2 is fixed from the recycle held
before each simulate(), so samples drift with the sampling order.

ETJ H2 storage tank (added 2026-10-28, basis changed 2026-10-30): the SAF builds
must come with T102 costed with Amos (1998) compressed-gas storage by their drivers
(etj_h2_tank_amos_cost_2026_10_30.py); the runner stops otherwise. Every
ETJ unit with purchase lines of its own then gets a purchase-cost multiplier
(ua_rules add_etj_equipment_cost_multipliers; the ETJ columns keep their existing
one; mixers and splitters have no cost).

Beer stripper and turbine exhaust heat recovery (added 2026-11-09): all four builds must
come with beer_stripper_energy_balance_2026_11_09 applied (feed stage 1, energy-balance
reboiler duty) and turbine_exhaust_heat_recovery_2026_11_09 (closed steam loop from the
turbine exhaust to the stripper reboiler; all four builds carry the gas turbine); otherwise
the runner refuses to sample.

ETJ catalyst replacement (added 2026-11-05): the SAF builds must come with the three
catalyst replacement streams priced by their drivers
(etj_catalyst_replacement_price_2026_11_05.py) and the streams must be TEA system
feeds; the runner stops otherwise. Their auto price parameters are removed: the
catalyst-price parameters move the reactor price and the stream price together.

Random seeds: none are set. Every run draws a fresh Latin hypercube.

Supersedes ethanol_only_uncertainty_cornstover_kubis_wwt_fork.py (2019) and
kubis_saf_uncertainty.py (2019 SAF build) for these four configurations; those
files are left unchanged.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import sys
from pathlib import Path


def _find_ancestor_with_file(start: Path, sentinel: str) -> Path:
    current = start.resolve()
    for _ in range(10):
        if (current / sentinel).exists():
            return current
        if current.parent == current:
            break
        current = current.parent
    raise FileNotFoundError(f"Could not find a directory containing '{sentinel}' "
                            f"while walking up from {start}.")


# sys.path bootstrap: copied from ethanol_only_uncertainty_cornstover_kubis_wwt_fork.py
# (final priority _CORNSTOVER_DIR > _CBP_BIOREFINERY > _ATJ_ROOT > _HERE > _SHARED).
_HERE = Path(__file__).resolve().parent
_CORNSTOVER_DIR = _HERE.parent
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ') / 'ATJ'
_SHARED_MODULES_DIR = (_CBP_BIOREFINERY / 'Biorefinery grouped by feedstock choice'
                       / 'Poplar' / 'scenario_ii_implementation')
for _p in reversed((str(_CORNSTOVER_DIR), str(_CBP_BIOREFINERY), str(_ATJ_ROOT),
                    str(_HERE), str(_SHARED_MODULES_DIR))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import faulthandler  # noqa: E402
faulthandler.enable()   # print the Python stack if compiled code segfaults (2026-10-23)

import matplotlib  # noqa: E402
matplotlib.use('Agg')   # the copied Visualization_SAF calls plt.show(); keep it non-blocking
import biosteam as bst  # noqa: E402
import pandas as pd  # noqa: E402

# Must run before any build creates or uses a Dortmund activity model.
from dortmund_gamma_guard_2026_10_23 import apply_dortmund_gamma_guard, fallback_count  # noqa: E402
apply_dortmund_gamma_guard()

from ua_rules_2026_10_21 import (  # noqa: E402
    ELECTRICITY_BOUNDS_2019, ELECTRICITY_BOUNDS_2024, apply_ua_rules,
    add_r337_reaction_parameters, add_process_parameters, add_operating_hours,
    add_boiler_efficiency, add_agitator_power, add_etj_reaction_parameters,
    dump_parameters,
    add_etj_equipment_cost_multipliers,
)

CONFIGS = ('2019_ethanol', '2024_ethanol', '2024_ethanol_kubis_wwt', 'saf_A', 'saf_B', 'saf_B_kubis_wwt')
BASELINE_TOLERANCE = 0.01
# 2026-11-05: ranges changed (ua_rules_2026_10_21.py docstring); new output folder so
# the earlier runs in Output/UA_2026-10-21 are not overwritten.
# 2026-11-09: beer stripper fix and turbine exhaust heat recovery (all four builds);
# baselines change, so a new output folder keeps the UA_2026-11-05 results.
# CHANGED 2026-12-22 (Kay Glass): this was hard-coded to 'UA_2026-11-09', so every run
# after that date overwrote the 2026-11-09 records in place -- parameter lists, baseline
# reports and sample output -- which is the opposite of the convention the three dated
# folders above exist to keep. It is now stamped with the run date, so each day's run
# lands in its own folder; pass --out-dir to write into a named folder instead (use it
# to add a config to a run already in progress, or to reproduce an older layout).
OUTPUT_DIR_NAME = 'UA_' + _dt.date.today().isoformat()


# ----------------------------------------------------------------------------
# Builds
# ----------------------------------------------------------------------------
def _require_exhaust_heat_recovery(config, FE, tea):
    """All four builds (each has the gas turbine) recover turbine exhaust heat as steam for the beer
    stripper reboiler (2026-11-09, turbine_exhaust_heat_recovery_2026_11_09.py);
    refuse to sample a build in which it is missing."""
    from turbine_exhaust_heat_recovery_2026_11_09 import turbine_exhaust_heat_recovery_applied
    if not turbine_exhaust_heat_recovery_applied(FE, tea):
        raise RuntimeError(f'{config}: the driver did not apply the turbine exhaust heat '
                           'recovery (turbine_exhaust_heat_recovery_2026_11_09.py); refusing to sample')


def _require_stripper_energy_balance(config, FE, tea):
    """All four builds feed the beer stripper at stage 1 with the energy-balance
    reboiler duty (2026-11-09, beer_stripper_energy_balance_2026_11_09.py)."""
    from beer_stripper_energy_balance_2026_11_09 import beer_stripper_energy_balance_applied
    if not beer_stripper_energy_balance_applied(FE, tea):
        raise RuntimeError(f'{config}: the driver did not apply the beer stripper fix '
                           '(beer_stripper_energy_balance_2026_11_09.py); refusing to sample')


def _build(config):
    """Build one configuration exactly as its driver does; return a dict with
    FE, tea, product, pellet units/stream, electricity bounds, metric info."""
    from parameters import (ETHANOL_DENSITY_KGL, LITER_PER_GALLON, SAF_DENSITY_KGGAL,
                            RN_PRICE_LB, RN_PRICE_UB, RD_PRICE_LB, RD_PRICE_UB,
                            H2_IN_PRICE_LB, H2_IN_PRICE_UB,
                            CEPCI as CEPCI_2024, ELECTRICITY_PRICE as ELECTRICITY_2024)
    from cbp_etj_biorefinery_cornstover_kubis import KUBIS_ELECTRICITY_PRICE_2019_USD_PER_KWH
    from scenario_ii_integration_driver_cornstover import KUBIS_CEPCI_2019
    if config in ('2019_ethanol', '2024_ethanol', '2024_ethanol_kubis_wwt'):
        if config == '2019_ethanol':
            from ethanol_only_mesp_cornstover_kubis_wwt_fork import (
                solve_ethanol_only_mesp_with_kubis_wwt_fork as solve)
            bounds = ELECTRICITY_BOUNDS_2019
            basis = (KUBIS_CEPCI_2019, KUBIS_ELECTRICITY_PRICE_2019_USD_PER_KWH)
        else:
            from ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost import (
                solve_ethanol_only_mesp_with_kubis_wwt_fork_2024cost as solve)
            bounds = ELECTRICITY_BOUNDS_2024
            basis = (CEPCI_2024, ELECTRICITY_2024)
        if config == '2019_ethanol':
            r = solve()                 # Kubis validation: anaerobic-only splice (its default)
        else:                           # ADDED 2026-12-14: WWT variant chosen explicitly
            r = solve(apply_wwt_splice=(config == '2024_ethanol_kubis_wwt'))
        pr = r['pellet_result']
        FE = pr['F']
        _require_stripper_energy_balance(config, FE, pr['tea'])
        _require_exhaust_heat_recovery(config, FE, pr['tea'])
        return dict(FE=FE, tea=pr['tea'], product=FE.stream.ethanol_product,
                    pellet_units=pr['pellet_units'],
                    pellet_stream=pr['pellet_streams']['pellet_bagged'],
                    bounds=bounds, saf=False, restated=(),
                    saf_ranges=None, density=LITER_PER_GALLON * ETHANOL_DENSITY_KGL,
                    metric='Ethanol MESP', reported=r['ethanol_MESP_gal_after_full_scenario_ii'],
                    basis=basis)
    if config == 'saf_A':
        from saf_config_a_2024_solids_bt_full_wwt import solve_saf_mssp_config_a_2024 as solve
        r = solve()
        plant = r['plant']
        pellet_units = pellet_stream = None
    elif config in ('saf_B', 'saf_B_kubis_wwt'):
        from saf_config_b_2024_kubis_wwt_pellet import solve_saf_mssp_config_b_2024 as solve
        r = solve(apply_wwt_splice=(config == 'saf_B_kubis_wwt'))   # ADDED 2026-12-14
        plant = r['pellet_result']
        pellet_units = plant['pellet_units']
        pellet_stream = plant['pellet_streams']['pellet_bagged']
    else:
        raise ValueError(f'unknown config {config!r}; choose from {CONFIGS}')
    FE = plant['F']
    _require_stripper_energy_balance(config, FE, plant['tea'])
    _require_exhaust_heat_recovery(config, FE, plant['tea'])
    # Both SAF drivers apply the ETJ H2 make-up fix after Tier B (2026-10-23); without it
    # every sample's simulate() depends on the previous sample's H2 recycle.
    from etj_h2_makeup_fix_2026_10_23 import etj_h2_makeup_fix_applied
    if not etj_h2_makeup_fix_applied(FE):
        raise RuntimeError(f'{config}: the driver did not apply the ETJ H2 make-up fix '
                           '(etj_h2_makeup_fix_2026_10_23.py); refusing to sample')
    # Both SAF drivers cost T102 with Amos (1998) compressed-gas storage (2026-10-30).
    from etj_h2_tank_amos_cost_2026_10_30 import etj_h2_tank_amos_cost_applied
    if not etj_h2_tank_amos_cost_applied(FE):
        raise RuntimeError(f'{config}: the driver did not re-cost the ETJ H2 storage tank on '
                           'the Amos 1998 basis (etj_h2_tank_amos_cost_2026_10_30.py); '
                           'refusing to sample')
    # Both SAF drivers price the ETJ catalyst replacement streams (2026-11-05); the UA
    # catalyst-price parameters move the reactor price and the stream price together, so
    # the streams' own auto price parameters are removed (restated below).
    from etj_catalyst_replacement_price_2026_11_05 import (
        REPLACEMENT_STREAMS, etj_catalyst_replacement_price_applied)
    if not etj_catalyst_replacement_price_applied(FE):
        raise RuntimeError(f'{config}: the driver did not price the ETJ catalyst replacement '
                           'streams (etj_catalyst_replacement_price_2026_11_05.py); refusing to sample')
    replacement = tuple(getattr(FE.stream, sid) for _rid, sid in REPLACEMENT_STREAMS)
    feeds = set(plant['tea'].system.feeds)
    if not all(s in feeds for s in replacement):
        raise RuntimeError(f'{config}: a catalyst replacement stream is not a TEA system feed, '
                           'so its price would not be counted')
    # No denaturant in the SAF systems (Kay 2026-11-17; both SAF drivers set
    # M701.denaturant_fraction = 0 after the build).
    if FE.stream.denaturant.F_mass > 1e-6:
        raise RuntimeError(f'{config}: the SAF build still buys denaturant '
                           f'({FE.stream.denaturant.F_mass:.3f} kg/hr); refusing to sample')
    # The ethanol-to-SAF split is held fixed (Kay 2026-10-21). At the configs'
    # split of 1.0 the ethanol_product stream carries no flow, so its price is
    # inert; its auto parameter is removed rather than varied.
    if FE.stream.ethanol_product.F_mass > 1e-6:
        raise RuntimeError('ethanol_product carries flow in this SAF build; the ethanol '
                           'co-product price would need its sourced range (parameters.py)')
    saf_ranges = {FE.stream.RN: (RN_PRICE_LB, RN_PRICE_UB),
                  FE.stream.RD: (RD_PRICE_LB, RD_PRICE_UB),
                  FE.stream.Hydrogen_In: (H2_IN_PRICE_LB, H2_IN_PRICE_UB)}
    return dict(FE=FE, tea=plant['tea'], product=FE.stream.SAF,
                pellet_units=pellet_units, pellet_stream=pellet_stream,
                bounds=ELECTRICITY_BOUNDS_2024, saf=True,
                restated=(FE.stream.ethanol_product, *replacement), saf_ranges=saf_ranges,
                density=SAF_DENSITY_KGGAL, metric='Minimum SAF selling price', reported=r['MSSP_gal'],
                basis=(CEPCI_2024, ELECTRICITY_2024))


def build_model(config):
    b = _build(config)
    FE, tea, product = b['FE'], b['tea'], b['product']
    cepci, elec = b['basis']
    if abs(bst.settings.CEPCI - cepci) > 1e-9 or abs(bst.settings.electricity_price - elec) > 1e-12:
        raise RuntimeError(f'{config}: build basis CEPCI {bst.settings.CEPCI} / electricity '
                           f'{bst.settings.electricity_price} differs from the expected {cepci} / {elec}')
    print("\n" + "=" * 70)
    print(f"UA parameters -- {config}")
    print("=" * 70)
    model = bst.Model(tea.system)
    reg = apply_ua_rules(model, FE=FE, tea=tea, feedstock=FE.stream.corn_stover,
                         priced_product=product, electricity_bounds=b['bounds'],
                         pellet_units=b['pellet_units'], pellet_stream=b['pellet_stream'],
                         restated_streams=b['restated'], saf_price_ranges=b['saf_ranges'])
    add_r337_reaction_parameters(model, reg, FE.R337)
    add_process_parameters(model, reg, FE)   # ADDED 2026-11-17: CSL loading, solids loading
                                             # (urea loading REMOVED 2026-12-18)
    add_operating_hours(model, reg, tea)     # ADDED 2026-11-17: Uniform(7,008, 8,410) hr/yr
    add_boiler_efficiency(model, reg, FE)    # ADDED 2026-12-07: Uniform(0.80, 0.97), baseline 0.90
    add_agitator_power(model, reg, FE)       # ADDED 2026-12-08: Uniform(22.371, 62.81) kW/agitator, baseline 62.81
    if b['saf']:
        add_etj_reaction_parameters(model, reg, FE)
        add_etj_equipment_cost_multipliers(model, reg, FE, tea)

    density = b['density']

    # Metric order matters: the price solve sets product.price, which IRR uses.
    # Names/units match the columns the existing Visualization functions read:
    # ('-', 'Ethanol MESP [USD/gal]'), ('-', 'Minimum SAF selling price [USD/Gal]'),
    # ('-', 'Internal rate of return [%]'), ('-', 'Payback period [yr]').
    @model.metric(name=b['metric'], units='USD/Gal' if b['saf'] else 'USD/gal')
    def get_price():
        price_kg = tea.solve_price(product)
        product.price = price_kg
        return price_kg * density

    @model.metric(name='Internal rate of return', units='%')
    def get_IRR():
        # Stored as a 0-1 fraction despite the '%' label: the existing
        # Visualization functions read this column name and format it with
        # PercentFormatter(1), which expects a fraction.
        return tea.solve_IRR()

    @model.metric(name='Payback period', units='yr')
    def get_payback_period():
        margin = tea.sales - tea.AOC
        return tea.TCI / margin if margin > 0 else float('nan')

    return model, reg, b


def _check_baseline(model, b):
    """Re-simulate at the baseline with every parameter registered; compare."""
    b['tea'].system.simulate()
    value = model.metrics[0]()
    ref = b['reported']
    rel = abs(value - ref) / abs(ref)
    print(f"  [UA] baseline re-simulation: {b['metric']} {value:.4f} USD/gal vs build "
          f"{ref:.4f} ({rel * 100:.3f}%)")
    if rel > BASELINE_TOLERANCE:
        raise RuntimeError(f"baseline {b['metric']} moved {rel * 100:.2f}% after registering "
                           "the parameters and re-simulating; investigate before sampling")
    return value


# ----------------------------------------------------------------------------
# Run
# ----------------------------------------------------------------------------
def _restore_baseline(model, b):
    for p in model.parameters:
        p.setter(p.baseline)
    system = b['tea'].system
    try:
        system.simulate()
    except Exception as e:
        # Re-simulating from the last sample's recycle state can fail where a
        # fresh start does not. Seen in the 2026-10-23 saf_A trial (R203
        # 'conversion of Hydrogen is over 100%'), caused by the h2_flow
        # specification (ATJ/atj_saf/atj_bst/etj_no_facilities.py:147-151) running
        # outside the H2 loop after Tier B; that cause is now removed by
        # etj_h2_makeup_fix_2026_10_23. The retry stays as a general safeguard.
        # Same recovery BioSTEAM's Model applies to a failed sample
        # (evaluation/_model.py:416-420: _reset_system at 882-884, then the
        # setters and the simulation again).
        print(f"  [UA] baseline re-simulation from the last sample's state failed "
              f"({type(e).__name__}: {e}); emptying recycles and retrying once")
        system.empty_recycles()
        system.reset_cache()
        for p in model.parameters:
            p.setter(p.baseline)
        system.simulate()
    value = model.metrics[0]()
    ref = b.get('baseline_value')
    diff = f" ({(value - ref) / abs(ref) * 100:+.3f}% vs the pre-sampling baseline {ref:.4f})" if ref else ""
    print(f"  [UA] parameters restored to baseline; {b['metric']} = {value:.4f} USD/gal{diff}")


def run(config, N, params_only=False, notify=100, out_dir=None):
    out = _CBP_BIOREFINERY / 'Output' / (out_dir or OUTPUT_DIR_NAME) / config
    existed = out.is_dir() and any(out.iterdir())
    out.mkdir(parents=True, exist_ok=True)
    print(f'  [output] {out}')
    if existed:
        print('  [output] WARNING: that folder already has files in it; this run will '
              'overwrite any with the same names.')
    model, reg, b = build_model(config)
    gammas = sorted({u.thermo.Gamma.__name__ for u in b['tea'].system.units})
    print(f"  [gamma guard] activity models used by the system's units: {gammas}")
    unguarded = set(gammas) - {'DortmundActivityCoefficients', 'IdealActivityCoefficients'}
    if unguarded:
        raise RuntimeError(f'units use activity models the gamma guard does not cover: '
                           f'{sorted(unguarded)}')
    dump_parameters(model, reg, out / f'ua_parameters_{config}.csv')
    b['baseline_value'] = _check_baseline(model, b)
    n_fallback_baseline = fallback_count()
    print(f"  [gamma guard] gamma = 1 fallbacks during build + baseline: {n_fallback_baseline}")
    try:
        b['tea'].save_report(str(out / f'baseline_report_{config}.xlsx'))
    except Exception as e:
        print(f"  WARNING: tea.save_report() failed ({e!r}); the UA is unaffected.")
    if params_only:
        return {'model': model, 'build': b,
                'gamma_fallbacks': {'build_and_baseline': n_fallback_baseline}}

    print(f"Sampling N={N} (Latin hypercube, no fixed seed) ...")
    samples = model.sample(N=N, rule='L')
    model.load_samples(samples)

    # Same BioSTEAM 2.44.3 ConvergenceModel.load_responses workaround as the
    # existing UA scripts (gsa_saf_hafi.py, ethanol_only_uncertainty_*).
    from biosteam.evaluation._prediction import ConvergenceModel as _CM
    _orig = _CM.load_responses

    def _stub(self):
        self.responses = set()
        self.data = {'samples': [], 'actual': {}, 'predicted': {}}
    _CM.load_responses = _stub
    try:
        model.evaluate(notify=notify)
    except BaseException:
        _CM.load_responses = _orig
        try:
            _restore_baseline(model, b)
        except Exception as e:
            print(f"  WARNING: restoring the baseline also failed ({e!r})")
        raise
    _CM.load_responses = _orig
    n_fallback_sampling = fallback_count() - n_fallback_baseline

    table = model.table
    price_col = [c for c in table.columns if c[1].startswith(b['metric'])][0]
    n_ok = int(table[price_col].notna().sum())
    print(f"  {n_ok}/{N} samples evaluated successfully")
    print(f"  [gamma guard] gamma = 1 fallbacks during sampling: {n_fallback_sampling} "
          "(activity-coefficient calls, not samples)")

    # Cleanup only: the outputs below are computed from model.table (Spearman,
    # Visualization), not from the system, so a failed restore must not discard
    # the evaluated samples.
    try:
        _restore_baseline(model, b)
    except Exception as e:
        print(f"  WARNING: restoring the baseline failed ({e!r}); the in-memory "
              "system may not be at baseline. The outputs below use only the "
              "sample table and are unaffected.")

    rho, p = model.spearman_r(filter='omit nan')
    with pd.ExcelWriter(str(out / f'ua_spearman_p_values_{config}.xlsx')) as w:
        p.to_excel(w, sheet_name='Spearman p-value')
    col = rho.columns[0]
    top = rho[col].abs().sort_values(ascending=False).index[:15]
    print(f"\nTop drivers of {b['metric']} (Spearman rho):")
    for k in top:
        print(f"  {k[0]} | {k[1]:<45} rho = {rho.loc[k, col]:+.3f}")

    # The project's existing visualization (verbatim copies): writes the
    # Uncertainty_/Description_/Spearman_RHO_ workbooks, KDE plots and tornados.
    from ua_visualization_2026_10_21 import Visualization, Visualization_SAF
    (Visualization_SAF if b['saf'] else Visualization)(model, name=config, output_dir=str(out))
    return {'model': model, 'build': b, 'table': table, 'spearman_rho': rho, 'spearman_p': p,
            'gamma_fallbacks': {'build_and_baseline': n_fallback_baseline,
                                'sampling': n_fallback_sampling}}


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--config', required=True, choices=CONFIGS)
    ap.add_argument('--n', type=int, default=5000, help='number of LHS samples (default 5000)')
    ap.add_argument('--params-only', action='store_true',
                    help='build, register and list parameters, check the baseline, no sampling')
    ap.add_argument('--notify', type=int, default=100)
    ap.add_argument('--out-dir', default=None,
                    help="output folder name under CBP_Biorefinery/Output/ "
                         f"(default: today's date, {OUTPUT_DIR_NAME})")
    a = ap.parse_args()
    run(a.config, a.n, params_only=a.params_only, notify=a.notify, out_dir=a.out_dir)
