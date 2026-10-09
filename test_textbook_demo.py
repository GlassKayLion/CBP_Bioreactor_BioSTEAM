#!/usr/bin/env python3
"""
Self-test for flux_to_biosteam.py using COBRApy's bundled E. coli core ("textbook")
model and synthetic "measured" fluxes. It checks the arithmetic of each stage; it
does NOT validate any biology. Run:  python test_textbook_demo.py
"""
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

import cobra
from cobra.flux_analysis import pfba

import flux_to_biosteam as f2b

# ---------------------------------------------------------------------------
# Synthetic experiment: anaerobic E. coli core, glucose-limited, no CO2 uptake
# ---------------------------------------------------------------------------
MEDIUM = {"EX_o2_e": [0, 1000], "EX_co2_e": [0, 1000], "EX_glc__D_e": [-10, 0]}
BIOSTEAM_MAP = {
    "EX_glc__D_e": "Glucose", "EX_etoh_e": "Ethanol", "EX_ac_e": "AceticAcid",
    "EX_for_e": "FormicAcid", "EX_co2_e": "CO2", "EX_h2o_e": "Water",
    "EX_nh4_e": "NH3", "EX_pi_e": "H3PO4", "EX_h_e": None, "EX_lac__D_e": "LacticAcid",
}


def make_truth(tmp: Path) -> Path:
    model = cobra.io.load_model("textbook")
    for rid, (lo, hi) in MEDIUM.items():
        model.reactions.get_by_id(rid).bounds = (lo, hi)
    fl = pfba(model).fluxes
    ids = ["EX_glc__D_e", "EX_etoh_e", "EX_ac_e", "EX_for_e", "Biomass_Ecoli_core"]
    df = pd.DataFrame({"reaction_id": ids, "flux": [fl[i] for i in ids], "sd": np.nan})
    path = tmp / "measured.csv"
    df.to_csv(path, index=False)
    return path


def make_config(tmp: Path, meas: Path) -> dict:
    return {
        "model_path": "textbook",
        "medium_bounds": MEDIUM,
        "biomass_reaction": "Biomass_Ecoli_core",
        "limiting_substrate": "EX_glc__D_e",
        "fluxomics_csv": str(meas),
        "sd_multiplier": 2.0,
        "fit_input_reactions": ["EX_glc__D_e"],
        "batch": {"x0_gDW_per_L": 0.1, "initial_g_per_L": {"EX_glc__D_e": 20.0}},
        "biosteam_map": BIOSTEAM_MAP,
        "biomass_biosteam_id": "E_coli",
    }


def biosteam_chemicals():
    import thermosteam as tmo

    chems = tmo.Chemicals(["Water", "Glucose", "Ethanol", "AceticAcid", "FormicAcid", "LacticAcid", "CO2", "NH3", "H3PO4"])
    chems.append(tmo.Chemical("E_coli", phase="s", formula="CH1.8O0.5N0.2", search_db=False, default=True))
    chems.compile()
    tmo.settings.set_thermo(chems)
    return chems


