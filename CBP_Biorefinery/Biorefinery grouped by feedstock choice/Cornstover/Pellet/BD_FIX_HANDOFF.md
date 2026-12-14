# Handoff: biodegradability setter bug in BioSTEAM high-rate WWT

**For:** the agent that handles Kay Glass's BioSTEAM code integration
**Prepared:** 2026-12-14
**Files:** `bd_fix.py` (runtime patch), this document

---

## 1. Summary

In BioSTEAM's high-rate wastewater treatment units (`InternalCirculationRx` and `AnMBR`), the per-chemical biodegradability (BD) values from `get_BD_dct()` are **never used**. When the unit is given a dict, or nothing at all (the default), the setter stores `None`. `get_digestion_rxns()` then quietly falls back to **BD = 1.0 for every chemical**. There is no error and no warning.

Triage: **the code is not working as intended (a bug).** It is not a modeling choice.

---

## 2. Where the bug is

Source checked: `BioSTEAMDevelopmentGroup/biosteam`, commit `3f62186` (2026-12-11).

| File (under `biosteam/wastewater/high_rate/`) | Lines | What |
|---|---|---|
| `internal_circulation_rx.py` | 116–117 | `_init` calls `get_BD_dct()` when `biodegradability` is empty |
| `internal_circulation_rx.py` | 342–356 | setter; the buggy line is **355** |
| `membrane_bioreactor.py` | 220–221 | same default in `AnMBR.__init__` |
| `membrane_bioreactor.py` | 1276–1290 | setter; the buggy line is **1289** |
| `membrane_bioreactor.py` | 183 | `_refresh_rxns = InternalCirculationRx._refresh_rxns` |
| `utils.py` | 408–436 | `get_BD_dct()` (Kontos-based values) |
| `utils.py` | 455–471 | `get_digestion_rxns()`; the fallback is on line **458** |

The buggy line (the same in both units):
```python
self._biodegradability = dict.fromkeys(self.chemicals.IDs, i).update(i)
```

This line has two faults:
1. `dict.update()` changes the dict in place and returns `None`, so `_biodegradability` becomes `None`.
2. Even without fault 1, `dict.fromkeys(IDs, i)` with a dict `i` would make every chemical's value the whole dict (`{'Glucose': {...}, ...}`). The reaction step would then fail with `TypeError` at `X * X_biogas`.

The fallback in `get_digestion_rxns`:
```python
BD = 1. if not BD else BD
if isinstance(BD, float):
    BD = dict.fromkeys([i.ID for i in chems], BD)
```
`None` is falsy, so every chemical gets BD = 1.0.

The scalar branch of the setter (e.g., `biodegradability=0.9`) **works correctly**. Only the dict and default paths are broken.

### Older copy in Bioindustrial-Park

`Bioindustrial-Park/biorefineries/wwt/` (commit `25727ba`) has the same setter bug (`_internal_circulation_rx.py` line 379, `_membrane_bioreactor.py` line 1283). It does **not** have the `1. if not BD` fallback (`_utils.py` lines 414–429). Going by the code, its default path should raise `AttributeError: 'NoneType' object has no attribute 'get'`. This was found by reading the code and has not been run. Its comparison scripts (`cornstover.py`, `lactic.py`, `sugarcane2g.py`, etc.) pass `biodegradability=1` explicitly, so those runs use BD = 1 throughout.

---

## 3. Effect on results

Insoluble chemicals are excluded from digestion anyway: `get_BMP_stoichiometry()` skips everything in `default_insolubles` (`utils.py` line 235), which includes Lignin, Tar, Glucan, Xylan, Arabinan, Galactan, Mannan, Cellulose and Hemicellulose. The bug therefore affects **soluble** organics:

| Chemical | Intended BD (`get_BD_dct`) | Actually used |
|---|---|---|
| Arabinose | 0.2/0.86 ≈ 0.233 | 1 |
| SolubleLignin | 0.001/0.86 ≈ 0.0012 | 1 |
| Xylose | 0.8/0.86 ≈ 0.930 | 1 |
| GlucoseOligomer | 0.81/0.86 ≈ 0.942 | 1 |
| XyloseOligomer, ArabinoseOligomer | 0.75/0.86 ≈ 0.872 | 1 |
| HMF, LacticAcid | 0.85/0.86 ≈ 0.988 | 1 |
| Galactose, Mannose | (Arabinose/Xylose)·Glucose ≈ 0.25 | 1 |

Each BD is multiplied by Y_biogas = 0.86 and Y_biomass = 0.05, so a BD of 1 means 91% removal. SolubleLignin, which should be close to inert, is instead converted to biogas. Expected direction of the error: **biogas is overstated and effluent COD is understated** for lignocellulosic wastewater streams.

---

## 4. The fix

### Design ("option B")
In the dict branch, start from `get_BD_dct(self.chemicals)`, apply the caller's values on top, and rebuild from scratch on every set:

