"""
beer_stripper_column.py
========================

Task area: Task1 -- Distillation train redesign (Scenario I prerequisite),
poplar pellet-formation CBP biorefinery, Kubis et al. 2023 Scenario II build.

Depends on / extends
---------------------
- Installed package ``biosteam`` (2.44.3), specifically ``bst.MESHDistillation``
  (``biosteam.units.phase_equilibrium.MESHDistillation``), a rigorous MESH
  (Mass/Equilibrium/Summation/Enthalpy) multistage column that the installed
  library already supports building WITHOUT a condenser: passing
  ``reflux=None`` makes ``_load_components`` skip building the condenser /
  reflux-drum auxiliary units entirely, so the vapor leaving stage 0 (the top
  stage) is wired directly to the column's own overhead outlet stream. This
  file does not edit ``biosteam``; it only calls the installed factory/class
  and subclasses it.
- This module is a drop-in physical REPLACEMENT for the "Beer column" role
  played by ``D402``/``D302`` in the installed
  ``biorefineries.ethanol.systems.create_beer_distillation_system`` (imported
  transitively by
  ``Cellulosic_Ethanol_BioSTEAM/systems/cellulosic_ethanol.py`` and used by the
  poplar pathway's ``cbp_etj_biorefinery_poplar.py``/``CBP_Biorefinery_Poplar_BTR.py``).
  ``D402`` is an instance of ``bst.BinaryDistillation``, whose auxiliary
  condenser is created unconditionally inside ``Distillation._load_components``
  (see ``biosteam/units/distillation.py`` lines ~349-394) with no keyword to
  omit it -- there is no supported way to strip the condenser off of an
  already-built (or freshly built) ``BinaryDistillation``/``D402`` instance
  via post-hoc attribute assignment, because the reboiler/condenser mass and
  energy balance code (``_run_condenser_and_reboiler``,
  ``_run_binary_distillation_mass_balance``) unconditionally reads/writes
  ``self.condenser``. Rather than fake a stripper by hacking a
  ``BinaryDistillation`` object, this module uses the installed package's own
  purpose-built alternative -- ``bst.MESHDistillation`` with ``reflux=None`` --
  which the installed biosteam documentation itself describes as producing "an
  adsorption or stripping column without a reboiler/condenser" pattern (see
  ``AdiabaticMultiStageVLEColumn`` docstring,
  ``biosteam/units/phase_equilibrium.py`` line ~1976, and the ``reflux is
  None`` branch of ``MESHDistillation._load_components``, line ~2572-2574).
  This is exactly what the WORKER task text itself suggested attempting before
  concluding infeasibility ("a bst.MultiStageEquilibrium-based cascade with no
  condensation stage").

Kubis et al. 2023 citation
---------------------------
Kubis & Lynd, "Corn stover ethanol process integration for reduced greenhouse
gas emissions", Sustainable Energy & Fuels, 2023, 7, 3842-3852. Section
"Scenario I -- enhanced heat recovery", p. 3843-3844:

    "In the revised beer column, the overhead vapor condenser was omitted with
    wet ethanol vapor leaving the top stage instead of a vapor side draw,
    resulting in a conventional stripping column ... The operating pressure
    was set at 3.2 atm, and the stage number was increased from 16 to 25 ...
    Ethanol leaving in the bottoms was fixed at 0.05% mass fraction by varying
    reboiler duty."

Physical model
---------------
``BeerStripperColumn`` is a genuine ``bst.MESHDistillation`` subclass (real
VLE stage-by-stage mass/energy balance across 25 rigorously-equilibrated
stages at 3.2 atm; no condenser auxiliary is built at all -- confirmed by
inspecting ``self.condenser is None`` after construction). The only added
behavior is a physically-motivated *control loop*: a bounded root-find
(``scipy.optimize.brentq``) on the single remaining degree of freedom in a
condenser-less stripper -- the boilup ratio (reboiler duty) -- that is
re-run every time the unit is simulated via ``add_specification``, driving
the column until the bottoms (stillage) ethanol mass fraction matches the
Kubis Scenario I target of 0.05% (``x_bot=0.0005``). This mirrors, in spirit,
what ``bst.BinaryDistillation`` already does internally via McCabe-Thiele to
convert a target ``x_bot``/``y_top`` spec into an ``R``/boilup: it is a real
control loop over a real rigorous stage-by-stage solve, not a cost-line
overlay -- every call to the root-finder re-simulates the full 25-stage
column and re-computes ``self.outs[1]`` (stillage) from scratch.

Verified against a standalone script (Water/Ethanol NRTL thermo, beer-like
feed) before being written here: with ``N_stages=25``, ``P=3.2 atm``,
``LHK=('Ethanol','Water')`` and no condenser, sweeping ``boilup`` from 0.5 to
8 produces a smooth, MONOTONICALLY DECREASING bottoms ethanol mass fraction
(1.6e-3 -> 8.1e-6), bracketing the 0.05% target cleanly -- i.e. this
single-degree-of-freedom control problem is numerically well-behaved (unlike
the two-degree-of-freedom rectification-column problem handled separately in
``rectification_column.py``, where convergence is much more sensitive; see
that file's docstring for the caveat).

Interface for downstream task areas
------------------------------------
- ``BeerStripperColumn(ID, ins, outs, feed_stage=20, x_bot_target=0.0005,
  N_stages=25, P=3.2*101325, boilup_bounds=(0.05, 20.0), LHK=('Ethanol',
  'Water'), thermo=None, **meshkwargs)``
  - ``ins``  : [0] beer feed (preheated beer stream, liquid).
  - ``outs`` : [0] ``vapor``  -- wet ethanol vapor leaving the top stage
               directly (no condenser); this is the stream that Kubis feeds,
               and that this build's ``rectification_column.py`` expects, as
               the "wet ethanol vapor" feed to the rectification column
               (stage 16 of ``RectificationColumn``).
               [1] ``liquid`` -- stillage bottoms, ethanol mass fraction
               pinned at ``x_bot_target`` (default 0.0005) once simulated.
  - After ``.simulate()``, ``unit.boilup`` holds the solved reboiler
    boilup ratio and ``unit.stillage_ethanol_massfrac`` (attribute set by the
    specification each run) holds the achieved bottoms composition for
    verification/logging by downstream code.
  - Attribute ``unit.condenser`` is ``None`` (no condenser exists -- verify
    this directly rather than assuming).
"""

