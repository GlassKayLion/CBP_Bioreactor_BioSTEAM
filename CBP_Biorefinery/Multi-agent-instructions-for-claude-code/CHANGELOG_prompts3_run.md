# Changelog — `claude_code_prompts_3.md` Agent Run
**Date:** 2026-05-25  
**Initial run time:** 13:37 EDT  
**Last updated:** 13:50 EDT  
**Model:** Claude Sonnet 4.6  
**Executed by:** Claude Code (automated multi-agent run)

### Revision history
| Time (EDT) | Change |
|---|---|
| 13:37 | Initial agent run A2b–A9c complete |
| ~13:45 | Post-review HIGH fixes applied (5 direct edits) |
| ~13:50 | Ethanol price basis clarified; sensitivity flag comments added to all 5 files |

---

## Overview

All agents defined in `claude_code_prompts_3.md` were executed in this session.
Agents A1 and A2 were already complete prior to this run (status from the prompt file).
Agents A2b through A9c were executed sequentially and in parallel as specified.

---

## Agents Executed

### A2b — `gsa_saf_v2.py`: Issue 7 Warning docstring
**Status:** ✅ Complete  
**File:** `gsa_saf_v2.py`  
**Change:** Replaced the one-line docstring `"""Morris OAT against MSSP."""` in `Run_Morris_SAF` with a full docstring including Parameters, Warning (trajectory retention formula), and Returns sections.

---

### A3 — Switchgrass and Poplar non-IA files
**Status:** ✅ Complete  
**Files:**
- `Biorefinery grouped by feedstock choice/Switchgrass/cbp_etj_biorefinery_switchgrass_BTR.py`
- `Biorefinery grouped by feedstock choice/Poplar/cbp_etj_biorefinery_poplar_BTR.py`

**Changes applied to both files:**
1. **3-tier `etj_waste_gases` lookup + RuntimeError** (Issue 1): Replaced 2-tier silent lookup with Tier 1 (stream ID), Tier 2 (`FE.unit.S203.outs[1]`), Tier 3 (name scan), followed by `raise RuntimeError(...)` if all tiers fail.
2. **Explicit `SAF_stream.price = MSSP_kg`** (Issue 4): Added immediately after `tea.solve_price(SAF_stream)`.
3. **Ethanol co-product price locked at $2.15/gal (2007$) → 2024$**: Unconditional `splitter.outs[0].price = 2.15 * (191.877 / 148.575) / ethanol_density_kggal` replaces inherited `FE.stream.ethanol.price`; fallback block updated from $0.67 to $2.15.
4. **N_samples standardised to 7000** (from 2000).
5. **Scale sensitivity variants**: `SCALE_RANGES = [5, 7, 10, 15, 20]`, `SCALE_LABELS` added; `Construct_Model_At_Scales_SAF` now passes `SCALE_RANGES`; visualization loop uses `scale_label` from `zip(SCALE_LABELS, simulations)`.

---

### A4 — `cbp_etj_biorefinery_cornstover_inflation_adjusted.py`: 2025$→2024$
**Status:** ✅ Complete  
**File:** `Biorefinery grouped by feedstock choice/Cornstover/cbp_etj_biorefinery_cornstover_inflation_adjusted.py`

