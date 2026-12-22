# -*- coding: utf-8 -*-
"""
high_rate_wwt_splice.py  (Kay Glass, 2026-12-14; NEW FILE, no existing file changed)

Replaces BioSTEAM's conventional NREL wastewater treatment (WWT) train in an already
built CBP biorefinery with BioSTEAM's high-rate WWT (Li et al., as cited in
biosteam/wastewater/high_rate/system.py): internal-circulation reactor (IC, R601),
anaerobic membrane bioreactor (AnMBR, R602), aerobic polishing filter (R603, optional),
biogas mixer (M602) + upgrading ('Upgrading', ratio 0 = all biogas, no RNG),
sludge splitter (S601), belt thickener (S602), sludge centrifuge (S603),
recycle mixer (M603), reverse osmosis (S604).

Done as an add-on ("rewiring") on the built flowsheet, the same way as
kubis_anaerobic_only_wwt_splice.py, so nothing in Cellulosic_Ethanol_BioSTEAM or the
build files changes.

``apply_high_rate_wwt_splice(biorefinery_result)`` runs after the build and before the
pellet scenario (same slot as the Kubis splice). It detaches the conventional WWT,
removes its 11 units, builds the high-rate WWT on the same wastewater, reconnects
biogas -> gas_mixer, sludge -> its old sink, RO water -> process-water recycle, and
rebuilds the system and the TEA (same factory and carried-over settings as the Kubis
splice).

Chemicals: the high-rate units need six chemicals the CBP set lacks (HCl, Na2SO4, NaOCl,
CitricAcid, Bisulfite, Polymer). BioSTEAM's factory adds them itself
(``fthermo=append_wwt_chemicals``, high_rate/system.py line 251), so ONLY the new WWT
units use the extended property package; the global thermo is put back right after, so
every other unit (pellet, Tier A/B) keeps the CBP chemicals. Some high-rate units
create helper streams/pumps while they simulate, using the global thermo, so each new
unit's _setup/_run/_design/_cost is wrapped to switch the global thermo to the unit's
own package for that call and back afterwards (_use_own_thermo). Streams cross between the
two packages by chemical ID; a flow of a WWT-only chemical into a plant unit raises an
error rather than being dropped. (Extending the chemicals of the whole plant was tried
first and broke Tier B's rectification column, so it is not used.)

bd_fix (lab patch for the biodegradability setter bug in biosteam 2.44.3) is imported
at the top of this module, so it is in place before any IC/AnMBR unit exists.

BIOSTEAM BUG FOUND 2026-12-14 (IC biogas counted twice; fixed here, flag fix_ic_biogas):
InternalCirculationRx._run (biosteam 2.44.3 internal_circulation_rx.py lines 168-217,
same structure in the current docs) with the default method='lumped' reacts a copy of
the influent and moves its gases to biogas ("degassing(inf, biogas)"), then ALSO reacts
the effluent and waste streams (which together are the whole influent) and moves their
gases to biogas again. Biogas is therefore about doubled and the IC creates mass (first
trial, at the splice: +14,816 kg/h out of nothing in the IC; total WWT biogas
31,793 kg/h, with CH4 COD 1.7x the influent COD). The fix subtracts the first, duplicate gas transfer after each IC run. It is a
correction to BioSTEAM, so Kay decides whether to keep it; fix_ic_biogas=False gives the
uncorrected BioSTEAM result.

DIGESTION REACTIONS IN PARALLEL AND STOICHIOMETRIC IC SLUDGE (decided by Kay Glass
2026-12-17, after Hafi Wadgama found the same issues in his implementation; flag
parallel_digestion, default True):
  * Series reactions: BioSTEAM builds growth and biogas reactions as two separate sets
    (internal_circulation_rx.py lines 138-146, get_digestion_rxns called once with
    X_growth=0 and once with X_biogas=0) and applies them one after the other: IC _run
    lines 182-183 and 198-200, AnMBR _run lines 344-345. 100 kg glucose (BD 1) then gives
    5 kg sludge and 0.86 x 95 = 81.7 kg to biogas instead of 86. Fix: one parallel set,
    get_digestion_rxns(stream, BD, Y_biogas, Y_biomass, 'WWTsludge') (high_rate/utils.py
    ~452-500), so each degradable chemical goes Y_biomass x BD to sludge and
    Y_biogas x BD to biogas at the same time.
  * IC sludge: BioSTEAM's lumped IC _run (lines 186-215) overwrites the effluent and waste
    WWTsludge with a COD-yield estimate (Xe*Qe, Xw*Qw, lines 205-206) and, if that is MORE
    than the influent sludge, burns the excess with WWTsludge's combustion reaction and
    clips the O2 it consumes to zero (lines 207-215; that clipping would ADD mass). In the
    2024 builds the overwrite is LESS than the sludge the reactions made, so the decay
    branch never runs and the whole mass gap is the overwrite: 894.9 -> 823.6 kg/h
    WWTsludge = -71.3 kg/h (ethanol), -68.1 (SAF B). Fix: the IC _run is replaced by a
    stoichiometric one: react a copy of the influent with the parallel set, move its gases
    to biogas ONCE (so the duplicate-biogas bug above cannot occur and fix_ic_biogas is
    not needed), then send IC_WASTE_FRACTION (1%) of everything, WWTsludge included, to
    the waste sludge and 99% to the effluent (SOURCE: engineering judgement of Hafi Wadgama,
    personal communication via Kay Glass, 2026-12-17. NOT a textbook or journal value;
    equal to BioSTEAM's default q_Qw. Candidate for a literature value or a UA range). The IC tank is sized on Vliq = Qi*Si/OLR, so
    its cost is unchanged; the IC pump costs (~16 USD) and the reported SRT (50.87 -> 50.90
    h; the SRT formula still uses q_Xw = 1.5 although the 1%/99% split implies Xw = Xe)
    shift negligibly.
  * NOT changed: the aerobic polishing filter (polishing_filter.py _run lines 182-183)
    applies growth and then oxidation in series in the same way; Kay to decide.

PROVENANCE FLAGS (Kay's reference rule) -- every high-rate design/cost value below is a
BioSTEAM default that has NOT been checked against a textbook or high-impact journal:
  * biodegradability table (Kontos 2021 M.S. thesis, via bd_fix/get_BD_dct)
  * IC / AnMBR / polishing-filter design and cost defaults (biosteam high_rate/*.py)
  * Y_biogas, Y_biomass, sludge moistures (0.96 belt thickener, 0.8 centrifuge),
    96% sludge recycle (S601), RO water split (streams 626/627 of ref [1])
  * chemical prices: bisulfite 0.08, citric acid 0.22, NaOCl 0.14 USD/L (utils.py
    lines 591-593; the code gives no source, but Shoener et al. 2016 ESI Table ESI2
    lists these prices, citing Hazen and Sawyer (2014), so 2014 USD; NOT escalated here,
    since a material price needs a chemical price index rather than CEPCI -- Kay decides)
  * NaOCl and citric acid heats of formation (Wikipedia, utils.py lines 284-285)

ESCALATION OF THE SHOENER COST ITEMS (decided by Kay Glass 2026-12-16; flag
escalate_shoener_2014, default True):
  The IC tank (design_tools/tank_design.py, bst.CE/CE) and RO (high_rate/system.py lines
  40-43, CE=CEPCI[2012]) already scale to the TEA's CEPCI. The AnMBR
  (membrane_bioreactor.py ~700-759) and polishing filter (polishing_filter.py ~380-402)
  are hard-coded USD with no CEPCI factor (about 8.5 MM USD purchase cost in the 2024
  ethanol build). The AnMBR design follows Shoener et al. [membrane_bioreactor.py line
  34]: B.D. Shoener, C. Zhong, A.D. Greiner, W.O. Khunjar, P.-Y. Hong, J.S. Guest,
  Energy Environ. Sci. 2016, 9, 1102-1112 (doi 10.1039/c5ee03715h). Its ESI Table ESI2
  (p. ESI5) gives wall concrete 850 USD/m3 (~650 USD/yd3), slab concrete 460 USD/m3
  (~350 USD/yd3), packing media 195 USD/m3, degassing membrane 10,000 USD each,
  earthwork 10.50 USD/m3 (~8 USD/yd3), and Eq. ESI4 (p. ESI6) the pump cost
  2.065e5 + 7.721e4*Q[MGD] (= utils.py cost_pump; the ESI gives no citation for this
  equation and does not say whether it is a purchase or an installed cost, while
  utils.py calls it "Installed pump cost" and BioSTEAM still applies F_BM ~1.18 on top).
  The yd3 figures are BioSTEAM's conversions. Neither the paper nor the ESI states
  a dollar year; Section 4.2 says unit costs came from "CapdetWorks 2014 vendor data",
  so 2014 is taken as the cost year. These items are multiplied by
  bst.CE / CEPCI_by_year[2014] (BioSTEAM's index table, 576; Chemical Engineering,
  June 2015, gives 576.1 for 2014, a 0.02% difference). Whether CapdetWorks 2014 data
  are tied to CEPCI or another index (e.g. ENR) is not stated. Items escalated: see
  SHOENER_ITEMS; a listed line missing from the unit raises an error. NOT escalated:
    - belt thickener: sludge_handling.py ~166 is 4,000 USD x N units (8,000 here); its
      source (sludge_handling.py ~117-128, ref [9]) is an Alibaba data sheet, data
      obtained 7/21/2021 -- not an acceptable reference under Kay's rule;
    - AnMBR 'Membrane' line (formula does not match Shoener's 64.5-107.6 USD/m2, see
      below);
    - chemical prices (see PROVENANCE FLAGS);
    - 'Pump building', 'Pump excavation' (0.3 USD/yd3), and the AnMBR 'GAC', 'Air pipes',
      'Blowers', 'Blower building' lines: all 0 in this configuration (excavation and
      pump building switched off, add_GAC=False, no air), but they would stay
      unescalated if turned on through AnMBR_kwargs.

COST-BASIS FLAGS (independent check 2026-12-14; nothing below is corrected here, Kay decides):
  * Chemical prices: system.py lines 680-686 convert USD/L to USD/kg by multiplying by the
    density instead of dividing (citric acid 0.337 instead of 0.144 USD/kg; NaOCl and
    bisulfite barely affected); about 4.5k USD/yr as modelled (about 3.3k with the
    correct conversion), no year.
  * The AnMBR and polishing filter are built with include_pump_building_cost=False and
    include_excavation_cost=False ("Below include in the TEA"); here they are OSBL and the
    TEA's ISBL-only factors do not cover them, so these costs are not counted anywhere.
  * AnMBR membrane cost (membrane_bioreactor.py line 705) prices a membrane VOLUME [m3] as
    an area in ft2 (modelled membrane cost about 1.8k USD); possible BioSTEAM bug; the
    corrected, area-based cost has not been worked out.
"""
from __future__ import annotations

