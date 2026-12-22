#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ua_rules_2026_10_21.py
======================
Uncertainty-parameter rules for the corn stover Kubis-basis UA, as decided by
Kay Glass on 2026-10-20/21 (parameters_provenance.csv, row "UA default range
for parameters without a sourced range"; ua_parameter_inventory_2026-10-20.csv).

RANGES CHANGED 2026-11-05 (Kay Glass with Hafi Wadgama, meeting of 2026-11-05)
------------------------------------------------------------------------------
These replace the corresponding parts of the 2026-10-20/21 rule below:
* CAPITAL parameters keep Triangle(0.85 x base, base, 1.30 x base) (Loh et al.
  2002, p. 3): @cost-item base costs, every purchase-cost multiplier (disc mill,
  Kubis pellet items, gas boiler lines, gas-turbine package, distillation
  columns, ETJ units) and the Kubis pellet install factor. T102 keeps its Amos
  (1998) range.
* EVERY NON-CAPITAL parameter without a sourced range gets
  Uniform(0.8 x base, 1.2 x base) (NONCAPITAL_FRAC = 0.20; Kay's answer
  2026-11-05: "every non-capital param"): electricity rates of @cost items,
  stream and heat-utility agent prices, the water and stream-utility prices,
  feedstock flow rate (plant scale), income tax, startup months, every R337 and
  R201 reaction conversion (R202: see the evening change below), disc-mill specific energy, dryer power, pellet
  moisture, generator and compressor efficiencies, labor cost, labor burden,
  property insurance and maintenance. The 0.999 conversion cap and the 1.0
  efficiency / moisture cap still apply to the upper bound; a negative baseline
  gets the band on its magnitude. These +/-20% bands are the project's decision
  (Kay and Hafi, 2026-11-05), not sourced ranges.
* ETJ CATALYST PRICES: Uniform(0.5 x base, 1.5 x base) (CATALYST_FRAC = 0.50;
  Wadgama & Shi (2026), "Probabilistic techno-economic analysis of
  alcohol-to-jet sustainable aviation fuel", IOP Publishing, published 3 July
  2026, doi:10.1088/2977-3504/ae7801, Supplementary Table S9, where the +/-50%
  is stated as "Variation assumed": an assumption, not a literature range).
  The catalyst BASELINES trace to Restrepo-Florez & Maravelias (2021), Energy
  Environ. Sci. 14, 493-506, SI (Wadgama & Shi SI Tables S2-S4).
* CORN STOVER PRICE: Uniform over the 2023 Billion-Ton Report price levels at
  which crop residues are supplied, $50-$130 per dry ton (2022$ scenario
  prices): DOE (2024), 2023 Billion-Ton Report, Ch. 5, Table 5.4 (p. 110)
  (crop residues 0 at $30 and $40, 121-169 million dry t at $50, 186-219 at
  $130, the highest price simulated; p. 115 "biomass prices ranging from $30 to
  $130 per ton"). Converted to the model's wet basis exactly as the 2024
  drivers convert the $70 baseline: / 907.15 kg per short ton x 0.80 dry-mass
  fraction (used as is, no PPI update; Kay 2026-10-07). Applied in all four
  builds, also the 2019 build, whose baseline is Kubis's $81.37/dry t (2019$).
  Uniform(50, 130) has mean $90/dry t: +29% over the 2024 $70 baseline, +11%
  over the 2019 Kubis baseline.
* Kept as before: the sourced electricity, natural-gas, pellet, RN, RD and H2
  price ranges; the held-fixed list (exponents, CEPCI, ...).

CHANGED AGAIN 2026-11-05 evening (Kay Glass, after a second meeting with Hafi):
* ETJ reaction conditions take Hafi's ranges (his ATJ UA code,
  atj_parameters_ranges.txt; Wadgama & Shi 2026 SI Table S9), replacing the
  four separate R202 product conversions: dehydration pressure Triangle(980665,
  1063000, 1569064) Pa, temperature Triangle(743.15, 754.15, 758.15) K, WHSV
  Triangle(0.25, 0.3, 0.35) 1/h, catalyst lifetime Triangle(1, 2, 3) yr;
  oligomerization pressure, temperature and WHSV Triangle(0.8 b, b, 1.2 b),
  total conversion Triangle(0.80, 0.993, 0.993) at the fixed product split
  (mean 0.929, -6.5% vs baseline), catalyst lifetime Uniform(0.5, 2) yr;
  hydrogenation catalyst lifetime Triangle(2.5, 3, 3.5) yr. How each reaches the
  model: add_etj_reaction_parameters docstring. Only the dehydration pressure range has
  a cited source (a patent, via SI Table S9); the others are Hafi's assumptions.
  Mean shifts: dehydration pressure +13.3% (mean 1.204e6 Pa), oligomerization catalyst
  lifetime +25% (mean 1.25 yr; mean of 1/lifetime is 0.924, so the mean replacement
  flow is 7.6% lower), R202 total conversion -6.5%, dehydration temperature -0.3%. R201 conversion keeps the
  non-capital Uniform +/-20% (capped 0.999); Hafi's code does not vary it.
* ETJ catalyst prices stay Uniform +/-50% (Kay 2026-11-05), and now also move the
  catalyst replacement stream prices, which the SAF drivers price from
  2026-11-05 (etj_catalyst_replacement_price_2026_11_05.py; they were 0 before).
Mean shifts after 2026-11-05 (disclosed): the +/-20% Uniform bands have mean =
baseline except where the upper bound is capped, i.e. every conversion with
1.2 x base > 0.999 (base > 0.8325) and the efficiencies:
  ethanol yields 0.882 (x5 sugars): Uniform(0.7056, 0.999), mean 0.966 x base;
  solubilization 0.88 (x5 polysaccharides): Uniform(0.704, 0.999), mean 0.968;
  Sucrose->HMF and Acetate->AceticAcid 1.0: Uniform(0.8, 1.0), mean 0.900;
  R201 dehydration 0.995: Uniform(0.796, 0.999), mean 0.902;
  generator efficiency 0.985: Uniform(0.788, 1.0), mean 0.908; compressor
  mechanical efficiency 0.99: Uniform(0.792, 1.0), mean 0.905.
  The group renormalization (_normalize_conversions) lowers the effective
  conversions further when a group's sampled total exceeds 0.999 (checker Monte
  Carlo, 2026-11-05: Glucose->Ethanol effective mean about 0.960 x base,
  renormalized in about 20% of draws; Xylose->Ethanol about 0.946, 37%).
  Corn stover Uniform(50, 130 USD/dry t) has mean 90: +29% over the 2024 baseline
  (70), +11% over the 2019 Kubis baseline (81.37). Capital Triangles: +5%.

The rule (Kay's decision, 2026-10-20/21; see the 2026-11-05 changes above)
------------------------------------------------------------------------
* Every parameter WITHOUT a sourced range gets Triangle(0.85 x base, base,
  1.30 x base). This replaces the generic +/-10% (BioSTEAM
  load_default_parameters' default and parameters.py UNCERTAINTY_LB/UB_MULT).
  Cited (Kay, 2026-10-22) to both: Loh, Lyons & White, "Process Equipment Cost
  Estimation: Final Report", DOE/NETL, 2002, p. 3 ("+30%/-15%" for budget
  estimates; the band the 2019 UA script already cites for equipment costs),
  and the DOE cost-estimate classification (DOE G 413.3-21, Cost Estimating
  Guide, 2011, Tables 4-2/4-3, AACE classes; Class 3 framing). For NON-cost parameters
  (conversions, specific energy, moisture, efficiencies, prices, labor/FOC
  factors, income tax, ...) the band is Kay's decision, not a sourced range.
* A negative baseline gets the band on its magnitude (more negative = +30%).
* Fractions are capped: reaction conversions at 0.999 (or the baseline, if the
  baseline is higher), efficiencies and pellet moisture at 1.0.
* Sourced ranges are kept: electricity price, pellet price, natural-gas price
  and, in the SAF configurations, the RN / RD / H2 price ranges from
  parameters.py (Uniform).
* HELD FIXED: every equipment scaling exponent; the Kubis AD conversions and
  CH4 fraction; the ethanol-to-SAF split; the pellet train size; CEPCI (set by
  the configuration's cost year, Kay 2026-10-24).
* ADDED (not reachable by load_default_parameters): disc-mill purchase cost and
  specific energy; Kubis per-train pellet purchase costs, install factor, dryer
  power per train and pellet moisture; gas-fired boiler 'Boiler' and 'Heat
  recovery HX' purchase costs; gas-turbine package purchase cost; generator and
  compressor mechanical efficiencies; distillation column purchase costs;
  labor cost, labor burden, property insurance, maintenance; and every
  stream-utility price the plant actually uses (process water, RO water, ash
  disposal, ...; natural gas is the sourced parameter above).

Removed as having no effect (checked against the source and the live build)
--------------------------------------------------------------------------
* cost-item parameters of the Kubis per-train pellet units (their _cost clears
  those lines, pellet_train.py:513-523) and the dryer's kW (overwritten, :522);
* every cost-item parameter of a gas-fired boiler (GasFiredBoilerTurbogenerator
  writes its lines from class constants, pellet_scenario_poplar.py:179-224;
  the Corrected subclass only reads cost_items[k].CE);
* auto price parameters of streams with zero flow, heat-utility agent prices
  with no duty in the plant, and cost-item BASE-COST parameters whose purchase
  line is zero in the baseline build, and electricity-rate parameters of cost
  items that draw no power (zero design basis or false condition). A zero cost
  line alone does not remove the electricity rate: a @cost item books its power
  even when its cost line is zero (biosteam/units/decorators/_cost.py:126-161).

One water price: every purchase of plain water priced at the process-water
price in the build (the 'Process water' utility, water feeds such as
water_for_solids_loading and makeup_water at that same price, and the
'Reverse osmosis water' utility when it has that same price, as on the 2019
Kubis basis) is driven by ONE parameter, so the same commodity is not drawn
several times independently.

Mean shifts (2026-10-20/21 rule; SUPERSEDED for non-capital parameters on
2026-11-05, see the top of this docstring): Triangle(0.85, 1, 1.30) has mean
1.05 x baseline -- since 2026-11-05 this applies to the CAPITAL parameters only.
The ETJ H2 tank multiplier Triangle(0.4667, 1, 1.5667) has mean 1.011.
Sourced triangles (unchanged): electricity 2019 +23.5% (mean 0.0841 vs 0.0681);
electricity 2024 see ELECTRICITY_BOUNDS_2024; natural gas +4.3%; pellet -0.4%.
(The former "capped efficiencies about 0.955 x baseline" is now 0.905-0.908.)

The pellet and natural-gas spreads come from 2024 monthly data. In the 2019
configuration they are applied to the 2019 baselines (pellet 0.166 USD/kg,
NG 0.1272 USD/kg): the 2024 relative spread stands in for 2019's (as disclosed
in the 2019 UA script).

How the added cost parameters work
----------------------------------
Several capital lines are computed from constants inside a unit's own
``_cost``. They are varied with a purchase-cost MULTIPLIER (baseline 1.0,
Triangle(0.85, 1, 1.30)): the unit's ``_cost`` is wrapped on the instance (the
mechanism BioSTEAM's own System debug/profile modes use, biosteam/_system.py:
3453) and the named ``baseline_purchase_costs`` lines are scaled right after
the original ``_cost`` assigns them. Each such line is linear in its reference
cost, so the multiplier equals varying the reference cost. Only lines created
by that ``_cost`` call are scaled (Unit._setup clears the dict before every
run, _unit.py:805-819), so a line is never scaled twice (the ETJ multipliers
below add one safeguard: each value their _cost assigns is scaled once, also when
_cost assigns a line again later in the same simulate). Auxiliary-unit lines
(column condensers, reboilers, pumps) are added later by ``_load_costs`` and are
NOT scaled. Installation (bare-module) factors are not varied, except the Kubis
pellet install factor.

