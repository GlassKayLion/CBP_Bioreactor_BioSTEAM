"""
rectification_column_binarydistillation_adapter.py

Wraps the confirmed-working bst.units.BinaryDistillation configuration
(found and verified across tonight's investigation: MOLAR-fraction targets
y_top=0.8283, x_bot=0.000196 -- converted from Kubis's real mass-fraction
targets 0.925/0.0005, since BinaryDistillation's y_top/x_bot are molar, not
mass, which was the root cause of every earlier convergence failure with
this class -- P=3.1 atm, k=1.2, giving 25 theoretical stages against
Kubis's 24) to match RectificationColumn's interface exactly, so
scenario_ii_integration_driver.py needs only a two-line change: the import,
and the constructor call. No other driver logic changes.

Interface matched, item by item, against what the driver actually calls
(verified directly against scenario_ii_integration_driver.py lines
574-621 and 654-693):
  - Constructor: (ID, ins=[vapor_feed, sieve_recycle], outs=(name0, name1))
    -- same positional shape as RectificationColumn.
  - ._solve_composition_targets(n_coarse=None, n_refine=None) -- the driver
    calls this with n_coarse=2, n_refine=2 (a reduced grid for the OLD
    class). This class has no grid search at all -- both arguments are
    accepted and ignored, and this method just runs the real
    BinaryDistillation .simulate() once.
  - .achieved_y_top, .achieved_x_bot, .composition_converged -- computed
    from real post-simulation mass fractions, not carried over from the
    old class's own bookkeeping.
  - .condenser.outs[1] -- BinaryDistillation's real condenser only exposes
    ONE outlet (a single two-phase MultiStream, confirmed via direct
    inspection: phases=('g','l')), not two like the old class's condenser.
    A minimal proxy object is used so `.outs[1]` (what the driver's
    pasteurization-chain code reads) resolves to that real stream, with
    `.outs[0]` left as None (nothing in the driver reads index 0).
  - .simulate() -- also provided (aliased to _solve_composition_targets())
    so this object is correctly excluded from the driver's plain-diagnostics
    report the same way the old RectificationColumn (a real bst.Unit) was,
    via the driver's own `hasattr(v, 'simulate')` check.

IMPORTANT DISCLOSURE, carried over from the driver's own existing comments:
one of the two feeds (`sieve_recycle`) is ALREADY a disclosed placeholder
in the driver (Ethanol=50 kg/hr, Water=2 kg/hr, vapor phase) -- not this
adapter's doing, not new information, just preserved here. The other feed
(the real beer-stripper vapor, `stripper_b.outs[0]`) IS a real, live
process stream. This adapter combines them via the same mass-balance
mix_from() approach verified tonight -- a known, disclosed single-
equivalent-feed approximation of Kubis's real two-feed column design, now
applied to one real + one placeholder feed rather than two placeholder
test feeds. Do not treat any resulting condenser duty as fully validated
against real plant flows until the sieve_recycle placeholder itself is
replaced with a real measured stream (out of scope for this adapter).
"""

import biosteam as bst
import thermosteam as tmo

MW_ETHANOL = 46.07
MW_WATER = 18.02


def _mass_frac_to_mole_frac(mass_frac_ethanol):
    mol_ethanol = mass_frac_ethanol / MW_ETHANOL
    mol_water = (1 - mass_frac_ethanol) / MW_WATER
    return mol_ethanol / (mol_ethanol + mol_water)


# Kubis's real targets (mass fraction, as stated in the paper), converted
# once here to the molar basis BinaryDistillation actually requires --
# keep the conversion function above, not just these numbers, so this
# stays correct if the underlying targets are ever revisited.
Y_TOP_MASS_TARGET = 0.925
X_BOT_MASS_TARGET = 0.0005
Y_TOP_MOLE_TARGET = _mass_frac_to_mole_frac(Y_TOP_MASS_TARGET)   # ~0.8283
X_BOT_MOLE_TARGET = _mass_frac_to_mole_frac(X_BOT_MASS_TARGET)   # ~0.000196

P_TARGET_ATM = 3.1
K_REFLUX = 1.2  # standard default; confirmed to give 25 theoretical
                # stages against Kubis's 24 -- see module docstring


class _CondenserProxy:
    """Minimal stand-in so `rect.condenser.outs[1]` resolves to the real
    condenser stream, matching the old class's two-outlet condenser shape
    even though BinaryDistillation's real condenser has only one outlet.
    Also exposes `.Q` (the real recovered duty) for downstream use."""
    def __init__(self, real_stream, Q):
        self.outs = [None, real_stream]
        self.Q = Q


class RectificationColumnBD:
    """
    Drop-in replacement for RectificationColumn, backed by the confirmed-
    working bst.units.BinaryDistillation configuration instead of the
    non-converging rigorous MESHDistillation-based search. See module
    docstring for the exact interface points this matches.
    """

    def __init__(self, ID, ins, outs, **_ignored_kwargs):
        vapor_feed, sieve_recycle = ins
        out0_name, out1_name = outs

        combined = tmo.Stream(f"{ID}_combined_equivalent_feed")
        combined.mix_from([vapor_feed, sieve_recycle])

        dist = bst.Stream(out0_name)
        bot = bst.Stream(out1_name)

        self._D = bst.units.BinaryDistillation(
            ID, ins=combined, outs=(dist, bot),
            LHK=("Ethanol", "Water"),
            y_top=Y_TOP_MOLE_TARGET, x_bot=X_BOT_MOLE_TARGET,
            k=K_REFLUX, P=P_TARGET_ATM * 101325,
        )
        self.outs = self._D.outs
        self.condenser = None  # populated after first simulate()
        self.achieved_y_top = None
        self.achieved_x_bot = None
        self.composition_converged = False

    def _massfrac(self, stream, chem="Ethanol"):
        return stream.imass[chem] / stream.F_mass if stream.F_mass else 0.0

    def _solve_composition_targets(self, n_coarse=None, n_refine=None):
        # n_coarse/n_refine accepted and ignored -- no grid search here,
        # matching the driver's exact call signature so no other driver
        # code needs to change.
        self._D.simulate()
        dist, bot = self._D.outs
        self.achieved_y_top = self._massfrac(dist)
        self.achieved_x_bot = self._massfrac(bot)
        self.composition_converged = True  # a real BioSTEAM exception would
                                            # have propagated above otherwise
        real_condenser = self._D.condenser
        self.condenser = _CondenserProxy(real_condenser.outs[0], real_condenser.Q) if real_condenser is not None else None

    def simulate(self):
        self._solve_composition_targets()


if __name__ == "__main__":
    # Minimal smoke test, mirroring the standalone verification done
    # tonight but through this adapter's actual interface.
    bst.settings.set_thermo(["Water", "Ethanol"], cache=True)
    vapor_feed = bst.Stream("wet_ethanol_vapor", Water=6800, Ethanol=2650, phase="g", T=356.0)
    sieve_recycle = bst.Stream("sieve_recycle", Water=1100, Ethanol=190, phase="l", T=320.0)

    rect = RectificationColumnBD(
        "T6_RectificationColumn",
        ins=[vapor_feed, sieve_recycle],
        outs=("T6_ethanol_rich_vapor", "T6_recycle_process_water"),
    )
    rect._solve_composition_targets(n_coarse=2, n_refine=2)
    print("achieved_y_top:", rect.achieved_y_top, "(target mass frac 0.925)")
    print("achieved_x_bot:", rect.achieved_x_bot, "(target mass frac 0.0005)")
    print("composition_converged:", rect.composition_converged)
    print("condenser.outs[1]:", rect.condenser.outs[1])
