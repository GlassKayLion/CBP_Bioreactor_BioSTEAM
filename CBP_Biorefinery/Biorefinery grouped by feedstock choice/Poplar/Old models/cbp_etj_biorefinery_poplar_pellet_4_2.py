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
from pellet_scenario_resim_fix import resimulate_pellet_system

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
# Multi-sheet Excel summary
# ---------------------------------------------------------------------------

def write_pellet_summary_excel(
    pellet_result: dict,
    baseline_result: dict,
    breakeven_df,
    operating_hours: float,
    output_dir,
    pellet_price_2024: float = PELLET_PRICE_2024,
    filename: str = 'Pellet_Scenario_Summary.xlsx',
):
    """
    Write a multi-sheet Excel summary of the pellet co-product scenario.

    Sheets
    ------
    1. Summary          — headline numbers: baseline vs pellet MSSP, TCI,
                          BT cost, pellet production, key co-product revenues.
    2. MSSP Breakdown   — cost-contribution waterfall in $/gal and $/yr,
                          baseline and pellet side-by-side.
    3. Breakeven Sweep  — full pellet-price sweep table ($/kg, $/Mg,
                          MSSP $/gal, ΔMSSP, pellet revenue MM$/yr).
    4. CAPEX Comparison — installed costs for key unit groups, baseline vs
                          pellet scenario (highlights BT swap impact).
    5. Co-products      — per-stream revenue table for all priced products.

    Parameters
    ----------
    pellet_result : dict
        Return value of apply_pellet_scenario / run_pellet_scenario.
    baseline_result : dict
        Return value of build_integrated_biorefinery().
    breakeven_df : pd.DataFrame or None
        Output of the breakeven sweep (None if sweep was not run).
    operating_hours : float
        Plant operating hours per year.
    output_dir : Path
        Directory to write the Excel file.
    pellet_price_2024 : float
        2024-adjusted pellet price for the summary header ($/kg).
    filename : str
        Output filename.
    """
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    tea            = pellet_result['tea']
    sys_pellet     = pellet_result['sys']
    SAF_stream     = pellet_result['SAF_stream']
    pellet_streams = pellet_result['pellet_streams']
    MSSP_pellet    = pellet_result.get('MSSP_gal_pellet')
    MSSP_baseline  = baseline_result.get('MSSP_gal')
    hr             = operating_hours

    # Shared geometry
    saf_kg_yr  = SAF_stream.F_mass * hr
    saf_gal_yr = saf_kg_yr / SAF_density_kggal

    # ------------------------------------------------------------------ #
    # Helper: cashflow averages (operating years only)
    # ------------------------------------------------------------------ #
    try:
        cf  = tea.get_cashflow_table()
        op  = cf[cf['Sales [MM$]'] > 0]
        avg_dep = op['Depreciation [MM$]'].mean() * 1e6
        avg_int = op['Loan interest payment [MM$]'].mean() * 1e6
        avg_tax = op['Tax [MM$]'].mean() * 1e6
    except Exception:
        avg_dep = avg_int = avg_tax = float('nan')

    # ------------------------------------------------------------------ #
    # Helper: MSSP bars ($/yr)
    # ------------------------------------------------------------------ #
    def _mssp_bars(sys_obj, tea_obj, saf_stream, feedstock_ids=('poplar',)):
        mat_cost  = tea_obj.material_cost
        util_cost = tea_obj.utility_cost
        FOC       = tea_obj.FOC
        feed_cost = sum(
            s.cost for s in sys_obj.feeds
            if s.ID in feedstock_ids and s.price
        ) * hr
        other_mat    = mat_cost - feed_cost
        coproduct_rev = sum(
            s.cost for s in sys_obj.products
            if s.price and s is not saf_stream
        ) * hr
        MSSP_kg  = tea_obj.solve_price(saf_stream)
        MSSP_gal = MSSP_kg * SAF_density_kggal if MSSP_kg else float('nan')
        saf_rev  = MSSP_kg * saf_kg_yr if MSSP_kg else float('nan')
        roi = (saf_rev - (mat_cost * hr + util_cost * hr
                          + FOC + avg_dep + avg_int + avg_tax)
               + coproduct_rev) if MSSP_kg else float('nan')
        return {
            'Feedstock':                  feed_cost,
            'Other variable op. costs':   other_mat * hr,
            'Utilities (net)':            util_cost * hr,
            'Co-product credits':        -coproduct_rev,
            'Fixed operating costs':      FOC,
            'Depreciation':               avg_dep,
            'Interest':                   avg_int,
            'Taxes':                      avg_tax,
            'Avg return on investment':   roi,
        }, MSSP_gal

    pellet_bars, _mssp_chk = _mssp_bars(sys_pellet, tea, SAF_stream)

    # ------------------------------------------------------------------ #
    # Style helpers
    # ------------------------------------------------------------------ #
    HEADER_FILL   = PatternFill('solid', fgColor='1F3864')   # dark navy
    SUBHEAD_FILL  = PatternFill('solid', fgColor='2E75B6')   # mid blue
    ALT_FILL      = PatternFill('solid', fgColor='D9E1F2')   # pale blue
    WHITE_FILL    = PatternFill('solid', fgColor='FFFFFF')
    HIGHLIGHT_FILL = PatternFill('solid', fgColor='FFEB9C')  # amber
    GOOD_FILL     = PatternFill('solid', fgColor='C6EFCE')   # green
    WHITE_FONT    = Font(color='FFFFFF', bold=True)
    BOLD          = Font(bold=True)
    THIN_BORDER   = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin'),
    )

    def _hdr(ws, row, col, value, fill=None, font=None, num_fmt=None):
        c = ws.cell(row=row, column=col, value=value)
        if fill:  c.fill  = fill
        if font:  c.font  = font
        if num_fmt: c.number_format = num_fmt
        c.border = THIN_BORDER
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        return c

    def _val(ws, row, col, value, fill=None, num_fmt=None, bold=False):
        c = ws.cell(row=row, column=col, value=value)
        if fill:   c.fill = fill
        if num_fmt: c.number_format = num_fmt
        if bold:   c.font = BOLD
        c.border = THIN_BORDER
        c.alignment = Alignment(horizontal='right', vertical='center')
        return c

    def _lbl(ws, row, col, value, fill=None, bold=False):
        c = ws.cell(row=row, column=col, value=value)
        if fill:  c.fill = fill
        if bold:  c.font = BOLD
        c.border = THIN_BORDER
        c.alignment = Alignment(horizontal='left', vertical='center')
        return c

    def _set_col_widths(ws, widths):
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w

    # ================================================================== #
    # Sheet 1 — Summary
    # ================================================================== #
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = 'Summary'
    ws1.freeze_panes = 'B3'

    _hdr(ws1, 1, 1, 'CBP-ETJ Poplar — Pellet Co-Product Scenario Summary',
         fill=HEADER_FILL, font=Font(color='FFFFFF', bold=True, size=13))
    ws1.merge_cells('A1:D1')
    ws1.row_dimensions[1].height = 24

    headers = ['Metric', 'Baseline (no pellets)', f'Pellet Scenario\n(${PELLET_PRICE_2014:.2f}/kg)', 'Units']
    for c, h in enumerate(headers, 1):
        _hdr(ws1, 2, c, h, fill=SUBHEAD_FILL, font=WHITE_FONT)
    ws1.row_dimensions[2].height = 30

    def _srow(ws, row, label, base_val, pellet_val, units,
              num_fmt='#,##0.00', highlight=False):
        fill = HIGHLIGHT_FILL if highlight else (ALT_FILL if row % 2 == 1 else WHITE_FILL)
        _lbl(ws, row, 1, label, fill=fill)
        _val(ws, row, 2, base_val,   fill=fill, num_fmt=num_fmt)
        _val(ws, row, 3, pellet_val, fill=fill, num_fmt=num_fmt)
        _lbl(ws, row, 4, units,      fill=fill)

    pb          = pellet_streams['pellet_bagged']
    plt_mg_yr   = pb.F_mass * hr / 1e3
    plt_rev_myr = pb.cost * hr / 1e6

    # BT installed cost
    try:
        FE_base = baseline_result['F']
        bt_base_ic = FE_base.BT.installed_cost / 1e6
    except Exception:
        bt_base_ic = float('nan')
    try:
        FE_plt = pellet_result['F']
        bt_plt_ic = FE_plt.BT.installed_cost / 1e6
    except Exception:
        bt_plt_ic = float('nan')

    rows_s1 = [
        ('MSSP',                    MSSP_baseline,           MSSP_pellet,            '$/gal SAF', '#,##0.000'),
        ('ΔMSSP vs baseline',       0.0,                     (MSSP_pellet - MSSP_baseline) if MSSP_pellet and MSSP_baseline else float('nan'), '$/gal', '#,##0.000'),
        ('SAF production',          saf_gal_yr / 1e6,        saf_gal_yr / 1e6,       'MM gal/yr', '#,##0.00'),
        ('TCI',                     baseline_result.get('tea', tea).TCI / 1e6,  tea.TCI / 1e6,  'MM$',     '#,##0.1'),
        ('FCI',                     baseline_result.get('tea', tea).FCI / 1e6,  tea.FCI / 1e6,  'MM$',     '#,##0.1'),
        ('BT installed cost',       bt_base_ic,              bt_plt_ic,              'MM$',     '#,##0.1'),
        ('Pellet production',       0.0,                     plt_mg_yr,              'Mg/yr',   '#,##0.0'),
        ('Pellet revenue',          0.0,                     plt_rev_myr,            'MM$/yr',  '#,##0.00'),
        ('Pellet price (Lynd)',      PELLET_PRICE_2014*1000,  PELLET_PRICE_2014*1000, '$/Mg',    '#,##0.0'),
        ('Pellet price (2024$)',     pellet_price_2024*1000,  pellet_price_2024*1000, '$/Mg',    '#,##0.0'),
        ('Operating hours',         hr,                      hr,                     'hr/yr',   '#,##0'),
        ('CEPCI basis',             800,                     800,                    '—',       '#,##0'),
    ]
    for i, row_data in enumerate(rows_s1, 3):
        label, bv, pv, units = row_data[:4]
        fmt = row_data[4] if len(row_data) > 4 else '#,##0.00'
        hl  = label in ('MSSP', 'ΔMSSP vs baseline', 'BT installed cost')
        _srow(ws1, i, label, bv, pv, units, num_fmt=fmt, highlight=hl)

    _set_col_widths(ws1, [30, 22, 22, 14])

    # ================================================================== #
    # Sheet 2 — MSSP Breakdown
    # ================================================================== #
    ws2 = wb.create_sheet('MSSP Breakdown')
    ws2.freeze_panes = 'B3'

    _hdr(ws2, 1, 1, 'MSSP Cost-Contribution Breakdown',
         fill=HEADER_FILL, font=Font(color='FFFFFF', bold=True, size=12))
    ws2.merge_cells('A1:F1')

    hdrs2 = ['Component', 'Pellet $/yr', 'Pellet $/gal', 'Pellet ¢/gal',
             'Pellet MM$/yr', 'Notes']
    for c, h in enumerate(hdrs2, 1):
        _hdr(ws2, 2, c, h, fill=SUBHEAD_FILL, font=WHITE_FONT)

    for i, (k, v) in enumerate(pellet_bars.items(), 3):
        fill = ALT_FILL if i % 2 == 1 else WHITE_FILL
        _lbl(ws2, i, 1, k, fill=fill)
        _val(ws2, i, 2, v,               fill=fill, num_fmt='#,##0')
        _val(ws2, i, 3, v / saf_gal_yr,  fill=fill, num_fmt='+#,##0.000;-#,##0.000')
        _val(ws2, i, 4, v / saf_gal_yr * 100, fill=fill, num_fmt='+#,##0.00;-#,##0.00')
        _val(ws2, i, 5, v / 1e6,         fill=fill, num_fmt='+#,##0.00;-#,##0.00')

    mssp_row = 3 + len(pellet_bars)
    _lbl(ws2, mssp_row, 1, 'MSSP ($/gal)', fill=HIGHLIGHT_FILL, bold=True)
    _val(ws2, mssp_row, 2, MSSP_pellet * saf_gal_yr if MSSP_pellet else float('nan'),
         fill=HIGHLIGHT_FILL, num_fmt='#,##0', bold=True)
    _val(ws2, mssp_row, 3, MSSP_pellet, fill=HIGHLIGHT_FILL, num_fmt='#,##0.000', bold=True)
    _val(ws2, mssp_row, 4, MSSP_pellet * 100 if MSSP_pellet else float('nan'),
         fill=HIGHLIGHT_FILL, num_fmt='#,##0.00', bold=True)

    _set_col_widths(ws2, [30, 16, 14, 12, 14, 20])

    # ================================================================== #
    # Sheet 3 — Breakeven Sweep
    # ================================================================== #
    ws3 = wb.create_sheet('Breakeven Sweep')
    ws3.freeze_panes = 'A3'

    _hdr(ws3, 1, 1, 'Pellet Price Breakeven Sweep',
         fill=HEADER_FILL, font=Font(color='FFFFFF', bold=True, size=12))
    ws3.merge_cells('A1:F1')

    sweep_hdrs = ['Pellet price\n($/kg)', 'Pellet price\n($/Mg)',
                  'MSSP\n($/gal SAF)', 'ΔMSSP vs\nbaseline ($/gal)',
                  'Pellet revenue\n(MM$/yr)', 'Notes']
    for c, h in enumerate(sweep_hdrs, 1):
        _hdr(ws3, 2, c, h, fill=SUBHEAD_FILL, font=WHITE_FONT)
    ws3.row_dimensions[2].height = 30

    if breakeven_df is not None and len(breakeven_df) > 0:
        for i, (_, row) in enumerate(breakeven_df.iterrows(), 3):
            mssp_val = row.get('MSSP_gal', float('nan'))
            delta    = row.get('delta_MSSP_vs_baseline', float('nan'))
            # Highlight rows at or below baseline (breakeven achieved)
            is_be = (MSSP_baseline is not None and
                     not pd.isna(mssp_val) and mssp_val <= MSSP_baseline)
            fill = GOOD_FILL if is_be else (ALT_FILL if i % 2 == 1 else WHITE_FILL)
            _val(ws3, i, 1, row['pellet_price_per_kg'],  fill=fill, num_fmt='#,##0.000')
            _val(ws3, i, 2, row['pellet_price_per_Mg'],  fill=fill, num_fmt='#,##0.0')
            _val(ws3, i, 3, mssp_val,                    fill=fill, num_fmt='#,##0.000')
            _val(ws3, i, 4, delta,                       fill=fill, num_fmt='+#,##0.000;-#,##0.000')
            _val(ws3, i, 5, row.get('pellet_revenue_MM_yr', float('nan')),
                 fill=fill, num_fmt='#,##0.00')
            if is_be:
                ws3.cell(row=i, column=6).value = '← breakeven'
    else:
        ws3.cell(row=3, column=1, value='Sweep not run')

    # Baseline reference row at bottom
    if MSSP_baseline is not None and breakeven_df is not None:
        ref_row = 3 + len(breakeven_df) + 1
        _lbl(ws3, ref_row, 1, 'Baseline (no pellets)', fill=HIGHLIGHT_FILL, bold=True)
        ws3.merge_cells(f'A{ref_row}:B{ref_row}')
        _val(ws3, ref_row, 3, MSSP_baseline, fill=HIGHLIGHT_FILL, num_fmt='#,##0.000', bold=True)

    _set_col_widths(ws3, [14, 14, 14, 18, 18, 16])

    # ================================================================== #
    # Sheet 4 — CAPEX Comparison
    # ================================================================== #
    ws4 = wb.create_sheet('CAPEX Comparison')
    ws4.freeze_panes = 'A3'

    _hdr(ws4, 1, 1, 'Installed Cost Comparison — Baseline vs Pellet Scenario',
         fill=HEADER_FILL, font=Font(color='FFFFFF', bold=True, size=12))
    ws4.merge_cells('A1:E1')

    capex_hdrs = ['Unit / Group', 'Baseline (MM$)', 'Pellet scenario (MM$)',
                  'Delta (MM$)', 'Notes']
    for c, h in enumerate(capex_hdrs, 1):
        _hdr(ws4, 2, c, h, fill=SUBHEAD_FILL, font=WHITE_FONT)

    # Collect installed costs by unit ID from both systems
    def _unit_costs(sys_obj):
        costs = {}
        for u in sys_obj.units:
            try:
                ic = u.installed_cost
                if ic and ic > 1e4:
                    costs[u.ID] = ic / 1e6
            except Exception:
                pass
        return costs

    base_costs   = _unit_costs(baseline_result['sys'])
    pellet_costs = _unit_costs(sys_pellet)

    # Key units to highlight explicitly
    highlight_ids = {'BT', 'D_PLT1', 'U_PLT1', 'U_PLT2', 'U_PLT3',
                     'U_PLT4', 'U_PLT5', 'U_PLT6'}

    # Aggregate summary rows first
    total_base   = sum(base_costs.values())
    total_pellet = sum(pellet_costs.values())

    summary_capex = [
        ('Total installed cost (all units)', total_base, total_pellet),
        ('TCI',   baseline_result.get('tea', tea).TCI / 1e6, tea.TCI / 1e6),
        ('FCI',   baseline_result.get('tea', tea).FCI / 1e6, tea.FCI / 1e6),
        ('BT (BoilerTurbogenerator)',
         base_costs.get('BT', float('nan')),
         pellet_costs.get('BT', float('nan'))),
    ]

    row = 3
    for label, bv, pv in summary_capex:
        delta = (pv - bv) if not (pd.isna(bv) or pd.isna(pv)) else float('nan')
        hl    = 'BT' in label
        fill  = HIGHLIGHT_FILL if hl else (ALT_FILL if row % 2 == 1 else WHITE_FILL)
        _lbl(ws4, row, 1, label, fill=fill, bold=hl)
        _val(ws4, row, 2, bv,    fill=fill, num_fmt='#,##0.0')
        _val(ws4, row, 3, pv,    fill=fill, num_fmt='#,##0.0')
        _val(ws4, row, 4, delta, fill=fill, num_fmt='+#,##0.0;-#,##0.0')
        row += 1

    # Pellet train units (new in pellet scenario, absent from baseline)
    row += 1
    _lbl(ws4, row, 1, '— Pellet train units (new) —',
         fill=SUBHEAD_FILL, bold=True)
    ws4.cell(row=row, column=1).font = WHITE_FONT
    ws4.merge_cells(f'A{row}:E{row}')
    row += 1

    pellet_unit_ids = [uid for uid in pellet_costs if uid not in base_costs]
    for uid in sorted(pellet_unit_ids):
        pv   = pellet_costs[uid]
        fill = ALT_FILL if row % 2 == 1 else WHITE_FILL
        _lbl(ws4, row, 1, uid,  fill=fill)
        _val(ws4, row, 2, 0.0,  fill=fill, num_fmt='#,##0.0')
        _val(ws4, row, 3, pv,   fill=fill, num_fmt='#,##0.0')
        _val(ws4, row, 4, pv,   fill=fill, num_fmt='+#,##0.0;-#,##0.0')
        row += 1

    _set_col_widths(ws4, [38, 18, 22, 14, 20])

    # ================================================================== #
    # Sheet 5 — Co-products
    # ================================================================== #
    ws5 = wb.create_sheet('Co-products')
    ws5.freeze_panes = 'A3'

    _hdr(ws5, 1, 1, 'Co-product Revenue — Pellet Scenario',
         fill=HEADER_FILL, font=Font(color='FFFFFF', bold=True, size=12))
    ws5.merge_cells('A1:F1')

    cp_hdrs = ['Stream ID', 'Flow rate (kg/hr)', 'Price ($/kg)',
               'Revenue (MM$/yr)', 'Revenue ($/gal SAF)', 'Notes']
    for c, h in enumerate(cp_hdrs, 1):
        _hdr(ws5, 2, c, h, fill=SUBHEAD_FILL, font=WHITE_FONT)

    cp_row = 3
    total_cp_rev = 0.0
    for s in sys_pellet.products:
        if getattr(s, 'price', 0) and s.price > 0 and s is not SAF_stream:
            rev     = s.cost * hr / 1e6
            rev_gal = s.cost * hr / saf_gal_yr
            total_cp_rev += rev
            fill = ALT_FILL if cp_row % 2 == 1 else WHITE_FILL
            _lbl(ws5, cp_row, 1, s.ID,       fill=fill)
            _val(ws5, cp_row, 2, s.F_mass,   fill=fill, num_fmt='#,##0.0')
            _val(ws5, cp_row, 3, s.price,    fill=fill, num_fmt='#,##0.0000')
            _val(ws5, cp_row, 4, rev,        fill=fill, num_fmt='#,##0.00')
            _val(ws5, cp_row, 5, rev_gal,    fill=fill, num_fmt='#,##0.0000')
            cp_row += 1

    # SAF row (at MSSP)
    if MSSP_pellet:
        saf_rev     = MSSP_pellet / SAF_density_kggal * saf_kg_yr / 1e6
        _lbl(ws5, cp_row, 1, SAF_stream.ID + ' (at MSSP)',
             fill=HIGHLIGHT_FILL, bold=True)
        _val(ws5, cp_row, 2, SAF_stream.F_mass, fill=HIGHLIGHT_FILL, num_fmt='#,##0.0')
        _val(ws5, cp_row, 3, MSSP_pellet / SAF_density_kggal,
             fill=HIGHLIGHT_FILL, num_fmt='#,##0.0000')
        _val(ws5, cp_row, 4, saf_rev, fill=HIGHLIGHT_FILL, num_fmt='#,##0.00', bold=True)
        _val(ws5, cp_row, 5, MSSP_pellet, fill=HIGHLIGHT_FILL, num_fmt='#,##0.000', bold=True)
        cp_row += 1

    # Total co-product credits row
    _lbl(ws5, cp_row, 1, 'Total co-product credits (excl. SAF)',
         fill=HIGHLIGHT_FILL, bold=True)
    _val(ws5, cp_row, 4, total_cp_rev, fill=HIGHLIGHT_FILL,
         num_fmt='#,##0.00', bold=True)
    _val(ws5, cp_row, 5, total_cp_rev * 1e6 / saf_gal_yr,
         fill=HIGHLIGHT_FILL, num_fmt='#,##0.0000', bold=True)

    _set_col_widths(ws5, [28, 18, 14, 18, 18, 16])

    # ------------------------------------------------------------------ #
    # Save
    # ------------------------------------------------------------------ #
    out_path = str(output_dir / filename)
    wb.save(out_path)
    print(f"  Pellet summary Excel saved: {out_path}")
    return out_path


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run_pellet_scenario(
    biorefinery_result: dict = None,
    pellet_price: float = PELLET_PRICE_2014,
    run_sweep: bool = True,
    sweep_prices: list = None,
    run_gsa: bool = True,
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
    # 2b. Consistency re-simulation (BUGFIX)
    #
    #     apply_pellet_scenario() patches BT CAPEX and simulates only the
    #     pellet-train units; it never re-runs the boiler energy balance
    #     after feed_solids (lignin) is diverted. BoilerTurbogenerator._design
    #     therefore stays frozen at the baseline solid-fueled state (no NG
    #     backfill, full power export), making the FIRST solve_price() read an
    #     artificially low MSSP. Any later full simulate() — the breakeven
    #     sweep or the GSA Monte Carlo below — re-runs _design with the solid
    #     fuel gone, the boiler buys natural gas to backfill steam + plant
    #     electricity, and MSSP jumps. Comparing the pre- and post-resim
    #     numbers looks like "raising pellet price increased MSSP" when it is
    #     really two different simulation states.
    #
    #     Forcing ONE full re-sim here puts every downstream solve_price (this
    #     step, the sweep, the GSA, and the Step-3 2024-price comparison) on
    #     the same consistent boiler balance, so pellet-price increases move
    #     MSSP in the correct (downward) direction.
    #
    #     update_configuration=False re-runs balances along the existing
    #     in-place _path without re-deriving the network (preserving the manual
    #     stream diversion and the appended pellet units). The CAPEX override
    #     survives this: BT._cost() repopulates baseline_purchase_costs every
    #     pass and GasFiredBoilerTurbogenerator.installed_cost reads from it.
    #
    #     NOTE: this changes the Step-2 MSSP off the old (artifact) value to
    #     the consistent one — that is expected, not a regression.
    # ------------------------------------------------------------------
    try:
        resimulate_pellet_system(pellet_result)
        if verbose:
            _bt = pellet_result['F'].BT
            print("  [pellet] Consistency re-sim complete "
                  f"(BT installed cost: ${_bt.installed_cost/1e6:.1f} MM)")
    except Exception as e:
        print(f"  WARNING: consistency re-sim failed — {e}")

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
            sweep_prices = list(np.linspace(0.01, 0.40, 30))

        # Get pellet mass flow (constant — only price changes)
        try:
            plt_kg_hr = pellet_streams['pellet_bagged'].F_mass
        except Exception:
            plt_kg_hr = float('nan')

        rows = []
        from pellet_train import set_pellet_price as _set_price
        for p in sweep_prices:
            if verbose:
                print(f"  Sweeping pellet_price = ${p:.3f}/kg ...")
            try:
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
        # Restore primary price after sweep
        print("DEBUG: restoring pellet price")
        _set_price(pellet_streams, price=pellet_price)
        breakeven_df = pd.DataFrame(rows)
        breakeven_df = pd.DataFrame(rows)
        print("DEBUG: breakeven_df built, shape=", breakeven_df.shape)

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
    # 9. Multi-sheet Excel summary
    # ------------------------------------------------------------------
    try:
        write_pellet_summary_excel(
            pellet_result    = pellet_result,
            baseline_result  = biorefinery_result,
            breakeven_df     = breakeven_df,
            operating_hours  = operating_hours,
            output_dir       = _OUTPUT_DIR,
        )
    except Exception as e:
        print(f"  WARNING: Pellet summary Excel failed — {e}")
    
    # ------------------------------------------------------------------
    # 10. Optional GSA (Monte Carlo + Morris) on the pellet scenario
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
            baseline = pellet_result['baseline_result']['baseline']

            print("\n" + "="*60)
            print("Monte Carlo + Morris — Pellet Scenario")
            print("="*60)

            # Reconstruct _connections from the current live topology.
            # apply_pellet_scenario extends integrated_sys._path in-place,
            # which invalidates the _connections cache (built at construction
            # time before pellet units were added). Rebuilding from
            # s.sink.ins.index(s) gives the correct current sink_index for
            # every stream without touching the global registry.
            class _Conn:
                def __init__(self, stream, sink, sink_index):
                    self.stream     = stream
                    self.sink       = sink
                    self.sink_index = sink_index
                def reconnect(self):
                    self.sink.ins[self.sink_index] = self.stream

            _units_set = set(integrated_sys_pellet.units)
            integrated_sys_pellet._connections = [
                _Conn(s, s.sink, s.sink.ins.index(s))
                for s in integrated_sys_pellet.streams
                if s.sink is not None and s.sink in _units_set
            ]

            models = Construct_Model_At_Scales_SAF(
                [10],                                  # baseline scale only
                integrated_sys_pellet, FE, tea, baseline,
                feedstock_name='poplar',
                pellet_streams=pellet_streams,         # registers pellet price as GSA parameter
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
            import traceback
            traceback.print_exc()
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
    RUN_GSA = True

    # Pellet price for the single-point primary run.
    # PELLET_PRICE_2014 (0.18 $/kg) matches Lynd directly.
    # PELLET_PRICE_2024 (0.331 $/kg) is the inflation-adjusted estimate.
    PRIMARY_PELLET_PRICE = PELLET_PRICE_2014

    # Sweep range for the Dr. Shi breakeven deliverable.
    # 100 points gives ~$0.003/kg resolution across the $0.01–$0.40 range.
    SWEEP_PRICES = list(np.linspace(0.01, 0.40, 100))

    # -----------------------------------------------------------------------
    # 1. Build baseline
    # -----------------------------------------------------------------------
    print("\n" + "="*70)
    print("Step 1 — Building baseline integrated biorefinery (no pellets)")
    print("="*70)
    baseline_result = build_integrated_biorefinery()
    baseline_MSSP   = baseline_result['MSSP_gal']
    print(f"\n  Baseline MSSP: ${baseline_MSSP:.3f}/gal SAF")
    BT = baseline_result['F'].BT
    print(f"  BT installed cost (baseline): ${BT.installed_cost/1e6:.1f} MM")
    # Before — after build_integrated_biorefinery(), before run_pellet_scenario()
    print("BT inlets (baseline):")
    for i, s in enumerate(baseline_result['F'].BT.ins):
        print(f"  [{i}] {s.ID}: {s.F_mass:.1f} kg/hr  solids={s.F_mass - s.imass['Water'] - sum(s.imass[c] for c in ('CO2','CH4','H2','N2','O2') if c in s.chemicals):.1f} kg/hr")
    s66 = baseline_result['F'].BT.ins[0]
    print(f"s66 composition (kg/hr):")
    for chem in s66.chemicals:
        val = s66.imass[chem.ID]
        if val > 0.1:
            print(f"  {chem.ID}: {val:.1f}")
    
    FE = baseline_result['F']

    # Find the gas mixer
    print("BT inlet [1] (should be gas mixer outlet):")
    s67_candidate = FE.BT.ins[1]
    print(f"  ID: {s67_candidate.ID}, F_mass: {s67_candidate.F_mass:.1f} kg/hr")
    if s67_candidate.source is not None:
        gas_mixer = s67_candidate.source
        print(f"  Source unit: {gas_mixer.ID} ({type(gas_mixer).__name__})")
        print(f"  Gas mixer inlets:")
        for i, s in enumerate(gas_mixer.ins):
            print(f"    [{i}] {s.ID}: {s.F_mass:.1f} kg/hr, source={s.source}")
    else:
        print("  No source — stream is a feed, not connected to a mixer")

    # Find biogas stream
    print("\nLooking for biogas stream:")
    integrated_sys = baseline_result['sys']
    for unit in integrated_sys.units:
        for s in unit.outs:
            try:
                if s.imass['CH4'] > 100:
                    print(f"  {s.ID}: {s.F_mass:.1f} kg/hr CH4={s.imass['CH4']:.1f}, source={unit.ID}, sink={s.sink}")
            except Exception:
                pass

    # Find ETJ waste gases
    print("\nLooking for dead-ended gas streams (potential ETJ waste gases):")
    for unit in integrated_sys.units:
        for s in unit.outs:
            try:
                if s.sink is None and s.F_mass > 10 and s.phase == 'g':
                    print(f"  {s.ID}: {s.F_mass:.1f} kg/hr, source={unit.ID}")
            except Exception:
                pass

    # -----------------------------------------------------------------------
    # 2. Pellet scenario: primary price point + breakeven sweep
    # -----------------------------------------------------------------------
    print("\n" + "="*70)
    print("Step 2 — Applying pellet scenario and running breakeven sweep")
    print("="*70)
    # -----------------------------------------------------------------------
    pellet_result = run_pellet_scenario(
        biorefinery_result=baseline_result,
        pellet_price=PRIMARY_PELLET_PRICE,
        run_sweep=True,
        sweep_prices=SWEEP_PRICES,
        run_gsa=RUN_GSA,
        verbose=True,
    )
    # After — after run_pellet_scenario()
    print("BT inlets (pellet scenario):")
    for i, s in enumerate(pellet_result['F'].BT.ins):
        print(f"  [{i}] {s.ID}: {s.F_mass:.1f} kg/hr")
    # HR-1 diagnostic: verify MSSP swing is physically reasonable
    # -----------------------------------------------------------------------

    
    _tea   = pellet_result['tea']
    _sys   = pellet_result['sys']
    _saf   = pellet_result['SAF_stream']
    _hr    = operating_hours

    _saf_kg_yr  = _saf.F_mass * _hr
    _saf_gal_yr = _saf_kg_yr / SAF_density_kggal

    print("\n========== HR-1 DIAGNOSTIC ==========")
    print(f"  SAF production:      {_saf_gal_yr/1e6:.3f} MM gal/yr")
    print(f"  SAF production:      {_saf_kg_yr/1e6:.1f} MM kg/yr")
    print()
    print(f"  tea.sales:           ${_tea.sales/1e6:.2f} MM/yr")
    print(f"  tea.material_cost:   ${_tea.material_cost/1e6:.2f} MM/yr")
    print(f"  tea.utility_cost:    ${_tea.utility_cost/1e6:.2f} MM/yr")
    print(f"  tea.AOC:             ${_tea.AOC/1e6:.2f} MM/yr")
    print(f"  tea.TCI:             ${_tea.TCI/1e6:.1f} MM")
    print(f"  tea.FCI:             ${_tea.FCI/1e6:.1f} MM")
    print()

    # Break out every product stream contributing to sales
    print("  Sales breakdown (all system.products with price > 0):")
    _total_sales = 0.0
    for s in _sys.products:
        if getattr(s, 'price', 0) and s.price > 0:
            rev = s.cost * _hr
            _total_sales += rev
            print(f"    {s.ID:<25} {s.F_mass:>10,.1f} kg/hr  "
                f"@ ${s.price:.4f}/kg  = ${rev/1e6:.3f} MM/yr")
    print(f"    {'TOTAL':<25} {'':>10}        = ${_total_sales/1e6:.3f} MM/yr")
    print(f"    tea.sales check:                   ${_tea.sales/1e6:.3f} MM/yr")
    print()

    # Cross-check: at baseline MSSP, what was SAF revenue?
    _baseline_saf_rev = baseline_MSSP * SAF_density_kggal * _saf_kg_yr   # $/yr at baseline price... wait
    # Actually: MSSP_kg * saf_kg_yr = total required revenue to break even
    _mssp_kg_pellet = pellet_result.get('MSSP_gal_pellet', 0) / SAF_density_kggal
    _mssp_kg_base   = baseline_MSSP / SAF_density_kggal

    print(f"  Implied SAF revenue at pellet MSSP:  ${_mssp_kg_pellet * _saf_kg_yr / 1e6:.1f} MM/yr")
    print(f"  Implied SAF revenue at baseline MSSP:${_mssp_kg_base   * _saf_kg_yr / 1e6:.1f} MM/yr")
    print(f"  Difference (= pellet benefit, gross): "
        f"${(_mssp_kg_base - _mssp_kg_pellet) * _saf_kg_yr / 1e6:.1f} MM/yr")
    print()
    print(f"  Actual pellet revenue in tea.sales:  "
        f"${pellet_result['pellet_streams']['pellet_bagged'].cost * _hr / 1e6:.2f} MM/yr")
    print("======================================\n")
    _tea = pellet_result['tea']
    _sys = pellet_result['sys']

    print("\n  tea.sales breakdown via tea._system.products:")
    for s in _sys.products:
        if getattr(s, 'price', 0) and s.price > 0:
            rev = s.F_mass * s.price * _tea.operating_hours / 1e6
            print(f"    {s.ID:30s} {s.F_mass:10.1f} kg/hr  @ ${s.price:.4f}/kg  = ${rev:.3f} MM/yr")

    print("\n  Streams with price>0 NOT in tea._system.products:")
    prod_set = set(_sys.products)
    for s in _sys.streams:
        if getattr(s, 'price', 0) > 0 and s not in prod_set:
            rev = s.F_mass * s.price * _tea.operating_hours / 1e6
            sink_id = getattr(s.sink, 'ID', 'None')
            print(f"    {s.ID:30s} {s.F_mass:10.1f} kg/hr  @ ${s.price:.4f}/kg  = ${rev:.3f} MM/yr  sink={sink_id}")
    print(f"tea.operating_hours: {_tea.operating_hours}")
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