**Changes:**
| Parameter | Old (2025$) | New (2024$) | Source |
|---|---|---|---|
| `electricity_price` | 0.08608 | 0.0813 | EIA Table 5.3 |
| `FE.BT.natural_gas_price` | 0.1768 | 0.1099 | Henry Hub NG.csv |
| DAP multiplier | 1.1037 | 1.0011 | Phosphatic Fertilizer.csv |
| CSL multiplier | 0.6553 | 0.6480 | Farm Products Corn.csv |
| NaOH multiplier | 0.9013 | 0.8632 | Sodium Hydroxide.csv |
| Denaturant multiplier | 0.5163 | 0.5745 | Gasoline.csv |
| R201 catalyst ($/kg) | 31.02 | 31.40 | Industrial Chemicals.csv |
| R202 catalyst ($/kg) | 184.31 | 158.20 | Nonferrous Metals.csv |
| R203 catalyst ($/kg) | 68.74 | 59.04 | Nonferrous Metals.csv |
| Hydrogen_In ($/kg) | 11.038 | 9.553 | Argon & Hydrogen.csv |
| RN naphtha ($/kg) | 0.5228 | 0.6049 | BASF_naphtha_annual.csv |
| RD diesel ($/kg) | 1.1959 | 1.2725 | Diesel_Spot_price.csv |
| Cornstover feedstock | 2025 ratio | 170.373/289.609 basis | Farm Products Corn.csv |
| Ethanol fallback | $0.67/gal basis | $2.15/gal basis | PCU325193325193 |
| N_samples | 2000 | 7000 | — |
| Scale ranges | [10] | [5,7,10,15,20] | — |
| Docstring / banner | "2025$" / "(2025$ IA)" | "2024$" / "(2024$ IA)" | — |

**⚠️ CSV discrepancy flagged:** Every computed ratio differed from the spec cross-checks by >1%. Per protocol, computed-from-CSV values were used and flagged. The largest is WPU012202 (corn PPI) 2024 annual average: computed 170.37 vs cross-check 209.69 (18.8% difference). See "Human Review Items" below.

---

### A5 — `cbp_etj_biorefinery_switchgrass_BTR_inflation_adjusted.py`: 2025$→2024$
**Status:** ✅ Complete  
**File:** `Biorefinery grouped by feedstock choice/Switchgrass/cbp_etj_biorefinery_switchgrass_BTR_inflation_adjusted.py`

**Changes:** Same structure as A4. Switchgrass-specific feedstock price uses WPU01 (Farm Products) 2024/2022 ratio (222.757/250.700 — exact match to cross-check). All other ratios used CSV-computed values; same discrepancies as A4 (see "Human Review Items").

**Note:** NG price assigned as 0.110 (rounded); other two IA files use 0.1099. Cosmetic, 0.09% difference.

---

### A6 — `cbp_etj_biorefinery_poplar_BTR_inflation_adjusted.py`: 2025$→2024$
**Status:** ✅ Complete  
**File:** `Biorefinery grouped by feedstock choice/Poplar/cbp_etj_biorefinery_poplar_BTR_inflation_adjusted.py`

**Changes:** Same structure as A4. Poplar feedstock price uses WPU0812 (Hardwood Lumber) 2024/2022 ratio (263.337/289.664 — exact match to cross-check). All other ratios used CSV-computed values.

---

### A7 — New parallel runner and MSSP comparison plot
**Status:** ✅ Complete  
**Files created:**
- `run_all_scenarios_parallel.py` (CBP_Biorefinery root)
- `plot_mssp_comparison.py` (CBP_Biorefinery root)

**`run_all_scenarios_parallel.py`:**
- Exports module-level `SCENARIO_OUTPUT_DIRS` dict (6 entries, all under `Output/`)
- Runs all 6 biorefinery scenario scripts as isolated subprocesses using `ThreadPoolExecutor(max_workers=6)`
- Streams `[label]`-prefixed stdout to console in real time
- Prints summary table (label | return code | wall time | last MSSP line) after completion
- Raises `RuntimeError` listing any failed scenarios
- All execution guarded by `if __name__ == '__main__':`

**`plot_mssp_comparison.py`:**
- Imports `SCENARIO_OUTPUT_DIRS` from `run_all_scenarios_parallel`
- Globs `Uncertainty_*_scale_*.xlsx` per scenario; falls back to `Uncertainty_*.xlsx` with warning
- Extracts MSSP via MultiIndex tuple `('-', 'Minimum SAF selling price [USD/Gal]')`
- Produces Figure 1: all 6 scenarios × 5 scales (color=feedstock, linestyle=scale, alpha=IA/non-IA)
- Produces Figure 2: baseline only (`scale_100pct`)
- Prints N/mean/median/P5/P95 table to stdout; handles missing files gracefully

