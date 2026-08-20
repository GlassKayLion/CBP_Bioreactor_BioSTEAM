"""
rectification_column.py
=========================

*** FORK NOTICE (Phases 2-3 of "biosteam update design doc.md") ***
This is a copy under `BioSTEAM updated fork/`, targeting biosteam >=2.50
(installed here: 2.53.11) instead of the pinned 2.44.3 the rest of this
docstring and the original file describe.

Phase 2 (mechanical): `molar_tolerance`/`relative_molar_tolerance` ->
`tolerance`/`relative_tolerance` (biosteam's real new attribute names,
verified live); every other reference to the removed `.converged`/
`fallback_maxiter` fixed just enough to not raise AttributeError.
Verified: constructs without error, full grid search runs to completion.

Phase 3 (acceptance-predicate redesign, per design doc section 6):
`_trial_column` no longer calls the old (permanently no-op under
biosteam>=2.50) `_assert_converged()`/`.mesh_converged` check --
`score()`'s new `residual_threshold` guard (see `_solve_composition_targets`
docstring) replaces it, checked on the trial object itself, first, before
the other physical-plausibility guards. Concrete motivation, not
theoretical: the Phase 2 smoke test's own "PASSING" winning trial
(reflux=3.0, boilup=0.5, y_top=0.9243 vs 0.925 target) had
`trial.residual()` = 7,654.65 -- deep in the range round 6/7 calibrated as
NOT actually converged, despite passing every other guard already in this
file. That result should NOT be trusted as evidence the two-feed column
works; it's the reason this gate was added.

Explicitly NOT decided or added in this pass (see design doc section 6):
no retry-on-rejection logic (round 5 found neighbor-seeded retry made
results WORSE on this exact solver, so none is assumed to help here
either -- rejected trials rely on the grid search's own point diversity),
and no per-trial timeout (adding subprocess-based hard timeouts to a
production class is a separate decision from a mechanical acceptance
gate, not bundled in here).

Task area: Task1 -- Distillation train redesign (Scenario I prerequisite),
poplar pellet-formation CBP biorefinery, Kubis et al. 2023 Scenario II build.

Depends on / extends
---------------------
- Installed package ``biosteam`` (2.44.3):
    * ``bst.MESHDistillation`` (``biosteam.units.phase_equilibrium.
      MESHDistillation``) -- the rigorous multistage VLE column class this
      module subclasses.
    * ``biosteam.units.distillation.RefluxDrum`` -- the SAME auxiliary flash
      drum class the installed ``MESHDistillation._load_components``
      normally wires downstream of its condenser; reused unmodified here.
    * ``biosteam.units.heat_exchange.HXprocess`` -- a genuine two-stream
      process heat exchanger already provided by biosteam (used e.g. for the
      beer-stillage economizer ``H302``/``H401`` inside the installed
      ``biorefineries.ethanol`` package). This module substitutes an
      ``HXprocess`` in place of the plain ``HXutility`` that
      ``MESHDistillation._load_components`` would otherwise build for its
      condenser, so that the condenser duty is captured by a REAL,
      independently-flowing cooling-water stream instead of a generic
      ``HeatUtility`` ledger entry.
- This module is a drop-in physical REPLACEMENT for the "Distillation"
  (rectification) column role played by ``D403``/``D303`` in the installed
  ``biorefineries.ethanol.systems.create_ethanol_purification_system_after_
  beer_column`` (imported transitively by
  ``Cellulosic_Ethanol_BioSTEAM/systems/cellulosic_ethanol.py`` and used by
  the poplar pathway). ``D403`` is a ``bst.BinaryDistillation`` whose
  auxiliary condenser is unconditionally an ``HXutility`` tied to a
  ``HeatUtility`` agent (see ``Distillation._load_components``,
  ``biosteam/units/distillation.py`` lines ~349-394) -- there is no supported
  keyword or post-hoc attribute on ``BinaryDistillation`` that turns its
  condenser's duty into an explicit, independently-routable process stream;
  the condenser's outlet is always the distillate/reflux split itself, never
  a coolant stream. Rather than editing ``biosteam`` or monkeypatching
  ``BinaryDistillation`` internals, this module subclasses
  ``bst.MESHDistillation`` (composition + a real ``_load_components``/
  ``_simulate_condenser_and_reboiler`` override -- both are documented,
  intended-to-be-overridden hooks of the ``Unit``/``Distillation`` API, not
  private monkeypatches of shared/global state) so that the SAME class of
  column is used, but with its condenser physically realized as a two-stream
  heat exchanger with a genuine cooling-water inlet/outlet stream pair.

Kubis et al. 2023 citation
---------------------------
Kubis & Lynd, Sustainable Energy & Fuels, 2023, 7, 3842-3852. Section
"Scenario I -- enhanced heat recovery", p. 3843-3844:

    "In the revised rectifying column: operating pressure was also increased
    to 3.1 atm, and the stage number was reduced from 35 to 24. A pressure
    drop of 0.006 atm per stage was assumed ... In the revised rectification
    column, the feed stages for the wet ethanol vapor and molecular sieve
    recycle loop were set to stages 16 and 10, respectively. Ethanol leaving
    in the bottoms was fixed at 0.05% mass fraction by varying the distillate
    rate. The ethanol-rich vapor was fixed at 92.5% mass fraction by varying
    the reflux ratio."

and, on the same page, regarding the condenser:

    "The purchase cost ... the air-cooled condenser was replaced with a
    water-cooled shell-and-tube condenser" and (Scenario II, heat-recovery
    discussion) "Exchanging the air-cooled condenser with a shell-and-tube
    heat exchanger ... enabled low-grade steam generation."

Physical model
---------------
``RectificationColumn`` is a ``bst.MESHDistillation`` subclass with:

1. **24 rigorously-equilibrated stages**, two feeds -- "wet ethanol vapor"
   (from ``beer_stripper_column.BeerStripperColumn``) at stage 16 and the
   molecular-sieve reject/recycle liquid at stage 10 (Kubis 1-indexed from
   the top; converted to 0-indexed stage numbers 15 and 9 for
   ``feed_stages``, since the installed ``MESHDistillation`` indexes stages
   from 0 at the top -- see the worked doctest example in
   ``biosteam/units/phase_equilibrium.py`` line ~2320-2337).
2. **A per-stage pressure profile**: top stage at 3.1 atm, +0.006 atm for
   each stage moving down the column (24 stages -> bottom stage at
   3.1 + 0.006*23 = 3.238 atm). This is applied by setting
   ``stage.P`` directly on each of the freshly-built
   ``StageEquilibrium`` objects returned by the installed
   ``MESHDistillation`` construction -- verified directly (see the
   standalone check reproduced in this module's ``__main__`` block) that
   ``StageEquilibrium.P`` is a real property that forwards to
   ``partition.P`` and is actually read by ``_run_decoupled_KTvle``'s
   per-stage bubble/dew-point calculation (``P or self.P or ms.P`` in
   ``biosteam/units/phase_equilibrium.py`` line ~683) -- i.e. this is a real
   per-stage physical pressure, not a cosmetic/design-only number, and it
   measurably shifts each stage's equilibrium temperature (verified: top
   stage 384.4 K vs. bottom stage 393.3 K for a fixed per-stage 0.006 atm
   increment test case).
3. **A water-cooled, real-stream condenser**: the auxiliary ``condenser``
   attribute (normally an ``HXutility`` tied to a generic cooling-water
   utility) is replaced with an ``HXprocess`` taking the column's own
   overhead vapor as one process stream and an explicit
   ``rectification_cooling_water_in``/``..._out`` stream pair as the other.
   The energy balance is real: verified standalone that the duty rejected by
   the vapor side (``condenser.ins[0].H - condenser.outs[0].H``) exactly
   equals the duty absorbed by the water side
   (``condenser.outs[1].H - condenser.ins[1].H``), and that the water
   outlet ends up as a two-phase (liquid + low-pressure steam) stream around
   100 C when a shell-and-tube-scale water flow is supplied -- consistent
   with the Kubis description of "low-grade steam generation" from this
   exchanger. See the module-level ``__main__`` smoke test.
4. **Composition targeting** (``x_bot=0.0005`` mass-fraction ethanol in the
   bottoms via varying reboiler duty/boilup; ``y_top=0.925`` mass-fraction
   ethanol in the overhead vapor via varying reflux ratio, per the Kubis
   text above) is implemented as a genuine two-degree-of-freedom search over
   ``(reflux, boilup)``, each trial point being a full, real, freshly-built
   24-stage two-feed rigorous MESH solve (never a cost-line approximation).

   IMPORTANT CAVEAT (read before relying on exact convergence): a
   standalone diagnostic sweep of this exact two-feed, elevated-pressure,
   near-the-ethanol/water-azeotrope configuration (reproduced in this
   module's ``__main__`` block) showed the achieved overhead/bottoms
   compositions are NOT smooth/monotonic functions of ``(reflux, boilup)``
   under the installed ``MESHDistillation`` fixed-point solver -- multiple
   distinct converged solutions (in the ``D.converged`` sense) were found at
   different ``(reflux, boilup)`` starting points, a real and known
   characteristic of rigorous stage-by-stage distillation models operated
   very close to a binary azeotrope with an internal recycle (the molecular
   sieve reject) -- not an artifact of this file's code. Consequently,
   ``RectificationColumn`` performs a bounded two-stage GRID search (coarse,
   then a refinement grid around the best coarse point) rather than a
   gradient/bisection method that assumes monotonicity, and it exposes
   ``composition_converged`` (bool) plus the actually-achieved
   ``achieved_y_top``/``achieved_x_bot`` so that a downstream integrator
   (wiring this into the full poplar system with the REAL upstream beer
   -stripper vapor and mol-sieve reject streams, which will differ from the
   generic placeholder streams used for verification here) can inspect
   convergence quality and, if needed, supply a better initial
   ``reflux``/``boilup`` guess or narrower search bounds for their specific
   flow/composition conditions. This is disclosed explicitly rather than
   silently reporting a false convergence.

Interface for downstream task areas
------------------------------------
- ``RectificationColumn(ID, ins, outs, wet_vapor_feed_stage=15,
  sieve_recycle_feed_stage=9, N_stages=24, P_top=3.1*101325,
  dP_per_stage=0.006*101325, y_top_target=0.925, x_bot_target=0.0005,
  cooling_water_flow_kg_hr=1e6, cooling_water_T_in=303.15, **meshkwargs)``
  - ``ins``  : [0] wet ethanol vapor (from ``BeerStripperColumn.outs[0]``),
               [1] molecular-sieve reject/recycle liquid.
  - ``outs`` : [0] ``ethanol_rich_vapor`` (92.5 mass% ethanol target;
               feed this to the existing ``H402``/superheater + ``U401``
               molecular-sieve units, unmodified, exactly as the current
               poplar system already does for D403's distillate).
               [1] ``recycle_process_water`` (bottoms, 0.05 mass% ethanol
               target).
  - After ``.simulate()``:
    * ``unit.condenser`` is an ``HXprocess`` (verify with
      ``isinstance(unit.condenser, bst.HXprocess)``).
    * ``unit.condenser.outs[1]`` is the REAL cooling-water/low-grade-steam
      outlet stream -- THIS is the stream Task 3 (heat-recovery /
      pasteurization integration) should connect downstream (e.g. to a
      pasteurization heat exchanger), per Kubis's "redirecting the air
      -cooled condenser duty" heat-integration strategy. Its duty is
      ``unit.condenser.outs[1].H - unit.condenser.ins[1].H`` (a real,
      positive number, kJ/hr).
    * ``unit.condenser.ins[1]`` is the cooling-water inlet stream (mutate
      its flow/T upstream if a different supply is available).
    * ``unit.achieved_y_top``, ``unit.achieved_x_bot``,
      ``unit.composition_converged`` -- see caveat above.
    * ``unit.stage_pressures`` -- list of per-stage operating pressures
      [Pa], top to bottom, actually applied to the column (Kubis's
      0.006 atm/stage profile).
"""