import biosteam as bst

import bd_fix  # noqa: F401  -- must be imported before any IC/AnMBR unit is created
from biosteam.wastewater.high_rate import create_high_rate_wastewater_treatment_system

# Conventional WWT unit IDs (biosteam/wastewater/conventional.py; same list as
# kubis_anaerobic_only_wwt_splice._REQUIRED_WWT_UNIT_IDS).
CONVENTIONAL_WWT_IDS = ('M601', 'WWTC', 'R601', 'M602', 'R602',
                        'S601', 'S602', 'M603', 'S603', 'M604', 'S604')
# SAF builds put a mixer between M601 and WWTC that adds the ETJ wastewater (H602 outlet):
# M601 -> M_ETJ_WWT -> WWTC (cbp_etj_biorefinery_cornstover_kubis.py lines 1281-1287).
# It only feeds the conventional WWT, so it is removed with it and the ETJ wastewater
# goes straight into the high-rate M601.
_ETJ_MIXER_ID = 'M_ETJ_WWT'
# Entry units: wastewater from the plant enters here.
_ENTRY_IDS = ('M601', 'WWTC', _ETJ_MIXER_ID)
# Utility feeds that belong to the conventional train itself (R602 air + caustic).
_OWN_FEED_IDS = ('air_lagoon', 'caustic')
# Shoener et al. 2016 cost items (see module docstring) escalated from 2014 USD.
SHOENER_COST_YEAR = 2014
SHOENER_ITEMS = {'R602': ('Wall concrete', 'Slab concrete', 'Pumps', 'Degassing membrane',
                          'Reactor excavation'),
                 'R603': ('Wall concrete', 'Slab concrete', 'Packing LDPE', 'Packing HDPE',
                          'Pumps', 'Filter tank excavation')}


