#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cbp_etj_biorefinery.py
======================
Integrated CBP + Alcohol-to-Jet biorefinery.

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
  cornstover
      │
  [U101] Size reduction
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
            ← ETJ wastewater (M_ETJ_WWT: s98 + brine)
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
#           Cornstover/                         ← this file may live here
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

# Output directory: CBP_Biorefinery/Output/CBP_ETJ/
_OUTPUT_DIR = _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ'

print("--- Path bootstrap ---")
print(f"  CBP_Biorefinery : {_CBP_BIOREFINERY}")
print(f"  ATJ root        : {_ATJ_ROOT}")
print(f"  Output dir      : {_OUTPUT_DIR}")
print("----------------------")

import biosteam as bst
import thermosteam as tmo
from biosteam import main_flowsheet as F
from biorefineries import cellulosic
from biorefineries.tea import create_cellulosic_ethanol_tea

# CBP-specific imports
# chemicals_new provides the extended chemical property package including
# C. thermocellum exchange products added beyond the Humbird [2] basis.
from Cellulosic_Ethanol_BioSTEAM import chemicals_new
from Cellulosic_Ethanol_BioSTEAM import create_cellulosic_ethanol_system
from cbp_reactor import Consolidated_Bioprocessing_Units

# ETJ system (no-facilities variant — shared facilities are assembled here
# following the biorefineries package pattern [3]).
# atj_saf/ is a package inside ATJ/, which is on sys.path after the bootstrap.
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
    electricity_price: float = 0.0813,        # USD/kWh; Harnish [9] EIA Table 5.3, 2024
    cornstover_price: float = 70 / 907.15,    # USD/kg; BTR [12] $70/dry ton (2022$)
    ethanol_split: float = 0.50,              # fraction of recovered ethanol to ETJ
    include_blowdown_recycle: bool = False,
):
    """
    Build, connect, and return the integrated CBP + ETJ biorefinery system.

    Parameters
    ----------
    feedstock_total_flow : float
        Total cornstover feed rate, kg/hr.
    X_substrate : float
        Fractional substrate conversion for CBP reactor (user-defined).
    cepci : float
        Chemical Engineering Plant Cost Index year basis.
    electricity_price : float
        Industrial electricity price, USD/kWh.
    cornstover_price : float
        Feedstock price, USD/kg.
    ethanol_split : float
        Fraction of recovered ethanol routed to ETJ feed (0–1).
    include_blowdown_recycle : bool
        Pass-through to cellulosic ethanol system factory.

    Returns
    -------
    dict with keys:
        sys         : bst.System  — full integrated system
        cbp_sys     : bst.System  — CBP subsystem only
        etj_sys     : bst.System  — ETJ subsystem only
        tea         : TEA object
        F           : main flowsheet
        baseline    : float, cornstover F_mass kg/hr
    """

    # ------------------------------------------------------------------
    # 0.  Global settings
    # ------------------------------------------------------------------
    bst.settings.CEPCI            = cepci
    bst.settings.electricity_price = electricity_price

    # ------------------------------------------------------------------
    # 1.  Chemicals and thermo
    # ------------------------------------------------------------------
    chemicals = chemicals_new.create_cellulosic_ethanol_chemicals()
    bst.settings.set_thermo(chemicals)

    # ------------------------------------------------------------------
    # 2.  Load NREL process settings
    #     load_process_settings() resets bst.CE to 525.4 — reset immediately.
    # ------------------------------------------------------------------
    cellulosic.load_process_settings()
    bst.settings.CEPCI = cepci  # restore after override

    # ------------------------------------------------------------------
    # 3.  Feedstock stream
    # ------------------------------------------------------------------
    cornstover = bst.Stream(
        'cornstover',
        Glucan   = 0.28856,
        Xylan    = 0.18248,
        Galactan = 0.01232,
        Arabinan = 0.01360,
        Mannan   = 0.01360,
        Lignin   = 0.13096,
        Acetate  = 0.01264,
        Protein  = 0.02048,
        Extract  = 0.06936,
        Ash      = 0.01896,
        Water    = 0.23704,
        total_flow = feedstock_total_flow,
        units      = 'kg/hr',
        price      = cornstover_price,
    )

    # ------------------------------------------------------------------
    # 4.  Build the NREL cellulosic ethanol system
    #     Provides U101 (size reduction) and Areas 400/500/600/700/800.
    #     Areas 200 and 300 are removed below and replaced by R337.
    #     Note: create_cellulosic_ethanol_system does not accept
    #     include_blowdown_recycle — that kwarg exists only on the
    #     Biorefinery class in biorefinery_t.py [3].
    # ------------------------------------------------------------------
    create_cellulosic_ethanol_system(ins=cornstover)

    # ------------------------------------------------------------------
    # 5.  Nutrient feed streams
    #     Use realistic placeholder flows — will be overwritten by storage
    #     unit connections below, before simulate() is called.
    # ------------------------------------------------------------------
    DAP1 = bst.Stream('DAP1', DAP=26,   units='kmol/hr')  # realistic order of magnitude
    CSL1 = bst.Stream('CSL1', CSL=35,   units='kmol/hr')

    # Process water for 20 wt% solids loading (4× feedstock mass)
    water_for_solids_loading = bst.Stream(
        'water_for_solids_loading',
        Water      = 1,
        total_flow = feedstock_total_flow * 4,  # 4× feedstock for ~20 wt% solids [1] Table S.2
        T          = 55 + 273.15,               # K; CBP operating temperature [1] Table S.2
        units      = 'kg/hr',
        price      = 0.000254,                  # USD/kg; process water cost [2] Table 17
    )

    # ------------------------------------------------------------------
    # 6.  CBP reactor R337
    # ------------------------------------------------------------------
    R337 = Consolidated_Bioprocessing_Units(
        ID  = 'R337',
        ins = [cornstover, DAP1, CSL1, water_for_solids_loading],
    )
    # Override X if the reactor class exposes it as an attribute
    if hasattr(R337, 'X'):
        R337.X = X_substrate

    # ------------------------------------------------------------------
    # 7.  Remove NREL Areas 200 and 300 (replaced by CBP reactor)
    # ------------------------------------------------------------------
    units_to_remove = [
        # Area 200 — dilute-acid pretreatment
        'H2SO4_storage', 'T201', 'M201', 'M203', 'R201', 'P201',
        'T202', 'F201', 'Ammonia_storage', 'M204', 'T203', 'M205', 'P202',
        # Area 300 — SSCF fermentation
        'M301', 'H301', 'R301', 'S301', 'R302', 'M304', 'R303',
        'T301', 'T302', 'S302',
    ]
    for uid in units_to_remove:
        unit = getattr(F.unit, uid, None)
        if unit is not None:
            try:
                F.remove_unit_and_associated_streams(unit)
            except Exception:
                pass   # already removed or not present in this configuration

    # ------------------------------------------------------------------
    # 8.  Reconnect R337 into the NREL flowsheet
    #     Order matters: connect storage units BEFORE simulate() so
    #     flows are finite and InfeasibleRegion on CSL/DAP is avoided.
    # ------------------------------------------------------------------
    # Feedstock: U101 (size reduction) → R337
    R337.ins[0] = F.U101.outs[0]

    # Nutrients: storage tanks → R337
    #   DAP_storage.outs[0] and CSL_storage.outs[0] have correct flow rates
    #   because they are demand-driven by the reactor inlet specification.
    R337.ins[1] = F.CSL_storage.outs[0]
    R337.ins[2] = F.DAP_storage.outs[0]
    R337.ins[3] = water_for_solids_loading

    # Beer column feed: R337 liquid effluent → D401 beer column
    F.D401.ins[1] = R337.outs[0]

    # M401 mixer: R337 vent + D401 vent
    F.M401.ins[0] = R337.outs[1]
    F.M401.ins[1] = F.D401.outs[1]

    # ------------------------------------------------------------------
    # 9.  Splitter: route fraction of recovered ethanol to ETJ
    #
    #     BioSTEAM Splitter convention: split[x] = fraction going to outs[0].
    #     outs[0] = ethanol_product (to denaturant blend)
    #     outs[1] = etj_feed (to ETJ system)
    #
    #     All non-ethanol species (water, denaturant traces, etc.) remain
    #     entirely in outs[0] — split=1.0.
    #     Ethanol: fraction (1 - ethanol_split) stays in outs[0] as product;
    #              fraction ethanol_split goes to outs[1] as ETJ feed.
    # ------------------------------------------------------------------
    ethanol_stream = F.stream.ethanol
    splitter = bst.units.Splitter(
        'Splitter_ETJ',
        ins  = ethanol_stream,
        outs = ('ethanol_product', 'etj_feed'),
        split = {'Ethanol': 1.0 - ethanol_split},  # fraction to outs[0]
    )

    # ------------------------------------------------------------------
    # 10.  ETJ system (no facilities)
    # ------------------------------------------------------------------
    etj_sys = create_etj_system_no_facilities(ins=splitter.outs[1])

    # ------------------------------------------------------------------
    # 11.  Build CBP process system using explicit unit list
    #
    #      F.create_system() with 'ends' still picks up ETJ units through
    #      recycle loop paths (SYS8 containing R203). The only reliable
    #      fix is to pass an explicit list of CBP-only units to
    #      System.from_units(), which builds the system topology from
    #      exactly those units and ignores everything else.
    #
    #      CBP process units:
    #        Area 100: U101 (size reduction)
    #        CBP:      R337 (consolidated bioprocessing reactor)
    #        Area 400: distillation train (D401, H401, D402, P401, M402,
    #                  D403, P402, H402, U401, H403, M401, S401, P403)
    #        Splitter: Splitter_ETJ
    #
    #      Facility units (WWTC, BT, CWP, CT, etc.) and ETJ units are
    #      deliberately excluded — they appear in facilities= or etj_sys.
    # ------------------------------------------------------------------
    cbp_unit_ids = [
        # Area 100
        'U101',
        # CBP reactor
        'R337',
        # Area 400 — distillation / ethanol recovery
        'M401', 'D401', 'H401', 'D402', 'P401',
        'M402', 'D403', 'P402', 'H402',
        'U401', 'H403', 'S401', 'P403',
        # Splitter to ETJ
        'Splitter_ETJ',
    ]
    cbp_units = [
        getattr(F.unit, uid) for uid in cbp_unit_ids
        if hasattr(F.unit, uid)
    ]
    # Also include any units not in the explicit list that are strictly
    # between the CBP units (e.g. pumps, heat exchangers in Area 400)
    # by using from_units with ends to bound the system
    ends = (
        list(F.WWTC.ins)       # stop before wastewater treatment
        + [splitter.outs[1]]   # stop before ETJ system
    )
    cbp_sys = bst.System.from_units('cbp_sys', units=cbp_units, ends=ends)

    # ------------------------------------------------------------------
    # 11b. ETJ wastewater routing
    #
    # The ETJ system produces two liquid aqueous wastewater streams
    # (confirmed from integrated_system.show() in integration_code.ipynb):
    #   s98   — dehydration column aqueous bottoms
    #           (437 kmol/hr Water + trace Ethanol + Ethylene)
    #   brine — RO/membrane reject stream
    #           (78 kmol/hr Water + trace organics)
    #
    # thermosteam Inlets have a fixed size — .append() is not supported.
    # Solution: capture the existing WWTC inlet (s49, wired by NREL
    # template), build a Mixer combining it with ETJ streams, then
    # replace WWTC.ins[0] with the mixer outlet (assignment is allowed).
    # The mixer is placed in the system path after etj_sys so all inlets
    # have real flow before WWTC runs as a facility.
    # ------------------------------------------------------------------
    etj_ww_s98   = F.stream.search('s98')    # dehydration column bottoms
    etj_ww_brine = F.stream.search('brine')  # RO brine

    etj_ww_streams = [s for s in [etj_ww_s98, etj_ww_brine] if s is not None]

    if etj_ww_streams:
        existing_wwtc_inlet = F.WWTC.ins[0]
        M_ETJ_WWT = bst.units.Mixer(
            'M_ETJ_WWT',
            ins  = [existing_wwtc_inlet] + etj_ww_streams,
            outs = 'combined_wastewater',
        )
        F.WWTC.ins[0] = M_ETJ_WWT.outs[0]
    else:
        M_ETJ_WWT = None
        print("WARNING: ETJ wastewater streams (s98, brine) not found. "
              "ETJ wastewater will not reach WWTC. "
              "Check stream IDs match the ETJ system version being used.")

    # ------------------------------------------------------------------
    # 12.  Facilities — constructed AFTER process systems
    #      Following biorefinery_t.py pattern exactly.
    #
    #      NOTE: Do NOT manually reconnect WWTC.ins[0]. The NREL cellulosic
    #      ethanol template wires all CBP wastewater streams to WWTC
    #      internally during create_cellulosic_ethanol_system(). The ETJ
    #      wastewater is handled separately via M_ETJ_WWT above.
    # ------------------------------------------------------------------

    # Boiler/turbogenerator
    # ins[0] = lignin-rich solids (already connected in NREL template)
    # ins[1] = etj_waste_gases (per project specification)
    etj_waste_gases = F.stream.search('etj_waste_gases')
    if etj_waste_gases is not None:
        F.BT.ins[1] = etj_waste_gases
    else:
        # Stream may not be registered yet if ETJ system hasn't run;
        # look it up from ETJ system outs by name
        for s in etj_sys.outs:
            if 'waste' in s.ID.lower() or 'gas' in s.ID.lower():
                F.BT.ins[1] = s
                break

    # ------------------------------------------------------------------
    # Price adjustments — inflate NREL template streams from 2007→2024 USD.
    #
    # WPU0613: BLS PPI Basic Inorganic Chemicals [6].
    #   2024 annual avg = 345.7345; 2007 annual avg = 185.9917.
    #
    # IMPORTANT: apply only to streams that originate from the NREL template,
    # i.e. streams that existed before ETJ system construction. ETJ system
    # streams (SAF, RN, RD, etj_waste_gases, etc.) carry their own price
    # basis from the ATJ model and must NOT receive the NREL inflation factor.
    # ------------------------------------------------------------------
    ppi_ratio = 345.7345 / 185.9917   # WPU0613 2024/2007 [6]

    # Collect stream IDs introduced by the ETJ system so we can exclude them
    etj_stream_ids = {s.ID for s in etj_sys.streams}

    for stream in F.stream:
        if stream.ID not in etj_stream_ids:
            stream.price *= ppi_ratio

    # Commodity-specific price overrides (replace inflated values above)
    # Ethanol co-product (PCU325193325193) [7]: 2007 base $0.67/gal
    F.stream.ethanol_product.price = (
        0.67 * (191.877 / 148.575) / ethanol_density_kggal  # USD/kg; [7]
    )
    F.BT.natural_gas_price       = 0.110   # USD/kg; EIA Henry Hub 2024 [10]
    bst.settings.electricity_price = electricity_price  # USD/kWh; Harnish [9]
    # Cornstover: BTR[12] $70/dry ton (2022$) inflated to 2024$ via WPU0613[6]
    #   WPU0613 2024 avg = 345.735; 2022 avg = 366.724
    cornstover.price = cornstover_price * (345.735 / 366.724)  # [6,12]

    # ------------------------------------------------------------------
    # 13.  Assemble full integrated system
    #
    #      Constructing bst.System() manually with explicit path and
    #      facilities causes _setup_units() to fail when facility units
    #      (e.g. T702) have ProcessSpecifications that reference units
    #      outside their declared system boundary — a BioSTEAM internal
    #      constraint that only arises with manual construction.
    #
    #      The fix is to let F.create_system() auto-discover the full
    #      topology. All connections are already made at this point:
    #        - CBP → Splitter_ETJ → ETJ system
    #        - M_ETJ_WWT → WWTC.ins[0]
    #        - BT.ins[1] = etj_waste_gases
    #      F.create_system() traces the graph, places facility units
    #      (those with is_facility=True) in facilities automatically,
    #      and compiles ProcessSpecifications with correct system scope.
    # ------------------------------------------------------------------
    integrated_sys = F.create_system('Integrated_system')

    # Tighten WWT convergence (mirrors biorefinery_t.py).
    # Search within WWTC directly — R602 is inside a facility so
    # integrated_sys.find_system() cannot see it.
    WWT_sys = None
    if hasattr(F.WWTC, 'find_system'):
        try:
            WWT_sys = F.WWTC.find_system(F.R602)
        except (ValueError, AttributeError):
            pass
    if WWT_sys is None and hasattr(F.WWTC, 'set_tolerance'):
        WWT_sys = F.WWTC
    if WWT_sys is not None:
        WWT_sys.set_tolerance(method='fixed-point', maxiter=1000, mol=10)

    # ------------------------------------------------------------------
    # 14.  Simulate
    # ------------------------------------------------------------------
    integrated_sys.simulate()

    # ------------------------------------------------------------------
    # 15.  TEA
    # ------------------------------------------------------------------
    OSBL_units = (
        F.WWTC, F.CWP, F.CT, F.PWC, F.ADP,
        F.T701, F.T702, F.P701, F.P702, F.M701, F.FWT,
        F.CSL_storage, F.DAP_storage, F.BT,
    )
    tea = create_cellulosic_ethanol_tea(integrated_sys, OSBL_units=OSBL_units)
    ethanol_product = F.stream.ethanol_product
    ethanol_product.price = tea.solve_price(ethanol_product)
    ethanol_price_gal = ethanol_product.price * ethanol_density_kggal

    # ------------------------------------------------------------------
    # 16.  Unit groups (mirrors biorefinery_t.py area breakdown)
    # ------------------------------------------------------------------
    UG = bst.process_tools.UnitGroup
    Area100 = UG('Area 100', (F.U101,))
    Area337 = UG('Area 337 - CBP', (F.R337,))
    Area400 = UG('Area 400', (F.D401, F.H401, F.D402, F.P401,
                               F.M402, F.D403, F.P402, F.H402,
                               F.U401, F.H403, F.S401, F.P403))
    Area500 = UG('Area 500', (F.WWTC,))
    Area600 = UG('Area 600', (F.T701, F.T702, F.P701, F.P702, F.M701, F.FWT,
                               F.CSL_storage, F.DAP_storage))
    Area700 = UG('Area 700', (F.BT,))
    Area800 = UG('Area 800', (F.CWP, F.CT, F.PWC, F.ADP, F.CIP))
    AreaETJ = UG('Area ETJ', tuple(etj_sys.units))

    areas = (Area100, Area337, Area400, Area500, Area600, Area700, Area800, AreaETJ)
    AllAreas = UG('All areas', sum([a.units for a in areas], []))

    print(f"\n{'='*60}")
    print(f"Integrated CBP + ETJ Biorefinery")
    print(f"{'='*60}")
    print(f"  Ethanol product price: ${ethanol_price_gal:.3f}/gal")
    print(f"  CEPCI basis:           {cepci}")
    print(f"  Electricity price:     ${electricity_price*100:.2f} ¢/kWh")
    print(f"{'='*60}\n")

    return dict(
        sys        = integrated_sys,
        cbp_sys    = cbp_sys,
        etj_sys    = etj_sys,
        tea        = tea,
        F          = F,
        baseline   = cornstover.F_mass,
        areas      = areas,
        AllAreas   = AllAreas,
        ethanol_price_gal = ethanol_price_gal,
    )


