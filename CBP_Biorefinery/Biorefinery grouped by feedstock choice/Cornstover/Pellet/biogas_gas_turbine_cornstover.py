"""
biogas_gas_turbine_cornstover.py
================================

Cornstover-local replacement for the SHARED
``Poplar/scenario_ii_implementation/biogas_gas_turbine.py`` builder. The
shared module is NOT edited (project convention: shared modules are left
untouched; feedstock-local fixes live beside the feedstock driver, like
``steam_generating_condenser_cornstover.py`` and
``recovered_steam_train_cornstover.py``).

What this fixes (handoff HANDOFF_biogas_turbine_2026-10-19.md)
--------------------------------------------------------------
The thermodynamics of the shared three-unit Brayton train are correct.
Its *electrical accounting* is not, because two BioSTEAM 2.44.3 library
defaults are applied silently (verified by reading the installed source):

* ``biosteam/units/turbine.py:87`` -- ``Turbine._init`` sets
  ``self.efficiency = 0.65`` when no ``efficiency=`` is passed, and
  ``turbine.py:142-144`` (``Turbine._set_power``) books
  ``power_utility = shaft_work * efficiency``.
* ``biosteam/units/compressor.py:88-100`` -- the auto-selected ``'Screw'``
  cost algorithm gives an ``'Electric motor'`` driver (chosen in
  ``_design``, compressor.py:260) at a heuristic 0.80 (resolved at
  ``compressor.py:226-229``), and ``compressor.py:231-232``
  (``Compressor._set_power``) books
  ``power_utility = shaft_work / driver_efficiency``.

The library labels the 0.80 "heuristic efficiencies at 1,000 hp"
(compressor.py:54) and cites Seider et al. 2017, Ch. 16 for its design
and costing heuristics generally (compressor.py:19-21, :63), but gives no
page for the 0.80 itself -- check Seider before calling it unsourced. The
0.65 (turbine.py:87) has no traceable source (turbine.py:47-48 cites
"[1]_" but the file has no reference list). Neither describes a gas
turbine: the compressors and the
expander sit on ONE shaft, the compressors are not driven by electric
motors, and one generator converts the NET shaft work. The shared builder
therefore reports ``W_t*0.65 + W_c/0.80`` (about 7% of LHV) instead of
``eta_gen*(W_t + W_c/eta_mech)`` (about 38%).

Correct single-shaft accounting used here
-----------------------------------------
Sign convention throughout (BioSTEAM's): ``W_t < 0`` is expander shaft
work produced, ``W_c > 0`` is work delivered into each compressor's fluid,
both from the unit's own stream enthalpies, ``(out.H - in.H)/3600`` kW.

    net_shaft      = W_t + sum(W_c) / eta_mech        (negative = export)
    net_electrical = eta_gen * net_shaft

BioSTEAM's TEA sums each unit's ``power_utility`` separately, so the
per-unit factors are chosen so that their SUM equals the line above:

    expander   : power_utility = W_t * eta_gen
                 -> pass ``efficiency=eta_gen`` (turbine.py:142-144 multiplies)
    compressor : power_utility = W_c * eta_gen / eta_mech
                 -> pass ``driver_efficiency=eta_mech/eta_gen``
                    (compressor.py:231-232 divides)

``driver_efficiency = eta_mech/eta_gen = 0.99/0.985 = 1.0051`` is above
1.0 on purpose. It is a shaft-coupling device that moves the generator
loss onto the compressor's share of the net shaft work; it is NOT a claim
about a motor (there is no motor). ``driver='Electric motor'`` is passed
explicitly only because it is the one branch of ``Compressor._set_power``
that books straight into ``power_utility``: ``'Steam turbine'`` would add
a high-pressure-steam heat utility (compressor.py:238-243) and
``'Gas turbine'`` raises ``RuntimeError`` in 2.44.3 (compressor.py:247).
Because of this device, the unit design tables read "Motor efficiency
0.985" (expander) and "Driver efficiency 1.005" (compressors); those
labels are BioSTEAM's and are misleading here.

Capital cost: one gas turbine, costed once (approved by Kay Glass, 2026-10-19)
------------------------------------------------------------------------------
Kubis's Scenario II has ONE gas turbine and a gas boiler that makes
process steam only. Kubis & Lynd 2023, p. 4: turbine exhaust heat is
recovered as "heat-to-process-steam ... rather than generating additional
electricity via steam turbines"; and in the solids-combustion sensitivity
"The gas boiler (2.5 MM$) was replaced with a solids boiler (46.2 MM$),
and a 42.2 MW steam turbogenerator was added to the project" -- i.e. the
gas-boiler scenarios have no steam turbogenerator. Before this change the model costed that one machine twice:
Kubis's 'Gas turbine' line inside the boiler unit (sized on the boiler's
own electricity output, which is never booked, so it always fell back to
the 8,830 kW reference) PLUS BioSTEAM Screw-compressor costs on this
train. Kay approved three changes on 2026-10-19:

1. The Kubis gas-turbine package cost now sits on this train's expander
   (``KubisPackageExpander``), sized on the train's own net electrical
   output. Kubis's workbook row is a single point with no exponent, so the
   exponent is Seider's gas-expander exponent (source supplied by Kay
   Glass, 2026-10-19; see "Capital-cost constants"):

       purchase(2004$) = 700,000 * (P_net / 8,830.46194 kW) ** 0.81
       installed       = purchase * (bst.CE / 400) * 3.5 * 1.8

   At P_net = 8,830.46 kW and CE 607.5 this returns Kubis's own
   $6,697,687.50 exactly. Setting ``GAS_TURBINE_COST_SCALING_EXPONENT =
   None`` turns scaling off (cost fixed at Kubis's reference).
2. The train's BioSTEAM compressor and expander costs are zeroed
   (``KubisPackageCompressor``; the expander's library cost item is not
   written), so the package is costed once. The Screw-compressor
   correlation (out of range, see below) no longer reaches the TEA.
3. The boiler unit is made steam-only and its 'Gas turbine' line is
   removed (``apply_single_gas_turbine_costing``, applied by the driver
   only when the train was built). It acts only on Kubis's GAS-fired boiler
   (``GasFiredBoilerTurbogenerator`` in the class's MRO); a solids boiler,
   e.g. saf_config_a's NREL ``BoilerTurbogenerator``, which really has a
   steam turbogenerator, is left unchanged. In that configuration changes 1
   and 2 still apply: the train carries Kubis's package cost instead of
   BioSTEAM's compressor costs.

Compressor costed horsepower (no longer used for cost after change 2, kept
for the record): ``Compressor._cost`` would size on
``power_utility.get_property('consumption', 'hp')`` = ``W_c * 0.985/0.99``.

Parameter provenance
--------------------
New in this module -- Kubis, M. R. & Lynd, L. R. (2023), *Sustainable
Energy & Fuels* 7, 3842-3852 (volume/pages as cited in the shared
module's docstring), Electronic Supplementary Information, Appendix A.3,
Table 3 "Gas Turbine Performance Parameters", column "Biogas Turbine"
(Scenarios II & III):

* ``GENERATOR_EFFICIENCY = 0.985``  -- row "Generator Efficiency (%)" = 98.5
* ``COMPRESSOR_MECHANICAL_EFFICIENCY = 0.99`` -- row "Compressor Mechanical
  Efficiency (%)" = 99

Transcription check: read from Kay's own extraction in
``Cornstover/KUBIS_AUDIT_HANDOFF.md`` sec. 7 AND, independently, from the
text layer of the RSC-hosted ESI PDF
(rsc.org/suppdata/d3/se/d3se00353a/d3se00353a1.pdf) on 2026-10-19. Both
give 98.5 and 99. The PDF text layer interleaves Kubis's literature
comparison columns (refs 23-26), so a visual check of the table image is
still recommended before the dissertation cites it.

Imported unchanged from the shared module (single-sourced there):
``PRESSURE_RATIO`` 15.4, ``ISENTROPIC_EFFICIENCY_TURBINE`` 0.90,
``ISENTROPIC_EFFICIENCY_COMPRESSOR`` 0.88 (same Kubis table);
``EXCESS_AIR_RATIO`` 2.0 (Lefebvre & Ballal, *Gas Turbine Combustion*,
3rd ed., sec. 1.3 p. 8); 21/79 dry-air composition (Lefebvre & Ballal
sec. 2.14 p. 70, "23% by mass (21% by volume) of oxygen in the air", as
quoted in parameters_provenance.csv; 0.79 is the balance); ambient
298.15 K / 101325 Pa (standard condition; same
as Kubis Table 3 "Ambient" 25 C / 1.013 bar). See parameters_provenance.csv.

Capital-cost constants (change 1):

* ``KUBIS_GT_REF_PURCHASE_2004 = 700,000`` USD,
  ``KUBIS_GT_REF_NET_KW = 8,830.46194`` kW, ``KUBIS_GT_BARE_MODULE = 3.5``,
  ``KUBIS_GT_INSTALL_FACTOR = 1.8``, ``KUBIS_GT_REF_CEPCI = 400`` (2004) --
  Kubis TEA_Economics_6.22.23.xlsm, CAPEX sheet, row 152 "Biogas Turbine -
  Scenario 2 & 3" (C152 8830.46194 kW, E152 700000, F152 3.5, H152 1.8,
  L152 400; Q152 source "Ulrich and Vasudevan 2004"); read
  directly from the workbook on 2026-10-19. That row has no scaling
  exponent: it is a single point at Kubis's design size. C152 is labelled
  only "Scaling Variable ... kW"; it is read here as NET power because it
  equals ESI Table 3 "Net Power Generation" 8,830 (generator efficiency
  listed separately there). Whether Kubis meant net electrical or net
  shaft (~1.5% apart) is not stated; this module uses net electrical.
* ``GAS_TURBINE_COST_SCALING_EXPONENT = 0.81`` -- Seider, Lewin, Seader,
  Widagdo, Gani & Ng, *Product and Process Design Principles: Synthesis,
  Analysis and Evaluation*, Wiley (2016, per the PDF supplied), Table
  16.32 (p. 483), "Power-recovery turbines -- Gas expanders (pressure
  discharge)": size
  factor P = power extracted, hp; range 20-5,000 hp; C_P = 600 P^0.81;
  carbon steel. Pages 482-485 supplied by Kay Glass on 2026-10-19 (no
  gas-turbine-package row appears on those pages). Two limits, disclosed:
  (a) the row is for a gas EXPANDER, and its exponent is applied here to
  Kubis's whole gas-turbine package cost; (b) both Kubis's reference
  (8,830 kW net = ~11,800 hp) and this train (Kay's 2026-10-19 13:58 EDT
  live run: 10,378 kW net = ~13,900 hp; expander shaft work 18,950 kW =
  ~25,400 hp) lie above the row's 5,000 hp upper bound, so the exponent is
  extrapolated. The scaling
  variable is Kubis's (net electrical kW), not Seider's (power extracted);
  only the exponent is taken from Seider. The old boiler-unit line's 0.6
  (``TURBINE_N`` in pellet_scenario_poplar.py) cited the workbook and
  Ulrich 2004, but the cited workbook row has no exponent; it is no longer
  used.

No longer reaching the TEA after change 2 (library defaults, unsourced,
listed so nothing is silent):

* compressor type -- auto-selected ``'Screw'`` from discharge psig
  (compressor.py:205-212). The Screw correlation's 10-750 hp range is per
  machine (compressor.py:51, :91; evaluated per machine at :269-274): each
  of the 2 parallel air machines (~5,200 hp of ~10,400 hp costed) is ~7x
  above it, and the fuel compressor (~1,035 hp, 1 machine) is ~1.4x above.
  (BioSTEAM's own out-of-bounds warning at :270 compares the TOTAL hp,
  ~1.04e4, which taken at face value implies ~14x.)
  Cost ``exp(8.2496 + 0.7243 ln hp)`` at CE 567
  (compressor.py:92, :99); ``F_BM`` 2.15 (compressor.py:84); ``F_D`` 1.0
  for the 'Electric motor' entry (compressor.py:74).
* expander cost -- turbine type 'Default' whose cost function returns 0
  (turbine.py:68-74). (Its defined ``F_BM`` key 'Turbine(s)' at
  turbine.py:64 also does not match the cost key 'Turbines(s)' at
  turbine.py:169.) ``KubisPackageExpander._cost`` does not call it.

Still at library defaults and still active: ``vle=False`` and material
'Carbon steel' on all three machines (material no longer affects cost).

Not modelled (disclosed):

* Kubis Table 3 "Combustor Efficiency (%)" = 99.5. Representing it means
  choosing what it maps to (unburned CH4 via ``BiogasCombustor(X=0.995)``,
  or a heat loss) -- an interpretation, not a transcription. Left for Kay.
* Combustor pressure drop: the expander inlet is at the full compressor
  discharge pressure (real combustors lose a few %).
* Kubis's fuel inlet state (28 C / 1.2 bar) is not imposed; the fuel
  enters at whatever T/P the driver's split stream carries.
* Combustion air is sized at build time (until 2026-12-03 from the fuel's
  CH4, the shared builder's rule; see the next sentence) and, since 2026-11-30, re-sized on every combustor run
  by the ``_resize_combustion_air`` specification (the shared builder does
  not do this). Since 2026-12-03 the combustor burns every combustible
  species (thermosteam's complete-combustion reactions), not only CH4, and
  the air is sized from the stoichiometric O2 of all of them; for CH4 alone
  this is the same 2 x CH4 rule. The returned ``*_kW`` floats are build-time
  snapshots and are NOT refreshed by a system re-simulation; read live
  values from each unit's ``power_utility.rate`` (and shaft work from
  ``(outs[0].H - ins[0].H)/3600``). ``shaft_accounting_check`` re-verifies
  the live accounting identity but returns ratios, not kW.

Steam-only boiler (change 3) -- what it does
--------------------------------------------
BioSTEAM's ``BoilerTurbogenerator._design``
(_boiler_turbogenerator.py:272-399) sends any boiler heat beyond the steam
demand, ``H_el``, to a built-in steam turbine: ``Work = 0.85*H_el``
(default ``turbogenerator_efficiency``) and only ``0.15*H_el`` to cooling.
``GasFiredBoilerTurbogenerator._cost`` (pellet_scenario_poplar.py:178-223)
replaces the parent ``_cost`` and never books ``Work`` as electricity
(the parent does that at _boiler_turbogenerator.py:402), so before this
change 85% of any surplus heat silently vanished from the energy balance.
The steam-only mixin converts any surplus to rejected heat instead
(cooling duty = -H_el, Work = 0) and warns. It is inert whenever the
boiler is short of fuel (natural gas makeup > 0, as in the 2026-10-19 live
run), because then H_el = 0 already. ``turbogenerator_efficiency = 0`` was
NOT used: with ``satisfy_system_electricity_demand = False`` the
natural-gas solver keys on Work (_boiler_turbogenerator.py:303-350) and
would stop buying makeup gas.

Open items for Kay
------------------
1. Gas-turbine cost scaling exponent 0.81 (Seider Table 16.32, gas
   expanders) is applied outside its 20-5,000 hp range and to a whole
   package rather than an expander alone; confirm this is acceptable.
2. Combustor efficiency 99.5% -- how to represent it, if at all.
3. Turbine exhaust heat recovery: Kubis uses the 675-698 C exhaust to
   partly vaporize process condensate (p. 4); this train vents its
   exhaust (~734 C in the 2026-10-19 run). Kubis's 'Heat recovery HX' is
   costed in the boiler unit but no heat is recovered in the model.
4. ``BoilerTurbogenerator`` sums only ``power_utility.consumption`` when
   computing plant electricity demand (_boiler_turbogenerator.py:270), so
   the compressors' consumption counts as demand while the expander's
   production is not netted. Inert while
   ``BT.satisfy_system_electricity_demand = False``
   (pellet_scenario_poplar.py:425); it would matter if that is reverted.
   TEA electricity cost uses the net rate and is unaffected.
5. NOT changed here, same fallback pattern as the old gas-turbine line:
   ``GasFiredBoilerTurbogenerator._cost`` sizes the 'Boiler' line on heat
   utilities with POSITIVE duty (pellet_scenario_poplar.py:192-201), but
   the boiler's own steam utilities are supply (negative), so it always
   falls back to the reference duty (Scenario 2 anchor, 35,773 kJ/s,
   $450k 2004$) whatever the live steam load is.

Interface
---------
``build_biogas_gas_turbine_cornstover(fuel_gas, ID='BiogasTurbine', ...)``
returns the same keys as the shared ``build_biogas_gas_turbine``
(``air_compressor``, ``fuel_compressor``, ``combustor``, ``turbine``,
``net_power_kW`` with NEGATIVE = net export), so the driver can swap the
import with no other change. Extra float keys carry the shaft-basis
breakdown and the efficiencies used; the driver's ``hasattr(u, 'ID')``
filter ignores them.
"""