def _use_own_thermo(unit):
    """Make the unit's simulation steps run with the global thermo set to the unit's own
    property package (needed because e.g. AnMBR builds pumps/streams at design time)."""
    for name in ('_setup', '_run', '_design', '_cost'):
        method = getattr(unit, name, None)
        if method is None:
            continue

        def wrapped(*args, _method=method, _thermo=unit.thermo, **kwargs):
            previous = bst.settings.thermo
            bst.settings.set_thermo(_thermo)
            try:
                return _method(*args, **kwargs)
            finally:
                bst.settings.set_thermo(previous)
        setattr(unit, name, wrapped)


IC_WASTE_FRACTION = 0.01   # 1% to waste sludge, 99% to effluent. Source: Hafi Wadgama, engineering
                           # judgement (pers. comm. via Kay Glass, 2026-12-17); no literature source yet


class _NoReaction:
    """Stands in for the emptied growth-reaction set (growth is in the parallel set)."""
    X = 0.

    def __call__(self, mol):
        return None

    force_reaction = __call__


def _parallel_digestion_rxns(unit):
    """One parallel reaction set: growth (Y_biomass x BD) and biogas (Y_biogas x BD) at once."""
    from biosteam.wastewater.high_rate.utils import get_digestion_rxns
    previous = bst.settings.thermo   # reactions are built on the global chemical set
    bst.settings.set_thermo(unit.thermo)
    try:
        return get_digestion_rxns(unit.ins[0], unit.biodegradability, unit.Y_biogas,
                                  unit.Y_biomass, 'WWTsludge')
    finally:
        bst.settings.set_thermo(previous)


