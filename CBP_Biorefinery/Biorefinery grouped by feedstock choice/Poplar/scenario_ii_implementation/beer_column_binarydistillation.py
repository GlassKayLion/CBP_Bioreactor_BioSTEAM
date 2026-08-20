"""
beer_column_binarydistillation.py

Diagnostic/alternative model: the Kubis Scenario I beer column, built as
bst.BinaryDistillation instead of the condenser-less BeerStripperColumn
(bst.MESHDistillation with reflux=None).

============================================================================
IMPORTANT -- READ THIS BEFORE USING ANY RESULT FROM THIS SCRIPT
============================================================================
This is NOT a fidelity trade the way the rectification-column version is.
Kubis's actual Scenario I design SPECIFICALLY REMOVES this column's
condenser -- that's the whole point of the redesign, described directly in
the paper: "the overhead vapor condenser was omitted with wet ethanol vapor
leaving the top stage instead of a vapor side draw, resulting in a
conventional stripping column."

bst.BinaryDistillation cannot be built without a condenser -- there is no
supported way to omit it (confirmed directly against beer_stripper_column.py,
which is exactly why that file uses bst.MESHDistillation with reflux=None
instead). So this script does not approximate Kubis's beer column with a
simpler method -- it builds a DIFFERENT PHYSICAL DEVICE: a conventional
rectifying column with reflux, which is the REFERENCE-CASE column design
Kubis moved away from, not the Scenario I stripper.

Concretely, this means:
  - The upstream CO2-scrubber loop's whole purpose (compensating for the
    condenser-less column's reduced separation power) no longer applies the
    same way, since this version has its own separation capability via reflux.
  - Any condenser duty this version reports is REAL, but it is duty from a
    column Kubis's design does not have -- it is not "the same column's
    condenser, just modeled differently."

Use this for comparison/exploration (e.g. "what would a conventional beer
column look like here") -- not as a drop-in replacement for
BeerStripperColumn in the Scenario II build without discussing that
explicitly, since it changes what's actually being claimed about matching
Kubis's design.
============================================================================

Run:
    conda activate py39
    cd .../scenario_ii_implementation
    python3 beer_column_binarydistillation.py
"""

import inspect
import biosteam as bst
import thermosteam as tmo

bst.settings.set_thermo(["Water", "Ethanol"], cache=True)

X_BOT_TARGET = 0.001   # Kubis's one explicit spec for this column
P_TARGET_ATM = 3.2      # Kubis's Scenario I beer column pressure

# Kubis gives no explicit overhead purity target for the beer column (that's
# the rectification column's job) -- the reference design in
# BeerStripperColumn just lets whatever the stripper produces leave as vapor.
# For a condenser-equipped BinaryDistillation we need SOME overhead spec, so
# a high ethanol recovery target is used here as a stand-in, not as a value
# taken from the paper -- flagged explicitly, not asserted as Kubis's number.
Y_TOP_STANDIN = 0.90


def inspect_signature():
    print("=" * 70)
    print("Checking the real installed BinaryDistillation signature first")
    print("=" * 70)
    sig = inspect.signature(bst.units.BinaryDistillation.__init__)
    print(sig)
    print()


def build_beer_feed():
    # Same beer feed used in beer_stripper_column.py's own smoke test, for
    # direct comparability.
    return tmo.Stream("beer", Water=8000, Ethanol=400, T=350.0)


def build_column(P_atm, k=2):
    feed = build_beer_feed()
    dist, bot = tmo.Stream("distillate"), tmo.Stream("bottoms")
    try:
        D = bst.units.BinaryDistillation(
            None, ins=feed, outs=(dist, bot), LHK=("Ethanol", "Water"),
            Lr=0.95, Hr=0.7, k=k, P=P_atm * 101325,
        )
        print("  Built using Lr=0.95, Hr=0.7 (recovery-based stand-in).")
        return D, dist, bot
    except TypeError as e:
        print(f"  y_top=/x_bot= failed ({e!r}); trying Lr=/Hr= instead.")
        D = bst.units.BinaryDistillation(
            None, ins=feed, outs=(dist, bot), LHK=("Ethanol", "Water"),
            Lr=0.95, Hr=0.995, k=k, P=P_atm * 101325,
        )
        print("  Built using Lr=0.95, Hr=0.9995 (recovery-based stand-in).")
        return D, dist, bot


def massfrac(stream, chem="Ethanol"):
    return stream.imass[chem] / stream.F_mass if stream.F_mass else 0.0


def get_condenser_duty(D):
    for attr in ("condenser", "_condenser"):
        cond = getattr(D, attr, None)
        if cond is not None:
            try:
                return attr, cond.Q
            except AttributeError:
                pass
    if hasattr(D, "heat_utilities"):
        for hu in D.heat_utilities:
            if hu.duty and hu.duty < 0:
                return "heat_utilities (cooling)", hu.duty
    return None, None


def main():
    print("!" * 70)
    print("REMINDER: this builds a column WITH a condenser -- a different")
    print("physical device than Kubis's condenser-less Scenario I beer")
    print("column. See the module docstring before trusting this result.")
    print("!" * 70)
    print()

    inspect_signature()

    print("=" * 70)
    print(f"Building beer column as BinaryDistillation at {P_TARGET_ATM} atm")
    print("=" * 70)
    try:
        D, dist, bot = build_column(P_TARGET_ATM)
        D.simulate()
    except Exception as e:
        print(f"FAILED to build/simulate: {e!r}")
        return

    y_top_achieved = massfrac(dist)
    x_bot_achieved = massfrac(bot)
    n_stages = getattr(D, "N_stages", None)

    print(f"\n  N_stages (computed): {n_stages}")
    print(f"  y_top achieved: {y_top_achieved:.4f}  (stand-in target {Y_TOP_STANDIN})")
    print(f"  x_bot achieved: {x_bot_achieved:.6f}  (Kubis target {X_BOT_TARGET})")

    attr_name, duty = get_condenser_duty(D)
    if duty is not None:
        print(f"\n  Condenser duty found via '{attr_name}': {duty:,.0f} kJ/hr")
        print("  Real duty, but from a column Kubis's design doesn't have --")
        print("  see the module docstring before using this for heat recovery.")
    else:
        print("\n  Could not find a condenser duty via any checked attribute.")

    print("\nBottom line: this is a conventional (reference-case-style) beer")
    print("column, not the Scenario I stripper. Decide explicitly whether")
    print("that's actually what you want before using this result.")


if __name__ == "__main__":
    main()
