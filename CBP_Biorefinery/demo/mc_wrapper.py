#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mc_wrapper.py
=============
Standalone Monte Carlo uncertainty driver for the CBP-ETJ biorefinery demo.

Run from the demo/ directory:

    python mc_wrapper.py

Builds the integrated biorefinery, applies the current slider values from
parameters.json as the deterministic anchor, then runs a Latin Hypercube
Monte Carlo (N=100) using the existing model builder and parameter
distributions in gsa_saf_hafi.py / parameters.py.

Reuses (verified by inspection of gsa_saf_hafi.py):
  - Construct_Model_At_Scales_SAF([10], integrated_sys, F, tea, baseline,
        feedstock_name='corn_stover')  -> [model]
  - model.sample(N, 'L', problem=problem); model.load_samples(samples)
  - model._evaluate_sample(sample, convergence_model)  (per-sample loop so we
        can stream progress to stderr every 10 samples)
  - The ConvergenceModel.load_responses stub (from Run_simulation_SAF) that
        works around the BioSTEAM 2.44.3 recycle-count mismatch on this system.
  - model.spearman_r(filter='omit nan') for Spearman rho.

MSSP metric column in model.table: ('-', 'Minimum SAF selling price [USD/Gal]').

Progress lines to stderr every 10 samples:
    Sample 30/100 complete, MFSP=$5.21/gal, elapsed 92s
"""

import json
import logging
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s [mc_wrapper] %(levelname)s %(message)s",
)
log = logging.getLogger("mc_wrapper")

_HERE = Path(__file__).resolve().parent
_CBP_BIOREFINERY = _HERE.parent
_CORNSTOVER_DIR = (
    _CBP_BIOREFINERY
    / "Biorefinery grouped by feedstock choice"
    / "Cornstover"
)
for _p in (str(_CORNSTOVER_DIR), str(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

PARAMS_PATH = _HERE / "parameters.json"
MC_RESULTS_PATH = _HERE / "mc_results.json"

N_SAMPLES = 100
PROGRESS_EVERY = 10
_CONVERSION_CAP = 0.99

MSSP_COLUMN = ("-", "Minimum SAF selling price [USD/Gal]")


def _load_parameters() -> Dict[str, float]:
    with open(PARAMS_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _label_for_parameter(element_id: str, param_name: str) -> str:
    """Map a BioSTEAM model parameter to the demo's tornado-plot label."""
    eid = (element_id or "").lower()
    pname = (param_name or "").lower()
    if eid == "hydrogen_in" or "h2" in pname or "hydrogen" in pname:
        return "H2 price"
    if eid == "rn":
        return "RN price"
    if eid == "rd":
        return "RD price"
    if eid in ("corn_stover", "cornstover") or "feedstock" in pname or "lignocellulose" in pname:
        return "Feedstock price"
    if "electric" in eid or "electric" in pname:
        return "Electricity price"
    if eid == "saf":
        return "SAF price"
    # Fall back to a readable composite label.
    base = element_id if element_id else param_name
    return "{}: {}".format(base, param_name) if param_name else str(base)


def _apply_anchor(flowsheet: Any, params: Dict[str, float]) -> None:
    """Apply the current slider values as the deterministic MC anchor.

    Mirrors wrapper.py's parameter application (same BioSTEAM handles), so the
    Monte Carlo varies parameters around the user's current operating point.
    """
    import biosteam as bst

    reactor = flowsheet.R337

    flowsheet.stream["corn_stover"].price = float(params["feedstock_price_usd_per_kg"])
    flowsheet.stream.Hydrogen_In.price = float(params["h2_price_usd_per_kg"])
    bst.settings.electricity_price = float(params["electricity_price_usd_kwh"])

    def sibling_sum(parallel_rxn: Any, idx: int) -> float:
        reactant = parallel_rxn[idx].reactant
        return sum(
            rxn.X for j, rxn in enumerate(parallel_rxn)
            if j != idx and rxn.reactant == reactant
        )

    def max_primary(parallel_rxn: Any, idx: int) -> float:
        return max(0.0, _CONVERSION_CAP - sibling_sum(parallel_rxn, idx))

    sol = float(params["solubilization_fraction"])
    reactor.solubilization[0].X = min(sol, max_primary(reactor.solubilization, 0))
    reactor.solubilization[8].X = min(sol, max_primary(reactor.solubilization, 8))

    glu = float(params["glucose_to_ethanol_yield"])
    reactor.fermentation[0].X = min(glu, max_primary(reactor.fermentation, 0))


