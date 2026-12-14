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

# NITROGEN SOURCE: switched from DAP to Urea (2026-09-01) to match Kubis
# et al. 2023's "Revised" fermentation condition set (SI Table 2), which
# uses urea instead of DAP as the inorganic nitrogen source. DAP and urea
# both supply 2 mol N per mol (DAP=(NH4)2HPO4, Urea=CO(NH2)2), so the
# molar growth-reaction coefficients below are unchanged -- only the N
# carrier species and its price/stream identity changed. Kubis's SI also
# raises total inorganic N loading (0.261 g/L as DAP -> 0.387 g/L as
# urea) as part of the same "Revised" condition set; that loading-level
# change is NOT applied here (this model doses N by reaction demand, not
# by an external g/L target -- see _fermentation_with_nutrient_guard).
Urea1 = bst.Stream('Urea1', Urea=600000, units='kg/hr')
CSL1 = bst.Stream('CSL1', CSL=800000, units='kg/hr')

# Disc mill reference parameters for the cost correlation.
# MJ_to_kW: unit conversion factor (1 MJ/hr = 0.2778 kW).
# Scale: reference throughput [kg/hr] from Lynd et al[1], Table S.2 (citing Ramirez et al[4]).
# Cost:  reference purchase cost [$] at Scale, CEPCI=575.4 (year 2009),
#        from Lynd et al[1], Table S.2 (citing Ramirez et al[4]).
MJ_to_kW = 0.277777778  # MJ to kW conversion

# Disc-mill electricity basis (ADDED 2026-10-20, approved by Kay Glass; see
# Consolidated_Bioprocessing._cost for the full derivation).
DISC_MILL_SPECIFIC_ENERGY_MJ_PER_KG = 0.5   # Lynd et al. 2017 [1] Table S.2 (citing Hideno et al. 2009 [5])
# Insoluble solids the 0.5 MJ/kg applies to: the components of Kubis & Lynd
# 2023's CISOLID substream (TEA_Economics_6.22.23.xlsm, Fermentors!B45:B53).
DISC_MILL_INSOLUBLE_IDS = ('Glucan', 'Galactan', 'Mannan', 'Xylan', 'Arabinan',
                           'Lignin', 'Acetate', 'Protein', 'Ash')
Scale = 105820           # Reference throughput [kg/hr]: corn as received, 100,000 bu/day; Ramirez et al[4] p. 91
Cost = 4700000           # Reference INSTALLED cost [$]; Ramirez et al[4] Table 3 (p. 95), Milling and separation


