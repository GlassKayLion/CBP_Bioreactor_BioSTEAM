#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cbp_etj_biorefinery.py
======================
Integrated CBP + Alcohol-to-Jet biorefinery.

Combines the consolidated bioprocessing (CBP) corn stover ethanol system
with the Hafi ETJ (Ethanol-to-Jet) system, constructing shared facilities
(wastewater treatment, boiler/turbogenerator, cooling water, etc.) after
both process systems are built.

Workflow attribution
--------------------
The pattern of building process systems first and then appending shared
facilities is adapted directly from the BioSTEAM biorefineries package:
  Cortes-Peña, Y., Kumar, D., Singh, V. & Guest, J. S. BioSTEAM: A Fast
  and Flexible Platform for the Design, Simulation, and Techno-Economic
  Analysis of Biorefineries under Uncertainty. ACS Sustainable Chem. Eng.
  8, 3302–3310 (2020). https://doi.org/10.1021/acssuschemeng.9b07040
  GitHub: https://github.com/BioSTEAMDevelopmentGroup/Bioindustrial-Park

System topology
---------------
  cornstover
      │
  [U101] Size reduction
      │
  [R337] CBP reactor (C. thermocellum)
      │ outs[0] → beer to distillation
      │ outs[1] → vent gas
      │
  [Area 400] Distillation / ethanol recovery
      │
  [Splitter_ETJ] splits recovered ethanol:
      │  outs[0] → ethanol_product (denaturant blend)
      │  outs[1] → etj_feed (ETJ system inlet)
      │
  [ETJ system] Ethanol-to-Jet (Hafi / Wadgama)
      │  etj_waste_gases → BT ins[1]
      │  s98 (dehydration bottoms) ─┐
      │  brine (RO reject)          ├→ [M_ETJ_WWT] → WWTC (additional inlet)
      │
  [WWTC]  Wastewater treatment
            ← CBP wastewater (NREL template internal connections)
            ← ETJ wastewater via H602 (WW_cooler aggregates all ETJ WW:
               flash_1 bottoms + D201 bottoms + D202 bottoms → WW_mixer → H602)
  [BT]    Boiler/turbogenerator ← lignin-rich solids + etj_waste_gases
  [CWP/CT/PWC/ADP/CIP]  Utilities

Notes
-----
- Facilities are constructed AFTER both process systems, following the
  biorefineries package pattern (Cortes-Peña et al., 2020).
- Wastewater: WWTC inlet connections are handled internally by the NREL
  cellulosic ethanol template. F.H602.outs[0] is the CBP wastewater
  stream but must NOT be manually assigned before simulate() — it has
  no flow until the CBP system runs. The template wires WWTC correctly.
- BT.ins[1] = etj_waste_gases per project specification.
- InfeasibleRegion on CSL/DAP avoided by connecting storage units with
  realistic flows BEFORE simulate(), not placeholder-large values.
- CEPCI is reset to 800 immediately after load_process_settings() because
  that function internally resets bst.CE to 525.4 (NREL 2007 basis [2]).
- Inflation: all NREL template stream prices are in 2007 USD (Humbird [2]
  basis). The general PPI multiplier (WPU0613 [6]) is applied only to
  NREL-originated streams. ETJ system streams carry their own price basis
  and are excluded from the inflation loop.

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
[6]  U.S. Bureau of Labor Statistics. WPU0613: PPI Basic Inorganic
     Chemicals. FRED (2026).
[7]  U.S. Bureau of Labor Statistics. PCU325193325193: PPI Ethyl Alcohol
     Manufacturing. FRED (2026).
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
# Resolves module locations robustly regardless of working directory.
#
# Confirmed directory layout (from Finder screenshot):
#   Lee Lynd 2017 Validation Case Studies/      ← SAF_ROOT (top level)
#     ATJ/                                      ← contains atj_saf package
#       atj_saf/                                ← has __init__.py
#         atj_bst/                              ← has __init__.py
#           etj_no_facilities.py               ← the function we import
#     CBP_Bioreactor_BioSTEAM/
#       CBP_Biorefinery/                        ← has cbp_reactor.py (sentinel)
#         gsa_saf.py
#         cbp_reactor.py
#         Cellulosic_Ethanol_BioSTEAM/
#         Biorefinery grouped by feedstock choice/
#           Cornstover/                         ← this file may live here
#
# Strategy:
#   1. Walk upward to find CBP_Biorefinery/ via sentinel cbp_reactor.py
#   2. Walk upward to find ATJ/ via sentinel atj_saf/ (the package folder)
#   3. Add CBP_Biorefinery/ and ATJ/ to sys.path
#
# Correct import after bootstrap:
#   from atj_saf.atj_bst.etj_no_facilities import create_etj_system_no_facilities
# ---------------------------------------------------------------------------
import sys
from pathlib import Path


