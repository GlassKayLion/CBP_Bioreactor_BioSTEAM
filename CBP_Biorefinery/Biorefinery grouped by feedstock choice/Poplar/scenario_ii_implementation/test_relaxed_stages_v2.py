"""
test_relaxed_stages_v2.py

CORRECTED VERSION -- the original test_relaxed_stages.py used
`col.boilup = b; col.simulate()` (in-place reassignment on a persistent
object). rectification_column.py's own docstring documents this as known
broken for this class: a normally-constructed RectificationColumn always
re-runs its internal grid search on .simulate(), ignoring manually-set
.reflux/.boilup entirely. Every "step" in the old script silently repeated
the same default search and returned identical results.

This version replicates the file's own verified-working pattern
(_trial_column, lines ~300-339 of rectification_column.py): build a FRESH
RectificationColumn per (reflux, boilup) point, pass reflux_guess/
boilup_guess at construction, then clear `trial._specifications = []`
BEFORE calling .simulate() -- this is what disables the automatic grid
search and makes it a single, real, direct rigorous solve at that exact
point.

Diagnostic only -- read-only against the real codebase, only builds fresh
disposable RectificationColumn objects.

Run:
    conda activate py39
    cd .../scenario_ii_implementation
    python3 test_relaxed_stages_v2.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import biosteam as bst
import thermosteam as tmo
from rectification_column import RectificationColumn

bst.settings.set_thermo(["Water", "Ethanol"], cache=True)

Y_TOP_TARGET, Y_TOP_TOL = 0.9, 0.02
X_BOT_TARGET, X_BOT_TOL = 0.1, 0.01


def hit(y_top, x_bot):
    return abs(y_top - Y_TOP_TARGET) <= Y_TOP_TOL and abs(x_bot - X_BOT_TARGET) <= X_BOT_TOL


def massfrac(stream, chem="Ethanol"):
    return stream.imass[chem] / stream.F_mass if stream.F_mass else 0.0


def make_feeds():
    # Same feeds used throughout the original investigation AND the file's
    # own __main__ smoke test (lines 443-444) -- keeps this comparable.
    wet_vapor = tmo.Stream("wet_ethanol_vapor", Water=6800, Ethanol=2650, phase="g", T=356.0)
    sieve_recycle = tmo.Stream("sieve_recycle", Water=1100, Ethanol=190, phase="l", T=320.0)
    return wet_vapor, sieve_recycle


def evaluate_one_point(n_stages, reflux, boilup):
    """
    Replicates RectificationColumn._trial_column's own verified pattern:
    fresh object, reflux_guess/boilup_guess at construction, clear
    _specifications before simulating so the automatic search never fires.
    """
    wet_vapor, sieve_recycle = make_feeds()
    trial = RectificationColumn(
        None, ins=[wet_vapor, sieve_recycle], outs=[".v", ".l"],
        wet_vapor_feed_stage=15, sieve_recycle_feed_stage=9,
        N_stages=n_stages,
        reflux_guess=reflux, boilup_guess=boilup,
    )
    trial._specifications = []  # <-- the critical step my first script was missing
    try:
        trial.simulate()
        vap, liq = trial.outs
        y_top = massfrac(vap)
        x_bot = massfrac(liq)
        converged = bool(getattr(trial, "converged", False))
        return {"reflux": reflux, "boilup": boilup, "y_top": y_top, "x_bot": x_bot,
                "converged": converged, "hit": hit(y_top, x_bot), "error": None}
    except Exception as e:
        return {"reflux": reflux, "boilup": boilup, "y_top": None, "x_bot": None,
                "converged": False, "hit": False, "error": repr(e)}


def run_grid_at_stage_count(n_stages, reflux_values=(2, 4, 8, 12), boilup_values=(0.5, 1, 2, 4, 8)):
    print("=" * 70)
    print(f"{n_stages} stages -- grid of real, direct single-point evaluations")
    print("(each point is a fresh object; no automatic search, no reused state)")
    print("=" * 70)

    results = []
    for r in reflux_values:
        for b in boilup_values:
            res = evaluate_one_point(n_stages, r, b)
            results.append(res)
            if res["error"]:
                print(f"  reflux={r:>4} boilup={b:>4}: FAILED -- {res['error']}")
            else:
                mark = " <-- HIT" if res["hit"] else ""
                print(f"  reflux={r:>4} boilup={b:>4}: y_top={res['y_top']:.4f} "
                      f"x_bot={res['x_bot']:.2e} converged={res['converged']}{mark}")

    n_total = len(results)
    n_converged = sum(1 for r in results if r["converged"])
    n_hit = sum(1 for r in results if r["hit"])
    print(f"\n  SUMMARY @ {n_stages} stages: {n_converged}/{n_total} converged=True, "
          f"{n_hit}/{n_total} jointly hit both targets\n")
    return n_converged, n_hit, n_total


if __name__ == "__main__":
    print("Testing whether relaxing stage count improves convergence.")
    print("Using the verified fresh-object-per-point pattern this time.\n")

    summary = {}
    for n_stages in (24, 30, 40):
        summary[n_stages] = run_grid_at_stage_count(n_stages)

    print("=" * 70)
    print("FINAL COMPARISON")
    print("=" * 70)
    for n_stages, (nc, nh, nt) in summary.items():
        print(f"  {n_stages} stages: {nc}/{nt} converged, {nh}/{nt} hit target")
