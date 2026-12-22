"""Installed-equipment-cost breakdowns by process area.

This module is designed to follow :mod:`consolidated_bp.msp_breakdown` in a
notebook.  It reuses the unit-level installed costs already captured by an
``MSPBreakdown``, so no capital-cost values need to be copied into plotting
code or updated by hand after a new simulation.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from textwrap import fill
from typing import Mapping, Sequence

import numpy as np
import pandas as pd


TABLEAU10 = (
    "#B07AA1",
    "#76B7B2",
    "#E15759",
    "#F28E2B",
    "#59A14F",
    "#EDC948",
    "#4E79A7",
    "#FF9DA7",
    "#9C755F",
    "#BAB0AC",
)


@dataclass(frozen=True)
class CAPEXByArea:
    """Installed equipment costs by process section and equipment item.

    ``equipment_costs`` has one row per plotted equipment item.  Multiple
    BioSTEAM units can be combined by assigning them the same display label in
    :func:`calculate_capex_by_area`.
    """

    equipment_costs: pd.DataFrame
    section_totals: pd.DataFrame

    @property
    def total_installed_equipment_cost(self) -> float:
        return float(
            self.section_totals["installed_equipment_cost_usd"].sum()
        )


def _default_equipment_label(unit_id: str, unit_type: str) -> str:
    if not unit_type or unit_type.lower() == "nan" or unit_type == unit_id:
        return unit_id
    return f"{unit_type} ({unit_id})"


def calculate_capex_by_area(
    msp_breakdown,
    *,
    section_aliases: Mapping[str, str] | None = None,
    section_order: Sequence[str] | None = None,
    equipment_labels: Mapping[str, str] | None = None,
) -> CAPEXByArea:
    """Build an installed-CAPEX breakdown from a calculated MSP breakdown.

    Parameters
    ----------
    msp_breakdown:
        Result returned by ``calculate_msp_breakdown`` after system
        simulation.
    section_aliases:
        Optional mapping used to combine or rename MSP sections.  For example,
        ``{"Product finishing": "Distillation and purification"}`` folds a
        seventh MSP section into a six-area CAPEX figure.
    section_order:
        Optional final display order.  It must contain every resulting process
        section exactly once.  By default, MSP section order is retained.
    equipment_labels:
        Optional mapping from BioSTEAM unit ID to a presentation label.  Units
        given the same label within an area are combined; this is useful for
        displaying several pump units as one ``"Pumps"`` item.  Dollar values
        still come from the simulation.
    """
    source = msp_breakdown.unit_costs
    required = {
        "process_section",
        "unit_id",
        "unit_type",
        "installed_equipment_cost_usd",
    }
    missing = required.difference(source.columns)
    if missing:
        raise ValueError(
            "msp_breakdown.unit_costs is missing: "
            + ", ".join(sorted(missing))
        )

    aliases = {str(k): str(v) for k, v in (section_aliases or {}).items()}
    labels = {str(k): str(v) for k, v in (equipment_labels or {}).items()}
    table = source[list(required)].copy()
    table["process_section"] = table["process_section"].astype(str).map(
        lambda name: aliases.get(name, name)
    )
    table["unit_id"] = table["unit_id"].astype(str)
    table["unit_type"] = table["unit_type"].fillna("").astype(str)
    table["installed_equipment_cost_usd"] = pd.to_numeric(
        table["installed_equipment_cost_usd"], errors="raise"
    )
    if not np.all(np.isfinite(table["installed_equipment_cost_usd"])):
        raise ValueError("Installed equipment costs must be finite")
    if (table["installed_equipment_cost_usd"] < -1e-8).any():
        raise ValueError("Installed equipment costs cannot be negative")

    table["equipment"] = [
        labels.get(unit_id, _default_equipment_label(unit_id, unit_type))
        for unit_id, unit_type in zip(table["unit_id"], table["unit_type"])
    ]
    if (table["equipment"].str.len() == 0).any():
        raise ValueError("equipment_labels cannot contain an empty label")

    # Establish order from the MSP section table, including any zero-CAPEX
    # section, then apply aliases without duplicating combined sections.
    msp_sections = [
        aliases.get(str(name), str(name))
        for name in msp_breakdown.section_costs.index
    ]
    natural_order = list(dict.fromkeys(msp_sections))
    extra_sections = [
        name
        for name in table["process_section"].drop_duplicates()
        if name not in natural_order
    ]
    natural_order.extend(extra_sections)
    if section_order is None:
        final_order = natural_order
    else:
        final_order = [str(name) for name in section_order]
        if len(final_order) != len(set(final_order)):
            raise ValueError("section_order cannot contain duplicates")
        missing_sections = set(natural_order).difference(final_order)
        unknown_sections = set(final_order).difference(natural_order)
        if missing_sections or unknown_sections:
            details = []
            if missing_sections:
                details.append("missing " + ", ".join(sorted(missing_sections)))
            if unknown_sections:
                details.append("unknown " + ", ".join(sorted(unknown_sections)))
            raise ValueError("Invalid section_order: " + "; ".join(details))

    # Repeated presentation labels intentionally combine multiple units.
    equipment = (
        table.groupby(["process_section", "equipment"], sort=False)
        .agg(
            unit_ids=("unit_id", lambda values: ", ".join(values)),
            unit_types=("unit_type", lambda values: ", ".join(dict.fromkeys(values))),
            installed_equipment_cost_usd=(
                "installed_equipment_cost_usd",
                "sum",
            ),
        )
        .reset_index()
    )
    equipment = equipment[equipment["installed_equipment_cost_usd"] > 1e-8]
    equipment["process_section"] = pd.Categorical(
        equipment["process_section"], categories=final_order, ordered=True
    )
    equipment = equipment.sort_values(
        ["process_section", "installed_equipment_cost_usd"],
        ascending=[True, False],
        kind="stable",
    ).reset_index(drop=True)
    equipment["process_section"] = equipment["process_section"].astype(str)

    totals = (
        equipment.groupby("process_section", sort=False)[
            "installed_equipment_cost_usd"
        ]
        .sum()
        .reindex(final_order, fill_value=0.0)
        .to_frame()
    )
    grand_total = float(totals["installed_equipment_cost_usd"].sum())
    if grand_total <= 0.0:
        raise ValueError("The MSP breakdown has no installed equipment cost")
    totals["plant_installed_cost_share_pct"] = (
        100.0 * totals["installed_equipment_cost_usd"] / grand_total
    )
    section_total = totals["installed_equipment_cost_usd"]
    equipment["section_installed_cost_share_pct"] = [
        100.0 * cost / section_total[section]
        for section, cost in zip(
            equipment["process_section"],
            equipment["installed_equipment_cost_usd"],
        )
    ]
    equipment["plant_installed_cost_share_pct"] = (
        100.0 * equipment["installed_equipment_cost_usd"] / grand_total
    )

    expected = float(source["installed_equipment_cost_usd"].sum())
    if not np.isclose(grand_total, expected, rtol=1e-10, atol=1e-2):
        raise RuntimeError(
            "CAPEX area breakdown does not reconcile to MSP unit costs"
        )
    return CAPEXByArea(equipment, totals)


def plot_capex_by_area(
    breakdown: CAPEXByArea,
    *,
    output_prefix=None,
    show: bool = False,
    colors=TABLEAU10,
):
    """Plot stacked installed costs with an equipment legend for each area.

    If ``output_prefix`` is supplied, 600-dpi PNG and editable SVG versions
    are saved.  The function returns ``(figure, (bar_axis, legend_axes))``.
    """
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    from matplotlib.ticker import MaxNLocator

    if not colors:
        raise ValueError("colors cannot be empty")
    sections = breakdown.section_totals.index.astype(str).tolist()
    n_sections = len(sections)
    if not n_sections:
        raise ValueError("breakdown has no process sections")

    style = {
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "DejaVu Sans"],
        "font.size": 11,
        "axes.labelsize": 12,
        "xtick.labelsize": 11,
        "ytick.labelsize": 11,
        "legend.fontsize": 10,
        "svg.fonttype": "none",
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
    }
    with plt.rc_context(style):
        fig = plt.figure(figsize=(max(14.0, 3.35 * n_sections), 8.5))
        grid = fig.add_gridspec(
            2,
            n_sections,
            height_ratios=[3.5, 2.0],
            hspace=0.20,
            wspace=0.10,
        )
        ax = fig.add_subplot(grid[0, :])
        legend_axes = []
        totals_million = []

        for i, section in enumerate(sections):
            rows = breakdown.equipment_costs[
                breakdown.equipment_costs["process_section"] == section
            ]
            bottom = 0.0
            handles = []
            for j, row in enumerate(rows.itertuples(index=False)):
                cost_million = row.installed_equipment_cost_usd / 1e6
                color = colors[j % len(colors)]
                ax.bar(
                    i,
                    cost_million,
                    bottom=bottom,
                    width=0.60,
                    color=color,
                    edgecolor="none",
                    zorder=3,
                )
                handles.append(
                    Patch(
                        facecolor=color,
                        edgecolor="none",
                        label=f"{row.equipment}: ${cost_million:.2f}M",
                    )
                )
                bottom += cost_million
            totals_million.append(bottom)

            legend_ax = fig.add_subplot(grid[1, i])
            legend_ax.axis("off")
            if handles:
                legend_ax.legend(
                    handles=handles,
                    loc="upper left",
                    bbox_to_anchor=(0, 1),
                    frameon=False,
                    fontsize=9.5,
                    handlelength=1.6,
                    handleheight=1.0,
                    handletextpad=0.6,
                    labelspacing=0.7,
                    borderaxespad=0,
                )
            legend_axes.append(legend_ax)

        largest = max(totals_million, default=0.0)
        label_offset = max(0.02 * largest, 0.05)
        for i, total in enumerate(totals_million):
            ax.text(
                i,
                total + label_offset,
                f"${total:.2f}M",
                ha="center",
                va="bottom",
                fontsize=12,
                fontweight="bold",
            )

        ax.set_xticks(np.arange(n_sections))
        ax.set_xticklabels([fill(name, width=20) for name in sections])
        ax.set_ylabel("Installed equipment cost (million USD)")
        ax.set_xlim(-0.5, n_sections - 0.5)
        ax.set_ylim(0.0, max(largest * 1.16, 1.0))
        ax.yaxis.set_major_locator(MaxNLocator(nbins=7, min_n_ticks=4))
        ax.set_axisbelow(True)
        ax.grid(axis="y", color="#D9D9D9", linewidth=0.7, alpha=0.6)
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.tick_params(axis="both", which="both", length=0, pad=8)
        for label in ax.get_xticklabels():
            label.set_fontweight("bold")
        fig.subplots_adjust(
            left=0.06, right=0.98, top=0.96, bottom=0.04
        )

        if output_prefix is not None:
            prefix = Path(output_prefix)
            prefix.parent.mkdir(parents=True, exist_ok=True)
            fig.savefig(
                prefix.with_suffix(".png"),
                dpi=600,
                bbox_inches="tight",
                facecolor="white",
            )
            fig.savefig(
                prefix.with_suffix(".svg"),
                bbox_inches="tight",
                facecolor="white",
            )
        if show:
            plt.show()
        return fig, (ax, legend_axes)


def export_capex_by_area(breakdown: CAPEXByArea, path) -> None:
    """Export section totals and equipment-level installed costs to Excel."""
    path = Path(path)
    if path.suffix.lower() not in {".xlsx", ".xlsm"}:
        raise ValueError("path must end in .xlsx or .xlsm")
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path) as writer:
        breakdown.section_totals.to_excel(writer, sheet_name="Area totals")
        breakdown.equipment_costs.to_excel(
            writer, sheet_name="Equipment costs", index=False
        )
