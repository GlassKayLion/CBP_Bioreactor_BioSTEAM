import Cellulosic_Ethanol_BioSTEAM #My modified version of the Cortes-Pena et al. 2021 biorefinery constructor that includes the ATJ chemicals from Cortes-Peña et al 2020
from biorefineries.tea import create_cellulosic_ethanol_tea
from chaospy import distributions as shape
import biosteam as bst
import matplotlib as mpl
import biosteam as bst
import thermosteam as tmo
from biosteam import stream_kwargs
import pandas as pd
import biosteam as bst
import thermosteam as tmo
Rxn = tmo.reaction.Reaction
ParallelRxn = tmo.reaction.ParallelReaction
from biosteam.units.decorators import cost
from biorefineries.tea import cellulosic_ethanol_tea
#Logic
from biosteam.units.design_tools import size_batch

chemicals = Cellulosic_Ethanol_BioSTEAM.chemicals_new.create_cellulosic_ethanol_chemicals()
bst.settings.set_thermo(chemicals)

DAP1 = bst.Stream('DAP1',DAP=600000,units='kg/hr')
CSL1 = bst.Stream('CSL1',CSL=800000,units='kg/hr')

MJ_to_kW = 0.277777778 #(MJ/kwh)
Scale = 105820#kg/hr
Cost = 4700000

#Disc_Mill_Unit_Process
@cost('Flow rate', units='kg/hr', cost=4700000, CE=575.4,
    n=0.63, S=105820, kW=0.5*MJ_to_kW*Scale, BM=1.56, lifetime=30)
class Disc_Mill_Lynd(bst.Unit):
    _N_ins = 2 # Number in inlets
    _N_outs = 2 # Number in outlets
    _ins_size_is_fixed = False
    def _run(self):
        # Equivalent to self.ins[0] when the number of inlets is one
        feed, recycle = (self.ins[0],self.ins[1:])
        (ground) = self.outs[0]

        # Update outlet streams
        stream1, stream2 = (feed.copy(),recycle.copy())
        ground.copy_like(stream1['l'])
        stream2=self.outs[1]