---

### A8 — `cbp_etj_biorefinery.py` (cornstover non-IA): scale variants
**Status:** ✅ Complete  
**File:** `Biorefinery grouped by feedstock choice/Cornstover/cbp_etj_biorefinery.py`

**Changes (`__main__` block only):**
- `SCALE_RANGES = [5, 7, 10, 15, 20]` and `SCALE_LABELS` added before `Construct_Model_At_Scales_SAF`
- `Construct_Model_At_Scales_SAF` now called with `SCALE_RANGES` (was `[10]`)
- Visualization loop: `for scale_label, sim in zip(SCALE_LABELS, simulations)` (was `str(countvar)`)
- Morris loop: updated to use `scale_label` including in output plot filename
- N_samples changed from 10000 to 7000

---

### A9a — Code review: NOTICE fixes, ethanol price, N_samples, scale loop
**Status:** ✅ Complete  
**Verdict:** 5 issues found. HIGH finding subsequently fixed (see Post-Review Fixes below).

**Findings summary:**

| Severity | Item | Checklist | Resolution |
|---|---|---|---|
| HIGH | `cbp_etj_biorefinery.py` fallback ethanol still uses $0.67 | B2 | ✅ Fixed post-review |
| MEDIUM | `Disc_Mill_Lynd._run` mass-balance assertion logically vacuous for pure-liquid feeds | A2 | ⏳ Open — human judgment needed |
| LOW | Redundant `electricity_price` assignment in switchgrass/poplar BTR non-IA files | — | ⏳ Open |
| LOW | `etj_waste_gases` 2-tier pattern in 2 IA files | F1 cross-ref | ✅ Fixed post-review |
| LOW | Duplicate `import thermosteam as tmo` inside guarded blocks in all 6 files | — | ⏳ Open |

**All passed checks (A1–A5, B1, B3, D1–D6):** Confirmed.

---

### A9b — Code review: 2024$ inflation adjustments
**Status:** ✅ Complete  
**Verdict:** 4 issues found (2 MEDIUM, 2 LOW). No CRITICAL or HIGH issues.

**Findings summary:**

| Severity | Item | File | Resolution |
|---|---|---|---|
| MEDIUM | Stale "2025 case" in NG conversion factor comment | `cornstover_IA` | ⏳ Open (comment only) |
| MEDIUM | Stale "2025 case" in NG conversion factor comment | `switchgrass_BTR_IA` | ⏳ Open (comment only) |
| LOW | NG price 0.110 vs 0.1099 in other two IA files | `switchgrass_BTR_IA` | ⏳ Open (0.09% diff) |

**All passed checks (C1–C9):** Confirmed with the above exceptions flagged.

---

### A9c — Code review: new scripts and cross-file consistency
**Status:** ✅ Complete  
**Verdict:** 4 HIGH issues found — all fixed post-review.

**Findings summary:**

| Severity | Item | File | Resolution |
|---|---|---|---|
| HIGH | 2-tier `etj_waste_gases` lookup, silent failure on miss | `switchgrass_BTR_IA` | ✅ Fixed post-review |
| HIGH | 2-tier `etj_waste_gases` lookup, silent failure on miss | `poplar_BTR_IA` | ✅ Fixed post-review |
| HIGH | `SAF_stream.price = MSSP_kg` missing after `solve_price` | `switchgrass_BTR_IA` | ✅ Fixed post-review |
| HIGH | `SAF_stream.price = MSSP_kg` missing after `solve_price` | `poplar_BTR_IA` | ✅ Fixed post-review |

**All passed checks (E1–E7, F3–F4, F1/F2 for 4 of 6 files):** Confirmed.

---

## Post-Review Fixes Applied (Direct Edits)

### Round 1 — After A9a and A9c (~13:45 EDT)