import sys
from pathlib import Path

import biosteam as bst

try:
    from biogas_gas_turbine import BiogasCombustor  # noqa: F401
except ImportError:  # standalone use: add the shared Poplar directory
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent
                           / 'Poplar' / 'scenario_ii_implementation'))

from biogas_gas_turbine import (  # noqa: E402
    BiogasCombustor,
    PRESSURE_RATIO,
    EXCESS_AIR_RATIO,
    ISENTROPIC_EFFICIENCY_TURBINE,
    ISENTROPIC_EFFICIENCY_COMPRESSOR,
    AMBIENT_P_PA,
    AMBIENT_T_K,
    AIR_O2_MOL_FRAC,
    AIR_N2_MOL_FRAC,
)

__all__ = (
    'build_biogas_gas_turbine_cornstover',
    'shaft_accounting_check',
    'apply_single_gas_turbine_costing',
    'KubisPackageCompressor',
    'KubisPackageExpander',
    'GENERATOR_EFFICIENCY',
    'COMPRESSOR_MECHANICAL_EFFICIENCY',
)

# Kubis & Lynd 2023, ESI Appendix A.3, Table 3, "Biogas Turbine" column.
GENERATOR_EFFICIENCY = 0.985              # "Generator Efficiency (%)" 98.5
COMPRESSOR_MECHANICAL_EFFICIENCY = 0.99   # "Compressor Mechanical Efficiency (%)" 99

