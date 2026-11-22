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

Water/steam are auxiliary side streams, NOT additional column feed/product
ports. They are updated during design (simulate), not run. Do not mix the water
into the ethanol feed. Downstream steam consumers must be simulated after this
column's design, e.g. in a separate downstream system. This module does not
supply a steam utility credit: connect/use the steam before claiming savings.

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

    auxiliary_unit_names = tuple(
        name for name in bst.BinaryDistillation.auxiliary_unit_names
        if name != 'condenser'
    ) + ('recovery_exchanger', 'trim_condenser')

    def _init(self, *args, recovery_water=None, recovery_dT=10.,
              recovery_water_flow=None, recovery_U=None, **kwargs):
        super()._init(*args, **kwargs)
        if not self._partial_condenser:
            raise ValueError('Heat recovery requires partial_condenser=True.')
        self.recovery_dT = recovery_dT
        self.recovery_water_flow = recovery_water_flow
        if recovery_water is None:
            recovery_water = bst.Stream(
                Water=1., T=306.15, P=101325., phase='l', thermo=self.thermo,
            )
        self.recovery_water = recovery_water
        self.recovery_exchanger = self.auxiliary(
            'recovery_exchanger', bst.HXprocess,
            ins=[bst.Stream(thermo=self.thermo), bst.Stream(thermo=self.thermo)],
            outs=[bst.Stream(thermo=self.thermo), bst.Stream(thermo=self.thermo)],
            thermo=self.thermo, dT=recovery_dT, U=recovery_U,
        )
        # Dock the external supply AFTER auxiliary registration. Passing it to
        # auxiliary() would assign an unconnected supply's source to this
        # column. Normal inlet docking preserves None or its upstream unit.
        self.recovery_exchanger.ins[1] = recovery_water
        self.trim_condenser = self.auxiliary(
            'trim_condenser', bst.HXutility,
            ins=self.recovery_exchanger.outs[0],
            outs=bst.Stream(thermo=self.thermo), thermo=self.thermo,
        )
        self.trim_condenser.outs[0].phases = ('g', 'l')
        self.reflux_drum.ins[0] = self.trim_condenser.outs[0]
        self.recovered_steam = self.recovery_exchanger.outs[1]
        self.available_condenser_duty = 0.
        self.recovered_duty = 0.
        self.remaining_cooling_duty = 0.

    def _run_condenser_and_reboiler(self):
        # The inherited shortcut model needs its reference condenser endpoint
        # to establish reflux and boilup. Temporarily use that endpoint for the
        # calculation, then restore the installed equipment path. It is not a
        # second physical condenser and is excluded from auxiliary accounting.
        drum = self.reflux_drum
        drum.ins[0] = self.condenser.outs[0]
        try:
            super()._run_condenser_and_reboiler()
        finally:
            drum.ins[0] = self.trim_condenser.outs[0]
        overhead = self.recovery_exchanger.ins[0]
        overhead.phase = 'g'
        overhead.mol = self.distillate.mol + self.condensate.mol
        overhead.T = self.condenser.ins[0].T
        overhead.P = self.P

    def _simulate_components(self):
        # BioSTEAM establishes reflux, condenser endpoint and reboiler duty here.
        super()._simulate_components()
        water = self.recovery_water
        hx = self.recovery_exchanger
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
        # Re-run with selected flow, then design and cost exactly this exchanger.
        hx.simulate()
        check = self.recovered_steam.copy()
        check.vle(H=check.H, P=check.P)
        if check.vapor_fraction < 1. - 1e-6 or abs(check.T - reference.T) > 0.05:
            raise RuntimeError('Recovery outlet did not reach dry saturated steam.')
        if min(hx.ins[0].T - hx.outs[1].T,
               hx.outs[0].T - hx.ins[1].T) < self.recovery_dT - 0.05:
            raise RuntimeError('Recovery exchanger violates the terminal approach.')
        trim = self.trim_condenser
        trim.outs[0].copy_like(condenser.outs[0])
        recovered = self.recovered_steam.H - water.H
        remaining = trim.ins[0].H - trim.outs[0].H
        if abs(available - recovered - remaining) > max(1e-3, available * 1e-7):
            raise RuntimeError('Condenser heat-recovery energy balance failed.')
        if abs(remaining) <= max(1e-6, available * 1e-10):
            # Numerical roundoff must not create an installed trim condenser.
            remaining = 0.
            trim.outs[0].copy_like(trim.ins[0])
        trim.simulate(run=False, design_kwargs={'duty': -max(remaining, 0.)})
        # Separate the actual exchanger effluent, rather than a reference copy.
        # Include the drum design/cost at the resulting operating state.
        self.reflux_drum.simulate()
        self.available_condenser_duty = available
        self.recovered_duty = recovered
        self.remaining_cooling_duty = max(remaining, 0.)


# Drop-in local import name; the installed BioSTEAM class is never modified.
BinaryDistillation = HeatIntegratedBinaryDistillation

