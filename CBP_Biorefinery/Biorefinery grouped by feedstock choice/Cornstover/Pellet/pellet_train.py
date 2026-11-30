"""
pellet_train.py
---------------
Standalone BioSTEAM module defining all unit operations for the lignin
pellet co-product train, following Lynd et al. 2017 (Scenario 2 / Case 4)
and Sultana et al. 2010 equipment costs.

Unit sequence:
    press_cake_inlet
        └─► DrumDryer (D_PLT1)
                └─► Grinder (U_PLT1)  ◄─── fines recycle from Screen
                        └─► HammerMill (U_PLT2)
                                └─► PelletMill (U_PLT3)
                                        └─► PelletCooler (U_PLT4)
                                                └─► Screen (U_PLT5)
                                                        ├─► [fines → recycle to Grinder]
                                                        └─► Bagging (U_PLT6)
                                                                └─► pellet_product (price set externally)

Boiler note (Lynd Case 4):
    When this pellet train is active, the press cake stream is diverted
    away from the solids boiler. The boiler must be replaced with a
    gas-fired unit (Matche.com basis, ~$7.527M purchase cost at 296,265
    kg/hr steam, n=0.6) and natural gas purchased to cover process heat.
    See `gas_boiler_purchase_cost()` helper below.

Usage in integration script:
    from pellet_train import (
        create_pellet_train,
        connect_pellet_train,
        set_pellet_price,
        PELLET_PRICE_2014,
        gas_boiler_purchase_cost,
    )

    units, streams = create_pellet_train()
    connect_pellet_train(units, streams, press_cake_stream=cbp_sys.S401-0)
    set_pellet_price(streams, price=PELLET_PRICE_2014)

References:
    Lynd et al. 2017, SI Table S.2 / Case4_advanced_case.xlsm CAPEX sheet
    Sultana et al. 2010, Bioresour. Technol. 101:5609-5621
    Sieder et al. (Screener/shaker heuristic)
    Notebook: Advanced_4_Inflation_adjusted_Feedstock_Integrated.ipynb
"""

import math
import warnings
import biosteam as bst
from biosteam.units.decorators import cost

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# CE indices
_CE_2008 = 575.4   # Sultana 2010 equipment quoted ~2008 (CEPCI 575.4 used in notebook)
_CE_2014 = 576.1   # Lynd 2017 analysis year

# Sultana 2010 basis: 5 parallel trains × 6,000 kg/hr each = 30,000 kg/hr total
# Each train scales individually; N parameter handles parallelism.
_SULTANA_BASIS_KG_HR = 6000   # kg/hr per train

# Pellet price from Lynd 2017 (Argus biomass market report, 2014$)
PELLET_PRICE_2014 = 0.18        # $/kg  (= $180/Mg)

# Lynd Case 4 gas boiler basis (Matche.com, 2014$)
_GAS_BOILER_BASE_COST    = 7527400   # $ purchase cost
_GAS_BOILER_BASE_FLOW    = 296265     # kg/hr steam (stream 142 in Lynd)
_GAS_BOILER_INSTALL_FAC  = 1.8
_GAS_BOILER_N            = 0.6

# Seider heuristic screener: cost = 18300 * (F_Mg_hr / 6)^0.6
# where F_Mg_hr is flow in Mg/hr (metric tons/hr)
_SCREEN_SEIDER_BASE_COST = 18300
_SCREEN_SEIDER_N         = 0.6
_SCREEN_SEIDER_BASE_FLOW = 6.0     # Mg/hr
_SCREEN_FINES_SPLIT      = 0.03    # 3% fines recycle (97% product to bagging)
_SCREEN_KW               = 5.0

# ---------------------------------------------------------------------------
# Unit class definitions
# ---------------------------------------------------------------------------

# --- Grinder (pre-pellet size reduction, recycles screen fines) ---
@cost('Flow rate', units='kg/hr',
      cost=650000, CE=_CE_2008, n=0.89,
      S=_SULTANA_BASIS_KG_HR, kW=112, BM=1.56, lifetime=30)
