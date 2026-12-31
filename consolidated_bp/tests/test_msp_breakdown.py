from types import SimpleNamespace
import unittest

import numpy as np

from consolidated_bp.msp_breakdown import (
    _allocate_fixed_operating_costs,
    _net_heat_utility_costs,
    plot_msp_breakdown,
    COST_CATEGORIES,
    calculate_msp_breakdown,
)


class AshDisposalCategoryTests(unittest.TestCase):
    def test_registered_and_explicitly_priced_ash_are_materials(self):
        from unittest.mock import patch
        bst = SimpleNamespace(stream_prices={"Ash disposal": -0.2})

        class Record(SimpleNamespace):
            __hash__ = object.__hash__

        for explicitly_priced in (False, True):
            with self.subTest(explicitly_priced=explicitly_priced):
                ash = Record(
                    ID="ash", price=-0.2 if explicitly_priced else 0.0,
                    F_mass=10.0, cost=-2.0,
                )
                unit = Record(
                    ID="BT", line="Boiler", installed_cost=100.0,
                    purchase_cost=50.0, heat_utilities=[], ins=[], outs=[ash],
                    _outlet_utility_indices={"Ash disposal": 0},
                    utility_cost=0.0 if explicitly_priced else 2.0,
                    power_utility=Record(cost=0.0, consumption=0.0, production=0.0),
                )
                ash.source = unit
                product = Record(F_vol=1.0, price=0.0)
                tea = Record(
                    operating_hours=10.0, material_cost=0.0,
                    utility_cost=unit.utility_cost * 10.0,
                    labor_cost=0.0, labor_burden=0.0,
                    ISBL_installed_equipment_cost=100.0, maintenance=0.0,
                    FCI=100.0, property_insurance=0.0, FOC=0.0,
                )
                with patch.dict("sys.modules", {"biosteam": bst}):
                    result = calculate_msp_breakdown(
                        system=Record(units=[unit], feeds=[], products=[product, ash]),
                        tea=tea, product=product, feedstock=None,
                        section_units={"Utilities and facilities": [unit]},
                        labor_operator_counts={"Utilities and facilities": 1.0},
                        msp_usd_per_gal=1.0,
                    )
                row = result.section_costs.iloc[0]
                self.assertAlmostEqual(
                    row["Materials (USD/gal)"] * result.annual_product_gal, 20.0
                )
                self.assertAlmostEqual(row["Heat and other utilities (USD/gal)"], 0.0)
                self.assertAlmostEqual(row["Co-product credits (USD/gal)"], 0.0)
                self.assertAlmostEqual(row["net_contribution_usd_per_gal"], 1.0)
                items = result.operating_costs
                self.assertEqual(items["category"].tolist(), ["Materials"])
                self.assertAlmostEqual(items["cost_usd_per_year"].sum(), 20.0)


class MSPLegendTests(unittest.TestCase):
    def test_heat_residual_is_hidden_and_negative_credit_is_retained(self):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import pandas as pd

        for heat_cost, expected in (
            (0.0, False),
            (1e-8, False),
            (3.407166e-6, False),  # Actual ash-disposal cost in the user's run.
            (1e-4, False),
            (0.1, True),
            (-0.1, True),
        ):
            with self.subTest(heat_cost=heat_cost):
                table = pd.DataFrame(
                    [[1.0, 0.2, 0.1, 0.3, heat_cost, 0.2, -0.1, 0.1, -0.1, -0.2]],
                    columns=COST_CATEGORIES,
                    index=["Plant"],
                )
                table.attrs["category_columns"] = list(COST_CATEGORIES)
                table.attrs["category_labels"] = list(COST_CATEGORIES)
                breakdown = SimpleNamespace(section_costs=table, msp_usd_per_gal=1.3)
                fig, ax = plot_msp_breakdown(breakdown)
                try:
                    labels = [text.get_text() for text in ax.get_legend().get_texts()]
                    self.assertIn("Co-product credits", labels)
                    for label in ("Process electricity", "Produced electricity", "Purchased electricity"):
                        self.assertIn(label, labels)
                    self.assertNotIn("Purchased electricity allocation offset", labels)
                    containers = {c.get_label(): c for c in ax.containers}
                    self.assertNotIn("Purchased electricity allocation offset", containers)
                    from matplotlib.colors import to_rgba
                    for label, color in (
                        ("Produced electricity", "#7cad6b"),
                        ("Purchased electricity", "#8d6f5c"),
                        ("Co-product credits", "#d87774"),
                    ):
                        self.assertEqual(containers[label].patches[0].get_facecolor(), to_rgba(color))
                    # Net annotations still include the hidden allocation offset.
                    expected_net = table.to_numpy().sum()
                    self.assertEqual(ax.texts[0].get_text(), f"${expected_net:.2f}")
                    self.assertEqual("Heat and other utilities" in labels, expected)
                    np.testing.assert_allclose(
                        table["Heat and other utilities"], [heat_cost]
                    )
                finally:
                    plt.close(fig)


