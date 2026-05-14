# CBP + ETJ Morris Sensitivity Analysis — Session Notes (2026-05-14)

## Overview

Debugged and fully validated the Morris OAT (One-At-A-Time) sensitivity analysis
pipeline for the integrated CBP corn-stover ethanol + ETJ (ethanol-to-jet / SAF)
biorefinery model built in BioSTEAM.

**Baseline result**: MSSP = $6.327/gal SAF, IRR = 10.00%, 11.337 MM gal/yr SAF production.

---

## Files Modified

| File | Changes |
|---|---|
| `Cornstover/morris_only.py` | Splitter fix, WWT_sys fallback, num_iterations restored to 100 |
| `CBP_Biorefinery/gsa_saf.py` | `defaultdict` import, normalization helper, R337 spec, setter fix, k_plus_1 fix |
| `Cornstover/CBP_Modified_Biorefinery.py` | Commented out `save_report()` (graphviz not on PATH) |

---

## Bugs Fixed

### Bug 1 — Splitter used dict-style split (only Ethanol split; all other components zeroed)

**File**: `morris_only.py`

**Problem**: `split = {'Ethanol': 1.0 - ethanol_split}` only splits Ethanol;
every other chemical defaults to 0, sending them all to the wrong outlet.

**Fix**: Use scalar split so all components route proportionally:
```python
splitter = bst.units.Splitter(
    'Splitter_ETJ',
    ins  = FE.stream.ethanol,
    outs = ('ethanol_product', 'etj_feed'),
    split = 1.0 - ethanol_split,
)
```

---

### Bug 2 — Dead fallback crash in WWT_sys lookup

**File**: `morris_only.py`

**Problem**: Code assumed `cbp_sys.find_system(FE.R602)` would always succeed;
it raises `ValueError` or `AttributeError` if R602 is not in the system,
crashing the entire run.

**Fix**: Safe try/except with `None` sentinel:
```python
WWT_sys = None
try:
    WWT_sys = cbp_sys.find_system(FE.R602)
except (ValueError, AttributeError):
    pass
if WWT_sys is not None:
    WWT_sys.set_tolerance(method='fixed-point', maxiter=1000, mol=10)
```

---

### Bug 3 — Morris parameter setter wrote only one chemical

**File**: `gsa_saf.py`

**Problem**: `set_ethanol_split` assigned `_s.split = split_fraction`, which
replaces the split array with a scalar and only affects the Ethanol index on
the next `_run()`. BioSTEAM internally needs the full array updated.

**Fix**: Write to the existing array in-place:
```python
def set_ethanol_split(split_fraction, _s=splitter):
    _s.split[:] = split_fraction
```

---

### Bug 4 — InfeasibleRegion during Morris sampling (Xylan conversion > 100%)

**File**: `gsa_saf.py`

**Problem**: R337 has three parallel solubilization reactions that all consume
Xylan (baseline X: 0.88, 0.024, 0.05 → sum = 0.954). Morris ±10%
perturbations pushed the sum above 1.0, triggering
`thermosteam.exceptions.InfeasibleRegion`.

**Important domain note**: In thermosteam `ParallelReaction`, `X` is the
*fraction of reactant consumed*, not a stoichiometric extent. The 3-Xylose
stoichiometry (`3 Xylose → 5 Ethanol`) does not affect this constraint — the
cap-on-sum rule still applies per reactant.

**Fix**: Added a normalization helper and a pre-`_run()` specification on R337:

```python
# Module level in gsa_saf.py
from collections import defaultdict

def _normalize_conversions(parallel_rxn, cap=0.999):
    by_reactant = defaultdict(list)
    for r in parallel_rxn:
        by_reactant[r.reactant].append(r)
    for reactant, rxns in by_reactant.items():
        total = sum(r.X for r in rxns)
        if total > cap:
            scale = cap / total
            for r in rxns:
                r.X *= scale
```

```python
# Registered on R337, fires BEFORE _run()
R337 = F.unit.R337
R337.run_after_specifications = False

@R337.add_specification(run=False)
def _renormalize_R337_conversions(_R337=R337):
    _normalize_conversions(_R337.solubilization)
    _normalize_conversions(_R337.fermentation)
```

**Result**: 6/6 trajectories valid, 0 dropped.

---

### Bug 5 — SALib reshape error (`cannot reshape array of size 567 into shape (4,141)`)

**File**: `gsa_saf.py`

**Problem**: The trajectory block size `k_plus_1` was computed as
`problem['num_vars'] + 1 = 189`. However, the problem dict contains a `groups`
key with **114 unique groups** across 188 named parameters. SALib Morris uses
`num_unique_groups + 1 = 115` as the actual block size when sampling with
groups.

With the wrong `k_plus_1 = 189`:
- `n_traj = 690 // 189 = 3` (123 samples orphaned)
- Y passed to SALib had 567 items
- SALib's analyze computed `num_trajectories = int(567 / 115) = 4`, then
  `trajectory_size = int(567 / 4) = 141`, and tried `reshape(4, 141)` → 564 ≠ 567

**Fix**: Infer `k_plus_1` directly from what SALib generated, regardless of
whether groups are present:
```python
k_plus_1 = samples.shape[0] // num_iterations   # 690 // 6 = 115
```

With Y = 690 items, SALib gets `690 / 115 = 6` exactly → no reshape error.

---

### Incidental — `save_report()` crash (graphviz not on PATH)

**File**: `Cornstover/CBP_Modified_Biorefinery.py` line 311

**Problem**: `teA.save_report(...)` calls `os.remove("flowsheet.png")` after
trying to generate it with the `dot` binary. Since graphviz executables are not
on the system PATH, the PNG is never created and `os.remove` raises
`FileNotFoundError`.

**Fix**: Commented out the `save_report` call for now. Restore once graphviz
is installed (`conda install -c conda-forge graphviz`).

---

## Final State

- `num_iterations = 100` (restored for production run)
- All 6 debug trajectories passed: 6/6 valid
- Morris mu\*/sigma plot saved to `Output/CBP_ETJ/Morris_mustar_sigma_CBP_ETJ_0.png`
- No errors, exit code 0

To launch the full production Morris run (100 trajectories × 115 block size = 11,500 model evaluations per scale):
```bash
cd "Biorefinery grouped by feedstock choice/Cornstover"
conda run -n py39 python morris_only.py
```