class Grinder(bst.Unit):
    """
    Pre-pellet grinder. Accepts dried press cake (inlet 0) and screen
    fines recycle (inlet 1). Passes combined mass to outlet.

    Cost basis: Sultana et al. 2010, notebook Cell 25.
    """
    _N_ins = 2
    _N_outs = 1
    _ins_size_is_fixed = False

    def _run(self):
        feed, fines = self.ins
        out = self.outs[0]
        out.mix_from([feed, fines])


# --- Hammer mill (secondary size reduction) ---
@cost('Flow rate', units='kg/hr',
      cost=150000, CE=_CE_2008, n=0.6,
      S=_SULTANA_BASIS_KG_HR, kW=75, BM=1.56, lifetime=30)
class HammerMill(bst.Unit):
    """
    Secondary hammer mill for fine grinding prior to pelletization.
    Cost basis: Sultana et al. 2010, notebook Cell 26.
    """
    _N_ins = 1
    _N_outs = 1


# --- Pellet mill ---
@cost('Flow rate', units='kg/hr',
      cost=350000, CE=_CE_2008, n=0.85,
      S=_SULTANA_BASIS_KG_HR, kW=300, BM=1.56, lifetime=30)
class PelletMill(bst.Unit):
    """
    Pellet mill (ring-die or flat-die type).
    Cost basis: Sultana et al. 2010, notebook Cell 28.

    Note: Lynd CAPEX sheet uses $1,750,000 per train at 6,000 kg/hr,
    installation factor 3.0, scaled linearly (n=1) because Sultana
    provides discrete train costs rather than a continuous correlation.
    The @cost decorator here uses n=0.85 (notebook approximation) which
    gives consistent results within ±5% of the Lynd Excel at plant scale.
    """
    _N_ins = 1
    _N_outs = 1


# --- Pellet cooler ---
@cost('Flow rate', units='kg/hr',
      cost=170000, CE=_CE_2008, n=0.58,
      S=_SULTANA_BASIS_KG_HR, kW=5, BM=1.56, lifetime=30)
class PelletCooler(bst.Unit):
    """
    Counter-flow pellet cooler. Reduces pellet temperature before
    screening and bagging.
    Cost basis: Sultana et al. 2010 ($850,000/train at basis scale
    in Lynd Excel; notebook Cell 29 uses $170k purchase with n=0.58).
    """
    _N_ins = 1
    _N_outs = 1


# --- Bagging system ---
@cost('Flow rate', units='kg/hr',
      cost=450000, CE=_CE_2008, n=0.63,
      S=_SULTANA_BASIS_KG_HR, kW=40, BM=1.56, lifetime=30)
class Bagging(bst.Unit):
    """
    Automated pellet bagging and palletizing system.
    Cost basis: Sultana et al. 2010, notebook Cell 30.

    Note: Lynd Excel uses $2,250,000/train (installation factor 3.0),
    which captures the full integrated conveyor + bagger + palletizer.
    Notebook value ($450k) is the bare purchase cost component only.
    """
    _N_ins = 1
    _N_outs = 1


# ---------------------------------------------------------------------------
# Screen — uses Seider heuristic rather than @cost decorator because cost
# depends on flow at runtime (not a fixed basis scaling).
# ---------------------------------------------------------------------------

class PelletScreen(bst.Unit):
    """
    Vibrating screen/shaker separating on-spec pellets (outlet 0) from
    fines (outlet 1, recycled to Grinder).

    Cost: Seider heuristic — 18,300 * (F [Mg/hr] / 6)^0.6
    Split: 97% product, 3% fines recycle (notebook Cell 32).
    Power: 5 kW (notebook Cell 32).

    References: Sieder heuristics; notebook Cell 32.
    """
    _N_ins = 1
    _N_outs = 2   # [0] = product pellets, [1] = fines recycle
    _ins_size_is_fixed = False

    #: Bare-module factor for the screen (consistent with other Sultana units)
    F_BM = {'Screen': 1.56}

    #: Fraction of inlet that passes as on-spec product
    product_split: float = 1.0 - _SCREEN_FINES_SPLIT

    def _run(self):
        feed = self.ins[0]
        product, fines = self.outs
        product.copy_like(feed)
        product.mol *= self.product_split
        fines.copy_like(feed)
        fines.mol *= (1.0 - self.product_split)

    def _design(self):
        F_Mg_hr = self.ins[0].F_mass / 1000  # kg/hr → Mg/hr
        cost_val = (_SCREEN_SEIDER_BASE_COST
                    * (F_Mg_hr / _SCREEN_SEIDER_BASE_FLOW)
                    ** _SCREEN_SEIDER_N)
        self.purchase_costs['Screen'] = cost_val
        self.baseline_purchase_costs['Screen'] = cost_val
        self.equipment_lifetime = 30

    def _cost(self):
        self.add_power_utility(_SCREEN_KW)


