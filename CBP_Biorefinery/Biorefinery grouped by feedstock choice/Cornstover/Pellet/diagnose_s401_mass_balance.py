#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
diagnose_s401_mass_balance.py
==============================

STANDALONE, READ-ONLY diagnostic. Does not modify any existing file.

Purpose
-------
Kay's pellet by-product credit is running ~20% below Kubis's own Scenario
II figure (25,883 kg/hr vs. his 32,300 kg/hr). Static comparison against
Kubis's own workbook (TEA_Economics_6.22.23.xlsm, CAPEX!D81) showed his
own Pressure Filter sizing basis flow is 43,113 kg/hr vs. our S401 output
of 37,759 kg/hr -- a ~14% gap upstream of the pellet train itself, i.e.
BEFORE any pellet-diversion-logic questions. This script builds the same
Kubis-basis biorefinery used by ethanol_only_mesp_cornstover_full_scenario_ii.py
-- but stops right after the initial build_integrated_biorefinery() call
(the same point that script prints "Ethanol MESP before pellet scenario /
Tier A / Tier B" -- S401 is already fully simulated there, so we skip the
pellet/Tier A/Tier B machinery entirely for speed) -- and prints a full,
component-by-component mass balance around S401 (the pressure filter that
produces the lignin wet cake) so we can see exactly which chemical
component(s) are under- or over-represented relative to the original
feedstock, instead of guessing further from documents alone.

Run as a script
----------------
    python diagnose_s401_mass_balance.py

