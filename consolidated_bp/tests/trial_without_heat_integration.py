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
from CBP_Biorefinery.Cellulosic_Ethanol_BioSTEAM import load_process_settings_kay as load_process_settings
from CBP_Biorefinery.feedstock_composition import calc_feedstock_kwargs, calc_feedstock_kwargs_kubis_aspen, calc_solids_loading_water,  KUBIS_ASPEN_CORNSTOVER_DRY_MASS_KG_HR, SOLIDS_LOADING, AS_DELIVERED_MOISTURE, TOTAL_FLOW
from CBP_Biorefinery.cbp_reactor import Consolidated_Bioprocessing_Units
from consolidated_bp.settings import apply_settings
from consolidated_bp.config import load_parameters
parameters = apply_settings()


# Create and register the chemical package
chems = (
    Cellulosic_Ethanol_BioSTEAM.chemicals_new
    .create_cellulosic_ethanol_chemicals()
)
bst.settings.set_thermo(chems)

from consolidated_bp.feedstocks import create_cornstover_stream

cornstover_in = create_cornstover_stream(chems)
cornstover_in.show()

# FeedstockHandling is just a cost decorator that uses economy of scale scale up wih the 
# sizing unit specified, in this case, it is sized with respect to the flow rate of feed

CBP_FEED_HANDLER = bst.units.FeedStockHandling('CBP_FEED_HANDLER', ins=cornstover_in)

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
    P = 1.2*101325,               
    T=33+ 273.15,                   # Process water temperature from Kubis et al Figure 1, but basically its just room temperature
    price=0.00025353160151260924,   # Where is this price from?
)




# Preheating the process water before it is mixed with corn stover
# This is a requirement to remove bacteria and stuff
process_water_heater = bst.units.HXutility(ins = water_for_solids_loading, outs = 'heated_process_water', T = 95+273.15)
#process_water_heater.simulate()

# Mix handled corn stover (from feedstck handling) with process water
CBP_MIX_SLURRY = bst.Mixer(
    'CBP_MIX_SLURRY',
    ins=[CBP_FEED_HANDLER-0, process_water_heater-0], rigorous = True,
    outs='slurry_mixed',
)

target_T = 93 + 273.15   # outlet temperature of corn stover slurry post pastuerization - from Kubis Aspen model (see STR97)


# The following code is to determine the temperature of the water for solids loading required to make sure that
# The final temperature of the corn stover slurry is 93 C (target_T) defined above.

handled_feed = CBP_FEED_HANDLER.outs[0]
hot_water = process_water_heater.outs[0]



# Created a hypothetical slurry, this is why its called 'target_slurry"
target_slurry = handled_feed.copy()
target_slurry.mix_from(
    [handled_feed, water_for_solids_loading],
    energy_balance=False,
)

# Setting the hypothetical slurry's temperature to the target temperature that is required
target_slurry.T = target_T   # Assuming this is at target temperature
target_slurry.P = min(handled_feed.P, hot_water.P)  # Chemical engineering tells us the outlet P will be the lower of the feed P

# creating a hypothetical water for solids loading stream by copying the actual water for solids loading stream
required_water = water_for_solids_loading.copy()


# Given that the mixing is adiabatic, this energy balance must be true
# Essentially Hfeed + Hwater = Hslurry
# The below is just rearranging this equation
# We do this to estimate the enthalpy required for the water stream
required_water.H = target_slurry.H - handled_feed.H

# Now that we have the enthalpy of the required water stream, we calculate the temperature
# This is done automatically by thermosteam, which calculates temperature based off enthalpy using its property package
process_water_heater.T = required_water.T

process_water_heater.simulate()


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


# Recalculate nutrient doses whenever the reactor runs
@CBP_RXR.add_specification(run=True)
def update_nutrient_flows():
    CSL_IN.imass['CSL'] = 0.0064 * CBP_RXR.ins[0].F_mass
    UREA_IN.imass['Urea'] = 0.387 * CBP_RXR.ins[0].F_vol


CBP_RXR.simulate()



vent = CBP_RXR.outs[0]   # Gaseous stream
broth = CBP_RXR.outs[1]  # Liquid stream with high ethanol concentration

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