# ---------------------------------------------------------------------------
# DrumDryer wrapper
# ---------------------------------------------------------------------------
# BioSTEAM's built-in bst.DrumDryer is used directly, but we override the
# cost item parameters to match the Sultana/Lynd basis rather than the
# BioSTEAM default. The override is applied inside create_pellet_train().
#
# Lynd Excel: Dryer — $2,150,000/train, n=1 (linear), inst. factor 3.0
# Notebook Cell 24: purchase cost $430,000, n=0.6, CE=575.4, kW=120
# We use the notebook parameterization (continuous correlation) as it
# is more appropriate for BioSTEAM's scaling engine.

_DRYER_BASE_COST   = 430_000
_DRYER_BASE_FLOW   = _SULTANA_BASIS_KG_HR   # 6,000 kg/hr
_DRYER_N           = 0.6
_DRYER_KW          = 120.0
_DRYER_MOISTURE    = 0.10   # target outlet moisture content (wt fraction)
_DRYER_SPLIT       = 0.05   # fine particulate split to hot air (loss fraction)
# FLAG 2026-11-19: NO REFERENCE found for this 0.05 (only "notebook"); Sultana
# et al. 2010 is not cited for it. It applies to EVERY component (water and
# solids alike). Kubis-aligned runs replace it with KUBIS_DRYER_SPLIT_TO_VAPOR
# (no solids lost); runs with kubis_pellet_alignment=False still use it.


# ---------------------------------------------------------------------------
# Factory function
# ---------------------------------------------------------------------------

