#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost.py
=========================================================

SIBLING of ethanol_only_mesp_cornstover_kubis_wwt_fork.py (2026-09-28),
re-run on a 2024$-cost-year basis instead of Kubis et al. (2023)'s own
2019$ basis. Added at Kay's request: "create a baseline script of the
kubis_wwt script but with 2024 cost year parameters" -- a point of
comparison, NOT a replacement for the Kubis-validated 2019$ run.

WHAT CHANGED vs. the 2019$ original
------------------------------------
Only the cost-year-dependent inputs below were swapped for their 2024$
counterparts. Everything else -- WWT splice, pellet-train physical
design, Tier A/Tier B live splices, reaction conversions, equipment
sizing -- is IDENTICAL to the original script, because those are process/
design choices, not cost-year price bases.

  1. cbp_etj_biorefinery_cornstover_kubis.build_integrated_biorefinery()
     is now called with cost_year='2024' (new parameter added
     2026-09-28 -- see that file's own docstring/comments for the full
     explanation). This SKIPS the entire "BLANKET WPU0613 2019$
     CORRECTION" + Urea/DAP/CSL/NaOH/denaturant/makeup_water/cooling_
     tower_chemicals/PWC/natural-gas override block. UPDATED 2026-10-06:
     the 2024 path now (a) applies the original 2024 fork's commodity-
     specific CSL/NaOH/denaturant corrections (CSL_INFL 0.6480, NAOH_INFL
     0.8632, DENATURANT_INFL 0.5745 from parameters.py), which the first
     version of this script wrongly omitted, and (b) prices the purchased
     Urea_purchased feed at the 2024 IndexMundi urea mean (~$0.33827/kg),
     the same series Kubis used for his 2019 figure; and (c) replaces Kubis's
     2019$ fixed-labor figure ($3,049,886) with $4,648,440/yr: Humbird et al.
     (2011) Table 31 staffing (9 supervisory heads at the all-state mean
     chemical-engineer wage $120,824; 51 hourly heads at the all-state mean
     machinery-mechanic wage $69,824; wages from feedstock_master_doc.xlsx
     'State Cost Summary'; the 90% labor burden is unchanged). The wage-series
     mapping is an assumption -- see the constants block in
     cbp_etj_biorefinery_cornstover_kubis.py. This is +86% vs. the
     $2.5e6 labor_cost default of the original 2024 fork (cellulosic_tea_etj.py
     create-function default) and +52% vs. Kubis's $3,049,886; it raises the
     fixed operating cost, so part of any MESP difference vs. the original
     2024 fork is due to this deliberate labor change. Streams not listed
     in (a)-(c) stay at whatever Build_Flowsheet() assigns; they were NOT
     individually re-audited against the original fork's values here
     (run check_basis_T2.py after building to print the live basis table).
     cepci, electricity_price, and cornstover_price are
     UNCHANGED by that gate (they were already independently
     parametrized) and are set explicitly below to their 2024$ values.
  2. cepci: 800 (Cornstover/parameters.py CEPCI -- 2024 annual average),
     vs. 607.5 (Kubis 2019 basis) in the original.
  3. electricity_price: $0.0813/kWh (Cornstover/parameters.py
     ELECTRICITY_PRICE -- EIA Table 5.3, 2024 annual average, ref [9] in
     that file), vs. $0.0681/kWh (Kubis 2019 basis) in the original.
     NOTE: this is the SAME 2024 annual-average source independently
     cross-checked against EIA Table 2.4 earlier this session (2019 US
     industrial average = 6.81 cents/kWh, an exact match to Kubis's own
     cited 2019 figure) -- so both endpoints of this comparison now rest
     on the same EIA series, just different years.
  4. natural_gas_price: $0.1099/kg (Cornstover/parameters.py
     NATURAL_GAS_PRICE -- MHHNGSP 2024 annual average $2.1933/MMBtu),
     vs. $0.127214388/kg (Kubis 2019 basis) in the original. UPDATED
     2026-10-06: it is now set at TWO places -- build_integrated_biorefinery()'s
     cost_year='2024' else-branch sets FE.BT.natural_gas_price =
     parameters.NATURAL_GAS_PRICE, and this script's own
     apply_pellet_scenario(natural_gas_price=...) call sets the same value
     again (same number, so the second assignment does not change the result).
     Verify FE.BT.natural_gas_price after building (check_basis_T2.py does).
  5. cornstover_price: $0.061732/kg, wet-basis -- DERIVED below (not
     hardcoded) from Cornstover/parameters.py:
         CORNSTOVER_PRICE_BTR_DRY_TON (70 USD/dry-short-ton; 2023 Billion-Ton
         Report scenario price, labeled 2022$ in parameters.py)
         / CORNSTOVER_BTR_TONS_PER_KG            [907.15 kg/short-ton]
         x 0.80                                  [dry-mass fraction]
     DECIDED 2026-10-07 (Kay): the BTR price is used AS IS, with NO PPI/CPI
     update to 2024$. Reason: it is a scenario price for medium-term future
     biomass consumption, not a measured 2022 market price, so "2022$" is not a
     cost year to be inflated. (CHANGED from the 2026-10-06 version, which
     multiplied it by the corn-grain PPI ratio WPU012202 2024/2022 = 0.588,
     giving $41.18/dry ton and $0.036316/kg -- that deflated the price below
     Kubis's own 2019 figure; first-order estimate (stover line item only, not
     simulated): about $0.37/gal lower MESP. The corn-grain index is not a
     stover cost index.)
     The 0.80 dry-mass-fraction (20% moisture) factor is the same constant
     scenario_ii_integration_driver_cornstover.py hardcodes in
     KUBIS_CORNSTOVER_PRICE_USD_PER_KG = 81.37 / 907.18474 * 0.80, confirmed by
     back-solving Kubis's $81.37/dry-short-ton -> $0.0717561/kg wet (ratio
     0.79997). For comparison: Kubis 2019 = $0.0717561/kg; the original 2024
     fork (cbp_etj_biorefinery_cornstover.py) = $0.045395/kg (BTR $70 x corn
     PPI, NO x0.80 factor). This script's value differs from both, so it does
     NOT use "the same stover price as the original 2024 fork".
  6. pellet_price: UPDATED 2026-10-06 -- now $0.21541/kg, 2024$ basis,
     the 12-month 2024 MEAN of EIA's Monthly Densified Biomass Fuel Report
     (https://www.eia.gov/biofuels/biomass/?year=2024&month=10#table_data)
     Export sales, "primarily utility-grade pellets": mean $195.42/short ton
     / 907.185 kg/short-ton = $0.21541/kg. (The 2026-09-29 version used the
     October value, $204.22 = $0.22511/kg, which is the highest month and
     inflated the pellet credit ~4.5%.) UNIT ASSUMPTION: EIA's US-convention
     "$/short ton" -- if the table were per metric ton instead, the correct
     value would be 195.42/1000 = $0.19542/kg (9% lower).
     Export/utility-grade was chosen over the Domestic figure
     ($236.05/short ton for October 2024 only -- the one Domestic value this
     script looked at, so it is not an annual mean; EIA labels it as "all
     product types... both retail and wholesale," i.e. a blend that includes higher-
     priced heating-grade retail pellets) because Kubis's own pellet
     co-product is a bulk fuel/utility-grade densified product, not a
     retail heating pellet -- Export is the closer match in KIND, not
     just the closer number. This REPLACES the original's approach of
     reusing Kubis's own $0.166/kg 2019$ figure unchanged (a real
     temporal comparison this time, not a cross-regional spread like
     the Hafi bounds this run is deliberately trying to avoid).
     NOTE: this is a DIFFERENT number from the Triangle-distribution
     MODE ($0.180/kg) used for the pellet-price uncertainty parameter
     in ethanol_only_uncertainty_cornstover_kubis_wwt_fork.py /
     gsa_saf_hafi.py -- that one still traces to Hafi Wadgama's own SAF-
     pathway parameter file and remains a separate, still-open item (see
     the accuracy-defect finding on the UA script's Electricity/Pellet
     Triangle bounds). Override via the pellet_price kwarg if you want
     to run Kubis's original $0.166/kg for a direct before/after.

