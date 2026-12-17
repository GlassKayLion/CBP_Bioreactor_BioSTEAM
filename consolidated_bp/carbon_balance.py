"""Carbon-balance reporting and Kubis scenario-I comparison plots.

The boiler used by this project combusts its complete biogas inlet when it
constructs the ``emissions`` stream.  When biogas production exceeds the
process heat requirement, that stream therefore cannot be used directly in a
carbon balance.  This module estimates how much of the biogas is actually
needed and reports the remaining carbon as surplus biogas.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

import numpy as np
import pandas as pd


CARBON_MW = 12.011  # kg per kmol of carbon atoms

KUBIS_SCENARIO_1_FEEDSTOCK_CARBON = 37427.49825  # kg-C/hr

# Raw Kubis scenario-I results. Inputs are negative so that the stacked plot
# distinguishes non-biomass carbon entering the system from carbon products.
KUBIS_SCENARIO_1_CARBON_FLOWS = {
    "Other": 560.4174505,
    "Ethanol": 11096.90981,
    "Fuel pellets": 13910.195,
    "Fermentation CO₂": 5748.945558,
    "Surplus biogas": 1169.182307,
    "Boiler exhaust": 5504.804279,
    "Nutrients": -692.5126723,
    "Denaturant": 0.0,
}

KUBIS_SCENARIO_1 = {
    category: carbon_flow / KUBIS_SCENARIO_1_FEEDSTOCK_CARBON
    for category, carbon_flow in KUBIS_SCENARIO_1_CARBON_FLOWS.items()
}

CATEGORY_ORDER = tuple(KUBIS_SCENARIO_1)

CATEGORY_COLORS = {
    "Other": "#E5C75E",
    "Ethanol": "#76AAA5",
    "Fuel pellets": "#A5653B",
    "Fermentation CO₂": "#98AEC5",
    "Surplus biogas": "#BC9DB1",
    "Boiler exhaust": "#C75551",
    "Nutrients": "#895B80",
    "Denaturant": "#707C83",
}


@dataclass(frozen=True)
class BiogasSplit:
    """Estimated disposition of a boiler's biogas feed."""

    fraction_burned: float
    fraction_surplus: float
    heat_demand_kJ_per_hr: float
    required_biogas_energy_kJ_per_hr: float
    available_biogas_energy_kJ_per_hr: float


def _streams(streams) -> tuple:
    """Return a tuple for a stream or an iterable of streams."""
    if streams is None:
        return ()
    if hasattr(streams, "get_atomic_flow"):
        return (streams,)
    return tuple(i for i in streams if i is not None)


def _carbon_kmol(streams) -> float:
    return sum(float(i.get_atomic_flow("C")) for i in _streams(streams))


def estimate_biogas_split(boiler, biogas=None) -> BiogasSplit:
    """Estimate the biogas fraction needed to meet process heating demand.

    Call this only after the system has been simulated.  The calculation
    follows the boiler's energy basis (LHV or HHV), accounts for boiler
    efficiency, and assumes any combustible stream in ``boiler.ins[0]`` is
    burned before biogas is used.

    Notes
    -----
    This deliberately sizes combustion to *heating* demand.  It does not burn
    additional biogas merely to produce export electricity.
    """
    if biogas is None:
        biogas = boiler.ins[1]

    steam_utilities = getattr(boiler, "steam_utilities", ())
    # Match gas_boiler.Boiler._design exactly. Some integrated utilities can
    # carry negative duties, so clipping each duty at zero would overstate the
    # net steam demand and consequently overstate the biogas burned.
    heat_demand = sum(float(i.duty) for i in steam_utilities)
    side_steam = getattr(boiler, "side_steam", None)
    if side_steam is not None:
        heat_demand += float(side_steam.H)

    efficiency = float(boiler.boiler_efficiency)
    if not 0.0 < efficiency <= 1.0:
        raise ValueError("boiler_efficiency must be greater than 0 and at most 1")

    basis = getattr(boiler, "boiler_efficiency_basis", "LHV").upper()
    if basis not in ("LHV", "HHV"):
        raise ValueError(f"unsupported boiler efficiency basis: {basis!r}")

    solid_fuel = boiler.ins[0]
    solid_energy = max(float(getattr(solid_fuel, basis)), 0.0)
    biogas_energy = max(float(getattr(biogas, basis)), 0.0)
    required_energy = max(heat_demand / efficiency - solid_energy, 0.0)

    if biogas_energy:
        fraction_burned = float(np.clip(required_energy / biogas_energy, 0.0, 1.0))
    else:
        fraction_burned = 0.0

    return BiogasSplit(
        fraction_burned=fraction_burned,
        fraction_surplus=1.0 - fraction_burned,
        heat_demand_kJ_per_hr=heat_demand,
        required_biogas_energy_kJ_per_hr=required_energy,
        available_biogas_energy_kJ_per_hr=biogas_energy,
    )


