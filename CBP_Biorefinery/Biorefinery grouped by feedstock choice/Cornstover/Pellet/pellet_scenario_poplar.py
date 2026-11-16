"""
pellet_scenario_poplar.py
--------------------------
Wires the pellet train into the integrated CBP-ETJ poplar biorefinery
and swaps the solids boiler for a gas-fired boiler, following the
Lynd 2017 Case 4 (Advanced Case) methodology.

This module is designed to be called AFTER build_integrated_biorefinery()
has returned a fully simulated system. It does NOT rebuild the system from
scratch — it patches the existing integrated_sys in-place.

Usage
-----
    from cbp_etj_biorefinery_poplar import build_integrated_biorefinery
    from pellet_scenario_poplar import apply_pellet_scenario

    result     = build_integrated_biorefinery()
    plt_result = apply_pellet_scenario(result, pellet_price=0.18)

    # Solve MSSP with pellets
    MSSP_kg  = plt_result['tea'].solve_price(plt_result['SAF_stream'])
    MSSP_gal = MSSP_kg * SAF_density_kggal

Pellet price sweep (breakeven analysis)
----------------------------------------
    import numpy as np
    prices = np.linspace(0.05, 0.25, 20)   # $/kg
    mssps  = []
    for p in prices:
        r = apply_pellet_scenario(result, pellet_price=p, verbose=False)
        mssps.append(r['tea'].solve_price(r['SAF_stream']) * SAF_density_kggal)

Notes
-----
Stream topology after applying this scenario:

    FE.S401.outs[0]  ──┐
                        ├──► M_PLT_FEED (Mixer) ──► pellet train dryer
    AD_cake_stream   ──┘

    FE.BT.ins[0] reassigned to NG-only fuel (etj_waste_gases only remains
    as supplemental combustible). Boiler cost_items['Boiler'] updated to
    Matche.com gas boiler basis (Lynd 2017 Case 4).

    pellet_bagged stream gets price = pellet_price ($/kg), counted as
    co-product credit in TEA.

AD centrifuge cake access
--------------------------
WWTC (WastewaterSystemCost) is a black-box unit in the NREL template —
its internal AD centrifuge cake is not exposed as a named stream on FE.
The approach here is to locate the cake by scanning WWTC.outs for the
highest-ash, highest-lignin solid stream after a simulate() pass, then
tapping it via a Splitter with split=1 (full diversion). If WWTC does
not expose a usable cake stream, we fall back to using S401.outs[0] only
and log a warning.
"""

import biosteam as bst
from pellet_train import (
    create_pellet_train,
    connect_pellet_train,
    set_pellet_price,
    gas_boiler_purchase_cost,
    estimate_natural_gas_demand,
    PELLET_PRICE_2014,
    apply_kubis_pellet_alignment,
)

# ---------------------------------------------------------------------------
# Inflation: pellet price from Lynd 2017 (2014$) → 2024$
# WPU0812 (Softwood lumber) used as proxy for biomass pellet price index.
# Lynd basis: $180/Mg = $0.18/kg (2014$)
# 2024 adjustment: WPU0812_2024 / WPU0812_2014 ≈ 289.6 / 157.3 = 1.841
# → $0.18 × 1.841 ≈ $0.331/kg (2024$)
# NOTE: use PELLET_PRICE_2014 = 0.18 to replicate Lynd directly;
#       use PELLET_PRICE_2024 for a 2024-adjusted sensitivity analysis.
# ---------------------------------------------------------------------------
PELLET_PRICE_2024 = 0.331    # $/kg — 2024-adjusted (WPU0812 ratio)


# ---------------------------------------------------------------------------
# GasFiredBoilerTurbogenerator
# ---------------------------------------------------------------------------
# Named module-level subclass of BioSTEAM's BoilerTurbogenerator that
# replaces the NREL solids-fired BT CAPEX with the Kubis et al. 2023
# Scenario II gas-fired boiler + turbogenerator cost basis.
#
# Applied in the pellet scenario by: BT.__class__ = GasFiredBoilerTurbogenerator
#
# The class is defined here (module level) so it has a stable name,
# is importable, and avoids closure-captured variables.  It is lazily
# subclassed from bst.units.BoilerTurbogenerator on first access so the
# module can be imported before BioSTEAM has been fully initialised.
#
# Kubis et al. 2023 Scenario II CAPEX (TEA_Economics_6_22_23.xlsm,
# CAPEX sheet rows 139–158; Ulrich & Vasudevan 2004):
#
#   Gas boiler
#       Scaling: thermal duty (kJ/s), n = 0.6
#       Ref: $810,000 @ 76,155 kJ/s (Kubis Ref. Case)
#       BM = 2.052, install = 1.8, CE basis = 400 (2004$)
#       Scenario II: $450k → $2.52M installed @ 35,773 kJ/s
#
#   Gas turbine (biogas-fired)
#       Scaling: net power output (kW), n = 0.6
#       Ref: $700,000 @ 8,830 kW (Kubis Scenario II)
#       BM = 3.5, install = 1.8, CE basis = 400 (2004$)
#       Scenario II: $700k → $6.70M installed @ 8,830 kW
#
#   Heat recovery HX (turbine exhaust)
#       Fixed at Kubis reference: $335k installed (110 m², 2019$)
#
#   Total (Kubis Scenario II, 2019$): ~$9.57M installed
#   vs. NREL BoilerTurbogenerator: ~$123M → ~$113M TCI reduction
#
# _design() is NOT overridden — energy balance, steam production, and
# electricity generation run normally from the parent class.
# ---------------------------------------------------------------------------

