"""
rectification_column_binarydistillation.py

Diagnostic/alternative model: the Kubis Scenario I rectification column,
built as bst.BinaryDistillation (shortcut Fenske-Underwood-Gilliland
method) instead of the rigorous two-feed MESHDistillation-based
RectificationColumn class.

WHY: per the reprioritization toward getting a working heat-recovery loop
over exact stage-count fidelity to Kubis, and Hafi's suggestion to try
binary distillation directly.

KNOWN LIMITATION -- READ BEFORE TRUSTING THE RESULT:
BinaryDistillation is a single-feed shortcut model. Kubis's real
rectification column has TWO feeds at two different stages (wet ethanol
vapor at stage 16, molecular sieve reject at stage 10) -- a structural
detail the original six-hypothesis investigation found evidence is
SPECIFICALLY what lets the real column separate in only 24 stages despite
sitting near the ethanol/water azeotrope. This script combines the two
feeds into one equivalent feed via mass balance (same approach used in
test_binarydistillation_shortcut_pressure_sweep.py). That combination is a
real approximation, not a neutral simplification -- treat any "it works"
result here as evidence the shortcut method is USABLE, not as confirmation
it reproduces Kubis's real column.

Also uses BioSTEAM's own internal stage-count cap for this shortcut method
-- an earlier single-point test at 3.1 atm with default settings failed
with RuntimeError('cannot meet specifications! stages > 100'). This script
checks that ceiling directly and reports the real computed answer rather
than assuming a hard failure at every condition.

Run:
    conda activate py39
    cd .../scenario_ii_implementation
    python3 rectification_column_binarydistillation.py
"""

import inspect
import biosteam as bst
import thermosteam as tmo

bst.settings.set_thermo(["Water", "Ethanol"], cache=True)

Y_TOP_TARGET = 0.9255
X_BOT_TARGET = 0.01
P_TARGET_ATM = 1.0


def build_combined_feed():
    """Same two real feeds used throughout tonight's investigation, merged
    into one equivalent feed since BinaryDistillation is single-feed only."""
    wet_vapor = tmo.Stream("wet_ethanol_vapor", Water=6800, Ethanol=2650, phase="g", T=356.0)
    sieve_recycle = tmo.Stream("sieve_recycle", Water=1100, Ethanol=190, phase="l", T=320.0)
    combined = tmo.Stream("combined_equivalent_feed")
    combined.mix_from([wet_vapor, sieve_recycle])
    z = combined.imass["Ethanol"] / combined.F_mass
    print(f"Combined feed: F_mass={combined.F_mass:.1f} kg/hr, z_ethanol(mass)={z:.4f}")
    return combined


def inspect_signature():
    print("=" * 70)
    print("Checking the real installed BinaryDistillation signature first")
    print("=" * 70)
    sig = inspect.signature(bst.units.BinaryDistillation.__init__)
    print(sig)
    print()


def build_column(P_atm, k=9, Lr=None, Hr=None):
    """
    Attempts construction with y_top/x_bot kwargs first (matching Kubis's
    own spec language); falls back to Lr/Hr (recovery-based) if that's
    what the installed signature actually wants. Reports plainly which
    path was used, rather than silently assuming.
    """
    feed = build_combined_feed()
    dist, bot = tmo.Stream("distillate"), tmo.Stream("bottoms")
    try:
        D = bst.units.BinaryDistillation(
            None, ins=feed, outs=(dist, bot), LHK=("Ethanol", "Water"),
            y_top=Y_TOP_TARGET, x_bot=X_BOT_TARGET, k=k, P=P_atm * 101325,
        )
        print("  Built using y_top=/x_bot= kwargs.")
        return D, dist, bot
    except TypeError as e:
        print(f"  y_top=/x_bot= failed ({e!r}); trying Lr=/Hr= instead.")
        Lr = Lr if Lr is not None else 0.99
        Hr = Hr if Hr is not None else 0.9995
        D = bst.units.BinaryDistillation(
            None, ins=feed, outs=(dist, bot), LHK=("Ethanol", "Water"),
            Lr=Lr, Hr=Hr, k=k, P=P_atm * 101325,
        )
        print(f"  Built using Lr={Lr}, Hr={Hr} (recovery-based, not a direct "
              f"mass-fraction target -- achieved y_top/x_bot must be checked "
              f"post-simulation, not assumed).")
        return D, dist, bot


def massfrac(stream, chem="Ethanol"):
    return stream.imass[chem] / stream.F_mass if stream.F_mass else 0.0


def get_condenser_duty(D):
    """
    The actual point of this exercise: extract a usable condenser duty for
    the heat-recovery loop. Checks a few plausible attribute names rather
    than assuming one, and reports clearly if none are found.
    """
    for attr in ("condenser", "_condenser"):
        cond = getattr(D, attr, None)
        if cond is not None:
            try:
                duty = cond.Q
                return attr, duty
            except AttributeError:
                pass
    # Fall back to heat utilities if no direct condenser object is exposed
    if hasattr(D, "heat_utilities"):
        for hu in D.heat_utilities:
            if hu.duty and hu.duty < 0:  # cooling duty is typically negative
                return "heat_utilities (cooling)", hu.duty
    return None, None


def main():
    inspect_signature()

    print("=" * 70)
    print(f"Building rectification column as BinaryDistillation at "
          f"{P_TARGET_ATM} atm (Kubis's actual target pressure)")
    print("=" * 70)
    try:
        D, dist, bot = build_column(P_TARGET_ATM)
        D.simulate()
    except Exception as e:
        print(f"FAILED to build/simulate: {e!r}")
        print("If this is 'cannot meet specifications! stages > 100', that "
              "reproduces the known single-point failure from earlier "
              "tonight -- consider sweeping k (reflux ratio) higher, or "
              "pressure lower, using "
              "test_binarydistillation_shortcut_pressure_sweep.py.")
        return

    y_top_achieved = massfrac(dist)
    x_bot_achieved = massfrac(bot)
    print(D.design_results)  # includes N_stages, Lr, Hr, etc.
    n_stages = getattr(D, "N_stages", None)

    print(f"\n  N_stages (computed): {n_stages}")
    print(f"  y_top achieved: {y_top_achieved:.4f}  (target {Y_TOP_TARGET})")
    print(f"  x_bot achieved: {x_bot_achieved:.6f}  (target {X_BOT_TARGET})")

    attr_name, duty = get_condenser_duty(D)
    if duty is not None:
        print(f"\n  Condenser duty found via '{attr_name}': {duty:,.0f} kJ/hr")
        print("  (this is the number that would feed the heat-recovery loop --")
        print("   confirm sign/units before wiring it into pasteurization)")
    else:
        print("\n  Could not find a condenser duty via any checked attribute.")
        print("  Run `print([a for a in dir(D) if 'cond' in a.lower() or "
              "'duty' in a.lower() or 'heat' in a.lower()])` to find the "
              "right one manually.")

    print("\nReminder: this used a COMBINED single-equivalent feed, not "
          "Kubis's real two-feed structure. Treat this result as 'the "
          "shortcut method works/doesn't work', not as a faithful "
          "reproduction of the real column.")


if __name__ == "__main__":
    main()
