# -*- coding: utf-8 -*-
"""
kubis_anaerobic_only_wwt_splice.py
===================================

Live splice that strips BioSTEAM's default NREL-2011 wastewater treatment
train (anaerobic digestion -> aerobic digestion -> membrane bioreactor ->
reverse osmosis) down to an ANAEROBIC-ONLY + centrifuge configuration,
matching Kubis et al. (2023)'s own WWT design, and rebuilds the anaerobic
digestion reaction parameters on Kubis's own Revised Case AD-table basis.

WHY THIS EXISTS (2026-09-02, Kubis validation audit -- "fork" requested by
Kay after the AD-cake-diversion fix revealed the true cake mass, 6,523.8
kg/hr, was ~10x an anaerobic-only estimate)
------------------------------------------------------------------------
Three independent lines of evidence confirm Kubis's WWT design has NO
aerobic digestion, membrane bioreactor (MBR), or reverse osmosis (RO)
stage:
  1. TEA_Economics_6.22.23.xlsm's CAPEX sheet (rows 108-121) itemizes an
     "ANAEROBIC DIGESTION" section only (Biodigester + 8 NREL-2011-sourced
     ancillary pump/centrifuge items, totaling $35,128,901.32) -- no
     "AEROBIC DIGESTION," "MEMBRANE BIOREACTOR," or "REVERSE OSMOSIS"
     section exists anywhere in the workbook.
  2. That itemization scales on an "ADFEED" stream with base scale
     393,100 kg/hr -- an EXACT match to BioSTEAM's own WastewaterSystemCost
     default (S=393100), strongly suggesting both cost bases derive from
     the same underlying NREL 2011 equipment table, with Kubis having
     itemized only the anaerobic-relevant subset.
  3. Kubis's paper and SI text (grepped in full) never mention aerobic
     digestion, MBR, or RO as wastewater concepts -- the only "membrane"
     hits are about biogas (CH4/CO2) upgrading, an unrelated downstream
     process.

IMPORTANT CORRECTION TO THE ORIGINAL HYPOTHESIS: every individual WWT
sub-unit (AnaerobicDigestion, AerobicDigestion, SludgeCentrifuge,
MembraneBioreactor) has ``purchase_cost = installation_cost = 0`` baked
into BioSTEAM's own source (biosteam/wastewater/conventional.py) --
ReverseOsmosis has no cost mechanism at all. ALL wastewater treatment
capital cost in the default model is the single ``WastewaterSystemCost``
('WWTC') unit's lump-sum correlation (cost=$50,280,080 at CE=551,
S=393100 kg/hr, n=0.6). Removing the aerobic digester therefore does NOT,
by itself, remove any CAPEX -- there was none allocated to it separately.
The real, available lever is replacing WWTC's cost basis with Kubis's own
itemized anaerobic-only total, which this module also does (see
kubis_wwt_capex_usd below).

COMPETING EFFECTS ON MESP -- NOT ALL IN THE SAME DIRECTION:
  (a) CAPEX down: WWTC's cost basis drops from $50.28M to $35.13M
      (2019$-ish; Kubis's own total mixes a 2019$ biodigester figure with
      2014$/CE=550.8 ancillary items -- preserved as-is here per the
      standing directive to replicate Kubis's actual numbers rather than
      "correct" his methodology; flagged for Kay's awareness).
  (b) OPEX down: removing R602 (aerobic digestion) also removes its
      caustic (NaOH) and air feed streams from the system entirely (they
      have no source other than R602's own construction and are swept
      away when R602 is removed) -- eliminates that purchased-chemical
      cost line.
  (c) OPEX UP (real, verified from BioSTEAM's own ProcessWaterCenter
      source): removing S604 (ReverseOsmosis) removes its RO-treated-water
      output stream, which is normally recycled into the plant's process
      water balance via a ``treated_water_mixer`` feeding
      ``bst.ProcessWaterCenter``. That unit's own ``_run()`` explicitly
      computes ``makeup_RO_water = required_RO_water - recycled_RO_water``
      -- so losing the RO recycle stream causes MORE fresh "Reverse
      osmosis water" utility to be purchased (default $0.00056/kg) to
      make up the shortfall. This module finds and disconnects that
      dependency explicitly (rather than leaving it silently stale) so
      the higher fresh-water cost is correctly, automatically reflected
      in TEA -- this is a genuine, disclosed cost increase, not a bug.
  (d) Pellet by-product credit down: the AD centrifuge cake
      (S603.outs[1], already the correct AD-cake pickup point per the
      2026-09-02 fix in pellet_scenario_poplar.py's
      ``_find_ad_cake_stream``) shrinks substantially once it is no
      longer combined anaerobic+aerobic sludge -- reducing whatever
      pellet by-product credit was flowing to MESP.

The NET direction on MESP is therefore NOT assumed here -- it falls out
of whatever this splice's mass/cost changes actually produce once run.

TOPOLOGY (verified directly against the installed biosteam package's
biosteam/wastewater/conventional.py source, not just recalled from a
docstring):

    M601 (wastewater_mixer) --> WWTC --> R601 (AnaerobicDigestion)
        R601.outs[0] = biogas            (system outlet, UNCHANGED, still
                                           feeds the boiler exactly as
                                           before -- this splice does not
                                           touch that wiring)
        R601.outs[1] = wastewater/AD effluent -- ORIGINALLY fed M602
                                           (recycled_sludge_mixer) -> R602
                                           (AerobicDigestion). Kept here:
                                           redirected into a new discharge
                                           mixer instead.
        R601.outs[2] = AD's own sludge -- feeds M603 (fresh_sludge_mixer)
                                           unchanged.
    M602 -> R602 (AerobicDigestion, ins: waste, air, caustic)
        R602.outs[0] = vent gas (unnamed, not a system outlet -- discarded
                                  automatically when R602 is removed)
        R602.outs[1] = treated wastewater -> S601 (MembraneBioreactor)
    S601.outs[0] = permeate -> S604 (ReverseOsmosis) -> RO_treated_water,
                                brine (both system outlets)
    S601.outs[1] = concentrate -> S602 (Splitter, split=0.96)
    S602.outs[0] (96%) -> M604 -> M602  (return-activated-sludge recycle
                                          loop -- this is what BioSTEAM's
                                          own system-path builder wraps in
                                          a NESTED recycle System object;
                                          verified directly in a sandbox
                                          build+simulate of BioSTEAM's own
                                          create_conventional_wastewater_
                                          treatment_system, not assumed)
    S602.outs[1] (4%)  -> M603 (fresh_sludge_mixer, along with
                                 R601.outs[2])
    M603 -> S603 (SludgeCentrifuge)
        S603.outs[0] = centrate (unnamed) -> M604 -> M602 (same recycle)
        S603.outs[1] = 'sludge'   <-- the SYSTEM's registered dewatered-
                                       cake outlet; this is exactly what
                                       pellet_scenario_poplar.py's
                                       ``_find_ad_cake_stream`` already
                                       picks up via FE.S603.outs[1] --
                                       UNCHANGED here, so that fix needs
                                       no further edits and will now see
                                       the smaller, anaerobic-only cake.

After this splice: M601 -> WWTC -> R601 -> M603 -> S603, plus a new
``M_KUBIS_AD_WW_DISCHARGE`` mixer combining R601.outs[1] (AD effluent)
and S603.outs[0] (centrate) into one named, auditable discharge stream.
No recycle loop remains (confirmed in the sandbox validation below), so
the rebuilt system is a flat, non-recursive path.

WHY THE SYSTEM IS REBUILT VIA ``FE.create_system()`` RATHER THAN HAND-
SPLICING ``System._path``: the WWT recycle loop (M602-R602-S601-S602-
M603-S603-M604) is wrapped by BioSTEAM's own system-path builder in a
NESTED ``bst.System`` object with its own internal path and recycle
stream (confirmed directly: building and simulating BioSTEAM's own
``create_conventional_wastewater_treatment_system`` in isolation and
printing ``sys.path`` shows exactly this nesting). Hand-editing that
nested tuple in place would be fragile and hard to verify against a
codebase this splice cannot fully build and run standalone. Rebuilding
via ``FE.create_system()`` lets BioSTEAM's own graph algorithm
re-discover the (now simpler, non-recursive) topology from the current
flowsheet registry state.

HOW THE TEA IS REATTACHED (FIXED 2026-09-02, after this splice's first
real run against Kay's actual environment): the first version of this
module tried ``tea._system = new_sys; new_sys._TEA = tea``, mirroring
what looked like an established fallback in ``apply_pellet_scenario``.
That crashed live: ``AttributeError: 'CellulosicEthanolTEA' object has
no attribute '_system'`` -- ``apply_pellet_scenario``'s own in-place
``System._path`` extension has apparently always succeeded in practice,
so that fallback branch had never actually been exercised before this
splice tripped it, and ``_system`` is not the right attribute on this
codebase's installed ``CellulosicEthanolTEA``. Instead of guessing at
another private attribute name, this module now rebuilds the TEA from
scratch via ``cellulosic_tea_etj_kubis.create_cellulosic_ethanol_tea_kubis``
-- the SAME factory function, with the SAME ``OSBL_units`` tuple, that
``cbp_etj_biorefinery_cornstover_kubis.py``'s own ``build_integrated_
biorefinery()`` uses to build the ORIGINAL tea (see that file's own "11.
TEA" section, which even carries the comment "added a line to make sure
the new system simulates before the TEA is created" -- confirming a
fresh simulate before TEA construction is the established, correct
order here, not an assumption).

This splice was validated mechanically (unit removal, reaction rebuild,
stream disconnect/redock bookkeeping, CostItem swap, and system rebuild
via ``FE.create_system()``) against BioSTEAM's OWN
``create_conventional_wastewater_treatment_system`` factory in an
isolated sandbox before being written here -- confirmed to run to
completion with the expected reduced unit set (['M601', 'WWTC', 'R601',
'M603', 'S603', 'M_KUBIS_AD_WW_DISCHARGE'], no residual recycle) and a
WWTC installed cost that scales proportionally with the new cost basis.
It has NOT been run against this repository's actual corn stover CBP
system (which needs Kay's full custom-chemicals/CBP-reactor environment
to build) -- run it here and report back what prints/errors, same as
every other live splice in this codebase.

Call this AFTER ``build_integrated_biorefinery()`` has built and
simulated the baseline system, and BEFORE ``apply_pellet_scenario()`` --
the AD-cake fix in ``pellet_scenario_poplar.py`` needs S603 to already be
in its final (anaerobic-only) state when it runs.

Run as a script
----------------
Not runnable standalone -- see
``ethanol_only_mesp_cornstover_kubis_wwt_fork.py`` for the full driver.
"""

