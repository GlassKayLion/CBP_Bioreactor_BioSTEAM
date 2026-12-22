#!/usr/bin/env python3
"""
generate_diagrams.py
====================
Regenerate all CBP+ETJ biorefinery UML / architecture diagrams.

Four dot sources are embedded below (classes_cbp_etj, classes_cbp_modified,
classes_combined, and uml/unified_uml).  The remaining 15 formal UML diagrams
inside uml/ are read from disk and only rendered.

Requirements
    graphviz CLI (dot) on PATH.
      macOS:  brew install graphviz
      Linux:  sudo apt install graphviz

Usage
    python generate_diagrams.py              # write + render all
    python generate_diagrams.py --render-only  # render existing .dot files only
    python generate_diagrams.py --dpi 300    # override output DPI (default 150)
"""

import argparse
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

HERE    = Path(__file__).resolve().parent
UML_DIR = HERE / "uml"


# ─────────────────────────────────────────────────────────────────────────────
# Embedded dot sources
# ─────────────────────────────────────────────────────────────────────────────

CLASSES_CBP_ETJ = r"""digraph "cbp_etj_biorefinery" {
    rankdir=TB
    charset="utf-8"
    node [shape=record fontname="Helvetica" fontsize=10]
    edge [fontsize=9]

    // ── Module (procedural, no class body) ──────────────────────────────
    subgraph cluster_module {
        label="cbp_etj_biorefinery.py"
        style=filled fillcolor="#f0f4ff" color="#4466aa" penwidth=2

        "cbp_etj_module" [
            label="{cbp_etj_biorefinery\n(module)|
                    + build_integrated_biorefinery(\l
                    \   feedstock_total_flow,\l
                    \   X_substrate,\l
                    \   cepci,\l
                    \   electricity_price,\l
                    \   cornstover_price,\l
                    \   ethanol_split,\l
                    \   include_blowdown_recycle\l
                    ) : dict\l|
                    - _find_ancestor_with_file(\l
                    \   start : Path,\l
                    \   sentinel : str\l
                    ) : Path\l}"
            shape=record style=filled fillcolor="#dce8ff"
        ]
    }

    // ── External modules called ──────────────────────────────────────────
    "CBP_Modified_Biorefinery" [
        label="{CBP_Modified_Biorefinery\n(external module)|
                + Build_Flowsheet() : tuple\l}"
        style=filled fillcolor="#fff0cc"
    ]

    "etj_no_facilities" [
        label="{etj_no_facilities\n(external module)|
                + create_etj_system_no_facilities(\l
                \   ins : Stream\l
                ) : bst.System\l}"
        style=filled fillcolor="#fff0cc"
    ]

    "cellulosic_tea_etj" [
        label="{cellulosic_tea_etj\n(external module)|
                + create_cellulosic_ethanol_tea(\l
                \   sys : bst.System,\l
                \   OSBL_units : tuple\l
                ) : TEA\l}"
        style=filled fillcolor="#fff0cc"
    ]

    // ── BioSTEAM objects created ─────────────────────────────────────────
    "bst_System" [
        label="{bst.System|
                + ID : str\l
                + path : tuple\l|
                + simulate()\l
                + find_system(unit) : System\l
                + save_report(path, tea)\l
                + set_tolerance(method, maxiter, mol)\l}"
        style=filled fillcolor="#e8ffe8"
    ]

    "bst_Splitter" [
        label="{bst.units.Splitter\n\[Splitter_ETJ\]|
                + ins : Stream  (ethanol)\l
                + outs[0] : ethanol_product\l
                + outs[1] : etj_feed\l
                + split : dict\l|
                + simulate()\l}"
        style=filled fillcolor="#e8ffe8"
    ]

    "bst_Mixer" [
        label="{bst.units.Mixer\n\[M_ETJ_WWT\]|
                + ins[0] : existing WWTC inlet\l
                + ins[1] : H602.outs[0]\l
                + outs : combined_wastewater\l|
                + simulate()\l}"
        style=filled fillcolor="#e8ffe8"
    ]

    "bst_UtilityAgent_furnace" [
        label="{bst.UtilityAgent\n\[cbp_etj_furnace\]|
                + T = 1500 K\l
                + T_limit = 450 K\l
                + phase = 'g'\l
                + heat_transfer_efficiency = 0.85\l}"
        style=filled fillcolor="#e8ffe8"
    ]

    "bst_UtilityAgent_refrig" [
        label="{bst.UtilityAgent\n\[cbp_etj_refrigerant\]|
                + T = 170 K\l
                + T_limit = None\l
                + phase = 'l'\l}"
        style=filled fillcolor="#e8ffe8"
    ]

    "UnitGroup" [
        label="{bst.process_tools.UnitGroup|
                Area100 : U101\l
                Area337 : R337 (CBP reactor)\l
                Area400 : D401..S401 (distillation)\l
                Area500 : WWTC\l
                Area600 : storage tanks\l
                Area700 : BT (boiler/turbogen)\l
                Area800 : CWP, CT, PWC, ADP, CIP\l
                AreaETJ : etj_sys.units\l}"
        style=filled fillcolor="#e8ffe8"
    ]

    // ── Return dict ──────────────────────────────────────────────────────
    "IntegratedResult" [
        label="{build_integrated_biorefinery return dict|
                + sys : Integrated_system\l
                + cbp_sys : bst.System\l
                + etj_sys : bst.System\l
                + tea : CellulosicEthanolTEA\l
                + F : Flowsheet\l
                + baseline\l
                + areas : tuple\[UnitGroup\]\l
                + AllAreas : UnitGroup\l
                + MSSP_gal : float\l
                + ethanol_price_gal : float\l
                + SAF_stream : Stream\l
                + WWTC : WastewaterSystemCost\l}"
        style=filled fillcolor="#ffe8f0"
    ]

    // ── Integrated_system composition ────────────────────────────────────
    "Integrated_system" [
        label="{bst.System\n\[Integrated_system\]|
                path = (\l
                \   cbp_sys,\l
                \   Splitter_ETJ,\l
                \   etj_sys,\l
                \   M_ETJ_WWT,\l
                \   WWTC\l
                )\l}"
        style=filled fillcolor="#d4f7d4"
    ]

    // ── Edges: module calls ──────────────────────────────────────────────
    "cbp_etj_module" -> "CBP_Modified_Biorefinery" [label="calls Build_Flowsheet()" style=dashed color="#cc7700"]
    "cbp_etj_module" -> "etj_no_facilities"        [label="calls create_etj_system_no_facilities()" style=dashed color="#cc7700"]
    "cbp_etj_module" -> "cellulosic_tea_etj"       [label="calls create_cellulosic_ethanol_tea()" style=dashed color="#cc7700"]

    "cbp_etj_module" -> "bst_Splitter"              [label="creates" color="#006600"]
    "cbp_etj_module" -> "bst_Mixer"                 [label="creates" color="#006600"]
    "cbp_etj_module" -> "Integrated_system"         [label="creates" color="#006600"]
    "cbp_etj_module" -> "bst_UtilityAgent_furnace"  [label="creates (idempotent)" color="#006600"]
    "cbp_etj_module" -> "bst_UtilityAgent_refrig"   [label="creates (idempotent)" color="#006600"]
    "cbp_etj_module" -> "UnitGroup"                 [label="creates x8" color="#006600"]
    "cbp_etj_module" -> "IntegratedResult"          [label="returns" color="#990033" penwidth=2]

    "Integrated_system" -> "CBP_Modified_Biorefinery" [label="path[0]: cbp_sys" style=dotted color="#336699"]
    "Integrated_system" -> "bst_Splitter"              [label="path[1]" style=dotted color="#336699"]
    "Integrated_system" -> "etj_no_facilities"         [label="path[2]: etj_sys" style=dotted color="#336699"]
    "Integrated_system" -> "bst_Mixer"                 [label="path[3]" style=dotted color="#336699"]

    "IntegratedResult" -> "Integrated_system" [label="sys" color="#993399"]
    "IntegratedResult" -> "UnitGroup"         [label="areas / AllAreas" color="#993399"]

    "bst_System" -> "bst_System" [label="" style=invis]
    "bst_UtilityAgent_furnace" -> "bst_System" [label="" style=invis]
    "bst_UtilityAgent_refrig"  -> "bst_System" [label="" style=invis]
}
"""

