"""Energy-recovery reporting and Kubis scenario-I comparison plots.

The functions in this module are intended for use after a BioSTEAM system has
been simulated. They calculate product-energy flows on a lower-heating-value
(LHV) basis and compare them with the enhanced-heat-integration scenario from
Kubis et al.

The project boiler combusts its complete biogas inlet internally, including
biogas in excess of the process heating requirement. Consequently, its outlet
streams cannot identify surplus biogas directly. This module uses the same
boiler-demand calculation as :mod:`consolidated_bp.carbon_balance` to estimate
the fraction of biogas that could instead leave the process as a co-product.
"""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

import numpy as np
import pandas as pd

from .carbon_balance import estimate_biogas_split


KUBIS_SCENARIO_1_FEEDSTOCK_LHV = 1_293_825.053  # MJ/hr

KUBIS_SCENARIO_1_ENERGY_FLOWS = {
    "Ethanol": 568_748.5313,
    "Fuel pellets": 524_035.3537,
    "Surplus biogas": 39_491.40113,
    "Net electricity": -66_760.61887,
}

KUBIS_SCENARIO_1 = {
    category: energy / KUBIS_SCENARIO_1_FEEDSTOCK_LHV
    for category, energy in KUBIS_SCENARIO_1_ENERGY_FLOWS.items()
}

CATEGORY_ORDER = tuple(KUBIS_SCENARIO_1_ENERGY_FLOWS)

CATEGORY_COLORS = {
    "Ethanol": "#76AAA5",
    "Fuel pellets": "#A87C9F",
    "Surplus biogas": "#5778A4",
    "Net electricity": "#E49444",
}


def _stream_lhv_mj_per_hr(stream) -> float:
    """Return a stream LHV in MJ/hr."""
    return float(stream.LHV) / 1e3


def energy_balance_breakdown(
    *,
    feedstock,
    ethanol_product,
    fuel_pellets,
    system,
    boiler,
    biogas=None,
) -> pd.DataFrame:
    """Build a Kubis-compatible product-energy breakdown.

    Parameters
    ----------
    feedstock:
        Primary biomass feed stream. Its LHV is the normalization basis.
    ethanol_product:
        Final ethanol product stream.
    fuel_pellets:
        Fuel-pellet product stream.
    system:
        Simulated BioSTEAM system. Its net power demand is converted using
        3.6 MJ/kWh and reported as a negative energy flow.
    boiler:
        Simulated boiler facility used to determine process heating demand.
    biogas:
        Biogas stream supplied to the boiler. Defaults to ``boiler.ins[1]``.

    Returns
    -------
    pandas.DataFrame
        Energy flows in MJ/hr and fractions of feedstock LHV. Diagnostics and
        the fractional energy recovery are stored in ``table.attrs``.

    Notes
    -----
    The ethanol stream is reported exactly as supplied. If it contains an
    external denaturant, that denaturant's LHV is therefore included, matching
    the direct stream-LHV calculation used in the existing notebooks.
    """
    if biogas is None:
        biogas = boiler.ins[1]

    feedstock_lhv = _stream_lhv_mj_per_hr(feedstock)
    if not np.isfinite(feedstock_lhv) or feedstock_lhv <= 0.0:
        raise ValueError("feedstock must have a positive, finite LHV")

    split = estimate_biogas_split(boiler, biogas)
    biogas_lhv = max(_stream_lhv_mj_per_hr(biogas), 0.0)
    surplus_biogas_lhv = split.fraction_surplus * biogas_lhv

    power_utility = system.power_utility
    net_power_kw = float(
        getattr(power_utility, "power", getattr(power_utility, "rate", 0.0))
    )
    flows = {
        "Ethanol": _stream_lhv_mj_per_hr(ethanol_product),
        "Fuel pellets": _stream_lhv_mj_per_hr(fuel_pellets),
        "Surplus biogas": surplus_biogas_lhv,
        "Net electricity": -net_power_kw * 3.6,
    }

    table = pd.DataFrame(
        {
            "Category": CATEGORY_ORDER,
            "Energy (MJ/hr)": [flows[i] for i in CATEGORY_ORDER],
        }
    )
    table["Fraction of feedstock LHV"] = (
        table["Energy (MJ/hr)"] / feedstock_lhv
    )
    table["% of feedstock LHV"] = (
        100.0 * table["Fraction of feedstock LHV"]
    )

    table.attrs["feedstock_lhv_mj_per_hr"] = feedstock_lhv
    table.attrs["biogas_lhv_mj_per_hr"] = biogas_lhv
    table.attrs["surplus_biogas_lhv_mj_per_hr"] = surplus_biogas_lhv
    table.attrs["biogas_fraction_burned"] = split.fraction_burned
    table.attrs["biogas_fraction_surplus"] = split.fraction_surplus
    table.attrs["boiler_heat_demand_kj_per_hr"] = (
        split.heat_demand_kJ_per_hr
    )
    table.attrs["net_power_kw"] = net_power_kw
    table.attrs["fractional_energy_recovery"] = float(
        table["Fraction of feedstock LHV"].sum()
    )
    return table


