"""
gsa_saf.py
==========
Global Sensitivity Analysis (GSA) and Monte Carlo uncertainty analysis
for the integrated CBP + ETJ biorefinery TEA model, with SAF as the
primary product metric (MSSP — Minimum SAF Selling Price) instead of
ethanol (MESP).

Workflow attribution
--------------------
The Model/Metric/parameter pattern used here is adapted from the BioSTEAM
biorefineries package:
  Cortes-Peña, Y., Kumar, D., Singh, V. & Guest, J. S. BioSTEAM: A Fast
  and Flexible Platform for the Design, Simulation, and Techno-Economic
  Analysis of Biorefineries under Uncertainty. ACS Sustainable Chem. Eng.
  8, 3302–3310 (2020). doi:10.1021/acssuschemeng.9b07040
  GitHub: https://github.com/BioSTEAMDevelopmentGroup/Bioindustrial-Park

Key changes from gsa.py
------------------------
- Primary metric: MSSP [USD/gal SAF] replacing MESP [USD/gal ethanol]
- Secondary metric: SAF production [MM gal/yr] replacing ethanol production
- Added ethanol split fraction as a new coupled uncertain parameter
- SAF selling price replaces ethanol selling price as isolated parameter
- Morris screening targets MSSP instead of MESP
- Output files renamed to CBP_ETJ_SAF prefix

References
----------
[1]  Lynd, L. R. et al. Cellulosic ethanol: status and innovation.
     Current Opinion in Biotechnology 45, 202–211 (2017).
[2]  Humbird, D. et al. Process Design and Economics for Biochemical
     Conversion of Lignocellulosic Biomass to Ethanol. NREL/TP-5100-47764
     (2011). doi:10.2172/1013269.
[3]  Cortes-Peña, Y., Kumar, D., Singh, V. & Guest, J. S. BioSTEAM: A
     Fast and Flexible Platform for the Design, Simulation, and TEA of
     Biorefineries under Uncertainty. ACS Sustainable Chem. Eng. 8,
     3302–3310 (2020). doi:10.1021/acssuschemeng.9b07040
[4]  ASTM International. ASTM D7566: Standard Specification for Aviation
     Turbine Fuel Containing Synthesized Hydrocarbons, Annex A5 (ATJ-SPK).
     ASTM International, West Conshohocken, PA (current edition).
[6]  U.S. Bureau of Labor Statistics. WPU0613: PPI Basic Inorganic
     Chemicals. FRED (2026).
[8]  U.S. Bureau of Labor Statistics. PPI Farm Products: Corn. FRED (2026).
[9]  Harnish, M. Electric Power Monthly, Table 5.3 Average Price of
     Electricity to Ultimate Customers. EIA (2026).
[10] U.S. Energy Information Administration. Henry Hub Natural Gas Spot
     Price (Dollars per Million Btu) (2026).
[12] Langholtz, M. 2023 Billion-Ton Report. ORNL (2024).
     doi:10.23720/BT2023/2316165
"""

# ---------------------------------------------------------------------------
# Path bootstrap
# ---------------------------------------------------------------------------
# ATJ/ contains atj_saf/ as a subfolder. Adding ATJ/ to sys.path makes
# atj_saf.atj_bst importable. See cbp_etj_biorefinery.py for full layout.
# ---------------------------------------------------------------------------
import sys
from pathlib import Path
from collections import defaultdict

from parameters import (
    SAF_DENSITY_KGGAL, OPERATING_HOURS,
    SPLIT_LB, SPLIT_UB,
    ETHANOL_DENSITY_KGGAL, ETHANOL_DENSITY_KGM3, GAL_PER_M3,
    ETHANOL_PRICE_BASELINE_GAL, ETHANOL_PRICE_LB_GAL, ETHANOL_PRICE_UB_GAL,
    H2_IN_PRICE_LB, H2_IN_PRICE_UB,
    RN_PRICE_LB, RN_PRICE_UB,
    RD_PRICE_LB, RD_PRICE_UB,
    EQUIP_COST_DEFAULT_FACTOR, EQUIP_COST_WIDEN_FACTOR,
    UNCERTAINTY_LB_MULT, UNCERTAINTY_UB_MULT,
    MORRIS_NUM_LEVELS, MORRIS_SPLIT_CLAMP_LO, MORRIS_SPLIT_CLAMP_HI,
    LHS_N_SAMPLES,POPLAR_PRICE_BTR_DRY_TON, POPLAR_BTR_TONS_PER_KG, WPU0812_2024, WPU0812_2022,
)


def _find_ancestor_with_file(start: Path, sentinel: str) -> Path:
    current = start.resolve()
    for _ in range(10):
        if (current / sentinel).exists():
            return current
        if current.parent == current:
            break
        current = current.parent
    raise FileNotFoundError(
        f"Could not find a directory containing '{sentinel}' "
        f"while walking up from {start}."
    )


_HERE            = Path(__file__).resolve().parent
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT        = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ') / 'ATJ'

