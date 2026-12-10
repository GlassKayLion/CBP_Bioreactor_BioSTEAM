from biosteam.wastewater.high_rate import (
    InternalCirculationRx as BSTInternalCirculationRx,
    AnMBR as BSTAnMBR,
)


class _BiodegradabilityFix:
    @property
    def biodegradability(self):
        return self._biodegradability

    @biodegradability.setter
    def biodegradability(self, value):
        if isinstance(value, dict):
            if any(not 0 <= v <= 1 for v in value.values()):
                raise ValueError(
                    "Biodegradability values must be between 0 and 1."
                )

            bd = dict.fromkeys(self.chemicals.IDs, 0.0)
            bd.update(value)
        else:
            if not 0 <= value <= 1:
                raise ValueError(
                    "Biodegradability must be between 0 and 1."
                )
            bd = dict.fromkeys(self.chemicals.IDs, value)

        self._biodegradability = bd
        self._refresh_rxns()


class InternalCirculationRx(
    _BiodegradabilityFix, BSTInternalCirculationRx
):
    pass


class AnMBR(_BiodegradabilityFix, BSTAnMBR):
    pass