# Kubis TEA_Economics_6.22.23.xlsm, CAPEX sheet, "Biogas Turbine - Scenario
# 2 & 3" (Ulrich and Vasudevan 2004). Approved for use 2026-10-19 (Kay Glass).
KUBIS_GT_REF_PURCHASE_2004 = 700_000.0    # USD, 2004 purchase cost
KUBIS_GT_REF_NET_KW = 8_830.46194         # kW at that cost (= ESI Table 3 "Net Power Generation" 8,830)
KUBIS_GT_BARE_MODULE = 3.5                # bare-module factor
KUBIS_GT_INSTALL_FACTOR = 1.8             # installation factor
KUBIS_GT_REF_CEPCI = 400.0                # CEPCI of the 2004 base year
# Seider et al. 2016, Table 16.32 (p. 483), gas expanders (pressure
# discharge), C_P = 600 P^0.81, 20-5,000 hp. Exponent only; used outside its
# range (see module docstring). None = no scaling.
GAS_TURBINE_COST_SCALING_EXPONENT = 0.81


def _shaft_kW(unit):
    """Enthalpy change the unit imposes on its own stream, kW (from _run)."""
    return (unit.outs[0].H - unit.ins[0].H) / 3600.


class KubisPackageCompressor(bst.IsentropicCompressor, new_graphics=False):
    """
    IsentropicCompressor whose capital cost is carried by the Kubis
    gas-turbine package on the expander (change 2, approved 2026-10-19).
    Mass/energy balance and power accounting are the parent's, unchanged.
    """

    def _cost(self):
        # Costed inside KubisPackageExpander's 'Gas turbine package' item.
        self.baseline_purchase_costs.clear()