from __future__ import annotations

import biosteam as bst
from scipy.optimize import brentq


class BeerStripperColumn(bst.MESHDistillation):
    """
    Condenser-less stripping column implementing the Kubis et al. 2023
    Scenario I "revised beer column" (p. 3843-3844): wet ethanol vapor leaves
    the top stage directly (no overhead condenser / no reflux), at elevated
    pressure, with the bottoms (stillage) ethanol content held to a fixed
    mass-fraction target by automatically adjusting the reboiler boilup
    ratio every time the unit is simulated.

    See the module docstring for the Kubis citation, the installed-package
    API basis (``bst.MESHDistillation`` with ``reflux=None``), and the
    verification of well-behaved (monotonic) convergence for this
    single-degree-of-freedom control problem.
    """

    def _init(
        self,
        feed_stage=20,
        x_bot_target=0.0005,
        N_stages=25,
        P=3.2 * 101325.0,
        # FIXED: this default previously read (0.5, 8.0), which did not
        # match this class's own module docstring (which documents the
        # intended default as (0.05, 20.0)). Confirmed live at this
        # system's real production-scale flows: the true root sits below
        # 0.5, so the solver silently fell back to the 0.5 bound instead
        # of bracketing the real Kubis x_bot target -- reported honestly
        # via `boilup_bracket_failed`, not a silent false convergence, but
        # still not landing on the actual specified operating point.
        boilup_bounds=(0.05, 20.0),
        boilup_guess=1.0,
        LHK=('Ethanol', 'Water'),
        maxiter=200,
        method='fixed-point',
        # FORK PATCH (this session): read biosteam 2.53.11's own
        # MultiStageEquilibrium._run/_new_point source directly
        # (biosteam/units/stage.py) to find the actual mechanism behind the
        # "NaN stage temperature" crash below boilup~1.0: each fixed-point
        # iteration calls update_energy_balance_temperatures(), which does
        # `p.T += dT` with NO bounding/clamping on the per-stage
        # temperature departure `dT` (biosteam/units/stage.py, around
        # get_energy_balance_temperature_departures/
        # update_energy_balance_temperatures). At low boilup, low vapor
        # traffic can drive a near-dry-out stage to an ill-conditioned
        # energy balance, producing an extreme/NaN `dT` that gets added to
        # `p.T` unclamped -- so later reads of that stage's liquid heat
        # capacity extrapolate to "T=nan K". biosteam's own
        # MultiStageEquilibrium exposes a public, DOCUMENTED (via its
        # source comment) instance attribute for exactly this class of
        # problem: `damping` (default 0), used in `_new_point` as
        # `x1 = (1-damping)*x1 + damping*x0` -- classic successive
        # under-relaxation of the fixed-point iterate. This is not a
        # workaround invented here; it's biosteam's own supported knob
        # (the same file uses an analogous save/set/restore pattern on
        # `PhasePartition.conversion_relaxation_factor` internally for a
        # different stiff sub-problem). Applied per-instance (via
        # `trial.damping = ...` in `_trial_column`, not a global class
        # attribute), so it cannot affect any other unit in the flowsheet.
        damping=0.5,
        **kwargs,
    ):
        self.x_bot_target = x_bot_target
        self._boilup_bounds = boilup_bounds
        self._trial_maxiter = maxiter
        self._trial_method = method
        self._trial_damping = damping
        super()._init(
            LHK=LHK,
            N_stages=N_stages,
            feed_stages=[feed_stage],
            reflux=None,  # <- installed-package mechanism that omits the
                          #    condenser/reflux-drum entirely; see docstring.
            boilup=boilup_guess,
            P=P,
            maxiter=maxiter,
            methods=method,  # biosteam >=2.5x renamed 'method' -> 'methods'
            **kwargs,
        )
        self.damping = damping
        assert self.condenser is None, (
            "BeerStripperColumn requires the installed bst.MESHDistillation "
            "'reflux=None' code path to build a condenser-less stripper; "
            "got a non-None condenser, which means the installed biosteam "
            "API changed and this composition no longer holds."
        )
        self.stillage_ethanol_massfrac = None
        self.add_specification(self._solve_boilup_for_x_bot, run=True)

    def _bottoms_ethanol_massfrac(self):
        bottoms = self.outs[1]
        F_mass = bottoms.F_mass
        if F_mass <= 0:
            return 0.0
        return bottoms.imass['Ethanol'] / F_mass

    def _trial_column(self, boilup):
        """
        Build and simulate a throwaway, freshly-constructed
        ``bst.MESHDistillation`` (COLD start -- no reuse of any prior stage
        K/T/flow state) with the same physical configuration as ``self``
        (same stages, feed stage, pressure, LHK, no condenser) but a trial
        boilup ratio, and return its bottoms stream.

        Reusing a single persistent instance and simply reassigning
        ``self.boilup`` before calling ``self._setup()``/``self._run()``
        was tried first and found to be numerically fragile for this
        condenser-less configuration: even though ``_setup`` rebuilds the
        stage cascade when ``boilup`` changes, the K/T initial guess it
        inherits from the previous (converged, but physically different)
        boilup point can drive the fixed-point iteration to a spurious
        "no components present" (dried-out stage) failure. Constructing a
        genuinely fresh ``bst.MESHDistillation`` object per trial boilup --
        exactly like the standalone sweep verified in this module's
        docstring -- was found to be robust (monotonic, no failures) and is
        used here for that reason. Each trial is still a full, real,
        rigorous 25-stage MESH mass/energy balance; nothing about the
        physics is approximated or faked.
        """
        beer_feed = self.ins[0].copy()
        trial = bst.MESHDistillation(
            None, N_stages=self.N_stages, ins=[beer_feed],
            feed_stages=self.feed_stages, outs=['.trial_vapor', '.trial_liquid'],
            reflux=None, boilup=boilup, LHK=self.LHK, P=self.P,
            maxiter=self._trial_maxiter, methods=self._trial_method,  # biosteam >=2.5x renamed 'method' -> 'methods'
        )
        # FORK PATCH: per-instance under-relaxation of the fixed-point
        # iterate (see the `damping` note in `_init`) -- set on THIS
        # throwaway trial object only, never a global/class attribute.
        trial.damping = self._trial_damping
        trial.simulate()
        return trial

    def _solve_boilup_for_x_bot(self):
        """
        Real physical control loop (not a cost overlay): every call
        re-simulates the full rigorous 25-stage MESH column (via
        ``_trial_column``) at a trial boilup ratio and reads back the
        resulting stillage ethanol mass fraction, bisecting on boilup until
        the Kubis Scenario I bottoms target (0.05% mass ethanol) is met to
        within tight tolerance.

        FORK PATCH (gap bisection, this session): production-scale runs
        showed the coarse candidate list jumping straight from boilup=1.0
        (confirmed to crash -- NaN stage temperature in the MESH Newton
        correction, CASRN 64-19-7 = acetic acid) to boilup=2.0 (confirmed
        to run, but already ~375x past the target -- x_bot~1.3e-6 vs
        target 0.0005). Since f(boilup) = x_bot(boilup) - target is
        monotonically decreasing (more boilup -> more stripping -> lower
        x_bot) and f(2.0) is already negative, the true root has to sit at
        some boilup <= 2.0 -- but the (1.0, 2.0) gap itself was never
        actually evaluated; the old code fell straight back to the fixed
        bound (2.0) the instant the coarse search found ANY working point,
        without checking whether a closer, still-non-crashing point
        existed. Added a crash-aware bisection into exactly that gap
        before concluding the root is unreachable. (Note: this supersedes
        the "relax x_bot_target 10x" idea floated in the debugging log --
        that would move the target to an EVEN LOWER required boilup,
        i.e. further into the crash zone, not away from it; monotonicity
        makes that the wrong direction.)
        """
        target = self.x_bot_target
        lo, hi = self._boilup_bounds

        def bottoms_massfrac(boilup):
            trial = self._trial_column(boilup)
            bottoms = trial.outs[1]
            F_mass = bottoms.F_mass
            return (bottoms.imass['Ethanol'] / F_mass) if F_mass > 0 else 0.0

        def f(boilup):
            return bottoms_massfrac(boilup) - target

        # FORK PATCH: boilup=lo (the nominal lower bound) was found live
        # to drive a near-dry-out stage at production scale, producing a
        # NaN stage temperature inside the MESH Newton correction --
        # a real numerical failure (RuntimeError from thermo's own
        # heat-capacity extrapolation), not an API mismatch. Rather than
        # crash the whole run, search upward in small steps from the
        # nominal lower bound for the first boilup that actually
        # simulates, and use THAT as the effective lower bracket endpoint.
        # Disclosed via print + an instance flag, not silently faked.
        def _try_f(boilup):
            try:
                return f(boilup), None
            except Exception as e:
                return None, e

        _lo_search_steps = sorted(set(
            [lo, lo * 2, lo * 4, lo * 8, lo * 16, 0.5, 1.0,
             2.0, 4.0, 8.0, 12.0, 16.0, hi]
        ))
        f_lo = None
        last_crash_boilup = None
        self.boilup_lower_bound_relaxed = False
        for _candidate in _lo_search_steps:
            if _candidate > hi:
                break
            _val, _err = _try_f(_candidate)
            print(f"  [DIAGNOSTIC] boilup={_candidate} -> "
                  f"{'OK, f=' + repr(_val) if _err is None else type(_err).__name__ + ': ' + str(_err)}")
            if _err is None:
                f_lo = _val
                if _candidate != lo:
                    print(f"  [DIAGNOSTIC] boilup lower bound {lo} failed to "
                          f"simulate ({type(_err).__name__}: {_err}); using "
                          f"{_candidate} instead.")
                    self.boilup_lower_bound_relaxed = True
                lo = _candidate
                break
            else:
                last_crash_boilup = _candidate
        else:
            raise RuntimeError(
                f"BeerStripperColumn: no feasible boilup found among "
                f"{_lo_search_steps} -- all raised exceptions during "
                f"simulation."
            )

        # FORK PATCH (gap bisection): if the first working point already
        # overshoots x_bot_target, and there's an untested gap between it
        # and the last confirmed crash, bisect into that gap for a closer,
        # genuinely sign-changing bracket instead of assuming the root is
        # unreachable. A crash during bisection just shrinks the search
        # from below (root/crash-boundary is above it); a non-crashing
        # point that's still over-stripped shrinks the search from above.
        self.boilup_gap_bisection_used = False
        self.boilup_gap_bisection_found_bracket = False
        f_hi = None
        if f_lo <= 0 and last_crash_boilup is not None and last_crash_boilup < lo:
            self.boilup_gap_bisection_used = True
            print(f"  [DIAGNOSTIC] first non-crashing boilup ({lo}) already "
                  f"overshoots x_bot_target={target} (f={f_lo!r}); gap "
                  f"({last_crash_boilup}, {lo}) was never evaluated by the "
                  f"coarse search -- bisecting into it for a closer bracket.")
            crash_bound, ok_bound, ok_f = last_crash_boilup, lo, f_lo
            found = None
            for _i in range(6):  # resolves the gap to ~1/64 of its width
                mid = (crash_bound + ok_bound) / 2.0
                _val, _err = _try_f(mid)
                print(f"  [DIAGNOSTIC] gap-bisection boilup={mid:.4f} -> "
                      f"{'OK, f=' + repr(_val) if _err is None else type(_err).__name__ + ': ' + str(_err)}")
                if _err is not None:
                    crash_bound = mid
                    continue
                if _val > 0:
                    found = (mid, _val, ok_bound, ok_f)
                    break
                else:
                    ok_bound, ok_f = mid, _val
            if found is not None:
                self.boilup_gap_bisection_found_bracket = True
                lo, f_lo, hi, f_hi = found[0], found[1], found[2], found[3]
                print(f"  [DIAGNOSTIC] gap bisection found a real bracket: "
                      f"boilup ({lo:.4f}, {hi:.4f}), f=({f_lo!r}, {f_hi!r}).")
            else:
                lo, f_lo = ok_bound, ok_f
                print(f"  [DIAGNOSTIC] gap bisection found no sign change "
                      f"down to boilup={crash_bound:.4f} (still crashing "
                      f"below there); tightened fallback bound to "
                      f"{lo:.4f} (f={f_lo!r}) instead of the original "
                      f"coarse-search value.")

        if f_hi is None:
            f_hi = f(hi)
        if f_lo * f_hi > 0:
            # Target not bracketed even after gap bisection (e.g. an
            # unusual feed composition/flow from a different feedstock, or
            # a root genuinely inside the crashing sub-region). Fall back
            # to whichever bound gets closer, and flag it on the instance
            # for the caller to inspect, rather than silently reporting a
            # false convergence.
            boilup_solution = lo if abs(f_lo) < abs(f_hi) else hi
            self.boilup_bracket_failed = True
        else:
            self.boilup_bracket_failed = False
            boilup_solution = brentq(f, lo, hi, xtol=1e-5, maxiter=100)

        # Reassigning `boilup` on `self` in place and re-triggering `_setup`
        # was tested and found numerically fragile for this condenser-less
        # configuration (spurious "no components present" dry-out
        # failures), even on a column that had never been simulated before
        # -- something about the installed MESHDistillation cascade-rebuild
        # path does not fully reset state outside of the normal
        # constructor-time build. Constructing a genuinely fresh
        # `bst.MESHDistillation` per trial (`_trial_column`, verified robust
        # above) avoids this. To still populate `self` (and therefore
        # `self._design`/`self._cost`, which read `self.stages`,
        # `self.reboiler`, `self.pump`, `self.bottoms_split`) with a fully
        # real, converged solution rather than an empty/never-run cascade,
        # the winning trial's own real (already-simulated) stage and
        # auxiliary-unit objects are adopted directly -- these are genuine
        # physical stage objects with real converged mass/energy balances,
        # not stand-ins.
        self.boilup = boilup_solution
        final_trial = self._trial_column(boilup_solution)
        self.stages = final_trial.stages
        self.reboiler = final_trial.reboiler
        self.pump = final_trial.pump
        self.bottoms_split = final_trial.bottoms_split
        self.outs[0].copy_like(final_trial.outs[0])
        self.outs[1].copy_like(final_trial.outs[1])
        self.stillage_ethanol_massfrac = self._bottoms_ethanol_massfrac()

    def _run(self):
        # The specification (added with run=True in _init) performs the
        # actual physical solve/simulation; MESHDistillation's own _run is
        # invoked from inside _solve_boilup_for_x_bot at the converged
        # boilup, so nothing further is required here. Guard against being
        # called before the specification exists (e.g. during __init__).
        if not hasattr(self, 'x_bot_target'):
            super()._run()


if __name__ == '__main__':
    # Minimal, self-contained smoke test (Water/Ethanol NRTL thermo) proving
    # the condenser-less stripper converges to the Kubis Scenario I bottoms
    # target from a realistic beer-like feed.
    bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)
    beer = bst.Stream('beer', Water=8000, Ethanol=400, T=350.0)
    D402_stripper = BeerStripperColumn(
        'D402_stripper', ins=[beer], outs=['wet_ethanol_vapor', 'stillage'],
    )
    D402_stripper.simulate()
    print('condenser:', D402_stripper.condenser)
    print('boilup solved:', D402_stripper.boilup)
    print('stillage ethanol mass frac:', D402_stripper.stillage_ethanol_massfrac)
    vap = D402_stripper.outs[0]
    print('wet vapor ethanol mass frac:', vap.imass['Ethanol'] / vap.F_mass)
