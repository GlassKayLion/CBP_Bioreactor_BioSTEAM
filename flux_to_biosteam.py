#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
flux_to_biosteam.py
===================
Turn a genome-scale (or enzyme-constrained) COBRApy model plus measured fluxes
into a BioSTEAM fermentation reaction set.

Pipeline (each stage is one function, so each can be run and checked alone):

  Stage 1  evaluate_fit()        model vs. measured fluxes (fluxomics)
  Stage 2  constrained_flux_state()   flux for every reaction -> exchange table
  Stage 3  batch_profile()       specific rates (mmol/gDW/h) x growth -> absolute
                                 concentrations over the run, run length, conversions
  Stage 4  build_spec()          conversions + stoichiometry per mol limiting substrate
  Stage 5  write_fermentation_script()   parallel-reaction script for BioSTEAM

Sign convention (COBRApy): a positive exchange flux means net secretion into the
medium and a negative flux means uptake, for exchange reactions written "met_e <=>".
Internally this script uses "secretion rate" q = -(coefficient of the extracellular
metabolite) * flux, so it also works for exchange reactions written the other way.

Units: fluxes mmol/gDW/h, growth rate 1/h, biomass gDW/L, concentrations mmol/L.

Model assumptions to keep in mind (also written to the output spec):
  * Specific rates are constant over the run (balanced exponential growth).
    Real batch runs have lag, inhibition and product toxicity.
  * A single limiting substrate sets the stoichiometric basis.
  * Species with |rate| below `trace_fraction` of the limiting-substrate rate are
    dropped and the dropped mass is reported.
  * carbon_channels() cross-checks its biomass-channel carbon share against an
    independent estimate from elemental_closure() (see
    _check_biomass_carbon_closure()) and raises if a dropped or ignored
    carbon-bearing species appears to have been folded into "biomass" carbon.
    Tune with 'carbon_closure_tolerance' in the config (default 0.02, i.e. 2%
    relative).
  * Stage 2 fixes any measured reaction that is part of the model's own
    optimization objective (growth/biomass, almost always) to its exact measured
    value instead of windowing it at +/- k*sd, so mu is pinned to your fluxomics
    data rather than drifting to whichever edge of the window pFBA's objective
    maximization prefers. See constrained_flux_state()'s docstring. Add reaction
    IDs to 'fixed_reactions' in the config to fix others exactly too.
  * run_pipeline() raises unless the growth/biomass reaction itself is one of your
    measured rows, so mu never silently falls back to an FBA-predicted value: a
    plain stoichiometric model has no representation of enzyme kinetics,
    regulation, or proteome/resource-allocation limits, so "fastest growth this
    stoichiometry permits" is not a substitute for a measured growth rate. Set
    'allow_unmeasured_growth_rate': true in the config to proceed without one
    anyway; spec['growth_rate_source'] records which case applied ('measured' or
    'fba_predicted').