class KubisPackageExpander(bst.IsentropicTurbine, new_graphics=False):
    """
    IsentropicTurbine that carries the capital cost of the WHOLE gas-turbine
    package (compressors + combustor + expander + generator) using Kubis's
    'Biogas Turbine - Scenario 2 & 3' reference cost, scaled on the train's
    own net electrical output with ``GAS_TURBINE_COST_SCALING_EXPONENT``
    (Seider Table 16.32 gas-expander exponent 0.81; None = no scaling)
    (change 1, approved 2026-10-19). Mass/energy balance and power accounting are the
    parent's, unchanged.

    Extra init arguments
    --------------------
    package_compressors : tuple of compressor units on the same shaft.
    compressor_mechanical_efficiency : float, as in the builder.
    """
    _F_BM_default = {
        'Gas turbine package': KUBIS_GT_BARE_MODULE * KUBIS_GT_INSTALL_FACTOR,
    }
    _units = {**bst.IsentropicTurbine._units,
              'Package net electric power': 'kW'}

    def _init(self, package_compressors=(),
              compressor_mechanical_efficiency=COMPRESSOR_MECHANICAL_EFFICIENCY,
              **kwargs):
        super()._init(**kwargs)
        self.package_compressors = tuple(package_compressors)
        self.compressor_mechanical_efficiency = float(compressor_mechanical_efficiency)

    def package_net_electric_kW(self):
        """Net electrical export of the package, kW (positive = export),
        recomputed from current stream enthalpies:
        -eta_gen * (W_t + sum(W_c)/eta_mech)."""
        W_t = _shaft_kW(self)
        W_c = sum(_shaft_kW(c) for c in self.package_compressors)
        return -self.efficiency * (W_t + W_c / self.compressor_mechanical_efficiency)

    def _cost(self):
        # Replaces Turbine._cost (turbine.py:159-169), whose 'Default'
        # algorithm costs the expander at $0.
        self.baseline_purchase_costs.clear()
        P_net = self.package_net_electric_kW()
        self.design_results['Package net electric power'] = P_net
        if P_net <= 0.:
            from warnings import warn
            warn(f'{self.ID}: gas-turbine package net power is {P_net:.4g} kW '
                 '(not an exporter); package cost set to 0', RuntimeWarning)
            return
        n = GAS_TURBINE_COST_SCALING_EXPONENT
        purchase_2004 = KUBIS_GT_REF_PURCHASE_2004
        if n is not None:
            purchase_2004 *= (P_net / KUBIS_GT_REF_NET_KW) ** n
        self.baseline_purchase_costs['Gas turbine package'] = (
            purchase_2004 * bst.CE / KUBIS_GT_REF_CEPCI
        )


