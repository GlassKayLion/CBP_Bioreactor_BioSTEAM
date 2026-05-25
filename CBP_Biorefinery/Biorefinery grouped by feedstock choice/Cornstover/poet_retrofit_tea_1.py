# =============================================================================
# poet_retrofit_tea.py
#
# TEA: POET Ohio Dry-Grind Corn Ethanol Plant  –  Retrofit Analysis
#   Scenario A  – Base plant  (corn → EtOH + DDGS + crude oil, ~68 MGY)
#   Scenario B  – Retrofit    (+ CBP corn-stover side stream → cellulosic EtOH
#                              + ATJ/ETJ upgrading: EtOH → SAF/diesel/naphtha)
#
# Design basis
#   Corn plant  : Kwiatkowski et al. 2006 / biorefineries.corn, scaled to 68 MGY
#   CBP stover  : Consolidated Bioprocessing via Clostridium thermocellum
#                 (Lynd et al. 2017, Scenario 3 — cotreatment with disc mill)
#                 Implemented via Consolidated_Bioprocessing_Units (cbp_reactor.py)
#                 replacing NREL Areas 200+300 in the cornstover flowsheet topology.
#                 Beer buffered in holding tanks for scheduled shared distillation.
#   ATJ train   : Dehydration → Oligomerization → Hydrogenation → Fractionation
#                 (NREL TP-5100-66291 / Yao & Tao 2017)
#
# Key references
#   [1]  Lynd et al. (2017) Cellulosic ethanol: status and innovation.
#        Curr. Opin. Biotechnol. 45, 202–211.
#   [2]  Humbird et al. (2011) NREL/TP-5100-47764 (dilute-acid cornstover baseline)
#   [3]  Cortes-Peña et al. (2020) BioSTEAM. ACS Sustain. Chem. Eng. 8, 3302–3310.
#   [4]  Kwiatkowski et al. (2006) Ind. Crops Prod. 23, 288–296. (corn dry-grind)
#   [5]  NREL TP-5100-66291 (ATJ pathway)
#
# Architecture note
#   The CBP section wraps CBP_Modified_Biorefinery.Build_Flowsheet() directly,
#   which uses the user's cbp_reactor.Consolidated_Bioprocessing_Units (R337).
#   The corn plant and ATJ sections use analytical mass balances + BioSTEAM
#   equipment sizing (pseudo-component VLE prevents full distillation convergence;
#   StorageTank proxies are used for fermenters; distillation columns are seeded
#   with Water/Ethanol-only streams).
# =============================================================================

import sys
from pathlib import Path
# POET modules (CBP_Modified_Biorefinery_POET, cbp_reactor_POET, gsa_saf_POET)
# live in the POET_Retrofit/ subfolder. Add it to sys.path so plain imports work.
_POET_DIR = Path(__file__).resolve().parent / 'POET_Retrofit'
if str(_POET_DIR) not in sys.path:
    sys.path.insert(0, str(_POET_DIR))

import biosteam as bst
import thermosteam as tmo
import numpy as np

# ---------------------------------------------------------------------------
# 0.  CONSTANTS & PRICES  (2024 USD basis, aligned with CBP_Modified_Biorefinery)
# ---------------------------------------------------------------------------
POET_SCALE      = 68.0 / 44.0           # scale biorefineries.corn default → 68 MGY
BASE_CORN_KGHR  = 46_375 * POET_SCALE   # kg/hr corn intake
OP_HRS          = 8_410.0               # hr/yr (96% uptime) [1] Table S.1

# All PRICES below are 2024 USD per kg. Where a source is on a different
# basis year, the inflation factor is applied inline.
#
# WPU0613 (BLS PPI, Basic Inorganic Chemicals) is the same general index
# used by CBP_Modified_Biorefinery_POET's inflation loop, so AOC values
# computed here line up with the BioSTEAM TEA on the same basis.
#   WPU0613 2007 avg = 185.9916667
#   WPU0613 2022 avg = 366.724
#   WPU0613 2024 avg = 345.7345    (note: prices fell 2022 → 2024)
WPU0613_2007_TO_2024 = 345.7345 / 185.9916667   # ≈ 1.859 (Humbird 2011 → 2024)
WPU0613_2022_TO_2024 = 345.7345 / 366.724       # ≈ 0.943 (BTR 2023 → 2024)

from CBP_Modified_Biorefinery_POET import (
    DEFAULT_ETHANOL_PRICE_USD_PER_KG as _ETHANOL_PRICE_USD_PER_KG,
)

PRICES = dict(
    # — Corn-plant inputs ——————————————————————————————————————————————
    corn        = 0.150,                              # 2024$; BLS WPU0111 corn farm products avg
    alpha_amylase = 2.25,                             # 2024$; industrial enzyme bulk reference
    gluco_amylase = 2.25,                             # 2024$; industrial enzyme bulk reference
    h2so4       = 0.090,                              # 2024$; tech-grade H2SO4 spot reference
    ammonia     = 0.45,                               # 2024$; anhydrous NH3 spot reference
    yeast       = 1.86,                               # 2024$; industrial bakers/distillers yeast
    denaturant  = 0.44,                               # 2024$; gasoline-grade denaturant ref
    # — CBP-section inputs (NREL/Humbird template; 2007$ → 2024$ via WPU0613) —
    DAP         = 0.3157 * WPU0613_2007_TO_2024,      # 2024$ ≈ 0.587/kg; Humbird 2011 Appx. D [2]
    CSL         = 0.0567 * WPU0613_2007_TO_2024,      # 2024$ ≈ 0.105/kg; Humbird 2011 Appx. D [2]
    # — Feedstock ————————————————————————————————————————————————————
    stover      = 70/907.15 * WPU0613_2022_TO_2024,   # 2024$; BTR 2023 mature-market medium [6,12]
    # — ATJ inputs ————————————————————————————————————————————————————
    hydrogen    = 2.50,                               # 2024$; SMR baseline reference
    natural_gas = 0.110,                              # 2024$; EIA Henry Hub 2024 avg [10]
    # — Products (all 2024$) ————————————————————————————————————————————
    ethanol     = _ETHANOL_PRICE_USD_PER_KG,          # 2024$; PCU325193-inflated from $0.67/kg (2007$)
    DDGS        = 0.120,                              # 2024$; DDGS bulk reference (assumed)
    crude_oil   = 0.560,                              # 2024$; crude corn oil reference (assumed)
    SAF         = 0.85,                               # 2024$; includes blender credit
    diesel      = 0.65,                               # 2024$; renewable-diesel co-product ref
    naphtha     = 0.50,                               # 2024$; renewable-naphtha co-product ref
)

bst.settings.CEPCI            = 800     # 2024 CEPCI [CBP_Modified_Biorefinery]
bst.settings.electricity_price = 0.0813 # $/kWh; EIA 2024 industrial avg [9]

