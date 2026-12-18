# -*- coding: utf-8 -*-
"""
.. contents:: :local:

Chemicals
---------
.. autofunction:: biorefineries.cellulosic.chemicals.create_cellulosic_ethanol_chemicals
    
Utilities
---------
.. autofunction:: biorefineries.cellulosic.chemicals.get_grouped_chemicals
    
Data
----
.. autodata:: biorefineries.cellulosic.chemicals.chemical_groups
   :annotation:
.. autodata:: biorefineries.cellulosic.chemicals.default_nonsolids
.. autodata:: biorefineries.cellulosic.chemicals.default_insoluble_solids
.. autodata:: biorefineries.cellulosic.chemicals.default_ignored

"""
import thermosteam as tmo
from thermosteam.utils import chemical_cache
from thermosteam import functional as fn
import pandas as pd
import biosteam as bst
from biorefineries import cellulosic

__all__ = (
    'create_cellulosic_ethanol_chemicals', 
    'get_grouped_chemicals', 
    'chemical_groups',
    'default_nonsolids',
    'default_insoluble_solids',
    'default_ignored',
)

# %% Constants

# Common structural carbohydrates properties.

# Lignocellulosic heat capacities:
# Assume heat capacity of lignin, cellulose, and hemicellulose
# and all components at 350 K are about the same.
# https://link.springer.com/article/10.1007/s10853-013-7815-6
# https://www.sciencedirect.com/science/article/pii/0032386182901252
Cp_cellulosic = 1.364

# Assume density is similar for most solids.
rho = 1540 # kg/m3

cal2joule = 4.184

# These defaults are used within system factories for pretreatment and fermentation.

#: Default liquid chemicals for saccharification solids-loading specification
default_nonsolids = ['Water', 'Ethanol', 'AceticAcid',
                     'Furfural', 'H2SO4', 'NH3', 'HMF',
                     'LacticAcid', 'Formate', 'Pyruvate', 'LMalicAcid',
                     'LValine', 'LAlanine', 'LIsoleucine', 'LLeucine',
                     'LGlutamicAcid', 'LAsparticAcid']

#: Default insolible chemicals for saccharification solids-loading specification
default_insoluble_solids = ['Glucan', 'Mannan', 'Xylan', 
                            'Arabinan', 'Galactan', 'Lignin']

#: Default ignored chemicals for saccharification solids-loading specification
default_ignored = ['TAG', 'DAG', 'MAG', 'FFA', 'PL']

#: Chemical groups for `get_grouped_chemicals` function
chemical_groups = {
        'OtherSugars': ('Arabinose',
                       'Mannose',
                       'Galactose',
                       'Cellobiose',
                       'Sucrose'),
        'SugarOligomers':('GlucoseOligomer',
                          'XyloseOligomer',
                          'GalactoseOligomer',
                          'ArabinoseOligomer',
                          'MannoseOligomer'),
        'OrganicSolubleSolids' : ('AmmoniumAcetate',
                                'SolubleLignin',
                                'Extract', 
                                'LacticAcid', 
                                'Cellulase',
                                'Formate',
                                'Pyruvate',
                                'LMalicAcid'),
        # Amino acids secreted by C. thermocellum (k-ctherm138 exchange fluxes)
        # Foster et al. Metab. Eng. 69, 286-301 (2022)
        'AminoAcids': ('LValine',
                       'LAlanine',
                       'LIsoleucine',
                       'LLeucine',
                       'LGlutamicAcid',
                       'LAsparticAcid'),
        'InorganicSolubleSolids':('AmmoniumSulfate',
                                  'DAP',
                                  'NaOH',
                                  'HNO3',
                                  'NaNO3'),
        "Furfurals":('Furfural',
                     'HMF'),
        'OtherOrganics':('Glycerol',
                         'Denaturant',
                         'Oil',
                         'SuccinicAcid',
                         'Xylitol',
                         'Arabitol',
                         'Urea'),
        'COxSOxNOxH2S':('NO',
                        'NO2',
                        'SO2',
                        'CO',
                        'H2S'),
        "Protein" :('Protein',
                   'ProteinSkeleton',
                   'Enzyme',
                   'DenaturedEnzyme'),
        "CellMass" :('WWTsludge',
                     'C_thermocellum'
                    'Z_mobilis',
                    'T_reesei'),
        "OtherInsolubleSolids":('Tar',
                                'OrganicNitrogen',
                                'Ash',
                                'Lime'),
        "OtherStructuralCarbohydrates" : ('Arabinan', 
                                        'Mannan', 
                                        'Galactan'),
        "OtherATJChemicals" : ('Ethylene','Butene','Hex-1-ene','Oct-1-ene','Dec-1-ene','Dodec-1-ene','Tetradec-1-ene','Hexadec-1-ene','Octadec-1-ene','Icos-1-ene','Butane','Hexane','Decane','Dodecane','Tetradecane','Hexadecane','Octadecane','Eicosane','Hydrogen'),
}

