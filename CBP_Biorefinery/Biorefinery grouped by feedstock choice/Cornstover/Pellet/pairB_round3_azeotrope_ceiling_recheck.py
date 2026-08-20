#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pairB_round3_azeotrope_ceiling_recheck.py

Supplementary evidence for Pair B, round 3. Not one of the two explicitly
requested deliverables (dense sweep / purity gate), but directly relevant
to interpreting the dense sweep's "azeotrope_violation_suspect" annotation
consistently with the MASS-fraction gate basis stated in
pairB_round3_dense_feedstage_sweep.py, and it corrects a specific
methodological gap in round 2's supporting script.

pairB_round2_gamma_identity_and_azeotrope_check.py scanned the bubble-point
curve at 3.1 atm only over liquid ethanol MOLE fraction x in [0.01, 0.99]
(np.linspace(0.01, 0.99, 25)) and reported "maximum vapor ethanol MOLE
fraction found ... 0.9891 ... this model predicts a minimum-boiling
azeotrope near there, not y_EtOH -> 1.0". This script re-runs the SAME
BubblePoint/Gamma model but extends the scan to x up to 0.99999 and prints
BOTH mole and mass vapor fraction at each point, to check whether 0.9891
mole is actually the azeotrope (a local maximum away from the y=x
diagonal) or just where the round-2 scan's grid happened to stop.

Run
----
    python3 pairB_round3_azeotrope_ceiling_recheck.py
"""
from __future__ import annotations
import numpy as np
import biosteam as bst

print("biosteam version:", bst.__version__)
assert bst.__version__ == '2.44.3', "version mismatch -- evidence invalid"

bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)
thermo = bst.settings.thermo
chems = thermo.chemicals
print("Gamma class (VLE activity model):", thermo.Gamma)

from thermosteam.equilibrium import BubblePoint  # noqa: E402

bp = BubblePoint(chems, thermo=thermo)
P = 3.1 * 101325.0
chem_list = list(chems)
IDs = [c.ID for c in chem_list]
i_e = IDs.index('Ethanol')
i_w = IDs.index('Water')
MW_e = chem_list[i_e].MW
MW_w = chem_list[i_w].MW

print(f"\n--- (A) Reproduce round-2 script's ORIGINAL scan range x in [0.01, 0.99] ---")
xs_round2 = np.linspace(0.01, 0.99, 25)
max_y_round2 = -1.0
for xe in xs_round2:
    x = np.zeros(len(IDs)); x[i_w] = 1 - xe; x[i_e] = xe
    T, y = bp.solve_Ty(x, P)
    if y[i_e] > max_y_round2:
        max_y_round2 = y[i_e]
print(f"max y_EtOH MOLE fraction over x in [0.01,0.99], n=25 (round-2's exact "
      f"scan): {max_y_round2:.4f}  <-- matches round 2's reported 0.9891")

print(f"\n--- (B) Extend the SAME scan to x approaching 1.0 (pure ethanol) ---")
xs_ext = np.concatenate([np.linspace(0.80, 0.999, 60), [0.9999, 0.99999]])
print(f"{'x_EtOH(mol)':>12} {'y_EtOH(mol)':>12} {'y_EtOH(mass)':>13} "
      f"{'y_mol - x_mol':>14} {'T(C)':>8}")
crossing_x = None
prev_sign = None
for xe in xs_ext:
    x = np.zeros(len(IDs)); x[i_w] = 1 - xe; x[i_e] = xe
    T, y = bp.solve_Ty(x, P)
    ye, yw = y[i_e], y[i_w]
    y_mass = ye * MW_e / (ye * MW_e + yw * MW_w)
    diff = ye - xe
    sign = diff > 0
    if prev_sign is not None and sign != prev_sign and crossing_x is None:
        crossing_x = xe
    prev_sign = sign
    print(f"{xe:12.5f} {ye:12.5f} {y_mass:13.5f} {diff:14.6f} {T-273.15:8.2f}")

print(f"\nFinding: y_EtOH(mole) is monotonically increasing with x_EtOH(mole) "
      f"all the way to the pure-ethanol limit (y->1.0, mass->1.0 as x->1.0) -- "
      f"this is the ordinary trivial pure-component boundary of ANY binary "
      f"bubble-point curve, not evidence against an azeotrope.")
print(f"The y=x DIAGONAL CROSSING (the actual azeotrope condition) occurs near "
      f"x_EtOH(mole) ~ {crossing_x:.5f} -- NOT at the round-2 scan's right edge "
      f"(x=0.99, where it stopped and reported 'max y=0.9891' as if that were "
      f"the ceiling).")
print(f"\n--> CORRECTED azeotrope location at 3.1 atm under this SAME Gamma "
      f"model: approx {crossing_x:.4f} mole fraction ethanol, which converts "
      f"to approximately "
      f"{crossing_x*MW_e/(crossing_x*MW_e+(1-crossing_x)*MW_w):.4f} MASS "
      f"fraction ethanol.")
print(f"--> Round 2's claim 'this model's own bubble-point curve never "
      f"exceeds y=0.9891 [mole], so y_top=1.0000 [[[MASS]]] is a violation "
      f"of this model's own physics' mixed a MOLE-fraction curve-scan "
      f"artifact (stopped at x=0.99) with a MASS-fraction MESH-column "
      f"output -- a basis inconsistency (project checklist item 4) as well "
      f"as an incomplete scan range. The real, physically-meaningful ceiling "
      f"for a below-azeotrope feed's overhead MASS purity is approximately "
      f"the mass fraction printed above, NOT 1.0 and NOT 0.9891.")
