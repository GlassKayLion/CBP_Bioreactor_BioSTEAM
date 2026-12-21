"""Electricity-demand breakdowns for BioSTEAM systems.

The MSP breakdown records the net power rate of every unit operation.  A
positive rate is electricity consumption and a negative rate is on-site
generation.  This module keeps those quantities separate so that generation
does not become an invalid negative wedge in an electricity-demand pie chart.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

import numpy as np
import pandas as pd


SECTION_COLORS = {
    "CBP fermentation": "#8C5D83",
    "Utilities and facilities": "#97ACC4",
    "Distillation and purification": "#73AAA8",
    "Pellet production": "#A36437",
    "Feed and pasteurization": "#E8C961",
    "Wastewater treatment": "#BD9FB5",
    "Product finishing": "#C75251",
}

FALLBACK_COLORS = (
    "#4E79A7",
    "#F28E2B",
    "#59A14F",
    "#E15759",
    "#B07AA1",
    "#76B7B2",
    "#EDC948",
    "#9C755F",
)


@dataclass(frozen=True)
class ElectricityBreakdown:
    """Calculated electricity flows by process section.

    ``by_unit`` gives the individual unit-operation contributions, including
    unit IDs and descriptive unit types. ``by_section`` aggregates those rows
    into process sections. Net demand is consumption minus generation; a
    negative value denotes net export.
    """

    by_unit: pd.DataFrame
    by_section: pd.DataFrame
    gross_demand_kw: float
    onsite_generation_kw: float
    net_import_kw: float


def _source_tables(source) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    """Return operating- and unit-cost tables from the input source."""
    if isinstance(source, pd.DataFrame):
        return source, None
    operating_costs = getattr(source, "operating_costs", None)
    unit_costs = getattr(source, "unit_costs", None)
    if isinstance(operating_costs, pd.DataFrame):
        if not isinstance(unit_costs, pd.DataFrame):
            unit_costs = None
        return operating_costs, unit_costs
    raise TypeError(
        "source must be an operating-cost DataFrame or an MSPBreakdown "
        "returned by calculate_msp_breakdown"
    )


def calculate_electricity_breakdown(source) -> ElectricityBreakdown:
    """Calculate electricity consumption and generation by process section.

    Parameters
    ----------
    source:
        Either an :class:`~consolidated_bp.msp_breakdown.MSPBreakdown` or its
        ``operating_costs`` dataframe.  The system must have been simulated
        before the MSP breakdown was calculated.

    Returns
    -------
    ElectricityBreakdown
        Section-level electricity flows and plant-wide totals, all in kW.
    """
    operating_costs, unit_costs = _source_tables(source)
    required = {"process_section", "unit_id", "item", "rate", "rate_units"}
    missing = required.difference(operating_costs.columns)
    if missing:
        raise ValueError(
            f"operating-cost table is missing columns: {sorted(missing)}"
        )

    rows = operating_costs.loc[
        operating_costs["item"].eq("Electricity (net)")
        & operating_costs["rate_units"].eq("kW"),
        ["process_section", "unit_id", "rate"],
    ].copy()
    if rows.empty:
        raise ValueError("operating-cost table contains no electricity rows")

    rows["rate"] = pd.to_numeric(rows["rate"], errors="raise")
    if not np.isfinite(rows["rate"]).all():
        raise ValueError("electricity rates must be finite")

    if "unit_type" in operating_costs.columns:
        unit_types = operating_costs.loc[rows.index, "unit_type"]
        rows["unit_type"] = unit_types
    elif unit_costs is not None and {"unit_id", "unit_type"}.issubset(
        unit_costs.columns
    ):
        unit_types = (
            unit_costs[["unit_id", "unit_type"]]
            .dropna(subset=["unit_id"])
            .drop_duplicates(subset=["unit_id"])
            .set_index("unit_id")["unit_type"]
        )
        rows["unit_type"] = rows["unit_id"].map(unit_types)
    else:
        rows["unit_type"] = pd.NA

    # Clip each unit before section aggregation. This preserves a facility's
    # consumption even when another unit in its section generates more power.
    rows["consumption_kw"] = rows["rate"].clip(lower=0.0)
    rows["generation_kw"] = -rows["rate"].clip(upper=0.0)

    by_unit = rows.groupby(
        ["process_section", "unit_id", "unit_type"],
        sort=False,
        dropna=False,
        as_index=False,
    )[["consumption_kw", "generation_kw"]].sum()
    by_unit["net_demand_kw"] = (
        by_unit["consumption_kw"] - by_unit["generation_kw"]
    )

    by_section = by_unit.groupby("process_section", sort=False)[
        ["consumption_kw", "generation_kw"]
    ].sum()
    by_section["net_demand_kw"] = (
        by_section["consumption_kw"] - by_section["generation_kw"]
    )

    gross_demand = float(by_section["consumption_kw"].sum())
    onsite_generation = float(by_section["generation_kw"].sum())
    net_import = gross_demand - onsite_generation
    if gross_demand <= 0.0:
        raise ValueError("gross electricity demand must be positive")

    by_section["gross_demand_share_pct"] = (
        100.0 * by_section["consumption_kw"] / gross_demand
    )
    by_section = by_section.sort_values("consumption_kw", ascending=False)
    by_section.index.name = "process_section"

    by_unit["gross_demand_share_pct"] = (
        100.0 * by_unit["consumption_kw"] / gross_demand
    )
    section_demand = by_unit["process_section"].map(
        by_section["consumption_kw"]
    )
    by_unit["section_demand_share_pct"] = np.divide(
        100.0 * by_unit["consumption_kw"],
        section_demand,
        out=np.zeros(len(by_unit), dtype=float),
        where=section_demand.to_numpy() > 0.0,
    )
    section_order = {
        section: order for order, section in enumerate(by_section.index)
    }
    by_unit["_section_order"] = by_unit["process_section"].map(section_order)
    by_unit = (
        by_unit.sort_values(
            ["_section_order", "consumption_kw"], ascending=[True, False]
        )
        .drop(columns="_section_order")
        .reset_index(drop=True)
    )

    return ElectricityBreakdown(
        by_unit=by_unit,
        by_section=by_section,
        gross_demand_kw=gross_demand,
        onsite_generation_kw=onsite_generation,
        net_import_kw=net_import,
    )


def plot_electricity_breakdown(
    breakdown: ElectricityBreakdown,
    *,
    output_prefix=None,
    show: bool = False,
    section_colors: Mapping[str, str] = SECTION_COLORS,
    minimum_label_pct: float = 3.0,
):
    """Plot gross electricity-demand shares by process section.

    On-site generation is excluded from the pie. Gross demand, on-site
    generation, and net grid import (or export) are reported in a footer below
    the chart. If ``output_prefix`` is supplied, PNG and SVG files are written.
    The function returns ``(figure, axes)`` for further customization.
    """
    import matplotlib.pyplot as plt

    table = breakdown.by_section
    required = {"consumption_kw", "gross_demand_share_pct"}
    missing = required.difference(table.columns)
    if missing:
        raise ValueError(
            f"breakdown.by_section is missing columns: {sorted(missing)}"
        )

    plotted = table.loc[table["consumption_kw"] > 0.0]
    values = plotted["consumption_kw"]
    shares = plotted["gross_demand_share_pct"]
    if values.empty:
        raise ValueError("breakdown contains no positive electricity demand")

    fallback = iter(FALLBACK_COLORS)
    colors = []
    for section in plotted.index:
        color = section_colors.get(section)
        colors.append(color if color is not None else next(fallback, "#808080"))

    style = {
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "DejaVu Sans"],
        "font.size": 12,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
        "svg.fonttype": "none",
    }
    with plt.rc_context(style):
        fig, ax = plt.subplots(figsize=(13, 7))
        wedges, _, autotexts = ax.pie(
            values,
            colors=colors,
            startangle=90,
            counterclock=False,
            autopct=lambda pct: (
                f"{pct:.1f}%" if pct >= minimum_label_pct else ""
            ),
            pctdistance=0.78,
            wedgeprops={
                "edgecolor": "white",
                "linewidth": 1,
                "joinstyle": "round",
            },
            textprops={"fontsize": 12},
        )

        for wedge, label, share in zip(wedges, autotexts, shares):
            red, green, blue, _ = wedge.get_facecolor()
            brightness = 0.2126 * red + 0.7152 * green + 0.0722 * blue
            label.set_color("white" if brightness < 0.46 else "#202020")
            label.set_fontweight("semibold")
            if share < 7.0:
                label.set_fontsize(10)

        legend_labels = [
            f"{section} ({kw / 1000:.3f} MW)"
            for section, kw in values.items()
        ]
        if breakdown.net_import_kw >= 0.0:
            grid_line = (
                f"Grid import: {breakdown.net_import_kw / 1000:.2f} MW"
            )
        else:
            grid_line = (
                f"Grid export: {-breakdown.net_import_kw / 1000:.2f} MW"
            )
        summary_line = (
            f"Gross demand: {breakdown.gross_demand_kw / 1000:.2f} MW   |   "
            f"On-site generation: "
            f"{breakdown.onsite_generation_kw / 1000:.2f} MW   |   "
            f"{grid_line}"
        )
        ax.legend(
            wedges,
            legend_labels,
            loc="center left",
            bbox_to_anchor=(1.02, 0.5),
            frameon=False,
            labelspacing=1.35,
            handlelength=1.5,
            handleheight=1.5,
            fontsize=14,
        )
        ax.set_title(
            "Gross electricity demand by process section",
            fontsize=18,
            fontweight="semibold",
            pad=20,
        )
        ax.set_aspect("equal")
        fig.subplots_adjust(bottom=0.18, right=0.72)
        fig.text(
            0.5,
            0.06,
            summary_line,
            ha="center",
            va="center",
            fontsize=13,
            fontweight="semibold",
        )

        if output_prefix is not None:
            prefix = Path(output_prefix)
            prefix.parent.mkdir(parents=True, exist_ok=True)
            fig.savefig(
                prefix.with_suffix(".png"), dpi=600, bbox_inches="tight"
            )
            fig.savefig(prefix.with_suffix(".svg"), bbox_inches="tight")
        if show:
            plt.show()
        return fig, ax


def export_electricity_breakdown(
    breakdown: ElectricityBreakdown,
    path,
) -> None:
    """Export section-level electricity flows and plant totals to Excel."""
    path = Path(path)
    if path.suffix.lower() not in {".xlsx", ".xlsm"}:
        raise ValueError("path must end in .xlsx or .xlsm")
    path.parent.mkdir(parents=True, exist_ok=True)

    summary = pd.DataFrame(
        {
            "Metric": (
                "Gross electricity demand (kW)",
                "On-site electricity generation (kW)",
                "Net grid import (kW; negative means export)",
            ),
            "Value": (
                breakdown.gross_demand_kw,
                breakdown.onsite_generation_kw,
                breakdown.net_import_kw,
            ),
        }
    )
    with pd.ExcelWriter(path) as writer:
        summary.to_excel(writer, sheet_name="Summary", index=False)
        breakdown.by_section.to_excel(writer, sheet_name="By process section")
        breakdown.by_unit.to_excel(
            writer, sheet_name="By unit operation", index=False
        )
