#!/usr/bin/env python
# coding: utf-8
"""
CBP_Modified_Biorefinery.py
============================
Modified NREL cellulosic ethanol biorefinery with consolidated bioprocessing
(CBP) reactor substituted for dilute-acid pretreatment and SSCF fermentation.

References:
[1]  Lynd, L. R. et al. Cellulosic ethanol: status and innovation.
     Current Opinion in Biotechnology 45, 202–211 (2017).
[2]  Humbird, D. et al. Process Design and Economics for Biochemical Conversion of
     Lignocellulosic Biomass to Ethanol: Dilute-Acid Pretreatment and Enzymatic
     Hydrolysis of Corn Stover. NREL/TP-5100-47764 (2011) doi:10.2172/1013269.
[3]  Cortes-Peña, Y., Kumar, D., Singh, V. & Guest, J. S. BioSTEAM: A Fast and
     Flexible Platform for the Design, Simulation, and Techno-Economic Analysis of
     Biorefineries under Uncertainty. ACS Sustainable Chem. Eng. 8, 3302–3310 (2020).
[6]  U.S. Bureau of Labor Statistics. Producer Price Index by Commodity: Chemicals
     and Allied Products: Basic Inorganic Chemicals. FRED (2026).
[7]  U.S. Bureau of Labor Statistics. Producer Price Index by Industry: Ethyl Alcohol
     Manufacturing. FRED.
[8]  U.S. Bureau of Labor Statistics. Producer Price Index by Commodity: Farm
     Products: Corn. FRED.
[9]  Harnish, M. Electric Power Monthly, Table 5.3 Average Price of Electricity to
     Ultimate Customers. (2026).
[10] US Energy Information Administration. Henry Hub Natural Gas Spot Price.
     Henry Hub Natural Gas Spot Price (Dollars per Million Btu) (2026).
[12] Langholtz, M. 2023 Billion-Ton Report. Oak Ridge National Laboratory (ORNL)
     https://doi.org/10.23720/BT2023/2316165 (2024).
"""

import Cellulosic_Ethanol_BioSTEAM  # Modified from Cortes-Peña et al [3]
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
from cbp_reactor import Consolidated_Bioprocessing_Units
from feedstock_composition import calc_feedstock_kwargs, calc_feedstock_kwargs_kubis_aspen, calc_solids_loading_water, SOLIDS_LOADING, AS_DELIVERED_MOISTURE, TOTAL_FLOW
from gsa import Construct_Model_At_Scales, Run_Morris, Run_simulation
from Cellulosic_Ethanol_BioSTEAM import load_process_settings_kay as load_process_settings

# =============================================================================
# GLOBAL CONFIGURATION
# These settings apply to all BioSTEAM[3] cost calculations in this session
# and must be set before any flowsheet is constructed.
# =============================================================================

# Chemical Engineering Plant Cost Index (CEPCI), 2024 annual average ≈ 800.
# All equipment purchase costs are scaled to 2024 USD using this index.
# Source: Chemical Engineering magazine, CEPCI annual index 2024.
bst.settings.CEPCI = 800

# U.S. average industrial electricity price, 2024 annual average = 8.13 ¢/kWh.
# Source: Harnish[9], Electric Power Monthly, Table 5.3, Industrial sector, 2024 annual avg.
bst.settings.electricity_price = 0.0813  # USD/kWh;[9]