"""
DISC MILL UNIT PROCESS
    Mechanical size reduction of corn stover prior to CBP fermentation,
    replacing thermochemical pretreatment [1].
    Cost correlation parameters (BioSTEAM @cost decorator[3]):
        cost = $4,700,000  Reference INSTALLED cost; Ramirez et al[4] Table 3 (p. 95)
        CE   = 525.4       Reference CEPCI (2007; Ramirez et al[4] p. 95)
        n    = 0.6         Economy-of-scale exponent (six-tenths rule; Seider et al. 2016)
        S    = 105,820     Reference throughput [kg/hr], corn as received; Ramirez et al[4] p. 91
        kW   = 0.5 MJ/kg × Scale  Specific power; Lynd et al[1], Table S.2 (citing Hideno et al[5])
        BM   = 1.0         Ramirez's cost is already installed (equipment x 3, p. 95)
    CHANGED 2026-12-14 (Kay Glass): CE, n, BM and the cost/size wording updated to
    match Consolidated_Bioprocessing._cost. NOTE: this decorator never runs (the
    unit is only an auxiliary of R337); R337._cost sets the disc-mill cost itself.
"""
@cost('Flow rate', units='kg/hr', cost=4700000, CE=525.4,          # Ramirez et al[4] p. 95 (never runs; see above)
      n=0.6, S=105820, kW=0.5*MJ_to_kW*Scale, BM=1.0, lifetime=30)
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
    Temp      Operating temperature [K] (55°C); Kubis & Lynd 2023 (CHANGED 2026-12-14, was 60°C, Balch et al. 2017)
    V_wf      Working volume fraction; BioSTEAM default3 / Humbird et al[2]"""
    V_wf = 0.80
    _N_ins = 3   # ins[0]: mixed slurry from M_slurry; ins[1]: CSL; ins[2]: Urea (was DAP)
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
    # Operating temperature (CHANGED 2026-12-14, Kay Glass): 55°C, as Kubis & Lynd 2023
    # (TEA_Mastersheet_6.22.23.xlsx Fermentation Table E5 = 55; Aspen scenario 2: Q914 and
    # FERMCSL at 55°C, STR69 55°C). Was 60°C (Balch et al. 2017).
    Temp = 55 + 273.15  # [K]
    # Plant feedstock stream (as received) that sizes the disc-mill capital; set by the
    # flowsheet builder (e.g. CBP_Modified_Biorefinery.Build_Flowsheet). ADDED 2026-12-14.
    disc_mill_feedstock = None
    _units = {
            'Flow rate': 'm3/hr',
            'Reactor volume': 'm3',
            'Batch duty': 'kJ/hr',
            'Reactor duty': 'kJ/hr',
            'Disc mill insoluble solids': 'kg/hr',
            'Disc mill power': 'kW',
    }

    def _init(self, tau=days*24, N=None, V=Vol, T=Temp, P=101325,
              Nmin=2, Nmax=36, loss=None, match_kubis_solubilization=True):
        super()._init(tau, N, V, T, P, Nmin, Nmax)
        self.P = P
        # ADDED 2026-11-19 (Kay Glass: "Please match kubis"). True (default):
        # solubilization as in Kubis & Lynd 2023 Scenario II (see the
        # solubilization block below). False: the earlier Humbird-pretreatment
        # side reactions. Read once here, so pass it at construction; the
        # attribute is read-only (see the property below) so a later
        # assignment cannot silently do nothing.
        if not isinstance(match_kubis_solubilization, bool):
            raise TypeError('match_kubis_solubilization must be True or False, '
                            f'not {match_kubis_solubilization!r}')
        self._match_kubis_solubilization = match_kubis_solubilization
        chemicals = self.chemicals

        # Disc mill registered as auxiliary unit so BioSTEAM includes its
        # capital cost and utilities in the R337 cost summary.
        # NOTE 2026-10-20: in BioSTEAM 2.44.3 the auxiliary's own _design/_cost
        # never run, so it contributes neither cost nor power; the capital is
        # set directly in Consolidated_Bioprocessing._cost and, since
        # 2026-10-20, the power too (see there).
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
        #   -- used only when match_kubis_solubilization=False (else branch).
        #
        # KUBIS MATCH (ADDED 2026-11-19, Kay Glass: "Please match kubis").
        # Why: the side reactions below (oligomers, HMF, furfural, soluble
        # lignin, Sucrose -> HMF) are the default reaction list of BioSTEAM's
        # PretreatmentReactorSystem (biorefineries 2.35.1, cellulosic/units.py:
        # 133-151; used for dilute-acid and hot-water pretreatment), i.e.
        # thermochemical-pretreatment chemistry; the CBP has no such step. They
        # stacked on top of the 0.88 primaries, so the 2026-11-09 run converted
        # 0.886 glucan, 0.954 xylan, 0.909 arabinan, 0.907 galactan, 0.886
        # mannan, and solubilized 5% of the lignin.
        # Kubis & Lynd 2023 states one rule, "Carbohydrate Solubilization (%)
        # = 88" (TEA_Mastersheet_6.22.23.xlsx, 'Fermentation Table'!E12, the
        # Reference Case column; the Revised Case cell F12 is blank). His
        # Scenario II Aspen file (Kubis et al stream summary from Aspen -
        # scenario 2.xlsx, 'Material') confirms it: across his solubilization
        # block Q914 (STR4 -> 105) CELLULOS, GALACTAN, MANNAN, XYLAN, ARABINAN
        # and ACETATE convert 0.880000; LIGNIN and EXTRACT pass unchanged; HMF,
        # FURFURAL, the five oligomers and LGNSOL are zero in every stream.
        # Sucrose is not touched in Q914; his fermentation block FERMCSL
        # converts it directly at 0.980000, the same 0.98 it applies to every
        # sugar (STR4 641.67 -> 106A 12.83 kg/hr).
        # So with match_kubis_solubilization=True: primaries unchanged (0.88),
        # all side reactions X = 0, Acetate -> AceticAcid X = 0.88 (was 1.0),
        # Lignin -> SolubleLignin X = 0. This model has no sucrose fermentation
        # reaction, so index 9 hydrolyses sucrose to glucose with no HMF, at
        # Kubis's 0.98 (leaving his 2% unreacted); that glucose then follows
        # this model's glucose reactions (loss + fermentation, ~94% consumed),
        # leaving ~38 kg/hr more unfermented sugar than Kubis (accepted; small).
        # Every reaction keeps its index (demo/wrapper.py, mc_wrapper.py,
        # ua_rules_2026_10_21.py and the GSA scripts index or loop over this
        # list), so index 9 changes stoichiometry, not position. (Pre-existing
        # bug, not fixed here: demo/wrapper.py and mc_wrapper.py write index [8]
        # as if it were xylan; [8] is Mannan -> HMF, xylan is [10].) The UA
        # (ua_rules _add_conversion) skips reactions with X <= 0, so the zeroed
        # ones are not sampled.
        # Sucrose stoichiometry 'Sucrose + H2O -> 2 Glucose': BioSTEAM's own
        # sucrose hydrolysis (biosteam 2.44.3 units/nrel_bioreactor.py:372,
        # NRELFermentation; BioSTEAM = ref[3]). Glucose + fructose are lumped
        # as glucose (C6H12O6 isomers, mass-exact; Kubis's component list has
        # no fructose either). FLAG: this is a code convention, not a textbook
        # or journal source.
        if self.match_kubis_solubilization:
            self.solubilization = ParallelRxn([
                Rxn('Glucan + H2O -> Glucose',             'Glucan',   0.88,   chemicals),  # [0]  ref[1], Table S.2; Kubis 0.880
                Rxn('Glucan + H2O -> GlucoseOligomer',     'Glucan',   0.,     chemicals),  # [1]  Kubis: none
                Rxn('Glucan -> HMF + 2 H2O',               'Glucan',   0.,     chemicals),  # [2]  Kubis: none
                Rxn('Galactan + H2O -> Galactose',         'Galactan', 0.88,   chemicals),  # [3]  Kubis 0.880
                Rxn('Galactan + H2O -> GalactoseOligomer', 'Galactan', 0.,     chemicals),  # [4]  Kubis: none
                Rxn('Galactan -> HMF + 2 H2O',             'Galactan', 0.,     chemicals),  # [5]  Kubis: none
                Rxn('Mannan + H2O -> Mannose',             'Mannan',   0.88,   chemicals),  # [6]  Kubis 0.880
                Rxn('Mannan + H2O -> MannoseOligomer',     'Mannan',   0.,     chemicals),  # [7]  Kubis: none
                Rxn('Mannan -> HMF + 2 H2O',               'Mannan',   0.,     chemicals),  # [8]  Kubis: none
                Rxn('Sucrose + H2O -> 2 Glucose',          'Sucrose',  0.98,   chemicals),  # [9]  Kubis FERMCSL 0.980; stoich. BioSTEAM ref[3]
                Rxn('Xylan + H2O -> Xylose',               'Xylan',    0.88,   chemicals),  # [10] ref[1], Table S.2; Kubis 0.880
                Rxn('Xylan + H2O -> XyloseOligomer',       'Xylan',    0.,     chemicals),  # [11] Kubis: none
                Rxn('Xylan -> Furfural + 2 H2O',           'Xylan',    0.,     chemicals),  # [12] Kubis: none
                Rxn('Arabinan + H2O -> Arabinose',         'Arabinan', 0.88,   chemicals),  # [13] ref[1], Table S.2; Kubis 0.880
                Rxn('Arabinan + H2O -> ArabinoseOligomer', 'Arabinan', 0.,     chemicals),  # [14] Kubis: none
                Rxn('Arabinan -> Furfural + 2 H2O',        'Arabinan', 0.,     chemicals),  # [15] Kubis: none
                Rxn('Acetate -> AceticAcid',               'Acetate',  0.88,   chemicals),  # [16] Kubis 0.880 (was 1.0)
                Rxn('Lignin -> SolubleLignin',             'Lignin',   0.,     chemicals),  # [17] Kubis: lignin unchanged
            ])
        else:
            self.solubilization = ParallelRxn([
                Rxn('Glucan + H2O -> Glucose',             'Glucan',   0.88,   chemicals),  # ref[1], Table S.2 #originally set to 0.88, 0.6 represents a near term "base case" scenario
                Rxn('Glucan + H2O -> GlucoseOligomer',     'Glucan',   0.0030, chemicals),  # ref[2], Table 6; ref[3]
                Rxn('Glucan -> HMF + 2 H2O',               'Glucan',   0.0030, chemicals),  # ref[2], Table 6; ref[3]
                Rxn('Galactan + H2O -> Galactose',         'Galactan', 0.88,   chemicals),  # NEW -- mirrors Glucan->Glucose primary conversion rate
                Rxn('Galactan + H2O -> GalactoseOligomer', 'Galactan', 0.0240, chemicals),  # ref[2], Table 6; ref[3]
                Rxn('Galactan -> HMF + 2 H2O',             'Galactan', 0.0030, chemicals),  # ref[2], Table 6; ref[3]
                Rxn('Mannan + H2O -> Mannose',             'Mannan',   0.88,   chemicals),  # NEW -- mirrors Glucan->Glucose primary conversion rate
                Rxn('Mannan + H2O -> MannoseOligomer',     'Mannan',   0.0030, chemicals),  # ref[2], Table 6; ref[3]
                Rxn('Mannan -> HMF + 2 H2O',               'Mannan',   0.0030, chemicals),  # ref[2], Table 6; ref[3]
                Rxn('Sucrose -> HMF + Glucose + 2H2O',     'Sucrose',  1.0000, chemicals),  # ref[2], Table 6; ref[3]
                Rxn('Xylan + H2O -> Xylose',               'Xylan',    0.8800, chemicals),  # ref[1], Table S.2 #originally set to 0.88, 0.6 represents a near term "base case" scenario
                Rxn('Xylan + H2O -> XyloseOligomer',       'Xylan',    0.0240, chemicals),  # ref[2], Table 6; ref[3]
                Rxn('Xylan -> Furfural + 2 H2O',           'Xylan',    0.0500, chemicals),  # ref[2], Table 6; ref[3]
                Rxn('Arabinan + H2O -> Arabinose',         'Arabinan', 0.8800, chemicals),  # ref[1], Table S.2
                Rxn('Arabinan + H2O -> ArabinoseOligomer', 'Arabinan', 0.0240, chemicals),  # ref[2], Table 6; ref[3]
                Rxn('Arabinan -> Furfural + 2 H2O',        'Arabinan', 0.0050, chemicals),  # ref[2], Table 6; ref[3]
                Rxn('Acetate -> AceticAcid',               'Acetate',  1.0000, chemicals),  # ref[2], Table 6; ref[3]
                Rxn('Lignin -> SolubleLignin',             'Lignin',   0.0500, chemicals),  # ref[2], Table 6; ref[3]
            ])

        # ── Fermentation reactions ────────────────────────────────────────────
        # NOTE: Biomass growth stoichiometry (reactant-side chemistry: CSL/Urea
        # dosing, C_thermocellum product) is adapted from the Z. mobilis growth
        # reaction in Humbird et al[2], Table 14 -- still a placeholder pending
        # real C. thermocellum/T. saccharolyticum organism-specific growth-yield
        # data (checklist Item 5, unresolved).
        #
        # The EXTENT (X) below is no longer taken from that Z. mobilis
        # placeholder, though (CHANGED 2026-09-03, checklist Item 7). Kubis &
        # Lynd 2023 SI Appendix A.2, Table 2 ("Fermentation Conditions and
        # Assumed Conversions") independently reports "Conversion to Cells (%)
        # = 4.75" as a single aggregate, organism-agnostic figure (not split by
        # sugar). Using the same extent convention already verified against
        # Kubis for the primary-ethanol reaction just below -- X=0.882 applied
        # to substrate remaining AFTER the `loss` reaction's 3% take
        # (0.882 * 0.97 = 0.8555 = 85.55%, an exact match to Kubis's own
        # "Conversion to Products" row) -- the growth extent that reproduces
        # Kubis's 4.75% aggregate cells conversion is:
        #
        #     X_cells = 0.0475 / 0.97 = 0.048969... -> 0.04897
        #
        # Previously X=0.0200 (glucose/galactose/mannose-based) and X=0.0190
        # (xylose/arabinose-based) -- an indirect ~1.8-1.9% cells-of-substrate
        # result, about 2.6x below Kubis's stated 4.75%. Kubis reports one
        # blanket figure, not split by sugar, so all five growth reactions
        # below now share this single derived value instead of the old
        # two-tier hexose/pentose split.
        # correct_atomic_balance=False suppresses BioSTEAM elemental closure
        # check for these reactions.
        # For the most optimistic scenario (X=0.95 carbon to ethanol), see
        # Klein et al[11].
        #
        # Primary fermentation conversions (Lynd et al[1], Table S.2, Scenario 4):
        #   Glucose → Ethanol  X=0.882  (optimistic engineered strain scenario)
        #   Xylose  → Ethanol  X=0.882  (CORRECTED 2026-09-02 -- was 0.850, Scenario
        #   1/2's value; Scenario 4's Table S.2 row states 88.2% uniformly across
        #   'glucose, xylose, etc.' -- Kubis validation audit)
        # Byproduct reactions (CHANGED 2026-12-14, Kay Glass): acetic acid, as in
        # Kubis & Lynd 2023's Aspen model. Block FERMCSL (Kubis Aspen scenario 2,
        # "CBP_reactions_and_streams_Aspen_data_Kubis_model.pdf" p. 1), reactions 13-17:
        #   GLUCOSE/GALACTOS/MANNOSE --> 3 AACID      frac. conversion 0.049
        #   XYLOSE/ARABINOS          --> 2.5 AACID    frac. conversion 0.049
        # (reaction 18, SUCROSE + H2O --> 6 AACID, has no counterpart here: R337
        # hydrolyses sucrose to glucose during solubilization). Check against the
        # same file: AACID 22.10025 -> 61.01075 kmol/hr across FERMCSL = 0.049 of
        # the inlet sugars at these stoichiometries. Replaces the Humbird et al[2]
        # Z. mobilis byproducts (glycerol, succinic acid, xylitol, arabitol), which
        # Kubis's FERMCSL does not produce.
        _acetic_X = 0.049                    # Kubis Aspen FERMCSL rxns 13-17
        self.fermentation = ParallelRxn([
            # Primary ethanol; Lynd et al[1], Table S.2
            Rxn('Glucose -> 2 Ethanol + 2 CO2',
                reactant='Glucose', X=0.882, chemicals=chemicals),                   # [1], Table S.2

            # Biomass growth — Z. mobilis placeholder stoichiometry; Humbird et al[2], Table 14.
            # X=0.04897 = 0.0475/0.97, derived from Kubis SI Table 2's aggregate
            # "Conversion to Cells" = 4.75% (checklist Item 7; see header above).
            Rxn('Glucose + 0.047 CSL + 0.018 Urea -> 6 C_thermocellum + 2.4 H2O',
                reactant='Glucose', X=0.04897, chemicals=chemicals,
                correct_atomic_balance=False),                                        # Kubis SI Table 2 (Item 7); N source = urea, Kubis 2023 Revised case

            # Acetic acid byproduct; Kubis Aspen FERMCSL rxn 13
            Rxn('Glucose -> 3 AceticAcid', 'Glucose', _acetic_X, chemicals),

            # Xylose → ethanol; Lynd et al[1], Table S.2, Scenario 4 (88.2% of
            # glucose, xylose, etc.). CORRECTED 2026-09-02 -- was 0.8500 (Scenario
            # 1/2's value) -- Kubis validation audit.
            Rxn('3 Xylose -> 5 Ethanol + 5 CO2',
                'Xylose', 0.8820, chemicals),                                         # [1], Table S.2 (Scenario 4)

            # T. saccharolyticum biomass — ⚠️ Z. mobilis placeholder; Humbird et al[2], Table 14.
            # X=0.04897 = 0.0475/0.97, derived from Kubis SI Table 2's aggregate
            # "Conversion to Cells" = 4.75% (checklist Item 7; see header above).
            Rxn('Xylose + 0.039 CSL + 0.015 Urea -> 5 C_thermocellum + 2 H2O',
                reactant='Xylose', X=0.04897, chemicals=chemicals,
                correct_atomic_balance=False),                                        # Kubis SI Table 2 (Item 7); N source = urea, Kubis 2023 Revised case

            # Acetic acid byproduct; Kubis Aspen FERMCSL rxn 14
            Rxn('Xylose -> 2.5 AceticAcid', 'Xylose', _acetic_X, chemicals),

            # -- Galactose (C6H12O6, same entry point as Glucose via the Leloir
            # pathway -> glucose-6-phosphate) -- mirrors Glucose's 3 reactions
            # exactly. Herring et al. 2016 confirms galactose fermentation by
            # T. saccharolyticum. Extents copied from Glucose as a starting
            # assumption, NOT independently measured per-sugar data -- flag for
            # sensitivity testing.
            Rxn('Galactose -> 2 Ethanol + 2 CO2',
                reactant='Galactose', X=0.882, chemicals=chemicals),
            Rxn('Galactose + 0.047 CSL + 0.018 Urea -> 6 C_thermocellum + 2.4 H2O',
                reactant='Galactose', X=0.04897, chemicals=chemicals,                # Kubis SI Table 2 (Item 7): 0.0475/0.97
                correct_atomic_balance=False),
            Rxn('Galactose -> 3 AceticAcid', 'Galactose', _acetic_X, chemicals),     # Kubis FERMCSL rxn 15

            # -- Mannose (C6H12O6, same entry point as Glucose via mannose-6-P
            # isomerase -> fructose-6-P) -- mirrors Glucose's 3 reactions exactly.
            Rxn('Mannose -> 2 Ethanol + 2 CO2',
                reactant='Mannose', X=0.882, chemicals=chemicals),
            Rxn('Mannose + 0.047 CSL + 0.018 Urea -> 6 C_thermocellum + 2.4 H2O',
                reactant='Mannose', X=0.04897, chemicals=chemicals,                 # Kubis SI Table 2 (Item 7): 0.0475/0.97
                correct_atomic_balance=False),
            Rxn('Mannose -> 3 AceticAcid', 'Mannose', _acetic_X, chemicals),         # Kubis FERMCSL rxn 16

            # -- Arabinose (C5H10O5, same PPP entry point as Xylose via
            # arabinose isomerase -> ribulokinase -> epimerase -> D-xylulose-5-P)
            # -- mirrors Xylose's 3 reactions exactly.
            # Arabinose → ethanol; Lynd et al[1], Table S.2, Scenario 4 (88.2% of
            # glucose, xylose, etc.). CORRECTED 2026-09-02 -- was 0.8500 (Scenario
            # 1/2's value) -- Kubis validation audit.
            Rxn('3 Arabinose -> 5 Ethanol + 5 CO2',
                'Arabinose', 0.8820, chemicals),
            Rxn('Arabinose + 0.039 CSL + 0.015 Urea -> 5 C_thermocellum + 2 H2O',
                reactant='Arabinose', X=0.04897, chemicals=chemicals,               # Kubis SI Table 2 (Item 7): 0.0475/0.97
                correct_atomic_balance=False),
            Rxn('Arabinose -> 2.5 AceticAcid', 'Arabinose', _acetic_X, chemicals),   # Kubis FERMCSL rxn 17
        ])

        # CSL decomposition to constituent pseudo-components.
        # CSL modeled as 50% water, 25% protein, 25% lactic acid by weight.
        # Basis: Humbird et al[2], Appendix D / Cortes-Peña et al[3] implementation.
        if 'CSL' in self.chemicals:
            self.CSL_to_constituents = Rxn(
                'CSL -> 0.5 H2O + 0.25 LacticAcid + 0.25 Protein',
                'CSL', 1.00, chemicals, basis='wt',
            )                                                                         # [2,3]
            # CHANGED 2026-12-08 (Kay Glass): X 0.50 -> 1.00. BioSTEAM uses 1.0000 in
            # every CSL_to_constituents (biorefineries cellulosic/units.py:470, 576, 680;
            # cane/units.py:70); at 0.50 half the CSL left R337 undecomposed (1,322.8 kg/h).
            self.CSL_to_constituents.basis = 'mol'
        else:
            self.CSL_to_constituents = None

    @property
    def match_kubis_solubilization(self):
        """[bool] Kubis-matched solubilization (set at construction only;
        read-only). ADDED 2026-11-19."""
        return self._match_kubis_solubilization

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
        # Biomass growth reactions co-consume CSL and Urea (N source; switched
        # from DAP 2026-09-01 to match Kubis et al. 2023's Revised case).
        # During convergence iterations the nutrient streams may be
        # transiently under-populated, making consumption > available. Scale
        # all growth reactions down proportionally when a nutrient limits,
        # then restore original X so converged results are unaffected.
        #
        # (fermentation index, CSL coefficient, Urea coefficient, sugar reactant)
        # CSL/Urea coefficients: C6 sugars (Glucose/Galactose/Mannose) copy the
        # Glucose row; C5 sugars (Xylose/Arabinose) copy the Xylose row --
        # same isomer-convergence logic used for the fermentation extents.
        # Urea coefficients numerically identical to the old DAP coefficients:
        # both DAP ((NH4)2HPO4) and urea (CO(NH2)2) supply 2 mol N per mol.
        growth_specs = [                     # indices CHANGED 2026-12-14 (acetic-acid byproducts)
            (1,  0.047, 0.018, 'Glucose'),
            (4,  0.039, 0.015, 'Xylose'),
            (7,  0.047, 0.018, 'Galactose'),
            (10, 0.047, 0.018, 'Mannose'),
            (13, 0.039, 0.015, 'Arabinose'),
        ]

        csl = effluent.imol['CSL']
        urea = effluent.imol['Urea']

        csl_demand = 0.0
        urea_demand = 0.0
        rxns = []
        for idx, csl_coef, urea_coef, sugar in growth_specs:
            rxn_i = self.fermentation[idx]
            assert rxn_i.reactant == sugar, (
                f"cbp_reactor.py: self.fermentation[{idx}].reactant is "
                f"'{rxn_i.reactant}', expected '{sugar}'. The fermentation "
                f"ParallelRxn list has been reordered -- update growth_specs "
                f"in _fermentation_with_nutrient_guard to match."
            )
            sugar_mol = effluent.imol[sugar]
            csl_demand += csl_coef * rxn_i.X * sugar_mol
            urea_demand += urea_coef * rxn_i.X * sugar_mol
            rxns.append(rxn_i)

        scale = 1.0
        if csl_demand > 0 and csl < csl_demand:
            scale = min(scale, csl / csl_demand)
        if urea_demand > 0 and urea < urea_demand:
            scale = min(scale, urea / urea_demand)

        if scale < 1.0:
            original_X = [rxn_i.X for rxn_i in rxns]
            for rxn_i, X0 in zip(rxns, original_X):
                rxn_i.X = X0 * scale * 0.999
            try:
                self.fermentation(effluent)
            finally:
                for rxn_i, X0 in zip(rxns, original_X):
                    rxn_i.X = X0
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
        # Cost: Ramirez et al. 2008 [4] Table 3 (p. 95), "Germ separation -> Milling
        # and separation" 4.7 M USD. NOTE: that line covers two Bauer mills (first and
        # second grind) plus four sets of hydrocyclones (pp. 93-94); Ramirez's disc
        # mill is the third grind, costed inside "Fiber separation -> Separation and
        # washing" (not itemized). So 4.7 M likely overstates a single disc mill.
        # CHANGED 2026-12-14 (Kay Glass):
        #   CE_ref 575.4 -> 525.4: Ramirez's costs are "typical of 2007" (p. 95);
        #     525.4 = 2007 CEPCI, the same 2007 value BioSTEAM's NREL/Humbird basis
        #     sets (biorefineries/cellulosic/process_settings.py:13). 575.4 is 2008.
        #   n 0.63 -> 0.6: six-tenths rule, Seider et al. 2016 (textbook); Ramirez
        #     gives no exponent. Same value as Kubis & Lynd 2023 (CAPEX!H28).
        #   BM 1.56 -> 1.0: Ramirez's Table 3 is installed capital, equipment cost x 3
        #     (p. 95), so no further installation factor; Kubis uses 1 (CAPEX!K28).
        CE_ref = 525.4
        cost_ref = 4700000
        S_ref = 105820
        n = 0.6
        BM = 1.0
        # Size basis (CHANGED 2026-12-14, Kay Glass): plant feedstock as received, not
        # the mixed slurry. Ramirez et al. 2008's 4.7 M is sized for a plant taking
        # 2.54 million kg corn/day = 105,820 kg/hr (p. 91), corn as received at 15%
        # moisture (p. 93), so the new size must be on the same basis: feedstock as
        # received. Same basis as Kubis & Lynd 2023 (TEA_Economics_6.22.23.xlsm
        # CAPEX!D28/F28, stream FEED = 104,166 kg/hr wet stover). The slurry basis
        # (416,917 kg/hr, 80% water) put slurry over grain in the ratio.
        feed = self.disc_mill_feedstock
        if feed is None:
            raise RuntimeError(f'{self.ID}.disc_mill_feedstock is not set: the flowsheet '
                               'builder must point it at the plant feedstock stream '
                               '(as received) that sizes the disc-mill capital')
        S = feed.F_mass  # plant feedstock as received [kg/hr]
        disc_mill_purchase = cost_ref * (S / S_ref)**n * (bst.CE / CE_ref)
        self.baseline_purchase_costs['Disc mill'] = disc_mill_purchase
        self.F_BM['Disc mill'] = BM

        # Disc-mill electricity (ADDED 2026-10-20, approved by Kay Glass).
        # Before this, the mill drew no power at all: it is registered as an
        # auxiliary unit (see _init), and BioSTEAM 2.44.3 never runs an
        # auxiliary unit's own _design/_cost (Unit._summary, _unit.py:955-965,
        # runs only the parent's), so the @cost kW on Disc_Mill_Lynd never
        # reached R337. R337's power was agitators + recirculation pumps only.
        #   Specific energy: 0.5 MJ/kg -- Lynd et al. 2017 [1] Table S.2, citing
        #     Hideno et al. 2009 [5] (same constant as parameters.py
        #     DISC_MILL_KW_SPECIFIC and the Disc_Mill_Lynd docstring).
        #   Mass basis: insoluble solids in the slurry fed to the mill. This is
        #     the basis Kubis & Lynd 2023 used: their Scenario II cotreatment
        #     power, 9,789.35 kW (TEA_Mastersheet_6.22.23.xlsx, Elec.!AD22),
        #     equals 0.5 MJ/kg x 70,483.34 kg/hr / 3.6, where 70,483.34 kg/hr
        #     is the CISOLID flow of the slurry (TEA_Economics_6.22.23.xlsm,
        #     Fermentors!D26, an Aspen value). It equals, to the last digit,
        #     the sum of the feed's cellulose + galactan + mannan + xylan +
        #     arabinan + lignin + acetate + protein + ash (Fermentors!C45:C53);
        #     extractives and sucrose are excluded.
        feed = self.ins[0]
        IDs = feed.chemicals.IDs
        insoluble = sum([feed.imass[i] for i in DISC_MILL_INSOLUBLE_IDS if i in IDs])
        disc_mill_kW = DISC_MILL_SPECIFIC_ENERGY_MJ_PER_KG * insoluble * MJ_to_kW
        self.design_results['Disc mill insoluble solids'] = insoluble
        self.design_results['Disc mill power'] = disc_mill_kW
        self.add_power_utility(disc_mill_kW)


class Consolidated_Bioprocessing_Units(Consolidated_Bioprocessing):
    """
    CONSOLIDATED_BIOPROCESSING_UNITS
    Disc mill capital and (since 2026-10-20) power are set directly in
    Consolidated_Bioprocessing._cost(); the Disc_Mill_Lynd auxiliary unit
    registered in _init() contributes nothing itself in BioSTEAM 2.44.3.

    Previous @cost decorator on this class duplicated the disc mill cost —
    removed to prevent double counting.

    Disc mill reference parameters (via auxiliary Disc_Mill_Lynd):
    cost    = $4,700,000 installed; Ramirez et al[4] Table 3, Milling and separation
    CE_ref  = 525.4 (2007; Ramirez p. 95)
    S_ref   = 105,820 kg/hr corn as received (Ramirez p. 91; 15% moisture, p. 93);
              scaled on R337.disc_mill_feedstock (plant feedstock as received)
    n       = 0.6 (six-tenths rule; Seider et al. 2016)
    kW      = 0.5 MJ/kg; Hideno et al[5] via Lynd et al[1]
    BM      = 1.0 (Ramirez Table 3 is already installed capital, p. 95)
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


