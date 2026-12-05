# Global imports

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


# Local files in project
from CBP_Biorefinery import Cellulosic_Ethanol_BioSTEAM
from CBP_Biorefinery.cbp_reactor_new import Consolidated_Bioprocessing_Units
from consolidated_bp.chemicals import create_cellulosic_ethanol_chemicals
from consolidated_bp.settings import apply_settings
from consolidated_bp.config import load_parameters
from consolidated_bp.units import (
    create_conventional_wastewater_treatment_system,
    HeatIntegratedBinaryDistillation,
    PressureFilter
)

from consolidated_bp.units.past_tank import PasteurizationTank



from consolidated_bp.feedstocks import create_cornstover_stream, calc_solids_loading_water
parameters = apply_settings()


chems = create_cellulosic_ethanol_chemicals()
bst.settings.set_thermo(chems)    



cornstover_in = create_cornstover_stream(chems)



# FeedstockHandling is just a cost decorator that uses economy of scale scale up wih the 
# sizing unit specified, in this case, it is sized with respect to the flow rate of feed

CBP_FEED_HANDLER = bst.units.FeedStockHandling('CBP_FEED_HANDLER', ins=cornstover_in)


water_required = calc_solids_loading_water(
    cornstover_in,
    solids_loading=parameters["process"]["solids_loading"]["value"],
)


# Create the additional process-water stream 
water_for_solids_loading = bst.Stream(
    'water_for_solids_loading',
    Water=water_required,
    units='kg/hr',
    P = 5*101325,               
    T= parameters["process"]["fresh_makeup_water_temperature"]["value"] + 273.15,                  
    price=parameters["economic"]["fresh_makeup_water"]["value"]
)

# Recycle stream which is the basically the saturated and pressurized steam generated from the heat recovery
# loop of the rectification colmmn
pressurized_recovered_steam = bst.Stream(
    'pressurized_recovered_steam',
    Water=0,
    phase='g',
    P=1.2 * 101325,
)





makeup_water = water_required - pressurized_recovered_steam.imass['Water']
water_for_solids_loading.imass['Water'] = makeup_water

# Recover heat from the 105°C slurry to preheat dilution water.
process_water_heater = bst.HXprocess(
    'process_water_heater',
    ins=[water_for_solids_loading, ''],
    outs=['heated_process_water', 'cooled_slurry'],
    dT=5,
    T_lim0=50 + 273.15,
)


@process_water_heater.add_specification(run=True)
def update_makeup_water():
    makeup_water = (
        water_required
        - pressurized_recovered_steam.imass['Water']
    )
    if makeup_water < 0:
        raise ValueError(
            'Recovered steam exceeds the solids-loading water requirement.'
        )
    water_for_solids_loading.imass['Water'] = makeup_water


# First mix only corn stover and preheated dilution water.
CBP_MIX_SLURRY = bst.Mixer(
    'CBP_MIX_SLURRY',
    ins=[
        CBP_FEED_HANDLER.outs[0],
        process_water_heater.outs[0],
    ],
    outs='slurry_mixed',
    rigorous=True,
)


# Water at 50°C does not ensure that the mixed slurry is at 50°C.
# This unit establishes the requested slurry temperature explicitly.
slurry_temperature_conditioner = bst.HXutility(
    'slurry_temperature_conditioner',
    ins=CBP_MIX_SLURRY.outs[0],
    outs='slurry_at_50C',
    T=50 + 273.15,
)


# Raise slurry pressure before recovered-steam injection.
slurry_pump = bst.Pump(
    'slurry_pump',
    ins=slurry_temperature_conditioner.outs[0],
    outs='pressurized_slurry',
    P=1.2 * 101325,
)


# Inject recovered steam after slurry preparation and pressurization.
steam_slurry_mixer = bst.Mixer(
    'steam_slurry_mixer',
    ins=[
        slurry_pump.outs[0],
        pressurized_recovered_steam,
    ],
    outs='steam_heated_slurry',
    rigorous=True,
)