WHAT DID NOT CHANGE
--------------------
Reaction conversions (X_GLUCAN_GLUCOSE, X_XYLAN_XYLOSE, etc.), equipment
sizing/design parameters, the WWT splice itself, the pellet TRAIN design
(vs. its price), and Tier A / Tier B live splices are all IDENTICAL to
the 2019$ original -- those are process/design choices Kubis made, not
cost-year price-basis choices, and changing them was never part of this
request.

NOT RUNTIME-TESTED
-------------------
I do not have a BioSTEAM installation available to me in this session
(confirmed via `python3 -c "import biosteam"` -> ModuleNotFoundError,
both in my own sandbox and via the connected-device shell; no BioSTEAM
conda env was discoverable there either). This script was written by
close pattern-matching against your own working
ethanol_only_mesp_cornstover_kubis_wwt_fork.py and against the actual
source of cbp_etj_biorefinery_cornstover_kubis.py's new cost_year gate
(both of which I did read and edit directly this session) -- but it has
NOT been executed. Please run it yourself before trusting any number out
of it, and start by checking:
  (a) that build_integrated_biorefinery(cost_year='2024', ...) actually
      accepts the new keyword (i.e. that this file's edited copy of
      cbp_etj_biorefinery_cornstover_kubis.py is the one actually on
      your Python path when you run this -- see the sys.path bootstrap
      below, which is copied verbatim from the original script);
  (b) that FE.BT.natural_gas_price ends up at 0.1099 after the pellet
      scenario is applied (print it, or check
      pellet_result['F'].BT.natural_gas_price);
  (c) that the printed "Corn stover price" and "CEPCI" lines in the
      report below actually read $0.06173/kg and 800.0 -- if either is
      off, the cost_year gate or the explicit kwargs below did not take
      effect as intended.