# ---------------------------------------------------------------------------
# 1.  CHEMICAL PACKAGE
#     Water + Ethanol are sufficient for VLE sizing of distillation columns.
#     Full cellulosic chemical package (66 components) lives inside
#     CBP_Modified_Biorefinery / Cellulosic_Ethanol_BioSTEAM and is set
#     globally by Build_Flowsheet() when the CBP system is constructed.
# ---------------------------------------------------------------------------
def _set_corn_thermo():
    """Set minimal thermo for corn plant + ATJ sections."""
    chemicals = tmo.Chemicals([
        tmo.Chemical('Water'),
        tmo.Chemical('Ethanol'),
        tmo.Chemical('CO2'),
        tmo.Chemical('O2'),
        tmo.Chemical('N2'),
        tmo.Chemical('CH4'),
        tmo.Chemical('Octane'),      # naphtha surrogate
        tmo.Chemical('Dodecane'),    # jet fuel surrogate (C12)
        tmo.Chemical('Hexadecane'),  # diesel surrogate   (C16)
        tmo.Chemical('Ethylene'),
        tmo.Chemical('H2'),
    ])
    for c in chemicals:
        c.default()
    tmo.settings.set_thermo(chemicals)
    bst.settings.set_thermo(chemicals)

# ---------------------------------------------------------------------------
# 2.  ANALYTICAL MASS BALANCES
# ---------------------------------------------------------------------------
def corn_mass_balance(corn_kghr=BASE_CORN_KGHR):
    """Stoichiometric corn dry-grind balance (Kwiatkowski 2006 [4])."""
    dry      = corn_kghr * 0.85
    starch   = corn_kghr * 0.612
    glucose  = starch * 0.95 * (180.16 / 162.14)
    etoh     = glucose * 0.90 * (2 * 46.07 / 180.16)
    co2_ferm = glucose * 0.90 * (2 * 44.01 / 180.16)
    beer_total = dry * (1 - 0.311) / 0.311 + corn_kghr + dry * 0.004
    beer_water = beer_total - etoh - co2_ferm * 0.1
    fiber    = corn_kghr * 0.1067
    insol_p  = corn_kghr * 0.0493
    sol_p    = corn_kghr * 0.034
    ash      = corn_kghr * 0.014
    ddgs_dry = fiber + insol_p + sol_p * 0.4 + ash
    ddgs_wet = ddgs_dry / 0.88
    crude_oil = corn_kghr * 0.034 * 0.80
    return dict(
        etoh=etoh, co2=co2_ferm, beer_water=beer_water,
        beer_total=beer_total, ddgs=ddgs_wet, crude_oil=crude_oil,
        starch=starch, glucose=glucose, dry=dry,
    )


def cbp_mass_balance(stover_kghr, scenario='base'):
    """
    C. thermocellum CBP stoichiometry — Lynd et al. 2017 [1], Table 1 / Table S.3.

    C. thermocellum produces ethanol as the primary product alongside acetate,
    formate, lactate, and CO2 as co-fermentation metabolites — distinct from
    C. phytofermentans. Cellulose is converted via cellulolysis + fermentation
    in a single vessel (no exogenous enzyme addition).

    Scenarios from Lynd et al. [1] Table 1:
      'base'    : current demonstrated performance
                  glucan conv. 80%, xylan conv. 70%, EtOH selectivity 55%
      'target'  : Scenario 3 R&D target (cotreatment + metabolic engineering)
                  glucan conv. 90%, xylan conv. 85%, EtOH selectivity 80%

    Feedstock composition from Lynd et al. [1] Table S.1 / CBP_Modified_Biorefinery:
      Glucan 28.3%, Xylan 15.8%, Lignin 12.7%, Ash 4.0%, Water 20.2%, other.
    """
    params = {
        'base':   dict(glucan_conv=0.80, xylan_conv=0.70, etoh_sel=0.55),
        'target': dict(glucan_conv=0.90, xylan_conv=0.85, etoh_sel=0.80),
    }[scenario]

    # Lynd et al. [1] Table S.1 composition (matches CBP_Modified_Biorefinery feed)
    glucan  = stover_kghr * 0.28302
    xylan   = stover_kghr * 0.15788
    lignin  = stover_kghr * 0.12744
    ash     = stover_kghr * 0.03986
    water   = stover_kghr * 0.20215

    gc = params['glucan_conv']
    xc = params['xylan_conv']
    es = params['etoh_sel']

    # Cellulose → glucose (MW: 162.14→180.16), then glucose → ethanol
    # EtOH selectivity applied to fermentable carbon; remainder to acetate/CO2
    glucose_avail = glucan * gc * (180.16 / 162.14)
    xylose_avail  = xylan  * xc * (150.13 / 132.12)

    etoh_cel = glucose_avail * es * (2 * 46.07 / 180.16)
    etoh_xyl = xylose_avail  * es * (1.667 * 46.07 / 150.13)
    etoh_tot = etoh_cel + etoh_xyl

    # C. thermocellum co-products (Lynd 2017 [1])
    acetate  = glucose_avail * (1 - es) * 0.6 * (60.05 / 180.16)
    co2      = etoh_tot * (44.01 / 46.07)

    # Beer volume: CBP target titer ~10-15 g/L (Lynd 2017 [1] Table 1)
    titer_kgL = 0.010  # kg/L; 10 g/L base case
    beer_vol_Lhr  = (etoh_tot / 0.789) / titer_kgL
    beer_water    = beer_vol_Lhr * 0.997
    beer_total    = beer_water + etoh_tot

    # Lignin cake (unconverted solids → boiler)
    lignin_cake = lignin * 0.95 + glucan * (1 - gc) + xylan * (1 - xc)

    # Nutrient loads from Humbird et al. [2] Table 14
    DAP_kghr = stover_kghr * 0.0033
    CSL_kghr = stover_kghr * 0.0040

    return dict(
        etoh=etoh_tot, etoh_cel=etoh_cel, etoh_xyl=etoh_xyl,
        acetate=acetate, co2=co2,
        beer_water=beer_water, beer_total=beer_total,
        lignin_cake=lignin_cake,
        DAP=DAP_kghr, CSL=CSL_kghr,
        dry=stover_kghr * 0.79785,   # dry mass (1 - water fraction)
        glucan=glucan, xylan=xylan,
        params=params,
    )