# ── Agitator power (CHANGED 2026-12-08, Kay Glass) ──────────────────────────
# BioSTEAM's NRELBatchBioreactor charges 22.371 kW (30 hp) per agitator at
# S = 3,785 m3, linear in reactor volume (biosteam/units/nrel_bioreactor.py:62-63).
# R337 now uses Kubis & Lynd 2023's CBP agitation instead: 1,319.04486 kW for
# 21 x 1,000,000-gal fermentors (Aspen work stream WCBP; TEA_Mastersheet_6.22.23.xlsx
# Elec.!X27, Scenario II), i.e. 62.81 kW per agitator at 3,785 m3, keeping BioSTEAM's
# volume scaling. Method behind WCBP is not documented in the paper or workbook:
# confirm with the Lynd group. Only R337's classes get the copy; BioSTEAM's shared
# cost item is untouched.
KUBIS_CBP_AGITATION_KW = 1319.04486          # TEA_Mastersheet_6.22.23.xlsx Elec.!X27
KUBIS_N_FERMENTORS = 21                      # TEA_Economics_6.22.23.xlsm CAPEX!B22
AGITATOR_KW_PER_VESSEL = KUBIS_CBP_AGITATION_KW / KUBIS_N_FERMENTORS   # = 62.81 kW
AGITATOR_KW_BIOSTEAM = 22.371                # BioSTEAM / Humbird default (UA lower bound)