# ---------------------------------------------------------------------------
# SAF Visualization
# ---------------------------------------------------------------------------
# ATJ-SPK SAF density per ASTM D7566 Annex A5 midpoint
SAF_density_kgL  = 0.755          # kg/L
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

    # ------------------------------------------------------------------
    # Save raw Monte Carlo table and summary statistics
    # ------------------------------------------------------------------
    df2.describe().to_excel(
        f"{output_dir}/Description_CBP_ETJ_SAF_CEPCI_elec_feedstock_{name}.xlsx"
    )
    df2.to_excel(
        f"{output_dir}/Uncertainty_CBP_ETJ_SAF_CEPCI_elec_feedstock_{name}.xlsx"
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
        _save(f"{output_dir}/kde_IRR_CDF_CBP_ETJ_{name}.png")

        # IRR — PDF
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=irr_col, fill=True, cumulative=False, ax=ax)
        ax.xaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Internal rate of return (%)")
        ax.set_ylabel("Probability density")
        ax.set_title("IRR — Probability Density")
        _save(f"{output_dir}/kde_IRR_PDF_CBP_ETJ_{name}.png")

    # ------------------------------------------------------------------
    # Minimum SAF Selling Price — PDF
    # ------------------------------------------------------------------
    if mssp_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=mssp_col, fill=True, ax=ax)
        ax.set_xlabel("Minimum SAF selling price (USD/gal)")
        ax.set_ylabel("Probability density")
        ax.set_title("MSSP — Probability Density")
        _save(f"{output_dir}/kde_MSSP_PDF_CBP_ETJ_{name}.png")

        # MSSP — CDF
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=mssp_col, fill=True, cumulative=True, ax=ax)
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Minimum SAF selling price (USD/gal)")
        ax.set_ylabel("Probability ≤ MSSP")
        ax.set_title("MSSP — Cumulative Distribution")
        _save(f"{output_dir}/kde_MSSP_CDF_CBP_ETJ_{name}.png")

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
        _save(f"{output_dir}/kde_PBP_CDF_CBP_ETJ_{name}.png")

        # PBP — PDF
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=pbp_col, fill=True, ax=ax)
        ax.set_xlabel("Payback period (yr)")
        ax.set_ylabel("Probability density")
        ax.set_title("Payback Period — Probability Density")
        _save(f"{output_dir}/kde_PBP_PDF_CBP_ETJ_{name}.png")

    # ------------------------------------------------------------------
    # Spearman rank correlations
    # ------------------------------------------------------------------
    df_rho, df_p = model.spearman_r(filter="omit nan")

    print(f"\n  Model table shape:  {model.table.shape}")
    print(f"  Non-null values:    {model.table.notna().sum().sum()}")

    if pbp_col in df_rho.columns:
        print(f"\n  Spearman ρ — Payback period:\n{df_rho[pbp_col]}")

    df_rho.to_excel(
        f"{output_dir}/Spearman_RHO_CBP_ETJ_SAF_{name}.xlsx"
    )

    # Tornado plot for IRR
    if irr_col in df_rho.columns:
        fig, ax = plt.subplots(figsize=(8, max(4, len(model.parameters) * 0.35)))
        bst.plots.plot_spearman_1d(
            df_rho[irr_col],
            index=[q.describe() for q in model.parameters],
            name='Internal rate of return (%)',
            ax=ax,
        )
        ax.set_title("Spearman Correlation — IRR\nCBP + ETJ Biorefinery")
        _save(f"{output_dir}/Spearman_IRR_tornado_CBP_ETJ_{name}.png")

    # Tornado plot for MSSP if available
    if mssp_col in df_rho.columns:
        fig, ax = plt.subplots(figsize=(8, max(4, len(model.parameters) * 0.35)))
        bst.plots.plot_spearman_1d(
            df_rho[mssp_col],
            index=[q.describe() for q in model.parameters],
            name='Minimum SAF selling price (USD/gal)',
            ax=ax,
        )
        ax.set_title("Spearman Correlation — MSSP\nCBP + ETJ Biorefinery")
        _save(f"{output_dir}/Spearman_MSSP_tornado_CBP_ETJ_{name}.png")


