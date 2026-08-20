"""
test_relaxed_stages.py

Diagnostic only -- does NOT modify RectificationColumn.py or any other
existing file, and does NOT wire anything into the GSA sweep.

Question: does raising the rectification column's stage count above
Kubis's exact 24 (to 30, then 40) let the rigorous MESHDistillation solver
converge reliably near the target composition, where the fixed-at-24
investigation found a 100% failure rate?

Run this directly:
    conda activate py39
    cd .../scenario_ii_implementation
    python test_relaxed_stages.py

Safe to run repeatedly -- read-only against your real code, only ever
instantiates fresh, disposable RectificationColumn objects.
"""

import sys
import inspect
from pathlib import Path

# --- Path bootstrap, same ancestor-search pattern used elsewhere in this repo ---
def _find_ancestor_with_file(start, sentinel):
    current = Path(start).resolve()
    for _ in range(10):
        if (current / sentinel).exists():
            return current
        if current.parent == current:
            break
        current = current.parent
    raise FileNotFoundError(f"Could not find '{sentinel}' walking up from {start}")

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

import biosteam as bst
import thermosteam as tmo
from rectification_column import RectificationColumn

bst.settings.set_thermo(["Water", "Ethanol"], cache=True)

Y_TOP_TARGET, Y_TOP_TOL = 0.925, 0.02
X_BOT_TARGET, X_BOT_TOL = 0.0005, 0.001


def hit(y_top, x_bot):
    return abs(y_top - Y_TOP_TARGET) <= Y_TOP_TOL and abs(x_bot - X_BOT_TARGET) <= X_BOT_TOL


def massfrac(stream, chem="Ethanol"):
    return stream.imass[chem] / stream.F_mass if stream.F_mass else 0.0


def make_feeds():
    wet_vapor = tmo.Stream("wet_ethanol_vapor", Water=6800, Ethanol=2650, phase="g", T=356.0)
    sieve_recycle = tmo.Stream("sieve_recycle", Water=1100, Ethanol=190, phase="l", T=320.0)
    return wet_vapor, sieve_recycle


# --- Step 1: find out how to actually set stage count -----------------------
print("=" * 70)
print("STEP 1 -- inspecting RectificationColumn's constructor for the")
print("stage-count parameter (checking before guessing)")
print("=" * 70)
sig = inspect.signature(RectificationColumn.__init__)
print("Full constructor signature:")
print(" ", sig)
print()
print("Parameters that look stage-related:")
stage_param_candidates = [
    p for p in sig.parameters
    if "stage" in p.lower() or p.lower() in ("n", "k", "nstages")
]
for p in stage_param_candidates:
    print("  ->", p, "=", sig.parameters[p].default)
if not stage_param_candidates:
    print("  (none found by name -- checking class attributes instead)")
    for attr in dir(RectificationColumn):
        if "stage" in attr.lower():
            print("  class attribute:", attr)

STAGE_PARAM = None
if stage_param_candidates:
    STAGE_PARAM = "N_stages"
    print(f"\nUsing '{STAGE_PARAM}' as the stage-count kwarg for this test.")
else:
    print(
        "\nCould not auto-detect the stage-count parameter name. "
        "Look at the printed signature above, find the right kwarg "
        "yourself, and edit STAGE_PARAM below manually before rerunning."
    )
    STAGE_PARAM = "N_stages"  # <-- EDIT THIS if step 1's printout shows a different name

print()

# --- Step 2: warm-started boilup sweep at each stage count -------------------
def run_sweep_at_stage_count(n_stages, reflux_start=8, boilup_start=1.25,
                              step=0.05, n_steps_each_direction=20):
    print("=" * 70)
    print(f"STEP 2 -- warm-started boilup sweep at {n_stages} stages")
    print("=" * 70)

    kwargs = {STAGE_PARAM: n_stages}
    wet_vapor, sieve_recycle = make_feeds()
    try:
        col = RectificationColumn(
            None, ins=[wet_vapor, sieve_recycle], outs=[".v", ".l"],
            reflux_guess=reflux_start, boilup_guess=boilup_start,
            use_cache=True, **kwargs,
        )
        col.simulate()
    except Exception as e:
        print(f"  FAILED to even build/run at {n_stages} stages: {e!r}")
        print(f"  (if this is a TypeError about an unexpected keyword argument,")
        print(f"   STAGE_PARAM='{STAGE_PARAM}' is probably the wrong name --")
        print(f"   check STEP 1's signature printout above and fix it manually)")
        return

    n_converged = 0
    n_hit = 0
    n_total = 0
    results = []

    for direction in (+1, -1):
        b = boilup_start
        for i in range(n_steps_each_direction):
            b = boilup_start + direction * step * i
            if b <= 0:
                continue
            n_total += 1
            try:
                col.boilup = b  # warm-started: reuses col's current internal state
                col.simulate()
                y_top = massfrac(col.outs[0])
                x_bot = massfrac(col.outs[1])
                converged = bool(getattr(col, "converged", False))
                if converged:
                    n_converged += 1
                is_hit = hit(y_top, x_bot)
                if is_hit:
                    n_hit += 1
                results.append((b, y_top, x_bot, converged, is_hit))
            except Exception as e:
                results.append((b, None, None, False, False))

    print(f"\n  {n_stages} stages: {n_converged}/{n_total} converged=True, "
          f"{n_hit}/{n_total} jointly hit both targets")
    print(f"  First 10 steps:")
    for r in results[:10]:
        b, y, x, c, h = r
        if y is None:
            print(f"    boilup={b:.3f}: FAILED")
        else:
            print(f"    boilup={b:.3f}: y_top={y:.4f} x_bot={x:.2e} "
                  f"converged={c} {'<-- HIT' if h else ''}")
    return n_converged, n_hit, n_total


print("\n\nRunning at Kubis's original 24 stages first (baseline, for comparison):")
run_sweep_at_stage_count(24)

print("\n\nNow at 30 stages:")
run_sweep_at_stage_count(30)

print("\n\nNow at 40 stages:")
run_sweep_at_stage_count(40)

print("\n" + "=" * 70)
print("DONE. Compare the three convergence rates above. Report all three")
print("plainly -- including if STEP 1 couldn't auto-detect the stage")
print("parameter and you had to fix STAGE_PARAM by hand.")
print("=" * 70)