Run as a script
----------------
::

    python ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost.py

CHANGED 2026-12-14: apply_wwt_splice now defaults to False (full NREL WWT train,
aerobic digestion included); pass apply_wwt_splice=True or --wwt-splice for the
Kubis anaerobic-only splice. Older note: set SKIP_WWT_SPLICE=True below (or pass apply_wwt_splice=False) to run
the ORIGINAL full-NREL-WWT-train path for a direct before/after
comparison in one session, exactly as in the 2019$-basis original.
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
)
from kubis_anaerobic_only_wwt_splice import (  # noqa: E402
    apply_kubis_anaerobic_only_wwt_splice,
)
from pellet_scenario_poplar import apply_pellet_scenario  # noqa: E402

from scenario_ii_integration_driver_cornstover import (  # noqa: E402
    apply_tier_a_live_splices,
    KUBIS_PELLET_PRICE_USD_PER_KG,  # noqa: F401  kept only as an opt-in fallback -- see
                                     # PELLET_PRICE_2024_USD_PER_KG below, the
                                     # actual default used by this script.
)
from tier_b_live_splice_cornstover import apply_tier_b_live_splice  # noqa: E402
from corrected_cooling_tower import apply_corrected_cooling_tower  # noqa: E402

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

# Derived (not hardcoded); NO PPI update (decided 2026-10-07, Kay) -- see module docstring item 5 for the full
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
   # constants' current values (see module docstring item 5).

# EIA Monthly Densified Biomass Fuel Report, 2024 (https://www.eia.gov/
# biofuels/biomass/?year=2024&month=10#table_data): Export sales, "primarily
# utility-grade pellets", $/short ton, Jan..Dec 2024 -- the closer match in KIND
# to Kubis's bulk fuel-pellet co-product than the Domestic figure ($236.05/short
# ton, a retail+wholesale/all-grades blend). See module docstring item 6.
# CHANGED 2026-10-06: the baseline is now the 12-month 2024 MEAN, not the
# October value ($204.22, the highest month), so it is on the same
# annual-average footing as electricity (2024 annual avg) and natural gas
# (2024 annual avg), and matches the mean the UA script's monthly-histogram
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

# NOTE: this 84.9e6 kJ/hr (-20.3 MMkcal/hr) figure is from LYND 2017's
# reference-case rectification column (2 atm, 35 stages), NOT from Kubis.
# Kubis does not disclose a condenser duty for the revised Scenario I column
# (3.1 atm, 24 stages, feeds at 16/10) that this model implements, so any
# ratio against it is a comparison with Lynd 2017 across a different column
# geometry -- not an open Kubis validation gap.
_LYND2017_REFERENCE_CONDENSER_DUTY_KJ_PER_HR = 84.9e6
_KUBIS_TARGET_Y_TOP_MASS = 0.925
_KUBIS_TARGET_X_BOT_MASS = 0.0005

# Kubis & Lynd (2023)'s own REPORTED Scenario II MESP -- $1.34/gal, on
# THEIR 2019$ cost basis. NOT a valid apples-to-apples benchmark for this
# 2024$-basis run (different cost year on both feedstock/utility prices
# AND, implicitly, on every uninflated equipment cost this script leaves
# at Build_Flowsheet()'s native 2024$ level) -- kept here only so the
# printed report can show the (expected to be large, and not itself
# meaningful) gap for reference, clearly labeled as such.
KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL = 1.34


def _axe_denaturant(FE):
    """
    ADDED 2026-10-20 (approved by Kay Glass): drop the denaturant for the
    ethanol-only Kubis comparison runs. Kubis & Lynd 2023 sell undenatured
    gallons and have no denaturant line (TEA_Economics_6.22.23.xlsm OPEX VOC
    rows 34-64). In these runs the denaturant was bought (~$2.46M/yr on the 2019 basis) and then
    lost: Splitter_ETJ's split names only 'Ethanol', so the denaturant (and the
    product water) went to the unconnected etj_feed stream
    (cbp_etj_biorefinery_cornstover_kubis.py, Splitter_ETJ). The joined
    ethanol-to-jet refinery is NOT changed -- only these ethanol-only drivers
    call this. The dose is set each simulate by the ethanol-purification
    specification on M701 from M701.denaturant_fraction (0.022), so setting
    the fraction to 0 removes the purchase; the denaturant tank and pump then
    size to zero.
    """
    M701 = FE.unit.M701
    if not hasattr(M701, 'denaturant_fraction'):
        raise RuntimeError("M701 has no 'denaturant_fraction'; cannot remove the denaturant")
    M701.denaturant_fraction = 0.
    print("  [denaturant] M701.denaturant_fraction set to 0 (ethanol-only Kubis comparison; "
          "undenatured gallons, as Kubis)")


