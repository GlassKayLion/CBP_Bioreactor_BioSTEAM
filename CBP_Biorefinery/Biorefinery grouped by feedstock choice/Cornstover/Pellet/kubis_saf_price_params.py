#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kubis_saf_price_params.py
===========================
Price-uncertainty parameters for the Kubis SAF model (electricity, pellet,
ethanol co-product, RN/RD/H2, ethanol split fraction) -- everything
``load_default_parameters`` either can't cover or needs better bounds than
its generic +/-10% default.
"""

from chaospy import distributions as shape
import biosteam as bst

from parameters import (
    ETHANOL_DENSITY_KGGAL, ETHANOL_PRICE_LB_GAL, ETHANOL_PRICE_UB_GAL,
    SPLIT_LB, SPLIT_UB, RN_PRICE_LB, RN_PRICE_UB, RD_PRICE_LB, RD_PRICE_UB,
    H2_IN_PRICE_LB, H2_IN_PRICE_UB, EQUIP_COST_WIDEN_FACTOR,
)

_PELLET_PRICE_LB, _PELLET_PRICE_MODE, _PELLET_PRICE_UB = 0.050, 0.180, 0.331
_ETH_PRICE_LB_KG = ETHANOL_PRICE_LB_GAL / ETHANOL_DENSITY_KGGAL
_ETH_PRICE_UB_KG = ETHANOL_PRICE_UB_GAL / ETHANOL_DENSITY_KGGAL


def widen_equipment_costs(model, factor=EQUIP_COST_WIDEN_FACTOR):
    """Replace load_default_parameters' auto +/-10% equipment-cost bounds
    with +/-factor, per AACE Class 4 uncertainty (Humbird et al. 2011)."""
    for p in model.parameters:
        if 'base cost' not in str(p.name).lower():
            continue
        try:
            mid = (p.distribution.lower + p.distribution.upper) / 2
        except Exception:
            continue
        p.distribution = shape.Triangle(mid * (1 - factor), mid, mid * (1 + factor))


def add_price_parameters(model, FE, pellet_bagged, ethanol_product, splitter):
    """Register electricity, pellet, ethanol co-product, RN/RD/H2 price,
    and ethanol split fraction. Assumes their auto-registered
    load_default_parameters counterparts have already been purged."""
    baseline_elec = bst.settings.electricity_price

    @model.parameter(name='Electricity price', units='USD/kWh',
                      distribution=shape.Triangle(0.0641, baseline_elec, 0.1798),
                      baseline=baseline_elec)
    def set_electricity_price(price):
        bst.settings.electricity_price = price

    @model.parameter(name='Pellet price', element=pellet_bagged, units='USD/kg',
                      distribution=shape.Triangle(_PELLET_PRICE_LB, _PELLET_PRICE_MODE, _PELLET_PRICE_UB),
                      baseline=pellet_bagged.price)
    def set_pellet_price(price):
        pellet_bagged.price = price

    # Gate on the same condition as the split parameter below: when
    # ethanol_split leaves ethanol_product at (or near) zero flow -- e.g.
    # this model's default ethanol_split=1.0 -- an isolated price parameter
    # on it is inert (moves no metric) and just burns an LHS dimension for
    # nothing. Only register it when the direct-sale split is actually in
    # the non-negligible range.
    etoh_idx = splitter.chemicals.index('Ethanol')
    baseline_split = float(splitter.split[etoh_idx])
    if SPLIT_LB < baseline_split < SPLIT_UB:
        @model.parameter(name='Ethanol co-product price', element=ethanol_product,
                          kind='isolated', units='USD/kg',
                          distribution=shape.Uniform(_ETH_PRICE_LB_KG, _ETH_PRICE_UB_KG),
                          baseline=ethanol_product.price)
        def set_ethanol_price(price):
            ethanol_product.price = price

    for stream, lb, ub in ((FE.stream.RN, RN_PRICE_LB, RN_PRICE_UB),
                            (FE.stream.RD, RD_PRICE_LB, RD_PRICE_UB),
                            (FE.stream.Hydrogen_In, H2_IN_PRICE_LB, H2_IN_PRICE_UB)):
        @model.parameter(element=stream, kind='isolated', units='USD/kg',
                          distribution=shape.Uniform(lb, ub), baseline=stream.price)
        def set_stream_price(price, _s=stream):
            _s.price = price

    if SPLIT_LB < baseline_split < SPLIT_UB:
        @model.parameter(element=splitter, kind='coupled', units='fraction',
                          distribution=shape.Triangle(SPLIT_LB, baseline_split, SPLIT_UB))
        def set_ethanol_split(split_fraction, _s=splitter):
            _s.split[:] = split_fraction
