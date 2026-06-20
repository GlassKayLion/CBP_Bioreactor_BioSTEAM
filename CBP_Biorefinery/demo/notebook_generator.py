#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
notebook_generator.py
=====================
Builds a self-contained Jupyter notebook (nbformat v4) for offline exploration
of the CBP-ETJ biorefinery demo. The notebook is hydrated with the current
slider values and the most recent session results, decomposition, and Monte
Carlo output so the user can reproduce and extend the analysis against a local
BioSTEAM install.

Public surface:
    build_notebook(parameters, results, mc_results, decomposition) -> bytes
"""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

import notebook_template as tpl

_DEMO_DIR: str = str(Path(__file__).resolve().parent)


def _timestamp_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def build_notebook(
    parameters: Dict[str, Any],
    results: Optional[Dict[str, Any]],
    mc_results: Optional[Dict[str, Any]],
    decomposition: Optional[Dict[str, Any]],
) -> bytes:
    """Assemble the hydrated notebook and return it as UTF-8-encoded JSON.

    The cell count is 13 when no session Monte Carlo is available and 15 when
    mc_results carries embedded samples (two extra cells: a markdown summary and
    a code cell that plots the embedded session distribution).
    """
    params = parameters or {}
    timestamp = _timestamp_iso()

    cells: List[Any] = [
        new_markdown_cell(tpl.title_markdown(timestamp)),
        new_markdown_cell(tpl.setup_markdown()),
        new_code_cell(tpl.imports_code(_DEMO_DIR)),
        new_code_cell(tpl.params_code(params)),
        new_code_cell(tpl.build_and_apply_code()),
        new_code_cell(tpl.simulate_code()),
        new_markdown_cell(tpl.session_results_markdown(results)),
        new_code_cell(tpl.decomposition_code(decomposition)),
        new_markdown_cell(tpl.mc_intro_markdown()),
        new_code_cell(tpl.mc_code()),
        new_code_cell(tpl.mc_plot_code()),
    ]

    if mc_results and mc_results.get("samples"):
        cells.append(new_markdown_cell(tpl.session_mc_markdown(mc_results)))
        cells.append(new_code_cell(tpl.session_mc_code(mc_results)))

    cells.append(new_markdown_cell(tpl.wrapup_markdown()))

    notebook = new_notebook(cells=cells)
    notebook["metadata"] = {
        "kernelspec": {
            "display_name": "Python 3",
            "language": "python",
            "name": "python3",
        },
        "language_info": {"name": "python", "version": "3.9"},
        "cbp_etj_demo": {"generated": timestamp},
    }

    return nbformat.writes(notebook, version=4).encode("utf-8")