feedstock_name = "corn_stover"  # default feedstock name; overwritten in specific biorefinery scripts
def Build_Flowsheet():
    """
    Construct the CBP corn stover ethanol flowsheet, simulate, and run TEA.

    Builds on the NREL cellulosic ethanol baseline[2] using the BioSTEAM[3]
    simulation framework. Replaces Areas 200 and 300 (pretreatment and
    enzymatic hydrolysis/SSCF) with the CBP reactor R337 per Lynd et al[1]
    Scenario 3 (R&D-driven advances with cotreatment).
    """

    # Instantiate the NREL cellulosic ethanol biorefinery template[3,2].
    # Feedstock composition from Lynd et al.1, Table S.1 (corn stover at 20%
    # moisture, 2,756 dry tons/day = 104,229 kg/hr).
    load_process_settings.load_settings()
    # Feedstock composition: Kubis's own ASPEN-derived corn stover composition
    # (Fermentors sheet, TEA_Economics_6.22.23.xlsm) -- validation checklist
    # Item 9, switched from the generic INL BFL library lookup
    # (calc_feedstock_kwargs('Corn Stover (Single-Pass)'), still available/
    # used elsewhere) since Kubis's own ASPEN simulation input is more
    # authoritative for a Kubis-matched build. Moisture standardized to 20 wt%,
    # matching both this module's existing design basis and the Fermentors
    # sheet's own implied moisture fraction (19.998%).
    _cornstover_kwargs = calc_feedstock_kwargs_kubis_aspen()
    cs = Cellulosic_Ethanol_BioSTEAM.Biorefinery("corn stover ethanol", feedstock_kwargs=stream_kwargs(
        'corn_stover',
        **{k: v for k, v in _cornstover_kwargs.items() if k not in ('total_flow', 'units', 'price')},
        total_flow=TOTAL_FLOW,
        units='kg/hr',
        price=70/907.15,       # $/kg placeholder; overwritten below at [12] value
    ))
    cornstover_stream = cs.flowsheet.stream['corn_stover']
    cs.U101.ins[0] = cornstover_stream
    cs.U101.ins[0].show()
    # Register modified chemical property package with BioSTEAM[3] global settings.
    chemicals = Cellulosic_Ethanol_BioSTEAM.chemicals_new.create_cellulosic_ethanol_chemicals()
    bst.settings.set_thermo(chemicals)

    # cellulosic.load_process_settings() loads NREL[2] utility costs and process
    # defaults but resets bst.CE to 525.4 (NREL 2007 basis[2]). Must reset CEPCI
    # immediately after to restore the 2024 value.
    print("bst.CE after load_process_settings:", bst.CE)  # confirms reset to 525.4
    bst.settings.CEPCI = 800  # restore 2024 CEPCI after load_process_settings() override
    print("bst.CE after reset:", bst.CE)  # confirms 800

    # Placeholder nutrient feed streams for the CBP reactor.
    # Flow rates are large placeholders; actual flows are set by storage unit
    # connections below. Nutrient loadings from Humbird et al[2], Table 14.
    DAP1 = bst.Stream('DAP1', DAP=600000, units='kg/hr')   # [2]
    CSL1 = bst.Stream('CSL1', CSL=800000, units='kg/hr')   # [2]

    # Unit conversion and disc mill reference parameters.
    MJ_to_kW = 0.277777778  # MJ to kW conversion factor
    Scale = 105820           # Reference throughput [kg/hr]; Lynd et al[1], Table S.2 (citing [4])
    Cost = 4700000           # Reference purchase cost [$]; Lynd et al[1], Table S.2 (citing [4])

    # Primary CBP feedstock stream — Billion-Tonne Report composition[12].
    # Composition (mass fractions) from Lynd et al[1], Table S.1.
    # Total flow of 104,000 kg/hr corresponds to ~2,000 dry MT/day.
    # Operating temperature = 55°C = 328.15 K (CBP reactor condition)[1].
    # Water loading: 4× feedstock mass to achieve ~20 wt% total solids[1], Table S.2.
    # Feed stream composition from INL BFL via feedstock_composition.py.
    # Single-pass corn stover. Replaces prior inconsistent hardcoded values
    # (two different compositions were present in this script from different
    # literature sources; now unified through feedstock_composition.py).
    feed = bst.Stream(
        ID='Feedstock_Sample',
        **{k: v for k, v in _cornstover_kwargs.items() if k not in ('price',)},
        )

    # Process water for solids loading dilution.
    # Volume = 4× feedstock mass to achieve ~20 wt% [1], Table S.2.
    # Temperature = 55°C = 328.15 K (CBP operating temperature)[1].
    # Process water calculated to achieve SOLIDS_LOADING (20 wt% insoluble solids)
    # at CBP inlet per Lynd et al. 2017 Table S.2.
    water_for_solids_loading = bst.Stream(
        ID="water_for_solids_loading",
        price=0.00025353160151260924,  # $/kg; process water cost basis[2]
        Water=calc_solids_loading_water(feed, solids_loading=SOLIDS_LOADING),
        T=55 + 273.15,  # K; CBP operating temperature[1], Table S.2
        units='kg/hr')

    # Instantiate the CBP reactor (R337) defined in cbp_reactor.py.
    # Consolidated_Bioprocessing_Units combines disc mill [1,4,5] with the
    # C. thermocellum fermentation and solubilization reactions[1,2,3].
    # Mix feedstock and process water before CBP reactor.
    # Analogous to M301 enzyme hydrolysate mixer in NREL cellulosic model.
    # Mixer upstream of pasteurization: cheaper to heat diluted slurry.
    M_slurry = bst.Mixer(
        'M_slurry',
        ins=[feed, water_for_solids_loading],
        outs='slurry_mixed',
    )
    # Solids loading as a live specification (ADDED 2026-11-17, Kay): the
    # dilution water is recomputed from the current feed on every run, so
    # sampling the feed flow (UA) no longer drifts the solids loading, and
    # M_slurry.solids_loading can itself be sampled. Same formula as
    # calc_solids_loading_water (feedstock_composition.py); baseline unchanged.
    M_slurry.solids_loading = SOLIDS_LOADING
    def _set_solids_loading_water():
        feed_, water = M_slurry.ins
        dry_mass = feed_.F_mass - feed_.imass['Water']
        water_to_add = dry_mass / M_slurry.solids_loading - feed_.F_mass
        if water_to_add < 0:
            raise ValueError(
                f'M_slurry: feed moisture exceeds the target solids loading '
                f'({M_slurry.solids_loading:.1%})')
        water.imass['Water'] = water_to_add
    M_slurry.add_specification(_set_solids_loading_water, run=True)
    M_slurry.simulate()

    # R337 takes mixed slurry as ins[0]; nutrients as ins[1] and ins[2].
    alright = Consolidated_Bioprocessing_Units(
        ID='R337', ins=[M_slurry-0, DAP1.ID, CSL1.ID])
    # Disc-mill capital is sized on the plant feedstock as received (ADDED 2026-12-14).
    alright.disc_mill_feedstock = cornstover_stream

    alright.ins[0] = M_slurry-0
    alright.ins[1] = DAP1
    alright.ins[2] = CSL1
    alright.simulate()
    try:
        if get_ipython() is not None:
            alright.diagram()
    except NameError:
        pass

    F = bst.main_flowsheet
    FE = F

    # Reconnect R337 into the NREL[2] flowsheet topology.
    # M_slurry mixes feedstock (from U101) and process water upstream of R337.
    FE.M_slurry.ins[0] = FE.U101.outs[0]   # feedstock handling -> mixer
    FE.R337.ins[0]     = FE.M_slurry-0      # mixed slurry -> R337 ins[0]
    FE.R337.ins[1]     = FE.CSL_storage.outs[0]
    FE.R337.ins[2]     = FE.DAP_storage.outs[0]
    FE.D401.ins[1]     = FE.R337.outs[0]
    FE.M401.ins[0]     = FE.R337.outs[1]
    FE.M401.ins[1]     = FE.D401.outs[1]

    # Remove NREL Area 200 (dilute-acid pretreatment) units[2].
    for i in [FE.H2SO4_storage, FE.T201, FE.M201, FE.M203, FE.R201, FE.P201,
              FE.T202, FE.F201, FE.P201, FE.T201, FE.F201,
              FE.Ammonia_storage, FE.M204, FE.T203, FE.M205, FE.P202,
              FE.M301, FE.H301, FE.R301]:
        FE.remove_unit_and_associated_streams(i)  #[1,2]

    # Remove the Area 200 waste-vapor condenser H201 and its stale feed
    # (ADDED 2026-10-20, approved by Kay Glass). H201 condenses the
    # pretreatment flash vapor (stream s12 from M204) and sends it to the WWT
    # mixer M601. M204 is removed just above, but
    # remove_unit_and_associated_streams() (biosteam/_flowsheet.py:170-178)
    # only unregisters a unit; a stream that still has a sink keeps its last
    # flow. So s12 stayed at its old NREL value (27,878 kg/hr of water, acetic
    # acid and furfural in the 2026-10-19 run) and H201 kept condensing it into
    # the WWT feed: 17.4 MW of cooling, ~$0.36M installed, and extra biogas,
    # for a pretreatment step a CBP plant does not have. Empty the stale
    # streams, undock H201's outlet from its sink, then remove H201.
    _h201 = getattr(FE, 'H201', None)
    if _h201 is not None:
        if type(_h201).__name__ != 'WasteVaporCondenser':
            raise RuntimeError(
                f"Expected FE.H201 to be the NREL pretreatment WasteVaporCondenser, "
                f"found {type(_h201).__name__}; not removing it.")
        for _s in list(_h201.ins) + list(_h201.outs):
            _s.empty()
        for _s in list(_h201.outs):
            _sink = _s.sink
            if _sink is not None:
                _sink.ins[_sink.ins.index(_s)] = None   # leaves an empty (missing) inlet
        FE.remove_unit_and_associated_streams(_h201)

    # Remove NREL Area 300 (SSCF fermentation) units[2].
    # These are replaced entirely by R337 (CBP reactor)[1].
    FE.remove_unit_and_associated_streams(FE.S301)
    FE.remove_unit_and_associated_streams(FE.R302)
    FE.remove_unit_and_associated_streams(FE.M304)
    FE.remove_unit_and_associated_streams(FE.R303)
    FE.remove_unit_and_associated_streams(FE.T301)
    FE.remove_unit_and_associated_streams(FE.S302)

    # ------------------------------------------------------------------
    # NUTRIENT DOSING FIX (2026-09-01, per Kay's request to match Kubis as
    # closely as possible)
    #
    # BUG FOUND THIS SESSION: the NREL[2] default DAP/CSL dosing specs
    # (adjust_CSL_and_DAP_feed_to_seed_train / _to_fermentation, in
    # Cellulosic_Ethanol_BioSTEAM/systems/fermentation/integrated_bioprocess.py)
    # were attached to R302/R303 as unit specifications -- both just removed
    # above. remove_unit_and_associated_streams() only deletes the unit and
    # any now-dead-end streams; it does NOT touch other units' state, so
    # those specs simply stop running. They were the ONLY thing that ever
    # set DAP_storage.outs[0] / CSL_storage.outs[0] to a real, flow-scaled
    # value (0.33 g DAP/L broth main fermentor, 0.0025 kg CSL/kg broth).
    # DAPStorageTank/CSLStorageTank (units.py) are plain `class X(Unit): pass`
    # -- confirmed empirically this session that BioSTEAM's default Unit
    # behavior for such a class is a straight ins->outs passthrough. Since
    # Cellulosic_Ethanol_BioSTEAM.Biorefinery.__new__ fully simulates the
    # ORIGINAL (pre-retrofit) SSCF topology once before Build_Flowsheet()
    # ever runs, DAP_storage/CSL_storage's ins/outs were left holding
    # whatever flow the R302/R303 specs last computed against the ORIGINAL
    # SSCF fermentor's volumetric flow -- a different reactor than R337, with
    # a different flow rate. With those specs gone, that stale value would
    # otherwise just sit frozen on R337's ins[1]/ins[2] as an arbitrary
    # leftover number: not NREL's own 0.33 g/L intent (wrong flow basis) and
    # not Kubis's value either.
    #
    # FIX: attach a new specification directly to R337, dosing against R337's
    # own broth flow, using Kubis et al. 2023's SI Appendix A.2 Table 2
    # "Revised" fermentation-condition values (the case matching every other
    # Kubis figure already cited elsewhere in this audit -- Total Conversion
    # 98.06%, Ethanol Titer 50.26 g/L, etc.):
    #   CSL loading  : 0.64 wt% of broth mass        (was NREL default 0.25%)
    #   N source     : Urea, not DAP                 (Kubis's own OPEX
    #                  Variable Opex table prices urea, not DAP -- checklist
    #                  Item 29)
    #   Urea loading : NOT a fixed loading any more. Urea is dosed against the
    #                  STOICHIOMETRIC demand of the element-balanced growth
    #                  reactions, via R337.growth_urea_demand(). (CHANGED
    #                  2026-12-18, Kay Glass; was 0.387 g/L, Kubis SI Table 2
    #                  Revised case, which in turn replaced the NREL default DAP
    #                  at 0.33 g/L.)
    #
    #   WHY THE UREA LOADING IS NO LONGER KUBIS'S 0.387 g/L
    #   ---------------------------------------------------
    #   Kubis's Aspen block FERMCSL feeds nitrogen from TWO sources: urea (165.3
    #   kg/h in stream STR68; back-calculating a loading from STR68's own mass flow
    #   and density gives 0.391 g/L, ~1% off SI Table 2's 0.387 g/L, so the two are
    #   consistent but Aspen's dosing-volume basis is not confirmed) and
    #   NITRO-01, a CISOLID pseudo-component of
    #   elemental N (MW 587.5589/41.9483 = 14.007 kg/kmol). Their nitrogen closes
    #   exactly on the pair -- N in ZYMO 0.2 x 68.28823 = 13.658 kmol/h = NITRO-01
    #   consumed 8.158 + 2 x urea consumed 2.750 -- so urea supplies only 40% of
    #   the cell nitrogen and NITRO-01 the other 60%
    #   ("CBP_reactions_and_streams_Aspen_data_Kubis_model.pdf", FERMCSL reaction
    #   list and stream STR68/STR69).
    #
    #   UPDATED 2026-12-18 (Kay Glass): this model now HAS a NITRO-01 equivalent.
    #   Kubis's NITRO-01 is not a feed -- their blocks B2 and B46 generate it by
    #   stripping the 0.29 N out of feedstock and CSL protein, and block B6 re-forms
    #   protein afterwards. Since 0.29 N per protein is also this model's protein
    #   formula, cbp_reactor.py now writes five of the six growth reactions directly on
    #   Protein -> CProtein, which reproduces Kubis's NITRO-01 coefficients exactly, and
    #   keeps one glucose row on urea in Kubis's own 0.0177/0.0313 split. Nitrogen now
    #   closes against Kubis within 0.05% on cells and total N (see cbp_reactor.py).
    #   Carrying Kubis's 0.387 g/L urea loading across would still be a problem: the
    #   stoichiometric urea demand is 168.98 kg/h against the 158.8 kg/h that 0.387 g/L
    #   supplies, so _fermentation_with_nutrient_guard would throttle cell growth by
    #   ~6%. (Before the protein rows were added the demand was 444.79 kg/h and the
    #   throttle was ~3x; the conclusion is unchanged, only its size.)
    #
    #   WHY THE DOSE IS DEMAND-DRIVEN AND NOT A FIXED g/L
    #   -------------------------------------------------
    #   Before the growth reactions were balanced they consumed almost no urea
    #   (14 kg/h of the 159 kg/h that 0.387 g/L supplied), so a fixed loading was
    #   harmless: _fermentation_with_nutrient_guard never bound and acted purely as
    #   a convergence device. Balanced, the demand is 168.98 kg/h, i.e. slightly MORE
    #   than a 0.387 g/L dose supplies. Any fixed loading then becomes a BINDING
    #   physical constraint: a lower urea loading, or a higher growth conversion,
    #   throttles every growth reaction through the guard. Measured on the urea-only
    #   version of these reactions (demand 445 kg/h), that made MESP non-monotonic in
    #   the urea loading (1.3583 at 1.09 g/L, 1.3631 at 0.70, 1.3617 at 0.387, 1.3661
    #   at 0.150) and saturated cell mass above about +0.3% of the growth extent --
    #   both of which would make any uncertainty analysis on those parameters
    #   uninterpretable. The margin is narrower now but the failure mode is the same,
    #   and the demand still moves with the sampled growth extents.
    #
    #   So R337.growth_urea_demand(slurry) returns the kmol/hr the growth reactions
    #   will actually consume at their current extents, and the dose is that times
    #   UREA_EXCESS_FACTOR. At the baseline factor of 1.0 the urea bought equals the
    #   urea consumed; the guard goes back to being a convergence device only; and
    #   the dose tracks the growth conversions automatically, so the UA propagates
    #   urea-quantity uncertainty through the growth extents (which it samples)
    #   rather than through a separate loading parameter (which it no longer does
    #   -- see ua_rules_2026_10_21.add_process_parameters).
    #
    #   Dosing at the stoichiometric requirement is also what Kubis does: their urea
    #   is 99.9% consumed (2.752448 kmol/h in, 0.002531 out). It also removes a
    #   basis mismatch that the fixed loading had -- the dose was per litre of
    #   slurry while the demand is per mole of sugar, so at 12% solids loading 41%
    #   of the urea bought was never consumed and left with the effluent to WWT.
    #
    #   For reference, the demand at the baseline works out to 0.41185 g/L
    #   (168.975 kg urea/h / 410.27892 m3/h of broth at R337.ins[0]) against Kubis's
    #   0.387 g/L -- +6.4%. UPDATED 2026-12-18: this was 1.0841138 g/L (444.789 kg/h)
    #   while all growth nitrogen came from urea; moving five of the six rows onto
    #   protein nitrogen, as Kubis does, brought it back in line with their loading.
    #
    #   NOTE: the urea quantity is DERIVED, not a literature value. It is only as
    #   good as the growth stoichiometry, the 4.897% growth extent, and the protein:urea
    #   split it rests on -- and on there being enough feedstock + CSL protein to cover
    #   the protein rows (there is 5.1x, so that side does not bind).
    #
    # DAP_storage/CSL_storage are chemical-agnostic pass-through units, so
    # repurposing DAP_storage for Urea is just renaming its streams/ID and
    # writing 'Urea' into them instead of 'DAP' -- verified empirically
    # (isolated sandbox test) that BioSTEAM's stream/unit ID renaming
    # updates the flowsheet registry correctly (FE.stream.Urea resolves).
    # ------------------------------------------------------------------
    KUBIS_CSL_LOADING_WT_FRAC = 0.0064        # SI Table 2, Revised case
    UREA_EXCESS_FACTOR = 1.0                  # dose / stoichiometric demand (CHANGED 2026-12-18;
                                              # 1.0 = dose exactly what the growth reactions consume)
    # Exposed as R337 attributes so the UA can sample them (ADDED 2026-11-17, Kay);
    # _dose_R337_nutrients reads the attributes, so the baseline is unchanged.
    FE.R337.csl_loading_wt_frac = KUBIS_CSL_LOADING_WT_FRAC
    FE.R337.urea_excess_factor = UREA_EXCESS_FACTOR

    # ADDED 2026-12-22 (Kay Glass): also rename `line`. The ID rename below is what the
    # flowsheet resolves on, but BioSTEAM's display name comes from `line`, which the
    # class (biorefineries.cellulosic.units.DAPStorageTank) sets to 'DAPStorage tank'.
    # ua_rules passes that string as the UA `element`, so the six cost-item parameters
    # for this tank were still labelled DAPStorage tank in ua_parameters_*.csv and in
    # every sensitivity table, three weeks after the tank started storing urea.
    # `line` is a plain class attribute in biosteam 2.44.3, so this rebinds it on this
    # instance only; nothing in the live tree matches on the old string.
    FE.DAP_storage.line = 'Urea storage tank'
    FE.DAP_storage.outs[0].ID = 'Urea'
    FE.DAP_storage.ins[0].ID = 'Urea_purchased'
    FE.DAP_storage.ID = 'Urea_storage'

    def _dose_R337_nutrients():
        broth = FE.R337.ins[0]              # mixed slurry, pre-nutrient-addition basis
        csl_stream = FE.R337.ins[1]         # == FE.CSL_storage.outs[0]
        urea_stream = FE.R337.ins[2]        # == FE.Urea_storage.outs[0] (was DAP_storage)
        csl_stream.empty()
        csl_stream.imass['CSL'] = FE.R337.csl_loading_wt_frac * broth.F_mass
        urea_stream.empty()
        # Stoichiometric dose: exactly what the balanced growth reactions consume,
        # times UREA_EXCESS_FACTOR (see the note above). kmol/hr.
        urea_stream.imol['Urea'] = (FE.R337.urea_excess_factor
                                    * FE.R337.growth_urea_demand(broth))
        # Close the mass balance for TEA purchase-quantity tracking -- same
        # pattern the removed R303 spec used (storage "purchases" exactly
        # what it dispenses).
        FE.CSL_storage.ins[0].copy_like(FE.CSL_storage.outs[0])
        FE.Urea_storage.ins[0].copy_like(FE.Urea_storage.outs[0])

    FE.R337.add_specification(_dose_R337_nutrients, run=True)
    # ------------------------------------------------------------------
    # END NUTRIENT DOSING FIX
    # ------------------------------------------------------------------

    # Natural gas price for the boiler/turbogenerator (Area 800).
    # EIA Henry Hub 2024 annual average = $2.197/MMBtu[10].
    # Conversion: 1 MMBtu = 1055 MJ; natural gas HHV ≈ 52.9 MJ/kg
    # → $2.197/MMBtu ÷ (1055/52.9) = $0.110/kg.
    FE.BT.natural_gas_price = 0.110        # USD/kg; EIA Henry Hub 2024 annual average[10]

    # Placeholder cornstover price — overwritten below at Billion-Ton Report value.
    FE.stream["corn_stover"].price = 0.087  #[1] placeholder; overwritten below

    df = pd.DataFrame(columns=["Scale (MM Gallons of Etoh/year)",
                                "Payback Period (years)",
                                "Internal rate of return"])

    # ==========================================================================
    # INFLATION ADJUSTMENTS
    # All stream prices in the NREL[2] template are in 2007 USD (Humbird basis[2]).
    # The following adjustments bring all prices to 2024 USD.
    # ==========================================================================

    # General PPI inflation multiplier for all streams: WPU0613 2024/2007.
    # WPU0613: BLS PPI for Basic Inorganic Chemicals[6].
    # 2024 annual avg = 345.7345; 2007 annual avg = 185.9917.
    for i in FE.stream:
        i.price *= 345.7345/185.9916667  # WPU0613 2024 avg / 2007 avg; ref.6

    # Ethanol price: commodity-specific inflation via PCU325193325193.
    # BLS PPI for Ethyl Alcohol Manufacturing (NAICS 325193)[7].
    # Base price $0.67/gal (2007$)[2]; 2024 avg = 191.877; 2007 avg = 148.575.
    # Source: FRED, series PCU3251933251937.
    FE.stream["ethanol"].price = 0.67 * 191.877/148.575  #[2,7]

    # Natural gas: EIA Henry Hub 2024 annual average[10].
    # $2.197/MMBtu × (1 MMBtu/1055 MJ) × (52.9 MJ/kg) = $0.110/kg.
    # Overrides the Lynd et al.[1] inflated value set above.
    FE.BT.natural_gas_price = 0.110  # USD/kg; [10] (see note: verify active value)

    # Electricity: U.S. industrial average 2024, 8.13 ¢/kWh[9].
    # Source: Harnish[9], EIA Electric Power Monthly, Table 5.3, 2024 annual avg.
    bst.settings.electricity_price = 0.0813  # USD/kWh;[9]

    # Cornstover price: $70/dry ton (2022$) from the 2023 Billion-Ton Report[12],
    # mature-market medium scenario for cellulosic agricultural residues.
    # Inflated to 2024$ using WPU0613 (BLS Basic Inorganic Chemicals PPI)[6]:
    #   Numerator   345.735 = WPU0613 2024 annual avg (ref.6)
    #   Denominator 366.724 = WPU0613 2022 annual avg (ref.6; matches BTR12 cost year)
    FE.stream["corn_stover"].price = 70/907.15 * 345.735/366.724  # [6,12]

    baseline = FE.stream.corn_stover.F_mass
    df = pd.DataFrame(columns=["Scale (MM Gallons of Etoh/year)",
                                "Payback Period (years)",
                                "Internal rate of return"])
    # Drop process-water demands of removed units (ADDED 2026-10-20, approved
    # by Kay Glass). The ProcessWaterCenter caches its list of process-water
    # streams the first time it runs (bst.ProcessWaterCenter.update_process_water)
    # -- here, when the template NREL plant is simulated before this function
    # edits it. Streams feeding the Area 200/300 units removed above keep their
    # old flows (remove_unit_and_associated_streams only unregisters units), so
    # the PWC kept buying water for them: 338,048 kg/hr in the 2026-10-19 run
    # (warm_process_water_1/2, ammonia_process_water, pretreatment_steam,
    # saccharification_water; sum of the stale streams listed by that run's
    # splice-accounting PWC_CACHE warning). Keep only streams whose consumer is
    # still in the flowsheet. This runs once, here; later splices are covered
    # by the splice-accounting PWC_CACHE check, which flags any stale stream.
    # NOT changed here: BioSTEAM 2.44.3 also counts the facilities'
    # makeup-water streams as process water (splice_accounting_check.py notes
    # this as fixed upstream in BioSTEAM 2.52; not verified here).
    _pwc = getattr(FE, 'PWC', None)
    if _pwc is None:
        raise RuntimeError("Build_Flowsheet: no PWC (ProcessWaterCenter) found in the flowsheet")
    if _pwc.process_water_streams is not None:
        _registered = FE.unit.data
        _kept, _dropped = [], []
        for _s in _pwc.process_water_streams:
            _sink = _s.sink
            if _sink is not None and _registered.get(_sink.ID) is _sink:
                _kept.append(_s)
            else:
                _dropped.append(_s)
        _pwc.process_water_streams = _kept
        if _dropped:
            print("  [PWC] dropped process-water demands of removed units (kg/hr): "
                  + ", ".join(f"{_s.ID} {_s.F_mass:,.0f}" for _s in _dropped))

    flowsheet_sys = FE.create_system('flowsheet_sys')
    flowsheet_sys.simulate()
    print("\n\nEthanol F_mass:", FE.stream.ethanol.F_mass, "kg/hr")
    print("Annual ethanol MM gal:", FE.stream.ethanol.F_mass/789*264.172*8410/1e6)
    print("R337 design results:", FE.R337.design_results)
    print("R337 baseline_purchase_costs:", FE.R337.baseline_purchase_costs)
    print("Glucan in feed:", feed.imass['Glucan'], "kg/hr")
    print("Xylan in feed:", feed.imass['Xylan'], "kg/hr")
    print("Dry feed mass:", feed.F_mass - feed.imass['Water'], "kg/hr")
    # ==========================================================================
    # TEA — MINIMUM ETHANOL SELLING PRICE
    # TEA uses BioSTEAM[3] cellulosic ethanol TEA template with NREL[2] financial
    # assumptions: 30-yr plant life, 40% equity, 8% debt, MACRS 7-yr depreciation,
    # 21% income tax. MESP solved via NPV=0 iteration at 10% discount rate.
    # ==========================================================================
    teA = create_cellulosic_ethanol_tea(flowsheet_sys)  # [2,3]
    # Pass 1: solve for MESP (ethanol price at NPV=0, 10% IRR)[2,3].
    Etoh_price = teA.solve_price(flowsheet_sys.products[2])

    # Annual ethanol production [MM Gal/yr].
    # Conversion: F_mass [kg/hr] / 789 [kg/m³] × 264.172 [gal/m³]
    #             × 8,410 [hr/yr] / 1e6 = MM Gal/yr.
    # Operating hours 8,410 hr/yr from [1], Table S.1.
    total_gallons = FE.stream["ethanol"].F_mass/789*264.172*8410/1e6  # [1], Table S.1

    # Fixed Operating Cost (FOC) decomposition per NREL[2] methodology.
    burden = teA.labor_burden * teA.labor_cost
    labor = teA.labor_cost
    maintainence = teA.maintenance * teA.ISBL_installed_equipment_cost
    property_insurance = teA.property_insurance * teA.FCI
    other = teA.FOC - (burden + labor + maintainence + property_insurance)
    FOC_dict = {"index": 0, "labor [MM$]/yr": labor,
                "labor burden [MM$]/yr": burden,
                "maintainence [MM$]/yr": maintainence,
                "property insurance and taxes [MM$]/yr": property_insurance,
                "Gallons of Etoh [MM Gal]/yr": total_gallons}

    # Pass 2: re-simulate at MESP and verify convergence[2,3].
    flowsheet_sys.products[2].price = Etoh_price
    flowsheet_sys.simulate()
    teA = create_cellulosic_ethanol_tea(flowsheet_sys)
    Etoh_price = teA.solve_price(flowsheet_sys.products[2])
    print("\n\n\nEthanol price:", Etoh_price)

    # Export Variable Operating Cost (VOC) and Fixed Operating Cost (FOC) tables.
    from biorefineries.tea import voc_table, foc_table
    df45 = voc_table([flowsheet_sys], ["ethanol"], unit="kg")
    foc = cellulosic_ethanol_tea.foc_table(teA)
    df45 = pd.concat([df45, foc], ignore_index=False)
    for j in range(0, len(df45["flowsheet_sys\n[MM$ / yr]"])):
        df45["flowsheet_sys\n[MM$ / yr]"].iloc[j] = float(
            df45["flowsheet_sys\n[MM$ / yr]"].iloc[j])
    a = list(df45["flowsheet_sys [MM$/yr]"].iloc[:-5]/total_gallons*100)
    a.extend(list(df45["flowsheet_sys\n[MM$ / yr]"].iloc[-5:]/total_gallons*100))
    df45["cents per gallon"] = a
    df45.to_excel("VOC_cs_3.xlsx")

    # Depreciation per MACRS 7-yr schedule.
    d = []
    D = 0
    teA._fill_depreciation_array(d, 2024, 30, teA.TDC)
    for i in range(0, len(d)):
        d[i] = d[i]/(30*total_gallons*1e6)*100
        D += d[i]
    df46 = pd.concat([df45, pd.DataFrame({"cents per gallon": [D]},
                     index=["Depreciation"])], ignore_index=False, axis=1)
    df46.to_excel("COST_BREAKDOWN_CS_updated.xlsx")

    # Save full BioSTEAM TEA report (flowsheet, itemized costs, cash flow,
    # stream table, utilities, design requirements, reactions)3.
    # Skipped during debugging: graphviz `dot` binary is not on PATH, which
    # causes save_report to fail at the flowsheet.png cleanup step.
    # teA.save_report('Cornstover_report_flation_newest.xlsx')

    print(teA.TCI, teA.sales-teA.AOC, teA.TCI/(teA.sales-teA.AOC))

    # Internal Rate of Return (IRR): discount rate at which NPV=0 over 30 yr[2,3].
    x = teA.solve_IRR()

    # Scale performance table (future work — pandas .append deprecated).
    df.to_excel("Scale_performance_CBP_final.xlsx")
    return (df, teA, flowsheet_sys, FE, baseline)


