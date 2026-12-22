"""Installed-capital and operating-cost breakdowns for BioSTEAM TEAs.

The public functions are intentionally notebook friendly: calculate the data
with :func:`calculate_cost_breakdown`, then plot it with
:func:`plot_cost_breakdown`.  An ``MSPBreakdown`` from ``msp_breakdown.py`` is
optional; when supplied, its detailed operating-cost table is reused.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd


SECTION_COLOR_MAP = {
    "CBP fermentation": "#8a5c80",
    "Utilities and facilities": "#8aa2c1",
    "Distillation and purification": "#73aba7",
    "Pellet production": "#a36437",
    "Feed and pasteurization": "#e7ca60",
    "Wastewater treatment": "#bf9fb9",
    "Product finishing": "#d87874",
}

FALLBACK_COLORS = (
    "#4e79a7",
    "#f28e2b",
    "#59a14f",
    "#e15759",
    "#b07aa1",
    "#76b7b2",
    "#edc948",
    "#9c755f",
)

OPERATING_COLOR_MAP = {
    "Feedstock": "#73aba7",
    "Other materials": "#bf9fb9",
    "Heat and other utilities": "#d87874",
    "Electricity": "#8aa2c1",
    "Labor and burden": "#8a5c80",
    "Maintenance": "#e7a65c",
    "Property insurance": "#e7ca60",
}


@dataclass(frozen=True)
class CapitalOperatingBreakdown:
    """Installed equipment and annual operating costs in USD."""

    capital_costs: pd.Series
    operating_costs: pd.Series
    operating_credits: pd.Series

    @property
    def total_installed_equipment_cost(self) -> float:
        return float(self.capital_costs.sum())

    @property
    def gross_annual_operating_cost(self) -> float:
        return float(self.operating_costs.sum())

    @property
    def annual_operating_credits(self) -> float:
        return float(self.operating_credits.sum())

    @property
    def net_annual_operating_cost(self) -> float:
        return self.gross_annual_operating_cost - self.annual_operating_credits


def _split_costs_and_credits(costs: pd.Series):
    """Return positive costs and absolute values of negative-cost credits."""
    costs = costs.astype(float)
    positive = costs[costs > 1e-8]
    credits = -costs[costs < -1e-8]
    return positive, credits


def _capital_costs_from_sections(
    system,
    section_units,
    fallback_section: str,
) -> pd.Series:
    """Aggregate installed equipment costs by mutually exclusive sections."""
    if not section_units:
        raise ValueError("section_units cannot be empty")
    if not fallback_section:
        raise ValueError("fallback_section cannot be empty")

    sections = {}
    assigned = {}
    for name, units in section_units.items():
        section = str(name)
        unique_units = list(dict.fromkeys(units))
        sections[section] = unique_units
        for unit in unique_units:
            previous = assigned.setdefault(unit, section)
            if previous != section:
                unit_id = getattr(unit, "ID", repr(unit))
                raise ValueError(
                    f"Unit {unit_id!r} was assigned to both {previous!r} "
                    f"and {section!r}."
                )

    sections.setdefault(fallback_section, [])
    for unit in system.units:
        if unit not in assigned:
            sections[fallback_section].append(unit)
            assigned[unit] = fallback_section

    costs = pd.Series(
        {
            section: sum(float(unit.installed_cost) for unit in units)
            for section, units in sections.items()
        },
        name="installed_equipment_cost_usd",
        dtype=float,
    )
    costs = costs[costs > 1e-8]
    system_total = float(system.installed_cost)
    if not np.isclose(costs.sum(), system_total, rtol=1e-9, atol=1e-2):
        raise RuntimeError(
            "Section costs do not reconcile to the system installed "
            "equipment cost."
        )
    return costs


def _capital_costs_from_msp(breakdown, system) -> pd.Series:
    table = breakdown.unit_costs
    required = {"process_section", "installed_equipment_cost_usd"}
    missing = required.difference(table.columns)
    if missing:
        raise ValueError(
            "msp_breakdown.unit_costs is missing: "
            + ", ".join(sorted(missing))
        )
    costs = table.groupby("process_section", sort=False)[
        "installed_equipment_cost_usd"
    ].sum()
    costs = costs[costs > 1e-8]
    if not np.isclose(
        costs.sum(), system.installed_cost, rtol=1e-9, atol=1e-2
    ):
        raise RuntimeError(
            "MSP section costs do not reconcile to the system installed "
            "equipment cost."
        )
    return costs


def _variable_operating_costs(tea, feedstock=None) -> pd.Series:
    operating_hours = float(tea.operating_hours)
    if operating_hours <= 0.0:
        raise ValueError("tea.operating_hours must be positive")

    feedstock_cost = (
        float(feedstock.cost) * operating_hours if feedstock is not None else 0.0
    )
    electricity = sum(
        float(unit.power_utility.cost or 0.0) for unit in tea.system.units
    ) * operating_hours

    values = {}
    if feedstock is not None:
        values["Feedstock"] = feedstock_cost
    values["Other materials"] = float(tea.material_cost) - feedstock_cost
    values["Heat and other utilities"] = float(tea.utility_cost) - electricity
    values["Electricity"] = electricity
    return pd.Series(values, name="cost_usd_per_year", dtype=float)


def _variable_operating_costs_from_msp(breakdown) -> pd.Series:
    table = breakdown.operating_costs
    required = {"category", "cost_usd_per_year"}
    missing = required.difference(table.columns)
    if missing:
        raise ValueError(
            "msp_breakdown.operating_costs is missing: "
            + ", ".join(sorted(missing))
        )
    costs = table.groupby("category", sort=False)["cost_usd_per_year"].sum()
    # Use one stable display name even when calculate_msp_breakdown was given
    # a custom feedstock label.
    standard = {
        "Materials",
        "Heat and other utilities",
        "Electricity",
        "Co-product credits",
    }
    feedstock_labels = [label for label in costs.index if label not in standard]
    if len(feedstock_labels) == 1:
        costs = costs.rename(index={feedstock_labels[0]: "Feedstock"})
    return costs.rename(index={"Materials": "Other materials"})


def calculate_cost_breakdown(
    *,
    tea,
    section_units=None,
    fallback_section="Utilities and facilities",
    feedstock=None,
    msp_breakdown=None,
):
    """Calculate installed equipment cost by plant area and annual OPEX.

    Parameters
    ----------
    tea:
        A simulated ``CellulosicEthanolTEA`` (or a compatible TEA).
    section_units:
        Mapping of plant-area names to unit iterables. Units omitted from the
        mapping are assigned to ``fallback_section``. This may be omitted when
        ``msp_breakdown`` is supplied because it already stores the sections.
    fallback_section:
        Plant area that receives any unassigned system units.
    feedstock:
        Optional primary feed stream. Used to separate feedstock from other
        material costs when ``msp_breakdown`` is not supplied.
    msp_breakdown:
        Optional result from ``calculate_msp_breakdown``. Its detailed annual
        variable operating costs and co-product credits are reused.
    """
    if section_units is None:
        if msp_breakdown is None:
            raise ValueError(
                "section_units is required unless msp_breakdown is supplied"
            )
        capital = _capital_costs_from_msp(msp_breakdown, tea.system)
    else:
        capital = _capital_costs_from_sections(
            tea.system, section_units, fallback_section
        )
    if msp_breakdown is None:
        variable = _variable_operating_costs(tea, feedstock)
    else:
        variable = _variable_operating_costs_from_msp(msp_breakdown)

    fixed = pd.Series(
        {
            "Labor and burden": float(tea.labor_cost)
            * (1.0 + float(tea.labor_burden)),
            "Maintenance": float(tea.ISBL_installed_equipment_cost)
            * float(tea.maintenance),
            "Property insurance": float(tea.FCI)
            * float(tea.property_insurance),
        },
        name="cost_usd_per_year",
        dtype=float,
    )
    all_operating = pd.concat((variable, fixed))
    costs, credits = _split_costs_and_credits(all_operating)

    if msp_breakdown is None and not np.isclose(
        all_operating.sum(), tea.AOC, rtol=1e-9, atol=1e-2
    ):
        raise RuntimeError(
            "Operating categories do not reconcile to tea.AOC; the TEA "
            "operating-cost definitions may have changed."
        )
    return CapitalOperatingBreakdown(capital, costs, credits)


def _pie(ax, values, colors, title):
    wedges, _ = ax.pie(
        values,
        colors=colors,
        startangle=90,
        counterclock=False,
        wedgeprops={"edgecolor": "white", "linewidth": 1.2},
        radius=0.9,
    )
    total = float(values.sum())
    for wedge, value in zip(wedges, values):
        angle = np.deg2rad((wedge.theta1 + wedge.theta2) / 2.0)
        x, y = np.cos(angle), np.sin(angle)
        ax.annotate(
            f"{100.0 * value / total:.1f}%",
            xy=(0.83 * x, 0.83 * y),
            xytext=(1.07 * x, 1.07 * y),
            ha="left" if x >= 0.0 else "right",
            va="center",
            fontsize=11,
            arrowprops={"arrowstyle": "-", "color": "#777777", "lw": 0.7},
        )
    ax.set_title(title, fontsize=15, fontweight="bold", pad=18)
    ax.set_aspect("equal")
    return wedges


def plot_cost_breakdown(
    breakdown: CapitalOperatingBreakdown,
    *,
    output_prefix=None,
    show: bool = False,
):
    """Plot side-by-side capital and operating pie charts.

    When ``output_prefix`` is supplied, both 600-dpi PNG and editable SVG
    files are written. The function returns ``(figure, axes)``.
    """
    import matplotlib.pyplot as plt

    capital = breakdown.capital_costs
    operating = breakdown.operating_costs
    if capital.empty or operating.empty:
        raise ValueError("Both capital and operating costs must be nonempty")

    capital_colors = [
        SECTION_COLOR_MAP.get(
            label, FALLBACK_COLORS[i % len(FALLBACK_COLORS)]
        )
        for i, label in enumerate(capital.index)
    ]
    operating_colors = [
        OPERATING_COLOR_MAP.get(label, "#8d6f5c") for label in operating.index
    ]
    style = {
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "DejaVu Sans"],
        "font.size": 10,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
        "svg.fonttype": "none",
    }
    with plt.rc_context(style):
        fig, axes = plt.subplots(1, 2, figsize=(12.2, 6.0))
        capital_wedges = _pie(
            axes[0],
            capital,
            capital_colors,
            "Installed capital cost by plant section",
        )
        operating_wedges = _pie(
            axes[1], operating, operating_colors, "Operating cost breakdown"
        )

        axes[0].text(
            0.5,
            -0.08,
            f"Installed equipment cost = ${breakdown.total_installed_equipment_cost / 1e6:,.1f} million",
            transform=axes[0].transAxes,
            ha="center",
            fontsize=11.5,
            fontweight="bold",
        )
        operating_note = (
            f"Annual operating cost = ${breakdown.gross_annual_operating_cost / 1e6:,.1f} million/yr"
        )
#        if breakdown.annual_operating_credits:
#            operating_note += (
#                f"\nCredits = ${breakdown.annual_operating_credits / 1e6:,.1f} million/yr; "
#                f"net = ${breakdown.net_annual_operating_cost / 1e6:,.1f} million/yr"
#            )
        axes[1].text(
            0.5,
            -0.08,
            operating_note,
            transform=axes[1].transAxes,
            ha="center",
            fontsize=11.5,
            fontweight="bold",

        )

        axes[0].legend(
            capital_wedges,
            capital.index,
            loc="upper center",
            bbox_to_anchor=(0.5, -0.17),
            ncol=2,
            frameon=False,
            columnspacing=1.1,
        )
        operating_labels = list(operating.index)
        axes[1].legend(
            operating_wedges,
            operating_labels,
            loc="upper center",
            bbox_to_anchor=(0.5, -0.17),
            ncol=2,
            frameon=False,
            columnspacing=1.1,
        )
        fig.subplots_adjust(left=0.04, right=0.98, top=0.88, bottom=0.29, wspace=0.22)

        if output_prefix is not None:
            prefix = Path(output_prefix)
            prefix.parent.mkdir(parents=True, exist_ok=True)
            fig.savefig(prefix.with_suffix(".png"), dpi=600, bbox_inches="tight")
            fig.savefig(prefix.with_suffix(".svg"), bbox_inches="tight")
        if show:
            plt.show()
        return fig, axes
