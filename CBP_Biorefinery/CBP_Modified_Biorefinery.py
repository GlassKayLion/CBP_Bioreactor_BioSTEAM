#!/usr/bin/env python
# coding: utf-8

#Logic
#Create modified version of the humbird package, updated with the current billion tonne report values

#Imports

import Cellulosic_Ethanol_BioSTEAM #My modified version of the biorefinery constructor that includes the ATJ chemicals from Cortes-Peña et al. 2020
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
from biorefineries import cellulosic
from gsa import Construct_Model_At_Scales, Run_Morris, Run_simulation



#Config
bst.settings.CEPCI = 800 # CEPCI: 2024
bst.settings.electricity_price = 0.0813 # USD/kWh, from EIA, 2024 https://www.eia.gov/electricity/monthly/epm_table_grapher.php?t=table_5_03


#Flowsheet
def Build_Flowsheet():
    cs = Cellulosic_Ethanol_BioSTEAM.Biorefinery("corn stover ethanol",feedstock_kwargs=stream_kwargs(
        'cornstover',
        Glucan=0.28856,
        Xylan=0.18248,
        Galactan=0.01232,
        Arabinan=0.0136,
        Mannan=0.0136,
        Lignin=0.13096,
        Acetate=0.01264,
        Protein=0.02048,
        Extract=0.06936,
        Ash=0.01896,
        Water=0.23704,
        total_flow=104229.16,
        units='kg/hr',
        price=70/907.15,
    ))

    #Logic
    chemicals = Cellulosic_Ethanol_BioSTEAM.chemicals_new.create_cellulosic_ethanol_chemicals()
    bst.settings.set_thermo(chemicals)
    cellulosic.load_process_settings()
    print("bst.CE after load_process_settings:", bst.CE)  # will print 525.4
    bst.settings.CEPCI = 800  # reset to 2024 value
    print("bst.CE after reset:", bst.CE)  # will print 800

    #Logic
    DAP1 = bst.Stream('DAP1',DAP=600000,units='kg/hr')
    CSL1 = bst.Stream('CSL1',CSL=800000,units='kg/hr')

    #Config
    MJ_to_kW = 0.277777778 #(MJ/kwh)
    Scale = 105820#kg/hr
    Cost = 4700000


    #Logic
    feed = bst.Stream(
        ID='Feedstock_Sample',
        price=0.0516,
        total_flow=104000,
        units='kg/hr',
        Water=0.20215,
        Sucrose=0.00623,
        Extract=0.11846,
        Acetate=0.01464,
        Ash=0.03986,
        Lignin=0.12744,
        Protein=0.02507,
        Glucan=0.28302,
        Xylan=0.15788,
        Arabinan=0.01925,
        Mannan=0.00485,
        Galactan=0.00116)
    water_for_solids_loading = bst.Stream(ID="water_for_solids_loading",price = 0.00025353160151260924, total_flow=feed.get_flow('kg/hr')[0]*4,T=55+273.15,units = 'kg/hr',Water=1)#Originally at *5, but really should be at *4 

    #Logic
    alright = Consolidated_Bioprocessing_Units(ID='R337',ins=[feed.ID,DAP1.ID,CSL1.ID,water_for_solids_loading.ID])

    #Logic
    alright.ins[0] = feed
    alright.ins[1] = DAP1
    alright.ins[2] = CSL1
    alright.ins[3] = water_for_solids_loading
    alright.simulate()
    alright.diagram()

    #Logic
    F = bst.main_flowsheet

    #Logic
    FE = F
    FE.R337.ins[2]=FE.DAP_storage.outs[0]
    FE.D401.ins[1] = FE.R337.outs[0]

    FE.R337.ins[0] = FE.U101.outs[0]
    FE.R337.ins[1] = FE.CSL_storage.outs[0]
    FE.M401.ins[0]=FE.R337.outs[1]
    FE.M401.ins[1]=FE.D401.outs[1]

    #logic
    for i in [FE.H2SO4_storage,FE.T201,FE.M201,FE.M203,FE.R201,FE.P201,FE.T202,FE.F201,FE.P201,FE.T201,FE.F201,
            FE.Ammonia_storage,FE.M204,FE.T203,FE.M205,FE.P202,FE.M301,FE.H301,FE.R301]:
        FE.remove_unit_and_associated_streams(i)

    FE.remove_unit_and_associated_streams(FE.S301)
    FE.remove_unit_and_associated_streams(FE.R302)
    FE.remove_unit_and_associated_streams(FE.M304)
    FE.remove_unit_and_associated_streams(FE.R303)
    FE.remove_unit_and_associated_streams(FE.T301)
    FE.remove_unit_and_associated_streams(FE.S302)

    #Config
    FE.BT.natural_gas_price = 196.65/1000
    FE.BT.natural_gas_price = 0.110
    # USD/kg — EIA Henry Hub 2024 annual average
    # Monthly values converted using natural gas HHV ≈ 52.9 MJ/kg (1 MMBtu = 1055 MJ)
    # 2024 annual average = $2.197/MMBtu → $0.110/kg
    # Source: EIA, Henry Hub Natural Gas Spot Price, series RNGWHHD
    # https://www.eia.gov/dnav/ng/hist/rngwhhdm.htm
    FE.stream["cornstover"].price = 0.087 #from lee lynd et al.

    #Logic
    df = pd.DataFrame(columns = ["Scale (MM Gallons of Etoh/year)","Payback Period (years)","Internal rate of return"])


    #Params
    for i in FE.stream:
        i.price *= 345.7345/185.9916667 #account for changes in prices between 2007 and 2024
    FE.stream["ethanol"].price = 0.67*191.877/148.575#adjusting for inflation in ethanol prices

    #Params
    FE.BT.natural_gas_price = 0.199805625
    bst.settings.electricity_price = 0.0813 # USD/kWh, from EIA, 2024 https://www.eia.gov/electricity/monthly/epm_table_grapher.php?t=table_5_03

    FE.stream["cornstover"].price = 70/907.15*345.735/366.724  #from lee lynd et al, but adjusted for inflation to now using PPI agricultural products

    #Logic
    baseline = FE.stream.cornstover.F_mass
    df = pd.DataFrame(columns = ["Scale (MM Gallons of Etoh/year)","Payback Period (years)","Internal rate of return"])
    flowsheet_sys = FE.create_system('flowsheet_sys')
    print("bst.CE at time of costing:", bst.CE)
    flowsheet_sys.simulate()
    print("bst.CE after simulate:", bst.CE)
    flowsheet_sys.simulate()

    #Logic
    print("Oksa")#remove when done testing
    print("Units in flowsheet_sys:", [u.ID for u in flowsheet_sys.units])
    print("Number of units:", len(list(flowsheet_sys.units)))
    ic = {}
    for u in flowsheet_sys.units:
        try:
            ic[u.ID] = u.installed_cost
        except:
            ic[u.ID] = 0
    total = sum(ic.values())
    print(f"Total installed cost: ${total/1e6:.2f} MM")
    for uid, cost in sorted(ic.items(), key=lambda x: -x[1]):
        if cost > 1e6:
            print(f"  {uid:<20} ${cost/1e6:.2f} MM")
    print("R337 purchase costs:", FE.R337.purchase_costs)
    print("R337 installed costs:", FE.R337.installed_costs)
    print("BT purchase costs:", FE.BT.purchase_costs)
    print("BT installed costs:", FE.BT.installed_costs)
    for u in [FE.R337, FE.BT]:
        print(f"\n{u.ID} design results:")
        for k, v in u.design_results.items():
            print(f"  {k}: {v}")
    print("R337 cost_items:")
    for name, item in FE.R337.cost_items.items():
        print(f"  {name}: CE={item.CE}, cost={item.cost}, S={item.S}, n={item.n}")
    import inspect
    print("R337._cost method:", FE.R337._cost)
    print("R337._decorated_cost:", FE.R337._decorated_cost)
    print("R337 MRO:", [c.__name__ for c in type(FE.R337).__mro__])
    print("_cost defined in:", [c.__name__ for c in type(FE.R337).__mro__ if '_cost' in c.__dict__])
    teA = create_cellulosic_ethanol_tea(flowsheet_sys)

    #Logic 
    Etoh_price = teA.solve_price(flowsheet_sys.products[2])

    #Logic
    total_gallons = FE.stream["ethanol"].F_mass/789*264.172*8410/1e6 #million gallons produced per year

    #Logic
    burden = teA.labor_burden * teA.labor_cost
    labor = teA.labor_cost
    maintainence = teA.maintenance * teA.ISBL_installed_equipment_cost
    property_insurance = teA.property_insurance * teA.FCI
    other = teA.FOC - (burden + labor + maintainence + property_insurance)
    FOC_dict = {"index":0,"labor [MM$]/yr":labor,"labor burden [MM$]/yr":burden,"maintainence [MM$]/yr":maintainence,"property insurance and taxes [MM$]/yr":property_insurance,"Gallons of Etoh [MM Gal]/yr":total_gallons}

    #Logic
    flowsheet_sys.products[2].price = Etoh_price
    flowsheet_sys.simulate()
    teA = create_cellulosic_ethanol_tea(flowsheet_sys)
    Etoh_price = teA.solve_price(flowsheet_sys.products[2])
    print("\n\n\nEthanol price:",Etoh_price)
    from biorefineries.tea import voc_table, foc_table
    df45 = voc_table([flowsheet_sys],["ethanol"],unit="kg")
    foc = cellulosic_ethanol_tea.foc_table(teA)
    df45 = pd.concat([df45,foc],ignore_index=False)
    for j in range(0,len(df45["flowsheet_sys\n[MM$ / yr]"])):
        df45["flowsheet_sys\n[MM$ / yr]"].iloc[j] = float(df45["flowsheet_sys\n[MM$ / yr]"].iloc[j])
    a = list(df45["flowsheet_sys [MM$/yr]"].iloc[:-5]/total_gallons*100)
    a.extend(list(df45["flowsheet_sys\n[MM$ / yr]"].iloc[-5:]/total_gallons*100))
    df45["cents per gallon"] = a
    df45.to_excel("VOC_cs_3.xlsx")
    d = []
    D = 0
    teA._fill_depreciation_array(d,2024,30,teA.TDC)
    for i in range(0,len(d)):
        d[i] = d[i]/(30*total_gallons*1e6)*100
        D+=d[i]
    df46 = pd.concat([df45,pd.DataFrame({"cents per gallon":[D]},index=["Depreciation"])],ignore_index=False,axis=1)
    df46.to_excel("COST_BREAKDOWN_CS_updated.xlsx")

    #Logic
    teA.save_report('Cornstover_report_flation_BTR_newest.xlsx')

    print(teA.TCI,teA.sales-teA.AOC,teA.TCI/(teA.sales-teA.AOC))

    #Logic
    x = teA.solve_IRR()

    #Logic
    df.to_excel("Scale_performance_CBP_final.xlsx")
    return(df,teA,flowsheet_sys,FE,baseline)

