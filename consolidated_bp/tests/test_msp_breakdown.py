from types import SimpleNamespace
import unittest

import numpy as np

from consolidated_bp.msp_breakdown import _allocate_fixed_operating_costs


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