def create_pellet_train(ID_prefix='PLT'):
    """
    Instantiate all pellet train units and streams.

    Parameters
    ----------
    ID_prefix : str
        Prefix for unit and stream IDs (default 'PLT'). Change this if
        running multiple feedstock scenarios simultaneously to avoid
        flowsheet ID conflicts.

    Returns
    -------
    units : dict
        Keyed by descriptive name:
            'dryer', 'grinder', 'hammer_mill', 'pellet_mill',
            'pellet_cooler', 'screen', 'bagging'
    streams : dict
        Keyed by descriptive name:
            'dried_solids', 'ground_solids', 'fine_solids',
            'pellet_hot', 'pellet_cool', 'fines_recycle', 'pellet_product'
        Note: 'press_cake_inlet' is NOT created here — it must be
        supplied by the parent biorefinery (see connect_pellet_train).
    """
    p = ID_prefix

    # --- Streams (internal to train) ---
    dried_solids   = bst.Stream(f'{p}_dried_solids')
    ground_solids  = bst.Stream(f'{p}_ground_solids')
    fine_solids    = bst.Stream(f'{p}_fine_solids')
    pellet_hot     = bst.Stream(f'{p}_pellet_hot')
    pellet_cool    = bst.Stream(f'{p}_pellet_cool')
    fines_recycle  = bst.Stream(f'{p}_fines_recycle')
    pellet_product = bst.Stream(f'{p}_pellet_product',
                                price=0.0)  # intermediate stream; price lives on pellet_bagged only

    # Dryer auxiliary streams (air + NG are consumed, not tracked as products)
    dryer_air   = bst.Stream(f'{p}_dryer_air')
    natural_gas = bst.Stream(f'{p}_dryer_natural_gas')
    hot_air_out = bst.Stream(f'{p}_dryer_hot_air')
    emissions   = bst.Stream(f'{p}_dryer_emissions')

    # --- Units ---
    dryer = bst.DrumDryer(
        f'D_{p}1',
        ins=['PLACEHOLDER', dryer_air, natural_gas],
        outs=[dried_solids, hot_air_out, emissions],
        moisture_content=_DRYER_MOISTURE,
        split=_DRYER_SPLIT,
    )
    # Override BioSTEAM default DrumDryer cost to Sultana/Lynd basis
    dryer.cost_items['Drum dryer'].cost = _DRYER_BASE_COST
    dryer.cost_items['Drum dryer'].S    = _DRYER_BASE_FLOW
    dryer.cost_items['Drum dryer'].CE   = _CE_2008
    dryer.cost_items['Drum dryer'].n    = _DRYER_N
    dryer.cost_items['Drum dryer'].kW   = _DRYER_KW
    dryer.cost_items['Drum dryer'].ub   = 1e5   # upper bound guard

    grinder = Grinder(
        f'U_{p}1',
        ins=[dried_solids, fines_recycle],
        outs=[ground_solids],
    )
    hammer_mill = HammerMill(
        f'U_{p}2',
        ins=[ground_solids],
        outs=[fine_solids],
    )
    pellet_mill = PelletMill(
        f'U_{p}3',
        ins=[fine_solids],
        outs=[pellet_hot],
    )
    pellet_cooler = PelletCooler(
        f'U_{p}4',
        ins=[pellet_hot],
        outs=[pellet_cool],
    )
    screen = PelletScreen(
        f'U_{p}5',
        ins=[pellet_cool],
        outs=[pellet_product, fines_recycle],
        # Note: outs[0] = on-spec product, outs[1] = fines back to grinder
        # The fines_recycle stream is shared with grinder.ins[1] above —
        # BioSTEAM resolves the loop automatically during system creation.
    )
    bagging = Bagging(
        f'U_{p}6',
        ins=[pellet_product],
        outs=[bst.Stream(f'{p}_pellet_bagged', price=PELLET_PRICE_2014)],
    )

    units = {
        'dryer':        dryer,
        'grinder':      grinder,
        'hammer_mill':  hammer_mill,
        'pellet_mill':  pellet_mill,
        'pellet_cooler': pellet_cooler,
        'screen':       screen,
        'bagging':      bagging,
    }
    streams = {
        'dried_solids':   dried_solids,
        'ground_solids':  ground_solids,
        'fine_solids':    fine_solids,
        'pellet_hot':     pellet_hot,
        'pellet_cool':    pellet_cool,
        'fines_recycle':  fines_recycle,
        'pellet_product': pellet_product,
        'pellet_bagged':  bagging.outs[0],
        'dryer_natural_gas': natural_gas,
    }
    return units, streams


# ---------------------------------------------------------------------------
# Connection helper
# ---------------------------------------------------------------------------

def connect_pellet_train(units, press_cake_stream):
    """
    Wire the pellet train dryer inlet to the press cake stream from the
    parent biorefinery.

    Parameters
    ----------
    units : dict
        The dict returned by create_pellet_train().
    press_cake_stream : bst.Stream
        The wet press cake outlet from the parent system — typically
        the solids outlet of the pressure filter or AD centrifuge
        (e.g. cbp_sys.S401-0 or cbp_sys.F401-0 depending on your
        flowsheet). This stream is redirected here instead of the BT.

    Notes
    -----
    After calling this, you must also:
      1. Disconnect press_cake_stream from the boiler feed.
      2. Swap BT boiler cost to gas boiler basis (see gas_boiler_purchase_cost).
      3. Add a natural gas inlet stream to BT for process heat makeup.
    """
    units['dryer'].ins[0] = press_cake_stream


# ---------------------------------------------------------------------------
# Pellet price setter (convenience for scenario analysis)
# ---------------------------------------------------------------------------

def set_pellet_price(streams, price):
    """
    Set the pellet product price for TEA.

    Parameters
    ----------
    streams : dict
        The dict returned by create_pellet_train().
    price : float
        Price in $/kg. Lynd 2017 basis: 0.18 $/kg ($180/Mg).
        For breakeven analysis, sweep this parameter.
    """
    streams['pellet_bagged'].price = price


# ---------------------------------------------------------------------------
# Gas boiler CAPEX helper (Lynd Case 4 / Matche.com basis)
# ---------------------------------------------------------------------------