def atj_mass_balance(ethanol_kghr):
    """
    ATJ conversion: ethanol → SAF/diesel/naphtha.
    Basis: NREL TP-5100-66291 [5] + Yao & Tao 2017.
    Ethylene-route: EtOH → C2H4 (dehydration) → C4-C16 olefins (oligomerization)
                    → paraffins (hydrogenation) → fractionation.
    Product carbon yield: ~55% jet (C8-C16), ~25% diesel (C16+), ~20% naphtha (<C8).
    """
    etoh_mol   = ethanol_kghr / 46.07
    etyl_mol   = etoh_mol * 0.98                   # dehydration yield
    olefin_mol = etyl_mol * 0.89                   # oligomerization yield
    # mol product = (olefin_mol × carbon_fraction) / ethylenes_per_molecule
    # kg/hr = mol_product × MW_product
    # olefin_mol is in kmol/hr; MW in kg/kmol → kg/hr directly (no /1000)
    jet_kghr   = (olefin_mol * 0.55 / 6) * 170.33   # C12 surrogate
    dies_kghr  = (olefin_mol * 0.25 / 8) * 226.44   # C16 surrogate
    naph_kghr  = (olefin_mol * 0.20 / 4) * 114.23   # C8  surrogate
    h2_kghr    = ethanol_kghr * 0.011              # hydrogenation H2 demand
    dehy_water = etoh_mol * 0.98 * 18.01
    return dict(
        jet=jet_kghr, diesel=dies_kghr, naphtha=naph_kghr,
        h2=h2_kghr, dehy_water=dehy_water,
        etoh_in=ethanol_kghr,
    )

# ---------------------------------------------------------------------------
# 3.  UNIT CONVERSIONS
# ---------------------------------------------------------------------------
ETOH_DENSITY = 0.789   # kg/L
L_PER_GAL    = 3.78541

def kghr_to_MGY(kghr):
    return kghr * OP_HRS / ETOH_DENSITY / L_PER_GAL / 1e6

def kghr_to_MMkgyr(kghr):
    return kghr * OP_HRS / 1e6

# ---------------------------------------------------------------------------
# 4.  CBP SYSTEM  –  wraps CBP_Modified_Biorefinery directly
# ---------------------------------------------------------------------------
def build_cbp_system(stover_kghr=104_000, scenario='base',
                     save_outputs=False, output_dir=None,
                     cbp_max_vessel_m3=757, cbp_N_reactors=None,
                     cbp_tau_days=None, cbp_T_K=None):
    """
    Construct the CBP cornstover ethanol flowsheet by calling
    CBP_Modified_Biorefinery_POET.Build_Flowsheet(), which accepts the
    stover throughput and reactor sizing directly. No global Excel writes
    happen unless ``save_outputs=True``; when enabled the workbooks are
    written with the scale and scenario embedded in their filenames.

    The POET module imports cbp_reactor_POET, which enforces a 757 m³
    (Humbird [2] 200,000 gal stainless fermenter) hard cap on individual
    CBP vessel volume.

    Parameters
    ----------
    stover_kghr : float
        Total feedstock flow rate (kg/hr). Default 104,000 kg/hr matches
        Lynd et al. [1] Table S.1 (~2,000 wet MT/day). For POET Ohio
        side-stream sizing (~500 wet MT/day), pass ~20,833.
    scenario : 'base' | 'target'
        CBP performance scenario for analytical mass balance only.
    save_outputs : bool
        If True, write VOC / cost / scale workbooks with the scale and
        scenario in the filename.
    output_dir : str | Path | None
        Directory for Excel outputs when save_outputs=True.
    cbp_max_vessel_m3 : float
        Maximum CBP reactor vessel volume [m³]. Default 757 (Humbird cap).
    cbp_N_reactors : int or None
        Force N reactors. None lets BioSTEAM auto-size.
    cbp_tau_days, cbp_T_K : optional overrides for residence time / temperature.

    Returns
    -------
    df, teA, flowsheet_sys, FE, baseline, mb_cbp
    """
    try:
        import CBP_Modified_Biorefinery_POET as CBP_POET
        df, teA, flowsheet_sys, FE, baseline = CBP_POET.Build_Flowsheet(
            stover_kghr=stover_kghr,
            scenario_label=scenario,
            save_outputs=save_outputs,
            output_dir=output_dir,
            ethanol_price_usd_per_kg=PRICES['ethanol'],
            cbp_max_vessel_m3=cbp_max_vessel_m3,
            cbp_N_reactors=cbp_N_reactors,
            cbp_tau_days=cbp_tau_days,
            cbp_T_K=cbp_T_K,
        )
        cbp_etoh_kghr = FE.stream['ethanol'].F_mass
        print(f"  CBP simulation: EtOH = {cbp_etoh_kghr:.0f} kg/hr  "
              f"({kghr_to_MGY(cbp_etoh_kghr):.2f} MGY)")
        _mesp_kg = teA.solve_price(flowsheet_sys.products[2])  # 2024 USD/kg
        _mesp_gal = _mesp_kg * ETOH_DENSITY * L_PER_GAL
        print(f"  CBP MESP: ${_mesp_gal:.3f}/gal (= ${_mesp_kg:.3f}/kg, 2024 USD)")

    except ImportError:
        print("  [CBP_Modified_Biorefinery_POET not found — using analytical mass balance only]")
        df, teA, flowsheet_sys, FE, baseline = None, None, None, None, None

    mb_cbp = cbp_mass_balance(stover_kghr, scenario)
    return df, teA, flowsheet_sys, FE, baseline, mb_cbp


