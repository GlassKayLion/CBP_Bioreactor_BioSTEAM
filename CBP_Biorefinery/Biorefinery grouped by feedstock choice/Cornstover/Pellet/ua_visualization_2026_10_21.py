#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ua_visualization_2026_10_21.py
==============================
The project's EXISTING UA visualization functions, used unchanged by
ua_runner_2026_10_21.py. Each function body below is a verbatim copy
(extracted mechanically with ast.get_source_segment on 2026-10-22) of:

  Visualization      <- Cornstover/Pellet/ethanol_only_uncertainty_cornstover_kubis_wwt_fork.py, lines 836-1004
                        (ethanol MESP / IRR / payback: KDE PDF+CDF, CVaR, Spearman tornados,
                         Description_/Uncertainty_/Spearman_RHO_ workbooks)
  Visualization_SAF  <- Cornstover/cbp_etj_biorefinery_cornstover.py, lines 1007-1187
                        (MSSP / IRR / payback, same outputs with the CBP_ETJ_past_SAF names that
                         Output/fig3_gsa_tornado*.py and Output/fig5_mssp_kde_overlay*.py read)

They are copied rather than imported because importing those two modules runs
their own builds / sys.path set-up and compatibility patches. The only things
added here are the module globals the functions use (``bst`` and a default
``_OUTPUT_DIR``; the runner always passes ``output_dir``).

The functions expect these metric columns, which the runner registers:
  ('-', 'Ethanol MESP [USD/gal]') or ('-', 'Minimum SAF selling price [USD/Gal]'),
  ('-', 'Internal rate of return [%]')  (stored as a 0-1 fraction; the plots use PercentFormatter(1)),
  ('-', 'Payback period [yr]').
