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
Rxn = tmo.reaction.Reaction
ParallelRxn = tmo.reaction.ParallelReaction
from biosteam.units.decorators import cost
from biorefineries.tea import cellulosic_ethanol_tea
from cbp_reactor import Consolidated_Bioprocessing_Units
from biorefineries import cellulosic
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
    cs.U101.ins[0] = poplar_stream
    cs.U101.ins[0].price = 70/907.15 * 263.337/289.664  # $/kg; BTR[12] price basis (2022) adjusted to 2024 using CEPCI[6,8]
    # Register modified chemical property package with BioSTEAM[3] global settings.
    chemicals = Cellulosic_Ethanol_BioSTEAM.chemicals_new.create_cellulosic_ethanol_chemicals()
    bst.settings.set_thermo(chemicals)

    # cellulosic.load_process_settings() loads NREL[2] utility costs and process
    # defaults but resets bst.CE to 525.4 (NREL 2007 basis[2]). Must reset CEPCI
    # immediately after to restore the 2024 value.
    cellulosic.load_process_settings()
    print("bst.CE after load_process_settings:", bst.CE)  # confirms reset to 525.4
    bst.settings.CEPCI = 800  # restore 2024 CEPCI after load_process_settings() override
    print("bst.CE after reset:", bst.CE)  # confirms 800