def _percentile(sorted_vals: List[float], pct: float) -> float:
    """Linear-interpolated percentile of an already-sorted list."""
    if not sorted_vals:
        return float("nan")
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    rank = pct / 100.0 * (len(sorted_vals) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = rank - lo
    return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac


def main() -> int:
    start = time.time()
    try:
        params = _load_parameters()
        log.info("Loaded parameters: %s", params)

        import numpy as np
        import cbp_etj_biorefinery_cornstover_regenerated as biorefinery
        from gsa_saf_hafi import Construct_Model_At_Scales_SAF

        log.info("Building integrated biorefinery...")
        result = biorefinery.build_integrated_biorefinery()
        integrated_sys = result["sys"]
        tea = result["tea"]
        flowsheet = result["F"]
        baseline = result["baseline"]

        _apply_anchor(flowsheet, params)
        integrated_sys.simulate()

        log.info("Constructing GSA model...")
        models = Construct_Model_At_Scales_SAF(
            [10], integrated_sys, flowsheet, tea, baseline,
            feedstock_name="corn_stover",
        )
        model = models[0]

        # --- Latin Hypercube sampling. ---
        np.random.seed()
        problem = model.problem()
        samples = model.sample(N_SAMPLES, "L", problem=problem)
        model.load_samples(samples)

        # --- ConvergenceModel.load_responses stub (BioSTEAM 2.44.3 fix). ---
        # Without this, load_responses() runs two simulate() passes whose
        # recycle-variable counts disagree on this integrated system, raising
        # a ValueError. The stub clears responses so per-sample convergence
        # falls back to standard sequential-modular behaviour (last converged
        # state as the initial guess).
        from biosteam.evaluation._prediction import ConvergenceModel as _CM
        orig_load_responses = _CM.load_responses

        def _stub(self):
            self.responses = set()
            self.data = {"samples": [], "actual": {}, "predicted": {}}

        _CM.load_responses = _stub

        # Replicate Model.evaluate's loop manually so we can stream progress,
        # then write the collected metric values into model.table exactly the
        # way evaluate() does (table[var_indices(metrics)] = values). Without
        # this final assignment the table stays at its zero-initialised state
        # and Spearman sees a constant MSSP column.
        from biosteam.evaluation._model import var_indices, replace_nones

        mssp_values: List[float] = []
        try:
            convergence_model = _CM(
                system=model.system,
                predictors=model.parameters,
                model_type=model.default_convergence_model,
            )
            sample_array = model._samples
            index = model._index
            n_total = len(index)
            values: List[Any] = [None] * n_total
            done = 0
            try:
                for i in index:
                    values[i] = model._evaluate_sample(sample_array[i], convergence_model)
                    mssp = None
                    if values[i] is not None:
                        try:
                            mssp = float(values[i][0])  # MSSP is the first metric
                        except (TypeError, ValueError, IndexError):
                            mssp = None
                    if mssp is not None and np.isfinite(mssp):
                        mssp_values.append(mssp)
                    done += 1
                    if done % PROGRESS_EVERY == 0 or done == n_total:
                        elapsed = time.time() - start
                        last = mssp if (mssp is not None and np.isfinite(mssp)) else float("nan")
                        print(
                            "Sample {}/{} complete, MFSP=${:.2f}/gal, elapsed {:.0f}s".format(
                                done, n_total, last, elapsed
                            ),
                            file=sys.stderr,
                            flush=True,
                        )
            finally:
                model.table[var_indices(model._metrics)] = replace_nones(
                    values, [np.nan] * len(model.metrics)
                )
        finally:
            _CM.load_responses = orig_load_responses

        # --- Pull the full MSSP column from the now-populated table. ---
        table = model.table
        col_mssp = None
        for col in table.columns:
            if isinstance(col, tuple) and len(col) == 2 and \
                    "Minimum SAF selling price" in str(col[1]):
                col_mssp = col
                break
        if col_mssp is not None:
            series = table[col_mssp].dropna()
            mssp_clean = [float(v) for v in series.values if np.isfinite(v)]
        else:
            mssp_clean = mssp_values

        mssp_clean_sorted = sorted(mssp_clean)
        arr = np.array(mssp_clean, dtype=float) if mssp_clean else np.array([np.nan])

        distribution = {
            "median": round(float(np.median(arr)), 6),
            "mean": round(float(np.mean(arr)), 6),
            "std": round(float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0, 6),
            "p5": round(_percentile(mssp_clean_sorted, 5), 6),
            "p95": round(_percentile(mssp_clean_sorted, 95), 6),
            "min": round(float(np.min(arr)), 6),
            "max": round(float(np.max(arr)), 6),
        }

        # --- Spearman correlations on MSSP; top 5 by |rho|. ---
        top_drivers: List[Dict[str, Any]] = []
        try:
            df_rho, _df_p = model.spearman_r(filter="omit nan")
            rho_col = None
            for col in df_rho.columns:
                if isinstance(col, tuple) and "Minimum SAF selling price" in str(col[1]):
                    rho_col = col
                    break
                if "Minimum SAF selling price" in str(col):
                    rho_col = col
                    break
            if rho_col is not None:
                rho_series = df_rho[rho_col]
                ranked = []
                for param, rho in zip(model.parameters, rho_series.values):
                    if rho is None or (isinstance(rho, float) and np.isnan(rho)):
                        continue
                    element_id = getattr(param.element, "ID", str(param.element))
                    label = _label_for_parameter(element_id, param.name)
                    dist = getattr(param, "distribution", None)
                    try:
                        lower = float(dist.lower) if dist is not None else None
                        upper = float(dist.upper) if dist is not None else None
                        units = getattr(param, "units", "") or ""
                        rng = "{:.4g}-{:.4g} {}".format(lower, upper, units).strip()
                    except (AttributeError, TypeError, ValueError):
                        rng = str(dist) if dist is not None else ""
                    ranked.append({"label": label, "rho": float(rho), "range": rng})
                ranked.sort(key=lambda d: abs(d["rho"]), reverse=True)
                top_drivers = ranked[:5]
                for d in top_drivers:
                    d["rho"] = round(d["rho"], 4)
        except Exception as exc:  # noqa: BLE001 - drivers are best-effort
            log.warning("Spearman computation failed: %s", exc)

        elapsed = time.time() - start
        mc_results = {
            "n_samples": N_SAMPLES,
            "elapsed_seconds": round(float(elapsed), 3),
            "samples": mssp_clean,
            "mssp_distribution": distribution,
            "top_drivers": top_drivers,
        }
        with open(MC_RESULTS_PATH, "w", encoding="utf-8") as fh:
            json.dump(mc_results, fh, indent=2)
        log.info("Wrote %s (%d valid samples, median $%.2f/gal)",
                 MC_RESULTS_PATH.name, len(mssp_clean), distribution["median"])
        return 0

    except Exception as exc:  # noqa: BLE001 - top-level guard
        tb = traceback.format_exc()
        log.error("Monte Carlo failed: %s", exc)
        with open(MC_RESULTS_PATH, "w", encoding="utf-8") as fh:
            json.dump({"error": str(exc), "traceback": tb}, fh, indent=2)
        return 1


if __name__ == "__main__":
    sys.exit(main())