class _SteamOnlyBoilerSingleGasTurbineMixin:
    """
    Mixed in front of the live boiler unit's class by
    ``apply_single_gas_turbine_costing`` (change 3, approved 2026-10-19).
    """

    def _design(self):
        super()._design()
        D = self.design_results
        work_kW = D.get('Work', 0.)
        self.steam_only_surplus_heat_rejected_kJ_hr = 0.
        if work_kW > 0.:
            # Parent: electricity = TG*H_el; cooling_duty = electricity - H_el;
            # Work = electricity/3600  ->  H_el = Work*3600 - cooling_duty.
            H_el = work_kW * 3600. - self.cooling_duty
            self.cooling_duty = -H_el
            D['Work'] = 0.
            hu_cooling = bst.HeatUtility()
            hu_cooling(self.cooling_duty, self.steam_demand.T)
            # Parent builds heat_utilities = [*hus_heating, hu_cooling].
            self.heat_utilities = [*self.heat_utilities[:-1], hu_cooling]
            self.steam_only_surplus_heat_rejected_kJ_hr = H_el
            # A Work of up to 1 kW while makeup natural gas is bought is only
            # the parent's natural-gas solver tolerance (flx.IQ_interpolation
            # ytol=1 kW, _boiler_turbogenerator.py:350): converted silently.
            # Warn on a genuine surplus: no makeup gas, OR the boiler is also
            # covering plant electricity (gas then bought FOR power that is
            # now rejected), OR Work above that 1 kW tolerance.
            if (self.natural_gas.isempty()
                    or getattr(self, 'satisfy_system_electricity_demand', False)
                    or work_kW > 1.0):
                from warnings import warn
                warn(f'{self.ID}: steam-only boiler has {H_el/3600.:,.0f} kW of '
                     'heat beyond the steam demand; rejected to cooling (no '
                     'steam turbine, Kubis & Lynd 2023 p. 4)', RuntimeWarning)

    def _cost(self):
        super()._cost()
        # The gas-turbine package is costed once, on KubisPackageExpander.
        self.baseline_purchase_costs.pop('Gas turbine', None)


