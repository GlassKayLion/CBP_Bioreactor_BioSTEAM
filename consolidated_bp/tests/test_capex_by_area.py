from types import SimpleNamespace
import unittest

import matplotlib
import pandas as pd

from consolidated_bp.capex_by_area import (
    calculate_capex_by_area,
    plot_capex_by_area,
)


matplotlib.use("Agg")


class CAPEXByAreaTests(unittest.TestCase):
    def setUp(self):
        self.msp = SimpleNamespace(
            section_costs=pd.DataFrame(
                index=pd.Index(
                    ["Feed", "Distillation", "Product finishing", "Utilities"],
                    name="process_section",
                )
            ),
            unit_costs=pd.DataFrame(
                {
                    "process_section": [
                        "Feed",
                        "Distillation",
                        "Distillation",
                        "Product finishing",
                        "Utilities",
                    ],
                    "unit_id": ["H101", "P301", "P302", "T401", "BT"],
                    "unit_type": [
                        "Heat exchanger",
                        "Pump",
                        "Pump",
                        "Storage tank",
                        "Boiler",
                    ],
                    "installed_equipment_cost_usd": [10.0, 3.0, 7.0, 5.0, 25.0],
                }
            ),
        )

    def test_reuses_msp_costs_and_can_make_six_area_style_merges(self):
        result = calculate_capex_by_area(
            self.msp,
            section_aliases={"Product finishing": "Distillation"},
            equipment_labels={"P301": "Pumps", "P302": "Pumps"},
        )

        self.assertEqual(
            list(result.section_totals.index),
            ["Feed", "Distillation", "Utilities"],
        )
        self.assertEqual(result.total_installed_equipment_cost, 50.0)
        self.assertEqual(
            result.section_totals.loc[
                "Distillation", "installed_equipment_cost_usd"
            ],
            15.0,
        )
        pumps = result.equipment_costs.query("equipment == 'Pumps'").iloc[0]
        self.assertEqual(pumps["installed_equipment_cost_usd"], 10.0)
        self.assertEqual(pumps["unit_ids"], "P301, P302")

    def test_section_order_cannot_silently_drop_capex(self):
        with self.assertRaisesRegex(ValueError, "missing .*Utilities"):
            calculate_capex_by_area(
                self.msp,
                section_order=["Feed", "Distillation", "Product finishing"],
            )

    def test_plot_draws_from_calculated_values(self):
        import matplotlib.pyplot as plt

        result = calculate_capex_by_area(self.msp)
        figure, (axis, legend_axes) = plot_capex_by_area(result)
        figure.canvas.draw()

        self.assertEqual(len(axis.patches), 5)
        self.assertEqual(len(legend_axes), 4)
        plt.close(figure)


if __name__ == "__main__":
    unittest.main()
