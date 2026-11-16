"""
Steam-generating condenser for the corn stover CBP-ETJ model.

WHY THIS EXISTS
---------------
`clean_steam_generator.generate_clean_steam` (shared with Poplar, DO NOT EDIT)
builds a standalone `bst.HXutility` and scales a fresh water stream until it
absorbs the condenser duty (:97-111, :122-124)::

    heater = bst.HXutility(f'{ID}_heater', ins=feed_water, outs=f'{ID}_steam',
                           T=None, V=1.0, rigorous=True)
    scale_factor = Q_recovered_kJ_per_hr / duty_per_kg_at_seed_flow
    feed_water.F_mass = feed_water.F_mass * scale_factor

An `HXutility` BUYS its duty. So the condenser duty is used only as a number to
size the flow, while the energy itself comes from purchased utility steam, and
the rectification condenser separately dumps its real duty to cooling water.
The flow is also scaled to the available SUPPLY rather than to the
pasteurization DEMAND.

This module replaces that with an actual thermal linkage, per the owner's
instruction: "No crediting, actual linkage. Remember we're doing UA on this.
It has to be rigorous."

Kubis et al. (2023), Sustainable Energy & Fuels 7, 3842-3852, p. 3843, Fig. 1
caption, describes exactly this unit:

    "Exchanging the air-cooled condenser with a shell-and-tube heat exchanger
    (in green) enabled low-grade steam generation which was compressed and
    injected for pasteurization. Distillation operating pressure was increased
    from 1 to 3.2 atm to enable waste heat recovery."

ONE SHELL, NOT TWO
------------------
Per that caption and the owner's decision, this is a single exchanger doing
both jobs, so it is sized and costed on the FULL condensing duty, not on the
cooling-water residual. `total_heat_transfer` and `get_streams` are both
overridden to make `HX._design` do that; see their docstrings. Sizing on the
residual (the obvious but wrong reading of `HX._design`) understated the
column's installed cost by ~8% in testing, because the surface that boils the
water would have been costed nowhere.

FEASIBILITY IS NOT OPTIONAL
---------------------------
`bst.HXprocess` enforces the pinch natively -- given a hot stream below the
cold-side target it simply stops transferring (measured: an 80.85 C hot stream
with `T_lim1 = 100 C` leaves the cold outlet at 63.30 C, with no error raised).
Subclassing `HXutility` and doing the enthalpy balance by hand opts OUT of that
protection, so this module puts it back explicitly. Without the check, this
class will happily report `shortfall = 0.0` for heat flowing uphill.

This is why Kubis raises the column pressure. At 1 atm a 92.5 wt% ethanol
overhead condenses at 78.3 C and cannot boil 1 atm water (99.97 C) at all;
at the paper's 3.1 atm rectifying pressure it condenses at 110.07 C, a
+10.10 K approach. The minimum column pressure for a 5 K approach is 2.63 atm.

TWO CONSTRAINTS ESTABLISHED BY EXECUTION AGAINST BioSTEAM 2.44.3
---------------------------------------------------------------
(a) The auxiliary condenser's `_run` is NEVER called.
    `distillation.py:851-853` drives it as
    `condenser.simulate(run=False, design_kwargs=dict(duty=Q_condenser))`.
    With `run=False` the `_run` method is skipped entirely, so the water ->
    steam phase change can only happen in `_design`, i.e. in the SUMMARY
    phase, which runs after every `_run` in the system path.

    CONSEQUENCE: every unit fed by the steam outlet must be simulated AFTER
    the column. `assert_water_side_current` makes that non-optional.

(b) The water flow must be fixed BEFORE the system simulates.
    When this class set the flow itself inside `_design`, upstream units sized
    on an empty stream and reported nonsense (a preheater measured
    -507.156 GJ/hr). The caller fixes the water feed from the pasteurization
    demand; this class only decides whether it can meet it.

ENERGY IDENTITY -- check this after any edit
--------------------------------------------
    residual = duty + Q_to_water

with `duty` negative (heat removed from the condensing side), `Q_to_water`
positive, and `residual` what still goes to cooling water. The live values
depend on the column; re-derive `duty` from the column's own formula
(`condenser.outs[0].H - condenser.ins[0].H`, distillation.py:833) rather than
from `self.Hnet`, which for a 2-in/2-out unit includes the water feed's
absolute enthalpy and is NOT the condenser duty.

THE SWAP IS ONE-WAY
-------------------
There is no revert. Constructing the replacement re-docks the column's
auxiliary superposition streams onto it, which leaves the stock condenser's
own ports as MissingStream. Putting the stream objects back by hand does NOT
restore the column: measured, a column reverted that way re-simulated to an
installed cost of USD 34.99M against USD 7.30M for a never-swapped column,
with its cooling duty replaced by a second low_pressure_steam HEATING draw.
Rebuilding properly would mean calling the column's own
`_load_components(partial_condenser, condenser_thermo, reboiler_thermo)`
(distillation.py:342, :349), whose three arguments are constructor-only and
not stored, and which would also recreate the reboiler, pump and splits on an
already-simulated column.

A broken revert is worse than none, because its failure mode is a silent
5x capital error. To get a stock column, build a fresh one.

Cornstover-local by project convention: the shared Poplar modules are not
edited.
"""