def gas_boiler_purchase_cost(steam_flow_kg_hr):
    """
    Estimate gas boiler purchase cost scaled from Lynd 2017 Matche.com basis.

    Parameters
    ----------
    steam_flow_kg_hr : float
        Steam generation rate of your boiler in kg/hr. Pull this from
        BT.outs (steam outlet) after a baseline simulation.

    Returns
    -------
    float
        Scaled purchase cost in 2014 USD.

    Notes
    -----
    Lynd Case 4 CAPEX sheet:
        Base cost  = $7,527,400 (purchase)
        Base scale = 296,265 kg/hr steam
        n          = 0.6
        CE year    = 2014 (576.1)
        Install factor = 1.8

    To apply in integration script:
        new_cost = gas_boiler_purchase_cost(BT.outs[0].F_mass)
        BT.cost_items['Boiler'].cost = new_cost
        BT.cost_items['Boiler'].S    = steam_flow_kg_hr
        BT.cost_items['Boiler'].n    = 0.6
        BT.cost_items['Boiler'].CE   = 576.1
    """
    return (_GAS_BOILER_BASE_COST
            * (steam_flow_kg_hr / _GAS_BOILER_BASE_FLOW)
            ** _GAS_BOILER_N)


# ---------------------------------------------------------------------------
# Kubis & Lynd (2023) pellet alignment -- ADDED 2026-10-20, approved by Kay Glass
# ---------------------------------------------------------------------------
# Kay's decision (2026-10-20): align the pellet train with Kubis & Lynd 2023
# Scenario II on (a) capital, using Kubis's per-train basis, and (b) pellet
# moisture. Sources, all TEA_Economics_6.22.23.xlsm 'CAPEX' rows 101-107 unless
# stated:
#   * one train per 6,000 kg/hr of dryer-feed solids, trains = ROUNDUP(D/C)
#     (C101:C107 'Base Scale' = 6000; D101:D107 = 'SOLIDS(substream)' flow;
#     G101:G107 = ROUNDUP(D/C,0));
#   * purchase cost per train (2008$, Sultana et al. 2010 via Lynd et al. 2017),
#     I101:I107 = per-train cost x trains, n = 1 (H101:H107);
#   * installation factor 3.0 (K101:K107); CEPCI base 575.4 (O101:O107).
# Kubis's list has a feeder and "conveyor, tanks, etc." and no grinder or hammer
# mill. Here the feeder is booked on the pellet mill and the conveyors/tanks on
# the bagging unit (placement does not change the TEA total); the grinder and
# hammer mill keep their power but carry no capital.
# Dryer power: the DrumDryer cost item is on 'Peripheral drum area' (m2), so
# the 6,000 kg/hr Sultana reference set on it (create_pellet_train) scaled the
# 120 kW/train figure by m2/(kg/hr). On the per-train basis the dryer draws
# 120 kW x trains (Sultana et al. 2010 Table 4, p.5614, _DRYER_KW above).
# Moisture: Kubis's Scenario II pellet "mass liquid fraction",
# TEA_Mastersheet_6.22.23.xlsx Mastersheet!E76 = 0.117650521985904. Kubis's
# figure counts all liquid in the pellet (his FEED table lists extractives in
# the mixed/liquid phase, Fermentors!B40:C43); the DrumDryer moisture_content is
# the water mass fraction. In the 2026-10-19 run the pellets also carried about
# 0.03 kg/kg of dissolved organics and urea (extractives ~437, urea ~137, lactic
# acid ~64 kg/hr in 28,505 kg/hr), so on Kubis's liquid basis this setting gives
# roughly 0.15, not 0.118. Basis choice left to Kay (2026-10-20).
# Number of trains: counted on all non-water mass of the dryer feed; Kubis
# counts his Aspen solids substream (D101 = 27,155 kg/hr vs 27,003 kg/hr in the
# 2026-10-19 run; both give 5 trains, but the 30,000 kg/hr boundary can differ
# by about the dissolved-organics flow).
# Replaces Sultana's 0.10 (_DRYER_MOISTURE) for Kubis-aligned runs.
# NOTE 2026-11-19: the urea / dissolved-organics figures above are from the
# 2026-10-19 run, before the Kubis dryer split (KUBIS_DRYER_SPLIT_TO_VAPOR) sent
# ~44% of the urea and most of the acetic acid to the dryer vapor; rerun to update.