CLASSES_CBP_MODIFIED = r"""digraph "CBP_Modified_Biorefinery" {
    rankdir=TB
    charset="utf-8"
    node [shape=record fontname="Helvetica" fontsize=10]
    edge [fontsize=9]

    // ── Module ───────────────────────────────────────────────────────────
    subgraph cluster_module {
        label="CBP_Modified_Biorefinery.py"
        style=filled fillcolor="#f0f4ff" color="#4466aa" penwidth=2

        "cbp_mod_module" [
            label="{CBP_Modified_Biorefinery\n(module)|
                    + Build_Flowsheet() : tuple\l|
                    bst.settings.CEPCI = 800\l
                    bst.settings.electricity_price = 0.0813\l
                    feedstock_name = 'cornstover'\l}"
            style=filled fillcolor="#dce8ff"
        ]
    }

    // ── External modules / packages ──────────────────────────────────────
    "Cellulosic_EtOH_BioSTEAM" [
        label="{Cellulosic_Ethanol_BioSTEAM\n(external package)|
                + Biorefinery(name, feedstock_kwargs) : Biorefinery\l
                + chemicals_new.create_cellulosic_ethanol_chemicals() : Chemicals\l}"
        style=filled fillcolor="#fff0cc"
    ]

    "cellulosic_pkg" [
        label="{biorefineries.cellulosic\n(external package)|
                + load_process_settings()\l}"
        style=filled fillcolor="#fff0cc"
    ]

    "cbp_reactor_mod" [
        label="{cbp_reactor\n(external module)|
                + Consolidated_Bioprocessing_Units(\l
                \   ID, ins\l
                ) : bst.Unit\l}"
        style=filled fillcolor="#fff0cc"
    ]

    "biorefineries_tea" [
        label="{biorefineries.tea\n(external module)|
                + create_cellulosic_ethanol_tea(sys) : TEA\l
                + voc_table(systems, products, unit) : DataFrame\l
                + foc_table(tea) : DataFrame\l}"
        style=filled fillcolor="#fff0cc"
    ]

    "gsa_mod" [
        label="{gsa\n(external module)|
                + Construct_Model_At_Scales(\l
                \   scales, sys, FE, tea, baseline,\l
                \   feedstock_name\l
                ) : list\l
                + Run_simulation(model, N, rule, avg) : list\l}"
        style=filled fillcolor="#fff0cc"
    ]

    // ── BioSTEAM objects created inside Build_Flowsheet() ────────────────
    "bst_Stream_DAP1" [
        label="{bst.Stream\n\[DAP1\]|
                DAP = 600000 kg/hr\l}"
        style=filled fillcolor="#e8ffe8"
    ]

    "bst_Stream_CSL1" [
        label="{bst.Stream\n\[CSL1\]|
                CSL = 800000 kg/hr\l}"
        style=filled fillcolor="#e8ffe8"
    ]

    "bst_Stream_feed" [
        label="{bst.Stream\n\[Feedstock_Sample\]|
                total_flow = 104000 kg/hr\l
                Glucan=0.283, Xylan=0.158,\l
                Lignin=0.127, Water=0.202 ...\l
                price = 0.0516 USD/kg\l}"
        style=filled fillcolor="#e8ffe8"
    ]

    "bst_Stream_water" [
        label="{bst.Stream\n\[water_for_solids_loading\]|
                total_flow = 4 x feed flow\l
                T = 328.15 K  (55 C)\l
                Water = 1.0\l}"
        style=filled fillcolor="#e8ffe8"
    ]

    "R337" [
        label="{Consolidated_Bioprocessing_Units\n\[R337\]|
                ins[0] : Feedstock_Sample\l
                ins[1] : CSL_storage.outs[0]\l
                ins[2] : DAP_storage.outs[0]\l
                ins[3] : water_for_solids_loading\l|
                + simulate()\l
                + diagram()\l}"
        style=filled fillcolor="#e8ffe8"
    ]

    "flowsheet_sys" [
        label="{bst.System\n\[flowsheet_sys\]|
                created via FE.create_system()\l|
                + simulate()\l
                + products[2] : ethanol stream\l}"
        style=filled fillcolor="#e8ffe8"
    ]

    "TEA" [
        label="{CellulosicEthanolTEA\n\[teA\]|
                30-yr plant life\l
                40% equity, 8% debt\l
                MACRS 7-yr depreciation\l
                21% income tax\l|
                + solve_price(stream) : float\l
                + solve_IRR() : float\l
                TCI, sales, AOC, FOC\l}"
        style=filled fillcolor="#e8ffe8"
    ]

    "NREL_Area200" [
        label="{NREL Area 200 - REMOVED|
                H2SO4_storage, T201, M201, M203,\l
                R201, P201, T202, F201,\l
                Ammonia_storage, M204, T203,\l
                M205, P202\l
                (dilute-acid pretreatment)\l}"
        style=filled fillcolor="#ffe0e0" color="#cc0000"
    ]

    "NREL_Area300" [
        label="{NREL Area 300 - REMOVED|
                S301, R302, M304, R303, T301, S302\l
                (SSCF fermentation)\l}"
        style=filled fillcolor="#ffe0e0" color="#cc0000"
    ]

    "InflationBlock" [
        label="{Inflation Adjustments (2007 to 2024 USD)|
                All streams x WPU0613: 345.7345/185.9917\l
                Ethanol x PCU325193: 191.877/148.575\l
                Cornstover = $70/ton x WPU0613 ratio\l
                Electricity = 0.0813 USD/kWh\l
                Natural gas = 0.110 USD/kg\l}"
        style=filled fillcolor="#fff8e0" color="#997700"
    ]

    "OutputFiles" [
        label="{Output Files|
                VOC_cs_3.xlsx\l
                COST_BREAKDOWN_CS_updated.xlsx\l
                Scale_performance_CBP_final.xlsx\l}"
        style=filled fillcolor="#f0e8ff" color="#660099"
    ]

    "BuildResult" [
        label="{Build_Flowsheet() return tuple|
                [0] df : DataFrame (scale performance)\l
                [1] teA : CellulosicEthanolTEA\l
                [2] flowsheet_sys : bst.System\l
                [3] FE : bst.main_flowsheet\l
                [4] baseline : float (cornstover F_mass)\l}"
        style=filled fillcolor="#ffe8f0"
    ]

    "cbp_mod_module" -> "Cellulosic_EtOH_BioSTEAM" [label="instantiates Biorefinery + creates chemicals" style=dashed color="#cc7700"]
    "cbp_mod_module" -> "cellulosic_pkg"            [label="calls load_process_settings()" style=dashed color="#cc7700"]
    "cbp_mod_module" -> "cbp_reactor_mod"           [label="instantiates R337" style=dashed color="#cc7700"]
    "cbp_mod_module" -> "biorefineries_tea"         [label="calls create_cellulosic_ethanol_tea() + voc_table() + foc_table()" style=dashed color="#cc7700"]
    "cbp_mod_module" -> "gsa_mod"                   [label="calls Construct_Model_At_Scales() + Run_simulation()" style=dashed color="#cc7700"]

    "cbp_mod_module" -> "bst_Stream_DAP1"  [label="creates" color="#006600"]
    "cbp_mod_module" -> "bst_Stream_CSL1"  [label="creates" color="#006600"]
    "cbp_mod_module" -> "bst_Stream_feed"  [label="creates" color="#006600"]
    "cbp_mod_module" -> "bst_Stream_water" [label="creates" color="#006600"]
    "cbp_mod_module" -> "R337"             [label="creates + simulates" color="#006600"]
    "cbp_mod_module" -> "flowsheet_sys"    [label="creates + simulates" color="#006600"]
    "cbp_mod_module" -> "TEA"              [label="creates (x2 passes)" color="#006600"]
    "cbp_mod_module" -> "InflationBlock"   [label="applies" color="#997700"]
    "cbp_mod_module" -> "OutputFiles"      [label="writes" color="#660099"]
    "cbp_mod_module" -> "BuildResult"      [label="returns" color="#990033" penwidth=2]

    "bst_Stream_feed"  -> "R337" [label="ins[0]" color="#336699" style=dotted]
    "bst_Stream_CSL1"  -> "R337" [label="ins[1] -> CSL_storage" color="#336699" style=dotted]
    "bst_Stream_DAP1"  -> "R337" [label="ins[2] -> DAP_storage" color="#336699" style=dotted]
    "bst_Stream_water" -> "R337" [label="ins[3]" color="#336699" style=dotted]

    "R337"          -> "flowsheet_sys" [label="part of flowsheet" color="#336699" style=dotted]
    "flowsheet_sys" -> "TEA"           [label="argument" color="#336699" style=dotted]

    "cbp_mod_module" -> "NREL_Area200" [label="remove_unit_and_associated_streams()" color="#cc0000" style=dashed]
    "cbp_mod_module" -> "NREL_Area300" [label="remove_unit_and_associated_streams()" color="#cc0000" style=dashed]

    "BuildResult" -> "flowsheet_sys" [label="[2]" color="#993399"]
    "BuildResult" -> "TEA"           [label="[1]" color="#993399"]
}
"""

