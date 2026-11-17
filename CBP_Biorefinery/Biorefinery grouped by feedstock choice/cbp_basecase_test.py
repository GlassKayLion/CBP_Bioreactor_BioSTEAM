from biorefineries.tea import create_cellulosic_ethanol_tea
from chaospy import distributions as shape
import biosteam as bst
import matplotlib as mpl
from biosteam import stream_kwargs
import pandas as pd
import biosteam as bst
import thermosteam as tmo
Rxn = tmo.reaction.Reaction
ParallelRxn = tmo.reaction.ParallelReaction
from biosteam.units.decorators import cost
from biorefineries.tea import cellulosic_ethanol_tea
from biorefineries.ethanol import create_ethanol_purification_system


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


from CBP_Biorefinery.Cellulosic_Ethanol_BioSTEAM import units


# FeedstockHandling is just a cost decorator that uses economy of scale scale up wih the 
# sizing unit specified, in this case, it is sized with respect to the flow rate of feed

CBP_FEED_HANDLER = units.FeedStockHandling('CBP_FEED_HANDLER', ins=cornstover_in)

CBP_FEED_HANDLER.ins[0].show()

water_required = calc_solids_loading_water(     # Calculating the water required for solids loading
    cornstover_in, 
    solids_loading=SOLIDS_LOADING,
)


# Run feedstock handling to populate the outlet streams
CBP_FEED_HANDLER.simulate()

# Create the additional process-water stream 
water_for_solids_loading = bst.Stream(
    'water_for_solids_loading',
    Water=water_required,
    units='kg/hr',
    T=55 + 273.15,
    price=0.00025353160151260924,   # Where is this price from?
)

# Mix handled corn stover (from feedstck handling) with process water
CBP_MIX_SLURRY = bst.Mixer(
    'CBP_MIX_SLURRY',
    ins=[CBP_FEED_HANDLER.outs[0], water_for_solids_loading],
    outs='slurry_mixed',
)

CBP_MIX_SLURRY.simulate()
CBP_MIX_SLURRY.outs[0].show()


slurry = CBP_MIX_SLURRY.outs[0]

# Urea flow rate calculation
# 0.387 is urea dosing concentration per incoming slurry volume
# Value from Kubis et al 2023 SI Appendix A.2 Table 2
UREA_FLOW = 0.387 * slurry.F_vol     # [kg/hr]


# CSL flow rate calculation
# 0.0064 is 0.64% or 6.4 kg of CSl for every 1000 kg of slurry
# Value from Kubis et al 2023 SI Appendix A.2 Table 2
CSL_FLOW = 0.0064 *  slurry.F_mass  # [kg/hr]



UREA_IN = bst.Stream('UREA_IN', DAP = UREA_FLOW, units='kg/hr')  
CSL_IN = bst.Stream(ID = 'CSL_IN', CSL = CSL_FLOW, units='kg/hr')   



CBP_RXR = Consolidated_Bioprocessing_Units(     # CBP reactor
    ID='CBP_RXR', ins=[CBP_MIX_SLURRY-0, UREA_IN, CSL_IN])

CBP_RXR.simulate()


vent = CBP_RXR.outs[0]
broth = CBP_RXR.outs[1]


# Water used to scrub the reactor vent gas
scrubbing_water = bst.Stream(
    'scrubbing_water',
    Water=26836,   # From Humbird et al 2011, process water flow rate for vent
    units='kg/hr',
)

# Recovers from the reactor vent into scrubbing water
# So the only thing that is vented is CO2 and O2
CBP_VENT_SCRUB = bst.VentScrubber(
    'CBP_VENT_SCRUB',
    ins=[scrubbing_water, vent],
    outs=['scrubbed_vent', 'scrubber_liquid'],
    gas=('CO2', 'NH3', 'O2'),
)


# Scaling dosing water to vent flow rate from Humbird et al 2011
water_dosing_factor = (
    scrubbing_water.imol['Water'] / 21202.490455845436
)

@CBP_VENT_SCRUB.add_specification(run=True)
def update_scrubbing_water():
    scrubbing_water.imol['Water'] = (
        water_dosing_factor * CBP_VENT_SCRUB.ins[1].F_mass
    )


# CBP_MIX_BROTHVENT: combine fermented broth with recovered scrubber liquid
CBP_MIX_BROTHVENT = bst.Mixer(
    'CBP_MIX_BROTHVENT',
    ins=[broth, CBP_VENT_SCRUB.outs[1]],
    outs='combined_broth',
)

# CBP_BEERTANK: beer tank before downstream ethanol recovery
CBP_BEERTANK = bst.units.BeerTank(
    'CBP_BEERTANK',
    ins=CBP_MIX_BROTHVENT.outs[0],
    outs='beer',
)

CBP_VENT_SCRUB.simulate()
CBP_MIX_BROTHVENT.simulate()
CBP_BEERTANK.simulate()

#CBP_VENT_SCRUB.outs[0].show()  # Gas leaving the scrubber
# CBP_BEERTANK.outs[0].show()  # Beer sent to downstream recovery


# Denaturant used by the original ethanol recovery model.
# Its flow is adjusted internally to match ethanol production.
denaturant = bst.Stream(
    'denaturant',
    Octane=1,
    units='kg/hr',
    price=0.756,
)

# Create the recovery equipment and connect your beer tank outlet
ethanol_recovery, recovery_units = create_ethanol_purification_system(
    ins=[CBP_BEERTANK.outs[0], denaturant],
    outs=['ethanol_product', 'stillage', 'recycle_process_water'],
    udct=True,
    IDs={
        'Beer pump': 'P401',
        'Beer column heat exchange': 'H401',
        'Beer column': 'D402',
        'Beer column bottoms product pump': 'P402',
        'Distillation': 'D403',
        'Distillation bottoms product pump': 'P403',
        'Ethanol-denaturant mixer': 'M701',
        'Recycle mixer': 'M402',
        'Heat exchanger to superheat vapor to molecular sieves': 'H402',
        'Molecular sieves': 'U401',
        'Ethanol condenser': 'H403',
        'Ethanol day tank': 'T701',
        'Ethanol day tank pump': 'P701',
        'Denaturant storage': 'T702',
        'Denaturant pump': 'P702',
        'Product tank': 'T703',
    },
)

# Match the adjustments made in the original cellulosic model
recovery_units['H401'].dT = 10
recovery_units['D402'].k = 1.4
recovery_units['D403'].k = 1.4

ethanol_recovery.simulate()

ethanol_product, stillage, recycle_process_water = ethanol_recovery.outs