# ---------------------------------------------------------------------------
# Convenience runner
# ---------------------------------------------------------------------------
if __name__ == '__main__':
    from gsa_saf import Construct_Model_At_Scales_SAF, Run_Morris_SAF, Run_simulation_SAF

    result         = build_integrated_biorefinery()
    integrated_sys = result['sys']
    tea            = result['tea']
    FE             = result['F']
    baseline       = result['baseline']

    # ------------------------------------------------------------------
    # SAF production metrics
    # ------------------------------------------------------------------
    SAF_stream    = FE.stream.SAF
    total_SAF_gal = (
        SAF_stream.F_mass / SAF_density_kggal * operating_hours / 1e6
    )  # MM gal/yr

    print(f"\nAnnual SAF production:  {total_SAF_gal:.3f} MM gal/yr")
    print(f"TCI:   ${tea.TCI/1e6:.1f} MM")
    print(f"IRR:   {tea.solve_IRR()*100:.2f}%")

    MSSP     = tea.solve_price(SAF_stream)       # USD/kg
    MSSP_gal = MSSP * SAF_density_kggal          # USD/gal
    print(f"MSSP:  ${MSSP_gal:.3f}/gal SAF")

    # ------------------------------------------------------------------
    # Uncertainty and sensitivity analysis
    # Output goes to CBP_Biorefinery/Output/CBP_ETJ/ (resolved via _OUTPUT_DIR)
    # ------------------------------------------------------------------
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    models = Construct_Model_At_Scales_SAF(
        [10], integrated_sys, FE, tea, baseline, feedstock_name='cornstover'
    )
    simulations = []
    for m in models:
        simulations.append(Run_simulation_SAF(m, N_samples=2000, rule='L'))

    for countvar, sim in enumerate(simulations):
        Visualization_SAF(sim[0], str(countvar))