from biosteam.units.heat_exchange import HX, HXutility

__all__ = (
    'SteamGeneratingCondenser',
    'install_steam_generating_condenser',
)

# NOTE: there is deliberately NO revert function. See THE SWAP IS ONE-WAY in
# the module docstring.

#: Clean-steam generation pressure, Pa. 1 atm, matching
#: ``clean_steam_generator.P_LOW_DEFAULT_ATM = 1.0`` (:59) and Kubis Fig. 1
#: ("Saturated Steam, 1 atm, 100 C").
P_STEAM_DEFAULT = 101325.0

#: Minimum temperature approach, K, between the condensing side and the
#: boiling water. Set to ``pasteurization_steam_heater.DT_PINCH`` (5.0), the
#: value already used elsewhere in this model and BioSTEAM's own `HXprocess`
#: default, so the hard gate only ever catches genuine second-law violations
#: and introduces no unsourced constant. The ACTUAL approach is recorded on
#: ``self.approach_K`` every design so a thin-but-legal case is never silent.
DT_APPROACH_MIN = 5.0

#: Duties below this magnitude (kJ/hr) are not worth a heat utility.
_DUTY_EPS = 1.0

#: A stream is treated as fully vaporized at or above this vapor fraction.
_V_FULL = 0.999


class SteamGeneratingCondenser(HXutility):
    """
    A distillation condenser that boils a clean water stream with its own
    condensing duty and charges only the surplus to cooling water.

    Inlets
    ------
    ins[0] : the condensing vapor (set by the column, not by this class)
    ins[1] : clean feedwater, flow already fixed to the pasteurization demand

    Outlets
    -------
    outs[0] : the condensate (set by the column)
    outs[1] : clean steam

    Attributes set during ``_design``
    ---------------------------------
    Q_to_water : float
        kJ/hr delivered to the water side. Positive.
    Q_residual : float
        kJ/hr still to be removed by cooling water. Negative when there is
        surplus condensing duty.
    shortfall : float
        kJ/hr by which the condensing duty fell short of fully boiling the
        requested water flow. 0.0 when the demand was met. Non-zero means
        ``outs[1]`` is NOT saturated steam and the pasteurization duty will
        not be met.
    approach_K : float
        Actual temperature approach, condensing side minus boiling water.
        Recorded even when comfortably positive, so a thin design is visible.
    design_count : int
        Incremented every ``_design``. Used by the staleness guard.
    """

    _N_ins = 2
    _N_outs = 2

    # BioSTEAM regenerates `line` and `ticket_name` for any subclass: measured,
    # an unpinned HXutility subclass gets line='<ClassName>' and
    # ticket_name='U'. Pinned to HXutility's own values so unit tables and the
    # baseline record still identify this as a heat exchanger.
    line = 'Heat exchanger'

    #: Clean-steam pressure, Pa.
    P_steam = P_STEAM_DEFAULT

    #: Minimum approach, K. Override per instance to tighten or relax.
    dT_approach_min = DT_APPROACH_MIN

    # Class-level defaults so the guard can tell "never designed" apart from
    # "designed and fine". Without these, calling the guard before any _design
    # raises AttributeError, which a try/except in a UA loop would silently
    # turn into a pass.
    shortfall = None
    Q_to_water = None
    Q_residual = None
    approach_K = None
    design_count = 0

    #: Set in _design; read by `total_heat_transfer` so the shell is sized on
    #: the full condensing duty rather than the cooling residual.
    _sizing_duty = None

    @property
    def total_heat_transfer(self):
        """
        [float] kJ/hr used by ``HX._design`` to size the shell.

        Overridden. ``HXutility.total_heat_transfer`` returns
        ``abs(self.net_duty)`` (heat_exchange.py:442-445), which after this
        class removes the recovered duty holds only the cooling-water
        residual -- so the surface that boils the water would be costed
        nowhere. This is ONE shell doing both jobs (Kubis Fig. 1 caption), so
        it is sized on the full condensing duty.
        """
        if self._sizing_duty is None:
            return abs(self.net_duty)
        return abs(self._sizing_duty)

    # HXutility binds ``Q = total_heat_transfer`` at class level
    # (heat_exchange.py:446). Overriding only the property would leave ``Q``
    # pointing at the stock one, so ``.Q`` would report the cooling residual
    # while area and cost used the full duty. HXN reads ``.Q``
    # (hxn/hxn_synthesis.py:257, _heat_exchanger_network.py:277) and this
    # class passes ``hxn_ok=True``, so the two must agree.
    Q = total_heat_transfer

    def get_streams(self):
        """
        Return the four streams ``HX._design`` takes the LMTD from.

        Overridden. ``HXutility.get_streams`` (heat_exchange.py:603-608)
        returns ``(ins[0], utility_inlet, outs[0], utility_outlet)``, so the
        driving force would come from the cooling water alone and the water
        side would never enter the area at all.

        Which pair is returned depends on ``self._lmtd_pair``, because
        ``_design`` sizes on BOTH and keeps the larger area. Do NOT assume the
        process pair is the conservative one: it is not.
        ``heat_transfer.heuristic_overall_heat_transfer_coefficient`` returns
        1.0 for a condensing/boiling pair and 0.5 for the cooling-water pair,
        so switching to the process pair halves the LMTD but also DOUBLES U.
        Measured on identical columns at the same full duty, the
        patched/stock area ratio was 1.199 at 3.1 atm, 0.997 at 4 atm, 0.840
        at 6 atm and 0.776 at 8 atm -- above about 4 atm the process pair
        alone UNDERSTATES area and installed cost, and a UA sweep over column
        pressure crosses the sign change.
        """
        if getattr(self, '_lmtd_pair', 'process') == 'utility':
            return HXutility.get_streams(self)
        return self.ins[0], self.ins[1], self.outs[0], self.outs[1]

    def _design(self, duty=None):
        if duty is None:
            # Reachable: any unit-level `condenser.simulate()` runs
            # HXutility._run and then _design() with no kwargs. Measured, the
            # Hnet fallback then INVERTS the unit -- Hnet = -44,591 kJ/hr,
            # Q_to_water -> 0, and the condenser charges low_pressure_steam
            # ~86 GJ/hr. Hnet is not the condenser duty for a 2-in/2-out unit;
            # it includes the water feed's absolute enthalpy. Refuse rather
            # than silently produce a wrong energy balance.
            raise ValueError(
                f"{self.ID}._design() was called without a duty. For this "
                f"two-inlet condenser `self.Hnet` is NOT the condensing duty "
                f"(it includes the feedwater's absolute enthalpy), so there "
                f"is no safe fallback. The column passes the duty explicitly "
                f"(distillation.py:851-853); simulate the COLUMN, not this "
                f"unit on its own."
            )

        water = self.ins[1]
        steam = self.outs[1]
        inlet = self.ins[0]
        outlet = self.outs[0]

        # Condensing duty is negative (heat removed). Only a negative duty can
        # boil anything.
        Q_avail = -duty if duty < 0 else 0.0

        # The flow is NOT set here -- see constraint (b).
        steam.copy_like(water)
        steam.P = self.P_steam

        Q_to_water = 0.0
        self.shortfall = 0.0
        self.approach_K = None

        if water.F_mass > 0.0 and Q_avail > 0.0:
            # A proper VLE flash, not an enthalpy assignment: setting .H
            # directly leaves the phase alone and produces superheated LIQUID
            # (measured once at 236.6 C).
            steam.vle(V=1.0, P=self.P_steam)
            T_boil = steam.T

            # FEASIBILITY. BioSTEAM's HXprocess would enforce this for us;
            # this class opts out of that by doing the balance by hand, so the
            # check goes back in explicitly. The condensing side is the hotter
            # of its own inlet/outlet.
            # MIN, not max. Against isothermally boiling water the binding
            # constraint is the COLDEST point of the hot side. Using max()
            # accepted a desuperheating condenser (130.00 C vapour -> 100.00 C
            # liquid against water boiling at 99.974 C) with a reported
            # approach of +30.026 K when the true approach is +0.026 K. The
            # spread is reachable in-path: a 3.1 atm BinaryDistillation shows
            # 7.21 K between condenser inlet and outlet at y_top=0.45, larger
            # than the gate itself.
            T_cond = min(inlet.T, outlet.T)
            self.approach_K = T_cond - T_boil
            if self.approach_K < self.dT_approach_min:
                raise ValueError(
                    f"{self.ID}: the condensing side is at "
                    f"{T_cond - 273.15:.2f} C but the clean water boils at "
                    f"{T_boil - 273.15:.2f} C at "
                    f"{self.P_steam / 101325:.3f} atm -- an approach of "
                    f"{self.approach_K:+.2f} K, below the required "
                    f"{self.dT_approach_min:.2f} K. Heat cannot flow this "
                    f"way. Raise the column pressure (Kubis et al. 2023 "
                    f"p.3844 raise the distillation train from 1 to 3.2 atm "
                    f"for exactly this reason; the rectifying column runs at "
                    f"3.1 atm) or lower P_steam."
                )

            Q_full = steam.H - water.H
            if Q_full <= Q_avail:
                Q_to_water = Q_full
            else:
                # Not enough condensing duty to boil the whole requested flow.
                # Flash to what it can reach and record the shortfall rather
                # than reporting saturated steam that does not exist.
                steam.vle(H=water.H + Q_avail, P=self.P_steam)
                Q_to_water = steam.H - water.H
                self.shortfall = Q_full - Q_avail

        residual = duty + Q_to_water
        self.Q_to_water = Q_to_water
        self.Q_residual = residual
        self._sizing_duty = duty
        self.design_count += 1

        T_in = inlet.T
        T_out = outlet.T
        # Both branches of HXutility._design's clamp (heat_exchange.py:
        # 618-621), not just the cooling one.
        if residual < 0.0:
            if T_out > T_in:
                T_in = T_out
        else:
            if T_out < T_in:
                T_out = T_in

        if abs(residual) > _DUTY_EPS:
            self.add_heat_utility(
                residual, T_in, T_out,
                heat_transfer_efficiency=self.heat_transfer_efficiency,
                hxn_ok=True,
            )

        # Stamp the steam STATE so the guard can detect staleness a mass check
        # cannot see (a temperature or pressure change at constant flow).
        #
        # The design counter is deliberately NOT part of the stamp. Including
        # it made the guard fire on a legitimate re-run: changing the
        # feedwater temperature leaves the steam saturated at the same
        # pressure and flow, so the compressor's outlet is correctly
        # unchanged, and a counter-based comparison called that stale. If the
        # steam state has not moved, an unchanged downstream result IS the
        # right answer and there is nothing to catch.
        self._steam_stamp = (steam.T, steam.P, steam.H, steam.F_mass)

        # Size on BOTH stream pairings and keep the larger area. Neither is
        # universally conservative (see get_streams), so the bound is taken
        # explicitly rather than argued for. HX._design, not
        # bst.Unit._design: the latter is an AbstractMethod with signature ()
        # and cannot be called this way.
        self._lmtd_pair = 'process'
        HX._design(self)
        area_process = self.design_results.get('Area', 0.0)
        results_process = dict(self.design_results)

        area_utility = 0.0
        if self.heat_utilities and any(u.flow for u in self.heat_utilities):
            self._lmtd_pair = 'utility'
            self.design_results.clear()
            try:
                HX._design(self)
                area_utility = self.design_results.get('Area', 0.0)
            finally:
                self._lmtd_pair = 'process'
            if area_process >= area_utility:
                self.design_results.clear()
                self.design_results.update(results_process)

        self.area_process_pair = area_process
        self.area_utility_pair = area_utility

    def downstream_chain(self, max_units=12):
        """
        Every unit on the steam path, found by following sinks from
        ``outs[1]``.

        The guard defaults to this, so the caller cannot certify only the
        first unit and leave the rest unchecked.
        """
        chain = []
        seen = set()
        stream = self.outs[1]
        while stream is not None and stream.sink is not None:
            unit = stream.sink
            if id(unit) in seen or len(chain) >= max_units:
                break
            seen.add(id(unit))
            chain.append(unit)
            try:
                outlet = unit.outs[unit.ins.index(stream)]
            except (ValueError, IndexError):
                break
            stream = outlet
        return chain

    def _steam_path_inlet(self, unit):
        """The inlet of ``unit`` that lies on the steam path, or None."""
        chain_streams = [self.outs[1]]
        stream = self.outs[1]
        seen = set()
        while stream is not None and stream.sink is not None:
            u = stream.sink
            if id(u) in seen:
                break
            seen.add(id(u))
            try:
                stream = u.outs[u.ins.index(stream)]
            except (ValueError, IndexError):
                break
            chain_streams.append(stream)
        for s in unit.ins:
            if any(s is c for c in chain_streams):
                return s
        return None

    def assert_water_side_current(self, *downstream):
        """
        Raise if the steam is not fully boiled, or if a downstream water-side
        unit ran before the boil.

        This is the guard that makes constraint (a) non-optional. It matters
        most for uncertainty analysis: at several thousand samples per
        configuration, a silent stale pass would corrupt every sample without
        raising anything.

        Call it after the water-side train has been simulated. With no
        arguments it checks every unit on the steam path
        (:meth:`downstream_chain`), which is the safe default; pass units
        explicitly only to narrow it.
        """
        if self.design_count == 0:
            raise RuntimeError(
                f"{self.ID} has never been designed, so there is nothing to "
                f"check. Simulate the column first. (This is raised rather "
                f"than passed quietly because a try/except around the guard "
                f"would otherwise turn 'never ran' into 'all clear'.)"
            )

        steam = self.outs[1]

        if self.shortfall > _DUTY_EPS:
            raise RuntimeError(
                f"{self.ID}: condensing duty is short by "
                f"{self.shortfall / 1e6:,.3f} GJ/hr, so outs[1] is not "
                f"saturated steam (V={steam.vapor_fraction:.4f}). The "
                f"pasteurization duty will NOT be met at this water flow. "
                f"Either the condensing duty is too small for this water "
                f"flow, or the flow was sized against a different slurry "
                f"state. (Kubis et al. 2023 raise the SLURRY inlet "
                f"temperature to 50 C so less steam is needed; the "
                f"clean-steam feedwater itself is not preheated -- see "
                f"build_recycled_water_preheater.)"
            )

        if steam.F_mass > 0.0 and steam.vapor_fraction < _V_FULL:
            raise RuntimeError(
                f"{self.ID}: steam outlet is not fully vaporized "
                f"(V={steam.vapor_fraction:.4f}) but no shortfall was "
                f"recorded. Investigate before trusting any downstream result."
            )

        stamp = getattr(self, '_steam_stamp', None)
        if stamp is None:
            raise RuntimeError(f"{self.ID}: no steam stamp; _design did not "
                               f"complete.")

        # The INLET cannot reveal staleness on its own: it is the same stream
        # object the boil mutated, so by the time anyone can look it already
        # reads the current state. What is checked instead is each unit's OWN
        # result: mass conservation along the steam path (the main test), and
        # a steam-state stamp whose scope is stated at the stamp check below
        # and is narrower than an earlier version of this comment claimed.
        if not downstream:
            downstream = self.downstream_chain()

        for unit in downstream:
            steam_in = self._steam_path_inlet(unit)
            if steam_in is None:
                raise ValueError(
                    f"{unit.ID} is not on the steam path from "
                    f"{self.ID}.outs[1]; it does not belong in the guard set."
                )
            out = unit.outs[unit.ins.index(steam_in)]

            # Mass conservation along the steam path. This is what catches a
            # unit that did not re-run: its predecessor HAS re-run, so its
            # inlet carries the new flow while its outlet still carries the
            # old one. It works for every unit in the chain, not just the
            # direct consumer, which is the hole the previous version had --
            # it only accepted units fed directly by outs[1] and raised
            # ValueError on anything else, so the heater was structurally
            # uncertifiable and a stale heater passed while still reporting
            # the previous sample's result.
            tol = 1e-6 * max(steam_in.F_mass, 1.0)
            if abs(out.F_mass - steam_in.F_mass) > tol:
                raise RuntimeError(
                    f"{unit.ID}: outlet {out.ID} carries "
                    f"{out.F_mass:,.1f} kg/hr but its steam-path inlet "
                    f"{steam_in.ID} carries {steam_in.F_mass:,.1f} kg/hr. "
                    f"The unit did not re-run after the state upstream of it "
                    f"changed. Simulate the water-side train AFTER the "
                    f"column, in order."
                )

            if steam_in is steam and out.F_mass > 0.0 \
                    and out.vapor_fraction < _V_FULL:
                raise RuntimeError(
                    f"{unit.ID} produced V={out.vapor_fraction:.4f} from "
                    f"saturated steam: it ran before the boil. Simulate the "
                    f"water-side train AFTER the column."
                )

            # Self-certifying: compare the unit's OWN result against what it
            # produced at the last check. If the steam state moved but this
            # unit's output did not, it did not re-run.
            #
            # An earlier version asked the caller to call stamp_downstream()
            # after re-simulating. That certified nothing: the stamp was
            # written unconditionally, so the guard compared it to itself.
            #
            # Scope, stated honestly: because outs[1] is saturated vapour at
            # P_steam whenever this guard passes, the stamp is a function of
            # P_steam and flow alone. It therefore adds little beyond the
            # mass check above -- it catches a P_steam change at constant
            # flow, and nothing else. The mass check is what does the work.
            out_signature = (out.T, out.P, out.H, out.F_mass)
            previous = getattr(unit, '_sgc_last_check', None)
            if previous is not None:
                prev_stamp, prev_signature = previous
                if prev_stamp != stamp and prev_signature == out_signature:
                    raise RuntimeError(
                        f"{self.ID} reports a new steam state "
                        f"(T={stamp[0] - 273.15:.3f} C, P={stamp[1]:,.0f} Pa, "
                        f"{stamp[3]:,.1f} kg/hr; design #{self.design_count}) "
                        f"but {unit.ID}'s own outlet is unchanged from the "
                        f"previous check, so it did not re-run. Simulate the "
                        f"water-side train AFTER the column."
                    )
            unit._sgc_last_check = (stamp, out_signature)

