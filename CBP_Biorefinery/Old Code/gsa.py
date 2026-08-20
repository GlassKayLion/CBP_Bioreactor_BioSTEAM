"""
gsa.py
======
Global Sensitivity Analysis (GSA) and Monte Carlo uncertainty analysis
for the CBP corn stover ethanol biorefinery TEA model.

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


def Construct_Model_At_Scales(ranges, flowsheet, F, tea, baseline,feedstock_name):
    """
    Build BioSTEAM Model objects at specified plant scales for uncertainty analysis.

    A factor of ten corresponds to the baseline scale from Humbird et al

    For each scale factor, sets cornstover throughput, re-simulates the flowsheet,
    and registers uncertain parameters with ±10% symmetric triangular distributions.
    Parameter groups:
        1. Default equipment cost parameters (via model.load_default_parameters[3])
        2. Ethanol selling price (isolated; does not trigger re-simulation)
        3. Fermentation reaction conversions (coupled; triggers re-simulation)[1]
        4. Solubilization reaction conversions (coupled)[1,2]
        5. Cornstover feedstock price (isolated)[8,12]
        6. Cornstover throughput capacity (coupled)[12]

    """
    from biosteam.evaluation import evaluation_tools as tools
    from biosteam.evaluation import Model, Metric
    import numpy as np
    models = []

    for i in ranges:
        # Scale cornstover throughput; baseline from Lynd et al[1], Table S.1.
        F.stream[feedstock_name].F_mass = baseline * i/10

        # Create and simulate the system at the new scale.
        flowsheet_sys = F.create_system('flowsheet_sys')
        flowsheet_sys.simulate()

        # =======================================================================
        # SUSTAINABILITY METRICS
        # =======================================================================
        teA = create_cellulosic_ethanol_tea(flowsheet_sys)  # [2,3]

        # Utility cost [MM$/yr];
        total_utility_cost = lambda: teA.utility_cost / 10**6

        # Simple payback period = TCI / (annual sales − AOC)
        payback_period = lambda: teA.TCI/(teA.sales - teA.AOC)

        # Discounted cash flow payback period.
        PBP = lambda: teA.PBP

        lignocellulose = bst.main_flowsheet(feedstock_name)
        feed = bst.main_flowsheet('ethanol')
        price = teA.solve_price(feed)  # USD/kg; NPV=0 solution [2,3]

        # MESP [USD/Gal]; conversion: USD/kg × 789 kg/m³ / 264.172 gal/m³
        MESP = lambda: teA.solve_price(bst.main_flowsheet('ethanol'))*789/264.172

        round(price, 5)

        # Annual ethanol production [MM Gal/yr].
        # 8,410 operating hours/yr from Lynd et al[1], Table S.1.
        Ethanol_Production = lambda: (
            bst.main_flowsheet('ethanol').F_mass/789*264.172*8410/1e6) 

        metrics = (
            Metric('Internal rate of return', teA.solve_IRR, '%'),           
            Metric('Utility cost', total_utility_cost, '10^6 USD/yr'),       
            Metric('Payback Period', payback_period, 'yr'),                  
            Metric('Minimum Ethanol Fuel Selling Price', MESP, 'USD/Gal'),   
            Metric('PBP_BST', PBP, 'yr'),                                    
            Metric('Ethanol Production', Ethanol_Production, 'MM Gal/yr'),   
        )

        # Create BioSTEAM[3] Model and load default equipment cost parameters.
        # model.load_default_parameters() registers all equipment cost parameters
        # (base costs, scaling exponents, electricity rates) with ±10% triangular
        # distributions. operating_days=False holds plant hours fixed at
        # 8,410 hr/yr per Lynd et al[1], Table S.1.
        model = Model(flowsheet_sys, metrics)
        flowsheet_sys.simulate()
        model.load_default_parameters(lignocellulose, operating_days=False)  # [1]

        # ── Ethanol price (isolated parameter) ──────────────────────────────
        # ±10% triangular distribution around baseline ethanol price.
        # kind='isolated': price change does not trigger re-simulation (ethanol
        # price only affects revenue, not mass/energy balances)3.
        # Baseline price adjusted for inflation via BLS PCU325193325193 (ref.7)
        # applied in CBP_Modified_Biorefinery.py.
        ethanol = F.stream["ethanol"]
        lb = ethanol.price * 0.9
        ub = ethanol.price * 1.1
        @model.parameter(element=ethanol, kind='isolated', units='USD/kg',
                         distribution=shape.Triangle(lb, ethanol.price, ub))
        def set_ethanol_price(ethanol_price):
            ethanol.price = ethanol_price

        # ── Fermentation reaction conversions (coupled parameters) ───────────
        # All fermentation reactions in R337 registered as coupled uncertain
        # parameters with ±10% triangular distributions around baseline X values.
        # kind='coupled': changing any conversion triggers full re-simulation of
        # mass/energy balances3. Primary X values from Lynd et al[1], Table S.2.
        #
        # CLOSURE FIX: default argument _rxn=zz captures the current reaction
        # object by value at definition time, preventing Python's late-binding
        # closure from causing all callbacks to modify only the last reaction.
        for k in F.unit.R337.fermentation:
            zz = k
            lb = k.X * 0.9
            if k.X * 1.1 >= 1:
                ub = 1
            else:
                ub = k.X * 1.1
            @model.parameter(
                element=k.to_df()["Stoichiometry (by mol)"][0],
                kind='coupled',
                distribution=shape.Triangle(lb, k.X, ub))                 
            def set_Reaction_conversion(conversion_3, _rxn=zz):
                _rxn.X = conversion_3

        # ── Solubilization reaction conversions (coupled parameters) ─────────
        # All 16 solubilization reactions in R337 registered with ±10% triangular
        # distributions. Covers Glucan/Xylan/Arabinan → sugars and degradation
        # products. Primary X values from Lynd et al.1, Table S.2; minor
        # conversions from Humbird et al.2, Table 20 via Cortes-Peña et al.3.
        for k in F.unit.R337.solubilization:
            zz = k
            lb = k.X * 0.9
            if k.X * 1.1 >= 1:
                ub = 1
            else:
                ub = k.X * 1.1
            print(k)
            @model.parameter(
                element=k.to_df()["Stoichiometry (by mol)"][0],
                kind='coupled',
                distribution=shape.Triangle(lb, k.X, ub))                  
            def set_Reaction_conversion(conversion_3, _rxn=zz):
                _rxn.X = conversion_3

        # ── Cornstover feedstock price (isolated parameter) ──────────────────
        # ±10% triangular distribution around baseline cornstover price.
        # Baseline: $70/dry ton (2022$) from Billion-Ton Report12, mature-market
        # medium scenario; inflated to 2024$ via BLS WPU0613 (Basic Inorganic
        # Chemicals PPI)6. kind='isolated': price change does not affect flows.
        feedstock = F.stream[feedstock_name]
        lb = feedstock.price * 0.9
        ub = feedstock.price * 1.1
        @model.parameter(element=feedstock, kind='isolated', units='USD/kg',
                         distribution=shape.Triangle(lb, feedstock.price, ub)) 
        def set_feed_price(feedstock_price):
            feedstock.price = feedstock_price

        # ── Feedstock throughput capacity (coupled parameter) ───────────────
        # ±10% triangular distribution around baseline throughput.
        # Represents variability in feedstock availability and supply logistics
        # around the plant design capacity from Lynd et al.1, Table S.1.
        # kind='coupled': throughput changes affect all mass/energy balances.
        feedstock = F.stream[feedstock_name]
        lb = feedstock.F_mass * i/10 * 0.9
        ub = feedstock.F_mass * i/10 * 1.1
        @model.parameter(element=feedstock, kind='coupled',
                         distribution=shape.Triangle(lb, feedstock.F_mass, ub))  
        def set_crushing_capacity(capacity):
            feedstock.F_mass = capacity

        models.append(model)
    return models


def Run_simulation(model, N_samples, rule, conv_model):
    """
    Execute Latin Hypercube Monte Carlo uncertainty analysis.

    Samples N=2,000 parameter combinations using Latin Hypercube Sampling (LHS,
    rule='L'), evaluates all metrics at each sample, and saves results.
    LHS divides each parameter's distribution into N equal-probability intervals
    and samples once per interval, giving more uniform coverage than simple random
    sampling. convergence_model='Average' uses the mean of recent solutions as
    the initial guess for each sample, accelerating convergence[3].
    """
    import numpy as np
    np.seterr(all="warn", under='ignore', divide='raise')
    N_samples = 2000          # Number of Monte Carlo samples
    rule = 'L'                # Latin Hypercube Sampling
    np.random.seed()          
    problem = model.problem()
    samples = model.sample(N_samples, rule, problem=problem)
    model.load_samples(samples)
    model.evaluate(convergence_model="Average", notify=1000) 
    df3 = model.table
    df3.describe().to_excel(
        "Description_of_CBP_CEPCI_elec_Feedstock_cost_other_AVG_FEED_CS.xlsx")
    df3.to_excel(
        "Validation_Uncertainty__CBP_CEPCI_electricity_Feedstock_cost_other_AVG_FEED_CS.xlsx")
    return (model, problem, samples)


def Run_Morris(model, problem, Num_iterations):
    """
    Execute Morris One-At-A-Time (OAT) elementary effects screening3.

    The Morris method estimates parameter sensitivity by computing finite
    differences (elementary effects) in model output when one parameter is
    changed at a time. Cheaper than Sobol indices; suitable for models with
    >100 parameters. Targets MESP as the output variable.

    Output statistics:
        µ*  (mu_star): mean absolute elementary effect — overall influence.
        σ   (sigma):   standard deviation — non-linearity / interaction effects.
    """
    Feature_names = []
    for i in model.table.columns[0:-6]:
        Feature_names.append(i[0] + ": " + i[1])

    from SALib.sample import morris as morris_sample
    from SALib.analyze import morris as morris_analyze

    param_values = morris_sample.sample(
        problem, N=Num_iterations, num_levels=6, seed=42
    )
    import numpy as np
    N_samples = Num_iterations
    rule = 'M'
    np.random.seed()
    problem = model.problem()
    samples = model.sample(N_samples, rule, problem=problem, num_levels=6)
    model.load_samples(samples)
    model.evaluate(convergence_model="Average", notify=100)

    # MESP [USD/Gal] as the target output variable for Morris screening.
    # Conversion from USD/kg: ×789/264.172 as above1.
    Y = model.table["-"]["Minimum ethanol fuel selling price [USD/Gal]"].to_numpy()
    Si = morris_analyze.analyze(
        problem,
        samples,
        Y,
        conf_level=0.95,
        print_to_console=True,
    )

    print("\n Morris Results")
    results_df = pd.DataFrame({
        "Feature":  Si["names"],
        "µ*":       Si["mu_star"],
        "µ* conf":  Si["mu_star_conf"],
        "σ":        Si["sigma"],
    })
    print(results_df.to_string(index=False))
    return results_df
