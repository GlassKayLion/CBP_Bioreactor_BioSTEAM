#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kubis_saf_reaction_params.py
==============================
Reaction-conversion uncertainty for the Kubis SAF model: CBP fermentation/
solubilization (R337) and ETJ dehydration/oligomerization (R201/R202), plus
their catalyst prices. None of this is covered by load_default_parameters,
which only scans @cost-decorated units' cost_items.
"""

from collections import defaultdict
from chaospy import distributions as shape

from parameters import UNCERTAINTY_LB_MULT, UNCERTAINTY_UB_MULT


def _normalize_conversions(parallel_rxn, cap=0.999):
    # Independently-perturbed reactions sharing a reactant can sum past
    # 100% conversion; rescale each group back onto the feasible simplex.
    by_reactant = defaultdict(list)
    for r in parallel_rxn:
        by_reactant[r.reactant].append(r)
    for rxns in by_reactant.values():
        total = sum(r.X for r in rxns)
        if total > cap:
            scale = cap / total
            for r in rxns:
                r.X *= scale


def add_reaction_parameters(model, FE):
    """Register R337/R201/R202 conversions and their catalyst prices, plus
    the renormalization specs that keep coupled reactions physically valid."""
    for rxn_group in (FE.R337.fermentation, FE.R337.solubilization):
        for k in rxn_group:
            lb, ub = k.X * UNCERTAINTY_LB_MULT, min(1.0, k.X * UNCERTAINTY_UB_MULT)

            @model.parameter(element=k.to_df()["Stoichiometry (by mol)"][0],
                              kind='coupled', distribution=shape.Triangle(lb, k.X, ub))
            def set_conversion(X, _rxn=k):
                _rxn.X = X

    _r201 = FE.R201.reaction
    lb, ub = _r201.X * UNCERTAINTY_LB_MULT, min(0.999, _r201.X * UNCERTAINTY_UB_MULT)

    @model.parameter(element='Dehydration (R201)', kind='coupled',
                      distribution=shape.Triangle(lb, _r201.X, ub))
    def set_dehydration(X, _rxn=_r201):
        _rxn.X = X

    for rxn in FE.R202.reaction:
        lb, ub = rxn.X * UNCERTAINTY_LB_MULT, min(0.999, rxn.X * UNCERTAINTY_UB_MULT)

        # rxn.reactant is 'Ethylene' for all four oligomerization reactions
        # (they compete for the same Ethylene pool -- see _normalize_conversions
        # above), so using it alone here would register all four parameters
        # under the identical element label 'Oligomerization Ethylene (R202)',
        # making them indistinguishable in model.parameters / the Spearman
        # ranking. Parse the product out of the stoichiometry string instead --
        # same fix gsa_saf_hafi.py already uses for this exact reaction set.
        _product_label = str(rxn).split('->')[1].strip().split(',')[0].strip()

        @model.parameter(element=f'Oligomerization {_product_label} (R202)', kind='coupled',
                          distribution=shape.Triangle(lb, rxn.X, ub))
        def set_olig(X, _rxn=rxn):
            _rxn.X = X

    for reactor, label in ((FE.R201, 'Dehydration catalyst'),
                            (FE.R202, 'Oligomerization catalyst'),
                            (FE.R203, 'Hydrogenation catalyst')):
        cp0 = float(reactor.catalyst_price)

        @model.parameter(element=label, kind='isolated', units='USD/kg',
                          distribution=shape.Triangle(cp0 * UNCERTAINTY_LB_MULT, cp0, cp0 * UNCERTAINTY_UB_MULT))
        def set_catalyst_price(price, _r=reactor):
            _r.catalyst_price = price

    # Renormalization specs must run BEFORE each reactor's _run() so Morris/
    # LHS-perturbed conversions never exceed 100% of the shared reactant.
    for reactor, groups in ((FE.R337, (FE.R337.fermentation, FE.R337.solubilization)),
                             (FE.R202, (FE.R202.reaction,))):
        reactor.specifications = [s for s in reactor.specifications
                                   if not getattr(s, '__name__', '').startswith('_renorm')]
        reactor.run_after_specifications = False

        @reactor.add_specification(run=False)
        def _renorm(_groups=groups):
            for g in _groups:
                _normalize_conversions(g)
