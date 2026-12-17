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
    def _run(self):
        """Run the IC reactor without counting influent digestion twice.

        BioSTEAM's upstream implementation reacts the internal ``_inf``
        calculation stream and transfers its gas to the biogas outlet. It then
        reacts the effluent and waste-sludge splits of that same influent and
        transfers their gas to the outlet too. Because ``split_to`` does not
        consume ``_inf``, this duplicates both the generated biogas and any gas
        already present in the influent.

        Keep ``_inf`` only as a scratch stream for calculating post-digestion
        COD. Apply the reactions to the physical outlet splits and collect gas
        from those streams exactly once.
        """
        inf = self._inf
        inf.copy_like(self.ins[0])
        biogas, eff, waste = self.outs
        degassing = self._degassing

        biogas.phase = 'g'
        biogas.empty()

        # Split the unreacted influent into the two physical liquid outlets.
        inf.split_to(waste, eff, self.q_Qw)
        biogas_rxns = self.biogas_rxns
        growth_rxns = self.growth_rxns

        # React only the scratch stream to determine post-digestion COD. Do not
        # transfer its gas to the real biogas outlet.
        growth_rxns(inf.mol)
        biogas_rxns(inf.mol)
        Se = self.compute_COD(inf)

        Qi, Si, Xi, Qe, Y = self.Qi, self.Si, self.Xi, self.Qe, self.Y_biomass
        if self.method.lower() == 'separate':
            run_inputs = (
                Qi, Si, Xi, Qe, Se, self.Vliq, Y,
                self.mu_max, self.b, self.Fxb, self.Fxt,
            )
            Xw, Xe = self._run_separate(run_inputs)
        else:
            Xe = (Qi * Xi + Qi * (Si - Se) * Y) / (
                Qe + (Qi - Qe) * self.q_Xw
            )
            Xw = Xe * self.q_Xw

        # Apply digestion to the physical streams once, for both IC methods.
        for rxns in (growth_rxns, biogas_rxns):
            rxns(waste.mol)
            rxns(eff.mol)

        degassing(eff, biogas)
        degassing(waste, biogas)

        eff.imass['WWTsludge'] = Xe * self.Qe
        waste.imass['WWTsludge'] = Xw * self.Qw
        diff = (
            sum(i.imol['WWTsludge'] for i in self.outs)
            - inf.imol['WWTsludge']
        )
        if diff > 0:
            decay_rxn = self.decay_rxn
            decay_rxn._X = min(1., diff / inf.imol['WWTsludge'])

            for stream in (eff, waste):
                decay_rxn.force_reaction(stream.mol)
                stream.imol['O2'] = max(0, stream.imol['O2'])
                degassing(stream, biogas)

        if self.T:
            biogas.T = eff.T = waste.T = self.T


class AnMBR(_BiodegradabilityFix, BSTAnMBR):
    pass
