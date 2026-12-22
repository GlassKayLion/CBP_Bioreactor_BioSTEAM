# -*- coding: utf-8 -*-
"""Fix for the high-rate WWT biodegradability setter. See BD_FIX_HANDOFF.md."""

from biosteam.wastewater.high_rate.internal_circulation_rx import InternalCirculationRx
from biosteam.wastewater.high_rate.membrane_bioreactor import AnMBR
from biosteam.wastewater.high_rate.utils import default_insolubles, get_BD_dct

__all__ = ('is_patched', 'unpatched_reasons')


# CProtein must be in `default_insolubles` or it is digested to biogas in R601/R602/R603
# while Protein sits inert there (9.274 kg/hr, 99.8% of what enters the high-rate train;
# measured effect of the fix: dryer-feed CProtein 510.573 -> 520.405 kg/hr, dry solids
# +9.274 kg/hr, MESP -0.000319 USD/gal on hr_ethanol, MSSP -0.000550 USD/gal on
# hr_saf_b, pellet-train step margin 179.3 -> 170.0 kg/hr). The add itself lives in
# chemicals_new._classify_CProtein_as_insoluble() so that all eight configurations get
# it, not only the ones importing this splice; is_patched() below verifies it stuck.
# ADDED 2026-12-18 (Kay Glass).


def _get_biodegradability(self):
    return self._biodegradability


def _set_biodegradability(self, i):
    if not isinstance(i, dict):
        if not 0 <= i <= 1:
            raise ValueError('`biodegradability` should be within [0, 1], '
                             f'the input value {i} is outside the range.')
        self._biodegradability = dict.fromkeys(self.chemicals.IDs, i)
    else:
        for k, v in i.items():
            if not 0 <= v <= 1:
                raise ValueError('`biodegradability` should be within [0, 1], '
                                 f'the input value for chemical "{k}" is '
                                 'outside the range.')
        bd = get_BD_dct(self.chemicals)
        bd.update(i)
        self._biodegradability = bd
    self._refresh_rxns()


_fixed_property = property(_get_biodegradability, _set_biodegradability)

for _cls in (InternalCirculationRx, AnMBR):
    _cls.biodegradability = _fixed_property


def unpatched_reasons():
    """[list[str]] Empty when both guarantees of this module are in place.
    Split out 2026-12-18 so the two independent conditions do not share one
    error message."""
    reasons = []
    if not all(c.__dict__.get('biodegradability') is _fixed_property
               for c in (InternalCirculationRx, AnMBR)):
        reasons.append('the biodegradability property setter is not patched')
    if 'CProtein' not in default_insolubles:
        reasons.append("'CProtein' is not in default_insolubles -- "
                       'chemicals_new._classify_CProtein_as_insoluble() did not run')
    return reasons


def is_patched():
    return not unpatched_reasons()
