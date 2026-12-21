# Global imports
import biosteam as bst
import thermosteam as tmo
import numpy as np, pandas as pd
from biosteam import main_flowsheet as F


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
    BoilerTurbogenerator as GasBoilerTurbogenerator,
    create_pellet_system,
)

from consolidated_bp.tea import create_cellulosic_ethanol_tea
from consolidated_bp.systems.high_rate_wwt import (
    create_high_rate_wastewater_treatment_system,
)

parameters = apply_settings()
economics = parameters["economic"]

# Creating chemicals and the thermo object
chems = create_cellulosic_ethanol_chemicals()
bst.settings.set_thermo(chems)    


# Creating the cornstover stream
cornstover_in = create_cornstover_stream(chems)

# FeedstockHandling is just a cost decorator that uses economy of scale scale up wih the 
# sizing unit specified, in this case, it is sized with respect to the flow rate of feed

feed_handler = bst.units.FeedStockHandling('U101', ins=cornstover_in, outs = 'handled_feed')


water_required = calc_solids_loading_water(
    cornstover_in,
    solids_loading=parameters["process"]["solids_loading"]["value"],
)


# Create the additional process-water stream 
water_for_solids_loading = bst.Stream(
    'water_for_solids_loading',
    Water=water_required,
    units='kg/hr',
    P = parameters["process"]["makeup_water_pressure"]["value"],               
    T= parameters["process"]["makeup_water_temperature"]["value"] + 273.15,                  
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
    'H101',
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
slurry_mixer = bst.Mixer(
    'M101',
    ins=[
        feed_handler.outs[0],
        process_water_heater.outs[0],
    ],
    outs='slurry_mixed',
    rigorous=True,
)


# Water at 50°C does not ensure that the mixed slurry is at 50°C.
slurry_temperature_conditioner = bst.HXutility(
    'H102',
    ins=slurry_mixer.outs[0],
    outs='slurry_at_50C',
    T=50 + 273.15,
)


# Raise slurry pressure before recovered-steam injection.
slurry_pump = bst.Pump(
    'P101',
    ins=slurry_temperature_conditioner.outs[0],
    outs='pressurized_slurry',
    P=1.2 * 101325,
)


# Inject recovered steam after slurry preparation and pressurization.
steam_slurry_mixer = bst.Mixer(
    'M102',
    ins=[
        slurry_pump.outs[0],
        pressurized_recovered_steam,
    ],
    outs='steam_heated_slurry',
    rigorous=True,
)


# Supply the remaining heat needed to reach 105°C (pastuerization temperature)
slurry_heater = bst.HXutility(
    'H103',
    ins=steam_slurry_mixer.outs[0],
    outs='slurry_at_105C',
    T=parameters["process"]["pastuerization_temp"]["value"],
    heat_only=True,
)


pasteurization_tank = PasteurizationTank(
    'T101',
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

handled_feed = feed_handler.outs[0]
hot_water = process_water_heater.outs[0]



# Initial guess for the water returning to the mixer.
heated_process_water = process_water_heater.outs[0]
heated_process_water.copy_like(water_for_solids_loading)

slurry_heat_recovery = bst.System(
    'slurry_heat_recovery',
    path=(
        slurry_mixer,
        slurry_temperature_conditioner,
        slurry_pump,
        steam_slurry_mixer,
        slurry_heater,
        pasteurization_tank,
        process_water_heater,
    ),
    recycle=heated_process_water,
)



cbp_cooler = bst.HXutility(ins = slurry, T = 55+273.15, rigorous = False)



UREA_IN = bst.Stream(
    "urea for cbp",
    Urea=158.92,
    units="kg/hr",
    price=economics["urea_price"]["value"],
)

CSL_IN = bst.Stream(
    "csl for cbp",
    CSL=2666.67,
    units="kg/hr",
    price=economics["csl_price"]["value"],
)

cbp_reactor = Consolidated_Bioprocessing_Units(     # CBP reactor
    ID='R201', ins=[cbp_cooler.outs[0], UREA_IN, CSL_IN],
    outs = ('vent', 'broth'))


# Recalculate nutrient doses whenever the reactor runs
@cbp_reactor.add_specification(run=True)
def update_nutrient_flows():
    CSL_IN.imass['CSL'] = 0.0064 * cbp_reactor.ins[0].F_mass
    UREA_IN.imass['Urea'] = 0.387 * cbp_reactor.ins[0].F_vol

vent = cbp_reactor.outs[0]   # Gaseous stream
broth = cbp_reactor.outs[1]  # Liquid stream with high ethanol concentration

# The outlets of the CBP reactor are at a higher temperature (60 C), than the comparable stream in the conventional 
# cellulosic ethanol model leaving saccharification and co-fermentation (32C), hence all the downstream unit operations operate at a slightly
# higher temperature compared to the conventional case



# Water used to scrub the reactor vent gas
scrubbing_water = bst.Stream(
    'scrubbing_water',
    Water=26836,   # From Humbird et al 2011, process water flow rate for vent
    units='kg/hr',
    price=economics["fresh_makeup_water"]["value"],
)

# Recovers from the reactor vent into scrubbing water
# So the only thing that is vented is CO2 and O2
vent_scrubber = bst.VentScrubber(
    'S201',
    ins=[scrubbing_water, vent],
    outs=['scrubbed_vent', 'scrubber_liquid'],
    gas=('CO2', 'NH3', 'O2'),
)


# Scaling dosing water to vent flow rate from Humbird et al 2011
water_dosing_factor = (
    scrubbing_water.imol['Water'] / 21202.490455845436
)

@vent_scrubber.add_specification(run=True)
def update_scrubbing_water():
    scrubbing_water.imol['Water'] = (
        water_dosing_factor * vent_scrubber.ins[1].F_mass
    )


# Combining fermented broth with recovered scrubber liquid
broth_scrub_mixer = bst.Mixer(
    'M201',
    ins=[broth, vent_scrubber.outs[1]],
    outs='combined_broth',
)

# Beer tank before downstream ethanol recovery
beer_tank = bst.units.BeerTank(
    'T201',
    ins=broth_scrub_mixer.outs[0],
    outs='beer',
)


# Denaturant used by the original ethanol recovery model.
# Its flow is adjusted internally to match ethanol production.
denaturant = bst.Stream(
    'denaturant',
    Octane=1,
    units='kg/hr',
    price=economics["denaturant_price"]["value"]
)

# Pump incoming beer
beer_feed_pump = bst.Pump(
    'P301',
    ins=beer_tank.outs[0],
    outs='pressurized_beer',
    P=6 * 101325,
)

# Recover heat from hot column bottoms
# Inlet 0: cold beer; inlet 1: hot pumped bottoms
beer_stillage_heat_ex = bst.HXprocess(
    'H301',
    ins=[beer_feed_pump.outs[0], ''],
    outs=['preheated_beer', 'stillage'],
    phase0='l',
    phase1='l',
    U=1.28,
    dT=5,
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

stillage_pressure_filter = PressureFilter('S301', (beer_stillage_heat_ex.outs[1], recycled_water))
ww_cooler = bst.HXutility(ins = stillage_pressure_filter.outs[1], T = 39.3+273.15)


# Beer column
beer_column = bst.BinaryDistillation(
    'D301',
    ins= beer_stillage_heat_ex.outs[0],
    outs=['distilled_beer', 'beer_column_bottoms'],
    P=3.2 * 101325,
    y_top=0.27,
    x_bot=8.9106e-05,
    k=1.1,
    Rmin=0.001,
    LHK=('Ethanol', 'Water'),
    tray_material='Stainless steel 304',
    vessel_material='Stainless steel 304',
    
)
beer_column.reboiler.U = 1.85

# Pump hot bottoms before heat recovery
beer_col_bottoms_pump = bst.Pump(
    'P302',
    ins=beer_column.outs[1],
    outs='pressurized_bottoms',
    P=6 * 101325,
)

# Connect hot bottoms to the heat exchanger
beer_stillage_heat_ex.ins[1] = beer_col_bottoms_pump.outs[0]

# Name the two products from this section
distilled_beer = beer_column.outs[0]
stillage = beer_stillage_heat_ex.outs[1]

# Group equipment and converge the heat-integration loop
beer_distillation = bst.System.from_units(
    'beer_distillation',
    units=[beer_feed_pump, beer_stillage_heat_ex, stillage_pressure_filter, ww_cooler, beer_column, beer_col_bottoms_pump],
)





# Mix distilled beer with molecular-sieve recycle
rectifier_feed_sieve_recycle_mixer = bst.Mixer(
    'M301',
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


rectification_column = HeatIntegratedBinaryDistillation(
    'D302',
    ins=[rectifier_feed_sieve_recycle_mixer.outs[0], recovery_water],
    outs=[
        'rectifier_overhead',
        'rectifier_bottoms',
        'recovered_steam',
    ],
    x_bot=0.00019563151143798388,
    y_top=0.8282998944033793,
    k=1.2,
    Rmin=0.01,
    LHK=('Ethanol', 'Water'),
    tray_material='Stainless steel 304',
    vessel_material='Stainless steel 304',
    P=3.1 * 101325,
    is_divided=True,
    recovery_dT=5,
)
rectification_column.reboiler.U = 1.85

# Recover water from the column bottoms
rectifier_bottoms_pump = bst.Pump(
    'P303',
    ins=rectification_column.outs[1],
    outs='recycle_process_water',
)

# Superheat overhead vapor before dehydration
etoh_vap_superheater = bst.HXutility(
        'H302',
    ins=rectification_column.outs[0],
    outs='superheated_ethanol',
    T=115 + 273.15,
    V=1,
    heat_only=True,
)

# Molecular-sieve dehydration
# The split specifies the fraction sent to outlet 0 (recycle).
molecular_sieve = MolecularSieve(
    'U301',
    ins=etoh_vap_superheater.outs[0],
    outs=['sieve_recycle', 'dehydrated_ethanol'],
    split=(2165.14 / 13356.04, 1280.06 / 1383.85),
    order=('Ethanol', 'Water'),
)

# Close the recycle connection
rectifier_feed_sieve_recycle_mixer.ins[1] = molecular_sieve.outs[0]

# Condense dehydrated ethanol
dehyd_etoh_condenser = bst.HXutility(
    'H303',
    ins=molecular_sieve.outs[1],
    outs='condensed_ethanol',
    V=0,
    T=340,
)


recycle_process_water = rectifier_bottoms_pump.outs[0]

# Group the units so BioSTEAM converges the sieve recycle
# Ethanol purification: rectification, dehydration, and condensation
ethanol_purification = bst.System(
    'ethanol_purification',
    path=(
        rectifier_feed_sieve_recycle_mixer,
        rectification_column,
        rectifier_bottoms_pump,
        etoh_vap_superheater,
        molecular_sieve,
        dehyd_etoh_condenser,
    ),
    recycle=molecular_sieve.outs[0],
)


# Ethanol day tank and pump (awkward name, but this is temporary storage for ethanol before denaturant is added)
etoh_day_tank = bst.StorageTank(
    'T401',
    ins=dehyd_etoh_condenser.outs[0],
    outs='stored_ethanol',
    tau=12,
    vessel_type='Floating roof',
    vessel_material='Carbon steel',
)

etoh_transfer_pump = bst.Pump(
    'P401',
    ins= etoh_day_tank.outs[0],
    outs= 'ethanol_to_denaturing',
)

# Denaturant storage and pump
denaturant_storage_tank = bst.StorageTank(
    'T402',
    ins=denaturant,
    outs='stored_denaturant',
    tau=7 * 24,
    vessel_type='Floating roof',
    vessel_material='Carbon steel',
)

denaturant_transfer_pump = bst.Pump(
    'P402',
    ins=denaturant_storage_tank.outs[0],
    outs='denaturant_to_mixer',
)

# Combine denaturant and ethanol
etoh_denaturant_mixer = bst.Mixer(
    'M401',
    ins=[denaturant_transfer_pump.outs[0], etoh_transfer_pump.outs[0]],
    outs='denatured_ethanol',
)

# kg denaturant per kg of the incoming ethanol-rich stream.
etoh_denaturant_mixer.denaturant_fraction = 0.022

@etoh_denaturant_mixer.add_specification(run=True, impacted_units=[denaturant_storage_tank])
def adjust_denaturant():
    ethanol_stream = etoh_denaturant_mixer.ins[1]
    denaturant.imol['Octane'] = (
        etoh_denaturant_mixer.denaturant_fraction * ethanol_stream.F_mass / 114.232
    )

# Final product storage
etoh_storage_tank = bst.StorageTank(
    'T403',
    ins=etoh_denaturant_mixer.outs[0],
    outs='ethanol_product',
    tau=6.5 * 24,
    vessel_type='Floating roof',
    vessel_material='Carbon steel',
)

ethanol_product = etoh_storage_tank.outs[0]

# Product finishing: storage, denaturing, and final product storage
product_finishing = bst.System(
    'product_finishing',
    path=(
        etoh_day_tank, etoh_transfer_pump,
        denaturant_storage_tank, denaturant_transfer_pump,
        etoh_denaturant_mixer, etoh_storage_tank,
    ),
)



steam_compressor = bst.IsentropicCompressor(
    'steam_compressor',
    ins=rectification_column.recovered_steam,
    outs=pressurized_recovered_steam,
    P=1.2 * 101325,
    eta=0.75,  
)


cbp_sys = bst.System(
    'cbp_sys',
    path=(
        feed_handler,
        slurry_heat_recovery,
        cbp_cooler,
        cbp_reactor,
        vent_scrubber,
        broth_scrub_mixer,
        beer_tank,
        beer_distillation,
        ethanol_purification,
        product_finishing,
        steam_compressor,
    ),
    recycle=pressurized_recovered_steam,
)


etoh_ww = ww_cooler.outs[0]   # Wastewater stream from pressure filter after processing beer stillage
concentrated_cake = stillage_pressure_filter.outs[0]   # Cake produced from pressure filter after processing beer stillage

WWT = create_high_rate_wastewater_treatment_system(
    'WWT',
    ins=[etoh_ww],
)

PWC = bst.ProcessWaterCenter(
    ins=[
        WWT.outs[3],
        'makeup_RO_water',
        rectifier_bottoms_pump.outs[0],
        'makeup_process_water',
    ],
    outs=['RO_treated_water_2', 'recycled_process_water_2', 'excess_water'],
)
ww_sludge = WWT.outs[2]
mixer = bst.Mixer(ins = (ww_sludge, concentrated_cake), rigorous = True)

flash = bst.units.Flash(ins = mixer-0, T = 100.4+273.15, P = 101325)

# Liquefy the vapor outlets of the flash
flash_trim_condenser = bst.HXutility(
    'H502',
    ins=flash.outs[0],
    outs='flash_condensate',
    V=0,
)

# Cool it to process water temperature 
flash_subcooler = bst.HXutility(
    'H503',
    ins=flash_trim_condenser.outs[0],
    outs='process_water_for_reuse',
    T=parameters["process"]["makeup_water_temperature"]["value"] + 273.15,
    cool_only=True,
)

pellet_sys = create_pellet_system(pellet_feed=flash.outs[1],
                                  pellets='PELLETS_OUT',)

pellets = pellet_sys.products[0]
pellets.price = parameters["economic"]["pellet_price"]["value"]


gas_mixer = bst.Mixer('MIX_BT_gas', ins=WWT.outs[1])
BT = GasBoilerTurbogenerator(
    'BT',
    boiler_efficiency=0.9,
    natural_gas_price=economics['natural_gas_price']['value'],
)
BT.ins[1] = gas_mixer.outs[0]   # Connecting biogas from WW treatment 


HXN = bst.HeatExchangerNetwork('HXN', T_min_app = 5.)

# ---------------------------------------------------------------------
# Plant-wide facilities
# ---------------------------------------------------------------------

# Sized from all chilled-water heat utilities in complete_sys.
CWP = bst.ChilledWaterPackage('CWP')

# Sized from all cooling-water heat utilities in complete_sys.
# Makeup, evaporation, and blowdown are calculated internally.
CT = bst.CoolingTower('CT')


# Cleaning-in-place package
cip_water = bst.Stream(
    'cip_water',
    Water=1,
    units='kg/hr',
)

CIP = bst.CIPpackage(
    'CIP',
    ins=cip_water,
)

CIP.cip_per_feedstock = 0.00121  # kg CIP water/kg feedstock

@CIP.add_specification(run=True)
def update_cip_water():
    cip_water.imass['Water'] = (
        CIP.cip_per_feedstock * cornstover_in.F_mass
    )


# Plant and instrument air package
plant_air = bst.Stream(
    'plant_air',
    N2=1,
    phase='g',
    units='kg/hr',
)

ADP = bst.AirDistributionPackage(
    'ADP',
    ins=plant_air,
)

ADP.air_per_feedstock = 0.8  # kg air/kg feedstock

@ADP.add_specification(run=True)
def update_plant_air():
    plant_air.imass['N2'] = (
        ADP.air_per_feedstock * cornstover_in.F_mass
    )


FWT = bst.FireWaterTank(
    'FWT',
    fire_water_flow_rate=0.08 * cornstover_in.F_mass,
)

FWT.fire_water_over_feedstock = 0.08

@FWT.add_specification(run=True)
def update_fire_water():
    FWT.fire_water_flow_rate = (
        FWT.fire_water_over_feedstock
        * cornstover_in.F_mass
    )

# Combine ethanol production and pellet production.
complete_sys = bst.System(
    'complete_sys',
    path=(
        cbp_sys,
        WWT,
        PWC,
        mixer,
        flash,
        flash_trim_condenser,
        pellet_sys,
        HXN,
    ),
    facilities=[
        gas_mixer,
        BT,
        CWP,
        CT,
        CIP,
        ADP,
        FWT,
    ],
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

print(f'Total equipment purchase cost: ${complete_sys.purchase_cost:,.0f}')
print(f'Total equipment installed cost: ${complete_sys.installed_cost:,.0f}')
print(f'Total electricity demand: {complete_sys.power_utility.rate:,.1f} kW')

# Useful heat from all fuels after boiler losses, kJ/hr
Q_useful = BT.H_content

# Heat supplied for process steam, kJ/hr
Q_steam = sum(hu.duty for hu in BT.steam_utilities)
if BT.side_steam:
    Q_steam += BT.side_steam.H

# Remaining heat sent toward electricity generation
Q_to_turbine = Q_useful - Q_steam

if Q_useful > 0:
    f_steam = Q_steam / Q_useful
    f_turbine = Q_to_turbine / Q_useful

    print(f"Fuel energy allocated to process steam: {f_steam:.2%}")
    print(f"Fuel energy allocated to generation:    {f_turbine:.2%}")
else:
    print("No useful boiler heat is available.")