KUBIS_PELLET_TRAIN_BASIS_KG_HR = 6000.0     # CAPEX!C101:C107
KUBIS_PELLET_INSTALL_FACTOR = 3.0           # CAPEX!K101:K107
KUBIS_PELLET_CE_BASE = 575.4                # CAPEX!O101:O107 (2008$)
KUBIS_PELLET_LIQUID_FRACTION = 0.117650521985904   # Mastersheet!E76 (Scenario II)
# CHANGED 2026-11-19 (Kay Glass): the dryer now targets Kubis's pellet WATER mass
# fraction, the quantity DrumDryer.moisture_content sets. Source: Kubis et al
# stream summary from Aspen - scenario 2.xlsx, 'Material', stream PELLETS:
# H2O 3,158.7239 / total 32,301.4476 kg/hr = 0.0977889. (Mastersheet!E76, his
# 'mass liquid fraction', also counts dissolved organics; kept for reference.)
KUBIS_PELLET_WATER_FRACTION = 0.09778892699672442   # Aspen PELLETS H2O / total

# Dryer split to the vapor/hot-gas outlet (ADDED 2026-11-19, Kay Glass: "Please
# match kubis"). Source: Kubis et al stream summary from Aspen - scenario 2.xlsx,
# 'Material'. Kubis's superheated-steam dryer DRY sits in a steam recycle loop
# (DRY -> 134 -> B1 -> STR2 -> ... -> B13 -> STR24 -> M3 -> 130 -> DRY), so its
# block inlet 130 = fresh cake SOLIDS + sludge 623 + recycle steam STR24. The
# fractions below are NET across that loop on the fresh feed (SOLIDS + 623 ->
# PELLETS), which is the right basis for this once-through DrumDryer; per pass
# across block DRY alone (1 - PELLETS/130) the values differ (0.998862,
# 0.980455, 0.437290 for ethanol, AACID, LACID). Every non-volatile component
# of the fresh feed leaves in PELLETS (cellulose, lignin, ash, protein, cells,
# extractives, sugars: in = out to <0.01 kg/hr), so no solids are lost.
# Fraction of the fresh feed to vapor = 1 - PELLETS / (SOLIDS + 623):
#   ETHANOL 1 - 0.034022/6.488191  = 0.994756
#   AACID   1 - 12.4789/147.8021   = 0.915570
#   LACID   1 - 77.9775/91.0751    = 0.143811
#   UREA    1 - 0.065663/0.117159  = 0.439544  (FLAG: defined on only 0.12 kg/hr
#           of urea in Kubis; the model's pellets carried ~137 kg/hr urea)
#   CO2, O2, N2, CH4: > 0.99998 of the feed leaves -> 1.0
# Components not listed split 0 (stay in the pellets). Water is listed nowhere
# here: the dryer's moisture_content sets it. Volatiles Kubis does not form
# (furfural, HMF) are not listed: with cbp_reactor match_kubis_solubilization
# =True none are formed; with it False they would stay in the pellets.
KUBIS_DRYER_SPLIT_TO_VAPOR = {
    'Ethanol':    0.994756,
    'AceticAcid': 0.915570,
    'LacticAcid': 0.143811,
    'Urea':       0.439544,
    'CO2':        1.0,
    'O2':         1.0,
    'N2':         1.0,
    'CH4':        1.0,
}
#: Per-train purchase cost (2008$) by pellet-train unit key, CAPEX!I101:I107.
KUBIS_PELLET_PER_TRAIN_COST = {
    'dryer':         (('Dryer', 430_000.),),                                # I101 = 430000*G101
    'pellet_mill':   (('Pellet mill', 350_000.), ('Feeder', 44_700.)),      # I103, I102
    'pellet_cooler': (('Pellet cooler', 170_000.),),                         # I104
    'screen':        (('Screener/shaker', 18_300.),),                        # I105
    'bagging':       (('Bagging system', 450_000.),
                      ('Conveyor, tanks, etc.', 113_000.)),                  # I106, I107
    'grinder':       (),
    'hammer_mill':   (),
}


def kubis_pellet_trains(dryer):
    """Number of 6,000 kg/hr pellet trains for the dryer's current feed, on
    Kubis's basis (dry solids of the dryer feed; ROUNDUP)."""
    feed = dryer.ins[0]
    dry = feed.F_mass - feed.imass['Water']
    if dry <= 0.:
        return 0
    return int(math.ceil(dry / KUBIS_PELLET_TRAIN_BASIS_KG_HR - 1e-9))


