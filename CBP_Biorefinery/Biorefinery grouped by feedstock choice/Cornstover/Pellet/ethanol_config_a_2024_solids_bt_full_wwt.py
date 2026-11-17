#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ethanol_config_a_2024_solids_bt_full_wwt.py
===========================================

Ethanol-only MESP for CONFIGURATION A, 2024$ basis. Written 2026-11-16 at Kay Glass's
request: "add in the design changes except for removing the part of wwt. The wwt should
be full", with no pellet scenario, so that it matches the SAF configuration A.

This is the ethanol twin of saf_config_a_2024_solids_bt_full_wwt.py (same folder). It
calls the same build function with build_etj=False (no ETJ section, no ETJ wastewater
mixer, no ETJ waste-gas wiring) and runs the same fixes in the same order, minus the
ETJ-only steps, plus the ethanol-only denaturant removal used by the 2024 ethanol script:

  1. build_integrated_biorefinery(cost_year='2024', build_etj=False)
     (cbp_etj_biorefinery_cornstover_kubis.py). This carries every build-level fix:
     CSL .insert fix, cornstover_price applied, Urea_purchased priced (2024 IndexMundi
     mean), 'caustic' (NaOH) price correction, CSL/denaturant 2024 corrections,
     water_for_solids_loading priced as process water, natural gas 0.1099 USD/kg,
     2024 labor (4,648,440 USD/yr), operating days 8410/24, biogas -> BT.ins[1],
     Urea_storage in OSBL; plus the Build_Flowsheet() fixes (nutrient dosing, H201
     removal, stale process-water demands dropped).
  2. Denaturant removed (M701.denaturant_fraction = 0), as the 2024 ethanol script
     (undenatured gallons, as Kubis & Lynd 2023). --with-denaturant keeps it.
  3. Corrected cooling tower (biosteam 2.44.3 flow-decay fix).
  4. Tier A WITHOUT Task 5: 4.44 atm process steam (Task 1), biogas 61/39 boiler/gas
     turbine split (Task 4). Task 5 is the gas-fired-boiler CAPEX fix and is skipped
     because this configuration keeps the NREL solids-fired boiler (same helper as SAF A).
  5. Tier B: Kubis beer stripper + rectifier, condenser-to-pasteurization steam.
  6. Beer stripper fed at stage 1 with whole-column energy-balance reboiler duty, and
     turbine exhaust heat recovered as steam for the stripper reboiler (2026-11-09).
  7. MESP solved on FE.stream.ethanol_product.

NOT 2024-REBASED (inherited from the build, same as SAF A and the 2024 ethanol script):
global utility prices (process/RO water, cooling-tower chemicals, boiler chemicals,
boiler lime) stay at template/BioSTEAM defaults; water_for_solids_loading is priced at
that same process-water utility price; every other template stream carries only
Build_Flowsheet()'s blanket WPU0613 2007->2024 factor (x1.8589) unless the build's 2024
branch corrects it (CSL, caustic, denaturant, Urea_purchased, natural gas). The stover
price ($0.061732/kg wet = BTR $70/dry short ton x 0.80, no PPI update, Kay 2026-10-07)
is lower than the template value and than Kubis's 2019 value.

NOT in this configuration (by design): the Kubis anaerobic-only WWT splice (WWT stays
the full NREL train), the pellet scenario / gas-fired boiler, and the ETJ-only fixes
(H2 make-up, T102 re-cost, catalyst replacement price), which have nothing to act on
without the ETJ section.

Shared helpers are IMPORTED from saf_config_a_2024_solids_bt_full_wwt.py, not copied,
so both configuration-A scripts run identical Tier A / Tier B / basis checks. Importing
that module also runs its two import-time biorefineries.tea compatibility patches
(voc_table, _fill_depreciation_array) and its sys.path bootstrap; this script does not
apply them a second time.

FAIL-LOUD BEHAVIOUR (as SAF A): a failed Tier A / Tier B step, ethanol_product missing
from the TEA system, or ethanol in the product changing by more than +/-10% through the
splices raises RuntimeError; --lenient turns these into printed warnings for debugging.
A gas-fired or changed boiler class, a 2024 basis mismatch, or denaturant still flowing
always raises, even with --lenient. As in SAF A, a missing stripper or gas turbine only
prints a warning; check the stripper_energy_balance_applied and
turbine_exhaust_heat_recovery_applied flags in the report.
Importing SAF A also imports its ETJ fix modules, so the ATJ package must be importable
even for this ethanol-only run.