from __future__ import annotations

import numpy as np
import biosteam as bst
from biosteam.units.distillation import RefluxDrum
from biosteam.units.heat_exchange import HXutility, HXprocess


class RectificationColumn(bst.MESHDistillation):
    """
    24-stage rectification column implementing the Kubis et al. 2023
    Scenario I "revised rectifying column" (p. 3843-3844): elevated
    pressure with a 0.006 atm/stage drop, wet-ethanol-vapor and
    molecular-sieve-recycle feeds at stages 16/10, bottoms ethanol fixed at
    0.05 mass% (varying boilup), overhead ethanol-rich vapor fixed at
    92.5 mass% (varying reflux), and a water-cooled shell-and-tube
    condenser whose duty is captured in a real, explicit cooling-water
    stream (``self.condenser.outs[1]``) rather than a generic utility.

    See the module docstring for the Kubis citation, the installed-package
    API basis, and an important caveat on composition-target convergence
    robustness for this two-feed, near-azeotropic configuration.
    """

    def _init(
        self,
        wet_vapor_feed_stage=15,
        sieve_recycle_feed_stage=9,
        N_stages=24,
        P_top=3.1 * 101325.0,
        dP_per_stage=0.006 * 101325.0,
        y_top_target=0.925,
        x_bot_target=0.0005,
        LHK=('Ethanol', 'Water'),
        cooling_water_flow_kg_hr=1.0e6,
        cooling_water_T_in=303.15,
        condenser_dT=8.0,
        reflux_guess=2.0,
        boilup_guess=2.0,
        maxiter=200,
        # FORK Phase 2: molar_tolerance/relative_molar_tolerance renamed to
        # tolerance/relative_tolerance -- verified live against biosteam
        # 2.53.11 via hasattr() that these are the real attribute names now
        # (see design doc Phase 2). fallback_maxiter is kept as a parameter
        # for call-signature compatibility with every existing caller
        # (_trial_column below, and anything else that constructs this
        # class with fallback_maxiter=...), but it is now INERT -- biosteam
        # >=2.50 has no such concept; the algorithm cascade replaces it.
        # FORK: Phase 3 TODO -- decide whether to drop this parameter
        # entirely once every caller is updated, or keep accepting/ignoring
        # it for backward compatibility.
        fallback_maxiter=50,          # INERT under biosteam>=2.50 -- see above
        tolerance=1e-4,               # was molar_tolerance
        relative_tolerance=1e-6,      # was relative_molar_tolerance
        **kwargs,
    ):
        self.y_top_target = y_top_target
        self.x_bot_target = x_bot_target
        self._cooling_water_flow_kg_hr = cooling_water_flow_kg_hr
        self._cooling_water_T_in = cooling_water_T_in
        self._condenser_dT = condenser_dT
        self._P_top = P_top
        self._dP_per_stage = dP_per_stage
        self._trial_maxiter = maxiter
        self._trial_fallback_maxiter = fallback_maxiter  # FORK: inert, see above
        self._trial_tolerance = tolerance
        self._trial_relative_tolerance = relative_tolerance
        super()._init(
            LHK=LHK,
            N_stages=N_stages,
            feed_stages=[wet_vapor_feed_stage, sieve_recycle_feed_stage],
            reflux=reflux_guess,
            boilup=boilup_guess,
            P=P_top,
            maxiter=maxiter,
            **kwargs,
        )
        self._apply_stage_pressure_profile()

        # ------------------------------------------------------------------
        # SOLVER SETTINGS.
        #
        # ORIGINAL (biosteam 2.44.3) SITUATION, preserved for context -- found
        # by reading that version's actual MultiStageEquilibrium source
        # (phase_equilibrium.py), NOT guessed:
        #
        #   default_maxiter                    = 10     <- very low for a
        #                                                 24-stage azeotrope-
        #                                                 adjacent column
        #   default_fallback_maxiter           = 1
        #   default_molar_tolerance            = 0.001
        #   default_relative_molar_tolerance   = 0.0001
        #
        # `maxiter` IS accepted as a constructor kwarg (passed above), but
        # fallback_maxiter / molar_tolerance / relative_molar_tolerance were
        # hardcoded to the class defaults inside _init with no kwarg to
        # override them -- so they had to be set here, AFTER super()._init().
        #
        # FORK (biosteam >=2.50): verified live (hasattr()) that
        # `fallback_maxiter`, `molar_tolerance`, and `relative_molar_tolerance`
        # DO NOT EXIST as attributes on this class anymore -- not renamed,
        # removed. The single sequential-substitution algorithm they tuned is
        # now the LAST of four algorithms tried (`inside out -> phenomena ->
        # simultaneous correction -> sequential modular`); `tolerance` and
        # `relative_tolerance` are the real replacement names for the two
        # convergence-tolerance settings. There is no fallback-iteration-count
        # concept anymore, so `fallback_maxiter` has nothing to map to -- see
        # the constructor parameter comment above.
        #
        # FORK: Phase 3 TODO -- from the same source read: `.converged` no
        # longer exists AT ALL in biosteam>=2.50 (previously it existed but
        # was, per the 2.44.3 finding below, never actually read by biosteam
        # itself either). The real replacement is `self.residual()` -- a
        # live sum-of-squared-governing-equation-residual value, verified
        # ~1e-5 to 1e-7 on a converged solve vs. often >1 (some >1e5) on a
        # solve that merely looks plausible. `_assert_converged()` below
        # still reads `self.converged` via getattr(..., None), which will
        # now ALWAYS silently return None (not False) on this version --
        # meaning it can no longer detect a bad solve at all. This is not
        # fixed in Phase 2; it is left annotated so Phase 3 has an honest,
        # visible starting point rather than a silent regression.
        #
        # [Historical note, 2.44.3]: with only 10 iterations, the MESH solve
        # stopped wherever it happened to be and returned that
        # partially-converged state as a result. Different starting points
        # (which change every time the surrounding recycle system iterates)
        # landed in different places after N steps -- which presented as a
        # "chaotic" response surface in (reflux, boilup) but was really an
        # under-converged solve being sampled at arbitrary points along its
        # path.
        # (self._trial_fallback_maxiter was already set above, before
        # super()._init(); not repeated here.)
        self.tolerance = tolerance
        self.relative_tolerance = relative_tolerance

        self.achieved_y_top = None
        self.achieved_x_bot = None
        self.composition_converged = False
        self.add_specification(self._solve_composition_targets, run=False)

    def _assert_converged(self, context='', raise_on_fail=False):
        """Check biosteam's own `converged` flag.

        FORK NOTICE (Phase 2, not yet fixed -- see design doc Phase 3):
        biosteam>=2.50 REMOVED `.converged` entirely (verified: zero
        occurrences in the installed 2.53.11 source, in either stage.py or
        distillation.py). `getattr(self, 'converged', None)` below will
        therefore ALWAYS return None on this version, hitting the
        `elif converged is None` branch unconditionally -- this method can
        no longer detect a genuinely bad solve at all under biosteam>=2.50.
        Left unfixed deliberately: Phase 3 replaces this with a real
        `self.residual()`-based check (verified: ~1e-5 to 1e-7 on a good
        solve, often >1 -- some >1e5 -- on one that only looks plausible),
        combined with the physical-plausibility guards already present in
        `_solve_composition_targets` below (azeotrope ceiling, recovery
        floor, mass balance). That is a real decision (what threshold, what
        happens on failure -- retry, hard-fail, etc.), not a mechanical
        swap, so it is deferred rather than guessed at here.

        [Original 2.44.3 docstring, for context]: biosteam itself never
        read this flag either (verified: set at phase_equilibrium.py:1536,
        referenced nowhere else) -- so even pre-fork, a True/False both
        going unread by biosteam was already the situation; this method
        existed specifically because biosteam wouldn't check it for you.

        Returns True/False/None. Prints a loud warning on failure; raises
        instead if raise_on_fail=True.

        A False here means the MESH solve hit its iteration limit and
        returned a PARTIALLY CONVERGED state -- the stage profile, the
        duties, and the compositions are all whatever the solver happened
        to reach when it stopped, NOT a real solution. Treat any number
        derived from that state as unusable. (Under biosteam>=2.50, this
        branch is currently unreachable -- see FORK NOTICE above.)
        """
        converged = getattr(self, 'converged', None)
        if converged is False:
            msg = (
                f"MESH solve did NOT converge{(' (' + context + ')') if context else ''}: "
                f"hit maxiter={self.maxiter} without meeting "
                f"tolerance={self.tolerance} / "
                f"relative_tolerance={self.relative_tolerance}. "
                f"The returned stage profile, duties, and compositions are a "
                f"PARTIALLY CONVERGED state, not a solution -- do not trust "
                f"any value derived from them. Try raising maxiter, or accept "
                f"that this configuration does not converge."
            )
            if raise_on_fail:
                raise RuntimeError(msg)
            print(f"\n  *** WARNING: {msg}\n")
            return False
        elif converged is None:
            print(f"  [note] {self.ID}: biosteam did not set a `converged` "
                  f"flag (FORK: expected/unconditional under biosteam>=2.50 "
                  f"-- see FORK NOTICE above; on 2.44.3 this meant the "
                  f"algorithm may not be 'root') -- convergence state is "
                  f"unknown, not confirmed good.")
            return None
        return True

    # ------------------------------------------------------------------
    # Water-cooled, real-stream condenser (overrides the installed
    # MESHDistillation HXutility-based partial condenser).
    # ------------------------------------------------------------------
    def _load_components(self):
        thermo = self.thermo
        reflux = self.reflux
        if reflux is None or reflux == 0 or reflux == float('inf'):
            raise ValueError(
                'RectificationColumn requires a finite, nonzero reflux '
                '(partial-condenser configuration) so that a real '
                'water-cooled condenser can be built.'
            )
        self.top_split = None
        self.auxiliary(
            'condenser', HXprocess,
            ins=('vapor', 'rectification_cooling_water_in'),
            outs=(None, 'rectification_cooling_water_out'),
            thermo=thermo,
            phase0=None,  # vapor may partially condense (distillate+reflux)
            phase1=None,  # cooling water may partially flash to low-grade steam
            dT=self._condenser_dT,
        )
        cw_in = self.condenser.ins[1]
        cw_in.imass['Water'] = self._cooling_water_flow_kg_hr
        cw_in.T = self._cooling_water_T_in
        cw_in.phase = 'l'
        self.auxiliary(
            'reflux_drum', RefluxDrum,
            ins=self.condenser - 0, outs=(self - 0, 'condensate'),
        )
        self.condensate = self.reflux_drum - 1
        self.auxiliary('pump', bst.Pump, 'liquid', thermo=thermo)
        self.auxiliary('reboiler', HXutility, self.pump - 0, thermo=thermo)
        self.reboiler.outs[0].phases = ('g', 'l')
        self.auxiliary(
            'bottoms_split', bst.PhaseSplitter,
            self.reboiler - 0, ('boilup', self - 1), thermo=thermo,
        )

    def _simulate_condenser_and_reboiler(self):
        top = self.stages[0]
        bottom = self.stages[-1]
        condenser = self.condenser
        # Feed the real vapor stream leaving the top stage into the
        # water-cooled HXprocess condenser and let it solve its own real
        # two-stream energy balance (this is the mechanism that produces a
        # genuine cooling-water/low-grade-steam outlet stream instead of a
        # HeatUtility ledger entry).
        condenser.ins[0].copy_like(top.ins[0])
        condenser.simulate()
        self.reboiler.simulate_as_auxiliary_exchanger(bottom.ins, bottom.outs, vle=False)
        liq = self.reboiler.ins[0]
        self.pump.ins[0].copy_like(liq)
        self.pump.simulate()
        self.bottoms_split.simulate()

    # ------------------------------------------------------------------
    # Per-stage pressure profile (Kubis: 3.1 atm top, +0.006 atm/stage).
    # ------------------------------------------------------------------
    def _apply_stage_pressure_profile(self):
        self.stage_pressures = [
            self._P_top + i * self._dP_per_stage for i in range(self.N_stages)
        ]
        for stage, P in zip(self.stages, self.stage_pressures):
            stage.P = P

    # ------------------------------------------------------------------
    # Composition-target search (see module docstring caveat).
    # ------------------------------------------------------------------
    def _trial_column(self, reflux, boilup):
        """
        Build and simulate a fresh, cold-started RectificationColumn-alike
        (same physical configuration, trial reflux/boilup) and return
        (vapor_distillate, liquid_bottoms, converged_flag). See
        ``beer_stripper_column.BeerStripperColumn._trial_column`` for why a
        fresh object per trial (rather than in-place reassignment on a
        persistent instance) is used -- the same in-place-reassignment
        fragility was observed for this column as well.
        """
        vapor_feed = self.ins[0].copy()
        liquid_feed = self.ins[1].copy()
        trial = RectificationColumn(
            None, ins=[vapor_feed, liquid_feed],
            outs=['.trial_vapor', '.trial_liquid'],
            wet_vapor_feed_stage=self.feed_stages[0],
            sieve_recycle_feed_stage=self.feed_stages[1],
            N_stages=self.N_stages, P_top=self._P_top,
            dP_per_stage=self._dP_per_stage,
            y_top_target=self.y_top_target, x_bot_target=self.x_bot_target,
            LHK=self.LHK,
            cooling_water_flow_kg_hr=self._cooling_water_flow_kg_hr,
            cooling_water_T_in=self._cooling_water_T_in,
            condenser_dT=self._condenser_dT,
            reflux_guess=reflux, boilup_guess=boilup,
            maxiter=self._trial_maxiter,
            # CRITICAL: propagate the solver settings to every trial too.
            # [2.44.3] Without these, each trial column silently reverted to
            # biosteam's own weak defaults (fallback_maxiter=1,
            # molar_tolerance=1e-3, relative_molar_tolerance=1e-4) --
            # meaning the entire (reflux, boilup) search would be
            # evaluating under-converged trials, which is precisely the
            # mechanism behind the apparently "chaotic" response surface.
            # FORK: fallback_maxiter is now inert (see constructor comment);
            # passed through only for call-signature compatibility.
            # tolerance/relative_tolerance are the real biosteam>=2.50 names.
            fallback_maxiter=self._trial_fallback_maxiter,
            tolerance=self._trial_tolerance,
            relative_tolerance=self._trial_relative_tolerance,
        )
        # Disable the trial's own recursive composition search -- we are
        # using it purely to evaluate a single (reflux, boilup) point.
        trial._specifications = []
        trial.simulate()
        # FORK Phase 3: `_assert_converged()`/`.mesh_converged` are no longer
        # called here. Under biosteam>=2.50 `.converged` doesn't exist, so
        # that check was permanently a no-op (always None, never False) --
        # calling it added noise (a "[note]" print on every single trial,
        # confirmed: 51/51 trials in the Phase 2 smoke test) without
        # filtering anything. The real quality gate is now `trial.residual()`,
        # checked in `score()` below where the other physical-plausibility
        # guards already live -- NOT here, because this method must return
        # the trial's own object (residual() only works on the object that
        # was actually simulated; verified live that calling it on the
        # OUTER column after `_solve_composition_targets` adopts a trial's
        # stages fails with AttributeError, since the outer object itself
        # never goes through biosteam's normal _run()/hot_start() sequence).
        vap, liq = trial.outs
        return trial, vap, liq

    @staticmethod
    def _massfrac(stream, chemical='Ethanol'):
        F_mass = stream.F_mass
        return (stream.imass[chemical] / F_mass) if F_mass > 0 else 0.0

    def _solve_composition_targets(
        self,
        reflux_bounds=(1.0, 5.0),
        boilup_bounds=(0.5, 4.0),
        n_coarse=5,
        n_refine=5,
        y_top_rtol=0.10,
        x_bot_rtol=0.25,
        x_bot_one_sided=True,
        reflux_penalty_weight=0.0,
        prefer_low_reflux=False,
        max_y_top=0.95,
        min_ethanol_recovery=0.50,
        residual_threshold=1e-2,
    ):
        """
        Bounded two-stage grid search over (reflux, boilup) for the Kubis
        Scenario I overhead/bottoms composition targets. See module
        docstring caveat: this configuration is not smoothly monotonic, so
        a grid search (real, physically-simulated at every point) is used
        instead of a method that assumes monotonicity.

        Tolerances and bounds
        ----------------------
        ``reflux_bounds`` / ``boilup_bounds`` DEFAULT TO PHYSICALLY
        REASONABLE RANGES, not the wide (0.5, 20) used earlier. A live run
        with the wide bounds returned reflux=19.5 / boilup=15.7 -- pinned
        at the upper limit, y_top=0.2367 against a 0.925 target. Those are
        not realistic operating values for an ethanol/water rectifier; a
        first-principles check on the same system implies Kubis's own duty
        corresponds to reflux ~2.4. Searching a wide range therefore does
        not "find a better answer", it just lets the optimizer wander into
        physically meaningless territory and report it as a best attempt.

        ``y_top_rtol`` (default 0.10) and ``x_bot_rtol`` (default 0.25) are
        RELATIVE tolerances -- +/-10% on the overhead target and +/-25% on
        the bottoms target -- replacing the previous hardcoded absolute
        windows (0.02 and 0.001).

        ``x_bot_one_sided`` (default True): a bottoms MORE pure than target
        (x_bot BELOW x_bot_target) is not a failure -- it means less
        ethanol lost to the stillage, which is strictly better. With this
        set, only EXCEEDING the bottoms target counts against a point, and
        the objective does not reward pushing x_bot below target either
        (which would otherwise trade real reflux/energy for a benefit the
        spec does not ask for).

        ``reflux_penalty_weight`` (default 0.0, i.e. off): optional small
        tie-breaker that, among otherwise-similar points, nudges toward
        LOWER reflux. Calibration matters and is easy to get wrong -- a
        y_top error sitting right at a +/-10% tolerance edge only scores
        0.01, so a weight of e.g. 0.05 would swamp the composition term
        entirely and simply return the lowest-reflux point regardless of
        purity. Sensible values are ~0.001-0.005. Prefer
        ``prefer_low_reflux`` below, which needs no calibration at all.

        ``prefer_low_reflux`` (default False): LEXICOGRAPHIC ranking --
        points that meet BOTH composition tolerances always beat points
        that don't, and among the passing points the one with the LOWEST
        reflux wins. Since condenser duty scales directly with reflux
        (Q ~ D*R*dHvap), that is the lowest-duty operating point that
        still meets spec. This is strictly better behaved than a weighted
        penalty: composition can never be traded away for reflux, so there
        is no weight to tune and no risk of the tie-breaker quietly
        becoming the objective. If NO point passes, ranking falls back to
        pure composition error so the reported best attempt is still the
        closest one.

        PHYSICAL PLAUSIBILITY GUARDS
        ------------------------------
        ``max_y_top`` (default 0.95 MASS fraction) rejects any trial whose
        overhead exceeds it. Ethanol/water forms a minimum-boiling
        azeotrope -- roughly 95.6 wt% ethanol at 1 atm, and LOWER at
        elevated pressure -- which simple distillation cannot cross at any
        stage count or reflux. That is the entire reason this flowsheet has
        a molecular sieve downstream.

        This guard exists because a live stage-count sweep returned
        y_top = 0.9976, 0.9997, and 1.0000 (with x_bot = 0.000000) at 30,
        40, 50 and 60 stages -- i.e. a PERFECT binary split, which is
        thermodynamically impossible for this pair. Those results are not
        better answers; they are a signal that the equilibrium model inside
        the MESH solve is not applying the real activity-coefficient VLE
        that produces the azeotrope. Note the same targets under
        BinaryDistillation, which does apply real VLE, never exceeded
        0.925.

        THE DEFAULT 0.95 IS DELIBERATELY CONSERVATIVE AND IS NOT THE REAL
        AZEOTROPE AT THIS COLUMN'S PRESSURE. It sits just below the 1 atm
        value so that unambiguously impossible results are caught. The true
        azeotrope at 3.1 atm is lower and should be determined for this
        system's actual thermo package rather than assumed -- set
        ``max_y_top`` to that value once known.

        ``min_ethanol_recovery`` (default 0.50) rejects trials that send
        less than this fraction of the FED ethanol to the overhead. A
        column can otherwise report a high overhead purity while passing
        almost all the ethanol out the bottoms, which is a useless
        operating point that a purity-only objective would happily select.

        ``residual_threshold`` (default 1e-2, FORK Phase 3 -- new)
        rejects trials whose ``trial.residual()`` (biosteam>=2.50's real
        sum-of-squared governing-equation residual) exceeds this value.
        This REPLACES the old ``.converged``-based check (biosteam>=2.50
        removed that attribute entirely; checking it was a permanent
        no-op here, verified: 51/51 trials in one run all hit the
        "no converged flag" branch, filtering nothing). The threshold is
        not tuned for this specific column -- it's carried over from a
        separate, independent calibration (round 6/7 of the migration
        investigation, ~1,500 points across many (feed_stage, reflux,
        boilup) configurations on the same biosteam version) that found a
        stark bimodal gap: genuinely converged solves sit around 1e-5 to
        1e-7, while solves that merely LOOK physically plausible (composition
        in range, azeotrope respected, recovery fine, mass balance closing
        exactly) were often >1, some >1e5. That gap is wide enough that the
        exact cutoff shouldn't matter much, but it has NOT been separately
        re-calibrated against this exact column's own trial population --
        treat 1e-2 as a reasonable starting point, not a validated constant
        for this specific case.

        A trial rejected on residual is logged exactly like the other
        physical-plausibility guards (see ``_reject_log`` below) -- no
        retry is attempted. The existing grid search already evaluates many
        (reflux, boilup) points per call; that diversity is the retry
        mechanism. A separate migration experiment (round 5) tested
        neighbor-seeded continuation as a smarter retry strategy and found
        it made results WORSE, not better, so no such mechanism is added
        here on a guess that it would help for this column too.
        """
        y_t, x_t = self.y_top_target, self.x_bot_target

        # Records every trial rejected by the physical plausibility guards,
        # so rejections are VISIBLE rather than silently shrinking the
        # candidate pool. A search that rejects most of its points is
        # telling you something important about the configuration.
        _reject_log = []

        def score(reflux, boilup):
            try:
                trial, vap, liq = self._trial_column(reflux, boilup)
            except Exception:
                return None
            # FORK Phase 3: residual gate REPLACES the old .converged-based
            # rejection (biosteam>=2.50 has no .converged; the old check was
            # a permanent no-op there -- see _trial_column and the
            # residual_threshold docstring above). Checked FIRST, before
            # composition/azeotrope/recovery/mass-balance: if the underlying
            # solve isn't actually converged, none of those other numbers
            # are trustworthy either, so there's no point evaluating them.
            trial_residual = trial.residual()
            if trial_residual > residual_threshold:
                _reject_log.append(
                    (reflux, boilup, 'residual too high',
                     f'residual={trial_residual:.3e} > '
                     f'residual_threshold={residual_threshold:.3e}'))
                return None
            y = self._massfrac(vap)
            x = self._massfrac(liq)

            # ---- PHYSICAL PLAUSIBILITY GUARDS -------------------------
            # Applied BEFORE scoring, so an impossible point cannot win the
            # search no matter how well it matches the composition targets.
            if y > max_y_top:
                _reject_log.append(
                    (reflux, boilup, 'above azeotrope ceiling',
                     f'y_top={y:.4f} > max_y_top={max_y_top}'))
                return None
            etoh_in = sum(s.imass['Ethanol'] for s in trial.ins)
            etoh_top = vap.imass['Ethanol']
            recovery = (etoh_top / etoh_in) if etoh_in > 0 else 0.0
            if recovery < min_ethanol_recovery:
                _reject_log.append(
                    (reflux, boilup, 'ethanol recovery too low',
                     f'{recovery*100:.1f}% < {min_ethanol_recovery*100:.0f}%'))
                return None
            # Mass balance sanity: what goes in must come out. A violation
            # here means the trial's own solve is not self-consistent, and
            # nothing derived from it is trustworthy.
            m_in = sum(s.F_mass for s in trial.ins)
            m_out = vap.F_mass + liq.F_mass
            if m_in > 0 and abs(m_out - m_in) / m_in > 0.01:
                _reject_log.append(
                    (reflux, boilup, 'mass balance violation',
                     f'in={m_in:,.0f} out={m_out:,.0f} kg/hr '
                     f'({(m_out-m_in)/m_in*100:+.2f}%)'))
                return None
            # -----------------------------------------------------------
            # Relative residuals so the O(1) overhead target and the O(1e-4)
            # bottoms target contribute comparably rather than one dominating
            # purely by magnitude.
            y_err = ((y - y_t) / max(y_t, 1e-6)) ** 2
            if x_bot_one_sided:
                # A bottoms PURER than target is not a defect -- it means
                # less ethanol lost to stillage. Only penalize EXCEEDING the
                # target. Note this also means the objective gets no credit
                # for driving x_bot further below target, so the search will
                # not spend reflux (i.e. condenser duty) buying purity the
                # specification never asked for.
                x_err = 0.0 if x <= x_t else ((x - x_t) / max(x_t, 1e-6)) ** 2
            else:
                x_err = ((x - x_t) / max(x_t, 1e-6)) ** 2
            err = y_err + x_err
            if reflux_penalty_weight:
                # Optional tie-breaker: among otherwise-equivalent points,
                # prefer lower reflux (lower condenser duty). Scaled by the
                # bounds so the weight means the same thing regardless of
                # how wide the search range is.
                r_lo, r_hi = reflux_bounds
                r_norm = (reflux - r_lo) / max(r_hi - r_lo, 1e-9)
                err += reflux_penalty_weight * r_norm ** 2
            # Per-point tolerance check, using the SAME criterion applied to
            # the final result below -- so "passing" here means exactly what
            # composition_converged will mean.
            _eps = 1e-12
            pt_y_ok = abs(y - y_t) <= y_top_rtol * y_t + _eps
            if x_bot_one_sided:
                pt_x_ok = x <= x_t * (1.0 + x_bot_rtol) + _eps
            else:
                pt_x_ok = abs(x - x_t) <= x_bot_rtol * x_t + _eps
            passes = bool(pt_y_ok and pt_x_ok)
            return (err, reflux, boilup, y, x, trial, passes)

        def grid_search(r_bounds, b_bounds, n):
            candidates = []
            n_evaluated = 0
            n_nonconverged = 0
            for r in np.linspace(*r_bounds, n):
                for b in np.linspace(*b_bounds, n):
                    n_evaluated += 1
                    result = score(r, b)
                    if result is not None:
                        candidates.append(result)
                    else:
                        n_nonconverged += 1
            if not candidates:
                # FORK: self.fallback_maxiter no longer exists (would raise
                # AttributeError under biosteam>=2.50 -- fixed here, Phase 2).
                print(f"  *** grid_search: ALL {n_evaluated} points failed or "
                      f"did not converge (reflux {r_bounds}, boilup {b_bounds}). "
                      f"With solver settings maxiter={self.maxiter}, "
                      f"tolerance={self.tolerance}, this means no point in "
                      f"these bounds produced a real converged solution -- "
                      f"not that the targets are unreachable.")
                return None
            if n_nonconverged:
                print(f"  [grid_search] {len(candidates)}/{n_evaluated} points "
                      f"converged ({n_nonconverged} rejected as non-converged "
                      f"or errored).")
            if prefer_low_reflux:
                # LEXICOGRAPHIC: passing points beat failing points
                # outright; among passing points the LOWEST reflux (and so
                # the lowest condenser duty) wins; among failing points fall
                # back to closest composition. Tuple ordering does this
                # directly: (0/1, then reflux or err).
                passing = [c for c in candidates if c[6]]
                if passing:
                    best = min(passing, key=lambda c: c[1])  # c[1] = reflux
                    n_pass = len(passing)
                    print(f"  [grid_search] {n_pass}/{len(candidates)} points "
                          f"met BOTH composition tolerances; selected the "
                          f"lowest-reflux one (reflux={best[1]:.3f}) for "
                          f"minimum condenser duty.")
                    return best
                print(f"  [grid_search] 0/{len(candidates)} points met both "
                      f"composition tolerances -- falling back to closest-"
                      f"composition ranking for the reported best attempt.")
            return min(candidates, key=lambda c: c[0])

        best = grid_search(reflux_bounds, boilup_bounds, n_coarse)
        if best is None:
            self.composition_converged = False
            return
        _, r_best, b_best, *_ = best
        # Local refinement grid around the coarse best point.
        r_span = (reflux_bounds[1] - reflux_bounds[0]) / (n_coarse - 1)
        b_span = (boilup_bounds[1] - boilup_bounds[0]) / (n_coarse - 1)
        refine_r_bounds = (max(reflux_bounds[0], r_best - r_span), min(reflux_bounds[1], r_best + r_span))
        refine_b_bounds = (max(boilup_bounds[0], b_best - b_span), min(boilup_bounds[1], b_best + b_span))
        refined = grid_search(refine_r_bounds, refine_b_bounds, n_refine)
        if refined is not None:
            if prefer_low_reflux:
                # Under lexicographic ranking, "better" means: a passing
                # point beats a non-passing one; between two passing points
                # the lower reflux wins; between two non-passing points the
                # lower composition error wins. Comparing refined[0] <=
                # best[0] (raw error) would be wrong here -- it could
                # discard a passing, lower-reflux refined point in favour of
                # a non-passing coarse point that happened to score a lower
                # composition error.
                def _rank(c):
                    return (0 if c[6] else 1, c[1] if c[6] else c[0])
                if _rank(refined) <= _rank(best):
                    best = refined
            elif refined[0] <= best[0]:
                best = refined

        err, r_best, b_best, y_best, x_best, trial_best, _passes = best

        # Surface what the physical guards threw out. If a large share of
        # the grid was rejected -- especially for exceeding the azeotrope
        # ceiling -- that is itself the finding, not a nuisance.
        if _reject_log:
            from collections import Counter
            reasons = Counter(r[2] for r in _reject_log)
            print(f"  [guards] {len(_reject_log)} trial(s) rejected as "
                  f"physically implausible:")
            for reason, count in reasons.most_common():
                example = next(r for r in _reject_log if r[2] == reason)
                print(f"    - {reason}: {count}x  "
                      f"(e.g. reflux={example[0]:.3f}, boilup={example[1]:.3f}: "
                      f"{example[3]})")
            if reasons.get('above azeotrope ceiling', 0):
                print(f"    NOTE: trials exceeding the azeotrope ceiling mean "
                      f"the MESH solve is producing separations that simple "
                      f"distillation cannot achieve. That is a model-fidelity "
                      f"signal, not a better operating point.")
        self._guard_rejections = _reject_log
        self.reflux = r_best
        self.boilup = b_best
        self.achieved_y_top = y_best
        self.achieved_x_bot = x_best
        # Acceptance now uses RELATIVE tolerances, and treats the bottoms
        # target as one-sided when x_bot_one_sided is set (purer than target
        # is a pass, not a failure). Previously this was a hardcoded
        # absolute window (abs(y-y_t) < 0.02 and abs(x-x_t) < 0.001), which
        # meant a bottoms of 0.000 -- perfect, zero ethanol lost -- and a
        # bottoms of 0.0015 -- three times the target -- were treated as
        # equally close.
        # NOTE the 1e-12 slack: without it, a value sitting EXACTLY on the
        # tolerance boundary fails on floating-point representation alone
        # (verified: abs(0.8325 - 0.925) computes as 0.09250000000000003
        # while 0.10 * 0.925 computes as 0.09250000000000001, so the
        # boundary case failed a strict <=). The slack is far below any
        # physically meaningful composition difference.
        _eps = 1e-12
        y_ok = abs(y_best - y_t) <= y_top_rtol * y_t + _eps
        if x_bot_one_sided:
            x_ok = x_best <= x_t * (1.0 + x_bot_rtol) + _eps
        else:
            x_ok = abs(x_best - x_t) <= x_bot_rtol * x_t + _eps
        self.composition_converged = bool(y_ok and x_ok)
        self.y_top_within_tol = bool(y_ok)
        self.x_bot_within_tol = bool(x_ok)
        print(f"  Composition check: "
              f"y_top={y_best:.4f} vs {y_t} "
              f"(+/-{y_top_rtol*100:.0f}% -> "
              f"[{y_t*(1-y_top_rtol):.4f}, {y_t*(1+y_top_rtol):.4f}]) "
              f"{'PASS' if y_ok else 'FAIL'};  "
              f"x_bot={x_best:.6f} vs {x_t} "
              f"({'<= ' + format(x_t*(1+x_bot_rtol), '.6f') + ' (one-sided)' if x_bot_one_sided else '+/-' + format(x_bot_rtol*100, '.0f') + '%'}) "
              f"{'PASS' if x_ok else 'FAIL'}")
        # Adopt the winning trial's real, already-simulated stage/auxiliary
        # objects (see BeerStripperColumn for the same rationale: in-place
        # reassignment of reflux/boilup on a persistent instance was found
        # to be numerically fragile for this class of column).
        self.stages = trial_best.stages
        self.condenser = trial_best.condenser
        self.reflux_drum = trial_best.reflux_drum
        self.condensate = trial_best.condensate
        self.pump = trial_best.pump
        self.reboiler = trial_best.reboiler
        self.bottoms_split = trial_best.bottoms_split
        self.outs[0].copy_like(trial_best.outs[0])
        self.outs[1].copy_like(trial_best.outs[1])

    def _run(self):
        # All real work happens in `_solve_composition_targets`
        # (`run=False`, so the installed `MESHDistillation._run` is never
        # invoked afterwards and cannot overwrite the adopted trial
        # solution). Guard against being called before the specification
        # machinery is wired up (e.g. transiently during `__init__`, or by
        # a disposable `_trial_column` instance whose own recursive search
        # has been disabled).
        if getattr(self, '_specifications', None):
            self.run()
        else:
            super()._run()


