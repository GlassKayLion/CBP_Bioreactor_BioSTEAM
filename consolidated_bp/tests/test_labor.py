import math
import unittest

from consolidated_bp.config import load_parameters
from consolidated_bp.labor import (
    estimate_operating_labor,
    labor_operators_by_msp_section,
)


class LaborEstimationTests(unittest.TestCase):
    def test_seider_reference_staffing_is_traceable_to_process_sections(self):
        estimate = estimate_operating_labor(capacity_dmt_per_day=100)

        self.assertEqual(estimate.reference_operators_per_shift, 18)
        self.assertEqual(estimate.operators_per_shift, 18)

    def test_2000_dmt_per_day_labor_estimate(self):
        estimate = estimate_operating_labor(capacity_dmt_per_day=2000)

        self.assertTrue(math.isclose(estimate.operator_scaling_exponent, 0.22))
        self.assertTrue(
            math.isclose(
                estimate.unrounded_operators_per_shift,
                34.793579,
                rel_tol=1e-6,
            )
        )
        self.assertEqual(estimate.operators_per_shift, 35)
        self.assertEqual(estimate.total_employees, 175)
        self.assertEqual(estimate.annual_direct_labor_cost, 12_740_000)
        self.assertEqual(estimate.annual_labor_burden, 7_644_000)
        self.assertEqual(estimate.annual_labor_cost_with_burden, 20_384_000)

    def test_default_capacity_comes_from_cornstover_yaml(self):
        feedstock = load_parameters("feedstock/cornstover.yaml")
        estimate = estimate_operating_labor()

        self.assertEqual(
            estimate.capacity_dmt_per_day,
            feedstock["total_flow_dry"]["value"],
        )

    def test_msp_labor_allocation_comes_from_seider_classifications(self):
        operators = labor_operators_by_msp_section()

        self.assertEqual(
            operators,
            {
                "Feed and pasteurization": 3,
                "CBP fermentation": 2,
                "Distillation and purification": 2,
                "Pellet production": 3,
                "Wastewater treatment": 2,
                "Utilities and facilities": 6,
            },
        )
        self.assertEqual(sum(operators.values()), 18)


if __name__ == "__main__":
    unittest.main()