_STEAM_ONLY_CLASSES = {}


def apply_single_gas_turbine_costing(BT):
    """
    Swap the live boiler unit's class to a steam-only subclass of its
    current class that drops the 'Gas turbine' cost line (change 3,
    approved by Kay Glass 2026-10-19). Call once, after the Task 5 CAPEX fix
    and after the gas-turbine train is built. Applies only to a gas-fired
    boiler (see below); returns a small report dict with 'applied'.
    """
    cls = type(BT)
    if issubclass(cls, _SteamOnlyBoilerSingleGasTurbineMixin):
        return {'applied': True, 'already_applied': True, 'BT_class': cls.__name__}
    # Only Kubis's GAS-fired boiler is steam-only and carries the 'Gas
    # turbine' line. A solids boiler (e.g. saf_config_a's NREL
    # BoilerTurbogenerator) really has a steam turbogenerator and no such
    # line, so it is left untouched. Matched by class NAME in the MRO
    # because some scripts load modules by direct file load, which can
    # create duplicate class objects.
    if not any(c.__name__ == 'GasFiredBoilerTurbogenerator' for c in cls.__mro__):
        return {'applied': False, 'BT_class': cls.__name__,
                'reason': 'boiler is not a GasFiredBoilerTurbogenerator; left unchanged'}
    new_cls = _STEAM_ONLY_CLASSES.get(cls)
    if new_cls is None:
        new_cls = type(f'SteamOnly{cls.__name__}',
                       (_SteamOnlyBoilerSingleGasTurbineMixin, cls), {})
        _STEAM_ONLY_CLASSES[cls] = new_cls
    had_gas_turbine_line = 'Gas turbine' in BT.baseline_purchase_costs
    BT.__class__ = new_cls
    return {
        'applied': True,
        'already_applied': False,
        'BT_class_before': cls.__name__,
        'BT_class_after': new_cls.__name__,
        'had_gas_turbine_line_before': had_gas_turbine_line,
    }


