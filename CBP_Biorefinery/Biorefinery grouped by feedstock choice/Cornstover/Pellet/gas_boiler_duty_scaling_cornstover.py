"""
gas_boiler_duty_scaling_cornstover.py
=====================================

Cornstover-local fix (approved by Kay Glass, 2026-10-19): scale the Kubis
gas boiler's capital cost on the boiler's LIVE steam duty. No shared module
is edited; the fix is a mixin placed in front of the live boiler unit's
class, the same composition pattern as ``capex_installation_factor_fix``.

The defect being fixed
----------------------
``GasFiredBoilerTurbogenerator._cost`` (pellet_scenario_poplar.py:178-223)
sizes the 'Boiler' line from heat utilities with POSITIVE duty
(``if hu.duty > 0``, :196). The boiler's own heat utilities are steam it
SUPPLIES, booked with negative duty by BioSTEAM
(``hu.reverse()``, _boiler_turbogenerator.py:361), so the sum is always 0
and the code falls back to the reference duty (:200-201). The 'Boiler'
purchase cost is therefore always the reference figure -- $450,000 (2004$)
at 35,773.12 kJ/s once ``CorrectedGasFiredBoilerTurbogenerator`` has
re-anchored it to Kubis's Scenario 2 row -- whatever the plant's real steam
load. In Kay's 2026-10-19 13:58 EDT run the boiler supplied 84,104 kW of
steam (Output/corn_stover_kubis_2019_wwt_fork/
baseline_record_ethanol_2019_wwt_splice.json: BT low-pressure-steam heat
utility -302,772,915 kJ/hr = the sum of the served units' steam duties;
the console's earlier 80,828 kW is the Tier A check, before Tier B), 2.35x
that reference, but was costed at the reference ($9,556,916 BT installed =
2,524,344.75 + 6,697,687.50 + 334,884 in that run's log).

What this module does
---------------------
``_ScaledGasBoilerMixin._cost`` runs the parent ``_cost`` (unchanged) and
then overwrites only ``baseline_purchase_costs['Boiler']``:

    Q      = sum(hu.duty for hu in self.steam_utilities) / 3600   [kJ/s]
    'Boiler' (2004$) = BOILER_REF_COST * (Q / BOILER_REF_DUTY) ** 0.77

``self.steam_utilities`` are the process units' steam heat utilities that
the boiler serves (positive, consumer-side duties; built in
``BoilerTurbogenerator._load_utility_agents``, the same set BioSTEAM sums
into the boiler's own steam balance at _boiler_turbogenerator.py:289). This
is taken as the counterpart of Kubis's scaling variable: boiler duty in
kJ/s (TEA_Economics_6.22.23.xlsm, Boilers+Turbines sheet, row 6, cells
E6:G6 labelled Boil1/Boil2/Boil3, summed in K6 = 35,773.12 kJ/s =
CAPEX!C144). The workbook does not say whether Boil1-3 are steam-user
duties or boiler heat absorbed (e.g. including feedwater sensible heat);
the equivalence with Q is an assumption. NOT included in Q: a boiler side
steam (``side_steam``), and surplus heat beyond the steam demand -- whether
rejected to cooling by the steam-only mixin or, if that mixin is not
applied, sent to BioSTEAM's built-in turbogenerator ``Work``. When natural
gas is being bought (as in the 2026-10-19 run) heat absorbed equals Q; in
a fuel-surplus case the boiler absorbs more than Q and this basis would
understate its size. The cost basis Q is recorded in
``design_results['Boiler steam duty (cost basis)']`` (kJ/s).

``BOILER_REF_COST`` / ``BOILER_REF_DUTY`` are read off the live class
(``CorrectedGasFiredBoilerTurbogenerator``: 450,000 USD 2004 at
35,773.1198163799 kJ/s, Kubis CAPEX!E144 / C144), so at the reference duty
the line reproduces Kubis's Scenario 2 boiler exactly ($2,524,344.75
installed at CE 607.5 after the 2.052 and 1.8 factors already applied by
that class). CEPCI escalation, F_BM and the 1.8 second stage are unchanged
(``CorrectedGasFiredBoilerTurbogenerator.installed_cost``).

Parameter provenance
--------------------
* ``GAS_BOILER_COST_SCALING_EXPONENT = 0.77`` -- Seider, Lewin, Seader,
  Widagdo, Gani & Ng, *Product and Process Design Principles: Synthesis,
  Analysis and Evaluation*, Wiley (2016, per the PDF Kay supplied),
  Table 16.32, p. 482, "Fired heaters for specific purposes -- Steam
  boiler": size factor Q = heat absorbed, Btu/hr; range 0.5-70 million
  Btu/hr; C_P = 0.416 Q^0.77; carbon steel, pressure to 20 atm. Exponent
  only; the cost level stays Kubis's. Disclosed limit: Kubis's reference
  (35,773 kJ/s = ~122 million Btu/hr) and the 2026-10-19 run (84,104 kW =
  ~287 million Btu/hr) are both above the 70 million Btu/hr upper bound,
  so the exponent is extrapolated. Corroboration only (not used as the
  source): Kubis's own Ref.-Case and Scenario 2 rows (810,000 USD at
  76,155.19 kJ/s; 450,000 USD at 35,773.12 kJ/s) imply
  ln(810/450)/ln(76,155/35,773) = 0.778.
* Superseded: ``BOILER_N = 0.6`` (pellet_scenario_poplar.py:161), which
  never took effect because of the fallback above, and whose cited
  workbook rows contain no exponent.

Usage
-----
``apply_gas_boiler_duty_scaling(BT)`` after the Task 5 CAPEX fix. It acts
only on a boiler whose class MRO contains ``GasFiredBoilerTurbogenerator``
(matched by name, because some scripts load modules by direct file load);
a solids boiler (e.g. saf_config_a's NREL ``BoilerTurbogenerator``) is
left unchanged. It composes with
``biogas_gas_turbine_cornstover.apply_single_gas_turbine_costing``, which
may be applied afterwards.
"""

