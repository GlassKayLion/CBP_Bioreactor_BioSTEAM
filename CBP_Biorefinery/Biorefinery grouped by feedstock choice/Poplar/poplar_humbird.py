#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cbp_etj_biorefinery_poplar_pellet.py
======================================
Integrated CBP + ETJ biorefinery (poplar, 2024$ basis) **with lignin pellet
co-product** — Lynd 2017 Case 4 (Advanced Case) scenario.

This file is the direct parallel of ``cbp_etj_biorefinery_poplar.py``.
It builds the baseline integrated biorefinery, then applies the pellet
scenario via ``apply_pellet_scenario()``, and proceeds to reporting,
sensitivity analysis, and the pellet-price breakeven sweep that was
identified as a Dr. Shi meeting deliverable (Session 2026-06-08).

Workflow
--------
1. Call ``build_integrated_biorefinery()`` (baseline, no pellets).
2. Call ``apply_pellet_scenario()`` to:
   - Mix S401 press cake + AD centrifuge cake into the pellet train feed.
   - Disconnect solid fuels from BT; swap boiler cost to Matche.com gas
     boiler basis (Lynd Case 4).
   - Build pellet train units (Dryer → Grinder → HammerMill → PelletMill
     → PelletCooler → Screen → Bagging).
   - Re-simulate the extended system and re-solve MSSP.
3. Report MSSP breakdown and co-product credits for the pellet scenario.
4. Run the pellet-price breakeven sweep (``pellet_breakeven_sweep``).
5. Optionally run Monte Carlo / Morris screening on the pellet scenario.

Output directory
----------------
All outputs go to::

    CBP_Biorefinery/Output/CBP_ETJ_IA_past_poplar_pellet/

(parallel to the baseline ``CBP_ETJ_IA_past_poplar/`` directory).

Pellet price constants
-----------------------
``PELLET_PRICE_2014 = 0.18 $/kg``  — Lynd 2017 direct ($180/Mg, 2014$).
``PELLET_PRICE_2024 = 0.331 $/kg`` — WPU0812 inflation-adjusted (2024$).

Run as script
-------------
::

    python cbp_etj_biorefinery_poplar_pellet.py

This executes the ``if __name__ == '__main__'`` block, which runs the full
baseline → pellet → sweep → GSA pipeline.

To run only the breakeven sweep (e.g. during debugging)::

    python -c "
    from cbp_etj_biorefinery_poplar import build_integrated_biorefinery
    from cbp_etj_biorefinery_poplar_pellet import run_pellet_scenario
    result = build_integrated_biorefinery()
    run_pellet_scenario(result, run_gsa=False)
    "

References
----------
Lynd et al. 2017 Case 4 (Advanced Case):
    Lynd, L. R. et al. Cellulosic ethanol: status and innovation.
    Current Opinion in Biotechnology 45, 202–211 (2017).
    SI Table S.2; Case4_advanced_case.xlsm CAPEX sheet.

Sultana et al. 2010 (pellet equipment costs):
    Sultana, A. et al. A review of production of waste-based pellets.
    Bioresour. Technol. 101, 5609–5621 (2010).
