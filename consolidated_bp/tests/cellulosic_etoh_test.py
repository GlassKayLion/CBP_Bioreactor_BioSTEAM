# Global imports

from biorefineries.tea import create_cellulosic_ethanol_tea
from chaospy import distributions as shape
import biosteam as bst
import matplotlib as mpl
from biosteam import stream_kwargs
import pandas as pd
import biosteam as bst
import thermosteam as tmo

from biorefineries.cellulosic.systems.cellulosic_ethanol import create_cellulosic_ethanol_system
from biorefineries.tea import cellulosic_ethanol_tea

# Local files in project
from CBP_Biorefinery import Cellulosic_Ethanol_BioSTEAM
from CBP_Biorefinery.Cellulosic_Ethanol_BioSTEAM import load_process_settings_kay as load_process_settings
from CBP_Biorefinery.feedstock_composition import calc_feedstock_kwargs, calc_feedstock_kwargs_kubis_aspen, calc_solids_loading_water,  KUBIS_ASPEN_CORNSTOVER_DRY_MASS_KG_HR, SOLIDS_LOADING, AS_DELIVERED_MOISTURE, TOTAL_FLOW
from CBP_Biorefinery.cbp_reactor import Consolidated_Bioprocessing_Units

# Create and register the chemical package
chems = (
    Cellulosic_Ethanol_BioSTEAM.chemicals_new
    .create_cellulosic_ethanol_chemicals()
)
bst.settings.set_thermo(chems)

# Cost settings used in CBP_Modified_Biorefinery.py
bst.settings.CEPCI = 800
bst.settings.electricity_price = 0.0813

# Define corn stover as a group of dry components
dry_composition = KUBIS_ASPEN_CORNSTOVER_DRY_MASS_KG_HR
dry_total = sum(dry_composition.values())

chems.define_group(
    name='CornStover',
    IDs=list(dry_composition),
    composition=[mass / dry_total for mass in dry_composition.values()],
    wt=True,
)

# TOTAL_FLOW is the total wet feed flow in kg/hr
wet_flow = TOTAL_FLOW
moisture = AS_DELIVERED_MOISTURE  # 0.20: water / total wet mass

cornstover_in = bst.Stream(
    'corn_stover',
    CornStover=wet_flow * (1 - moisture),
    Water=wet_flow * moisture,
    phase='l',
    units='kg/hr',
    price=70 / 907.15,  # Same placeholder $/kg as the original script
)

cornstover_in.show()

etoh_system = create_cellulosic_ethanol_system(ins=cornstover_in)
etoh_system.simulate()