def carbon_balance_breakdown(
    *,
    feedstock,
    ethanol_product,
    fuel_pellets,
    fermentation_co2,
    biogas,
    boiler,
    other_outlets=(),
    nutrients=(),
    denaturant_inputs=(),
) -> pd.DataFrame:
    """Build a Kubis-compatible carbon-balance breakdown.

    Positive values are carbon leaving the process.  Nutrients and denaturant
    are shown as negative values because they are non-feedstock carbon inputs.
    Fractions use feedstock carbon alone as the denominator, as in the Kubis
    scenario-I plot.

    The ethanol product may contain denaturant; reporting the complete product
    and the denaturant as a negative input makes its net contribution explicit.
    ``denaturant_inputs`` may also include small carbon-bearing cleaning inputs
    such as ``citric_R602``.
    """
    feedstock_carbon = _carbon_kmol(feedstock)
    if feedstock_carbon <= 0.0:
        raise ValueError("feedstock must contain a positive carbon flow")

    split = estimate_biogas_split(boiler, biogas)
    biogas_carbon = _carbon_kmol(biogas)

    # The solid boiler feed is included because it is also converted to flue
    # gas. It is zero in the current CBP system, but this keeps the calculation
    # valid if a future system supplies a combustible solid to the boiler.
    # Purchased fuel (boiler.ins[3]) is intentionally excluded: this chart
    # follows feedstock carbon, not fossil carbon entering from outside the
    # process boundary.
    boiler_exhaust_carbon = (
        _carbon_kmol(boiler.ins[0])
        + split.fraction_burned * biogas_carbon
    )

    flows = {
        "Other": _carbon_kmol(other_outlets),
        "Ethanol": _carbon_kmol(ethanol_product),
        "Fuel pellets": _carbon_kmol(fuel_pellets),
        "Fermentation CO₂": _carbon_kmol(fermentation_co2),
        "Surplus biogas": split.fraction_surplus * biogas_carbon,
        "Boiler exhaust": boiler_exhaust_carbon,
        "Nutrients": -_carbon_kmol(nutrients),
        "Denaturant": -_carbon_kmol(denaturant_inputs),
    }

    table = pd.DataFrame(
        {
            "Category": CATEGORY_ORDER,
            "Carbon (kmol-C/hr)": [flows[i] for i in CATEGORY_ORDER],
        }
    )
    table["Carbon (kg-C/hr)"] = table["Carbon (kmol-C/hr)"] * CARBON_MW
    table["Fraction of feedstock carbon"] = (
        table["Carbon (kmol-C/hr)"] / feedstock_carbon
    )
    table["% of feedstock carbon"] = 100.0 * table["Fraction of feedstock carbon"]

    table.attrs["feedstock_carbon_kmol_per_hr"] = feedstock_carbon
    table.attrs["feedstock_carbon_kg_per_hr"] = feedstock_carbon * CARBON_MW
    table.attrs["fraction_burned"] = split.fraction_burned
    table.attrs["fraction_surplus"] = split.fraction_surplus
    table.attrs["heat_demand_kJ_per_hr"] = split.heat_demand_kJ_per_hr
    table.attrs["carbon_closure_fraction"] = table[
        "Fraction of feedstock carbon"
    ].sum()
    return table


def _fractions(balance) -> dict[str, float]:
    if isinstance(balance, pd.DataFrame):
        required = {"Category", "Fraction of feedstock carbon"}
        missing = required.difference(balance.columns)
        if missing:
            raise ValueError(f"balance table is missing columns: {sorted(missing)}")
        return dict(
            zip(balance["Category"], balance["Fraction of feedstock carbon"])
        )
    return dict(balance)