def _find_ancestor_with_file(start: Path, sentinel: str) -> Path:
    """Walk upward until a directory containing sentinel file/dir is found."""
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


_HERE = Path(__file__).resolve().parent

# CBP_Biorefinery/ — ancestor containing cbp_reactor.py
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')

# ATJ/ — ancestor containing atj_saf/ package (one level above CBP_Bioreactor_BioSTEAM/)
# atj_saf/ is a subfolder of ATJ/, so we search for the ATJ folder by
# looking for a directory that contains atj_saf/ as a child.
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ')  # finds SAF_ROOT
_ATJ_ROOT = _ATJ_ROOT / 'ATJ'  # step into the ATJ folder itself

for _p in [str(_CBP_BIOREFINERY), str(_ATJ_ROOT)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Output directory: CBP_Biorefinery/Output/CBP_ETJ/
_OUTPUT_DIR = _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ'

print("--- Path bootstrap ---")
print(f"  CBP_Biorefinery : {_CBP_BIOREFINERY}")
print(f"  ATJ root        : {_ATJ_ROOT}")
print(f"  Output dir      : {_OUTPUT_DIR}")
print("----------------------")

import biosteam as bst
import thermosteam as tmo
from biosteam import main_flowsheet as F
from atj_saf.atj_bst.cellulosic_tea_etj import create_cellulosic_ethanol_tea as create_etj_tea

# chemicals_new provides the extended chemical property package including
# C. thermocellum exchange products added beyond the Humbird [2] basis.
from Cellulosic_Ethanol_BioSTEAM import chemicals_new

# ETJ system (no-facilities variant — shared facilities come from the
# pre-compiled CBP system returned by Build_Flowsheet())
from atj_saf.atj_bst.etj_no_facilities import create_etj_system_no_facilities

import pandas as pd

__all__ = ('build_integrated_biorefinery',)

# ---------------------------------------------------------------------------
# Constants
# ── Morris-only entry point ──────────────────────────────────────────────
# Skips LHS Monte Carlo entirely. Builds the integrated system, constructs
# the BioSTEAM Model, then runs Morris OAT screening only.
# Use this after a completed LHS run to get µ*/σ without re-running 10k samples.
# SAF Visualization
# ---------------------------------------------------------------------------
# ATJ-SPK SAF density per ASTM D7566 Annex A5 midpoint
SAF_density_kgL  = 0.755  
liter_per_gallon = 3.78541        # L/gal
SAF_density_kggal = SAF_density_kgL * liter_per_gallon  # kg/gal ≈ 2.858


def Visualization_SAF(model, name, output_dir=None):
    """
    Generate KDE uncertainty plots and Spearman sensitivity analysis
    for the integrated CBP + ETJ biorefinery, with SAF as the primary
    product metric instead of ethanol.

    Produces:
      - IRR CDF and PDF
      - Minimum SAF Selling Price (MSSP) CDF and PDF
      - Payback period CDF and PDF
      - Spearman rank correlation tornado plot for IRR

    Parameters
    ----------
    model : bst.Model
        BioSTEAM uncertainty model after running Monte Carlo.
    name : str
        Run identifier appended to all output filenames.
    output_dir : str
        Directory for output files. Created if it does not exist.
    """
    import os
    import matplotlib.pyplot as plt
    import seaborn as sns
    import matplotlib.ticker as tk

    if output_dir is None:
        output_dir = str(_OUTPUT_DIR)
    os.makedirs(output_dir, exist_ok=True)

    df2 = model.table

    # ------------------------------------------------------------------
    # Save raw Monte Carlo table and summary statistics
    # ------------------------------------------------------------------
    df2.describe().to_excel(
        f"{output_dir}/Description_CBP_ETJ_SAF_CEPCI_elec_feedstock_{name}.xlsx"
    )
    df2.to_excel(
        f"{output_dir}/Uncertainty_CBP_ETJ_SAF_CEPCI_elec_feedstock_{name}.xlsx"
    )

    # ------------------------------------------------------------------
    # Conditional Value at Risk (CVaR) — worst 5% of outcomes
    # Using 2000-sample convention from original ethanol visualization.
    # ------------------------------------------------------------------
    n = len(df2)
    tail = int(n * 0.05)   # 5% tail = 100 samples at n=2000

    mssp_col = ('-', 'Minimum SAF selling price [USD/Gal]')
    pbp_col  = ('-', 'Payback period [yr]')
    irr_col  = ('-', 'Internal rate of return [%]')

    # MSSP CVaR: mean of highest-cost 5%
    if mssp_col in df2.columns:
        cvar_mssp = df2.sort_values(by=mssp_col)
        MSSP_CVaR = cvar_mssp[mssp_col].iloc[n - tail:].mean()
        print(f"  MSSP CVaR (worst 5%): ${MSSP_CVaR:.3f}/gal SAF")

    # PBP CVaR: mean of longest 5% payback periods
    if pbp_col in df2.columns:
        cvar_pbp = df2.sort_values(by=pbp_col)
        PBP_CVaR    = cvar_pbp[pbp_col].iloc[n - tail:].mean()
        PBP_5_best  = cvar_pbp[pbp_col].iloc[:tail].mean()
        print(f"  PBP  CVaR (worst 5%): {PBP_CVaR:.2f} yr")
        print(f"  PBP  best 5%:         {PBP_5_best:.2f} yr")

    # ------------------------------------------------------------------
    # Helper: save and clear figure
    # ------------------------------------------------------------------
    def _save(path):
        plt.tight_layout()
        plt.savefig(path, dpi=150, bbox_inches='tight')
        plt.show()
        plt.close()

    # ------------------------------------------------------------------
    # IRR — CDF
    # ------------------------------------------------------------------
    if irr_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=irr_col, fill=True, cumulative=True, ax=ax)
        ax.xaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Internal rate of return (%)")
        ax.set_ylabel("Probability ≤ IRR")
        ax.set_title("IRR — Cumulative Distribution")
        _save(f"{output_dir}/kde_IRR_CDF_CBP_ETJ_{name}.png")

        # IRR — PDF
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=irr_col, fill=True, cumulative=False, ax=ax)
        ax.xaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Internal rate of return (%)")
        ax.set_ylabel("Probability density")
        ax.set_title("IRR — Probability Density")
        _save(f"{output_dir}/kde_IRR_PDF_CBP_ETJ_{name}.png")

    # ------------------------------------------------------------------
    # Minimum SAF Selling Price — PDF
    # ------------------------------------------------------------------
    if mssp_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=mssp_col, fill=True, ax=ax)
        ax.set_xlabel("Minimum SAF selling price (USD/gal)")
        ax.set_ylabel("Probability density")
        ax.set_title("MSSP — Probability Density")
        _save(f"{output_dir}/kde_MSSP_PDF_CBP_ETJ_{name}.png")

        # MSSP — CDF
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=mssp_col, fill=True, cumulative=True, ax=ax)
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Minimum SAF selling price (USD/gal)")
        ax.set_ylabel("Probability ≤ MSSP")
        ax.set_title("MSSP — Cumulative Distribution")
        _save(f"{output_dir}/kde_MSSP_CDF_CBP_ETJ_{name}.png")

    # ------------------------------------------------------------------
    # Payback period — CDF
    # ------------------------------------------------------------------
    if pbp_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=pbp_col, fill=True, cumulative=True, ax=ax)
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Payback period (yr)")
        ax.set_ylabel("Probability ≤ PBP")
        ax.set_title("Payback Period — Cumulative Distribution")
        _save(f"{output_dir}/kde_PBP_CDF_CBP_ETJ_{name}.png")

        # PBP — PDF
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=pbp_col, fill=True, ax=ax)
        ax.set_xlabel("Payback period (yr)")
        ax.set_ylabel("Probability density")
        ax.set_title("Payback Period — Probability Density")
        _save(f"{output_dir}/kde_PBP_PDF_CBP_ETJ_{name}.png")

    # ------------------------------------------------------------------
    # Spearman rank correlations
    # ------------------------------------------------------------------
    df_rho, df_p = model.spearman_r(filter="omit nan")

    print(f"\n  Model table shape:  {model.table.shape}")
    print(f"  Non-null values:    {model.table.notna().sum().sum()}")

    if pbp_col in df_rho.columns:
        print(f"\n  Spearman ρ — Payback period:\n{df_rho[pbp_col]}")

    df_rho.to_excel(
        f"{output_dir}/Spearman_RHO_CBP_ETJ_SAF_{name}.xlsx"
    )

    # Tornado plot for IRR
    if irr_col in df_rho.columns:
        fig, ax = plt.subplots(figsize=(8, max(4, len(model.parameters) * 0.35)))
        bst.plots.plot_spearman_1d(
            df_rho[irr_col],
            index=[q.describe() for q in model.parameters],
            name='Internal rate of return (%)',
            ax=ax,
        )
        ax.set_title("Spearman Correlation — IRR\nCBP + ETJ Biorefinery")
        _save(f"{output_dir}/Spearman_IRR_tornado_CBP_ETJ_{name}.png")

    # Tornado plot for MSSP if available
    if mssp_col in df_rho.columns:
        fig, ax = plt.subplots(figsize=(8, max(4, len(model.parameters) * 0.35)))
        bst.plots.plot_spearman_1d(
            df_rho[mssp_col],
            index=[q.describe() for q in model.parameters],
            name='Minimum SAF selling price (USD/gal)',
            ax=ax,
        )
        ax.set_title("Spearman Correlation — MSSP\nCBP + ETJ Biorefinery")
        _save(f"{output_dir}/Spearman_MSSP_tornado_CBP_ETJ_{name}.png")