def Visualization(model, name):
    """
    Generate KDE uncertainty plots and Spearman sensitivity analysis[3].

    Produces CDF and PDF plots for IRR, MESP, and payback period from the
    2,000-sample Monte Carlo evaluation table. Computes Spearman rank
    correlations between all input parameters and output metrics[3].
    filter='omit nan' required in BioSTEAM 2.44 to prevent NaN propagation
    from the <1% of simulation samples that fail to converge.
    """
    import matplotlib.pyplot as plt
    import matplotlib.colors as colors
    import seaborn as sns
    import matplotlib.ticker as tk
    df2 = model.table
    df2.describe().to_excel(
        "Output/CBP_Only/Description_of_CBP_CEPCI_elec_Feedstock_cost_other_AVG_Test_BTR_11"
        + str(name) + ".xlsx")
    df2.to_excel(
        "Output/CBP_Only/Validation_Uncertainty_CBP_CEPCI_electricity_Feedstock_cost_other_AVG_Test_BTR"
        + str(name) + ".xlsx")

    # Conditional Value at Risk (CVaR): mean of worst-case 5% outcomes.
    cvar = df2.sort_values(by=("-", "Minimum ethanol fuel selling price [USD/Gal]"))
    MESP_Cvar_val = cvar["-", "Minimum ethanol fuel selling price [USD/Gal]"].iloc[1900:-1].mean()
    cvar = df2.sort_values(by=("-", "Payback period [yr]"))
    PBP_Cvar_val = cvar["-", "Payback period [yr]"].iloc[1900:-1].mean()
    PBP_5_best = cvar["-", "Payback period [yr]"].iloc[0:100].mean()

    # KDE (kernel density estimate) probability plots[3].
    ax = sns.kdeplot(data=df2, x=("-", "Internal rate of return [%]"),
                     fill=True, cumulative=True)
    ax.xaxis.set_major_formatter(tk.PercentFormatter(1, 0.5))
    ax.yaxis.set_major_formatter(tk.PercentFormatter(1, 0.5))
    ax.set_xlabel("Internal rate of return (%)")
    ax.set_ylabel("Probability ≤ IRR")
    plt.savefig(
        "Output/CBP_Only/kde_plot_internal_rate_of_return_elec_CEPCI_feedstock_price_CBP_1_AVG"
        + str(name) + ".png")
    plt.show()
    ax = sns.kdeplot(data=df2, x=("-", "Internal rate of return [%]"),
                     fill=True, cumulative=False)
    ax.xaxis.set_major_formatter(tk.PercentFormatter(1, 0.5))
    ax.set_xlabel("Internal rate of return (%)")
    ax.set_ylabel("Probability density")
    plt.savefig(
        "Output/CBP_Only/kde_plot_internal_rate_of_return_elec_Cepci_feedstock_price_CBP_1_pdf_AVG"
        + str(name) + ".png")
    plt.show()
    ax = sns.kdeplot(data=df2, x=("-", "Minimum ethanol fuel selling price [USD/Gal]"),
                     fill=True)
    ax.set_xlabel("Minimum ethanol fuel selling price (USD/Gal)")
    ax.set_ylabel("Probability density")
    plt.savefig(
        "Output/CBP_Only/kde_plot_MESP_CBP_elec_CEPCI_feedstock_price_other_pdf_1_AVG"
        + str(name) + ".png")
    plt.show()
    ax = sns.kdeplot(data=df2, x=("-", "Minimum ethanol fuel selling price [USD/Gal]"),
                     fill=True, cumulative=True)
    ax.yaxis.set_major_formatter(tk.PercentFormatter(1, 0.5))
    ax.set_xlabel("Minimum ethanol fuel selling price (USD/Gal)")
    ax.set_ylabel("Probability ≤ MESP")
    plt.savefig(
        "Output/CBP_Only/kde_plot_MESP_CBP_elec_CEPCI_feedstock_price_CDF_other_1_AVG"
        + str(name) + ".png")
    plt.show()
    ax = sns.kdeplot(data=df2, x=("-", "Payback period [yr]"),
                     fill=True, cumulative=True)
    ax.set_xlabel("Payback period (yr)")
    ax.set_ylabel("Probability ≤ PBP")
    ax.yaxis.set_major_formatter(tk.PercentFormatter(1, 0.5))
    plt.savefig(
        "Output/CBP_Only/kde_plot_elec_CEPCI_PBP_feedstock_price_CDF_CBP_1_AVG"
        + str(name) + ".png")
    plt.show()
    ax = sns.kdeplot(data=df2, x=("-", "Payback period [yr]"), fill=True)
    ax.set_xlabel("Payback period (yr)")
    ax.set_ylabel("Probability density of payback period")
    plt.savefig(
        "Output/CBP_Only/kde_plot_elec_CEPCI_PBP_feedstock_price_PDF_CBP_1_AVG"
        + str(name) + ".png")
    plt.show()

    # Spearman rank correlation coefficients between all input parameters and
    # output metrics across 2,000 Monte Carlo samples.
    # filter='omit nan': drops rows where any output is NaN before computing
    # correlation, required in BioSTEAM v2.44 to avoid NaN propagation from
    # the default 'propagate' behaviour.
    df_rho, df_p = model.spearman_r(filter="omit nan")  # ref.3
    print("Model table shape:", model.table.shape)
    print("Non-null values:", model.table.notna().sum().sum())
    print(df_rho["-", "Payback period [yr]"])
    df_rho.to_excel(
        "GSA_ELEC_CEPCI_CBP_feedstock_price_Payback_Period_1_AVG_Test_RHO_BTR_name.xlsx")
    bst.plots.plot_spearman_1d(
        df_rho['-', 'Internal rate of return [%]'],
        index=[q.describe() for q in model.parameters],
        name='Internal rate of return [yr]')
    plt.savefig("Spearman_Corrolation_Parameters_Elec_feedstock_CBP_AVG_name.png")


if __name__ == "__main__":
    df, teA, flowsheet_sys, FE, baseline = Build_Flowsheet()
    models = Construct_Model_At_Scales([10], flowsheet_sys, FE, teA, baseline,feedstock_name)
    simulations = []
    for i in models:
        simulations.append(Run_simulation(i, 2000, "L", "average"))
    countvar = 0
    for j in simulations:
        Visualization(j[0], str(countvar))
        countvar += 1