def _fractions(balance) -> dict[str, float]:
    if isinstance(balance, pd.DataFrame):
        required = {"Category", "Fraction of feedstock LHV"}
        missing = required.difference(balance.columns)
        if missing:
            raise ValueError(f"balance table is missing columns: {sorted(missing)}")
        return dict(zip(balance["Category"], balance["Fraction of feedstock LHV"]))
    return dict(balance)


def energy_balance_comparison_table(
    balance: pd.DataFrame,
    *,
    system_label: str = "This study",
    kubis_feedstock_lhv: float = KUBIS_SCENARIO_1_FEEDSTOCK_LHV,
    kubis_energy_flows: Mapping[str, float] = KUBIS_SCENARIO_1_ENERGY_FLOWS,
) -> pd.DataFrame:
    """Return a side-by-side Kubis and simulated-system energy table."""
    required = {"Category", "Energy (MJ/hr)", "Fraction of feedstock LHV"}
    missing = required.difference(balance.columns)
    if missing:
        raise ValueError(f"balance table is missing columns: {sorted(missing)}")

    system_feedstock_lhv = balance.attrs.get("feedstock_lhv_mj_per_hr")
    if system_feedstock_lhv is None:
        raise ValueError(
            "balance table is missing its feedstock-LHV metadata; "
            "create it with energy_balance_breakdown"
        )
    if kubis_feedstock_lhv <= 0.0:
        raise ValueError("kubis_feedstock_lhv must be positive")

    simulated = balance.set_index("Category")
    rows = [
        {
            "Category": "Feedstock",
            "Kubis (MJ/hr)": float(kubis_feedstock_lhv),
            "Kubis (fraction)": 1.0,
            f"{system_label} (MJ/hr)": float(system_feedstock_lhv),
            f"{system_label} (fraction)": 1.0,
        }
    ]
    for category in CATEGORY_ORDER:
        kubis_energy = float(kubis_energy_flows.get(category, 0.0))
        if category in simulated.index:
            system_energy = float(simulated.at[category, "Energy (MJ/hr)"])
            system_fraction = float(
                simulated.at[category, "Fraction of feedstock LHV"]
            )
        else:
            system_energy = system_fraction = 0.0
        rows.append(
            {
                "Category": category,
                "Kubis (MJ/hr)": kubis_energy,
                "Kubis (fraction)": kubis_energy / kubis_feedstock_lhv,
                f"{system_label} (MJ/hr)": system_energy,
                f"{system_label} (fraction)": system_fraction,
            }
        )

    table = pd.DataFrame(rows)
    kubis_energy_column = "Kubis (MJ/hr)"
    kubis_fraction_column = "Kubis (fraction)"
    system_energy_column = f"{system_label} (MJ/hr)"
    system_fraction_column = f"{system_label} (fraction)"
    product_rows = table["Category"] != "Feedstock"

    summary = pd.DataFrame(
        [
            {
                "Category": "Fractional energy recovery",
                kubis_energy_column: table.loc[
                    product_rows, kubis_energy_column
                ].sum(),
                kubis_fraction_column: table.loc[
                    product_rows, kubis_fraction_column
                ].sum(),
                system_energy_column: table.loc[
                    product_rows, system_energy_column
                ].sum(),
                system_fraction_column: table.loc[
                    product_rows, system_fraction_column
                ].sum(),
            }
        ]
    )
    table = pd.concat((table, summary), ignore_index=True)
    table["Difference (MJ/hr)"] = (
        table[system_energy_column] - table[kubis_energy_column]
    )
    table["Difference (percentage points)"] = 100.0 * (
        table[system_fraction_column] - table[kubis_fraction_column]
    )
    return table


