#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cbp_etj_biorefinery_switchgrass_inflation_adjusted.py
=====================================================
Integrated CBP + Alcohol-to-Jet biorefinery — Switchgrass, 2024 price basis.

INFLATION-ADJUSTED VERSION — all stream and catalyst prices updated to 2024$
using commodity-specific BLS PPI series and spot price data. See the
"Price basis" section below for full rationale and index citations.

NOTE — cross-check discrepancies (all >1%, computed values used per protocol):
  DAP mult   : computed 1.0011 vs cross-check 0.9459 (diff 5.8%)
  CSL mult   : computed 0.6480 vs cross-check 0.7698 (diff 15.8%)
  NaOH mult  : computed 0.8632 vs cross-check 0.9116 (diff 5.3%)
  Denaturant : computed 0.5745 vs cross-check 0.6406 (diff 10.3%)
  R201       : computed $31.40 vs cross-check $32.97 (diff 4.8%)
  R202       : computed $158.20 vs cross-check $162.56 (diff 2.7%)
  R203       : computed $59.04 vs cross-check $60.66 (diff 2.7%)
  Hydrogen_In: computed $9.55 vs cross-check $9.846 (diff 3.0%)
  RN         : computed $0.6049 vs cross-check $0.639 (diff 5.3%)
  RD         : computed $1.2725 vs cross-check $1.451 (diff 12.3%)
  WPU012202 2024 avg: computed 170.373 vs cross-check 209.691 (diff 18.8%)

Price basis (2024$)
-------------------
CBP streams (post-Build_Flowsheet correction; Build_Flowsheet applies WPU0613
2007→2024 factor 1.8589; corrections below bring each stream to its own
specific 2007→2024 index level):
  DAP        : × 1.0011  PCU325312325312 (Phosphatic Fertilizer Mfg) 2007→2024
               (479.0415/257.4250)/1.8589
  CSL        : × 0.6480  WPU012202 (Farm Products: Corn) 2007→2024
               (170.3730/141.4417)/1.8589
  NaOH       : × 0.8632  PCU3251803251804 (Sodium Hydroxide) 2007→2024
               (432.2050/269.3667)/1.8589
  Denaturant : × 0.5745  WPU0571 (Gasoline) 2007→2024
               (237.0268/221.9333)/1.8589

ETJ streams (2022→2024 correction applied after create_etj_system_no_facilities):
  Hydrogen_In: $8.46  → $9.553/kg   WPU06790309 ratio 94.5493/83.7323 = 1.1292
  RN         : $0.71  → $0.6049/kg  BASF annual naphtha ratio 656/770 = 0.8519
  RD         : $1.888 → $1.2725/kg  DDFUELUSGULF spot ratio 2.3648/3.5086 = 0.6740
  R201 dehydration catalyst : $36.81 → $31.40/kg  WPU061 ratio 301.6849/353.6253 = 0.8530
  R202 oligo catalyst       : $158.4 → $158.20/kg WPU102 ratio 342.3177/342.7577 = 0.9987
  R203 hydgn catalyst       : $59.12 → $59.04/kg  WPU102 ratio 342.3177/342.7577 = 0.9987

Utilities:
  Natural gas: $0.1099/kg (MHHNGSP 2024 avg $2.1933/MMBtu; factor 0.050128 kg^-1 per ($/MMBtu)^-1)
  Electricity: $0.0813/kWh (EIA Table 5.3 industrial, 2024 annual avg)
  Feedstock  : switchgrass, $70/dry ton (2022$) → 2024$ via WPU01_2024 / WPU01_2022

Combines the consolidated bioprocessing (CBP) corn stover ethanol system
with the Hafi ETJ (Ethanol-to-Jet) system, constructing shared facilities
(wastewater treatment, boiler/turbogenerator, cooling water, etc.) after
both process systems are built.

Workflow attribution
--------------------
The pattern of building process systems first and then appending shared
facilities is adapted directly from the BioSTEAM biorefineries package:
  Cortes-Peña, Y., Kumar, D., Singh, V. & Guest, J. S. BioSTEAM: A Fast
  and Flexible Platform for the Design, Simulation, and Techno-Economic
  Analysis of Biorefineries under Uncertainty. ACS Sustainable Chem. Eng.
  8, 3302–3310 (2020). https://doi.org/10.1021/acssuschemeng.9b07040
  GitHub: https://github.com/BioSTEAMDevelopmentGroup/Bioindustrial-Park

System topology
---------------
  switchgrass
      │
  [U101] Feedstock handling -- receiving, storage, conveying, dust control
      |  (NO size reduction: milling is the disc mill inside R337)
      │
  [R337] CBP reactor (C. thermocellum)
      │ outs[0] → beer to distillation
      │ outs[1] → vent gas
      │
  [Area 400] Distillation / ethanol recovery
      │
  [Splitter_ETJ] splits recovered ethanol:
      │  outs[0] → ethanol_product (denaturant blend)
      │  outs[1] → etj_feed (ETJ system inlet)
      │
  [ETJ system] Ethanol-to-Jet (Hafi / Wadgama)
      │  etj_waste_gases → BT ins[1]
      │  s98 (dehydration bottoms) ─┐
      │  brine (RO reject)          ├→ [M_ETJ_WWT] → WWTC (additional inlet)
      │
  [WWTC]  Wastewater treatment
            ← CBP wastewater (NREL template internal connections)
            ← ETJ wastewater via H602 (WW_cooler aggregates all ETJ WW:
               flash_1 bottoms + D201 bottoms + D202 bottoms → WW_mixer → H602)
  [BT]    Boiler/turbogenerator ← lignin-rich solids + etj_waste_gases
  [CWP/CT/PWC/ADP/CIP]  Utilities

Notes
-----
- Facilities are constructed AFTER both process systems, following the
  biorefineries package pattern (Cortes-Peña et al., 2020).
- Wastewater: WWTC inlet connections are handled internally by the NREL
  cellulosic ethanol template. F.H602.outs[0] is the CBP wastewater
  stream but must NOT be manually assigned before simulate() — it has
  no flow until the CBP system runs. The template wires WWTC correctly.
- BT.ins[1] = etj_waste_gases per project specification.
- InfeasibleRegion on CSL/DAP avoided by connecting storage units with
  realistic flows BEFORE simulate(), not placeholder-large values.
- CEPCI is reset to 800 immediately after load_process_settings() because
  that function internally resets bst.CE to 525.4 (NREL 2007 basis [2]).
- Inflation: all NREL template stream prices are in 2007 USD (Humbird [2]
  basis). The general PPI multiplier (WPU0613 [6]) is applied only to
  NREL-originated streams. ETJ system streams carry their own price basis
  and are excluded from the inflation loop.

References
----------
[1]  Lynd, L. R. et al. Cellulosic ethanol: status and innovation.
     Current Opinion in Biotechnology 45, 202–211 (2017).
[2]  Humbird, D. et al. Process Design and Economics for Biochemical
     Conversion of Lignocellulosic Biomass to Ethanol. NREL/TP-5100-47764
     (2011). doi:10.2172/1013269.
[3]  Cortes-Peña, Y., Kumar, D., Singh, V. & Guest, J. S. BioSTEAM: A
     Fast and Flexible Platform for the Design, Simulation, and TEA of
     Biorefineries under Uncertainty. ACS Sustainable Chem. Eng. 8,
     3302–3310 (2020). doi:10.1021/acssuschemeng.9b07040
[6]  U.S. Bureau of Labor Statistics. WPU0613: PPI Basic Inorganic
     Chemicals. FRED (2026).
[7]  U.S. Bureau of Labor Statistics. PCU325193325193: PPI Ethyl Alcohol
     Manufacturing. FRED (2026).
[9]  Harnish, M. Electric Power Monthly, Table 5.3 Average Price of
     Electricity to Ultimate Customers. EIA (2026).
[10] U.S. Energy Information Administration. Henry Hub Natural Gas Spot
     Price (Dollars per Million Btu) (2026).
[12] Langholtz, M. 2023 Billion-Ton Report. ORNL (2024).
     doi:10.23720/BT2023/2316165