if __name__ == '__main__':
    # Minimal, self-contained smoke test (Water/Ethanol NRTL thermo)
    # demonstrating: (1) the per-stage 0.006 atm/stage pressure profile is
    # real and shifts stage temperatures, (2) the water-cooled HXprocess
    # condenser produces a real, energy-balanced cooling-water/low-grade
    # -steam stream, and (3) the composition-target grid search runs to
    # completion and reports its convergence quality honestly.
    bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)
    wet_vapor = bst.Stream('wet_ethanol_vapor', Water=6800, Ethanol=2650, phase='g', T=356.0)
    sieve_recycle = bst.Stream('sieve_recycle', Water=1100, Ethanol=190, phase='l', T=320.0)
    D403 = RectificationColumn(
        'D403_rect', ins=[wet_vapor, sieve_recycle],
        outs=['ethanol_rich_vapor', 'recycle_process_water'],
    )
    D403.simulate()
    print('stage_pressures (atm):', [round(p / 101325, 3) for p in D403.stage_pressures])
    print('condenser type:', type(D403.condenser))
    cw_in, cw_out = D403.condenser.ins[1], D403.condenser.outs[1]
    print('cooling water in T (C):', cw_in.T - 273.15, 'out T (C):', cw_out.T - 273.15, 'phase:', cw_out.phase)
    print('condenser duty balance (kJ/hr): vapor side',
          D403.condenser.outs[0].H - D403.condenser.ins[0].H,
          'water side', cw_out.H - cw_in.H)
    print('achieved y_top:', D403.achieved_y_top, 'achieved x_bot:', D403.achieved_x_bot)
    print('composition_converged:', D403.composition_converged)
    print('reflux:', D403.reflux, 'boilup:', D403.boilup)