from __future__ import annotations

import biosteam as bst

# Kubis et al. (2023) AD table, "Revised Case" (S12345) column --
# TEA_Economics_6.22.23.xlsm, sheet 'AD table', already read and cited in
# the Kubis validation audit:
#   Total BOD Conversion (%)   = 95.0
#   Conversion to Cells (%)    = 2.9   (of TOTAL BOD fed, not of the
#                                        converted fraction -- confirmed:
#                                        2.9 + 92.1 = 95.0 exactly, matching
#                                        BioSTEAM's own
#                                        organics_to_biogas + organics_to_
#                                        biomass = X semantics in
#                                        anaerobic_digestion_reactions())
#   Conversion to Biogas (%)   = 92.1
#   Biomethane (vol.%)         = 48.92  (-> biogas_CH4_fraction)
KUBIS_AD_ORGANICS_TO_BIOGAS = 0.921
KUBIS_AD_ORGANICS_TO_BIOMASS = 0.029
KUBIS_AD_BIOGAS_CH4_FRACTION = 0.4892

# TEA_Economics_6.22.23.xlsm, sheet 'CAPEX', rows 111-121: itemized
# "ANAEROBIC DIGESTION" total = Biodigester ($27,618,306.16, already
# expressed in 2019$ per that sheet's own CEPCI 567.5->607.5 conversion)
# + 8 NREL-2011-sourced ancillary items (pumps, centrifuge, screw, flare;
# $7,510,595.14, stated at project-year 2014 / CPI 550.8, NOT re-inflated
# to 2019$ in the source sheet). This total therefore mixes two cost
# years -- preserved exactly as Kubis states it (per the standing
# directive to replicate his actual numbers, not "correct" his
# methodology), substituted in place of BioSTEAM's own
# WastewaterSystemCost default ($50,280,080 at CE=551, same S=393100
# base scale -- the base-scale match is what makes this substitution
# possible at all; see module docstring).
KUBIS_WWT_ANAEROBIC_ONLY_CAPEX_USD = 35_128_901.32