NO RANDOM SEED is set anywhere in this script (deterministic baseline; nothing sampled).

NOT RUN: written without access to the project's BioSTEAM flowsheet. First combination
of build_etj=False with the solids boiler and Tier A/B; check the printed Tier A/B
messages and the baseline record's "Warnings" sheet before trusting the MESP. Not yet
wired into ua_runner_2026_10_21.py (it has no config for this build).

Run::

    python ethanol_config_a_2024_solids_bt_full_wwt.py     # add --two-feed, --lenient, --with-denaturant
"""

from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

# Importing SAF A runs its path bootstrap and its biorefineries.tea compatibility
# patches once (see the module docstring).
import saf_config_a_2024_solids_bt_full_wwt as _saf_a  # noqa: E402
from saf_config_a_2024_solids_bt_full_wwt import (  # noqa: E402
    CORNSTOVER_PRICE_2024_USD_PER_KG,
    _CEPCI_2024,
    _ELECTRICITY_PRICE_2024,
    _KUBIS_TARGET_X_BOT_MASS,
    _KUBIS_TARGET_Y_TOP_MASS,
    _LYND2017_REFERENCE_CONDENSER_DUTY_KJ_PER_HR,
    _apply_tier_a_without_gas_boiler_capex_fix,
    _check_basis,
    _check_tier_a,
    _check_tier_b,
    _require,
    apply_beer_stripper_feed_stage_and_energy_balance,
    apply_corrected_cooling_tower,
    apply_tier_b_live_splice,
    build_integrated_biorefinery,
)

import biosteam as bst  # noqa: E402
from parameters import ETHANOL_DENSITY_KGL, LITER_PER_GALLON  # noqa: E402
from turbine_exhaust_heat_recovery_2026_11_09 import apply_turbine_exhaust_heat_recovery  # noqa: E402

_ETHANOL_DENSITY_KGGAL = LITER_PER_GALLON * ETHANOL_DENSITY_KGL  # kg/gal
_CBP_BIOREFINERY = _saf_a._CBP_BIOREFINERY

CONFIG_LABEL = 'ethanol_2024_configA_solids_bt_full_wwt'


def _axe_denaturant(FE):
    """Copied from ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost.py (added there
    2026-10-20, approved by Kay Glass): Kubis & Lynd 2023 sell undenatured gallons. The
    dose is set each simulate by the specification on M701 from
    M701.denaturant_fraction, so setting it to 0 removes the purchase."""
    M701 = FE.unit.M701
    if not hasattr(M701, 'denaturant_fraction'):
        raise RuntimeError("M701 has no 'denaturant_fraction'; cannot remove the denaturant")
    M701.denaturant_fraction = 0.
    print("  [denaturant] M701.denaturant_fraction set to 0 (undenatured gallons, as Kubis)")


def _check_denaturant_axed(FE):
    """Copied from the same 2024 ethanol script."""
    flow = FE.stream.denaturant.F_mass
    if flow > 1e-6:
        raise RuntimeError(f"denaturant was to be removed but still flows at {flow:.3f} kg/hr")
    print(f"  [denaturant] check: denaturant purchase = {flow:.3g} kg/hr")


def solve_ethanol_mesp_config_a_2024(
    run_tier_a_resimulate: bool = True,
    run_tier_b_resimulate: bool = True,
    use_two_feed_column: bool = False,
    include_denaturant: bool = False,
    strict: bool = True,
):
    """Configuration A, ethanol product, 2024$ basis. See the module docstring for the
    step order. strict=True: a failed defining step raises RuntimeError."""
    print("=" * 70)
    print("ETHANOL MESP -- CORN STOVER, CONFIGURATION A (solids-fired boiler-turbogenerator, "
          "full NREL WWT, no pellet scenario, Tier A + Tier B) -- 2024$ basis")
    print(f"(CEPCI={_CEPCI_2024}, electricity=${_ELECTRICITY_PRICE_2024:.4f}/kWh, "
          f"feedstock=${CORNSTOVER_PRICE_2024_USD_PER_KG:.5f}/kg wet)")
    print("=" * 70)
    _require(run_tier_a_resimulate and run_tier_b_resimulate,
             "re-simulation after the splices is disabled; the spliced units would not "
             "be in the system the TEA prices", strict)

    plant = build_integrated_biorefinery(
        cost_year='2024',
        cepci=_CEPCI_2024,
        electricity_price=_ELECTRICITY_PRICE_2024,
        cornstover_price=CORNSTOVER_PRICE_2024_USD_PER_KG,
        build_etj=False,
    )
    FE = plant['F']
    if not include_denaturant:
        _axe_denaturant(FE)
    # Same as SAF A and the 2024 ethanol script: takes effect on the next simulate().
    apply_corrected_cooling_tower(FE)
    MESP_before_gal = plant['MESP_gal']
    ethanol_product = plant['ethanol_product']
    ethanol_kg_hr_before = float(ethanol_product.imass['Ethanol'])
    _check_basis(plant['tea'], "straight after the build")
    print(f"\n  MESP before Tier A / Tier B: ${MESP_before_gal:.3f}/gal (NOT the final answer"
          + ("; solved before the denaturant was removed)" if not include_denaturant else ")"))

    BT_class_before = type(FE.BT)
    # Unconditional (not strict-gated): configuration A IS the solids-fired boiler.
    if 'GasFired' in BT_class_before.__name__:
        raise RuntimeError(
            f"FE.BT is {BT_class_before.__name__} straight out of the build; configuration "
            "A requires the NREL solids-fired boiler-turbogenerator.")

    report = {}
    tier_a_report = _apply_tier_a_without_gas_boiler_capex_fix(plant, run_tier_a_resimulate)
    report.update(tier_a_report)
    _check_tier_a(tier_a_report, strict)
    if type(FE.BT) is not BT_class_before:
        raise RuntimeError(
            f"FE.BT class changed during Tier A ({BT_class_before.__name__} -> "
            f"{type(FE.BT).__name__}); configuration A's boiler must stay as built.")

    tier_b_result = apply_tier_b_live_splice(
        plant, report, run_resimulate=run_tier_b_resimulate,
        use_two_feed_column=use_two_feed_column,
    )
    _check_tier_b(tier_b_result, use_two_feed_column, report, strict)
    if type(FE.BT) is not BT_class_before:
        raise RuntimeError(
            f"FE.BT class changed during Tier B ({BT_class_before.__name__} -> "
            f"{type(FE.BT).__name__}).")

    # 2026-11-09 fixes, gated exactly as in SAF A (and the 2024 ethanol script).
    _units_now = set(plant['tea'].system.units)
    _stripper = getattr(FE.unit, 'T6_LiveStripper', None)
    _expander = getattr(FE.unit, 'BiogasTurbine_Expander', None)
    if _stripper is not None and _stripper in _units_now:
        _loop = _expander is not None and _expander in _units_now
        report['beer_stripper_energy_balance'] = apply_beer_stripper_feed_stage_and_energy_balance(
            plant, resimulate=not _loop,
            require_pasteurization_condenser=not use_two_feed_column)
        if _loop:
            report['turbine_exhaust_heat_recovery'] = apply_turbine_exhaust_heat_recovery(
                plant, require_pasteurization_condenser=not use_two_feed_column)
        else:
            print("  *** turbine exhaust heat recovery NOT applied: the gas turbine is not in "
                  "the TEA system (Tier A re-simulation off or failed). Fallback result.")
    else:
        print("  *** stripper fix and turbine exhaust heat recovery NOT applied: Tier B's "
              "stripper is not in the TEA system (Tier B did not apply or did not "
              "re-simulate). Fallback result, not the 2026-11-09 basis.")

    tea = plant['tea']
    ethanol_product = FE.stream.ethanol_product
    _in_sys = any(s is ethanol_product for s in tea.system.products)
    _require(_in_sys, "ethanol_product is not a product of the TEA's system after the splices",
             strict)
    ethanol_kg_hr_after = float(ethanol_product.imass['Ethanol'])
    print(f"  Ethanol in product: {ethanol_kg_hr_before:,.1f} kg/hr after the build, "
          f"{ethanol_kg_hr_after:,.1f} kg/hr after the splices")
    _require(ethanol_kg_hr_after > 0, "ethanol product has zero ethanol after the splices", strict)
    if ethanol_kg_hr_before > 0:
        _ratio = ethanol_kg_hr_after / ethanol_kg_hr_before
        _require(0.9 <= _ratio <= 1.1,
                 f"ethanol in the product changed by {100 * (_ratio - 1):+.1f}% through the "
                 "splices (expected within +/-10%; Tier B has been seen to lose ethanol)",
                 strict)
    if not include_denaturant:
        _check_denaturant_axed(FE)
    _check_basis(tea, "after all splices, before the price solve")

    MESP_kg = tea.solve_price(ethanol_product)
    ethanol_product.price = MESP_kg  # must precede solve_IRR()
    MESP_gal = MESP_kg * _ETHANOL_DENSITY_KGGAL

    print("\n" + "=" * 70)
    print("RESULT -- ethanol, configuration A, 2024$")
    print("=" * 70)
    print(f"  MESP BEFORE Tier A / Tier B: ${MESP_before_gal:.3f}/gal")
    _fix_label = ((' + stripper fix' if report.get('beer_stripper_energy_balance') else '')
                  + (' + turbine exhaust heat recovery'
                     if report.get('turbine_exhaust_heat_recovery') else ''))
    print(f"  MESP AFTER  Tier A + Tier B{_fix_label}: ${MESP_gal:.3f}/gal")
    if report.get('beer_stripper_energy_balance'):
        print("  (The Tier B y_top/x_bot and condenser figures below are from Tier B, BEFORE "
              "the 2026-11-09 stripper fix.)")
    tb = report.get('tier_b_live_splice', {})
    if tb.get('achieved_y_top') is not None:
        print(f"  Tier B y_top={tb['achieved_y_top']:.4f} (target {_KUBIS_TARGET_Y_TOP_MASS}), "
              f"x_bot={tb['achieved_x_bot']:.6f} (target {_KUBIS_TARGET_X_BOT_MASS})")
    if tb.get('condenser_Q_kJ_per_hr') is not None:
        _Q = abs(tb['condenser_Q_kJ_per_hr'])
        print(f"  Tier B condenser duty: {_Q:,.0f} kJ/hr "
              f"({_Q / _LYND2017_REFERENCE_CONDENSER_DUTY_KJ_PER_HR:.2f}x Lynd 2017 "
              "reference-case duty)")
    print("=" * 70)

    return {
        'plant': plant,
        'tier_a_report': tier_a_report,
        'tier_b_result': tier_b_result,
        'report': report,
        'ethanol_product': ethanol_product,
        'BT_class': BT_class_before.__name__,
        'MESP_before_gal': MESP_before_gal,
        'MESP_gal': MESP_gal,
    }


def print_ethanol_config_a_report_2024(
    run_tier_a_resimulate: bool = True,
    run_tier_b_resimulate: bool = True,
    use_two_feed_column: bool = False,
    include_denaturant: bool = False,
    save_to_excel: bool = True,
    output_dir=None,
    strict: bool = True,
):
    """Run configuration A (ethanol), print the baseline report, write the shared
    baseline record and the TEA report workbook. Reads live objects only after the
    solve (no simulate / sampling / seed)."""
    result = solve_ethanol_mesp_config_a_2024(
        run_tier_a_resimulate=run_tier_a_resimulate,
        run_tier_b_resimulate=run_tier_b_resimulate,
        use_two_feed_column=use_two_feed_column,
        include_denaturant=include_denaturant,
        strict=strict,
    )
    plant = result['plant']
    tea = plant['tea']
    FE = plant['F']
    ethanol_product = result['ethanol_product']
    MESP_gal = result['MESP_gal']
    hrs = tea.system.operating_hours

    irr = tea.solve_IRR()
    _margin = tea.sales - tea.AOC
    payback = (tea.TCI / _margin) if _margin > 0 else None
    ethanol_gal_per_yr = ethanol_product.F_mass / _ETHANOL_DENSITY_KGGAL * hrs
    stover = FE.stream.corn_stover

    print("\n" + "=" * 70)
    print("BASELINE REPORT -- Ethanol, configuration A (solids boiler, full NREL WWT, "
          "no pellets), 2024$")
    print("=" * 70)
    print(f"  Ethanol MESP:              ${MESP_gal:.3f}/gal")
    print(f"  MESP before splices:       ${result['MESP_before_gal']:.3f}/gal (NOT the answer)")
    print(f"  Internal rate of return:   {irr * 100:.2f}%")
    print("  Payback period:            "
          + (f"{payback:.2f} yr" if payback is not None else "n/a (sales <= AOC)"))
    print("=" * 70)
    print(f"  TCI:              ${tea.TCI:,.0f}")
    print(f"  AOC:              ${tea.AOC:,.0f}")
    print(f"  Sales:            ${tea.sales:,.0f}")
    print(f"  Ethanol product:  {ethanol_product.F_mass:,.0f} kg/hr = "
          f"{ethanol_gal_per_yr:,.0f} gal/yr (operating hours {hrs})")
    print("=" * 70)
    print(f"  Corn stover price: ${stover.price:.5f}/kg ({stover.F_mass:,.0f} kg/hr)  "
          f"[expect ~0.06173]")
    print(f"  Electricity price: ${bst.settings.electricity_price:.5f}/kWh  [expect ~0.0813]")
    print(f"  Labor cost:        ${tea.labor_cost:,.0f}/yr  [expect 4,648,440]")
    print(f"  CEPCI:             {bst.settings.CEPCI:.1f}  [expect 800.0]")
    print(f"  Natural gas price: {getattr(FE.BT, 'natural_gas_price', None)}  "
          f"[expect ~0.1099 $/kg]")
    print(f"  BT class:          {type(FE.BT).__name__}")
    print("=" * 70)

    tier_b = result['tier_b_result']
    label = CONFIG_LABEL + ('_twofeed' if use_two_feed_column else '')
    flags = {
        'configuration': 'A',
        'product': 'ethanol',
        'cost_year': '2024',
        'build_etj': False,
        'wwt': 'full_nrel_unmodified',
        'wwt_splice_applied': False,
        'pellet_scenario': False,
        'denaturant_removed': not include_denaturant,
        'boiler': 'nrel_solids_fired',
        'boiler_class': result['BT_class'],
        'tier_a_task5_gas_boiler_capex_fix_skipped': True,
        'tier_a_resimulate_requested': bool(run_tier_a_resimulate),
        'tier_a_resimulate_ok': result['tier_a_report'].get('resimulate_ok'),
        'tier_b_resimulate_requested': bool(run_tier_b_resimulate),
        'tier_b_applied': bool(tier_b.get('applied')),
        'tier_b_resimulate_ok': tier_b.get('resimulate_ok'),
        'stripper_energy_balance_applied': bool(result['report'].get('beer_stripper_energy_balance')),
        'turbine_exhaust_heat_recovery_applied': bool(
            result['report'].get('turbine_exhaust_heat_recovery')),
        'use_two_feed_column': bool(use_two_feed_column),
        'strict': bool(strict),
    }
    for _k, _v in flags.items():
        print(f"  flag {_k}: {_v!r}")

    rec_dir = (Path(output_dir) if output_dir
               else (_CBP_BIOREFINERY / 'Output' / 'corn_stover_ethanol_2024_config_A'))
    if save_to_excel:
        # A failure here is printed with its traceback but never touches the results above.
        try:
            from baseline_record import record_baseline
            record_baseline(
                label=label,
                system=tea.system,
                tea=tea,
                out_dir=rec_dir,
                flags=flags,
                kpis={
                    'MESP_USD_per_gal': MESP_gal,
                    'MESP_before_splices_USD_per_gal': result['MESP_before_gal'],
                    'IRR': irr,
                    'payback_yr': payback,
                    'TCI_USD': tea.TCI,
                    'AOC_USD_per_yr': tea.AOC,
                    'sales_USD_per_yr': tea.sales,
                    'ethanol_kg_per_hr': ethanol_product.F_mass,
                    'ethanol_gal_per_yr': ethanol_gal_per_yr,
                },
                script=__file__,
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

    return {'MESP_gal': MESP_gal, 'irr': irr, 'payback': payback, 'tea': tea,
            'plant': plant, 'label': label, 'out_dir': rec_dir, 'result': result}


if __name__ == '__main__':
    _use_two_feed = '--two-feed' in sys.argv
    _lenient = '--lenient' in sys.argv
    _with_denaturant = '--with-denaturant' in sys.argv
    if _use_two_feed:
        print("  [CLI] --two-feed: using the two-feed RectificationColumn (opt-in).")
    if _lenient:
        print("  [CLI] --lenient: a failed defining step will NOT stop the run; the "
              "numbers are then NOT configuration A's.")
    if _with_denaturant:
        print("  [CLI] --with-denaturant: denaturant kept (denatured gallons).")
    print_ethanol_config_a_report_2024(use_two_feed_column=_use_two_feed,
                                       include_denaturant=_with_denaturant,
                                       strict=not _lenient)
