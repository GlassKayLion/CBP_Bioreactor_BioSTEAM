#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cbp_etj_biorefinery_switchgrass_BTR_inflation_adjusted.py
==========================================================
Integrated CBP + Alcohol-to-Jet biorefinery — Switchgrass BTR, 2024 price basis.

INFLATION-ADJUSTED VERSION — all stream and catalyst prices updated to 2024$
using commodity-specific BLS PPI series and spot price data. See the
"Price basis" section below for full rationale and index citations.

Price basis (2024$)
-------------------
CBP streams (post-Build_Flowsheet correction; Build_Flowsheet applies WPU0613
2007→2024 factor 1.8589; corrections below bring each stream to its own
specific 2007→2024 index level):
  DAP        : × 1.0010  PCU325312325312 (Phosphatic Fertilizer Mfg) 2007→2024
               [NOTE: computed 1.0010 vs cross-check 0.9459; diff +5.8%; CSV value used]
  CSL        : × 0.6479  WPU012202 (Farm Products: Corn) 2007→2024
               [NOTE: computed 0.6479 vs cross-check 0.7698; diff -15.8%; CSV value used]
  NaOH       : × 0.8631  PCU3251803251804 (Sodium Hydroxide) 2007→2024
               [NOTE: computed 0.8631 vs cross-check 0.9116; diff -5.3%; CSV value used]
  Denaturant : × 0.5745  WPU0571 (Gasoline) 2007→2024
               [NOTE: computed 0.5745 vs cross-check 0.6406; diff -10.3%; CSV value used]

ETJ streams (2022→2024 correction applied after create_etj_system_no_facilities):
  Hydrogen_In: $8.46  → $9.5529/kg   WPU06790309 ratio 1.1292
               [NOTE: computed 9.5529 vs cross-check 9.846; diff -3.0%; CSV value used]
  RN         : $0.71  → $0.6049/kg   BASF annual naphtha ratio 0.8519
               [NOTE: computed 0.6049 vs cross-check 0.639; diff -5.3%; CSV value used]
  RD         : $1.888 → $1.2725/kg   DDFUELUSGULF spot ratio 0.6740
               [NOTE: computed 1.2725 vs cross-check 1.451; diff -12.3%; CSV value used]
  R201 dehydration catalyst : $36.81 → $31.40/kg  WPU061 ratio 0.8531
               [NOTE: computed 31.40 vs cross-check 32.97; diff -4.8%; CSV value used]
  R202 oligo catalyst       : $158.4 → $158.20/kg WPU102 ratio 0.9987
               [NOTE: computed 158.20 vs cross-check 162.56; diff -2.7%; CSV value used]
  R203 hydgn catalyst       : $59.12 → $59.04/kg  WPU102 ratio 0.9987
               [NOTE: computed 59.04 vs cross-check 60.66; diff -2.7%; CSV value used]

Utilities:
  Natural gas: $0.110/kg (2024 EIA; MHHNGSP 2024 avg $2.193/MMBtu → $0.1099/kg)
  Electricity: $0.0813/kWh (EIA Table 5.3, 2024 annual avg)
  Feedstock  : $70/dry ton (2022$) → WPU01 (BLS Agricultural Products PPI)
               2022→2024 ratio 0.8885 (222.757/250.700)

Combines the consolidated bioprocessing (CBP) switchgrass ethanol system
(CBP_Biorefinery_Switchgrass_BTR_C_therm_1.py) with the Hafi ETJ
(Ethanol-to-Jet) system, constructing shared facilities (wastewater
treatment, boiler/turbogenerator, cooling water, etc.) after both process
systems are built.

Feedstock
---------
Switchgrass, composition from INL Feedstock Composition Database [13]:
  Arabinan 1.31%, Galactan 1.14%, Glucan 28.39%, Xylan 17.39%,
  Protein 1.64%, Acetate 2.46%, Mannan 1.31%, Lignin 12.99%,
  Ash 1.50%, Extract 9.14%, Water 22.72%
Feedstock price: $70/dry ton (2022$) DOE 2023 Billion-Ton Report [12],
  herbaceous bioenergy crops scenario. Inflated to 2024$ via WPU01 BLS
  Agricultural Products PPI (222.757 / 250.700; 2022→2024 ratio 0.8885).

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
            ← ETJ wastewater via H602
  [BT]    Boiler/turbogenerator ← lignin-rich solids + etj_waste_gases
  [CWP/CT/PWC/ADP/CIP]  Utilities

