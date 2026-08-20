"""
kubis_capex_verification.py
========================

Task area: Task5 -- CAPEX Installation Factor fix, poplar pellet-formation
CBP biorefinery, Kubis et al. 2023 Scenario II build.

Depends on / extends
---------------------
* This module has NO import-time dependency on ``biosteam`` or on any
  BioSTEAM unit object -- it is deliberately pure arithmetic, so that the
  correctness of the two-stage installation-factor FORMULA used by
  ``capex_installation_factor_fix.CorrectedGasFiredBoilerTurbogenerator``
  can be checked independently of whatever duty/power the live BioSTEAM
  simulation happens to produce at runtime.
* It re-derives its two target numbers directly from
  ``Equipment breakdown for Kubis et al 2023.xlsx`` (Sheet1, rows 123-138)
  -- a repo-resident, directly-readable workbook -- rather than trusting
  any prior report's numbers verbatim. Read with ``openpyxl`` at
  worker-verification time (2026-07-14):

      Row 126 'Boiler - Scenario 2':
          C=35773.1198163799 (kJ/s), E=450000 (2004$ cost),
          F=2.052 (1st-stage factor), G=923400,
          H=1.8 (2nd-stage factor), I=1662120,
          J=2004 (base CEPCI year), K=2019 (project CEPCI year),
          L=400 (base-year CEPCI), M=2524344.75 (project-year $, i.e.
          the final installed cost) -- source column: 'Ulrich and
          Vasudevan 2004'.

      Row 134 'Biogas Turbine - Scenario 2 & 3':
          C=8830.46194 (kW), E=700000 (2004$ cost),
          F=3.5 (1st-stage factor), G=2450000,
          H=1.8 (2nd-stage factor), I=4410000,
          J=2004, K=2019, L=400, M=6697687.5 (project-year $) --
          source column: 'Ulrich and Vasudevan 2004'.

      Row 136 'Heat Recovery - Gas Turbine' (HX), included only as a
      cross-check that the parent class's (unmodified) HX treatment is
      already correct:
          C=110 (sqm), E=25000, F=4.9, G=122500.0000...1,
          H=1.8, I=220500.00000000003, J=2004, K=2019, L=400,
          M=334884.37500000006.

  The implied CEPCI ratio, back-solved from any of the three rows
  (M / I), is 607.5 / 400 = 1.51875 -- i.e. Kubis's "project year" (2019)
  CEPCI is 607.5 and the base year (2004) CEPCI is 400. This matches the
  ``607.5 / 400`` constant already hard-coded in
  ``pellet_scenario_poplar.py``'s ``HX_PURCHASE_2004`` reverse-derivation
  (read directly, not assumed).

Kubis citation
---------------
Kubis & Lynd (2023), SEF -- Ulrich & Vasudevan (2004) bare-module
equipment costing with a secondary 1.8x installation factor for
combustion/rotating equipment. As with
``capex_installation_factor_fix.py``, the source PDFs at
``/Users/kmg6685/Downloads/Kubis_Paper.pdf`` and
``/Users/kmg6685/Downloads/MK CBP TEA - Copy/Kubis & Lynd 2023 SEF
FINAL.pdf`` could not be opened directly by this worker (``EPERM:
operation not permitted`` from both a read-only file-inspection tool and
a Python subprocess using PyMuPDF/openpyxl -- an OS-level macOS TCC
restriction on ``~/Downloads`` in this environment), so no PDF page
number can be honestly cited here. The workbook rows cited above are the
authors' own numeric tabulation of the same Ulrich & Vasudevan (2004)
correlations described in the paper's TEA/CAPEX methodology, and are used
here as the authoritative, independently-re-verified numeric source.

What this file proves
----------------------
That the corrected two-stage formula
    installed = purchase_2004 * BM1 * 1.8 * (CEPCI_project / CEPCI_base)
applied to the literal Kubis Scenario II inputs (450,000 @ BM1=2.052 for
the boiler; 700,000 @ BM1=3.5 for the gas turbine) reproduces Kubis's own
spreadsheet figures EXACTLY (to the penny). This is the formula-level
proof backing ``CorrectedGasFiredBoilerTurbogenerator.installed_cost`` in
``capex_installation_factor_fix.py``. Run this file directly
(``python kubis_capex_verification.py``) to re-execute the checks; it
raises ``AssertionError`` if any figure drifts from the workbook values.
"""

