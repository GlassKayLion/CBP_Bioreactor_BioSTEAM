#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
compare_wwt_json_summaries.py
==============================
Prints a side-by-side comparison of the two ``wwt_effect_summary_*.json``
files ``ethanol_only_mesp_cornstover_kubis_wwt_fork.py`` saves (one per
scenario: 'control' = full NREL WWT train, 'fork' = Kubis anaerobic-only
WWT splice), plus each scenario's gap to Kubis & Lynd (2023)'s own
reported Scenario II MESP.

WHY THIS IS A SEPARATE SCRIPT, NOT A "RUN BOTH IN ONE PROCESS" FEATURE
------------------------------------------------------------------------
Running both scenarios back-to-back in a single Python process was
considered and REJECTED after checking the actual code: this codebase's
``Cellulosic_Ethanol_BioSTEAM.Biorefinery.__new__`` (biorefinery_t.py)
keys a CLASS-LEVEL cache by ``(name, include_blowdown_recycle)`` and
returns the SAME cached instance -- same flowsheet, same units, same
already-mutated state from whichever run happened first -- on a second
call with the same name in the same process. A same-process "run both"
feature would therefore silently make the "control" and "fork" runs NOT
independent, corrupting exactly the comparison it's meant to produce.
The safe pattern (confirmed working: this is exactly how the $1.513/gal
vs $1.436/gal comparison in this audit was actually obtained) is two
SEPARATE ``python3`` process invocations, each starting a fresh
interpreter -- this script just reads what those two runs already saved
to disk, with no BioSTEAM import and no risk of that caching issue.

USAGE
-----
::

    python ethanol_only_mesp_cornstover_kubis_wwt_fork.py --no-wwt-splice
    python ethanol_only_mesp_cornstover_kubis_wwt_fork.py
    python compare_wwt_json_summaries.py

(same order Kay already ran manually; this script just formats what both
runs already wrote to Output/corn_stover_kubis_2019_wwt_fork/).
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL = 1.34
# See ethanol_only_mesp_cornstover_kubis_wwt_fork.py's own copy of this
# constant for the full sourcing citation (KUBIS_AUDIT_HANDOFF.md /
# HANDOFF_two_feed_rectification_column.md, both citing
# corn_stover_validation_whitepaper.docx).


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


def compare(output_dir=None):
    if output_dir is None:
        _here = Path(__file__).resolve().parent
        _cbp_biorefinery = _find_ancestor_with_file(_here, 'cbp_reactor.py')
        output_dir = _cbp_biorefinery / 'Output' / 'corn_stover_kubis_2019_wwt_fork'
    output_dir = Path(output_dir)

    control_path = output_dir / 'wwt_effect_summary_control.json'
    fork_path = output_dir / 'wwt_effect_summary_fork.json'

    missing = [p for p in (control_path, fork_path) if not p.exists()]
    if missing:
        names = ', '.join(str(p) for p in missing)
        print(f"Missing summary file(s): {names}")
        print("Run both of these first (order doesn't matter), then re-run this script:")
        print("  python ethanol_only_mesp_cornstover_kubis_wwt_fork.py --no-wwt-splice")
        print("  python ethanol_only_mesp_cornstover_kubis_wwt_fork.py")
        return None

    control = json.loads(control_path.read_text())
    fork = json.loads(fork_path.read_text())

    print('\n' + '=' * 74)
    print('SIDE-BY-SIDE: full NREL WWT (control) vs. Kubis anaerobic-only WWT fork')
    print('=' * 74)
    rows = [
        ('MESP', control['mesp_usd_gal'], fork['mesp_usd_gal'], '$/gal', 4),
        ('Pellet by-product credit', control['pellet_credit_usd_gal'], fork['pellet_credit_usd_gal'], '$/gal', 4),
        ('Caustic feed', control['caustic_usd_gal'], fork['caustic_usd_gal'], '$/gal', 4),
        ('Process/RO makeup water', control['makeup_water_usd_gal'], fork['makeup_water_usd_gal'], '$/gal', 4),
        ('Electricity (net)', control['electricity_usd_gal'], fork['electricity_usd_gal'], '$/gal', 4),
        ('Other utilities (residual)', control['other_utility_usd_gal'], fork['other_utility_usd_gal'], '$/gal', 4),
        ('TCI', control['tci_usd'], fork['tci_usd'], '$', 0),
    ]
    for name, before, after, unit, ndec in rows:
        delta = after - before
        if unit == '$/gal':
            print(f"  {name:<30} {before:>10.{ndec}f}  ->  {after:>10.{ndec}f}   "
                  f"(delta {delta:+.{ndec}f} {unit})")
        else:
            print(f"  {name:<30} {before:>16,.0f}  ->  {after:>16,.0f}   "
                  f"(delta {delta:+,.0f} {unit})")

    print('-' * 74)
    print("COMPARISON TO KUBIS'S OWN REPORTED SCENARIO II MESP "
          f"(${KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL:.2f}/gal -- see "
          "this script's module docstring for sourcing)")
    for name, summary in (('Full NREL WWT (control)', control),
                           ('Kubis WWT fork', fork)):
        mesp = summary['mesp_usd_gal']
        gap_abs = mesp - KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL
        gap_pct = gap_abs / KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL * 100
        print(f"  {name:<26}: ${mesp:.3f}/gal  vs Kubis "
              f"${KUBIS_SCENARIO_II_REPORTED_MESP_USD_PER_GAL:.2f}/gal  "
              f"-> {gap_abs:+.3f}/gal ({gap_pct:+.1f}%)")
    print('=' * 74)
    return {'control': control, 'fork': fork}


if __name__ == '__main__':
    compare()
