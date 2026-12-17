#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
saf_config_b_2024_kubis_wwt_pellet.py
=====================================

Baseline SAF (minimum SAF selling price, MSSP) for CONFIGURATION B of the staged
Kubis & Lynd (2023) comparison study, on a 2024$ basis. Written 2026-10-06.

CONFIGURATION B = the Kubis setup, taken to SAF:
  * Kubis anaerobic-only wastewater-treatment splice (apply_kubis_anaerobic_only_wwt_splice)
    -- CHANGED 2026-12-14 (Kay Glass): now OFF by default (apply_wwt_splice=False), so
    this SAF build keeps the full NREL WWT train, aerobic digestion included, since it
    is not a direct Kubis comparison. Pass apply_wwt_splice=True to restore the splice.
  * pellet scenario (apply_pellet_scenario): lignin cake pelletised and sold, solids boiler
    replaced by the Kubis gas-fired boiler-turbogenerator
  * Tier A and Tier B live splices (same as the ethanol 2024 script)
  * build_etj=True, so SAF (not ethanol) is the priced product; MSSP is solved with
    tea.solve_price(FE.stream.SAF), exactly as in kubis_saf_biorefinery.py.

BASIS: the same 2024 inputs as ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost.py
(CEPCI 800, electricity $0.0813/kWh, stover $0.061732/kg wet = BTR $70/dry short ton (2022$ scenario price,
used as is, no PPI update) x the 0.80 wet-basis factor, NG $0.1099/kg, pellet price = 2024 EIA export/utility-grade annual
mean $0.21541/kg, and the cost_year='2024' reagent/urea/labor path inside
cbp_etj_biorefinery_cornstover_kubis.py). The constants block below is copied from that
script (comment pointers like "docstring item 5" refer to ITS docstring); if you change a
number there, change it here too (the baseline record stores every stream price, so a
mismatch shows up in the comparison). Differences from the ethanol script: build_etj=True,
the SAF price is solved, and the 2024 labor cost is now also asserted after every step (see
next paragraph).

NOT 2024-REBASED (inherited from the build, same as the ethanol 2024 script): global utility
prices (process/RO water, cooling-tower chemicals, boiler chemicals, boiler lime) and the
template streams not listed in T1's 2024 branch stay at template/BioSTEAM defaults. The stover
price ($0.061732/kg wet) is lower than the build's own template value ($0.07275/kg) and than
Kubis's 2019 value ($0.0717561/kg = $81.37/dry short ton x 0.80), because it is the BTR
$70/dry short ton scenario price x 0.80 with no escalation to 2024 (see the ethanol 2024
script's docstring item 5).

RUN A AND B IN SEPARATE PYTHON PROCESSES (the build refuses a second cost_year, and BioSTEAM
price/agent/flowsheet state is global). tea.save_report() writes flowsheet.png into the
current directory if graphviz is installed; run from the output folder or move it.

LABOR (fixed 2026-10-06): the Kubis WWT splice rebuilds the TEA with a factory that always
uses Kubis's 2019$ labor ($3,049,886/yr), silently undoing the 2024 labor override
($4,648,440/yr) that the build applies. kubis_anaerobic_only_wwt_splice.py now carries
labor_cost over to the rebuilt TEA, and this script stops with RuntimeError if the TEA's
labor, or the CEPCI / electricity settings, are not the 2024 values after the build, after the
splice, and again before the price solve. The ethanol 2024 script (T2) used the same splice and
was affected by the same bug before that fix. The fixed splice file must be the one that is
imported: B prints its path at run time ("splice module in use").

KNOWN BASIS ISSUE, NOT CHANGED HERE: the splice replaces the wastewater unit's capital cost
with Kubis's itemized anaerobic-only total ($35.13M, which mixes 2019$ and 2014$ sub-totals)
but keeps BioSTEAM's cost-index anchor CE=551 for it, so at CEPCI 800 BioSTEAM escalates the whole amount by
800/551 (about $51.0M) rather than escalating the 2019$ part by 800/607.5 and the 2014$ part
by 800/550.8 (about $47.3M), i.e. roughly 8% high (the splice prints a NOTE about the mixed
years, not about this anchor). Configuration A uses BioSTEAM's own wastewater cost ($50.28M at CE=551) and is not
affected the same way. Treat this as an open decision when comparing A and B.

SAF is NOT the ethanol script's product, so MESP-specific diagnostics (mesp_contribution_report,
brine report) are not run here. The shared recorder (baseline_record.py) writes every unit,
stream, price and TEA parameter instead.

FAIL-LOUD BEHAVIOUR: if the WWT splice, Tier A (re-simulation or Task 4 turbine) or Tier B
does not apply cleanly (Tier B: applied, re-simulated, stillage loop closed, stripper boilup
bracketed), if the ETJ units are not all in the TEA's system or SAF flow is zero after the
splices, or if re-simulation is switched off, the script raises RuntimeError instead of
reporting an MSSP that belongs to some other configuration. (The 2024 basis check above
always raises, even with --lenient.) Pass --lenient (or strict=False) to continue anyway
for debugging; the output is then NOT configuration B's.

NO RANDOM SEED is set anywhere in this script (it is a deterministic baseline; nothing is
sampled).

NOT RUN: written without access to the project's BioSTEAM flowsheet. Tier A/B were validated
against the ethanol-only build; kubis_saf_biorefinery.py (2019 basis, no WWT splice) applies
them with build_etj=True, but the WWT splice together with ETJ and Tier A/B has not been run
before. Check Tier B's printed y_top/x_bot and the recorder's "Warnings" sheet before
trusting the MSSP.

Run::

    python saf_config_b_2024_kubis_wwt_pellet.py            # add --two-feed or --lenient if wanted
