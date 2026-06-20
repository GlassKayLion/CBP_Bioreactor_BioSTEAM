#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
wrapper.py
==========
Standalone deterministic-simulation driver for the CBP-ETJ biorefinery demo.

Run from the demo/ directory:

    python wrapper.py

Loads parameters.json, builds the integrated biorefinery via the READ-ONLY
script cbp_etj_biorefinery_cornstover_regenerated.py, applies the named
parameter values onto the live BioSTEAM handles, re-simulates, solves the
SAF minimum fuel selling price (MFSP), and writes results.json plus
decomposition.json.

BioSTEAM handles (verified by live inspection of the running model, not
guessed):
  - CBP reactor                : F.R337  (BatchBioreactor3 subclass)
  - reactor effluent (beer)    : F.R337.outs[1]   (outs[0] is the vent gas)
  - glucose -> ethanol ferm. X : F.R337.fermentation[0].X   (baseline 0.882)
  - xylose  -> ethanol ferm. X : F.R337.fermentation[4].X   (baseline 0.850)
  - glucan  -> glucose solub. X: F.R337.solubilization[0].X (baseline 0.600)
  - xylan   -> xylose solub. X : F.R337.solubilization[8].X (baseline 0.600)
  - feedstock price            : F.stream['corn_stover'].price (= F.U101.ins[0])
  - hydrogen price             : F.stream.Hydrogen_In.price
  - electricity price          : bst.settings.electricity_price
  - SAF product stream         : F.stream.SAF
  - SAF density                : SAF_density_kggal (~2.858 kg/gal)
  - TEA                        : result['tea'] (cellulosic-ethanol TEA)
