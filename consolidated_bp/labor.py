"""Capacity-scaled operating-labor estimation for the CBP biorefinery.

The technical and economic assumptions are documented in
``parameters/labor.yaml``. Plant capacity is stored under:
``parameters/feedstock/cornstover.yaml`` under ``total_flow_dry``.
"""

from dataclasses import dataclass
import math

from .config import load_parameters


@dataclass(frozen=True)
class LaborEstimate:
    """Results from the capacity-scaled operating-labor calculation."""

    capacity_dmt_per_day: float
    reference_capacity_dmt_per_day: float
    reference_operators_per_shift: int
    operator_scaling_exponent: float
    unrounded_operators_per_shift: float
    operators_per_shift: int
    crews: int
    total_employees: int
    hours_per_employee_year: float
    hourly_wage_usd: float
    annual_direct_labor_cost: float
    labor_burden_fraction: float

    @property
    def annual_labor_burden(self):
        """Annual payroll and plant-overhead burden in USD/year."""
        return self.annual_direct_labor_cost * self.labor_burden_fraction

    @property
    def annual_labor_cost_with_burden(self):
        """Annual direct labor plus burden in USD/year."""
        return self.annual_direct_labor_cost + self.annual_labor_burden


def _reference_operators_per_shift(parameters):
    """Calculate reference staffing from the Seider process classifications."""
    requirements = parameters["labor_requirements"]
    total = 0
    for name, section in parameters["process_sections"].items():
        operation = section["operation"]
        processing = section["processing"]
        number_of_sections = section.get("number_of_sections", 1)
        try:
            operators = requirements[operation][processing]
        except KeyError as error:
            raise ValueError(
                f"Unknown Seider classification for labor section {name!r}: "
                f"operation={operation!r}, processing={processing!r}."
            ) from error
        if number_of_sections <= 0 or int(number_of_sections) != number_of_sections:
            raise ValueError(
                f"Labor section {name!r} must have a positive integer "
                f"number_of_sections; received {number_of_sections!r}."
            )
        total += operators * int(number_of_sections)
    return total


def labor_operators_by_msp_section(parameters=None):
    """Return reference operators/shift grouped by MSP process section.

    The capacity scaling applies equally to all process areas, so these
    reference operator counts also define each section's share of total direct
    labor and labor burden at every modeled capacity.
    """
    if parameters is None:
        parameters = load_parameters("labor.yaml")["operating_labor"]["value"]

    requirements = parameters["labor_requirements"]
    operators_by_section = {}
    for name, section in parameters["process_sections"].items():
        try:
            msp_section = section["msp_section"]
            operators = requirements[section["operation"]][section["processing"]]
        except KeyError as error:
            raise ValueError(
                f"Incomplete labor-to-MSP mapping for process section {name!r}."
            ) from error
        number_of_sections = section.get("number_of_sections", 1)
        if number_of_sections <= 0 or int(number_of_sections) != number_of_sections:
            raise ValueError(
                f"Labor section {name!r} must have a positive integer "
                f"number_of_sections; received {number_of_sections!r}."
            )
        operators_by_section[msp_section] = (
            operators_by_section.get(msp_section, 0)
            + operators * int(number_of_sections)
        )
    return operators_by_section


def estimate_operating_labor(capacity_dmt_per_day=None, parameters=None):
    """Estimate direct operating labor from dry feedstock capacity.

    Parameters
    ----------
    capacity_dmt_per_day : float, optional
        Plant dry-feed capacity. When omitted, this is loaded from
        ``feedstock/cornstover.yaml -> total_flow_dry -> value``.
    parameters : dict, optional
        The ``operating_labor.value`` mapping from ``labor.yaml``. Supplying a
        mapping is useful for sensitivity analysis and unit testing.

    Returns
    -------
    LaborEstimate
        Staffing and annual direct-labor cost details. Labor burden is
        reported but is not included in ``annual_direct_labor_cost`` because
        the TEA applies it separately.
    """
    if parameters is None:
        parameters = load_parameters("labor.yaml")["operating_labor"]["value"]
    if capacity_dmt_per_day is None:
        feedstock = load_parameters("feedstock/cornstover.yaml")
        capacity_dmt_per_day = feedstock["total_flow_dry"]["value"]

    capacity = float(capacity_dmt_per_day)
    reference_capacity = float(parameters["reference_capacity_dmt_per_day"])
    if capacity <= 0:
        raise ValueError("Dry feedstock capacity must be greater than zero.")
    if reference_capacity <= 0:
        raise ValueError("Reference labor capacity must be greater than zero.")

    reference_operators = _reference_operators_per_shift(parameters)
    wessel_exponent = float(parameters["wessel_exponent"])
    scaling_exponent = 1.0 - wessel_exponent

    # Table 17.3 supplies the reference staffing throughout its stated
    # 10-100 ton/day range. Wessel scaling is applied only above 100 DMT/day.
    capacity_ratio = max(capacity / reference_capacity, 1.0)
    unrounded_operators = reference_operators * capacity_ratio ** scaling_exponent

    rounding = parameters.get("staffing_rounding", "ceil")
    if rounding != "ceil":
        raise ValueError(
            f"Unsupported staffing_rounding {rounding!r}; expected 'ceil'."
        )
    operators_per_shift = math.ceil(unrounded_operators)

    crews = int(parameters["crews"])
    hours_per_employee_year = (
        float(parameters["hours_per_week"])
        * float(parameters["weeks_per_year"])
    )
    hourly_wage = float(parameters["hourly_wage_usd"])
    burden = float(parameters["labor_burden_fraction"])
    if crews <= 0 or hours_per_employee_year <= 0 or hourly_wage < 0:
        raise ValueError("Labor crews and hours must be positive; wage cannot be negative.")
    if burden < 0:
        raise ValueError("Labor burden fraction cannot be negative.")

    total_employees = operators_per_shift * crews
    direct_labor_cost = total_employees * hours_per_employee_year * hourly_wage

    return LaborEstimate(
        capacity_dmt_per_day=capacity,
        reference_capacity_dmt_per_day=reference_capacity,
        reference_operators_per_shift=reference_operators,
        operator_scaling_exponent=scaling_exponent,
        unrounded_operators_per_shift=unrounded_operators,
        operators_per_shift=operators_per_shift,
        crews=crews,
        total_employees=total_employees,
        hours_per_employee_year=hours_per_employee_year,
        hourly_wage_usd=hourly_wage,
        annual_direct_labor_cost=direct_labor_cost,
        labor_burden_fraction=burden,
    )


__all__ = (
    "LaborEstimate",
    "estimate_operating_labor",
    "labor_operators_by_msp_section",
)