from the same directory as ethanol_only_mesp_cornstover_full_scenario_ii.py
(it reuses that script's own path-bootstrap logic, so it must stay
alongside it).
"""

from __future__ import annotations

import sys
from pathlib import Path


def _find_ancestor_with_file(start: Path, sentinel: str) -> Path:
    current = start.resolve()
    for _ in range(10):
        if (current / sentinel).exists():
            return current
        if current.parent == current:
            break
        current = current.parent
    raise FileNotFoundError(
        f"Could not find a directory containing '{sentinel}' "
        f"while walking up from {start}."
    )


_HERE = Path(__file__).resolve().parent
_CORNSTOVER_DIR = _HERE.parent
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ') / 'ATJ'
_SHARED_MODULES_DIR = _CBP_BIOREFINERY / 'Biorefinery grouped by feedstock choice' / 'Poplar' / 'scenario_ii_implementation'

for _p in reversed((str(_CORNSTOVER_DIR), str(_CBP_BIOREFINERY), str(_ATJ_ROOT),
                    str(_HERE), str(_SHARED_MODULES_DIR))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import biosteam as bst  # noqa: E402

from cbp_etj_biorefinery_cornstover_kubis import (  # noqa: E402
    build_integrated_biorefinery,
)
from scenario_ii_integration_driver_cornstover import (  # noqa: E402
    KUBIS_CEPCI_2019,
    KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
)

MOISTURE_THRESHOLD_KG_HR = 1e-6  # ignore trace/noise-level component masses


def safe_imass(stream, chem):
    try:
        return float(stream.imass[chem])
    except Exception:
        return 0.0


def component_table(streams_by_label):
    """
    streams_by_label: dict[label -> bst.Stream or None]
    Prints one row per chemical that has non-negligible mass in ANY of the
    given streams, one column per stream label, sorted by the mass in the
    first stream (descending).
    """
    all_chems = set()
    for s in streams_by_label.values():
        if s is None:
            continue
        for chem in s.chemicals.IDs:
            if safe_imass(s, chem) > MOISTURE_THRESHOLD_KG_HR:
                all_chems.add(chem)

    first_label = next(iter(streams_by_label))
    rows = []
    for chem in all_chems:
        first_val = safe_imass(streams_by_label[first_label], chem) if streams_by_label[first_label] else 0.0
        rows.append((chem, first_val))
    rows.sort(key=lambda r: -r[1])

    header = f"  {'Component':<18}" + "".join(f"{lbl:>16}" for lbl in streams_by_label)
    print(header)
    print("  " + "-" * (18 + 16 * len(streams_by_label)))
    totals = {lbl: 0.0 for lbl in streams_by_label}
    for chem, _ in rows:
        vals = []
        for lbl, s in streams_by_label.items():
            v = safe_imass(s, chem) if s is not None else 0.0
            vals.append(v)
            totals[lbl] += v
        line = f"  {chem:<18}" + "".join(f"{v:>16,.2f}" for v in vals)
        print(line)
    print("  " + "-" * (18 + 16 * len(streams_by_label)))
    print(f"  {'TOTAL':<18}" + "".join(f"{totals[lbl]:>16,.2f}" for lbl in streams_by_label))
    return totals


def main():
    print("=" * 78)
    print("S401 mass-balance diagnostic (Kubis basis: CEPCI=607.5, "
          "feedstock=$81.37/dry short ton)")
    print("Building via build_integrated_biorefinery() only -- no pellet "
          "scenario, no Tier A/B splices.")
    print("=" * 78)

    baseline_result = build_integrated_biorefinery(
        cepci=KUBIS_CEPCI_2019,
        cornstover_price=KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
        build_etj=False,
    )
    FE = baseline_result['F']

    feed = FE.stream.corn_stover
    S401 = FE.S401

    print(f"\nS401 unit found: {S401!r}")
    print(f"S401.ins  = {[s.ID for s in S401.ins]}")
    print(f"S401.outs = {[s.ID for s in S401.outs]}")

    stillage_in = S401.ins[0]
    recycled_water_in = S401.ins[1] if len(S401.ins) > 1 else None
    retentate = S401.outs[0]   # solid cake
    filtrate = S401.outs[1] if len(S401.outs) > 1 else None

    feed_dry = feed.F_mass - safe_imass(feed, 'Water')
    retentate_dry = retentate.F_mass - safe_imass(retentate, 'Water')
    retentate_moisture_frac = safe_imass(retentate, 'Water') / retentate.F_mass if retentate.F_mass else float('nan')

    print(f"\n--- Top-level flows (kg/hr) ---")
    print(f"  Feedstock (corn_stover) total wet mass : {feed.F_mass:,.2f}")
    print(f"  Feedstock (corn_stover) total DRY mass : {feed_dry:,.2f}")
    print(f"  S401 retentate (cake) total mass        : {retentate.F_mass:,.2f}")
    print(f"  S401 retentate (cake) DRY mass           : {retentate_dry:,.2f}")
    print(f"  S401 retentate moisture fraction         : {retentate_moisture_frac:.4f} "
          f"(NREL/BioSTEAM PressureFilter default target: 0.35)")
    if filtrate is not None:
        print(f"  S401 filtrate total mass                : {filtrate.F_mass:,.2f}")
    print(f"  S401 inlet stillage total mass           : {stillage_in.F_mass:,.2f}")
    if recycled_water_in is not None:
        print(f"  S401 inlet recycled_water total mass     : {recycled_water_in.F_mass:,.2f}")

    mass_in = stillage_in.F_mass + (recycled_water_in.F_mass if recycled_water_in is not None else 0.0)
    mass_out = retentate.F_mass + (filtrate.F_mass if filtrate is not None else 0.0)
    print(f"\n  S401 mass balance check: in={mass_in:,.2f}  out={mass_out:,.2f}  "
          f"gap={100*(mass_in-mass_out)/mass_in if mass_in else float('nan'):.4f}%")

    print(f"\n--- Component breakdown: FEEDSTOCK vs. S401 STILLAGE-IN vs. "
          f"RETENTATE (cake) vs. FILTRATE (kg/hr) ---")
    totals = component_table({
        'feedstock': feed,
        'stillage_in': stillage_in,
        'retentate': retentate,
        'filtrate': filtrate,
    })

    print(f"\n--- Recovery of each FEEDSTOCK component into the retentate "
          f"(cake) ---")
    print("  (For structural/insoluble components -- Lignin, Ash, Protein, "
          "Extract -- this should be close to the ~98% BioSTEAM/NREL default "
          "split. For carbohydrates -- Glucan, Xylan, Arabinan, Galactan, "
          "Mannan -- a LOW recovery fraction here is expected and GOOD: it "
          "means CBP converted it to sugar/ethanol upstream. A recovery "
          "fraction here that's much lower than Kubis's own conversion basis "
          "would imply, though, means our model is converting MORE of the "
          "structural carbohydrate than his does -- which would explain the "
          "smaller cake.)")
    print(f"\n  {'Component':<18}{'Feed (kg/hr)':>16}{'Retentate (kg/hr)':>20}{'Recovery %':>14}")
    print("  " + "-" * 68)
    for chem in feed.chemicals.IDs:
        feed_val = safe_imass(feed, chem)
        if feed_val <= MOISTURE_THRESHOLD_KG_HR or chem == 'Water':
            continue
        ret_val = safe_imass(retentate, chem)
        pct = 100 * ret_val / feed_val if feed_val else float('nan')
        print(f"  {chem:<18}{feed_val:>16,.2f}{ret_val:>20,.2f}{pct:>13.1f}%")

    # Cross-reference against the full-run figure Kay already has, and
    # against Kubis's own CAPEX-sizing basis flow for his pressure filter.
    print(f"\n--- Cross-checks ---")
    print(f"  This diagnostic's S401 retentate total  : {retentate.F_mass:,.2f} kg/hr")
    print(f"  Full-pipeline run's S401 press cake     : 37,759 kg/hr "
          f"(from your last full run -- should match closely if nothing "
          f"between here and there changes this stream)")
    print(f"  Kubis's own Pressure Filter sizing basis: 43,112.93 kg/hr "
          f"(TEA_Economics_6.22.23.xlsm, CAPEX!D81, stream 'SOLIDS (total)')")
    print(f"  Gap vs. Kubis                           : "
          f"{100*(43112.93-retentate.F_mass)/43112.93:.2f}%")

    ethanol_MESP_gal = baseline_result.get('MESP_gal')
    print(f"\n  (For reference, baseline ethanol MESP at this stage, before "
          f"pellet scenario / Tier A / Tier B: "
          f"${ethanol_MESP_gal:.3f}/gal -- should read $1.781/gal, matching "
          f"your last full run's pre-pellet checkpoint, confirming this "
          f"script reproduces the identical system state.)")


if __name__ == '__main__':
    main()
