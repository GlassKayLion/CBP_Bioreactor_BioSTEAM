import Cellulosic_Ethanol_BioSTEAM_From_Cortes_Peña as Cellulosic_Ethanol_BioSTEAM #My modified version of the Cortes-Pena et al. 2021 biorefinery constructor that includes the ATJ chemicals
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

def Construct_Model_At_Scales(ranges,flowsheet,F,tea,baseline):
    from biosteam.evaluation import evaluation_tools as tools
    from biosteam.evaluation import Model, Metric
    import numpy as np
    models = []
    for i in ranges:
        F.stream.cornstover.F_mass = baseline*i/10
        #Create and Simulate the system
        flowsheet_sys = F.create_system('flowsheet_sys')
        flowsheet_sys.simulate()
        #Define the metrics
        teA = create_cellulosic_ethanol_tea(flowsheet_sys)
        total_utility_cost = lambda: teA.utility_cost / 10**6 # In 10^6 USD/yr
        payback_period = lambda: teA.TCI/(teA.sales-teA.AOC)
        PBP = lambda: teA.PBP
        cornstover = bst.main_flowsheet('cornstover')
        feed = bst.main_flowsheet('ethanol')
        price = teA.solve_price(feed) # USD/kg
        MESP = lambda:teA.solve_price(bst.main_flowsheet('ethanol'))*789/264.172
        round(price, 5)
        Ethanol_Production = lambda:bst.main_flowsheet('ethanol').F_mass/789*264.172*8410/1e6
        metrics = (Metric('Internal rate of return', teA.solve_IRR, '%'),
            Metric('Utility cost', total_utility_cost, '10^6 USD/yr'),
            Metric('Payback Period',payback_period,'yr'),
            Metric('Minimum Ethanol Fuel Selling Price', MESP,'USD/Gal'),
            Metric('PBP_BST',PBP,'yr'),
            Metric('Ethanol Production',Ethanol_Production,'MM Gal/yr'))
        #Create the model and load metrics
        model = Model(flowsheet_sys, metrics)
        flowsheet_sys.simulate()
        model.load_default_parameters(cornstover, operating_days=False)
        ethanol = F.stream["ethanol"]

        lb = ethanol.price * 0.9 # Minimum price
        ub = ethanol.price * 1.1 # Maximum price
        @model.parameter(element=ethanol, kind='isolated', units='USD/kg',
                    distribution=shape.Triangle(lb, ethanol.price, ub))
        def set_ethanol_price(ethanol_price):
            ethanol.price = ethanol_price
        for k in F.unit.R337.fermentation:
            zz = k
            lb = k.X *0.9
            if k.X*1.1 >=1:
                ub = 1
            else:
                ub = k.X *1.1
            @model.parameter(element=k.to_df()["Stoichiometry (by mol)"][0], kind='coupled',
                distribution=shape.Triangle(lb, k.X, ub))
            def set_Reaction_conversion(conversion_3):
                    zz.X = conversion_3
        
        for k in F.unit.R337.solubilization:
            zz = k
            lb = k.X *0.9
            if k.X*1.1 >=1:
                ub = 1
            else:
                ub = k.X *1.1
            print(k)
            @model.parameter(element=k.to_df()["Stoichiometry (by mol)"][0], kind='coupled',
                distribution=shape.Triangle(lb,k.X,ub))
            def set_Reaction_conversion(conversion_3):
                    zz.X = conversion_3
        feedstock = F.stream["cornstover"]
        lb = feedstock.price * 0.9 # Minimum price
        ub = feedstock.price * 1.1 # Maximum price
        @model.parameter(element=feedstock, kind='isolated', units='USD/kg',
                        distribution=shape.Triangle(lb,feedstock.price,ub))
        def set_feed_price(feedstock_price):
            feedstock.price = feedstock_price
        feedstock = F.stream["cornstover"]
        lb = feedstock.F_mass * i/10* 0.9
        ub = feedstock.F_mass * i/10 * 1.1
        @model.parameter(element=feedstock, kind='coupled',
                    distribution=shape.Triangle(lb,feedstock.F_mass, ub))
        def set_crushing_capacity(capacity):
            feedstock.F_mass = capacity
        models.append(model)
    return(models)




#Run Simulation
def Run_simulation(model,N_samples,rule,conv_model):
    import numpy as np
    np.seterr(all="warn",under='ignore',divide='raise')
    N_samples= 2000
    rule = 'L'
    np.random.seed()
    problem = model.problem()
    samples = model.sample(N_samples, rule,problem = problem)
    model.load_samples(samples)
    model.evaluate(convergence_model = "Average", notify = 1000)
    df3=model.table
    df3.describe().to_excel("Output/CBP_Only/Description_of_CBP_CEPCI_elec_Feedstock_cost_other_AVG_FEED_CS"+str(i)+".xlsx")
    df3.to_excel("Output/CBP_Only/Validation_Uncertainty__CBP_CEPCI_electricity_Feedstock_cost_other_AVG_FEED_CS"+str(i)+".xlsx")
    return(model,problem,samples)


#Morris GSA
def Run_Morris(model,problem,Num_iterations):
    Feature_names = []
    for i in model.table.columns[0:-6]:
        Feature_names.append(i[0]+ ": "+i[1])


    from SALib.sample import morris as morris_sample
    from SALib.analyze import morris as morris_analyze
    param_values = morris_sample.sample(
        problem, N=Num_iterations, num_levels=6, seed=42
    )
    import numpy as np
    N_samples= Num_iterations
    rule = 'M'
    np.random.seed()
    problem = model.problem()
    samples = model.sample(N_samples, rule,problem = problem,num_levels=6)
    model.load_samples(samples)
    model.evaluate(convergence_model = "Average", notify = 100)

    #Limiting the Y to be the minimum ethanol fuel selling price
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
        "Feature"   : Si["names"],
        "µ*"        : Si["mu_star"],
        "µ* conf"   : Si["mu_star_conf"],
        "σ"         : Si["sigma"],
    })
    print(results_df.to_string(index=False))