class _KubisPerTrainCostMixin:
    """Replaces a pellet unit's capital with Kubis's per-train items; keeps the
    unit's own power (except the dryer, see module notes)."""
    _kubis_items = ()
    _kubis_is_dryer = False

    def _cost(self):
        super()._cost()   # library / decorator cost; keeps the power it adds
        for d in (self.baseline_purchase_costs, self.purchase_costs, self.installed_costs):
            d.clear()
        n = kubis_pellet_trains(self._kubis_dryer)
        self.design_results['Kubis pellet trains'] = n
        f_CE = bst.CE / KUBIS_PELLET_CE_BASE
        for name, per_train in self._kubis_items:
            self.baseline_purchase_costs[name] = n * per_train * f_CE
            self.F_BM[name] = KUBIS_PELLET_INSTALL_FACTOR
        if self._kubis_is_dryer:
            self.power_utility.consumption = n * _DRYER_KW
            self.power_utility.production = 0.


_KUBIS_CLASSES = {}


def apply_kubis_pellet_alignment(units, liquid_fraction=KUBIS_PELLET_WATER_FRACTION):
    """
    Put the pellet train (the dict from create_pellet_train) on Kubis & Lynd
    2023's per-train capital basis, pellet moisture and dryer split (no solids
    lost; see the notes above). ``liquid_fraction`` is the pellet water mass
    fraction (default KUBIS_PELLET_WATER_FRACTION since 2026-11-19; the name is
    kept so existing callers still work).
    Idempotent. Returns a small report dict.
    """
    missing = set(KUBIS_PELLET_PER_TRAIN_COST) - set(units)
    if missing:
        raise KeyError(f'pellet train is missing units {sorted(missing)}')
    dryer = units['dryer']
    for key, items in KUBIS_PELLET_PER_TRAIN_COST.items():
        u = units[key]
        cls = type(u)
        if not issubclass(cls, _KubisPerTrainCostMixin):
            new_cls = _KUBIS_CLASSES.get((cls, key))
            if new_cls is None:
                new_cls = type(f'KubisPerTrain{cls.__name__}', (_KubisPerTrainCostMixin, cls),
                               {'_kubis_items': items, '_kubis_is_dryer': key == 'dryer',
                                'line': cls.line, 'ticket_name': cls.ticket_name,
                                '_units': {**getattr(cls, '_units', {}), 'Kubis pellet trains': ''}})
                _KUBIS_CLASSES[(cls, key)] = new_cls
            u.__class__ = new_cls
        u._kubis_dryer = dryer
    dryer.moisture_content = liquid_fraction
    # Kubis dryer split (2026-11-19): replaces the scalar _DRYER_SPLIT set in
    # create_pellet_train. Same call DrumDryer._init makes
    # (biosteam 2.44.3 units/drying.py: self._isplit = self.chemicals.isplit(split));
    # a dict gives 0 for every unlisted chemical (thermosteam 0.42.2
    # _chemicals.py CompiledChemicals.isplit).
    IDs = set(dryer.chemicals.IDs)
    split = {i: x for i, x in KUBIS_DRYER_SPLIT_TO_VAPOR.items() if i in IDs}
    missing_IDs = sorted(set(KUBIS_DRYER_SPLIT_TO_VAPOR) - IDs)
    if missing_IDs:
        warnings.warn(f'apply_kubis_pellet_alignment: chemicals {missing_IDs} not in '
                      'the thermo; their Kubis dryer split is not applied (they '
                      'cannot be in the cake either)', stacklevel=2)
    dryer._isplit = dryer.chemicals.isplit(split if split else 0.)   # {} cannot be unpacked by isplit
    return {'applied': True, 'moisture_content': liquid_fraction,
            'install_factor': KUBIS_PELLET_INSTALL_FACTOR,
            'train_basis_kg_hr': KUBIS_PELLET_TRAIN_BASIS_KG_HR,
            'dryer_split_to_vapor': split,
            'dryer_split_missing_IDs': missing_IDs}