"""

# ---------------------------------------------------------------------------
# Path bootstrap (identical strategy to cbp_etj_biorefinery_poplar.py)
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

_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ')
_ATJ_ROOT = _ATJ_ROOT / 'ATJ'

for _p in [str(_CBP_BIOREFINERY), str(_ATJ_ROOT)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Pellet scenario output goes to a *separate* directory from the baseline,
# so the two sets of outputs never clobber each other.
_OUTPUT_DIR = _CBP_BIOREFINERY / 'Output' / 'humbird_poplar'

print("--- Path bootstrap (pellet scenario) ---")
print(f"  CBP_Biorefinery : {_CBP_BIOREFINERY}")
print(f"  ATJ root        : {_ATJ_ROOT}")
print(f"  Output dir      : {_OUTPUT_DIR}")
print("----------------------------------------")





import Cellulosic_Ethanol_BioSTEAM  # Modified from Cortes-Peña et al [3]
from biorefineries.tea import create_cellulosic_ethanol_tea
from chaospy import distributions as shape
import biosteam as bst
import matplotlib as mpl
import biosteam as bst
import thermosteam as tmo
from biosteam import stream_kwargs
import pandas as pd
import biosteam as bst
import thermosteam as tmo
from Cellulosic_Ethanol_BioSTEAM import load_process_settings_kay as load_process_settings

Rxn = tmo.reaction.Reaction
ParallelRxn = tmo.reaction.ParallelReaction
from biosteam.units.decorators import cost
from biorefineries.tea import cellulosic_ethanol_tea
from cbp_reactor import Consolidated_Bioprocessing_Units
from gsa import Construct_Model_At_Scales, Run_Morris, Run_simulation


# =============================================================================
# GLOBAL CONFIGURATION
# These settings apply to all BioSTEAM[3] cost calculations in this session
# and must be set before any flowsheet is constructed.
# =============================================================================

# Chemical Engineering Plant Cost Index (CEPCI), 2024 annual average ≈ 800.
# All equipment purchase costs are scaled to 2024 USD using this index.
# Source: Chemical Engineering magazine, CEPCI annual index 2024.
bst.settings.CEPCI = 800

# U.S. average industrial electricity price, 2024 annual average = 8.13 ¢/kWh.
# Source: Harnish[9], Electric Power Monthly, Table 5.3, Industrial sector, 2024 annual avg.
bst.settings.electricity_price = 0.0813  # USD/kWh;[9]

feedstock_name = "poplar"
def Build_Flowsheet():
    """
    Construct the CBP poplar ethanol flowsheet, simulate, and run TEA.

    Feedstock: Poplar BTR. Builds on the NREL cellulosic ethanol
    baseline[2] using the BioSTEAM[3] simulation framework. Replaces Areas 200
    and 300 with the CBP reactor R337 per Lynd et al[1] Scenario 3.
    """

    # Instantiate the NREL cellulosic ethanol biorefinery template[3,2].
    # Feedstock flow rate and solids loading from Lynd et al.1, Table S.1 (corn stover at 20%
    # moisture, 2,756 dry tons/day = 104,229 kg/hr).
    load_process_settings.load_settings()
    cs = Cellulosic_Ethanol_BioSTEAM.Biorefinery("poplar ethanol", feedstock_kwargs=stream_kwargs(
        'poplar',
                Arabinan=0.012006,
        Galactan=0.012354,
        Glucan=0.384801,    # Literature poplar composition; McKendry 2002
        Xylan=0.235596,
        Mannan=0.012006,
        Lignin=0.22359,
        Ash=0.002088,
        Extract=0.038976,
        Water=0.161223,
        total_flow=104229.16,  # kg/hr; same design throughput as corn stover base[1], Table S.1
        units='kg/hr',
        price=70/907.185,       # $/kg placeholder; overwritten below
    ))
    poplar_stream = cs.flowsheet.stream['poplar']
    print(poplar_stream)
    cs.U101.ins[0] = poplar_stream
    cs.U101.ins[0].price = 70/907.15 * 263.337/289.664  # $/kg; BTR[12] price basis (2022) adjusted to 2024 using CEPCI[6,8]
    # Register modified chemical property package with BioSTEAM[3] global settings.
    chemicals = Cellulosic_Ethanol_BioSTEAM.chemicals_new.create_cellulosic_ethanol_chemicals()
    bst.settings.set_thermo(chemicals)
    load_process_settings.load_settings()
    
    # cellulosic.load_process_settings() loads NREL[2] utility costs and process
    # defaults but resets bst.CE to 525.4 (NREL 2007 basis[2]). Must reset CEPCI
    # immediately after to restore the 2024 value.
    print("bst.CE after load_process_settings:", bst.CE)  # confirms reset to 525.4
    bst.settings.CEPCI = 800  # restore 2024 CEPCI after load_process_settings() override
    print("bst.CE after reset:", bst.CE)  # confirms 800
    flowsheet_sys = cs.flowsheet.create_system('flowsheet_sys')
    flowsheet_sys.simulate()
    #cs.sys.save_report("poplar_EH_report.xlsx")

    return flowsheet_sys

if __name__ == "__main__":
    cs = Build_Flowsheet()
    cs.save_report("poplar_EH_report.xlsx")
    print("your mom")
