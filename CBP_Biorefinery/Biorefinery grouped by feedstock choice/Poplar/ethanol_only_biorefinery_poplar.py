#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ethanol_only_biorefinery_poplar.py
=====================================================
Pellet-ready CBP + distillation + boiler biorefinery — Poplar, ethanol-only
(no ETJ upgrading).

This is a trimmed sibling of ``cbp_etj_biorefinery_poplar.build_integrated_
biorefinery`` that stops after distillation/ethanol recovery instead of
attaching ``Splitter_ETJ`` + the ETJ (ethanol-to-jet) system. Ethanol is
the sole liquid fuel product; MESP (Minimum Ethanol Selling Price) is
solved instead of MSSP.

System topology
---------------
  poplar
      │
  [U101] Feedstock handling -- receiving, storage, conveying, dust control
      |  (NO size reduction: milling is the disc mill inside R337)
      │
  [R337] CBP reactor (C. thermocellum)
      │
  [Area 400] Distillation / ethanol recovery
      │
  FE.stream.ethanol  ← final product, MESP solved here (no split, no ETJ)

  [WWTC]  Wastewater treatment (CBP wastewater only — no ETJ wastewater)
  [BT]    Boiler/turbogenerator ← lignin-rich solids + biogas (pure — no
          ETJ waste gas to combine with)
  [CWP/CT/PWC/ADP/CIP]  Utilities

Reuses (imports, does not modify):
  * ``Build_Flowsheet`` (CBP_Biorefinery_Poplar_BTR.py) — raw NREL CBP
    template, including the boiler/turbogenerator and gas_mixer unit
    whose outlet (stream ``s67``) carries biogas from the WWT anaerobic
    digester but is dead-ended in the raw template.
  * ``_insert_pasteurization_unit``, ``create_etj_tea``,
    ``ethanol_density_kggal`` (cbp_etj_biorefinery_poplar.py) — identical
    pasteurization insertion and TEA-builder used by the ETJ-integrated
    build; neither is ETJ-specific.

References
----------
[1] Lynd, L. R. et al. Cellulosic ethanol: status and innovation.
    Current Opinion in Biotechnology 45, 202–211 (2017).