"""
from pathlib import Path

import biosteam as bst  # noqa: F401  (used by the copied functions: bst.plots.plot_spearman_1d)

_OUTPUT_DIR = Path('.')

# ---- verbatim from Pellet/ethanol_only_uncertainty_cornstover_kubis_wwt_fork.py, lines 836-1004 ----
def Visualization(model, name, output_dir=None):
    """
    Generate KDE uncertainty plots and Spearman sensitivity analysis for
    the corn stover ethanol-only Kubis-basis system (WWT-fork + Tier B
    configuration). Unchanged from ethanol_only_uncertainty_cornstover.py
    other than the default ``name`` tag, to keep filenames distinct from
    the original script's own output.

    Produces:
      - Ethanol MESP CDF and PDF
      - IRR CDF and PDF
      - Payback period CDF and PDF
      - Spearman rank correlation tornado plot for each of the three KPIs

    Parameters
    ----------
    model : bst.Model
        BioSTEAM uncertainty model after running model.evaluate().
    name : str
        Run identifier appended to all output filenames.
    output_dir : str, optional
        Directory for output files. Defaults to _OUTPUT_DIR (created if
        it does not exist).
    """
    import os
    import matplotlib.pyplot as plt
    import seaborn as sns
    import matplotlib.ticker as tk

    if output_dir is None:
        output_dir = str(_OUTPUT_DIR)
    os.makedirs(output_dir, exist_ok=True)

    df2 = model.table

    def safe_describe(q):
        try:
            return q.describe()
        except TypeError:
            return f"{q.name} [{q.units}]"

    # ------------------------------------------------------------------
    # Save raw Monte Carlo table and summary statistics (redundant with
    # run_uncertainty_analysis()'s own saves above, but kept for parity
    # with Visualization_SAF()'s self-contained behavior -- harmless to
    # write twice, and keeps this function usable standalone).
    # ------------------------------------------------------------------
    df2.describe().to_excel(
        f"{output_dir}/Description_ethanol_only_kubis_{name}.xlsx"
    )
    df2.to_excel(
        f"{output_dir}/Uncertainty_ethanol_only_kubis_{name}.xlsx"
    )

    # ------------------------------------------------------------------
    # Conditional Value at Risk (CVaR) -- worst 5% of outcomes, same
    # convention as Visualization_SAF().
    # ------------------------------------------------------------------
    n = len(df2)
    tail = int(n * 0.05)

    mesp_col = ('-', 'Ethanol MESP [USD/gal]')
    irr_col = ('-', 'Internal rate of return [%]')
    pbp_col = ('-', 'Payback period [yr]')

    if mesp_col in df2.columns:
        cvar_mesp = df2.sort_values(by=mesp_col)
        MESP_CVaR = cvar_mesp[mesp_col].iloc[n - tail:].mean()
        print(f"  Ethanol MESP CVaR (worst 5%): ${MESP_CVaR:.3f}/gal")

    if pbp_col in df2.columns:
        cvar_pbp = df2.sort_values(by=pbp_col)
        PBP_CVaR = cvar_pbp[pbp_col].iloc[n - tail:].mean()
        PBP_5_best = cvar_pbp[pbp_col].iloc[:tail].mean()
        print(f"  PBP CVaR (worst 5%): {PBP_CVaR:.2f} yr")
        print(f"  PBP best 5%:         {PBP_5_best:.2f} yr")

    def _save(path):
        plt.tight_layout()
        plt.savefig(path, dpi=150, bbox_inches='tight')
        plt.close()

    # ------------------------------------------------------------------
    # Ethanol MESP -- PDF and CDF
    # ------------------------------------------------------------------
    if mesp_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=mesp_col, fill=True, ax=ax)
        ax.set_xlabel("Ethanol MESP (USD/gal)")
        ax.set_ylabel("Probability density")
        ax.set_title("Ethanol MESP — Probability Density")
        _save(f"{output_dir}/kde_MESP_PDF_ethanol_only_{name}.png")

        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=mesp_col, fill=True, cumulative=True, ax=ax)
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Ethanol MESP (USD/gal)")
        ax.set_ylabel("Probability ≤ MESP")
        ax.set_title("Ethanol MESP — Cumulative Distribution")
        _save(f"{output_dir}/kde_MESP_CDF_ethanol_only_{name}.png")

    # ------------------------------------------------------------------
    # IRR -- CDF and PDF
    # ------------------------------------------------------------------
    if irr_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=irr_col, fill=True, cumulative=True, ax=ax)
        ax.xaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Internal rate of return (%)")
        ax.set_ylabel("Probability ≤ IRR")
        ax.set_title("IRR — Cumulative Distribution")
        _save(f"{output_dir}/kde_IRR_CDF_ethanol_only_{name}.png")

        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=irr_col, fill=True, cumulative=False, ax=ax)
        ax.xaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Internal rate of return (%)")
        ax.set_ylabel("Probability density")
        ax.set_title("IRR — Probability Density")
        _save(f"{output_dir}/kde_IRR_PDF_ethanol_only_{name}.png")

    # ------------------------------------------------------------------
    # Payback period -- CDF and PDF
    # ------------------------------------------------------------------
    if pbp_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=pbp_col, fill=True, cumulative=True, ax=ax)
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Payback period (yr)")
        ax.set_ylabel("Probability ≤ PBP")
        ax.set_title("Payback Period — Cumulative Distribution")
        _save(f"{output_dir}/kde_PBP_CDF_ethanol_only_{name}.png")

        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=pbp_col, fill=True, ax=ax)
        ax.set_xlabel("Payback period (yr)")
        ax.set_ylabel("Probability density")
        ax.set_title("Payback Period — Probability Density")
        _save(f"{output_dir}/kde_PBP_PDF_ethanol_only_{name}.png")

    # ------------------------------------------------------------------
    # Spearman rank correlations -- tornado plot per KPI
    # ------------------------------------------------------------------
    df_rho, df_p = model.spearman_r(filter="omit nan")

    print(f"\n  Model table shape:  {model.table.shape}")
    print(f"  Non-null values:    {model.table.notna().sum().sum()}")

    df_rho.to_excel(f"{output_dir}/Spearman_RHO_ethanol_only_{name}.xlsx")

    for col, label, fname in (
        (mesp_col, 'Ethanol MESP (USD/gal)', 'MESP'),
        (irr_col, 'Internal rate of return (%)', 'IRR'),
        (pbp_col, 'Payback period (yr)', 'PBP'),
    ):
        if col not in df_rho.columns:
            continue
        fig, ax = plt.subplots(figsize=(8, max(4, len(model.parameters) * 0.15)))
        bst.plots.plot_spearman_1d(
            df_rho[col],
            index=[safe_describe(q) for q in model.parameters],
            name=label,
            ax=ax,
            top=20,
        )
        ax.set_title(f"Spearman Correlation — {label}\n"
                      f"Corn Stover Ethanol-Only (Kubis basis, WWT fork)")
        _save(f"{output_dir}/Spearman_{fname}_tornado_ethanol_only_{name}.png")


# ---- verbatim from cbp_etj_biorefinery_cornstover.py, lines 1007-1187 ----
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
    def safe_describe(q):
        try:
            return q.describe()
        except TypeError:
            return f"{q.name} [{q.units}]"

    # ------------------------------------------------------------------
    # Save raw Monte Carlo table and summary statistics
    # ------------------------------------------------------------------
    df2.describe().to_excel(
        f"{output_dir}/Description_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_{name}.xlsx"
    )
    df2.to_excel(
        f"{output_dir}/Uncertainty_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_{name}.xlsx"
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
        _save(f"{output_dir}/kde_IRR_CDF_CBP_ETJ_past_{name}.png")

        # IRR — PDF
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=irr_col, fill=True, cumulative=False, ax=ax)
        ax.xaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Internal rate of return (%)")
        ax.set_ylabel("Probability density")
        ax.set_title("IRR — Probability Density")
        _save(f"{output_dir}/kde_IRR_PDF_CBP_ETJ_past_{name}.png")

    # ------------------------------------------------------------------
    # Minimum SAF Selling Price — PDF
    # ------------------------------------------------------------------
    if mssp_col in df2.columns:
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=mssp_col, fill=True, ax=ax)
        ax.set_xlabel("Minimum SAF selling price (USD/gal)")
        ax.set_ylabel("Probability density")
        ax.set_title("MJSP — Probability Density")
        _save(f"{output_dir}/kde_MJSP_PDF_CBP_ETJ_past_{name}.png")

        # MJSP — CDF
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=mssp_col, fill=True, cumulative=True, ax=ax)
        ax.yaxis.set_major_formatter(tk.PercentFormatter(1, decimals=0))
        ax.set_xlabel("Minimum SAF selling price (USD/gal)")
        ax.set_ylabel("Probability ≤ MJSP")
        ax.set_title("MJSP — Cumulative Distribution")
        _save(f"{output_dir}/kde_MJSP_CDF_CBP_ETJ_past_{name}.png")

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
        _save(f"{output_dir}/kde_PBP_CDF_CBP_ETJ_past_{name}.png")

        # PBP — PDF
        fig, ax = plt.subplots()
        sns.kdeplot(data=df2, x=pbp_col, fill=True, ax=ax)
        ax.set_xlabel("Payback period (yr)")
        ax.set_ylabel("Probability density")
        ax.set_title("Payback Period — Probability Density")
        _save(f"{output_dir}/kde_PBP_PDF_CBP_ETJ_past_{name}.png")

    # ------------------------------------------------------------------
    # Spearman rank correlations
    # ------------------------------------------------------------------
    df_rho, df_p = model.spearman_r(filter="omit nan")

    print(f"\n  Model table shape:  {model.table.shape}")
    print(f"  Non-null values:    {model.table.notna().sum().sum()}")

    if pbp_col in df_rho.columns:
        print(f"\n  Spearman ρ — Payback period:\n{df_rho[pbp_col]}")

    df_rho.to_excel(
        f"{output_dir}/Spearman_RHO_CBP_ETJ_past_SAF_{name}.xlsx"
    )

    # Tornado plot for IRR
    if irr_col in df_rho.columns:
        fig, ax = plt.subplots(figsize=(8, max(4, len(model.parameters) * 0.35)))
        bst.plots.plot_spearman_1d(
            df_rho[irr_col],
            index=[safe_describe(q) for q in model.parameters],
            name='Internal rate of return (%)',
            ax=ax,
        )
        ax.set_title("Spearman Correlation — IRR\nCBP + ETJ Biorefinery")
        _save(f"{output_dir}/Spearman_IRR_tornado_CBP_ETJ_past_{name}.png")

    # Tornado plot for MSSP if available
    if mssp_col in df_rho.columns:
        fig, ax = plt.subplots(figsize=(8, max(4, len(model.parameters) * 0.35)))
        bst.plots.plot_spearman_1d(
            df_rho[mssp_col],
            index=[safe_describe(q) for q in model.parameters],
            name='Minimum SAF selling price (USD/gal)',
            ax=ax,
        )
        ax.set_title("Spearman Correlation — MSSP\nCBP + ETJ Biorefinery")
        _save(f"{output_dir}/Spearman_MSSP_tornado_CBP_ETJ_past_{name}.png")