def _make_digestion_parallel(unit):
    """AnMBR: after every _refresh_rxns (init, biodegradability setter), put the whole
    parallel set in _biogas_rxns and empty _growth_rxns, so _run's two calls
    (growth, then biogas; membrane_bioreactor.py 344-345) apply it once, in parallel."""
    refresh = unit._refresh_rxns

    def _refresh_rxns(*args, **kwargs):
        previous = bst.settings.thermo   # BioSTEAM builds the reactions on the global set
        bst.settings.set_thermo(unit.thermo)
        try:
            refresh(*args, **kwargs)
        finally:
            bst.settings.set_thermo(previous)
        unit._biogas_rxns = _parallel_digestion_rxns(unit)
        unit._growth_rxns = _NoReaction()
    unit._refresh_rxns = _refresh_rxns
    _refresh_rxns()


def _make_ic_stoichiometric(ic):
    """Replace the IC's _run (see module docstring): parallel reactions on a copy of the
    influent, gases to biogas once, then IC_WASTE_FRACTION of everything to the waste."""
    if str(ic.method).lower() != 'lumped':
        raise ValueError(f"{ic.ID}: stoichiometric IC run written for method 'lumped', not {ic.method!r}")
    ic.q_Qw = IC_WASTE_FRACTION   # already BioSTEAM's default (0.01); overrides an IC_kwargs q_Qw

    def _run():
        inf = ic._inf
        inf.copy_like(ic.ins[0])
        biogas, eff, waste = ic.outs
        biogas.phase = 'g'
        biogas.empty()
        _parallel_digestion_rxns(ic)(inf.mol)
        ic._degassing(inf, biogas)
        inf.split_to(waste, eff, IC_WASTE_FRACTION)
        if ic.T:
            biogas.T = eff.T = waste.T = ic.T
    ic._run = _run


def _fix_ic_double_biogas(ic):
    """Remove the duplicate gas transfer in InternalCirculationRx._run (method 'lumped');
    see the module docstring. The duplicate equals the gases of the reacted influent copy,
    i.e. exactly what "degassing(inf, biogas)" moved."""
    import numpy as np
    run = ic._run

    def _run():
        run()
        if str(ic.method).lower() != 'lumped':
            return
        inf = ic.ins[0].copy()
        ic.growth_rxns(inf.mol)
        ic.biogas_rxns(inf.mol)
        gases = [c.ID for c in inf.chemicals if c.locked_state == 'g']
        duplicate = inf.imol[gases]
        biogas = ic.outs[0]
        corrected = biogas.imol[gases] - duplicate
        if (corrected < -1e-6 * max(1., float(duplicate.sum()))).any():
            raise RuntimeError(f'{ic.ID}: IC biogas correction would go negative; '
                               'the IC code is not the version this fix was written for')
        biogas.imol[gases] = np.maximum(corrected, 0.)
    ic._run = _run