CEPCI_BASE_2004 = 400.0
CEPCI_PROJECT_2019 = 607.5
SECOND_STAGE_INSTALL_FACTOR = 1.8


def ulrich_installed_cost(purchase_cost_2004, first_stage_bm_factor,
                           second_stage_install_factor=SECOND_STAGE_INSTALL_FACTOR,
                           cepci_base=CEPCI_BASE_2004,
                           cepci_project=CEPCI_PROJECT_2019):
    """
    Two-stage Ulrich & Vasudevan (2004) / Kubis et al. (2023) installed-
    cost formula:

        installed = purchase_cost_2004
                     * first_stage_bm_factor
                     * second_stage_install_factor
                     * (cepci_project / cepci_base)

    Parameters
    ----------
    purchase_cost_2004 : float
        Raw 2004$ purchase (bare-equipment) cost.
    first_stage_bm_factor : float
        Equipment-specific bare-module-style factor (2.052 for the gas
        boiler, 3.5 for the gas turbine, 4.9 for the heat-recovery HX,
        per Kubis's workbook).
    second_stage_install_factor : float, default 1.8
        The secondary installation factor Kubis applies to every one of
        these three line items, on top of the first-stage factor.
    cepci_base, cepci_project : float
        Chemical Engineering Plant Cost Index values for the cost-basis
        year (2004, CEPCI=400) and the project cost year (2019,
        CEPCI=607.5), as tabulated in the same workbook rows.

    Returns
    -------
    float : installed cost in project-year dollars.
    """
    return (
        purchase_cost_2004
        * first_stage_bm_factor
        * second_stage_install_factor
        * (cepci_project / cepci_base)
    )


# --- Kubis Scenario II (this build's target scenario) design-point inputs,
#     read directly off Equipment breakdown for Kubis et al 2023.xlsx ---
BOILER_SCENARIO_II_PURCHASE_2004 = 450_000.0
BOILER_SCENARIO_II_BM1 = 2.052
BOILER_SCENARIO_II_TARGET = 2_524_344.75          # workbook row 126, col M

TURBINE_SCENARIO_II_III_PURCHASE_2004 = 700_000.0
TURBINE_SCENARIO_II_III_BM1 = 3.5
TURBINE_SCENARIO_II_III_TARGET = 6_697_687.50     # workbook row 134, col M

# Heat recovery HX -- cross-check only; NOT changed by Task5 (already
# correct in the unmodified parent class).
HX_PURCHASE_2004 = 25_000.0
HX_BM1 = 4.9
HX_TARGET = 334_884.375                            # workbook row 136, col M


def verify():
    """
    Recompute all three figures with ``ulrich_installed_cost`` and assert
    they match the workbook's own project-year values to the cent.
    Returns a dict of {line_item: (computed, target)} for inspection.
    """
    boiler_computed = ulrich_installed_cost(
        BOILER_SCENARIO_II_PURCHASE_2004, BOILER_SCENARIO_II_BM1)
    turbine_computed = ulrich_installed_cost(
        TURBINE_SCENARIO_II_III_PURCHASE_2004, TURBINE_SCENARIO_II_III_BM1)
    hx_computed = ulrich_installed_cost(HX_PURCHASE_2004, HX_BM1)

    results = {
        'Boiler': (boiler_computed, BOILER_SCENARIO_II_TARGET),
        'Gas turbine': (turbine_computed, TURBINE_SCENARIO_II_III_TARGET),
        'Heat recovery HX': (hx_computed, HX_TARGET),
    }
    for name, (computed, target) in results.items():
        assert abs(computed - target) < 0.01, (
            f"{name}: computed ${computed:,.2f} != Kubis target "
            f"${target:,.2f}"
        )
    return results


if __name__ == '__main__':
    results = verify()
    for name, (computed, target) in results.items():
        print(f"{name:20s}  computed=${computed:,.2f}   "
              f"Kubis target=${target:,.2f}   OK")
    print()
    print(f"Boiler:      ${results['Boiler'][0]/1e6:.2f} million "
          f"(target $2.52 million)")
    print(f"Gas turbine: ${results['Gas turbine'][0]/1e6:.2f} million "
          f"(target $6.70 million)")