def carbon_balance_comparison_table(
    balance: pd.DataFrame,
    *,
    system_label: str = "BioSTEAM",
    kubis_feedstock_carbon: float = KUBIS_SCENARIO_1_FEEDSTOCK_CARBON,
    kubis_carbon_flows: Mapping[str, float] = KUBIS_SCENARIO_1_CARBON_FLOWS,
) -> pd.DataFrame:
    """Return a clean, side-by-side Kubis and simulated-system table.

    Carbon-flow differences are calculated as the simulated system minus
    Kubis. Fraction differences are reported as percentage points, which is
    easier to interpret than a percent change when a reference value is zero.
    """
    required = {
        "Category",
        "Carbon (kg-C/hr)",
        "Fraction of feedstock carbon",
    }
    missing = required.difference(balance.columns)
    if missing:
        raise ValueError(f"balance table is missing columns: {sorted(missing)}")

    system_feedstock = balance.attrs.get("feedstock_carbon_kg_per_hr")
    if system_feedstock is None:
        raise ValueError(
            "balance table is missing its feedstock-carbon metadata; "
            "create it with carbon_balance_breakdown"
        )

    simulated = balance.set_index("Category")
    rows = [
        {
            "Category": "Feedstock",
            "Kubis (kg-C/hr)": kubis_feedstock_carbon,
            "Kubis (fraction)": 1.0,
            f"{system_label} (kg-C/hr)": system_feedstock,
            f"{system_label} (fraction)": 1.0,
        }
    ]
    for category in CATEGORY_ORDER:
        kubis_flow = float(kubis_carbon_flows.get(category, 0.0))
        if category in simulated.index:
            system_flow = float(simulated.at[category, "Carbon (kg-C/hr)"])
            system_fraction = float(
                simulated.at[category, "Fraction of feedstock carbon"]
            )
        else:
            system_flow = system_fraction = 0.0
        rows.append(
            {
                "Category": category,
                "Kubis (kg-C/hr)": kubis_flow,
                "Kubis (fraction)": kubis_flow / kubis_feedstock_carbon,
                f"{system_label} (kg-C/hr)": system_flow,
                f"{system_label} (fraction)": system_fraction,
            }
        )

    table = pd.DataFrame(rows)
    kubis_flow_column = "Kubis (kg-C/hr)"
    kubis_fraction_column = "Kubis (fraction)"
    system_flow_column = f"{system_label} (kg-C/hr)"
    system_fraction_column = f"{system_label} (fraction)"

    category_rows = table["Category"] != "Feedstock"
    positive_rows = category_rows & (table[kubis_flow_column] >= 0.0)
    system_positive_rows = category_rows & (table[system_flow_column] >= 0.0)
    negative_rows = category_rows & (table[kubis_flow_column] < 0.0)
    system_negative_rows = category_rows & (table[system_flow_column] < 0.0)

    def summary_row(label, kubis_mask, system_mask):
        return {
            "Category": label,
            kubis_flow_column: table.loc[kubis_mask, kubis_flow_column].sum(),
            kubis_fraction_column: table.loc[
                kubis_mask, kubis_fraction_column
            ].sum(),
            system_flow_column: table.loc[system_mask, system_flow_column].sum(),
            system_fraction_column: table.loc[
                system_mask, system_fraction_column
            ].sum(),
        }

    summaries = pd.DataFrame(
        [
            summary_row("Positive outputs", positive_rows, system_positive_rows),
            summary_row("Non-biomass inputs", negative_rows, system_negative_rows),
            summary_row("Net accounted carbon", category_rows, category_rows),
        ]
    )
    table = pd.concat((table, summaries), ignore_index=True)
    table["Difference (kg-C/hr)"] = (
        table[system_flow_column] - table[kubis_flow_column]
    )
    table["Difference (percentage points)"] = 100.0 * (
        table[system_fraction_column] - table[kubis_fraction_column]
    )
    return table