class GasFiredBoilerTurbogenerator(bst.facilities.BoilerTurbogenerator):
    """
    Gas-fired boiler + turbogenerator for the Lynd 2017 Case 4 /
    Kubis et al. 2023 Scenario II pellet co-product scenario.

    Replaces the NREL BoilerTurbogenerator CAPEX with three cost items
    from the Kubis TEA (Ulrich & Vasudevan 2004):

      1. ``Boiler``           — thermal duty (kJ/s), n=0.6, BM=2.052
      2. ``Gas turbine``      — net power (kW),      n=0.6, BM=3.5
      3. ``Heat recovery HX`` — fixed at 110 m² reference, BM=1.8

    The energy balance (_design) is inherited unchanged — steam
    generation and electricity export are unaffected.

    Class-level cost constants
    --------------------------
    BOILER_REF_COST   : float  Reference purchase cost (USD 2004$)
    BOILER_REF_DUTY   : float  Reference thermal duty (kJ/s)
    BOILER_N          : float  Scaling exponent
    BM_BOILER         : float  Bare-module factor

    TURBINE_REF_COST  : float  Reference purchase cost (USD 2004$)
    TURBINE_REF_KW    : float  Reference net power (kW)
    TURBINE_N         : float  Scaling exponent
    BM_TURBINE        : float  Bare-module factor

    HX_INSTALLED      : float  Fixed installed cost (USD 2019$)
    BM_HX             : float  Bare-module factor (= install factor)

    References
    ----------
    Kubis et al. (2023). TEA_Economics_6_22_23.xlsm, CAPEX sheet rows
    139–158. Unpublished supplement.
    Ulrich & Vasudevan (2004). *Chemical Engineering Design and
    Analysis*, 2nd ed.
    """

    # --- Gas boiler (Ulrich 2004, Table 5.8) ---
    BOILER_REF_COST = 810_000    # USD 2004$ (CEPI=400)
    BOILER_REF_DUTY = 76_155     # kJ/s  (Kubis Ref. Case)
    BOILER_N        = 0.6
    BM_BOILER       = 2.052

    # --- Gas turbine (Ulrich 2004) ---
    TURBINE_REF_COST = 700_000   # USD 2004$ (CEPI=400)
    TURBINE_REF_KW   = 8_830     # kW net output (Kubis Scenario II)
    TURBINE_N        = 0.6
    BM_TURBINE       = 3.5

    # --- Heat recovery HX (fixed at Kubis 110 m² reference, 2019$) ---
    HX_INSTALLED = 334_884       # USD 2019$ installed
    BM_HX        = 1.8           # install factor

    # 2004$ purchase cost for the heat recovery HX, reverse-engineered from
    # Kubis 2019$ installed cost: $334,884 / 1.8 (install) / (607.5/400) (CEPCI)
    HX_PURCHASE_2004 = 334_884 / 1.8 / (607.5 / 400)   # ≈ $123,000

    def _cost(self):
        """
        Compute purchase costs for gas boiler, gas turbine, and heat
        recovery HX using Kubis Scenario II / Ulrich 2004 correlations.

        Per BioSTEAM docs, _cost() must write to baseline_purchase_costs
        (2004$ values). BioSTEAM then scales by (bst.CE / cost_item.CE)
        and multiplies by F_BM to produce installed_cost.

        Called by BioSTEAM on every simulate() pass.
        """
        # Reset to clean slate — avoid inherited NREL values leaking through
        self.baseline_purchase_costs.clear()

        # --- 1. Gas boiler: scale by thermal duty (kJ/s), 2004$ ---
        duty = 0.0
        try:
            for hu in self.heat_utilities:
                if hu.duty > 0:
                    duty += hu.duty / 3600.0   # kJ/hr → kJ/s
        except Exception:
            pass
        if duty == 0:
            duty = self.BOILER_REF_DUTY
        self.baseline_purchase_costs['Boiler'] = (
            self.BOILER_REF_COST
            * (duty / self.BOILER_REF_DUTY) ** self.BOILER_N
        )

        # --- 2. Gas turbine: scale by net power output (kW), 2004$ ---
        power_kw = 0.0
        try:
            power_kw = abs(self.power_utility.production)
        except Exception:
            pass
        if power_kw == 0:
            power_kw = self.TURBINE_REF_KW
        self.baseline_purchase_costs['Gas turbine'] = (
            self.TURBINE_REF_COST
            * (power_kw / self.TURBINE_REF_KW) ** self.TURBINE_N
        )

        # --- 3. Heat recovery HX: fixed 2004$ purchase cost ---
        # Reverse-engineered from Kubis 2019$ installed: $334,884
        # ÷ BM_HX (1.8) ÷ CEPCI ratio (607.5/400) → 2004$ purchase
        self.baseline_purchase_costs['Heat recovery HX'] = self.HX_PURCHASE_2004

    @property
    def installed_cost(self):
        """
        Override BioSTEAM's installed_cost to read from baseline_purchase_costs
        rather than purchase_costs.

        BioSTEAM's default installed_cost reads from purchase_costs, which is
        populated by the @cost decorator machinery during simulate() using the
        inherited NREL cost items — bypassing our _cost() override entirely.
        This property computes directly from baseline_purchase_costs (2004$
        values written by _cost()) × CEPCI ratio × F_BM, which is the correct
        chain for Kubis Scenario II / Ulrich 2004 cost items at CE=400.

        Formula:
            installed_cost = Σ baseline_purchase_costs[k]
                               × (bst.CE / cost_items[k].CE)
                               × F_BM[k]
        """
        return sum(
            self.baseline_purchase_costs.get(k, 0.0)
            * (bst.CE / ci.CE)
            * self.F_BM.get(k, 1.0)
            for k, ci in self.cost_items.items()
            if ci.CE > 0 and k in self.baseline_purchase_costs
        )


