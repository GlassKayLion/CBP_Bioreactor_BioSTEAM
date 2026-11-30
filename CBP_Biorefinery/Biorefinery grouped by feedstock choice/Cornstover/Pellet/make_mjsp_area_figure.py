"""
Make a Bartling et al. (2021)-style MJSP-by-process-area figure for SAF Configs A and B.

Usage
    python make_mjsp_area_figure.py baseline_report_saf_A.xlsx baseline_report_saf_B.xlsx \
        SAF_MJSP_BREAKDOWN.xlsx out/

Inputs
  - BioSTEAM report workbooks for A and B (sheets "Itemized costs", "Utilities")
  - SAF_MJSP_BREAKDOWN.xlsx: text output of mesp_contribution_breakdown (sheets "SAF A", "SAF B")
Outputs (in out/)
  - mjsp_by_area_A.csv, mjsp_by_area_B.csv  ($/gal SAF by area x cost category)
  - mjsp_by_area_A_vs_B.png / .pdf / .svg

Allocation rules
  - Areas: Kay's "Unit area" definitions (KAY_AREA). Units absent from that table
    (no electricity row) are assigned in CLAUDE_AREA -- confirm these.
  - Raw materials: assigned to the area of the unit that consumes the stream.
  - Utilities: per-unit, per-agent costs from the Utilities sheet ($/hr x 8410 h/yr),
    assigned to the unit's area. Electricity consumption -> "Process electricity";
    generation (negative rows: BT, biogas turbine expander) -> credit in Utilities, split
    into the part covering on-site consumption and the part exported.
  - Capital recovery charge (depreciation + average income tax + average ROI) and fixed
    operating costs: allocated by each unit's share of total direct cost,
    TDC_unit = installed x 1.175 (ISBL) or installed x 1.0 (OSBL). The OSBL set is
    inferred: it reproduces the reported FCI to within 0.02 % -- confirm vs tea.OSBL_units.
  - Co-product credits: RD + RN revenue taken from A (identical RD/RN flows in A and B);
    pellet revenue = B net credit - A net credit = $52.70 MM/yr, i.e. $0.2154/kg of bagged
    pellets. Consistent with the pellet price in the uncertainty tables (0.22 USD/kg as
    displayed; EIA Monthly Densified Biomass Fuel Report, 2024).
"""
import re, sys, json
from pathlib import Path
import openpyxl
import pandas as pd

HOURS = 8410.0  # operating hours; verified: per-agent $/hr x 8410 reproduces itemized utility costs

# ---------------------------------------------------------------- unit -> area
AREAS = [  # top-to-bottom plotting order; area names are Kay's (report "Unit area" column)
    "Delivered feedstock",
    "Feedstock processing",
    "Consolidated bioprocessing",
    "Ethanol recovery",
    "Ethanol to Jet",
    "Waste water treatment",
    "Pellet production",
    "Utilities",
    "Co-product sales",
]
# (1) Kay's definitions, verbatim from the B report Utilities sheet "Unit area" column
KAY_AREA = {
    "R337": "Consolidated bioprocessing", "BiogasTurbine_AirComp": "Ethanol recovery",
    "WWTC": "Waste water treatment", "S401": "Ethanol recovery", "CWP": "Utilities",
    "U_PLT3": "Pellet production", "CT": "Utilities", "U101": "Feedstock processing",
    "BiogasTurbine_FuelComp": "Utilities", "K201": "Ethanol to Jet", "D_PLT1": "Pellet production",
    "U_PLT1": "Pellet production", "T6_LiveSteamRec_Compressor": "Ethanol to Jet",
    "U_PLT2": "Pellet production", "U_PLT6": "Pellet production", "U401": "Ethanol recovery",
    "PWC": "Utilities", "ADP": "Utilities", "T302": "Ethanol recovery", "FWT": "Utilities",
    "P401": "Ethanol recovery", "P402": "Ethanol recovery", "U_PLT4": "Pellet production",
    "P201": "Ethanol to Jet", "T6_LiveStripper": "Ethanol recovery",
    "CSL_storage": "Consolidated bioprocessing", "U_PLT5": "Pellet production",
    "Urea_storage": "Consolidated bioprocessing", "T6_LivePastFeedPump": "Ethanol recovery",
    "T6_LiveRectification": "Ethanol recovery", "P403": "Utilities",
    "T6_LiveCleanSteamFeedPump": "Ethanol recovery", "D301": "Ethanol recovery",
    "P701": "Ethanol recovery", "D201": "Ethanol to Jet", "D302": "Ethanol to Jet",
    "D202": "Ethanol to Jet", "K202": "Ethanol to Jet", "BiogasTurbine_Expander": "Utilities",
}
# (2) Units absent from Kay's table (no electricity row) -- assigned by Claude, to confirm
CLAUDE_AREA = {
    "BT": "Utilities", "T6_TurbineExhaustHRX": "Utilities", "CIP": "Utilities",
    "T6_LivePastSteamHX": "Ethanol recovery", "T6_StripperRecoveredSteam": "Ethanol recovery",
    "T6_LiveFeedwaterPreheater": "Ethanol recovery",
    "PastTank1": "Consolidated bioprocessing", "PastTank2": "Consolidated bioprocessing",
    "H401": "Ethanol recovery", "H402": "Ethanol recovery", "H403": "Ethanol recovery",
    "D401": "Ethanol recovery", "T701": "Ethanol recovery", "T702": "Ethanol recovery",
    "P702": "Ethanol recovery", "T703": "Ethanol recovery",
    **{u: "Ethanol to Jet" for u in [
        "R201", "R202", "R203", "M3", "T201", "T202", "H201", "H202", "H203", "H204", "H205",
        "H301", "H302", "H303", "H602", "T102", "T501", "T502", "T503"]},
}
assert not set(KAY_AREA) & set(CLAUDE_AREA)
UNIT_AREA = {**KAY_AREA, **CLAUDE_AREA}
OSBL = {"BT", "WWTC", "CT", "CWP", "PWC", "ADP", "CIP", "FWT"}
ISBL_FACTOR = 1.0 + 0.04 + 0.09 + 0.045  # warehouse + site development + additional piping, on ISBL only

