# Global imports
import biosteam as bst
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


parameters = apply_settings()

# Creating chemicals and the thermo object
chems = create_cellulosic_ethanol_chemicals()
bst.settings.set_thermo(chems)    



# Standalone slurry snapshot; component flows are in kmol/hr.
pressurized_slurry_copy = bst.Stream(
    'pressurized_slurry_copy',
    phase='l',
    T=46.57 + 273.15,
    P=1.2 * 101325,
    units='kmol/hr',
    Water=1.85e4,
    Ash=4.11e3,
    Glucan=180,
    Xylan=123,
    Protein=113,
    Lignin=86.3,
    Extract=67.8,
    Acetate=25.1,
    Arabinan=15,
    Galactan=7.35,
    Mannan=3.08,
    Sucrose=1.87,
)

steam_from_rectification = bst.Stream(
    'steam_from_rectification',
    phase='g',
    T=395.72,
    P=1.2 * 101325,
    units='kmol/hr',
    Water=1.97e3
)

heat_exchanger = bst.HXprocess(
    ins=[pressurized_slurry_copy, steam_from_rectification],
)

heat_exchanger.simulate()




# Standalone slurry snapshot; component flows are in kmol/hr.
pressurized_slurry_copy_two = bst.Stream(
    'pressurized_slurry_copy',
    phase='l',
    T=46.57 + 273.15,
    P=1.2 * 101325,
    units='kmol/hr',
    Water=1.85e4,
    Ash=4.11e3,
    Glucan=180,
    Xylan=123,
    Protein=113,
    Lignin=86.3,
    Extract=67.8,
    Acetate=25.1,
    Arabinan=15,
    Galactan=7.35,
    Mannan=3.08,
    Sucrose=1.87,
)

steam_from_rectification_two = bst.Stream(
    'steam_from_rectification',
    phase='g',
    T=395.72,
    P=1.2 * 101325,
    units='kmol/hr',
    Water=1.97e3
)

test_mixer = bst.units.Mixer(ins = (pressurized_slurry_copy_two, steam_from_rectification_two),
                             rigorous = True)
test_mixer.simulate()
test_mixer.show(T = 'degC')