#Visualization
def Visualization(model,name):
    import matplotlib.pyplot as plt
    import matplotlib.colors as colors
    import seaborn as sns
    import matplotlib.ticker as tk
    df2=model.table
    df2.describe().to_excel("Output/CBP_Only/Description_of_CBP_CEPCI_elec_Feedstock_cost_other_AVG_Test_BTR_11"+str(name)+".xlsx")
    df2.to_excel("Output/CBP_Only/Validation_Uncertainty_CBP_CEPCI_electricity_Feedstock_cost_other_AVG_Test_BTR"+str(name)+".xlsx")
    cvar = df2.sort_values(by=("-","Minimum ethanol fuel selling price [USD/Gal]"))
    MESP_Cvar_val = cvar["-","Minimum ethanol fuel selling price [USD/Gal]"].iloc[1900:-1].mean()
    cvar = df2.sort_values(by=("-","Payback period [yr]"))
    PBP_Cvar_val = cvar["-","Payback period [yr]"].iloc[1900:-1].mean()
    PBP_Cvar_val
    PBP_5_best = cvar["-","Payback period [yr]"].iloc[0:100].mean()
    ax = sns.kdeplot(data=df2, x=("-","Internal rate of return [%]"),fill=True,cumulative=True)
    ax.xaxis.set_major_formatter(tk.PercentFormatter(1,0.5))
    ax.yaxis.set_major_formatter(tk.PercentFormatter(1,0.5))
    ax.set_xlabel("Internal rate of return (%)")
    ax.set_ylabel("Probability ≤ IRR")
    plt.savefig("Output/CBP_Only/kde_plot_internal_rate_of_return_elec_CEPCI_feedstock_price_CBP_1_AVG"+str(name)+".png")
    plt.show()
    ax = sns.kdeplot(data=df2, x=("-","Internal rate of return [%]"),fill=True,cumulative=False)
    ax.xaxis.set_major_formatter(tk.PercentFormatter(1,0.5))
    ax.set_xlabel("Internal rate of return (%)")
    ax.set_ylabel("Probability density")
    plt.savefig("Output/CBP_Only/kde_plot_internal_rate_of_return_elec_Cepci_feedstock_price_CBP_1_pdf_AVG"+str(name)+".png")
    plt.show()
    ax = sns.kdeplot(data=df2, x=("-","Minimum ethanol fuel selling price [USD/Gal]"),fill=True)
    ax.set_xlabel("Minimum ethanol fuel selling price (USD/Gal)")
    ax.set_ylabel("Probability density") 
    plt.savefig("Output/CBP_Only/kde_plot_MESP_CBP_elec_CEPCI_feedstock_price_other_pdf_1_AVG"+str(name)+".png")
    plt.show()
    ax = sns.kdeplot(data=df2, x=("-","Minimum ethanol fuel selling price [USD/Gal]"),fill=True,cumulative=True)
    ax.yaxis.set_major_formatter(tk.PercentFormatter(1,0.5))
    ax.set_xlabel("Minimum ethanol fuel selling price (USD/Gal)")
    ax.set_ylabel("Probability ≤ MESP")
    plt.savefig("Output/CBP_Only/kde_plot_MESP_CBP_elec_CEPCI_feedstock_price_CDF_other_1_AVG"+str(name)+".png")
    plt.show()
    ax = sns.kdeplot(data=df2, x=("-","Payback period [yr]"),fill=True,cumulative=True)
    ax.set_xlabel("Payback period (yr)")
    ax.set_ylabel("Probability ≤ PBP")
    ax.yaxis.set_major_formatter(tk.PercentFormatter(1,0.5))
    plt.savefig("Output/CBP_Only/kde_plot_elec_CEPCI_PBP_feedstock_price_CDF_CBP_1_AVG"+str(name)+".png")
    plt.show()
    ax = sns.kdeplot(data=df2, x=("-","Payback period [yr]"),fill=True)
    ax.set_xlabel("Payback period (yr)")
    ax.set_ylabel("Probability density of payback period")
    plt.savefig("Output/CBP_Only/kde_plot_elec_CEPCI_PBP_feedstock_price_PDF_CBP_1_AVG"+str(name)+".png")
    plt.show()
    df_rho, df_p = model.spearman_r(filter="omit nan") # added to ommit nan values, as less than 1% of values are nan, but default nan proppagration results in all parameters being given a value of nan
    print("Model table shape:", model.table.shape)
    print("Non-null values:", model.table.notna().sum().sum())
    print(df_rho["-","Payback period [yr]"])
    df_rho.to_excel("GSA_ELEC_CEPCI_CBP_feedstock_price_Payback_Period_1_AVG_Test_RHO_BTR_name.xlsx")
    bst.plots.plot_spearman_1d(df_rho['-', 'Internal rate of return [%]'],
                            index=[q.describe() for q in model.parameters],
                            name='Internal rate of return [yr]')

    plt.savefig("Spearman_Corrolation_Parameters_Elec_feedstock_CBP_AVG_name.png")

if __name__ == "__main__":
    df,teA,flowsheet_sys,FE,baseline =  Build_Flowsheet()
    models = Construct_Model_At_Scales([10,11],flowsheet_sys,FE,teA,baseline)
    simulations = []
    for i in models:
       simulations.append(Run_simulation(i,2000,"L","average"))
    countvar = 0
    for j in simulations:
       Visualization(j[0],str(countvar))
       countvar+=1
