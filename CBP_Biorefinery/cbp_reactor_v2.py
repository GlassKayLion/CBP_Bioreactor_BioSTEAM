# Modified from: https://github.com/BioSTEAMDevelopmentGroup/Bioindustrial-Park
# Original code Copyright (c) 2023 Cortes-Peña, Yoel; Sarang S. Bhagwat; Li, Yalin
# Modifications Copyright (c) 2026 Glass, Kay
#
# Licensed under the MIT License (see LICENSE-THIRD-PARTY for details)
"""
cbp_reactor_v2.py
=================
Configurable variant of cbp_reactor.py for use with the regular
`cbp_etj_biorefinery.py` flow. Identical reactions and disc-mill costing
as cbp_reactor.py, with the following additions:

1. Maximum individual vessel volume (`Vol`) and forced number of vessels
   (`N`) can be set per-instance via factory function
   `make_consolidated_bioprocessing_units(max_volume_m3=..., N_reactors=...)`
   or by passing `V=` / `N=` to the constructor directly.
2. Hard cap of 757 m³ per vessel (Humbird et al. [2], Appendix A, Area 300
   200,000 gal stainless fermenter). Passing a larger value raises
   ValueError.

References — see cbp_reactor.py.
"""

import Cellulosic_Ethanol_BioSTEAM
import biosteam as bst
import thermosteam as tmo
import pandas as pd

Rxn = tmo.reaction.Reaction
ParallelRxn = tmo.reaction.ParallelReaction
from biosteam.units.decorators import cost

chemicals = Cellulosic_Ethanol_BioSTEAM.chemicals_new.create_cellulosic_ethanol_chemicals()
bst.settings.set_thermo(chemicals)

HUMBIRD_MAX_VESSEL_M3 = 757

DAP1 = bst.Stream('DAP1', DAP=600000, units='kg/hr')
CSL1 = bst.Stream('CSL1', CSL=800000, units='kg/hr')

MJ_to_kW = 0.277777778
Scale    = 105820
Cost     = 4700000


@cost('Flow rate', units='kg/hr', cost=4700000, CE=575.4,
      n=0.63, S=105820, kW=0.5 * MJ_to_kW * Scale, BM=1.56, lifetime=30)
class Disc_Mill_Lynd(bst.Unit):
    _N_ins = 2
    _N_outs = 2
    _ins_size_is_fixed = False

    def _run(self):
        feed, recycle = (self.ins[0], self.ins[1:])
        ground = self.outs[0]
        stream1, _ = (feed.copy(), recycle.copy())
        ground.copy_like(stream1['l'])
        mass_in  = self.ins[0].F_mass
        mass_out = sum(s.F_mass for s in self.outs)
        assert abs(mass_in - mass_out) < 1e-3, (
            f"Disc_Mill_Lynd mass not conserved: in={mass_in:.2f} kg/hr, "
            f"out={mass_out:.2f} kg/hr."
        )


