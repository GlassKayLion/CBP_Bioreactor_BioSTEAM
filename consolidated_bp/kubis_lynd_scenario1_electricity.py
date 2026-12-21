"""Plot the Kubis & Lynd Scenario 1 electricity-demand breakdown.

Run from the repository root with::

    python -m consolidated_bp.kubis_lynd_scenario1_electricity

The figure is saved as both PNG and SVG under
``outputs/kubis_lynd_scenario1/figures``.
"""

from __future__ import annotations

import pandas as pd

from .electricity_breakdown import (
    ElectricityBreakdown,
    plot_electricity_breakdown,
)
from .paths import output_paths


# Values reported for Kubis & Lynd Scenario 1, in MW. Labels use the same
# process-section names as the BioSTEAM electricity breakdown and color map.
ELECTRICITY_DEMAND_MW = {
    "Distillation and purification": 1.39,
    "Wastewater treatment": 0.62,
    "Utilities and facilities": 0.79,
    "Feed and pasteurization": 1.33,
    "CBP fermentation": 11.11,
    "Product finishing": 0.01,
    "Pellet production": 3.29,
}

# The supplied table does not report on-site electricity generation, so grid
# import is assumed to equal gross demand. Change this value if generation data
# become available.
ONSITE_GENERATION_MW = 0.0


def make_breakdown() -> ElectricityBreakdown:
    """Return the literature data in the standard plotting data structure."""
    by_section = pd.DataFrame.from_dict(
        ELECTRICITY_DEMAND_MW,
        orient="index",
        columns=["consumption_mw"],
    )
    by_section["consumption_kw"] = 1000.0 * by_section.pop("consumption_mw")
    by_section["generation_kw"] = 0.0
    by_section["net_demand_kw"] = by_section["consumption_kw"]

    gross_demand_kw = float(by_section["consumption_kw"].sum())
    onsite_generation_kw = 1000.0 * ONSITE_GENERATION_MW
    net_import_kw = gross_demand_kw - onsite_generation_kw
    by_section["gross_demand_share_pct"] = (
        100.0 * by_section["consumption_kw"] / gross_demand_kw
    )
    by_section = by_section.sort_values("consumption_kw", ascending=False)
    by_section.index.name = "process_section"

    return ElectricityBreakdown(
        by_unit=pd.DataFrame(),
        by_section=by_section,
        gross_demand_kw=gross_demand_kw,
        onsite_generation_kw=onsite_generation_kw,
        net_import_kw=net_import_kw,
    )


def main() -> None:
    """Generate and display the Kubis & Lynd Scenario 1 figure."""
    output = output_paths("kubis_lynd_scenario1")
    breakdown = make_breakdown()
    plot_electricity_breakdown(
        breakdown,
        output_prefix=output.figures / "electricity_breakdown",
        show=True,
    )
    print(f"Gross demand: {breakdown.gross_demand_kw / 1000:.2f} MW")
    print(f"Figures saved to: {output.figures}")


if __name__ == "__main__":
    main()
