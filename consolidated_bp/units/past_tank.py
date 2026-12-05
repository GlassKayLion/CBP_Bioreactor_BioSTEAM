"""Isothermal pasteurization holding tank and empirical tank capital cost."""

from math import isfinite

import biosteam as bst
from biosteam.units.decorators import cost

__all__ = ('PasteurizationTank',)


@cost('Total volume', 'Pasteurization tank', units='gal',
      S=75000, cost=181900, CE=576.10, n=0.94, BM=1.8)
class PasteurizationTank(bst.Unit):
    """Continuous, isothermal holding tank with one inlet and one outlet.

    Parameters
    ----------
    tau : float
        Nominal residence time [hr], default 0.5.
    V_wf : float
        Working fraction of total tank volume, default 0.8.
    T : float
        Maintained temperature [K], default 378.15 (105 degC).

    Working volume is inlet F_vol * tau, deliberately evaluated at the
    inlet state, including any vapor volume. Total volume is working
    volume / V_wf. Conversion to US gallons uses 264.172 gal/m3.

    Tank purchase cost is 181900 * (total_gal / 75000)**0.94 in 2014 USD.
    BioSTEAM escalates this by the current CEPCI / 576.10 and applies
    the 1.8 bare-module installation factor once.

    Prefer an upstream heater to bring feed to 105 degC. This tank also
    accounts for any remaining enthalpy change as a thermal utility,
    but the cost correlation covers only the tank, not a separate heater
    or jacket. Wall heat losses, agitation power and pressure drop are
    not modeled. Outlet equilibrium is calculated at inlet pressure.
    Residence time is nominal holdup/flow, not a guaranteed minimum
    exposure time for every parcel in a continuously mixed vessel.

    Example (after constructing the upstream slurry heater)::

        tank = PasteurizationTank(
            'pasteurization_tank', ins=slurry_heater.outs[0],
            outs='held_slurry', tau=0.5, V_wf=0.8,
        )
    """

    _N_ins = 1
    _N_outs = 1
    _units = {
        'Inlet volume flow': 'm3/hr',
        'Residence time': 'hr',
        'Working volume': 'gal',
        'Total volume': 'gal',
        'Duty': 'kJ/hr',
    }

    def _init(self, tau=0.5, V_wf=0.8, T=378.15):
        self.tau = tau
        self.V_wf = V_wf
        self.T = T
        self._validate_parameters()

    def _validate_parameters(self):
        if not isfinite(self.tau) or self.tau <= 0:
            raise ValueError('tau must be finite and positive [hr].')
        if not isfinite(self.V_wf) or not 0 < self.V_wf <= 1:
            raise ValueError('V_wf must be in (0, 1].')
        if not isfinite(self.T) or self.T <= 0:
            raise ValueError('T must be finite and positive [K].')

    def _run(self):
        self._validate_parameters()
        feed = self.ins[0]
        product = self.outs[0]
        product.copy_like(feed)
        if feed.isempty():
            product.T = self.T
        else:
            product.vle(T=self.T, P=feed.P)

    def _design(self):
        self._validate_parameters()
        feed = self.ins[0]
        product = self.outs[0]
        working_gal = feed.F_vol * self.tau * 264.172
        duty = product.H - feed.H
        self.design_results.update({
            'Inlet volume flow': feed.F_vol,
            'Residence time': self.tau,
            'Working volume': working_gal,
            'Total volume': working_gal / self.V_wf,
            'Duty': duty,
        })
        if duty:
            self.add_heat_utility(duty, feed.T, product.T)
