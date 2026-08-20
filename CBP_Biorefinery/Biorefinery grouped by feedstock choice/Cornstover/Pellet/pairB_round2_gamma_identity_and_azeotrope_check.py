#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pairB_round2_gamma_identity_and_azeotrope_check.py

Pair B, round 2 -- supporting evidence for pairB_round2_feedstage_spacing.py.

Two checks, both against the installed biosteam 2.44.3 / thermosteam:

(1) Confirms the VLE activity-coefficient (Gamma) MODEL AND ITS NUMERIC
    OUTPUT are IDENTICAL between the clean 2-chemical ('Water','Ethanol')
    thermo package used in this round's controlled test and the full
    real-plant chemical set (biorefineries.cellulosic.
    create_cellulosic_ethanol_chemicals(), the same set used to build the
    real biorefinery's thermo elsewhere in this project) -- directly
    testing, and ruling out, the alternative hypothesis that a different
    Gamma model or different Water/Ethanol interaction parameters (not
    just extra chemicals) are what's responsible for the divergence.

(2) Computes the actual bubble-point y-x equilibrium curve at 3.1 atm
    under the SAME Gamma model used by every run in
    pairB_round2_feedstage_spacing.py, to confirm that model itself
    predicts a genuine minimum-boiling azeotrope (max vapor ethanol MOLE
    fraction well below 1.0) -- i.e. that y_top=1.0000 mass fraction
    reported by the split-feed configurations is a violation of this
    exact model, not a legitimate feature of it.

Run
----
    python3 pairB_round2_gamma_identity_and_azeotrope_check.py
"""
from __future__ import annotations
import numpy as np
import biosteam as bst

print("biosteam version:", bst.__version__)
assert bst.__version__ == '2.44.3', "version mismatch -- evidence invalid"


def gamma_check(tag, chemicals):
    bst.settings.set_thermo(chemicals, cache=True)
    thermo = bst.settings.thermo
    chems = thermo.chemicals
    IDs = ('Water', 'Ethanol')
    chem_objs = [chems[i] for i in IDs]
    x = np.array([0.35, 0.65])
    T = 273.15 + 78.0
    gamma_fn = thermo.Gamma(chem_objs)
    gamma = gamma_fn(x, T)
    print(f"{tag}: Gamma class={thermo.Gamma.__name__}, "
          f"gamma(x_Water=0.35, x_Ethanol=0.65, T=78C) = "
          f"[{gamma[0]:.6f}, {gamma[1]:.6f}]")
    return thermo.Gamma, tuple(round(float(g), 6) for g in gamma)


print("=" * 78)
print("(1) Gamma model identity: clean binary chemicals vs. real plant "
      "chemical set")
print("=" * 78)
import biorefineries.cellulosic as cel  # noqa: E402

cls_binary, gamma_binary = gamma_check(
    "BINARY (Water,Ethanol only)", ['Water', 'Ethanol'])
chems_real = cel.create_cellulosic_ethanol_chemicals()
cls_real, gamma_real = gamma_check(
    "REAL cellulosic chemical set (biorefineries.cellulosic)", chems_real)

same_class = (cls_binary is cls_real)
same_values = (gamma_binary == gamma_real)
print(f"\nSame Gamma class: {same_class}")
print(f"Identical numeric gamma values: {same_values}")
print("--> If both True, a different VLE/activity model due to the "
      "larger real chemical set is RULED OUT as the differentiator.")

print()
print("=" * 78)
print("(2) Bubble-point y-x curve at 3.1 atm under the SAME Gamma model "
      "used by pairB_round2_feedstage_spacing.py")
print("=" * 78)
bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)
thermo = bst.settings.thermo
chems = thermo.chemicals
from thermosteam.equilibrium import BubblePoint  # noqa: E402

bp = BubblePoint(chems, thermo=thermo)
P = 3.1 * 101325.0
IDs = [c.ID for c in chems]
i_etoh = IDs.index('Ethanol')
i_water = IDs.index('Water')
xs = np.linspace(0.01, 0.99, 25)
max_y = -1.0
max_y_x = None
print(f"{'x_EtOH(mol)':>12} {'y_EtOH(mol)':>12} {'T(C)':>8}")
for x_etoh in xs:
    x = np.zeros(len(IDs))
    x[i_water] = 1 - x_etoh
    x[i_etoh] = x_etoh
    T, y = bp.solve_Ty(x, P)
    y_etoh = y[i_etoh]
    print(f"{x_etoh:12.3f} {y_etoh:12.4f} {T - 273.15:8.2f}")
    if y_etoh > max_y:
        max_y = y_etoh
        max_y_x = x_etoh

print(f"\nMaximum vapor ethanol MOLE fraction found on this bubble-point "
      f"curve: {max_y:.4f} (at liquid x_EtOH={max_y_x:.3f}); "
      f"this model predicts a minimum-boiling azeotrope near there, not "
      f"y_EtOH -> 1.0.")
print("--> Any converged multi-stage result reporting a top product at "
      "y_top=1.0000 mass fraction ethanol under THIS SAME Gamma model is "
      "therefore inconsistent with this model's own equilibrium physics, "
      "not a legitimate high-reflux/high-stage-count outcome of it.")