Notes
-----
- Reaction-conversion normalization (Xylan/Xylose over-100% fix) is
  applied inside gsa_saf.Construct_Model_At_Scales_SAF() via a pre-_run()
  specification on R337. It does not need to be reproduced here.
- CEPCI is reset to 800 immediately after load_process_settings() because
  that function internally resets bst.CE to 525.4 (NREL 2007 basis [2]).
- All NREL template stream prices are in 2007 USD (Humbird [2] basis).
  The general PPI multiplier (WPU0613 [6]) is applied only to NREL-
  originated streams. ETJ system streams carry their own price basis.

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
[13] Idaho National Laboratory. Feedstock Supply and Logistics Database.
     INL Bioenergy Program (2023).
"""

# ---------------------------------------------------------------------------
# Path bootstrap
# ---------------------------------------------------------------------------
# Resolves module locations robustly regardless of working directory.
#
# Confirmed directory layout:
#   Lee Lynd 2017 Validation Case Studies/      ← SAF_ROOT (top level)
#     ATJ/                                      ← contains atj_saf package
#       atj_saf/                                ← has __init__.py
#         atj_bst/                              ← has __init__.py
#           etj_no_facilities.py
#     CBP_Bioreactor_BioSTEAM/
#       CBP_Biorefinery/                        ← has cbp_reactor.py (sentinel)
#         gsa_saf.py
#         cbp_reactor.py
#         Cellulosic_Ethanol_BioSTEAM/
#         Biorefinery grouped by feedstock choice/
#           Switchgrass/                        ← this file lives here
#             CBP_Biorefinery_Switchgrass_BTR_C_therm_1.py
#
# Strategy:
#   1. Walk upward to find CBP_Biorefinery/ via sentinel cbp_reactor.py
#   2. Walk upward to find ATJ/ via sentinel atj_saf/ (the package folder)
#   3. Add _HERE (Switchgrass/), CBP_Biorefinery/, and ATJ/ to sys.path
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

# ATJ/ — ancestor containing atj_saf/ package
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ')
_ATJ_ROOT = _ATJ_ROOT / 'ATJ'

# Add _HERE so CBP_Biorefinery_Switchgrass_BTR_C_therm_1.py is importable
# when this file is used as a library (not just as __main__).
for _p in [str(_HERE), str(_CBP_BIOREFINERY), str(_ATJ_ROOT)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Output directory: CBP_Biorefinery/Output/CBP_ETJ_Switchgrass_BTR_IA/
_OUTPUT_DIR = _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_Switchgrass_BTR_IA'

print("--- Path bootstrap ---")
print(f"  Feedstock dir   : {_HERE}")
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
ethanol_density_kgL   = 0.789          # kg/L
liter_per_gallon      = 3.78541
ethanol_density_kggal = liter_per_gallon * ethanol_density_kgL  # kg/gal
operating_hours       = 8410           # hr/yr; Lynd et al. Table S.1


def build_integrated_biorefinery(
    feedstock_total_flow: float = 104229.16,  # kg/hr; Lynd et al.[1] Table S.1
    X_substrate: float = 0.95,                # user-defined; see gsa_saf.py
    cepci: float = 800,                       # 2024 annual average; Chem. Eng. magazine
    electricity_price: float = 0.0813,         # USD/kWh; EIA Table 5.3, 2024 annual avg
    switchgrass_price: float = 70/907.15 * 222.757/250.700,  # USD/kg; BTR [12] $70/dry ton (2022$); WPU01 2022→2024
    # Inflated to 2024$ via WPU01 BLS Agricultural Products PPI:
    # 222.757 = WPU01 2024 annual avg; 250.700 = WPU01 2022 annual avg
    ethanol_split: float = 0.50,              # fraction of recovered ethanol to ETJ
    include_blowdown_recycle: bool = False,
):
    """
    Build, connect, and return the integrated CBP + ETJ biorefinery system
    for the switchgrass BTR feedstock scenario.

    Follows the pattern from integration_code.ipynb (Hafi / Wadgama):
      1. Call Build_Flowsheet() (from CBP_Biorefinery_Switchgrass_BTR_C_therm_1)
         to get the pre-compiled CBP system.
      2. Attach a Splitter and ETJ system to the ethanol outlet.
      3. Wrap in bst.System with path=(cbp_sys, splitter, etj_sys).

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
        Feedstock price, USD/kg. Default: BTR 2022$ $70/dry ton inflated
        to 2024$ via WPU01.
    ethanol_split : float
        Fraction of recovered ethanol routed to ETJ feed (0–1).
    include_blowdown_recycle : bool
        Passed through for future compatibility.

    Returns
    -------
    dict with keys: sys, cbp_sys, etj_sys, tea, F, baseline,
                    areas, AllAreas, ethanol_price_gal
    """
    from CBP_Biorefinery_Switchgrass_BTR_C_therm_1 import Build_Flowsheet

    result = Build_Flowsheet()
    if len(result) == 5:
        _, _, cbp_sys, FE, baseline = result
    elif len(result) == 4:
        _, cbp_sys, FE, baseline = result
    else:
        raise ValueError(
            f"Build_Flowsheet() returned {len(result)} values — expected 4 or 5. "
            f"Check the return statement in CBP_Biorefinery_Switchgrass_BTR_C_therm_1.py."
        )

    # Restore CEPCI and electricity price after Build_Flowsheet() may
    # have reset them via load_process_settings().
    bst.settings.CEPCI = cepci
    bst.settings.electricity_price = electricity_price

    # ------------------------------------------------------------------
    # INFLATION ADJUSTMENT — CBP stream corrections (2024 price basis)
    #
    # Build_Flowsheet() applies a blanket WPU0613 (Basic Inorganic Chemicals)
    # 2007→2024 factor (345.7801/185.9917 = 1.8591) to all NREL template
    # streams. The multipliers below correct four streams to their own
    # commodity-specific 2007→2024 index levels.
    #
    # Multiplier = (specific_2024_avg / specific_2007_avg) / 1.8589
    #
    # NOTE: All multipliers below differ from their provided cross-checks by
    # more than 1%. Computed values from CSV data are used per protocol.
    # ------------------------------------------------------------------
    try:
        # PCU325312325312: (479.0415/257.4250) / 1.8591 = 1.0010
        # [computed 1.0010 vs cross-check 0.9459; diff +5.8%; CSV value used]
        FE.stream.DAP.price         *= 1.0010
    except AttributeError:
        pass
    try:
        # WPU012202 corn: (170.3730/141.4417) / 1.8591 = 0.6479
        # [computed 0.6479 vs cross-check 0.7698; diff -15.8%; CSV value used]
        FE.stream.CSL.price         *= 0.6479
    except AttributeError:
        pass
    try:
        # PCU3251803251804: (432.2050/269.3667) / 1.8591 = 0.8631
        # [computed 0.8631 vs cross-check 0.9116; diff -5.3%; CSV value used]
        FE.stream.NaOH.price        *= 0.8631
    except AttributeError:
        pass
    try:
        # WPU0571 gasoline: (237.0268/221.9333) / 1.8591 = 0.5745
        # [computed 0.5745 vs cross-check 0.6406; diff -10.3%; CSV value used]
        FE.stream.denaturant.price  *= 0.5745
    except AttributeError:
        pass
    # Natural gas — MHHNGSP 2024 annual average $2.193/MMBtu → $0.1099/kg
    # Uses same $/MMBtu → $/kg conversion as 2025 case (0.1768/3.527 = 0.05013).
    try:
        FE.BT.natural_gas_price = 0.110
    except AttributeError:
        pass
    # Feedstock — switchgrass, WPU01 (BLS Agricultural Products PPI) 2022→2024
    # 222.757 = WPU01 2024 annual avg (>100 series); 250.700 = WPU01 2022 annual avg
    try:
        FE.stream["switchgrass"].price = 70/907.15 * 222.757/250.700
    except (AttributeError, KeyError):
        pass
    # ------------------------------------------------------------------
    # END INFLATION ADJUSTMENT — CBP streams
    # ------------------------------------------------------------------

    bst.settings.electricity_price = electricity_price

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

    # Step 2: simulate CBP system — ethanol stream now has real flow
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
    splitter.outs[0].price = 2.15 * (191.877 / 148.575) / ethanol_density_kggal
    # USD/kg → $0.9297/kg (2024$); authoritative basis: $2.15/gal (2007$) via PCU325193325193
    # SENSITIVITY FLAG: alt. basis $0.67/kg (2007$) → $0.865/kg (2024$), ~7.4% lower — run LSA sweep

    # Step 4: build ETJ system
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
    # WPU061: 2022 avg=353.6253, 2024 avg=301.6849, ratio=0.8531
    # WPU102: 2022 avg=342.7577, 2024 avg=342.3177, ratio=0.9987
    # ------------------------------------------------------------------
    try:
        # $36.81 × WPU061 ratio 0.8531 = $31.40/kg
        # [computed 31.40 vs cross-check 32.97; diff -4.8%; CSV value used]
        FE.R201.catalyst_price = 31.40   # USD/kg; $36.81 × WPU061 2024/2022 ratio 0.8531
    except AttributeError:
        pass
    try:
        # $158.4 × WPU102 ratio 0.9987 = $158.20/kg
        # [computed 158.20 vs cross-check 162.56; diff -2.7%; CSV value used]
        FE.R202.catalyst_price = 158.20  # USD/kg; $158.4 × WPU102 2024/2022 ratio 0.9987
    except AttributeError:
        pass
    try:
        # $59.12 × WPU102 ratio 0.9987 = $59.04/kg
        # [computed 59.04 vs cross-check 60.66; diff -2.7%; CSV value used]
        FE.R203.catalyst_price = 59.04   # USD/kg; $59.12 × WPU102 2024/2022 ratio 0.9987
    except AttributeError:
        pass
    # ------------------------------------------------------------------
    # END INFLATION ADJUSTMENT — ETJ catalysts
    # ------------------------------------------------------------------

    # Compatibility patch for H302 and H303 (cooler_7 / cooler_8).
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
    # produces a MixedStream on the first solver iteration.
    try:
        FE.stream.dehyd_recycle.imol['g', 'Ethanol'] = 1e-6
    except AttributeError:
        pass

    # Step 5: connect ETJ wastewater to WWTC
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
    # Tier 1: stream ID lookup — works if ETJ and CBP share the same flowsheet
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
            "etj_waste_gases stream could not be located via stream ID, "
            "FE.unit.S203.outs[1], or etj_sys.outs scan. "
            "FE.BT.ins[1] is disconnected — energy balance is invalid. "
            "Most likely cause: ETJ and CBP systems are registered on "
            "different flowsheets."
        )
    FE.BT.ins[1] = etj_waste_gases

    # Step 6: add custom utility agents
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
                T        = 170,
                T_limit  = None,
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

    _path = [cbp_sys, splitter, etj_sys]
    if M_ETJ_WWT is not None:
        _path.append(M_ETJ_WWT)

    FE.WWTC._check_run = lambda: None
    _path.append(FE.WWTC)

    integrated_sys = bst.System(
        'Integrated_system',
        path = tuple(_path),
    )

    # ------------------------------------------------------------------
    # Product stream prices
    # ------------------------------------------------------------------
    # INFLATION ADJUSTMENT — ETJ product stream prices (2022→2024)
    try:
        # WPU06790309: 2022 avg=83.7323, 2024 avg=94.5493, ratio=1.1292
        # [computed 9.5529 vs cross-check 9.846; diff -3.0%; CSV value used]
        FE.stream.Hydrogen_In.price  = 9.5529  # USD/kg; $8.46 × WPU06790309 2024/2022 ratio 1.1292
    except AttributeError:
        pass
    try:
        # BASF naphtha: 2022=$770/MT, 2024=$656/MT, ratio=0.8519
        # [computed 0.6049 vs cross-check 0.639; diff -5.3%; CSV value used]
        FE.stream.RN.price  = 0.6049           # USD/kg; $0.71 × BASF naphtha 2024/2022 ratio 0.8519
    except AttributeError:
        pass
    try:
        # DDFUELUSGULF: 2022 avg=$3.5086/gal, 2024 avg=$2.3648/gal, ratio=0.6740
        # [computed 1.2725 vs cross-check 1.451; diff -12.3%; CSV value used]
        FE.stream.RD.price  = 1.2725           # USD/kg; $1.888 × DDFUELUSGULF 2024/2022 ratio 0.6740
    except AttributeError:
        pass

    # ------------------------------------------------------------------
    # TEA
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
        ethanol_product.price = (2.15 * (191.877 / 148.575) / ethanol_density_kggal)
    ethanol_price_gal = ethanol_product.price * ethanol_density_kggal
    tea = create_etj_tea(integrated_sys, OSBL_units=OSBL_units)

    # Solve MSSP (USD/gal SAF)
    SAF_stream = FE.stream.SAF
    MSSP_kg  = tea.solve_price(SAF_stream)
    SAF_stream.price = MSSP_kg  # explicit: solve_price mutates stream price; must precede solve_IRR()
    MSSP_gal = MSSP_kg * SAF_density_kggal     # USD/gal SAF

    # ------------------------------------------------------------------
    # Unit groups
    # ------------------------------------------------------------------
    UG = bst.process_tools.UnitGroup
    Area100 = UG('Area 100', (FE.U101,))
    Area337 = UG('Area 337 - CBP', (FE.R337,))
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
    print(f"Integrated CBP + ETJ Biorefinery — Switchgrass BTR (2024$ IA)")
    print(f"{'='*60}")
    print(f"  MSSP:                  ${MSSP_gal:.3f}/gal SAF")
    print(f"  Ethanol product price: ${ethanol_price_gal:.3f}/gal")
    print(f"  CEPCI basis:           {cepci}")
    print(f"  Electricity price:     ${electricity_price*100:.2f} ¢/kWh")
    print(f"{'='*60}\n")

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
SAF_density_kgL  = 0.755          # kg/L; ASTM D7566 Annex A5 ATJ-SPK midpoint
SAF_density_kggal = SAF_density_kgL * liter_per_gallon  # kg/gal ≈ 2.858


def Visualization_SAF(model, name, output_dir=None):
    """
    Generate KDE uncertainty plots and Spearman sensitivity analysis
    for the integrated CBP + ETJ biorefinery — Switchgrass BTR scenario.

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

    df2.describe().to_excel(
        f"{output_dir}/Description_CBP_ETJ_Switchgrass_BTR_SAF_CEPCI_elec_feedstock_{name}.xlsx"
    )
    df2.to_excel(
        f"{output_dir}/Uncertainty_CBP_ETJ_Switchgrass_BTR_SAF_CEPCI_elec_feedstock_{name}.xlsx"
    )

    n = len(df2)
    tail = int(n * 0.05)

    mssp_col = ('-', 'Minimum SAF selling price [USD/Gal]')
    pbp_col  = ('-', 'Payback period [yr]')
    irr_col  = ('-', 'Internal rate of return [%]')

    if mssp_col in df2.columns:
        cvar_mssp = df2.sort_values(by=mssp_col)
        MSSP_CVaR = cvar_mssp[mssp_col].iloc[n - tail:].mean()
        print(f"  MSSP CVaR (worst 5%): ${MSSP_CVaR:.3f}/gal SAF")

    if pbp_col in df2.columns:
        cvar_pbp = df2.sort_values(by=pbp_col)
        PBP_CVaR    = cvar_pbp[pbp_col].iloc[n - tail:].mean()
        PBP_5_best  = cvar_pbp[pbp_col].iloc[:tail].mean()
        print(f"  PBP  CVaR (worst 5%): {PBP_CVaR:.2f} yr")
        print(f"  PBP  best 5%:         {PBP_5_best:.2f} yr")

    def _save(path):
        plt.tight_layout()
        plt.savefig(path, dpi=150, bbox_inches='tight')
        plt.show()
        plt.close()

    if irr_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=irr_col, fill=True, cumulative=True, ax=ax)
        ax.xaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Internal rate of return (%)")
        ax.set_ylabel("Probability ≤ IRR")
        ax.set_title("IRR — Cumulative Distribution\nSwitchgrass BTR")
        _save(f"{output_dir}/kde_IRR_CDF_CBP_ETJ_Switchgrass_BTR_{name}.png")

        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=irr_col, fill=True, cumulative=False, ax=ax)
        ax.xaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Internal rate of return (%)")
        ax.set_ylabel("Probability density")
        ax.set_title("IRR — Probability Density\nSwitchgrass BTR")
        _save(f"{output_dir}/kde_IRR_PDF_CBP_ETJ_Switchgrass_BTR_{name}.png")

    if mssp_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=mssp_col, fill=True, ax=ax)
        ax.set_xlabel("Minimum SAF selling price (USD/gal)")
        ax.set_ylabel("Probability density")
        ax.set_title("MSSP — Probability Density\nSwitchgrass BTR")
        _save(f"{output_dir}/kde_MSSP_PDF_CBP_ETJ_Switchgrass_BTR_{name}.png")

        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=mssp_col, fill=True, cumulative=True, ax=ax)
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Minimum SAF selling price (USD/gal)")
        ax.set_ylabel("Probability ≤ MSSP")
        ax.set_title("MSSP — Cumulative Distribution\nSwitchgrass BTR")
        _save(f"{output_dir}/kde_MSSP_CDF_CBP_ETJ_Switchgrass_BTR_{name}.png")

    if pbp_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=pbp_col, fill=True, cumulative=True, ax=ax)
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Payback period (yr)")
        ax.set_ylabel("Probability ≤ PBP")
        ax.set_title("Payback Period — Cumulative Distribution\nSwitchgrass BTR")
        _save(f"{output_dir}/kde_PBP_CDF_CBP_ETJ_Switchgrass_BTR_{name}.png")

        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=pbp_col, fill=True, ax=ax)
        ax.set_xlabel("Payback period (yr)")
        ax.set_ylabel("Probability density")
        ax.set_title("Payback Period — Probability Density\nSwitchgrass BTR")
        _save(f"{output_dir}/kde_PBP_PDF_CBP_ETJ_Switchgrass_BTR_{name}.png")

    df_rho, df_p = model.spearman_r(filter="omit nan")

    print(f"\n  Model table shape:  {model.table.shape}")
    print(f"  Non-null values:    {model.table.notna().sum().sum()}")

    if pbp_col in df_rho.columns:
        print(f"\n  Spearman ρ — Payback period:\n{df_rho[pbp_col]}")

    df_rho.to_excel(
        f"{output_dir}/Spearman_RHO_CBP_ETJ_Switchgrass_BTR_SAF_{name}.xlsx"
    )

    if irr_col in df_rho.columns:
        fig, ax = plt.subplots(figsize=(8, max(4, len(model.parameters) * 0.35)))
        bst.plots.plot_spearman_1d(
            df_rho[irr_col],
            index=[q.describe() for q in model.parameters],
            name='Internal rate of return (%)',
            ax=ax,
        )
        ax.set_title("Spearman Correlation — IRR\nCBP + ETJ Biorefinery — Switchgrass BTR")
        _save(f"{output_dir}/Spearman_IRR_tornado_CBP_ETJ_Switchgrass_BTR_{name}.png")

    if mssp_col in df_rho.columns:
        fig, ax = plt.subplots(figsize=(8, max(4, len(model.parameters) * 0.35)))
        bst.plots.plot_spearman_1d(
            df_rho[mssp_col],
            index=[q.describe() for q in model.parameters],
            name='Minimum SAF selling price (USD/gal)',
            ax=ax,
        )
        ax.set_title("Spearman Correlation — MSSP\nCBP + ETJ Biorefinery — Switchgrass BTR")
        _save(f"{output_dir}/Spearman_MSSP_tornado_CBP_ETJ_Switchgrass_BTR_{name}.png")