CLASSES_COMBINED = r"""digraph "CBP_ETJ_Combined" {
    rankdir=TB
    charset="utf-8"
    compound=true
    node [shape=record fontname="Helvetica" fontsize=9]
    edge [fontname="Helvetica" fontsize=8]

    // =========================================================================
    // EXTERNAL BASE CLASSES (BioSTEAM / thermosteam)
    // =========================================================================
    subgraph cluster_biosteam {
        label="biosteam / thermosteam (external)"
        style=filled fillcolor="#f5f5f5" color="#999999" penwidth=1.5

        "bst_Unit" [
            label="{bst.Unit|+ simulate()\l+ _run()\l+ _design()\l+ _cost()\l}"
            style=filled fillcolor="#eeeeee"
        ]
        "bst_BatchBioreactor" [
            label="{bst.BatchBioreactor|inherits bst.Unit\l+ _init(tau,N,V,T,P,...)\l+ _design()\l+ _cost()\l}"
            style=filled fillcolor="#eeeeee"
        ]
        "tmo_ParallelReaction" [
            label="{tmo.reaction.ParallelReaction|+ __call__(stream)\l+ X : array\l}"
            style=filled fillcolor="#eeeeee"
        ]
        "tmo_Reaction" [
            label="{tmo.reaction.Reaction|+ reactant : str\l+ X : float\l+ __call__(stream)\l}"
            style=filled fillcolor="#eeeeee"
        ]
        "bst_Model" [
            label="{bst.Model|+ parameter(...)\l+ load_default_parameters(...)\l+ sample(N, rule)\l+ load_samples(samples)\l+ evaluate(...)\l+ problem() : dict\l+ spearman_r() : DataFrame\l+ table : DataFrame\l}"
            style=filled fillcolor="#eeeeee"
        ]
        "bst_Metric" [
            label="{bst.Metric|+ name : str\l+ getter : callable\l+ units : str\l}"
            style=filled fillcolor="#eeeeee"
        ]

        "bst_BatchBioreactor" -> "bst_Unit" [arrowhead=empty label="inherits"]
    }

    // =========================================================================
    // cbp_reactor.py
    // =========================================================================
    subgraph cluster_cbp_reactor {
        label="cbp_reactor.py"
        style=filled fillcolor="#e8f4e8" color="#2a6e2a" penwidth=2

        "Disc_Mill_Lynd" [
            label="{Disc_Mill_Lynd\n@cost(Flow rate, CE=525.4, n=0.6, BM=1.0)\n(decorator never runs: auxiliary unit)|
                    _N_ins = 2\l
                    _N_outs = 2\l
                    _ins_size_is_fixed = False\l|
                    + _run()\l
                    + _design()  // Flow rate\l}"
            style=filled fillcolor="#c8e6c9"
        ]

        "Consolidated_Bioprocessing" [
            label="{Consolidated_Bioprocessing\n(subclass of bst.BatchBioreactor)|
                    V_wf = 0.80\l
                    days = 6  (tau = 144 hr)\l
                    tau_0 = 24 hr  (was 4; 2026-12-21)\l
                    Vol = 3785 m3\l
                    Temp = 328.15 K  (55 C)\l
                    _N_ins = 3\l|
                    + _init(tau, N, V, T, P, Nmin, Nmax)\l
                    + _run()\l
                    + _design()\l
                    + _cost()\l|
                    loss : ParallelReaction\l
                    solubilization : ParallelReaction  (16 rxns)\l
                    fermentation : ParallelReaction  (9 rxns)\l
                    CSL_to_constituents : Reaction\l
                    disc_mill : Disc_Mill_Lynd  (auxiliary)\l}"
            style=filled fillcolor="#a5d6a7"
        ]

        "Consolidated_Bioprocessing_Units" [
            label="{Consolidated_Bioprocessing_Units\n(no @cost: removed 2026-12-14, it duplicated\nthe disc mill; cost is set in Consolidated_Bioprocessing._cost)|
                    _ins_size_is_fixed = False\l
                    S_ref = 105820/1222 m3/hr\l|
                    + _run()  calls super()\l
                    + _design()  calls super()\l
                    + _cost()  calls super() + _decorated_cost()\l}"
            style=filled fillcolor="#81c784"
        ]
    }

    // =========================================================================
    // gsa.py
    // =========================================================================
    subgraph cluster_gsa {
        label="gsa.py"
        style=filled fillcolor="#fff8e1" color="#b07a00" penwidth=2

        "gsa_module" [
            label="{gsa  (module)|
                    + Construct_Model_At_Scales(\l
                    \  ranges, flowsheet, F, tea,\l
                    \  baseline, feedstock_name\l
                    ) : list of bst.Model\l
                    Metrics: IRR, MESP, utility cost,\l
                    payback period, PBP_BST,\l
                    ethanol production\l
                    Params: ethanol price (isolated),\l
                    fermentation Xs (coupled),\l
                    solubilization Xs (coupled),\l
                    feedstock price (isolated),\l
                    throughput (coupled)\l|
                    + Run_simulation(\l
                    \  model, N_samples, rule, conv_model\l
                    ) : tuple\l
                    N=2000, LHS rule='L'\l
                    convergence_model='Average'\l|
                    + Run_Morris(\l
                    \  model, problem, Num_iterations\l
                    ) : DataFrame\l
                    target: MESP (USD/Gal)\l
                    output: mu*, mu* conf, sigma\l}"
            style=filled fillcolor="#fff3cd"
        ]
    }

    // =========================================================================
    // gsa_saf.py
    // =========================================================================
    subgraph cluster_gsa_saf {
        label="gsa_saf.py"
        style=filled fillcolor="#fce4ec" color="#880e4f" penwidth=2

        "gsa_saf_module" [
            label="{gsa_saf  (module)|
                    SAF_density_kgL = 0.755 kg/L\l
                    operating_hours = 8410 hr/yr\l|
                    - _normalize_conversions(\l
                    \  parallel_rxn, cap=0.999\l
                    ) : void\l
                    Groups reactions by reactant;\l
                    rescales proportionally if sum(X) \> cap\l|
                    + Construct_Model_At_Scales_SAF(\l
                    \  ranges, flowsheet, F, tea,\l
                    \  baseline, feedstock_name\l
                    ) : list of bst.Model\l
                    Metrics: MSSP, IRR, utility cost,\l
                    payback period, PBP_BST,\l
                    SAF production, ethanol co-product\l
                    Params: SAF price (isolated),\l
                    RN price (isolated),\l
                    RD price (isolated),\l
                    ethanol split fraction (coupled),\l
                    fermentation Xs (coupled),\l
                    solubilization Xs (coupled),\l
                    feedstock price (isolated),\l
                    throughput (coupled),\l
                    + R337 normalization spec\l|
                    + Run_simulation_SAF(\l
                    \  model, N_samples=2000, rule='L'\l
                    ) : tuple\l
                    Patches ConvergenceModel stub\l
                    to fix shape-mismatch bug in v2.44.3\l|
                    + Run_Morris_SAF(\l
                    \  model, problem, num_iterations\l
                    ) : DataFrame\l
                    target: MSSP (USD/gal SAF)\l
                    output: mu*, mu* conf, sigma\l}"
            style=filled fillcolor="#f8bbd0"
        ]
    }

    // =========================================================================
    // CBP_Modified_Biorefinery.py
    // =========================================================================
    subgraph cluster_cbp_mod {
        label="CBP_Modified_Biorefinery.py"
        style=filled fillcolor="#e8eaf6" color="#1a237e" penwidth=2

        "cbp_mod_module" [
            label="{CBP_Modified_Biorefinery  (module)|
                    CEPCI = 800\l
                    electricity_price = 0.0813 USD/kWh\l|
                    + Build_Flowsheet() : tuple\l
                    \  Creates: Biorefinery, R337, feed/water/nutrient streams\l
                    \  Removes: NREL Areas 200 and 300\l
                    \  Inflation: WPU0613, PCU325193\l
                    \  Simulates: flowsheet_sys  (2 passes)\l
                    \  Creates: TEA; solves MESP\l
                    \  Saves: VOC_cs_3.xlsx,\l
                    \         COST_BREAKDOWN_CS_updated.xlsx\l
                    \  Returns: (df, teA, sys, FE, baseline)\l|
                    Visualization(model, name)  [viz; excluded]\l}"
            style=filled fillcolor="#c5cae9"
        ]

        "cbp_mod_result" [
            label="{Build_Flowsheet  return tuple|
                    \[0\] df : DataFrame\l
                    \[1\] teA : CellulosicEthanolTEA\l
                    \[2\] flowsheet_sys : bst.System\l
                    \[3\] FE : bst.Flowsheet\l
                    \[4\] baseline : float  (cornstover F_mass)\l}"
            style=filled fillcolor="#9fa8da"
        ]
    }

    // =========================================================================
    // cbp_etj_biorefinery.py
    // =========================================================================
    subgraph cluster_cbp_etj {
        label="cbp_etj_biorefinery.py"
        style=filled fillcolor="#e3f2fd" color="#0d47a1" penwidth=2

        "cbp_etj_module" [
            label="{cbp_etj_biorefinery  (module)|
                    - _find_ancestor_with_file(start, sentinel) : Path\l|
                    + build_integrated_biorefinery(\l
                    \  feedstock_total_flow, X_substrate,\l
                    \  cepci, electricity_price,\l
                    \  cornstover_price, ethanol_split,\l
                    \  include_blowdown_recycle\l
                    ) : dict\l
                    \  1. Build_Flowsheet() yields cbp_sys\l
                    \  2. cbp_sys.simulate()\l
                    \  3. Create Splitter_ETJ\l
                    \  4. Create ETJ system\l
                    \  5. Wire wastewater via M_ETJ_WWT\l
                    \  6. Add utility agents (furnace, refrigerant)\l
                    \  7. Simulate splitter + ETJ\l
                    \  8. bst.System('Integrated_system')\l
                    \  9. create_etj_tea()\l
                    \  10. Solve MSSP\l|
                    Visualization_SAF(model, name)  [viz; excluded]\l}"
            style=filled fillcolor="#bbdefb"
        ]

        "cbp_etj_result" [
            label="{build_integrated_biorefinery  return dict|
                    sys : Integrated_system\l
                    cbp_sys : bst.System\l
                    etj_sys : bst.System\l
                    tea : CellulosicEthanolTEA\l
                    F : bst.Flowsheet\l
                    baseline : float\l
                    areas : tuple of UnitGroup\l
                    AllAreas : UnitGroup\l
                    MSSP_gal : float\l
                    ethanol_price_gal : float\l
                    SAF_stream : Stream\l
                    WWTC : WastewaterSystemCost\l}"
            style=filled fillcolor="#90caf9"
        ]
    }

    // =========================================================================
    // INHERITANCE EDGES
    // =========================================================================
    "Disc_Mill_Lynd"              -> "bst_Unit"              [arrowhead=empty style=solid color="#2a6e2a" penwidth=1.5 label="inherits"]
    "Consolidated_Bioprocessing"  -> "bst_BatchBioreactor"   [arrowhead=empty style=solid color="#2a6e2a" penwidth=1.5 label="inherits"]
    "Consolidated_Bioprocessing_Units" -> "Consolidated_Bioprocessing" [arrowhead=empty style=solid color="#2a6e2a" penwidth=1.5 label="inherits"]

    // =========================================================================
    // COMPOSITION inside Consolidated_Bioprocessing
    // =========================================================================
    "Consolidated_Bioprocessing" -> "Disc_Mill_Lynd"         [arrowhead=odiamond style=dashed color="#2a6e2a" label="auxiliary\nunit"]
    "Consolidated_Bioprocessing" -> "tmo_ParallelReaction"   [arrowhead=odiamond style=dashed color="#2a6e2a" label="loss /\nsolubilization /\nfermentation"]
    "Consolidated_Bioprocessing" -> "tmo_Reaction"           [arrowhead=odiamond style=dashed color="#2a6e2a" label="CSL_to\n_constituents"]

    "cbp_mod_module" -> "Consolidated_Bioprocessing_Units" [
        label="instantiates\nR337"
        style=dashed color="#1a237e" penwidth=1.5
    ]
    "cbp_mod_module" -> "gsa_module" [
        label="calls Construct_Model_At_Scales\nRun_simulation  Run_Morris\n(__main__ only)"
        style=dashed color="#1a237e" penwidth=1.5
    ]
    "cbp_mod_module" -> "cbp_mod_result" [
        label="returns"
        color="#1a237e" penwidth=2
    ]

    "cbp_etj_module" -> "cbp_mod_module" [
        label="calls Build_Flowsheet()"
        style=dashed color="#0d47a1" penwidth=1.5
    ]
    "cbp_etj_module" -> "gsa_saf_module" [
        label="calls Construct_Model_At_Scales_SAF\nRun_simulation_SAF  Run_Morris_SAF\n(__main__ only)"
        style=dashed color="#0d47a1" penwidth=1.5
    ]
    "cbp_etj_module" -> "cbp_etj_result" [
        label="returns"
        color="#0d47a1" penwidth=2
    ]

    "gsa_module"     -> "bst_Model"  [label="creates" style=dashed color="#b07a00"]
    "gsa_module"     -> "bst_Metric" [label="creates" style=dashed color="#b07a00"]
    "gsa_saf_module" -> "bst_Model"  [label="creates" style=dashed color="#880e4f"]
    "gsa_saf_module" -> "bst_Metric" [label="creates" style=dashed color="#880e4f"]

    "gsa_saf_module" -> "Consolidated_Bioprocessing" [
        label="_normalize_conversions\non R337.solubilization\nand R337.fermentation"
        style=dotted color="#880e4f"
    ]
}
"""

