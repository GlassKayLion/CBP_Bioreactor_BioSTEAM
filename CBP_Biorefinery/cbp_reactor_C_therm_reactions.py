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


class Consolidated_Bioprocessing(bst.BatchBioreactor):
    """
CONSOLIDATED BIOPROCESSING REACTOR
Subclass of BioSTEAM BatchBioreactor3. Implements C. thermocellum CBP:
simultaneous lignocellulose solubilization and ethanol fermentation in a
single vessel, eliminating separate pretreatment and enzymatic hydrolysis1.

Design parameters:
    days      Batch residence time [days]; Lynd et al[1], Table S.2
    tau_0     Cleaning and unloading time [hrs]; Humbird et al[2], Table 9
    Vol       Maximum individual vessel volume [m³] (~200,000 gal);
              Humbird et al[2], Appendix A, Area 300 equipment list.
              N=None: BioSTEAM3 auto-sizes the number of vessels required.
    Temp      Operating temperature [K] (55°C); Lynd et al[1], Table S.2
    V_wf      Working volume fraction; BioSTEAM default3 / Humbird et al[2]"""
    auxiliary_unit_names = ('disc_mill')
    V_wf = 0.80
    _N_ins = 4
    _ins_size_is_fixed = False
    days = 6    # Batch residence time [days]; Lynd et al [1], Table S.2
    tau_0 = 4   # Cleaning and unloading time [hrs]; Humbird et al[2], Table 9
    Vol = 757   # Max vessel volume [m³] (~200,000 gal); Humbird et al[2], Appendix A
    Temp = 60 + 273.15  # Operating temperature [K] (60°C); Balch et al. 2017
    _units = {'Flow rate': 'm3/hr',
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
        disc_mill = self.auxiliary(
            "disc_mill",
            Disc_Mill_Lynd,
            ins=self.ins)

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
            Rxn('Glucan + H2O -> Glucose',             'Glucan',   0.88,   chemicals),  # ref[1], Table S.2
            Rxn('Glucan + H2O -> GlucoseOligomer',     'Glucan',   0.0030, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Glucan -> HMF + 2 H2O',               'Glucan',   0.0030, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Galactan + H2O -> GalactoseOligomer', 'Galactan', 0.0240, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Galactan -> HMF + 2 H2O',             'Galactan', 0.0030, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Mannan + H2O -> MannoseOligomer',     'Mannan',   0.0030, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Mannan -> HMF + 2 H2O',               'Mannan',   0.0030, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Sucrose -> HMF + Glucose + 2H2O',     'Sucrose',  1.0000, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Xylan + H2O -> Xylose',               'Xylan',    0.8800, chemicals),  # ref[1], Table S.2
            Rxn('Xylan + H2O -> XyloseOligomer',       'Xylan',    0.0240, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Xylan -> Furfural + 2 H2O',           'Xylan',    0.0500, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Arabinan + H2O -> Arabinose',         'Arabinan', 0.8800, chemicals),  # ref[1], Table S.2
            Rxn('Arabinan + H2O -> ArabinoseOligomer', 'Arabinan', 0.0240, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Arabinan -> Furfural + 2 H2O',        'Arabinan', 0.0050, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Acetate -> AceticAcid',               'Acetate',  1.0000, chemicals),  # ref[2], Table 20; ref[3]
            Rxn('Lignin -> SolubleLignin',             'Lignin',   0.0500, chemicals),  # ref[2], Table 20; ref[3]
        ])

        # =============================================================================
        # PASTE THIS INTO cbp_reactor.py _init() METHOD
        # Replaces the existing self.fermentation = ParallelRxn([...]) block
        # =============================================================================

        # IMPORTANT SCENARIO NOTE:
        # The X values below are structured as a two-tier system:
        #
        # TIER 1 — Wild-type C. thermocellum (ctxRBA791 pFBA basis):
        #   Reflects all pathways active: high acetate, formate, H2, amino acid secretion
        #   Use this tier to understand what wild-type C. therm actually does
        #
        # TIER 2 — Engineered strain (Lynd 2017 / Tian 2016 AG553-like):
        #   Δldh Δpfl Δpta-ack ΔhydG knockouts redirect flux to ethanol
        #   X_etoh = 0.882 from Lynd 2017 Table S.2
        #   Other X values reduced proportionally
        #
        # The model currently uses Tier 2 (optimistic engineered scenario) per Lynd 2017.
        # Tier 1 X values are provided in comments for reference.

        self.fermentation = ParallelRxn([

            # ── PRIMARY ETHANOL PRODUCTION ────────────────────────────────────────────
            # Via PFOR → ALCD2x (bifunctional adhE) pathway
            # ctxRBA791 reactions: ALCD2x (flux=20.655), ALCD2y (flux=3.902), ETOHt (flux=24.557)
            # Wild-type X = 0.1228 (per ctxRBA791 pFBA, EXCH_etoh_e / (2 * glc_uptake))
            # Engineered X = 0.882 (Lynd et al. 2017, Table S.2 [1])
            # Tian 2016 AG553 (Δldh Δpfl Δpta-ack ΔhydG): ~75% theoretical yield [9]
            # ctxRBA791 source: Willis et al. 2025, mmc3.xlsx EXCH_etoh_e = 24.556 mmol/(gDW·hr)
            Rxn('Glucose -> 2 Ethanol + 2 CO2',
                reactant='Glucose', X=0.882, chemicals=chemicals),
            # Wild-type reference: X=0.1228

            # ── BIOMASS GROWTH ────────────────────────────────────────────────────────
            # C. thermocellum biomass formula: CH1.8O0.5N0.2 (from chemicals_new.py)
            # ctxRBA791: MFA_BIOMASS flux = 8.359 (model units), growth on cellobiose
            #     PLACEHOLDER: CSL/DAP nutrient stoichiometry from Humbird 2011 Z. mobilis [2]
            #     The ctxRBA791 model uses NH4+ and SO4 as N/S sources (EXCH_nh4_e = -65.2,
            #     EXCH_so4_e = -1.65 mmol/(gDW·hr)); CSL/DAP are process approximations.
            #     correct_atomic_balance=False suppresses elemental closure check.
            Rxn('Glucose + 0.047 CSL + 0.018 DAP -> 6 C_thermocellum + 2.4 H2O',
                reactant='Glucose', X=0.0200, chemicals=chemicals,
                correct_atomic_balance=False),

            # ── ACETATE VIA pta-ack PATHWAY ───────────────────────────────────────────
            # ctxRBA791: PTAr (flux=29.945) + ACKr (flux=29.945) → ACt2 (flux=29.968)
            # EXCH_ac_e = 29.968 mmol/(gDW·hr) — MAJOR wild-type byproduct
            # Wild-type X = 0.1498 (29.968 / (2 * 100)) — nearly equal to ethanol!
            # Engineered Δpta-ack (AG553): residual ~1-3 g/L from non-canonical routes [9,10]
            # Replaces Z. mobilis glycerol reaction from Humbird model [2] — GLYCEROL
            # IS NOT PRESENT IN ctxRBA791 EXCHANGE REACTIONS (confirmed)
            # Source: Willis et al. 2025 mmc3.xlsx; Biswas 2015 [7]; Olson 2020 [10]
            Rxn('Glucose -> Ethanol + AceticAcid + CO2',
                reactant='Glucose', X=0.030, chemicals=chemicals),
            # Wild-type reference: X=0.1498; Engineered Δpta-ack: X~0.030

            # ── LACTATE VIA ldh ────────────────────────────────────────────────────────
            # ctxRBA791: LDH_L (flux=6.728) → LACt2r (flux=6.728)
            # EXCH_lac__L_e = 6.728 mmol/(gDW·hr)
            # Wild-type X = 0.0336 (6.728 / (2 * 100))
            # Engineered Δldh: residual 1.3-1.8 g/L from non-ldh reactions [10]
            # Source: Willis et al. 2025 mmc3.xlsx; Olson 2020 [10]; Argyros 2011
            Rxn('Glucose -> 2 LacticAcid',
                reactant='Glucose', X=0.030, chemicals=chemicals),
            # Wild-type reference: X=0.0336; consistent with ctxRBA791

            # ── FORMATE VIA pfl PATHWAY ────────────────────────────────────────────────
            # ctxRBA791: PFL (flux=22.250) → FORt2r (flux=19.258)
            # EXCH_for_e = 19.258 mmol/(gDW·hr) — significant wild-type byproduct
            # Wild-type X = 0.0481 (19.258 / (4 * 100)) — PFL: Pyr → AcCoA + Formate
            # Engineered Δpfl: formate production eliminated [8]
            # NOTE: Not a Z. mobilis artifact — confirmed real C. therm pathway in ctxRBA791
            # In Lynd 2017 optimistic scenario (Δpfl): X ≈ 0 (knocked out)
            # Retain at low X to reflect non-pfl formate sources; set X=0 for Δpfl scenario
            # Source: Willis et al. 2025 mmc3.xlsx; Rydzak 2015 [8]
            # Rxn('Glucose -> 2 Formate + Ethanol + CO2',
            #     reactant='Glucose', X=0.000, chemicals=chemicals),
            # COMMENTED OUT: formate not in standard BioSTEAM cellulosic chemicals package
            # Add formate to chemicals_new.py and uncomment for wild-type scenario

            # ── MALATE SECRETION VIA MALATE SHUNT ─────────────────────────────────────
            # UNIQUE TO C. thermocellum: ctxRBA791 enforces the malate shunt (PEPCK_re,
            # MDH reactions) which is C. therm's primary PEP→Pyruvate route (no PYK!)
            # EXCH_mal__L_e = 7.168 mmol/(gDW·hr) — 4.8% carbon yield
            # Wild-type X = 0.0358 (7.168 / (2 * 100)) — significant!
            # This is NOT present in Humbird Z. mobilis model [2]
            # ctxRBA791 enforces malate shunt via constraint (see mmc8, Figure S1.3)
            # In engineered high-yield strains, malate secretion may decrease as flux
            # redirects to ethanol — not well characterized experimentally
            # Rxn('Glucose -> 2 LMalicAcid + ...',    # stoichiometry needs checking
            #     reactant='Glucose', X=0.036, chemicals=chemicals),
            # COMMENTED OUT: LMalic acid not in standard chemicals; requires addition to chemicals_new.py

            # ── PYRUVATE SECRETION ─────────────────────────────────────────────────────
            # ctxRBA791: EXCH_pyr_e = 6.260 mmol/(gDW·hr) — 3.1% carbon yield
            # Wild-type X = 0.0313 (6.260 / (2 * 100))
            # Associated with growth cessation under high substrate loading [Thompson 2016]
            # Not modeled here — pyruvate secretion is a transient phenomenon
            # Source: Willis et al. 2025 mmc3.xlsx

            # ── AMINO ACID SECRETION ───────────────────────────────────────────────────
            # ctxRBA791 documents FOUR amino acid exchange fluxes:
            #   L-Valine:       4.662 mmol/(gDW·hr)  → 3.9% C yield (EXCH_val__L_e)
            #   L-Isoleucine:   2.280 mmol/(gDW·hr)  → 2.3% C yield (EXCH_ile__L_e)
            #   L-Alanine:      1.015 mmol/(gDW·hr)  → 0.5% C yield (EXCH_ala__L_e)
            #   L-Asparagine:   0.532 mmol/(gDW·hr)  → 0.4% C yield (EXCH_asn__L_e)
            # Total amino acid C yield: ~7.1% (significant!)
            # These are not modeled here because Valine, Isoleucine, Asparagine are not
            # in the standard BioSTEAM cellulosic chemicals package.
            # TO IMPLEMENT: Add these amino acids to chemicals_new.py, then:
            # Rxn('Glucose -> LValine + CO2', 'Glucose', 0.047, chemicals)      # X=val/glc
            # Rxn('Glucose -> LIsoleucine + CO2', 'Glucose', 0.023, chemicals)  # X=ile/glc
            # Rxn('Glucose -> LAlanine + CO2', 'Glucose', 0.010, chemicals)     # X=ala/glc
            # Source: Willis et al. 2025 mmc3.xlsx; Kridelbaugh 2013 PMC9888227 [13]

            # ── XYLOSE REACTIONS (T. saccharolyticum) ────────────────────────────────
            # NOTE: C. thermocellum CANNOT natively ferment xylose [12].
            # The ctxRBA791 model is glucose-only. All xylose fermentation is attributed
            # to T. saccharolyticum in the co-culture.
            # iAT601 (Thompson 2016) [5] documents xylose → ethanol pathway.

            # Primary xylose fermentation (T. sacc ALK2 / engineered homoethanol strain)
            # X=0.850: Lynd et al. 2017 Table S.2 [1]; Shaw 2008 ALK2 ~90%+ theoretical [6]
            Rxn('3 Xylose -> 5 Ethanol + 5 CO2',
                reactant='Xylose', X=0.8500, chemicals=chemicals),

            # T. sacc biomass growth from xylose
            # ⚠️  Same Z. mobilis placeholder stoichiometry caveat as glucose biomass
            Rxn('Xylose + 0.039 CSL + 0.015 DAP -> 5 C_thermocellum + 2 H2O',
                reactant='Xylose', X=0.0190, chemicals=chemicals,
                correct_atomic_balance=False),

            # Residual lactate from xylose (T. sacc Δldh strains: near-zero) [6]
            Rxn('3 Xylose -> 5 LacticAcid',
                reactant='Xylose', X=0.010, chemicals=chemicals),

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
        self.fermentation(effluent)
        effluent.empty_negative_flows()
        if self.CSL_to_constituents:
            self.CSL_to_constituents(effluent)
        vent.empty()
        vent.receive_vent(effluent, energy_balance=False)

    def _design(self):
        # BioSTEAM BatchBioreactor sizing:
        #   Total volume = flow_rate × tau / V_wf
        #   N_reactors   = ceil(total_volume / Vol)
        # Vessel volume basis: Humbird et al[2], Appendix A, Area 300.
        Design = self.design_results
        vap, liq, *_ = self._outs
        flow_rate = liq.F_mol
        Design['Flow rate'] = flow_rate
        super()._design()

    def _cost(self):
        super()._cost()



@cost('Flow rate', 'Disc Mill', units='m3/hr', cost=4700000, CE=575.4,  # [1,4]
      n=0.63, S=105820/1222, kW=0.5*MJ_to_kW*Scale/1222, BM=1.56, lifetime=30)
class Consolidated_Bioprocessing_Units(Consolidated_Bioprocessing):
    """
    CONSOLIDATED_BIOPROCESSING_UNITS
    Disc mill cost scaled from Ramirez et al[4] (via Lynd et al[1], Table S.2):
    S_ref   = 105,820/1222 m³/hr  (kg/hr divided by approximate slurry density)
    CE_ref  = 575.4 (year 2009); Lynd et al[1], Table S.2
    n       = 0.63  (six-tenths rule)
    kW      = 0.5 MJ/kg; Lynd et al[1], Table S.2 (citing Hideno et al[5])
    BM      = 1.56; Humbird et al[2]"""
    _ins_size_is_fixed = False

    def _run(self):
        super()._run()

    def _design(self):
        super()._design()

    def _cost(self):
        super()._cost()
        self._decorated_cost()