```python
bd = get_BD_dct(self.chemicals)
bd.update(i)
self._biodegradability = bd
```

Why this design:
- Passing a partial dict (e.g., `{'Arabinose': 0.3}`) overrides only those chemicals, and the rest keep their sourced defaults.
- Rebuilding on every set means values from an earlier set never carry over.
- Kay's proposed alternative (`if self._biodegradability == None: ... else: self._biodegradability.update(i)`) was rejected for three reasons. It raises `AttributeError` on the first set, because the attribute doesn't exist yet when `_init` runs. It keeps the `dict.fromkeys(IDs, i)` fault. And it lets values carry over between sets.
- Option A, `self._biodegradability = dict(i)`, was also considered. With a partial dict it would make every chemical left out non-biodegradable without saying so, because `get_digestion_rxns` treats a missing key as not biodegradable.

The scalar branch, the range checks and the `_refresh_rxns()` call are unchanged from the original.

### How `bd_fix.py` applies it
It replaces the `biodegradability` property on both `InternalCirculationRx` and `AnMBR` with the fixed one when the module is imported. The installed BioSTEAM files are not edited.

---

## 5. Integration steps

1. Put `bd_fix.py` in Kay's project, next to the model scripts.
2. `import bd_fix` **before** any high-rate WWT system or unit is created. The setter runs inside `_init`, so units created before the import still have the bug.
3. Confirm the fix is active: `bd_fix.is_patched()` should return `True`.
4. After the system is built, check each IC/AnMBR unit:
   - `unit.biodegradability` is a `dict`, not `None`
   - `unit.biodegradability['Arabinose']` ≈ 0.233
   - `unit.biodegradability['SolubleLignin']` ≈ 0.0012
5. Re-run the TEA/LCA and compare biogas output and effluent COD with the unpatched run. The expected direction is less biogas and more effluent COD. Report the size of the change.

**Alternative to the runtime patch:** clone BioSTEAM, change the dict branch in both setters to the option B code above (both files already import `get_BD_dct`), then run `pip install -e .`. **Do not use both.** If the edited clone is used, do not import `bd_fix`.

---

## 6. Verification status

| Check | Status |
|---|---|
| Bug found by reading the actual source (all files above) | Done |
| `dict.update()` returns `None`; `1. if not None` gives `1.0` (plain Python) | Done |
| Kay's proposed setter: `AttributeError` on first set; `fromkeys` with a dict value nests the dict (plain Python) | Done |
| `bd_fix.py` import paths and class names match the source | Done |
| `bd_fix.py` logic tested on stand-in classes that reproduce the bug (default, partial override, no carry-over between sets, scalar, `ValueError` on out-of-range values) | Passed |
| `get_BD_dct` values cross-checked against Kontos (2021) Table 4, read from the page images (Section 7.2) | Done |
| Full simulation with real BioSTEAM | **Not done.** BioSTEAM could not be installed in the environment where this was prepared. Step 4 of Section 5 is the first real check. |

---

## 7. Parameter provenance (Kay requires this for every parameter)

### 7.1 Source of `get_BD_dct` ("Based on Kontos")

Kontos, G. A. *Advanced Anaerobic Treatment for Energy Recovery and Improved Process Economics in the Management of Biorefinery Wastewaters.* M.S. Thesis, University of Illinois Urbana-Champaign, 2021 (adviser: J. Guest). **Table 4, pp. 34–35** ("% BD" column). Kay has read it and confirmed it is the source.

**Quality note:** this is an M.S. thesis, not a textbook or a high-impact journal, so under Kay's rule it is not enough as a parameter citation on its own. Cite it as the compilation, and cite the **primary sources it lists in Table 4** for each Method 1/2 value. Kay decides whether each primary journal meets her bar.

Kontos's tiers (Section 3.2.1, pp. 13–14):
- **Method 1:** measured BMP from the literature
- **Method 2:** theoretical yield adjusted by a measured fraction of COD degraded
- **Method 3:** theoretical yield only (Symons & Buswell 1933, ref 29), i.e., *assumed* complete degradation, not measured

### 7.2 Code vs. Table 4

The code stores BD = %BD / 0.86 so that BD × Y_biogas = Table 4 %BD. A code value of 1 means 86% goes to biogas.

