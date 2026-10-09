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

        # Stage 2: growth rate and elemental closure.
        mu = spec["growth_rate_1_per_h"]
        mu_meas = meas_value(meas_path, "Biomass_Ecoli_core")
        check("stage 2 growth rate inside the measured +/-2 sd window", abs(mu - mu_meas) <= 2 * 0.05 * mu_meas + 1e-9,
              "mu = {:.4f} 1/h (measured {:.4f}; pFBA takes the top of the window)".format(mu, mu_meas))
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

    print("\nAll checks passed.")
    return 0


def meas_value(path: Path, rid: str) -> float:
    df = pd.read_csv(path)
    return float(df.loc[df["reaction_id"] == rid, "flux"].iloc[0])


if __name__ == "__main__":
    sys.exit(main())