# ---------------------------------------------------------------------------
# Natural gas demand estimator
# ---------------------------------------------------------------------------

def estimate_natural_gas_demand(lignin_stream, boiler_efficiency=0.97,
                                lignin_hhv_mj_kg=21.0):
    """
    Estimate the natural gas demand needed to replace the heat value of
    the lignin stream diverted away from the boiler.

    Parameters
    ----------
    lignin_stream : bst.Stream
        The press cake stream being diverted to pellets. Its F_mass (kg/hr)
        and composition are used to estimate lost heating value.
    boiler_efficiency : float
        Boiler thermal efficiency (default 0.97, per Lynd/NREL).
    lignin_hhv_mj_kg : float
        HHV of the press cake on a dry basis in MJ/kg. Lynd uses ~16
        MMBtu/dry ton = ~18.6 MJ/kg for lignin pellets. Using 21 MJ/kg
        here as a slightly higher estimate for mixed lignin+cell debris.
        Adjust to match your stream's actual composition.

    Returns
    -------
    ng_flow_kg_hr : float
        Required natural gas flow in kg/hr.
    ng_cost_per_yr : float
        Annual NG cost at Lynd 2017 price ($196.65/ton = $0.199/kg),
        assuming 8,410 operating hours/yr.

    Notes
    -----
    NG HHV ≈ 52.2 MJ/kg (methane-dominated pipeline gas).
    Lynd OPEX: $0.199805625/kg NG, 1,527.7 kg/hr → $2.79M/yr.
    """
    NG_HHV_MJ_KG    = 52.2
    NG_PRICE_PER_KG = 196.65 / 1000   # $196.65/ton → $/kg (Lynd 2017)
    OPERATING_HR_YR = 8_410

    # Dry mass flow of press cake
    dry_flow = lignin_stream.F_mass * (1.0 - lignin_stream.imass['Water']
                                        / lignin_stream.F_mass)
    heat_replaced_mj_hr = dry_flow * lignin_hhv_mj_kg * boiler_efficiency
    ng_flow_kg_hr = heat_replaced_mj_hr / (NG_HHV_MJ_KG * boiler_efficiency)
    ng_cost_per_yr = ng_flow_kg_hr * NG_PRICE_PER_KG * OPERATING_HR_YR

    return ng_flow_kg_hr, ng_cost_per_yr


# ---------------------------------------------------------------------------
# Quick self-test (run as script to verify unit definitions load cleanly)
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    from biorefineries import cellulosic

    chemicals = cellulosic.create_cellulosic_ethanol_chemicals()
    bst.settings.set_thermo(chemicals)

    # Dummy press cake stream (lignin-rich solids from pressure filter)
    press_cake = bst.Stream(
        'press_cake_test',
        Lignin=0.45,
        Glucan=0.10,
        Ash=0.08,
        Water=0.37,
        total_flow=30_000,   # kg/hr — representative of ~2000 dry ton/day plant
        units='kg/hr',
    )

    units, streams = create_pellet_train(ID_prefix='PLT')
    connect_pellet_train(units, press_cake)

    # Build a mini system and simulate
    pellet_sys = bst.System.from_units(
        'pellet_sys',
        units=list(units.values()),
    )
    pellet_sys.simulate()

    print('\n=== Pellet train unit results ===')
    for name, u in units.items():
        try:
            print(f'\n--- {name} ({u.ID}) ---')
            print(u.results())
        except Exception as e:
            print(f'  (results unavailable: {e})')

    print('\n=== Key streams ===')
    for name, s in streams.items():
        try:
            print(f'  {name}: {s.F_mass:.1f} kg/hr')
        except Exception:
            pass

    print('\n=== Gas boiler cost estimate ===')
    # Example: assume 200,000 kg/hr steam at your plant scale
    example_steam = 200_000
    cost_est = gas_boiler_purchase_cost(example_steam)
    print(f'  Gas boiler purchase cost @ {example_steam:,} kg/hr steam: '
          f'${cost_est:,.0f}')

    print('\n=== NG demand estimate ===')
    ng_flow, ng_cost = estimate_natural_gas_demand(press_cake)
    print(f'  NG demand: {ng_flow:.1f} kg/hr')
    print(f'  NG annual cost: ${ng_cost/1e6:.2f}M/yr')
