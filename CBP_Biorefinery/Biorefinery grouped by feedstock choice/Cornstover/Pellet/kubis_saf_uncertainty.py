#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kubis_saf_uncertainty.py
==========================
Ties together the Kubis SAF biorefinery build, the price/reaction
uncertainty parameters, and the MSSP/IRR/payback/production metrics into a
bst.Model, then runs the LHS Monte Carlo uncertainty analysis.
"""

from pathlib import Path

import biosteam as bst
import pandas as pd

from kubis_saf_biorefinery import build_kubis_saf_biorefinery
from kubis_saf_price_params import add_price_parameters, widen_equipment_costs
from kubis_saf_reaction_params import add_reaction_parameters
from parameters import SAF_DENSITY_KGGAL, OPERATING_HOURS, LHS_N_SAMPLES


def build_model(pellet_price: float = None):
    """Build the Kubis SAF biorefinery once and wrap it in a bst.Model."""
    kwargs = {'pellet_price': pellet_price} if pellet_price else {}
    baseline_result = build_kubis_saf_biorefinery(**kwargs)
    pellet_result = baseline_result['pellet_result']
    FE = pellet_result['F']
    tea = pellet_result['tea']
    SAF_stream = FE.stream.SAF
    ethanol_product = FE.stream.ethanol_product
    pellet_bagged = pellet_result['pellet_streams']['pellet_bagged']
    splitter = FE.unit.Splitter_ETJ

    model = bst.Model(tea.system)
    model.load_default_parameters(FE.stream.corn_stover, operating_days=False)

    # SAF/ethanol are solved metric targets; pellet/electricity get
    # better-sourced bounds below -- purge their auto +/-10% params first.
    _purge = {'SAF', 'ethanol_product', 'pellet_bagged'}
    model._parameters = [
        p for p in model._parameters
        if not (hasattr(p.element, 'ID') and p.element.ID in _purge)
        and not (isinstance(p.element, str) and p.element == 'Electricity')
    ]

    add_price_parameters(model, FE, pellet_bagged, ethanol_product, splitter)
    add_reaction_parameters(model, FE)
    widen_equipment_costs(model)

    # MSSP must be solved before IRR: solve_price() sets SAF_stream.price
    # as a side effect, which solve_IRR() then reports the break-even IRR for.
    @model.metric(name='Minimum SAF selling price', units='USD/gal')
    def get_MSSP():
        price_kg = tea.solve_price(SAF_stream)
        SAF_stream.price = price_kg
        return price_kg * SAF_DENSITY_KGGAL

    @model.metric(name='Internal rate of return', units='%')
    def get_IRR():
        return tea.solve_IRR()

    @model.metric(name='Payback period', units='yr')
    def get_payback():
        return tea.TCI / (tea.sales - tea.AOC)

    @model.metric(name='SAF production', units='MM Gal/yr')
    def get_SAF_production():
        return SAF_stream.F_mass / SAF_DENSITY_KGGAL * OPERATING_HOURS / 1e6

    return model, baseline_result


def run_uncertainty_analysis(N_samples: int = LHS_N_SAMPLES, rule: str = 'L',
                              pellet_price: float = None,
                              output_dir='Output/corn_stover_kubis_saf'):
    """Sample, evaluate, and save the Kubis SAF Monte Carlo uncertainty run."""
    model, baseline_result = build_model(pellet_price=pellet_price)

    samples = model.sample(N=N_samples, rule=rule)
    model.load_samples(samples)

    # BioSTEAM 2.44.3's evaluate() always builds a ConvergenceModel whose
    # load_responses() breaks on this system's recycle-loop reconfiguration
    # (see ethanol_only_uncertainty_cornstover.py for the root cause); stub
    # it to a no-op for the run, restoring it unconditionally after.
    from biosteam.evaluation._prediction import ConvergenceModel as _CM
    _orig_load_responses = _CM.load_responses

    def _stub(self):
        self.responses = set()
        self.data = {'samples': [], 'actual': {}, 'predicted': {}}
    _CM.load_responses = _stub
    try:
        model.evaluate(notify=500)
    finally:
        _CM.load_responses = _orig_load_responses

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    model.table.to_excel(str(out / 'kubis_saf_UA_model_table.xlsx'))
    model.table.describe().to_excel(str(out / 'kubis_saf_UA_description.xlsx'))

    df_rho, df_p = model.spearman_r(filter='omit nan')
    with pd.ExcelWriter(str(out / 'kubis_saf_UA_spearman.xlsx')) as writer:
        df_rho.to_excel(writer, sheet_name='Spearman rho')
        df_p.to_excel(writer, sheet_name='Spearman p-value')

    print(f"Saved {N_samples}-sample model table + Spearman ranking to {out}/")
    return {'model': model, 'baseline_result': baseline_result, 'table': model.table,
            'spearman_rho': df_rho, 'spearman_p': df_p}


if __name__ == '__main__':
    run_uncertainty_analysis()
