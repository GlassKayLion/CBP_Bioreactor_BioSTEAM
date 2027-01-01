import biosteam as bst
import thermosteam as tmo

from consolidated_bp.units.high_rate_wwt import (
    InternalCirculationRx,
    AnMBR,
)

from biosteam.wastewater.high_rate import (
    append_wwt_chemicals,
    default_insolubles,
    PolishingFilter,
    BeltThickener,
    SludgeCentrifuge,
)

from biosteam.wastewater.high_rate.system import (
    Skipped,
    BiogasUpgrading,
    ReverseOsmosis,
)

from consolidated_bp.config import load_parameters


@bst.SystemFactory(
    ID='wastewater_sys',
    outs=[dict(ID='RNG'), # renewable natural gas
          dict(ID='biogas'),
          dict(ID='sludge'),
          dict(ID='RO_treated_water'),
          dict(ID='brine')],
    fixed_ins_size=False,
    fthermo=append_wwt_chemicals,
)
def create_high_rate_wastewater_treatment_system(
        ins=None, outs=None, process_ID='6',
        flowsheet=None, autopopulate=False,
        skip_IC=False, IC_kwargs={},
        skip_AnMBR=False, AnMBR_kwargs={},
        skip_AeF=False, AeF_kwargs={}
        ):
    """
    Return a system for wastewater treatment (WWT) as described in Li et al. [1]_
    The system includes internal circulation (IC), anaerobic membrane bioreactors (AnMBR), 
    aerobic polishing filter (AeF),
    belt thickener and sludge centrifuge, and a reverse osmosis unit.
    
    Users can choose whether to skip IC
    (makes sense when influent COD is only on the order of grams per liter),
    AnMBR (not recommended unless the COD is very low),
    and/or AeF (not recommended if want to achieve low COD in the effluent).
    
    Mixed biogas is cooled to 28 °C when hotter, even if upgrading is disabled.
    An optional biogas upgrading unit can be included to upgrade the biogas
    (from IC and AnMBR) as renewable natural gas (RNG) for sale with incentives,
    this is achieved through adjusting `BiogasUpgrading.ratio`.
         
    Parameters
    ----------
    ins : 
        Wastewater streams (without solids). Defaults to all product streams
        at run time that are not sold and cannot generate energy through combustion
        (i.e. streams that have no sink, no price, and a LHV less that 1 kJ / g).
    outs : 
        * [0] RNG
        * [1] biogas
        * [2] sludge
        * [3] RO_treated_water
        * [4] brine
    process_ID : float
        Number of the process.
        E.g., the default `process_ID` is 6,
        then the first mixer of this WWT system will be M601.
    flowsheet : Flowsheet, optional
        If provided, the WWT system will be added to the given flowsheet.
    autopopulate : bool, optional
        Whether to automatically add wastewater streams.
    skip_IC : bool
        Whether to skip the IC unit.
    IC_kwargs : dict
        kwargs to be passed to the IC unit (refer to the doc of the IC unit for details).
    skip_AnMBR : bool
        Whether to skip the AnMBR unit.
    AnMBR_kwargs : dict
        kwargs to be passed to the AnMBR unit (refer to the doc of the AnMBR unit for details).
    skip_AeF : bool
        Whether to skip the AeF unit.
    AeF_kwargs : dict
        kwargs to be passed to the AeF unit (refer to the doc of the AeF unit for details).

    Examples
    --------
    Check for PolishingFilter vent accumulation
    
    >>> from biosteam import Stream, create_high_rate_wastewater_treatment_system, settings
    >>> from biorefineries import cornstover as cs
    >>> settings.set_thermo(cs.create_chemicals())
    >>> feed = Stream(
    ...     ID='wastewater', 
    ...     Water=2.634e+04, 
    ...     Ethanol=0.07225, 
    ...     AceticAcid=24.67, 
    ...     Furfural=6.206, 
    ...     Glycerol=1.784, 
    ...     LacticAcid=17.7, 
    ...     SuccinicAcid=3.472, 
    ...     DAP=1.001, 
    ...     AmmoniumSulfate=17.63, 
    ...     HMF=2.366, 
    ...     Glucose=2.816, 
    ...     Xylose=6.953, 
    ...     Arabinose=12.78, 
    ...     Extract=65.98, 
    ...     Ash=83.52, 
    ...     Lignin=1.659, 
    ...     SolubleLignin=4.202, 
    ...     GlucoseOligomer=6.796, 
    ...     GalactoseOligomer=0.01718, 
    ...     MannoseOligomer=0.009008, 
    ...     XyloseOligomer=2.878, 
    ...     ArabinoseOligomer=0.3508, 
    ...     Z_mobilis=0.6668, 
    ...     Protein=2.569, 
    ...     Glucan=0.1555, 
    ...     Xylan=0.06121, 
    ...     Xylitol=4.88, 
    ...     Cellobiose=0.9419, 
    ...     Arabinan=0.02242, 
    ...     Mannan=0.06448, 
    ...     Galactan=0.01504, 
    ...     Cellulase=25.4, 
    ...     units='kmol/hr'
    ... )
    >>> wwt_sys = create_high_rate_wastewater_treatment_system(ins=feed)
    >>> wwt_sys.simulate()
    >>> wwt_sys.show('cwt100')
    System: wastewater_sys
    Highest convergence error among components in recycle
    stream M603-0 after 6 loops:
    - flow rate   1.57e+01 kmol/hr (0.066%)
    - temperature 1.19e-03 K (0.00039%)
    ins...
    [0] wastewater  
        phase: 'l', T: 298.15 K, P: 101325 Pa
        composition (%): Water              94.7
                         Ethanol            0.000664
                         AceticAcid         0.296
                         Furfural           0.119
                         Glycerol           0.0328
                         LacticAcid         0.318
                         SuccinicAcid       0.0818
                         DAP                0.0264
                         AmmoniumSulfate    0.465
                         HMF                0.0595
                         Glucose            0.101
                         Xylose             0.208
                         Arabinose          0.383
                         Extract            2.37
                         Ash                0.0167
                         Lignin             0.0504
                         SolubleLignin      0.128
                         GlucoseOligomer    0.22
                         GalactoseOligomer  0.000556
                         MannoseOligomer    0.000291
                         XyloseOligomer     0.0759
                         ArabinoseOligomer  0.00925
                         Z_mobilis          0.00328
                         Protein            0.0117
                         Glucan             0.00503
                         Xylan              0.00161
                         Xylitol            0.148
                         Cellobiose         0.0643
                         Arabinan           0.000591
                         Mannan             0.00209
                         Galactan           0.000487
                         Cellulase          0.122
                         -----------------  5.01e+05 kg/hr
    outs...
    [0] RNG  
        phase: 'g', T: 298.15 K, P: 101325 Pa
        flow: 0
    [1] biogas  
        phase: 'g', T: 298.15 K, P: 101325 Pa
        composition (%): CH4  26.9
                         H2S  0.0348
                         CO2  73.1
                         ---  4.33e+04 kg/hr
    [2] sludge  
        phase: 'l', T: 307.85 K, P: 101325 Pa
        composition (%): Water              80
                         Ethanol            2.49e-05
                         AceticAcid         0.0111
                         Furfural           0.00447
                         Glycerol           0.00123
                         NH3                0.0448
                         LacticAcid         0.0117
                         SuccinicAcid       0.00307
                         DAP                0.0636
                         AmmoniumSulfate    1.12
                         HMF                0.00224
                         Glucose            0.0038
                         Xylose             0.00679
                         Arabinose          0.0144
                         Extract            0.0872
                         Ash                0.832
                         Lignin             2.51
                         SolubleLignin      0.00469
                         GlucoseOligomer    0.0081
                         GalactoseOligomer  2.05e-05
                         MannoseOligomer    1.07e-05
                         XyloseOligomer     0.0028
                         ArabinoseOligomer  0.000341
                         Z_mobilis          0.163
                         Protein            0.584
                         Glucan             0.251
                         Xylan              0.0805
                         Xylitol            0.00556
                         Cellobiose         0.00242
                         Arabinan           0.0295
                         Mannan             0.104
                         Galactan           0.0243
                         WWTsludge          14
                         Cellulase          0.00447
                         -----------------  1e+04 kg/hr
    [3] RO_treated_water  
        phase: 'l', T: 303.15 K, P: 101325 Pa
        composition (%): Water  100
                         -----  4.59e+05 kg/hr
    [4] brine  
        phase: 'l', T: 303.15 K, P: 101325 Pa
        composition (%): Water              71.2
                         Ethanol            2.18e-05
                         AceticAcid         0.00971
                         Furfural           0.00391
                         Glycerol           0.00108
                         NH3                1.07
                         LacticAcid         0.0121
                         SuccinicAcid       0.00269
                         DAP                1.48
                         AmmoniumSulfate    26
                         HMF                0.00195
                         Glucose            0.00332
                         Xylose             0.0133
                         Arabinose          0.0126
                         Extract            0.09
                         SolubleLignin      0.00484
                         GlucoseOligomer    0.00822
                         GalactoseOligomer  2.08e-05
                         MannoseOligomer    1.09e-05
                         XyloseOligomer     0.00284
                         ArabinoseOligomer  0.000346
                         Xylitol            0.00486
                         Cellobiose         0.00211
                         Cellulase          0.00462
                         -----------------  8.51e+03 kg/hr
    >>> u = wwt_sys.flowsheet.unit
    >>> print(round(u.R603.outs[3].F_mol, 2))
    50.46
    >>> wwt_sys.simulate()
    >>> print(round(u.R603.outs[3].F_mol, 2))
    50.46
    >>> wwt_sys.simulate()
    >>> print(round(u.R603.outs[3].F_mol, 2))
    50.46
    
    Check if system can finish simulating with a dilute influent stream.
    
    >>> from biosteam import Stream, create_high_rate_wastewater_treatment_system, settings
    >>> from biorefineries import cornstover as cs
    >>> settings.set_thermo(cs.create_chemicals())
    >>> feed = Stream(
    ...     ID='wastewater', 
    ...     Water=2.634e+05, 
    ...     Ethanol=0.07225, 
    ...     AceticAcid=24.67, 
    ...     Furfural=6.206, 
    ...     Glycerol=1.784, 
    ...     LacticAcid=17.7, 
    ...     SuccinicAcid=3.472, 
    ...     DAP=1.001, 
    ...     AmmoniumSulfate=17.63, 
    ...     HMF=2.366, 
    ...     Glucose=2.816, 
    ...     Xylose=6.953, 
    ...     Arabinose=12.78, 
    ...     Extract=65.98, 
    ...     Ash=83.52, 
    ...     Lignin=1.659, 
    ...     SolubleLignin=4.202, 
    ...     GlucoseOligomer=6.796, 
    ...     GalactoseOligomer=0.01718, 
    ...     MannoseOligomer=0.009008, 
    ...     XyloseOligomer=2.878, 
    ...     ArabinoseOligomer=0.3508, 
    ...     Z_mobilis=0.6668, 
    ...     Protein=2.569, 
    ...     Glucan=0.1555, 
    ...     Xylan=0.06121, 
    ...     Xylitol=4.88, 
    ...     Cellobiose=0.9419, 
    ...     Arabinan=0.02242, 
    ...     Mannan=0.06448, 
    ...     Galactan=0.01504, 
    ...     Cellulase=25.4, 
    ...     units='kmol/hr'
    ... )
    >>> wwt_sys = create_high_rate_wastewater_treatment_system(ins=feed)
    >>> wwt_sys.simulate()
    >>> wwt_sys.show('cwt100')
    System: wastewater_sys
    Highest convergence error among components in recycle
    stream M603-0 after 6 loops:
    - flow rate   5.52e+00 kmol/hr (0.027%)
    - temperature 4.36e-04 K (0.00014%)
    ins...
    [0] wastewater  
        phase: 'l', T: 298.15 K, P: 101325 Pa
        composition (%): Water              99.4
                         Ethanol            6.98e-05
                         AceticAcid         0.031
                         Furfural           0.0125
                         Glycerol           0.00344
                         LacticAcid         0.0334
                         SuccinicAcid       0.00859
                         DAP                0.00277
                         AmmoniumSulfate    0.0488
                         HMF                0.00625
                         Glucose            0.0106
                         Xylose             0.0219
                         Arabinose          0.0402
                         Extract            0.249
                         Ash                0.00175
                         Lignin             0.00529
                         SolubleLignin      0.0134
                         GlucoseOligomer    0.0231
                         GalactoseOligomer  5.84e-05
                         MannoseOligomer    3.06e-05
                         XyloseOligomer     0.00797
                         ArabinoseOligomer  0.000971
                         Z_mobilis          0.000344
                         Protein            0.00123
                         Glucan             0.000528
                         Xylan              0.000169
                         Xylitol            0.0156
                         Cellobiose         0.00676
                         Arabinan           6.21e-05
                         Mannan             0.000219
                         Galactan           5.11e-05
                         Cellulase          0.0128
                         -----------------  4.77e+06 kg/hr
    outs...
    [0] RNG  
        phase: 'g', T: 298.15 K, P: 101325 Pa
        flow: 0
    [1] biogas  
        phase: 'g', T: 298.15 K, P: 101325 Pa
        composition (%): CH4  26.9
                         H2S  0.0348
                         CO2  73.1
                         ---  4.33e+04 kg/hr
    [2] sludge  
        phase: 'l', T: 307.9 K, P: 101325 Pa
        composition (%): Water              79.9
                         Ethanol            2e-05
                         AceticAcid         0.00889
                         Furfural           0.00358
                         Glycerol           0.000986
                         NH3                0.0359
                         LacticAcid         0.00936
                         SuccinicAcid       0.00246
                         DAP                0.0511
                         AmmoniumSulfate    0.9
                         HMF                0.00179
                         Glucose            0.00304
                         Xylose             0.00544
                         Arabinose          0.0115
                         Extract            0.0698
                         Ash                0.838
                         Lignin             2.53
                         SolubleLignin      0.00375
                         GlucoseOligomer    0.00649
                         GalactoseOligomer  1.64e-05
                         MannoseOligomer    8.6e-06
                         XyloseOligomer     0.00224
                         ArabinoseOligomer  0.000273
                         Z_mobilis          0.165
                         Protein            0.589
                         Glucan             0.253
                         Xylan              0.0811
                         Xylitol            0.00445
                         Cellobiose         0.00193
                         Arabinan           0.0297
                         Mannan             0.105
                         Galactan           0.0245
                         WWTsludge          14.3
                         Cellulase          0.00358
                         -----------------  9.97e+03 kg/hr
    [3] RO_treated_water  
        phase: 'l', T: 303.15 K, P: 101325 Pa
        composition (%): Water  100
                         -----  4.67e+06 kg/hr
    [4] brine  
        phase: 'l', T: 303.15 K, P: 101325 Pa
        composition (%): Water              96.1
                         Ethanol            2.92e-06
                         AceticAcid         0.0013
                         Furfural           0.000522
                         Glycerol           0.000144
                         NH3                0.144
                         LacticAcid         0.00161
                         SuccinicAcid       0.000359
                         DAP                0.198
                         AmmoniumSulfate    3.49
                         HMF                0.000261
                         Glucose            0.000445
                         Xylose             0.00178
                         Arabinose          0.00168
                         Extract            0.012
                         SolubleLignin      0.000647
                         GlucoseOligomer    0.0011
                         GalactoseOligomer  2.78e-06
                         MannoseOligomer    1.46e-06
                         XyloseOligomer     0.000379
                         ArabinoseOligomer  4.62e-05
                         Xylitol            0.000651
                         Cellobiose         0.000282
                         Cellulase          0.000617
                         -----------------  6.42e+04 kg/hr
    
    """
    # Setup
    if flowsheet: bst.main_flowsheet.set_flowsheet(flowsheet)
    RNG, biogas, sludge, RO_treated_water, brine = outs
    RO_treated_water.register_alias('recycled_water')

    ##### Units #####
    # Mix waste liquids for treatment
    X = str(process_ID)
    MX01 = bst.Mixer(f'M{X}01', ins=ins or [])
    MX01.autopopulate = False if autopopulate is None else autopopulate
    
    @MX01.add_specification(run=True)
    def autopopulate_waste_streams():
        if MX01.autopopulate and not MX01.ins: 
            sys = MX01.system
            streams = bst.FreeProductStreams(sys.streams)
            MX01.ins.extend(streams.noncombustible_slurries)
            for i in sys.facilities:
                if isinstance(i, bst.BlowdownMixer): MX01.ins.append(i.outs[0])

    RX01_outs = (f'biogas_R{X}01', 'IC_eff', 'IC_sludge')
    if skip_IC:
        RX01 = Skipped(f'R{X}01', ins=MX01-0, outs=RX01_outs, main_in=0, main_out=1) # outs[0] is the gas phase
    else:
        RX01 = InternalCirculationRx(f'R{X}01', ins=MX01-0, outs=RX01_outs,
                                     T=35+273.15, **IC_kwargs)

    RX02_outs = (f'biogas_R{X}02', f'permeate_R{X}02', f'sludge_R{X}02', f'vent_R{X}02')
    if skip_AnMBR:
        RX02 = Skipped(f'R{X}02', ins=RX01-1, outs=RX02_outs, main_in=0, main_out=1)
    else:
        # Just setting the prices, flows will be updated upon simulation
        economics = load_parameters("economic.yaml")
        naocl_RX02 = tmo.Stream(f'naocl_R{X}02', NaOCl=0.125, Water=1-0.125, units='kg/hr')
        naocl_RX02.price = economics["wwt_naocl_price"]["value"]
        citric_RX02 = tmo.Stream(f'citric_R{X}02', CitricAcid=1, units='kg/hr')
        citric_RX02.price = economics["wwt_citric_acid_price"]["value"]
        bisulfite_RX02 = tmo.Stream(f'bisulfite_R{X}02', Bisulfite=0.38, Water=1-0.38, units='kg/hr')
        bisulfite_RX02.price = economics["wwt_bisulfite_price"]["value"]
        RX02 = AnMBR(f'R{X}02', ins=(RX01-1, '', naocl_RX02, citric_RX02,
                                     bisulfite_RX02, f'air_R{X}02'),
                     outs=RX02_outs,
                     reactor_type='CSTR',
                     membrane_configuration='cross-flow',
                     membrane_type='multi-tube',
                     membrane_material='ceramic',
                     include_aerobic_filter=False,
                     add_GAC=False,
                     include_degassing_membrane=True,
                     # Below include in the TEA
                     include_pump_building_cost=False,
                     include_excavation_cost=False, **AnMBR_kwargs)

    RX03_outs = (f'biogas_R{X}03', f'treated_R{X}03', f'sludge_R{X}03', f'vent_R{X}03')
    if skip_AeF:
        RX03 = Skipped(f'R{X}03', ins=(RX02-1, ''), outs=RX03_outs, main_in=0, main_out=1)
    else:
        RX03 = PolishingFilter(f'R{X}03', ins=(RX02-1, '', f'air_R{X}03'), outs=RX03_outs,
                              filter_type='aerobic',
                              include_degassing_membrane=False,
                              # Below include in the TEA
                              include_pump_building_cost=False,
                              include_excavation_cost=False,
                              **AeF_kwargs)

    MX02 = bst.Mixer(f'M{X}02', ins=(RX01-0, RX02-0, RX03-0))
    HX01 = bst.HXutility(f'H{X}01', ins=MX02-0, T=301.15, cool_only=True)
    upgrading = BiogasUpgrading('Upgrading', ins=(HX01-0, 'upgrading_placeholder'),
                               outs=(RNG, biogas))

    @upgrading.add_specification(run=True)
    def set_upgrading_conditions():
        # BioSTEAM's upgrading model sets flows only. Assume no further heat or pressure change.
        feed = upgrading.ins[0]
        for gas in upgrading.outs:
            gas.T, gas.P = feed.T, feed.P

    # Recycled the majority of sludge (96%) to the aerobic filter,
    # 96% from the membrane bioreactor in ref [2]
    SX01 = bst.Splitter(f'S{X}01', ins=RX03-2, outs=(f'recycled_S{X}01', f'wasted_S{X}01'),
                              split=0.96)

    solubles = [i.ID for i in SX01.chemicals if not i.ID in default_insolubles]
    SX02 = BeltThickener(f'S{X}02', ins=(RX01-2, RX02-2, SX01-1),
                         outs=(f'eff_S{X}02', f'sludge_S{X}02'),
                         sludge_moisture=0.96, solubles=solubles)

    SX03 = SludgeCentrifuge(f'S{X}03', ins=SX02-1,
                            outs=(f'centrate_S{X}03', sludge),
                            sludge_moisture=0.8, solubles=solubles,
                            centrifuge_type='reciprocating_pusher')

    # Mix recycles to aerobic digestion
    bst.Mixer(f'M{X}03', ins=(SX01-0, SX02-0, SX03-0), outs=1-RX03)

    # Reverse osmosis to treat aerobically polished water
    ReverseOsmosis(f'S{X}04', ins=RX03-1, outs=(RO_treated_water, brine))
