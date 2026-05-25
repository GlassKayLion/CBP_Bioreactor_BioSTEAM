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
from biorefineries.tea import create_cellulosic_ethanol_tea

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
    electricity_price: float = 0.0813,        # USD/kWh; Harnish [9] EIA Table 5.3, 2024
    cornstover_price: float = 70 / 907.15,    # USD/kg; BTR [12] $70/dry ton (2022$)
    ethanol_split: float = 0.50,              # fraction of recovered ethanol to ETJ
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
        Passed through for future compatibility.

    Returns
    -------
    dict with keys: sys, cbp_sys, etj_sys, tea, F, baseline,
                    areas, AllAreas, ethanol_price_gal
    """
    # Import Build_Flowsheet from the sibling CBP_Modified_Biorefinery script.
    # It lives in the same Cornstover directory as this file.
    from CBP_Modified_Biorefinery import Build_Flowsheet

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
    # 2.  Splitter: route fraction of recovered ethanol to ETJ
    #
    #     In Hafi's notebook: splitter = bst.units.Splitter(
    #         ins=cbp_system.outs[3], split={'Denaturant': 1.0})
    #     cbp_system.outs[3] is the ethanol product stream.
    #
    #     Here we find it by stream ID instead of positional index,
    #     which is more robust to system ordering changes.
    #
    #     BioSTEAM Splitter convention: split[x] = fraction to outs[0].
    #     outs[0] = ethanol_product; outs[1] = etj_feed.
    #     Ethanol: (1 - ethanol_split) to product, ethanol_split to ETJ.
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # 2.  Splitter
    #
    #     Hafi's notebook used cbp_system.outs[3] as the splitter inlet.
    #     We match this exactly using positional indexing on cbp_sys.
    #     cbp_sys.outs[3] is the ethanol product stream (confirmed from
    #     integrated_system.show() output in integration_code.ipynb which
    #     shows the ethanol stream as the main liquid product outlet).
    #
    #     The notebook's split={'Denaturant':1.0} sends all Denaturant
    #     to outs[0] and everything else (including Ethanol) to outs[1].
    #     We use explicit Ethanol split instead to control the fraction.
    #
    #     BioSTEAM Splitter convention: split[x] = fraction to outs[0].
    #     outs[0] = ethanol_product; outs[1] = etj_feed.
    # ------------------------------------------------------------------
    # Use cbp_sys.outs[3] to match Hafi's notebook exactly
    # If that stream is not ethanol, fall back to FE.stream.ethanol
    try:
        ethanol_stream = cbp_sys.outs[3]
        # Verify it contains ethanol
        if ethanol_stream.imol['Ethanol'] < 1.0:
            ethanol_stream = FE.stream.ethanol
    except (IndexError, AttributeError):
        ethanol_stream = FE.stream.ethanol

    splitter = bst.units.Splitter(
        'Splitter_ETJ',
        ins  = ethanol_stream,
        outs = ('ethanol_product', 'etj_feed'),
        split = {'Ethanol': 1.0 - ethanol_split},
    )

    # ------------------------------------------------------------------
    # 3.  ETJ system
    # ------------------------------------------------------------------
    etj_sys = create_etj_system_no_facilities(ins=splitter.outs[1])

    # ------------------------------------------------------------------
    # 4.  ETJ wastewater routing
    #
    #     ETJ wastewater streams confirmed from integration_code.ipynb:
    #       s98   — dehydration column aqueous bottoms
    #       brine — RO/membrane reject
    #     Capture existing WWTC inlet, combine with ETJ streams in a
    #     Mixer, replace WWTC.ins[0] with the combined stream.
    # ------------------------------------------------------------------
    etj_ww_s98   = FE.stream.search('s98')
    etj_ww_brine = FE.stream.search('brine')
    etj_ww_streams = [s for s in [etj_ww_s98, etj_ww_brine] if s is not None]

    if etj_ww_streams:
        existing_wwtc_inlet = FE.WWTC.ins[0]
        M_ETJ_WWT = bst.units.Mixer(
            'M_ETJ_WWT',
            ins  = [existing_wwtc_inlet] + etj_ww_streams,
            outs = 'combined_wastewater',
        )
        FE.WWTC.ins[0] = M_ETJ_WWT.outs[0]
    else:
        M_ETJ_WWT = None
        print("WARNING: ETJ wastewater streams (s98, brine) not found. "
              "ETJ wastewater will not reach WWTC.")

    # ------------------------------------------------------------------
    # 5.  BT: add ETJ waste gases as second fuel inlet
    # ------------------------------------------------------------------
    etj_waste_gases = FE.stream.search('etj_waste_gases')
    if etj_waste_gases is None:
        for s in etj_sys.outs:
            if 'waste' in s.ID.lower() or 'gas' in s.ID.lower():
                etj_waste_gases = s
                break
    if etj_waste_gases is not None:
        FE.BT.ins[1] = etj_waste_gases

    # ------------------------------------------------------------------
    # 6.  Price adjustments
    #
    #     Build_Flowsheet() already applies the WPU0613 2007→2024 inflation
    #     to all CBP streams (lines 219-242 of CBP_Modified_Biorefinery.py).
    #     We must NOT apply it again here — that would double-inflate.
    #
    #     We only need to:
    #       a) Exclude ETJ streams from any future price adjustments
    #       b) Override the ethanol stream price for the co-product
    #          (Build_Flowsheet sets FE.stream["ethanol"].price for the
    #          CBP-only case; after splitting, ethanol_product gets the
    #          co-product price and etj_feed is free)
    # ------------------------------------------------------------------
    # The ethanol stream price was already set correctly by Build_Flowsheet.
    # After the splitter is simulated, ethanol_product and etj_feed will
    # each carry the same price per kg as the parent ethanol stream.
    # No additional inflation needed.
    bst.settings.electricity_price = electricity_price  # restore if changed

    # ------------------------------------------------------------------
    # 7.  Simulate
    #
    #     Correct order:
    #
    #     Pass 1:
    #       a. cbp_sys.simulate() — runs CBP + WWTC + all facilities.
    #          M_ETJ_WWT's ETJ inlets (s98, brine) are zero here since
    #          ETJ hasn't run yet — WWTC converges on CBP wastewater only.
    #       b. splitter.simulate() — split ethanol to ETJ feed.
    #       c. etj_sys.simulate()  — run ETJ with the split ethanol.
    #
    #     Pass 2 (ETJ wastewater update):
    #       d. M_ETJ_WWT.simulate() — update combined wastewater with
    #          ETJ contributions (s98 + brine now have real flow).
    #       e. FE.WWTC.simulate()   — re-run WWTC only with full combined
    #          wastewater. Cheaper and safer than re-running cbp_sys,
    #          which would corrupt the ethanol stream state.
    # ------------------------------------------------------------------

    # Tighten WWT convergence
    WWT_sys = None
    try:
        WWT_sys = cbp_sys.find_system(FE.R602)
    except (ValueError, AttributeError):
        pass
    if WWT_sys is None and hasattr(FE.WWTC, 'set_tolerance'):
        WWT_sys = FE.WWTC
    if WWT_sys is not None:
        WWT_sys.set_tolerance(method='fixed-point', maxiter=1000, mol=10)

    # Pass 1a: full CBP simulation
    cbp_sys.simulate()

    # Pass 1b–c: split ethanol and run ETJ
    splitter.simulate()

    # Diagnostic: print feed phase and R201 reaction phases before ETJ simulate
    # This will tell us exactly what phase mismatch is occurring if any
    etj_feed = splitter.outs[1]
    print(f"\n--- ETJ Feed Diagnostic ---")
    print(f"  etj_feed stream ID:    {etj_feed.ID}")
    print(f"  etj_feed phases:       {etj_feed.phases}")
    print(f"  etj_feed phase:        {getattr(etj_feed, 'phase', 'N/A')}")
    print(f"  Ethanol flow (kmol/hr):{etj_feed.imol['Ethanol']:.2f}")
    # Check R201 reaction phases if accessible
    try:
        r201 = FE.unit.R201
        rxn = r201.reaction
        print(f"  R201 reaction phases:  {getattr(rxn, 'phases', 'N/A')}")
        print(f"  R201 reaction basis:   {getattr(rxn, 'basis', 'N/A')}")
    except AttributeError:
        print("  R201 not accessible via FE.unit")
    print(f"---------------------------\n")

    etj_sys.simulate()

    # Pass 2: update WWTC with ETJ wastewater
    if M_ETJ_WWT is not None:
        M_ETJ_WWT.simulate()
    FE.WWTC.simulate()

    # Lightweight wrapper for TEA — already converged, no simulate needed
    integrated_sys = bst.System(
        'Integrated_system',
        path = (cbp_sys,),
    )

    # ------------------------------------------------------------------
    # 10.  TEA
    #
    #      cbp_sys (flowsheet_sys) already contains WWTC, BT, CWP etc.
    #      The TEA should be built on cbp_sys so it can find all OSBL
    #      units. We then solve for SAF price as the primary product.
    #      Ethanol co-product price is already set by Build_Flowsheet.
    # ------------------------------------------------------------------
    OSBL_units = (
        FE.WWTC, FE.CWP, FE.CT, FE.PWC, FE.ADP,
        FE.T701, FE.T702, FE.P701, FE.P702, FE.M701, FE.FWT,
        FE.CSL_storage, FE.DAP_storage, FE.BT,
    )
    # Build TEA on the full integrated system; OSBL units are inside
    # cbp_sys which is the first element of integrated_sys.path.
    tea = create_cellulosic_ethanol_tea(integrated_sys, OSBL_units=OSBL_units)

    # Ethanol co-product price — use the price already set by Build_Flowsheet
    # on the parent ethanol stream, which the splitter inherits.
    ethanol_product = FE.stream.ethanol_product
    ethanol_price_gal = ethanol_product.price * ethanol_density_kggal

    # ------------------------------------------------------------------
    # 11.  Unit groups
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
        F          = FE,
        baseline   = baseline,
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