UNIFIED_UML = r"""// CBP+ETJ Biorefinery — Module Dependency Overview
// Render:
//   dot -Tsvg unified_uml.dot -o unified_uml.svg
//   dot -Tpng -Gdpi=150 unified_uml.dot -o unified_uml.png

digraph module_overview {
    rankdir=TB
    bgcolor=white
    fontname="Helvetica"
    graph [
        nodesep=1.4
        ranksep=1.1
        margin="0.8,0.7"
        splines=spline
        label="CBP+ETJ Biorefinery — Module Dependency Overview"
        labelloc=t
        labeljust=c
        fontsize=17
        fontname="Helvetica-Bold"
    ]
    node [
        shape=box
        style="rounded,filled"
        fontname="Helvetica"
        fontsize=12
        margin="0.45,0.25"
        penwidth=2.0
    ]
    edge [
        fontname="Helvetica"
        fontsize=9.5
        penwidth=1.4
    ]

    cbp_etj [
        label="cbp_etj_biorefinery.py\n«orchestrator»"
        fillcolor="#c8e6e0"
        color="#2e7d74"
        fontname="Helvetica-Bold"
        fontsize=13
    ]
    cbp_mod [
        label="CBP_Modified_Biorefinery.py\n«CBP flowsheet builder»"
        fillcolor="#c8e6e0"
        color="#2e7d74"
    ]
    gsa_saf [
        label="gsa_saf.py\n«SAF global sensitivity analysis»"
        fillcolor="#c8e6e0"
        color="#2e7d74"
    ]
    cbp_rx [
        label="cbp_reactor.py\n«reactor class definitions»"
        fillcolor="#c8e6e0"
        color="#2e7d74"
    ]
    gsa [
        label="gsa.py\n«ethanol global sensitivity analysis»"
        fillcolor="#c8e6e0"
        color="#2e7d74"
    ]

    {rank=source; cbp_etj}
    {rank=same;   cbp_mod; gsa_saf}
    {rank=same;   cbp_rx;  gsa}

    cbp_etj -> cbp_mod [label="calls Build_Flowsheet()"]
    cbp_etj -> gsa_saf [label="calls Run_simulation_SAF\nRun_Morris_SAF  (in __main__)"]
    cbp_mod -> cbp_rx  [label="imports & instantiates\nConsolidated_Bioprocessing_Units\n(as R337)"]
    cbp_mod -> gsa     [label="calls Construct_Model_At_Scales\nRun_simulation  Run_Morris  (in __main__)"]
    gsa_saf -> cbp_rx  [
        label="_normalize_conversions on\nR337.solubilization & R337.fermentation"
        style=dashed
        color="#666666"
        fontcolor="#444444"
    ]
}
"""

