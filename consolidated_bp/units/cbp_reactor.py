# Modified from: https://github.com/BioSTEAMDevelopmentGroup/Bioindustrial-Park
# Original code Copyright (c) 2023 Cortes-Peña, Yoel; Sarang S. Bhagwat; Li, Yalin
# Modifications Copyright (c) 2026 Glass, Kay & Wadgama, Hafi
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

from consolidated_bp.chemicals import create_cellulosic_ethanol_chemicals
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
from consolidated_bp.config import load_parameters
from math import ceil


chemicals = create_cellulosic_ethanol_chemicals()
bst.settings.set_thermo(chemicals)


Urea1 = bst.Stream('Urea1', Urea=600000, units='kg/hr')
CSL1 = bst.Stream('CSL1', CSL=800000, units='kg/hr')

_process_defaults = load_parameters('process.yaml')
_disc_mill_capital = load_parameters('economic.yaml')['cbp_disc_mill_capital']['value']
MJ_to_kW = 0.277777778  # MJ to kW conversion


DISC_MILL_SPECIFIC_ENERGY_MJ_PER_KG = _process_defaults['cbp_milling_specific_energy']['value']
Scale = _disc_mill_capital['reference_feedstock_flow_kg_hr']
Cost = _disc_mill_capital['installed_cost']


"""
DISC MILL UNIT PROCESS
    Mechanical size reduction of corn stover prior to CBP fermentation,
    replacing thermochemical pretreatment [1].
    The reactor applies the capital and electricity correlations directly
    when this mill is registered as an auxiliary.
"""
@cost('Flow rate', units='kg/hr', cost=Cost, CE=_disc_mill_capital['reference_cepci'],
      n=_disc_mill_capital['scaling_exponent'], S=Scale,
      kW=DISC_MILL_SPECIFIC_ENERGY_MJ_PER_KG * MJ_to_kW * Scale,
      BM=_disc_mill_capital['bare_module_factor'], lifetime=30)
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


@cost('Flow rate', 'CBP feed pump', units='m3/hr', cost=47200, CE=522,
      n=0.8, S=77.22216, kW=30, BM=2.3)