def _check_denaturant_axed(FE):
    flow = FE.stream.denaturant.F_mass
    if flow > 1e-6:
        raise RuntimeError(f"denaturant was to be removed but still flows at {flow:.3f} kg/hr")
    print(f"  [denaturant] check: denaturant purchase = {flow:.3g} kg/hr")


def solve_ethanol_only_mesp_with_kubis_wwt_fork_2024cost(
    pellet_price: float = PELLET_PRICE_2024_USD_PER_KG,
    run_tier_a_resimulate: bool = True,
    run_tier_b_resimulate: bool = True,
    use_two_feed_column: bool = False,
    apply_wwt_splice: bool = False,   # CHANGED 2026-12-14 (Kay Glass): was True. This 2024
                                      # build is not a direct Kubis comparison, so it keeps the
                                      # full NREL WWT train (aerobic digestion included).
    wwt_splice_kwargs: dict = None,
    include_denaturant: bool = False,
):
    """
    Same as solve_ethanol_only_mesp_with_kubis_wwt_fork() (the 2019$-basis
    original), except build_integrated_biorefinery() is called with
    cost_year='2024' and explicit 2024$ cepci / electricity_price /
    cornstover_price, and apply_pellet_scenario() is passed a 2024$
    natural_gas_price. See the module docstring for the full list of
    what changed and what didn't.

    Returns
    -------
    Same dict shape as the 2019$-basis original.
    """
    print("=" * 70)
    print("Ethanol-only MESP -- CORN STOVER, Kubis ANAEROBIC-ONLY WWT fork "
          "(+ Tier A + LIVE Tier B splice) -- 2024 COST-YEAR VARIANT")
    print(f"(2024$ economic basis: CEPCI={_CEPCI_2024}, "
          f"electricity=${_ELECTRICITY_PRICE_2024:.4f}/kWh, "
          f"feedstock=${CORNSTOVER_PRICE_2024_USD_PER_KG:.5f}/kg wet, "
          f"NG=${_NATURAL_GAS_PRICE_2024:.4f}/kg, "
          f"pellets=${pellet_price:.5f}/kg [EIA 2024 export/utility-grade "
          f"-- see module docstring item 6])")
    print("=" * 70)

    baseline_result = build_integrated_biorefinery(
        cost_year='2024',
        cepci=_CEPCI_2024,
        electricity_price=_ELECTRICITY_PRICE_2024,
        cornstover_price=CORNSTOVER_PRICE_2024_USD_PER_KG,
        build_etj=False,
    )
    if not include_denaturant:
        _axe_denaturant(baseline_result['F'])
    # ADDED 2026-10-20 (approved by Kay Glass): biosteam 2.44.3 CoolingTower flow-decay fix, as in
    # the 2019 fork and saf_config_b. Without it the tower is costed at $0 / 0 kW (splice
    # accounting CT_FLOW_RATE FAIL in the 2026-10-20 run). Takes effect on the next simulate().
    apply_corrected_cooling_tower(baseline_result['F'])
    ethanol_MESP_gal_before_tier_a = baseline_result['MESP_gal']
    if not include_denaturant:
        print("  [denaturant] NOTE: the 'before' MESP below was solved during the build, "
              "before the denaturant was removed, so it still includes the denaturant cost.")
    print(f"\n  Ethanol MESP before WWT splice / pellet scenario / Tier A / "
          f"Tier B: ${ethanol_MESP_gal_before_tier_a:.3f}/gal (NOT the "
          f"final answer)")

    if apply_wwt_splice:
        wwt_splice_report = apply_kubis_anaerobic_only_wwt_splice(
            baseline_result, **(wwt_splice_kwargs or {}),
        )
        if not wwt_splice_report.get('applied'):
            print("\n" + "=" * 70)
            print("KUBIS WWT SPLICE DID NOT APPLY -- see "
                  "wwt_splice_report['abort_reason'] above. Falling back "
                  "to the original full-NREL-WWT-train path.")
            print("=" * 70)
        elif not wwt_splice_report.get('resimulate_ok', True):
            print("\n" + "=" * 70)
            print("KUBIS WWT SPLICE APPLIED BUT RESIMULATE FAILED -- "
                  "downstream results reflect an inconsistent system "
                  "state. Treat everything below as unreliable until "
                  "this is fixed.")
            print("=" * 70)
    else:
        wwt_splice_report = {'applied': False, 'abort_reason': 'skipped by caller'}
        print("\n  [kubis_wwt_2024cost] apply_wwt_splice=False -- running "
              "the ORIGINAL full-NREL-WWT-train path unchanged.")

    pellet_result = apply_pellet_scenario(
        baseline_result, pellet_price=pellet_price,
        natural_gas_price=_NATURAL_GAS_PRICE_2024,
    )

    report = {}
    tier_a_report = apply_tier_a_live_splices(
        pellet_result, run_resimulate=run_tier_a_resimulate,
    )
    report.update(tier_a_report)

    tier_b_result = apply_tier_b_live_splice(
        pellet_result, report, run_resimulate=run_tier_b_resimulate,
        use_two_feed_column=use_two_feed_column,
    )

    if not tier_b_result.get('applied'):
        print("\n" + "=" * 70)
        print("TIER B LIVE SPLICE DID NOT APPLY -- see "
              "report['tier_b_live_splice_abort_reason'] above. "
              "Falling back to Tier-A-only MESP; this is NOT the full "
              "Scenario II answer.")
        print("=" * 70)
    elif not tier_b_result.get('resimulate_ok', True):
        print("\n" + "=" * 70)
        print("TIER B LIVE SPLICE APPLIED BUT RESIMULATE FAILED -- price "
              "below reflects a system in an inconsistent state. Treat "
              "the MESP number as unreliable until this is fixed.")
        print("=" * 70)

    # ADDED 2026-11-09 (decided by Kay Glass): (1) beer stripper fed at stage 1 instead of
    # 20, with its reboiler duty from the whole-column energy balance
    # (beer_stripper_energy_balance_2026_11_09.py); (2) turbine exhaust heat recovered as
    # real steam that heats the stripper reboiler in a closed condensate loop, as Kubis &
    # Lynd 2023 p. 3845 (exhaust cooled to 10 K above the 148 C process condensate;
    # turbine_exhaust_heat_recovery_2026_11_09.py). (2) re-simulates the plant, so both
    # take effect before the price solve. Both need the live units in the TEA system:
    # if Tier B did not apply / did not re-simulate (stripper missing) or the gas turbine
    # is not in the system (Tier A re-simulation off or failed), the affected fix is
    # skipped with a printed warning, the result is a fallback, and the UA runner
    # refuses to sample it.
    from beer_stripper_energy_balance_2026_11_09 import (
        apply_beer_stripper_feed_stage_and_energy_balance)
    from turbine_exhaust_heat_recovery_2026_11_09 import apply_turbine_exhaust_heat_recovery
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

    tea = pellet_result['tea']
    ethanol_product = pellet_result['F'].stream.ethanol_product
    from parameters import ETHANOL_DENSITY_KGL, LITER_PER_GALLON
    ethanol_density_kggal = LITER_PER_GALLON * ETHANOL_DENSITY_KGL

    print("\n  [DIAGNOSTIC] Pre-solve_price TEA state:")
    print(f"    tea.system.ID = {tea.system.ID}, "
          f"operating_hours = {tea.system.operating_hours}")
    _units = tea.system.units
    _ids = [u.ID for u in _units]
    _dupes = {i: _ids.count(i) for i in set(_ids) if _ids.count(i) > 1}
    print(f"    len(tea.system.units) = {len(_units)}, duplicate IDs = {_dupes}")
    print(f"    tea.TCI = {tea.TCI:,.0f}")
    print(f"    tea.FCI = {tea.FCI:,.0f}")
    _costs = sorted(
        ((u.ID, u.installed_cost) for u in _units), key=lambda t: -t[1]
    )[:15]
    print("    top 15 units by installed_cost:")
    for _uid, _c in _costs:
        print(f"      {_uid:>28}: ${_c:,.0f}")
    print(f"    ethanol_product.F_mass = {ethanol_product.F_mass:,.1f} kg/hr")
    print(f"    tea.VOC = {tea.VOC:,.0f}, tea.FOC(tea.FCI) = "
          f"{tea._FOC(tea.FCI):,.0f}, tea.sales = {tea.sales:,.0f}")

    if not include_denaturant:
        _check_denaturant_axed(pellet_result['F'])
    MESP_kg_after = tea.solve_price(ethanol_product)
    ethanol_product.price = MESP_kg_after
    ethanol_MESP_gal_after = MESP_kg_after * ethanol_density_kggal

    print("\n" + "=" * 70)
    print("RESULT (2024 COST-YEAR VARIANT)")
    print("=" * 70)
    print(f"  Ethanol MESP BEFORE WWT splice / Scenario II: "
          f"${ethanol_MESP_gal_before_tier_a:.3f}/gal")
    _fix_label = ((' + stripper fix' if report.get('beer_stripper_energy_balance') else '')
                  + (' + turbine exhaust heat recovery' if report.get('turbine_exhaust_heat_recovery') else ''))
    print(f"  Ethanol MESP AFTER  Kubis WWT fork + Tier A + Tier B (live){_fix_label}: "
          f"${ethanol_MESP_gal_after:.3f}/gal  <-- this is the answer, IF "
          f"the WWT splice and Tier B both applied and resimulated OK "
          f"(see above)")
    if wwt_splice_report.get('applied'):
        print(f"\n  Kubis WWT splice: AD cake (anaerobic-only) = "
              f"{wwt_splice_report.get('ad_cake_mass_kg_per_hr'):,.1f} kg/hr")
        print(f"  Kubis WWT splice: WWTC installed cost = "
              f"${wwt_splice_report.get('wwtc_installed_cost_usd'):,.0f}")
        if wwt_splice_report.get('disconnected_ro_water_consumers'):
            print(f"  Kubis WWT splice: disconnected RO-water recycle from "
                  f"{wwt_splice_report['disconnected_ro_water_consumers']} "
                  f"-- expect higher 'Reverse osmosis water' utility spend")

    if report.get('beer_stripper_energy_balance'):
        print("  (The Tier B y_top/x_bot, condenser and pasteurization figures below are from "
              "Tier B, BEFORE the 2026-11-09 stripper fix; the post-fix rectifier condenser is "
              "in the [pasteurization steam] lines above.)")
    tb = report.get('tier_b_live_splice', {})
    if tb.get('achieved_y_top') is not None:
        print(f"\n  Tier B rectification: achieved y_top={tb['achieved_y_top']:.4f} "
              f"(target mass frac {_KUBIS_TARGET_Y_TOP_MASS}), "
              f"x_bot={tb['achieved_x_bot']:.6f} "
              f"(target {_KUBIS_TARGET_X_BOT_MASS})")
    if tb.get('condenser_Q_kJ_per_hr') is not None:
        Q = abs(tb['condenser_Q_kJ_per_hr'])
        ratio = Q / _LYND2017_REFERENCE_CONDENSER_DUTY_KJ_PER_HR
        print(f"  Tier B condenser duty: {Q:,.0f} kJ/hr "
              f"({ratio:.2f}x Lynd 2017 reference-case duty "
              f"{_LYND2017_REFERENCE_CONDENSER_DUTY_KJ_PER_HR:,.0f} kJ/hr)")
    past = tb.get('pasteurization') or {}
    if past.get('pasteurized_slurry_T_C') is not None:
        print(f"  Tier B pasteurization: slurry out T = "
              f"{past['pasteurized_slurry_T_C']:.1f} C "
              f"(target ~105 C), steam flow = "
              f"{past['required_steam_flow_kg_hr']:,.0f} kg/hr")
    print("=" * 70)

    return {
        'baseline_result': baseline_result,
        'wwt_splice_report': wwt_splice_report,
        'pellet_result': pellet_result,
        'tier_a_report': tier_a_report,
        'tier_b_result': tier_b_result,
        'report': report,
        'ethanol_MESP_gal_before_tier_a': ethanol_MESP_gal_before_tier_a,
        'ethanol_MESP_gal_after_full_scenario_ii': ethanol_MESP_gal_after,
    }