# Beer column
D402 = bst.BinaryDistillation(
    'D402',
    ins=H401.outs[0],
    outs=['distilled_beer', 'beer_column_bottoms'],
    P=2.1 * 101325,
    y_top=0.28,
    x_bot=3.9106e-06,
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
    units=[P401, H401, D402, P402],
)

beer_distillation.simulate()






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

# Rectification column
D403 = bst.BinaryDistillation(
    'D403',
    ins=M402.outs[0],
    outs=['rectifier_overhead', 'rectifier_bottoms'],
    x_bot=3.9106e-06,
    y_top=0.80805,
    k=1.4,
    Rmin=0.01,
    LHK=('Ethanol', 'Water'),
    tray_material='Stainless steel 304',
    vessel_material='Stainless steel 304',
    P=3.2 * 101325,
    is_divided=True,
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
ethanol_purification = bst.System.from_units(
    'ethanol_purification',
    units=[
        M402, D403, P403, H402, U401,
        H403, T701, P701, T702, P702, M701, T703,
    ],
)

ethanol_purification.simulate()

# Water to be heated by the beer-column condenser
recovery_water = bst.Stream(
    'recovery_water',
    Water=33,
    units='kmol/hr',
    T=33 + 273.15,    # Kubis et al
    P=1*101325,       # Kubis et al 
    phase='l',
)

# Copying the condenser inlets to assess how much heat can be meaningfully recovered
overhead_copy = D403.condenser.ins[0].copy('overhead_copy')
water_target_T = 100 + 273.15                    # [K] process water at 100 C is from Kubis et al 2023

H403_recovery = bst.HXprocess(
    'H403_recovery',
    ins=[overhead_copy, recovery_water],
    outs=['partially_condensed_overhead', 'heated_recovery_water'],
    dT=10,                                          # Minimum temperature approach [K] assumed 
    T_lim1=water_target_T,                 # Maximum cold-side outlet temperature from Kubis et al
    H_lim0=D403.condenser.outs[0].H,                
    # Prevent recovering more heat than the column condenser removes.
)



# Reference stream for calculating the required enthalpy rise.
water_target = recovery_water.copy('recovery_water_target')



# Adding spec which serves to calculate and adjust the amount of process water flow
@H403_recovery.add_specification(run=True)
def adjust_recovery_water_flow():
    condenser = D403.condenser

    water_target.copy_like(recovery_water)
    water_target.imol['Water'] = 1.0
    water_target.phase = 'l'
    water_target.T = recovery_water.T
    water_target.P = recovery_water.P
    h_in = water_target.H

    water_target.vle(P=recovery_water.P, V=1.0)
    water_target_T = water_target.T
    delta_h = water_target.H - h_in

    overhead_copy.copy_like(condenser.ins[0])
    H403_recovery.H_lim0 = condenser.outs[0].H
    H403_recovery.T_lim1 = None
    H403_recovery.dT = 10

    hot_inlet_T = condenser.ins[0].T
    required_hot_T = water_target_T + H403_recovery.dT



    # This is a necessary error to check if the condenser inlet T is the required T of the process water + the approach
    # As the process water required T is fixed at 100 C and the approach is fixed at 10 C, this ensures that the condenser inlet T
    # is atleast 110 C, otherwise this will break
    if hot_inlet_T < required_hot_T:
        raise RuntimeError(
            f"Cannot heat recovery water to "
            f"{water_target_T - 273.15:.2f} °C with a "
            f"{H403_recovery.dT:.1f} K minimum temperature approach. "
            f"The condenser hot inlet is "
            f"{hot_inlet_T - 273.15:.2f} °C; "
            f"at least {required_hot_T - 273.15:.2f} °C is required."
        )

    # Amount of enthalpy that is even available 
    Q_available = condenser.ins[0].H - condenser.outs[0].H
    if Q_available <= 0:
        raise RuntimeError("No positive condenser duty is available.")

    

    if delta_h <= 0:
        raise ValueError("Steam target must have higher enthalpy than inlet process water")
                            # Error basically means steam enthalpy = water enthalpy + enthalpy of vap
                            # Hence steam enthalpy must be greater than water enthalpy

    # Upper bound: steam flow if all condenser duty were recoverable.
    flow_upper = Q_available / delta_h

    # water_target contains 1 kmol/hr of saturated vapor.
    h_sat_vapor = water_target.H  # Numerically kJ/kmol

    def evaluate_flow(flow):
        recovery_water.imol['Water'] = flow

        # Limit water outlet enthalpy to dry saturated vapor.
        # H_lim1 is total stream enthalpy [kJ/hr], so scale with flow.
        H403_recovery.H_lim1 = flow * h_sat_vapor
        H403_recovery._run()

        Q_recovered = (
            H403_recovery.outs[1].H - recovery_water.H
        )
        Q_required = flow * delta_h

        return Q_recovered >= Q_required * (1 - 1e-8)

    # Search for the largest flow that receives enough heat.
    if evaluate_flow(flow_upper):
        best_flow = flow_upper
    else:
        lower = 0.0
        upper = flow_upper

        for _ in range(60):
            trial = 0.5 * (lower + upper)

            if evaluate_flow(trial):
                lower = trial
            else:
                upper = trial

        best_flow = lower

    if best_flow <= flow_upper * 1e-10:
        raise RuntimeError(
            "No meaningful saturated-steam flow was found "
            "under the specified exchanger constraints."
        )

    # Restore the exchanger to the selected flow.
    evaluate_flow(best_flow)

    steam = H403_recovery.outs[1]
    steam_check = steam.copy()
    steam_check.vle(H=steam.H, P=steam.P)

    print("Reference flow [kmol/hr]:", water_target.F_mol)
    print("Reference vapor fraction:", water_target.V)
    print("Reference temperature [C]:", water_target.T - 273.15)

    print("Selected flow [kmol/hr]:", best_flow)
    print("Actual inlet flow [kmol/hr]:", recovery_water.F_mol)
    print("Actual outlet flow [kmol/hr]:", steam.F_mol)

    print("Required duty [kJ/hr]:", best_flow * delta_h)
    print("Actual duty [kJ/hr]:", steam.H - recovery_water.H)
    print("Target outlet H [kJ/hr]:", best_flow * h_sat_vapor)
    print("Actual outlet H [kJ/hr]:", steam.H)

    print("Outlet V before checking:", steam.V)
    print("Outlet H after checking [kJ/hr]:", steam_check.H)
    print("Outlet V after checking:", steam_check.V)
    print("Flow accepted:", evaluate_flow(best_flow))

    if (
        abs(steam_check.T - water_target.T) > 0.05
        or steam_check.vapor_fraction < 1 - 1e-6
    ):
        raise RuntimeError(
            f"Outlet did not reach dry saturated steam: "
            f"T={steam_check.T - 273.15:.2f} °C, "
            f"vapor fraction={steam_check.vapor_fraction:.6f}."
        )


H403_recovery.simulate()
water_target_T = water_target.T
Q_available = (
    D403.condenser.ins[0].H - D403.condenser.outs[0].H
)
water_out = H403_recovery.outs[1]
Q_recovered = water_out.H - recovery_water.H

temperature_tolerance = 0.01  # K

# Check to see if outlet T doesn't end up exceeding the target temperature
if water_out.T > water_target_T + temperature_tolerance:
    raise RuntimeError(
        f"Water outlet is {water_out.T - 273.15:.2f} °C, "
        f"exceeding the {water_target_T - 273.15:.2f} °C limit."
    )




print(f"Water flow: {recovery_water.F_mol:.2f} kmol/hr")
print(f"Available heat: {Q_available / 3600:.2f} kW")
print(f"Recovered heat: {Q_recovered / 3600:.2f} kW")
print(f"Remaining cooling: {max(Q_available - Q_recovered, 0) / 3600:.2f} kW")
print(f"Water outlet: {H403_recovery.outs[1].T - 273.15:.2f} °C")

print("Reference vapor fraction:", water_target.vapor_fraction)
print("Outlet vapor fraction:", H403_recovery.outs[1].vapor_fraction)