for _p in [str(_CBP_BIOREFINERY), str(_ATJ_ROOT)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Excel output directory: CBP_Biorefinery/Output/CBP_ETJ/
_OUTPUT_DIR = _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ'

from biorefineries.tea import create_cellulosic_ethanol_tea
from chaospy import distributions as shape
import biosteam as bst
import pandas as pd

# ---------------------------------------------------------------------------
# Reaction-conversion normalization
# ---------------------------------------------------------------------------
# Morris perturbs every fermentation/solubilization reaction's conversion
# independently within ±10%. When several reactions in a ParallelReaction
# consume the same reactant (e.g. multiple Xylan-consuming solubilization
# reactions), each individual X may be < 1.0 but their sum can exceed 1.0,
# which thermosteam rejects with InfeasibleRegion("conversion … over 100%").
#
# `_normalize_conversions` groups reactions by `reactant` and, for each
# group whose total conversion exceeds `cap`, rescales every reaction in
# the group proportionally so the sum equals `cap`. This preserves the
# relative weighting Morris sampled while staying inside the physically
# feasible simplex.
#
# X is the fraction of reactant consumed (not reaction extent), so the cap
# applies to sum(r.X) regardless of stoichiometric coefficient on the
# reactant (e.g. "3 Xylose → 5 Ethanol" and "Xylose → ..." both use X as
# fraction-of-Xylose-consumed and are normalized the same way).
def _normalize_conversions(parallel_rxn, cap=0.999):
    by_reactant = defaultdict(list)
    for r in parallel_rxn:
        by_reactant[r.reactant].append(r)
    for reactant, rxns in by_reactant.items():
        total = sum(r.X for r in rxns)
        if total > cap:
            scale = cap / total
            for r in rxns:
                r.X *= scale

def _widen_equipment_costs(model, factor=EQUIP_COST_DEFAULT_FACTOR):
    """
    Replace ±10% triangular distributions on equipment base cost parameters
    with ±factor distributions, consistent with AACE Class 4 uncertainty
    (~±25% TCI) documented in Humbird et al. 2011 (NREL/TP-5100-47764).

    Only affects parameters whose name contains 'base cost' (case-insensitive).
    Leaves exponents, electricity rates, conversion efficiencies, and stream
    prices unchanged.
    """
    from chaospy import distributions as _shape
    n_widened = 0
    for p in model.parameters:
        if 'base cost' not in str(p.name).lower():
            continue
        try:
            mid = (p.distribution.lower + p.distribution.upper) / 2
        except Exception:
            continue
        p.distribution = _shape.Triangle(mid * (1 - factor), mid, mid * (1 + factor))
        n_widened += 1
    print(f"  _widen_equipment_costs: widened {n_widened} base cost parameters to ±{factor*100:.0f}%")


# ---------------------------------------------------------------------------
# SAF physical constants — imported from parameters.py
# SAF_DENSITY_KGGAL : kg/gal; ASTM D7566 Annex A5 ATJ-SPK midpoint [4]
# OPERATING_HOURS   : hr/yr; Lynd et al. [1] Table S.1
# ---------------------------------------------------------------------------

# Column keys used in the model table — must match Metric name strings exactly.
# Update these if your Metric label strings differ.
MSSP_COL = 'Minimum SAF selling price'
IRR_COL  = 'Internal rate of return'
PBP_COL  = 'Payback period'


def Construct_Model_At_Scales_SAF(ranges, flowsheet, F, tea, baseline,
                                   feedstock_name, pellet_streams=None):
    """
    Build BioSTEAM Model objects at specified plant scales for SAF uncertainty
    analysis.

    A factor of ten corresponds to the baseline scale from Humbird et al.[2].

    For each scale factor, sets cornstover throughput, re-simulates the
    flowsheet, and registers uncertain parameters with ±10% symmetric
    triangular distributions.

    Parameter groups
    ----------------
    1. Default equipment cost parameters (model.load_default_parameters [3])
    2. SAF selling price             — isolated; revenue only, no re-simulation
    3. Ethanol split fraction        — coupled; affects ETJ feed and SAF yield
    4. Fermentation reaction X's     — coupled; affects all mass balances [1]
    5. Solubilization reaction X's   — coupled [1,2]
    6. Feedstock price               — isolated [8,12]
    7. Feedstock throughput          — coupled [12]
    8. Pellet price (optional)       — isolated; only registered when
                                       pellet_streams is provided [Lynd 2017]

    Parameters
    ----------
    ranges : list of int
        Scale factors as tenths of baseline (e.g. [10] = 1× baseline).
    flowsheet : bst.System
        Integrated system object.
    F : bst.Flowsheet
        Active BioSTEAM flowsheet.
    tea : TEA
        TEA object for the integrated system.
    baseline : float
        Baseline feedstock F_mass [kg/hr].
    feedstock_name : str
        Stream ID of the feedstock stream (e.g. 'cornstover').
    pellet_streams : dict or None
        Stream dict returned by create_pellet_train() / apply_pellet_scenario().
        If provided, pellet price is registered as an isolated uncertain
        parameter with a Triangle distribution:
            low  = $0.050/kg  (sweep floor)
            mode = $0.180/kg  (Lynd 2017 basis, 2014$)
            high = $0.331/kg  (WPU0812 inflation-adjusted 2024$)
        If None (default), no pellet price parameter is registered.

    Returns
    -------
    list of bst.Model
    """
    from biosteam.evaluation import Model, Metric
    import numpy as np

    models = []

    for i in ranges:
        # ------------------------------------------------------------------
        # Scale throughput and re-simulate using the already-built integrated
        # system. DO NOT call F.create_system() — that recreates a CBP-only
        # system without the ETJ path, splitter, or custom utility agents.
        # ------------------------------------------------------------------
        # Set feedstock flow — cornstover is a single-phase liquid stream
        # so F_mass assignment is safe. If it is a MixedStream for any reason,
        # set via the liquid phase directly.
        _feedstock = F.stream[feedstock_name]
        try:
            _feedstock.F_mass = baseline * i / 10
        except Exception:
            _feedstock.imass['l', :] *= (baseline * i / 10) / max(_feedstock.F_mass, 1e-9)

        flowsheet.simulate(update_configuration=False)
        teA = tea   # use the TEA already constructed on the integrated system

        # ------------------------------------------------------------------
        # Locate the SAF product stream
        # ------------------------------------------------------------------
        SAF_stream = F.stream.SAF

        # ------------------------------------------------------------------
        # Metrics
        # ------------------------------------------------------------------

        # Internal rate of return [%]
        IRR = lambda: teA.solve_IRR()

        # Utility cost [MM$/yr]
        utility_cost = lambda: teA.utility_cost / 1e6

        # Simple payback period [yr] = TCI / (sales − AOC)
        payback_period = lambda: teA.TCI / (teA.sales - teA.AOC)

        # Discounted payback period [yr]
        PBP = lambda: teA.PBP

        # MSSP [USD/gal SAF]
        # Solves NPV=0 for the SAF stream price.
        # Conversion: solve_price returns USD/kg; × SAF_density_kggal → USD/gal.
        MSSP = lambda: teA.solve_price(F.stream.SAF) * SAF_DENSITY_KGGAL

        # Annual SAF production [MM gal/yr]
        SAF_production = lambda: (
            F.stream.SAF.F_mass / SAF_DENSITY_KGGAL * OPERATING_HOURS / 1e6
        )

        # Co-product: annual ethanol production from product splitter [MM gal/yr].
        # Conversion uses pure ethanol density (ETHANOL_DENSITY_KGM3 kg/m³,
        # GAL_PER_M3 gal/m³).
        # The ethanol_product stream may contain trace denaturant; this
        # conversion is therefore approximate (~1% error at typical denaturant
        # loadings of 2 vol%).
        ethanol_coproduct = lambda: (
            F.stream.ethanol_product.F_mass / ETHANOL_DENSITY_KGM3 * GAL_PER_M3 * OPERATING_HOURS / 1e6
        )

        # IMPORTANT: MSSP must be evaluated BEFORE IRR.
        # solve_price() sets SAF_stream.price = MSSP_kg as a side effect.
        # solve_IRR() then returns ~10% (the discount rate used to solve MSSP),
        # which is the IRR at the break-even SAF price for that sample.
        # If IRR ran first (before solve_price), the stream price would be
        # whatever the isolated SAF-price parameter last set it to, giving
        # misleading and often deeply negative IRR values.
        metrics = (
            Metric('Minimum SAF selling price',  MSSP,             'USD/Gal'),
            Metric('Internal rate of return',    IRR,              '%'),
            Metric('Utility cost',               utility_cost,     '10^6 USD/yr'),
            Metric('Payback period',             payback_period,   'yr'),
            Metric('PBP_BST',                    PBP,              'yr'),
            Metric('SAF production',             SAF_production,   'MM Gal/yr'),
            Metric('Ethanol co-product',         ethanol_coproduct,'MM Gal/yr'),
        )

        # ------------------------------------------------------------------
        # Model and default equipment cost parameters
        # operating_days=False holds plant hours fixed at 8,410 hr/yr [1]
        # Use flowsheet (=integrated_sys) — already simulated above.
        # ------------------------------------------------------------------
        lignocellulose = F.stream[feedstock_name]
        model = Model(flowsheet, metrics)
        model.load_default_parameters(lignocellulose, operating_days=False)
        _widen_equipment_costs(model, factor=EQUIP_COST_WIDEN_FACTOR)

        # ------------------------------------------------------------------
        # Purge stream price parameters auto-registered by load_default_parameters.
        #
        # load_default_parameters → add_all_stream_price_params registers
        # ±10% triangular price parameters for EVERY feed and product stream
        # in the integrated system, including SAF, RN, RD, ethanol_product,
        # and the feedstock. The manual blocks below re-register these streams
        # with wider or policy-informed distributions (e.g. ethanol spans
        # $1.50–$5.28/gal to capture RIN volatility). Keeping both causes
        # duplicate columns in model.table and double-counts those parameters
        # in the GSA.
        #
        # We also purge the auto-registered feedstock flow rate parameter
        # since set_crushing_capacity below registers it with an identical
        # ±10% triangular distribution — a true duplicate.
        # ------------------------------------------------------------------
        print("Parameters before purge:")
        import pandas as pd
        rows = []
        for p in model._parameters:
            rows.append({
                'element_type': type(p.element).__name__,
                'element_id':   getattr(p.element, 'ID', str(p.element)),
                'param_name':   p.name,
                'kind':         getattr(p, 'kind', 'unknown'),
                'units':        getattr(p, 'units', ''),
                'distribution': str(getattr(p, 'distribution', '')),
            })
        pd.DataFrame(rows).to_csv('parameters_before_purge.csv', index=False)
        _purge_ids = {
            'SAF', 'RN', 'RD', 'ethanol_product', feedstock_name, 'Hydrogen_In',"corn_stover"
        }
        model._parameters = [
            p for p in model._parameters
            if not (
                hasattr(p.element, 'ID') and p.element.ID in _purge_ids
            )
        ]
        rows = []
        for p in model._parameters:
            rows.append({
                'element_type': type(p.element).__name__,
                'element_id':   getattr(p.element, 'ID', str(p.element)),
                'param_name':   p.name,
                'kind':         getattr(p, 'kind', 'unknown'),
                'units':        getattr(p, 'units', ''),
                'distribution': str(getattr(p, 'distribution', '')),
            })
        pd.DataFrame(rows).to_csv('parameters_after_purge.csv', index=False)
        # ------------------------------------------------------------------
        # feedstock selling price — isolated parameter
        # Uniform distribution per Hafi Parameters.xlsx:
        # kind='isolated': price change affects revenue only, not simulation.
        # ------------------------------------------------------------------
        SAF_baseline_price = teA.solve_price(F.stream.SAF)   # USD/kg
        lb_saf = SAF_baseline_price * UNCERTAINTY_LB_MULT
        ub_saf = SAF_baseline_price * UNCERTAINTY_UB_MULT

        @model.parameter(
            element=F.stream.SAF,
            kind='isolated',
            units='USD/kg',
            distribution=shape.Triangle(lb_saf, SAF_baseline_price, ub_saf),
        )
        def set_SAF_price(saf_price):
            F.stream.SAF.price = saf_price




        # ------------------------------------------------------------------
        # SAF selling price — isolated parameter
        # ±10% triangular distribution around baseline MSSP.
        # kind='isolated': price change affects revenue only, not simulation.
        # ------------------------------------------------------------------   # USD/kg
        # Feedstock price bounds: BTR range $50–$100/dry short ton.
        # Derive bounds as ±fraction of the stream's baseline price (already
        # set in 2024$ by each biorefinery script) so this works correctly
        # for cornstover, poplar, and switchgrass without hardcoding PPI
        # indices here. $50/$100 per short ton spans ×0.714 to ×1.429 of
        # the $70/ton BTR baseline, so we use those multipliers directly.
        # This is feedstock-agnostic and inflation-correct for all three.
        _feedstock_baseline_price = lignocellulose.price  # 2024$ $/kg
        lb_FEEDSTOCK = _feedstock_baseline_price * (50 / 70)  # lower: $50/ton equiv.
        ub_FEEDSTOCK = _feedstock_baseline_price * (100 / 70)  # upper: $100/ton equiv.

        @model.parameter(
            element=lignocellulose,
            kind='isolated',
            units='USD/kg',
            distribution=shape.Uniform(lb_FEEDSTOCK, ub_FEEDSTOCK),
        )
        def set_FEEDSTOCK_price(lignocellulose_price):
            lignocellulose.price = lignocellulose_price

        # ------------------------------------------------------------------
        # Renewable naphtha selling price — isolated parameter
        # Uniform distribution per Hafi Parameters.xlsx:
        #   Low: $0.505/kg (BASF 2019 avg), High: $0.770/kg (BASF 2022 avg)
        # kind='isolated': price change affects revenue only, not simulation.
        # ------------------------------------------------------------------
        RN_stream = F.stream.RN
        RN_baseline_price = RN_stream.price   # USD/kg; set in build_integrated_biorefinery

        @model.parameter(
            element=RN_stream,
            kind='isolated',
            units='USD/kg',
            distribution=shape.Uniform(RN_PRICE_LB, RN_PRICE_UB),
        )
        def set_RN_price(rn_price):
            RN_stream.price = rn_price

        # ------------------------------------------------------------------
        # Renewable diesel selling price — isolated parameter
        # Uniform distribution per Hafi Parameters.xlsx:
        #   Low: $0.63/kg, High: $1.48/kg (Alternative Fuel Price report)
        # kind='isolated': price change affects revenue only, not simulation.
        # ------------------------------------------------------------------
        RD_stream = F.stream.RD
        RD_baseline_price = RD_stream.price   # USD/kg; set in build_integrated_biorefinery

        @model.parameter(
            element=RD_stream,
            kind='isolated',
            units='USD/kg',
            distribution=shape.Uniform(RD_PRICE_LB, RD_PRICE_UB),
        )
        def set_RD_price(rd_price):
            RD_stream.price = rd_price

        # ------------------------------------------------------------------
        # Hydrogen input price — isolated parameter
        # Uniform distribution per Hafi Parameters.xlsx:
        #   Low: $2.74/kg (ATR min cost), High: $11.53/kg (gasification+CCS)
        # Script baseline $9.553/kg (ATR + compression + transport, 2024$)
        # falls within the Hafi range. kind='isolated': H2 price affects
        # feed cost only; mass/energy balances don't change.
        # ------------------------------------------------------------------
        H2_stream = F.stream.Hydrogen_In

        @model.parameter(
            element=H2_stream,
            kind='isolated',
            units='USD/kg',
            distribution=shape.Uniform(H2_IN_PRICE_LB, H2_IN_PRICE_UB),
        )
        def set_H2_price(h2_price):
            H2_stream.price = h2_price

        # ------------------------------------------------------------------
        # Pellet price — isolated parameter (only when pellet_streams given)
        # Triangle distribution:
        #   low  = $0.050/kg  (sweep floor, near-zero market)
        #   mode = $0.180/kg  (Lynd 2017 basis, 2014$)
        #   high = $0.331/kg  (WPU0812 inflation-adjusted, 2024$)
        # kind='isolated': price change affects pellet revenue only;
        # mass/energy balances and pellet production rate are unchanged.
        # ------------------------------------------------------------------
        if pellet_streams is not None:
            try:
                _pellet_bagged = pellet_streams['pellet_bagged']
                _plt_price_lb   = 0.050   # $/kg — sweep floor
                _plt_price_mode = 0.180   # $/kg — Lynd 2017 basis (2014$)
                _plt_price_ub   = 0.331   # $/kg — WPU0812 2024-adjusted

                @model.parameter(
                    element=_pellet_bagged,
                    kind='isolated',
                    units='USD/kg',
                    distribution=shape.Triangle(_plt_price_lb,
                                                _plt_price_mode,
                                                _plt_price_ub),
                )
                def set_pellet_price(pellet_price):
                    _pellet_bagged.price = pellet_price

            except Exception as _e:
                print(f"  [GSA] WARNING: pellet price parameter not registered: {_e}")

        # ------------------------------------------------------------------
        # Ethanol split fraction — coupled parameter
        # Controls what fraction of recovered ethanol goes to ETJ vs product.
        # Registered on the Splitter_ETJ unit.
        #
        # Bounds widened to [SPLIT_LB, SPLIT_UB] (from ±10% around baseline) to
        # capture the full plausible design space and allow GSA to rank
        # split fraction against other parameters (e.g. disc mill exponent)
        # across the true range of process design choices.
        # Mode at baseline_split (0.50 default); bounds are hard process limits
        # — below SPLIT_LB ETJ feed is negligible; above SPLIT_UB ethanol revenue
        # collapses. Morris clamp at [MORRIS_SPLIT_CLAMP_LO, MORRIS_SPLIT_CLAMP_HI]
        # in Run_Morris_SAF is consistent with these bounds.
        # ------------------------------------------------------------------
        splitter = F.unit.Splitter_ETJ
        _etoh_idx = splitter.chemicals.index('Ethanol')
        baseline_split = float(splitter.split[_etoh_idx])
        lb_split = SPLIT_LB
        ub_split = SPLIT_UB

        # Only register the split fraction as a GSA parameter when the
        # baseline is strictly inside the distribution bounds. When
        # ethanol_split=1.0 (all-ethanol-to-SAF run) or ethanol_split=0.0,
        # the split is a fixed design choice, not an uncertain parameter.
        if lb_split < baseline_split < ub_split:
            @model.parameter(
                element=splitter,
                kind='coupled',
                units='fraction',
                distribution=shape.Triangle(lb_split, baseline_split, ub_split),
            )
            def set_ethanol_split(split_fraction, _s=splitter):
                _s.split[:] = split_fraction

        # ------------------------------------------------------------------
        # Ethanol co-product price — isolated parameter
        #
        # Baseline: Humbird MESP adjusted to 2024$ ≈ $2.777/gal.
        # This is the standard NREL cellulosic ethanol reference and is
        # internally consistent with the CBP model's Humbird-derived
        # assumptions. The solved model price (tea.solve_price) is NOT
        # used here because it returns the minimum break-even price (NPV=0
        # floor), which underestimates realistic market selling prices.
        #
        # Lower bound ($1.50/gal): D3 RIN support collapses entirely and
        # cellulosic ethanol must compete directly with corn ethanol.
        # Upper bound ($5.277/gal): Humbird baseline + full 2025 average
        # D3 RIN value (~$2.50/gal) — maximum subsidised scenario.
        #
        # kind='isolated': ethanol price affects co-product revenue only,
        # not mass/energy balances, so re-simulation is not needed.
        # ------------------------------------------------------------------
        eth_stream = F.stream.ethanol_product

        eth_price_baseline = float(ETHANOL_PRICE_BASELINE_GAL / ETHANOL_DENSITY_KGGAL)  # USD/kg (~$0.9297/kg)
        lb_eth = float(ETHANOL_PRICE_LB_GAL  / ETHANOL_DENSITY_KGGAL)                   # USD/kg (~$0.502/kg)
        ub_eth = float(ETHANOL_PRICE_UB_GAL  / ETHANOL_DENSITY_KGGAL)                   # USD/kg (~$1.766/kg)

        @model.parameter(
            element=eth_stream,
            kind='isolated',
            units='USD/kg',
            distribution=shape.Triangle(lb_eth, eth_price_baseline, ub_eth),
        )
        def set_ethanol_price(eth_price):
            eth_stream.price = eth_price

        # ------------------------------------------------------------------
        # Fermentation reaction conversions — coupled parameters
        # All R337 fermentation reactions registered with ±10% triangular
        # distributions. Closure fix: _rxn=zz captures reaction by value.
        # ------------------------------------------------------------------
        for k in F.unit.R337.fermentation:
            zz = k
            lb = k.X * UNCERTAINTY_LB_MULT
            ub = min(1.0, k.X * UNCERTAINTY_UB_MULT)

            @model.parameter(
                element=k.to_df()["Stoichiometry (by mol)"][0],
                kind='coupled',
                distribution=shape.Triangle(lb, k.X, ub),
            )
            def set_fermentation_conversion(conversion, _rxn=zz):
                _rxn.X = conversion

        # ------------------------------------------------------------------
        # Solubilization reaction conversions — coupled parameters
        # All R337 solubilization reactions; ±10% triangular. [1,2]
        # ------------------------------------------------------------------
        for k in F.unit.R337.solubilization:
            zz = k
            lb = k.X * UNCERTAINTY_LB_MULT
            ub = min(1.0, k.X * UNCERTAINTY_UB_MULT)

            @model.parameter(
                element=k.to_df()["Stoichiometry (by mol)"][0],
                kind='coupled',
                distribution=shape.Triangle(lb, k.X, ub),
            )
            def set_solubilization_conversion(conversion, _rxn=zz):
                _rxn.X = conversion

        # ------------------------------------------------------------------
        # Pre-_run() normalization spec on R337
        # Registered after all reaction parameters so it fires after every
        # Morris setter has run but before _run() applies the reactions.
        # Idempotent: removes any prior copy before re-registering so that
        # multiple Construct_Model_At_Scales_SAF calls don't stack specs.
        # ------------------------------------------------------------------
        R337 = F.unit.R337
        R337.specifications = [
            s for s in R337.specifications
            if getattr(s, '__name__', '') != '_renormalize_R337_conversions'
        ]
        R337.run_after_specifications = False  # specs fire BEFORE _run()

        @R337.add_specification(run=False)
        def _renormalize_R337_conversions(_R337=R337):
            _normalize_conversions(_R337.solubilization)
            _normalize_conversions(_R337.fermentation)

        # ------------------------------------------------------------------
        # ETJ parameters — R201/R202/R203
        #
        # These are absent from load_default_parameters because AdiabaticReactor
        # and IsothermalReactor use a custom _cost() method and
        # baseline_purchase_costs rather than the cost_items dict that
        # load_default_parameters scans. They must be added manually.
        #
        # Three groups:
        #   A. R201 dehydration conversion — coupled; gates entire ETJ yield
        #   B. R202 oligomerization conversions — coupled; governs carbon
        #      distribution between RN/SAF/RD product fractions
        #   C. Catalyst prices (R201/R202/R203) — isolated; OpEx drivers
        #      (catalyst_price × catalyst_weight per _cost() in atj_bst_units.py)
        #
        # R202 normalization: the 4 oligomerization reactions share 'Ethylene'
        # as reactant and their X values must sum ≤ olig_data['conv']. Morris
        # perturbs each independently, so we apply _normalize_conversions on
        # R202.reaction (a ParallelReaction) before each _run(), same pattern
        # as R337.
        # ------------------------------------------------------------------
        R201 = F.unit.R201
        R202 = F.unit.R202
        R203 = F.unit.R203

        # A. R201 dehydration conversion (single bst.Reaction, X ~ 0.995)
        # Varies R201.reaction.X directly; AdiabaticReactor._run() calls
        # self.reaction.adiabatic_reaction(eff), so the change propagates.
        _r201_rxn = R201.reaction
        _r201_X0  = float(_r201_rxn.X)
        lb_dehyd  = _r201_X0 * UNCERTAINTY_LB_MULT
        ub_dehyd  = min(0.999, _r201_X0 * UNCERTAINTY_UB_MULT)

        @model.parameter(
            element='Dehydration (R201)',
            kind='coupled',
            distribution=shape.Triangle(lb_dehyd, _r201_X0, ub_dehyd),
        )
        def set_dehydration_conversion(X, _rxn=_r201_rxn):
            _rxn.X = X

        # B. R202 oligomerization reactions (ParallelReaction, 4 reactions)
        # Each individual X is olig_conv × selectivity_i. We perturb each
        # independently with ±10%, then normalise so sum(X_i) ≤ olig_conv.
        # The normalisation spec fires before R202._run() on each sample.
        for _olig_rxn in R202.reaction:
            _zz = _olig_rxn
            _lb = _olig_rxn.X * UNCERTAINTY_LB_MULT
            _ub = min(0.999, _olig_rxn.X * UNCERTAINTY_UB_MULT)
            # Use the stoichiometry string as the parameter label
            _label = str(_olig_rxn).split('->')[1].strip().split(',')[0].strip()

            @model.parameter(
                element=f'Oligomerization {_label} (R202)',
                kind='coupled',
                distribution=shape.Triangle(_lb, _olig_rxn.X, _ub),
            )
            def set_olig_conversion(X, _r=_zz):
                _r.X = X

        # Normalization spec on R202 — prevents sum(X_i) > olig_conv
        R202.specifications = [
            s for s in R202.specifications
            if getattr(s, '__name__', '') != '_renormalize_R202_conversions'
        ]
        R202.run_after_specifications = False

        @R202.add_specification(run=False)
        def _renormalize_R202_conversions(_R202=R202):
            _normalize_conversions(_R202.reaction)

        # C. Catalyst prices — isolated (affect OpEx/catalyst replacement cost,
        # not mass/energy balance; _cost() computes catalyst_loading_cost =
        # catalyst_price × catalyst_weight each time).
        for _reactor, _label in ((R201, 'Dehydration catalyst (R201)'),
                                 (R202, 'Oligomerization catalyst (R202)'),
                                 (R203, 'Hydrogenation catalyst (R203)')):
            _rr  = _reactor
            _cp0 = float(_rr.catalyst_price)
            _lb  = _cp0 * UNCERTAINTY_LB_MULT
            _ub  = _cp0 * UNCERTAINTY_UB_MULT

            @model.parameter(
                element=_label,
                kind='isolated',
                units='USD/kg',
                distribution=shape.Triangle(_lb, _cp0, _ub),
            )
            def set_catalyst_price(price, _r=_rr):
                _r.catalyst_price = price



        # ------------------------------------------------------------------
        # Feedstock throughput — coupled parameter [12]
        # ------------------------------------------------------------------
        lb_tp = lignocellulose.F_mass * UNCERTAINTY_LB_MULT
        ub_tp = lignocellulose.F_mass * UNCERTAINTY_UB_MULT

        @model.parameter(
            element=lignocellulose,
            kind='coupled',
            distribution=shape.Triangle(lb_tp, lignocellulose.F_mass, ub_tp),
        )
        def set_crushing_capacity(capacity):
            lignocellulose.F_mass = capacity

        models.append(model)

        rows = []
        for p in model._parameters:
            rows.append({
                'element_type': type(p.element).__name__,
                'element_id':   getattr(p.element, 'ID', str(p.element)),
                'param_name':   p.name,
                'kind':         getattr(p, 'kind', 'unknown'),
                'units':        getattr(p, 'units', ''),
                'distribution': str(getattr(p, 'distribution', '')),
            })
        pd.DataFrame(rows).to_csv('parameters_Before_Simulation.csv', index=False)

    return models


def Run_simulation_SAF(model, N_samples=LHS_N_SAMPLES, rule='L'):
    """
    Execute Latin Hypercube Monte Carlo uncertainty analysis for SAF model.

    Samples N=2,000 parameter combinations using Latin Hypercube Sampling,
    evaluates all metrics at each sample, and saves results to Excel.

    Parameters
    ----------
    model : bst.Model
    N_samples : int
        Number of Monte Carlo samples (default 2000).
    rule : str
        Sampling rule: 'L' = Latin Hypercube (default).

    Returns
    -------
    tuple of (model, problem, samples)
    """
    import numpy as np
    np.seterr(all='warn', under='ignore', divide='raise')
    np.random.seed()

    problem = model.problem()
    samples = model.sample(N_samples, rule, problem=problem)
    model.load_samples(samples)

    # BioSTEAM 2.44.3 evaluate() always constructs a ConvergenceModel and calls
    # load_responses(), which runs two consecutive simulate(design_and_cost=False)
    # calls and compares their recycle loop state vector sizes via get_recycle_data().
    # For integrated_sys, the first call triggers BioSTEAM's connection-change
    # detection (M_ETJ_WWT rewired WWTC.ins[0] during construction) and recompiles
    # the path with update_configuration=True, changing the recycle variable count.
    # The second call starts from the already-stable configuration, giving a different
    # count. The shape mismatch (86,) vs (88,) causes a ValueError.
    #
    # A pre-stabilisation simulate(design_and_cost=False) call before model
    # construction does NOT work: it runs converge() only, leaving the system in a
    # partial state that corrupts teA.solve_price() (returns negative MSSP), which
    # then makes Triangle(lb, mid, ub) fail with lb > mid.
    #
    # The only working fix in 2.44.3: patch load_responses to a no-op for the
    # duration of evaluate(). load_responses() only populates the convergence
    # acceleration cache. Without it, BioSTEAM falls back to using the last
    # converged state as the initial guess per sample — standard sequential-modular
    # behaviour, correct and safe. Restored unconditionally in the finally block.
    # BioSTEAM 2.44.3 always constructs a ConvergenceModel in evaluate() and
    # calls load_responses(), which runs two simulate(design_and_cost=False)
    # calls and compares their recycle variable counts. For the integrated
    # CBP+ETJ system, these two calls return inconsistent counts (86 vs 88)
    # causing a ValueError.
    #
    # Fix: replace load_responses with a minimal stub that only initialises
    # self.data (required by __enter__ on every sample). With self.responses
    # empty, all prediction loops in __enter__/__exit__ are zero-iteration
    # no-ops. BioSTEAM falls back to using the last converged state as the
    # initial guess per sample — correct standard sequential-modular behaviour.
    # The original method is always restored in the finally block.
    from biosteam.evaluation._prediction import ConvergenceModel as _CM
    _orig_load_responses = _CM.load_responses
    def _stub(self):
        # Disable convergence prediction entirely: clear responses so that
        # __enter__ and __exit__ loops over self.responses are no-ops.
        # This prevents fit-on-zero-data errors and KeyErrors on actual[r].
        self.responses = set()
        self.data = {'samples': [], 'actual': {}, 'predicted': {}}
    _CM.load_responses = _stub
    try:
        model.evaluate(notify=1000)
    finally:
        _CM.load_responses = _orig_load_responses

    df3 = model.table
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df3.describe().to_excel(
        str(_OUTPUT_DIR / 'Description_CBP_ETJ_SAF_CEPCI_elec_feedstock_AVG.xlsx')
    )
    df3.to_excel(
        str(_OUTPUT_DIR / 'Uncertainty_CBP_ETJ_SAF_CEPCI_elec_feedstock_AVG.xlsx')
    )
    return (model, problem, samples)


def Run_Morris_SAF(model, problem, num_iterations):
    """
    Execute Morris One-At-A-Time (OAT) elementary effects screening
    targeting MSSP as the output variable instead of MESP.

    The Morris method estimates parameter sensitivity by computing finite
    differences (elementary effects) when one parameter is changed at a time.
    Suitable for initial screening of large parameter spaces before running
    full Sobol or LHS analyses [3].

    Output statistics
    -----------------
    µ*    (mu_star)  : mean absolute elementary effect — overall influence.
    σ     (sigma)    : standard deviation — non-linearity / interaction effects.

    Parameters
    ----------
    model : bst.Model
    problem : dict
        SALib-compatible problem dict from model.problem().
    num_iterations : int
        Number of Morris trajectories.

    Returns
    -------
    pd.DataFrame with columns: Feature, µ*, µ* conf, σ

    Warning
    -------
    Trajectory retention degrades rapidly with per-sample failure rate.
    Each Morris trajectory block contains k+1 samples (where k = number of parameters).
    A block is discarded if any single sample fails (NaN). Expected retention:

        P(retention) = (1 - p)^(k+1)

    where p is the per-sample failure rate. At k=30 and p=0.05, retention is ~20%.
    Retention drops below 50% at p ≈ 2.2%. Always check NaN counts before
    interpreting sensitivity rankings. Recommended: num_iterations ≥ 100 for k > 20.
    """
    import numpy as np
    from SALib.sample import morris as morris_sample
    from SALib.analyze import morris as morris_analyze

    # Morris OAT pushes parameters to exact bounds (0/1 for normalised params).
    # At split_fraction=0, no ethanol feeds ETJ → ETJ produces nothing → all NaN.
    # At split_fraction=1, no ethanol product → revenue collapses → NaN.
    # Fix: clamp the split fraction parameter bounds to [MORRIS_SPLIT_CLAMP_LO,
    # MORRIS_SPLIT_CLAMP_HI] so Morris never samples an infeasible operating point.
    import biosteam as bst
    for p in model.parameters:
        if 'split' in str(p.name).lower() and 'fraction' in str(p.name).lower():
            lo, hi = p.distribution.lower, p.distribution.upper
            lo = max(lo, MORRIS_SPLIT_CLAMP_LO)
            hi = min(hi, MORRIS_SPLIT_CLAMP_HI)
            from chaospy import distributions as _shape
            p.distribution = _shape.Uniform(lo, hi)

    # Pre-initialise dehyd_recycle before each evaluate call.
    import biosteam as bst
    _F = bst.main_flowsheet
    def _pre_init_recycle():
        try:
            _F.stream.dehyd_recycle.imol['g', 'Ethanol'] = 1e-6
        except Exception:
            pass
    _pre_init_recycle()

    # Draw Morris samples (num_levels=MORRIS_NUM_LEVELS; higher than SALib default of 4 —
    # better coverage of nonlinear regions in the biochemical/economic response surface.
    # Do not reduce to 4 without re-validating sensitivity rankings.)
    np.random.seed()
    samples = model.sample(num_iterations, 'MORRIS', problem=problem, num_levels=MORRIS_NUM_LEVELS)
    model.load_samples(samples)

    # Apply ConvergenceModel stub (same as Run_simulation_SAF).
    from biosteam.evaluation._prediction import ConvergenceModel as _CM
    _orig_lr = _CM.load_responses
    def _stub(self):
        self.responses = set()
        self.data = {'samples': [], 'actual': {}, 'predicted': {}}
    _CM.load_responses = _stub

    # Temporarily set exception_hook to 'raise' on the first sample only
    # to capture the actual exception causing all failures.
    _orig_hook = model._exception_hook
    _first_error = [None]
    _n_calls = [0]
    def _capture_hook(exception, sample):
        if _first_error[0] is None:
            _first_error[0] = exception
            import traceback
            print(f"\n  FIRST MORRIS FAILURE — capturing exception:")
            traceback.print_exc()
            print(f"  Sample that failed: {sample[:5]}...")
        return None
    model.exception_hook = _capture_hook

    # Also patch the MSSP metric to debug NaN returns
    import math
    _orig_metrics = list(model.metrics)
    _mssp_metric = _orig_metrics[0]
    _orig_mssp_fn = _mssp_metric.getter
    _nan_count = [0]
    def _debug_mssp():
        val = _orig_mssp_fn()
        _n_calls[0] += 1
        if _n_calls[0] <= 3:
            print(f"  MSSP call {_n_calls[0]}: {val}")
        if val is None or (isinstance(val, float) and math.isnan(val)):
            _nan_count[0] += 1
            if _nan_count[0] == 1:
                import biosteam as bst
                try:
                    saf = bst.main_flowsheet.stream.SAF
                    print(f"  FIRST NaN MSSP — SAF F_mass={saf.F_mass:.3f}, price={saf.price:.4f}")
                    print(f"  tea.NPV={model.system.TEA.NPV:.1f}")
                except Exception as e:
                    print(f"  Could not inspect SAF stream: {e}")
        return val
    _mssp_metric.getter = _debug_mssp

    try:
        model.evaluate(notify=500)
    finally:
        _CM.load_responses = _orig_lr
        model.exception_hook = _orig_hook

    # Target output: MSSP [USD/gal SAF]
    # BioSTEAM model.table uses MultiIndex columns: (group, metric_name [units]).
    # The top-level group for metrics with no explicit group is the empty string.
    # Column tuple matches the Metric name and units defined in
    # Construct_Model_At_Scales_SAF exactly.
    # Diagnose actual table column names and MSSP values
    print(f"\n  model.table shape: {model.table.shape}")
    print(f"  model.table columns (first 5): {list(model.table.columns[:5])}")
    mssp_candidates = [c for c in model.table.columns if 'SAF' in str(c) or 'MSSP' in str(c) or 'selling' in str(c).lower()]
    print(f"  SAF/MSSP columns found: {mssp_candidates}")
    # Check first 5 rows of ALL metric columns
    metric_cols = [c for c in model.table.columns if c not in model.table.columns[:len(model.parameters)]]
    print(f"  First 3 rows of metric cols:")
    print(model.table[list(model.table.columns)[-7:]].head(3).to_string())

    mssp_col = ('-', f'{MSSP_COL} [USD/Gal]')
    if mssp_col not in model.table.columns:
        print(f"  WARNING: mssp_col {mssp_col!r} not found! Trying alternatives...")
        mssp_col = mssp_candidates[0] if mssp_candidates else mssp_col
        print(f"  Using: {mssp_col!r}")
    Y_raw = model.table[mssp_col].to_numpy(dtype=float)
    print(f"  Y_raw first 5: {Y_raw[:5]}")
    print(f"  Y_raw NaN count: {np.isnan(Y_raw).sum()} / {len(Y_raw)}")

    # Drop NaN rows (FailedEvaluations) — SALib requires a complete Y vector.
    # Morris samples come in trajectory blocks of size (k+1); we must drop
    # entire trajectories (not individual rows) to keep the block structure.
    # BioSTEAM's model.table rows correspond to samples rows 1:1.
    # SALib block size: with groups, SALib uses (num_unique_groups+1) trajectories per block.
    # Infer directly from what SALib generated to stay consistent with both grouped and ungrouped problems.
    k_plus_1 = samples.shape[0] // num_iterations
    n_traj   = len(Y_raw) // k_plus_1
    valid_mask = np.ones(n_traj, dtype=bool)
    for t in range(n_traj):
        block = Y_raw[t * k_plus_1 : (t + 1) * k_plus_1]
        if np.any(np.isnan(block)):
            valid_mask[t] = False

    n_valid = valid_mask.sum()
    print(f"  Morris: {n_valid}/{n_traj} trajectories valid "
          f"({n_traj - n_valid} dropped due to FailedEvaluation)")

    if n_valid == 0:
        print("  ERROR: No valid Morris trajectories — cannot compute sensitivity indices.")
        print("  Try reducing num_iterations or widening parameter bounds.")
        return pd.DataFrame({'Feature': problem['names'],
                             'mu_star': np.nan, 'mu_star_conf': np.nan, 'sigma': np.nan})

    # Reconstruct valid samples and Y arrays (trajectory-block aligned)
    valid_traj_indices = [t for t in range(n_traj) if valid_mask[t]]
    valid_idx = np.concatenate([
        np.arange(t * k_plus_1, (t + 1) * k_plus_1)
        for t in valid_traj_indices
    ])
    samples_valid = samples[valid_idx]
    Y = Y_raw[valid_idx]

    # Verify alignment — both must have exactly n_valid complete trajectories
    assert len(Y) == n_valid * k_plus_1, (
        f"Y length {len(Y)} != n_valid*k_plus_1 {n_valid*k_plus_1}"
    )
    assert samples_valid.shape[0] == len(Y), (
        f"samples_valid rows {samples_valid.shape[0]} != Y length {len(Y)}"
    )

    # Update problem num_trajectories for SALib — must match actual data
    problem_valid = dict(problem)
    problem_valid['num_trajectories'] = int(n_valid)

    print(f"  Passing to SALib: {n_valid} trajectories, "
          f"Y shape {Y.shape}, samples shape {samples_valid.shape}, "
          f"k+1={k_plus_1}")

    Si = morris_analyze.analyze(
        problem_valid,
        samples_valid,
        Y,
        conf_level=0.95,
        print_to_console=True,
    )

    print('\nMorris Results — MSSP')
    results_df = pd.DataFrame({
        'Feature':  Si['names'],
        'µ*':       Si['mu_star'],
        'µ* conf':  Si['mu_star_conf'],
        'σ':        Si['sigma'],
    })
    results_df.to_excel(str(_OUTPUT_DIR / 'Morris_MSSP_CBP_ETJ_SAF.xlsx'), index=False)
    print(results_df.to_string(index=False))
    return results_df