# ---------------------------------------------------------------------------
# 5.  CORN PLANT EQUIPMENT + SIZING  (Scenario A)
# ---------------------------------------------------------------------------
def build_corn_system(mb):
    """
    BioSTEAM corn dry-grind flowsheet with pre-seeded stream flows.
    Fermenters use StorageTank (volume-only sizing); distillation columns
    are seeded with Water+Ethanol-only streams.
    """
    _set_corn_thermo()
    fs = bst.Flowsheet('A_corn')
    bst.main_flowsheet.set_flowsheet(fs)

    corn       = bst.Stream('corn',      Water=BASE_CORN_KGHR*0.15, Ethanol=0.001,
                             units='kg/hr', price=PRICES['corn'])
    alpha_am   = bst.Stream('alpha_am',  Water=mb['dry']*0.00082,
                             units='kg/hr', price=PRICES['alpha_amylase'])
    gluco_am   = bst.Stream('gluco_am',  Water=mb['dry']*0.0011,
                             units='kg/hr', price=PRICES['gluco_amylase'])
    h2so4      = bst.Stream('h2so4',     Water=mb['dry']*0.001,
                             units='kg/hr', price=PRICES['h2so4'])
    ammonia    = bst.Stream('ammonia',   Water=mb['dry']*0.002,
                             units='kg/hr', price=PRICES['ammonia'])
    yeast_s    = bst.Stream('yeast',     Water=BASE_CORN_KGHR*8e-5,
                             units='kg/hr', price=PRICES['yeast'])
    nat_gas    = bst.Stream('nat_gas',   CH4=1,
                             units='kg/hr', price=PRICES['natural_gas'])
    denaturant = bst.Stream('denaturant',Octane=mb['etoh']*0.02/0.98,
                             units='kg/hr', price=PRICES['denaturant'])
    beer_seed  = bst.Stream('beer_seed', Water=mb['beer_water'], Ethanol=mb['etoh'],
                             units='kg/hr', T=305.15)

    ethanol_prod = bst.Stream('ethanol_product', price=PRICES['ethanol'])
    DDGS_prod    = bst.Stream('DDGS',            price=PRICES['DDGS'])
    crude_prod   = bst.Stream('crude_oil',       price=PRICES['crude_oil'])

    # Area 100 – feedstock
    U101 = bst.StorageTank('U101', corn, tau=72,
                            vessel_type='Cone roof', vessel_material='Carbon steel')
    U102 = bst.MagneticSeparator('U102', U101-0)
    U103 = bst.HammerMill('U103', U102-0)

    # Area 200 – slurry / liquefaction / saccharification
    M201 = bst.MixTank('M201', (U103-0, alpha_am, ammonia, gluco_am, h2so4), tau=5.5)
    H201 = bst.HXutility('H201', M201-0, T=333.15)

    # Area 300 – fermentation (StorageTank proxy)
    M301 = bst.MixTank('M301', (H201-0, yeast_s, beer_seed), tau=0.1)
    V301 = bst.StorageTank('V301', M301-0, tau=52,
                            vessel_type='Cone roof', vessel_material='Stainless steel')
    P301 = bst.Pump('P301', V301-0)

    # Area 400 – distillation & dehydration (seeded streams)
    beer_dist = bst.Stream('beer_dist',
                            Water=mb['beer_water'], Ethanol=mb['etoh'],
                            units='kg/hr', T=340.0)
    T401 = bst.BinaryDistillation('T401', beer_dist,
                                   LHK=('Ethanol','Water'),
                                   y_top=0.60, x_bot=0.005, k=1.20, P=101325.)
    T402 = bst.BinaryDistillation('T402', T401-0,
                                   LHK=('Ethanol','Water'),
                                   y_top=0.88, x_bot=0.005, k=1.20, P=101325.)
    S401 = bst.Splitter('S401', T402-0, split={'Ethanol': 0.995, 'Water': 0.005})
    M401 = bst.MixTank('M401', (S401-0, denaturant), tau=0.1)
    P401 = bst.Pump('P401', M401-0, ethanol_prod)

    # Area 500 – co-products
    C501 = bst.SolidsCentrifuge('C501', T401-1, split={'Water':0.05,'Ethanol':0.05})
    E501 = bst.MultiEffectEvaporator('E501', C501-1, V=0.80,
                                      P=(101325., 40000., 20000.))
    air_dryer = bst.Stream('air_dryer', O2=1050., N2=3950., phase='g', units='kg/hr')
    wet_cake  = bst.Stream('wet_cake',  Water=mb['ddgs']*0.45, Ethanol=0.001,
                            units='kg/hr', T=340.)
    D501 = bst.DrumDryer('D501', (wet_cake, air_dryer),
                          moisture_content=0.12, split={'Water':0.90})
    C502 = bst.SolidsCentrifuge('C502', E501-1, split={'Water':0.01,'Ethanol':0.01})
    P501 = bst.Pump('P501', D501-0, DDGS_prod)
    P502 = bst.Pump('P502', C502-0, crude_prod)

    # Area 600 – boiler / turbogenerator
    BT = bst.BoilerTurbogenerator('BT',
            ins=(bst.Stream('bf_bio',   CH4=0.001, units='kg/hr'),
                 nat_gas,
                 bst.Stream('bf_water', Water=1000, units='kg/hr'),
                 bst.Stream('bf_ng2',   CH4=0.001, units='kg/hr')),
            boiler_efficiency=0.80, turbogenerator_efficiency=0.85)

    sys = bst.System.from_units('A_corn_sys', units=list(fs.unit))
    return sys, ethanol_prod, DDGS_prod, crude_prod


# ---------------------------------------------------------------------------
# 6.  ATJ UPGRADING TRAIN  (Scenario B add-on)
# ---------------------------------------------------------------------------
def build_atj_system(mb_atj):
    """
    ATJ add-on module — ethanol → SAF/diesel/naphtha.
    Basis: NREL TP-5100-66291 [5].
    """
    _set_corn_thermo()
    fs = bst.Flowsheet('B_atj')
    bst.main_flowsheet.set_flowsheet(fs)

    etoh_in = bst.Stream('atj_etoh_in', Ethanol=mb_atj['etoh_in'],
                          units='kg/hr', price=0.0)
    h2_in   = bst.Stream('atj_h2', H2=mb_atj['h2'],
                          phase='g', units='kg/hr', price=PRICES['hydrogen'])

    # Area 1000 – dehydration (H-ZSM-5, 350°C, 1.5 bar)
    H1001 = bst.HXutility('H1001', etoh_in, T=623.15)
    V1001 = bst.StorageTank('V1001', H1001-0, tau=0.05,
                             vessel_type='Spherical; 0-30 psig',
                             vessel_material='Stainless steel')
    eth_stream = bst.Stream('ethylene_stream',
                             Ethylene=mb_atj['etoh_in']*0.98*(28.05/46.07),
                             Water=mb_atj['dehy_water'],
                             units='kg/hr', T=313.15)
    F1001 = bst.Flash('F1001', eth_stream, T=313.15, P=101325.)
    P1001 = bst.Pump('P1001', F1001-1)  # dehydration water to WWT

    # Area 1000B – oligomerization (Ni-HZSM-5, 200°C, 50 bar)
    H1002 = bst.HXutility('H1002', F1001-0, T=473.15)
    P1002 = bst.Pump('P1002', H1002-0, P=50e5)
    V1002 = bst.StorageTank('V1002', P1002-0, tau=2.0,
                             vessel_type='Spherical; 30–200 psig',
                             vessel_material='Stainless steel')

    # Area 1000C – hydrogenation (Pd/Al2O3, 175°C, 50 bar)
    M1001 = bst.MixTank('M1001', (V1002-0, h2_in), tau=0.1)
    V1003 = bst.StorageTank('V1003', M1001-0, tau=1.0,
                             vessel_type='Spherical; 30–200 psig',
                             vessel_material='Stainless steel')

    # Area 1100 – fractionation (seeded product stream)
    prod_stream = bst.Stream('atj_products',
                              Octane=mb_atj['naphtha'],
                              Dodecane=mb_atj['jet'],
                              Hexadecane=mb_atj['diesel'],
                              units='kg/hr', T=400.)
    T1101 = bst.BinaryDistillation('T1101', prod_stream,
                                    LHK=('Octane','Dodecane'),
                                    y_top=0.85, x_bot=0.05, k=1.2, P=101325.)
    T1102 = bst.BinaryDistillation('T1102', T1101-1,
                                    LHK=('Dodecane','Hexadecane'),
                                    y_top=0.90, x_bot=0.05, k=1.2, P=101325.)
    naph_out = bst.Stream('naphtha',  price=PRICES['naphtha'])
    jet_out  = bst.Stream('jet_fuel', price=PRICES['SAF'])
    dies_out = bst.Stream('diesel',   price=PRICES['diesel'])
    P1101 = bst.Pump('P1101', T1101-0, naph_out)
    P1102 = bst.Pump('P1102', T1102-0, jet_out)
    P1103 = bst.Pump('P1103', T1102-1, dies_out)

    sys = bst.System.from_units('B_atj_sys', units=list(fs.unit))
    return sys, jet_out, dies_out, naph_out


