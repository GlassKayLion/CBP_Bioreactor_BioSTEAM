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
from consolidated_bp.chemicals import create_cellulosic_ethanol_chemicals
from consolidated_bp.settings import apply_settings
from consolidated_bp.feedstocks import create_cornstover_stream, calc_solids_loading_water
from consolidated_bp.units import (
    PasteurizationTank,
    Consolidated_Bioprocessing_Units,
    HeatIntegratedBinaryDistillation,
    PressureFilter,
    MolecularSieve,
    Boiler as GasBoiler,

    create_conventional_wastewater_treatment_system,
    create_pellet_system,
)

from consolidated_bp.feed_composition_kay import calc_feedstock_kwargs, calc_feedstock_kwargs_kubis_aspen, calc_solids_loading_water,  KUBIS_ASPEN_CORNSTOVER_DRY_MASS_KG_HR, SOLIDS_LOADING, AS_DELIVERED_MOISTURE, TOTAL_FLOW
from consolidated_bp.tea import create_cellulosic_ethanol_tea
from biosteam.wastewater.high_rate.utils import compute_stream_COD
from consolidated_bp.systems.high_rate_wwt import (
    create_high_rate_wastewater_treatment_system,
)


parameters = apply_settings()
economics = parameters["economic"]

# Creating chemicals and the thermo object
chems = create_cellulosic_ethanol_chemicals()
bst.settings.set_thermo(chems)    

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