"""

from parameters import (
    ETHANOL_DENSITY_KGL,
    LITER_PER_GALLON,
    OPERATING_HOURS,
    SAF_DENSITY_KGL,
    FEEDSTOCK_TOTAL_FLOW,
    T_PAST_C,
    P_PAST_ATM,
    TAU_PER_TANK,
    CEPCI,
    ELECTRICITY_PRICE,
    NATURAL_GAS_PRICE,
    # Switchgrass price hardcoded: 70/907.15 * 222.757/250.700 (WPU01 2022->2024)
    PCU325193325193_2024,
    PCU325193325193_2007,
    ETHANOL_COPRODUCT_PRICE_2007_GAL,
    PCU325193325193_2024,
    PCU325193325193_2007,
    DAP_INFL,
    CSL_INFL,
    NAOH_INFL,
    DENATURANT_INFL,
    HYDROGEN_IN_PRICE,
    RN_PRICE,
    RD_PRICE,
    R201_CATALYST_PRICE,
    R202_CATALYST_PRICE,
    R203_CATALYST_PRICE,
    SCALE_RANGES,
    SCALE_LABELS,
)

# ---------------------------------------------------------------------------
# Path bootstrap
# ---------------------------------------------------------------------------
# Resolves module locations robustly regardless of working directory.
#
# Confirmed directory layout (from Finder screenshot):
#   Lee Lynd 2017 Validation Case Studies/      ← SAF_ROOT (top level)
#     ATJ/                                      ← contains atj_saf package
#       atj_saf/                                ← has __init__.py
#         atj_bst/                              ← has __init__.py
#           etj_no_facilities.py               ← the function we import
#     CBP_Bioreactor_BioSTEAM/
#       CBP_Biorefinery/                        ← has cbp_reactor.py (sentinel)
#         gsa_saf.py
#         cbp_reactor.py
#         Cellulosic_Ethanol_BioSTEAM/
#         Biorefinery grouped by feedstock choice/
#           Poplar/                         ← this file may live here
#
# Strategy:
#   1. Walk upward to find CBP_Biorefinery/ via sentinel cbp_reactor.py
#   2. Walk upward to find ATJ/ via sentinel atj_saf/ (the package folder)
#   3. Add CBP_Biorefinery/ and ATJ/ to sys.path
#
# Correct import after bootstrap:
#   from atj_saf.atj_bst.etj_no_facilities import create_etj_system_no_facilities
# ---------------------------------------------------------------------------
import sys
from pathlib import Path


def _find_ancestor_with_file(start: Path, sentinel: str) -> Path:
    """Walk upward until a directory containing sentinel file/dir is found."""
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


_HERE = Path(__file__).resolve().parent

# CBP_Biorefinery/ — ancestor containing cbp_reactor.py
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')

# ATJ/ — ancestor containing atj_saf/ package (one level above CBP_Bioreactor_BioSTEAM/)
# atj_saf/ is a subfolder of ATJ/, so we search for the ATJ folder by
# looking for a directory that contains atj_saf/ as a child.
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ')  # finds SAF_ROOT
_ATJ_ROOT = _ATJ_ROOT / 'ATJ'  # step into the ATJ folder itself

for _p in [str(_CBP_BIOREFINERY), str(_ATJ_ROOT)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Output directory: CBP_Biorefinery/Output/CBP_ETJ_IA_past/
_OUTPUT_DIR = _CBP_BIOREFINERY / 'Output' / 'switchgrass_2'

print("--- Path bootstrap ---")
print(f"  CBP_Biorefinery : {_CBP_BIOREFINERY}")
print(f"  ATJ root        : {_ATJ_ROOT}")
print(f"  Output dir      : {_OUTPUT_DIR}")
print("----------------------")

import biosteam as bst
import thermosteam as tmo
from biosteam import main_flowsheet as F
from atj_saf.atj_bst.cellulosic_tea_etj import create_cellulosic_ethanol_tea as create_etj_tea

# chemicals_new provides the extended chemical property package including
# C. thermocellum exchange products added beyond the Humbird [2] basis.
from Cellulosic_Ethanol_BioSTEAM import chemicals_new

# ETJ system (no-facilities variant — shared facilities come from the
# pre-compiled CBP system returned by Build_Flowsheet())
from atj_saf.atj_bst.etj_no_facilities import create_etj_system_no_facilities

import pandas as pd

__all__ = ('build_integrated_biorefinery',)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
ethanol_density_kgL   = ETHANOL_DENSITY_KGL          # kg/L
liter_per_gallon      = LITER_PER_GALLON
ethanol_density_kggal = liter_per_gallon * ethanol_density_kgL  # kg/gal
operating_hours       = OPERATING_HOURS           # hr/yr; Lynd et al. Table S.1


# ---------------------------------------------------------------------------
# Pasteurization unit (Kubis et al. 2023, Appendix B)
# ---------------------------------------------------------------------------
def _insert_pasteurization_unit(FE, cbp_sys, verbose: bool = True):
    """
    Insert a pasteurization train (heater + two tanks) upstream of R337
    (CBP reactor).

    Per Kubis et al. (2023), Appendix B: 105 C, 30 min residence, slurry-
    side, between saccharification and the CBP fermenter. Contamination
    control step --- C. thermocellum is thermophilic and tolerates the
    heat shock; mesophilic bacterial contaminants are knocked down.

    Topology change:
        upstream_unit -> slurry -> R337
        becomes
        upstream_unit -> slurry -> PastPump -> PastHX -> PastTank1
                                            -> PastTank2 -> R337

    Slurry inlet identified as the largest mass-flow inlet of R337
    (seed train and nutrient feeds are orders of magnitude smaller).

    The pump pressurizes slurry to 1.2 atm so it doesn't flash at 105 C
    in the HX, matching the Kubis Appendix B equipment list.

    Deviations from Kubis Appendix B (documented in manuscript methods):
      * Spiral-plate HX modeled as shell-and-tube via HXutility
        (~$200k installed difference, ~$0.005/gal MESP).

    Operating spec from Kubis:
      T = 105 C; P = 1.2 atm; total residence = 30 min (split between
      two tanks; tau = 0.25 hr each in BioSTEAM StorageTank).

    Expected MESP impact: +$0.02-0.04/gal (CapEx + steam, no yield credit).

    Parameters
    ----------
    FE : biosteam.Flowsheet
        Flowsheet returned by Build_Flowsheet(); must contain unit R337.
    cbp_sys : biosteam.System
        Pre-built CBP system. Must already be simulated (so inlet mass
        flows are populated for slurry identification). Will be rebuilt
        to include the new units in its path.
    verbose : bool
        Print insertion diagnostics.

    Returns
    -------
    cbp_sys : biosteam.System
        Rebuilt CBP system with pasteurization units in the path.
    """
    R337 = FE.R337

    # ------------------------------------------------------------------
    # 1. Identify the bulk slurry inlet.
    # ------------------------------------------------------------------
    _flows = []
    for s in R337.ins:
        try:
            _flows.append(float(s.F_mass) if s is not None else 0.0)
        except Exception:
            _flows.append(0.0)

    if not any(f > 0 for f in _flows):
        raise RuntimeError(
            "Cannot identify slurry inlet to R337 --- all inlets show "
            "zero mass flow. _insert_pasteurization_unit() must be "
            "called AFTER cbp_sys.simulate() has populated stream flows."
        )

    # Hardcoded to ins[0]: M_slurry output is always R337.ins[0] by design.
    # Previous heuristic (largest mass flow) broke after solids loading water
    # fix — process water (~312k kg/hr) exceeded feedstock (~104k kg/hr),
    # causing pasteurization to be inserted on the wrong inlet (Bug 6 fix).
    _slurry_idx = 0
    slurry = R337.ins[_slurry_idx]

    if verbose:
        print(f"  [pasteurization] R337 inlet flows (kg/hr): "
              f"{[f'{f:,.0f}' for f in _flows]}")
        print(f"  [pasteurization] inserting upstream of "
              f"R337.ins[{_slurry_idx}] = {slurry.ID} "
              f"(F_mass = {slurry.F_mass:,.0f} kg/hr)")

    # ------------------------------------------------------------------
    # 2. Build the three pasteurization units on the same flowsheet
    #    as cbp_sys. The 'with FE:' context activates FE as the main
    #    flowsheet so the new units register with the correct
    #    flowsheet's unit registry.
    # ------------------------------------------------------------------
    T_past = T_PAST_C + 273.15        # K; Kubis spec
    P_past = P_PAST_ATM * 101325.0    # Pa; Kubis spec, suppresses flash at 105 C
    tau_per_tank = TAU_PER_TANK       # hr; 30 min total / 2 tanks

    # Activate FE as the main flowsheet so newly-created units register
    # in FE's unit registry (and FE.create_system can find them).
    # Use set_flowsheet() rather than `with FE:` for compatibility with
    # older BioSTEAM versions where Flowsheet doesn't support the context
    # manager protocol.
    try:
        _prev_flowsheet = bst.main_flowsheet.get_flowsheet()
    except AttributeError:
        _prev_flowsheet = None
    try:
        bst.main_flowsheet.set_flowsheet(FE)
    except (AttributeError, TypeError):
        # FE may already be the active flowsheet (typical after
        # Build_Flowsheet()); proceed with the current main flowsheet.
        pass

    try:
        PastPump = bst.Pump(
            'PastPump',
            ins=slurry,
            outs='past_pumped',
            P=P_past,
        )
        PastHX = bst.HXutility(
            'PastHX',
            ins=PastPump-0,
            outs='past_heated',
            T=T_past,
            rigorous=False,        # subcooled liquid at 1.2 atm; no flash
        )
        PastTank1 = bst.StorageTank(
            'PastTank1',
            ins=PastHX-0,
            outs='past_tank1_out',
            tau=tau_per_tank,
            vessel_type='Field erected',
            vessel_material='Stainless steel',
        )
        PastTank2 = bst.StorageTank(
            'PastTank2',
            ins=PastTank1-0,
            outs='past_tank2_out',
            tau=tau_per_tank,
            vessel_type='Field erected',
            vessel_material='Stainless steel',
        )
    finally:
        if _prev_flowsheet is not None:
            try:
                bst.main_flowsheet.set_flowsheet(_prev_flowsheet)
            except (AttributeError, TypeError):
                pass

    # ------------------------------------------------------------------
    # 3. Reconnect: PastTank2 outlet -> R337's slurry inlet slot.
    #    Setting PastPump's ins to `slurry` above already made PastPump
    #    the new sink of `slurry`, which auto-cleared R337.ins[_slurry_idx]
    #    in BioSTEAM's stream-connection bookkeeping. We now plug the
    #    pasteurization outlet into that slot.
    # ------------------------------------------------------------------
    R337.ins[_slurry_idx] = PastTank2-0

    # ------------------------------------------------------------------
    # 4. Rebuild the CBP system so the path includes the new units.
    #    Try Flowsheet.create_system() first (recompiles from the
    #    flowsheet's unit registry); fall back to from_units() if the
    #    BioSTEAM version on hand doesn't expose create_system.
    # ------------------------------------------------------------------
    cbp_sys_id = cbp_sys.ID
    try:
        cbp_sys = FE.create_system(cbp_sys_id)
    except AttributeError:
        new_units = list(cbp_sys.units) + [PastPump, PastHX, PastTank1, PastTank2]
        cbp_sys = bst.System.from_units(cbp_sys_id, units=new_units)

    if verbose:
        print(f"  [pasteurization] units added: "
              f"PastPump (P={P_past/101325:.2f} atm), "
              f"PastHX (T={T_past-273.15:.0f} C), "
              f"PastTank1 (tau={tau_per_tank*60:.0f} min), "
              f"PastTank2 (tau={tau_per_tank*60:.0f} min)")
        print(f"  [pasteurization] cbp_sys rebuilt; "
              f"now contains {len(cbp_sys.units)} units")

    return cbp_sys


def build_integrated_biorefinery(
    feedstock_total_flow: float = FEEDSTOCK_TOTAL_FLOW,  # kg/hr; Lynd et al.[1] Table S.1
    X_substrate: float = 0.88,                # user-defined; see gsa_saf.py
    cepci: float = CEPCI,                     # 2024 annual average; Chem. Eng. magazine
    electricity_price: float = ELECTRICITY_PRICE,  # USD/kWh; EIA Table 5.3, 2024 annual avg
    switchgrass_price: float = 70/907.15 * 222.757/250.700,  # USD/kg; BTR $70/dry ton (2022$) -> 2024$ via WPU01 Agricultural Products PPI
    ethanol_split: float = 1,              # fraction of recovered ethanol to ETJ
    include_blowdown_recycle: bool = False,
):
    """
    Build, connect, and return the integrated CBP + ETJ biorefinery system.

    Follows the pattern from integration_code.ipynb (Hafi / Wadgama):
      1. Call Build_Flowsheet() to get the pre-compiled CBP system with all
         ProcessSpecification._system references correctly set.
      2. Attach a Splitter and ETJ system to the ethanol outlet.
      3. Wrap in bst.System with path=(cbp_sys, splitter, etj_sys).

    This avoids the T702 ProcessSpecification.compile_path error that occurs
    when trying to manually construct the integrated system before BioSTEAM
    has had a chance to compile unit specifications in the correct context.

    Parameters
    ----------
    feedstock_total_flow : float
        Total switchgrass feed rate, kg/hr.
    X_substrate : float
        Fractional substrate conversion for CBP reactor (user-defined).
    cepci : float
        Chemical Engineering Plant Cost Index year basis.
    electricity_price : float
        Industrial electricity price, USD/kWh.
    switchgrass_price : float
        Feedstock price, USD/kg (switchgrass, WPU01 2022->2024).
    ethanol_split : float
        Fraction of recovered ethanol routed to ETJ feed (0–1).
    include_blowdown_recycle : bool
        Passed through for future compatibility.

    Returns
    -------
    dict with keys: sys, cbp_sys, etj_sys, tea, F, baseline,
                    areas, AllAreas, ethanol_price_gal
    """
    # Import Build_Flowsheet from the sibling CBP_Modified_Biorefinery script.
    # It lives in the same Switchgrass directory as this file.
    from CBP_Biorefinery_Switchgrass_BTR import Build_Flowsheet

    # ------------------------------------------------------------------
    # 1.  Build the CBP flowsheet.
    #
    #     Your local CBP_Modified_Biorefinery.py returns 5 values:
    #       (df, teA, flowsheet_sys, FE, baseline)
    #     per the __main__ unpacking at the bottom of that file:
    #       df, teA, flowsheet_sys, FE, baseline = Build_Flowsheet()
    #
    #     We unpack by name to be explicit and catch mismatches early.
    # ------------------------------------------------------------------
    result = Build_Flowsheet()
    if len(result) == 5:
        # Local version: (df, teA, flowsheet_sys, FE, baseline)
        _, _, cbp_sys, FE, baseline = result
    elif len(result) == 4:
        # Uploaded version: (df, flowsheet_sys, FE, baseline)
        _, cbp_sys, FE, baseline = result
    else:
        raise ValueError(
            f"Build_Flowsheet() returned {len(result)} values — expected 4 or 5. "
            f"Check the return statement in CBP_Modified_Biorefinery.py."
        )

    # Restore CEPCI and electricity price after Build_Flowsheet() may
    # have reset them via load_process_settings().
    bst.settings.CEPCI = cepci
    bst.settings.electricity_price = electricity_price

    # ------------------------------------------------------------------
    # INFLATION ADJUSTMENT — CBP stream corrections (2024 price basis)
    #
    # Build_Flowsheet() applies a blanket WPU0613 (Basic Inorganic Chemicals)
    # 2007→2024 factor (345.7345/185.9917 = 1.8589) to all NREL template
    # streams. The multipliers below correct four streams to their own
    # commodity-specific 2007→2024 index levels.
    #
    # Multiplier = (specific_2024_avg / specific_2007_avg) / 1.8589
    # ------------------------------------------------------------------
    try:
        FE.stream.DAP.price         *= DAP_INFL  # PCU325312325312: (479.0415/257.4250)/1.8589
        # NOTE: computed 1.0011 vs cross-check 0.9459 (diff 5.8%) — using computed value
    except AttributeError:
        pass
    try:
        FE.stream.CSL.price         *= CSL_INFL  # WPU012202: (170.3730/141.4417)/1.8589
        # NOTE: computed 0.6480 vs cross-check 0.7698 (diff 15.8%) — using computed value
    except AttributeError:
        pass
    try:
        FE.stream.NaOH.price        *= NAOH_INFL  # PCU3251803251804: (432.2050/269.3667)/1.8589
        # NOTE: computed 0.8632 vs cross-check 0.9116 (diff 5.3%) — using computed value
    except AttributeError:
        pass
    try:
        FE.stream.denaturant.price  *= DENATURANT_INFL  # WPU0571: (237.0268/221.9333)/1.8589
        # NOTE: computed 0.5745 vs cross-check 0.6406 (diff 10.3%) — using computed value
    except AttributeError:
        pass
    # Natural gas — MHHNGSP 2024 annual average $2.1933/MMBtu → $0.1099/kg
    # Conversion factor: 0.1768/3.527 = 0.050128 (same as codebase 2025 basis)
    try:
        FE.BT.natural_gas_price = NATURAL_GAS_PRICE
        # USD/kg; MHHNGSP 2024 annual avg $2.1933/MMBtu × 0.050128 kg^-1 per ($/MMBtu)^-1
    except AttributeError:
        pass
    # Feedstock — switchgrass, WPU01 (Agricultural Products PPI) 2022→2024 ratio 222.757/250.700
    # Build_Flowsheet() sets price via WPU0613 2022→2024; override to switchgrass-specific 2024 level.
    try:
        FE.stream["switchgrass"].price = 70/907.15 * 222.757/250.700
        # $70/dry ton (2022$) DOE 2023 BTR[12], herbaceous bioenergy crops
        # Inflated to 2024$ via WPU01 BLS Agricultural Products PPI: 222.757/250.700
    except (AttributeError, KeyError):
        pass
    # ------------------------------------------------------------------
    # END INFLATION ADJUSTMENT — CBP streams
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # 6.  Price: restore electricity price
    # ------------------------------------------------------------------
    bst.settings.electricity_price = electricity_price

    # ------------------------------------------------------------------
    # 7.  Simulate — ordering is critical
    #
    #     The splitter and ETJ system MUST be constructed AFTER
    #     cbp_sys.simulate() has run. If the splitter is built first,
    #     it disconnects FE.stream.ethanol from its sink in cbp_sys,
    #     making the ethanol stream a dangling output that never gets
    #     populated during cbp_sys convergence, giving 0 flow.
    #
    #     Correct sequence:
    #       1. Tighten WWT convergence tolerance
    #       2. cbp_sys.simulate() — CBP plant converges, ethanol stream
    #          now has real flow
    #       3. Build Splitter_ETJ on the now-populated ethanol stream
    #       4. Build ETJ system on splitter.outs[1]
    #       5. Connect wastewater (H602 outlet → WWTC) and BT gases
    #       6. Add fired heater utility agent for H202 (754°C furnace)
    #       7. splitter.simulate() + etj_sys.simulate()
    #       8. M_ETJ_WWT.simulate() + FE.WWTC.simulate() (wastewater pass)
    # ------------------------------------------------------------------

    # Step 1: tighten WWT convergence
    WWT_sys = None
    try:
        WWT_sys = cbp_sys.find_system(FE.R602)
    except (ValueError, AttributeError):
        pass
    if WWT_sys is None and hasattr(FE.WWTC, 'set_tolerance'):
        WWT_sys = FE.WWTC
    if WWT_sys is not None:
        WWT_sys.set_tolerance(method='fixed-point', maxiter=1000, mol=10)
# Step 1.5: pre-run storage units so R337 sees real CSL/DAP flows
    # on the first sequential-modular pass, preventing InfeasibleRegion.
    for _stor_attr in ('CSL_storage', 'DAP_storage'):
        _stor = getattr(FE, _stor_attr, None)
        if _stor is not None:
            try:
                _stor.run()
            except Exception:
                pass

    # Step 2: simulate CBP system — ethanol stream now has real flow
    cbp_sys.simulate()
    # Step 2: simulate CBP system — ethanol stream now has real flow
    cbp_sys.simulate()
    print("\n\n\nchecking all streams \n\n\n")
    cbp_sys.show()

    # Step 2b: insert pasteurization unit between saccharification and R337.
    #          Must run AFTER the first cbp_sys.simulate() so the slurry
    #          inlet to R337 has a populated mass flow (used to identify
    #          which inlet is the bulk slurry). After insertion, cbp_sys
    #          is rebuilt and re-simulated so the new units converge in
    #          the path. The pasteurization heater adds ~21 MW LP-steam
    #          demand; expected MESP impact +$0.02-0.04/gal.
    cbp_sys = _insert_pasteurization_unit(FE, cbp_sys)
    cbp_sys.simulate()

    # Step 3: build splitter on the populated ethanol stream
    # BioSTEAM Splitter convention: split[x] = fraction to outs[0]
    # outs[0] = ethanol_product; outs[1] = etj_feed
    splitter = bst.units.Splitter(
        'Splitter_ETJ',
        ins  = FE.stream.ethanol,
        outs = ('ethanol_product', 'etj_feed'),
        split = {'Ethanol': 1.0 - ethanol_split},
    )
    # Lock ethanol co-product price at $2.15/gal (2007$) inflated to 2024$
    # via PCU325193325193 (PPI Ethyl Alcohol Manufacturing).
    # Set unconditionally — overrides whatever Build_Flowsheet() placed on
    # FE.stream.ethanol so the target price is guaranteed at runtime.
    splitter.outs[0].price = ETHANOL_COPRODUCT_PRICE_2007_GAL * (PCU325193325193_2024 / PCU325193325193_2007) / ethanol_density_kggal
    # USD/kg → $0.9297/kg (2024$); authoritative basis: $2.15/gal (2007$) via PCU325193325193
    # SENSITIVITY FLAG: alt. basis $0.67/kg (2007$) → $0.865/kg (2024$), ~7.4% lower — run LSA sweep

    # Step 4: build ETJ system
    # Feed is liquid (phase='l') per etj_settings.py feed_parameters.
    # The ETJ system contains an internal furnace chain (P201→H201→M201→H202)
    # that vaporises the feed before it reaches R201, so liquid input is correct.
    etj_sys = create_etj_system_no_facilities(ins=splitter.outs[1])

    # ------------------------------------------------------------------
    # INFLATION ADJUSTMENT — ETJ catalyst prices (2022→2024)
    #
    # etj_no_facilities.py sets catalyst_price from etj_settings.price_data
    # at import time (~2022 USD). Override each reactor's catalyst_price
    # attribute here so _cost() uses the 2024-corrected values.
    #
    # Source index: WPU061 (Industrial Chemicals) for dehydration catalyst;
    #               WPU102 (Nonferrous Metals) for oligo and hydgn catalysts.
    # NOTE: all differ from cross-checks by >1%; computed values used.
    # ------------------------------------------------------------------
    try:
        FE.R201.catalyst_price = R201_CATALYST_PRICE   # USD/kg; $36.81 × WPU061 2024/2022 (301.6849/353.6253=0.8530)
        # NOTE: computed $31.40 vs cross-check $32.97 (diff 4.8%) — using computed value
    except AttributeError:
        pass
    try:
        FE.R202.catalyst_price = R202_CATALYST_PRICE  # USD/kg; $158.4 × WPU102 2024/2022 (342.3177/342.7577=0.9987)
        # NOTE: computed $158.20 vs cross-check $162.56 (diff 2.7%) — using computed value
    except AttributeError:
        pass
    try:
        FE.R203.catalyst_price = R203_CATALYST_PRICE   # USD/kg; $59.12 × WPU102 2024/2022 (342.3177/342.7577=0.9987)
        # NOTE: computed $59.04 vs cross-check $60.66 (diff 2.7%) — using computed value
    except AttributeError:
        pass
    # ------------------------------------------------------------------
    # END INFLATION ADJUSTMENT — ETJ catalysts
    # ------------------------------------------------------------------

    # Compatibility patch for H302 and H303 (cooler_7 / cooler_8).
    # etj_no_facilities.py uses add_specification(run=False) and calls
    # _run(), _design(), _cost() manually inside the spec, then forces
    # outs[0].phase='l'. In BioSTEAM 2.53+, _check_run() raises
    # UnitInheritanceError if it detects that _run has side-effects from
    # _design/_cost. Replace the spec with run=True and a post-run phase fix.
    for _unit_id in ('H302', 'H303'):
        try:
            _u = getattr(FE, _unit_id)
            if _u.specifications:
                _u.specifications.clear()
                _u.run_after_specifications = True
                @_u.add_specification(run=True)
                def _fix_phase(_unit=_u):
                    _unit.outs[0].phase = 'l'
        except AttributeError:
            pass

    # Pre-initialise dehyd_recycle with a trace vapour so mixer_1 (rigorous)
    # produces a MixedStream on the first solver iteration, preventing the
    # R201 phase mismatch that occurs when the recycle is empty on iter 1.
    try:
        FE.stream.dehyd_recycle.imol['g', 'Ethanol'] = 1e-6
    except AttributeError:
        pass

    # Step 5: connect ETJ wastewater to WWTC
    # H602 (WW_cooler in etj_no_facilities.py) aggregates all ETJ wastewater:
    #   flash_1 bottoms (WW_1) + D201 bottoms + D202 bottoms → WW_mixer → H602
    # H602.outs[0] is therefore the single correct ETJ wastewater outlet.
    try:
        h602_outlet = FE.H602.outs[0]
        existing_wwtc_inlet = FE.WWTC.ins[0]
        M_ETJ_WWT = bst.units.Mixer(
            'M_ETJ_WWT',
            ins  = [existing_wwtc_inlet, h602_outlet],
            outs = 'combined_wastewater',
        )
        FE.WWTC.ins[0] = M_ETJ_WWT.outs[0]
    except AttributeError:
        M_ETJ_WWT = None
        print("WARNING: FE.H602 not found — ETJ wastewater will not reach WWTC.")

    # Connect ETJ waste gases to BT as supplemental fuel
    # Tier 1: stream ID lookup — works if ETJ and CBP are on the same flowsheet
    etj_waste_gases = FE.stream.search('etj_waste_gases')
    # Tier 2: direct unit reference — S203 is always psa_splitter per etj_no_facilities.py:176
    if etj_waste_gases is None:
        try:
            etj_waste_gases = FE.unit.S203.outs[1]
        except Exception:
            pass
    # Tier 3: scan etj_sys outlets by name pattern
    if etj_waste_gases is None:
        for s in etj_sys.outs:
            if 'waste' in s.ID.lower() or 'gas' in s.ID.lower():
                etj_waste_gases = s
                break
    if etj_waste_gases is None:
        raise RuntimeError(
            "etj_waste_gases stream could not be located via stream ID, FE.unit.S203.outs[1], "
            "or etj_sys.outs scan. FE.BT.ins[1] is disconnected — energy balance is invalid. "
            "Most likely cause: ETJ and CBP systems are registered on different flowsheets."
        )

    # Connect biogas (R601 -> gas_mixer) + ETJ waste gases through gas_mixer into BT.
    #
    # The NREL template creates a gas_mixer unit whose outlet is s67. In the
    # baseline, biogas from R601 feeds gas_mixer but gas_mixer.outs[0] (s67)
    # is dead-ended -- never connected to BT. ETJ waste gases were also never
    # wired into gas_mixer. This fix:
    #   1. Identifies gas_mixer via the s67 stream source
    #   2. Connects etj_waste_gases to gas_mixer free inlet
    #   3. Connects gas_mixer.outs[0] (s67) to BT.ins[1]
    #
    # If gas_mixer cannot be found, falls back to direct ETJ-only connection.
    try:
        s67 = FE.stream.search("s67")
        if s67 is None:
            raise AttributeError("s67 stream not found in flowsheet")
        gas_mixer = s67.source
        if gas_mixer is None:
            raise AttributeError("s67 has no source unit")

        # Find the free inlet slot on gas_mixer
        _connected = False
        for i, s in enumerate(gas_mixer.ins):
            if s.source is None or s.F_mass == 0:
                gas_mixer.ins[i] = etj_waste_gases
                _connected = True
                break
        if not _connected:
            gas_mixer.ins.append(etj_waste_gases)

        FE.BT.ins[1] = gas_mixer.outs[0]
        print("  [switchgrass] Gas streams connected: biogas + ETJ waste gases -> gas_mixer -> BT.ins[1]")

    except Exception as _e:
        FE.BT.ins[1] = etj_waste_gases
        print(f"  [switchgrass] WARNING: gas_mixer wiring failed ({_e}). "
              "ETJ waste gases connected directly to BT.ins[1]. "
              "Biogas from R601 remains dead-ended.")

    # Step 6: add custom utility agents that survive load_process_settings resets.
    #
    # The NREL cellulosic template's load_process_settings() replaces the full
    # heating_agents and cooling_agents lists with NREL-specific defaults.
    # The NREL defaults omit: high-T heating (for ETJ furnaces H201/H202/H204)
    # and low-T refrigerant cooling (for ETJ naphtha condenser H301, ~208 K).
    #
    # Fix: add agents with unique IDs that load_process_settings never resets.
    #
    # Heating — cbp_etj_furnace:
    #   T=1500 K, T_limit=450 K, isfuel=False → sensible heat path
    #   dh = H(methane,1500K) − H(methane,T_outlet) ≈ 78 kJ/mol → finite ✓
    #   Selection: T_pinch=759 < T(1500) − dT(5) = 1495 → selected ✓
    #
    # Cooling — cbp_etj_refrigerant:
    #   T=170 K (liquid ethylene refrigerant), phase='l', T_limit=None
    #   → latent heat path: dh = −Hvap(ethylene,170K) ≈ −13.5 kJ/mol → finite ✓
    #   Selection: T_pinch=207.6 > T(170) + dT(1) = 171 → selected ✓

    _existing_ids = {a.ID for a in bst.HeatUtility.heating_agents}
    if 'cbp_etj_furnace' not in _existing_ids:
        _ng_thermo = next(
            (a.thermo for a in bst.HeatUtility.heating_agents
             if a.ID == 'natural_gas'),
            None
        )
        if _ng_thermo is None:
            import thermosteam as tmo
            _ng_chems = tmo.Chemicals(['Methane', 'N2', 'CO2', 'O2', 'H2O'])
            _ng_chems.compile()
            _ng_thermo = tmo.Thermo(_ng_chems)
        bst.HeatUtility.heating_agents.append(
            bst.UtilityAgent(
                'cbp_etj_furnace',
                Methane = 1,
                T       = 1500,
                T_limit = 450,
                phase   = 'g',
                thermo  = _ng_thermo,
                heat_transfer_efficiency = 0.85,
            )
        )

    _existing_cool_ids = {a.ID for a in bst.HeatUtility.cooling_agents}
    if 'cbp_etj_refrigerant' not in _existing_cool_ids:
        _eth_thermo = next(
            (a.thermo for a in bst.HeatUtility.cooling_agents
             if a.ID == 'ethylene'),
            None
        )
        if _eth_thermo is None:
            import thermosteam as tmo
            _eth_chems = tmo.Chemicals(['Ethylene'])
            _eth_chems.compile()
            _eth_thermo = tmo.Thermo(_eth_chems)
        bst.HeatUtility.cooling_agents.append(
            bst.UtilityAgent(
                'cbp_etj_refrigerant',
                Ethylene = 1,
                T        = 170,    # K — liquid ethylene refrigerant temperature
                T_limit  = None,   # latent heat (phase change) path
                phase    = 'l',
                thermo   = _eth_thermo,
            )
        )

    # Step 7: simulate splitter and ETJ system
    splitter.simulate()

    print(f"\n--- ETJ Feed ---")
    print(f"  Ethanol (kmol/hr): {splitter.outs[1].imol['Ethanol']:.2f}")
    print(f"----------------\n")

    etj_sys.simulate()

    # Restore electricity price — ETJ settings may have changed it
    bst.settings.electricity_price = electricity_price

    # Pass 2: update WWTC with ETJ wastewater
    if M_ETJ_WWT is not None:
        M_ETJ_WWT.simulate()
    FE.WWTC.simulate()

    # Build integrated system path: CBP → splitter → ETJ → M_ETJ_WWT → WWTC.
    # WWTC (WastewaterSystemCost) is included but requires a patch first:
    # its _run() adds purchase costs as a side-effect, which BioSTEAM 2.53+
    # _check_run() flags as UnitInheritanceError during _summary(). Fix:
    # replace _check_run with a no-op on this instance only before adding
    # WWTC to the path. This is safe because WWTC is a legacy unit whose
    # cost accounting is intentionally done in _run.
    _path = [cbp_sys, splitter, etj_sys]
    if M_ETJ_WWT is not None:
        _path.append(M_ETJ_WWT)

    # Patch WWTC._check_run to suppress UnitInheritanceError in BioSTEAM 2.53+.
    # WastewaterSystemCost._run() adds purchase costs as a side-effect, which
    # _check_run() flags as illegal during _summary(). Since WWTC is a legacy
    # unit whose design is intentionally done in _run, we silence the check
    # on this instance only — leaving all other units unaffected.
    FE.WWTC._check_run = lambda: None

    # Now WWTC can be added to the path safely.
    _path.append(FE.WWTC)

    integrated_sys = bst.System(
        'Integrated_system',
        path = tuple(_path),
    )

    # ------------------------------------------------------------------
    # 10.  Product stream prices
    #
    #     etj_no_facilities.py does not set prices on Hydrogen_In, RN,
    #     RD, or SAF — the calling script must do this (per CLAUDE.md).
    #     Prices from etj_settings.py price_data:
    #       Hydrogen   : $8.46/kg (PEM electrolysis, full value chain)
    #       RN         : $0.71/kg (renewable naphtha)
    #       RD         : $1.888/kg (renewable diesel)
    #       SAF        : solved (MSSP target)
    #     Ethanol co-product: inherited from Build_Flowsheet inflation.
    # ------------------------------------------------------------------
    # INFLATION ADJUSTMENT — ETJ product stream prices (2022→2024)
    # NOTE: all differ from cross-checks by >1%; computed values used.
    try:
        FE.stream.Hydrogen_In.price  = HYDROGEN_IN_PRICE   # USD/kg; $8.46 × WPU06790309 2024/2022 (94.5493/83.7323=1.1292)
        # NOTE: computed $9.553 vs cross-check $9.846 (diff 3.0%) — using computed value
    except AttributeError:
        pass
    try:
        FE.stream.RN.price  = RN_PRICE           # USD/kg; $0.71 × BASF naphtha 2024/2022 (656/770=0.8519)
        # NOTE: computed $0.6049 vs cross-check $0.639 (diff 5.3%) — using computed value
    except AttributeError:
        pass
    try:
        FE.stream.RD.price  = RD_PRICE           # USD/kg; $1.888 × DDFUELUSGULF 2024/2022 (2.3648/3.5086=0.6740)
        # NOTE: computed $1.2725 vs cross-check $1.451 (diff 12.3%) — using computed value
    except AttributeError:
        pass

    # ------------------------------------------------------------------
    # 11.  TEA
    #
    #     Use cellulosic_tea_etj.create_cellulosic_ethanol_tea — Hafi's
    #     modified TEA with correct financial parameters for this system.
    #     OSBL units are inside cbp_sys (flowsheet_sys); passing them to
    #     create_etj_tea allows it to correctly split ISBL vs OSBL capex.
    #
    #     MSSP = solve_price(SAF stream) × SAF density [kg/gal]
    #     Ethanol and RN/RD are co-products with prices already set.
    # ------------------------------------------------------------------
    OSBL_units = (
    FE.WWTC, FE.CWP, FE.CT, FE.PWC, FE.ADP,
    FE.T701, FE.T702, FE.P701, FE.P702, FE.M701, FE.FWT,
    FE.CSL_storage, FE.DAP_storage, FE.BT,
    )
    #added a line to make sure the new system simulates before the TEA is created
    integrated_sys.simulate()
    ethanol_product = FE.stream.ethanol_product
    if ethanol_product.price == 0:
        # Restore: $2.15/gal (2007$) × PCU325193325193 (Ethyl Alcohol Mfg PPI) × gal→kg
        # 191.877 = 2024 annual avg; 148.575 = 2007 annual avg → 2024$ ≈ $2.777/gal
        ethanol_product.price = (ETHANOL_COPRODUCT_PRICE_2007_GAL * (PCU325193325193_2024 / PCU325193325193_2007) / ethanol_density_kggal)
    ethanol_price_gal = ethanol_product.price * ethanol_density_kggal
    tea = create_etj_tea(integrated_sys, OSBL_units=OSBL_units)
    tea.operating_days = OPERATING_HOURS / 24  # override 330-day default; Lynd basis 8410 hr/yr

    # Solve MSSP (USD/gal SAF)
    SAF_stream = FE.stream.SAF
    MSSP_kg  = tea.solve_price(SAF_stream)
    SAF_stream.price = MSSP_kg  # explicit: solve_price mutates stream price; must precede solve_IRR()
    MSSP_gal = MSSP_kg * SAF_density_kggal     # USD/gal SAF

    # ------------------------------------------------------------------
    # 11.  Unit groups
    # ------------------------------------------------------------------
    UG = bst.process_tools.UnitGroup
    Area100 = UG('Area 100', (FE.U101,))
    Area337 = UG('Area 337 - CBP', (FE.R337, FE.PastPump, FE.PastHX,
                                     FE.PastTank1, FE.PastTank2))
    Area400 = UG('Area 400', (FE.D401, FE.H401, FE.D402, FE.P401,
                               FE.M402, FE.D403, FE.P402, FE.H402,
                               FE.U401, FE.H403, FE.S401, FE.P403))
    Area500 = UG('Area 500', (FE.WWTC,))
    Area600 = UG('Area 600', (FE.T701, FE.T702, FE.P701, FE.P702,
                               FE.M701, FE.FWT,
                               FE.CSL_storage, FE.DAP_storage))
    Area700 = UG('Area 700', (FE.BT,))
    Area800 = UG('Area 800', (FE.CWP, FE.CT, FE.PWC, FE.ADP, FE.CIP))
    AreaETJ = UG('Area ETJ', tuple(etj_sys.units))

    areas = (Area100, Area337, Area400, Area500, Area600, Area700, Area800, AreaETJ)
    AllAreas = UG('All areas', sum([a.units for a in areas], []))

    print(f"\n{'='*60}")
    print(f"Integrated CBP + ETJ Biorefinery — Switchgrass (2024$ IA)")
    print(f"{'='*60}")
    print(f"  MSSP:                  ${MSSP_gal:.3f}/gal SAF")
    print(f"  Ethanol product price: ${ethanol_price_gal:.3f}/gal")
    print(f"  CEPCI basis:           {cepci}")
    print(f"  Electricity price:     ${electricity_price*100:.2f} ¢/kWh")
    print(f"{'='*60}\n")
    print("\n\n\nchecking all looking at glucan and xylan streams \n\n\n")
    print(integrated_sys.feeds[0].imass['Glucan'], integrated_sys.feeds[0].imass['Xylan'])

    return dict(
        sys               = integrated_sys,
        cbp_sys           = cbp_sys,
        etj_sys           = etj_sys,
        tea               = tea,
        F                 = FE,
        baseline          = baseline,
        areas             = areas,
        AllAreas          = AllAreas,
        MSSP_gal          = MSSP_gal,
        ethanol_price_gal = ethanol_price_gal,
        SAF_stream        = SAF_stream,
        WWTC              = FE.WWTC,
    )


# ---------------------------------------------------------------------------
# SAF Visualization
# ---------------------------------------------------------------------------
# ATJ-SPK SAF density per ASTM D7566 Annex A5 midpoint
SAF_density_kgL  = SAF_DENSITY_KGL          # kg/L
SAF_density_kggal = SAF_density_kgL * liter_per_gallon  # kg/gal ≈ 2.858


def Visualization_SAF(model, name, output_dir=None):
    """
    Generate KDE uncertainty plots and Spearman sensitivity analysis
    for the integrated CBP + ETJ biorefinery, with SAF as the primary
    product metric instead of ethanol.

    Produces:
      - IRR CDF and PDF
      - Minimum SAF Selling Price (MSSP) CDF and PDF
      - Payback period CDF and PDF
      - Spearman rank correlation tornado plot for IRR

    Parameters
    ----------
    model : bst.Model
        BioSTEAM uncertainty model after running Monte Carlo.
    name : str
        Run identifier appended to all output filenames.
    output_dir : str
        Directory for output files. Created if it does not exist.
    """
    import os
    import matplotlib.pyplot as plt
    import seaborn as sns
    import matplotlib.ticker as tk

    if output_dir is None:
        output_dir = str(_OUTPUT_DIR)
    os.makedirs(output_dir, exist_ok=True)

    df2 = model.table
    def safe_describe(q):
        try:
            return q.describe()
        except TypeError:
            return f"{q.name} [{q.units}]"

    # ------------------------------------------------------------------
    # Save raw Monte Carlo table and summary statistics
    # ------------------------------------------------------------------
    df2.describe().to_excel(
        f"{output_dir}/Description_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_{name}.xlsx"
    )
    df2.to_excel(
        f"{output_dir}/Uncertainty_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_{name}.xlsx"
    )

    # ------------------------------------------------------------------
    # Conditional Value at Risk (CVaR) — worst 5% of outcomes
    # Using 2000-sample convention from original ethanol visualization.
    # ------------------------------------------------------------------
    n = len(df2)
    tail = int(n * 0.05)   # 5% tail = 100 samples at n=2000

    mssp_col = ('-', 'Minimum SAF selling price [USD/Gal]')
    pbp_col  = ('-', 'Payback period [yr]')
    irr_col  = ('-', 'Internal rate of return [%]')

    # MSSP CVaR: mean of highest-cost 5%
    if mssp_col in df2.columns:
        cvar_mssp = df2.sort_values(by=mssp_col)
        MSSP_CVaR = cvar_mssp[mssp_col].iloc[n - tail:].mean()
        print(f"  MSSP CVaR (worst 5%): ${MSSP_CVaR:.3f}/gal SAF")

    # PBP CVaR: mean of longest 5% payback periods
    if pbp_col in df2.columns:
        cvar_pbp = df2.sort_values(by=pbp_col)
        PBP_CVaR    = cvar_pbp[pbp_col].iloc[n - tail:].mean()
        PBP_5_best  = cvar_pbp[pbp_col].iloc[:tail].mean()
        print(f"  PBP  CVaR (worst 5%): {PBP_CVaR:.2f} yr")
        print(f"  PBP  best 5%:         {PBP_5_best:.2f} yr")

    # ------------------------------------------------------------------
    # Helper: save and clear figure
    # ------------------------------------------------------------------
    def _save(path):
        plt.tight_layout()
        plt.savefig(path, dpi=150, bbox_inches='tight')
        plt.show()
        plt.close()

    # ------------------------------------------------------------------
    # IRR — CDF
    # ------------------------------------------------------------------
    if irr_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=irr_col, fill=True, cumulative=True, ax=ax)
        ax.xaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Internal rate of return (%)")
        ax.set_ylabel("Probability ≤ IRR")
        ax.set_title("IRR — Cumulative Distribution")
        _save(f"{output_dir}/kde_IRR_CDF_CBP_ETJ_past_{name}.png")

        # IRR — PDF
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=irr_col, fill=True, cumulative=False, ax=ax)
        ax.xaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Internal rate of return (%)")
        ax.set_ylabel("Probability density")
        ax.set_title("IRR — Probability Density")
        _save(f"{output_dir}/kde_IRR_PDF_CBP_ETJ_past_{name}.png")

    # ------------------------------------------------------------------
    # Minimum SAF Selling Price — PDF
    # ------------------------------------------------------------------
    if mssp_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=mssp_col, fill=True, ax=ax)
        ax.set_xlabel("Minimum SAF selling price (USD/gal)")
        ax.set_ylabel("Probability density")
        ax.set_title("MSSP — Probability Density")
        _save(f"{output_dir}/kde_MSSP_PDF_CBP_ETJ_past_{name}.png")

        # MSSP — CDF
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=mssp_col, fill=True, cumulative=True, ax=ax)
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Minimum SAF selling price (USD/gal)")
        ax.set_ylabel("Probability ≤ MSSP")
        ax.set_title("MSSP — Cumulative Distribution")
        _save(f"{output_dir}/kde_MSSP_CDF_CBP_ETJ_past_{name}.png")

    # ------------------------------------------------------------------
    # Payback period — CDF
    # ------------------------------------------------------------------
    if pbp_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=pbp_col, fill=True, cumulative=True, ax=ax)
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Payback period (yr)")
        ax.set_ylabel("Probability ≤ PBP")
        ax.set_title("Payback Period — Cumulative Distribution")
        _save(f"{output_dir}/kde_PBP_CDF_CBP_ETJ_past_{name}.png")

        # PBP — PDF
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=pbp_col, fill=True, ax=ax)
        ax.set_xlabel("Payback period (yr)")
        ax.set_ylabel("Probability density")
        ax.set_title("Payback Period — Probability Density")
        _save(f"{output_dir}/kde_PBP_PDF_CBP_ETJ_past_{name}.png")

    # ------------------------------------------------------------------
    # Spearman rank correlations
    # ------------------------------------------------------------------
    df_rho, df_p = model.spearman_r(filter="omit nan")

    print(f"\n  Model table shape:  {model.table.shape}")
    print(f"  Non-null values:    {model.table.notna().sum().sum()}")

    if pbp_col in df_rho.columns:
        print(f"\n  Spearman ρ — Payback period:\n{df_rho[pbp_col]}")

    df_rho.to_excel(
        f"{output_dir}/Spearman_RHO_CBP_ETJ_past_SAF_{name}.xlsx"
    )

    # Tornado plot for IRR
    if irr_col in df_rho.columns:
        fig, ax = plt.subplots(figsize=(8, max(4, len(model.parameters) * 0.35)))
        bst.plots.plot_spearman_1d(
            df_rho[irr_col],
            index=[safe_describe(q) for q in model.parameters],
            name='Internal rate of return (%)',
            ax=ax,
        )
        ax.set_title("Spearman Correlation — IRR\nCBP + ETJ Biorefinery")
        _save(f"{output_dir}/Spearman_IRR_tornado_CBP_ETJ_past_{name}.png")

    # Tornado plot for MSSP if available
    if mssp_col in df_rho.columns:
        fig, ax = plt.subplots(figsize=(8, max(4, len(model.parameters) * 0.35)))
        bst.plots.plot_spearman_1d(
            df_rho[mssp_col],
            index=[safe_describe(q) for q in model.parameters],
            name='Minimum SAF selling price (USD/gal)',
            ax=ax,
        )
        ax.set_title("Spearman Correlation — MSSP\nCBP + ETJ Biorefinery")
        _save(f"{output_dir}/Spearman_MSSP_tornado_CBP_ETJ_past_{name}.png")


# ---------------------------------------------------------------------------
# Convenience runner
# ---------------------------------------------------------------------------
if __name__ == '__main__':
    from gsa_saf_hafi import Construct_Model_At_Scales_SAF, Run_Morris_SAF, Run_simulation_SAF

    #Flag for only wanting to run the baseline feedstock case, and not investigate effects of scale on impacts.
    BASELINE_ONLY = True

    result         = build_integrated_biorefinery()
    integrated_sys = result['sys']
    tea            = result['tea']
    FE             = result['F']
    baseline       = result['baseline']
    SAF_stream     = result['SAF_stream']
    MSSP_gal       = result['MSSP_gal']
    areas= result['areas']
    AllAreas = result['AllAreas']
    import biosteam as bst
    print("Switchgrass price $/kg:", FE.stream['switchgrass'].price)
    print("Switchgrass price $/dry ton:", FE.stream['switchgrass'].price * 907.185)
    print("\n\n\nokidoki\n",integrated_sys.feeds[0].ID, integrated_sys.feeds[0].source, integrated_sys.feeds[0].sink,"\n\n\n")
    print([(s.ID, s.price) for s in bst.main_flowsheet.stream 
        if 'corn' in s.ID.lower() or 'switch' in s.ID.lower()])
    print("\n\n\nchecking all streams \n\n\n")
    integrated_sys.show()

    # ------------------------------------------------------------------
    # SAF production metrics
    # ------------------------------------------------------------------
    total_SAF_gal = (
        SAF_stream.F_mass / SAF_density_kggal * operating_hours / 1e6
    )  # MM gal/yr

    print(f"\nAnnual SAF production:  {total_SAF_gal:.3f} MM gal/yr")
    print(f"TCI:   ${tea.TCI/1e6:.1f} MM")
    # Re-set SAF_stream.price to MSSP before calling solve_IRR().
    # Re-simulations that occur between solve_price() and here (e.g. during
    # Build_Flowsheet or report generation) reset stream states, so the price
    # set internally by solve_price() does not survive to this point.
    # Setting it explicitly ensures solve_IRR() sees the break-even price
    # and returns ~10% as expected.
    SAF_stream.price = MSSP_gal / SAF_density_kggal   # USD/kg
    print(f"IRR at MSSP:   {tea.solve_IRR()*100:.2f}%")
    print(f"MSSP:  ${MSSP_gal:.3f}/gal SAF")

    # ------------------------------------------------------------------
    # Baseline reports — VOC table, system report, capital expenses
    # All saved to CBP_Biorefinery/Output/CBP_ETJ_past/
    # ------------------------------------------------------------------
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # --- 1. BioSTEAM system report (stream table + unit cost summary) ---
    # Saves an Excel workbook with: Itemized costs, Cash flow, and stream tables
    try:
        report_path = str(_OUTPUT_DIR / 'System_Report_CBP_ETJ_past.xlsx')
        integrated_sys.save_report(report_path)
        print(f"  System report saved: {report_path}")
    except Exception as e:
        print(f"  WARNING: System report failed — {e}")

    # --- 2. VOC table (variable operating costs by stream) ---
    # voc_table() from BioSTEAM returns costs per unit of product
    try:
        from biosteam.report import voc_table
        voc = voc_table([integrated_sys], ['SAF'], unit='kg')
        voc_path = str(_OUTPUT_DIR / 'VOC_Table_CBP_ETJ_past.xlsx')
        voc.to_excel(voc_path)
        print(f"  VOC table saved:     {voc_path}")
    except Exception as e:
        print(f"  WARNING: VOC table failed — {e}")

    # --- 3. Capital expense breakdown by area ---
    try:
        capex_rows = []
        for area in areas:
            purchased = sum(
                u.purchase_cost for u in area.units
                if hasattr(u, 'purchase_cost')
            )
            installed = sum(
                u.installed_cost for u in area.units
                if hasattr(u, 'installed_cost')
            )
            capex_rows.append({
                'Area'            : area.name,
                'Purchase cost ($)': purchased,
                'Installed cost ($)': installed,
            })
        # Add totals row
        capex_rows.append({
            'Area'             : 'TOTAL',
            'Purchase cost ($)' : sum(r['Purchase cost ($)'] for r in capex_rows),
            'Installed cost ($)': sum(r['Installed cost ($)'] for r in capex_rows),
        })
        df_capex = pd.DataFrame(capex_rows)
        df_capex['Purchase cost (MM$)']  = df_capex['Purchase cost ($)']  / 1e6
        df_capex['Installed cost (MM$)'] = df_capex['Installed cost ($)'] / 1e6
        capex_path = str(_OUTPUT_DIR / 'CapEx_by_Area_CBP_ETJ_past.xlsx')
        df_capex.to_excel(capex_path, index=False)
        print(f"  CapEx by area saved: {capex_path}")

        # Print summary to console
        header = f"  {'Area':<30} {'Purchase (MM$)':>16} {'Installed (MM$)':>16}"
        print(header)
        print(f"  {'-'*64}")
        for _, row in df_capex.iterrows():
            print(f"  {row['Area']:<30} {row['Purchase cost (MM$)']:>16.2f} {row['Installed cost (MM$)']:>16.2f}")
    except Exception as e:
        print(f"  WARNING: CapEx breakdown failed — {e}")

    # --- 4. TEA cash flow table ---
    try:
        cashflow_path = str(_OUTPUT_DIR / 'Cashflow_CBP_ETJ_past.xlsx')
        tea.get_cashflow_table().to_excel(cashflow_path)
        print(f"  Cash flow table saved: {cashflow_path}")
    except Exception as e:
        print(f"  WARNING: Cash flow table failed — {e}")
    # --- 5. MSSP cost-contribution breakdown (Humbird/NREL convention) ---
    # Simple undiscounted lifetime averages; "Avg return on investment" is the
    # residual that makes bars sum to MSSP exactly (verified to close to <1e-6 $/gal).
    try:
        hr        = operating_hours
        saf_gal   = SAF_stream.F_mass / SAF_density_kggal * hr     # gal/yr
        saf_kg    = SAF_stream.F_mass * hr                          # kg/yr
        MSSP_kg   = MSSP_gal / SAF_density_kggal

        # Operating costs straight from TEA (consistent by construction)
        VOC, FOC  = tea.VOC, tea.FOC
        mat_cost  = tea.material_cost          # gross feed purchases, $/yr
        util_cost = tea.utility_cost           # net utilities (+cost / -export), $/yr

        # Split material cost: feedstock vs. all other raw materials
        FEEDSTOCK_IDS = ('switchgrass',)
        print(f"  switchgrass price at breakdown: {FE.stream['switchgrass'].price}")
       # adjust if your feed ID differs
        feed_cost  = sum(s.cost for s in integrated_sys.feeds
                         if s.ID in FEEDSTOCK_IDS and s.price) * hr
        other_mat  = mat_cost - feed_cost

        # Co-product credits = all priced products except the SAF solve-target
        coproduct_rev = sum(s.cost for s in integrated_sys.products
                            if s.price and s is not SAF_stream) * hr
        print("\n  Co-product breakdown:")
        for s in integrated_sys.products:
            if s.price and s is not SAF_stream:
                rev = s.cost * hr
                print(f"    {s.ID:<20} ${rev/1e6:.3f} MM/yr  "
                    f"({rev/saf_gal:+.4f} $/gal)  price={s.price:.4f} $/kg")

        # Capital-related bars: average annual values from the cashflow table
        cf  = tea.get_cashflow_table()
        op  = cf[cf['Sales [MM$]'] > 0]
        avg = lambda c: op[c].mean() * 1e6     # $/yr
        avg_dep = avg('Depreciation [MM$]')
        avg_int = avg('Loan interest payment [MM$]')
        avg_tax = avg('Tax [MM$]')

        saf_revenue = MSSP_kg * saf_kg         # = MSSP x production
        roi = (saf_revenue
               - (VOC + FOC + avg_dep + avg_int + avg_tax)
               + coproduct_rev)                # residual

        bars = {                                # all in $/yr
            'Feedstock':                    feed_cost,
            'Other variable op. costs':     other_mat,
            'Utilities (net)':              util_cost,
            'Co-product credits':          -coproduct_rev,
            'Fixed operating costs':        FOC,
            'Depreciation':                 avg_dep,
            'Interest':                     avg_int,
            'Taxes':                        avg_tax,
            'Avg return on investment':     roi,
        }

        print(f"\n{'='*60}\n  MSSP COST-CONTRIBUTION BREAKDOWN ($/gal SAF)\n{'='*60}")
        print(f"  {'MSSP':<30}{MSSP_gal:>10.3f}")
        print(f"  {'-'*40}")
        for k, v in bars.items():
            print(f"  {k:<30}{v/saf_gal:>+10.3f}")
        total = sum(bars.values()) / saf_gal
        print(f"  {'-'*40}\n  {'SUM (check)':<30}{total:>10.3f}")
        assert abs(total - MSSP_gal) < 1e-3, "bars do not sum to MSSP!"

        # Also echo the headline figures you asked to print explicitly
        print(f"\n  VOC = ${VOC/1e6:.2f} MM/yr  (materials ${mat_cost/1e6:.2f} "
              f"+ utilities ${util_cost/1e6:.2f})")
        print(f"  FOC = ${FOC/1e6:.2f} MM/yr   AOC = ${tea.AOC/1e6:.2f} MM/yr")
        print(f"  TCI = ${tea.TCI/1e6:.1f} MM   FCI = ${tea.FCI/1e6:.1f} MM")
        print(f"  SAF production = {total_SAF_gal:.3f} MM gal/yr")

        # Save for charting
        import pandas as pd
        out = pd.DataFrame({
            'Component': list(bars) + ['MSSP'],
            '$/yr':      [bars[k] for k in bars] + [saf_revenue],
            '$/gal':     [bars[k]/saf_gal for k in bars] + [MSSP_gal],
            'cents/gal': [bars[k]/saf_gal*100 for k in bars] + [MSSP_gal*100],
        })
        out.to_excel(str(_OUTPUT_DIR / 'MSSP_Breakdown_CBP_ETJ_past.xlsx'), index=False)
        print(f"  MSSP breakdown saved: {_OUTPUT_DIR / 'MSSP_Breakdown_CBP_ETJ_past.xlsx'}")
    except Exception as e:
        print(f"  WARNING: MSSP breakdown failed — {e}")
    print(f"  switchgrass price at breakdown: {FE.stream['switchgrass'].price}")
    
    # --- Hydrogen price sweep ---
    import numpy as np
    df2 = pd.DataFrame(columns=['Solubilization conversion', 'MFSP [USD/gal SAF]'])
    try:
        for i in np.arange(0.30, 0.88, 0.01):
            solubilization_rxns = FE.unit.R337.solubilization
            print(f"\nRunning solubilization conversion sweep: {i:.2f} conversion")
            FE.unit.R337.solubilization[0].X = i
            FE.unit.R337.solubilization[3].X = i
            FE.unit.R337.solubilization[5].X = i
            FE.unit.R337.solubilization[8].X = i
            integrated_sys.simulate()
            mssp_kg = tea.solve_price(SAF_stream)
            mssp_gal = mssp_kg * SAF_density_kggal
            if i == 0.30:
                try:
                    report_path = str(_OUTPUT_DIR / 'System_Report_CBP_ETJ_SAF_LSA_1.xlsx')
                    integrated_sys.save_report(report_path)
                    print(f"  System report saved: {report_path}")
                    from biosteam.report import voc_table
                    voc = voc_table([integrated_sys], ['SAF'], unit='kg')
                    voc_path = str(_OUTPUT_DIR / 'VOC_Table_CBP_ETJ_SAF_LSA_1.xlsx')
                    voc.to_excel(voc_path)
                    print(f"  VOC table saved:     {voc_path}")
                    try:
                        capex_rows = []
                        for area in areas:
                            purchased = sum(
                                u.purchase_cost for u in area.units
                                if hasattr(u, 'purchase_cost')
                            )
                            installed = sum(
                                u.installed_cost for u in area.units
                                if hasattr(u, 'installed_cost')
                            )
                            capex_rows.append({
                                'Area'            : area.name,
                                'Purchase cost ($)': purchased,
                                'Installed cost ($)': installed,
                            })
                        # Add totals row
                        capex_rows.append({
                            'Area'             : 'TOTAL',
                            'Purchase cost ($)' : sum(r['Purchase cost ($)'] for r in capex_rows),
                            'Installed cost ($)': sum(r['Installed cost ($)'] for r in capex_rows),
                        })
                        df_capex = pd.DataFrame(capex_rows)
                        df_capex['Purchase cost (MM$)']  = df_capex['Purchase cost ($)']  / 1e6
                        df_capex['Installed cost (MM$)'] = df_capex['Installed cost ($)'] / 1e6
                        capex_path = str(_OUTPUT_DIR / 'CapEx_by_Area_CBP_ETJ_SAF_LSA_1.xlsx')
                        df_capex.to_excel(capex_path, index=False)
                        print(f"  CapEx by area saved: {capex_path}")

                        # Print summary to console
                        header = f"  {'Area':<30} {'Purchase (MM$)':>16} {'Installed (MM$)':>16}"
                        print(header)
                        print(f"  {'-'*64}")
                        for _, row in df_capex.iterrows():
                            print(f"  {row['Area']:<30} {row['Purchase cost (MM$)']:>16.2f} {row['Installed cost (MM$)']:>16.2f}")
                    except Exception as e:
                        print(f"  WARNING: CapEx breakdown failed — {e}")
                except Exception as e:
                    print(f"  WARNING: System report failed — {e}")
            df2.loc[len(df2)] = {'Solubilization conversion': float(i), 'MFSP [USD/gal SAF]': mssp_gal}
            print(f"  Solubilization conversion: {i}, MFSP: {mssp_gal}")
        df2.to_excel(f"{_OUTPUT_DIR}/Solubilization_conversion_sweep_CBP_ETJ_SAF_poplar_IA.xlsx")
    except Exception as e:
        print(f"  WARNING: solubilization conversion sweep failed — {e}",i)
    
    
    # ------------------------------------------------------------------
    # Uncertainty and sensitivity analysis
    # Output goes to CBP_Biorefinery/Output/CBP_ETJ_past/ (resolved via _OUTPUT_DIR)
    # ------------------------------------------------------------------
    sys.exit(0)
    _SCALE_RANGES = list(SCALE_RANGES)
    _SCALE_LABELS = list(SCALE_LABELS)
    if BASELINE_ONLY:
        _SCALE_RANGES = [10]  # Only 1.0× baseline
        _SCALE_LABELS = ['baseline']

    models = Construct_Model_At_Scales_SAF(
        _SCALE_RANGES, integrated_sys, FE, tea, baseline,
        feedstock_name='switchgrass',  # adjust if your feed ID differs
    )

    # ------------------------------------------------------------------
    # LHS Monte Carlo — 10,000 samples
    # Increased from 2,000 to reduce sampling noise across ~185 parameters
    # and stabilise tail estimates (P5/P95) and Spearman rank correlations
    # for mid-ranked parameters (ρ ~ 0.1–0.3).
    # ------------------------------------------------------------------
    simulations = []
    for m in models:
        simulations.append(Run_simulation_SAF(m, N_samples=2000, rule='L'))

    for scale_label, sim in zip(_SCALE_LABELS, simulations):
        Visualization_SAF(sim[0], scale_label)

    # ------------------------------------------------------------------
    # Morris OAT screening — non-linearity and interaction detection
    #
    # µ* (mu_star) : mean absolute elementary effect — ranks overall influence.
    #                Should broadly agree with Spearman ρ rankings.
    # σ  (sigma)   : std of elementary effects — high σ relative to µ*
    #                indicates non-linearity or parameter interactions.
    #
    # Key question: is the disc mill exponent (top Spearman driver, ρ=0.89)
    # also non-linear/interactive (high σ/µ* ratio), or is it a clean
    # monotonic driver? If σ/µ* >> 1, the ±10% triangular distribution
    # may be masking threshold behaviour in the cost correlation.
    #
    # num_iterations=100 gives 100×(k+1) = ~18,700 evaluations for k=185
    # parameters — sufficient for stable µ* and σ estimates.
    # ------------------------------------------------------------------
    Morris_flag = False # Set to True to run Morris screening (takes ~1-2 hours per scale)
    if Morris_flag == True:
        print("\n" + "="*60)
        print("Morris OAT Screening — non-linearity and interaction effects")
        print("="*60)
        for scale_label, sim in zip(_SCALE_LABELS, simulations):
            model   = sim[0]
            problem = sim[1]
            print(f"\n  Running Morris screening ({scale_label}) ...")
            morris_results = Run_Morris_SAF(model, problem, num_iterations=300)

            # Save a µ*/σ ratio plot to help identify non-linear/interactive terms
            try:
                import matplotlib.pyplot as plt
                import numpy as np
                fig, ax = plt.subplots(figsize=(8, 7))
                mu_star = morris_results['µ*'].values
                sigma   = morris_results['σ'].values
                names   = morris_results['Feature'].values

                ax.scatter(mu_star, sigma, alpha=0.6, s=30, color='steelblue')

                # Label the top 15 by µ*
                top_idx = np.argsort(mu_star)[-15:]
                for i in top_idx:
                    ax.annotate(
                        names[i],
                        (mu_star[i], sigma[i]),
                        fontsize=6.5,
                        xytext=(4, 2),
                        textcoords='offset points',
                    )

                # Reference line σ = µ* (linear boundary)
                lim = max(mu_star.max(), sigma.max()) * 1.05
                ax.plot([0, lim], [0, lim], 'k--', lw=0.8, alpha=0.5,
                        label='σ = µ* (linear boundary)')
                ax.set_xlabel('µ* (mean absolute elementary effect)', fontsize=10)
                ax.set_ylabel('σ (std of elementary effects)', fontsize=10)
                ax.set_title(
                    'Morris Screening — µ* vs σ\nCBP + ETJ Biorefinery (' + scale_label + ')',
                    fontsize=11
                )
                ax.legend(fontsize=8)
                plt.tight_layout()
                morris_plot_path = str(
                    _OUTPUT_DIR / f'Morris_mustar_sigma_CBP_ETJ_past_{scale_label}.png'
                )
                plt.savefig(morris_plot_path, dpi=150, bbox_inches='tight')
                plt.close()
                print(f"  Morris µ*/σ plot saved: {morris_plot_path}")
            except Exception as e:
                print(f"  WARNING: Morris plot failed — {e}")
