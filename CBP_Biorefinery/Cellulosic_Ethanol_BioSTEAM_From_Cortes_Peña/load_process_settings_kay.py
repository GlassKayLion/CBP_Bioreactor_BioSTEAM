# -*- coding: utf-8 -*-
"""
"""
#This code was written by Kay Glass, following the pattern used by Yoel et al. 2020 as a guide, found at https://github.com/BioSTEAMDevelopmentGroup/Bioindustrial-Park/blob/master/biorefineries/cellulosic/process_settings.py
import biosteam as bst

__all__ = (
    'load_settings',
)

#Following the settings used for the cellulosic biorefinery as shown in 
#https://github.com/BioSTEAMDevelopmentGroup/Bioindustrial-Park/blob/master/biorefineries/cellulosic/process_settings.py

def load_settings():
    bst.process_tools.default_utilities()
    bst.settings.CEPCI = 800 # CEPCI: 2024
    bst.settings.electricity_price = 0.07
    lps = bst.settings.get_heating_agent('low_pressure_steam')
    lps.heat_transfer_efficiency = 0.9
    lps.P = 4.4e6
    lps.T = 529.2
    lps.regeneration_price = 0 #because its produced from burning waste
    cw = bst.get_cooling_agent('cooling_water')
    cw.T = 303.15 #30°C
    cw.T_limit = cooling_water.T + 9 #following example from https://github.com/BioSTEAMDevelopmentGroup/Bioindustrial-Park/blob/master/biorefineries/cellulosic/process_settings.py
    bst.settings.get_cooling_agent('chilled_water').heat_transfer_price = 0