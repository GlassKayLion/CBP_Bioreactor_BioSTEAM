"""
test_get_actual_nmin.py

We know BinaryDistillation fails with 'stages > 100' at k=9, every pressure
tested. This script tries to get the REAL computed number instead of just
knowing it's "more than 100" -- by (1) reading the full exception in detail,
and (2) checking whether Rmin/Nmin end up stored as attributes on the
object even when construction ultimately fails, since BioSTEAM sometimes
computes and stores intermediate design values before raising.

Run:
    conda activate py39
    cd .../scenario_ii_implementation
    python3 test_get_actual_nmin.py
"""

import traceback
import biosteam as bst
import thermosteam as tmo

bst.settings.set_thermo(["Water", "Ethanol"], cache=True)


def build_combined_feed():
    wet_vapor = tmo.Stream("wet_ethanol_vapor", Water=6800, Ethanol=2650, phase="g", T=356.0)
    sieve_recycle = tmo.Stream("sieve_recycle", Water=1100, Ethanol=190, phase="l", T=320.0)
    combined = tmo.Stream("combined_equivalent_feed")
    combined.mix_from([wet_vapor, sieve_recycle])
    return combined


def main():
    feed = build_combined_feed()
    dist, bot = tmo.Stream("distillate"), tmo.Stream("bottoms")

    print("Building BinaryDistillation at P=3.1 atm, k=9 (the most generous")
    print("condition already tested) -- capturing the FULL traceback and")
    print("checking for stored Rmin/Nmin attributes even on failure.\n")

    D = None
    try:
        D = bst.units.BinaryDistillation(
            None, ins=feed, outs=(dist, bot), LHK=("Ethanol", "Water"),
            y_top=0.925, x_bot=0.0005, k=9, P=3.1 * 101325,
        )
        D.simulate()
        print("Unexpectedly succeeded this time -- N_stages:", D.N_stages)
    except Exception as e:
        print("=" * 70)
        print("FULL TRACEBACK:")
        print("=" * 70)
        traceback.print_exc()
        print()
        print("=" * 70)
        print("Checking for any Rmin/Nmin-like attributes stored on the")
        print("partially-built object before the failure:")
        print("=" * 70)
        if D is not None:
            for attr in dir(D):
                if any(k in attr.lower() for k in ("rmin", "nmin", "n_stages", "k_", "fenske", "underwood", "gilliland")):
                    try:
                        val = getattr(D, attr)
                        print(f"  D.{attr} = {val}")
                    except Exception as inner_e:
                        print(f"  D.{attr} -- could not read: {inner_e!r}")
        else:
            print("  Object was never constructed (failed inside __init__ "
                  "before returning) -- no attributes to inspect. See if "
                  "the traceback above shows the actual computed number "
                  "in a local variable at the point of the raise.")


if __name__ == "__main__":
    main()
