#!/usr/bin/env python
# coding: utf-8
"""
CBP_Modified_Biorefinery_POET.py
================================
POET-retrofit variant of CBP_Modified_Biorefinery.py.

Differences from the canonical CBP_Modified_Biorefinery.py
----------------------------------------------------------
1. `Build_Flowsheet()` accepts the cornstover throughput, CBP-reactor max
   vessel volume, and number of reactors as parameters. The default
   throughput is the Lynd 2017 reference (104,000 kg/hr ≈ 2,000 dry MT/day);
   POET side-stream studies typically pass a smaller value (e.g. 20,833
   kg/hr ≈ 500 wet MT/day).
2. Excel output files are off by default (`save_outputs=False`). When
   enabled, filenames embed the scale and an optional parameter label so
   that POET runs do not overwrite the canonical Cornstover outputs.
3. The ethanol price is exposed as `ethanol_price_usd_per_kg` so the POET
   driver script can pass a single, consistent value (no $/gal vs $/kg
   ambiguity).
4. The CBP reactor's max vessel volume is hard-capped at 757 m³ (Humbird
   [2] 200,000 gal stainless fermenter) — enforced inside cbp_reactor_POET.

This module imports from `cbp_reactor_POET` instead of `cbp_reactor`.

References — see CBP_Modified_Biorefinery.py for full citation list.
"""

import sys
from pathlib import Path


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


