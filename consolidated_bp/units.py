"""Local heat-recovering BinaryDistillation for the CBP rectifier.

The separation model is inherited from the installed BioSTEAM version. The
standard ``condenser`` is retained as the required thermodynamic endpoint only;
its cost and utilities are excluded from the column totals. The actual overhead
flows through ``recovery_exchanger`` and ``trim_condenser`` into ``reflux_drum``.

Example::

    from consolidated_bp.units import HeatIntegratedBinaryDistillation

    D403 = HeatIntegratedBinaryDistillation(..., recovery_water=water,
                              recovery_dT=10, recovery_water_flow=None)
    # None maximizes saturated-steam production; a number fixes water kmol/hr.
    purification.simulate()
    steam = D403.recovered_steam

Ports are (column feed, recovery water) and (distillate, bottoms, steam).
The recovery_water keyword remains supported, as do the original one-feed,
two-product construction arguments. Water flow and steam state update during
run(), so connected steam consumers can participate in normal system recycles.
This module does not supply a steam utility credit: connect/use the steam
before claiming savings. Automatic water sizing requires an adjustable supply.

Integration in a process script:
* Import HeatIntegratedBinaryDistillation from consolidated_bp.units.
* Define recovery_water before constructing D403; keep it at 33 degC, 1 atm.
* Construct only D403 with this class, retaining its existing column arguments,
  and add recovery_water=recovery_water, recovery_dT=10.
* Keep D403 in ethanol_purification and call ethanol_purification.simulate().
* Remove the separate overhead_copy/H403_recovery calculation and its spec;
  use D403.recovery_exchanger and D403.recovered_steam instead.
* Report D403.available_condenser_duty, D403.recovered_duty and
  D403.remaining_cooling_duty (divide by 3600 for kW).

Do not add the auxiliary exchangers to the system's units list: their design,
costs and utilities are already included by the column. The inherited condenser
is a reference endpoint, not additional installed heat-transfer equipment.
"""

import math
from contextlib import contextmanager
from copy import copy
import biosteam as bst

__all__ = ('BinaryDistillation', 'HeatIntegratedBinaryDistillation')