def _find_ad_cake_stream(FE, verbose=True):
    """
    Locate the AD/aerobic-digestion dewatered sludge cake.

    FIXED (2026-09-02, Kubis validation audit): previously scanned
    WWTC.outs for a solids-bearing stream not otherwise "internally
    recycled". That heuristic was scoped to the wrong candidate set.
    BioSTEAM's own wastewater_treatment_sys (biosteam/wastewater/
    conventional.py, create_conventional_wastewater_treatment_system)
    declares its dewatered sludge cake as a NAMED, genuine system-boundary
    outlet called 'sludge', produced by the SludgeCentrifuge unit 'S603':

        sludge_centrifuge = SludgeCentrifuge('S603', fresh_sludge_mixer-0,
                                              outs=('', sludge))

    i.e. S603.outs[1] IS that 'sludge' stream — a true terminal system
    output (not consumed by anything internal to the WWT train), and thus
    safe to divert. The unit IDs (M601, WWTC, R601, M602, R602, S601,
    S602, M603, S603, M604, S604) are BioSTEAM's own defaults and are
    used unprefixed here (WWT_kwargs=None throughout the Kubis build
    chain — confirmed via cellulosic_ethanol.py and ligsaf_utilities.py's
    own per-unit removal loop, which names these same IDs), so FE.S603
    resolves directly.

    Note the OLD safety check's underlying concern was legitimate, just
    mis-targeted: R601.outs[1] (AnaerobicDigestion's second outlet) feeds
    M602 as a return-activated-sludge recycle back into aerobic digestion
    (R602) — diverting THAT would starve the recycle and was the likely
    root cause of the "no chemicals to perform equilibrium" crash in v1.
    R601.outs[1] is correctly avoided; S603.outs[1] is a different,
    downstream, non-recycled stream and does not carry that risk.

    Returns the cake stream if found and non-empty, else None (falls back
    to S401 lignin cake only, as before).
    """
    S603 = getattr(FE, 'S603', None)
    if S603 is None:
        if verbose:
            print("  [pellet] WARNING: FE.S603 (SludgeCentrifuge) not found "
                  "— AD cake unavailable; falling back to S401 lignin cake "
                  "only.")
        return None

    try:
        cake = S603.outs[1]
    except Exception as e:
        if verbose:
            print(f"  [pellet] WARNING: could not read S603.outs[1] ({e}) "
                  "— AD cake unavailable; falling back to S401 lignin cake "
                  "only.")
        return None

    try:
        cake_mass = cake.F_mass
    except Exception as e:
        if verbose:
            print(f"  [pellet] WARNING: could not read S603.outs[1].F_mass "
                  f"({e}) — AD cake unavailable; falling back to S401 "
                  "lignin cake only.")
        return None

    if cake is None or cake_mass <= 0:
        if verbose:
            print("  [pellet] WARNING: S603.outs[1] ('sludge') has zero "
                  "mass — AD cake unavailable; falling back to S401 "
                  "lignin cake only.")
        return None

    if verbose:
        print(f"  [pellet] AD cake stream identified: {cake.ID} "
              f"(S603.outs[1], {cake_mass:,.1f} kg/hr)")
    return cake