#BatchBioreactor with specific reactions corresponding to C thermocellum
class Consolidated_Bioprocessing(bst.BatchBioreactor):
    auxiliary_unit_names = ('disc_mill')
    V_wf = 0.80
    _N_ins = 4
    _ins_size_is_fixed = False
    days = 6 # From lynd et al 2017
    #Clean up time
    tau_0 = 4 #hrs
    Vol = 757 # m³ (~200,000 gal), individual vessel volume from Humbird et al. 2011, 
           # Appendix A, Area 300 equipment list. Number of reactors sized automatically.
    Temp = 55+273.15
    #N_reactors=2
    _units = {'Flow rate': 'm3/hr',
            'Reactor volume': 'm3',
            'Batch duty': 'kJ/hr',
            'Reactor duty': 'kJ/hr'}
    def _init(self, tau=days*24, N=None, V=Vol, T=Temp, P=101325,
            Nmin=2, Nmax=36, loss=None):
        super()._init(tau, N, V, T, P, Nmin, Nmax)
        self.P = P
        chemicals = self.chemicals
        disc_mill = self.auxiliary(
            "disc_mill",
            Disc_Mill_Lynd,
            ins=self.ins)
        self.loss = ParallelRxn([
        Rxn('Glucose -> 2 LacticAcid',       'Glucose',   0.0300, chemicals),
        Rxn('3 Xylose -> 5 LacticAcid',      'Xylose',    0.0300, chemicals),
        Rxn('3 Arabinose -> 5 LacticAcid',   'Arabinose', 0.0300, chemicals),
        Rxn('Galactose -> 2 LacticAcid',     'Galactose', 0.0300, chemicals),
        Rxn('Mannose -> 2 LacticAcid',       'Mannose',   0.0300, chemicals)])
        self.solubilization = ParallelRxn([
        Rxn('Glucan + H2O -> Glucose',                   'Glucan',   0.88, chemicals), #From Lynd et al 2017, Code adapted from and building upon Cortes-Peña et al 2020
        Rxn('Glucan + H2O -> GlucoseOligomer',           'Glucan',   0.0030, chemicals),
        Rxn('Glucan -> HMF + 2 H2O',                     'Glucan',   0.0030, chemicals),
        Rxn('Galactan + H2O -> GalactoseOligomer',       'Galactan', 0.0240, chemicals),
        Rxn('Galactan -> HMF + 2 H2O',                   'Galactan', 0.0030, chemicals),
        Rxn('Mannan + H2O -> MannoseOligomer',           'Mannan',   0.0030, chemicals),
        Rxn('Mannan -> HMF + 2 H2O',                     'Mannan',   0.0030, chemicals),
        Rxn('Sucrose -> HMF + Glucose + 2H2O',           'Sucrose',  1.0000, chemicals),
        Rxn('Xylan + H2O -> Xylose',                     'Xylan',    0.8800, chemicals),
        Rxn('Xylan + H2O -> XyloseOligomer',             'Xylan',    0.0240, chemicals),
        Rxn('Xylan -> Furfural + 2 H2O',                 'Xylan',    0.0500, chemicals),
        Rxn('Arabinan + H2O -> Arabinose',               'Arabinan', 0.8800, chemicals),
        Rxn('Arabinan + H2O -> ArabinoseOligomer',       'Arabinan', 0.0240, chemicals),
        Rxn('Arabinan -> Furfural + 2 H2O',              'Arabinan', 0.0050, chemicals),
        Rxn('Acetate -> AceticAcid',                     'Acetate',  1.0000, chemicals),
        Rxn('Lignin -> SolubleLignin',                   'Lignin',   0.0500, chemicals)
            ])
        #Note: this is adapted from the Cellulytic Z mobilis metabolism from the humbird paper, this is here as a placeholder. Please correct with proper overall
        #Conversions once the information is obtained. The assumption of 95% carbon going into ethanol has been used in more recent papers, see Klein et al 2024
        self.fermentation = ParallelRxn([
        Rxn('Glucose -> 2 Ethanol + 2 CO2',                             reactant='Glucose',   X=0.882, chemicals=chemicals),#This parameter for C thermocellum, can be targeted to be about 0.6, however, kept at 0.882 to reflect optimistic strain design scenario. 0.95 reflects most optimistic scenario
        Rxn('Glucose + 0.047 CSL + 0.018 DAP -> 6 C_thermocellum + 2.4 H2O', reactant='Glucose',   X=0.0200, chemicals=chemicals,correct_atomic_balance=False),
        Rxn('Glucose + 2 H2O -> 2 Glycerol + O2',                       'Glucose',   0.0040, chemicals),
        Rxn('Glucose + 2 CO2 -> 2 SuccinicAcid + O2',                   'Glucose',   0.0060, chemicals),
        Rxn('3 Xylose -> 5 Ethanol + 5 CO2',                            'Xylose',    0.8500, chemicals),
        Rxn('Xylose + 0.039 CSL + 0.015 DAP -> 5 C_thermocellum + 2 H2O',
                                                                        reactant='Xylose',    X=0.0190, chemicals=chemicals,correct_atomic_balance=False),
        Rxn('3 Xylose + 5 H2O -> 5 Glycerol + 2.5 O2',                  'Xylose',    0.0030, chemicals),
        Rxn('Xylose + H2O -> Xylitol + 0.5 O2',                         'Xylose',    0.0460, chemicals),
        Rxn('3 Xylose + 5 CO2 -> 5 SuccinicAcid + 2.5 O2',              'Xylose',    0.0090, chemicals),
        ])
        if 'CSL' in self.chemicals:
            self.CSL_to_constituents = Rxn(
                'CSL -> 0.5 H2O + 0.25 LacticAcid + 0.25 Protein', 'CSL', 0.50, chemicals, basis='wt',
            )
            self.CSL_to_constituents.basis = 'mol'
        else:
            self.CSL_to_constituents = None
    def _run(self):
        self.disc_mill._run()
        feeds = self.ins
        vent, effluent = self.outs
        vent.P = effluent.P = self.P
        vent.T = effluent.T = self.T
        vent.phase = 'g'
        effluent.mix_from(feeds, energy_balance=False)
        self.solubilization(effluent)
        self.loss(effluent)
        self.fermentation(effluent)
        effluent.empty_negative_flows()
        if self.CSL_to_constituents: self.CSL_to_constituents(effluent)
        vent.empty()
        vent.receive_vent(effluent, energy_balance=False)
    def _design(self):
        Design = self.design_results
        vap, liq, *_ = self._outs
        flow_rate = liq.F_mol
        Design['Flow rate']=flow_rate
        super()._design()
        
    def _cost(self):
        super()._cost()
        
    #Logic
#Adding on the costing for the disc mill specifically
@cost('Flow rate','Disc Mill',units='m3/hr', cost=4700000, CE=575.4,
    n=0.63, S=105820/1222, kW=0.5*MJ_to_kW*Scale/1222, BM=1.56, lifetime=30)
class Consolidated_Bioprocessing_Units(Consolidated_Bioprocessing):
    _ins_size_is_fixed = False
    def _run(self):
        super()._run()
    def _design(self):
        super()._design()
    def _cost(self):
        super()._cost()
        self._decorated_cost()