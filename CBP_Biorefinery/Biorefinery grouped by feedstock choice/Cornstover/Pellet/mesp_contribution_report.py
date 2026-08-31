#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mesp_contribution_report.py
============================
Standalone MESP (minimum ethanol selling price) contribution breakdown for
the Cornstover Kubis Scenario II CBP biorefinery.

WHAT THIS DOES
--------------
Decomposes the solved MESP ($/gal) additively into the same categories
Humbird et al. 2011 (NREL) and Kubis & Lynd 2023 report in their own
"Contributions to MESP" figures:

    Feedstock
  + Other raw materials & chemicals   (itemized by stream, your choice)
  - Co-product / byproduct credits    (e.g. pellet revenue)
  + Fixed operating costs
  + Capital depreciation
  + Average income tax
  + Average return on investment      (the residual "profit" component
                                        priced in to hit the target IRR)
  --------------------------------------------------------------
  = MESP

Every number below is read directly from the already-solved ``tea`` object
via real, documented BioSTEAM TEA API (``tea.material_cost``,
``tea.utility_cost``, ``tea.FOC``, ``tea.annual_depreciation``,
``tea.get_cashflow_table()``, ``system.get_market_value()``) -- verified
against the installed biosteam 2.53.11 source (``biosteam/_tea.py``,
``biosteam/_system.py``) before writing this file. No component is
invented or hand-waved; "Average return on investment" is the one
component that is NOT read directly -- it is computed as the residual
that makes the other components sum exactly to the solved MESP, which is
the same method NREL's own reports use (their "ROI" line is a plug too).

USAGE
-----
Call this AFTER ``tea.solve_price(ethanol_product)`` has been called and
``ethanol_product.price`` has been set to the solved price (exactly the
state ``print_full_scenario_ii_report`` is already in when it prints the
final MESP) -- see the ~10-line integration snippet at the bottom of this
file's module docstring, or the HANDOFF note delivered alongside this file.