class HeatIntegratedBinaryDistillation(bst.BinaryDistillation):
    """Binary column with water-boiling heat recovery and residual cooling.

    Additional keyword arguments
    ----------------------------
    recovery_water : Stream, optional
        Pure liquid water; defaults to 33 degC and 101325 Pa.
    recovery_dT : float
        Minimum terminal approach [K], default 10. BioSTEAM's HXprocess
        endpoint model is used; this is not a segmented pinch analysis.
    recovery_water_flow : float or None
        Fixed water flow [kmol/hr], or None to maximize dry saturated steam.
        Fixed flows that cannot reach saturation raise ValueError.
    recovery_U : float or None
        Recovery exchanger U [kW/m2/K]; None uses BioSTEAM's heuristic.

    Available/recovered/remaining duties are positive values in kJ/hr.
    Pressure drops are neglected. Saturation temperature follows water pressure.
    """

    _N_ins = 2
    _N_outs = 3
    _ins_size_is_fixed = True
    _outs_size_is_fixed = True

    auxiliary_unit_names = tuple(
        name for name in bst.BinaryDistillation.auxiliary_unit_names
        if name != 'condenser'
    ) + ('recovery_exchanger', 'trim_condenser')

    def _init(self, *args, recovery_water=None, recovery_dT=10.,
              recovery_water_flow=None, recovery_U=None, **kwargs):
        with self._column_ports():
            super()._init(*args, **kwargs)
        if not self._partial_condenser:
            raise ValueError('Heat recovery requires partial_condenser=True.')
        self.recovery_dT = recovery_dT
        self.recovery_water_flow = recovery_water_flow
        if recovery_water is not None:
            if self.ins[1] and self.ins[1] is not recovery_water:
                raise ValueError('Specify recovery water through ins[1] or the keyword, not both.')
            self.ins[1] = recovery_water
        elif not self.ins[1]:
            self.ins[1] = bst.Stream(
                Water=1., T=306.15, P=101325., phase='l', thermo=self.thermo,
            )
        if not self.outs[2]:
            self.outs[2] = bst.Stream(phase='g', thermo=self.thermo)
        self.outs[2].phase = 'g'
        self.recovery_exchanger = self.auxiliary(
            'recovery_exchanger', bst.HXprocess,
            ins=[bst.Stream(thermo=self.thermo), bst.Stream(thermo=self.thermo)],
            outs=[bst.Stream(thermo=self.thermo), bst.Stream(thermo=self.thermo)],
            thermo=self.thermo, dT=recovery_dT, U=recovery_U,
        )
        # Auxiliary copies keep the public ports docked to the column itself.
        # Copy their states during each run instead of redocking public streams.
        self.trim_condenser = self.auxiliary(
            'trim_condenser', bst.HXutility,
            ins=self.recovery_exchanger.outs[0],
            outs=bst.Stream(thermo=self.thermo), thermo=self.thermo,
        )
        self.trim_condenser.outs[0].phases = ('g', 'l')
        self.reflux_drum.ins[0] = self.trim_condenser.outs[0]
        self.available_condenser_duty = 0.
        self.recovered_duty = 0.
        self.remaining_cooling_duty = 0.

    @property
    def recovery_water(self):
        return self.ins[1]

    @property
    def recovered_steam(self):
        return self.outs[2]

    @contextmanager
    def _column_ports(self):
        """Give inherited binary-column methods only the separation ports.

        Use temporary views without redocking streams; network ownership stays
        on this unit. Restore the full public ports even when a solver fails.
        """
        ins, outs = self._ins, self._outs
        self._ins, self._outs = copy(ins), copy(outs)
        self._ins._streams = [ins[0]]
        self._outs._streams = list(outs[:2])
        try:
            yield
        finally:
            self._ins, self._outs = ins, outs

    def _run(self):
        with self._column_ports():
            self.outs[0].phase = 'g'
            self.outs[1].phase = 'l'
            for stream in (self.outs[0], self.outs[1], self.mixed_feed,
                           self.condenser.ins[0], self.condenser.outs[0],
                           self.reboiler.ins[0]):
                stream.P = self.P
            super()._run()
            if self.ins[0].isempty():
                raise ValueError('Heat recovery requires a nonempty column feed.')
            # Reflux and condenser endpoints are needed for steam production,
            # even though the parent normally calculates them during design.
            self._run_McCabeThiele()
            self._run_condenser_and_reboiler()
        self._run_heat_recovery()

    def _setup(self):
        with self._column_ports():
            super()._setup()

    def _design(self):
        # Size the already converged column; do not solve recovery again.
        with self._column_ports():
            self._complete_distillation_column_design()

    def _run_condenser_and_reboiler(self):
        # The inherited shortcut model needs its reference condenser endpoint
        # to establish reflux and boilup. Temporarily use that endpoint for the
        # calculation, then restore the installed equipment path. It is not a
        # second physical condenser and is excluded from auxiliary accounting.
        drum = self.reflux_drum
        drum.ins[0] = self.condenser.outs[0]
        try:
            self._set_condenser_and_reboiler_states()
        finally:
            drum.ins[0] = self.trim_condenser.outs[0]
        overhead = self.recovery_exchanger.ins[0]
        overhead.phase = 'g'
        overhead.mol = self.distillate.mol + self.condensate.mol
        overhead.T = self.condenser.ins[0].T
        overhead.P = self.P

    def _set_condenser_and_reboiler_states(self):
        """Parent thermodynamic endpoints without auxiliary design/cost calls."""
        feed = self.mixed_feed
        distillate, bottoms = self.outs
        condenser, reboiler = self.condenser, self.reboiler
        R = self.design_results['Reflux']
        self.distillate.mol[:] = distillate.mol
        self.F_Mol_distillate = distillate.F_mol
        self.F_Mol_condensate = R * distillate.F_mol
        p = self._condenser_operation
        condensate = self.condensate
        condensate.empty()
        condensate.imol[p.IDs] = p.x * self.F_Mol_condensate
        condensate.T, condensate.P = p.T, p.P
        condenser.outs[0].mix_from([condensate, distillate], conserve_phases=True)
        vapor = condenser.ins[0]
        vapor.mol = distillate.mol + condensate.mol
        T = vapor.dew_point_at_P().T
        vapor.T = T if T >= p.T else p.T + 0.1
        vapor.P = distillate.P
        reboiler.outs[0]['l'].copy_flow(bottoms)
        self.F_Mol_boilup = (R + 1) * distillate.F_mol - feed.imol['g'].sum()
        bp = self._boilup_bubble_point
        boilup = reboiler.outs[0]['g']
        boilup.T, boilup.P = bp.T, bp.P
        boilup.imol[bp.IDs] = bp.y * self.F_Mol_boilup
        liquid = reboiler.ins[0]
        liquid.mix_from([bottoms, boilup], energy_balance=False)
        liquid.phase, liquid.T = 'l', bp.T
        self.bottoms_split._run()
        self.reflux_drum._run()

    def _run_heat_recovery(self):
        water = self.recovery_water
        hx = self.recovery_exchanger
        hx.ins[1].copy_like(water)
        condenser = self.condenser
        if not math.isfinite(self.recovery_dT) or self.recovery_dT <= 0:
            raise ValueError('recovery_dT must be finite and positive.')
        if water.F_mol <= 0 or abs(water.imol['Water'] - water.F_mol) > 1e-9:
            raise ValueError('recovery_water must contain only water, with positive flow.')
        if water.phase != 'l':
            raise ValueError('recovery_water must enter as liquid.')
        reference = water.copy()
        reference.imol['Water'] = 1.
        h_in = reference.H
        reference.vle(P=water.P, V=1.)
        delta_h = reference.H - h_in
        if delta_h <= 0:
            raise ValueError('Water inlet enthalpy must be below saturated steam.')
        available = condenser.ins[0].H - condenser.outs[0].H
        if available <= 0:
            raise ValueError('No positive condenser duty is available for recovery.')
        hx.dT = self.recovery_dT
        hx.H_lim0 = condenser.outs[0].H
        hx.T_lim1 = None
        upper = available / delta_h
        if hx.ins[0].T < reference.T + self.recovery_dT:
            raise ValueError(
                'Rectifier overhead is too cold to produce saturated steam: '
                f'{hx.ins[0].T - 273.15:.2f} degC available; '
                f'{reference.T + self.recovery_dT - 273.15:.2f} degC required.'
            )

        def evaluate(flow):
            water.imol['Water'] = flow
            hx.ins[1].copy_like(water)
            hx.H_lim1 = flow * reference.H
            hx._run()
            required = flow * delta_h
            recovered = hx.outs[1].H - water.H
            return recovered >= required * (1. - 1e-8)

        requested = self.recovery_water_flow
        if requested is not None:
            if not math.isfinite(requested) or requested <= 0:
                raise ValueError('recovery_water_flow must be finite and positive, or None.')
            if not evaluate(requested):
                raise ValueError('Requested water flow cannot reach dry saturated steam '
                                 'with the available duty and temperature approach.')
            selected = requested
        elif evaluate(upper):
            selected = upper
        else:
            lower = 0.
            for _ in range(60):
                trial = (lower + upper) / 2.
                if evaluate(trial):
                    lower = trial
                else:
                    upper = trial
            selected = lower
            if selected <= (available / delta_h) * 1e-10:
                raise ValueError('No meaningful saturated-steam flow is feasible; '
                                 'check condenser temperature, water pressure and recovery_dT.')
        evaluate(selected)
        check = hx.outs[1].copy()
        check.vle(H=check.H, P=check.P)
        if check.vapor_fraction < 1. - 1e-6 or abs(check.T - reference.T) > 0.05:
            raise RuntimeError('Recovery outlet did not reach dry saturated steam.')
        if min(hx.ins[0].T - hx.outs[1].T,
               hx.outs[0].T - hx.ins[1].T) < self.recovery_dT - 0.05:
            raise RuntimeError('Recovery exchanger violates the terminal approach.')
        trim = self.trim_condenser
        trim.outs[0].copy_like(condenser.outs[0])
        recovered = hx.outs[1].H - water.H
        remaining = trim.ins[0].H - trim.outs[0].H
        if abs(available - recovered - remaining) > max(1e-3, available * 1e-7):
            raise RuntimeError('Condenser heat-recovery energy balance failed.')
        if abs(remaining) <= max(1e-6, available * 1e-10):
            # Numerical roundoff must not create an installed trim condenser.
            remaining = 0.
            trim.outs[0].copy_like(trim.ins[0])
        # Separate the actual exchanger effluent, rather than a reference copy.
        # Include the drum design/cost at the resulting operating state.
        self.reflux_drum._run()
        self.recovered_steam.copy_like(hx.outs[1])
        self.available_condenser_duty = available
        self.recovered_duty = recovered
        self.remaining_cooling_duty = max(remaining, 0.)

    def _simulate_components(self):
        # The parent sizes the reboiler/pump and its reference condenser using
        # only separation streams, excluding the independently heated water.
        super()._simulate_components()
        self.recovery_exchanger.simulate(run=False)
        self.trim_condenser.simulate(
            run=False, design_kwargs={'duty': -self.remaining_cooling_duty},
        )
        self.bottoms_split.simulate(run=False)
        self.reflux_drum.simulate(run=False)


# Drop-in local import name; the installed BioSTEAM class is never modified.
BinaryDistillation = HeatIntegratedBinaryDistillation

