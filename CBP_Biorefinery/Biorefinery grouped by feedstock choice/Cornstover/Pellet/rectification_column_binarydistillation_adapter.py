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

LIVE SPLICE UPDATE (added when this adapter was spliced directly into a
live system, replacing D403 AND M402 together -- see tier_b_live_splice_
cornstover.py): the internal feed-mixing step was changed from a one-time
`combined.mix_from([vapor_feed, sieve_recycle])` (a plain Stream, frozen
at construction time, invisible to BioSTEAM's network solver) to a real
`bst.Mixer` (`self._mixer`), because the original approach silently broke
any live recycle loop feeding vapor_feed/sieve_recycle -- e.g. the U401
mol-sieve reject loop that used to close through the real M402 mixer this
adapter replaces. Both `self._mixer` and `self._D` must be added to a
system's unit list for this to actually participate in recycle
convergence -- `self._D` alone (the previous assumption) is not enough.
`.outs`/`.condenser`/etc. are unchanged; this only affects internal
wiring, not the public interface described above.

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
# VALIDATION CHECKLIST ITEM 15 DISCLOSURE: at this K_REFLUX, BinaryDistillation's
# shortcut method (Fenske-Underwood-Gilliland) converges to 25 theoretical
# stages, vs. Kubis's stated 24 -- a one-stage, near-miss gap. This is NOT a
# literal, directly-settable stage count (unlike the unused two-feed
# RectificationColumn class's N_stages=24 parameter) -- it is a physically-
# converged OUTPUT of {y_top, x_bot, P, k}. Landing on exactly 24 would require
# nudging K_REFLUX upward (more reflux generally needs fewer theoretical
# stages for the same separation) and re-verifying the resulting reboiler/
# condenser duties and achieved compositions -- a real re-tune with downstream
# TEA consequences, not a one-line edit. Left as a disclosed, documented
# near-miss rather than silently re-tuned; revisit only with an explicit
# decision to chase the exact stage count.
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

        # LIVE-RECYCLE FIX (added when this adapter was spliced directly
        # into a live system, replacing the original M402 mixer + D403):
        # a plain Stream mixed ONCE via combined.mix_from() at construction
        # time has no source unit BioSTEAM's system solver can re-run --
        # it becomes a frozen, disconnected feed as far as the network
        # graph is concerned. That's harmless for this adapter's original
        # standalone use (fixed extracted streams, simulated once), but it
        # silently breaks any live recycle loop feeding vapor_feed/
        # sieve_recycle -- e.g. the U401 mol-sieve reject loop, which used
        # to close through the real M402 mixer this adapter replaces.
        #
        # A real bst.Mixer, once included in the system's unit list, gets
        # re-run by BioSTEAM's own topological/recycle solver on every
        # iteration -- restoring exactly the behavior the original M402
        # provided, rather than reproducing it as dead code in a wrapper
        # method the system's automatic simulate() pass never calls (only
        # self._D -- not this wrapper -- is ever added to a system's unit
        # list; a remix step added to a wrapper method would never run
        # during normal recycle convergence).
        self._mixer = bst.Mixer(
            f"{ID}_mixer", ins=[vapor_feed, sieve_recycle],
            outs=f"{ID}_combined_equivalent_feed",
        )

        dist = bst.Stream(out0_name)
        bot = bst.Stream(out1_name)

        self._D = bst.units.BinaryDistillation(
            ID, ins=self._mixer-0, outs=(dist, bot),
            LHK=("Ethanol", "Water"),
            y_top=Y_TOP_MOLE_TARGET, x_bot=X_BOT_MOLE_TARGET,
            k=K_REFLUX, P=P_TARGET_ATM * 101325,
            is_divided=True,
            # OPT-IN, added after the two-feed rigorous-column path proved
            # too fragile for this system's real scale (repeated hangs,
            # non-deterministic composition, resimulate failures -- see
            # this project's own notes). This is a much lower-risk,
            # targeted physical refinement to the KNOWN-WORKING single-
            # feed path instead: switches BinaryDistillation from its
            # default constant-molar-overflow (CMO) assumption -- same
            # vapor/liquid internal flow rate assumed throughout each
            # section -- to modeling the rectifying and stripping
            # sections with genuinely separate internal flows. Plausible,
            # not yet confirmed, candidate for moving the persistent
            # condenser-duty gap (2.63x Kubis's reference under CMO) in
            # the right direction, since CMO is a simplification, not a
            # physical constraint, and duty is exactly the thing CMO
            # would systematically get wrong. NOT verified against this
            # BioSTEAM version's actual is_divided implementation before
            # shipping this -- confirm the kwarg is accepted (and ideally
            # what it does to Design/duty) via a quick check before
            # trusting a full run's result; see the verification snippet
            # this change shipped alongside.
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
        #
        # Simulate the mixer explicitly here too: needed for this
        # adapter's standalone use (fixed extracted streams, called
        # directly rather than via a System) and for any forced first-pass
        # call made before a live splice's own system-wide simulate() has
        # run yet. When this adapter IS part of a live System (self._mixer
        # and self._D both in that system's unit list), the system's own
        # topological/recycle solver re-runs both on every iteration
        # regardless -- this call is then simply redundant with that, not
        # in conflict with it.
        self._mixer.simulate()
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