def _swap_to_gas_boiler(FE, press_cake_stream, ad_cake_stream=None,
                        verbose=True, natural_gas_price=None):
    """
    Redirect lignin/cake streams away from BT and update boiler cost basis
    to the Lynd Case 4 Matche.com gas-fired boiler.

    Steps
    -----
    1. Disconnect press cake (S401.outs[0]) from BT fuel inlet.
    2. If AD cake is available, disconnect it too.
    3. Replace BT.ins[0] with an empty placeholder stream (BT will run on
       etj_waste_gases alone as supplemental fuel, plus purchased NG).
    4. Set BT natural_gas_price (Kubis 2019-basis override if provided,
       otherwise the shared parameters.py default -- see natural_gas_price
       param below; this file is shared across feedstocks/economic bases,
       so it cannot hardcode a Kubis-specific value).
    5. Update BT cost_items['Boiler'] to Matche.com gas boiler scaling.

    Parameters
    ----------
    FE : biosteam.Flowsheet
    press_cake_stream : bst.Stream
        S401.outs[0] — the lignin wet cake being diverted.
    ad_cake_stream : bst.Stream or None
        AD centrifuge cake if accessible.
    verbose : bool
    natural_gas_price : float or None
        USD/kg. If provided, overrides parameters.py's NATURAL_GAS_PRICE
        (the shared, generic 2024$ default) -- e.g. pass the Kubis 2019$
        value from a Kubis-basis caller. FOUND LIVE: this function's own
        default previously silently overwrote a caller's own natural gas
        price fix made elsewhere (in build_integrated_biorefinery()),
        since this function always re-imported and re-applied
        parameters.py's NATURAL_GAS_PRICE unconditionally, with no way
        for a caller to override it. This parameter fixes that.
    """
    if natural_gas_price is None:
        from parameters import NATURAL_GAS_PRICE
        natural_gas_price = NATURAL_GAS_PRICE

    BT = FE.BT

    # --- Disconnect press cake from boiler ---
    # BT.ins[0] is the solid fuel inlet in the NREL template.
    # We replace it with an empty stream so BT sees no solid fuel.
    empty_solid_fuel = bst.Stream('PLT_empty_solid_fuel')
    try:
        # Check if press_cake_stream is currently wired to BT
        for idx, s in enumerate(BT.ins):
            if s is press_cake_stream:
                BT.ins[idx] = empty_solid_fuel
                if verbose:
                    print(f"  [pellet] Disconnected S401 press cake from "
                          f"BT.ins[{idx}]")
                break
        else:
            # Not directly wired — replace ins[0] as the solid fuel slot
            BT.ins[0] = empty_solid_fuel
            if verbose:
                print("  [pellet] S401 press cake not directly on BT; "
                      "replaced BT.ins[0] with empty stream")
    except Exception as e:
        if verbose:
            print(f"  [pellet] WARNING: could not disconnect press cake: {e}")

    # --- Disconnect AD cake from boiler if present ---
    if ad_cake_stream is not None:
        try:
            for idx, s in enumerate(BT.ins):
                if s is ad_cake_stream:
                    BT.ins[idx] = bst.Stream(f'PLT_empty_ad_fuel')
                    if verbose:
                        print(f"  [pellet] Disconnected AD cake from "
                              f"BT.ins[{idx}]")
                    break
        except Exception as e:
            if verbose:
                print(f"  [pellet] WARNING: could not disconnect AD cake: {e}")

    # --- Update NG price ---
    try:
        BT.natural_gas_price = natural_gas_price
        if verbose:
            print(f"  [pellet] BT natural_gas_price set to "
                  f"${natural_gas_price:.4f}/kg")
    except AttributeError:
        if verbose:
            print("  [pellet] WARNING: BT.natural_gas_price not settable")

    # --- Scenario assumption: gas boiler sizes for PROCESS HEAT, not plant power ---
    # In BioSTEAM 2.44.3 BoilerTurbogenerator defaults satisfy_system_electricity_demand=True,
    # so once the lignin (feed_solids) is diverted, _design buys natural gas until the
    # turbogenerator covers the WHOLE plant's electricity demand. That is not the Lynd 2017
    # Case 4 intent — Case 4 replaces process heat with NG and lets the plant draw its
    # electricity shortfall from the grid (priced automatically via the power utility).
    # Leaving this True is what pushes MSSP far above baseline (~$7/gal) instead of ~$3.4/gal.
    # Set False so NG is sized for steam only; biogas (BT.ins[1]) still co-fires.
    # Comment this line out to revert to the cogeneration-backfill assumption.
    try:
        BT.satisfy_system_electricity_demand = False
        if verbose:
            print("  [pellet] BT.satisfy_system_electricity_demand = False "
                  "(gas boiler sized for process heat; grid covers power shortfall)")
    except AttributeError:
        if verbose:
            print("  [pellet] WARNING: BT.satisfy_system_electricity_demand not settable")

    # Swap BT to the Kubis Scenario II gas-fired boiler/turbogenerator cost basis.
    # GasFiredBoilerTurbogenerator is defined at module level.
    # _design() is not overridden — energy balance and electricity generation
    # remain intact. Only _cost() changes to reflect Kubis Scenario II CAPEX.
    BT.__class__ = GasFiredBoilerTurbogenerator

    # Zero all inherited F_BM entries and set the three Kubis items
    if hasattr(BT, 'F_BM') and isinstance(BT.F_BM, dict):
        for k in list(BT.F_BM):
            BT.F_BM[k] = 0.0
        BT.F_BM['Boiler']           = GasFiredBoilerTurbogenerator.BM_BOILER
        BT.F_BM['Gas turbine']      = GasFiredBoilerTurbogenerator.BM_TURBINE
        BT.F_BM['Heat recovery HX'] = GasFiredBoilerTurbogenerator.BM_HX

    # Set CE=400 (Ulrich 2004 basis) on each new cost item so BioSTEAM
    # inflates correctly from 2004$ to current bst.CE (800 for 2024$).
    # cost_items is a dict of CostItem objects created by the @cost decorator.
    # We add new entries for the three Kubis items and zero the NREL ones.
    if hasattr(BT, 'cost_items'):
        # Shadow at instance level — avoids mutating the class-level dict
        # shared by all BoilerTurbogenerator instances.
        BT.cost_items = dict(BT.cost_items)
        try:
            from biosteam.units.decorators._cost import CostItem
            # CostItem signature:
            #   (basis, units, S, lb, ub, CE, cost, n, kW, N, f, condition, magnitude)
            # BM factors live in unit.F_BM, NOT on CostItem — do not set .BM here.
            _G = GasFiredBoilerTurbogenerator
            BT.cost_items['Boiler'] = CostItem(
                'Flow rate', 'kJ/s',
                S=_G.BOILER_REF_DUTY, lb=None, ub=None,
                CE=400, cost=_G.BOILER_REF_COST,
                n=_G.BOILER_N, kW=0, N=None, f=None,
                condition=None, magnitude=False,
            )
            BT.cost_items['Gas turbine'] = CostItem(
                'Work', 'kW',
                S=_G.TURBINE_REF_KW, lb=None, ub=None,
                CE=400, cost=_G.TURBINE_REF_COST,
                n=_G.TURBINE_N, kW=0, N=None, f=None,
                condition=None, magnitude=False,
            )
            BT.cost_items['Heat recovery HX'] = CostItem(
                'Flow rate', 'kJ/s',
                S=1.0, lb=None, ub=None,
                CE=400, cost=_G.HX_PURCHASE_2004,
                n=0.0, kW=0, N=None, f=None,   # n=0: fixed cost
                condition=None, magnitude=False,
            )
            # Zero NREL items that are not replaced by the three Kubis items above.
            # 'Boiler' is intentionally excluded — it was replaced above.
            for name in ('Baghouse bags', 'Deaerator',
                         'Amine addition pkg',
                         'Hot process water softener system', 'Turbogenerator'):
                if name in BT.cost_items:
                    BT.cost_items[name].cost = 0.0
        except Exception as _e:
            if verbose:
                print(f"  [pellet] NOTE: CostItem setup failed ({_e}); "
                      f"CE scaling may use inherited CE=551 value. "
                      f"Check BT.installed_cost after simulate().")

    # Trigger _cost() immediately to populate baseline_purchase_costs
    BT._cost()

    new_boiler_cost  = BT.baseline_purchase_costs.get('Boiler', 0.0)
    new_turb_cost    = BT.baseline_purchase_costs.get('Gas turbine', 0.0)
    new_hx_cost      = BT.baseline_purchase_costs.get('Heat recovery HX', 0.0)
    if verbose:
        print(f"  [pellet] BT.__class__ swapped to GasFiredBoilerTurbogenerator "
              f"(Kubis Scenario II basis)")
        print(f"  [pellet] Gas boiler baseline (2004$):    ${new_boiler_cost/1e6:.2f}M")
        print(f"  [pellet] Gas turbine baseline (2004$):   ${new_turb_cost/1e6:.2f}M")
        print(f"  [pellet] Heat recovery HX (2004$):       ${new_hx_cost/1e6:.2f}M")
        print(f"  [pellet] BT installed cost (post-swap): "
              f"${BT.installed_cost/1e6:.1f} MM "
              f"(expected ~$19–20 MM at bst.CE=800; was ~$124 MM NREL BT)")