_REQUIRED_WWT_UNIT_IDS = (
    'M601', 'WWTC', 'R601', 'M602', 'R602',
    'S601', 'S602', 'M603', 'S603', 'M604', 'S604',
)


def apply_kubis_anaerobic_only_wwt_splice(
    biorefinery_result: dict,
    verbose: bool = True,
    run_resimulate: bool = True,
    organics_to_biogas: float = KUBIS_AD_ORGANICS_TO_BIOGAS,
    organics_to_biomass: float = KUBIS_AD_ORGANICS_TO_BIOMASS,
    biogas_ch4_fraction: float = KUBIS_AD_BIOGAS_CH4_FRACTION,
    kubis_wwt_capex_usd: float = KUBIS_WWT_ANAEROBIC_ONLY_CAPEX_USD,
) -> dict:
    """
    Strip aerobic digestion / MBR / RO from the WWT train, rebuild R601's
    anaerobic digestion reactions on Kubis's Revised Case basis, and
    rebuild the integrated system.

    Parameters
    ----------
    biorefinery_result : dict
        The dict returned by build_integrated_biorefinery() -- must
        contain 'F' (flowsheet), 'sys' (System), 'tea' (TEA). Call this
        BEFORE apply_pellet_scenario().
    verbose : bool
    run_resimulate : bool
        If True, call the rebuilt system's .simulate() once immediately
        (full resimulate -- this splice changes enough of the plant's
        water/utility balance, not just the WWT sub-tree, that a full
        resimulate is the safer choice here vs. the smaller
        targeted-unit resimulates Tier A/B and the pellet scenario use).
    organics_to_biogas, organics_to_biomass, biogas_ch4_fraction : float
        Passed to biosteam.wastewater.conventional.
        anaerobic_digestion_reactions(). Defaults are Kubis's Revised
        Case AD-table values (see module-level constants above).
    kubis_wwt_capex_usd : float
        Replaces WWTC's cost_items['Wastewater system'].cost (same
        S=393100 base scale, same CE=551 basis, same n=0.6 scaling
        exponent as BioSTEAM's own default -- only the anchor cost
        changes). Pass None to skip the CAPEX swap and keep BioSTEAM's
        default $50,280,080 basis (useful for isolating the
        reaction-parameter effect on MESP from the CAPEX effect).

    Returns
    -------
    dict with keys:
        'applied' : bool
        'abort_reason' : str, only present if 'applied' is False
        'disconnected_ro_water_consumers' : list[str], unit IDs that had
            an inlet slot pointing at S604's RO-treated-water output,
            found and disconnected so the ProcessWaterCenter's makeup-
            water balance correctly reflects the loss of RO recycle
            (empty list if none found -- e.g. if this biorefinery build
            has no PWC, or PWC hasn't been created yet at call time).
        'removed_unit_ids' : list[str]
        'new_sys' : the rebuilt bst.System (same object now referenced by
            biorefinery_result['sys'])
        'new_tea' : the rebuilt TEA (same object now referenced by
            biorefinery_result['tea'] -- NOT the original tea object;
            see module docstring for why this had to be a fresh TEA
            rather than a reassignment of the original)
        'resimulate_ok' : bool
        'resimulate_error' : str, only present if resimulate failed
        'ad_cake_mass_kg_per_hr' : float, S603.outs[1] mass AFTER the
            splice (for direct before/after comparison against the
            6,523.8 kg/hr combined figure from the pre-fork run)
        'ad_wastewater_discharge_mass_kg_per_hr' : float
        'wwtc_installed_cost_usd' : float, after the CostItem swap
    """
    FE = biorefinery_result['F']
    old_sys = biorefinery_result['sys']
    tea = biorefinery_result['tea']

    report: dict = {'applied': False}

    if verbose:
        print("\n" + "=" * 60)
        print("Applying Kubis anaerobic-only WWT splice")
        print("=" * 60)

    missing = [uid for uid in _REQUIRED_WWT_UNIT_IDS if getattr(FE, uid, None) is None]
    if missing:
        report['abort_reason'] = (
            f"Missing expected WWT unit IDs on flowsheet: {missing}. "
            "This splice assumes BioSTEAM's default unprefixed WWT IDs "
            "(WWT_kwargs=None throughout the Kubis build chain, confirmed "
            "live via FE.S603 resolving correctly in the AD-cake fix) -- "
            "if the build has since changed to pass WWT_kwargs with an "
            "'area' prefix, this splice needs updating to match."
        )
        if verbose:
            print(f"  [kubis_wwt] ABORT: {report['abort_reason']}")
        return report

    (M601, WWTC, R601, M602, R602, S601, S602, M603, S603, M604, S604) = (
        getattr(FE, uid) for uid in _REQUIRED_WWT_UNIT_IDS
    )

    # ------------------------------------------------------------------
    # 1. Rebuild R601's anaerobic digestion reactions on Kubis's basis.
    #    R601._init() (biosteam/wastewater/conventional.py) just does
    #    `self.reactions = reactions`, and _run() reads self.reactions
    #    fresh each call -- reassigning post-construction is safe and
    #    matches this codebase's own live-splice idiom of mutating state
    #    on existing units rather than rebuilding them.
    # ------------------------------------------------------------------
    import biosteam.wastewater.conventional as wwt_conv
    digestables = wwt_conv.get_digestable_organic_chemicals(R601.chemicals)
    new_reactions = wwt_conv.anaerobic_digestion_reactions(
        digestables, R601.chemicals.WWTsludge.MW,
        biogas_CH4_fraction=biogas_ch4_fraction,
        organics_to_biogas=organics_to_biogas,
        organics_to_biomass=organics_to_biomass,
        thermo=R601.thermo,
    )
    R601.reactions = new_reactions
    if verbose:
        print(f"  [kubis_wwt] R601 reactions rebuilt: organics_to_biogas="
              f"{organics_to_biogas}, organics_to_biomass={organics_to_biomass} "
              f"(total conversion X={organics_to_biogas + organics_to_biomass}), "
              f"biogas_CH4_fraction={biogas_ch4_fraction} "
              f"(was BioSTEAM default: 0.86/0.05/0.51, Humbird et al. basis)")

    # ------------------------------------------------------------------
    # 2. Find and disconnect anything consuming S604's RO-treated-water
    #    output (normally bst.ProcessWaterCenter's treated_water_mixer,
    #    built inside bst.create_facilities()'s PWC block -- verified
    #    directly from BioSTEAM's own source: that mixer's ins are fixed
    #    at PWC-construction time by scanning for units with an
    #    `.RO_treated_water` property, so it will NOT auto-notice S604's
    #    removal on its own). Disconnecting it here means
    #    ProcessWaterCenter._run()'s own makeup-water balance
    #    (`makeup_RO_water = required - recycled`) correctly increases
    #    fresh RO-water purchases to cover the lost recycle -- a real,
    #    disclosed OPEX increase, not silently stale data.
    # ------------------------------------------------------------------
    ro_water_stream = S604.outs[0]
    disconnected_ro_consumers = []
    for u in list(FE.unit):
        if u is S604:
            continue
        try:
            ins_list = u.ins
        except Exception:
            continue
        for idx, s in enumerate(ins_list):
            if s is ro_water_stream:
                ins_list[idx] = bst.Stream(f'empty_RO_water_placeholder_{u.ID}')
                disconnected_ro_consumers.append(u.ID)
                if verbose:
                    print(f"  [kubis_wwt] Disconnected S604 RO-treated-water "
                          f"from {u.ID}.ins[{idx}] (was feeding the process "
                          "water balance -- ProcessWaterCenter will now "
                          "correctly draw more fresh RO-grade makeup water)")
    report['disconnected_ro_water_consumers'] = disconnected_ro_consumers
    if not disconnected_ro_consumers and verbose:
        print("  [kubis_wwt] NOTE: no unit found consuming S604's RO-treated-"
              "water output -- either this build has no ProcessWaterCenter "
              "yet, or it doesn't reference S604 directly. Verify manually "
              "if the plant's water balance looks off after this splice.")

    # ------------------------------------------------------------------
    # 3. Capture the two cross-boundary streams we're keeping, then sever
    #    their old downstream connections (the standard disconnect idiom
    #    already used in this codebase's _swap_to_gas_boiler: replace the
    #    DOWNSTREAM unit's inlet slot with a fresh empty Stream, which
    #    properly sets the old stream's .sink/.source to None via
    #    biosteam's own Inlets/Outlets _undock bookkeeping -- verified
    #    directly against the installed biosteam source before relying
    #    on it here).
    # ------------------------------------------------------------------
    ad_effluent = R601.outs[1]      # was M602's second inlet
    centrate = S603.outs[0]         # was M604's second inlet

    M602.ins[:] = [bst.Stream('empty_M602_slot0'), bst.Stream('empty_M602_slot1')]
    M604.ins[:] = [bst.Stream('empty_M604_slot0'), bst.Stream('empty_M604_slot1')]
    M603.ins[1] = bst.Stream('empty_M603_slot1')

    # ------------------------------------------------------------------
    # 4. New discharge mixer -- combines AD effluent + centrifuge
    #    centrate into a single, named, auditable discharge stream.
    #    Named to contain "wastewater" so BioSTEAM's own
    #    bst.FreeProductStreams -- which BT.autopopulate sweeps for
    #    boiler fuel -- explicitly EXCLUDES it
    #    (wastewater_keys_default = {'wastewater', 'brine'}, verified
    #    directly from biosteam/wastewater/conventional.py source) rather
    #    than accidentally burning a mostly-water reject stream.
    # ------------------------------------------------------------------
    ad_wastewater_discharge = bst.Mixer(
        'M_KUBIS_AD_WW_DISCHARGE',
        ins=[ad_effluent, centrate],
        outs=['AD_wastewater_discharge'],
    )

    # ------------------------------------------------------------------
    # 5. Remove the now-superseded units from the flowsheet registry.
    #    Their exclusively-internal streams (R602's air/caustic feeds,
    #    R602's vent, S601/S602's internal outlets, etc.) are swept away
    #    automatically by remove_unit_and_associated_streams's own
    #    source/sink check -- this ALSO removes the caustic (NaOH)
    #    purchased-chemical cost from the system entirely, since caustic
    #    has no source other than R602's own construction.
    # ------------------------------------------------------------------
    removed_unit_ids = []
    for uid in ('S604', 'S602', 'S601', 'R602', 'M604', 'M602'):
        FE.remove_unit_and_associated_streams(uid)
        removed_unit_ids.append(uid)
    report['removed_unit_ids'] = removed_unit_ids
    if verbose:
        print(f"  [kubis_wwt] Removed units: {removed_unit_ids}")

    # ------------------------------------------------------------------
    # 6. WWTC CAPEX swap -- same CostItem-replacement pattern already
    #    used in pellet_scenario_poplar.py's _swap_to_gas_boiler (shadow
    #    cost_items at the INSTANCE level first, to avoid mutating the
    #    class-level dict shared by all WastewaterSystemCost instances).
    # ------------------------------------------------------------------
    if kubis_wwt_capex_usd is not None:
        from biosteam.units.decorators._cost import CostItem
        WWTC.cost_items = dict(WWTC.cost_items)
        old_item = WWTC.cost_items['Wastewater system']
        WWTC.cost_items['Wastewater system'] = CostItem(
            old_item.basis, old_item.units, old_item.S, old_item.lb,
            old_item.ub, old_item.CE, kubis_wwt_capex_usd, old_item.n,
            old_item.kW, old_item.N, old_item.f, old_item.condition,
            old_item.magnitude,
        )
        if verbose:
            print(f"  [kubis_wwt] WWTC cost basis swapped: "
                  f"${old_item.cost:,.0f} -> ${kubis_wwt_capex_usd:,.2f} "
                  f"(same S={old_item.S:,.0f} kg/hr base scale, CE="
                  f"{old_item.CE}, n={old_item.n} -- Kubis's own itemized "
                  "anaerobic-only CAPEX total; NOTE this total mixes 2019$ "
                  "and 2014$/CE=550.8 sub-totals as Kubis states it, "
                  "preserved as-is rather than re-normalized to one cost "
                  "year -- see module docstring)")
            print("  [kubis_wwt] NOTE: WWTC's power draw (kW=7139/1.05) was "
                  "NOT independently re-derived for the anaerobic-only "
                  "system and is left unchanged -- Kubis's workbook does "
                  "not give a separately validated electricity figure for "
                  "this sub-system.")

    # ------------------------------------------------------------------
    # 7. Rebuild the system from the flowsheet's current unit set. The
    #    WWT recycle loop no longer exists (R602/S601/S602/M604/M602
    #    removed), so this reduces to a flat, non-recursive path.
    # ------------------------------------------------------------------
    new_sys = FE.create_system(f'{old_sys.ID}_kubis_anaerobic_wwt')
    new_sys.operating_hours = old_sys.operating_hours
    report['new_sys'] = new_sys
    if verbose:
        print(f"  [kubis_wwt] System rebuilt via FE.create_system(): "
              f"{len(new_sys.units)} units")

    # ------------------------------------------------------------------
    # 7b. MANDATORY resimulate before rebuilding the TEA -- matches
    #     cbp_etj_biorefinery_cornstover_kubis.py's own comment
    #     ("added a line to make sure the new system simulates before
    #     the TEA is created") right before its own
    #     tea = create_etj_tea(integrated_sys, ...) call. A TEA built on
    #     an unsimulated (stale, pre-splice) system would be meaningless,
    #     so this is not optional the way run_resimulate is for Tier A/B.
    # ------------------------------------------------------------------
    try:
        new_sys.simulate()
    except Exception as e:
        report['applied'] = True  # the topology change itself did happen
        report['resimulate_ok'] = False
        report['resimulate_error'] = repr(e)
        if verbose:
            print(f"  [kubis_wwt] WARNING: resimulate FAILED before TEA "
                  f"rebuild: {e!r}")
            print("  [kubis_wwt] Splice structurally applied but the "
                  "system does not simulate -- aborting before building "
                  "a TEA on top of it. Fix the resimulate error above "
                  "before trusting anything downstream.")
        return report
    report['resimulate_ok'] = True
    if verbose:
        print("  [kubis_wwt] Resimulate OK (pre-TEA)")

    # ------------------------------------------------------------------
    # 8. Rebuild the TEA from scratch -- NOT a `tea._system = new_sys`
    #    reassignment (see module docstring: that attribute does not
    #    exist on this codebase's installed CellulosicEthanolTEA,
    #    confirmed live). Uses the SAME factory function and the SAME
    #    OSBL_units tuple cbp_etj_biorefinery_cornstover_kubis.py's own
    #    build_integrated_biorefinery() uses for the ORIGINAL tea, so the
    #    financial parameters (IRR, depreciation, income tax, labor cost,
    #    etc.) are identical -- only `system` and the OSBL cost split
    #    change to reflect the reduced WWT unit set.
    # ------------------------------------------------------------------
    try:
        OSBL_units = (
            FE.WWTC, FE.CWP, FE.CT, FE.PWC, FE.ADP,
            FE.T701, FE.T702, FE.P701, FE.P702, FE.M701, FE.FWT,
            FE.CSL_storage, FE.Urea_storage, FE.BT,
        )
    except AttributeError as e:
        if verbose:
            print(f"  [kubis_wwt] NOTE: explicit OSBL_units tuple failed "
                  f"({e!r}) -- falling back to "
                  "create_cellulosic_ethanol_tea_kubis's own "
                  "bst.get_OSBL(sys.cost_units) auto-detection.")
        OSBL_units = None

    from cellulosic_tea_etj_kubis import create_cellulosic_ethanol_tea_kubis
    new_tea = create_cellulosic_ethanol_tea_kubis(new_sys, OSBL_units=OSBL_units)
    new_tea.operating_days = tea.operating_days  # carry over any override
    # ADDED 2026-10-06: also carry over labor_cost. The factory above always sets the
    # Kubis 2019$ value; build_integrated_biorefinery(cost_year='2024') overrides
    # tea.labor_cost AFTER creating the original TEA, and rebuilding the TEA here
    # silently reverted that override. For the 2019 path the old and new values are
    # identical (3,049,885.86), so this line changes nothing there.
    new_tea.labor_cost = tea.labor_cost

    biorefinery_result['sys'] = new_sys
    biorefinery_result['tea'] = new_tea
    report['new_tea'] = new_tea
    if verbose:
        print(f"  [kubis_wwt] TEA rebuilt via "
              f"create_cellulosic_ethanol_tea_kubis (operating_days="
              f"{new_tea.operating_days:.2f}, matching original)")

    if run_resimulate:
        # Optional SECOND confirmation simulate, now that the TEA also
        # exists -- kept for parity with Tier A/B's run_resimulate
        # contract, not because it's needed for correctness (the
        # mandatory pre-TEA simulate above already did the real work).
        try:
            new_sys.simulate()
            if verbose:
                print("  [kubis_wwt] Confirmation resimulate (post-TEA) OK")
        except Exception as e:
            report['resimulate_ok'] = False
            report['resimulate_error'] = repr(e)
            if verbose:
                print(f"  [kubis_wwt] WARNING: post-TEA confirmation "
                      f"resimulate FAILED: {e!r}")
                print("  [kubis_wwt] Splice and TEA rebuild both "
                      "completed, but do not trust downstream MESP "
                      "until this is fixed.")

    try:
        report['ad_cake_mass_kg_per_hr'] = S603.outs[1].F_mass
    except Exception:
        report['ad_cake_mass_kg_per_hr'] = None
    try:
        report['ad_wastewater_discharge_mass_kg_per_hr'] = ad_wastewater_discharge.outs[0].F_mass
    except Exception:
        report['ad_wastewater_discharge_mass_kg_per_hr'] = None
    try:
        report['wwtc_installed_cost_usd'] = WWTC.installed_cost
    except Exception:
        report['wwtc_installed_cost_usd'] = None

    if verbose:
        print(f"  [kubis_wwt] S603 AD cake (anaerobic-only) mass: "
              f"{report['ad_cake_mass_kg_per_hr']:,.1f} kg/hr "
              "(compare to the 6,523.8 kg/hr combined anaerobic+aerobic "
              "figure from before this splice)")
        print(f"  [kubis_wwt] AD_wastewater_discharge mass: "
              f"{report['ad_wastewater_discharge_mass_kg_per_hr']:,.1f} kg/hr")
        print(f"  [kubis_wwt] WWTC installed cost: "
              f"${report['wwtc_installed_cost_usd']:,.0f}")
        print("=" * 60)

    report['applied'] = True
    return report