# ---------------------------------------------------------------------------
# 7.  LITERATURE-CALIBRATED CAPEX
# ---------------------------------------------------------------------------
def nrel_scale(ref_cost_MM, ref_cap, new_cap, n=0.6):
    return ref_cost_MM * (new_cap / ref_cap) ** n


def corn_plant_capex_MM(corn_kghr=BASE_CORN_KGHR):
    """
    FCI from Kwiatkowski 2006 [4] Table 6, six-tenths scaled to POET size.
    Kwiatkowski Table 6: TCI = $85MM at 40 MGY (2006$, CEPCI≈500).
    FCI ≈ 83.5% of TCI (working capital + land = 16.5%).
    Scaled to target capacity, updated to 2024$ (CEPCI 800/500 = 1.60).
    """
    ref_fci_MM = 85 * 0.835          # $MM FCI at ref capacity (2006$)
    ref_MGY    = 40.0
    target_MGY = kghr_to_MGY(corn_kghr)
    fci_scaled = ref_fci_MM * (target_MGY / ref_MGY) ** 0.6
    return fci_scaled * (800 / 500)  # CEPCI 2006→2024


def cbp_addon_capex_MM(stover_kghr, scenario='base', titer_gL=10.0):
    """
    CBP add-on CAPEX using NREL TP-5100-47764 [2] correlations, 2024$.

    C. thermocellum fermenters: tau = 5 days (120 hr) [1] Table S.2.
    Titer target: 10-15 g/L base case [1] Table 1; 40+ g/L long-term target.
    CEPCI adjustment: 2011→2024 = 800/585.7 = 1.367.
    Disc mill (cotreatment): Lynd et al. [1] Table S.2.
      Reference cost $4.7 MM at 105,820 kg/hr; six-tenths scaled.
    """
    mb        = cbp_mass_balance(stover_kghr, scenario)
    etoh_kghr = mb['etoh']
    dry_MTday = stover_kghr * 0.79785 * 24 / 1000

    cepci_adj = 800 / 585.7   # NREL 2011 [2] → 2024

    # Disc mill for cotreatment [1] Table S.2
    disc_mill = nrel_scale(4.7 * cepci_adj, 105820, stover_kghr)

    # CBP bioreactors (C. thermocellum, 55°C, tau=120 hr [1])
    beer_vol_Lhr  = (etoh_kghr / ETOH_DENSITY) / (titer_gL / 1000)
    total_vol_m3  = beer_vol_Lhr * 120 / 1000      # 5-day batch
    v_each_m3     = 1900.
    n_vessels     = max(1, int(np.ceil(total_vol_m3 / v_each_m3)))
    # NREL 2011 [2] stainless vessel correlation: $904k at 2140 m3
    vessel_cost   = nrel_scale(0.904 * cepci_adj, 2140, v_each_m3) * n_vessels
    ferm_installed = vessel_cost * 1.65

    # Beer holding tank (16-hr buffer for scheduled shared distillation)
    hold_cost     = nrel_scale(0.15 * cepci_adj, 500, beer_vol_Lhr * 16 / 1000) * 1.45

    # Solids handling (lignin cake conveyance to boiler)
    solids_cost   = nrel_scale(3.5 * cepci_adj, 2000, dry_MTday)

    # DAP / CSL storage (proportional to Humbird [2] nutrient area)
    nutrient_cost = nrel_scale(1.2 * cepci_adj, 104000, stover_kghr)

    total_isbl    = disc_mill + ferm_installed + hold_cost + solids_cost + nutrient_cost

    return dict(
        disc_mill_MM=disc_mill,
        ferm_MM=ferm_installed,
        n_vessels=n_vessels,
        vessel_vol_m3=v_each_m3,
        holding_MM=hold_cost,
        solids_MM=solids_cost,
        nutrient_MM=nutrient_cost,
        total_isbl_MM=total_isbl,
        titer_gL=titer_gL,
    )


def atj_addon_capex_MM(ethanol_kghr):
    """
    ATJ unit costs scaled from NREL TP-5100-66291 [5] Table 3 (2016$).
    CEPCI 2016→2024: 800/541.7 = 1.477.
    """
    cepci_adj = 800 / 541.7
    ref_MMGPY = 61.5
    new_MMGPY = kghr_to_MGY(ethanol_kghr)

    def _s(ref): return nrel_scale(ref * cepci_adj, ref_MMGPY, new_MMGPY)

    dehy  = _s(4.7);  oligo = _s(12.3); hydro = _s(5.8)
    fract = _s(6.2);  comp  = _s(2.1);  util  = _s(1.5)
    total = dehy + oligo + hydro + fract + comp + util

    return dict(dehy_MM=dehy, oligo_MM=oligo, hydro_MM=hydro,
                fract_MM=fract, compress_MM=comp, util_MM=util,
                total_isbl_MM=total)