class ElectricityCategoryTests(unittest.TestCase):
    def test_gross_power_and_purchase_transfer_reconcile(self):
        from unittest.mock import patch

        class Record(SimpleNamespace):
            __hash__ = object.__hash__

        for generation in (0.0, 40.0, 120.0, 150.0):
            with self.subTest(generation=generation):
                def unit(name, consumption, production):
                    cost = (consumption - production) * 0.1
                    return Record(
                        ID=name, line="Test unit", installed_cost=100.0,
                        purchase_cost=50.0, heat_utilities=[], ins=[], outs=[],
                        utility_cost=cost,
                        power_utility=Record(consumption=consumption,
                                             production=production, price=0.1, cost=cost),
                    )

                consumer = unit("process", 100.0, 0.0)
                # Generation is deliberately assigned outside the facility section;
                # the gross credit must still move to Utilities and facilities.
                generator = unit("generator", 20.0, generation)
                product = Record(F_vol=1.0, price=0.0)
                tea = Record(
                    operating_hours=10.0, material_cost=0.0,
                    utility_cost=(120.0 - generation),
                    labor_cost=0.0, labor_burden=0.0,
                    ISBL_installed_equipment_cost=200.0, maintenance=0.0,
                    FCI=200.0, property_insurance=0.0, FOC=0.0,
                )
                bst = Record(stream_prices={}, PowerUtility=Record(price=0.1))
                with patch.dict("sys.modules", {"biosteam": bst}):
                    result = calculate_msp_breakdown(
                        system=Record(units=[consumer, generator], feeds=[], products=[product]),
                        tea=tea, product=product, feedstock=None,
                        section_units={"Process": [consumer], "Generation": [generator]},
                        labor_operator_counts={"Process": 1.0},
                        msp_usd_per_gal=1.0,
                    )
                annual = result.section_costs * result.annual_product_gal
                facility = "Utilities and facilities"
                self.assertAlmostEqual(annual.loc["Process", "Process electricity (USD/gal)"], 100.0)
                self.assertAlmostEqual(annual.loc["Generation", "Process electricity (USD/gal)"], 20.0)
                self.assertAlmostEqual(annual.loc[facility, "Produced electricity (USD/gal)"], -generation)
                self.assertAlmostEqual(annual.loc[facility, "Purchased electricity (USD/gal)"], max(120.0 - generation, 0.0))
                self.assertAlmostEqual(annual["Purchased electricity allocation offset (USD/gal)"].sum(), -max(120.0 - generation, 0.0))
                self.assertAlmostEqual(annual["Capital / financing / taxes (USD/gal)"].sum(), result.annual_product_gal - tea.utility_cost)
                self.assertAlmostEqual(result.section_costs["net_contribution_usd_per_gal"].sum(), 1.0)
                for category in COST_CATEGORIES[5:9]:
                    items = result.operating_costs
                    self.assertAlmostEqual(
                        items.loc[items.category == category, "cost_usd_per_year"].sum(),
                        annual[f"{category} (USD/gal)"].sum(),
                    )


class NetHeatUtilityCostTests(unittest.TestCase):
    def net_costs(self, entries):
        utilities = [
            SimpleNamespace(agent=SimpleNamespace(ID=agent), cost=cost)
            for agent, cost in entries
        ]
        costs = _net_heat_utility_costs(
            [SimpleNamespace(heat_utilities=[utility]) for utility in utilities]
        )
        result = [costs[id(utility)] for utility in utilities]
        self.assertAlmostEqual(sum(result), sum(cost for _, cost in entries))
        return result

    def test_internal_supply_cancels_all_steam_charges(self):
        np.testing.assert_allclose(
            self.net_costs([("steam", 60), ("steam", 40), ("steam", -100)]),
            [0, 0, 0],
        )

    def test_shortfall_is_allocated_to_consumers(self):
        np.testing.assert_allclose(
            self.net_costs([("steam", 60), ("steam", 40), ("steam", -75)]),
            [15, 10, 0],
        )

    def test_different_agents_do_not_cancel(self):
        np.testing.assert_allclose(
            self.net_costs([("steam", 100), ("cooling_water", -100)]),
            [100, -100],
        )

    def test_excess_supply_retains_net_credit(self):
        np.testing.assert_allclose(
            self.net_costs([("steam", 100), ("steam", -125)]),
            [0, -25],
        )


class FixedOperatingCostAllocationTests(unittest.TestCase):
    def test_labor_uses_operators_and_other_foc_uses_installed_cost(self):
        tea = SimpleNamespace(
            labor_cost=100.0,
            labor_burden=0.60,
            ISBL_installed_equipment_cost=1_000.0,
            maintenance=0.03,
            FCI=2_000.0,
            property_insurance=0.007,
            FOC=204.0,
        )
        installed_fraction = np.array([0.25, 0.75])
        operator_fraction = np.array([0.75, 0.25])

        fixed, labor, maintenance, insurance = _allocate_fixed_operating_costs(
            tea,
            installed_fraction,
            operator_fraction,
        )

        np.testing.assert_allclose(labor, [120.0, 40.0])
        np.testing.assert_allclose(maintenance, [7.5, 22.5])
        np.testing.assert_allclose(insurance, [3.5, 10.5])
        np.testing.assert_allclose(fixed, [131.0, 73.0])
        self.assertAlmostEqual(fixed.sum(), tea.FOC)


if __name__ == "__main__":
    unittest.main()