"""

from __future__ import annotations

import sys
from pathlib import Path

# FORK PATCH (not in original migration scope): biorefineries.tea.voc_table's
# `unit` kwarg was renamed to `functional_unit` in SOME biorefineries
# versions (2.35.1, unpinned) but not others -- CBP_Modified_Biorefinery.py
# is a SHARED, un-forked file, so patched here instead of edited in place,
# to avoid touching the pinned py39 investigation's path.
# Preserved VERBATIM from ethanol_only_mesp_cornstover_kubis_wwt_fork.py --
# detects the real parameter name at import time via inspect.signature()
# instead of assuming, so the same script is safe to run from EITHER
# conda environment without editing.
import inspect as _inspect  # noqa: E402
import biorefineries.tea as _tea  # noqa: E402
from corrected_cooling_tower import apply_corrected_cooling_tower  # noqa: E402
_orig_voc_table = _tea.voc_table
_voc_table_uses_functional_unit = (
    'functional_unit' in _inspect.signature(_orig_voc_table).parameters
)
def _voc_table_compat(*args, **kwargs):
    if _voc_table_uses_functional_unit and 'unit' in kwargs:
        kwargs['functional_unit'] = kwargs.pop('unit')
    result = _orig_voc_table(*args, **kwargs)
    print("  [DIAGNOSTIC] voc_table returned columns:", list(result.columns))
    if 'Cost [MM$/yr]' in result.columns:
        result = result.rename(columns={'Cost [MM$/yr]': 'flowsheet_sys\n[MM$ / yr]'})
    return result
_voc_table_compat_v1 = _voc_table_compat

def _voc_table_compat(*args, **kwargs):
    result = _voc_table_compat_v1(*args, **kwargs)
    if 'flowsheet_sys\n[MM$ / yr]' in result.columns and 'flowsheet_sys [MM$/yr]' not in result.columns:
        result['flowsheet_sys [MM$/yr]'] = result['flowsheet_sys\n[MM$ / yr]']
    return result

_tea.voc_table = _voc_table_compat

# FORK PATCH #3/#4: see ethanol_only_mesp_cornstover_full_scenario_ii.py's
# own copy of this patch block for the full explanation (out-of-bounds
# `start` index / empty-list `d` padding bug in CBP_Modified_Biorefinery.py's
# call into teA._fill_depreciation_array). Preserved VERBATIM.
_orig_fill_depreciation_array = _tea.CellulosicEthanolTEA._fill_depreciation_array
def _fill_depreciation_array_compat(self, D, start, years, TDC):
    if start >= len(D):
        print(f"  [DIAGNOSTIC] _fill_depreciation_array got out-of-bounds "
              f"start={start} for len(D)={len(D)}; using self._start="
              f"{self._start} instead.")
        start = self._start
    needed = start + years
    if len(D) < needed:
        pad = needed - len(D)
        print(f"  [DIAGNOSTIC] _fill_depreciation_array: D has length "
              f"{len(D)}, padding {pad} zeros in place to reach {needed} "
              f"(start={start} + years={years}) before delegating.")
        if isinstance(D, list):
            D.extend([0.0] * pad)
        else:
            raise TypeError(
                f"D is length {len(D)} (need {needed}) and is not a plain "
                f"list -- refusing to guess how to pad type {type(D)!r}"
            )
    return _orig_fill_depreciation_array(self, D, start, years, TDC)
_tea.CellulosicEthanolTEA._fill_depreciation_array = _fill_depreciation_array_compat


def _find_ancestor_with_file(start: Path, sentinel: str) -> Path:
    current = start.resolve()
    for _ in range(10):
        if (current / sentinel).exists():
            return current
        if current.parent == current:
            break
        current = current.parent
    raise FileNotFoundError(
        f"Could not find a directory containing '{sentinel}' "
        f"while walking up from {start}."
    )


# Preserved VERBATIM from the 2019$ original -- this script lives in the
# same directory (Cornstover/Pellet), so every path resolves identically.
_HERE = Path(__file__).resolve().parent
_CORNSTOVER_DIR = _HERE.parent
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ') / 'ATJ'
_SHARED_MODULES_DIR = _CBP_BIOREFINERY / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation'

for _p in reversed((str(_CORNSTOVER_DIR), str(_CBP_BIOREFINERY), str(_ATJ_ROOT),
                    str(_HERE), str(_SHARED_MODULES_DIR))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import biosteam as bst  # noqa: E402

from cbp_etj_biorefinery_cornstover_kubis import (  # noqa: E402
    build_integrated_biorefinery,
    LABOR_COST_2024_USD_PER_YR,
)
from kubis_anaerobic_only_wwt_splice import (  # noqa: E402
    apply_kubis_anaerobic_only_wwt_splice,
)
from pellet_scenario_poplar import apply_pellet_scenario  # noqa: E402

from scenario_ii_integration_driver_cornstover import apply_tier_a_live_splices  # noqa: E402
from tier_b_live_splice_cornstover import apply_tier_b_live_splice  # noqa: E402
from etj_h2_makeup_fix_2026_10_23 import apply_etj_h2_makeup_fix  # noqa: E402
from etj_h2_tank_amos_cost_2026_10_30 import apply_etj_h2_tank_amos_cost  # noqa: E402
from etj_catalyst_replacement_price_2026_11_05 import apply_etj_catalyst_replacement_price  # noqa: E402
from beer_stripper_energy_balance_2026_11_09 import apply_beer_stripper_feed_stage_and_energy_balance  # noqa: E402
from turbine_exhaust_heat_recovery_2026_11_09 import apply_turbine_exhaust_heat_recovery  # noqa: E402
from parameters import SAF_DENSITY_KGGAL  # noqa: E402

# 2024$-basis cost-year constants. cepci and electricity_price are read
# directly from Cornstover/parameters.py -- the same file already used as
# the authoritative 2024$ source elsewhere in this codebase (e.g. the UA
# script's baseline overrides). natural_gas_price likewise.
from parameters import (  # noqa: E402
    CEPCI as _CEPCI_2024,
    ELECTRICITY_PRICE as _ELECTRICITY_PRICE_2024,
    NATURAL_GAS_PRICE as _NATURAL_GAS_PRICE_2024,
    CORNSTOVER_PRICE_BTR_DRY_TON as _CORNSTOVER_BTR_DRY_TON,
    CORNSTOVER_BTR_TONS_PER_KG as _CORNSTOVER_TONS_PER_KG,
)

# Derived (not hardcoded); NO PPI update (decided 2026-10-07, Kay) -- see item 5 of the docstring of
# ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost.py for the full
# derivation and why this methodology (rather than re-inflating Kubis's
# own 2019$ figure) was chosen. Dry-mass fraction 0.80 (20% moisture) is
# the same constant scenario_ii_integration_driver_cornstover.py already
# hardcodes for KUBIS_CORNSTOVER_PRICE_USD_PER_KG.
_CORNSTOVER_DRY_MASS_FRACTION = 0.80
CORNSTOVER_PRICE_2024_USD_PER_KG = (
    _CORNSTOVER_BTR_DRY_TON
    / _CORNSTOVER_TONS_PER_KG
    * _CORNSTOVER_DRY_MASS_FRACTION
)  # USD/kg, wet-basis -- evaluates to ~$0.061732/kg at the
   # constants' current values (see item 5 of the ethanol 2024 script's docstring).

# EIA Monthly Densified Biomass Fuel Report, 2024 (https://www.eia.gov/
# biofuels/biomass/?year=2024&month=10#table_data): Export sales, "primarily
# utility-grade pellets", $/short ton, Jan..Dec 2024 -- the closer match in KIND
# to Kubis's bulk fuel-pellet co-product than the Domestic figure ($236.05/short
# ton, a retail+wholesale/all-grades blend). See item 6 of the ethanol 2024 script's docstring.
# CHANGED 2026-10-06: the baseline is now the 12-month 2024 MEAN, not the
# October value ($204.22, the highest month), so it is on the same
# annual-average footing as electricity (2024 annual avg) and natural gas
# (2024 annual avg), and matches the mean the (ethanol) UA script's monthly-histogram
# multipliers were derived against.
_PELLET_2024_EIA_EXPORT_MONTHLY_USD_PER_SHORT_TON = (
    198.29, 196.77, 201.45, 193.58, 187.71, 193.92,
    184.03, 187.41, 198.67, 204.22, 202.24, 196.75,
)
_SHORT_TON_TO_KG = 907.185
PELLET_PRICE_2024_USD_PER_KG = (
    sum(_PELLET_2024_EIA_EXPORT_MONTHLY_USD_PER_SHORT_TON)
    / len(_PELLET_2024_EIA_EXPORT_MONTHLY_USD_PER_SHORT_TON)
    / _SHORT_TON_TO_KG
)  # USD/kg, 2024$ -- 195.42 $/short ton mean -> evaluates to ~$0.21541/kg.


_KUBIS_REFERENCE_CONDENSER_DUTY_KJ_PER_HR = 84.9e6
_KUBIS_TARGET_Y_TOP_MASS = 0.925
_KUBIS_TARGET_X_BOT_MASS = 0.0005


def _require(ok, message, strict=True):
    """Fail loudly when a step that DEFINES this configuration did not work.

    A silent fallback here would produce an MSSP that belongs to a different
    configuration than the one the output file claims. strict=True (default) raises
    RuntimeError; strict=False prints the same banner and carries on (use only for
    debugging -- the numbers are then NOT this configuration's).
    """
    if ok:
        return
    print("\n" + "!" * 70)
    print("CONFIGURATION CHECK FAILED: " + message)
    print("!" * 70)
    if strict:
        raise RuntimeError(message)


def _check_tier_a(tier_a_report, strict):
    _require(
        tier_a_report.get('resimulate_ok') is not False,
        "Tier A re-simulation failed: " + repr(tier_a_report.get('resimulate_error')),
        strict,
    )
    _t4 = tier_a_report.get('task4_biogas_split_turbine') or {}
    _require(
        not _t4.get('skipped'),
        "Tier A Task 4 (biogas split + gas turbine) was skipped: " + repr(_t4.get('reason')),
        strict,
    )


def _check_tier_b(tier_b_result, use_two_feed_column, report, strict):
    _require(
        bool(tier_b_result.get('applied')),
        "Tier B live splice did NOT apply: "
        + repr(report.get('tier_b_live_splice_abort_reason')),
        strict,
    )
    _require(
        tier_b_result.get('resimulate_ok', True) is not False,
        "Tier B live splice applied but its re-simulation failed: "
        + repr(tier_b_result.get('resimulate_error')),
        strict,
    )
    _tb = report.get('tier_b_live_splice') or {}
    _require(
        _tb.get('stillage_loop_ok') is not False,
        "Tier B: the stillage loop check reported the loop is not closed "
        "(report['tier_b_live_splice']['stillage_loop_ok'] is False)",
        strict,
    )
    _require(
        not getattr(tier_b_result.get('stripper'), 'boilup_bracket_failed', False),
        "Tier B: the beer stripper's boilup did not bracket its x_bot target and fell "
        "back to a bound (stripper.boilup_bracket_failed)",
        strict,
    )
    if use_two_feed_column:
        _require(
            bool(tier_b_result.get('composition_converged')),
            "two-feed rectification column did not reach its composition targets",
            strict,
        )


def _check_basis(tea, where):
    """Hard stop (never skipped by strict=False): the 2024 basis must actually be what
    the TEA is using. CEPCI and electricity are global BioSTEAM settings that other
    code can reset; labor_cost lives on the TEA object, and rebuilding the TEA (as the
    Kubis WWT splice does) resets it unless it is carried over."""
    problems = []
    if abs(bst.settings.CEPCI - _CEPCI_2024) > 1e-9:
        problems.append(f"bst.settings.CEPCI = {bst.settings.CEPCI} (expected {_CEPCI_2024})")
    if abs(bst.settings.electricity_price - _ELECTRICITY_PRICE_2024) > 1e-12:
        problems.append(f"bst.settings.electricity_price = {bst.settings.electricity_price} "
                        f"(expected {_ELECTRICITY_PRICE_2024})")
    if abs(tea.labor_cost - LABOR_COST_2024_USD_PER_YR) > 0.5:
        problems.append(f"tea.labor_cost = {tea.labor_cost:,.2f} "
                        f"(expected {LABOR_COST_2024_USD_PER_YR:,.2f})")
    if problems:
        raise RuntimeError(f"2024 basis check failed {where}: " + "; ".join(problems))


def _check_etj_intact(plant, SAF_stream, saf_kg_hr_before, strict):
    """SAF is the priced product, so the ETJ section must still be in the system the TEA
    prices and must still make SAF after every splice (the WWT splice and Tier A/B were
    only ever validated on ethanol-only builds)."""
    tea = plant['tea']
    etj_sys = plant.get('etj_sys')
    _require(etj_sys is not None, "the build result has no 'etj_sys' (ETJ section)", strict)
    if etj_sys is not None:
        in_sys = {id(u) for u in tea.system.units}
        missing = [u.ID for u in etj_sys.units if id(u) not in in_sys]
        _require(not missing, "ETJ units missing from the TEA's system after the "
                 "splices: " + ", ".join(missing), strict)
    print(f"  SAF flow: {saf_kg_hr_before:,.1f} kg/hr after the build, "
          f"{SAF_stream.F_mass:,.1f} kg/hr after the splices")
    _require(SAF_stream.F_mass > 0, "SAF stream has zero flow after the splices", strict)
    if saf_kg_hr_before > 0:
        _ratio = SAF_stream.F_mass / saf_kg_hr_before
        _require(0.9 <= _ratio <= 1.1,
                 f"SAF flow changed by {100 * (_ratio - 1):+.1f}% through the splices "
                 "(expected within +/-10%; Tier B has been seen to lose ethanol)", strict)


def _solve_mssp(tea, FE):
    """solve_price on the SAF stream, then fix the stream price at the solved value
    (needed before solve_IRR). Same steps as cbp_etj_biorefinery_cornstover_kubis.py
    (build, MSSP block) and kubis_saf_biorefinery.py."""
    SAF_stream = FE.stream.SAF
    MSSP_kg = tea.solve_price(SAF_stream)
    SAF_stream.price = MSSP_kg
    return SAF_stream, MSSP_kg, MSSP_kg * SAF_DENSITY_KGGAL


def _report_and_record(plant, MSSP_gal, MSSP_before_gal, SAF_stream, title, label,
                       rec_dir_name, flags, save_to_excel, output_dir, script_path):
    """Print the baseline summary, write the shared baseline record, export the TEA
    report. Reads live objects only (no simulate / solve_price / sampling / seed)."""
    tea = plant['tea']
    FE = plant['F']
    hrs = tea.system.operating_hours

    irr = tea.solve_IRR()
    _margin = tea.sales - tea.AOC
    payback = (tea.TCI / _margin) if _margin > 0 else None
    saf_gal_per_yr = SAF_stream.F_mass / SAF_DENSITY_KGGAL * hrs
    stover = FE.stream.corn_stover

    print("\n" + "=" * 70)
    print(f"BASELINE REPORT -- {title}")
    print("=" * 70)
    print(f"  MSSP:                      ${MSSP_gal:.3f}/gal SAF")
    print(f"  MSSP before splices:       ${MSSP_before_gal:.3f}/gal SAF (NOT the answer)")
    print(f"  Internal rate of return:   {irr * 100:.2f}%")
    print("  Payback period:            "
          + (f"{payback:.2f} yr" if payback is not None else "n/a (sales <= AOC)"))
    print("=" * 70)
    print(f"  TCI:              ${tea.TCI:,.0f}")
    print(f"  AOC:              ${tea.AOC:,.0f}")
    print(f"  Sales:            ${tea.sales:,.0f}")
    print(f"  SAF:              {SAF_stream.F_mass:,.0f} kg/hr = {saf_gal_per_yr:,.0f} gal/yr "
          f"(operating hours {hrs})")
    print("=" * 70)
    print(f"  Corn stover price: ${stover.price:.5f}/kg ({stover.F_mass:,.0f} kg/hr)  "
          f"[expect ~0.06173]")
    print(f"  Electricity price: ${bst.settings.electricity_price:.5f}/kWh  [expect ~0.0813]")
    print(f"  Labor cost:        ${tea.labor_cost:,.0f}/yr  [expect 4,648,440]")
    print(f"  CEPCI:             {bst.settings.CEPCI:.1f}  [expect 800.0]")
    _ng = getattr(FE.BT, 'natural_gas_price', None)
    print(f"  Natural gas price: {_ng}  [expect ~0.1099 $/kg]")
    print(f"  BT class:          {type(FE.BT).__name__}")
    for _k, _v in flags.items():
        print(f"  flag {_k}: {_v!r}")
    print("=" * 70)

    rec_dir = Path(output_dir) if output_dir else (_CBP_BIOREFINERY / 'Output' / rec_dir_name)
    if save_to_excel:
        # Shared baseline record: baseline_record_<label>.json / .xlsx. A failure here
        # is printed with its traceback but never touches the results above or the
        # return value.
        try:
            from baseline_record import record_baseline
            record_baseline(
                label=label,
                system=tea.system,
                tea=tea,
                out_dir=rec_dir,
                flags=flags,
                kpis={
                    'MSSP_USD_per_gal': MSSP_gal,
                    'MSSP_before_splices_USD_per_gal': MSSP_before_gal,
                    'IRR': irr,
                    'payback_yr': payback,
                    'TCI_USD': tea.TCI,
                    'AOC_USD_per_yr': tea.AOC,
                    'sales_USD_per_yr': tea.sales,
                    'SAF_kg_per_hr': SAF_stream.F_mass,
                    'SAF_gal_per_yr': saf_gal_per_yr,
                },
                script=script_path,
            )
        except Exception:
            import traceback
            traceback.print_exc()
            print("  NOTE: baseline_record failed (traceback above); the results printed "
                  "above are unaffected.")
        try:
            rec_dir.mkdir(parents=True, exist_ok=True)
            xlsx_path = rec_dir / f'{label}_tea_report.xlsx'
            tea.save_report(str(xlsx_path))
            print(f"Full TEA report (Excel) saved: {xlsx_path}")
        except Exception as e:
            print(f"  NOTE: tea.save_report() Excel export failed ({e!r})")

    return {'MSSP_gal': MSSP_gal, 'irr': irr, 'payback': payback, 'tea': tea,
            'plant': plant, 'label': label, 'out_dir': rec_dir}


CONFIG_LABEL = 'saf_2024_configB_kubis_wwt_pellet'


def _axe_denaturant(FE):
    """ADDED 2026-11-17 (Kay Glass: the denaturant should not be in the SAF systems).
    Copied from ethanol_config_a_2024_solids_bt_full_wwt.py / the 2024 ethanol script
    (added there 2026-10-20). In the SAF builds the denaturant was bought and then sent
    to the ETJ section: Splitter_ETJ's split names only 'Ethanol', so every other
    chemical, the denaturant included, goes to etj_feed. The dose is set each simulate
    by the specification on M701 from M701.denaturant_fraction, so setting it to 0
    removes the purchase; the denaturant tank and pump then size to zero, and the UA
    drops the zero-flow denaturant price parameter (ua_rules: zero-flow price purge)."""
    M701 = FE.unit.M701
    if not hasattr(M701, 'denaturant_fraction'):
        raise RuntimeError("M701 has no 'denaturant_fraction'; cannot remove the denaturant")
    M701.denaturant_fraction = 0.
    print("  [denaturant] M701.denaturant_fraction set to 0 (no denaturant in the SAF system)")


def _drop_orphan_slurry_mixer(pellet_result):
    """ADDED 2026-12-04 (approved by Kay Glass): take the orphan 'slurry_mixer' out of
    the system. biosteam's create_coheat_and_power_system builds 'slurry_mixer' to feed
    the boiler's solid-fuel inlet BT.ins[0] (biosteam/facilities/systems.py:187-203).
    The pellet scenario sends the lignin cake to the pellet train and puts the empty
    stream PLT_empty_solid_fuel on BT.ins[0] instead (pellet_scenario_poplar.py:368-385),
    so slurry_mixer is left with no inlets, one outlet (s66) that goes nowhere, and no
    cost or utility. It was still listed in the system,
    so it showed up as a stand-alone unit in the diagram and the stream table.
    Removing it changes no number (SAF B MSSP identical to all printed digits,
    checked 2026-12-04). It is removed only if it still has no inlets, no outlet
    sink and no cost, and the boiler's autopopulate option is off (when on, biosteam's
    autopopulate_combustibles specification refills slurry_mixer's inlets if gas_mixer
    also has none, and otherwise switches autopopulate off, systems.py:206-215; the
    guard is deliberately cautious); otherwise nothing is changed and a message is
    printed.
    Its outlet s66 is then emptied: it still holds the lignin flow from before the
    diversion (about 47,000 kg/h, traced 2026-12-04), which the system simulation used
    to clear by running the mixer, and nothing runs it once it is out of the system.
    The system is rebuilt from the remaining units with bst.System.from_units, as the
    Tier A and Tier B splices do (tier_b_live_splice_cornstover.py:400-424), but under
    the SAME ID (Tier B appends '_tierb_resim'), so biosteam issues a RuntimeWarning
    "<System: ...> has been replaced in registry" (like the other registry warnings of
    this build). Only operating_hours is carried over (as in those splices); it is not
    simulated here because the Tier A splice re-simulates it next. Strict mode (the
    default) requires that: run_tier_a_resimulate must be True and _check_tier_a stops
    the run if the Tier A re-simulation failed."""
    FE = pellet_result['F']
    tea = pellet_result['tea']
    sys_obj = pellet_result['sys']
    sm = getattr(FE.unit, 'slurry_mixer', None)
    if sm is None or sm not in sys_obj.units:
        print("  [slurry_mixer] not in the system; nothing removed")
        return False
    # The outlet is not required to be empty here (stale content, see the docstring);
    # it is emptied below once the mixer is out of the system.
    BT = getattr(FE.unit, 'BT', None)
    if BT is None:
        print("  [slurry_mixer] no boiler 'BT' in the flowsheet; nothing removed")
        return False
    orphan = (not getattr(BT, 'autopopulate', False)
              and not sm.ins
              and all(s.sink is None for s in sm.outs)
              and not sm.heat_utilities
              and not sm.power_utility.rate
              and not sm.purchase_costs)
    if not orphan:
        print("  [slurry_mixer] still connected, costed or autopopulated; NOT removed")
        return False
    if getattr(tea.system, 'operating_hours', None) is not None:
        operating_hours = tea.system.operating_hours
    else:
        operating_hours = sys_obj.operating_hours
    new_sys = bst.System.from_units(sys_obj.ID, units=[u for u in sys_obj.units if u is not sm])
    if operating_hours is not None:
        new_sys.operating_hours = operating_hours
    pellet_result['sys'] = new_sys
    tea.system = new_sys
    new_sys._TEA = tea  # System.TEA back-reference; not set by assigning tea.system
    for s in sm.outs:
        s.empty()  # clear the stale pre-diversion content (see the docstring)
    print("  [slurry_mixer] orphan slurry_mixer removed from the system "
          "(no inlets, outlet s66 with no sink emptied, no cost)")
    return True


def _check_denaturant_axed(FE):
    """ADDED 2026-11-17; copied from the same 2024 ethanol script."""
    flow = FE.stream.denaturant.F_mass
    if flow > 1e-6:
        raise RuntimeError(f"denaturant was to be removed but still flows at {flow:.3f} kg/hr")
    print(f"  [denaturant] check: denaturant purchase = {flow:.3g} kg/hr")


def solve_saf_mssp_config_b_2024(
    pellet_price: float = PELLET_PRICE_2024_USD_PER_KG,
    run_tier_a_resimulate: bool = True,
    run_tier_b_resimulate: bool = True,
    use_two_feed_column: bool = False,
    wwt_splice_kwargs: dict = None,
    strict: bool = True,
    include_denaturant: bool = False,
    apply_wwt_splice: bool = False,   # ADDED 2026-12-14: full NREL WWT (with aerobic) by default
):
    """
    Configuration B (Kubis setup), SAF product, 2024$ basis.

    Order (identical to the ethanol 2024 script, with build_etj=True and the SAF
    price solved instead of ethanol): build -> [Kubis anaerobic-only WWT splice, only if
    apply_wwt_splice=True; off by default since 2026-12-14] ->
    pellet scenario (gas-fired boiler) -> Tier A -> Tier B -> H2 make-up fix ->
    stripper fix + turbine exhaust heat recovery (2026-11-09) -> T102 re-cost -> catalyst pricing
    -> solve MSSP.

    strict=True (default): a failed WWT splice, Tier A or Tier B raises RuntimeError
    instead of continuing with a different configuration under this name.
    """
    print("=" * 70)
    print("SAF MSSP -- CORN STOVER, CONFIGURATION B (Kubis anaerobic-only WWT "
          "splice + pellet scenario/gas boiler + Tier A + Tier B) -- 2024$ basis")
    print(f"(CEPCI={_CEPCI_2024}, electricity=${_ELECTRICITY_PRICE_2024:.4f}/kWh, "
          f"feedstock=${CORNSTOVER_PRICE_2024_USD_PER_KG:.5f}/kg wet, "
          f"NG=${_NATURAL_GAS_PRICE_2024:.4f}/kg, pellets=${pellet_price:.5f}/kg)")
    print("=" * 70)
    _require(run_tier_a_resimulate and run_tier_b_resimulate,
             "re-simulation after the splices is disabled; the spliced units would not "
             "be in the system the TEA prices", strict)

    baseline_result = build_integrated_biorefinery(
        cost_year='2024',
        cepci=_CEPCI_2024,
        electricity_price=_ELECTRICITY_PRICE_2024,
        cornstover_price=CORNSTOVER_PRICE_2024_USD_PER_KG,
        build_etj=True,
    )
    apply_corrected_cooling_tower(baseline_result['F'])
    # ADDED 2026-11-17 (Kay Glass): no denaturant in the SAF system. Set before the
    # splices, so every later re-simulation (and the MSSP solved below) runs without it;
    # checked before the price solve. The 'before' MSSP just below was solved during the
    # build, with the denaturant.
    if not include_denaturant:
        _axe_denaturant(baseline_result['F'])
    MSSP_before_gal = baseline_result['MSSP_gal']
    saf_kg_hr_before = baseline_result['SAF_stream'].F_mass
    _check_basis(baseline_result['tea'], "straight after the build")
    print(f"\n  MSSP before WWT splice / pellet scenario / Tier A / Tier B: "
          f"${MSSP_before_gal:.3f}/gal (NOT the final answer)")

    if apply_wwt_splice:
        import kubis_anaerobic_only_wwt_splice as _splice_mod
        print(f"  [splice module in use] {_splice_mod.__file__}")
        wwt_splice_report = apply_kubis_anaerobic_only_wwt_splice(
            baseline_result, **(wwt_splice_kwargs or {}),
        )
        _require(bool(wwt_splice_report.get('applied')),
                 "Kubis anaerobic-only WWT splice did not apply: "
                 + repr(wwt_splice_report.get('abort_reason')), strict)
        _require(wwt_splice_report.get('resimulate_ok', True) is not False,
                 "Kubis WWT splice applied but its re-simulation failed", strict)

        # The splice rebuilds the TEA; its labor_cost must have been carried over.
        _check_basis(baseline_result['tea'], "after the Kubis WWT splice")
    else:
        wwt_splice_report = {'applied': False, 'skipped': True,
                             'abort_reason': 'skipped by caller (apply_wwt_splice=False)'}
        print("  [WWT] apply_wwt_splice=False -- full NREL WWT train kept "
              "(aerobic digestion included).")

    pellet_result = apply_pellet_scenario(
        baseline_result, pellet_price=pellet_price,
        natural_gas_price=_NATURAL_GAS_PRICE_2024,
    )
    # ADDED 2026-12-04 (approved by Kay Glass): the pellet scenario leaves biosteam's
    # slurry_mixer with no inlets and an outlet that goes nowhere; take it out of the
    # system (see the helper).
    _drop_orphan_slurry_mixer(pellet_result)

    report = {}
    tier_a_report = apply_tier_a_live_splices(
        pellet_result, run_resimulate=run_tier_a_resimulate,
    )
    report.update(tier_a_report)
    _check_tier_a(tier_a_report, strict)

    tier_b_result = apply_tier_b_live_splice(
        pellet_result, report, run_resimulate=run_tier_b_resimulate,
        use_two_feed_column=use_two_feed_column,
    )
    _check_tier_b(tier_b_result, use_two_feed_column, report, strict)
    # ADDED 2026-10-23 (approved by Kay Glass): Tier B rebuilt the system with
    # System.from_units, which puts the ETJ fresh-H2 tank T102 (h2_flow spec) outside
    # the H2 recycle loop, so every later simulate() depends on the starting recycle
    # (see etj_h2_makeup_fix_2026_10_23.py). Takes effect on the next simulate(), which
    # (since 2026-11-09) is the re-simulation in the turbine exhaust heat recovery below.
    apply_etj_h2_makeup_fix(pellet_result['F'], pellet_result['tea'].system)
    # ADDED 2026-11-09 (decided by Kay Glass): (1) beer stripper fed at stage 1 instead of
    # 20, with its reboiler duty from the whole-column energy balance
    # (beer_stripper_energy_balance_2026_11_09.py); (2) turbine exhaust heat recovered as
    # real steam that heats the stripper reboiler in a closed condensate loop, as Kubis &
    # Lynd 2023 p. 3845 (exhaust cooled to 10 K above the 148 C process condensate;
    # turbine_exhaust_heat_recovery_2026_11_09.py). (2) re-simulates the plant, so both
    # take effect before the price solve. It runs after the H2 make-up fix, so the config B
    # MSSP now also includes that fix taking effect (config A is re-simulated the same way). Both need the live units in the TEA system:
    # if Tier B did not apply / did not re-simulate (stripper missing) or the gas turbine
    # is not in the system (Tier A re-simulation off or failed), the affected fix is
    # skipped with a printed warning, the result is a fallback, and the UA runner
    # refuses to sample it.
    _units_now = set(pellet_result['tea'].system.units)
    _stripper = getattr(pellet_result['F'].unit, 'T6_LiveStripper', None)
    _expander = getattr(pellet_result['F'].unit, 'BiogasTurbine_Expander', None)
    if _stripper is not None and _stripper in _units_now:
        _loop = _expander is not None and _expander in _units_now
        report['beer_stripper_energy_balance'] = apply_beer_stripper_feed_stage_and_energy_balance(
            pellet_result, resimulate=not _loop,
            require_pasteurization_condenser=not use_two_feed_column)
        if _loop:
            report['turbine_exhaust_heat_recovery'] = apply_turbine_exhaust_heat_recovery(
                pellet_result, require_pasteurization_condenser=not use_two_feed_column)
        else:
            print("  *** turbine exhaust heat recovery NOT applied: the gas turbine is not in "
                  "the TEA system (Tier A re-simulation off or failed). Fallback result.")
    else:
        print("  *** stripper fix and turbine exhaust heat recovery NOT applied: Tier B's "
              "stripper is not in the TEA system (Tier B did not apply or did not "
              "re-simulate). Fallback result, not the 2026-11-09 basis.")
    # ADDED 2026-10-28, CHANGED 2026-10-30 (Kay Glass): cost the ETJ H2 storage tank
    # T102 with Amos (1998) NREL/TP-570-25106 compressed-gas storage (Table 10 p.28,
    # App. A.1 p.A-4; see etj_h2_tank_amos_cost_2026_10_30.py): one item,
    # 600 USD/lb x 500 lb x (storage/500 lb)^0.75 at 20 MPa, x CEPCI/381.1;
    # 0.5-day storage, 20 MPa, no compressor, F_BM 1 = ENGINEERING JUDGEMENT calls EJ-1..EJ-5
    # (kept as is, Kay 2026-11-02). Re-costed in place, so the MSSP solved below includes it.
    report['etj_h2_tank_recost'] = apply_etj_h2_tank_amos_cost(pellet_result['F'])
    # ADDED 2026-11-05 (approved by Kay Glass): the ETJ catalyst replacement streams were
    # never priced, so replacement catalyst entered the TEA at 0 USD (only the initial
    # charge was costed). Price them at the reactor catalyst prices, as Hafi's own TEA
    # does (etj_catalyst_replacement_price_2026_11_05.py). The MSSP solved below includes it.
    report['etj_catalyst_replacement_price'] = apply_etj_catalyst_replacement_price(pellet_result['F'])

    tea = pellet_result['tea']
    FE = pellet_result['F']
    SAF_stream = FE.stream.SAF
    _check_etj_intact(pellet_result, SAF_stream, saf_kg_hr_before, strict)
    _check_basis(tea, "after all splices, before the price solve")
    if not include_denaturant:
        _check_denaturant_axed(FE)
    SAF_stream, MSSP_kg, MSSP_gal = _solve_mssp(tea, FE)

    print("\n" + "=" * 70)
    print("RESULT -- configuration B, 2024$")
    print("=" * 70)
    print(f"  MSSP BEFORE splices: ${MSSP_before_gal:.3f}/gal SAF")
    _fix_label = ((' + H2 make-up fix + stripper fix' if report.get('beer_stripper_energy_balance') else '')
                  + (' + turbine exhaust heat recovery' if report.get('turbine_exhaust_heat_recovery') else ''))
    print(f"  MSSP AFTER  WWT splice + pellet + Tier A + Tier B{_fix_label} + T102 re-cost (Amos 1998) + catalyst replacement priced: ${MSSP_gal:.3f}/gal SAF")
    if report.get('beer_stripper_energy_balance'):
        print("  (The Tier B y_top/x_bot, condenser and pasteurization figures below are from "
              "Tier B, BEFORE the 2026-11-09 stripper fix; the post-fix rectifier condenser is "
              "in the [pasteurization steam] lines above.)")
    tb = report.get('tier_b_live_splice', {})
    if tb.get('achieved_y_top') is not None:
        print(f"  Tier B y_top={tb['achieved_y_top']:.4f} (target {_KUBIS_TARGET_Y_TOP_MASS}), "
              f"x_bot={tb['achieved_x_bot']:.6f} (target {_KUBIS_TARGET_X_BOT_MASS})")
    if tb.get('condenser_Q_kJ_per_hr') is not None:
        _Q = abs(tb['condenser_Q_kJ_per_hr'])
        print(f"  Tier B condenser duty: {_Q:,.0f} kJ/hr "
              f"({_Q / _KUBIS_REFERENCE_CONDENSER_DUTY_KJ_PER_HR:.2f}x Kubis reference)")
    print("=" * 70)

    return {
        'baseline_result': baseline_result,
        'wwt_splice_report': wwt_splice_report,
        'pellet_result': pellet_result,
        'plant': pellet_result,
        'tier_a_report': tier_a_report,
        'tier_b_result': tier_b_result,
        'report': report,
        'SAF_stream': SAF_stream,
        'MSSP_before_gal': MSSP_before_gal,
        'MSSP_gal': MSSP_gal,
        'denaturant_removed': not include_denaturant,
    }


def print_saf_config_b_report_2024(
    pellet_price: float = None,
    run_tier_a_resimulate: bool = True,
    run_tier_b_resimulate: bool = True,
    use_two_feed_column: bool = False,
    save_to_excel: bool = True,
    output_dir=None,
    strict: bool = True,
    apply_wwt_splice: bool = False,   # ADDED 2026-12-14; see solve_saf_mssp_config_b_2024
):
    """Run configuration B, print the baseline report, write the shared baseline
    record (baseline_record_<label>.json/.xlsx) and the TEA report workbook.
    Without the Kubis WWT splice (default) the label gets '_aerobic_wwt', so the two
    WWT variants never overwrite each other's records."""
    kwargs = {}
    if pellet_price is not None:
        kwargs['pellet_price'] = pellet_price
    result = solve_saf_mssp_config_b_2024(
        run_tier_a_resimulate=run_tier_a_resimulate,
        run_tier_b_resimulate=run_tier_b_resimulate,
        use_two_feed_column=use_two_feed_column,
        strict=strict,
        apply_wwt_splice=apply_wwt_splice,
        **kwargs,
    )
    wwt = result['wwt_splice_report']
    tier_b = result['tier_b_result']
    label = (CONFIG_LABEL + ('' if apply_wwt_splice else '_aerobic_wwt')
             + ('_twofeed' if use_two_feed_column else ''))
    _bt_class = type(result['plant']['F'].BT).__name__
    flags = {
        'configuration': 'B',
        'product': 'SAF',
        'cost_year': '2024',
        'build_etj': True,
        'wwt': ('kubis_anaerobic_only_splice' if wwt.get('applied')
                else 'full_nrel_unmodified' if wwt.get('skipped')
                else 'full_nrel_unmodified (SPLICE DID NOT APPLY)'),
        'wwt_splice_applied': bool(wwt.get('applied')),
        'wwt_resimulate_ok': wwt.get('resimulate_ok'),
        'pellet_scenario': True,
        'boiler_class': _bt_class,
        'boiler': ('gas_fired_kubis' if 'GasFired' in _bt_class else _bt_class),
        'tier_a_resimulate_requested': bool(run_tier_a_resimulate),
        'tier_a_resimulate_ok': result['tier_a_report'].get('resimulate_ok'),
        'tier_b_resimulate_requested': bool(run_tier_b_resimulate),
        'tier_b_applied': bool(tier_b.get('applied')),
        'tier_b_resimulate_ok': tier_b.get('resimulate_ok'),
        'use_two_feed_column': bool(use_two_feed_column),
        'strict': bool(strict),
    }
    return _report_and_record(
        result['plant'], result['MSSP_gal'], result['MSSP_before_gal'],
        result['SAF_stream'],
        title=('SAF, configuration B (' + ('Kubis WWT splice' if apply_wwt_splice
               else 'full NREL WWT incl. aerobic') + ' + pellet scenario), 2024$'),
        label=label, rec_dir_name='corn_stover_saf_2024_config_B', flags=flags,
        save_to_excel=save_to_excel, output_dir=output_dir, script_path=__file__,
    ) | {'result': result}


if __name__ == '__main__':
    import sys as _sys
    _use_two_feed = '--two-feed' in _sys.argv
    _lenient = '--lenient' in _sys.argv
    if _use_two_feed:
        print("  [CLI] --two-feed: using the two-feed RectificationColumn (opt-in).")
    if _lenient:
        print("  [CLI] --lenient: a failed defining step will NOT stop the run; the "
              "numbers are then NOT configuration B's.")
    print_saf_config_b_report_2024(use_two_feed_column=_use_two_feed, strict=not _lenient)