def print_kubis_wwt_fork_report_2024cost(pellet_price: float = None,
                                          run_tier_a_resimulate: bool = True,
                                          run_tier_b_resimulate: bool = True,
                                          use_two_feed_column: bool = False,
                                          apply_wwt_splice: bool = False,  # CHANGED 2026-12-14: was True
                                          save_to_excel: bool = True,
                                          output_dir=None):
    """
    Same house-style baseline report as
    print_kubis_wwt_fork_report() (the 2019$-basis original), for the
    2024 cost-year variant. Saves to a SEPARATE output directory
    ('corn_stover_2024cost_wwt_fork') so it never overwrites the 2019$
    original's Excel reports.
    """
    kwargs = {}
    if pellet_price is not None:
        kwargs['pellet_price'] = pellet_price

    result = solve_ethanol_only_mesp_with_kubis_wwt_fork_2024cost(
        run_tier_a_resimulate=run_tier_a_resimulate,
        run_tier_b_resimulate=run_tier_b_resimulate,
        use_two_feed_column=use_two_feed_column,
        apply_wwt_splice=apply_wwt_splice,
        **kwargs,
    )
    pellet_result = result['pellet_result']
    FE = pellet_result['F']
    tea = pellet_result['tea']
    corn_stover_stream = FE.stream.corn_stover
    pellet_bagged = pellet_result['pellet_streams']['pellet_bagged']
    tb = result['report'].get('tier_b_live_splice', {})
    wwt = result['wwt_splice_report']

    mesp_gal = result['ethanol_MESP_gal_after_full_scenario_ii']
    tier_b_ok = result['tier_b_result'].get('applied') and \
        result['tier_b_result'].get('resimulate_ok', True) is not False

    irr = tea.solve_IRR()
    payback = tea.TCI / (tea.sales - tea.AOC)

    print("\n" + "=" * 70)
    print("BASELINE REPORT -- Corn Stover Ethanol-Only, Kubis WWT fork "
          "(+ Tier A + live Tier B) -- 2024 COST-YEAR VARIANT")
    print("=" * 70)
    print(f"  Kubis WWT splice applied & resimulated OK: "
          f"{wwt.get('applied') and wwt.get('resimulate_ok', True) is not False}")
    print(f"  Tier B live splice applied & resimulated OK: {tier_b_ok}")
    if not tier_b_ok:
        print("  *** MESP below does NOT reflect a working Tier B splice ***")
    print(f"  Ethanol MESP:              ${mesp_gal:.3f}/gal")
    print(f"  Internal rate of return:   {irr * 100:.2f}%")
    print(f"  Payback period:            {payback:.2f} yr")
    print("=" * 70)
    print(f"  TCI:              ${tea.TCI:,.0f}")
    print(f"  AOC:              ${tea.AOC:,.0f}")
    print(f"  Sales:            ${tea.sales:,.0f}")
    print("=" * 70)
    print(f"  Corn stover price: ${corn_stover_stream.price:.5f}/kg "
          f"({corn_stover_stream.F_mass:,.0f} kg/hr)  [expect ~0.06173]")
    print(f"  Pellet price:      ${pellet_bagged.price:.5f}/kg "
          f"({pellet_bagged.F_mass:,.0f} kg/hr)  [expect ~0.21541 -- EIA "
          f"2024 export/utility-grade annual mean, see module docstring item 6]")
    print(f"  Electricity price: ${bst.settings.electricity_price:.5f}/kWh "
          f"[expect ~0.0813]")
    print(f"  CEPCI:             {bst.settings.CEPCI:.1f}  [expect 800.0]")
    print(f"  Natural gas price: ${FE.BT.natural_gas_price:.5f}/kg "
          f"[expect ~0.1099 -- see module docstring item 4 on where this "
          f"is and isn't set for cost_year='2024']")
    print("=" * 70)
    if tb.get('achieved_y_top') is not None:
        print(f"  Tier B y_top:      {tb['achieved_y_top']:.4f} (target 0.925)")
        print(f"  Tier B x_bot:      {tb['achieved_x_bot']:.6f} (target 0.0005)")
    print("=" * 70)

    # --- shared baseline record (added 2026-10-06; moved ahead of the diagnostics below
    # so it records the system exactly as solved). Reads the live objects only (no
    # simulate / solve_price / sampling, no random seed) and writes
    # baseline_record_<label>.json/.xlsx next to the other outputs when save_to_excel is
    # True. A failure here is printed with its traceback but never touches the results
    # above or the return value.
    if save_to_excel:
        try:
            from baseline_record import record_baseline
            _tier_b = result['tier_b_result']
            _rec_dir = Path(output_dir) if output_dir else (_CBP_BIOREFINERY / 'Output' / 'corn_stover_2024cost_wwt_fork')
            record_baseline(
                label=('ethanol_2024_' + ('wwt_splice' if wwt.get('applied') else 'full_wwt')
                      + ('_twofeed' if use_two_feed_column else '')),
                system=tea.system,
                tea=tea,
                out_dir=_rec_dir,
                flags={
                    'cost_year': '2024',
                    'wwt_splice_requested': bool(apply_wwt_splice),
                    'wwt_splice_applied': bool(wwt.get('applied')),
                    'wwt_resimulate_ok': wwt.get('resimulate_ok'),   # raw: True / False / None (not attempted)
                    'tier_a_resimulate_requested': bool(run_tier_a_resimulate),
                    'tier_b_resimulate_requested': bool(run_tier_b_resimulate),
                    'tier_b_applied': bool(_tier_b.get('applied')),
                    'tier_b_resimulate_ok': _tier_b.get('resimulate_ok'),   # raw: True / False / None (not attempted)
                    'tier_b_applied_and_ok': bool(tier_b_ok),
                    'pellet_scenario': True,
                    'build_etj': False,
                    'use_two_feed_column': bool(use_two_feed_column),
                },
                kpis={
                    'MESP_USD_per_gal': mesp_gal,
                    'MESP_before_splices_USD_per_gal': result['ethanol_MESP_gal_before_tier_a'],
                    'IRR': irr,
                    'payback_yr': payback,
                    'TCI_USD': tea.TCI,
                    'AOC_USD_per_yr': tea.AOC,
                    'sales_USD_per_yr': tea.sales,
                },
                script=__file__,
            )
        except Exception:
            import traceback
            traceback.print_exc()
            print("  NOTE: baseline_record failed (traceback above); the results printed "
                  "above are unaffected.")

    # --- MESP contribution breakdown + brine diagnostic (same as original) ---
    scenario_tag = 'fork_2024cost' if apply_wwt_splice else 'control_2024cost'
    effect_summary = None
    try:
        from mesp_contribution_report import (
            mesp_contribution_breakdown, report_brine_stream,
            wwt_effect_summary,
        )
        from parameters import ETHANOL_DENSITY_KGL, LITER_PER_GALLON
        ethanol_product = FE.stream.ethanol_product
        ethanol_density_kggal = LITER_PER_GALLON * ETHANOL_DENSITY_KGL
        mesp_contribution_breakdown(
            tea, ethanol_product, corn_stover_stream, ethanol_density_kggal,
            coproduct_streams=[pellet_bagged],
        )
        report_brine_stream(FE, operating_hours=tea.system.operating_hours)
        effect_summary = wwt_effect_summary(
            tea, ethanol_product, corn_stover_stream, ethanol_density_kggal,
            pellet_stream=pellet_bagged,
            label=f"{scenario_tag}: {'Kubis anaerobic-only WWT' if apply_wwt_splice else 'full NREL WWT (control)'} (2024 cost-year)",
        )
        gap_abs = mesp_gal - KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL
        gap_pct = gap_abs / KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL * 100
        print(f"\n  vs. Kubis's own reported Scenario II MESP, 2019$ basis "
              f"(${KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL:.2f}/gal): "
              f"{gap_abs:+.3f}/gal ({gap_pct:+.1f}%)  *** NOT an apples-to-"
              f"apples comparison -- different cost year on both sides; "
              f"shown for reference only, see module docstring ***")
    except Exception as e:
        print(f"  NOTE: MESP contribution / brine / effect-summary report "
              f"failed ({e!r}) -- this does not affect the MESP result "
              "above. NOTE: the brine diagnostic specifically no longer "
              "applies once the Kubis WWT splice removes S604 "
              "(ReverseOsmosis) -- expect this to fail or read zero after "
              "a successful splice, that is not itself a bug.")

    if save_to_excel:
        out_dir = Path(output_dir) if output_dir else (_CBP_BIOREFINERY / 'Output' / 'corn_stover_2024cost_wwt_fork')
        out_dir.mkdir(parents=True, exist_ok=True)
        try:
            xlsx_path = out_dir / f'ethanol_only_kubis_wwt_{scenario_tag}_report.xlsx'
            tea.save_report(str(xlsx_path))
            print(f"Full TEA report (Excel) saved: {xlsx_path}")
        except Exception as e:
            print(f"  NOTE: tea.save_report() Excel export failed ({e!r})")
        if effect_summary is not None:
            try:
                import json
                json_path = out_dir / f'wwt_effect_summary_{scenario_tag}.json'
                payload = dict(effect_summary)
                payload['scenario_tag'] = scenario_tag
                payload['apply_wwt_splice'] = apply_wwt_splice
                payload['tci_usd'] = float(payload['tci_usd'])
                json_path.write_text(json.dumps(payload, indent=2))
                print(f"WWT effect summary (JSON) saved: {json_path}")
            except Exception as e:
                print(f"  NOTE: wwt_effect_summary JSON export failed ({e!r})")


    return {
        'mesp_gal': mesp_gal, 'irr': irr, 'payback': payback,
        'tea': tea, 'result': result, 'tier_b_ok': tier_b_ok,
        'effect_summary': effect_summary, 'scenario_tag': scenario_tag,
    }


if __name__ == '__main__':
    import sys as _sys
    _use_two_feed = '--two-feed' in _sys.argv
    # CHANGED 2026-12-14: the full WWT train is now the default; --wwt-splice opts in to
    # the Kubis anaerobic-only splice (--no-wwt-splice is kept and changes nothing).
    _skip_wwt_splice = '--wwt-splice' not in _sys.argv
    if _use_two_feed:
        print("  [CLI] --two-feed flag set -- using the real two-feed "
              "RectificationColumn (opt-in, see its own docstring for "
              "the disclosed convergence risk).")
    if not _skip_wwt_splice:
        print("  [CLI] --wwt-splice flag set -- applying the Kubis "
              "anaerobic-only WWT splice.")
    result = print_kubis_wwt_fork_report_2024cost(
        use_two_feed_column=_use_two_feed,
        apply_wwt_splice=not _skip_wwt_splice,
    )