# breakdown raw-material line -> area
RAW_AREA = {  # raw material -> area of the consuming unit
    "water_for_solids_loading": "Consolidated bioprocessing",  # M_slurry, upstream of R337
    "CSL": "Consolidated bioprocessing", "Urea_purchased": "Consolidated bioprocessing",
    "denaturant": "Ethanol recovery",  # T702
    "Hydrogen_In": "Ethanol to Jet", "Dehyd_cat_replacement": "Ethanol to Jet",
    "Olig_cat_replacement": "Ethanol to Jet", "Hydgn_cat_replacement": "Ethanol to Jet",
    "caustic": "Waste water treatment",  # R602 (A only)
    "FGD_lime": "Utilities", "boiler_chemicals": "Utilities",  # BT
    "cooling_tower_chemicals": "Utilities",
}
CATS = ["Capital recovery charge", "Materials, purchased utilities & waste", "Fixed costs",
        "Natural gas", "Process electricity", "Co-product sales",
        "Generated electricity used on site", "Generated electricity exported"]


def read_itemized(f):
    ws = openpyxl.load_workbook(f, read_only=True, data_only=True)["Itemized costs"]
    return {r[0]: dict(installed=r[4] * 1e6, utility=r[3] * 1e6)
            for r in ws.iter_rows(values_only=True) if r[0] and isinstance(r[2], (int, float))}


def read_utilities(f):
    """{unit: [(agent, $/yr)]} from the Utilities sheet."""
    ws = openpyxl.load_workbook(f, read_only=True, data_only=True)["Utilities"]
    out, agent, mode = {}, None, None
    for r in ws.iter_rows(values_only=True):
        if r[1] in ("Unit operation", "Unit Operation"):
            agent = r[0] if r[0] is not None else "(unnamed)"
            mode = "heat" if r[2] == "Duty (kJ/hr)" else "other"
            continue
        if agent is None or r[0] is None or not isinstance(r[2], (int, float)):
            continue
        cost_h = r[4] if mode == "heat" else r[3]
        out.setdefault(r[0], []).append((agent, cost_h * HOURS))
    return out


def read_breakdown(f, sheet):
    ws = openpyxl.load_workbook(f, read_only=True, data_only=True)[sheet]
    lines, gal = {}, None
    for (txt,) in ws.iter_rows(values_only=True, max_col=1):
        if not txt:
            continue
        m = re.match(r"\s+(.+?)\s+\$\s*(-?[\d.]+)/gal\s+\(\$\s*(-?[\d,]+)/yr\)", txt)
        if m:
            lines[m.group(1).strip()] = float(m.group(3).replace(",", ""))
        m = re.search(r"SOLVED MESP.*\$\s*(-?[\d.]+)/gal", txt)
        if m:
            lines["_solved"] = float(m.group(1))
        m = re.search(r"production used for /gal figures:\s*([\d,]+)", txt)
        if m:
            gal = float(m.group(1).replace(",", ""))
    return lines, gal