def install_steam_generating_condenser(column, feedwater, steam_ID=None,
                                       ID=None, P_steam=P_STEAM_DEFAULT,
                                       dT_approach_min=DT_APPROACH_MIN,
                                       verbose=True):
    """
    Replace ``column.condenser`` with a :class:`SteamGeneratingCondenser`.

    Parameters
    ----------
    column : BinaryDistillation
    feedwater : Stream
        Clean water feed. **Its flow must already be fixed to the
        pasteurization demand** -- see constraint (b). It should have a real
        source unit (a feedwater pump) so it is registered as a system feed.
    steam_ID : str, optional
        ID for the clean steam outlet. Defaults to
        ``f'{ID}_clean_steam'``.
    P_steam : float
        Clean-steam pressure, Pa. Default ``P_STEAM_DEFAULT`` (1 atm).
    dT_approach_min : float
        Minimum approach, K, enforced in ``_design``. Default
        ``DT_APPROACH_MIN`` (5.0).
    verbose : bool
        Print what was swapped and the required simulation order.
    ID : str, optional
        Defaults to ``f'{column.ID}_condenser'``. NOT the stock auxiliary's
        bare ``'condenser'``: the replacement is a top-level REGISTERED unit,
        so two patched columns sharing that ID collide in the flowsheet
        (measured: "has been replaced in registry", and both columns'
        condensers then answer to the same name).

    Returns
    -------
    SteamGeneratingCondenser

    Notes
    -----
    Simulates nothing. The caller must simulate the column and then the
    water-side train, in that order, then call
    ``assert_water_side_current``. There is no separate stamping step: the
    guard certifies the downstream units itself.
    """
    old = column.condenser
    if isinstance(old, SteamGeneratingCondenser):
        if verbose:
            print(f"  [steam condenser] {old.ID} is already a "
                  f"SteamGeneratingCondenser; nothing to do.")
        return old

    if ID is None:
        ID = f'{column.ID}_condenser'
    if steam_ID is None:
        steam_ID = f'{ID}_clean_steam'

    # The demand must be fixed before the system runs -- constraint (b). But
    # `feedwater` is normally the outlet of a not-yet-simulated pump, whose
    # flow is legitimately zero until it runs, so look through to that unit's
    # own inlet rather than rejecting a valid wiring.
    flow = feedwater.F_mass
    checked = feedwater.ID
    if flow <= 0.0 and feedwater.source is not None:
        upstream = [s for s in feedwater.source.ins if s.F_mass > 0.0]
        if upstream:
            flow = sum(s.F_mass for s in upstream)
            checked = f"{feedwater.ID} <- {', '.join(s.ID for s in upstream)}"
    if flow <= 0.0:
        raise ValueError(
            f"feedwater '{feedwater.ID}' has zero flow, and no upstream feed "
            f"of {feedwater.source.ID if feedwater.source else 'it'} carries "
            f"any either. Fix the flow to the pasteurization demand BEFORE "
            f"installing this condenser -- see constraint (b)."
        )

    new = SteamGeneratingCondenser(
        ID,
        ins=(old.ins[0], feedwater),
        outs=(old.outs[0], steam_ID),
        heat_transfer_efficiency=old.heat_transfer_efficiency,
    )
    new.P_steam = P_steam
    new.dT_approach_min = dT_approach_min

    # Installing re-docks the column's auxiliary superposition streams onto
    # the new unit, which leaves `old`'s own ports empty (MissingStream).
    # That is IRREVERSIBLE in this version -- see THE SWAP IS ONE-WAY in the
    # module docstring. The stock unit is deliberately NOT retained: it is not
    # a working unit any more, and keeping a reference would only invite
    # someone to re-install it.

    column.condenser = new

    if verbose:
        print(f"  [steam condenser] {column.ID}.condenser replaced: "
              f"{type(old).__name__} -> SteamGeneratingCondenser "
              f"(ID={ID!r}); feedwater {flow:,.1f} kg/hr (from {checked}), "
              f"steam at {P_steam / 101325:.2f} atm, minimum approach "
              f"{dT_approach_min:.1f} K")
        print(f"  [steam condenser] the water-side train MUST be simulated "
              f"after {column.ID}; then assert_water_side_current().")
    return new
