#This code was written by Kay Glass, following the pattern used by Yoel et al. 2020 as a guide, found at https://github.com/BioSTEAMDevelopmentGroup/Bioindustrial-Park/blob/master/biorefineries/cellulosic/process_settings.py
import biosteam as bst
all = ('load_process_settings_kay')

#Following the settings used for the cellulosic biorefinery as shown in 
#https://github.com/BioSTEAMDevelopmentGroup/Bioindustrial-Park/blob/master/biorefineries/cellulosic/process_settings.py

def load_settings():
    bst.process_tools.default_utilities()
    bst.settings.CEPCI = 800 # CEPCI: 2024
    bst.settings.electricity_price = 0.07
    low_pressure_steam = bst.settings.get_heating_agent('low_pressure_steam')
    low_pressure_steam.heat_transfer_efficiency = 0.9
    low_pressure_steam.P = 4.4e6
    low_pressure_steam.T = 529.2
    low_pressure_steam.regeneration_price = 0 #because its produced from burning waste
    cooling_water = bst.get_cooling_agent('cooling_water')
    cooling_water.T = 303.15 #30°C
    cooling_water.T_limit = cooling_water.T + 9 #following example from https://github.com/BioSTEAMDevelopmentGroup/Bioindustrial-Park/blob/master/biorefineries/cellulosic/process_settings.py