def allocate(report, bd_lines, gal, coproduct_rows):
    it, ut = read_itemized(report), read_utilities(report)
    missing = [u for u in it if u not in UNIT_AREA]
    assert not missing, f"units without an area: {missing}"
    tbl = {a: {c: 0.0 for c in CATS} for a in AREAS}

    # feedstock and raw materials
    tbl["Delivered feedstock"]["Materials, purchased utilities & waste"] += bd_lines["Feedstock"]
    for name, area in RAW_AREA.items():
        if name in bd_lines:
            tbl[area]["Materials, purchased utilities & waste"] += bd_lines[name]
    known = set(RAW_AREA) | {"Feedstock", "Co-product credits / disposal costs (net)", "Utilities",
                             "Fixed operating costs", "Capital depreciation", "Average income tax",
                             "Average return on investment (residual)", "_solved"}
    unmapped = [k for k in bd_lines if k not in known]
    assert not unmapped, f"breakdown lines not mapped: {unmapped}"

    # utilities by unit and agent
    gen = 0.0  # total electricity generation credit, $/yr (negative)
    use = 0.0  # total electricity consumption cost, $/yr (positive)
    for u, rows in ut.items():
        area = UNIT_AREA[u]
        for agent, cost in rows:
            if agent == "Electricity":
                if cost >= 0:
                    tbl[area]["Process electricity"] += cost
                    use += cost
                else:
                    assert area == "Utilities", f"generation outside Utilities: {u}"
                    gen += cost
                continue
            cat = "Natural gas" if agent == "Natural gas" else "Materials, purchased utilities & waste"
            tbl[area][cat] += cost
    # split generation credit (Bartling convention): the part that covers on-site
    # consumption vs the part exported to the grid
    on_site = -min(-gen, use)
    tbl["Utilities"]["Generated electricity used on site"] += on_site
    tbl["Utilities"]["Generated electricity exported"] += gen - on_site

    # capital recovery and fixed costs by TDC share
    tdc = {u: v["installed"] * (1.0 if u in OSBL else ISBL_FACTOR) for u, v in it.items()}
    tot = sum(tdc.values())
    crc = bd_lines["Capital depreciation"] + bd_lines["Average income tax"] + \
        bd_lines["Average return on investment (residual)"]
    fixed = bd_lines["Fixed operating costs"]
    for u, w in tdc.items():
        tbl[UNIT_AREA[u]]["Capital recovery charge"] += crc * w / tot
        tbl[UNIT_AREA[u]]["Fixed costs"] += fixed * w / tot

    # co-products: list of (label, $/yr), negative = credit
    seg = []
    for label, val in coproduct_rows:
        tbl["Co-product sales"]["Co-product sales"] += val
        seg.append((label, val / gal))

    df = pd.DataFrame(tbl).T.loc[AREAS, CATS] / gal  # $/gal
    util_sum = sum(c for rows in ut.values() for _, c in rows)
    checks = dict(
        sum_of_areas=df.values.sum(),
        solved_mjsp=bd_lines["_solved"],
        utilities_from_sheet=util_sum, utilities_in_breakdown=bd_lines["Utilities"],
        coproducts_total=sum(v for _, v in coproduct_rows),
        coproducts_in_breakdown=bd_lines["Co-product credits / disposal costs (net)"],
    )
    return df, seg, checks




# =============================================================================
# Figure
# =============================================================================
COLORS = {  # fixed categorical order (validated palette; adjacent pairs pass CVD checks)
    "Capital recovery charge": "#2a78d6",
    "Materials, purchased utilities & waste": "#eb6834",
    "Fixed costs": "#1baf7a",
    "Natural gas": "#eda100",
    "Process electricity": "#e87ba4",
    "Co-product sales": "#008300",
    "Generated electricity used on site": "#6250d6",
    "Generated electricity exported": "#e34948",
}
assert list(COLORS) == CATS
FONT_PT = 12
INK, INK2, GRID, SURF = "#0b0b0b", "#52514e", "#d9d8d4", "#ffffff"