def _escalate_items(unit, items, year):
    """After each _cost call, multiply the listed baseline purchase-cost lines (fixed USD
    of `year`) by bst.CE / CEPCI_by_year[year]. A listed line that is missing raises
    (e.g. a BioSTEAM version that renamed it), so the escalation can never drop silently."""
    from biosteam.units.design_tools.cost_index import CEPCI_by_year
    CE_ref = CEPCI_by_year[year]
    cost = unit._cost

    def _cost(*args, **kwargs):
        out = cost(*args, **kwargs)
        factor = bst.CE / CE_ref
        C = unit.baseline_purchase_costs
        missing = [k for k in items if k not in C]
        if missing:
            raise RuntimeError(f'{unit.ID}: cost lines {missing} not found; the Shoener '
                               '2014 escalation cannot be applied to this BioSTEAM version')
        for k in items:
            C[k] *= factor
        return out
    unit._cost = _cost
    return CE_ref


def apply_high_rate_wwt_splice(biorefinery_result: dict, verbose: bool = True,
                               skip_AeF: bool = False, IC_kwargs: dict = None,
                               AnMBR_kwargs: dict = None, AeF_kwargs: dict = None,
                               fix_ic_biogas: bool = True,
                               parallel_digestion: bool = True,
                               escalate_shoener_2014: bool = True) -> dict:
    """Swap the conventional WWT for the high-rate WWT. Report keys 'applied',
    'resimulate_ok', 'ad_cake_mass_kg_per_hr', 'wwtc_installed_cost_usd' and
    'disconnected_ro_water_consumers' match the Kubis splice so the existing drivers can
    call this in its place ('wwtc_installed_cost_usd' = total installed cost of the
    high-rate WWT units; there is no WWTC unit)."""
    FE = biorefinery_result['F']
    old_sys = biorefinery_result['sys']
    tea = biorefinery_result['tea']
    nan = float('nan')
    report = {'applied': False, 'kind': 'high-rate', 'skip_AeF': skip_AeF,
              'fix_ic_biogas': fix_ic_biogas, 'parallel_digestion': parallel_digestion,
              'escalate_shoener_2014': escalate_shoener_2014, 'shoener_CE_ref': None,
              'disconnected_ro_water_consumers': [],
              # numeric defaults so the existing drivers' printouts never hit None
              'ad_cake_mass_kg_per_hr': nan, 'wwtc_installed_cost_usd': nan}
    say = print if verbose else (lambda *a, **k: None)
    say('\n' + '=' * 60 + '\nApplying high-rate WWT splice\n' + '=' * 60)

    if skip_AeF:
        # Tested 2026-12-16: BioSTEAM's 'Skipped' R603 copies only ins[0] to its effluent
        # and drops ins[1], the M603 sludge/centrate recycle (about 148 t/h), so the WWT
        # loses mass (out/in 0.54 in the 2024 ethanol build). Not usable as is.
        raise ValueError('skip_AeF=True is not supported: in biosteam 2.44.3 the skipped '
                         'polishing filter drops the sludge recycle (WWT mass out/in 0.54)')
    _unpatched = bd_fix.unpatched_reasons()
    if _unpatched:
        raise RuntimeError('refusing to build IC/AnMBR units: ' + '; '.join(_unpatched))
    missing_units = [i for i in CONVENTIONAL_WWT_IDS if getattr(FE.unit, i, None) is None]
    if missing_units:
        report['abort_reason'] = f'conventional WWT units missing: {missing_units}'
        say(f"  [high_rate_wwt] ABORT: {report['abort_reason']}")
        return report

    remove_ids = list(CONVENTIONAL_WWT_IDS)
    if getattr(FE.unit, _ETJ_MIXER_ID, None) is not None:
        remove_ids.append(_ETJ_MIXER_ID)
    old = [getattr(FE.unit, i) for i in remove_ids]
    old_set = set(old)

    # 1. Boundary inlets: wastewater entering from the plant.
    wastewater = []
    for u in old:
        for k, s in enumerate(u.ins):
            if s.source in old_set or s.ID in _OWN_FEED_IDS:
                continue
            if u.ID not in _ENTRY_IDS:
                if s.source is not None or s.F_mass > 0:
                    raise RuntimeError(f'unexpected plant stream {s.ID} into {u.ID}.ins[{k}]')
                continue
            if s.source is None and s.F_mass == 0:
                continue  # empty placeholder slot
            if s.source is None:
                raise RuntimeError(f'{u.ID}.ins[{k}] {s.ID} has flow but no source unit')
            wastewater.append(s)
            u.ins[k] = bst.Stream(None)  # detach; s keeps its source
    report['wastewater_streams'] = [(s.ID, s.source.ID, s.F_mass) for s in wastewater]
    say(f"  [high_rate_wwt] wastewater in: {report['wastewater_streams']}")

    # 2. Boundary outlets that feed the plant: remember the sink slot, then detach.
    reconnect = {}
    for key, uid, idx in (('biogas', 'R601', 0), ('sludge', 'S603', 1),
                          ('RO_treated_water', 'S604', 0)):
        s = getattr(FE.unit, uid).outs[idx]
        if s.sink is not None:
            sink = s.sink
            slot = sink.ins.index(s)
            sink.ins[slot] = bst.Stream(None)
            reconnect[key] = (sink, slot)
    for u in old:  # nothing else may leave the WWT into the plant
        for s in u.outs:
            if s.sink is not None and s.sink not in old_set:
                raise RuntimeError(f'unhandled WWT outlet {s.ID} -> {s.sink.ID}')
    report['reconnected_sinks'] = {k: (v[0].ID, v[1]) for k, v in reconnect.items()}

    # 3. Remove the conventional units and their internal streams.
    for u in old:
        FE.unit.pop(u.ID)
    for u in old:
        for s in (*u.ins, *u.outs):
            src, snk = s.source, s.sink
            if (src is None or src in old_set) and (snk is None or snk in old_set):
                FE.stream.discard(s)
    report['removed_unit_ids'] = remove_ids

    # 4. Build the high-rate WWT (units only; the system is rebuilt in step 6).
    before = set(FE.unit)
    plant_thermo = bst.settings.thermo
    try:
        create_high_rate_wastewater_treatment_system(
            ins=wastewater,
            outs=['RNG', 'biogas', 'sludge', 'RO_treated_water', 'brine'],
            process_ID='6', mockup=True, skip_AeF=skip_AeF,
            IC_kwargs=IC_kwargs or {}, AnMBR_kwargs=AnMBR_kwargs or {},
            AeF_kwargs=AeF_kwargs or {},
        )
    finally:
        bst.settings.set_thermo(plant_thermo)  # only the WWT units keep the extended set
    new_units = [u for u in FE.unit if u not in before]
    if not new_units:
        raise RuntimeError('high-rate units were not registered on the flowsheet FE')
    report['new_unit_ids'] = [u.ID for u in new_units]
    say(f"  [high_rate_wwt] new units: {report['new_unit_ids']}")
    nu = {u.ID: u for u in new_units}
    if parallel_digestion:
        # Before the thermo wrapper, so the replaced IC _run is wrapped too.
        _make_ic_stoichiometric(nu['R601'])
        _make_digestion_parallel(nu['R602'])
    for u in new_units:
        _use_own_thermo(u)
    if fix_ic_biogas and not parallel_digestion:
        _fix_ic_double_biogas(nu['R601'])
    report['fix_ic_biogas_applied'] = bool(fix_ic_biogas and not parallel_digestion)
    report['ic_run'] = ('stoichiometric (parallel reactions, 1% to waste)' if parallel_digestion
                        else 'BioSTEAM lumped' + (' + duplicate-biogas fix' if fix_ic_biogas else ''))
    if escalate_shoener_2014:
        from biosteam.wastewater.high_rate.membrane_bioreactor import AnMBR
        from biosteam.wastewater.high_rate.polishing_filter import PolishingFilter
        report['shoener_escalated_units'] = []
        for uid, items in SHOENER_ITEMS.items():
            # With skip_AeF=True (or skip_AnMBR=True) the unit is a cost-free 'Skipped'
            # placeholder with the same ID: nothing to escalate there.
            if isinstance(nu.get(uid), (AnMBR, PolishingFilter)):
                report['shoener_CE_ref'] = _escalate_items(nu[uid], items, SHOENER_COST_YEAR)
                report['shoener_escalated_units'].append(uid)
    for uid in ('R601', 'R602'):
        u = nu.get(uid)
        if u is not None and hasattr(u, 'biodegradability') and not isinstance(u.biodegradability, dict):
            raise RuntimeError(f'{uid}.biodegradability is not a dict: bd_fix did not take effect')

    # 5. Reconnect outlets to the old sinks.
    outs = {'biogas': nu['Upgrading'].outs[1], 'sludge': nu['S603'].outs[1],
            'RO_treated_water': nu['S604'].outs[0]}
    for key, (sink, slot) in reconnect.items():
        sink.ins[slot] = outs[key]
    say(f"  [high_rate_wwt] reconnected: {report['reconnected_sinks']}")

    # 6. Rebuild system, simulate, rebuild TEA (same as the Kubis splice, steps 7-8).
    new_sys = FE.create_system(f'{old_sys.ID}_high_rate_wwt')
    new_sys.operating_hours = old_sys.operating_hours
    report['new_sys'] = new_sys
    try:
        new_sys.simulate()
    except Exception as e:
        report.update(applied=True, resimulate_ok=False, resimulate_error=repr(e))
        say(f'  [high_rate_wwt] resimulate FAILED: {e!r}')
        return report
    report['resimulate_ok'] = True

    wwt_units = tuple(u for u in new_units if u in set(new_sys.units))
    OSBL_units = (*wwt_units, FE.CWP, FE.CT, FE.PWC, FE.ADP, FE.T701, FE.T702, FE.P701,
                  FE.P702, FE.M701, FE.FWT, FE.CSL_storage, FE.Urea_storage, FE.BT)
    from cellulosic_tea_etj_kubis import create_cellulosic_ethanol_tea_kubis
    new_tea = create_cellulosic_ethanol_tea_kubis(new_sys, OSBL_units=OSBL_units)
    new_tea.operating_days = tea.operating_days
    new_tea.labor_cost = tea.labor_cost
    biorefinery_result['sys'] = new_sys
    biorefinery_result['tea'] = new_tea
    report['new_tea'] = new_tea
    try:
        new_sys.simulate()
    except Exception as e:
        report.update(resimulate_ok=False, resimulate_error=repr(e))
        say(f'  [high_rate_wwt] post-TEA resimulate FAILED: {e!r}')

    # 7. Checks for the report.
    from biosteam.wastewater.high_rate.utils import compute_stream_COD
    inflow = [s for u in wwt_units for s in u.ins if s.source not in wwt_units]
    outflow = [s for u in wwt_units for s in u.outs if s.sink not in wwt_units]
    m_in, m_out = sum(s.F_mass for s in inflow), sum(s.F_mass for s in outflow)
    ww_vol = sum(s.F_vol for s in wastewater)  # m3/h
    report.update(
        ad_cake_mass_kg_per_hr=nu['S603'].outs[1].F_mass,
        wwtc_installed_cost_usd=sum(u.installed_cost for u in wwt_units),
        installed_cost_by_unit={u.ID: u.installed_cost for u in wwt_units},
        power_kW=sum(u.power_utility.rate for u in wwt_units),
        biogas_kg_per_hr=outs['biogas'].F_mass,
        RNG_kg_per_hr=nu['Upgrading'].outs[0].F_mass,
        RO_water_kg_per_hr=outs['RO_treated_water'].F_mass,
        brine_kg_per_hr=nu['S604'].outs[1].F_mass,
        mass_in_kg_per_hr=m_in, mass_out_kg_per_hr=m_out,
        mass_closure=(m_out / m_in if m_in else float('nan')),
        influent_COD_g_L=(sum(compute_stream_COD(s) * s.F_vol for s in wastewater) / ww_vol
                          if ww_vol else float('nan')),  # compute_stream_COD is kg/m3 = g/L
        influent_COD_kg_per_hr=sum(compute_stream_COD(s) * s.F_vol for s in wastewater),
        CH4_kg_per_hr=outs['biogas'].imass['CH4'] + nu['Upgrading'].outs[0].imass['CH4'],
        RO_feed_COD_g_L=compute_stream_COD(nu['S604'].ins[0]),
        unit_mass_gain_kg_per_hr={u.ID: sum(s.F_mass for s in u.outs) - sum(s.F_mass for s in u.ins)
                                  for u in wwt_units},
        BD_IC=dict(getattr(nu['R601'], 'biodegradability', {}) or {}),
    )
    report['applied'] = True
    say(f"  [high_rate_wwt] WWT installed cost {report['wwtc_installed_cost_usd']:,.0f} USD, "
        f"power {report['power_kW']:,.0f} kW, biogas {report['biogas_kg_per_hr']:,.1f} kg/h, "
        f"sludge cake {report['ad_cake_mass_kg_per_hr']:,.1f} kg/h, "
        f"mass out/in {report['mass_closure']:.6f}")
    say('=' * 60)
    return report
