"""Minimum-selling-price breakdowns for BioSTEAM systems.

The calculation allocates material, utility, fixed, and residual capital /
financing / tax contributions to user-defined process sections.  Plotting and
file export are kept separate so that a breakdown can also be inspected or
reused directly in a notebook.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping

import numpy as np
import pandas as pd

from consolidated_bp.labor import labor_operators_by_msp_section


GALLONS_PER_CUBIC_METER = 264.172052358

COST_CATEGORIES = (
    "Capital recovery charge",
    "Fixed operating costs",
    "Materials & Waste",
    "Feedstock",
    "Heat and other utilities",
    "Process electricity",
    "Produced electricity",
    "Purchased electricity",
    "Purchased electricity allocation offset",
    "Co-product credits",
)

CATEGORY_COLORS = (
    "#8a5c80",
    "#e7ca60",
    "#bf9fb9",
    "#73aba7",
    "#d87874",
    "#8aa2c1",
    "#6a9f58",
    "#8d6f5c",
    "#b9c8dd",
    "#d87774",
)


@dataclass(frozen=True)
class MSPBreakdown:
    """Calculated MSP contributions and their supporting tables.

    Attributes
    ----------
    msp_usd_per_gal:
        Full-precision minimum selling price used in the reconciliation.
    annual_product_gal:
        Nominal annual production of the priced product.
    section_costs:
        Cost-category contributions by process section, primarily in USD/gal.
    unit_costs:
        Installed costs and allocated fixed/capital costs by unit operation.
    operating_costs:
        Material, utility, electricity, and co-product line items.
    """

    msp_usd_per_gal: float
    annual_product_gal: float
    section_costs: pd.DataFrame
    unit_costs: pd.DataFrame
    operating_costs: pd.DataFrame


def _unique_units(*collections: Iterable) -> list:
    """Return units in first-seen order without duplicates."""
    units = []
    seen = set()
    for collection in collections:
        for unit in collection:
            if unit not in seen:
                units.append(unit)
                seen.add(unit)
    return units


def _prepare_sections(system, section_units, fallback_section: str):
    if not fallback_section:
        raise ValueError("fallback_section cannot be empty")
    if not section_units:
        raise ValueError("section_units cannot be empty")

    sections = {
        str(name): _unique_units(units)
        for name, units in section_units.items()
    }
    sections.setdefault(fallback_section, [])

    unit_section = {}
    for section, units in sections.items():
        for unit in units:
            previous = unit_section.setdefault(unit, section)
            if previous != section:
                unit_id = getattr(unit, "ID", repr(unit))
                raise ValueError(
                    f"Unit {unit_id!r} was assigned to both "
                    f"{previous!r} and {section!r}."
                )

    # Future units added to the system are deliberately retained rather than
    # silently disappearing from the economic reconciliation.
    unclassified = [unit for unit in system.units if unit not in unit_section]
    sections[fallback_section].extend(unclassified)
    for unit in unclassified:
        unit_section[unit] = fallback_section

    return sections, unit_section


def _product_msp_usd_per_gal(tea, product) -> float:
    """Solve the product price and convert USD/kg to USD/US gal."""
    price_usd_per_kg = float(tea.solve_price(product))
    density_kg_per_m3 = float(product.rho)
    if density_kg_per_m3 <= 0.0:
        raise ValueError("product density must be positive")
    return price_usd_per_kg * density_kg_per_m3 / GALLONS_PER_CUBIC_METER


def _allocate_fixed_operating_costs(tea, installed_fraction, operator_fraction):
    """Allocate FOC components using their appropriate section drivers."""
    labor_with_burden = (
        tea.labor_cost * (1.0 + tea.labor_burden) * operator_fraction
    )
    maintenance = (
        tea.ISBL_installed_equipment_cost
        * tea.maintenance
        * installed_fraction
    )
    property_insurance = tea.FCI * tea.property_insurance * installed_fraction
    fixed_costs = labor_with_burden + maintenance + property_insurance
    if not np.isclose(fixed_costs.sum(), tea.FOC, rtol=1e-10, atol=1e-6):
        raise RuntimeError(
            "Allocated labor, maintenance, and property insurance do not "
            "reconcile to the TEA fixed operating cost."
        )
    return fixed_costs, labor_with_burden, maintenance, property_insurance


def _net_heat_utility_costs(units):
    """Cancel internal supply by agent, retaining proportional unmet costs.

    Keep agents separate so, for example, a cooling credit cannot offset a
    purchased steam requirement. Net costs retain the original plant total.
    """
    by_agent = {}
    for unit in units:
        for utility in unit.heat_utilities:
            if utility.agent is not None:
                by_agent.setdefault(utility.agent.ID, []).append(utility)
    costs = {}
    for utilities in by_agent.values():
        demand = sum(max(float(u.cost), 0.0) for u in utilities)
        supply = sum(max(-float(u.cost), 0.0) for u in utilities)
        cancelled = min(demand, supply)
        for utility in utilities:
            cost = float(utility.cost)
            total = demand if cost > 0.0 else supply
            costs[id(utility)] = cost * (1.0 - cancelled / total) if total else 0.0
    return costs


def calculate_msp_breakdown(
    *,
    system,
    tea,
    product,
    feedstock,
    section_units: Mapping[str, Iterable],
    fallback_section: str = "Utilities and facilities",
    feedstock_label: str = "Feedstock",
    msp_usd_per_gal: float | None = None,
    labor_operator_counts: Mapping[str, float] | None = None,
) -> MSPBreakdown:
    """Calculate an MSP breakdown by process section.

    Parameters
    ----------
    system:
        A simulated BioSTEAM system.
    tea:
        TEA associated with ``system``.
    product:
        Product stream whose selling price defines the MSP.
    feedstock:
        Primary feed stream. Its cost is separated from other materials.
    section_units:
        Ordered mapping of section labels to unit iterables. Any system unit
        omitted from the mapping is assigned to ``fallback_section``.
    fallback_section:
        Section that receives unclassified units and plant-wide reconciliation
        adjustments.
    feedstock_label:
        Display label used for the separated feedstock category.
    msp_usd_per_gal:
        Optional externally calculated MSP. If omitted, ``tea.solve_price`` is
        called and the resulting USD/kg value is converted using product
        density. Supply an unrounded value when overriding it.
    labor_operator_counts:
        Reference operators per shift by MSP process-section name. If omitted,
        the documented Seider classifications in ``parameters/labor.yaml``
        are used. The counts define section shares, so their common Wessel
        capacity-scaling factor cancels from the allocation.

    Notes
    -----
    The residual needed to reconcile operating costs and co-product credits to
    the discounted-cash-flow MSP is labelled Capital recovery charge and
    allocated according to installed-equipment-cost share. Within fixed costs,
    labor and burden are allocated by operator share; maintenance and property
    insurance are allocated by installed-equipment-cost share.
    Heat utility charges and internal supply credits are netted by agent;
    only uncovered demand is allocated to the consuming sections.
    Ash disposal is reported as Materials & waste, including when BioSTEAM bills it
    through the boiler's registered stream utilities.
    Gross electricity consumption stays in each consuming section; all gross
    generation and net grid purchases appear in the fallback section. Purchases
    are offset across consuming sections in proportion to demand so that showing
    them explicitly does not double-count electricity or alter capital costs.
    """
    sections, unit_section = _prepare_sections(
        system, section_units, fallback_section
    )
    section_names = list(sections)
    section_index = {name: i for i, name in enumerate(section_names)}
    n_sections = len(section_names)

    operating_hours = float(tea.operating_hours)
    if operating_hours <= 0.0:
        raise ValueError("tea.operating_hours must be positive")

    if msp_usd_per_gal is None:
        msp = _product_msp_usd_per_gal(tea, product)
    else:
        msp = float(msp_usd_per_gal)
    if not np.isfinite(msp) or msp <= 0.0:
        raise ValueError("msp_usd_per_gal must be positive and finite")

    def section_for_stream(stream, endpoint):
        unit = getattr(stream, endpoint, None)
        return unit_section.get(unit, fallback_section)

    installed_cost = np.array(
        [sum(unit.installed_cost for unit in units) for units in sections.values()],
        dtype=float,
    )
    total_installed_cost = installed_cost.sum()
    if total_installed_cost <= 0.0:
        raise RuntimeError("The simulated system has no installed equipment cost.")
    installed_fraction = installed_cost / total_installed_cost

    materials = np.zeros(n_sections)
    feedstock_cost = np.zeros(n_sections)
    for stream in system.feeds:
        if stream.price:
            section = section_for_stream(stream, "sink")
            category = feedstock_cost if stream is feedstock else materials
            category[section_index[section]] += stream.cost * operating_hours

    electricity = np.zeros(n_sections)
    process_electricity = np.zeros(n_sections)
    produced_electricity = np.zeros(n_sections)
    purchased_electricity = np.zeros(n_sections)
    purchase_allocation_offset = np.zeros(n_sections)
    power_demand = np.zeros(n_sections)
    power_production = 0.0
    other_utilities = np.zeros(n_sections)
    ash_disposal_cost = np.zeros(n_sections)
    ash_streams = set()
    import biosteam as bst

    net_heat_costs = _net_heat_utility_costs(unit_section)
    for section, units in sections.items():
        i = section_index[section]
        for unit in units:
            ash_index = getattr(unit, "_outlet_utility_indices", {}).get(
                "Ash disposal"
            )
            if ash_index is not None:
                ash = unit.outs[ash_index]
                ash_streams.add(ash)
                if not ash.price:
                    ash_disposal_cost[i] -= (
                        ash.F_mass * bst.stream_prices["Ash disposal"]
                        * operating_hours
                    )
            power_cost = unit.power_utility.cost or 0.0
            power = unit.power_utility
            if power.consumption or power.production:
                process_electricity[i] += (
                    power.consumption * power.price * operating_hours
                )
                produced_electricity[section_index[fallback_section]] -= (
                    power.production * power.price * operating_hours
                )
                power_demand[i] += power.consumption
                power_production += power.production
            total_utility_cost = unit.utility_cost or 0.0
            electricity[i] += power_cost * operating_hours
            other_utilities[i] += (
                total_utility_cost - power_cost
                + sum(
                    net_heat_costs.get(id(utility), utility.cost) - utility.cost
                    for utility in unit.heat_utilities
                )
            ) * operating_hours

    facility_i = section_index[fallback_section]
    total_power_demand = power_demand.sum()
    purchased_power = max(total_power_demand - power_production, 0.0)
    purchased_cost = (
        purchased_power * bst.PowerUtility.price * operating_hours
        if purchased_power else 0.0
    )
    purchased_electricity[facility_i] = purchased_cost
    if total_power_demand:
        purchase_allocation_offset = -purchased_cost * power_demand / total_power_demand
    classified_material_cost = materials.sum() + feedstock_cost.sum()
    materials[facility_i] += tea.material_cost - classified_material_cost

    classified_utility_cost = electricity.sum() + other_utilities.sum()
    other_utilities[facility_i] += tea.utility_cost - classified_utility_cost

    # Reclassify after reconciling to the TEA's original billing categories,
    # otherwise reconciliation would undo this transfer or count it twice.
    materials += ash_disposal_cost
    other_utilities -= ash_disposal_cost

    coproduct_credits = np.zeros(n_sections)
    for stream in system.products:
        if stream is not product and stream.price:
            section = section_for_stream(stream, "source")
            category = materials if stream in ash_streams else coproduct_credits
            category[section_index[section]] -= (
                stream.cost * operating_hours
            )

    if labor_operator_counts is None:
        labor_operator_counts = labor_operators_by_msp_section()
    unknown_labor_sections = set(labor_operator_counts).difference(section_names)
    if unknown_labor_sections:
        unknown = ", ".join(sorted(unknown_labor_sections))
        raise ValueError(
            "Labor allocation contains sections absent from section_units: "
            f"{unknown}."
        )
    reference_operators = np.array(
        [labor_operator_counts.get(name, 0.0) for name in section_names],
        dtype=float,
    )
    if not np.all(np.isfinite(reference_operators)) or np.any(reference_operators < 0.0):
        raise ValueError("Labor operator counts must be finite and nonnegative.")
    total_reference_operators = reference_operators.sum()
    if total_reference_operators <= 0.0:
        raise ValueError("Labor operator counts must have a positive total.")
    operator_fraction = reference_operators / total_reference_operators

    (
        fixed_costs,
        labor_with_burden,
        maintenance,
        property_insurance,
    ) = _allocate_fixed_operating_costs(
        tea,
        installed_fraction,
        operator_fraction,
    )
    annual_product_gal = (
        float(product.F_vol) * GALLONS_PER_CUBIC_METER * operating_hours
    )
    if annual_product_gal <= 0.0:
        raise RuntimeError("Annual product production must be positive.")

    annual_msp_revenue = msp * annual_product_gal
    annual_opex_and_credits = (
        materials
        + feedstock_cost
        + other_utilities
        + electricity
        + fixed_costs
        + coproduct_credits
    )
    capital_financing_and_taxes = (
        annual_msp_revenue - annual_opex_and_credits.sum()
    ) * installed_fraction

    annual_costs = np.vstack(
        [
            capital_financing_and_taxes,
            fixed_costs,
            materials,
            feedstock_cost,
            other_utilities,
            process_electricity,
            produced_electricity,
            purchased_electricity,
            purchase_allocation_offset,
            coproduct_credits,
        ]
    )
    costs_per_gal = annual_costs / annual_product_gal
    reconstructed_msp = float(costs_per_gal.sum())
    if not np.isclose(reconstructed_msp, msp, rtol=0.0, atol=1e-8):
        raise RuntimeError(
            f"Cost breakdown (${reconstructed_msp:.8f}/gal) does not "
            f"reconcile to the MSP (${msp:.8f}/gal)."
        )

    category_labels = list(COST_CATEGORIES)
    category_labels[3] = feedstock_label
    category_columns = [f"{name} (USD/gal)" for name in category_labels]
    section_costs = pd.DataFrame(
        costs_per_gal.T,
        index=pd.Index(section_names, name="process_section"),
        columns=category_columns,
    )
    section_costs["net_contribution_usd_per_gal"] = costs_per_gal.sum(axis=0)
    section_costs["installed_equipment_cost_usd"] = installed_cost
    section_costs["plant_installed_cost_share_pct"] = installed_fraction * 100.0
    section_costs["reference_operators_per_shift"] = reference_operators
    section_costs["labor_operator_share_pct"] = operator_fraction * 100.0
    section_costs["allocated_fixed_cost_usd_per_year"] = fixed_costs
    section_costs["allocated_labor_with_burden_usd_per_year"] = labor_with_burden
    section_costs["allocated_maintenance_usd_per_year"] = maintenance
    section_costs["allocated_property_insurance_usd_per_year"] = property_insurance
    section_costs.attrs["category_columns"] = category_columns
    section_costs.attrs["category_labels"] = category_labels
    section_costs.attrs["fallback_section"] = fallback_section

    unit_rows = []
    for section, units in sections.items():
        i = section_index[section]
        for unit in sorted(
            units, key=lambda candidate: candidate.installed_cost, reverse=True
        ):
            section_share = (
                unit.installed_cost / installed_cost[i]
                if installed_cost[i]
                else 0.0
            )
            unit_rows.append(
                {
                    "process_section": section,
                    "unit_id": unit.ID,
                    "unit_type": unit.line,
                    "purchase_cost_usd": unit.purchase_cost,
                    "installed_equipment_cost_usd": unit.installed_cost,
                    "section_installed_cost_share_pct": section_share * 100.0,
                    "allocated_capital_financing_taxes_usd_per_gal": (
                        capital_financing_and_taxes[i]
                        * section_share
                        / annual_product_gal
                    ),
                    "allocated_fixed_cost_usd_per_year": (
                        fixed_costs[i] * section_share
                    ),
                    "allocated_fixed_cost_usd_per_gal": (
                        fixed_costs[i] * section_share / annual_product_gal
                    ),
                }
            )
    unit_costs = pd.DataFrame(unit_rows)

    operating_rows = []

    def add_operating_item(
        section,
        unit,
        category,
        item,
        hourly_cost,
        rate=None,
        rate_units=None,
    ):
        annual_cost = hourly_cost * operating_hours
        operating_rows.append(
            {
                "process_section": section,
                "unit_id": unit.ID if unit is not None else None,
                "category": category,
                "item": item,
                "rate": rate,
                "rate_units": rate_units,
                "cost_usd_per_year": annual_cost,
                "cost_usd_per_gal": annual_cost / annual_product_gal,
            }
        )

    # Registered stream utilities may be priced on a boundary stream or billed
    # through unit.utility_cost. This mirrors BioSTEAM's pricing convention and
    # reports each line item once.
    stream_utility_names = {}
    for unit, section in unit_section.items():
        power = unit.power_utility
        if power.consumption:
            add_operating_item(
                section,
                unit,
                "Process electricity",
                "Gross electricity consumption",
                power.consumption * power.price,
                power.consumption,
                "kW",
            )
        if power.production:
            add_operating_item(
                fallback_section,
                unit,
                "Produced electricity",
                "Gross electricity production",
                -power.production * power.price,
                -power.production,
                "kW",
            )

        named_nonpower_cost = 0.0
        for utility in unit.heat_utilities:
            if utility.agent is not None and (utility.duty or utility.cost):
                add_operating_item(
                    section,
                    unit,
                    "Heat and other utilities",
                    utility.agent.ID,
                    net_heat_costs[id(utility)],
                    utility.duty,
                    "kJ/h (gross duty; cost net of internal supply)",
                )
                named_nonpower_cost += utility.cost

        inlet_utility_indices = getattr(unit, "_inlet_utility_indices", {})
        outlet_utility_indices = getattr(unit, "_outlet_utility_indices", {})
        for streams, utility_indices, sign in (
            (unit.ins, inlet_utility_indices, 1),
            (unit.outs, outlet_utility_indices, -1),
        ):
            for name, index in utility_indices.items():
                stream = streams[index]
                stream_utility_names[stream] = name
                if not stream.price and stream.F_mass:
                    hourly_cost = sign * stream.F_mass * bst.stream_prices[name]
                    add_operating_item(
                        section,
                        unit,
                        "Materials & waste" if stream in ash_streams else "Heat and other utilities",
                        name,
                        hourly_cost,
                        sign * stream.F_mass,
                        "kg/h",
                    )
                    named_nonpower_cost += hourly_cost

        remaining = (
            (unit.utility_cost or 0.0)
            - (power.cost or 0.0)
            - named_nonpower_cost
        )
        if not np.isclose(remaining, 0.0, rtol=0.0, atol=1e-8):
            add_operating_item(
                section,
                unit,
                "Heat and other utilities",
                "Other unit utility charge or credit",
                remaining,
            )

    if purchased_power:
        add_operating_item(
            fallback_section, None, "Purchased electricity",
            "Net grid electricity purchase", purchased_cost / operating_hours,
            purchased_power, "kW",
        )
        for section, i in section_index.items():
            if power_demand[i]:
                add_operating_item(
                    section, None, "Purchased electricity allocation offset",
                    "Transfer of grid purchase cost to utilities and facilities",
                    purchase_allocation_offset[i] / operating_hours,
                    -purchased_power * power_demand[i] / total_power_demand, "kW",
                )

    for stream in system.feeds:
        if stream.price:
            category = feedstock_label if stream is feedstock else "Materials & waste"
            utility_name = stream_utility_names.get(stream)
            item = f"{utility_name} ({stream.ID})" if utility_name else stream.ID
            add_operating_item(
                section_for_stream(stream, "sink"),
                stream.sink,
                category,
                item,
                stream.cost,
                stream.F_mass,
                "kg/h",
            )

    for stream in system.products:
        if stream is not product and stream.price:
            utility_name = stream_utility_names.get(stream)
            item = f"{utility_name} ({stream.ID})" if utility_name else stream.ID
            add_operating_item(
                section_for_stream(stream, "source"),
                stream.source,
                "Materials & waste" if stream in ash_streams else "Co-product credits",
                item,
                -stream.cost,
                stream.F_mass,
                "kg/h",
            )

    for category, annual_adjustment in (
        ("Materials & waste", tea.material_cost - classified_material_cost),
        (
            "Heat and other utilities",
            tea.utility_cost - classified_utility_cost,
        ),
    ):
        if not np.isclose(annual_adjustment, 0.0, rtol=0.0, atol=1e-8):
            add_operating_item(
                fallback_section,
                None,
                category,
                "Plant-wide TEA adjustment",
                annual_adjustment / operating_hours,
            )

    operating_costs = pd.DataFrame(
        operating_rows,
        columns=[
            "process_section",
            "unit_id",
            "category",
            "item",
            "rate",
            "rate_units",
            "cost_usd_per_year",
            "cost_usd_per_gal",
        ],
    )

    return MSPBreakdown(
        msp_usd_per_gal=msp,
        annual_product_gal=annual_product_gal,
        section_costs=section_costs,
        unit_costs=unit_costs,
        operating_costs=operating_costs,
    )


def plot_msp_breakdown(
    breakdown: MSPBreakdown,
    *,
    output_prefix=None,
    show: bool = False,
    colors=CATEGORY_COLORS,
):
    """Plot MSP contributions by section and optionally save PNG and SVG.

    ``output_prefix`` is a path without an extension. For example,
    ``OUTPUT.figures / "ethanol MSP breakdown"`` writes both
    ``ethanol MSP breakdown.png`` and ``ethanol MSP breakdown.svg``.
    The function returns ``(figure, axes)`` for further customization.
    The purchased-electricity allocation offset is omitted from bars and the
    legend, but retained in section totals and the MSP. Visible bar segments
    therefore show gross flows rather than summing to the annotated net totals.
    """
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator

    section_costs = breakdown.section_costs
    category_columns = section_costs.attrs.get("category_columns")
    category_labels = section_costs.attrs.get("category_labels")
    if not category_columns or not category_labels:
        raise ValueError(
            "breakdown.section_costs is missing category metadata; create it "
            "with calculate_msp_breakdown"
        )
    if len(colors) != len(category_columns):
        raise ValueError("colors must have one entry per cost category")

    costs_per_gal = section_costs[category_columns].to_numpy(dtype=float).T
    section_names = section_costs.index.astype(str).tolist()
    n_sections = len(section_names)
    y_positions = np.arange(n_sections)

    style = {
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "DejaVu Sans"],
        "font.size": 10,
        "axes.labelsize": 11,
        "xtick.labelsize": 10,
        "ytick.labelsize": 10,
        "legend.fontsize": 10,
        "axes.linewidth": 0.7,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
        "svg.fonttype": "none",
    }
    with plt.rc_context(style):
        fig, ax = plt.subplots(figsize=(9.5, 6.4))
        bottom_positive = np.zeros(n_sections)
        bottom_negative = np.zeros(n_sections)

        for row, label, color in zip(
            costs_per_gal, category_labels, colors
        ):
            if label == "Purchased electricity allocation offset":
                continue
            if label == "Heat and other utilities" and np.allclose(
                row, 0.0, rtol=0.0, atol=1e-10
            ):
                continue
            positive = np.clip(row, 0.0, None)
            negative = np.clip(row, None, 0.0)
            ax.barh(
                y_positions,
                positive,
                left=bottom_positive,
                color=color,
                edgecolor="none",
                height=0.60,
                label=label,
                zorder=2,
            )
            ax.barh(
                y_positions,
                negative,
                left=bottom_negative,
                color=color,
                edgecolor="none",
                height=0.60,
                zorder=2,
            )
            bottom_positive += positive
            bottom_negative += negative

        x_min = min(float(bottom_negative.min()), 0.0)
        x_max = max(float(bottom_positive.max()), 0.0)
        x_range = x_max - x_min
        if x_range == 0.0:
            x_range = 1.0
        label_offset = 0.012 * x_range
        ax.set_xlim(x_min - 0.13 * x_range, x_max + 0.13 * x_range)

        net_section_cost = costs_per_gal.sum(axis=0)
        for y, (net, positive_end, negative_end) in enumerate(
            zip(net_section_cost, bottom_positive, bottom_negative)
        ):
            if net >= 0.0:
                x = positive_end + label_offset
                alignment = "left"
                label = f"${net:.2f}"
            else:
                x = negative_end - label_offset
                alignment = "right"
                label = f"\N{MINUS SIGN}${abs(net):.2f}"
            ax.text(
                x,
                y,
                label,
                va="center",
                ha=alignment,
                fontsize=11,
                color="black",
                zorder=4,
            )

        ax.axvline(0.0, color="black", linewidth=1.1, zorder=3)
        ax.set_yticks(y_positions)
        ax.set_yticklabels(section_names)
        ax.set_xlabel("Contribution to product MSP ($/gal)", labelpad=8)
        ax.set_ylabel("Process section", labelpad=10)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=8))
        ax.tick_params(
            axis="both", direction="out", width=0.7, length=4, pad=5
        )
        ax.set_ylim(-0.65, n_sections - 0.35)
        ax.invert_yaxis()
        for spine in ax.spines.values():
            spine.set_linewidth(0.7)
            spine.set_color("black")
        ax.grid(False)

        ax.text(
            0.95,
            0.47,
            f"MSP = ${breakdown.msp_usd_per_gal:.2f}/gal",
            transform=ax.transAxes,
            fontsize=13,
            ha="right",
            va="center",
            bbox={
                "facecolor": "#F1DCC8",
                "edgecolor": "none",
                "boxstyle": "square,pad=0.45",
            },
            zorder=5,
        )
        # Keep all costs in the bars and totals, but omit the heat-utility
        # legend entry when its widest segment is less than half a point.
        # Fully supplied heat can still leave a real, visually imperceptible
        # charge such as ash disposal; an absolute numerical-zero test would
        # keep the legend entry for that charge. Use both signs so credits
        # remain represented in the legend.
        handles, labels = ax.get_legend_handles_labels()
        heat_row = costs_per_gal[category_labels.index("Heat and other utilities")]
        # Match the final axes width set below (right=0.97, left=0.27).
        axes_width_points = fig.get_figwidth() * (0.97 - 0.27) * 72.0
        heat_width_points = (
            np.max(np.abs(heat_row)) / (ax.get_xlim()[1] - ax.get_xlim()[0])
            * axes_width_points
        )
        visible_entries = [
            (handle, label)
            for handle, label in zip(handles, labels)
            if label != "Heat and other utilities"
            or heat_width_points >= 0.5
        ]
        ax.legend(
            handles=[handle for handle, _ in visible_entries],
            labels=[label for _, label in visible_entries],
            loc="upper center",
            bbox_to_anchor=(0.5, -0.15),
            ncol=3,
            frameon=False,
            fontsize=9.5,
            handlelength=1.6,
            handleheight=0.9,
            handletextpad=0.5,
            columnspacing=1.3,
            labelspacing=0.7,
            borderaxespad=0,
        )
        fig.tight_layout()
        fig.subplots_adjust(
            left=0.27, right=0.97, top=0.96, bottom=0.29
        )

        if output_prefix is not None:
            prefix = Path(output_prefix)
            prefix.parent.mkdir(parents=True, exist_ok=True)
            fig.savefig(
                prefix.with_suffix(".png"),
                dpi=600,
                bbox_inches="tight",
                pad_inches=0.08,
            )
            fig.savefig(
                prefix.with_suffix(".svg"),
                bbox_inches="tight",
                pad_inches=0.08,
            )
        if show:
            plt.show()
        return fig, ax


def export_msp_breakdown(breakdown: MSPBreakdown, path) -> None:
    """Export summary, section, unit, and operating-cost tables to Excel."""
    path = Path(path)
    if path.suffix.lower() not in {".xlsx", ".xlsm"}:
        raise ValueError("path must end in .xlsx or .xlsm")
    path.parent.mkdir(parents=True, exist_ok=True)

    summary = pd.DataFrame(
        {
            "Metric": (
                "MSP (USD/gal)",
                "Annual product production (gal/year)",
                "Reconstructed MSP (USD/gal)",
            ),
            "Value": (
                breakdown.msp_usd_per_gal,
                breakdown.annual_product_gal,
                breakdown.section_costs[
                    "net_contribution_usd_per_gal"
                ].sum(),
            ),
        }
    )
    with pd.ExcelWriter(path) as writer:
        summary.to_excel(writer, sheet_name="Summary", index=False)
        breakdown.section_costs.to_excel(
            writer, sheet_name="Section breakdown"
        )
        breakdown.unit_costs.to_excel(
            writer, sheet_name="Unit costs", index=False
        )
        breakdown.operating_costs.to_excel(
            writer, sheet_name="Operating costs", index=False
        )