def plot(results, outdir, xlim=(-4.0, 2.8), bar_height=0.62):
    """results: {"A": (df, seg, mjsp), "B": (...)}; df in $/gal, rows = AREAS, cols = CATS."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    plt.rcParams.update({
        # Arial first; Liberation Sans (metric-identical to Arial) only if Arial is not installed
        "font.family": "sans-serif", "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
        "font.size": FONT_PT, "axes.labelsize": FONT_PT, "xtick.labelsize": FONT_PT,
        "ytick.labelsize": FONT_PT, "legend.fontsize": FONT_PT,
        "axes.edgecolor": INK2, "axes.linewidth": 0.8,
        "svg.fonttype": "none",            # SVG keeps live text in the font named above
        "pdf.fonttype": 42, "ps.fonttype": 42,  # embed TrueType so text stays editable
    })
    keys = list(results)
    fig, axes = plt.subplots(len(keys), 1, figsize=(10, 12.5), sharex=True)
    for ax, key, letter in zip(axes, keys, "abcdefgh"):
        df, seg, mjsp = results[key]
        rows = list(df.index)
        ypos = {r: len(rows) - 1 - i for i, r in enumerate(rows)}
        for r in rows:
            y = ypos[r]
            pos, neg = 0.0, 0.0
            if r == "Co-product sales":
                for label, val in seg:
                    ax.barh(y, val, left=neg, height=bar_height, color=COLORS["Co-product sales"],
                            edgecolor=SURF, linewidth=1.0)
                    ax.text(neg + val / 2, y, label, ha="center", va="center", color="white")
                    neg += val
            else:
                for c in df.columns:
                    v = df.loc[r, c]
                    if abs(v) < 1e-9:
                        continue
                    ax.barh(y, v, left=pos if v > 0 else neg, height=bar_height,
                            color=COLORS[c], edgecolor=SURF, linewidth=1.0)
                    if v > 0:
                        pos += v
                    else:
                        neg += v
            if pos < 1e-9 and neg > -1e-9:   # area absent in this configuration: no bar, no label
                continue
            net = df.loc[r].sum()
            lab = f"{'−' if net < 0 else ''}${abs(net):.2f}"
            if neg < -1e-9:   # net label left of the negative end, else right of the positive end
                ax.text(neg - 0.06, y, lab, ha="right", va="center", color=INK)
            else:
                ax.text(pos + 0.06, y, lab, ha="left", va="center", color=INK)
        ax.set_yticks([ypos[r] for r in rows], rows, color=INK)
        ax.tick_params(axis="y", length=0)
        ax.set_xlim(*xlim)
        ax.set_ylim(-0.6, len(rows) - 0.4)
        ax.axvline(0, color=INK, linewidth=0.9, zorder=3)
        ax.grid(axis="x", color=GRID, linewidth=0.6, linestyle="--")
        ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        ax.xaxis.set_tick_params(labelbottom=True)
        ax.text(-0.01, 1.02, letter, transform=ax.transAxes, fontweight="bold",
                ha="right", va="bottom", color=INK)
        ax.text(0.03, 0.97, f"Config {key}\nMJSP ${mjsp:.2f}/gal", transform=ax.transAxes,
                ha="left", va="top", color=INK,
                bbox=dict(boxstyle="square,pad=0.5", fc="white", ec=INK2, lw=0.8))
    axes[-1].set_xlabel("Contribution to MJSP (USD per gallon SAF)", color=INK)
    handles = [Patch(facecolor=v, edgecolor="none", label=k) for k, v in COLORS.items()]
    fig.legend(handles=handles, loc="upper center", ncol=2, frameon=False,
               bbox_to_anchor=(0.55, 1.0), handlelength=1.4, columnspacing=1.5)
    fig.tight_layout(rect=(0, 0, 1, 0.915), h_pad=2.0)
    outdir = Path(outdir)
    for ext in ("png", "pdf", "svg"):
        fig.savefig(outdir / f"mjsp_by_area_A_vs_B.{ext}", dpi=300)
    plt.close(fig)


# =============================================================================
# Command line
# =============================================================================
if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("report_A", type=Path, help="BioSTEAM report workbook for Config A")
    ap.add_argument("report_B", type=Path, help="BioSTEAM report workbook for Config B")
    ap.add_argument("breakdown", type=Path, help="SAF_MJSP_BREAKDOWN.xlsx (sheets 'SAF A', 'SAF B')")
    ap.add_argument("outdir", type=Path, help="output folder for CSVs and figure")
    a = ap.parse_args()
    a.outdir.mkdir(parents=True, exist_ok=True)

    bdA, galA = read_breakdown(a.breakdown, "SAF A")
    bdB, galB = read_breakdown(a.breakdown, "SAF B")
    rdrn = bdA["Co-product credits / disposal costs (net)"]            # A credits RD + RN only
    pellets = bdB["Co-product credits / disposal costs (net)"] - rdrn   # = $0.2154/kg pellets; see docstring
    dfA, segA, chkA = allocate(a.report_A, bdA, galA, [("RD + RN", rdrn)])
    dfB, segB, chkB = allocate(a.report_B, bdB, galB, [("RD + RN", rdrn), ("Fuel pellets", pellets)])
    for lab, df, chk in (("A", dfA, chkA), ("B", dfB, chkB)):
        df.round(5).to_csv(a.outdir / f"mjsp_by_area_{lab}.csv")
        gap = chk["sum_of_areas"] - chk["solved_mjsp"]
        print(f"Config {lab}: sum of areas ${chk['sum_of_areas']:.5f}/gal vs solved MJSP "
              f"${chk['solved_mjsp']:.4f}/gal (gap {gap:+.5f})")
        assert abs(gap) < 1e-3, "area allocation does not reproduce the solved MJSP"
    plot({"A": (dfA, segA, chkA["solved_mjsp"]), "B": (dfB, segB, chkB["solved_mjsp"])}, a.outdir)
    print("figure written to", a.outdir)
