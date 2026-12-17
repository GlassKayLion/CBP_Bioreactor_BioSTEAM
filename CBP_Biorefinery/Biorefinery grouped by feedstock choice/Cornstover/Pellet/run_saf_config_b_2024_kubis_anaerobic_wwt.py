#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_saf_config_b_2024_kubis_anaerobic_wwt.py  (Kay Glass, 2026-12-14)

SAF configuration B (pellet scenario + gas-fired boiler), 2024$, Kubis anaerobic-only wastewater treatment (no aerobic digestion), as in Kubis & Lynd 2023.

Thin wrapper around saf_config_b_2024_kubis_wwt_pellet.py with
apply_wwt_splice=True. All build logic stays in that file, so any fix there
applies to both WWT variants. Companion script: run_saf_config_b_2024_aerobic_wwt.py.

Run each build in its own Python process:
    python run_saf_config_b_2024_kubis_anaerobic_wwt.py                 # report + baseline record + TEA workbook
    python run_saf_config_b_2024_kubis_anaerobic_wwt.py --two-feed      # opt-in two-feed rectification column
    python run_saf_config_b_2024_kubis_anaerobic_wwt.py --lenient       # do not stop on a failed defining step
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import saf_config_b_2024_kubis_wwt_pellet as _base  # noqa: E402

APPLY_WWT_SPLICE = True


def solve(**kwargs):
    """Build and solve; returns the same dict as the base solve function."""
    return _base.solve_saf_mssp_config_b_2024(apply_wwt_splice=APPLY_WWT_SPLICE, **kwargs)


def report(**kwargs):
    """Build, solve, print the report and save the outputs (label tagged by WWT variant)."""
    return _base.print_saf_config_b_report_2024(apply_wwt_splice=APPLY_WWT_SPLICE, **kwargs)


if __name__ == '__main__':
    report(use_two_feed_column='--two-feed' in sys.argv, strict='--lenient' not in sys.argv)