# Supply the remaining heat needed to reach 105°C.
slurry_heater = bst.HXutility(
    'slurry_heater',
    ins=steam_slurry_mixer.outs[0],
    outs='slurry_at_105C',
    T=105 + 273.15,
    heat_only=True,
)


pasteurization_tank = PasteurizationTank(
    'pasteurization_tank',
    ins=slurry_heater.outs[0],
    outs='held_slurry',
    tau=0.5,          # Residence time, hr
    V_wf=0.8,         # Working volume / total tank volume
    T=105 + 273.15,   # Maintained temperature, K
)

# Recover heat from slurry after its 30-minute hold.
process_water_heater.ins[1] = pasteurization_tank.outs[0]



# This cooled slurry continues to the existing CBP reactor.
slurry = process_water_heater.outs[1]

handled_feed = CBP_FEED_HANDLER.outs[0]
hot_water = process_water_heater.outs[0]



UREA_IN = bst.Stream('UREA_IN', Urea = 158.92, units='kg/hr')  
CSL_IN = bst.Stream(ID = 'CSL_IN', CSL = 2666.67, units='kg/hr')   

CBP_RXR = Consolidated_Bioprocessing_Units(     # CBP reactor
    ID='CBP_RXR', ins=[slurry, UREA_IN, CSL_IN])


# Recalculate nutrient doses whenever the reactor runs
@CBP_RXR.add_specification(run=True)
def update_nutrient_flows():
    CSL_IN.imass['CSL'] = 0.0064 * CBP_RXR.ins[0].F_mass
    UREA_IN.imass['Urea'] = 0.387 * CBP_RXR.ins[0].F_vol

vent = CBP_RXR.outs[0]   # Gaseous stream
broth = CBP_RXR.outs[1]  # Liquid stream with high ethanol concentration

# The outlets of the CBP reactor are at a higher temperature (60 C), than the comparable stream in the conventional 
# cellulosic ethanol model leaving saccharification and co-fermentation (32C), hence all the downstream unit operations operate at a slightly
# higher temperature compared to the conventional case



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





# Denaturant used by the original ethanol recovery model.
# Its flow is adjusted internally to match ethanol production.
denaturant = bst.Stream(
    'denaturant',
    Octane=1,
    units='kg/hr',
    price=0.756,
)

# Pump incoming beer
P401 = bst.Pump(
    'P401',
    ins=CBP_BEERTANK.outs[0],
    outs='pressurized_beer',
    P=6 * 101325,
)

# Recover heat from hot column bottoms
# Inlet 0: cold beer; inlet 1: hot pumped bottoms
H401 = bst.HXprocess(
    'H401',
    ins=[P401.outs[0], ''],
    outs=['preheated_beer', 'stillage'],
    phase0='l',
    phase1='l',
    U=1.28,
    dT=10,
)


# Recycled water stream that goes into the pressure filter
# The flow rate of this stream is oddly just 1 kg/hr
# The Humbird model's PFD does not specify the flow rate of recycled water, but BioSTEAMs documentation 
# (https://github.com/BioSTEAMDevelopmentGroup/Bioindustrial-Park/blob/128693ba961f57e6ff383ac575b75175223a20de/biorefineries/cellulosic/systems/cellulosic_ethanol.py)
# specifies it as 1 kg/hr so that is used
recycled_water = tmo.Stream(Water=1,
                            T=47+273.15,
                            P=3.9*101325,
                            units='kg/hr')

S401 = PressureFilter('S401', (H401-1, recycled_water))

# Beer column
D402 = bst.BinaryDistillation(
    'D402',
    ins=H401.outs[0],
    outs=['distilled_beer', 'beer_column_bottoms'],
    P=3.2 * 101325,
    y_top=0.27,
    x_bot=3.9106e-04,
    k=1.4,
    Rmin=0.001,
    LHK=('Ethanol', 'Water'),
    tray_material='Stainless steel 304',
    vessel_material='Stainless steel 304',
    
)
D402.reboiler.U = 1.85

