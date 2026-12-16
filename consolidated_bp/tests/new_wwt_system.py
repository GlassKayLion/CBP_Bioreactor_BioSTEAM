# Global imports
from pathlib import Path

import biosteam as bst
import numpy as np
import pandas as pd
import thermosteam as tmo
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
    create_conventional_wastewater_treatment_system,
    create_pellet_system,
)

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
    ID='R201', ins=[slurry, UREA_IN, CSL_IN],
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
    units=[beer_feed_pump, beer_stillage_heat_ex, stillage_pressure_filter, beer_column, beer_col_bottoms_pump],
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


etoh_ww = stillage_pressure_filter.outs[1]   # Wastewater stream from pressure filter after processing beer stillage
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

pellet_sys = create_pellet_system(pellet_feed=flash.outs[1],
                                  pellets='PELLETS_OUT',)

pellets = pellet_sys.products[0]
pellets.price = parameters["economic"]["pellet_price"]["value"]


gas_mixer = bst.Mixer('MIX_BT_gas', ins=WWT.outs[1])
BT = bst.facilities.BoilerTurbogenerator('BT', boiler_efficiency = 0.9,
                                         natural_gas_price = parameters["economic"]["natural_gas_price"]["value"])
BT.ins[1] = gas_mixer.outs[0]   # Connecting biogas from WW treatment 
BT.satisfy_system_electricity_demand = False

HXN = bst.HeatExchangerNetwork('HXN', T_min_app = 5.)