class Consolidated_Bioprocessing(bst.BatchBioreactor):
    """C. thermocellum CBP reactor — configurable max-vessel/N variant."""

    V_wf = 0.80
    _N_ins = 4
    _ins_size_is_fixed = False
    days  = 6
    tau_0 = 4
    Vol   = HUMBIRD_MAX_VESSEL_M3
    Temp  = 60 + 273.15
    _units = {
        'Flow rate':      'm3/hr',
        'Reactor volume': 'm3',
        'Batch duty':     'kJ/hr',
        'Reactor duty':   'kJ/hr',
    }

    def _init(self, tau=None, N=None, V=None, T=None, P=101325,
              Nmin=2, Nmax=36, loss=None):
        if tau is None: tau = self.days * 24
        if V   is None: V   = self.Vol
        if T   is None: T   = self.Temp

        if V > HUMBIRD_MAX_VESSEL_M3:
            raise ValueError(
                f"CBP reactor max vessel volume V={V} m³ exceeds Humbird "
                f"[2] cap of {HUMBIRD_MAX_VESSEL_M3} m³ (~200,000 gal). "
                "Use multiple vessels (N>1) instead."
            )

        super()._init(tau, N, V, T, P, Nmin, Nmax)
        self.P = P
        chemicals = self.chemicals

        self.auxiliary("disc_mill", Disc_Mill_Lynd, ins=self.ins)

        self.loss = ParallelRxn([
            Rxn('Glucose -> 2 LacticAcid',     'Glucose',   0.0300, chemicals),
            Rxn('3 Xylose -> 5 LacticAcid',    'Xylose',    0.0300, chemicals),
            Rxn('3 Arabinose -> 5 LacticAcid', 'Arabinose', 0.0300, chemicals),
            Rxn('Galactose -> 2 LacticAcid',   'Galactose', 0.0300, chemicals),
            Rxn('Mannose -> 2 LacticAcid',     'Mannose',   0.0300, chemicals),
        ])

        self.solubilization = ParallelRxn([
            Rxn('Glucan + H2O -> Glucose',             'Glucan',   0.88,   chemicals),
            Rxn('Glucan + H2O -> GlucoseOligomer',     'Glucan',   0.0030, chemicals),
            Rxn('Glucan -> HMF + 2 H2O',               'Glucan',   0.0030, chemicals),
            Rxn('Galactan + H2O -> GalactoseOligomer', 'Galactan', 0.0240, chemicals),
            Rxn('Galactan -> HMF + 2 H2O',             'Galactan', 0.0030, chemicals),
            Rxn('Mannan + H2O -> MannoseOligomer',     'Mannan',   0.0030, chemicals),
            Rxn('Mannan -> HMF + 2 H2O',               'Mannan',   0.0030, chemicals),
            Rxn('Sucrose -> HMF + Glucose + 2H2O',     'Sucrose',  1.0000, chemicals),
            Rxn('Xylan + H2O -> Xylose',               'Xylan',    0.8800, chemicals),
            Rxn('Xylan + H2O -> XyloseOligomer',       'Xylan',    0.0240, chemicals),
            Rxn('Xylan -> Furfural + 2 H2O',           'Xylan',    0.0500, chemicals),
            Rxn('Arabinan + H2O -> Arabinose',         'Arabinan', 0.8800, chemicals),
            Rxn('Arabinan + H2O -> ArabinoseOligomer', 'Arabinan', 0.0240, chemicals),
            Rxn('Arabinan -> Furfural + 2 H2O',        'Arabinan', 0.0050, chemicals),
            Rxn('Acetate -> AceticAcid',               'Acetate',  1.0000, chemicals),
            Rxn('Lignin -> SolubleLignin',             'Lignin',   0.0500, chemicals),
        ])

        self.fermentation = ParallelRxn([
            Rxn('Glucose -> 2 Ethanol + 2 CO2', reactant='Glucose', X=0.882, chemicals=chemicals),
            Rxn('Glucose + 0.047 CSL + 0.018 DAP -> 6 C_thermocellum + 2.4 H2O',
                reactant='Glucose', X=0.0200, chemicals=chemicals, correct_atomic_balance=False),
            Rxn('Glucose + 2 H2O -> 2 Glycerol + O2', 'Glucose', 0.0040, chemicals),
            Rxn('Glucose + 2 CO2 -> 2 SuccinicAcid + O2', 'Glucose', 0.0060, chemicals),
            Rxn('3 Xylose -> 5 Ethanol + 5 CO2', 'Xylose', 0.8500, chemicals),
            Rxn('Xylose + 0.039 CSL + 0.015 DAP -> 5 C_thermocellum + 2 H2O',
                reactant='Xylose', X=0.0190, chemicals=chemicals, correct_atomic_balance=False),
            Rxn('3 Xylose + 5 H2O -> 5 Glycerol + 2.5 O2', 'Xylose', 0.0030, chemicals),
            Rxn('Xylose + H2O -> Xylitol + 0.5 O2', 'Xylose', 0.0460, chemicals),
            Rxn('3 Xylose + 5 CO2 -> 5 SuccinicAcid + 2.5 O2', 'Xylose', 0.0090, chemicals),
        ])

        if 'CSL' in self.chemicals:
            self.CSL_to_constituents = Rxn(
                'CSL -> 0.5 H2O + 0.25 LacticAcid + 0.25 Protein',
                'CSL', 0.50, chemicals, basis='wt',
            )
            self.CSL_to_constituents.basis = 'mol'
        else:
            self.CSL_to_constituents = None

    def _run(self):
        self.disc_mill._run()
        feeds = self.ins
        vent, effluent = self.outs
        vent.P = effluent.P = self.P
        vent.T = effluent.T = self.T
        vent.phase = 'g'
        effluent.mix_from(feeds, energy_balance=False)
        self.solubilization(effluent)
        self.loss(effluent)
        self.fermentation(effluent)
        effluent.empty_negative_flows()
        if self.CSL_to_constituents:
            self.CSL_to_constituents(effluent)
        vent.empty()
        vent.receive_vent(effluent, energy_balance=False)

    def _design(self):
        Design = self.design_results
        vap, liq, *_ = self._outs
        Design['Flow rate'] = liq.F_mol
        super()._design()

    def _cost(self):
        super()._cost()


@cost('Flow rate', 'Disc Mill', units='m3/hr', cost=4700000, CE=575.4,
      n=0.63, S=105820/1222, kW=0.5 * MJ_to_kW * Scale / 1222, BM=1.56, lifetime=30)
class Consolidated_Bioprocessing_Units(Consolidated_Bioprocessing):
    """CBP reactor + disc mill (configurable Vol/N variant)."""
    _ins_size_is_fixed = False

    def _run(self):  super()._run()
    def _design(self): super()._design()
    def _cost(self):
        super()._cost()
        self._decorated_cost()


def make_consolidated_bioprocessing_units(max_volume_m3=HUMBIRD_MAX_VESSEL_M3,
                                          N_reactors=None,
                                          tau_days=None,
                                          T_K=None):
    """
    Factory returning a Consolidated_Bioprocessing_Units subclass with the
    given vessel sizing defaults.

    Parameters
    ----------
    max_volume_m3 : float
        Maximum individual vessel volume [m³]. Hard-capped at 757 m³.
    N_reactors : int or None
        Force N vessels; None lets BioSTEAM auto-size from total volume.
    tau_days : float or None
        Override batch residence time [days].
    T_K : float or None
        Override operating temperature [K].
    """
    if max_volume_m3 > HUMBIRD_MAX_VESSEL_M3:
        raise ValueError(
            f"max_volume_m3={max_volume_m3} exceeds Humbird cap "
            f"{HUMBIRD_MAX_VESSEL_M3} m³."
        )

    _Vol = float(max_volume_m3)
    _N   = N_reactors
    _tau_days = tau_days
    _T   = T_K

    class _CBP(Consolidated_Bioprocessing_Units):
        Vol = _Vol
        if _tau_days is not None:
            days = float(_tau_days)
        if _T is not None:
            Temp = float(_T)

        def _init(self, tau=None, N=None, V=None, T=None, P=101325,
                  Nmin=2, Nmax=36, loss=None):
            if N is None and _N is not None:
                N = _N
            super()._init(tau=tau, N=N, V=V, T=T, P=P,
                          Nmin=Nmin, Nmax=Nmax, loss=loss)

    _CBP.__name__ = f"Consolidated_Bioprocessing_Units_V{int(_Vol)}_N{_N}"
    return _CBP