__all__ = (
    'apply_gas_boiler_duty_scaling',
    'GAS_BOILER_COST_SCALING_EXPONENT',
)

# Seider et al. 2016, Table 16.32 p. 482, steam boiler C_P = 0.416 Q^0.77,
# 0.5-70 million Btu/hr. Exponent only; extrapolated above 70 million Btu/hr
# (see module docstring). Approved for use by Kay Glass, 2026-10-19.
GAS_BOILER_COST_SCALING_EXPONENT = 0.77


class _ScaledGasBoilerMixin:
    """Scales the 'Boiler' line on the live steam duty (see module docstring)."""

    def boiler_steam_duty_kJ_s(self):
        """Steam duty the boiler serves, kJ/s: sum of the served steam
        utilities' (positive) duties."""
        return sum([hu.duty for hu in self.steam_utilities]) / 3600.

    def _cost(self):
        super()._cost()
        Q = self.boiler_steam_duty_kJ_s()
        self.design_results['Boiler steam duty (cost basis)'] = Q
        if Q <= 0.:
            # Nothing to scale on: keep the parent's figure and say so.
            from warnings import warn
            warn(f'{self.ID}: boiler steam duty is {Q:.4g} kJ/s; Boiler cost '
                 'left at the reference figure', RuntimeWarning)
            return
        self.baseline_purchase_costs['Boiler'] = (
            self.BOILER_REF_COST
            * (Q / self.BOILER_REF_DUTY) ** GAS_BOILER_COST_SCALING_EXPONENT
        )


_SCALED_CLASSES = {}


def apply_gas_boiler_duty_scaling(BT):
    """
    Swap the live boiler unit's class to a subclass that scales the 'Boiler'
    cost line on the live steam duty (approved by Kay Glass, 2026-10-19).
    Returns a small report dict with 'applied'.
    """
    cls = type(BT)
    if issubclass(cls, _ScaledGasBoilerMixin):
        return {'applied': True, 'already_applied': True, 'BT_class': cls.__name__}
    if not any(c.__name__ == 'GasFiredBoilerTurbogenerator' for c in cls.__mro__):
        return {'applied': False, 'BT_class': cls.__name__,
                'reason': 'boiler is not a GasFiredBoilerTurbogenerator; left unchanged'}
    for attr in ('BOILER_REF_COST', 'BOILER_REF_DUTY'):
        if not hasattr(cls, attr):
            raise AttributeError(f'{cls.__name__} has no {attr}; cannot scale the boiler')
    new_cls = _SCALED_CLASSES.get(cls)
    if new_cls is None:
        new_cls = type(f'DutyScaled{cls.__name__}', (_ScaledGasBoilerMixin, cls),
                       {'_units': {**getattr(cls, '_units', {}),
                                   'Boiler steam duty (cost basis)': 'kJ/s'}})
        _SCALED_CLASSES[cls] = new_cls
    BT.__class__ = new_cls
    return {
        'applied': True,
        'already_applied': False,
        'BT_class_before': cls.__name__,
        'BT_class_after': new_cls.__name__,
        'boiler_ref_cost_2004_usd': cls.BOILER_REF_COST,
        'boiler_ref_duty_kJ_s': cls.BOILER_REF_DUTY,
        'exponent': GAS_BOILER_COST_SCALING_EXPONENT,
    }