def build_biogas_gas_turbine_cornstover(
    fuel_gas, ID='BiogasTurbine',
    pressure_ratio=PRESSURE_RATIO,
    excess_air_ratio=EXCESS_AIR_RATIO,
    eta_turbine=ISENTROPIC_EFFICIENCY_TURBINE,
    eta_compressor=ISENTROPIC_EFFICIENCY_COMPRESSOR,
    generator_efficiency=GENERATOR_EFFICIENCY,
    compressor_mechanical_efficiency=COMPRESSOR_MECHANICAL_EFFICIENCY,
    kubis_package_costing=True,
):
    """
    Same three-unit Brayton train as the shared ``build_biogas_gas_turbine``
    (identical streams, identical thermodynamics), with single-shaft
    electrical accounting and (since 2026-11-30) combustion air re-sized
    on every combustor run; since 2026-12-03 every combustible in the fuel is
    burned and the air follows their total stoichiometric O2. See the module
    docstring for the algebra.

    Parameters
    ----------
    fuel_gas : thermosteam.Stream
        Turbine-bound biogas at near-ambient pressure: CH4/CO2 plus, since
        2026-11-30, the split's water and trace species.
    ID : str
        Base ID for the four sub-units (same naming as the shared builder).
    pressure_ratio, excess_air_ratio, eta_turbine, eta_compressor : float
        As in the shared builder; defaults imported from it.
    generator_efficiency : float
        Generator efficiency applied once, to the net shaft work (0-1].
    compressor_mechanical_efficiency : float
        Compressor shaft input = fluid work / this value (0-1].
    kubis_package_costing : bool
        True (default; approved 2026-10-19): the expander carries the whole
        Kubis gas-turbine package cost and the compressors carry none
        (``KubisPackageExpander`` / ``KubisPackageCompressor``). False: plain
        BioSTEAM classes and library costs (the pre-2026-10-19 behaviour).

    Returns
    -------
    dict with the shared builder's keys plus (build-time snapshots):
        'turbine_shaft_kW'     : expander shaft work W_t, kW (negative)
        'compressor_shaft_kW'  : sum of compressor work into the fluid, kW
        'net_shaft_kW'         : W_t + sum(W_c)/eta_mech, kW (negative = export)
        'net_power_kW'         : sum of the three units' power_utility.rate,
                                 kW (negative = export); equals
                                 generator_efficiency * net_shaft_kW
        'generator_efficiency', 'compressor_mechanical_efficiency' : floats used
    """
    eta_gen = float(generator_efficiency)
    eta_mech = float(compressor_mechanical_efficiency)
    if not (0. < eta_gen <= 1. and 0. < eta_mech <= 1.):
        raise ValueError('generator and mechanical efficiencies must be in (0, 1]')

    P_hi = AMBIENT_P_PA * pressure_ratio

    # CHANGED 2026-12-03 (approved by Kay Glass): the fuel now also carries the
    # ETJ waste gases (butane, hydrogen, hexane, traces), so the combustor burns
    # EVERY combustible species, not only CH4, and the air is sized from the
    # stoichiometric O2 of all of them. The reactions are thermosteam's own
    # complete-combustion reactions for this chemical set
    # (Chemicals.get_combustion_reactions, thermosteam/_chemicals.py:505-521),
    # the same set biosteam's boiler burns (BoilerTurbogenerator,
    # facilities/_boiler_turbogenerator.py:300). Stoichiometric O2 per kmol of
    # each fuel = -(its O2 coefficient). For CH4 alone this is exactly the old
    # rule, O2 = 2 x CH4 (biogas_gas_turbine.py:273-281); excess_air_ratio is
    # unchanged and still multiplies the stoichiometric O2.
    combustion_reactions = fuel_gas.chemicals.get_combustion_reactions()

    def _stoichiometric_O2(fuel):
        return sum(-rxn.istoichiometry['O2'] * fuel.imol[rxn.reactant]
                   for rxn in combustion_reactions)

    O2_supplied = _stoichiometric_O2(fuel_gas) * excess_air_ratio
    N2_supplied = O2_supplied * (AIR_N2_MOL_FRAC / AIR_O2_MOL_FRAC)
    combustion_air = bst.Stream(
        f'{ID}_combustion_air', O2=O2_supplied, N2=N2_supplied,
        phase='g', T=AMBIENT_T_K, P=AMBIENT_P_PA, thermo=fuel_gas.thermo,
    )

    # Overrides the library default driver/efficiency (Screw -> 'Electric
    # motor' at 0.80, compressor.py:88-100 resolved at :226-229) that
    # compressor.py:231-232 divides by:
    # reported = W_c / (eta_mech/eta_gen) = W_c * eta_gen / eta_mech.
    # driver_efficiency > 1 is a shaft-coupling device, not a motor claim.
    compressor_kwargs = dict(
        P=P_hi, eta=eta_compressor,
        driver='Electric motor',
        driver_efficiency=eta_mech / eta_gen,
    )
    Compressor = KubisPackageCompressor if kubis_package_costing else bst.IsentropicCompressor
    fuel_compressor = Compressor(
        f'{ID}_FuelComp', ins=fuel_gas, outs=f'{ID}_fuel_hp', **compressor_kwargs,
    )
    air_compressor = Compressor(
        f'{ID}_AirComp', ins=combustion_air, outs=f'{ID}_air_hp', **compressor_kwargs,
    )
    fuel_compressor.simulate()
    air_compressor.simulate()

    combustor = BiogasCombustor(
        f'{ID}_Combustor',
        ins=(fuel_compressor.outs[0], air_compressor.outs[0]),
        outs=f'{ID}_flue_gas',
    )
    # Same conversion as the CH4 reaction it replaces (BiogasCombustor default X).
    combustion_reactions.X = combustor.reaction.X
    combustor.reaction = combustion_reactions

    # ADDED 2026-11-30 (approved by Kay Glass): re-size the combustion air from the
    # fuel's live CH4 on every run (since 2026-12-03: from the live stoichiometric
    # O2 of all its combustibles, _stoichiometric_O2 above). The air sizing above runs once, at build time,
    # so without this the air (and the air compressor's power) stayed at its
    # build-time value when the fuel changed, e.g. in uncertainty runs. Same rule
    # and same parameters as the sizing above (stoichiometric O2 of the fuel x
    # excess_air_ratio, N2 from the air composition; until 2026-12-03 the rule was
    # O2 = 2 x CH4 x excess_air_ratio, biogas_gas_turbine.py:273-281); nothing new. It is
    # a specification on the combustor, the first unit downstream of both
    # compressors, so the air is correct whatever position the system path gives
    # the air compressor; the air compressor is re-run here so the combustor uses
    # the re-sized air.
    def _resize_combustion_air():
        O2_now = _stoichiometric_O2(fuel_compressor.ins[0]) * excess_air_ratio
        combustion_air.imol['O2'] = O2_now
        combustion_air.imol['N2'] = O2_now * (AIR_N2_MOL_FRAC / AIR_O2_MOL_FRAC)
        air_compressor.run()

    combustor.add_specification(_resize_combustion_air, run=True)
    combustor.simulate()

    # Overrides turbine.py:87 default (0.65) used at turbine.py:142-144:
    # reported = W_t * eta_gen.
    turbine_kwargs = dict(P=AMBIENT_P_PA, eta=eta_turbine, efficiency=eta_gen)
    if kubis_package_costing:
        turbine = KubisPackageExpander(
            f'{ID}_Expander', ins=combustor.outs[0], outs=f'{ID}_exhaust',
            package_compressors=(fuel_compressor, air_compressor),
            compressor_mechanical_efficiency=eta_mech, **turbine_kwargs,
        )
    else:
        turbine = bst.IsentropicTurbine(
            f'{ID}_Expander', ins=combustor.outs[0], outs=f'{ID}_exhaust',
            **turbine_kwargs,
        )
    turbine.simulate()

    W_t = _shaft_kW(turbine)
    W_c = _shaft_kW(fuel_compressor) + _shaft_kW(air_compressor)
    net_shaft_kW = W_t + W_c / eta_mech
    net_power_kW = (
        turbine.power_utility.rate
        + air_compressor.power_utility.rate
        + fuel_compressor.power_utility.rate
    )

    return {
        'air_compressor': air_compressor,
        'fuel_compressor': fuel_compressor,
        'combustor': combustor,
        'turbine': turbine,
        'net_power_kW': net_power_kW,
        'turbine_shaft_kW': W_t,
        'compressor_shaft_kW': W_c,
        'net_shaft_kW': net_shaft_kW,
        'generator_efficiency': eta_gen,
        'compressor_mechanical_efficiency': eta_mech,
    }