"""

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

import cobra
from cobra.core.formula import elements_and_molecular_weights
from cobra.flux_analysis import pfba

EPS = 1e-9


# ----------------------------------------------------------------------------
# Model loading and helpers
# ----------------------------------------------------------------------------
def load_model(path: str) -> "cobra.Model":
    """Load .json / .xml / .sbml / .mat, or the bundled 'textbook' test model."""
    if path == "textbook":
        return cobra.io.load_model("textbook")
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError("Model file not found: {}".format(p))
    suffix = p.suffix.lower()
    if suffix == ".json":
        return cobra.io.load_json_model(str(p))
    if suffix in (".xml", ".sbml"):
        return cobra.io.read_sbml_model(str(p))
    if suffix == ".mat":
        return cobra.io.load_matlab_model(str(p))
    raise ValueError("Unsupported model format '{}'. Use .json, .xml/.sbml or .mat.".format(suffix))


def _elements(met: "cobra.Metabolite") -> Dict[str, float]:
    """Element counts of a metabolite ({} if the formula is missing or unparsable)."""
    try:
        return dict(met.elements)
    except Exception:  # noqa: BLE001 - formulas with R groups etc.
        return {}


def _mol_weight(elems: Dict[str, float]) -> float:
    """Molecular weight in g/mol from element counts (NaN when unknown)."""
    if not elems:
        return float("nan")
    try:
        return float(sum(n * elements_and_molecular_weights[e] for e, n in elems.items()))
    except KeyError:
        return float("nan")


def growth_reaction(model: "cobra.Model", override: Optional[str] = None) -> "cobra.Reaction":
    """The biomass reaction: an explicit ID, or the single reaction in the objective."""
    if override:
        return model.reactions.get_by_id(override)
    rxns = [r for r in model.reactions if abs(r.objective_coefficient) > 0]
    if len(rxns) != 1:
        raise ValueError(
            "Objective has {} reactions; set 'biomass_reaction' in the config.".format(len(rxns))
        )
    return rxns[0]


def secretion_rate(rxn: "cobra.Reaction", flux: float) -> Tuple["cobra.Metabolite", float]:
    """(extracellular metabolite, net rate into the medium in mmol/gDW/h)."""
    met = next(iter(rxn.metabolites))
    coef = rxn.metabolites[met]
    return met, -coef * flux


# ----------------------------------------------------------------------------
# Stage 1 and 2: model evaluation and constrained flux state
# ----------------------------------------------------------------------------
def read_measured(path: str, min_sd_fraction: float = 0.05, min_sd_abs: float = 1e-3) -> pd.DataFrame:
    """CSV with columns reaction_id, flux, sd (mmol/gDW/h, COBRApy sign convention)."""
    df = pd.read_csv(path)
    missing = {"reaction_id", "flux"} - set(df.columns)
    if missing:
        raise ValueError("Measured-flux CSV is missing columns: {}".format(sorted(missing)))
    if "sd" not in df.columns:
        df["sd"] = np.nan
    floor = np.maximum(min_sd_fraction * df["flux"].abs(), min_sd_abs)
    df["sd"] = df["sd"].where(df["sd"] > 0, floor).fillna(floor)
    return df


def _apply_measured(model: "cobra.Model", meas: pd.DataFrame, k: float) -> None:
    """Constrain measured reactions to flux +/- k*sd (call inside `with model:`)."""
    exchange_ids = {r.id for r in model.exchanges}
    for _, row in meas.iterrows():
        rxn = model.reactions.get_by_id(row["reaction_id"])
        lo, hi = row["flux"] - k * row["sd"], row["flux"] + k * row["sd"]
        if rxn.id not in exchange_ids:
            # For internal reactions keep the model's own directionality limits.
            lo, hi = max(lo, rxn.lower_bound), min(hi, rxn.upper_bound)
        rxn.bounds = (lo, hi)


def _feasible(model: "cobra.Model") -> bool:
    val = model.slim_optimize(error_value=float("nan"))
    return not math.isnan(val)


def evaluate_fit(
    model: "cobra.Model",
    meas: pd.DataFrame,
    input_ids: List[str],
    k: float,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Stage 1. Fix `input_ids` (e.g. substrate uptake) at their measured values, predict
    everything else with pFBA, and compare with the measurements (z = (pred - meas) / sd).

    Inputs are fixed exactly (no +/- k*sd window): they define the experimental
    condition, and a window would let pFBA pick the most favorable end of it. `k` is
    kept in the signature for symmetry with stage 2 but is not used here."""
    del k
    with model:
        _apply_measured(model, meas[meas["reaction_id"].isin(input_ids)], 0.0)
        if not _feasible(model):
            raise RuntimeError("Model is infeasible with only the input constraints {}.".format(input_ids))
        sol = pfba(model)
    pred = sol.fluxes
    rows = []
    for _, r in meas.iterrows():
        p = float(pred[r["reaction_id"]])
        rows.append(
            {
                "reaction_id": r["reaction_id"],
                "measured": r["flux"],
                "sd": r["sd"],
                "predicted": p,
                "residual": p - r["flux"],
                "z": (p - r["flux"]) / r["sd"],
                "role": "input" if r["reaction_id"] in input_ids else "validation",
            }
        )
    table = pd.DataFrame(rows)
    val = table[table["role"] == "validation"]
    summary = {
        "n_validation": int(len(val)),
        "n_within_2sd": int((val["z"].abs() <= 2).sum()) if len(val) else 0,
        "rmse": float(np.sqrt((val["residual"] ** 2).mean())) if len(val) else float("nan"),
    }
    return table, summary


def _objective_reaction_ids(model: "cobra.Model") -> List[str]:
    """IDs of reactions with a nonzero objective coefficient (usually just biomass)."""
    return [r.id for r in model.reactions if abs(r.objective_coefficient) > 0]


