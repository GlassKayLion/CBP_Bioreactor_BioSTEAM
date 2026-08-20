#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
find_project_files.py
=======================

Inventory script -- finds where every file this project's scripts import
actually lives after the repo reorganization, so path bootstraps can be
rewritten against the real layout instead of guessed at.

Searches UPWARD from wherever it's run to find the repo root, then walks
everything under it looking for the specific files the CBP corn stover
Scenario II pipeline depends on. Reports duplicates prominently, since
duplicate copies on sys.path are what caused several silent stale-module
bugs earlier in this project.

Read-only. Touches nothing, imports none of the project code (so it
can't fail on the same broken imports it's meant to diagnose).

Usage
------
::

    python3 find_project_files.py

Run it from anywhere inside the repo -- typically the Pellet directory.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from collections import defaultdict


# Files the pipeline actually imports or loads, grouped by role.
TARGETS = {
    "Top-level drivers": [
        "ethanol_only_mesp_cornstover_full_scenario_ii.py",
        "ethanol_only_mesp_cornstover.py",
        "ethanol_only_uncertainty_cornstover.py",
    ],
    "Core build / biorefinery": [
        "cbp_etj_biorefinery_cornstover_kubis.py",
        "cbp_etj_biorefinery_cornstover.py",
        "CBP_Modified_Biorefinery.py",
        "cbp_reactor.py",
    ],
    "Scenario II implementation": [
        "scenario_ii_integration_driver_cornstover.py",
        "scenario_ii_integration_driver.py",
        "scenario_ii_resim_fix.py",
        "tier_b_live_splice_cornstover.py",
        "tier_b_ethanol_audit.py",
    ],
    "Columns / unit models": [
        "rectification_column_binarydistillation_adapter.py",
        "rectification_column.py",
        "beer_stripper_column.py",
        "co2_scrubber_flash_train.py",
        "clean_steam_generator.py",
        "pasteurization_feed_pump.py",
        "pasteurization_steam_heater.py",
        "feedwater_preheater.py",
        "steam_recovery_compressor.py",
    ],
    "Pellet scenario": [
        "pellet_scenario_poplar.py",
        "pellet_train.py",
    ],
    "Parameters / shared": [
        "parameters.py",
        "Hafi Parameters.xlsx",
    ],
    "GSA (the import that broke)": [
        "gsa.py",
        "gsa_saf_hafi.py",
    ],
    "Diagnostics built this session": [
        "two_feed_diagnostic.py",
        "check_reflux_boilup_consistency.py",
        "check_natural_gas_wiring.py",
        "check_reflux.py",
        "run_consistency_sweep.sh",
    ],
}

# Directories not worth walking.
SKIP_DIRS = {
    '.git', '__pycache__', '.ipynb_checkpoints', 'node_modules',
    '.venv', 'venv', '.mypy_cache', '.pytest_cache', '.DS_Store',
}


def find_repo_root(start: Path) -> Path:
    """Walk up looking for the repo root. Falls back to a sensible
    ancestor if no marker is found, rather than failing outright."""
    markers = ('.git', 'Code_In_Development')
    cur = start.resolve()
    for _ in range(15):
        for m in markers:
            if (cur / m).exists():
                return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    # Fallback: go up a few levels from here and search broadly.
    fallback = start.resolve()
    for _ in range(5):
        if fallback.parent == fallback:
            break
        fallback = fallback.parent
    return fallback


def walk_repo(root: Path):
    """Yield every file under root, skipping noise directories."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS
                       and not d.startswith('.')]
        for fn in filenames:
            yield Path(dirpath) / fn


def main():
    here = Path.cwd()
    root = find_repo_root(here)

    print("=" * 78)
    print("PROJECT FILE INVENTORY")
    print("=" * 78)
    print(f"  Running from : {here}")
    print(f"  Repo root    : {root}")
    print()
    print("  Walking the tree (this may take a few seconds)...")

    all_targets = {name for group in TARGETS.values() for name in group}
    found = defaultdict(list)
    total_files = 0

    for path in walk_repo(root):
        total_files += 1
        if path.name in all_targets:
            found[path.name].append(path)

    print(f"  Scanned {total_files:,} files.")
    print()

    # --- Report by group ---
    missing_all = []
    duplicates = []

    for group, names in TARGETS.items():
        print("=" * 78)
        print(group.upper())
        print("=" * 78)
        for name in names:
            hits = found.get(name, [])
            if not hits:
                print(f"  [MISSING]  {name}")
                missing_all.append(name)
            elif len(hits) == 1:
                try:
                    rel = hits[0].relative_to(root)
                except ValueError:
                    rel = hits[0]
                print(f"  [ok]       {name}")
                print(f"             -> {rel}")
            else:
                print(f"  [{len(hits)} COPIES] {name}   <-- duplicates on disk")
                duplicates.append((name, hits))
                for h in hits:
                    try:
                        rel = h.relative_to(root)
                    except ValueError:
                        rel = h
                    mtime = h.stat().st_mtime
                    import datetime
                    ts = datetime.datetime.fromtimestamp(mtime).strftime('%Y-%m-%d %H:%M')
                    print(f"             -> {rel}   (modified {ts})")
        print()

    # --- Directories that matter for sys.path ---
    print("=" * 78)
    print("UNIQUE DIRECTORIES CONTAINING PROJECT FILES")
    print("(these are what a path bootstrap needs to cover)")
    print("=" * 78)
    dirs = sorted({p.parent for hits in found.values() for p in hits})
    for d in dirs:
        try:
            rel = d.relative_to(root)
        except ValueError:
            rel = d
        n = sum(1 for hits in found.values() for p in hits if p.parent == d)
        print(f"  ({n:>2} file{'s' if n != 1 else ' '})  {rel}")
    print()

    # --- Ready-to-paste bootstrap ---
    print("=" * 78)
    print("SUGGESTED sys.path BOOTSTRAP (absolute paths, paste-ready)")
    print("=" * 78)
    print("import sys")
    print("for _p in (")
    for d in dirs:
        print(f"    r{str(d)!r},")
    print("):")
    print("    if _p not in sys.path:")
    print("        sys.path.insert(0, _p)")
    print()

    # --- Summary of problems ---
    print("=" * 78)
    print("SUMMARY")
    print("=" * 78)
    if duplicates:
        print(f"  {len(duplicates)} file(s) exist in MORE THAN ONE location.")
        print("  This is worth attention: duplicate copies on sys.path caused")
        print("  several silent stale-module bugs earlier in this project (a")
        print("  fix edited in one copy while Python imported the other).")
        for name, hits in duplicates:
            print(f"    - {name}  ({len(hits)} copies)")
        print()
    if missing_all:
        print(f"  {len(missing_all)} expected file(s) NOT FOUND anywhere under the repo root:")
        for name in missing_all:
            print(f"    - {name}")
        print("  (Some may be legitimately absent -- e.g. files from the Poplar")
        print("  side, or diagnostics not yet copied over. Check gsa.py though:")
        print("  CBP_Modified_Biorefinery.py imports it unconditionally at module")
        print("  level, so the pipeline cannot run without it on sys.path.)")
        print()
    if not duplicates and not missing_all:
        print("  No duplicates, nothing missing. Layout looks clean.")


if __name__ == '__main__':
    main()
