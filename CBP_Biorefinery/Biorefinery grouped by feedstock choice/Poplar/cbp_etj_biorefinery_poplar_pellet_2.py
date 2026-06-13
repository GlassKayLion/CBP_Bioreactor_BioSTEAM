#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cbp_etj_biorefinery_poplar_pellet.py
======================================
Integrated CBP + ETJ biorefinery (poplar, 2024$ basis) **with lignin pellet
co-product** — Lynd 2017 Case 4 (Advanced Case) scenario.

This file is the direct parallel of ``cbp_etj_biorefinery_poplar.py``.
It builds the baseline integrated biorefinery, then applies the pellet
scenario via ``apply_pellet_scenario()``, and proceeds to reporting,
sensitivity analysis, and the pellet-price breakeven sweep that was
identified as a Dr. Shi meeting deliverable (Session 2026-06-08).

Workflow
--------
1. Call ``build_integrated_biorefinery()`` (baseline, no pellets).
2. Call ``apply_pellet_scenario()`` to:
   - Mix S401 press cake + AD centrifuge cake into the pellet train feed.
   - Disconnect solid fuels from BT; swap boiler cost to Matche.com gas
     boiler basis (Lynd Case 4).
   - Build pellet train units (Dryer → Grinder → HammerMill → PelletMill
     → PelletCooler → Screen → Bagging).
   - Re-simulate the extended system and re-solve MSSP.
3. Report MSSP breakdown and co-product credits for the pellet scenario.
4. Run the pellet-price breakeven sweep (``pellet_breakeven_sweep``).
5. Optionally run Monte Carlo / Morris screening on the pellet scenario.

Output directory
----------------
All outputs go to::

    CBP_Biorefinery/Output/CBP_ETJ_IA_past_poplar_pellet/

(parallel to the baseline ``CBP_ETJ_IA_past_poplar/`` directory).

Pellet price constants
-----------------------
``PELLET_PRICE_2014 = 0.18 $/kg``  — Lynd 2017 direct ($180/Mg, 2014$).
``PELLET_PRICE_2024 = 0.331 $/kg`` — WPU0812 inflation-adjusted (2024$).

Run as script
-------------
::

    python cbp_etj_biorefinery_poplar_pellet.py

This executes the ``if __name__ == '__main__'`` block, which runs the full
baseline → pellet → sweep → GSA pipeline.

To run only the breakeven sweep (e.g. during debugging)::

    python -c "
    from cbp_etj_biorefinery_poplar import build_integrated_biorefinery
    from cbp_etj_biorefinery_poplar_pellet import run_pellet_scenario
    result = build_integrated_biorefinery()
    run_pellet_scenario(result, run_gsa=False)
    "

References
----------
Lynd et al. 2017 Case 4 (Advanced Case):
    Lynd, L. R. et al. Cellulosic ethanol: status and innovation.
    Current Opinion in Biotechnology 45, 202–211 (2017).
    SI Table S.2; Case4_advanced_case.xlsm CAPEX sheet.

Sultana et al. 2010 (pellet equipment costs):
    Sultana, A. et al. A review of production of waste-based pellets.
    Bioresour. Technol. 101, 5609–5621 (2010).
