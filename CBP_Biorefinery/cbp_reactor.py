# Modified from: https://github.com/BioSTEAMDevelopmentGroup/Bioindustrial-Park
# Original code Copyright (c) 2023 Cortes-Peña, Yoel; Sarang S. Bhagwat; Li, Yalin
# Modifications Copyright (c) 2026 Glass, Kay
#
# Licensed under the MIT License (see LICENSE-THIRD-PARTY for details)
"""
References:
[1]  Lynd, L. R. et al. Cellulosic ethanol: status and innovation.
     Current Opinion in Biotechnology 45, 202–211 (2017).
[2]  Humbird, D. et al. Process Design and Economics for Biochemical Conversion of
     Lignocellulosic Biomass to Ethanol: Dilute-Acid Pretreatment and Enzymatic
     Hydrolysis of Corn Stover. NREL/TP-5100-47764 (2011) doi:10.2172/1013269.
[3]  Cortes-Peña, Y., Kumar, D., Singh, V. & Guest, J. S. BioSTEAM: A Fast and
     Flexible Platform for the Design, Simulation, and Techno-Economic Analysis of
     Biorefineries under Uncertainty. ACS Sustainable Chem. Eng. 8, 3302–3310 (2020).
[4]  Ramirez, E. C., Johnston, D. B., McAloon, A. J., Yee, W. & Singh, V. Engineering
     process and cost model for a conventional corn wet milling facility.
     Industrial Crops and Products 27, 91–97 (2008).
[5]  Hideno, A. et al. Wet disk milling pretreatment without sulfuric acid for
     enzymatic hydrolysis of rice straw. Bioresource Technology 100, 2706–2711 (2009).
[11] Klein, B. C. et al. Economics and global warming potential of a commercial-scale
     delignifying biorefinery based on co-solvent enhanced lignocellulosic fractionation.
     Energy Environ. Sci. 17, 1202–1215 (2024).
"""

import Cellulosic_Ethanol_BioSTEAM  # Modified from Cortes-Peña et al[3]
from biorefineries.tea import create_cellulosic_ethanol_tea
from chaospy import distributions as shape
import biosteam as bst
import matplotlib as mpl
import thermosteam as tmo
from biosteam import stream_kwargs
import pandas as pd
Rxn = tmo.reaction.Reaction
ParallelRxn = tmo.reaction.ParallelReaction
from biosteam.units.decorators import cost
from biorefineries.tea import cellulosic_ethanol_tea
from biosteam.units.design_tools import size_batch

chemicals = Cellulosic_Ethanol_BioSTEAM.chemicals_new.create_cellulosic_ethanol_chemicals()
bst.settings.set_thermo(chemicals)

DAP1 = bst.Stream('DAP1', DAP=600000, units='kg/hr')
CSL1 = bst.Stream('CSL1', CSL=800000, units='kg/hr')

# Disc mill reference parameters for the cost correlation.
# MJ_to_kW: unit conversion factor (1 MJ/hr = 0.2778 kW).
# Scale: reference throughput [kg/hr] from Lynd et al[1], Table S.2 (citing Ramirez et al[4]).
# Cost:  reference purchase cost [$] at Scale, CEPCI=575.4 (year 2009),
#        from Lynd et al[1], Table S.2 (citing Ramirez et al[4]).
MJ_to_kW = 0.277777778  # MJ to kW conversion
Scale = 105820           # Reference throughput [kg/hr]; Lynd et al[1], Table S.2 (citing ref[4])
Cost = 4700000           # Reference purchase cost [$]; Lynd et al[1], Table S.2 (citing ref[4])


"""
DISC MILL UNIT PROCESS
    Mechanical size reduction of corn stover prior to CBP fermentation,
    replacing thermochemical pretreatment [1].
    Cost correlation parameters (BioSTEAM @cost decorator[3]):
        cost = $4,700,000  Reference purchase cost; Lynd et al[1], Table S.2 (citing Ramirez et al[4])
        CE   = 575.4       Reference CEPCI (year 2009); Lynd et al[1], Table S.2
        n    = 0.63        Economy-of-scale exponent (six-tenths rule)
        S    = 105,820     Reference throughput [kg/hr]; Lynd et al[1] (citing Ramirez et al[4])
        kW   = 0.5 MJ/kg × Scale  Specific power; Lynd et al[1], Table S.2 (citing Hideno et al[5])
        BM   = 1.56        Bare module installation factor; Humbird et al[2]
"""
@cost('Flow rate', units='kg/hr', cost=4700000, CE=575.4,          # refs[1], [4]   
      n=0.63, S=105820, kW=0.5*MJ_to_kW*Scale, BM=1.56, lifetime=30)
