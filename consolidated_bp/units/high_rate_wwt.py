from biosteam.wastewater.high_rate import (
    InternalCirculationRx as BSTInternalCirculationRx,
    AnMBR as BSTAnMBR,
    default_insolubles,
    get_digestion_rxns,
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

    def _refresh_rxns(self, Y_biogas=None, Y_biomass=None):
        """Build separate reporting sets and one parallel digestion set."""
        if Y_biogas is None:
            Y_biogas = self.Y_biogas
        if Y_biomass is None:
            Y_biomass = self.Y_biomass

        stream = self.ins[0]
        biodegradability = self.biodegradability
        self._biogas_rxns = get_digestion_rxns(
            stream, biodegradability, Y_biogas, 0., 'WWTsludge'
        )
        self._growth_rxns = get_digestion_rxns(
            stream, biodegradability, 0., Y_biomass, 'WWTsludge'
        )
        self._digestion_rxns = get_digestion_rxns(
            stream, biodegradability, Y_biogas, Y_biomass, 'WWTsludge'
        )

        # Preserve the upstream removal array used by design calculations.
        self._i_rm = self._biogas_rxns.X + self._growth_rxns.X

    @property
    def digestion_rxns(self):
        """Parallel biogas-production and biomass-growth reactions."""
        return self._digestion_rxns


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
        digestion_rxns = self.digestion_rxns

        # React only the scratch stream to determine post-digestion COD. Do not
        # transfer its gas to the real biogas outlet.
        digestion_rxns(inf.mol)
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
        digestion_rxns(waste.mol)
        digestion_rxns(eff.mol)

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
    def _run(self):
        """Run biomass growth and biogas production in parallel."""
        raw, recycled, naocl, citric, bisulfite, air_in = self.ins
        biogas, perm, sludge, air_out = self.outs
        degassing = self._degassing

        biogas.phase = 'g'
        biogas.empty()

        mixed = self._mixed
        mixed.mix_from((raw, recycled))
        self._inf.copy_like(mixed)

        # Membrane-cleaning chemical requirements.
        naocl.empty()
        naocl.imass['NaOCl', 'Water'] = [0.125, 1 - 0.125]
        naocl.F_vol = (2.2 / 1e3 / 365 / 24) * (mixed.F_vol * 24)

        citric.empty()
        citric.ivol['CitricAcid'] = (
            (0.6 / 1e3 / 365 / 24) * (mixed.F_vol * 24)
        )

        bisulfite.empty()
        bisulfite.imass['Bisulfite', 'Water'] = [0.38, 1 - 0.38]
        bisulfite.F_vol = (0.35 / 1e3 / 365 / 24) * (mixed.F_vol * 24)

        # Internal flow calculations used for pump design.
        self._compute_mod_case_tank_N()
        Q_R_mgd, Q_IR_mgd = self._compute_liq_flows()
        retent, recir = self._retent, self._recir
        retent.copy_like(mixed)
        recir.copy_like(mixed)
        retent.F_mass *= Q_R_mgd / self.Q_mgd
        recir.F_mass *= Q_IR_mgd / self.Q_mgd

        # Both competing pathways use the same pre-reaction substrate basis.
        self.digestion_rxns(mixed.mol)
        mixed.split_to(perm, sludge, self._isplit.data)
        degassing(perm, biogas)
        degassing(sludge, biogas)

        # Meet the waste-sludge concentration by transferring water only.
        sludge_conc = self._sludge_conc
        insolubles = tuple(
            i.ID for i in self.chemicals if i.ID in default_insolubles
        )
        m_insolubles = sludge.imass[insolubles].sum()
        if m_insolubles / sludge.F_vol <= sludge_conc:
            old = sludge.ivol['Water']
            new = min(
                m_insolubles / sludge_conc,
                sludge.ivol['Water'] + perm.ivol['Water'],
            )
            sludge.ivol['Water'] = new
            perm.ivol['Water'] += old - new
        if perm.imass['Water'] < 0:
            raise ValueError(
                'Not enough moisture in the influent for waste sludge '
                f'with {sludge_conc} g/L sludge concentration.'
            )

        air_out.link_with(air_in)
        air_in.T = 17 + 273.15
        self._design_blower()

        if self.T is not None:
            perm.T = sludge.T = biogas.T = air_out.T = self.T