def apply_pellet_scenario(
    biorefinery_result: dict,
    pellet_price: float = PELLET_PRICE_2014,
    id_prefix: str = 'PLT',
    verbose: bool = True,
    natural_gas_price: float = None,
    kubis_pellet_alignment: bool = True,
) -> dict:
    """
    Apply the Lynd 2017 Case 4 pellet co-product scenario to an already-built
    integrated CBP-ETJ biorefinery.

    Must be called AFTER build_integrated_biorefinery() has returned and the
    system has been simulated at least once (so stream flows are populated).

    Parameters
    ----------
    biorefinery_result : dict
        The dict returned by build_integrated_biorefinery().
    pellet_price : float
        Lignin pellet selling price in $/kg.
        Lynd 2017 basis  : 0.18 $/kg ($180/Mg, 2014$)
        2024-adjusted    : 0.331 $/kg (WPU0812 ratio)
        Breakeven sweep  : vary this parameter.
    id_prefix : str
        Stream/unit ID prefix for the pellet train (avoid collisions with
        feedstock-specific runs).
    verbose : bool
        Print connection diagnostics.
    natural_gas_price : float or None
        USD/kg. If provided, passed through to _swap_to_gas_boiler() to
        override the shared parameters.py default (e.g. a Kubis 2019$
        value from a Kubis-basis caller). See that function's own
        docstring for why this matters -- it previously silently
        overwrote a caller's own natural gas price fix.
    kubis_pellet_alignment : bool
        ADDED 2026-10-20 (approved by Kay Glass). True (default): cost the
        pellet train on Kubis & Lynd 2023's per-train basis (5 x 6,000 kg/hr
        trains at their scale, installation factor 3.0) and dry pellets to
        Kubis's Scenario II liquid fraction 0.11765 -- see
        pellet_train.apply_kubis_pellet_alignment. False: the earlier
        Sultana continuous correlations and 10% moisture.

    Returns
    -------
    dict with all keys from biorefinery_result, plus:
        'pellet_units'    : dict of pellet train unit objects
        'pellet_streams'  : dict of pellet train stream objects
        'pellet_mixer'    : bst.Mixer combining S401 cake + AD cake
        'pellet_price'    : float, $/kg
    """
    FE             = biorefinery_result['F']
    integrated_sys = biorefinery_result['sys']
    tea            = biorefinery_result['tea']
    SAF_stream     = biorefinery_result['SAF_stream']

    if verbose:
        print("\n" + "=" * 60)
        print("Applying Lynd 2017 Case 4 pellet scenario")
        print("=" * 60)

    # ------------------------------------------------------------------
    # 1. Identify the two feed streams for the pellet train
    # ------------------------------------------------------------------

    # Pressure filter lignin wet cake — always S401.outs[0] in NREL template
    press_cake = FE.S401.outs[0]
    if verbose:
        print(f"  [pellet] Press cake (S401.outs[0]): {press_cake.ID} "
              f"— {press_cake.F_mass:,.0f} kg/hr")

    # AD centrifuge cake — scan WWTC outlets
    ad_cake = _find_ad_cake_stream(FE, verbose=verbose)

    # ------------------------------------------------------------------
    # 2. Mix the two streams into a single pellet train feed
    #    If AD cake is unavailable, mixer has only one inlet (still valid).
    # ------------------------------------------------------------------
    mixer_ins = [press_cake]
    if ad_cake is not None:
        mixer_ins.append(ad_cake)

    pellet_feed_mixer = bst.Mixer(
        f'M_{id_prefix}_FEED',
        ins  = mixer_ins,
        outs = [f'{id_prefix}_mixed_cake'],
    )
    pellet_feed_mixer.simulate()

    mixed_flow = pellet_feed_mixer.outs[0].F_mass
    if verbose:
        print(f"  [pellet] Pellet feed mixer ({len(mixer_ins)} inlets): "
              f"{mixed_flow:,.0f} kg/hr total")
        if ad_cake is None:
            print("  [pellet] NOTE: using S401 press cake only (no AD cake). "
                  "Ash content may be underestimated vs. Lynd Case 4.")

    # ------------------------------------------------------------------
    # 3. Swap boiler to gas-fired basis and disconnect solid fuels
    # ------------------------------------------------------------------
    _swap_to_gas_boiler(FE, press_cake, ad_cake, verbose=verbose,
                        natural_gas_price=natural_gas_price)

    # ------------------------------------------------------------------
    # 4. Build and connect pellet train
    # ------------------------------------------------------------------
    pellet_units, pellet_streams = create_pellet_train(ID_prefix=id_prefix)
    connect_pellet_train(pellet_units, pellet_feed_mixer.outs[0])
    if kubis_pellet_alignment:
        _align = apply_kubis_pellet_alignment(pellet_units)
        if verbose:
            print(f"  [pellet] Kubis pellet alignment: per-train capital (6,000 kg/hr trains, "
                  f"installation factor {_align['install_factor']}), pellet moisture "
                  f"{_align['moisture_content']:.4f}")
    set_pellet_price(pellet_streams, price=pellet_price)

    if verbose:
        print(f"  [pellet] Pellet price set to ${pellet_price:.3f}/kg "
              f"(${pellet_price * 1000:.1f}/Mg)")

    # ------------------------------------------------------------------
    # 5. Add pellet units to the integrated system and simulate them.
    #
    #    Strategy: Instead of building a sub-System (bst.System.from_units)
    #    which caused "list index out of range" errors, we:
    #      a) Extend integrated_sys._path with the individual pellet units
    #         (so TEA sees them for cost roll-up and their product streams
    #         appear in system.products).
    #      b) Simulate each pellet unit individually in the correct sequence.
    #         The baseline system is already simulated; we just push mass
    #         through the pellet train.
    #
    #    The 3% fines recycle (Screen → Grinder) is handled by running two
    #    passes through the train — the second pass converges the recycle.
    # ------------------------------------------------------------------

    # Ordered list of pellet units for sequential simulation
    _pellet_unit_order = [
        pellet_feed_mixer,
        pellet_units['dryer'],
        pellet_units['grinder'],
        pellet_units['hammer_mill'],
        pellet_units['pellet_mill'],
        pellet_units['pellet_cooler'],
        pellet_units['screen'],
        pellet_units['bagging'],
    ]

    _used_new_system = False
    try:
        # Extend original system's path in place with individual units.
        # Strip any previously-added pellet units (idempotent for sweeps).
        pellet_unit_ids = {u.ID for u in _pellet_unit_order}
        clean_path = [p for p in integrated_sys._path
                      if getattr(p, 'ID', None) not in pellet_unit_ids]
        integrated_sys._path = tuple(clean_path + _pellet_unit_order)
        integrated_sys_pellet = integrated_sys  # same object — TEA stays attached
        if verbose:
            print("  [pellet] Extended integrated_sys path in-place "
                  f"(now {len(integrated_sys._path)} path elements)")
    except (AttributeError, TypeError) as e:
        if verbose:
            print(f"  [pellet] In-place path extension failed ({e}); "
                  "creating new System object")
        existing_path = list(integrated_sys.path)
        existing_path.extend(_pellet_unit_order)
        integrated_sys_pellet = bst.System(
            'Integrated_system_pellet',
            path = tuple(existing_path),
        )
        _used_new_system = True

    # ------------------------------------------------------------------
    # 5b. If we created a new system, we MUST re-register the TEA.
    # ------------------------------------------------------------------
    if _used_new_system:
        try:
            tea._system = integrated_sys_pellet
            integrated_sys_pellet._TEA = tea
            if verbose:
                print("  [pellet] TEA re-registered on new System")
        except Exception as e:
            if verbose:
                print(f"  [pellet] WARNING: TEA reconnection failed: {e}")
    else:
        if verbose:
            _tea_ok = (getattr(integrated_sys_pellet, '_TEA', None) is tea)
            print(f"  [pellet] TEA link intact on original system: {_tea_ok}")

    # ------------------------------------------------------------------
    # 6. Simulate pellet units individually in sequence.
    #    The baseline system is already simulated — we do NOT re-run it.
    #    We just push the press cake mass through the pellet train.
    #    Two passes to converge the 3% fines recycle.
    # ------------------------------------------------------------------
    if verbose:
        print("  [pellet] Simulating pellet train units individually...")
    _sim_errors = []
    for _pass in range(2):   # 2 passes to converge fines recycle
        for u in _pellet_unit_order:
            try:
                u.simulate()
            except Exception as e:
                if _pass == 1:   # Only log errors on the final pass
                    _sim_errors.append((u.ID, str(e)))
    if _sim_errors:
        if verbose:
            print(f"  [pellet] WARNING: {len(_sim_errors)} unit(s) failed "
                  f"to simulate on final pass:")
            for uid, err in _sim_errors:
                print(f"           {uid}: {err}")
    else:
        if verbose:
            print("  [pellet] All pellet units simulated successfully (2 passes)")

    # ------------------------------------------------------------------
    # 6b. Invalidate ALL system caches so BioSTEAM recomputes from the
    #     updated _path on the next property access.
    #
    #     BioSTEAM System properties (products, units, cost_units, streams,
    #     feeds) are lazily cached. After _path is extended, old caches are
    #     stale and must be cleared. Manually patching _products/_units/_feeds
    #     creates an inconsistent intermediate state that is wiped when
    #     _delete_path_cache() runs inside tea.solve_price() → system.simulate(),
    #     causing pellet revenue and CAPEX to vanish from the TEA computation.
    #     A full cache clear guarantees pellet_bagged and pellet units appear
    #     in fresh recomputes driven by the structural _path.
    # ------------------------------------------------------------------
    _CACHE_ATTRS = ('_products', '_streams', '_units', '_unit_set',
                    '_cost_units', '_feeds', '_subsystems', '_unit_path')

    def _clear_all_caches(sys_obj):
        for attr in _CACHE_ATTRS:
            if hasattr(sys_obj, attr):
                delattr(sys_obj, attr)
        for item in getattr(sys_obj, '_path', ()):
            if isinstance(item, bst.System):
                _clear_all_caches(item)

    _clear_all_caches(integrated_sys_pellet)

    if verbose:
        print("  [pellet] System caches invalidated — will recompute from updated _path")

    # pellet_bagged has source=Bagging (not None) and sink=None, so it
    # appears in system.products automatically on fresh recompute.
    pellet_bagged = pellet_streams['pellet_bagged']
    assert pellet_bagged.source is not None, (
        "pellet_bagged.source is None — Bagging unit not properly connected")
    assert pellet_bagged.sink is None, (
        "pellet_bagged.sink is not None — stream is consumed by another unit")

    # Trigger fresh recompute and verify
    try:
        prods = integrated_sys_pellet.products
        _in_prods = pellet_bagged in prods
        if verbose:
            print(f"  [pellet] pellet_bagged in system.products (fresh): {_in_prods}")
            if not _in_prods:
                print(f"           system.products IDs: {[s.ID for s in prods]}")
                raise RuntimeError(
                    "pellet_bagged not in system.products after cache invalidation — "
                    "check that Bagging unit is in integrated_sys._path")
    except RuntimeError:
        raise
    except Exception as e:
        if verbose:
            print(f"  [pellet] Could not verify system.products: {e}")

    # Re-assert TEA links after simulate (belt-and-suspenders)
    try:
        tea._system = integrated_sys_pellet
        integrated_sys_pellet._TEA = tea
    except Exception:
        pass

    # Verify TEA is connected and TCI is non-zero
    try:
        _tci_check = tea.TCI
        if verbose:
            print(f"  [pellet] TEA verification — TCI = ${_tci_check/1e6:.1f} MM")
    except Exception as e:
        if verbose:
            print(f"  [pellet] WARNING: TEA verification failed: {e}")

    # FIXED: this previously printed estimate_natural_gas_demand()'s
    # result (from pellet_train.py) unlabeled, right next to real
    # simulation output -- reading as the actual NG consumption when it
    # is not. Report BOTH numbers, clearly labeled.
    # CORRECTED 2026-10-19: the "ACTUAL" value below is read HERE, at the
    # pellet stage, BEFORE the Tier A/B splices. It was 0.0 kg/hr at this
    # point, but in the final solved Scenario II system the boiler draws
    # makeup natural gas (4,586 kg/hr in the 2026-10-19 runs), so the old
    # wording ("post-simulation", "matches Kubis ... eliminates natural
    # gas") was misleading. The final value is printed in the BASELINE
    # REPORT of ethanol_only_mesp_cornstover_kubis_wwt_fork.py.
    try:
        ng_flow, ng_cost = estimate_natural_gas_demand(pellet_feed_mixer.outs[0])
        real_ng_stream = FE.BT.ins[3] if len(FE.BT.ins) > 3 else None
        real_ng_flow = real_ng_stream.F_mass if real_ng_stream is not None else None
        real_ng_cost = (
            real_ng_flow * (FE.BT.natural_gas_price or 0.0) * 8410
            if real_ng_flow is not None else None
        )
        if verbose:
            print(f"  [pellet] NG makeup HEURISTIC (diverted-lignin heat-value "
                  f"estimate, NOT the real simulated draw): "
                  f"{ng_flow:.1f} kg/hr -> ${ng_cost/1e6:.2f}M/yr")
            if real_ng_flow is not None:
                print(f"  [pellet] NG makeup at PELLET STAGE (simulated BT.ins "
                      f"natural_gas, BEFORE Tier A/B -- NOT the final value): "
                      f"{real_ng_flow:.1f} kg/hr -> "
                      f"${(real_ng_cost or 0.0)/1e6:.2f}M/yr")
            else:
                print("  [pellet] Could not read BT.ins[3] for the actual "
                      "value -- see check_natural_gas_wiring.py for a "
                      "direct check.")
    except Exception:
        pass

    # Log pellet production rate
    try:
        pellet_kg_hr   = pellet_streams['pellet_bagged'].F_mass
        pellet_mg_yr   = pellet_kg_hr * 8410 / 1e3        # Mg/yr (kg/1e3 = metric tons)
        pellet_rev_myr = pellet_kg_hr * pellet_price * 8410 / 1e6  # MM$/yr
        if verbose:
            print(f"  [pellet] Pellet production: {pellet_kg_hr:,.0f} kg/hr "
                  f"= {pellet_mg_yr:,.0f} Mg/yr")
            print(f"  [pellet] Pellet revenue:    ${pellet_rev_myr:.2f}M/yr "
                  f"at ${pellet_price:.3f}/kg")
    except Exception:
        pass

    # ------------------------------------------------------------------
    # 7. Return updated result dict
    # ------------------------------------------------------------------
    result = dict(biorefinery_result)   # shallow copy — preserves all keys
    result.update(dict(
        sys            = integrated_sys_pellet,
        tea            = tea,               # TEA object references integrated_sys_pellet
        SAF_stream     = SAF_stream,
        pellet_units   = pellet_units,
        pellet_streams = pellet_streams,
        pellet_mixer   = pellet_feed_mixer,
        pellet_price   = pellet_price,
    ))
    return result


