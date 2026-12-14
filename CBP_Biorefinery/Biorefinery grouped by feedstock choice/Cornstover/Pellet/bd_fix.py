# -*- coding: utf-8 -*-
"""Fix for the high-rate WWT biodegradability setter. See BD_FIX_HANDOFF.md."""

from biosteam.wastewater.high_rate.internal_circulation_rx import InternalCirculationRx
from biosteam.wastewater.high_rate.membrane_bioreactor import AnMBR
from biosteam.wastewater.high_rate.utils import get_BD_dct

__all__ = ('is_patched',)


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


def is_patched():
    return all(c.__dict__.get('biodegradability') is _fixed_property
               for c in (InternalCirculationRx, AnMBR))