# Pump hot bottoms before heat recovery
P402 = bst.Pump(
    'P402',
    ins=D402.outs[1],
    outs='pressurized_bottoms',
    P=6 * 101325,
)

# Connect hot bottoms to the heat exchanger
H401.ins[1] = P402.outs[0]

# Name the two products from this section
distilled_beer = D402.outs[0]
stillage = H401.outs[1]

# Group equipment and converge the heat-integration loop
beer_distillation = bst.System.from_units(
    'beer_distillation',
    units=[P401, H401, S401, D402, P402],
)



# Feed from the beer column
distilled_beer = D402.outs[0]

denaturant = bst.Stream(
    'denaturant',
    Octane=1,
    units='kg/hr',
    price=0.756,
)

# Mix distilled beer with molecular-sieve recycle
M402 = bst.Mixer(
    'M402',
    ins=[distilled_beer, ''],
    outs='rectifier_feed',
)

# Water to be heated by the rectification-column condenser
recovery_water = bst.Stream(
    'recovery_water',
    Water=33,
    units='kmol/hr',
    T=33 + 273.15,    # Kubis et al
    P=1*101325,       # Kubis et al 
    phase='l',
)


D403 = HeatIntegratedBinaryDistillation(
    'D403',
    ins=[M402.outs[0], recovery_water],
    outs=[
        'rectifier_overhead',
        'rectifier_bottoms',
        'recovered_steam',
    ],
    x_bot=3.9106e-06,
    y_top=0.80805,
    k=1.4,
    Rmin=0.01,
    LHK=('Ethanol', 'Water'),
    tray_material='Stainless steel 304',
    vessel_material='Stainless steel 304',
    P=3.2 * 101325,
    is_divided=True,
    recovery_dT=10,
)
D403.reboiler.U = 1.85

# Recover water from the column bottoms
P403 = bst.Pump(
    'P403',
    ins=D403.outs[1],
    outs='recycle_process_water',
)

# Superheat overhead vapor before dehydration
H402 = bst.HXutility(
        'H402',
    ins=D403.outs[0],
    outs='superheated_ethanol',
    T=115 + 273.15,
    V=1,
    heat_only=True,
)

# Molecular-sieve dehydration
# The split specifies the fraction sent to outlet 0 (recycle).
U401 = bst.MolecularSieve(
    'U401',
    ins=H402.outs[0],
    outs=['sieve_recycle', 'dehydrated_ethanol'],
    split=(2165.14 / 13356.04, 1280.06 / 1383.85),
    order=('Ethanol', 'Water'),
)

# Close the recycle connection
M402.ins[1] = U401.outs[0]

# Condense dehydrated ethanol
H403 = bst.HXutility(
    'H403',
    ins=U401.outs[1],
    outs='condensed_ethanol',
    V=0,
    T=340,
)

# Ethanol day tank and pump (awkward name, but this is temporary storage for ethanol before denaturant is added)
T701 = bst.StorageTank(
    'T701',
    ins=H403.outs[0],
    outs='stored_ethanol',
    tau=12,
    vessel_type='Floating roof',
    vessel_material='Carbon steel',
)

P701 = bst.Pump(
    'P701',
    ins=T701.outs[0],
    outs='ethanol_to_denaturing',
)

# Denaturant storage and pump
T702 = bst.StorageTank(
    'T702',
    ins=denaturant,
    outs='stored_denaturant',
    tau=7 * 24,
    vessel_type='Floating roof',
    vessel_material='Carbon steel',
)

P702 = bst.Pump(
    'P702',
    ins=T702.outs[0],
    outs='denaturant_to_mixer',
)

# Combine denaturant and ethanol
M701 = bst.Mixer(
    'M701',
    ins=[P702.outs[0], P701.outs[0]],
    outs='denatured_ethanol',
)

