#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_ethanol_2024_kubis_anaerobic_wwt.py  (Kay Glass, 2026-12-14)

2024 ethanol build, Kubis anaerobic-only wastewater treatment (no aerobic digestion), as in Kubis & Lynd 2023.

Thin wrapper around ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost.py with
apply_wwt_splice=True. All build logic stays in that file, so any fix there
applies to both WWT variants. Companion script: run_ethanol_2024_aerobic_wwt.py.

Run each build in its own Python process (the builds refuse a second cost year in
one process):
    python run_ethanol_2024_kubis_anaerobic_wwt.py                 # report + Excel/JSON outputs
    python run_ethanol_2024_kubis_anaerobic_wwt.py --two-feed      # opt-in two-feed rectification column
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost as _base  # noqa: E402

APPLY_WWT_SPLICE = True


def solve(**kwargs):
    """Build and solve; returns the same dict as the base solve function."""
    return _base.solve_ethanol_only_mesp_with_kubis_wwt_fork_2024cost(
        apply_wwt_splice=APPLY_WWT_SPLICE, **kwargs)


def report(**kwargs):
    """Build, solve, print the report and save the outputs (tagged by WWT variant)."""
    return _base.print_kubis_wwt_fork_report_2024cost(
        apply_wwt_splice=APPLY_WWT_SPLICE, **kwargs)


if __name__ == '__main__':
    report(use_two_feed_column='--two-feed' in sys.argv)