# ---------------------------------------------------------------------------
# Breakeven sweep helper
# ---------------------------------------------------------------------------

def pellet_breakeven_sweep(
    biorefinery_result: dict,
    prices: list = None,
    saf_density_kggal: float = 2.858,
    verbose: bool = False,
) -> 'pd.DataFrame':
    """
    Sweep pellet price and return MSSP at each price point.

    Designed for the Dr. Shi meeting deliverable: find the pellet price
    below which biomass-to-jet fuel becomes unprofitable relative to the
    no-pellet baseline.

    Strategy: build the pellet train ONCE via apply_pellet_scenario at
    the first price point, then for each subsequent price just update the
    pellet stream price and re-solve MSSP. This avoids rebuilding units
    on every iteration (no registry replacement warnings, much faster).

    Parameters
    ----------
    biorefinery_result : dict
        Result from build_integrated_biorefinery(). The baseline (no-pellet)
        MSSP_gal is read from biorefinery_result['MSSP_gal'].
    prices : list of float
        Pellet prices to sweep in $/kg. Default: 0.05 to 0.40 in 20 steps.
    saf_density_kggal : float
        SAF density in kg/gal for MSSP unit conversion.
    verbose : bool
        Print progress.

    Returns
    -------
    pd.DataFrame with columns:
        pellet_price_per_kg, pellet_price_per_Mg,
        MSSP_gal, delta_MSSP_vs_baseline,
        pellet_revenue_MM_yr
    """
    import numpy as np
    import pandas as pd

    if prices is None:
        prices = list(np.linspace(0.05, 0.40, 20))

    baseline_mssp = biorefinery_result.get('MSSP_gal', None)

    # ------------------------------------------------------------------
    # Build the pellet scenario ONCE at the first price point
    # ------------------------------------------------------------------
    first_price = prices[0]
    if verbose:
        print(f"  Building pellet scenario at first price ${first_price:.3f}/kg ...")
    try:
        r = apply_pellet_scenario(
            biorefinery_result, pellet_price=first_price, verbose=verbose
        )
    except Exception as e:
        print(f"  FATAL: apply_pellet_scenario failed: {e}")
        # Return all-NaN dataframe
        return pd.DataFrame({
            'pellet_price_per_kg':    prices,
            'pellet_price_per_Mg':    [p * 1000 for p in prices],
            'MSSP_gal':               [float('nan')] * len(prices),
            'delta_MSSP_vs_baseline': [float('nan')] * len(prices),
            'pellet_revenue_MM_yr':   [float('nan')] * len(prices),
        })

    tea        = r['tea']
    SAF_stream = r['SAF_stream']
    pellet_streams = r['pellet_streams']

    # Get pellet mass flow (constant across the sweep — only price changes)
    try:
        plt_kg_hr = pellet_streams['pellet_bagged'].F_mass
    except Exception:
        plt_kg_hr = float('nan')

    # ------------------------------------------------------------------
    # Sweep: just update price and re-solve
    # ------------------------------------------------------------------
    rows = []
    for p in prices:
        if verbose:
            print(f"  Sweeping pellet_price = ${p:.3f}/kg ...")
        try:
            set_pellet_price(pellet_streams, price=p)
            MSSP_kg  = tea.solve_price(SAF_stream)
            if MSSP_kg is None:
                raise ValueError("solve_price returned None")
            MSSP_gal = MSSP_kg * saf_density_kggal

            plt_rev = plt_kg_hr * p * 8410 / 1e6   # MM$/yr

            rows.append({
                'pellet_price_per_kg':       p,
                'pellet_price_per_Mg':       p * 1000,
                'MSSP_gal':                  MSSP_gal,
                'delta_MSSP_vs_baseline':    (MSSP_gal - baseline_mssp
                                              if baseline_mssp else float('nan')),
                'pellet_revenue_MM_yr':      plt_rev,
            })
        except Exception as e:
            print(f"  WARNING: sweep at ${p:.3f}/kg failed: {e}")
            rows.append({
                'pellet_price_per_kg':    p,
                'pellet_price_per_Mg':    p * 1000,
                'MSSP_gal':               float('nan'),
                'delta_MSSP_vs_baseline': float('nan'),
                'pellet_revenue_MM_yr':   float('nan'),
            })

    df = pd.DataFrame(rows)
    return df