# ---------------------------------------------------------------------------
# 8.  FULL SCENARIO COMPARISON
# ---------------------------------------------------------------------------
def run_comparison(cbp_scenario='base', atj_frac=0.30,
                   cbp_titer_gL=10.0, stover_kghr=20_833,
                   run_cbp_simulation=True,
                   save_cbp_outputs=False, cbp_output_dir=None,
                   cbp_max_vessel_m3=757, cbp_N_reactors=None):
    """
    Scenario A (base corn plant) vs Scenario B (+ CBP stover + ATJ retrofit).

    Parameters
    ----------
    cbp_scenario       : 'base' | 'target'  (Lynd 2017 [1] performance scenarios)
    atj_frac           : fraction of CBP **cellulosic** ethanol diverted to
                         ATJ (default 30%). Corn ethanol is NOT diverted —
                         the POET corn plant operates standalone.
    cbp_titer_gL       : C. thermocellum fermentation titer (g/L); 10 g/L base [1]
    stover_kghr        : stover feed rate for POET side-stream (kg/hr wet)
    run_cbp_simulation : if True, call CBP_Modified_Biorefinery_POET.Build_Flowsheet()
    save_cbp_outputs   : if True, the POET CBP simulation writes VOC / cost /
                         scale workbooks with the scale and scenario in their
                         filenames. Defaults to False (no writes), so the
                         canonical CBP Cornstover outputs are not clobbered.
    cbp_output_dir     : output directory for POET CBP workbooks.
    cbp_max_vessel_m3  : CBP reactor max vessel volume [m³]; capped at 757.
    cbp_N_reactors     : force N CBP reactors; None lets BioSTEAM auto-size.
    """
    # ── Mass balances ──────────────────────────────────────────────────────
    mb_corn  = corn_mass_balance(BASE_CORN_KGHR)
    mb_cbp   = cbp_mass_balance(stover_kghr, cbp_scenario)
    # ATJ feedstock = atj_frac of the CBP cellulosic ethanol stream. No corn
    # ethanol is sent to ATJ. The 0.999 factor accounts for upstream losses
    # (storage, transfer, denaturation handling).
    atj_eth  = mb_cbp['etoh'] * atj_frac * 0.999
    mb_atj   = atj_mass_balance(atj_eth)

    corn_MGY = kghr_to_MGY(mb_corn['etoh'])
    cbp_MGY  = kghr_to_MGY(mb_cbp['etoh'])
    jet_MGY  = kghr_to_MGY(mb_atj['jet'])
    dies_MGY = kghr_to_MGY(mb_atj['diesel'])

    # ── SCENARIO A ─────────────────────────────────────────────────────────
    print("\n" + "="*66)
    print("  SCENARIO A  –  Base Corn Dry-Grind  (~68 MGY ethanol)")
    print("="*66)

    mb_c = corn_mass_balance(BASE_CORN_KGHR)
    sys_A, eth_prod, ddgs_prod, crude_prod = build_corn_system(mb_c)
    try:
        sys_A.simulate()
    except Exception as e:
        print(f"  [Simulation note: {e}]")

    fci_A = corn_plant_capex_MM(BASE_CORN_KGHR)
    tci_A = fci_A * 1.20

    dry = mb_c['dry']
    aoc_var = (
        BASE_CORN_KGHR * PRICES['corn']
        + dry * 0.00082 * PRICES['alpha_amylase']
        + dry * 0.0011  * PRICES['gluco_amylase']
        + dry * 0.001   * PRICES['h2so4']
        + dry * 0.002   * PRICES['ammonia']
        + BASE_CORN_KGHR * 8e-5 * PRICES['yeast']
        + mb_c['etoh'] * 0.02/0.98 * PRICES['denaturant']
    ) * OP_HRS / 1e6
    aoc_A = aoc_var + 3.5 + fci_A * 0.013   # labor + maint + insurance

    rev_A = (kghr_to_MMkgyr(mb_c['etoh'])      * PRICES['ethanol']
           + kghr_to_MMkgyr(mb_c['ddgs'])       * PRICES['DDGS']
           + kghr_to_MMkgyr(mb_c['crude_oil'])  * PRICES['crude_oil'])
    ebitda_A = rev_A - aoc_A

    print(f"  Corn feed           : {BASE_CORN_KGHR:>10,.0f} kg/hr")
    print(f"  Ethanol output      : {corn_MGY:>10.1f} MGY")
    print(f"  FCI                 : ${fci_A:>9.1f} MM")
    print(f"  TCI                 : ${tci_A:>9.1f} MM")
    print(f"  Annual revenue      : ${rev_A:>9.1f} MM/yr")
    print(f"  AOC                 : ${aoc_A:>9.1f} MM/yr")
    print(f"  EBITDA              : ${ebitda_A:>9.1f} MM/yr  ({ebitda_A/rev_A*100:.0f}% margin)")

    # ── SCENARIO B ─────────────────────────────────────────────────────────
    print("\n" + "="*66)
    print(f"  SCENARIO B  –  Retrofit: CBP ({cbp_scenario}) + ATJ ({atj_frac:.0%} of CBP EtOH)")
    print(f"  Organism: Clostridium thermocellum [Lynd et al. 2017, Scenario 3]")
    print("="*66)

    # CBP system
    if run_cbp_simulation:
        cbp_sim = build_cbp_system(
            stover_kghr=stover_kghr,
            scenario=cbp_scenario,
            save_outputs=save_cbp_outputs,
            output_dir=cbp_output_dir,
            cbp_max_vessel_m3=cbp_max_vessel_m3,
            cbp_N_reactors=cbp_N_reactors,
        )
        _, teA_cbp, flowsheet_sys_cbp, FE_cbp, _, mb_cbp = cbp_sim
    else:
        print("  [CBP simulation skipped — using analytical mass balance]")
        teA_cbp, flowsheet_sys_cbp, FE_cbp = None, None, None

    # ATJ system
    _set_corn_thermo()
    sys_atj, jet_out, dies_out, naph_out = build_atj_system(mb_atj)
    try:
        sys_atj.simulate()
    except Exception as e:
        print(f"  [ATJ simulation note: {e}]")

    # Calibrated CAPEX
    cbp_cap = cbp_addon_capex_MM(stover_kghr, cbp_scenario, cbp_titer_gL)
    atj_cap = atj_addon_capex_MM(atj_eth)

    RF_CBP, RF_ATJ = 1.35, 1.45
    cbp_isbl = cbp_cap['total_isbl_MM'] * RF_CBP
    atj_isbl = atj_cap['total_isbl_MM'] * RF_ATJ
    isbl_tot = cbp_isbl + atj_isbl
    addon_tci = isbl_tot * 1.40   # +20% OSBL + 10% owner's + 10% contingency

    # Revenues — only the un-diverted CBP ethanol is sold as fuel ethanol.
    # The atj_frac fraction is converted to SAF/diesel/naphtha downstream.
    cbp_eth_sold = mb_cbp['etoh'] * (1.0 - atj_frac * 0.999)
    rev_jet  = kghr_to_MMkgyr(mb_atj['jet'])     * PRICES['SAF']
    rev_dies = kghr_to_MMkgyr(mb_atj['diesel'])  * PRICES['diesel']
    rev_naph = kghr_to_MMkgyr(mb_atj['naphtha']) * PRICES['naphtha']
    rev_cbp  = kghr_to_MMkgyr(cbp_eth_sold)      * PRICES['ethanol']
    rev_B    = rev_jet + rev_dies + rev_naph + rev_cbp

    # AOC
    stov_cost = kghr_to_MMkgyr(stover_kghr)       * PRICES['stover']
    h2_cost   = kghr_to_MMkgyr(mb_atj['h2'])      * PRICES['hydrogen']
    dap_cost  = kghr_to_MMkgyr(mb_cbp['DAP'])      * PRICES['DAP']
    csl_cost  = kghr_to_MMkgyr(mb_cbp['CSL'])      * PRICES['CSL']
    labor_B   = 0.80
    maint_B   = addon_tci * 0.03
    aoc_B     = stov_cost + h2_cost + dap_cost + csl_cost + labor_B + maint_B

    ebitda_B  = rev_B - aoc_B
    payback   = addon_tci / max(ebitda_B, 0.001)
    irr       = ebitda_B / addon_tci

    # ── Minimum SAF Selling Price (MSSP) ───────────────────────────────────
    # Back-solve the SAF price (USD/kg, then USD/gal) that satisfies a given
    # profitability target, holding all other prices (especially the fixed
    # cellulosic ethanol price) and quantities at their current values.
    #
    # rev_B = rev_jet + rev_dies + rev_naph + rev_cbp
    # EBITDA = rev_B - aoc_B
    # Target: EBITDA / addon_tci = target_return  →  EBITDA = target * addon_tci
    # rev_jet = target * addon_tci + aoc_B - rev_dies - rev_naph - rev_cbp
    # SAF_price [$/kg] = rev_jet / jet_MMkgyr
    #
    # SAF density basis: ASTM D7566 Annex A5 ATJ-SPK midpoint 0.755 kg/L.
    SAF_KG_PER_GAL = 0.755 * 3.78541    # ≈ 2.858 kg/gal
    jet_MMkgyr     = kghr_to_MMkgyr(mb_atj['jet'])
    _co_rev        = rev_dies + rev_naph + rev_cbp   # non-SAF revenue [MM$/yr]

    # Break-even (EBITDA = 0)
    mssp_be_kg   = (aoc_B - _co_rev) / jet_MMkgyr
    mssp_be_gal  = mssp_be_kg * SAF_KG_PER_GAL

    # Target return on add-on TCI (10% simple unlevered)
    target_ret    = 0.10
    mssp_10_kg    = (target_ret * addon_tci + aoc_B - _co_rev) / jet_MMkgyr
    mssp_10_gal   = mssp_10_kg * SAF_KG_PER_GAL

    # ── Option A MSSP: SAF primary, ATJ sub-system isolated ────────────────
    # Standard NREL biorefinery convention. Because PRICES['ethanol'] is
    # fixed at the inflated Humbird MESP, the CBP sub-system is by
    # construction break-even on its own — so it is dropped from the SAF
    # cost burden. The ATJ unit "buys" ethanol from the integrated plant
    # at PRICES['ethanol']; diesel and naphtha are co-product credits.
    atj_tci_alone   = atj_isbl * 1.40                          # same 40% on ATJ ISBL
    _atj_share      = atj_isbl / max(isbl_tot, 1e-9)
    atj_labor_alone = labor_B * _atj_share                     # CAPEX-weighted labor
    atj_maint_alone = atj_tci_alone * 0.03
    atj_eth_feed    = kghr_to_MMkgyr(atj_eth) * PRICES['ethanol']
    atj_aoc_alone   = atj_eth_feed + h2_cost + atj_labor_alone + atj_maint_alone
    _co_rev_atj     = rev_dies + rev_naph                      # ATJ co-product credits only

    mssp_A_be_kg  = (atj_aoc_alone - _co_rev_atj) / jet_MMkgyr
    mssp_A_be_gal = mssp_A_be_kg * SAF_KG_PER_GAL
    mssp_A_10_kg  = (target_ret * atj_tci_alone + atj_aoc_alone - _co_rev_atj) / jet_MMkgyr
    mssp_A_10_gal = mssp_A_10_kg * SAF_KG_PER_GAL

    # Print B results
    print(f"\n  ── CBP Performance ({cbp_scenario} scenario, C. thermocellum) ──")
    print(f"  Stover feed         : {stover_kghr:>10,.0f} kg/hr  (~{stover_kghr*24/1000:.0f} dry MT/day)")
    print(f"  Glucan conversion   : {mb_cbp['params']['glucan_conv']*100:.0f}%  (Lynd 2017 [1])")
    print(f"  EtOH selectivity    : {mb_cbp['params']['etoh_sel']*100:.0f}%")
    print(f"  Titer (sizing basis): {cbp_titer_gL:.0f} g/L")
    print(f"  CBP EtOH output     : {cbp_MGY:>10.2f} MGY total  "
          f"({kghr_to_MGY(cbp_eth_sold):.2f} sold, "
          f"{kghr_to_MGY(atj_eth):.2f} → ATJ)")
    print(f"  CBP bioreactors     : {cbp_cap['n_vessels']} × {cbp_cap['vessel_vol_m3']:.0f} m³")

    print(f"\n  ── Add-On CAPEX ──")
    print(f"  Disc mill (cotreatment)  : ${cbp_cap['disc_mill_MM']:>7.1f} MM  [1] Table S.2")
    print(f"  CBP fermenters           : ${cbp_cap['ferm_MM']:>7.1f} MM  [2] vessel correlation")
    print(f"  Beer holding / solids    : ${cbp_cap['holding_MM']+cbp_cap['solids_MM']:>7.1f} MM")
    print(f"  Nutrients storage        : ${cbp_cap['nutrient_MM']:>7.1f} MM  [2] Table 14")
    print(f"  CBP ISBL (×{RF_CBP} retrofit)  : ${cbp_isbl:>7.1f} MM")
    print(f"  ATJ dehydration          : ${atj_cap['dehy_MM']:>7.1f} MM  [5] Table 3")
    print(f"  ATJ oligomerization      : ${atj_cap['oligo_MM']:>7.1f} MM")
    print(f"  ATJ hydrog./fract./util. : ${atj_cap['hydro_MM']+atj_cap['fract_MM']+atj_cap['compress_MM']+atj_cap['util_MM']:>7.1f} MM")
    print(f"  ATJ ISBL (×{RF_ATJ} retrofit)  : ${atj_isbl:>7.1f} MM")
    print(f"  Total ISBL              : ${isbl_tot:>7.1f} MM")
    print(f"  Total add-on TCI        : ${addon_tci:>7.1f} MM")

    print(f"\n  ── New Annual Revenues ──")
    print(f"  SAF/jet  @ ${PRICES['SAF']:.2f}/kg   : ${rev_jet:>7.1f} MM/yr  ({jet_MGY:.2f} MGY)")
    print(f"  Diesel   @ ${PRICES['diesel']:.2f}/kg   : ${rev_dies:>7.1f} MM/yr  ({dies_MGY:.2f} MGY)")
    print(f"  Naphtha  @ ${PRICES['naphtha']:.2f}/kg   : ${rev_naph:>7.1f} MM/yr")
    print(f"  CBP EtOH @ ${PRICES['ethanol']:.3f}/kg: ${rev_cbp:>7.1f} MM/yr  "
          f"({kghr_to_MGY(cbp_eth_sold):.2f} MGY sold)")
    print(f"  Total new revenue       : ${rev_B:>7.1f} MM/yr")

    print(f"\n  ── Incremental AOC (2024 USD) ──")
    print(f"  Stover  (${PRICES['stover']:.3f}/kg, BTR) : ${stov_cost:>7.1f} MM/yr")
    print(f"  DAP / CSL nutrients     : ${dap_cost+csl_cost:>7.1f} MM/yr  [2] Table 14")
    print(f"  H₂  (${PRICES['hydrogen']:.2f}/kg, SMR)     : ${h2_cost:>7.1f} MM/yr")
    print(f"  Labour (×8 operators)   : ${labor_B:>7.1f} MM/yr")
    print(f"  Maintenance (3% TCI)    : ${maint_B:>7.1f} MM/yr")
    print(f"  Total add-on AOC        : ${aoc_B:>7.1f} MM/yr")

    print(f"\n  ── Incremental Profitability ──")
    print(f"  EBITDA                  : ${ebitda_B:>7.1f} MM/yr")
    print(f"  Simple payback          : {payback:>7.1f} years")
    print(f"  Approx. unlevered IRR   : {irr*100:>7.1f} %")

    print(f"\n  ── Minimum SAF Selling Price (2024 USD) ──")
    print(f"  Cellulosic EtOH fixed at: ${PRICES['ethanol']*ETOH_DENSITY*L_PER_GAL:.3f}/gal "
          f"(= ${PRICES['ethanol']:.4f}/kg)")
    print(f"  Assumed SAF revenue px  : ${PRICES['SAF']*SAF_KG_PER_GAL:.3f}/gal "
          f"(= ${PRICES['SAF']:.4f}/kg)")

    print(f"\n    [Full retrofit basis: SAF + CBP + ATJ vs add-on TCI]")
    print(f"    MSSP (EBITDA = 0)       : ${mssp_be_gal:>7.3f}/gal  "
          f"(= ${mssp_be_kg:.4f}/kg)")
    print(f"    MSSP (10% on add-on TCI): ${mssp_10_gal:>7.3f}/gal  "
          f"(= ${mssp_10_kg:.4f}/kg)")

    print(f"\n    [Option A — SAF primary, ATJ sub-system isolated, NREL convention]")
    print(f"    ATJ-only TCI            : ${atj_tci_alone:>7.1f} MM")
    print(f"    Ethanol feedstock cost  : ${atj_eth_feed:>7.1f} MM/yr "
          f"(@${PRICES['ethanol']*ETOH_DENSITY*L_PER_GAL:.3f}/gal × {kghr_to_MGY(atj_eth):.2f} MGY)")
    print(f"    Other ATJ AOC           : ${atj_aoc_alone - atj_eth_feed:>7.1f} MM/yr "
          f"(H₂ + labor share + 3% TCI maint)")
    print(f"    Co-product credit       : ${_co_rev_atj:>7.1f} MM/yr "
          f"(diesel + naphtha)")
    print(f"    MSSP-A (EBITDA = 0)     : ${mssp_A_be_gal:>7.3f}/gal  "
          f"(= ${mssp_A_be_kg:.4f}/kg)")
    print(f"    MSSP-A (10% on ATJ TCI) : ${mssp_A_10_gal:>7.3f}/gal  "
          f"(= ${mssp_A_10_kg:.4f}/kg)")

    # ── Summary table ──
    print("\n" + "="*70)
    print("  SUMMARY  (A = base,  B = add-on,  A+B = combined retrofit plant)")
    print("="*70)
    print(f"  {'Metric':<36s} {'A':>10s}   {'B add-on':>10s}   {'A+B':>10s}")
    print("  " + "─"*65)
    rows = [
        ("Ethanol (MGY)",              f"{corn_MGY:.1f}",    f"+{cbp_MGY:.1f}",   f"{corn_MGY+cbp_MGY:.1f}"),
        ("SAF/jet (MGY)",              "—",                  f"+{jet_MGY:.2f}",   f"{jet_MGY:.2f}"),
        ("FCI / ISBL ($MM)",           f"{fci_A:.0f}",       f"+{isbl_tot:.0f}",  f"{fci_A+isbl_tot:.0f}"),
        ("TCI ($MM)",                  f"{tci_A:.0f}",       f"+{addon_tci:.0f}", f"{tci_A+addon_tci:.0f}"),
        ("Annual revenue ($MM/yr)",    f"{rev_A:.0f}",       f"+{rev_B:.0f}",     f"{rev_A+rev_B:.0f}"),
        ("AOC ($MM/yr)",               f"{aoc_A:.0f}",       f"+{aoc_B:.0f}",     f"{aoc_A+aoc_B:.0f}"),
        ("EBITDA ($MM/yr)",            f"{ebitda_A:.0f}",    f"+{ebitda_B:.0f}",  f"{ebitda_A+ebitda_B:.0f}"),
        ("EBITDA margin",              f"{ebitda_A/rev_A*100:.0f}%", "—",         f"{(ebitda_A+ebitda_B)/(rev_A+rev_B)*100:.0f}%"),
        ("Simple payback (yrs)",       "—",                  f"{payback:.1f}",    "—"),
        ("Approx. add-on IRR",         "—",                  f"{irr*100:.0f}%",   "—"),
    ]
    for r in rows:
        print(f"  {r[0]:<36s} {r[1]:>10s}   {r[2]:>10s}   {r[3]:>10s}")

    return dict(
        A=dict(fci=fci_A, tci=tci_A, aoc=aoc_A, rev=rev_A,
               ebitda=ebitda_A, etoh_MGY=corn_MGY),
        B=dict(cbp_cap=cbp_cap, atj_cap=atj_cap, tci=addon_tci,
               rev=rev_B, aoc=aoc_B, ebitda=ebitda_B,
               payback=payback, irr=irr,
               jet_MGY=jet_MGY, cbp_MGY=cbp_MGY),
        mb=dict(corn=mb_corn, cbp=mb_cbp, atj=mb_atj),
        systems=dict(A=sys_A, atj=sys_atj),
    )


# ---------------------------------------------------------------------------
if __name__ == '__main__':
    # Base scenario: C. thermocellum demonstrated performance, 30% ATJ diversion
    r = run_comparison(cbp_scenario='base',   atj_frac=0.30, cbp_titer_gL=10.0)
    print()
    # Target scenario: Lynd 2017 Scenario 3 R&D target, 50% ATJ diversion
    r2 = run_comparison(cbp_scenario='target', atj_frac=0.50, cbp_titer_gL=40.0,
                        run_cbp_simulation=False)