"""

# ---------------------------------------------------------------------------
# Path bootstrap (identical strategy to cbp_etj_biorefinery_poplar.py)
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

_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ')
_ATJ_ROOT = _ATJ_ROOT / 'ATJ'

for _p in [str(_CBP_BIOREFINERY), str(_ATJ_ROOT)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Pellet scenario output goes to a *separate* directory from the baseline,
# so the two sets of outputs never clobber each other.
_OUTPUT_DIR = _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_IA_past_poplar_pellet'

print("--- Path bootstrap (pellet scenario) ---")
print(f"  CBP_Biorefinery : {_CBP_BIOREFINERY}")
print(f"  ATJ root        : {_ATJ_ROOT}")
print(f"  Output dir      : {_OUTPUT_DIR}")
print("----------------------------------------")

# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------
import biosteam as bst
import pandas as pd
import numpy as np

from cbp_etj_biorefinery_poplar import (
    build_integrated_biorefinery,
    SAF_density_kggal,
    operating_hours,
)
from pellet_scenario_poplar import (
    apply_pellet_scenario,
    pellet_breakeven_sweep,
    PELLET_PRICE_2014,
    PELLET_PRICE_2024,
)
from parameters import OPERATING_HOURS

__all__ = ('run_pellet_scenario',)

# ---------------------------------------------------------------------------
# MSSP breakdown (mirrors the logic in cbp_etj_biorefinery_poplar.py but
# writes to the pellet output directory and labels outputs accordingly).
# ---------------------------------------------------------------------------

def _print_mssp_breakdown(tea, integrated_sys_pellet, SAF_stream,
                           pellet_streams, operating_hours, output_dir):
    """
    Compute and print/save the MSSP cost-contribution breakdown for the
    pellet scenario. Mirrors the breakdown block in cbp_etj_biorefinery_poplar
    but directs output to ``output_dir`` and uses ``*_pellet`` filename suffixes.

    Parameters
    ----------
    tea : bst.TEA
        TEA object for the pellet-scenario system.
    integrated_sys_pellet : bst.System
        Pellet-scenario integrated system (returned by apply_pellet_scenario).
    SAF_stream : bst.Stream
        The SAF product stream whose price is being solved.
    pellet_streams : dict
        Stream dict from the pellet train (returned by apply_pellet_scenario).
    operating_hours : float
        Plant operating hours per year (hr/yr).
    output_dir : Path
        Directory to save the breakdown Excel file.
    """
    hr = operating_hours
    try:
        MSSP_kg  = tea.solve_price(SAF_stream)
        MSSP_gal = MSSP_kg * SAF_density_kggal

        saf_gal  = SAF_stream.F_mass / SAF_density_kggal * hr
        saf_kg   = SAF_stream.F_mass * hr

        VOC, FOC  = tea.VOC, tea.FOC
        mat_cost  = tea.material_cost
        util_cost = tea.utility_cost

        FEEDSTOCK_IDS = ('poplar',)
        feed_cost = sum(
            s.cost for s in integrated_sys_pellet.feeds
            if s.ID in FEEDSTOCK_IDS and s.price
        ) * hr
        other_mat = mat_cost - feed_cost

        coproduct_rev = sum(
            s.cost for s in integrated_sys_pellet.products
            if s.price and s is not SAF_stream
        ) * hr

        print("\n  Co-product breakdown (pellet scenario):")
        for s in integrated_sys_pellet.products:
            if s.price and s is not SAF_stream:
                rev = s.cost * hr
                print(f"    {s.ID:<20} ${rev/1e6:.3f} MM/yr  "
                      f"({rev/saf_gal:+.4f} $/gal)  price={s.price:.4f} $/kg")

        # Explicitly confirm pellet revenue
        try:
            pb = pellet_streams['pellet_bagged']
            plt_rev_yr = pb.cost * hr
            print(f"\n  Pellet revenue:      ${plt_rev_yr/1e6:.3f} MM/yr "
                  f"({plt_rev_yr/saf_gal:+.4f} $/gal SAF)")
        except Exception:
            pass

        cf  = tea.get_cashflow_table()
        op  = cf[cf['Sales [MM$]'] > 0]
        avg = lambda c: op[c].mean() * 1e6
        avg_dep = avg('Depreciation [MM$]')
        avg_int = avg('Loan interest payment [MM$]')
        avg_tax = avg('Tax [MM$]')

        saf_revenue = MSSP_kg * saf_kg
        roi = (saf_revenue
               - (VOC + FOC + avg_dep + avg_int + avg_tax)
               + coproduct_rev)

        bars = {
            'Feedstock':                    feed_cost,
            'Other variable op. costs':     other_mat,
            'Utilities (net)':              util_cost,
            'Co-product credits':          -coproduct_rev,
            'Fixed operating costs':        FOC,
            'Depreciation':                 avg_dep,
            'Interest':                     avg_int,
            'Taxes':                        avg_tax,
            'Avg return on investment':     roi,
        }

        print(f"\n{'='*60}\n  MSSP COST-CONTRIBUTION BREAKDOWN — PELLET SCENARIO ($/gal SAF)\n{'='*60}")
        print(f"  {'MSSP':<30}{MSSP_gal:>10.3f}")
        print(f"  {'-'*40}")
        for k, v in bars.items():
            print(f"  {k:<30}{v/saf_gal:>+10.3f}")
        total = sum(bars.values()) / saf_gal
        print(f"  {'-'*40}\n  {'SUM (check)':<30}{total:>10.3f}")
        assert abs(total - MSSP_gal) < 1e-3, "Bars do not sum to MSSP!"

        print(f"\n  VOC = ${VOC/1e6:.2f} MM/yr  (materials ${mat_cost/1e6:.2f} "
              f"+ utilities ${util_cost/1e6:.2f})")
        print(f"  FOC = ${FOC/1e6:.2f} MM/yr   AOC = ${tea.AOC/1e6:.2f} MM/yr")
        print(f"  TCI = ${tea.TCI/1e6:.1f} MM   FCI = ${tea.FCI/1e6:.1f} MM")

        out = pd.DataFrame({
            'Component': list(bars) + ['MSSP'],
            '$/yr':      [bars[k] for k in bars] + [saf_revenue],
            '$/gal':     [bars[k]/saf_gal for k in bars] + [MSSP_gal],
            'cents/gal': [bars[k]/saf_gal*100 for k in bars] + [MSSP_gal*100],
        })
        out_path = str(output_dir / 'MSSP_Breakdown_CBP_ETJ_past_pellet.xlsx')
        out.to_excel(out_path, index=False)
        print(f"  MSSP breakdown saved: {out_path}")

        return MSSP_gal

    except Exception as e:
        print(f"  WARNING: MSSP breakdown failed — {e}")
        return None


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run_pellet_scenario(
    biorefinery_result: dict = None,
    pellet_price: float = PELLET_PRICE_2014,
    run_sweep: bool = True,
    sweep_prices: list = None,
    run_gsa: bool = False,
    N_samples: int = 2000,
    verbose: bool = True,
) -> dict:
    """
    Apply the pellet co-product scenario and run all downstream reporting.

    Parameters
    ----------
    biorefinery_result : dict or None
        Result dict from ``build_integrated_biorefinery()``. If None, the
        baseline biorefinery is built fresh before applying the pellet patch.
    pellet_price : float
        Pellet price in $/kg for the primary scenario run.
        Defaults to ``PELLET_PRICE_2014`` (0.18 $/kg) to match Lynd 2017
        directly. Pass ``PELLET_PRICE_2024`` (0.331 $/kg) for the inflation-
        adjusted scenario.
    run_sweep : bool
        If True (default), run the pellet-price breakeven sweep after the
        primary scenario. This is the Dr. Shi meeting deliverable.
    sweep_prices : list of float or None
        Pellet prices to sweep in $/kg. Defaults to 20 evenly spaced
        values from $0.05 to $0.40/kg.
    run_gsa : bool
        If True, run Monte Carlo (2000-sample LHS) and Morris OAT screening
        on the pellet scenario. Off by default — enable when you want a
        full uncertainty picture for the pellet scenario.
    N_samples : int
        Monte Carlo sample count (only used if run_gsa=True).
    verbose : bool
        Print progress diagnostics.

    Returns
    -------
    dict
        Pellet result dict (all keys from ``apply_pellet_scenario``), plus:
            'MSSP_gal_pellet'    : float, MSSP in $/gal SAF with pellets
            'breakeven_df'       : pd.DataFrame from pellet_breakeven_sweep
                                   (None if run_sweep=False)
            'baseline_result'    : the original biorefinery_result dict
    """
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # 1. Build (or accept) the baseline integrated biorefinery
    # ------------------------------------------------------------------
    if biorefinery_result is None:
        if verbose:
            print("\nBuilding baseline integrated biorefinery (no pellets)...")
        biorefinery_result = build_integrated_biorefinery()

    baseline_MSSP_gal = biorefinery_result.get('MSSP_gal', None)
    if verbose and baseline_MSSP_gal is not None:
        print(f"\n  Baseline MSSP (no pellets): ${baseline_MSSP_gal:.3f}/gal SAF")

    # ------------------------------------------------------------------
    # 2. Apply pellet scenario
    # ------------------------------------------------------------------
    if verbose:
        print(f"\nApplying pellet scenario at ${pellet_price:.3f}/kg "
              f"(${pellet_price*1000:.1f}/Mg)...")

    pellet_result = apply_pellet_scenario(
        biorefinery_result,
        pellet_price=pellet_price,
        id_prefix='PLT',
        verbose=verbose,
    )

    integrated_sys_pellet = pellet_result['sys']
    tea                   = pellet_result['tea']
    SAF_stream            = pellet_result['SAF_stream']
    pellet_streams        = pellet_result['pellet_streams']

    # ------------------------------------------------------------------
    # 3. Solve and display MSSP for the pellet scenario
    # ------------------------------------------------------------------
    if verbose:
        print("\nSolving MSSP for pellet scenario...")
    try:
        MSSP_kg_pellet  = tea.solve_price(SAF_stream)
        if MSSP_kg_pellet is None:
            raise ValueError(
                "tea.solve_price() returned None — likely TCI=0 "
                "(TEA cannot find unit costs in the system). "
                f"Check: tea.TCI={tea.TCI}, "
                f"tea.system is result['sys']={tea.system is integrated_sys_pellet}"
            )
        MSSP_gal_pellet = MSSP_kg_pellet * SAF_density_kggal
        print(f"\n{'='*60}")
        print(f"  PELLET SCENARIO MSSP:  ${MSSP_gal_pellet:.3f}/gal SAF")
        if baseline_MSSP_gal is not None:
            delta = MSSP_gal_pellet - baseline_MSSP_gal
            print(f"  Baseline MSSP:         ${baseline_MSSP_gal:.3f}/gal SAF")
            print(f"  Delta (pellets):       ${delta:+.3f}/gal SAF")
        print(f"{'='*60}\n")
    except Exception as e:
        print(f"  WARNING: MSSP solve failed — {e}")
        MSSP_gal_pellet = None

    pellet_result['MSSP_gal_pellet'] = MSSP_gal_pellet

    # ------------------------------------------------------------------
    # 4. Save system report
    # ------------------------------------------------------------------
    try:
        report_path = str(_OUTPUT_DIR / 'System_Report_CBP_ETJ_past_pellet.xlsx')
        integrated_sys_pellet.save_report(report_path)
        print(f"  System report saved: {report_path}")
    except Exception as e:
        print(f"  WARNING: System report failed — {e}")

    # ------------------------------------------------------------------
    # 5. MSSP cost-contribution breakdown
    # ------------------------------------------------------------------
    _print_mssp_breakdown(
        tea, integrated_sys_pellet, SAF_stream,
        pellet_streams, operating_hours, _OUTPUT_DIR,
    )

    # ------------------------------------------------------------------
    # 6. Cash flow table
    # ------------------------------------------------------------------
    try:
        cf_path = str(_OUTPUT_DIR / 'Cashflow_CBP_ETJ_past_pellet.xlsx')
        tea.get_cashflow_table().to_excel(cf_path)
        print(f"  Cash flow table saved: {cf_path}")
    except Exception as e:
        print(f"  WARNING: Cash flow table failed — {e}")

    # ------------------------------------------------------------------
    # 7. Pellet production summary
    # ------------------------------------------------------------------
    try:
        pb       = pellet_streams['pellet_bagged']
        plt_kg_hr  = pb.F_mass
        plt_mg_yr  = plt_kg_hr * operating_hours / 1e3     # Mg/yr (kg ÷ 1e3)
        plt_rev_yr = pb.cost * operating_hours / 1e6    # MM$/yr
        print(f"\n  Pellet production summary:")
        print(f"    Flow rate:   {plt_kg_hr:,.0f} kg/hr = {plt_mg_yr:,.0f} Mg/yr")
        print(f"    Price:       ${pellet_price:.3f}/kg (${pellet_price*1000:.1f}/Mg)")
        print(f"    Revenue:     ${plt_rev_yr:.2f} MM/yr")
    except Exception as e:
        print(f"  WARNING: Pellet summary unavailable — {e}")

    # ------------------------------------------------------------------
    # 8. Breakeven sweep (Dr. Shi deliverable)
    #    Since the pellet scenario is already built and simulated, we
    #    just vary the pellet price and re-solve MSSP. No need to call
    #    apply_pellet_scenario again (which would try to re-redirect
    #    streams that are already redirected).
    # ------------------------------------------------------------------
    breakeven_df = None
    if run_sweep:
        if verbose:
            print("\nRunning pellet-price breakeven sweep...")

        if sweep_prices is None:
            sweep_prices = list(np.linspace(0.05, 0.40, 20))

        # Get pellet mass flow (constant — only price changes)
        try:
            plt_kg_hr = pellet_streams['pellet_bagged'].F_mass
        except Exception:
            plt_kg_hr = float('nan')

        rows = []
        for p in sweep_prices:
            if verbose:
                print(f"  Sweeping pellet_price = ${p:.3f}/kg ...")
            try:
                from pellet_train import set_pellet_price as _set_price
                _set_price(pellet_streams, price=p)
                MSSP_kg = tea.solve_price(SAF_stream)
                if MSSP_kg is None:
                    raise ValueError("solve_price returned None")
                MSSP_gal = MSSP_kg * SAF_density_kggal
                plt_rev  = plt_kg_hr * p * operating_hours / 1e6  # MM$/yr

                rows.append({
                    'pellet_price_per_kg':    p,
                    'pellet_price_per_Mg':    p * 1000,
                    'MSSP_gal':               MSSP_gal,
                    'delta_MSSP_vs_baseline': (MSSP_gal - baseline_MSSP_gal
                                               if baseline_MSSP_gal else float('nan')),
                    'pellet_revenue_MM_yr':   plt_rev,
                })
            except Exception as e:
                print(f"  WARNING: sweep at ${p:.3f}/kg failed: {e}")
                rows.append({
                    'pellet_price_per_kg':    p,
                    'pellet_price_per_Mg':    p * 1000,
                    'MSSP_gal':               float('nan'),
                    'delta_MSSP_vs_baseline': float('nan'),
                    'pellet_revenue_MM_yr':   float('nan'),
                })

        breakeven_df = pd.DataFrame(rows)

        sweep_path = str(_OUTPUT_DIR / 'Pellet_Breakeven_Sweep.xlsx')
        breakeven_df.to_excel(sweep_path, index=False)
        print(f"\n  Breakeven sweep saved: {sweep_path}")

        # Quick console summary
        print("\n  Pellet breakeven sweep results:")
        print(f"  {'Price ($/kg)':>12} {'Price ($/Mg)':>12} "
              f"{'MSSP ($/gal)':>13} {'ΔMSSP vs baseline':>18} "
              f"{'Pellet rev (MM$/yr)':>20}")
        print(f"  {'-'*77}")
        for _, row in breakeven_df.iterrows():
            mssp   = row.get('MSSP_gal', float('nan'))
            delta  = row.get('delta_MSSP_vs_baseline', float('nan'))
            rev    = row.get('pellet_revenue_MM_yr', float('nan'))
            p_kg   = row['pellet_price_per_kg']
            p_mg   = row['pellet_price_per_Mg']
            print(f"  {p_kg:>12.3f} {p_mg:>12.1f} "
                  f"{mssp:>13.3f} {delta:>+18.3f} {rev:>20.2f}")

        # Identify breakeven price (MSSP_pellet == MSSP_baseline)
        if baseline_MSSP_gal is not None:
            try:
                above_be = breakeven_df[
                    breakeven_df['MSSP_gal'] <= baseline_MSSP_gal
                ]
                if len(above_be) > 0:
                    be_price_kg = above_be['pellet_price_per_kg'].iloc[0]
                    be_price_mg = be_price_kg * 1000
                    print(f"\n  Approximate breakeven pellet price: "
                          f"${be_price_kg:.3f}/kg (${be_price_mg:.0f}/Mg)\n"
                          f"  (first price at which MSSP_pellet ≤ MSSP_baseline)")
                else:
                    print(f"\n  No breakeven found in sweep range "
                          f"[$0.05–$0.40/kg]; "
                          f"pellet revenue insufficient to offset costs at "
                          f"these prices.")
            except Exception:
                pass

    pellet_result['breakeven_df']    = breakeven_df
    pellet_result['baseline_result'] = biorefinery_result

    # ------------------------------------------------------------------
    # 9. Optional GSA (Monte Carlo + Morris) on the pellet scenario
    # ------------------------------------------------------------------
    if run_gsa:
        try:
            from gsa_saf_hafi import (
                Construct_Model_At_Scales_SAF,
                Run_simulation_SAF,
                Run_Morris_SAF,
            )
            from cbp_etj_biorefinery_poplar import (
                Visualization_SAF, SAF_density_kggal as _saf_dens
            )
            from parameters import SCALE_RANGES, SCALE_LABELS

            FE       = pellet_result['F']
            baseline = pellet_result['baseline']

            print("\n" + "="*60)
            print("Monte Carlo + Morris — Pellet Scenario")
            print("="*60)

            models = Construct_Model_At_Scales_SAF(
                [10],                                  # baseline scale only
                integrated_sys_pellet, FE, tea, baseline,
                feedstock_name='poplar',
            )

            simulations = []
            for m in models:
                simulations.append(Run_simulation_SAF(m, N_samples=N_samples, rule='L'))

            for sim in simulations:
                Visualization_SAF(
                    sim[0],
                    name='baseline_pellet',
                    output_dir=str(_OUTPUT_DIR),
                )

            # Morris screening
            for sim in simulations:
                model   = sim[0]
                problem = sim[1]
                morris_results = Run_Morris_SAF(model, problem, num_iterations=300)

            pellet_result['gsa_models'] = models
            pellet_result['gsa_sims']   = simulations

        except Exception as e:
            print(f"  WARNING: GSA on pellet scenario failed — {e}")

    return pellet_result


# ---------------------------------------------------------------------------
# Script entry point
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    import numpy as np

    # -----------------------------------------------------------------------
    # Control flags
    # -----------------------------------------------------------------------
    # Set RUN_GSA = True to append Monte Carlo + Morris screening after the
    # baseline pellet run. Off by default for speed during debugging.
    RUN_GSA = False

    # Pellet price for the single-point primary run.
    # PELLET_PRICE_2014 (0.18 $/kg) matches Lynd directly.
    # PELLET_PRICE_2024 (0.331 $/kg) is the inflation-adjusted estimate.
    PRIMARY_PELLET_PRICE = PELLET_PRICE_2014

    # Sweep range for the Dr. Shi breakeven deliverable.
    # 30 points gives ~$0.012/kg resolution across the $0.05–$0.40 range.
    SWEEP_PRICES = list(np.linspace(0.05, 0.40, 30))

    # -----------------------------------------------------------------------
    # 1. Build baseline
    # -----------------------------------------------------------------------
    print("\n" + "="*70)
    print("Step 1 — Building baseline integrated biorefinery (no pellets)")
    print("="*70)
    baseline_result = build_integrated_biorefinery()
    baseline_MSSP   = baseline_result['MSSP_gal']
    print(f"\n  Baseline MSSP: ${baseline_MSSP:.3f}/gal SAF")

    # -----------------------------------------------------------------------
    # 2. Pellet scenario: primary price point + breakeven sweep
    # -----------------------------------------------------------------------
    print("\n" + "="*70)
    print("Step 2 — Applying pellet scenario and running breakeven sweep")
    print("="*70)
    pellet_result = run_pellet_scenario(
        biorefinery_result=baseline_result,
        pellet_price=PRIMARY_PELLET_PRICE,
        run_sweep=True,
        sweep_prices=SWEEP_PRICES,
        run_gsa=RUN_GSA,
        verbose=True,
    )

    # -----------------------------------------------------------------------
    # 3. Inflation-adjusted price point comparison
    #    Uses the pellet scenario already built in Step 2 — just change
    #    the pellet price and re-solve MSSP.
    # -----------------------------------------------------------------------
    print("\n" + "="*70)
    print("Step 3 — Inflation-adjusted pellet price comparison "
          f"(${PELLET_PRICE_2024:.3f}/kg, 2024$)")
    print("="*70)
    try:
        from pellet_train import set_pellet_price as _set_price
        pellet_streams = pellet_result['pellet_streams']
        tea            = pellet_result['tea']
        SAF_stream     = pellet_result['SAF_stream']

        _set_price(pellet_streams, price=PELLET_PRICE_2024)
        MSSP_2024_kg = tea.solve_price(SAF_stream)
        if MSSP_2024_kg is None:
            raise ValueError("solve_price returned None at 2024 pellet price")
        MSSP_2024 = MSSP_2024_kg * SAF_density_kggal

        # Restore the primary price for any downstream use
        _set_price(pellet_streams, price=PRIMARY_PELLET_PRICE)

        print(f"\n  MSSP @ Lynd 2014 price (${PELLET_PRICE_2014:.3f}/kg): "
              f"${pellet_result['MSSP_gal_pellet']:.3f}/gal SAF")
        print(f"  MSSP @ 2024-adj price  (${PELLET_PRICE_2024:.3f}/kg): "
              f"${MSSP_2024:.3f}/gal SAF")
        print(f"  Baseline MSSP (no pellets):              "
              f"${baseline_MSSP:.3f}/gal SAF")
    except Exception as e:
        print(f"  WARNING: 2024-adjusted comparison failed — {e}")

    print("\n" + "="*70)
    print("Pellet scenario run complete.")
    print(f"  Outputs: {_OUTPUT_DIR}")
    print("="*70)