# ---------------------------------------------------------------------------
# Convenience runner
# ---------------------------------------------------------------------------
if __name__ == '__main__':
    from gsa_saf_hafi import Construct_Model_At_Scales_SAF, Run_Morris_SAF, Run_simulation_SAF

    result         = build_integrated_biorefinery()
    integrated_sys = result['sys']
    tea            = result['tea']
    FE             = result['F']
    baseline       = result['baseline']
    SAF_stream     = result['SAF_stream']
    MSSP_gal       = result['MSSP_gal']

    # SAF production metrics
    total_SAF_gal = (
        SAF_stream.F_mass / SAF_density_kggal * operating_hours / 1e6
    )  # MM gal/yr

    print(f"\nAnnual SAF production:  {total_SAF_gal:.3f} MM gal/yr")
    print(f"TCI:   ${tea.TCI/1e6:.1f} MM")
    SAF_stream.price = MSSP_gal / SAF_density_kggal   # USD/kg
    print(f"IRR at MSSP:   {tea.solve_IRR()*100:.2f}%")
    print(f"MSSP:  ${MSSP_gal:.3f}/gal SAF")

    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    SCALE_RANGES = [5, 7, 10, 15, 20]   # → 0.5×, 0.7×, 1.0×, 1.5×, 2.0× baseline
    SCALE_LABELS = [
        'scale_050pct',
        'scale_070pct',
        'scale_100pct',
        'scale_150pct',
        'scale_200pct',
    ]

    models = Construct_Model_At_Scales_SAF(
        SCALE_RANGES, integrated_sys, FE, tea, baseline, feedstock_name='switchgrass'
    )
    simulations = []
    for m in models:
        simulations.append(Run_simulation_SAF(m, N_samples=7000, rule='L'))

    for scale_label, sim in zip(SCALE_LABELS, simulations):
        Visualization_SAF(sim[0], scale_label)