"""

import json
import logging
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Tuple

logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s [wrapper] %(levelname)s %(message)s",
)
log = logging.getLogger("wrapper")

# ---------------------------------------------------------------------------
# Path bootstrap
# ---------------------------------------------------------------------------
# The READ-ONLY biorefinery script lives in this demo/ directory, but it
# lazily imports CBP_Modified_Biorefinery (and a feedstock-specific
# cbp_reactor_hafi) from the Cornstover source folder at build time. That
# folder is NOT on sys.path by default, so we add it here. Verified by
# inspection: without it, build_integrated_biorefinery() raises
# ModuleNotFoundError: No module named 'CBP_Modified_Biorefinery'.
_HERE = Path(__file__).resolve().parent
_CBP_BIOREFINERY = _HERE.parent  # demo/ sits inside CBP_Biorefinery/
_CORNSTOVER_DIR = (
    _CBP_BIOREFINERY
    / "Biorefinery grouped by feedstock choice"
    / "Cornstover"
)
for _p in (str(_CORNSTOVER_DIR), str(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

PARAMS_PATH = _HERE / "parameters.json"
RESULTS_PATH = _HERE / "results.json"
DECOMP_PATH = _HERE / "decomposition.json"

# Fallback SAF density in kg/gal if the script constant is unavailable.
_SAF_DENSITY_FALLBACK_KG_PER_GAL = 2.97

# Titer solver configuration.
_TITER_TOLERANCE_GL = 0.5      # stop band around target (g/L)
_TITER_MISS_WARN_GL = 1.0      # warn if cap binds and miss exceeds this (g/L)
_CONVERSION_CAP = 0.99         # max allowed reaction conversion


def _load_parameters() -> Dict[str, float]:
    with open(PARAMS_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _ethanol_titer_gL(reactor: Any) -> float:
    """Ethanol concentration g/L in the CBP reactor beer (R337.outs[1])."""
    effluent = reactor.outs[1]
    vol_m3_per_hr = effluent.F_vol  # m3/hr == kL/hr
    if vol_m3_per_hr <= 0:
        return 0.0
    ethanol_kg_per_hr = effluent.imass["Ethanol"]
    # kg/hr divided by (m3/hr) == kg/m3 == g/L.
    return float(ethanol_kg_per_hr / vol_m3_per_hr)


def _sibling_conversion_sum(parallel_rxn: Any, idx: int) -> float:
    """Sum the conversions of every OTHER reaction in a ParallelReaction that
    shares the same reactant as reaction `idx`.

    Each reactant's total conversion (primary + all byproduct/oligomer/loss
    reactions sharing that reactant) must stay <= 1.0, or BioSTEAM raises
    InfeasibleRegion. The primary reaction we scale therefore cannot exceed
    (cap - this sibling sum).
    """
    reactant = parallel_rxn[idx].reactant
    total = 0.0
    for j, rxn in enumerate(parallel_rxn):
        if j == idx:
            continue
        if rxn.reactant == reactant:
            total += rxn.X
    return total


def _max_primary_conversion(parallel_rxn: Any, idx: int) -> float:
    """Largest conversion the primary reaction `idx` may take while keeping the
    summed per-reactant conversion at or below the global cap."""
    headroom = _CONVERSION_CAP - _sibling_conversion_sum(parallel_rxn, idx)
    return max(0.0, headroom)


def _apply_solubilization(reactor: Any, fraction: float) -> Tuple[float, float]:
    """Set the primary glucan and xylan solubilization conversions, clipped so
    that the total per-reactant conversion stays feasible.

    Returns the applied (glucan, xylan) conversions.
    """
    frac = max(0.0, float(fraction))
    glucan = min(frac, _max_primary_conversion(reactor.solubilization, 0))
    xylan = min(frac, _max_primary_conversion(reactor.solubilization, 8))
    reactor.solubilization[0].X = glucan  # Glucan + H2O -> Glucose
    reactor.solubilization[8].X = xylan   # Xylan + H2O -> Xylose
    return glucan, xylan


def _apply_glucose_yield(reactor: Any, yield_frac: float) -> float:
    """Set the glucose -> ethanol fermentation conversion, clipped feasibly."""
    frac = max(0.0, float(yield_frac))
    value = min(frac, _max_primary_conversion(reactor.fermentation, 0))
    reactor.fermentation[0].X = value  # Glucose -> 2 Ethanol + 2 CO2
    return value


def _solve_titer(
    system: Any,
    reactor: Any,
    target_gL: float,
    x_sol_base: List[float],
    x_ferm_base: List[float],
    sol_idx: List[int],
    ferm_idx: List[int],
) -> Tuple[float, bool]:
    """Scale solubilization AND fermentation primary conversions by a common
    multiplier k to hit the target ethanol titer.

    x_sol_base / x_ferm_base are the post-apply baseline conversions for the
    indices in sol_idx / ferm_idx. Returns (achieved_titer, cap_bound) where
    cap_bound is True when the upper bracket on k was limited by the 0.99 cap.
    """
    from scipy.optimize import brentq

    # Per-reaction feasible ceiling: each primary conversion plus the fixed
    # byproduct conversions sharing its reactant must stay <= the global cap.
    sol_caps = [_max_primary_conversion(reactor.solubilization, i) for i in sol_idx]
    ferm_caps = [_max_primary_conversion(reactor.fermentation, i) for i in ferm_idx]

    def set_k(k: float) -> None:
        for i, base, cap in zip(sol_idx, x_sol_base, sol_caps):
            reactor.solubilization[i].X = max(0.0, min(cap, k * base))
        for i, base, cap in zip(ferm_idx, x_ferm_base, ferm_caps):
            reactor.fermentation[i].X = max(0.0, min(cap, k * base))

    def titer_error(k: float) -> float:
        set_k(k)
        system.simulate()
        return _ethanol_titer_gL(reactor) - target_gL

    # k_max is the smallest multiplier that drives any scaled primary to its
    # own feasible ceiling (beyond this, set_k just clips and titer plateaus).
    ratios = []
    for base, cap in zip(x_sol_base + x_ferm_base, sol_caps + ferm_caps):
        if base > 0:
            ratios.append(cap / base)
    if not ratios:
        return _ethanol_titer_gL(reactor), False
    k_max = max(ratios)
    k_lo = 0.1

    err_lo = titer_error(k_lo)
    err_hi = titer_error(k_max)

    if abs(err_lo) <= _TITER_TOLERANCE_GL:
        return _ethanol_titer_gL(reactor), False
    if abs(err_hi) <= _TITER_TOLERANCE_GL:
        return _ethanol_titer_gL(reactor), True

    cap_bound = False
    if err_lo * err_hi > 0:
        # No sign change in [k_lo, k_max]: target unreachable within caps.
        # Pick the endpoint that gets closest and report cap binding.
        if abs(err_hi) <= abs(err_lo):
            set_k(k_max)
            system.simulate()
            cap_bound = True
        else:
            set_k(k_lo)
            system.simulate()
        return _ethanol_titer_gL(reactor), cap_bound

    k_star = brentq(titer_error, k_lo, k_max, xtol=1e-4, rtol=1e-4, maxiter=60)
    set_k(k_star)
    system.simulate()
    # If the solution sits at the cap, flag it.
    if abs(k_star - k_max) < 1e-3:
        cap_bound = True
    return _ethanol_titer_gL(reactor), cap_bound


def _build_decomposition(
    integrated_sys: Any,
    tea: Any,
    saf_stream: Any,
    mssp_gal: float,
    saf_density_kggal: float,
    operating_hours: float,
) -> Dict[str, Any]:
    """Replicate the MSSP cost-contribution breakdown from the script's
    __main__ block, computed live from the TEA object (not hardcoded).

    Component names match the required schema exactly.
    """
    hr = operating_hours
    saf_gal = saf_stream.F_mass / saf_density_kggal * hr  # gal/yr
    saf_kg = saf_stream.F_mass * hr                       # kg/yr
    mssp_kg = mssp_gal / saf_density_kggal

    voc = tea.VOC
    foc = tea.FOC
    mat_cost = tea.material_cost
    util_cost = tea.utility_cost

    feedstock_ids = ("corn_stover",)
    feed_cost = sum(
        s.cost for s in integrated_sys.feeds
        if s.ID in feedstock_ids and s.price
    ) * hr
    other_mat = mat_cost - feed_cost

    coproduct_rev = sum(
        s.cost for s in integrated_sys.products
        if s.price and s is not saf_stream
    ) * hr

    cf = tea.get_cashflow_table()
    op = cf[cf["Sales [MM$]"] > 0]

    def avg(col: str) -> float:
        return float(op[col].mean()) * 1e6  # $/yr

    avg_dep = avg("Depreciation [MM$]")
    avg_int = avg("Loan interest payment [MM$]")
    avg_tax = avg("Tax [MM$]")

    saf_revenue = mssp_kg * saf_kg
    roi = (
        saf_revenue
        - (voc + foc + avg_dep + avg_int + avg_tax)
        + coproduct_rev
    )

    bars = {
        "Feedstock": feed_cost,
        "Other variable op. costs": other_mat,
        "Utilities (net)": util_cost,
        "Co-product credits": -coproduct_rev,
        "Fixed operating costs": foc,
        "Depreciation": avg_dep,
        "Interest": avg_int,
        "Taxes": avg_tax,
        "Avg. return on investment": roi,
    }

    components = [
        {"name": name, "usd_per_gal": round(value / saf_gal, 6)}
        for name, value in bars.items()
    ]
    return {
        "components": components,
        "mssp_usd_per_gal": round(mssp_gal, 6),
    }


def main() -> int:
    start = time.time()
    warnings: List[str] = []
    try:
        params = _load_parameters()
        log.info("Loaded parameters: %s", params)

        import biosteam as bst
        import cbp_etj_biorefinery_cornstover_regenerated as biorefinery

        # --- Build the integrated biorefinery (simulates internally). ---
        log.info("Building integrated biorefinery (this takes a few minutes)...")
        result = biorefinery.build_integrated_biorefinery()
        integrated_sys = result["sys"]
        tea = result["tea"]
        flowsheet = result["F"]
        saf_stream = result["SAF_stream"]
        reactor = flowsheet.R337

        saf_density_kggal = getattr(
            biorefinery, "SAF_density_kggal", _SAF_DENSITY_FALLBACK_KG_PER_GAL
        )
        operating_hours = getattr(biorefinery, "operating_hours", 8410)

        # --- Apply price / electricity parameters (no resimulation needed
        #     for prices, but electricity affects utility costs). ---
        flowsheet.stream["corn_stover"].price = float(
            params["feedstock_price_usd_per_kg"]
        )
        flowsheet.stream.Hydrogen_In.price = float(params["h2_price_usd_per_kg"])
        bst.settings.electricity_price = float(params["electricity_price_usd_kwh"])

        # --- Apply solubilization and glucose-to-ethanol yield. ---
        _apply_solubilization(reactor, params["solubilization_fraction"])
        _apply_glucose_yield(reactor, params["glucose_to_ethanol_yield"])

        # --- Titer scaling solver. ---
        # Step a: record baselines AFTER applying solub + glucose yield.
        sol_idx = [0, 8]    # glucan->glucose, xylan->xylose (primary solub.)
        ferm_idx = [0, 4]   # glucose->ethanol, xylose->ethanol (primary ferm.)
        x_sol_base = [reactor.solubilization[i].X for i in sol_idx]
        x_ferm_base = [reactor.fermentation[i].X for i in ferm_idx]

        # Step b: simulate once and read current titer.
        integrated_sys.simulate()
        current_titer = _ethanol_titer_gL(reactor)
        target_titer = float(params["ethanol_titer_gL"])
        log.info("Titer before solve: %.2f g/L (target %.2f)",
                 current_titer, target_titer)

        # Step c/d/e: solve for k if outside tolerance band.
        if abs(current_titer - target_titer) > _TITER_TOLERANCE_GL:
            achieved_titer, cap_bound = _solve_titer(
                integrated_sys, reactor, target_titer,
                x_sol_base, x_ferm_base, sol_idx, ferm_idx,
            )
            log.info("Titer after solve: %.2f g/L (cap_bound=%s)",
                     achieved_titer, cap_bound)
            # Step f: warn if cap binds and target missed by > 1 g/L.
            if cap_bound and abs(achieved_titer - target_titer) > _TITER_MISS_WARN_GL:
                warnings.append(
                    "Ethanol titer target {:.1f} g/L not reachable within the "
                    "0.99 conversion cap; achieved {:.1f} g/L.".format(
                        target_titer, achieved_titer
                    )
                )
        else:
            achieved_titer = current_titer

        # --- Solve MFSP. ---
        mssp_kg = tea.solve_price(saf_stream)
        saf_stream.price = mssp_kg  # solve_price mutates price; pin it explicitly
        mssp_gal = mssp_kg * saf_density_kggal

        # --- Production rates. ---
        saf_mm_gal_yr = (
            saf_stream.F_mass / saf_density_kggal * operating_hours / 1e6
        )
        ethanol_density_kgm3 = getattr(
            biorefinery, "ETHANOL_DENSITY_KGL", 0.789
        ) * 1000.0
        gal_per_m3 = 1000.0 / getattr(biorefinery, "liter_per_gallon", 3.78541)
        ethanol_product = flowsheet.stream.ethanol_product
        ethanol_mm_gal_yr = (
            ethanol_product.F_mass / ethanol_density_kgm3
            * gal_per_m3 * operating_hours / 1e6
        )

        elapsed = time.time() - start

        results = {
            "mfsp_usd_per_gal": round(float(mssp_gal), 6),
            "saf_production_mm_gal_yr": round(float(saf_mm_gal_yr), 6),
            "ethanol_production_mm_gal_yr": round(float(ethanol_mm_gal_yr), 6),
            "simulation_seconds": round(float(elapsed), 3),
            "achieved_titer_gL": round(float(achieved_titer), 4),
            "parameters_applied": {
                "glucose_to_ethanol_yield": float(params["glucose_to_ethanol_yield"]),
                "ethanol_titer_gL": float(params["ethanol_titer_gL"]),
                "feedstock_price_usd_per_kg": float(params["feedstock_price_usd_per_kg"]),
                "h2_price_usd_per_kg": float(params["h2_price_usd_per_kg"]),
                "electricity_price_usd_kwh": float(params["electricity_price_usd_kwh"]),
                "solubilization_fraction": float(params["solubilization_fraction"]),
            },
            "warnings": warnings,
        }

        with open(RESULTS_PATH, "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=2)
        log.info("Wrote %s (MFSP=$%.2f/gal)", RESULTS_PATH.name, mssp_gal)

        # --- Cost decomposition. ---
        try:
            decomposition = _build_decomposition(
                integrated_sys, tea, saf_stream, mssp_gal,
                saf_density_kggal, operating_hours,
            )
            with open(DECOMP_PATH, "w", encoding="utf-8") as fh:
                json.dump(decomposition, fh, indent=2)
            log.info("Wrote %s", DECOMP_PATH.name)
        except Exception as exc:  # noqa: BLE001 - decomposition is best-effort
            log.warning("Decomposition failed: %s", exc)
            warnings.append("Cost decomposition failed: {}".format(exc))
            results["warnings"] = warnings
            with open(RESULTS_PATH, "w", encoding="utf-8") as fh:
                json.dump(results, fh, indent=2)

        return 0

    except Exception as exc:  # noqa: BLE001 - top-level guard writes error file
        tb = traceback.format_exc()
        log.error("Simulation failed: %s", exc)
        with open(RESULTS_PATH, "w", encoding="utf-8") as fh:
            json.dump({"error": str(exc), "traceback": tb}, fh, indent=2)
        return 1


if __name__ == "__main__":
    sys.exit(main())