class Disc_Mill_Lynd(bst.Unit):
    _N_ins = 2
    _N_outs = 2
    _ins_size_is_fixed = False

    def _run(self):
        feed, recycle = (self.ins[0], self.ins[1:])
        (ground) = self.outs[0]
        stream1, stream2 = (feed.copy(), recycle.copy())
        ground.copy_like(stream1['l'])
        stream2 = self.outs[1]
        mass_in  = self.ins[0].F_mass
        mass_out = sum(s.F_mass for s in self.outs)
        assert abs(mass_in - mass_out) < 1e-3, (
            f"Disc_Mill_Lynd mass not conserved: in={mass_in:.2f} kg/hr, "
            f"out={mass_out:.2f} kg/hr. Check feed phase representation."
        )
    def _design(self):
        self.design_results['Flow rate'] = self.ins[0].F_mass  # kg/hr, all phases


class Consolidated_Bioprocessing(bst.BatchBioreactor):
    """
CONSOLIDATED BIOPROCESSING REACTOR
Subclass of BioSTEAM BatchBioreactor3. Implements C. thermocellum CBP:
simultaneous lignocellulose solubilization and ethanol fermentation in a
single vessel, eliminating separate pretreatment and enzymatic hydrolysis1.

Design parameters:
    days      Batch residence time [days]; Lynd et al[1], Table S.2
    tau_0     Cleaning and unloading time [hrs]; Humbird et al[2], Table 9
    Vol       Maximum individual vessel volume [m³] (~1,000,000 gal);
              Humbird et al[2], Appendix A, Area 300 equipment list.
              N=None: BioSTEAM3 auto-sizes the number of vessels required.
    Temp      Operating temperature [K] (60°C); Balch et al. 2017
    V_wf      Working volume fraction; BioSTEAM default3 / Humbird et al[2]"""
    V_wf = 0.80
    _N_ins = 3   # ins[0]: mixed slurry from M_slurry; ins[1]: CSL; ins[2]: DAP
    _ins_size_is_fixed = False
    days = 6    # Batch residence time [days]; Lynd et al [1], Table S.2
    tau_0 = 4   # Cleaning and unloading time [hrs]; Humbird et al[2], Table 9
    Vol = 3785  # Max vessel volume [m³] (~1,000,000 gal)
              # Source: Lynd et al. 2017 [1] Case 4 spreadsheet,
              #         "Max fermenter volume = 1,000,000 gallons"
              #         Cost basis: Humbird et al. 2011 [2] NREL Area 300
              #         SSCF fermenters (1,000,000 gal each).
              # Previous value 757 m³ (~200,000 gal) incorrectly referenced
              # Humbird Appendix A pretreatment vessel sizing rather than
              # fermentation vessel sizing. Corrected June 2026.
    Temp = 60 + 273.15  # Operating temperature [K] (60°C); Balch et al. 2017
    _units = {
            'Flow rate': 'm3/hr',
            'Reactor volume': 'm3',
            'Batch duty': 'kJ/hr',
            'Reactor duty': 'kJ/hr',
    }

    def _init(self, tau=days*24, N=None, V=Vol, T=Temp, P=101325,
              Nmin=2, Nmax=36, loss=None):
        super()._init(tau, N, V, T, P, Nmin, Nmax)
        self.P = P
        chemicals = self.chemicals

        # Disc mill registered as auxiliary unit so BioSTEAM includes its
        # capital cost and utilities in the R337 cost summary.
        # Pass only ins[0] (feedstock/slurry) as the scaling stream.
        # Disc_Mill_Lynd scales on ins[0].F_mass per @cost decorator.
        # Previously passed self.ins (all inlets including dilution water),
        # which inflated the scaling basis after M_slurry mixer was added.
        # A dummy empty recycle stream satisfies Disc_Mill_Lynd._N_ins=2.
        _disc_mill_recycle = bst.Stream()   # empty; Disc_Mill_Lynd ins[1:] unused
        # Disc mill scales on ins[0] = mixed slurry (~417k kg/hr at 20% solids loading).
        # Physically appropriate: mill processes full diluted slurry in CBP cotreatment.
        # (Ramirez[4] S=105,820 was dry feedstock basis for dry milling — not applicable here.)
        disc_mill = self.auxiliary(
            "disc_mill",
            Disc_Mill_Lynd,
            ins=[self.ins[0], _disc_mill_recycle])

        # ── Contamination loss reactions ──────────────────────────────────────
        # Represents unavoidable microbial contamination converting fermentable
        # sugars to lactic acid. 3% loss rate applied to all C5 and C6 sugars.
        # Adapted from Humbird et al [2], Table 20 (SSCF contamination assumption)
        # via the Cortes-Peña et al [3] BioSTEAM biorefineries implementation.
        self.loss = ParallelRxn([
            Rxn('Glucose -> 2 LacticAcid',     'Glucose',   0.0300, chemicals),  # [2,3]
            Rxn('3 Xylose -> 5 LacticAcid',    'Xylose',    0.0300, chemicals),  # [2,3]
            Rxn('3 Arabinose -> 5 LacticAcid', 'Arabinose', 0.0300, chemicals),  # [2,3]
            Rxn('Galactose -> 2 LacticAcid',   'Galactose', 0.0300, chemicals),  # [2,3]
            Rxn('Mannose -> 2 LacticAcid',     'Mannose',   0.0300, chemicals),  # [2,3]
        ])

        # ── Biomass solubilization reactions ──────────────────────────────────
        # Code structure adapted from Cortes-Peña et al.[3] BioSTEAM
        # biorefineries implementation of Humbird et al.[2], Table 20.
        #
        # Primary conversions (Lynd et al.[1], Table S.2):
        #   Glucan → Glucose   X=0.88  (88% cellulose conversion to glucose)
        #   Xylan  → Xylose    X=0.88  (88% xylan conversion to xylose)
        #   Arabinan → Arabinose X=0.88
        #
        # Minor degradation products: Humbird et al[2], Table 20
        #   (oligomers, HMF, furfural, acetate, soluble lignin)
        self.solubilization = ParallelRxn([
            Rxn('Glucan + H2O -> Glucose',             'Glucan',   0.60,   chemicals),  # ref[1], Table S.2 #originally set to 0.88, 0.6 represents a near term "base case" scenario
            Rxn('Glucan + H2O -> GlucoseOligomer',     'Glucan',   0.0030, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Glucan -> HMF + 2 H2O',               'Glucan',   0.0030, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Galactan + H2O -> GalactoseOligomer', 'Galactan', 0.0240, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Galactan -> HMF + 2 H2O',             'Galactan', 0.0030, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Mannan + H2O -> MannoseOligomer',     'Mannan',   0.0030, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Mannan -> HMF + 2 H2O',               'Mannan',   0.0030, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Sucrose -> HMF + Glucose + 2H2O',     'Sucrose',  1.0000, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Xylan + H2O -> Xylose',               'Xylan',    0.6000, chemicals),  # ref[1], Table S.2 #originally set to 0.88, 0.6 represents a near term "base case" scenario
            Rxn('Xylan + H2O -> XyloseOligomer',       'Xylan',    0.0240, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Xylan -> Furfural + 2 H2O',           'Xylan',    0.0500, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Arabinan + H2O -> Arabinose',         'Arabinan', 0.8800, chemicals),  # ref[1], Table S.2
            Rxn('Arabinan + H2O -> ArabinoseOligomer', 'Arabinan', 0.0240, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Arabinan -> Furfural + 2 H2O',        'Arabinan', 0.0050, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Acetate -> AceticAcid',               'Acetate',  1.0000, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Lignin -> SolubleLignin',             'Lignin',   0.0500, chemicals),  # ref[2], Table 20; ref[3]
        ])

        # ── Fermentation reactions ────────────────────────────────────────────
        # NOTE: Biomass growth stoichiometry (rows 2 and 6 below) is adapted
        # from the Z. mobilis growth reaction in Humbird et al[2], Table 14.
        # This is a placeholder pending C. thermocellum-specific data.
        # correct_atomic_balance=False suppresses BioSTEAM elemental closure
        # check for these reactions.
        # For the most optimistic scenario (X=0.95 carbon to ethanol), see
        # Klein et al[11].
        #
        # Primary fermentation conversions (Lynd et al[1], Table S.2):
        #   Glucose → Ethanol  X=0.882  (optimistic engineered strain scenario)
        #   Xylose  → Ethanol  X=0.850
        # Byproduct reactions adapted from Humbird et al[2] / Cortes-Peña et al[3].
        self.fermentation = ParallelRxn([
            # Primary ethanol; Lynd et al[1], Table S.2
            Rxn('Glucose -> 2 Ethanol + 2 CO2',
                reactant='Glucose', X=0.882, chemicals=chemicals),                   # [1], Table S.2

            # Biomass growth — Z. mobilis placeholder stoichiometry; Humbird et al[2], Table 14
            Rxn('Glucose + 0.047 CSL + 0.018 DAP -> 6 C_thermocellum + 2.4 H2O',
                reactant='Glucose', X=0.0200, chemicals=chemicals,
                correct_atomic_balance=False),                                        #[2], Table 14 (placeholder)

            # Glycerol byproduct; Humbird et al[2] / Cortes-Peña et al[3]   
            Rxn('Glucose + 2 H2O -> 2 Glycerol + O2',
                'Glucose', 0.0040, chemicals),                                        # [2,3]

            # Succinate byproduct; Humbird et al[2] / Cortes-Peña et al[3]
            Rxn('Glucose + 2 CO2 -> 2 SuccinicAcid + O2',
                'Glucose', 0.0060, chemicals),                                        # [2,3]

            # Xylose → ethanol; Lynd et al[1], Table S.2
            Rxn('3 Xylose -> 5 Ethanol + 5 CO2',
                'Xylose', 0.8500, chemicals),                                         # [1], Table S.2

            # T. saccharolyticum biomass — ⚠️ Z. mobilis placeholder; Humbird et al[2], Table 14
            Rxn('Xylose + 0.039 CSL + 0.015 DAP -> 5 C_thermocellum + 2 H2O',
                reactant='Xylose', X=0.0190, chemicals=chemicals,
                correct_atomic_balance=False),                                        # [2], Table 14 (placeholder)

            # Xylose byproducts; Humbird et al[2] / Cortes-Peña et al[3]
            Rxn('3 Xylose + 5 H2O -> 5 Glycerol + 2.5 O2',
                'Xylose', 0.0030, chemicals),                                         # [2,3]
            Rxn('Xylose + H2O -> Xylitol + 0.5 O2',
                'Xylose', 0.0460, chemicals),                                         # [2,3]
            Rxn('3 Xylose + 5 CO2 -> 5 SuccinicAcid + 2.5 O2',
                'Xylose', 0.0090, chemicals),                                         # [2,3]
        ])

        # CSL decomposition to constituent pseudo-components.
        # CSL modeled as 50% water, 25% protein, 25% lactic acid by weight.
        # Basis: Humbird et al[2], Appendix D / Cortes-Peña et al[3] implementation.
        if 'CSL' in self.chemicals:
            self.CSL_to_constituents = Rxn(
                'CSL -> 0.5 H2O + 0.25 LacticAcid + 0.25 Protein',
                'CSL', 0.50, chemicals, basis='wt',
            )                                                                         # [2,3]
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
        self._fermentation_with_nutrient_guard(effluent)
        effluent.empty_negative_flows()
        if self.CSL_to_constituents:
            self.CSL_to_constituents(effluent)
        vent.empty()
        vent.receive_vent(effluent, energy_balance=False)

    def _fermentation_with_nutrient_guard(self, effluent):
        # Biomass growth reactions at indices 1 (Glucose-based) and 5 (Xylose-based)
        # co-consume CSL and DAP. During convergence iterations the nutrient streams
        # may be transiently under-populated, making consumption > available.
        # Scale both growth reactions down proportionally when a nutrient limits,
        # then restore original X so converged results are unaffected.
        rxn_glu = self.fermentation[1]
        rxn_xyl = self.fermentation[5]
        csl     = effluent.imol['CSL']
        dap     = effluent.imol['DAP']
        glucose = effluent.imol['Glucose']
        xylose  = effluent.imol['Xylose']
        csl_demand = 0.047 * rxn_glu.X * glucose + 0.039 * rxn_xyl.X * xylose
        dap_demand = 0.018 * rxn_glu.X * glucose + 0.015 * rxn_xyl.X * xylose
        scale = 1.0
        if csl_demand > 0 and csl < csl_demand:
            scale = min(scale, csl / csl_demand)
        if dap_demand > 0 and dap < dap_demand:
            scale = min(scale, dap / dap_demand)
        if scale < 1.0:
            orig_X_glu, orig_X_xyl = rxn_glu.X, rxn_xyl.X
            rxn_glu.X = orig_X_glu * scale * 0.999
            rxn_xyl.X = orig_X_xyl * scale * 0.999
            try:
                self.fermentation(effluent)
            finally:
                rxn_glu.X = orig_X_glu
                rxn_xyl.X = orig_X_xyl
        else:
            self.fermentation(effluent)

    def _design(self):
        # BioSTEAM BatchBioreactor sizing:
        #   Total volume = flow_rate [m3/hr] × tau [hr] / V_wf
        #   N_reactors   = ceil(total_volume / Vol)
        # Vessel volume basis: Humbird et al[2], Appendix A, Area 300.
        #
        # Flow rate must be in m3/hr to match _units declaration and
        # BatchBioreactor sizing formula. Previous use of liq.F_mol
        # (molar flow, mol/hr) was dimensionally inconsistent — BioSTEAM
        # interpreted moles as m3/hr, massively inflating vessel count.
        # Fix: use liq.F_vol (volumetric flow, m3/hr) at CBP conditions.
        Design = self.design_results
        vap, liq, *_ = self._outs
        flow_rate = liq.F_vol   # m3/hr; consistent with _units declaration
        Design['Flow rate'] = flow_rate
        super()._design()

    def _cost(self):
        super()._cost()
        # Disc mill cost computed directly; BioSTEAM auxiliary costing mechanism
        # does not reliably fire _load_costs() on auxiliary units in this version.
        # Formula: purchase_cost = cost_ref * (S / S_ref)^n * (CE / CE_ref)
        # Parameters: Lynd et al[1] Table S.2, Ramirez et al[4], Humbird et al[2] BM=1.56
        CE_ref = 575.4
        cost_ref = 4700000
        S_ref = 105820
        n = 0.63
        BM = 1.56
        S = self.ins[0].F_mass  # mixed slurry [kg/hr]; physically appropriate for wet cotreatment
        disc_mill_purchase = cost_ref * (S / S_ref)**n * (bst.CE / CE_ref)
        self.baseline_purchase_costs['Disc mill'] = disc_mill_purchase
        self.F_BM['Disc mill'] = BM


class Consolidated_Bioprocessing_Units(Consolidated_Bioprocessing):
    """
    CONSOLIDATED_BIOPROCESSING_UNITS
    Disc mill cost handled by Disc_Mill_Lynd auxiliary unit registered in
    Consolidated_Bioprocessing._init() via self.auxiliary().
    BioSTEAM includes auxiliary unit capital cost in parent unit cost summary.

    Previous @cost decorator on this class duplicated the disc mill cost —
    removed to prevent double counting.

    Disc mill reference parameters (via auxiliary Disc_Mill_Lynd):
    cost    = $4,700,000; Ramirez et al[4] via Lynd et al[1], Table S.2
    CE_ref  = 575.4 (year 2009)
    S_ref   = 105,820 kg/hr dry feedstock throughput
    n       = 0.63 (six-tenths rule)
    kW      = 0.5 MJ/kg; Hideno et al[5] via Lynd et al[1]
    BM      = 1.56; Humbird et al[2]
    """
    _ins_size_is_fixed = False

    def _run(self):
        super()._run()

    def _design(self):
        super()._design()

    def _cost(self):
        super()._cost()
        # disc_mill._design() and _cost() called in Consolidated_Bioprocessing._cost().
        # No additional action needed here.