def shaft_accounting_check(result, generator_efficiency=None,
                           compressor_mechanical_efficiency=None, rtol=1e-9):
    """
    The test that matters: recompute every unit's shaft work from its own
    stream enthalpies NOW (so it also works after a system re-simulation)
    and confirm that

        sum(power_utility.rate) == eta_gen * (W_t + sum(W_c)/eta_mech)

    and that each unit's reported/shaft ratio is the intended factor
    (eta_gen for the expander, eta_gen/eta_mech for each compressor).
    Efficiencies default to those stored in ``result`` by this module's
    builder; a dict from the shared builder (which stores none) raises
    KeyError unless both efficiencies are passed explicitly.
    Returns a dict of the ratios; raises AssertionError on a mismatch.
    """
    eta_gen = (result['generator_efficiency'] if generator_efficiency is None
               else generator_efficiency)
    eta_mech = (result['compressor_mechanical_efficiency']
                if compressor_mechanical_efficiency is None
                else compressor_mechanical_efficiency)
    expected = {
        'turbine': eta_gen,
        'fuel_compressor': eta_gen / eta_mech,
        'air_compressor': eta_gen / eta_mech,
    }
    ratios = {}
    for key, factor in expected.items():
        unit = result[key]
        ratio = unit.power_utility.rate / _shaft_kW(unit)
        ratios[key] = ratio
        assert abs(ratio / factor - 1.) < rtol, (key, ratio, factor)
    W_t = _shaft_kW(result['turbine'])
    W_c = _shaft_kW(result['fuel_compressor']) + _shaft_kW(result['air_compressor'])
    net_elec_expected = eta_gen * (W_t + W_c / eta_mech)
    net_elec_reported = sum(result[k].power_utility.rate for k in expected)
    assert abs(net_elec_reported / net_elec_expected - 1.) < rtol, (
        net_elec_reported, net_elec_expected)
    ratios['net_reported_over_expected'] = net_elec_reported / net_elec_expected
    return ratios