class Consolidated_Bioprocessing(bst.BatchBioreactor):
    """
CONSOLIDATED BIOPROCESSING REACTOR
Subclass of BioSTEAM BatchBioreactor3. Implements C. thermocellum CBP:
simultaneous lignocellulose solubilization and ethanol fermentation in a
single vessel, eliminating separate pretreatment and enzymatic hydrolysis1.

Design parameters:
    days      Batch residence time [days]; Lynd et al[1], Table S.2
    tau_0     Cleaning and unloading time [hr], excluding loading;
              configured in process.yaml
    Vol       Maximum individual vessel volume [m³] (~1,000,000 gal);
              Humbird et al[2], Appendix A, Area 300 equipment list.
              N=None: this class sizes the vessel count and actual volume
              for continuous loading with zero idle time.
    Temp      Operating temperature [K] (55°C); Kubis & Lynd 2023
    V_wf      Working volume fraction; BioSTEAM default3 / Humbird et al[2]"""
    V_wf = 0.80
    _N_ins = 3   # ins[0]: mixed slurry; ins[1]: Urea; ins[2]: CSL
    _ins_size_is_fixed = False
    days = _process_defaults['cbp_reaction_time']['value']
    tau_0 = _process_defaults['cbp_reactor_turnaround_time']['value']
    Vol = _process_defaults['cbp_reactor_max_vol']['value']
    Temp = _process_defaults['cbp_reactor_temperature']['value']
    _units = {
            'Flow rate': 'm3/hr',
            'Reactor volume': 'm3',
            'Working volume': 'm3',
            'Batch time': 'hr',
            'Reaction time': 'hr',
            'Turnaround time': 'hr',
            'Loading time': 'hr',
            'Batch duty': 'kJ/hr',
            'Reactor duty': 'kJ/hr',
            'Disc mill power': 'kW',
    }

    def _init(self, tau=days*24, N=None, V=Vol, T=Temp, P=101325,
              Nmin=2, Nmax=100, loss=None):
        super()._init(tau, N, V, T, P, Nmin, Nmax)
        self.P = P
        self.V_max = V
        chemicals = self.chemicals


        # A dummy empty recycle stream satisfies Disc_Mill_Lynd._N_ins=2.
        _disc_mill_recycle = bst.Stream()   # empty; Disc_Mill_Lynd ins[1:] unused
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
        #   were included in the earlier pretreatment-based reaction set.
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
        # Sucrose is intentionally absent here because Kubis sends it directly
        # to FERMCSL, where 88.2%, 4.9%, and 4.9% form ethanol, acetic acid,
        # and cells, respectively.
        



        process = load_parameters("process.yaml")

        X_carbohydrate = process["carbohydrate_solubilization"]["value"]
        X_acetate = process["acetate_solubilization"]["value"]
        self.solubilization = ParallelRxn([
            Rxn('Glucan + H2O -> Glucose',             'Glucan',   X_carbohydrate,   chemicals),  # [0]  ref[1], Table S.2; Kubis 0.880
            Rxn('Galactan + H2O -> Galactose',         'Galactan', X_carbohydrate,   chemicals),  # [3]  Kubis 0.880
            Rxn('Mannan + H2O -> Mannose',             'Mannan',   X_carbohydrate,   chemicals),  # [6]  Kubis 0.880
            Rxn('Xylan + H2O -> Xylose',               'Xylan',    X_carbohydrate,   chemicals),  # [10] ref[1], Table S.2; Kubis 0.880
            Rxn('Arabinan + H2O -> Arabinose',         'Arabinan', X_carbohydrate,   chemicals),  # [13] ref[1], Table S.2; Kubis 0.880
            Rxn('Acetate -> AceticAcid',               'Acetate',  X_acetate,   chemicals),  # [16] Kubis 0.880 (was 1.0)
        ])
        

        # ── Fermentation reactions ────────────────────────────────────────────
        # Kubis Aspen Scenario II FERMCSL reactions. Each sugar has parallel
        # conversions to ethanol, acetic acid, and cells. The ethanol
        # conversion is configurable in process.yaml; its baseline is 0.882.
        # Glucose growth is split between protein-derived organic nitrogen
        # (0.0177) and urea (0.0313).
        _ethanol_X = process['cbp_fermentation_conversion']['value']
        _acetic_X = process['cbp_acetic_acid_conversion']['value']
        self.fermentation = ParallelRxn([
            Rxn('Glucose -> 2 Ethanol + 2 CO2', 'Glucose', _ethanol_X, chemicals),
            Rxn('Glucose -> 3 AceticAcid', 'Glucose', _acetic_X, chemicals),
            Rxn('0.2 Glucose + 0.2 OrganicNitrogen -> C_thermocellum + 0.2 CO2 + 0.3 H2O',
                'Glucose', 0.0177, chemicals),
            Rxn('0.175 Glucose + 0.1 Urea -> C_thermocellum + 0.15 CO2 + 0.35 H2O',
                'Glucose', 0.0313, chemicals),

            Rxn('3 Xylose -> 5 Ethanol + 5 CO2', 'Xylose', _ethanol_X, chemicals),
            Rxn('Xylose -> 2.5 AceticAcid', 'Xylose', _acetic_X, chemicals),
            Rxn('0.24 Xylose + 0.2 OrganicNitrogen -> C_thermocellum + 0.2 CO2 + 0.3 H2O',
                'Xylose', 0.049, chemicals),

            Rxn('Galactose -> 2 Ethanol + 2 CO2', 'Galactose', _ethanol_X, chemicals),
            Rxn('Galactose -> 3 AceticAcid', 'Galactose', _acetic_X, chemicals),
            Rxn('0.2 Galactose + 0.2 OrganicNitrogen -> C_thermocellum + 0.2 CO2 + 0.3 H2O',
                'Galactose', 0.049, chemicals),

            Rxn('Mannose -> 2 Ethanol + 2 CO2', 'Mannose', _ethanol_X, chemicals),
            Rxn('Mannose -> 3 AceticAcid', 'Mannose', _acetic_X, chemicals),
            Rxn('0.2 Mannose + 0.2 OrganicNitrogen -> C_thermocellum + 0.2 CO2 + 0.3 H2O',
                'Mannose', 0.049, chemicals),

            Rxn('3 Arabinose -> 5 Ethanol + 5 CO2', 'Arabinose', _ethanol_X, chemicals),
            Rxn('Arabinose -> 2.5 AceticAcid', 'Arabinose', _acetic_X, chemicals),
            Rxn('0.24 Arabinose + 0.2 OrganicNitrogen -> C_thermocellum + 0.2 CO2 + 0.3 H2O',
                'Arabinose', 0.049, chemicals),

            Rxn('Sucrose + H2O -> 4 Ethanol + 4 CO2', 'Sucrose', _ethanol_X, chemicals),
            Rxn('Sucrose + H2O -> 6 AceticAcid', 'Sucrose', _acetic_X, chemicals),
            Rxn('0.1 Sucrose + 0.2 OrganicNitrogen -> C_thermocellum + 0.2 CO2 + 0.2 H2O',
                'Sucrose', 0.049, chemicals),
        ])

        # CSL decomposition to constituent pseudo-components.
        # CSL modeled as 50% water, 25% protein, 25% lactic acid by weight.
        # Basis: Humbird et al[2], Appendix D / Cortes-Peña et al[3] implementation.
        if 'CSL' in self.chemicals:
            self.CSL_to_constituents = Rxn(
                'CSL -> 0.5 H2O + 0.25 LacticAcid + 0.25 Protein',
                'CSL', process['cbp_residual_csl_decomposition']['value'],
                chemicals, basis='wt',
            )                                                                         # [2,3]
            self.CSL_to_constituents.basis = 'mol'
        else:
            self.CSL_to_constituents = None

        # Kubis B2/B46 and B6 pseudo-component transformations. These expose
        # protein nitrogen for growth and rebuild unused nitrogen as protein.
        self.protein_to_nutrients = Rxn(
            'Protein -> ProteinSkeleton + 0.29 OrganicNitrogen',
            'Protein', 1.0, chemicals,
        )
        self.nutrients_to_protein = Rxn(
            'ProteinSkeleton + 0.29 OrganicNitrogen -> Protein',
            'OrganicNitrogen', 1.0, chemicals,
        )

    def _get_design_info(self):
        # Suppress the inherited "Cleaning and unloading time" and "Working
        # volume fraction" rows. The schedule is reported explicitly through
        # _design(), where loading and cleaning/unloading are separate.
        return ()



    def _run(self):
        self.disc_mill._run()
        feeds = self.ins
        vent, effluent = self.outs
        vent.P = effluent.P = self.P
        vent.T = effluent.T = self.T
        vent.phase = 'g'
        effluent.mix_from(feeds, energy_balance=False)
        # Decompose CSL and expose both feedstock- and CSL-protein nitrogen
        # before solubilization/fermentation, as in Kubis B2 and B46.
        if self.CSL_to_constituents:
            self.CSL_to_constituents(effluent)
        self.protein_to_nutrients(effluent)
        self.solubilization(effluent)
        self.loss(effluent)
        self._fermentation_with_nutrient_guard(effluent)
        effluent.empty_negative_flows()
        self.nutrients_to_protein(effluent)
        vent.empty()
        vent.receive_vent(effluent, energy_balance=False)

    def _fermentation_with_nutrient_guard(self, effluent):
        # Biomass growth reactions consume either protein-derived organic
        # nitrogen or urea. Scale only the reactions sharing a limiting
        # nutrient; ethanol and acetic-acid conversions remain unchanged.
        # During convergence iterations the nutrient streams may be
        # transiently under-populated, making consumption > available. Scale
        # affected growth reactions down proportionally when a nutrient limits,
        # then restore original X so converged results are unaffected.
        # Entries are (reaction index, nutrient, nutrient/reactant molar ratio,
        # sugar reactant).
        growth_specs = [
            (2,  'OrganicNitrogen', 1.0,       'Glucose'),
            (3,  'Urea',            0.1/0.175, 'Glucose'),
            (6,  'OrganicNitrogen', 0.2/0.24,  'Xylose'),
            (9,  'OrganicNitrogen', 1.0,       'Galactose'),
            (12, 'OrganicNitrogen', 1.0,       'Mannose'),
            (15, 'OrganicNitrogen', 0.2/0.24,  'Arabinose'),
            (18, 'OrganicNitrogen', 2.0,       'Sucrose'),
        ]

        demands = {'OrganicNitrogen': 0.0, 'Urea': 0.0}
        rxns_by_nutrient = {'OrganicNitrogen': [], 'Urea': []}
        for idx, nutrient, coefficient, sugar in growth_specs:
            rxn_i = self.fermentation[idx]
            assert rxn_i.reactant == sugar, (
                f"{self.ID}: self.fermentation[{idx}].reactant is "
                f"'{rxn_i.reactant}', expected '{sugar}'. The fermentation "
                f"ParallelRxn list has been reordered -- update growth_specs "
                f"in _fermentation_with_nutrient_guard to match."
            )
            sugar_mol = effluent.imol[sugar]
            demands[nutrient] += coefficient * rxn_i.X * sugar_mol
            rxns_by_nutrient[nutrient].append(rxn_i)

        adjusted = []
        for nutrient, demand in demands.items():
            available = effluent.imol[nutrient]
            scale = min(1.0, available / demand) if demand > 0 else 1.0
            if scale < 1.0:
                for rxn_i in rxns_by_nutrient[nutrient]:
                    adjusted.append((rxn_i, rxn_i.X))
                    rxn_i.X *= scale * 0.999
        try:
            self.fermentation(effluent)
        finally:
            for rxn_i, original_X in adjusted:
                rxn_i.X = original_X

    def _design(self):
        # Feed continuously fills one reactor at a time. With no idle time,
        # N * tau_load = tau_load + tau_reaction + tau_turnaround.
        # Select the minimum vessel count allowed by the volume limit, then
        # size each vessel to satisfy this schedule exactly.
        Design = self.design_results
        # Size the reactor bank from material entering the vessels. Using the
        # liquid effluent volume here would include reaction, density, and vent
        # effects and therefore would not represent the required loading rate.
        flow_rate = sum(feed.F_vol for feed in self.ins)
        maximum_volume = self.V_max
        tau_reaction = self.tau
        tau_turnaround = self.tau_0
        if flow_rate <= 0:
            raise ValueError(
                f"{self.ID}: CBP feed volumetric flow rate must be positive"
            )
        if maximum_volume is None or maximum_volume <= 0:
            raise ValueError(f"{self.ID}: CBP maximum reactor volume must be positive")
        if not 0 < self.V_wf <= 1:
            raise ValueError(f"{self.ID}: working volume fraction must be in (0, 1]")
        if tau_reaction < 0 or tau_turnaround < 0 or tau_reaction + tau_turnaround <= 0:
            raise ValueError(
                f"{self.ID}: reaction and cleaning/unloading times must be "
                "nonnegative with a positive sum"
            )

        maximum_working_volume = maximum_volume * self.V_wf
        minimum_N = ceil(1 + flow_rate * (tau_reaction + tau_turnaround)
                         / maximum_working_volume)
        N = self._N if self._N is not None else max(self.Nmin, minimum_N)
        if N < minimum_N:
            raise ValueError(
                f"{self.ID}: {N} reactors cannot support continuous loading "
                f"within the {maximum_volume:g}-m3 vessel limit; at least "
                f"{minimum_N} are required"
            )
        if N > self.Nmax:
            raise ValueError(
                f"{self.ID}: the specified batch schedule requires {N} "
                f"reactors, exceeding Nmax={self.Nmax}"
            )

        working_volume = flow_rate * (tau_reaction + tau_turnaround) / (N - 1)
        reactor_volume = working_volume / self.V_wf
        tau_load = working_volume / flow_rate
        batch_time = tau_load + tau_reaction + tau_turnaround

        Design['Flow rate'] = flow_rate
        Design['Reactor volume'] = reactor_volume
        Design['Working volume'] = working_volume
        Design['Batch time'] = batch_time
        Design['Reaction time'] = tau_reaction
        Design['Turnaround time'] = tau_turnaround
        Design['Loading time'] = tau_load
        Design['Number of reactors'] = N
        duty = self.Hnet
        Design['Reactor duty'] = duty
        self.add_heat_utility(duty, self.T)

    def _cost(self):
        super()._cost()
        # Disc mill cost computed directly; BioSTEAM auxiliary costing mechanism
        # does not reliably fire _load_costs() on auxiliary units in this version.
        # Formula: purchase_cost = cost_ref * (S / S_ref)^n * (CE / CE_ref)
        CE_ref = _disc_mill_capital['reference_cepci']
        n = _disc_mill_capital['scaling_exponent']
        feed = self.ins[0]
        # Recover the as-received basis from dry biomass in the slurry. Only
        # ins[0] is used here: the urea and CSL nutrient feeds are ins[1] and
        # ins[2], respectively, and therefore are not included. Upstream
        # slurry preparation adds only water to the biomass feed.
        moisture = load_parameters('feedstock/cornstover.yaml')['as_delivered_moisture']['value']
        dry_biomass_mass = feed.F_mass - feed.imass['Water']
        as_received_flow = dry_biomass_mass / (1 - moisture)
        disc_mill_purchase = Cost * (as_received_flow / Scale)**n * (bst.CE / CE_ref)
        self.baseline_purchase_costs['Disc mill'] = disc_mill_purchase
        self.F_BM['Disc mill'] = _disc_mill_capital['bare_module_factor']

        # Disc-mill electricity (ADDED 2026-10-20, approved by Kay Glass).
        # Before this, the mill drew no power at all: it is registered as an
        # auxiliary unit (see _init), and BioSTEAM 2.44.3 never runs an
        # auxiliary unit's own _design/_cost (Unit._summary, _unit.py:955-965,
        # runs only the parent's), so the @cost kW on Disc_Mill_Lynd never
        # reached R337. R337's power was agitators + recirculation pumps only.
        #   Specific energy: configured by cbp_milling_specific_energy in
        #     process.yaml; its source is Lynd et al. 2017 [1] Table S.2,
        #     citing Hideno et al. 2009 [5].
        #   Mass basis: total dry biomass in the slurry fed to the mill. The
        #     slurry dilution contributes only water, so this is the total feed
        #     mass less water. Unlike the previous insoluble-solids basis, this
        #     includes soluble dry biomass components such as extractives and
        #     sucrose.
        disc_mill_kW = (DISC_MILL_SPECIFIC_ENERGY_MJ_PER_KG
                        * dry_biomass_mass * MJ_to_kW)
        self.design_results.pop('Disc mill dry biomass', None)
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

    Disc mill capital parameters are stored in economic.yaml.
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


# Copy the inherited cost items so these changes apply only to the CBP reactor
# classes. The plant already includes a separate CIPpackage facility, so remove
# BioSTEAM's reactor-level "Cleaning in place" item to avoid counting CIP
# capital twice. Replace the inherited bank of per-reactor recirculation pumps
# with the single full-flow CBP feed pump defined above. Keep the agitator
# reference size and volume scaling.
_agitator = Consolidated_Bioprocessing.cost_items['Agitators'].copy()
_agitator.kW = (
    _process_defaults['cbp_agitation_power']['value']
    / _process_defaults['cbp_agitation_reference_vessels']['value']
)
for _reactor_class in (Consolidated_Bioprocessing, Consolidated_Bioprocessing_Units):
    _cost_items = dict(_reactor_class.cost_items, Agitators=_agitator)
    _cost_items.pop('Cleaning in place', None)
    _cost_items.pop('Recirculation pumps', None)
    _reactor_class.cost_items = _cost_items
del _reactor_class, _cost_items