_agitator_item = Consolidated_Bioprocessing.cost_items['Agitators'].copy()
if abs(_agitator_item.kW - AGITATOR_KW_BIOSTEAM) > 1e-9 or _agitator_item.S != 3785:
    raise RuntimeError('BioSTEAM agitator cost item changed (expected kW 22.371 at '
                       f'S 3785); got kW {_agitator_item.kW}, S {_agitator_item.S}')
_agitator_item.kW = AGITATOR_KW_PER_VESSEL

# ── Cleaning in place (CHANGED 2026-12-14, Kay Glass) ───────────────────────
# BioSTEAM's NRELBatchBioreactor carries its own 'Cleaning in place' item
# ($421,000 at 3,785 m3, CE 521.9, n 0.6, BM 1.8; nrel_bioreactor.py:60-61), and
# the plant also has BioSTEAM's CIPpackage facility, costed from the same Humbird
# $421,000 CIP system (biosteam/facilities/_cleaning_in_place.py:17-18). Kubis &
# Lynd 2023 count CIP once, as a plant utility (TEA_Economics_6.22.23.xlsm CAPEX
# row 165, "CIP System"), so R337's own item is removed to avoid counting it twice.
if 'Cleaning in place' not in Consolidated_Bioprocessing.cost_items:
    raise RuntimeError("BioSTEAM NRELBatchBioreactor no longer has a 'Cleaning in place' "
                       "cost item; re-check the CIP double-counting fix")
for _cls in (Consolidated_Bioprocessing, Consolidated_Bioprocessing_Units):
    _items = {k: v for k, v in _cls.cost_items.items() if k != 'Cleaning in place'}
    _items['Agitators'] = _agitator_item
    _cls.cost_items = _items
del _cls, _items