| `get_BD_dct` key | Code value | Table 4 %BD | Method, refs | Status |
|---|---|---|---|---|
| AceticAcid | 1 (capped) | 87% | 1; refs 56, 57 | Matches (code caps it, since 0.87/0.86 > 1) |
| Glucose | 1 (capped) | 87% | 1; refs 59–61 | Matches (code caps it) |
| LacticAcid | 0.85/0.86 | 85% | 1; ref 57 | Matches |
| HMF | 0.85/0.86 | 85% | 1; ref 58 | Matches |
| Xylose | 0.80/0.86 | 80% | 1; ref 59 | Matches |
| Arabinose | 0.20/0.86 | 20% | **2**; ref 62 | Matches |
| GlucoseOligomer | 0.81/0.86 | 81% | 1; refs 59–61 | Matches |
| Lignin | 0.001/0.86 | 0.1% | 1; ref 55 | Matches. Insoluble, so never digested anyway. |
| SolubleLignin | 0.001/0.86 | 0.1% | **3**; ref 29 | **Value matches but has no source.** Method 3 / Buswell gives theoretical (complete) degradation, not 0.1%. The value looks carried over from Lignin. |
| XyloseOligomer | 0.75/0.86 | 75% | **3**; ref 29 | **Source unclear.** Footnotes a, f say "average of experimental values", but the row lists Method 3 and only ref 29. The table contradicts itself. |
| ArabinoseOligomer | = Xylan = 0.75/0.86 | **18%** | 3; ref 29 | **MISMATCH:** the code uses 75%, Table 4 says 18%. The 18% also has no experimental source (same Method 3 contradiction). Small concentration (0.015 kg/m³ in Kontos's stream). |
| GalactoseOligomer, MannoseOligomer | = Glucan = 0.81/0.86 | **100%** | 3; ref 29 | **MISMATCH:** code 81%, Table 4 100% (theoretical). Very small concentrations. |
| Galactose, Mannose (monomers) | (Arabinose/Xylose)·Glucose ≈ 0.25 | not in Table 4 | — | **Unsourced** estimate by the code's authors |
| Glucan, Xylan, Arabinan, Galactan, Mannan | 0.87–0.94 | 100% | 3; ref 29 | Different from Table 4, but has **no effect**: all are in `default_insolubles` and are never digested |
| Tar | 0 | not in Table 4 | — | Unsourced. Has no effect (insoluble). |
| Everything else digestible (`default_BD = 1`), e.g., Ethanol, Furfural, Glycerol, SuccinicAcid, Extract, Xylitol, Cellobiose, Z_mobilis, Protein | 1 | 100% | 3; ref 29 | Matches Table 4, but this is a **theoretical assumption**, not measured. Any chemical in Kay's stream that is not in Table 4 has no source at all. |

**Biggest sensitivity:** Extract is 51.6% of the wastewater COD in Kontos's stream and is set to 100% BD by Method 3. Kontos says on p. 33 that its real biodegradability is likely lower. This matters far more for biogas than all the mismatches above combined.

**Primary sources behind the Method 1/2 values** (Kontos reference numbers):
- 55: Li et al., *Applied Energy* 2018, 226, 1219–1228 (Lignin)
- 56: Ortega et al., *Water Sci. Technol.* 2008, 57(3), 419–422 (Acetic acid)
- 57: Krümpel et al., *Environ. Technol.* 2018, 39(5), 558–565 (Acetic and lactic acid)
- 58: Barakat et al., *Bioresour. Technol.* 2012, 104, 90–99 (HMF)
- 59: Nualsri et al., *Ind. Crops Prod.* 2016, 82, 88–99 (Glucose, xylose, glucose oligomer)
- 60: Tong et al., *Biomass* 1990, 21(4), 239–255 (Glucose, glucose oligomer)
- 61: Kalyuzhnyi & Davlyatshina, *Bioresour. Technol.* 1997, 59(1), 73–80 (Glucose, glucose oligomer)
- 62: Siddhu et al., *Environ. Sci. Pollut. Res.* 2019, 26(22), 22189–22196 (Arabinose)

These were read from the thesis's reference list and have not been checked against the papers themselves.

**Interpretation note:** this is the code working as intended, not a bug. Kontos's Method 3 sends all degraded COD to methane and neglects cell synthesis (p. 14). The BioSTEAM code sets biogas conversion = %BD and *adds* growth at BD × 0.05 on top. Total removal of each chemical is therefore about 0.91/0.86 ≈ 1.06 × Kontos %BD (e.g., Xylose: 85% removed vs. 80% in Table 4). That is within Kay's ±5–10% tolerance.

### 7.3 Other parameters

- **Y_biogas = 0.86, Y_biomass = 0.05**: unit defaults. For Y_biomass only, an AnMBR code comment points to "the 0.02-0.08 uniform range in ref [1]". Y_biogas has no reference in the code. Confirm both sources before relying on them.

Flag any unsourced parameter to Kay as soon as you find it. Do not fill gaps with engineering judgment or textbook defaults. Acceptable sources are textbooks or high-impact peer-reviewed journals only.

---

## 8. Working rules for Kay's repos

- **Tell Kay before any git action** (commit, push, branch or anything else). Never do it silently.
- Don't leave lock files (e.g., `.git/index.lock`) behind.
- Verify by reading the actual source code, not just print or log output.
- Triage each finding as either *code not working as intended* (a bug) or *code working as intended with different results* (science).
- Agreement within ±5–10% is fine in validation, because the TEAs carry about ±30% uncertainty.
- Never fix or set a random seed in Monte Carlo or uncertainty runs.
- An upstream GitHub issue for BioSTEAM has **not** been filed. Kay decides whether and how to post one.