# ---------------------------------------------------------------------------
# Convenience runner
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    from gsa_saf import Construct_Model_At_Scales_SAF, Run_Morris_SAF

    result         = build_integrated_biorefinery()
    integrated_sys = result['sys']
    tea            = result['tea']
    FE             = result['F']
    baseline       = result['baseline']
    SAF_stream     = result['SAF_stream']
    MSSP_gal       = result['MSSP_gal']
    areas          = result['areas']

    # Baseline print
    total_SAF_gal = (
        SAF_stream.F_mass / SAF_density_kggal * operating_hours / 1e6
    )
    print(f"\nAnnual SAF production:  {total_SAF_gal:.3f} MM gal/yr")
    print(f"TCI:   ${tea.TCI/1e6:.1f} MM")
    SAF_stream.price = MSSP_gal / SAF_density_kggal
    print(f"IRR at MSSP:   {tea.solve_IRR()*100:.2f}%")
    print(f"MSSP:  ${MSSP_gal:.3f}/gal SAF")

    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Build Model (required for Morris — no LHS evaluation)
    # ------------------------------------------------------------------
    models = Construct_Model_At_Scales_SAF(
        [10], integrated_sys, FE, tea, baseline, feedstock_name='cornstover'
    )

    # ------------------------------------------------------------------
    # Morris OAT Screening only
    # ------------------------------------------------------------------
    print("\n" + "="*60)
    print("Morris OAT Screening — non-linearity and interaction effects")
    print("="*60)

    for countvar, model in enumerate(models):
        problem = model.problem()
        print(f"\n  Running Morris screening (scale {countvar}) ...")
        morris_results = Run_Morris_SAF(model, problem, num_iterations=100)

        # µ*/σ plot
        try:
            import matplotlib.pyplot as plt
            import numpy as np
            fig, ax = plt.subplots(figsize=(8, 7))
            mu_star = morris_results['mu_star'].values if 'mu_star' in morris_results.columns else morris_results['µ*'].values
            sigma   = morris_results['sigma'].values   if 'sigma'   in morris_results.columns else morris_results['σ'].values
            names   = morris_results['Feature'].values

            ax.scatter(mu_star, sigma, alpha=0.6, s=30, color='steelblue')

            # Label top 15 by µ*
            top_idx = np.argsort(mu_star)[-15:]
            for i in top_idx:
                ax.annotate(
                    names[i], (mu_star[i], sigma[i]),
                    fontsize=6.5, xytext=(4, 2), textcoords='offset points',
                )

            lim = max(mu_star.max(), sigma.max()) * 1.05
            ax.plot([0, lim], [0, lim], 'k--', lw=0.8, alpha=0.5,
                    label='sigma = mu* (linear boundary)')
            ax.set_xlabel('mu* (mean absolute elementary effect)', fontsize=10)
            ax.set_ylabel('sigma (std of elementary effects)', fontsize=10)
            ax.set_title(
                'Morris Screening — mu* vs sigma\nCBP + ETJ Biorefinery (scale ' + str(countvar) + ')',
                fontsize=11
            )
            ax.legend(fontsize=8)
            plt.tight_layout()
            morris_plot_path = str(
                _OUTPUT_DIR / f'Morris_mustar_sigma_CBP_ETJ_{countvar}.png'
            )
            plt.savefig(morris_plot_path, dpi=150, bbox_inches='tight')
            plt.close()
            print(f"  Morris mu*/sigma plot saved: {morris_plot_path}")
        except Exception as e:
            print(f"  WARNING: Morris plot failed — {e}")