def _split_fixed_windowed(
    meas: pd.DataFrame, fixed_ids: List[str]
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    is_fixed = meas["reaction_id"].isin(fixed_ids)
    return meas[is_fixed], meas[~is_fixed]


def conflicting_measurements(
    model: "cobra.Model", meas: pd.DataFrame, k: float, fixed_ids: Optional[List[str]] = None
) -> List[str]:
    """If all measurements together are infeasible, list those whose removal restores
    feasibility (leave-one-out). An empty list with an infeasible model means several
    measurements conflict at once. `fixed_ids` is applied the same way as in
    constrained_flux_state, so the diagnosis matches the constraints actually used."""
    fixed_ids = fixed_ids or []
    culprits = []
    for rid in meas["reaction_id"]:
        with model:
            remaining = meas[meas["reaction_id"] != rid]
            fixed, windowed = _split_fixed_windowed(remaining, fixed_ids)
            _apply_measured(model, fixed, 0.0)
            _apply_measured(model, windowed, k)
            if _feasible(model):
                culprits.append(rid)
    return culprits


def constrained_flux_state(
    model: "cobra.Model", meas: pd.DataFrame, k: float, fixed_ids: Optional[List[str]] = None
) -> Tuple[pd.Series, Dict[str, Any]]:
    """Stage 2. pFBA flux vector with every measurement applied as flux +/- k*sd, except
    `fixed_ids`, which are pinned exactly to their measured value.

    Fixing matters for any measured reaction that is also part of the model's own
    optimization objective -- almost always true for growth/biomass. pFBA's first step
    maximizes that objective, so if such a reaction is only windowed, the solver pushes
    it to whichever edge of the window increases the objective, rather than sitting at
    the measured point. That silently decoupled the growth rate actually used downstream
    from the 13C-MFA value it was supposed to come from. `run_pipeline` calls this with
    `fixed_ids` set to every measured reaction that is part of the model's objective (see
    `_objective_reaction_ids`), so growth rate is now pinned rather than windowed. The
    same reasoning is why `evaluate_fit` (Stage 1) fixes its `input_ids` exactly instead
    of windowing them."""
    fixed_ids = fixed_ids or []
    info: Dict[str, Any] = {"used_measurements": list(meas["reaction_id"]), "fixed_reactions": list(fixed_ids)}
    fixed, windowed = _split_fixed_windowed(meas, fixed_ids)
    with model:
        _apply_measured(model, fixed, 0.0)
        _apply_measured(model, windowed, k)
        feasible = _feasible(model)
        sol = pfba(model) if feasible else None
    if not feasible:
        # Checked outside the constraint context above so the leave-one-out test starts
        # from the unconstrained model.
        culprits = conflicting_measurements(model, meas, k, fixed_ids)
        info["conflict_removal_restores_feasibility"] = culprits
        raise RuntimeError(
            "Measured fluxes are jointly infeasible in this model at +/-{} sd "
            "(with {} fixed exactly). Removing any one of these restores feasibility: {}. "
            "Increase sd_multiplier, correct the data, or check the medium.".format(
                k, fixed_ids or "none", culprits or "none (several conflict)"
            )
        )
    return sol.fluxes, info


def exchange_table(model: "cobra.Model", fluxes: pd.Series) -> pd.DataFrame:
    """One row per non-zero exchange: rate q (mmol/gDW/h, + = secreted) and formula data."""
    rows = []
    for rxn in model.exchanges:
        v = float(fluxes[rxn.id])
        if abs(v) < EPS:
            continue
        met, q = secretion_rate(rxn, v)
        elems = _elements(met)
        rows.append(
            {
                "reaction_id": rxn.id,
                "metabolite": met.id,
                "name": met.name,
                "formula": met.formula,
                "mw_g_per_mol": _mol_weight(elems),
                "n_carbon": elems.get("C", 0),
                "q_mmol_gDW_h": q,
                "elements": elems,
            }
        )
    return pd.DataFrame(rows)


def elemental_closure(exch: pd.DataFrame, mu: float) -> Dict[str, Any]:
    """Implied biomass composition from the exchange balance.

    Whatever the exchanges do not return must be in the new biomass, so
    implied[element] = -sum(q * n_element) / mu (mmol per gDW). A sane result
    (carbon near 0.45-0.5 g C/gDW, mass sum near 1 g/gDW) means the flux state
    and formulas are consistent; a strange one means a missing formula or exchange.
    """
    net: Dict[str, float] = {}
    missing_formula: List[str] = []
    for _, r in exch.iterrows():
        if not r["elements"]:
            missing_formula.append(r["metabolite"])
            continue
        for e, n in r["elements"].items():
            net[e] = net.get(e, 0.0) + r["q_mmol_gDW_h"] * n
    implied_mmol = {e: -v / mu for e, v in net.items()} if mu > EPS else {}
    implied_g = {
        e: v * elements_and_molecular_weights[e] / 1000.0 for e, v in implied_mmol.items()
    }
    total = float(sum(implied_g.values()))
    return {
        "implied_biomass_mmol_per_gDW": implied_mmol,
        "implied_biomass_g_per_gDW": implied_g,
        "carbon_g_per_gDW": implied_g.get("C", float("nan")),
        "total_tracked_mass_g_per_gDW": total,
        "metabolites_missing_formula": missing_formula,
    }


# ----------------------------------------------------------------------------
# Stage 3: absolute rates and the batch run
# ----------------------------------------------------------------------------
def _conc(t: np.ndarray, c0: float, q: float, mu: float, x0: float) -> np.ndarray:
    """Concentration (mmol/L) of a species with specific rate q at constant growth mu."""
    if mu > EPS:
        return c0 + (q / mu) * x0 * (np.exp(mu * t) - 1.0)
    return c0 + q * x0 * t


def _depletion_time(c0: float, q: float, mu: float, x0: float) -> float:
    """Time (h) at which a consumed species (q < 0) reaches zero; inf otherwise."""
    if q >= -EPS or c0 <= 0:
        return math.inf
    if mu > EPS:
        return math.log(1.0 + c0 * mu / (abs(q) * x0)) / mu
    return c0 / (abs(q) * x0)


def batch_profile(
    exch: pd.DataFrame,
    mu: float,
    x0_gDW_L: float,
    initial_mmol_L: Dict[str, float],
    t_end_h: Optional[float] = None,
    n_points: int = 200,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Stage 3. Time course of biomass and every exchanged species.

    initial_mmol_L is keyed by exchange reaction ID. Consumed species listed there
    can run out and end the run; consumed species not listed are assumed non-limiting.
    Output columns `<reaction>_mmol_L` are concentrations for listed species and the
    change since t = 0 for unlisted species (products start at zero by that convention).
    """
    q = dict(zip(exch["reaction_id"], exch["q_mmol_gDW_h"]))
    depletion = {rid: _depletion_time(c0, q.get(rid, 0.0), mu, x0_gDW_L)
                 for rid, c0 in initial_mmol_L.items()}
    finite = {rid: t for rid, t in depletion.items() if math.isfinite(t)}
    candidates = dict(finite)
    if t_end_h is not None:
        candidates["t_end"] = float(t_end_h)
    if not candidates:
        raise ValueError("No run end: give t_end_h or an initial concentration of a consumed species.")
    stop_reason = min(candidates, key=candidates.get)
    t_stop = candidates[stop_reason]

    t = np.linspace(0.0, t_stop, n_points)
    out = {"t_h": t, "biomass_gDW_L": x0_gDW_L * np.exp(mu * t) if mu > EPS else np.full_like(t, x0_gDW_L)}
    for rid, qi in q.items():
        conc = _conc(t, initial_mmol_L.get(rid, 0.0), qi, mu, x0_gDW_L)
        # Tracked species (initial concentration given) are concentrations and cannot go
        # below zero. For untracked species the column is the change since t = 0
        # (negative = consumed), because their starting concentration is unknown.
        out[rid + "_mmol_L"] = np.maximum(conc, 0.0) if rid in initial_mmol_L else conc
    df = pd.DataFrame(out)

    summary = {
        "t_stop_h": float(t_stop),
        "stop_reason": stop_reason,
        "biomass_final_gDW_L": float(df["biomass_gDW_L"].iloc[-1]),
        "conversion": {},
    }
    for rid, c0 in initial_mmol_L.items():
        if q.get(rid, 0.0) < -EPS and c0 > 0:
            summary["conversion"][rid] = float(1.0 - df[rid + "_mmol_L"].iloc[-1] / c0)
    return df, summary


# ----------------------------------------------------------------------------
# Stage 4: conversions + stoichiometry -> specification
# ----------------------------------------------------------------------------
def build_spec(
    exch: pd.DataFrame,
    mu: float,
    profile_summary: Dict[str, Any],
    limiting_rxn: str,
    biosteam_map: Dict[str, Optional[str]],
    biomass_id: str,
    trace_fraction: float = 1e-3,
) -> Dict[str, Any]:
    """Stoichiometry per mole of limiting substrate plus the run conversion.

    biosteam_map maps exchange reaction ID -> BioSTEAM chemical ID, or null to ignore
    (protons and similar). Any species above the trace threshold with no mapping is an
    error, so nothing is silently dropped.
    """
    q_s = float(exch.loc[exch["reaction_id"] == limiting_rxn, "q_mmol_gDW_h"].iloc[0])
    if q_s >= 0:
        raise ValueError("Limiting substrate {} is not being consumed (q={}).".format(limiting_rxn, q_s))
    basis = abs(q_s)

    coeff: Dict[str, float] = {}          # BioSTEAM ID -> mol per mol limiting substrate
    carbon: Dict[str, float] = {}         # BioSTEAM ID -> carbon atoms per molecule
    dropped, ignored = [], []
    mass_dropped = 0.0
    mass_total = 0.0

    for _, r in exch.iterrows():
        c = r["q_mmol_gDW_h"] / basis
        mw = r["mw_g_per_mol"]
        if not math.isnan(mw):
            mass_total += abs(c) * mw
        if r["reaction_id"] == limiting_rxn or abs(c) >= trace_fraction:
            if r["reaction_id"] not in biosteam_map:
                raise KeyError(
                    "No BioSTEAM mapping for exchange '{}' ({}, coefficient {:+.4f} per mol substrate). "
                    "Add it to 'biosteam_map' (use null to ignore).".format(r["reaction_id"], r["name"], c)
                )
            target = biosteam_map[r["reaction_id"]]
            if target is None:
                ignored.append({"reaction_id": r["reaction_id"], "coefficient": c, "n_carbon": r["n_carbon"]})
                continue
            coeff[target] = coeff.get(target, 0.0) + c
            carbon[target] = r["n_carbon"]
        else:
            dropped.append({"reaction_id": r["reaction_id"], "coefficient": c, "n_carbon": r["n_carbon"]})
            if not math.isnan(mw):
                mass_dropped += abs(c) * mw

    substrate_id = biosteam_map[limiting_rxn]
    if substrate_id is None:
        raise ValueError("The limiting substrate cannot be ignored in biosteam_map.")
    biomass_g_per_mol = 1000.0 * mu / basis   # gDW produced per mol substrate consumed

    return {
        "limiting_reaction": limiting_rxn,
        "limiting_biosteam_id": substrate_id,
        "biomass_biosteam_id": biomass_id,
        "conversion_limiting_substrate": profile_summary["conversion"].get(limiting_rxn),
        "t_stop_h": profile_summary["t_stop_h"],
        "stop_reason": profile_summary["stop_reason"],
        "stoichiometry_per_mol_substrate": coeff,      # negative = consumed
        "n_carbon": carbon,
        "biomass_g_per_mol_substrate": biomass_g_per_mol,
        "ignored_species": ignored,
        "dropped_trace_species": dropped,
        "dropped_mass_fraction": (mass_dropped / mass_total) if mass_total > 0 else float("nan"),
        "assumptions": [
            "Constant specific rates over the run (balanced exponential growth).",
            "Single limiting substrate; other consumed species assumed non-limiting unless an initial concentration was given.",
            "Stoichiometry is from the flux state; biomass composition is implied by the exchange balance.",
        ],
    }


def _check_biomass_carbon_closure(
    spec: Dict[str, Any], f_bm: float, nC_s: float, tolerance: float
) -> None:
    """Cross-check f_bm (the leftover substrate-carbon share carbon_channels()
    assigns to the biomass channel) against an independent estimate built from
    elemental_closure() and the growth-rate-derived biomass mass.

    f_bm is "whatever carbon isn't accounted for by the named, mapped products in
    build_spec()'s `coeff`" -- so it silently absorbs the carbon of any dropped-trace
    or ignored (biosteam_map -> null) species that happens to contain carbon.
    elemental_closure() is computed from the FULL exchange table, independent of the
    trace threshold or the BioSTEAM mapping, so the two estimates should agree if
    nothing carbon-bearing was mis-classified. A mismatch means real product carbon
    is being misattributed to biomass, which will bias BioSTEAM's yields.

    Silently returns if `spec` has no 'elemental_closure' entry (e.g. a hand-built
    spec passed directly to carbon_channels() in a test) -- there is nothing to
    check against in that case.
    """
    closure = spec.get("elemental_closure")
    if not closure:
        return
    c_g_per_gDW = closure.get("carbon_g_per_gDW")
    if c_g_per_gDW is None or not math.isfinite(c_g_per_gDW):
        return
    implied_share = (c_g_per_gDW * spec["biomass_g_per_mol_substrate"] / 12.011) / nC_s
    if implied_share <= EPS:
        return
    rel_diff = abs(f_bm - implied_share) / implied_share
    if rel_diff <= tolerance:
        return
    culprits = [
        d["reaction_id"]
        for d in spec.get("dropped_trace_species", []) + spec.get("ignored_species", [])
        if d.get("n_carbon", 0) > 0
    ]
    raise ValueError(
        "Biomass-channel carbon does not close: carbon_channels() assigns f_bm={:.4f} "
        "of the substrate's carbon to biomass, but elemental_closure() + the growth-rate-"
        "derived biomass mass independently implies {:.4f} ({:+.1%} relative difference; "
        "tolerance is {:.0%}). This usually means a carbon-bearing exchange was dropped as "
        "trace or mapped to null in 'biosteam_map' and its carbon is being silently counted "
        "as biomass instead. Carbon-bearing candidates: {}. Fix by lowering 'trace_fraction' "
        "or mapping these reactions explicitly.".format(
            f_bm, implied_share, rel_diff, tolerance, culprits or "none identified"
        )
    )


def carbon_channels(spec: Dict[str, Any], carbon_closure_tolerance: float = 0.02) -> List[Dict[str, Any]]:
    """Split the overall reaction into one channel per carbon-containing product.

    Each channel takes a share f_k of the substrate, where f_k is the fraction of the
    substrate carbon ending up in product k (biomass included). Non-carbon species
    (water, NH3, O2 ...) ride along in every channel at their overall per-mole
    coefficient. Weighted by X_k, the channels add up exactly to the overall reaction.
    Individual channels are NOT atom-balanced on their own; only their sum is.
    """
    s_id = spec["limiting_biosteam_id"]
    bm_id = spec["biomass_biosteam_id"]
    coeff, ncarb = spec["stoichiometry_per_mol_substrate"], spec["n_carbon"]
    nC_s = ncarb[s_id]
    if not nC_s:
        raise ValueError("Limiting substrate has no carbon; carbon channels are undefined.")

    consumed_carbon = [i for i, c in coeff.items() if c < 0 and ncarb.get(i, 0) > 0 and i != s_id]
    if consumed_carbon:
        raise ValueError(
            "Other carbon sources are consumed ({}); carbon channels need a single carbon substrate. "
            "Use the lumped reaction instead.".format(consumed_carbon)
        )
    products = {i: c for i, c in coeff.items() if c > 0 and ncarb.get(i, 0) > 0}
    shared = {i: c for i, c in coeff.items() if i != s_id and ncarb.get(i, 0) == 0}

    shares = {i: c * ncarb[i] / nC_s for i, c in products.items()}
    f_bm = 1.0 - sum(shares.values())   # carbon left over goes into biomass
    if f_bm < -1e-6:
        raise ValueError("Product carbon exceeds substrate carbon by {:.3g}; check the mapping.".format(-f_bm))
    f_bm = max(f_bm, 0.0)
    _check_biomass_carbon_closure(spec, f_bm, nC_s, carbon_closure_tolerance)

    x_total = spec["conversion_limiting_substrate"]
    channels = []
    for i in products:
        channels.append(
            {
                "name": "{} channel".format(i),
                "carbon_share": shares[i],
                "X": x_total * shares[i],
                "stoich": {s_id: -1.0, i: nC_s / ncarb[i], **shared},
                "biomass_g_per_mol_substrate": None,
            }
        )
    if f_bm > 1e-9:
        channels.append(
            {
                "name": "biomass channel",
                "carbon_share": f_bm,
                "X": x_total * f_bm,
                "stoich": {s_id: -1.0, **shared},
                "biomass_g_per_mol_substrate": spec["biomass_g_per_mol_substrate"] / f_bm,
            }
        )
    return channels


# ----------------------------------------------------------------------------
# Stage 5: BioSTEAM objects and generated script
# ----------------------------------------------------------------------------
def _reaction_string(stoich: Dict[str, float]) -> str:
    """'a A + b B -> c C' string from signed coefficients (negative = consumed)."""
    left = [(i, -c) for i, c in stoich.items() if c < 0]
    right = [(i, c) for i, c in stoich.items() if c > 0]

    def side(items):
        return " + ".join("{:.10g} {}".format(c, i) for i, c in items)

    return "{} -> {}".format(side(left), side(right))


def _channel_reaction(ch: Dict[str, Any], substrate: str, biomass_id: str, chemicals):
    """One BioSTEAM Reaction for a channel (biomass grams converted with the chemical's MW)."""
    from thermosteam import Reaction

    stoich = dict(ch["stoich"])
    if ch["biomass_g_per_mol_substrate"] is not None:
        stoich[biomass_id] = ch["biomass_g_per_mol_substrate"] / float(chemicals[biomass_id].MW)
    return Reaction(_reaction_string(stoich), substrate, ch["X"], chemicals)


def build_biosteam_reaction(
    spec: Dict[str, Any], chemicals, structure: str = "parallel", carbon_closure_tolerance: float = 0.02
):
    """Create the BioSTEAM Reaction (structure='lumped') or ParallelReaction ('parallel').

    `chemicals` must already contain every chemical ID in the spec, including the
    biomass chemical, and thermo must be set by the caller. 'parallel' re-derives the
    channels and so re-runs the biomass-carbon-closure check (see carbon_channels()).
    """
    from thermosteam import ParallelReaction, Reaction

    s_id, bm_id = spec["limiting_biosteam_id"], spec["biomass_biosteam_id"]
    if structure == "lumped":
        stoich = dict(spec["stoichiometry_per_mol_substrate"])
        stoich[bm_id] = spec["biomass_g_per_mol_substrate"] / float(chemicals[bm_id].MW)
        return Reaction(_reaction_string(stoich), s_id, spec["conversion_limiting_substrate"], chemicals)
    if structure != "parallel":
        raise ValueError("structure must be 'parallel' or 'lumped'.")
    channels = carbon_channels(spec, carbon_closure_tolerance)
    return ParallelReaction([_channel_reaction(ch, s_id, bm_id, chemicals) for ch in channels])


_SCRIPT_TEMPLATE = '''"""Fermentation reactions generated by flux_to_biosteam.py.

Source model: {source}
Run length from the flux state: {t_stop:.4f} h (ended by: {stop_reason}).
Overall conversion of {substrate}: {conversion:.6f}.
Only the SUM of the parallel channels is atom-balanced; single channels are not.
Assumptions: {assumptions}
"""
from thermosteam import ParallelReaction, Reaction

SUBSTRATE = {substrate!r}
BIOMASS_ID = {biomass_id!r}
RUN_TIME_H = {t_stop!r}  # use as the batch residence time

# X = fraction of the substrate fed that goes through the channel.
# biomass_g_per_mol_substrate: grams of biomass formed per mol substrate consumed
# in that channel (converted to mol with the biomass chemical's MW at call time).
CHANNELS = {channels}


def _reaction_string(stoich):
    left = ["{{:.10g}} {{}}".format(-c, i) for i, c in stoich.items() if c < 0]
    right = ["{{:.10g}} {{}}".format(c, i) for i, c in stoich.items() if c > 0]
    return "{{}} -> {{}}".format(" + ".join(left), " + ".join(right))


def get_fermentation_reactions(chemicals):
    """Return the ParallelReaction; `chemicals` must contain every ID used here."""
    mw_biomass = float(chemicals[BIOMASS_ID].MW)
    reactions = []
    for ch in CHANNELS:
        stoich = dict(ch["stoich"])
        if ch["biomass_g_per_mol_substrate"] is not None:
            stoich[BIOMASS_ID] = ch["biomass_g_per_mol_substrate"] / mw_biomass
        reactions.append(Reaction(_reaction_string(stoich), SUBSTRATE, ch["X"], chemicals))
    return ParallelReaction(reactions)
'''


def write_fermentation_script(
    spec: Dict[str, Any], path: Path, source: str, carbon_closure_tolerance: float = 0.02
) -> None:
    """Write a standalone module that rebuilds the reaction set for a BioSTEAM model."""
    import pprint

    channels = [
        {k: ch[k] for k in ("name", "carbon_share", "X", "stoich", "biomass_g_per_mol_substrate")}
        for ch in carbon_channels(spec, carbon_closure_tolerance)
    ]
    text = _SCRIPT_TEMPLATE.format(
        source=source,
        t_stop=spec["t_stop_h"],
        stop_reason=spec["stop_reason"],
        substrate=spec["limiting_biosteam_id"],
        biomass_id=spec["biomass_biosteam_id"],
        conversion=spec["conversion_limiting_substrate"],
        assumptions=" ".join(spec["assumptions"]),
        channels=pprint.pformat(channels, width=100, sort_dicts=False),
    )
    path.write_text(text, encoding="utf-8")


# ----------------------------------------------------------------------------
# Driver
# ----------------------------------------------------------------------------
def run_pipeline(cfg: Dict[str, Any], outdir: Path) -> Dict[str, Any]:
    outdir.mkdir(parents=True, exist_ok=True)
    model = load_model(cfg["model_path"])
    if cfg.get("objective"):
        model.objective = model.reactions.get_by_id(cfg["objective"])
    for rid, (lo, hi) in cfg.get("medium_bounds", {}).items():
        model.reactions.get_by_id(rid).bounds = (lo, hi)

    bio = growth_reaction(model, cfg.get("biomass_reaction"))
    limiting = cfg["limiting_substrate"]
    meas = read_measured(cfg["fluxomics_csv"])
    k = float(cfg.get("sd_multiplier", 2.0))
    inputs = cfg.get("fit_input_reactions", [limiting])

    # Safety check: mu is only "from your data" if the growth/biomass reaction is
    # itself one of your measured rows (Stage 2 then fixes it exactly, see below).
    # Without that row, mu falls out of the model's own growth-maximization objective
    # instead -- a plain stoichiometric model has no representation of enzyme kinetics,
    # regulation, or proteome/resource-allocation limits, so that prediction is not a
    # substitute for a measured growth rate. Fail loud by default rather than silently
    # substituting one for the other; set 'allow_unmeasured_growth_rate' in the config
    # to proceed anyway (e.g. deliberately exploring what the model predicts).
    growth_rate_source = "measured" if bio.id in set(meas["reaction_id"]) else "fba_predicted"
    if growth_rate_source == "fba_predicted" and not cfg.get("allow_unmeasured_growth_rate", False):
        raise ValueError(
            "Growth rate ('{biomass}') is not in your fluxomics CSV ('{csv}'), so mu would "
            "come from FBA's own growth-maximization objective rather than your measured "
            "data. Add a '{biomass}' row to the CSV (from your batch/chemostat kinetics -- "
            "this is standard companion data to 13C-MFA), or set "
            "'allow_unmeasured_growth_rate': true in the config if you intend to use an "
            "FBA-predicted growth rate on purpose.".format(biomass=bio.id, csv=cfg["fluxomics_csv"])
        )

    # Stage 1
    fit_table, fit_summary = evaluate_fit(model, meas, inputs, k)
    fit_table.to_csv(outdir / "stage1_fit_vs_measured.csv", index=False)

    # Stage 2. Any measured reaction that is also part of the model's optimization
    # objective (growth/biomass, almost always) is fixed exactly rather than windowed --
    # see constrained_flux_state's docstring for why a window on an optimized quantity
    # gets pushed to its edge instead of sitting at the measured value. Add reaction IDs
    # to the optional "fixed_reactions" config key to fix additional measured reactions
    # exactly for reasons specific to your data.
    fixed_ids = sorted(set(_objective_reaction_ids(model)) | set(cfg.get("fixed_reactions", [])))
    fluxes, s2_info = constrained_flux_state(model, meas, k, fixed_ids)
    fluxes.to_csv(outdir / "stage2_all_fluxes.csv", header=["flux_mmol_gDW_h"])
    exch = exchange_table(model, fluxes)
    exch.drop(columns=["elements"]).to_csv(outdir / "stage2_exchange_fluxes.csv", index=False)
    mu = float(fluxes[bio.id])
    closure = elemental_closure(exch, mu)

    # Stage 3
    b = cfg["batch"]
    initial = {}
    for rid, g_per_L in b.get("initial_g_per_L", {}).items():
        mw = float(exch.loc[exch["reaction_id"] == rid, "mw_g_per_mol"].iloc[0])
        initial[rid] = g_per_L / mw * 1000.0
    initial.update(b.get("initial_mmol_per_L", {}))
    profile, psum = batch_profile(exch, mu, float(b["x0_gDW_per_L"]), initial, b.get("t_end_h"))
    profile.to_csv(outdir / "stage3_batch_profile.csv", index=False)

    # Stage 4 and 5
    spec = build_spec(
        exch, mu, psum, limiting, cfg["biosteam_map"], cfg["biomass_biosteam_id"],
        float(cfg.get("trace_fraction", 1e-3)),
    )
    # elemental_closure must be on `spec` BEFORE carbon_channels() runs: that is what
    # lets _check_biomass_carbon_closure() cross-check f_bm against it.
    spec["growth_rate_1_per_h"] = mu
    spec["growth_rate_source"] = growth_rate_source
    spec["elemental_closure"] = closure
    spec["fit_summary"] = fit_summary
    tol = float(cfg.get("carbon_closure_tolerance", 0.02))
    spec["channels"] = carbon_channels(spec, tol) if cfg.get("write_channels", True) else []
    (outdir / "stage4_fermentation_spec.json").write_text(json.dumps(spec, indent=2, default=float))
    write_fermentation_script(spec, outdir / "fermentation_reactions.py", cfg["model_path"], tol)
    return spec


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config", help="JSON config (see config_example.json)")
    ap.add_argument("--outdir", default="flux_to_biosteam_out")
    args = ap.parse_args(argv)
    cfg = json.loads(Path(args.config).read_text())
    spec = run_pipeline(cfg, Path(args.outdir))
    print("growth rate {:.4f} 1/h [{}] | run length {:.2f} h ({}) | X({}) = {:.4f}".format(
        spec["growth_rate_1_per_h"], spec["growth_rate_source"], spec["t_stop_h"], spec["stop_reason"],
        spec["limiting_biosteam_id"], spec["conversion_limiting_substrate"]))
    print("carbon in biomass: {:.3f} g/gDW | dropped trace mass: {:.2%}".format(
        spec["elemental_closure"]["carbon_g_per_gDW"], spec["dropped_mass_fraction"]))
    print("outputs written to", args.outdir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