def plot_carbon_balance_comparison(
    balance,
    *,
    kubis: Mapping[str, float] = KUBIS_SCENARIO_1,
    system_label: str = "BioSTEAM",
    output_prefix=None,
    show: bool = False,
):
    """Plot Kubis scenario I beside a simulated-system carbon balance.

    If ``output_prefix`` is supplied, both PNG (600 dpi) and SVG files are
    written.  The function returns ``(figure, axes)`` for further formatting.
    """
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    simulated = _fractions(balance)
    datasets = (dict(kubis), simulated)

    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "DejaVu Sans"],
            "font.size": 12,
            "svg.fonttype": "none",
        }
    )
    fig, ax = plt.subplots(figsize=(7.6, 5.5))
    fig.subplots_adjust(left=0.15, right=0.66, bottom=0.15, top=0.96)

    positive_tops = []
    negative_tops = []
    for x, data in enumerate(datasets):
        positive_bottom = negative_bottom = 0.0
        for category in CATEGORY_ORDER:
            value = float(data.get(category, 0.0))
            if value == 0.0:
                continue
            bottom = positive_bottom if value > 0.0 else negative_bottom
            ax.bar(
                x,
                value,
                bottom=bottom,
                width=0.54,
                color=CATEGORY_COLORS[category],
                edgecolor="none",
                linewidth=0,
                zorder=3,
            )
            if value > 0.0:
                positive_bottom += value
            else:
                negative_bottom += value
        positive_tops.append(positive_bottom)
        negative_tops.append(negative_bottom)

    lower = min(-0.1, min(negative_tops) - 0.02)
    upper = max(1.1, max(positive_tops) + 0.05)
    lower = np.floor(lower * 10.0) / 10.0
    upper = np.ceil(upper * 10.0) / 10.0
    ax.set_xlim(-0.52, 1.52)
    ax.set_ylim(lower, upper)
    ax.set_yticks(np.round(np.arange(lower, upper + 0.01, 0.1), 1))
    ax.set_ylabel("Fraction of feedstock carbon")
    ax.set_xticks((0, 1), ("Kubis\n(Scenario I)", system_label))
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#E7E7E7", linewidth=0.8)
    ax.axhline(0, color="#4A4A4A", linewidth=1, zorder=4)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.tick_params(axis="both", length=0, pad=8)

    legend_order = (
        "Boiler exhaust",
        "Surplus biogas",
        "Fermentation CO₂",
        "Fuel pellets",
        "Ethanol",
        "Other",
        "Nutrients",
        "Denaturant",
    )
    handles = [
        Patch(
            facecolor=CATEGORY_COLORS[i],
            edgecolor="none",
            label=(r"Fermentation $\mathrm{CO_2}$" if i == "Fermentation CO₂" else i),
        )
        for i in legend_order
    ]
    ax.legend(
        handles=handles,
        loc="center left",
        bbox_to_anchor=(1.04, 0.52),
        frameon=False,
        handlelength=1.4,
        labelspacing=0.85,
        borderaxespad=0,
        fontsize=11,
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
            prefix.with_suffix(".svg"), bbox_inches="tight", facecolor="white"
        )
    if show:
        plt.show()
    return fig, ax


def export_carbon_balance(
    balance: pd.DataFrame,
    path,
    *,
    system_label: str = "BioSTEAM",
) -> None:
    """Export the balance, Kubis comparison, and diagnostics to Excel."""
    diagnostics = pd.DataFrame(
        {
            "Metric": (
                "Feedstock carbon (kmol-C/hr)",
                "Feedstock carbon (kg-C/hr)",
                "Biogas fraction burned",
                "Biogas fraction surplus",
                "Heating demand (kJ/hr)",
                "Carbon closure (fraction of feedstock carbon)",
            ),
            "Value": (
                balance.attrs.get("feedstock_carbon_kmol_per_hr", np.nan),
                balance.attrs.get("feedstock_carbon_kg_per_hr", np.nan),
                balance.attrs.get("fraction_burned", np.nan),
                balance.attrs.get("fraction_surplus", np.nan),
                balance.attrs.get("heat_demand_kJ_per_hr", np.nan),
                balance.attrs.get("carbon_closure_fraction", np.nan),
            ),
        }
    )
    comparison = carbon_balance_comparison_table(
        balance, system_label=system_label
    )
    with pd.ExcelWriter(path) as writer:
        balance.to_excel(writer, sheet_name="Carbon balance", index=False)
        comparison.to_excel(writer, sheet_name="Kubis comparison", index=False)
        diagnostics.to_excel(writer, sheet_name="Diagnostics", index=False)