# Walk up to CBP_Biorefinery/ so Cellulosic_Ethanol_BioSTEAM resolves.
# Also add this module's own folder so cbp_reactor_POET resolves regardless
# of who imported us.
_HERE = Path(__file__).resolve().parent
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
for _p in (str(_HERE), str(_CBP_BIOREFINERY)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import biosteam as bst
import thermosteam as tmo
import pandas as pd

import Cellulosic_Ethanol_BioSTEAM
from biorefineries.tea import create_cellulosic_ethanol_tea, cellulosic_ethanol_tea
from biorefineries import cellulosic
from biosteam import stream_kwargs

from cbp_reactor_POET import (
    make_consolidated_bioprocessing_units,
    HUMBIRD_MAX_VESSEL_M3,
)

# Default global settings — caller can override after import.
bst.settings.CEPCI = 800
bst.settings.electricity_price = 0.0813

feedstock_name = "cornstover"

# Ethanol PPI inflation (PCU325193 NAICS ethanol mfg): 2024/2007.
PCU_2024 = 191.877
PCU_2007 = 148.575

# Ethanol unit conversion: 0.789 kg/L × 3.78541 L/gal ≈ 2.987 kg/gal.
# Multiply a $/kg ethanol price by this to get $/gal (or divide $/gal by
# this to get $/kg).
ETOH_KG_PER_GAL = 0.789 * 3.78541

# Cellulosic ethanol selling price.
# Basis: Humbird et al. 2011 NREL/TP-5100-47764 — MESP = $2.15/gal in 2007
# USD. Inflated to 2024 USD via PCU325193 (PPI for Ethyl Alcohol
# Manufacturing, NAICS 325193): factor = PCU_2024 / PCU_2007 ≈ 1.291.
# Then converted gal → kg using ETOH_KG_PER_GAL.
DEFAULT_ETHANOL_PRICE_USD_PER_GAL = 2.15 * PCU_2024 / PCU_2007         # ≈ $2.776/gal (2024$)
DEFAULT_ETHANOL_PRICE_USD_PER_KG  = DEFAULT_ETHANOL_PRICE_USD_PER_GAL / ETOH_KG_PER_GAL  # ≈ $0.929/kg (2024$)

# WPU0613 (BLS Basic Inorganic Chemicals) PPI averages.
WPU_2024 = 345.7345
WPU_2007 = 185.9916667
WPU_2022 = 366.724


def _output_suffix(stover_kghr, scenario_label):
    """Generate a filename suffix that encodes scale and scenario."""
    parts = [f"stover{int(round(stover_kghr))}kghr"]
    if scenario_label:
        parts.append(str(scenario_label))
    return "_" + "_".join(parts)


def Build_Flowsheet(stover_kghr=104_000,
                    scenario_label='',
                    save_outputs=False,
                    output_dir=None,
                    ethanol_price_usd_per_kg=DEFAULT_ETHANOL_PRICE_USD_PER_KG,
                    cbp_max_vessel_m3=HUMBIRD_MAX_VESSEL_M3,
                    cbp_N_reactors=None,
                    cbp_tau_days=None,
                    cbp_T_K=None):
    """
    Build, simulate, and TEA the CBP cornstover ethanol flowsheet.

    Parameters
    ----------
    stover_kghr : float
        Cornstover wet feed rate [kg/hr]. Default 104,000 (Lynd 2017 Table S.1).
    scenario_label : str
        Short tag (e.g. 'base', 'target') embedded in output filenames.
    save_outputs : bool
        If True, write VOC / cost-breakdown / scale-performance workbooks
        with filenames suffixed by (stover_kghr, scenario_label) into
        `output_dir`. If False (default), no Excel files are written.
    output_dir : str | Path | None
        Directory for Excel output. Defaults to the current working directory
        when save_outputs=True.
    ethanol_price_usd_per_kg : float
        Sale price of the ethanol product stream, in 2024 USD per kg.
        Default is the PPI-inflated $0.67/gal (2007$) baseline.
    cbp_max_vessel_m3 : float
        Maximum CBP reactor vessel volume [m³]. Hard-capped at 757
        (Humbird [2], 200,000 gal).
    cbp_N_reactors : int or None
        Force N reactors. None → BioSTEAM auto-sizes.
    cbp_tau_days : float or None
        Override CBP batch residence time [days]. None → Lynd default (6).
    cbp_T_K : float or None
        Override CBP operating temperature [K]. None → 60 °C default.

    Returns
    -------
    (df, teA, flowsheet_sys, FE, baseline)
        Same signature as the canonical Build_Flowsheet().
    """
    import warnings as _warnings
    _ctx = _warnings.catch_warnings()
    _ctx.__enter__()
    # The Biorefinery factory and BioSTEAM's create_system() both re-register
    # several streams (cornstover, Feedstock_Sample, DAP_R337_in, CSL_R337_in,
    # water_for_solids_loading) during normal construction. The 'replaced in
    # registry' RuntimeWarnings are noise, not bugs — suppress only this
    # specific message while Build_Flowsheet runs.
    _warnings.filterwarnings(
        'ignore',
        message='.*has been replaced in registry.*',
        category=RuntimeWarning,
    )
    # ── Feedstock composition (Lynd 2017 Table S.1) ──────────────────────────
    cs = Cellulosic_Ethanol_BioSTEAM.Biorefinery("corn stover ethanol",
        feedstock_kwargs=stream_kwargs(
            'cornstover',
            Glucan=0.28856, Xylan=0.18248, Galactan=0.01232,
            Arabinan=0.0136, Mannan=0.0136, Lignin=0.13096,
            Acetate=0.01264, Protein=0.02048, Extract=0.06936,
            Ash=0.01896, Water=0.23704,
            total_flow=stover_kghr,
            units='kg/hr',
            price=70 / 907.15,
        ))

    chemicals = Cellulosic_Ethanol_BioSTEAM.chemicals_new.create_cellulosic_ethanol_chemicals()
    bst.settings.set_thermo(chemicals)

    cellulosic.load_process_settings()
    bst.settings.CEPCI = 800

    # Nutrient placeholders for R337's ins[1]/ins[2]. These are reassigned
    # to FE.CSL_storage.outs[0] / FE.DAP_storage.outs[0] further down, so
    # only the IDs matter for the BatchBioreactor constructor. Names are
    # distinct from 'DAP1'/'CSL1' which the cellulosic template already
    # registers (Cellulosic_Ethanol_BioSTEAM/.../cofermentation.py:47).
    DAP_R337 = bst.Stream('DAP_R337_in', DAP=600000, units='kg/hr')
    CSL_R337 = bst.Stream('CSL_R337_in', CSL=800000, units='kg/hr')

    feed = bst.Stream(
        ID='Feedstock_Sample',
        price=0.0516,
        total_flow=stover_kghr,
        units='kg/hr',
        Water=0.20215, Sucrose=0.00623, Extract=0.11846, Acetate=0.01464,
        Ash=0.03986, Lignin=0.12744, Protein=0.02507, Glucan=0.28302,
        Xylan=0.15788, Arabinan=0.01925, Mannan=0.00485, Galactan=0.00116,
    )

    water_for_solids_loading = bst.Stream(
        ID="water_for_solids_loading",
        price=0.00025353160151260924,
        total_flow=feed.get_flow('kg/hr')[0] * 4,
        T=55 + 273.15,
        units='kg/hr',
        Water=1,
    )

    # Build the parameterized CBP reactor class
    CBPClass = make_consolidated_bioprocessing_units(
        max_volume_m3=cbp_max_vessel_m3,
        N_reactors=cbp_N_reactors,
        tau_days=cbp_tau_days,
        T_K=cbp_T_K,
    )

    alright = CBPClass(
        ID='R337',
        ins=[feed.ID, DAP_R337.ID, CSL_R337.ID, water_for_solids_loading.ID],
    )
    alright.ins[0] = feed
    alright.ins[1] = DAP_R337
    alright.ins[2] = CSL_R337
    alright.ins[3] = water_for_solids_loading
    alright.simulate()

    F  = bst.main_flowsheet
    FE = F

    # Splice R337 into the NREL topology, drop Areas 200 & 300.
    FE.R337.ins[2] = FE.DAP_storage.outs[0]
    FE.D401.ins[1] = FE.R337.outs[0]
    FE.R337.ins[0] = FE.U101.outs[0]
    FE.R337.ins[1] = FE.CSL_storage.outs[0]
    FE.M401.ins[0] = FE.R337.outs[1]
    FE.M401.ins[1] = FE.D401.outs[1]

    for i in [FE.H2SO4_storage, FE.T201, FE.M201, FE.M203, FE.R201, FE.P201,
              FE.T202, FE.F201, FE.P201, FE.T201, FE.F201,
              FE.Ammonia_storage, FE.M204, FE.T203, FE.M205, FE.P202,
              FE.M301, FE.H301, FE.R301]:
        FE.remove_unit_and_associated_streams(i)

    FE.remove_unit_and_associated_streams(FE.S301)
    FE.remove_unit_and_associated_streams(FE.R302)
    FE.remove_unit_and_associated_streams(FE.M304)
    FE.remove_unit_and_associated_streams(FE.R303)
    FE.remove_unit_and_associated_streams(FE.T301)
    FE.remove_unit_and_associated_streams(FE.S302)

    FE.BT.natural_gas_price = 0.110
    FE.stream["cornstover"].price = 0.087  # placeholder; overwritten below

    # ── Inflate NREL template prices 2007$ → 2024$ via WPU0613 ─────────────
    for s in FE.stream:
        s.price *= WPU_2024 / WPU_2007

    # ── Standardized prices (overrides) ────────────────────────────────────
    FE.stream["ethanol"].price = ethanol_price_usd_per_kg
    FE.BT.natural_gas_price    = 0.110
    bst.settings.electricity_price = 0.0813
    FE.stream["cornstover"].price = 70 / 907.15 * WPU_2024 / WPU_2022

    baseline = FE.stream.cornstover.F_mass

    flowsheet_sys = FE.create_system('flowsheet_sys')
    flowsheet_sys.simulate()

    # ── TEA ────────────────────────────────────────────────────────────────
    teA = create_cellulosic_ethanol_tea(flowsheet_sys)
    Etoh_price = teA.solve_price(flowsheet_sys.products[2])
    total_gallons = FE.stream["ethanol"].F_mass / 789 * 264.172 * 8410 / 1e6

    flowsheet_sys.products[2].price = Etoh_price
    flowsheet_sys.simulate()
    teA = create_cellulosic_ethanol_tea(flowsheet_sys)
    Etoh_price = teA.solve_price(flowsheet_sys.products[2])  # 2024 USD/kg
    print(f"Ethanol MESP: ${Etoh_price * ETOH_KG_PER_GAL:.4f}/gal "
          f"(= ${Etoh_price:.4f}/kg, 2024 USD; "
          f"stover {stover_kghr:.0f} kg/hr, label='{scenario_label}')")

    df = pd.DataFrame(columns=[
        "Scale (MM Gallons of Etoh/year)",
        "Payback Period (years)",
        "Internal rate of return",
    ])

    if save_outputs:
        out_dir = Path(output_dir) if output_dir else Path.cwd()
        out_dir.mkdir(parents=True, exist_ok=True)
        suffix = _output_suffix(stover_kghr, scenario_label)

        from biorefineries.tea import voc_table
        df45 = voc_table([flowsheet_sys], ["ethanol"], unit="kg")
        foc = cellulosic_ethanol_tea.foc_table(teA)
        df45 = pd.concat([df45, foc], ignore_index=False)
        for j in range(len(df45["flowsheet_sys\n[MM$ / yr]"])):
            df45["flowsheet_sys\n[MM$ / yr]"].iloc[j] = float(
                df45["flowsheet_sys\n[MM$ / yr]"].iloc[j])
        a = list(df45["flowsheet_sys [MM$/yr]"].iloc[:-5] / total_gallons * 100)
        a.extend(list(df45["flowsheet_sys\n[MM$ / yr]"].iloc[-5:] / total_gallons * 100))
        df45["cents per gallon"] = a
        df45.to_excel(out_dir / f"VOC_CBP_POET{suffix}.xlsx")

        d = []
        D = 0
        teA._fill_depreciation_array(d, 2024, 30, teA.TDC)
        for i in range(len(d)):
            d[i] = d[i] / (30 * total_gallons * 1e6) * 100
            D += d[i]
        df46 = pd.concat([df45, pd.DataFrame({"cents per gallon": [D]},
                         index=["Depreciation"])], ignore_index=False, axis=1)
        df46.to_excel(out_dir / f"COST_BREAKDOWN_CBP_POET{suffix}.xlsx")

        df.to_excel(out_dir / f"Scale_performance_CBP_POET{suffix}.xlsx")

    teA.solve_IRR()
    _ctx.__exit__(None, None, None)
    return (df, teA, flowsheet_sys, FE, baseline)


if __name__ == "__main__":
    df, teA, sys_, FE, baseline = Build_Flowsheet(
        stover_kghr=20_833,
        scenario_label='poet_sidestream_base',
        save_outputs=True,
    )