def check(name: str, cond: bool, detail: str = "") -> None:
    print("[{}] {} {}".format("PASS" if cond else "FAIL", name, detail))
    if not cond:
        raise SystemExit(1)


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        meas_path = make_truth(tmp)
        cfg = make_config(tmp, meas_path)
        out = tmp / "out"
        spec = f2b.run_pipeline(cfg, out)

        # Stage 1: with only glucose fixed, pFBA should reproduce the synthetic data.
        fit = pd.read_csv(out / "stage1_fit_vs_measured.csv")
        val = fit[fit["role"] == "validation"]
        check("stage 1 validation z-scores small", (val["z"].abs() < 1e-3).all(),
              "max |z| = {:.2e}".format(val["z"].abs().max()))

        # Stage 2: growth rate and elemental closure. Biomass_Ecoli_core is also the
        # textbook model's optimization objective, so run_pipeline auto-fixes it exactly
        # (see _objective_reaction_ids) instead of windowing it at +/- k*sd. Before this
        # fix, pFBA's objective maximization pushed mu to the top of that window rather
        # than the measured point -- this check now demands the tight tolerance that
        # would have failed under the old windowed behavior.
        mu = spec["growth_rate_1_per_h"]
        mu_meas = meas_value(meas_path, "Biomass_Ecoli_core")
        check("stage 2 growth rate pinned to measured value (fixed, not windowed)",
              abs(mu - mu_meas) < 1e-6 * max(1.0, abs(mu_meas)),
              "mu = {:.6f} 1/h (measured {:.6f})".format(mu, mu_meas))

        # Widening sd_multiplier should NOT move mu at all, since it's fixed rather than
        # windowed -- this is the direct regression test for the original bug (mu used to
        # drift to the top of a wider window).
        cfg_wide = dict(cfg, sd_multiplier=20.0)
        spec_wide = f2b.run_pipeline(cfg_wide, tmp / "out_wide")
        check("growth rate unaffected by sd_multiplier once fixed",
              abs(spec_wide["growth_rate_1_per_h"] - mu_meas) < 1e-6 * max(1.0, abs(mu_meas)),
              "mu(wide) = {:.6f} vs measured {:.6f}".format(spec_wide["growth_rate_1_per_h"], mu_meas))
        check("growth_rate_source is 'measured' when biomass is a measured row",
              spec["growth_rate_source"] == "measured", spec["growth_rate_source"])

        # Safety check: drop the biomass row from the measured data entirely. Without it,
        # mu would come from FBA's own growth-maximization prediction rather than your
        # data, so run_pipeline should refuse by default rather than silently substituting
        # one for the other.
        no_growth = pd.read_csv(meas_path)
        no_growth = no_growth[no_growth["reaction_id"] != "Biomass_Ecoli_core"]
        ng_path = tmp / "no_growth.csv"
        no_growth.to_csv(ng_path, index=False)
        cfg_ng = dict(cfg, fluxomics_csv=str(ng_path))
        try:
            f2b.run_pipeline(cfg_ng, tmp / "out_ng")
            check("unmeasured growth rate raises by default", False)
        except ValueError as exc:
            check("unmeasured growth rate raises ValueError",
                  "Biomass_Ecoli_core" in str(exc) and "allow_unmeasured_growth_rate" in str(exc),
                  str(exc)[:140] + "...")

        # The explicit opt-out should let it through, and the spec should record that mu
        # is now an FBA prediction rather than a measurement.
        cfg_ng_allowed = dict(cfg_ng, allow_unmeasured_growth_rate=True)
        spec_ng = f2b.run_pipeline(cfg_ng_allowed, tmp / "out_ng2")
        check("allow_unmeasured_growth_rate lets the same run through",
              spec_ng["growth_rate_source"] == "fba_predicted", spec_ng["growth_rate_source"])

        c_frac = spec["elemental_closure"]["carbon_g_per_gDW"]
        print("       implied biomass carbon {:.3f} g/gDW (E. coli core is a toy; real biomass is ~0.45-0.5)".format(c_frac))

        # Stage 3: analytic profile vs numerical ODE integration.
        from scipy.integrate import solve_ivp

        exch = pd.read_csv(out / "stage2_exchange_fluxes.csv")
        q = dict(zip(exch["reaction_id"], exch["q_mmol_gDW_h"]))
        c0_glc = 20.0 / float(exch.loc[exch["reaction_id"] == "EX_glc__D_e", "mw_g_per_mol"].iloc[0]) * 1000
        rhs = lambda t, y: [mu * y[0]] + [q[r] * y[0] for r in q]
        y0 = [0.1] + [c0_glc if r == "EX_glc__D_e" else 0.0 for r in q]
        sol = solve_ivp(rhs, [0, spec["t_stop_h"]], y0, rtol=1e-10, atol=1e-12)
        prof = pd.read_csv(out / "stage3_batch_profile.csv")
        for j, r in enumerate(q, start=1):
            a, n = prof[r + "_mmol_L"].iloc[-1], sol.y[j, -1]
            n = max(n, 0.0) if r == "EX_glc__D_e" else n   # only tracked species are clipped at zero
            check("stage 3 analytic == ODE for {}".format(r), abs(a - n) < 1e-4 * max(1, abs(n)),
                  "{:.5f} vs {:.5f}".format(a, n))
        check("run ends at glucose depletion", spec["stop_reason"] == "EX_glc__D_e"
              and abs(spec["conversion_limiting_substrate"] - 1.0) < 1e-6,
              "t = {:.2f} h".format(spec["t_stop_h"]))

        # Stage 4/5: BioSTEAM reactions.
        import thermosteam as tmo

        chems = biosteam_chemicals()
        lumped = f2b.build_biosteam_reaction(spec, chems, "lumped")
        parallel = f2b.build_biosteam_reaction(spec, chems, "parallel")
        feed = lambda: tmo.Stream(None, Glucose=100.0, Water=2000.0, NH3=50.0, H3PO4=20.0, units="kmol/hr")
        s_l, s_p = feed(), feed()
        lumped(s_l)
        parallel(s_p)
        diff = np.abs(s_l.mol - s_p.mol).max()
        rel = diff / np.abs(s_l.mol).max()
        check("parallel channels sum to the lumped reaction", rel < 1e-9,
              "max diff {:.2e} kmol/h (relative {:.1e})".format(diff, rel))

        # Compare BioSTEAM outputs with the flux-state stoichiometry.
        consumed = 100.0 * spec["conversion_limiting_substrate"]
        for rid, bid in [("EX_etoh_e", "Ethanol"), ("EX_ac_e", "AceticAcid"), ("EX_for_e", "FormicAcid")]:
            expected = consumed * spec["stoichiometry_per_mol_substrate"][bid]
            got = s_p.imol[bid]
            check("BioSTEAM {} matches flux-state yield".format(bid), abs(got - expected) < 1e-6 * max(1, expected),
                  "{:.4f} vs {:.4f} kmol/h".format(got, expected))
        biomass_kg = s_p.imass["E_coli"]
        expected_bm = consumed * spec["biomass_g_per_mol_substrate"]  # kmol x g/mol = kg
        check("BioSTEAM biomass mass matches mu/q_s", abs(biomass_kg - expected_bm) < 1e-6 * expected_bm,
              "{:.3f} vs {:.3f} kg/h".format(biomass_kg, expected_bm))
        mass_err = abs(s_p.F_mass - feed().F_mass) / feed().F_mass
        print("       BioSTEAM mass balance error {:.3%} (protons ignored, NH4+/HPO4-- mapped to NH3/H3PO4)".format(mass_err))
        check("BioSTEAM mass balance within 3%", mass_err < 0.03)

        # Generated script builds the same reaction as the in-memory builder.
        script = out / "fermentation_reactions.py"
        mod_spec = importlib.util.spec_from_file_location("fermentation_reactions", script)
        mod = importlib.util.module_from_spec(mod_spec)
        mod_spec.loader.exec_module(mod)
        s_g = feed()
        mod.get_fermentation_reactions(chems)(s_g)
        check("generated script reproduces the reaction", np.abs(s_g.mol - s_p.mol).max() / np.abs(s_p.mol).max() < 1e-9)

        # Error paths.
        bad_map = dict(BIOSTEAM_MAP)
        del bad_map["EX_for_e"]
        try:
            f2b.build_spec(exch.assign(elements=[{}] * len(exch)), mu, {"conversion": {"EX_glc__D_e": 1.0}, "t_stop_h": 1, "stop_reason": "x"},
                           "EX_glc__D_e", bad_map, "E_coli")
            check("unmapped species raises", False)
        except KeyError as exc:
            check("unmapped species raises KeyError", "EX_for_e" in str(exc))

        conflict = pd.read_csv(meas_path)
        conflict.loc[conflict["reaction_id"] == "EX_etoh_e", "flux"] = 30.0  # impossible at 10 mmol glucose
        cpath = tmp / "conflict.csv"
        conflict.to_csv(cpath, index=False)
        cfg2 = dict(cfg, fluxomics_csv=str(cpath))
        try:
            f2b.run_pipeline(cfg2, tmp / "out2")
            check("conflicting data raises", False)
        except RuntimeError as exc:
            check("conflicting data raises RuntimeError", "EX_etoh_e" in str(exc), str(exc)[:110] + "...")

        # Biomass-carbon-closure check. At the default trace_fraction nothing is
        # dropped, so f_bm (carbon_channels' residual share) and the independent
        # elemental_closure()-based estimate should agree almost exactly.
        closure = spec["elemental_closure"]
        f_bm = next(ch["carbon_share"] for ch in spec["channels"] if ch["name"] == "biomass channel")
        nC_s = spec["n_carbon"]["Glucose"]
        implied_share = (closure["carbon_g_per_gDW"] * spec["biomass_g_per_mol_substrate"] / 12.011) / nC_s
        rel = abs(f_bm - implied_share) / implied_share
        check("biomass carbon closure agrees at default trace_fraction", rel < 1e-3,
              "f_bm={:.6f} implied={:.6f} rel={:.2e}".format(f_bm, implied_share, rel))

        # Force trace_fraction high enough to drop the carbon-bearing lactate exchange
        # (coefficient ~0.007 mol/mol glucose here -- the smallest of the carbon-bearing
        # exchanges now that mu is pinned exactly; this crossover point shifted slightly
        # from an earlier version of this test because fixing mu instead of windowing it
        # changes the whole parsimonious flux distribution, not just the biomass flux)
        # and confirm the check catches it.
        cfg3 = dict(cfg, trace_fraction=0.13)
        try:
            f2b.run_pipeline(cfg3, tmp / "out3")
            check("dropped-carbon closure mismatch raises", False)
        except ValueError as exc:
            check("dropped-carbon closure mismatch raises ValueError",
                  "EX_lac__D_e" in str(exc) and "does not close" in str(exc), str(exc)[:140] + "...")

        # The same run with a loosened tolerance should go through (the mismatch is
        # real, not a bug in the check -- widening the tolerance just accepts it).
        cfg4 = dict(cfg, trace_fraction=0.13, carbon_closure_tolerance=0.20)
        spec4 = f2b.run_pipeline(cfg4, tmp / "out4")
        check("loosened tolerance lets the same run through", spec4 is not None)

    print("\nAll checks passed.")
    return 0


def meas_value(path: Path, rid: str) -> float:
    df = pd.read_csv(path)
    return float(df.loc[df["reaction_id"] == rid, "flux"].iloc[0])


if __name__ == "__main__":
    sys.exit(main())