[2] Humbird, D. et al. NREL/TP-5100-47764 (2011).
"""

import biosteam as bst

from CBP_Biorefinery_Poplar_BTR import Build_Flowsheet
from cbp_etj_biorefinery_poplar import (
    _insert_pasteurization_unit,
    create_etj_tea,
    ethanol_density_kggal,
)
from parameters import (
    FEEDSTOCK_TOTAL_FLOW,
    CEPCI,
    ELECTRICITY_PRICE,
    NATURAL_GAS_PRICE,
    POPLAR_PRICE_BTR_DRY_TON,
    POPLAR_BTR_TONS_PER_KG,
    WPU0812_2024,
    WPU0812_2022,
    OPERATING_HOURS,
    DAP_INFL,
    CSL_INFL,
    NAOH_INFL,
    DENATURANT_INFL,
)

__all__ = ('build_ethanol_only_biorefinery',)


def build_ethanol_only_biorefinery(
    feedstock_total_flow: float = FEEDSTOCK_TOTAL_FLOW,  # kg/hr; Lynd et al.[1] Table S.1
    cepci: float = CEPCI,
    electricity_price: float = ELECTRICITY_PRICE,
    poplar_price: float = POPLAR_PRICE_BTR_DRY_TON / POPLAR_BTR_TONS_PER_KG * WPU0812_2024 / WPU0812_2022,
):
    """
    Build, connect, and return the pellet-ready CBP + distillation +
    boiler biorefinery, WITHOUT ETJ upgrading — ethanol is the final
    product.

    Parameters
    ----------
    feedstock_total_flow : float
        Total poplar feed rate, kg/hr. (Currently informational only —
        Build_Flowsheet() sets the baseline throughput; see `baseline`
        in the returned dict for the actual value.)
    cepci : float
        Chemical Engineering Plant Cost Index year basis.
    electricity_price : float
        Industrial electricity price, USD/kWh.
    poplar_price : float
        Feedstock price, USD/kg.

    Returns
    -------
    dict with keys: sys, cbp_sys, etj_sys (None), tea, F, baseline,
                     SAF_stream (None), ethanol_stream, MESP_kg, MESP_gal,
                     areas, AllAreas
    """
    result = Build_Flowsheet()
    if len(result) == 5:
        # Local version: (df, teA, flowsheet_sys, FE, baseline)
        _, _, cbp_sys, FE, baseline = result
    elif len(result) == 4:
        # Uploaded version: (df, flowsheet_sys, FE, baseline)
        _, cbp_sys, FE, baseline = result
    else:
        raise ValueError(
            f"Build_Flowsheet() returned {len(result)} values — expected 4 or 5. "
            f"Check the return statement in CBP_Modified_Biorefinery.py."
        )

    # Restore CEPCI and electricity price after Build_Flowsheet() may
    # have reset them via load_process_settings().
    bst.settings.CEPCI = cepci
    bst.settings.electricity_price = electricity_price

    # ------------------------------------------------------------------
    # INFLATION ADJUSTMENT — CBP stream corrections (2024 price basis)
    # Identical to cbp_etj_biorefinery_poplar.build_integrated_biorefinery();
    # see that function's module docstring for the index citations. ETJ
    # product-price adjustments (Hydrogen_In, RN, RD) are omitted — there
    # is no ETJ system in this build.
    # ------------------------------------------------------------------
    try:
        FE.stream.DAP.price *= DAP_INFL
    except AttributeError:
        pass
    try:
        FE.stream.CSL.price *= CSL_INFL
    except AttributeError:
        pass
    try:
        FE.stream.NaOH.price *= NAOH_INFL
    except AttributeError:
        pass
    try:
        FE.stream.denaturant.price *= DENATURANT_INFL
    except AttributeError:
        pass
    try:
        FE.BT.natural_gas_price = NATURAL_GAS_PRICE
    except AttributeError:
        pass
    try:
        FE.stream["poplar"].price = poplar_price
    except (AttributeError, KeyError):
        pass
    # ------------------------------------------------------------------
    # END INFLATION ADJUSTMENT — CBP streams
    # ------------------------------------------------------------------

    bst.settings.electricity_price = electricity_price

    # Step 1: tighten WWT convergence
    WWT_sys = None
    try:
        WWT_sys = cbp_sys.find_system(FE.R602)
    except (ValueError, AttributeError):
        pass
    if WWT_sys is None and hasattr(FE.WWTC, 'set_tolerance'):
        WWT_sys = FE.WWTC
    if WWT_sys is not None:
        WWT_sys.set_tolerance(method='fixed-point', maxiter=1000, mol=10)

    # Step 1.5: pre-run storage units so R337 sees real CSL/DAP flows
    # on the first sequential-modular pass, preventing InfeasibleRegion.
    for _stor_attr in ('CSL_storage', 'DAP_storage'):
        _stor = getattr(FE, _stor_attr, None)
        if _stor is not None:
            try:
                _stor.run()
            except Exception:
                pass

    # Step 2: simulate CBP system — ethanol stream now has real flow
    cbp_sys.simulate()
    cbp_sys.simulate()

    # Step 2b: insert pasteurization unit between saccharification and
    # R337 (Kubis et al. 2023, Appendix B). Must run AFTER the first
    # cbp_sys.simulate() so the slurry inlet has a populated mass flow.
    cbp_sys = _insert_pasteurization_unit(FE, cbp_sys)
    cbp_sys.simulate()

    # ------------------------------------------------------------------
    # Route biogas straight into the boiler.
    #
    # The raw NREL template wires biogas (from the WWT anaerobic
    # digester, R601) into a gas_mixer unit, but gas_mixer.outs[0]
    # (stream "s67") is dead-ended — never connected to BT — until
    # something wires it in. cbp_etj_biorefinery_poplar.py does this by
    # ALSO merging in etj_waste_gases; here there is no ETJ gas, so
    # gas_mixer's outlet is pure biogas and gets routed to BT.ins[1]
    # directly.
    # ------------------------------------------------------------------
    try:
        s67 = FE.stream.search("s67")
        if s67 is None:
            raise AttributeError("s67 stream not found in flowsheet")
        gas_mixer = s67.source
        if gas_mixer is None:
            raise AttributeError("s67 has no source unit")
        FE.BT.ins[1] = gas_mixer.outs[0]
        print("  [ethanol-only] Biogas connected: gas_mixer -> BT.ins[1]")
    except Exception as _e:
        print(f"  [ethanol-only] WARNING: biogas wiring failed ({_e}). "
              "BT.ins[1] remains whatever Build_Flowsheet() set it to.")

    integrated_sys = cbp_sys
    integrated_sys.simulate()

    # ------------------------------------------------------------------
    # TEA — ethanol is the sole liquid fuel product (no SAF/ETJ revenue).
    # OSBL_units matches cbp_etj_biorefinery_poplar.py's list exactly —
    # it already contains zero ETJ units.
    # ------------------------------------------------------------------
    OSBL_units = (
        FE.WWTC, FE.CWP, FE.CT, FE.PWC, FE.ADP,
        FE.T701, FE.T702, FE.P701, FE.P702, FE.M701, FE.FWT,
        FE.CSL_storage, FE.DAP_storage, FE.BT,
    )

    ethanol_stream = FE.stream.ethanol

    tea = create_etj_tea(integrated_sys, OSBL_units=OSBL_units)
    tea.operating_days = OPERATING_HOURS / 24  # override 330-day default; Lynd basis 8410 hr/yr

    # Two-pass MESP solve (mirrors CBP_Biorefinery_Poplar_BTR.py's
    # pattern): solve once, set price, resimulate, rebuild TEA, re-solve
    # to converge.
    MESP_kg = tea.solve_price(ethanol_stream)
    ethanol_stream.price = MESP_kg
    integrated_sys.simulate()
    tea = create_etj_tea(integrated_sys, OSBL_units=OSBL_units)
    tea.operating_days = OPERATING_HOURS / 24
    MESP_kg = tea.solve_price(ethanol_stream)
    ethanol_stream.price = MESP_kg
    MESP_gal = MESP_kg * ethanol_density_kggal

    # ------------------------------------------------------------------
    # Unit groups
    # ------------------------------------------------------------------
    UG = bst.process_tools.UnitGroup
    Area100 = UG('Area 100', (FE.U101,))
    Area337 = UG('Area 337 - CBP', (FE.R337, FE.PastPump, FE.PastHX,
                                     FE.PastTank1, FE.PastTank2))
    Area400 = UG('Area 400', (FE.D401, FE.H401, FE.D402, FE.P401,
                               FE.M402, FE.D403, FE.P402, FE.H402,
                               FE.U401, FE.H403, FE.S401, FE.P403))
    Area500 = UG('Area 500', (FE.WWTC,))
    Area600 = UG('Area 600', (FE.T701, FE.T702, FE.P701, FE.P702,
                               FE.M701, FE.FWT,
                               FE.CSL_storage, FE.DAP_storage))
    Area700 = UG('Area 700', (FE.BT,))
    Area800 = UG('Area 800', (FE.CWP, FE.CT, FE.PWC, FE.ADP, FE.CIP))

    areas = (Area100, Area337, Area400, Area500, Area600, Area700, Area800)
    AllAreas = UG('All areas', sum([a.units for a in areas], []))

    print(f"\n{'='*60}")
    print(f"Ethanol-only CBP + Distillation + Boiler Biorefinery — Poplar")
    print(f"{'='*60}")
    print(f"  MESP:                  ${MESP_gal:.3f}/gal ethanol")
    print(f"  CEPCI basis:           {cepci}")
    print(f"  Electricity price:     ${electricity_price*100:.2f} ¢/kWh")
    print(f"{'='*60}\n")

    return dict(
        sys            = integrated_sys,
        cbp_sys        = cbp_sys,
        etj_sys        = None,
        tea            = tea,
        F              = FE,
        baseline       = baseline,
        SAF_stream     = None,
        ethanol_stream = ethanol_stream,
        MESP_kg        = MESP_kg,
        MESP_gal       = MESP_gal,
        areas          = areas,
        AllAreas       = AllAreas,
    )


if __name__ == '__main__':
    _result = build_ethanol_only_biorefinery()
    print("MESP ($/gal ethanol):", _result['MESP_gal'])