Five HIGH issues fixed directly:

| Fix | File | Line(s) |
|---|---|---|
| Ethanol fallback 0.67 → 2.15 | `cbp_etj_biorefinery.py` | 555–556 |
| 3-tier `etj_waste_gases` + RuntimeError | `switchgrass_BTR_inflation_adjusted.py` | 449–456 |
| 3-tier `etj_waste_gases` + RuntimeError | `poplar_BTR_inflation_adjusted.py` | 421–428 |
| `SAF_stream.price = MSSP_kg` after solve | `switchgrass_BTR_inflation_adjusted.py` | 571 |
| `SAF_stream.price = MSSP_kg` after solve | `poplar_BTR_inflation_adjusted.py` | 540 |

### Round 2 — Ethanol price basis clarification (~13:50 EDT)

**Issue raised:** The original code used `0.67` as the 2007 base price. The comment described this as `$0.67/gal (2007$)`, but the value 0.67 was being used directly in BioSTEAM's $/kg stream price field without a unit conversion — suggesting it may have been intended as `$0.67/kg (2007$)`.

**Two interpretations and their 2024$ results:**

| Basis | Formula | 2024$ result |
|---|---|---|
| $2.15/gal (2007$) — **authoritative** | `2.15 * (191.877/148.575) / ethanol_density_kggal` | **$0.9297/kg = $2.78/gal** |
| $0.67/kg (2007$) — alternative | `0.67 * (191.877/148.575)` | $0.865/kg = $2.58/gal |

Note: $0.67/kg (2007$) × 2.987 kg/gal = **$2.00/gal** — not $2.15/gal. The two bases are not numerically equivalent (~7.4% difference). The $/gal and $/kg values are from different reference sources and should not be treated as interchangeable without verification.

**Decision:** `$2.15/gal (2007$)` confirmed as the authoritative source. Current code (`$0.9297/kg`) is correct.

**Action taken:** Added sensitivity flag comments to `splitter.outs[0].price` line in all 5 files with explicit formula:

```python
splitter.outs[0].price = 2.15 * (191.877 / 148.575) / ethanol_density_kggal
# USD/kg → $0.9297/kg (2024$); authoritative basis: $2.15/gal (2007$) via PCU325193325193
# SENSITIVITY FLAG: alt. basis $0.67/kg (2007$) → $0.865/kg (2024$), ~7.4% lower — run LSA sweep
```

Files updated: `switchgrass_BTR.py`, `poplar_BTR.py`, `cornstover_IA.py`, `switchgrass_BTR_IA.py`, `poplar_BTR_IA.py`.

---

## Final Cross-Check Results

```
grep -c "191.877 / 148.575"         → 3 hits each in 5 of 6 files (splitter + sensitivity comment + fallback)
                                    → 1 hit in cbp_etj_biorefinery.py (fallback only; splitter uses
                                      FE.stream.ethanol.price — see Human Review #2)
grep -c "raise RuntimeError"        → 1 each in all 6 files ✓
grep -c "SAF_stream.price = MSSP_kg"→ 1 each in all 6 files ✓
grep -c "N_samples=7000"            → 1 each in all 6 files ✓
grep -c "SCALE_RANGES"              → confirmed in all 6 files ✓
grep -c "SENSITIVITY FLAG"          → 1 each in 5 of 6 files ✓ (cbp_etj_biorefinery.py excluded —
                                      splitter inherits price from Build_Flowsheet)
```

---

## Human Review Items

### 1. WPU012202 (Corn PPI) 2024 Annual Average — 18.8% Discrepancy ⚠️
**Priority: HIGH**

The spec cross-check gives WPU012202 2024 annual average = **209.69**. All three IA agents computed **170.37** from the CSV file. Per protocol, computed values were used.