# kg denaturant per kg of the incoming ethanol-rich stream.
M701.denaturant_fraction = 0.022

@M701.add_specification(run=True, impacted_units=[T702])
def adjust_denaturant():
    ethanol_stream = M701.ins[1]
    denaturant.imol['Octane'] = (
        M701.denaturant_fraction * ethanol_stream.F_mass / 114.232
    )

# Final product storage
T703 = bst.StorageTank(
    'T703',
    ins=M701.outs[0],
    outs='ethanol_product',
    tau=6.5 * 24,
    vessel_type='Floating roof',
    vessel_material='Carbon steel',
)

ethanol_product = T703.outs[0]
recycle_process_water = P403.outs[0]

# Group the units so BioSTEAM converges the sieve recycle
ethanol_purification = bst.System(
    'ethanol_purification',
    path=(
        M402, D403, P403, H402, U401,
        H403, T701, P701, T702, P702, M701, T703,
    ),
    recycle=U401.outs[0],
)




steam_compressor = bst.IsentropicCompressor(
    'steam_compressor',
    ins=D403.recovered_steam,
    outs=pressurized_recovered_steam,
    P=1.2 * 101325,
    eta=0.75,  
)


# Initial guess for the water returning to the mixer.
heated_process_water = process_water_heater.outs[0]
heated_process_water.copy_like(water_for_solids_loading)

slurry_heat_recovery = bst.System(
    'slurry_heat_recovery',
    path=(
        CBP_MIX_SLURRY,
        slurry_temperature_conditioner,
        slurry_pump,
        steam_slurry_mixer,
        slurry_heater,
        pasteurization_tank,
        process_water_heater,
    ),
    recycle=heated_process_water,
)

cbp_sys = bst.System(
    'cbp_sys',
    path=(
        CBP_FEED_HANDLER,
        slurry_heat_recovery,
        CBP_RXR,
        CBP_VENT_SCRUB,
        CBP_MIX_BROTHVENT,
        CBP_BEERTANK,
        beer_distillation,
        ethanol_purification,
        steam_compressor,
    ),
    recycle=pressurized_recovered_steam,
)



etoh_ww = S401.outs[1]   # Wastewater stream from pressure filter after processing beer stillage
etoh_solids = S401.outs[0]   # Cake produced from pressure filter after processing beer stillage

WWT = create_conventional_wastewater_treatment_system(
    'WWT',
    ins=etoh_ww,
)


ww_sludge = WWT.outs[1]
concentrated_cake = S401.outs[0]

mixer = bst.Mixer(ins = (ww_sludge, concentrated_cake), rigorous = True)

flash = bst.units.Flash(ins = mixer-0, T = 100.5+273.15, P = 101325)
from consolidated_bp.units.pellets import create_pellet_system



pellet_sys = create_pellet_system(pellet_feed=flash.outs[1],
                                  pellets='PELLETS_OUT',)

pellets = pellet_sys.products[0]

gas_mixer= bst.Mixer('MIX_BT_gas', ins=WWT.outs[0])

BT = bst.facilities.BoilerTurbogenerator('BT')
BT.ins[1] = gas_mixer.outs[0]   # Connecting biogas from WW treatment 
BT.satisfy_system_electricity_demand = False


# Combine ethanol production and pellet production.
complete_sys = bst.System(
    'complete_sys',
    path=(cbp_sys, WWT, mixer, flash, pellet_sys),
    facilities=[gas_mixer, BT],
)

complete_sys.operating_hours = 8400



complete_sys.set_tolerance(
    mol=1e-4,     # Absolute component-flow tolerance [kmol/hr]
    rmol=1e-6,   # Relative component-flow tolerance
    T=1e-3,      # Temperature tolerance [K]
    rT=1e-6,
    maxiter=100,
    subsystems=True,
)
complete_sys.simulate()