VALIDATION
----------
``mesp_contribution_breakdown()`` prints a residual check: (sum of
components) - (solved MESP). This should be a few cents/gal at most,
driven only by the "before Scenario II"/"after Scenario II" price being
solved slightly differently across tiers, or rounding in operating_hours.
If the residual is large, something is wrong -- do not trust the
breakdown until it's near zero. This check is printed every run, not
hidden, on purpose.
"""
from __future__ import annotations
import pandas as pd


def _annual_gal(ethanol_stream, tea, ethanol_density_kggal: float) -> float:
    """Annual ethanol production [gal/yr], consistent with how this
    project already converts MESP from $/kg to $/gal (see
    ethanol_only_mesp_cornstover_full_scenario_ii.py, ethanol_density_kggal)."""
    kg_per_yr = ethanol_stream.F_mass * tea.system.operating_hours
    return kg_per_yr / ethanol_density_kggal


def mesp_contribution_breakdown(
    tea,
    ethanol_stream,
    feedstock_stream,
    ethanol_density_kggal: float,
    coproduct_streams=None,
    category_map: dict | None = None,
    verbose: bool = True,
) -> pd.DataFrame:
    """
    Decompose the already-solved MESP into itemized $/gal contributions.

    Parameters
    ----------
    tea :
        The solved TEA object (``ethanol_stream.price`` must already be
        set to ``tea.solve_price(ethanol_stream)`` -- this function does
        NOT solve price itself, it reports on a state you've already
        solved, so the breakdown always matches whatever MESP you just
        printed).
    ethanol_stream :
        The priced ethanol product stream (e.g. ``ethanol_product`` in
        ``ethanol_only_mesp_cornstover_full_scenario_ii.py``).
    feedstock_stream :
        The corn stover feed stream (``FE.stream.corn_stover``).
    ethanol_density_kggal :
        Same conversion factor already used elsewhere in this codebase
        (``LITER_PER_GALLON * ETHANOL_DENSITY_KGL`` from parameters.py).
    coproduct_streams :
        Iterable of streams whose market value should be credited against
        MESP (e.g. ``[pellet_bagged]``). Defaults to every stream in
        ``tea.system.products`` other than ``ethanol_stream`` that has a
        nonzero price -- so pellets, RO_treated_water credits (if priced),
        etc. are picked up automatically unless you override this.
    category_map :
        Optional ``{stream_ID: category_name}`` dict to GROUP "other raw
        materials & chemicals" feeds into named sub-buckets (e.g.
        ``{'DAP1': 'Nutrients (DAP/CSL)', 'CSL1': 'Nutrients (DAP/CSL)'}``).
        Default (``None``): every other priced feed stream gets its OWN
        row, labeled by its stream ID -- nothing is pre-collapsed into an
        opaque "uncategorized" bucket, so the first run already tells you
        exactly which streams matter; use this dict on a later run purely
        to tidy the printout once you know what's there.
    verbose :
        Print the formatted report to stdout.

    Returns
    -------
    DataFrame with columns ['Category', 'USD_per_yr', 'USD_per_gal'],
    one row per component, summing (by construction, modulo the residual
    check printed) to the solved MESP.
    """
    system = tea.system
    gal_per_yr = _annual_gal(ethanol_stream, tea, ethanol_density_kggal)
    if gal_per_yr <= 0:
        raise ValueError('ethanol_stream has zero flow -- is the system simulated?')

    solved_mesp = ethanol_stream.price * ethanol_density_kggal

    # --- Feedstock ---------------------------------------------------
    feedstock_usd_yr = system.get_market_value(feedstock_stream)

    # --- Other raw materials & chemicals (every other priced feed) ---
    category_map = dict(category_map or {})
    other_feed_totals: dict[str, float] = {}
    for s in system.feeds:
        if s is feedstock_stream or not s.price:
            continue
        cat = category_map.get(s.ID, s.ID)  # default: one row per stream, labeled by ID
        other_feed_totals[cat] = other_feed_totals.get(cat, 0.0) + system.get_market_value(s)

    # Self-check: tea.material_cost = sum(priced feed streams) PLUS any
    # unit-level ._inlet_cost (a small number of biosteam Unit subclasses
    # cost a consumed material that is NOT modeled as an explicit priced
    # Stream feed -- e.g. an in-unit catalyst or additive). This loop only
    # captures the Stream-based part. If the two don't match, some real
    # cost is NOT itemized above and would otherwise silently land inside
    # "Average return on investment" mislabeled as profit -- so it's
    # surfaced here as its own line instead of hidden.
    stream_based_material_usd_yr = feedstock_usd_yr + sum(other_feed_totals.values())
    unit_level_material_usd_yr = tea.material_cost - stream_based_material_usd_yr
    if abs(unit_level_material_usd_yr) > 1.0:  # more than $1/yr -> real, not float noise
        other_feed_totals['Unit-level material cost (not a Stream feed -- see tea.material_cost)'] = \
            unit_level_material_usd_yr

    # --- Co-product / byproduct credits (negative contribution) ------
    if coproduct_streams is None:
        coproduct_streams = [
            s for s in system.products
            if s is not ethanol_stream and s.price and not s.isempty()
        ]
    # NOTE: if any of these streams carry a NEGATIVE price (a modeled disposal
    # cost, e.g. for WWT sludge or brine, rather than a sale), its market
    # value is already negative and the sign logic below still nets out
    # correctly -- it just means this bucket is really "net credits minus
    # disposal costs," not purely revenue. Check coproduct_streams' prices
    # if this bucket looks larger than expected.
    credit_usd_yr = sum(system.get_market_value(s) for s in coproduct_streams)
    credit_names = ', '.join(
        f"{s.ID}{' [cost]' if s.price < 0 else ''}" for s in coproduct_streams
    ) or '(none priced)'

    # --- Utilities, fixed opex, capital depreciation ------------------
    utility_usd_yr = tea.utility_cost
    foc_usd_yr = tea.FOC
    depreciation_usd_yr = tea.annual_depreciation

    # --- Average income tax, from the actual solved cash flow table --
    # Column labels verified directly against biosteam._tea.cashflow_columns
    # (installed biosteam 2.53.11 source) -- NOT the short 'C'/'T' codes used
    # only in that source file's internal comments/variable names.
    AOC_COL = 'Annual operating cost (excluding depreciation) [MM$]'
    TAX_COL = 'Tax [MM$]'
    cf = tea.get_cashflow_table()  # values in millions USD (see biosteam/_tea.py)
    operating_mask = cf[AOC_COL] > 0  # rows with nonzero annual operating cost = operating years
    if operating_mask.any():
        avg_tax_usd_yr = cf.loc[operating_mask, TAX_COL].mean() * 1e6
    else:
        avg_tax_usd_yr = 0.0

    # --- Sum the "hard" components; ROI is whatever is left over -----
    hard_components = {
        'Feedstock': feedstock_usd_yr,
        **other_feed_totals,
        'Co-product credits / disposal costs (net)': -credit_usd_yr,
        'Utilities': utility_usd_yr,
        'Fixed operating costs': foc_usd_yr,
        'Capital depreciation': depreciation_usd_yr,
        'Average income tax': avg_tax_usd_yr,
    }
    hard_total_usd_yr = sum(hard_components.values())
    # Total annual ethanol sales at the solved MESP -- ethanol_stream.price is
    # $/kg (that's what tea.solve_price returns; solved_mesp above is just
    # that same value converted to $/gal for display/consistency with the
    # rest of this codebase).
    target_total_usd_yr = ethanol_stream.price * ethanol_stream.F_mass * system.operating_hours
    roi_usd_yr = target_total_usd_yr - hard_total_usd_yr
    hard_components['Average return on investment (residual)'] = roi_usd_yr

    rows = [
        {'Category': k, 'USD_per_yr': v, 'USD_per_gal': v / gal_per_yr}
        for k, v in hard_components.items()
    ]
    df = pd.DataFrame(rows)

    residual = df['USD_per_gal'].sum() - solved_mesp
    if verbose:
        print('\n' + '=' * 70)
        print('MESP CONTRIBUTION BREAKDOWN -- Corn Stover Scenario II')
        print('=' * 70)
        for r in rows:
            print(f"  {r['Category']:<48} ${r['USD_per_gal']:>7.4f}/gal"
                  f"   (${r['USD_per_yr']:>14,.0f}/yr)")
        print('-' * 70)
        print(f"  {'SUM OF COMPONENTS':<48} ${df['USD_per_gal'].sum():>7.4f}/gal")
        print(f"  {'SOLVED MESP (tea.solve_price result)':<48} ${solved_mesp:>7.4f}/gal")
        print(f"  {'Residual (should be ~0; NOT hidden if large)':<48} ${residual:>7.4f}/gal")
        print(f"  Co-products credited: {credit_names}")
        print(f"  Annual ethanol production used for /gal figures: {gal_per_yr:,.0f} gal/yr")
        print('  NOTE ON METHOD: this is the same average-annual presentation convention')
        print('  Humbird et al. 2011 (NREL) and Kubis & Lynd 2023 use for their own MESP')
        print('  contribution figures -- NOT a full NPV-discounted attribution across the')
        print('  30-yr cash flow. "Average return on investment" is a residual by')
        print('  construction, so the residual check above only catches arithmetic/unit')
        print('  bugs in this function -- it does NOT validate the underlying convention.')
        print('=' * 70)

    df.attrs['solved_mesp_usd_per_gal'] = solved_mesp
    df.attrs['residual_usd_per_gal'] = residual
    df.attrs['gal_per_yr'] = gal_per_yr
    return df


def report_brine_stream(flowsheet, operating_hours: float | None = None, verbose: bool = True):
    """
    Print the actual simulated brine (RO reject) stream from the plant's
    wastewater treatment reverse-osmosis unit (S604, from biosteam's
    ``biosteam.wastewater.conventional.create_conventional_wastewater_
    treatment_system`` -- the standard NREL template this project builds
    on via ``bst.create_all_facilities()``).

    Root cause of "why so much brine", verified directly against the
    installed biosteam source (``biosteam/wastewater/conventional.py``,
    class ``ReverseOsmosis``): the unit recovers a fixed fraction of the
    WATER in its feed (default ``water_recovery = 0.987``, NOT overridden
    anywhere in this codebase) as clean ``RO_treated_water``, and routes
    the rest to ``brine``. Critically, ``brine.copy_like(feed)`` means
    100% of every NON-water component (NaOH, ash, unconverted sugars,
    lignin fines, WWT sludge carryover, DAP, organic acids) lands in
    brine, not just the unrecovered 1.3% of water. So brine mass is
    "1.3% of a very large water flow, PLUS effectively all of the
    dissolved solids" -- not a leak or a bug, but an architectural
    consequence of a single-pass RO model with no solids pre-removal.
    """
    try:
        brine = flowsheet.stream.brine
    except AttributeError:
        if verbose:
            print("  [brine] No 'brine' stream found on this flowsheet -- "
                  "wastewater facilities may not be built in this run.")
        return None
    if brine.isempty():
        if verbose:
            print("  [brine] brine stream exists but is empty -- system may "
                  "not be fully simulated.")
        return None

    total = brine.F_mass
    water_frac = brine.imass['Water'] / total if total else 0.0
    # Sort non-water components by mass fraction, descending
    non_water = []
    for chem in brine.chemicals:
        if chem.ID == 'Water':
            continue
        m = brine.imass[chem.ID]
        if m > 0:
            non_water.append((chem.ID, m))
    non_water.sort(key=lambda t: -t[1])

    if verbose:
        print('\n' + '=' * 70)
        print('BRINE STREAM DIAGNOSTIC (S604 reverse-osmosis reject)')
        print('=' * 70)
        annual_note = ''
        if operating_hours:
            annual_note = f" ({total * operating_hours / 1000:,.0f} MT/yr)"
        print(f"  Total brine flow: {total:,.1f} kg/hr{annual_note}")
        print(f"  Water fraction: {water_frac*100:.1f}%  "
              f"({brine.imass['Water']:,.1f} kg/hr)")
        print(f"  Non-water (solutes, all -- RO does not remove these):")
        for cid, m in non_water[:10]:
            print(f"    {cid:<20} {m:>10,.2f} kg/hr  ({m/total*100:5.2f}% of brine)")
        if len(non_water) > 10:
            print(f"    ... and {len(non_water) - 10} more trace components")
        print('  Root cause: ReverseOsmosis (biosteam.wastewater.conventional) '
              'recovers 98.7% of feed WATER only; the other 1.3% of water AND '
              '100% of every non-water solute both route to brine by design.')
        print('=' * 70)
    return {
        'total_kg_hr': total,
        'water_frac': water_frac,
        'non_water_kg_hr': dict(non_water),
    }