def get_grouped_chemicals(stream, units='kmol/hr'):
    new_stream = tmo.Stream(stream.thermo)
    new_stream.set_flow(stream.mol, units, stream.chemicals.IDs)
    data = {group: new_stream.get_flow(units, IDs).sum() for group, IDs in chemical_groups.items()}
    return pd.Series(data)


# %% Chemicals object and define functions

@chemical_cache
def create_cellulosic_ethanol_chemicals():
    from biorefineries import cane
    chems = tmo.Chemicals([])
    oilcane_chemicals = cane.create_oilcane_chemicals()
    def append_single_phase_chemical(ID, search_ID=None, **data):
        chemical = tmo.Chemical(ID, search_ID=search_ID, **data)
        try: chemical.at_state(phase=chemical.phase_ref)
        except: pass
        chemical.default()   
        chems.append(chemical)
    
    def extend_single_phase_chemicals(IDs, **data):
        for ID in IDs: append_single_phase_chemical(ID, **data)
    
    def append_new_single_phase_chemical(ID, source=None, Cp=None, **data):
        chemical = tmo.Chemical.blank(ID, **data)
        if source: 
            default_phase_ref = source.phase_ref
            chemical.copy_models_from(source)
        else:
            default_phase_ref = 'l'
        if not chemical.phase_ref:
            chemical.phase_ref = default_phase_ref
        chemical.at_state(chemical.phase_ref)
        if Cp is not None: set_Cp(chemical, Cp)
        chemical.default()
        chems.append(chemical)
    
    def append_chemical_copy(ID, chemical):
        new_chemical = chemical.copy(ID)
        chems.append(new_chemical)
    
    def set_Cp(single_phase_chemical, Cp):
        chem = single_phase_chemical
        chem.Cn.add_model(Cp * chem.MW, top_priority=True)
    
    def set_rho(single_phase_chemical, rho):
        V = fn.rho_to_V(rho, single_phase_chemical.MW)
        single_phase_chemical.V.add_model(V, top_priority=True)
    
    ### Define species
    
    # As is in data bank
    chems.extend(
        tmo.Chemicals([oilcane_chemicals.Water, oilcane_chemicals.Ethanol, 'AceticAcid',
                       'Furfural', oilcane_chemicals.Glycerol, 'H2SO4', 'NH3', 
                       'LacticAcid', 'SuccinicAcid', oilcane_chemicals.P4O10,'Ethylene',
                       'Butene','Hex-1-ene','Oct-1-ene','Dec-1-ene','Dodec-1-ene',
                       'Tetradec-1-ene','Hexadec-1-ene','Octadec-1-ene','Icos-1-ene',
                       'Butane','Hexane','Decane','Dodecane','Tetradecane','Hexadecane',
                       'Octadecane','Eicosane','Hydrogen'])
    )
    chems.H2SO4.at_state('l')
    append_single_phase_chemical('Lime', 'Ca(OH)2')
    append_single_phase_chemical('HNO3', 'NitricAcid')
    append_single_phase_chemical('NH4OH')
    append_single_phase_chemical('Denaturant', 'Octane')
    append_single_phase_chemical('DAP', 'Diammonium Phosphate')
    # Urea (CO(NH2)2) -- added 2026-09-01 as an alternate N source to match
    # Kubis et al. 2023's "Revised" fermentation case (SI Table 2), which
    # doses urea instead of DAP. See cbp_reactor.py growth reactions.
    append_single_phase_chemical('Urea', 'Urea')
    append_single_phase_chemical('AmmoniumAcetate')
    append_single_phase_chemical('AmmoniumSulfate')
    append_single_phase_chemical('NaNO3', 'SodiumNitrate')
    append_single_phase_chemical('Oil', 'Oleic acid')
    append_single_phase_chemical('HMF', 'Hydroxymethylfurfural', phase='l')

    chems.HMF.Hf = -99677 * cal2joule
    chems.AmmoniumAcetate.Hf = -154701 * cal2joule
    
    # Will remain in the vapor phase
    extend_single_phase_chemicals(['N2', 'O2', 'CH4', 'H2S', 'SO2'])
    append_single_phase_chemical('CO2')
    
    # Analagous vapors
    append_new_single_phase_chemical('NO2', chems.N2,
                                     formula='NO2',
                                     Hf=7925*cal2joule)
    append_new_single_phase_chemical('NO', chems.N2,
                                     formula='NO',
                                     Hf=82.05)
    append_single_phase_chemical('CO', 'Carbon monoxide', Hf=-110.522)
    
    # Will remain as  solid
    chems.extend([
        oilcane_chemicals.Glucose,
        tmo.Chemical('Xylose', phase='l', Hf=cal2joule*-249440),
        oilcane_chemicals.Sucrose,
    ])
    append_single_phase_chemical('CaSO4')
    
    # Analagous sugars
    append_chemical_copy('Mannose', chems.Glucose)
    append_chemical_copy("Reformed_sugars",chems.Glucose)
    append_chemical_copy('Galactose', chems.Glucose)
    append_chemical_copy('Arabinose', chems.Xylose)
    
    # Other analogues
    append_chemical_copy('CellulaseNutrients', chems.Glucose)
    append_chemical_copy('Extract', chems.Glucose)
    append_chemical_copy('Acetate', chems.AceticAcid)
    append_chemical_copy('Tar', chems.Xylose)
    
    # Chemicals taken from previous study
    chems.append(oilcane_chemicals.Ash)
    chems.append(oilcane_chemicals.NaOH)
    append_new_single_phase_chemical('Lignin',
                                     formula='C8H8O3',
                                     phase='s',
                                     Hf=-108248*cal2joule)
    set_rho(chems.Lignin, 1540)
    set_Cp(chems.Lignin, Cp_cellulosic)
    append_new_single_phase_chemical('SolubleLignin',
                                     formula='C8H8O3',
                                     phase='l',
                                     Hf=-108248*cal2joule)
    #Add in extracted lignin
    append_chemical_copy("Extracted_Lignin",chems.SolubleLignin)
    
    # Create structural carbohydrates
    append_chemical_copy('GlucoseOligomer', chems.Glucose)
    set_Cp(chems.GlucoseOligomer, Cp_cellulosic)
    chems.GlucoseOligomer.Hf = -233200*cal2joule
    chems.GlucoseOligomer.formula = "C6H10O5"
    
    append_chemical_copy('GalactoseOligomer', chems.GlucoseOligomer)
    append_chemical_copy('MannoseOligomer', chems.GlucoseOligomer)
    append_chemical_copy('XyloseOligomer', chems.Xylose)
    set_Cp(chems.XyloseOligomer, Cp_cellulosic)
    chems.XyloseOligomer.Hf = -182100*cal2joule
    chems.XyloseOligomer.formula = "C5H8O4"
    
    append_chemical_copy('ArabinoseOligomer', chems.XyloseOligomer)
    
    # Other
    append_new_single_phase_chemical('Z_mobilis', formula="CH1.8O0.5N0.2",
                                     Hf=-31169.39*cal2joule)
    append_new_single_phase_chemical('C_thermocellum', formula="CH1.8O0.5N0.2",
                                     Hf=-23200.01*cal2joule)# https://pmc.ncbi.nlm.nih.gov/articles/PMC3492117/, used average biomass heat of formation
    append_new_single_phase_chemical('T_reesei', formula="CH1.645O0.445N0.205S0.005",
                                     Hf=-23200.01*cal2joule)
    append_new_single_phase_chemical('Biomass', formula="CH1.64O0.39N0.23S0.0035",
                                     Hf=-23200.01*cal2joule)
    append_new_single_phase_chemical('Cellulose', formula="C6H10O5", # Glucose monomer minus water
                                     Cp=Cp_cellulosic,
                                     Hf=-233200.06*cal2joule)
    append_new_single_phase_chemical('Protein', formula="CH1.57O0.31N0.29S0.007",
                                     Hf=-17618*cal2joule)
    # Kubis Aspen pseudo-components: CPROTEIN and NITRO-01, respectively.
    # Together they reconstruct Protein exactly.
    append_new_single_phase_chemical(
        'ProteinSkeleton', formula="CH1.57O0.31S0.007",
        Hf=chems.Protein.Hf, phase='s',
    )
    append_new_single_phase_chemical(
        'OrganicNitrogen', formula='N', Hf=0.0, phase='s',
    )
    append_new_single_phase_chemical('Enzyme', formula="CH1.59O0.42N0.24S0.01",
                                     Hf=-17618*cal2joule)
    append_new_single_phase_chemical('Glucan', formula='C6H10O5',
                                     Cp=Cp_cellulosic,
                                     Hf=-233200*cal2joule,
                                     phase='s')
    append_new_single_phase_chemical('Xylan', formula="C5H8O4",
                                     Cp=Cp_cellulosic,
                                     Hf=-182100*cal2joule,
                                     phase='s')
    append_new_single_phase_chemical('Xylitol', formula="C5H12O5",
                                     Cp=Cp_cellulosic,
                                     Hf=-243145*cal2joule)
    # Arabitol: no measured Hf found in any accessible source (NIST WebBook has
    # no entry). Formula-only (Joback-style) group-contribution estimates are
    # identical to Xylitol's, since Arabitol (C5H12O5) is a stereoisomer of
    # Xylitol and group-contribution methods cannot distinguish stereoisomers.
    # Copying Xylitol's full property set follows this file's own established
    # convention for isomer pairs (Mannose/Galactose copied from Glucose,
    # Arabinose copied from Xylose, above).
    append_chemical_copy('Arabitol', chems.Xylitol)
    append_new_single_phase_chemical('Cellobiose', formula="C12H22O11",
                                     Cp=Cp_cellulosic,
                                     Hf=-480900*cal2joule)
    # Pseudo-component for a 50/25/25 wt% mixture of water, lactic acid,
    # and protein. Formula and Hf are mass-weighted from those constituents.
    append_new_single_phase_chemical(
        'CSL',
        formula='C1H4.636016405392391O2.0482220687602974N0.16471153440296965S0.0039757956580027155',
        Hf=-549725.0036597698,
    )
    append_chemical_copy('DenaturedEnzyme', chems.Enzyme)
    append_chemical_copy('Arabinan', chems.Xylan)
    append_chemical_copy('Mannan',   chems.Glucan)
    append_chemical_copy('Galactan', chems.Glucan)
    
    # TODO: Maybe remove this
    # For waste water
    append_chemical_copy('WWTsludge', chems.Biomass)
    append_chemical_copy('Cellulase', chems.Enzyme)

    # -------------------------------------------------------------------------
    # C. thermocellum / k-ctherm138 fermentation exchange products
    # Added to capture all exchange fluxes from the CBP reactor.
    # Thermochemical data: NIST WebBook aqueous solution values.
    # All are single-phase liquids (phase='l') — non-volatile at fermentation
    # conditions. N_solutes=1 tells the thermosteam VLE solver to treat these
    # as involatile solutes, preventing NoEquilibrium errors in the wastewater
    # treatment system (AnaerobicDigestion R601).
    # Reference: Foster et al. Metab. Eng. 69, 286-301 (2022) [k-ctherm138]
    # -------------------------------------------------------------------------

    # Formate (formic acid) — PFL pathway byproduct; Hf(aq) NIST
    append_new_single_phase_chemical('Formate', formula='CH2O2',
                                     phase='l', Hf=-101500*cal2joule)
    chems.Formate.N_solutes = 1

    # Pyruvate (pyruvic acid) — overflow metabolite; Hf(aq) NIST
    append_new_single_phase_chemical('Pyruvate', formula='C3H4O3',
                                     phase='l', Hf=-142500*cal2joule)
    chems.Pyruvate.N_solutes = 1

    # L-Malic acid — malate shunt product; Hf(aq) NIST
    append_new_single_phase_chemical('LMalicAcid', formula='C4H6O5',
                                     phase='l', Hf=-264000*cal2joule)
    chems.LMalicAcid.N_solutes = 1

    # L-Valine — largest amino acid secretion flux in WT C. therm
    append_new_single_phase_chemical('LValine', formula='C5H11NO2',
                                     phase='l', Hf=-148000*cal2joule)
    chems.LValine.N_solutes = 1

    # L-Alanine — second largest amino acid secretion flux in WT C. therm
    append_new_single_phase_chemical('LAlanine', formula='C3H7NO2',
                                     phase='l', Hf=-134500*cal2joule)
    chems.LAlanine.N_solutes = 1

    # L-Isoleucine — minor amino acid secretion
    append_new_single_phase_chemical('LIsoleucine', formula='C6H13NO2',
                                     phase='l', Hf=-151900*cal2joule)
    chems.LIsoleucine.N_solutes = 1

    # L-Leucine — minor amino acid secretion (isomer of isoleucine)
    append_new_single_phase_chemical('LLeucine', formula='C6H13NO2',
                                     phase='l', Hf=-154600*cal2joule)
    chems.LLeucine.N_solutes = 1

    # L-Glutamic acid — minor amino acid secretion
    append_new_single_phase_chemical('LGlutamicAcid', formula='C5H9NO4',
                                     phase='l', Hf=-241500*cal2joule)
    chems.LGlutamicAcid.N_solutes = 1

    # L-Aspartic acid — trace amino acid secretion
    append_new_single_phase_chemical('LAsparticAcid', formula='C4H7NO4',
                                     phase='l', Hf=-232600*cal2joule)
    chems.LAsparticAcid.N_solutes = 1

    #etj_chems = cellulosic.create_cellulosic_ethanol_chemicals().copy()    
    #ethylene = tmo.Chemical('Ethylene')
    butene = tmo.Chemical('Butene')          # Butene and hexene are representative surrogates for renewable naphtha
    hexene = tmo.Chemical('Hex-1-ene')  
    decene = tmo.Chemical('Dec-1-ene')       # Decene is representative for SAF
    octene = tmo.Chemical('Octadec-1-ene')   # Octadecene is representative for renewable diesel
    butane = tmo.Chemical('Butane')
    hexane = tmo.Chemical('Hexane')
    octane = tmo.Chemical('Octane')
    decane = tmo.Chemical('Decane')
    octadecane = tmo.Chemical('Octadecane')  
    
    
    hydrogen = tmo.Chemical('Hydrogen')
    syndol = tmo.Chemical('Syndol', search_db = False, default = True, phase = 's')
    ni_sial = tmo.Chemical('Nickel_SiAl', search_db = False, default = True, phase = 's')
    co_mo = tmo.Chemical('CobaltMolybdenum', search_db = False, default = True, phase = 's')
    coal = tmo.Chemical('Coal', search_db = False, default = True, phase = 's')
    syndol.synonyms = ('Dehydration-Catalyst',) 
    ni_sial.synonyms = ('Oligomerization_Catalyst')
    co_mo.synonyms = ('Hydrogenation_Catalyst')




   
    # 4) Extend the base collection
    chems.extend([syndol, ni_sial, co_mo, coal])
    
    # New feature in Thermosteam allows salt and solutes to be accounted 
    # for in VLE; leading to more accurate results. However, it is not included
    # here as there is no significant difference in results.
    # for i in chems['Glucose', 'Xylose']:
    #     i.N_solutes = 1
    # for i in chems['Sucrose', 'CaSO4', 'AmmoniumSulfate']:
    #     i.N_solutes = 2
        
    chems.compile()
    chems.set_synonym('Lime', 'Ca(OH)2')
    chems.set_synonym('Water', 'H2O')
    chems.set_synonym('H2SO4', 'SulfuricAcid')
    chems.set_synonym('NH3', 'Ammonia')
    chems.set_synonym('AmmoniumSulfate', '(NH4)2SO4')
    chems.set_synonym('Denaturant', 'Octane')
    chems.set_synonym('CO2', 'CarbonDioxide')
    return chems