# Combine ethanol production and pellet production.
complete_sys = bst.System(
    'complete_sys',
    path=(cbp_sys, WWT, PWC, mixer, flash,  pellet_sys, HXN),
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

print(f'Total equipment purchase cost: ${complete_sys.purchase_cost:,.0f}')
print(f'Total electricity demand: {complete_sys.power_utility.rate:,.1f} kW')

integrated_tea = create_cellulosic_ethanol_tea(complete_sys,
                                               operating_days=350)

mjsp = integrated_tea.solve_price(ethanol_product) * ethanol_product.rho / 264.172
print(f'The MSP for ethanol is {mjsp:.2f} USD/gal')



# --- CBP minimum-selling-price breakdown ---------------------------------

def _unique_units(*collections):
    """Return units in first-seen order, without duplicates."""
    units = []
    seen = set()
    for collection in collections:
        for unit in collection:
            if unit not in seen:
                units.append(unit)
                seen.add(unit)
    return units


section_units = {
    'Feed and pasteurization': _unique_units(
        [feed_handler], slurry_heat_recovery.units, [steam_compressor],
    ),
    'CBP fermentation': _unique_units(
        [cbp_reactor, vent_scrubber, broth_scrub_mixer, beer_tank],
    ),
    'Distillation and purification': _unique_units(
        beer_distillation.units, ethanol_purification.units,
    ),
    'Product finishing': _unique_units(product_finishing.units),
    'Wastewater treatment': _unique_units(WWT.units),
    'Pellet production': _unique_units([mixer, flash], pellet_sys.units),
    'Utilities and facilities': _unique_units([PWC, HXN, gas_mixer, BT]),
}

# Place any future units added to complete_sys in the utilities/facilities bar
# instead of silently omitting their cost from the breakdown.
grouped_units = {u for units in section_units.values() for u in units}
section_units['Utilities and facilities'].extend(
    u for u in complete_sys.units if u not in grouped_units
)

unit_section = {}
for section, units in section_units.items():
    for unit in units:
        previous = unit_section.setdefault(unit, section)
        if previous != section:
            raise RuntimeError(
                f'{unit.ID} was assigned to both {previous!r} and {section!r}.'
            )

section_names = list(section_units)
n_sections = len(section_names)
section_index = {name: i for i, name in enumerate(section_names)}
operating_hours = integrated_tea.operating_hours


def _section_for_stream(stream, endpoint):
    """Return the section containing a stream's source or sink unit."""
    unit = getattr(stream, endpoint)
    return unit_section.get(unit, 'Utilities and facilities')


installed_cost = np.array([
    sum(unit.installed_cost for unit in units)
    for units in section_units.values()
])

# Allocate priced boundary feeds to the section in which they are consumed.
materials = np.zeros(n_sections)
feedstock_cost = np.zeros(n_sections)
for stream in complete_sys.feeds:
    if stream.price:
        section = _section_for_stream(stream, 'sink')
        category = feedstock_cost if stream is cornstover_in else materials
        category[section_index[section]] += stream.cost * operating_hours

# Split unit utility cost into electricity and all remaining utilities.
electricity = np.zeros(n_sections)
other_utilities = np.zeros(n_sections)
for section, units in section_units.items():
    i = section_index[section]
    for unit in units:
        power_cost = unit.power_utility.cost or 0.0
        total_utility_cost = unit.utility_cost or 0.0
        electricity[i] += power_cost * operating_hours
        other_utilities[i] += (
            total_utility_cost - power_cost
        ) * operating_hours

# Reconcile section sums to the exact TEA totals. BioSTEAM facilities can
# settle plant-wide utilities internally, so a small difference may not be
# attributable to one process unit; keep that settlement in facilities.
facility_i = section_index['Utilities and facilities']
classified_material_cost = materials.sum() + feedstock_cost.sum()
materials[facility_i] += integrated_tea.material_cost - classified_material_cost

classified_utility_cost = electricity.sum() + other_utilities.sum()
other_utilities[facility_i] += (
    integrated_tea.utility_cost - classified_utility_cost
)

# Credit every saleable product except ethanol, whose solved price is the
# quantity being decomposed. Pellets therefore appear as a negative cost in
# the pellet-production bar.
coproduct_credits = np.zeros(n_sections)
for stream in complete_sys.products:
    if stream is not ethanol_product and stream.price:
        section = _section_for_stream(stream, 'source')
        coproduct_credits[section_index[section]] -= (
            stream.cost * operating_hours
        )

# Fixed operating costs contain labor, maintenance, and insurance. In the
# absence of section-level staffing data, allocate them by installed cost.
if installed_cost.sum() <= 0:
    raise RuntimeError('The simulated system has no installed equipment cost.')
installed_fraction = installed_cost / installed_cost.sum()
fixed_costs = integrated_tea.FOC * installed_fraction

annual_ethanol_gal = (
    ethanol_product.F_vol * 264.172 * operating_hours
)
if annual_ethanol_gal <= 0:
    raise RuntimeError('Annual ethanol production must be positive.')

# The residual required to reach the discounted-cash-flow MSP includes the
# annualized capital recovery, financing, and income-tax effects. Allocate it
# using the same installed-cost basis used for fixed costs.
annual_msp_revenue = mjsp * annual_ethanol_gal
annual_opex_and_credits = (
    materials + feedstock_cost + other_utilities + electricity + fixed_costs
    + coproduct_credits
)
capital_financing_and_taxes = (
    annual_msp_revenue - annual_opex_and_credits.sum()
) * installed_fraction

legend_categories = [
    'Capital / financing / taxes',
    'Fixed operating costs',
    'Materials',
    'Feedstock (corn stover)',
    'Heat and other utilities',
    'Electricity',
    'Co-product credits',
]
annual_costs = np.vstack([
    capital_financing_and_taxes,
    fixed_costs,
    materials,
    feedstock_cost,
    other_utilities,
    electricity,
    coproduct_credits,
])
costs_per_gal = annual_costs / annual_ethanol_gal

reconstructed_mjsp = costs_per_gal.sum()
if not np.isclose(reconstructed_mjsp, mjsp, rtol=0, atol=1e-8):
    raise RuntimeError(
        f'Cost breakdown (${reconstructed_mjsp:.6f}/gal) does not reconcile '
        f'to the MSP (${mjsp:.6f}/gal).'
    )

print('\nCBP MSP contribution by process section:')
for section, contribution in zip(section_names, costs_per_gal.sum(axis=0)):
    print(f'  {section:<27} ${contribution:>7.3f}/gal')
print(f'  {"Total":<27} ${reconstructed_mjsp:>7.3f}/gal')

# --- Cost drill-down tables -----------------------------------------------

section_costs_df = pd.DataFrame(
    costs_per_gal.T,
    index=pd.Index(section_names, name='process_section'),
    columns=[f'{category} (USD/gal)' for category in legend_categories],
)
section_costs_df['net_contribution_usd_per_gal'] = costs_per_gal.sum(axis=0)
section_costs_df['installed_equipment_cost_usd'] = installed_cost
section_costs_df['plant_installed_cost_share_pct'] = installed_fraction * 100
section_costs_df['allocated_fixed_cost_usd_per_year'] = fixed_costs
# Use the same plant-wide allocation weights as the plot for each FOC component.
section_costs_df['allocated_labor_with_burden_usd_per_year'] = (
    integrated_tea.labor_cost * (1 + integrated_tea.labor_burden) * installed_fraction
)
section_costs_df['allocated_maintenance_usd_per_year'] = (
    integrated_tea.ISBL_installed_equipment_cost
    * integrated_tea.maintenance * installed_fraction
)
section_costs_df['allocated_property_insurance_usd_per_year'] = (
    integrated_tea.FCI * integrated_tea.property_insurance * installed_fraction
)

unit_rows = []
for section, units in section_units.items():
    i = section_index[section]
    for unit in sorted(units, key=lambda unit: unit.installed_cost, reverse=True):
        section_share = unit.installed_cost / installed_cost[i] if installed_cost[i] else 0.0
        unit_rows.append({
            'process_section': section,
            'unit_id': unit.ID,
            'unit_type': unit.line,
            'purchase_cost_usd': unit.purchase_cost,
            'installed_equipment_cost_usd': unit.installed_cost,
            'section_installed_cost_share_pct': section_share * 100,
            'allocated_capital_financing_taxes_usd_per_gal': (
                capital_financing_and_taxes[i] * section_share / annual_ethanol_gal
            ),
            'allocated_fixed_cost_usd_per_year': fixed_costs[i] * section_share,
            'allocated_fixed_cost_usd_per_gal': (
                fixed_costs[i] * section_share / annual_ethanol_gal
            ),
        })
unit_costs_df = pd.DataFrame(unit_rows)

operating_rows = []


def add_operating_item(section, unit, category, item, hourly_cost,
                       rate=None, rate_units=None):
    """Record one signed variable cost and its physical rate, if available."""
    annual_cost = hourly_cost * operating_hours
    operating_rows.append({
        'process_section': section,
        'unit_id': unit.ID if unit is not None else None,
        'category': category,
        'item': item,
        'rate': rate,
        'rate_units': rate_units,
        'cost_usd_per_year': annual_cost,
        'cost_usd_per_gal': annual_cost / annual_ethanol_gal,
    })


# Registered stream utilities can be priced on the boundary stream or billed
# through unit.utility_cost. Report each once using BioSTEAM's pricing rule.
stream_utility_names = {}
for unit, section in unit_section.items():
    power = unit.power_utility
    if power.consumption or power.production:
        add_operating_item(section, unit, 'Electricity', 'Electricity (net)',
                           power.cost, power.rate, 'kW')

    named_nonpower_cost = 0.0
    for utility in unit.heat_utilities:
        if utility.agent is not None and (utility.duty or utility.cost):
            add_operating_item(section, unit, 'Heat and other utilities',
                               utility.agent.ID, utility.cost, utility.duty, 'kJ/h')
            named_nonpower_cost += utility.cost

    for streams, utility_indices, sign in (
        (unit.ins, unit._inlet_utility_indices, 1),
        (unit.outs, unit._outlet_utility_indices, -1),
    ):
        for name, index in utility_indices.items():
            stream = streams[index]
            stream_utility_names[stream] = name
            if not stream.price and stream.F_mass:
                hourly_cost = sign * stream.F_mass * bst.stream_prices[name]
                add_operating_item(section, unit, 'Heat and other utilities',
                                   name, hourly_cost, sign * stream.F_mass, 'kg/h')
                named_nonpower_cost += hourly_cost

    remaining = (unit.utility_cost or 0.0) - (power.cost or 0.0) - named_nonpower_cost
    if not np.isclose(remaining, 0, rtol=0, atol=1e-8):
        add_operating_item(section, unit, 'Heat and other utilities',
                           'Other unit utility charge or credit', remaining)

for stream in complete_sys.feeds:
    if stream.price:
        category = 'Feedstock (corn stover)' if stream is cornstover_in else 'Materials'
        utility_name = stream_utility_names.get(stream)
        item = f'{utility_name} ({stream.ID})' if utility_name else stream.ID
        add_operating_item(_section_for_stream(stream, 'sink'), stream.sink,
                           category, item, stream.cost, stream.F_mass, 'kg/h')

for stream in complete_sys.products:
    if stream is not ethanol_product and stream.price:
        utility_name = stream_utility_names.get(stream)
        item = f'{utility_name} ({stream.ID})' if utility_name else stream.ID
        add_operating_item(_section_for_stream(stream, 'source'), stream.source,
                           'Co-product credits', item, -stream.cost, stream.F_mass, 'kg/h')

for category, annual_adjustment in (
    ('Materials', integrated_tea.material_cost - classified_material_cost),
    ('Heat and other utilities', integrated_tea.utility_cost - classified_utility_cost),
):
    if not np.isclose(annual_adjustment, 0, rtol=0, atol=1e-8):
        add_operating_item(section_names[facility_i], None, category,
                           'Plant-wide TEA adjustment', annual_adjustment / operating_hours)

operating_costs_df = pd.DataFrame(operating_rows, columns=[
    'process_section', 'unit_id', 'category', 'item', 'rate', 'rate_units',
    'cost_usd_per_year', 'cost_usd_per_gal',
])




# --- Figure and machine-readable table ------------------------------------

import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
from pathlib import Path

# --- Figure styling ------------------------------------------------------

plt.rcParams.update({
    'font.family': 'Arial',
    'font.size': 10,
    'axes.labelsize': 11,
    'xtick.labelsize': 10,
    'ytick.labelsize': 10,
    'legend.fontsize': 10,
    'axes.linewidth': 0.7,
    'figure.facecolor': 'white',
    'axes.facecolor': 'white',
    'savefig.facecolor': 'white',
    'svg.fonttype': 'none',
})

fig, ax = plt.subplots(figsize=(8.5, 5.8))

custom_colors = [
    '#8c5d83',
    '#bf9fb9',
    '#73aba7',
    '#a06336',
    '#e7ca60',
    '#97acc8',
    '#ce5651',
]

y_positions = np.arange(n_sections)

bottom_positive = np.zeros(n_sections)
bottom_negative = np.zeros(n_sections)

# --- Stacked horizontal bars ---------------------------------------------

for row, label, color in zip(
        costs_per_gal, legend_categories, custom_colors):

    positive = np.clip(row, 0, None)
    negative = np.clip(row, None, 0)

    ax.barh(
        y_positions,
        positive,
        left=bottom_positive,
        color=color,
        edgecolor='none',
        height=0.60,
        label=label,
        zorder=2,
    )

    ax.barh(
        y_positions,
        negative,
        left=bottom_negative,
        color=color,
        edgecolor='none',
        height=0.60,
        zorder=2,
    )

    bottom_positive += positive
    bottom_negative += negative

# --- Dynamic axis limits -------------------------------------------------

x_min = min(bottom_negative.min(), 0)
x_max = max(bottom_positive.max(), 0)

x_range = x_max - x_min
label_offset = 0.012 * x_range

ax.set_xlim(
    x_min - 0.13 * x_range,
    x_max + 0.13 * x_range,
)

# --- Net contribution labels ---------------------------------------------

net_section_cost = costs_per_gal.sum(axis=0)

for y, (net, positive_end, negative_end) in enumerate(
    zip(net_section_cost, bottom_positive, bottom_negative)
):

    if net >= 0:
        x = positive_end + label_offset
        alignment = 'left'
        label = f'${net:.2f}'
    else:
        x = negative_end - label_offset
        alignment = 'right'
        label = f'−${abs(net):.2f}'

    ax.text(
        x, y, label,
        va='center',
        ha=alignment,
        fontsize=11,
        color='black',
        zorder=4,
    )

# --- Axes formatting -----------------------------------------------------

ax.axvline(
    0,
    color='black',
    linewidth=1.1,
    zorder=3,
)

ax.set_yticks(y_positions)
ax.set_yticklabels(section_names)

ax.set_xlabel(
    'Contribution to ethanol MSP ($/gal)',
    labelpad=8,
)

ax.set_ylabel(
    'Process section',
    labelpad=10,
)

ax.xaxis.set_major_locator(MaxNLocator(nbins=8))

ax.tick_params(
    axis='both',
    direction='out',
    width=0.7,
    length=4,
    pad=5,
)

ax.set_ylim(-0.65, n_sections - 0.35)
ax.invert_yaxis()

for spine in ax.spines.values():
    spine.set_linewidth(0.7)
    spine.set_color('black')

ax.grid(False)

# --- Total MSP annotation ------------------------------------------------

ax.text(
    0.95, 0.47,
    f'MSP = ${mjsp:.2f}/gal',
    transform=ax.transAxes,
    fontsize=13,
    ha='right',
    va='center',
    bbox=dict(
        facecolor='#F1DCC8',
        edgecolor='none',
        boxstyle='square,pad=0.45',
    ),
    zorder=5,
)

# --- Legend below figure -------------------------------------------------

ax.legend(
    loc='upper center',
    bbox_to_anchor=(0.5, -0.15),
    ncol=4,
    frameon=False,
    fontsize=9.5,
    handlelength=1.6,
    handleheight=0.9,
    handletextpad=0.5,
    columnspacing=1.3,
    labelspacing=0.7,
    borderaxespad=0,
)

# --- Figure layout -------------------------------------------------------

fig.tight_layout()

fig.subplots_adjust(
    left=0.27,
    right=0.97,
    top=0.96,
    bottom=0.24,
)

# --- Save figure ---------------------------------------------------------

# Supports both Python scripts and Jupyter notebooks
output_dir = (
    Path(__file__).resolve().parent
    if '__file__' in globals()
    else Path.cwd()
)

png_path = output_dir / 'cbp_cost_breakdown.png'
svg_path = output_dir / 'cbp_cost_breakdown.svg'
csv_path = output_dir / 'cbp_cost_breakdown.csv'
section_costs_df.to_csv(output_dir / 'cbp_section_cost_details.csv')
unit_costs_df.to_csv(output_dir / 'cbp_unit_cost_details.csv', index=False)
operating_costs_df.to_csv(output_dir / 'cbp_operating_cost_details.csv', index=False)

fig.savefig(png_path, dpi=600, bbox_inches='tight', pad_inches=0.08)
fig.savefig(svg_path, bbox_inches='tight', pad_inches=0.08)

plt.show()
plt.close(fig)

# --- Save machine-readable table -----------------------------------------

table = np.empty(
    (n_sections, len(legend_categories) + 2),
    dtype=object,
)

table[:, 0] = section_names

table[:, 1:] = np.column_stack([
    costs_per_gal.T,
    net_section_cost,
])

np.savetxt(
    csv_path,
    table,
    delimiter=',',
    header=','.join([
        'process_section',
        *legend_categories,
        'net_contribution',
    ]),
    comments='',
    fmt=['%s'] + ['%.8f'] * (len(legend_categories) + 1),
)

print(f'Cost-breakdown plot saved to {png_path}')
print(f'Cost-breakdown data saved to {csv_path}')