ETJ equipment (added 2026-10-28, Kay Glass; SAF configurations only,
add_etj_equipment_cost_multipliers): every unit of Hafi's ETJ system
('atj_sys', ATJ etj_no_facilities.py:228-233) that is in the TEA system, has
purchase-cost lines from its own _cost (auxiliary 'x - y' lines do not count),
has no @cost items and has no multiplier yet (the ETJ columns already have one)
gets the same purchase-cost multiplier, Triangle(0.85, 1, 1.30) -- no
ETJ-specific equipment-cost range was found (Hafi Parameters.xlsx has none).
Mixers, splitters and the catalyst mixer have no purchase line and get none.
The reactors' 'Catalyst loading cost' line is not scaled (the catalyst price is
its own parameter). Safeguard for these units: a line whose value _cost
re-assigns in a later call within the same simulate is scaled again, so the
multiplier holds even if _cost runs more than once per simulate (Hafi's H302/H303
specifications, etj_no_facilities.py:197-212, call _cost inside run; whether
that happens in the live build is unverified). This assumes _cost RE-ASSIGNS its
lines; a _cost that adds to an existing line would be scaled twice (no current
ETJ unit does: checked 2026-10-28). Exception with a sourced range: the H2 storage
tank T102 (costed with Amos 1998 compressed-gas storage since 2026-10-30,
etj_h2_tank_amos_cost_2026_10_30: one item, 600 USD/lb x 500 lb x
(storage/500 lb)^0.75) gets Triangle(280/600, 1, 940/600) on its 'Total Cost': the
multiplier moves Amos's 600 USD/lb base cost (Table 10, p. 28) across the
compressed-gas storage capital range he reports from the literature, 280-940 USD/lb
(Sec. 3.4, p. 19; 1995 USD); mean 1.011 x baseline. ENGINEERING JUDGEMENT (EJ-6;
not Amos's): Amos
uses a fixed 600 USD/lb; applying his literature range (Carpetis 1994, tank size
not stated) to the 500 lb base tank is this project's choice. Disclosed effect:
after the 0.75 scale-up the modelled tank is 293 USD/lb (1995) at 0.5 d and 151
USD/lb at 7 d, so the UA samples 137-459 and 71-237 USD/lb respectively: at 0.5 d
every sample is below 280 (41 %) or in the lower 27 % of Amos's 280-940; at 7 d all
are below 280. The storage period is not varied.

Not varied (no parameter exists for them): capital of non-@cost units other
than distillation columns and the ETJ units above (heat exchangers, pumps,
compressors, flashes and storage tanks outside the ETJ section).

Random seeds: none are set anywhere in this module.
"""
from __future__ import annotations

import sys

import biosteam as bst
from chaospy import distributions as shape
from collections import defaultdict
from biosteam.evaluation.evaluation_tools.parameter import Setter, CostItemSetter

__all__ = ('LB_FRAC', 'UB_FRAC', 'NONCAPITAL_FRAC', 'CATALYST_FRAC', 'rule_triangle',
           'rule_uniform', 'apply_ua_rules',
           'add_r337_reaction_parameters', 'add_process_parameters', 'add_operating_hours',
           'add_boiler_efficiency', 'add_agitator_power', 'add_etj_reaction_parameters',
           'add_etj_equipment_cost_multipliers', 'dump_parameters')

LB_FRAC = 0.15          # capital parameters (Triangle), Loh et al. 2002 p. 3
UB_FRAC = 0.30
CONVERSION_CAP = 0.999
EFFICIENCY_CAP = 1.0

# 2026-11-17 process parameters (Kay Glass; UA_parameter_tables_2026-11-17,
# Tables 2-3). Literature ranges, so they replace the +/-20% project rule.
# Monomer solubilization (glucan, xylan, arabinan, galactan, mannan -> monomer):
# lower 0.66 = Balch et al. 2020, Biomass Bioenergy 134:105468 (corn stover total
# carbohydrate solubilization without cotreatment, 66.0%; 88.3% with); upper
# capped at the 0.88 baseline (Lynd et al. 2017 Table S.2).
SOLUBILIZATION_RANGE = (0.66, 0.88)
# CSL loading, kg CSL / kg broth: lower Humbird et al. 2011 Table 13 (0.25 wt%),
# upper = baseline Kubis & Lynd 2023 SI Table 2, Revised (0.64 wt%).
CSL_LOADING_RANGE = (0.0025, 0.0064)
# UREA_LOADING_RANGE REMOVED 2026-12-18 (it was (0.150, 0.387) g/L broth: lower
# Humbird 2011 Table 13, 0.33 g/L DAP as equal-nitrogen urea; upper the Kubis & Lynd
# 2023 SI Table 2 Revised baseline. Neither bound applies any more.)
# Reason (Kay Glass, 2026-12-18): urea is no longer dosed from a
# fixed g/L loading. The balanced growth reactions set the demand, and
# CBP_Modified_Biorefinery doses R337.growth_urea_demand() x UREA_EXCESS_FACTOR, so the
# urea quantity is not an independent uncertain input -- it tracks the five growth
# conversions, which add_r337_reaction_parameters already samples. Sampling a loading as
# well would double-count that uncertainty AND, because the dose now essentially equals
# the demand, every downward sample would throttle growth through the nutrient guard and
# make the metric non-monotonic. Urea PRICE uncertainty is unaffected and still sampled.
# Solids loading at the CBP inlet, dry-mass fraction of the slurry (M_slurry):
# lower Neelamegam et al. 2026, Bioresour. Technol. 439:133309 (120 g/L, taken as
# 12 wt%), upper = baseline Lynd et al. 2017 Table S.2 (20 wt%).
SOLIDS_LOADING_RANGE = (0.12, 0.20)
PROCESS_CATEGORY = 'ADDED (Kay 2026-11-17); literature range, Uniform(lower, upper)'
# Operating hours, hr/yr: baseline/upper 8,410 (Kubis & Lynd 2023 SI App. A.6;
# Lynd et al. 2017 Table S.1); lower 80% on-stream, 0.80 x 8,760 = 7,008: an
# estimate from H. Wadgama and Robin (ORNL), personal communication -- not a
# literature source (Kay's provenance rule; she accepted it 2026-11-17).
OPERATING_HOURS_RANGE = (0.80 * 8760., 8410.)

# 2026-11-05 ranges (Kay Glass with Hafi Wadgama; see the module docstring) ----
NONCAPITAL_FRAC = 0.20  # Uniform(0.8 x base, 1.2 x base), non-capital parameters
CATALYST_FRAC = 0.50    # Uniform(0.5 x base, 1.5 x base), ETJ catalyst prices
# Corn stover price levels with crop-residue supply, USD per dry ton: 2023
# Billion-Ton Report, Ch. 5, Table 5.4, p. 110 (0 supply at $30/$40, supply from $50;
# $130 the highest price simulated, also p. 115). 2022$: Table 5.1 caption, p. 106,
# and p. 101 (Table 5.4 states no year). "Ton" is not defined in Ch. 5; short ton is
# implied (p. 102: 21 billion lb = 10.5 million tons) and matches the model's
# 907.15 kg/ton basis. Used as is (scenario prices, no PPI update; Kay 2026-10-07).
BT23_STOVER_USD_PER_DRY_TON = (50., 130.)
# Wet-basis conversion, the same constants the 2024 drivers use for the $70
# baseline (ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost.py:295-299;
# parameters.py CORNSTOVER_BTR_TONS_PER_KG).
STOVER_KG_PER_SHORT_TON = 907.15
STOVER_DRY_MASS_FRACTION = 0.80
CAPITAL_CATEGORY = 'CAPITAL -> -15%/+30% Triangle (Loh et al. 2002)'
NONCAPITAL_CATEGORY = 'NON-CAPITAL -> +/-20% Uniform (Kay & Hafi 2026-11-05)'

# Sourced price ranges -------------------------------------------------------
# Electricity, 2019 basis (copied from ethanol_only_uncertainty_cornstover_kubis_
# wwt_fork.py:187-188): EIA Electric Power Monthly, Dec 2019 edition, Table 5.6.B,
# industrial, YTD Jan-Oct 2019 (preliminary): West South Central 5.51, New England
# 12.92 c/kWh. Mode = live baseline 0.0681 (Kubis 2019 annual US average).
ELECTRICITY_BOUNDS_2019 = (0.0551, 0.1292)
# Electricity, 2024 basis: EIA Electric Power Annual, Table 2.10 "Average Price of
# Electricity to Ultimate Customers by End-Use Sector, by State, 2024 and 2023",
# industrial, 2024 (final): West South Central 6.05, New England 16.28 c/kWh;
# U.S. Total 8.13 = the model's 0.0813 baseline (parameters.py ELECTRICITY_PRICE).
# Same method as the 2019 bounds and Hafi's (low WSC, high New England).
# Triangle(0.0605, 0.0813, 0.1628) has mean 0.1015 (+24.9%).
# PENDING KAY'S CONFIRMATION: replaces the March-2025 single-month bounds
# (0.0641, 0.1798) of kubis_saf_price_params.py:46.
ELECTRICITY_BOUNDS_2024 = (0.0605, 0.1628)
# Pellet price: EIA Monthly Densified Biomass Fuel Report, export sales, 12 months
# of 2024, min/mean and max/mean (2019 UA script :227-228).
PELLET_PRICE_MULT = (0.9417152799099376, 1.0450312148193635)
# Natural gas: Henry Hub monthly spot 2024 (MHHNGSP), min/mean and max/mean
# (2019 UA script :248-249).
NG_PRICE_MULT = (0.6793313069908814, 1.4498480243161094)

_ALL_NEW_LINES = object()   # sentinel: scale every line the wrapped _cost creates

# ETJ H2 storage tank (T102) capital range: Amos, W. A. (1998), Costs of Storing and
# Transporting Hydrogen, NREL/TP-570-25106, Sec. 3.4 (p. 19), compressed-gas storage
# capital "$625-$2,080/kg ($280-$940/lb)" (1995 USD: footnote under Table 4, p. 20).
# The multiplier bounds are this range over Amos's own base cost
# (etj_h2_tank_amos_cost_2026_10_30.AMOS_TANK_COST_USD_PER_LB = 600, Table 10 p. 28):
# Triangle(280/600, 1, 940/600) = Triangle(0.4667, 1, 1.5667), mean 1.011.
AMOS_H2_STORAGE_USD_PER_LB = (280., 940.)
# Purchase lines an ETJ multiplier must not scale: the reactors' initial catalyst
# charge, catalyst_price x catalyst weight (ATJ atj_bst_units.py AdiabaticReactor /
# IsothermalReactor _cost); the catalyst price is already a parameter.
ETJ_LINES_NOT_SCALED = ('Catalyst loading cost',)
_RESCALE_REASSIGNED = object()   # factors flag: also scale lines _cost re-assigns


# ----------------------------------------------------------------------------
# The rule
# ----------------------------------------------------------------------------
def rule_triangle(base, cap=None):
    """Triangle(0.85 x base, base, 1.30 x base); bounds on the magnitude for a
    negative base; upper bound capped at ``cap`` (never below the base)."""
    base = float(base)
    if base == 0.:
        raise ValueError('rule_triangle needs a non-zero baseline')
    lo, hi = (1. - LB_FRAC) * base, (1. + UB_FRAC) * base
    if base < 0.:
        lo, hi = hi, lo
    if cap is not None and hi > cap:
        hi = max(cap, base)
    return shape.Triangle(lo, base, hi)


def rule_uniform(base, cap=None, frac=NONCAPITAL_FRAC):
    """Uniform((1 - frac) x base, (1 + frac) x base) (2026-11-05 non-capital
    rule); bounds on the magnitude for a negative base; upper bound capped at
    ``cap`` (never below the base, so a base at the cap gives an upper bound
    equal to the base)."""
    base = float(base)
    if base == 0.:
        raise ValueError('rule_uniform needs a non-zero baseline')
    lo, hi = (1. - frac) * base, (1. + frac) * base
    if base < 0.:
        lo, hi = hi, lo
    if cap is not None and hi > cap:
        hi = max(cap, base)
    if not lo < hi:
        raise ValueError(f'rule_uniform: empty range ({lo}, {hi}) for base {base}')
    return shape.Uniform(lo, hi)


def _rule_shape(mid):
    # Used only while load_default_parameters builds its parameters; apply_ua_rules
    # then gives every non-capital one rule_uniform (2026-11-05).
    return rule_triangle(mid)


def _set_distribution(p, distribution):
    """Replace a parameter's distribution and keep its bounds consistent (Parameter
    stores bounds from the distribution at creation, _parameter.py:62-63)."""
    p.distribution = distribution
    p.bounds = (float(distribution.lower[0]), float(distribution.upper[0]))


# ----------------------------------------------------------------------------
# Bookkeeping
# ----------------------------------------------------------------------------
class _Registry:
    def __init__(self):
        self.category = {}          # id(Parameter) -> category text

    def tag(self, p, category):
        self.category[id(p)] = category
        return p


def _target(p):
    """What a parameter writes to, for duplicate detection (None if unknown)."""
    s = p.setter
    if isinstance(s, Setter):
        return ('attr', id(s.obj), s.attr)
    if isinstance(s, CostItemSetter):
        return ('cost_item', id(s.item), s.key)
    return getattr(s, '_ua_target', None)


def _purge(model, predicate, label):
    before = len(model._parameters)
    model._parameters = [p for p in model._parameters if not predicate(p)]
    n = before - len(model._parameters)
    print(f"  [UA purge] {label}: {n} removed")
    return n


def _mro_names(obj):
    return {c.__name__ for c in type(obj).__mro__}


def _add(model, reg, category, setter, *, name, element, units, baseline,
         distribution, target, kind='coupled'):
    setter._ua_target = target
    p = model.parameter(setter, element=element, kind=kind, name=name,
                        units=units, distribution=distribution, baseline=baseline)
    return reg.tag(p, category)


# ----------------------------------------------------------------------------
# Purchase-cost multipliers (instance-level _cost wrapper)
# ----------------------------------------------------------------------------
def _cost_factors(unit):
    """Wrap ``unit._cost`` once and return its {line: factor} dict."""
    factors = getattr(unit, '_ua_cost_factors', None)
    if factors is not None:
        return factors
    factors = {}
    original = unit._cost

    def _cost_with_ua_factors(*args, **kwargs):
        bpc = unit.baseline_purchase_costs
        before = dict(bpc)
        out = original(*args, **kwargs)
        default = factors.get(_ALL_NEW_LINES, 1.)
        rescale = factors.get(_RESCALE_REASSIGNED, False)
        for line in list(bpc):
            # rescale: a value changed by this call was re-assigned by _cost (assumes _cost
            # re-assigns, never adds to, a line; true for every ETJ unit, 2026-10-28)
            if line in before and not (rescale and bpc[line] != before[line]):
                continue            # not (re)written by this call: never scale twice
            f = factors.get(line, default)
            if f != 1.:
                bpc[line] *= f
        return out

    unit._cost = _cost_with_ua_factors
    unit._ua_cost_factors = factors
    return factors


def _add_cost_multiplier(model, reg, unit, line, label,
                         category=CAPITAL_CATEGORY + '; ADDED (Kay 2026-10-21): purchase-cost multiplier',
                         distribution=None, exclude_lines=(), rescale_reassigned=False):
    """Purchase-cost multiplier on one line of ``unit`` (or every line its own
    _cost creates, when line is _ALL_NEW_LINES). ``exclude_lines`` (with
    _ALL_NEW_LINES only) are pinned at a factor of 1 and never scaled.
    ``rescale_reassigned``: also scale a line that _cost re-assigns when it is
    called more than once per simulate (needed for units whose specification
    calls _cost inside run)."""
    bpc = unit.baseline_purchase_costs
    if exclude_lines and line is not _ALL_NEW_LINES:
        raise ValueError('exclude_lines applies only to _ALL_NEW_LINES')
    if line is _ALL_NEW_LINES:
        if not bpc:
            raise RuntimeError(f'{unit.ID}: no purchase-cost lines to scale')
    elif not bpc.get(line):
        raise KeyError(f"{unit.ID}: purchase-cost line {line!r} missing or zero "
                       f"(lines: {list(bpc)})")
    factors = _cost_factors(unit)
    factors[line] = 1.
    for excluded in exclude_lines:
        factors[excluded] = 1.      # explicit entry: the default factor never reaches it
    if rescale_reassigned:
        factors[_RESCALE_REASSIGNED] = True

    def set_factor(f, _factors=factors, _line=line):
        _factors[_line] = f

    key = 'all new lines' if line is _ALL_NEW_LINES else line
    return _add(model, reg, category,
                set_factor, name=f'{label} purchase cost multiplier', element=unit,
                units='x baseline', baseline=1.,
                distribution=rule_triangle(1.) if distribution is None else distribution,
                target=('cost_factor', id(unit), key))


def _add_attribute(model, reg, obj, attr, *, name, element, units, category,
                   cap=None, on_set=None, capital=False, distribution=None):
    """``capital``: Triangle -15%/+30% (capital rule); otherwise Uniform +/-20%
    (2026-11-05 non-capital rule). ``distribution`` overrides both."""
    base = getattr(obj, attr)
    if distribution is None:
        distribution = rule_triangle(base, cap) if capital else rule_uniform(base, cap)

    def set_value(v, _obj=obj, _attr=attr, _on_set=on_set):
        setattr(_obj, _attr, v)
        if _on_set is not None:
            _on_set()

    return _add(model, reg, category, set_value, name=name, element=element,
                units=units, baseline=base, distribution=distribution,
                target=('attr', id(obj), attr))


def _module_defining(unit, attr, method='_cost'):
    """Module that owns the class (in unit's MRO) defining ``method`` and a
    module-level ``attr``; checks that ``method`` really reads that module's
    globals (it would not if the module were loaded twice under two names)."""
    for cls in type(unit).__mro__:
        mod = sys.modules.get(cls.__module__)
        if mod is not None and method in cls.__dict__ and hasattr(mod, attr):
            fn = cls.__dict__[method]
            if getattr(fn, '__globals__', None) is not vars(mod):
                raise RuntimeError(f'{cls.__name__}.{method} does not read the globals of '
                                   f'{mod.__name__}; a runtime change to {attr} would not reach it')
            return mod
    raise RuntimeError(f'{unit.ID}: no class in the MRO defines {method} in a '
                       f'module with {attr}')


def _item_draws_power(unit, item):
    if not item.kW:
        return False
    if item.condition is not None and not item.condition():
        return False
    S = unit.design_results.get(item.basis, 0.)
    if item.magnitude:
        S = abs(S)
    if item.lb is not None and S < item.lb:
        S = item.lb
    return bool(S)


def _used_agent_ids(units):
    used = set()
    for u in units:
        for hu in u.heat_utilities:
            if hu.agent is not None and (hu.duty or hu.flow):
                used.add(hu.agent.ID)
    return used


def _utility_flows(units):
    """{utility name: total kg/hr} over units, for utilities priced through
    bst.stream_utility_prices (inlet/outlet streams with zero stream price, the
    same condition Unit uses when costing them, _unit.py:974-975)."""
    flows = defaultdict(float)
    for u in units:
        ins, outs = u._ins._streams, u._outs._streams
        for name, i in u._inlet_utility_indices.items():
            if ins[i].price == 0.:
                flows[name] += ins[i].F_mass
        for name, i in u._outlet_utility_indices.items():
            if outs[i].price == 0.:
                flows[name] += outs[i].F_mass
    return flows


# ----------------------------------------------------------------------------
# Main entry point
# ----------------------------------------------------------------------------
def apply_ua_rules(model, *, FE, tea, feedstock, priced_product,
                   electricity_bounds, pellet_units=None, pellet_stream=None,
                   restated_streams=(), saf_price_ranges=None):
    """
    Register every UA parameter on ``model`` under the 2026-10-20/21 rules as
    changed on 2026-11-05 (module docstring).

    priced_product : the stream whose price is the solved metric (purged).
    restated_streams : other streams whose auto price parameter must go
        (e.g. a zero-flow ethanol_product in the SAF configurations).
    saf_price_ranges : {stream: (lb, ub)} Uniform ranges for RN / RD / H2
        (sourced, parameters.py), SAF configurations only.
    Returns the registry used by dump_parameters().
    """
    reg = _Registry()
    units = tea.system.units
    BT = getattr(FE, 'BT', None)
    if BT is None:
        raise RuntimeError('FE.BT not found; every configuration here has a boiler')

    # 1. BioSTEAM defaults, built with the capital Triangle, then (2026-11-05) every
    # non-capital one re-shaped to Uniform +/-20%. load_default_parameters creates
    # (evaluation_tools/parameter.py:42-77): @cost-item 'cost' (capital), 'n'
    # (exponents, purged below) and 'kW' (electricity rates) parameters, stream
    # prices, the electricity price (purged below; sourced), heat-utility agent
    # prices, the feedstock flow rate, income tax and startup months.
    model.load_default_parameters(feedstock, shape=_rule_shape,
                                  bounded_shape=_rule_shape, operating_days=False)
    for p in model._parameters:
        if isinstance(p.setter, CostItemSetter) and p.setter.key == 'cost':
            reg.tag(p, CAPITAL_CATEGORY)
        elif isinstance(p.setter, CostItemSetter) and p.setter.key == 'n':
            reg.tag(p, 'exponent (purged below)')
        else:
            _set_distribution(p, rule_uniform(p.baseline))
            reg.tag(p, NONCAPITAL_CATEGORY)

    # Corn stover price: 2023 Billion-Ton Report price levels (2026-11-05).
    stover = [p for p in model._parameters if isinstance(p.setter, Setter)
              and p.setter.attr == 'price' and p.setter.obj is feedstock]
    if len(stover) != 1:
        raise RuntimeError(f'expected one feedstock price parameter, found {len(stover)}')
    s_lb, s_ub = (x / STOVER_KG_PER_SHORT_TON * STOVER_DRY_MASS_FRACTION
                  for x in BT23_STOVER_USD_PER_DRY_TON)
    if not s_lb < stover[0].baseline < s_ub:
        raise ValueError(f'corn stover baseline {stover[0].baseline} USD/kg wet outside the '
                         f'BT23 range ({s_lb}, {s_ub})')
    _set_distribution(stover[0], shape.Uniform(s_lb, s_ub))
    reg.tag(stover[0], 'SOURCED (2023 Billion-Ton Report Ch. 5 Table 5.4: $50-$130/dry t, '
                       'x 0.80 / 907.15; Uniform, 2026-11-05)')

    # 2. Purges.
    if not _purge(model, lambda p: isinstance(p.setter, CostItemSetter) and p.setter.key == 'n',
                  'equipment scaling exponents (held fixed, Kay 2026-10-21)'):
        raise RuntimeError('no exponent parameters found to remove; load_default_parameters changed?')

    dead = set()
    per_train = {}
    dryer = None
    if pellet_units:
        dryer = pellet_units['dryer']
        if '_KubisPerTrainCostMixin' not in _mro_names(dryer):
            raise RuntimeError(f'{dryer.ID} is not on the Kubis per-train basis; '
                               'apply_kubis_pellet_alignment was not applied')
        pellet_mod = _module_defining(dryer, 'KUBIS_PELLET_PER_TRAIN_COST')
        for key in pellet_mod.KUBIS_PELLET_PER_TRAIN_COST:
            u = pellet_units[key]
            if '_KubisPerTrainCostMixin' not in _mro_names(u):
                raise RuntimeError(f'{u.ID} ({key}) is not on the Kubis per-train basis')
            per_train[key] = u
    for u in per_train.values():
        for item in getattr(u, 'cost_items', {}).values():
            dead.add(('cost_item', id(item), 'cost'))
            if u is dryer:
                dead.add(('cost_item', id(item), 'kW'))
    gas_fired = 'GasFiredBoilerTurbogenerator' in _mro_names(BT)
    if gas_fired:
        for item in BT.cost_items.values():
            for key in ('cost', 'kW'):
                dead.add(('cost_item', id(item), key))
    # Base costs of cost items whose purchase line is zero in every unit that
    # carries them. Only 'cost': the item's kW still books power (see docstring).
    live_items = set()
    for u in units:
        for line, item in getattr(u, 'cost_items', {}).items():
            if u.baseline_purchase_costs.get(line):
                live_items.add(id(item))
    for u in units:
        for line, item in getattr(u, 'cost_items', {}).items():
            if id(item) not in live_items:
                dead.add(('cost_item', id(item), 'cost'))
    # Electricity rates of cost items that draw no power: the @cost decorator
    # books kW x S / item.S, with S the item's design basis (clamped up to lb),
    # and skips items whose condition is false (decorators/_cost.py:126-161).
    powered = set()
    for u in units:
        for line, item in getattr(u, 'cost_items', {}).items():
            if _item_draws_power(u, item):
                powered.add(id(item))
    for u in units:
        for line, item in getattr(u, 'cost_items', {}).items():
            if id(item) not in powered:
                dead.add(('cost_item', id(item), 'kW'))
    _purge(model, lambda p: _target(p) in dead,
           'cost-item parameters the current costing never uses, or base costs with a zero line')

    restated = [priced_product, *restated_streams]
    if pellet_stream is not None:
        restated.append(pellet_stream)
    if saf_price_ranges:
        restated.extend(saf_price_ranges)
    restated_ids = {id(s) for s in restated}
    if not _purge(model, lambda p: isinstance(p.setter, Setter) and p.setter.attr == 'price'
                  and id(p.setter.obj) in restated_ids,
                  'auto price parameters of solved / re-registered streams'):
        raise RuntimeError('the solved product had no auto price parameter to remove')
    _purge(model, lambda p: isinstance(p.setter, Setter) and p.setter.attr == 'price'
           and isinstance(p.setter.obj, bst.Stream) and p.setter.obj.F_mass <= 0.,
           'price parameters of streams with zero flow')
    used_agents = _used_agent_ids(units)
    _purge(model, lambda p: isinstance(p.setter, Setter)
           and isinstance(p.setter.obj, bst.UtilityAgent)
           and p.setter.obj.ID not in used_agents,
           'heat-utility agent prices with no duty in the plant')
    if _purge(model, lambda p: isinstance(p.element, str) and p.element == 'Electricity',
              "auto 'Electricity' price parameter") != 1:
        raise RuntimeError("expected exactly one auto 'Electricity' parameter")
    _purge(model, lambda p: isinstance(p.element, str) and p.element == 'natural_gas',
           "auto 'natural_gas' agent price parameter")

    # 3. Sourced ranges.
    base_e = bst.settings.electricity_price
    lb, ub = electricity_bounds
    if not lb < base_e < ub:
        raise ValueError(f'electricity baseline {base_e} outside sourced bounds {electricity_bounds}')

    def set_electricity_price(price):
        bst.settings.electricity_price = price
    _add(model, reg, 'SOURCED (EIA)', set_electricity_price, name='Electricity price',
         element=None, units='USD/kWh', baseline=base_e,
         distribution=shape.Triangle(lb, base_e, ub), target=('electricity_price',))

    if pellet_stream is not None:
        base_p = pellet_stream.price

        def set_pellet_price(price, _s=pellet_stream):
            _s.price = price
        _add(model, reg, 'SOURCED (EIA 2024 monthly spread)', set_pellet_price,
             name='Pellet price', element=pellet_stream, units='USD/kg', baseline=base_p,
             distribution=shape.Triangle(base_p * PELLET_PRICE_MULT[0], base_p,
                                         base_p * PELLET_PRICE_MULT[1]),
             target=('attr', id(pellet_stream), 'price'))

    # BoilerTurbogenerator.natural_gas_price is a property over
    # bst.stream_utility_prices['Natural gas'] (_boiler_turbogenerator.py:238-245).
    base_ng = BT.natural_gas_price
    if not base_ng:
        raise RuntimeError('BT.natural_gas_price is zero; no natural-gas parameter registered')

    def set_ng_price(price, _bt=BT):
        _bt.natural_gas_price = price
    _add(model, reg, 'SOURCED (Henry Hub 2024 monthly spread)', set_ng_price,
         name='Natural gas price', element=BT, units='USD/kg', baseline=base_ng,
         distribution=shape.Triangle(base_ng * NG_PRICE_MULT[0], base_ng,
                                     base_ng * NG_PRICE_MULT[1]),
         target=('utility_price', 'Natural gas'))

    for stream, (slb, sub) in (saf_price_ranges or {}).items():
        if not slb <= stream.price <= sub:
            raise ValueError(f'{stream.ID} price {stream.price} outside its sourced range ({slb}, {sub})')

        def set_stream_price(price, _s=stream):
            _s.price = price
        _add(model, reg, 'SOURCED (parameters.py, Uniform)', set_stream_price,
             name='Price', element=stream, units='USD/kg', baseline=stream.price,
             distribution=shape.Uniform(slb, sub), target=('attr', id(stream), 'price'),
             kind='isolated')

    # 4. Stream-utility prices (not covered by load_default_parameters).
    # CEPCI is NOT a parameter (Kay Glass, 2026-10-24): it is fixed by the cost year
    # of each configuration (607.5 for 2019, 800 for 2024) and is not uncertain. It
    # was varied with the -15%/+30% rule in the 2026-10-22/23 N=5000 runs; those
    # results are superseded.

    flows = _utility_flows(units)
    tied = set()
    pw = bst.stream_utility_prices.get('Process water')
    if pw and flows.get('Process water', 0.) > 0.:
        def _is_water_feed(st):
            return (st.F_mass > 0. and st.price == pw
                    and st.imass['Water'] / st.F_mass >= 0.99)
        water_streams = [p.setter.obj for p in model._parameters
                         if isinstance(p.setter, Setter) and p.setter.attr == 'price'
                         and isinstance(p.setter.obj, bst.Stream) and _is_water_feed(p.setter.obj)]
        water_ids = {id(st) for st in water_streams}
        _purge(model, lambda p: isinstance(p.setter, Setter) and p.setter.attr == 'price'
               and id(p.setter.obj) in water_ids,
               'water-feed price parameters tied to the one water price')
        tied = {k for k in ('Process water', 'Reverse osmosis water')
                if bst.stream_utility_prices.get(k) == pw and flows.get(k, 0.) > 0.}

        def set_water_price(v, _streams=tuple(water_streams), _keys=tuple(sorted(tied))):
            for st in _streams:
                st.price = v
            for k in _keys:
                bst.stream_utility_prices[k] = v
        _add(model, reg, NONCAPITAL_CATEGORY + '; one draw for every water purchase at this price',
             set_water_price, name='Water price', element='Utilities', units='USD/kg', baseline=pw,
             distribution=rule_uniform(pw), target=('water_price',))
        print(f"  [UA] one water price for: {[st.ID for st in water_streams] + sorted(tied)}")
    utility_params = []
    for name, price in bst.stream_utility_prices.items():
        if name == 'Natural gas' or name in tied or not price or flows.get(name, 0.) <= 0.:
            continue

        def set_utility_price(v, _name=name):
            bst.stream_utility_prices[_name] = v
        _add(model, reg, NONCAPITAL_CATEGORY, set_utility_price,
             name=f'{name} price', element='Utilities', units='USD/kg', baseline=price,
             distribution=rule_uniform(price), target=('utility_price', name))
        utility_params.append(name)

    # 5. Added parameters (Kay 2026-10-21).
    R337 = FE.R337
    _add_cost_multiplier(model, reg, R337, 'Disc mill', 'Disc mill')
    disc_mod = _module_defining(R337, 'DISC_MILL_SPECIFIC_ENERGY_MJ_PER_KG')
    _add_attribute(model, reg, disc_mod, 'DISC_MILL_SPECIFIC_ENERGY_MJ_PER_KG',
                   name='Disc mill specific energy', element=R337, units='MJ/kg dry biomass',
                   category='ADDED (Kay 2026-10-21); ' + NONCAPITAL_CATEGORY)

    if per_train:
        for key, u in per_train.items():
            for item, _cost_per_train in type(u)._kubis_items:
                _add_cost_multiplier(model, reg, u, item, item)
        _add_attribute(model, reg, pellet_mod, 'KUBIS_PELLET_INSTALL_FACTOR',
                       name='Kubis pellet install factor', element=dryer, units='-',
                       capital=True, category='ADDED (Kay 2026-10-21); ' + CAPITAL_CATEGORY)
        _add_attribute(model, reg, pellet_mod, '_DRYER_KW', name='Dryer power per train',
                       element=dryer, units='kW',
                       category='ADDED (Kay 2026-10-21); ' + NONCAPITAL_CATEGORY)
        _add_attribute(model, reg, dryer, 'moisture_content', name='Pellet moisture',
                       element=dryer, units='mass fraction', cap=EFFICIENCY_CAP,
                       category='ADDED (Kay 2026-10-21); ' + NONCAPITAL_CATEGORY)

    if gas_fired:
        for line, label in (('Boiler', 'Gas boiler'), ('Heat recovery HX', 'Heat recovery HX')):
            if BT.baseline_purchase_costs.get(line):
                _add_cost_multiplier(model, reg, BT, line, label)
        if not BT.baseline_purchase_costs.get('Boiler'):
            raise RuntimeError("gas-fired boiler has no 'Boiler' purchase line")

    expanders = [u for u in units if 'KubisPackageExpander' in _mro_names(u)]
    if not expanders:
        raise RuntimeError('no KubisPackageExpander (biogas turbine package) in tea.system')
    for exp in expanders:
        _add_cost_multiplier(model, reg, exp, 'Gas turbine package', 'Gas turbine package')
        comps = tuple(exp.package_compressors)
        for c in comps:
            expected = exp.compressor_mechanical_efficiency / exp.efficiency
            if abs(float(c.driver_efficiency) - expected) > 1e-9 * expected:
                raise RuntimeError(
                    f'{c.ID}.driver_efficiency {c.driver_efficiency} != eta_mech/eta_gen '
                    f'{expected}; the efficiency coupling assumed here does not hold')

        def _recouple(_exp=exp, _comps=comps):
            for c in _comps:
                c.driver_efficiency = _exp.compressor_mechanical_efficiency / _exp.efficiency
        _add_attribute(model, reg, exp, 'efficiency', name='Generator efficiency',
                       element=exp, units='-', cap=EFFICIENCY_CAP, on_set=_recouple,
                       category='ADDED (Kay 2026-10-21); ' + NONCAPITAL_CATEGORY)
        _add_attribute(model, reg, exp, 'compressor_mechanical_efficiency',
                       name='Compressor mechanical efficiency', element=exp, units='-',
                       cap=EFFICIENCY_CAP, on_set=_recouple,
                       category='ADDED (Kay 2026-10-21); ' + NONCAPITAL_CATEGORY)

    column_types = (bst.units.distillation.Distillation, bst.MESHDistillation)
    columns = [u for u in units if isinstance(u, column_types)]
    if len(columns) < 2:
        raise RuntimeError(f'expected at least the beer stripper and rectification column; '
                           f'found {[c.ID for c in columns]}')
    for col in columns:
        _add_cost_multiplier(model, reg, col, _ALL_NEW_LINES, f'{col.ID} column')

    for attr, label in (('labor_cost', 'Labor cost'), ('labor_burden', 'Labor burden'),
                        ('property_insurance', 'Property insurance'),
                        ('maintenance', 'Maintenance')):
        _add_attribute(model, reg, tea, attr, name=label, element='TEA',
                       units='USD/yr' if attr == 'labor_cost' else 'fraction',
                       category='ADDED (Kay 2026-10-21); ' + NONCAPITAL_CATEGORY)

    print(f"  [UA] added: disc mill (2), pellet ({'yes' if per_train else 'none'}), "
          f"gas boiler lines ({'yes' if gas_fired else 'no'}), gas-turbine packages "
          f"({[e.ID for e in expanders]}), columns ({[c.ID for c in columns]}), "
          f"utility prices ({utility_params}), labor/FOC (4)")
    return reg


def _check(model):
    """No exponents left, no two parameters writing to the same target."""
    seen = defaultdict(list)
    for p in model._parameters:
        if isinstance(p.setter, CostItemSetter) and p.setter.key == 'n':
            raise RuntimeError(f'exponent parameter left in the model: {p.name}')
        t = _target(p)
        if t is not None:
            seen[t].append(p.name)
    dupes = {k: v for k, v in seen.items() if len(v) > 1}
    if dupes:
        raise RuntimeError(f'parameters writing to the same target: {list(dupes.values())}')


# ----------------------------------------------------------------------------
# Reaction conversions
# ----------------------------------------------------------------------------
def _normalize_conversions(parallel_rxn, caps):
    """Rescale each group of reactions sharing a reactant so its total does not
    exceed that group's cap (max(0.999, baseline total), so a group already at
    1.0 in the build is left at its baseline)."""
    by_reactant = defaultdict(list)
    for r in parallel_rxn:
        by_reactant[r.reactant].append(r)
    for reactant, rxns in by_reactant.items():
        total = sum(r.X for r in rxns)
        cap = caps[reactant]
        if total > cap:
            scale = cap / total
            for r in rxns:
                r.X *= scale


def _group_caps(parallel_rxn):
    totals = defaultdict(float)
    for r in parallel_rxn:
        totals[r.reactant] += r.X
    return {k: max(CONVERSION_CAP, v) for k, v in totals.items()}


def _add_renormalization(reactor, groups):
    """Specification that renormalizes the sampled conversions; the reactor's
    own _run then runs after it (run_after_specifications = True, which
    thermosteam needs to call _run at all when a unit has specifications,
    thermosteam/network.py:1446-1457). Any existing specification (e.g. R337's
    nutrient dosing, added with run=True) is kept; see the reordering below."""
    caps = [_group_caps(g) for g in groups]
    reactor.specifications = [s for s in reactor.specifications
                              if getattr(getattr(s, 'f', None), '__name__', '') != '_ua_renormalize']

    def _ua_renormalize(_groups=groups, _caps=caps):
        for g, c in zip(_groups, _caps):
            _normalize_conversions(g, c)
    reactor.add_specification(_ua_renormalize, run=True)
    # ORDERING FIX 2026-12-18 (Kay Glass). thermosteam/network.py:1448-1457 runs
    # specifications in list order. R337's nutrient-dosing specification now sizes the
    # urea feed from R337.growth_urea_demand(), which reads the growth reactions' X, so
    # it MUST run AFTER _ua_renormalize -- otherwise every UA sample doses against the
    # pre-renormalization extents and buys urea the renormalized reactions never
    # consume. Measured with every fermentation conversion at +20%, which caps the
    # groups and so makes renormalization bite: dose 8.8876 kmol/hr against 7.5502
    # consumed, i.e. +17.7% of consumption, 80.3 kg/h of urea wasted. (A +20% sample on
    # the growth conversions ALONE caps nothing, so renormalization is a no-op there and
    # the over-dose is 0%.) The error scales with the renormalization factor and so is
    # correlated with the sampled conversions, which is what makes it worse than a
    # simple cost error: it would bias the sensitivity of the very growth-conversion
    # parameters that the urea-loading parameter was removed in favour of.
    # Move the dosing specification to the end.
    _dosing = [sp for sp in reactor.specifications
               if getattr(getattr(sp, 'f', None), '__name__', '') == '_dose_R337_nutrients']
    if not _dosing:
        raise RuntimeError(
            'ua_rules_2026_10_21._add_renormalization: no _dose_R337_nutrients '
            'specification found on %s. The nutrient-dosing specification is matched by '
            'function name, so renaming or wrapping it silently restores the '
            'pre-renormalization over-dose. Update the name here if it was renamed in '
            'CBP_Modified_Biorefinery.Build_Flowsheet.' % reactor.ID)
    reactor.specifications = ([sp for sp in reactor.specifications
                               if sp not in _dosing] + _dosing)


def _add_conversion(model, reg, rxn, element, distribution=None, category=None):
    base = float(rxn.X)
    if base <= 0.:
        return None
    if distribution is None:
        distribution = rule_uniform(base, CONVERSION_CAP)
        category = NONCAPITAL_CATEGORY + ', capped 0.999'

    def set_conversion(X, _rxn=rxn):
        _rxn.X = X
    return _add(model, reg, category,
                set_conversion, name='Conversion', element=element, units='-',
                baseline=base, distribution=distribution,
                target=('rxn', id(rxn)))


_MONOMER_OF = {'Glucan': 'Glucose', 'Xylan': 'Xylose', 'Arabinan': 'Arabinose',
               'Galactan': 'Galactose', 'Mannan': 'Mannose'}


def _is_monomer_hydrolysis(rxn):
    mono = _MONOMER_OF.get(rxn.reactant)
    return mono is not None and float(rxn.istoichiometry[mono]) > 0.


def add_r337_reaction_parameters(model, reg, R337):
    # ADDED 2026-11-17 (Kay): R337.loss (contamination, sugar -> lactic acid,
    # X = 0.03 per sugar) is now sampled too, same non-capital +/-20% rule.
    # One loss reaction per sugar, so its group total never nears the 0.999
    # cap; it is in the renormalization groups only as a guard.
    # CHANGED 2026-11-17 (Kay): the five monomer solubilization reactions take
    # the literature range SOLUBILIZATION_RANGE (Balch et al. 2020) instead.
    groups = (R337.loss, R337.fermentation, R337.solubilization)
    lo, hi = SOLUBILIZATION_RANGE
    n = 0
    n_loss = 0
    monomers = []
    for group in groups:
        for k in group:
            dist = cat = None
            if group is R337.solubilization and _is_monomer_hydrolysis(k):
                if not lo <= float(k.X) <= hi:
                    raise RuntimeError(f'R337 {k.reactant} solubilization baseline {k.X} '
                                       f'outside {SOLUBILIZATION_RANGE}')
                dist = shape.Uniform(lo, hi)
                cat = (PROCESS_CATEGORY + '; Balch et al. 2020 (lower), Lynd et al. 2017 '
                       'Table S.2 baseline (upper)')
                monomers.append(k.reactant)
            if _add_conversion(model, reg, k, k.to_df()["Stoichiometry (by mol)"][0],
                               distribution=dist, category=cat) is not None:
                n += 1
                if group is R337.loss:
                    n_loss += 1
    if sorted(monomers) != sorted(_MONOMER_OF):
        raise RuntimeError(f'expected one monomer solubilization reaction per polysaccharide, '
                           f'found {monomers}')
    _add_renormalization(R337, groups)
    print(f"  [UA] R337 conversions: {n} (of which loss: {n_loss}; "
          f"monomer solubilization at {lo}-{hi}: {len(monomers)})")


def add_process_parameters(model, reg, FE):
    """CSL loading (R337) and solids loading (M_slurry), ADDED
    2026-11-17. Needs the attributes CBP_Modified_Biorefinery.Build_Flowsheet
    sets (R337.csl_loading_wt_frac, M_slurry.solids_loading, the last read by
    M_slurry's live specification). Urea loading REMOVED 2026-12-18 -- see the note
    where UREA_LOADING_RANGE used to be defined, above."""
    items = (
        (FE.R337, 'csl_loading_wt_frac', 'CSL loading', 'kg CSL/kg broth',
         CSL_LOADING_RANGE, 'Humbird et al. 2011 Table 13 (lower), Kubis & Lynd 2023 '
         'SI Table 2 Revised (baseline, upper)'),
        (FE.M_slurry, 'solids_loading', 'Solids loading', 'kg dry solids/kg slurry',
         SOLIDS_LOADING_RANGE, 'Neelamegam et al. 2026 (lower), Lynd et al. 2017 '
         'Table S.2 (baseline, upper)'),
    )
    for obj, attr, name, units, (lo, hi), source in items:
        if not hasattr(obj, attr):
            raise RuntimeError(f'{obj.ID}.{attr} not found: CBP_Modified_Biorefinery.py '
                               f'needs the 2026-11-17 hooks')
        base = float(getattr(obj, attr))
        if not lo <= base <= hi:
            raise RuntimeError(f'{obj.ID}.{attr} baseline {base} outside ({lo}, {hi})')
        _add_attribute(model, reg, obj, attr, name=name, element=obj.ID, units=units,
                       category=PROCESS_CATEGORY + '; ' + source,
                       distribution=shape.Uniform(lo, hi))
    print(f"  [UA] process parameters: {len(items)} "
          f"({', '.join(name for _o, _a, name, *_r in items)})")


def add_operating_hours(model, reg, tea):
    """Plant operating hours per year, ADDED 2026-11-17. Sets tea.operating_hours,
    which writes system.operating_hours (biosteam _tea.py operating_hours setter),
    the basis every annualized cost and sale in solve_price / solve_IRR uses."""
    lo, hi = OPERATING_HOURS_RANGE
    base = float(tea.operating_hours)
    if abs(base - hi) > 1e-6 * hi:
        raise RuntimeError(f'TEA operating hours {base} differ from the expected baseline {hi}')

    def set_hours(h, _tea=tea):
        _tea.operating_hours = h
    _add(model, reg, 'ADDED (Kay 2026-11-17); Uniform(80% on-stream, baseline); lower bound '
         'H. Wadgama & Robin (ORNL) personal communication, upper Kubis & Lynd 2023 / '
         'Lynd et al. 2017 Table S.1', set_hours, name='Operating hours', element='TEA',
         units='hr/yr', baseline=base, distribution=shape.Uniform(lo, hi),
         target=('attr', id(tea), 'operating_days'))
    print(f"  [UA] operating hours: Uniform({lo:,.0f}, {hi:,.0f}) hr/yr")



def add_boiler_efficiency(model, reg, FE):
    """Boiler efficiency (LHV basis), ADDED 2026-12-07 (Kay Glass): Uniform(0.80, 0.97), baseline 0.90.
    Lower bound Humbird et al. 2011 (as stated by Kay; also BioSTEAM's default), upper bound Kubis & Lynd
    2023 (TEA_Economics_6.22.23.xlsm OPEX!B12, "NREL"). The range mean (0.885) is 0.015 below the baseline.
    Sets BT.boiler_efficiency, which BoilerTurbogenerator._design reads on every simulation
    (biosteam/facilities/_boiler_turbogenerator.py: H_content = B_eff * H_combustion)."""
    from cbp_etj_biorefinery_cornstover_kubis import BOILER_EFFICIENCY_LHV, BOILER_EFFICIENCY_RANGE
    BT = FE.unit.BT
    base = float(BT.boiler_efficiency)
    if abs(base - BOILER_EFFICIENCY_LHV) > 1e-12 or BT.boiler_efficiency_basis != 'LHV':
        raise RuntimeError(f'BT boiler efficiency {base} ({BT.boiler_efficiency_basis}) is not the expected '
                           f'baseline {BOILER_EFFICIENCY_LHV} (LHV)')
    lo, hi = BOILER_EFFICIENCY_RANGE

    def set_boiler_efficiency(e, _bt=BT):
        _bt.boiler_efficiency = e
    _add(model, reg, 'ADDED (Kay 2026-12-07); Uniform(Humbird 0.80, Kubis 0.97), baseline 0.90',
         set_boiler_efficiency, name='Boiler efficiency (LHV)', element=BT, units='-',
         baseline=base, distribution=shape.Uniform(lo, hi),
         target=('attr', id(BT), 'boiler_efficiency'))
    print(f"  [UA] boiler efficiency: Uniform({lo}, {hi}), baseline {base}")


def add_agitator_power(model, reg, FE):
    """R337 agitator power per vessel, ADDED 2026-12-08 (Kay Glass): Uniform(22.371, 62.81) kW at
    3,785 m3, baseline 62.81 (Kubis & Lynd 2023 CBP agitation, TEA_Mastersheet_6.22.23.xlsx
    Elec.!X27, 1,319.04486 kW / 21 fermentors). Lower bound: BioSTEAM's NRELBatchBioreactor
    default, 30 hp (nrel_bioreactor.py:62-63; module cites Humbird et al. 2011, not checked).
    Sets the kW of R337's own 'Agitators' cost item (cbp_reactor.py), which _decorated_cost
    reads on every costing (biosteam/units/decorators/_cost.py:150-155)."""
    from cbp_reactor import AGITATOR_KW_PER_VESSEL, AGITATOR_KW_BIOSTEAM
    R337 = FE.unit.R337
    item = R337.cost_items['Agitators']
    base = float(item.kW)
    if abs(base - AGITATOR_KW_PER_VESSEL) > 1e-9:
        raise RuntimeError(f'R337 agitator kW {base} is not the expected baseline {AGITATOR_KW_PER_VESSEL}')
    lo, hi = AGITATOR_KW_BIOSTEAM, AGITATOR_KW_PER_VESSEL
    # load_default_parameters already made a +/-20% 'kW' parameter on this same cost item;
    # this sourced range replaces it (same target, so _check would otherwise flag it).
    n = _purge(model, lambda p: isinstance(p.setter, CostItemSetter) and p.setter.item is item
               and p.setter.key == 'kW', 'R337 agitator kW default (replaced by sourced range)')
    if n != 1:
        raise RuntimeError(f'expected 1 default R337 agitator kW parameter, removed {n}')

    def set_agitator_kW(kW, _item=item):
        _item.kW = kW
    _add(model, reg, 'ADDED (Kay 2026-12-08); Uniform(BioSTEAM/Humbird 22.371, Kubis 62.81) kW per '
         'agitator at 3,785 m3, baseline 62.81', set_agitator_kW, name='R337 agitator power',
         element=R337, units='kW/agitator', baseline=base, distribution=shape.Uniform(lo, hi),
         target=('cost_item', id(item), 'kW'))
    print(f"  [UA] R337 agitator power: Uniform({lo}, {hi:.4f}) kW, baseline {base:.4f}")


# SI Table S9 gives a source only for the dehydration pressure range (patent WO2007134415A2,
# its ref. [11]); it marks the other ranges "Variation assumed"/"Assumed" or gives no
# reference. So these are Hafi's assumptions, not literature ranges (Kay's provenance rule).
HAFI_ETJ_CATEGORY = ('Hafi Wadgama ATJ UA ranges -- ASSUMED, no literature source '
                     '(atj_parameters_ranges.txt, 2026-11-05; Wadgama & Shi 2026 SI Table S9: '
                     '"variation assumed" or no reference; doi:10.1088/2977-3504/ae7801)')
HAFI_ETJ_CATEGORY_PATENT = ('Hafi Wadgama ATJ UA ranges -- range from patent WO2007134415A2 '
                            '(Barrocas & Lacerda 2007), per Wadgama & Shi 2026 SI Table S9')
# Hafi's ranges (atj_parameters_ranges.txt; Wadgama & Shi 2026 SI Table S9). Baselines
# are checked against the build (ATJ etj_settings.py dehyd_data / olig_data / hydgn_data).
DEHYD_P_PA = (980665., 1063000., 1569064.)     # Triangle; SI Table S9 "from patent [11]"
DEHYD_T_K = (743.15, 754.15, 758.15)           # Triangle
DEHYD_WHSV = (0.25, 0.3, 0.35)                 # Triangle, 1/h
DEHYD_LIFETIME_YR = (1., 2., 3.)               # Triangle
OLIG_FRAC = 0.20                               # P, T, WHSV: Triangle(0.8 b, b, 1.2 b)
OLIG_CONV_LB = 0.80                            # Triangle(0.80, b, b), b = 0.993
OLIG_LIFETIME_YR = (0.5, 2.)                   # Uniform (baseline 1)
HYDGN_LIFETIME_YR = (2.5, 3., 3.5)             # Triangle


def _settings_dict(reactor, spec_name, key):
    """The ETJ settings dict a reactor's replacement-flow specification reads
    (etj_no_facilities.py:97-101, 137-140, 166-169: module globals dehyd_data,
    olig_data, hydgn_data from etj_settings). Changing the reactor attribute alone
    does not reach that calculation; the UA setters change both."""
    fs = [s.f for s in reactor.specifications
          if getattr(getattr(s, 'f', None), '__name__', '') == spec_name]
    if len(fs) != 1:
        raise RuntimeError(f'{reactor.ID}: expected one {spec_name!r} specification, found {len(fs)}')
    d = fs[0].__globals__.get(key)
    if not isinstance(d, dict):
        raise RuntimeError(f'{reactor.ID}: {spec_name} does not read a {key!r} dict')
    return d


def _check_base(label, value, expected, rel=1e-9):
    if abs(value - expected) > rel * max(abs(expected), 1.):
        raise ValueError(f'{label}: build value {value} differs from the range baseline {expected}')


def _add_reactor_setting(model, reg, reactor, attr, *, d=None, key=None, also=None,
                         name, element, units, distribution, baseline,
                         category=HAFI_ETJ_CATEGORY):
    """Set ``reactor.attr`` (and the settings dict entry ``d[key]``, and any extra
    (obj, attr) pairs in ``also``) to the sampled value."""
    def set_value(v, _r=reactor, _a=attr, _d=d, _k=key, _also=tuple(also or ())):
        setattr(_r, _a, v)
        if _d is not None:
            _d[_k] = v
        for o, a in _also:
            setattr(o, a, v)
    return _add(model, reg, category, set_value, name=name, element=element,
                units=units, baseline=baseline, distribution=distribution,
                target=('attr', id(reactor), attr))


def add_etj_reaction_parameters(model, reg, FE):
    """ETJ reaction parameters (2026-11-05: Hafi's reaction-condition ranges).

    R201 dehydration conversion: non-capital Uniform +/-20%, capped 0.999.
    R202: one total oligomerization conversion, Triangle(0.80, 0.993, 0.993),
    scaling the four product conversions together at the fixed baseline product
    split (replaces the four separate product conversions of 2026-10-21/11-05).
    Reactor pressure, temperature, WHSV and catalyst lifetime per Hafi's ranges:
    pressure is read only in the vessel design (atj_bst_units.py _design); WHSV
    sets the catalyst weight (reactor size, initial charge) and, through the
    settings dict, the replacement flow; lifetime acts only through the settings
    dict. Dehydration temperature: the AdiabaticReactor never reads
    ``temperature``, so the setter also sets the furnace H202 outlet temperature
    (the reactor inlet, etj_no_facilities.py:84, T = 481 + 273.15). Oligomerization
    temperature: read only to pick the heat utility (IsothermalReactor._design),
    as in Hafi's code. Catalyst prices: Uniform +/-50%; each setter moves the
    reactor price (initial charge) and the replacement stream price
    (etj_catalyst_replacement_price_2026_11_05.py).

    Differences from Hafi's own UA code (atj_parameters_ranges.txt), so this UA will not
    reproduce his published sensitivities for these items: his lifetime setters set only
    the reactor attribute (never read; the replacement flow reads the settings dict), his
    oligomerization-conversion setter sets ``olig_1.conversion`` (never read; the reaction
    object holds the conversions), his dehydration-temperature setter sets only
    ``dehyd_1.temperature`` (never read), and his hydrogenation-lifetime setter also writes
    the lifetime into ``Hydgn_cat_replacement.price`` (a bug, not copied). SI Table S9
    prints the pressures as "x 10^6" Pa and an oligomerization WHSV baseline of 2; his code
    and SI Table S3 use 1.063e6 / 3.5e6 Pa and 1.5, which are used here.
    Note: R203.catalyst_lifetime is 1 in the build (etj_no_facilities.py does not pass
    it; atj_bst_units.py default) while hydgn_data uses 3; the attribute is never read,
    so registering baseline 3 and restoring to 3 changes nothing.
    """
    R201, R202, R203 = FE.R201, FE.R202, FE.R203
    _add_conversion(model, reg, R201.reaction, 'Dehydration (R201)')

    # R202 total conversion at the fixed product split.
    rxns = list(R202.reaction)
    x0 = [float(r.X) for r in rxns]
    total0 = sum(x0)
    if not 0.9 < total0 <= CONVERSION_CAP:
        raise ValueError(f'R202 total conversion {total0} outside the expected ~0.993')
    split = [x / total0 for x in x0]

    def set_olig_conversion(c, _rxns=rxns, _split=split):
        for r, f in zip(_rxns, _split):
            r.X = c * f
    _add(model, reg, HAFI_ETJ_CATEGORY, set_olig_conversion, name='Oligomerization total conversion',
         element='Oligomerization (R202)', units='-', baseline=total0,
         distribution=shape.Triangle(OLIG_CONV_LB, total0, total0),
         target=('rxn_total', id(R202.reaction)))

    dehyd = _settings_dict(R201, 'update_syndol_flow', 'dehyd_data')
    olig = _settings_dict(R202, 'update_ni_si_al_flow', 'olig_data')
    hydgn = _settings_dict(R203, 'update_co_mo_flow', 'hydgn_data')
    H202 = FE.H202
    if R201.ins[0].source is not H202:
        raise RuntimeError(f'R201 inlet comes from {R201.ins[0].source}, not H202; the dehydration '
                           'temperature parameter would set the wrong unit')
    _check_base('R201.pressure', R201.pressure, DEHYD_P_PA[1])
    _check_base('H202.T', H202.T, DEHYD_T_K[1])
    _check_base('R201.temperature', R201.temperature, DEHYD_T_K[1])
    _check_base('R201.WHSV', R201.WHSV, DEHYD_WHSV[1])
    _check_base("dehyd_data['whsv']", dehyd['whsv'], DEHYD_WHSV[1])
    _check_base("dehyd_data['catalyst_lifetime']", dehyd['catalyst_lifetime'], DEHYD_LIFETIME_YR[1])
    _check_base("R202.WHSV vs olig_data['whsv']", R202.WHSV, olig['whsv'])
    _check_base("olig_data['catalyst_lifetime']", olig['catalyst_lifetime'], 1.)
    _check_base("hydgn_data['catalyst_lifetime']", hydgn['catalyst_lifetime'], HYDGN_LIFETIME_YR[1])

    T = shape.Triangle
    _add_reactor_setting(model, reg, R201, 'pressure', name='Dehydration pressure',
                         element='Dehydration (R201)', units='Pa', baseline=DEHYD_P_PA[1],
                         distribution=T(*DEHYD_P_PA), category=HAFI_ETJ_CATEGORY_PATENT)
    _add_reactor_setting(model, reg, R201, 'temperature', also=((H202, 'T'),),
                         name='Dehydration temperature (reactor inlet, H202 outlet)',
                         element='Dehydration (R201)', units='K', baseline=DEHYD_T_K[1],
                         distribution=T(*DEHYD_T_K))
    _add_reactor_setting(model, reg, R201, 'WHSV', d=dehyd, key='whsv', name='Dehydration WHSV',
                         element='Dehydration (R201)', units='1/h', baseline=DEHYD_WHSV[1],
                         distribution=T(*DEHYD_WHSV))
    _add_reactor_setting(model, reg, R201, 'catalyst_lifetime', d=dehyd, key='catalyst_lifetime',
                         name='Dehydration catalyst lifetime', element='Dehydration (R201)',
                         units='yr', baseline=DEHYD_LIFETIME_YR[1], distribution=T(*DEHYD_LIFETIME_YR))
    for attr, name, units in (('pressure', 'Oligomerization pressure', 'Pa'),
                              ('temperature', 'Oligomerization temperature', 'K'),
                              ('WHSV', 'Oligomerization WHSV', '1/h')):
        b = float(getattr(R202, attr))
        kw = dict(d=olig, key='whsv') if attr == 'WHSV' else {}
        _add_reactor_setting(model, reg, R202, attr, name=name, element='Oligomerization (R202)',
                             units=units, baseline=b,
                             distribution=T((1. - OLIG_FRAC) * b, b, (1. + OLIG_FRAC) * b), **kw)
    _add_reactor_setting(model, reg, R202, 'catalyst_lifetime', d=olig, key='catalyst_lifetime',
                         name='Oligomerization catalyst lifetime', element='Oligomerization (R202)',
                         units='yr', baseline=1., distribution=shape.Uniform(*OLIG_LIFETIME_YR))
    _add_reactor_setting(model, reg, R203, 'catalyst_lifetime', d=hydgn, key='catalyst_lifetime',
                         name='Hydrogenation catalyst lifetime', element='Hydrogenation (R203)',
                         units='yr', baseline=HYDGN_LIFETIME_YR[1], distribution=T(*HYDGN_LIFETIME_YR))

    # Catalyst prices: reactor (initial charge) and replacement stream together.
    from etj_catalyst_replacement_price_2026_11_05 import REPLACEMENT_STREAMS
    streams = {rid: getattr(FE.stream, sid) for rid, sid in REPLACEMENT_STREAMS}
    for reactor, label in ((R201, 'Dehydration catalyst'),
                           (R202, 'Oligomerization catalyst'),
                           (R203, 'Hydrogenation catalyst')):
        base_c = float(reactor.catalyst_price)
        if not base_c > 0.:
            raise ValueError(f'{reactor.ID}.catalyst_price is {base_c}; the +/-50% range needs a positive baseline')
        stream = streams[reactor.ID]
        if stream.price != base_c:
            raise RuntimeError(f'{stream.ID}.price {stream.price} != {reactor.ID}.catalyst_price '
                               f'{base_c}; apply_etj_catalyst_replacement_price must run in the driver')

        def _sync(_r=reactor, _s=stream):
            _s.price = _r.catalyst_price
        _add_attribute(model, reg, reactor, 'catalyst_price', name='Catalyst price',
                       element=label, units='USD/kg', on_set=_sync,
                       distribution=shape.Uniform((1. - CATALYST_FRAC) * base_c,
                                                  (1. + CATALYST_FRAC) * base_c),
                       category='+/-50% Uniform (Kay & Hafi 2026-11-05; Wadgama & Shi 2026, '
                                'doi:10.1088/2977-3504/ae7801, SI Table S9: variation assumed); '
                                'moves the initial charge and the replacement stream price')
    print("  [UA] ETJ reaction parameters: R201 conversion, R202 total conversion, "
          "9 reactor settings (Hafi's ranges); catalyst prices: 3")


def add_etj_equipment_cost_multipliers(model, reg, FE, tea):
    """Purchase-cost multiplier on every ETJ unit with its own purchase lines
    (Kay Glass, 2026-10-28).

    ETJ units = Hafi's 'atj_sys' (ATJ etj_no_facilities.py:228-233) that are in
    the TEA system. Skipped: units with no purchase line of their own (mixers,
    splitters, the catalyst mixer; auxiliary 'x - y' lines are not scaled by the
    wrapper and do not count), units with @cost items (load_default_parameters
    already varies those), and units that already carry a multiplier (the ETJ
    distillation columns). The H2 storage tank must be on the Amos 1998
    costing (etj_h2_tank_amos_cost_2026_10_30) and gets the Amos 1998
    range (AMOS_H2_STORAGE_USD_PER_LB over his 600 USD/lb); every other unit
    gets Triangle(0.85, 1, 1.30)."""
    from etj_h2_tank_amos_cost_2026_10_30 import (
        AmosHydrogenStorageTank, AMOS_TANK_COST_USD_PER_LB)
    etj_sys = FE.system.search('atj_sys')
    if etj_sys is None:
        raise RuntimeError("system 'atj_sys' (the ETJ section) not found in the flowsheet")
    in_tea = set(tea.system.units)
    n_tanks = sum(type(u) is AmosHydrogenStorageTank for u in etj_sys.units if u in in_tea)
    if n_tanks != 1:     # checked before any unit is wrapped
        raise RuntimeError(f'expected one re-costed ETJ H2 storage tank, found {n_tanks}; '
                           'apply_etj_h2_tank_amos_cost must run in the driver first')
    added, skipped = [], []
    tanks = 0
    for u in etj_sys.units:
        if u not in in_tea:
            skipped.append((u.ID, 'not in the TEA system'))
            continue
        if getattr(u, '_ua_cost_factors', None) is not None:
            skipped.append((u.ID, 'already has a multiplier'))
            continue
        if getattr(u, 'cost_items', None):
            skipped.append((u.ID, '@cost items (varied by load_default_parameters)'))
            continue
        lines = [k for k, v in u.baseline_purchase_costs.items()
                 if v and k not in ETJ_LINES_NOT_SCALED and ' - ' not in k]
        if not lines:
            skipped.append((u.ID, 'no purchase-cost line to scale'))
            continue
        excluded = tuple(k for k in ETJ_LINES_NOT_SCALED if k in u.baseline_purchase_costs)
        if type(u) is AmosHydrogenStorageTank:
            lo, hi = (x / AMOS_TANK_COST_USD_PER_LB for x in AMOS_H2_STORAGE_USD_PER_LB)
            _add_cost_multiplier(
                model, reg, u, _ALL_NEW_LINES, f'{u.ID} H2 storage tank',
                category='SOURCED (Amos 1998 NREL/TP-570-25106 Sec. 3.4, 280-940 USD/lb): '
                         'purchase-cost multiplier (Kay 2026-10-28)',
                distribution=shape.Triangle(lo, 1., hi), exclude_lines=excluded,
                rescale_reassigned=True)
            tanks += 1
        else:
            _add_cost_multiplier(
                model, reg, u, _ALL_NEW_LINES, f'{u.ID} ETJ equipment',
                category=CAPITAL_CATEGORY + '; ADDED (Kay 2026-10-28): ETJ purchase-cost multiplier',
                exclude_lines=excluded, rescale_reassigned=True)
        added.append(u.ID)
    if tanks != 1:
        raise RuntimeError(f'the re-costed ETJ H2 storage tank got {tanks} multipliers; '
                           f'skipped units and reasons: {skipped}')
    print(f"  [UA] ETJ purchase-cost multipliers: {len(added)} ({', '.join(added)})")
    print(f"  [UA] ETJ units without one: {skipped}")
    return added, skipped


# ----------------------------------------------------------------------------
# Output
# ----------------------------------------------------------------------------
def dump_parameters(model, reg, path):
    import pandas as pd
    _check(model)
    rows = []
    for p in model._parameters:
        d = p.distribution
        lo, hi = float(d.lower[0]), float(d.upper[0])
        if isinstance(d, shape.Triangle):
            mean = (lo + p.baseline + hi) / 3.
        else:
            mean = (lo + hi) / 2.
        rows.append({
            'element': getattr(p.element, 'ID', str(p.element)),
            'parameter': p.name,
            'units': p.units or '',
            'baseline': p.baseline,
            'lower': lo,
            'upper': hi,
            'distribution': type(d).__name__,
            'mean_over_baseline': mean / p.baseline if p.baseline else float('nan'),
            'category': reg.category.get(id(p), 'UNTAGGED'),
        })
    df = pd.DataFrame(rows)
    df.to_csv(str(path), index=False)
    print(f"  [UA] {len(rows)} parameters -> {path}")
    print(df['category'].value_counts().to_string())
    return df