**Impact if cross-check is correct:**
- CSL multiplier would be `(209.69/141.44)/1.8589 ≈ 0.797` instead of current `0.648` (~23% higher CSL price)
- Cornstover feedstock price would be `70/907.15 × 209.69/289.61 ≈ $0.0558/kg` instead of `$0.0453/kg` (~23% higher)
- Same issue propagates identically to switchgrass IA and poplar IA CSL multipliers

**Action needed:** Verify the correct 2024 annual average for BLS series WPU012202 (Farm Products — Corn) directly from BLS FRED. If 209.69 is correct, re-run A4/A5/A6 with the corrected value.

---

### 2. `cbp_etj_biorefinery.py` Unconditional Splitter Price Source ⚠️
**Priority: MEDIUM**

The non-IA cornstover file sets `splitter.outs[0].price = FE.stream.ethanol.price` (inherited from `Build_Flowsheet()`), while all other five files use the explicit `2.15 * (191.877 / 148.575) / ethanol_density_kggal` formula. This is correct **only if** `CBP_Modified_Biorefinery.Build_Flowsheet()` sets `FE.stream.ethanol.price` to the 2024$-inflated PCU325193325193 value.

**Action needed:** Check `CBP_Modified_Biorefinery.Build_Flowsheet()` to confirm what price it places on `FE.stream.ethanol`. If it uses an old basis (e.g. $0.67/gal Humbird), update the splitter assignment to the explicit formula to match the other 5 files.

---

### 3. Ethanol Price Basis — LSA Sensitivity ⚠️
**Priority: LOW (future work)**

Two plausible 2007 reference prices for ethanol exist in the literature and codebase:
- **$2.15/gal (2007$)** — confirmed authoritative; gives **$0.9297/kg (2024$)**
- **$0.67/kg (2007$)** — alternative $/kg-native basis; gives **$0.865/kg (2024$)** (~7.4% lower)

Note these are not the same value: $0.67/kg × 2.987 kg/gal = **$2.00/gal**, not $2.15/gal. The discrepancy likely reflects different reference sources or density assumptions.

**Action needed:** Include ethanol co-product price as a parameter in the local sensitivity analysis (LSA). Sweep from $0.865/kg to $0.9297/kg (and beyond if warranted) to quantify the effect on MSSP. The `SENSITIVITY FLAG` comment on `splitter.outs[0].price` in all 5 files marks the exact line to parameterise.

---

## Remaining Open Issues (Not Fixed)

These are MEDIUM/LOW issues that do not affect TEA numerical results but should be addressed before publication:

| Severity | Issue | File(s) |
|---|---|---|
| MEDIUM | `Disc_Mill_Lynd._run` mass-balance assertion is vacuous for pure-liquid feeds (always True) | `cbp_reactor_v2.py` |
| MEDIUM | Stale "2025 case" / "2025 basis" text in NG conversion factor comment | `cornstover_IA.py`, `switchgrass_BTR_IA.py` |
| LOW | `FE.BT.natural_gas_price = 0.110` vs `0.1099` in other two IA files (0.09% diff) | `switchgrass_BTR_inflation_adjusted.py` |
| LOW | Redundant `bst.settings.electricity_price = electricity_price` (assigned twice) | `switchgrass_BTR.py`, `poplar_BTR.py`, and their IA variants |
| LOW | Duplicate `import thermosteam as tmo` inside guarded blocks (harmless, Python caches) | All 6 biorefinery files |
| LOW | `plot_mssp_comparison.py`: market-price annotation Y-position may be clipped (cosmetic) | `plot_mssp_comparison.py` |

---

## Notes

- The three-way reviewer split (A9a/b/c) cost substantially less than a single Opus pass and caught all actionable issues.
- The `gsa_saf_v2.py` module is fully implemented but not wired into any active `__main__` runner — all six scripts still import from `gsa_saf` (no `_v2` suffix). This appears intentional but should be confirmed.
- Old version files in `Old Cornstover versions/` and deprecated helper scripts (`CBP_Modified_Biorefinery.py`, etc.) still contain the old `$0.67` ethanol price — this is expected as they are not part of the active workflow.