# Maps relative path (from HERE) → dot source string
DOT_SOURCES: dict[str, str] = {
    "classes_cbp_etj.dot":       CLASSES_CBP_ETJ,
    "classes_cbp_modified.dot":  CLASSES_CBP_MODIFIED,
    "classes_combined.dot":      CLASSES_COMBINED,
    "uml/unified_uml.dot":       UNIFIED_UML,
}


# ─────────────────────────────────────────────────────────────────────────────
# Rendering helpers
# ─────────────────────────────────────────────────────────────────────────────

def _dot_available() -> bool:
    try:
        subprocess.run(["dot", "-V"], capture_output=True, check=True)
        return True
    except (FileNotFoundError, subprocess.CalledProcessError):
        return False


def render_dot(dot_path: Path, dpi: int = 150) -> None:
    """Render *dot_path* to .svg and .png at *dpi*."""
    if not dot_path.exists():
        print(f"  SKIP  {dot_path.name}  (file not found)")
        return
    svg = dot_path.with_suffix(".svg")
    png = dot_path.with_suffix(".png")
    try:
        r_svg = subprocess.run(
            ["dot", "-Tsvg", str(dot_path), "-o", str(svg)],
            capture_output=True, text=True, check=True,
        )
        r_png = subprocess.run(
            ["dot", "-Tpng", f"-Gdpi={dpi}", str(dot_path), "-o", str(png)],
            capture_output=True, text=True, check=True,
        )
        warnings = (r_svg.stderr + r_png.stderr).strip()
        tag = "WARN" if warnings else "OK  "
        size_svg = svg.stat().st_size // 1024
        size_png = png.stat().st_size // 1024
        print(f"  {tag}  {dot_path.name:<48}  svg={size_svg:>4}K  png={size_png:>4}K")
        if warnings:
            for line in warnings.splitlines():
                print(f"        {line}")
    except subprocess.CalledProcessError as exc:
        print(f"  ERR   {dot_path.name}: {exc.stderr.strip()}")


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--render-only", action="store_true",
                        help="Skip writing embedded dot files; render existing files only.")
    parser.add_argument("--dpi", type=int, default=150,
                        help="Output PNG resolution in DPI (default: 150).")
    args = parser.parse_args()

    if not _dot_available():
        sys.exit("ERROR: 'dot' not found.\n"
                 "  macOS:  brew install graphviz\n"
                 "  Linux:  sudo apt install graphviz\n"
                 "  Windows: https://graphviz.org/download/")

    UML_DIR.mkdir(exist_ok=True)

    # ── Step 1: write embedded dot sources ───────────────────────────────────
    if not args.render_only:
        print("=== Writing embedded dot sources ===")
        for rel, content in DOT_SOURCES.items():
            out = HERE / rel
            out.write_text(content, encoding="utf-8")
            print(f"  WR    {rel}")

    # ── Step 2: render everything found on disk ───────────────────────────────
    print(f"\n=== Rendering  (DPI={args.dpi}) ===")

    print("\n  -- Cornstover-level diagrams --")
    for dot in sorted(HERE.glob("*.dot")):
        render_dot(dot, dpi=args.dpi)

    print("\n  -- uml/ diagrams --")
    for dot in sorted(UML_DIR.glob("*.dot")):
        render_dot(dot, dpi=args.dpi)

    print("\nDone.")


if __name__ == "__main__":
    main()