def plot_energy_balance_comparison(
    balance,
    *,
    kubis: Mapping[str, float] = KUBIS_SCENARIO_1,
    system_label: str = "This study",
    output_prefix=None,
    show: bool = False,
):
    """Plot Kubis scenario I beside a simulated-system energy balance.

    If ``output_prefix`` is supplied, both PNG (600 dpi) and SVG files are
    written. The function returns ``(figure, axes)`` for further formatting.
    ``balance`` may be the DataFrame returned by :func:`energy_balance_breakdown`
    or a mapping of category names to feedstock-LHV fractions.
    """
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    datasets = (dict(kubis), _fractions(balance))

    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "DejaVu Sans"],
            "font.size": 12,
            "svg.fonttype": "none",
        }
    )
    fig, ax = plt.subplots(figsize=(7.6, 5.5))
    fig.subplots_adjust(left=0.15, right=0.68, bottom=0.17, top=0.96)

    positive_tops = []
    negative_tops = []
    recoveries = []
    bar_width = 0.48
    line_style = (0, (5, 3))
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
                width=bar_width,
                color=CATEGORY_COLORS[category],
                edgecolor="none",
                linewidth=0,
                zorder=3,
            )
            if value > 0.0:
                positive_bottom += value
            else:
                negative_bottom += value

        recovery = sum(float(data.get(i, 0.0)) for i in CATEGORY_ORDER)
        ax.hlines(
            recovery,
            xmin=x - bar_width / 2,
            xmax=x + bar_width / 2,
            color="#252525",
            linestyle=line_style,
            linewidth=2,
            zorder=5,
        )
        ax.annotate(
            f"{recovery:.1%}",
            (x + bar_width / 2, recovery),
            xytext=(5, 0),
            textcoords="offset points",
            va="center",
            fontsize=10,
        )
        positive_tops.append(positive_bottom)
        negative_tops.append(negative_bottom)
        recoveries.append(recovery)

    lower = min(-0.1, min(negative_tops) - 0.02, min(recoveries) - 0.02)
    upper = max(1.0, max(positive_tops) + 0.05, max(recoveries) + 0.05)
    lower = np.floor(lower * 10.0) / 10.0
    upper = np.ceil(upper * 10.0) / 10.0
    ax.set_xlim(-0.52, 1.52)
    ax.set_ylim(lower, upper)
    ax.set_yticks(np.round(np.arange(lower, upper + 0.01, 0.1), 1))
    ax.set_ylabel("Fraction of feedstock LHV")
    ax.set_xticks((0, 1), ("Kubis\n(Scenario I)", system_label))
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#E7E7E7", linewidth=0.8)
    ax.axhline(0, color="#4A4A4A", linewidth=1, zorder=4)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.tick_params(axis="both", length=0, pad=8)

    legend_order = (
        "Surplus biogas",
        "Fuel pellets",
        "Ethanol",
        "Net electricity",
    )
    handles = [
        Patch(
            facecolor=CATEGORY_COLORS[i],
            edgecolor="none",
            label=i,
        )
        for i in legend_order
    ]
    handles.append(
        Line2D(
            (0, 1),
            (0, 0),
            color="#252525",
            linestyle=line_style,
            linewidth=2,
            label="Fractional energy recovery",
        )
    )
    ax.legend(
        handles=handles,
        loc="center left",
        bbox_to_anchor=(1.04, 0.52),
        frameon=False,
        handlelength=1.5,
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
            prefix.with_suffix(".svg"),
            bbox_inches="tight",
            facecolor="white",
        )
    if show:
        plt.show()
    return fig, ax


def export_energy_balance(
    balance: pd.DataFrame,
    path,
    *,
    system_label: str = "This study",
) -> None:
    """Export the energy balance, Kubis comparison, and diagnostics to Excel."""
    diagnostics = pd.DataFrame(
        {
            "Metric": (
                "Feedstock LHV (MJ/hr)",
                "Biogas LHV (MJ/hr)",
                "Surplus biogas LHV (MJ/hr)",
                "Biogas fraction burned",
                "Biogas fraction surplus",
                "Boiler heating demand (kJ/hr)",
                "Net electricity demand (kW)",
                "Fractional energy recovery",
            ),
            "Value": (
                balance.attrs.get("feedstock_lhv_mj_per_hr", np.nan),
                balance.attrs.get("biogas_lhv_mj_per_hr", np.nan),
                balance.attrs.get("surplus_biogas_lhv_mj_per_hr", np.nan),
                balance.attrs.get("biogas_fraction_burned", np.nan),
                balance.attrs.get("biogas_fraction_surplus", np.nan),
                balance.attrs.get("boiler_heat_demand_kj_per_hr", np.nan),
                balance.attrs.get("net_power_kw", np.nan),
                balance.attrs.get("fractional_energy_recovery", np.nan),
            ),
        }
    )
    comparison = energy_balance_comparison_table(
        balance, system_label=system_label
    )
    with pd.ExcelWriter(path) as writer:
        balance.to_excel(writer, sheet_name="Energy balance", index=False)
        comparison.to_excel(writer, sheet_name="Kubis comparison", index=False)
        diagnostics.to_excel(writer, sheet_name="Diagnostics", index=False)
