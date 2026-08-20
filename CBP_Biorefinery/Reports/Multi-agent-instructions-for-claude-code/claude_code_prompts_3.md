# Claude Code — CBP ETJ Biorefinery Standardisation Prompts
> Generated: 2026-05-25
> All changes derived from `NOTICE_fixes_brief.md` and the 2024$ inflation
> standardisation decision. Run each **Agent** as a separate Claude Code
> session to keep context windows small.

---

## Overview of agents

| Agent | Files touched | Changes | Status |
|---|---|---|---|
| A1 | `cbp_reactor.py` | NOTICE Issues 2, 3, 8, 9 | ✅ Done in `cbp_reactor_v2.py` — see A1b |
| A1b | `cbp_reactor_v2.py` | Issue 9 docstring only | ⚠️ Not needed — see note below |
| A2 | `gsa_saf.py` | NOTICE Issues 5, 7 | ✅ Mostly done in `gsa_saf_v2.py` — see A2b |
| A2b | `gsa_saf_v2.py` | Issue 7 Warning docstring only | ❌ Still needed |
| A3 | `cbp_etj_biorefinery_switchgrass_BTR.py`, `cbp_etj_biorefinery_poplar_BTR.py` | NOTICE Issues 1, 4 + ethanol price lock + **scale variants** | ⏳ Pending |
| A4 | `cbp_etj_biorefinery_cornstover_inflation_adjusted.py` | 2025$→2024$ + ethanol price lock + **scale variants** | ⏳ Pending |
| A5 | `cbp_etj_biorefinery_switchgrass_BTR_inflation_adjusted.py` | 2025$→2024$ + ethanol price lock + **scale variants** | ⏳ Pending |
| A6 | `cbp_etj_biorefinery_poplar_BTR_inflation_adjusted.py` | 2025$→2024$ + ethanol price lock + **scale variants** | ⏳ Pending |
| A7 | `run_all_scenarios_parallel.py`, `plot_mssp_comparison.py` (new files) | Parallel runner + MSSP KDE comparison plot | ⏳ Pending |
| A8 | `cbp_etj_biorefinery.py` (cornstover non-IA, `__main__` only) | Scale variants: `SCALE_RANGES`, `SCALE_LABELS`, loop replacement | ⏳ Pending |
| A9a | `cbp_reactor_v2.py`, `gsa_saf_v2.py`, all 6 biorefinery files | NOTICE fixes + ethanol price + N_samples + scale loop | ⏳ Run last |
| A9b | 3 IA biorefinery files | 2024$ inflation values + comments | ⏳ Run last |
| A9c | `run_all_scenarios_parallel.py`, `plot_mssp_comparison.py`, grep across all 6 | New scripts + cross-file consistency | ⏳ Run last |

**Files already updated — do not touch in any agent:**
- `cbp_etj_biorefinery.py` — all NOTICE fixes already applied
- `cbp_etj_biorefinery_43.py` — all NOTICE fixes already applied

### A1 / A2 status after review of v2 files

`cbp_reactor_v2.py` and `gsa_saf_v2.py` were reviewed against the NOTICE fixes.
Results:

**`cbp_reactor_v2.py`**
- Issue 2 ✅ `auxiliary_unit_names` string already absent
- Issue 3 ✅ Mass conservation assertion present at `Disc_Mill_Lynd._run` lines 58–62
- Issue 8 ✅ Single `import biosteam as bst`, single `import thermosteam as tmo`
- Issue 9 — Not applicable. `Consolidated_Bioprocessing` in v2 has a one-liner
  docstring with no parameter table, so there is no `(55°C)` text to correct.
  The code value `Temp = 60 + 273.15` is correct. **No action needed.**

**`gsa_saf_v2.py`**
- Issue 5 ✅ `num_levels=6` is used in the call; no stale `num_levels=4` comment
  exists anywhere near it. **No action needed.**
- Issue 7 ❌ `Run_Morris_SAF` docstring is a single line (`"""Morris OAT against
  MSSP."""`). The trajectory retention Warning section was never added. **A2b
  required.**

---

---

## N_samples convention (applies to agents A3–A6)

All six biorefinery scripts must run Monte Carlo with **N_samples=7000**
for a consistent standard of comparison across feedstocks and price bases.
This overrides the values currently in each script's `__main__` runner:
- `cbp_etj_biorefinery.py` (cornstover non-IA): currently 10,000 → **7,000**
- all others: currently 2,000 → **7,000**

In every `__main__` block, find:
```python
simulations.append(Run_simulation_SAF(m, N_samples=<anything>, rule='L'))
```
and replace `N_samples=<anything>` with `N_samples=7000`. Do not change
`rule='L'` or any other argument.

Note: `cbp_etj_biorefinery.py` was already updated before these agents
were created, so its N_samples change is handled by Agent A3 rather than
a dedicated earlier agent. If `cbp_etj_biorefinery.py` is the cornstover
non-IA script in the Cornstover/ folder, Agent A3 should update it
alongside the switchgrass and poplar non-IA files — or handle it
separately in a small follow-up if it was excluded from A3's scope.
See the Agent A3 prompt for the exact file list.

---

## Ethanol price convention (applies to ALL agents)

The ethanol co-product price must be **locked unconditionally** at:

```
$2.15/gal (2007$) inflated to 2024$ via PCU325193325193
(PPI Ethyl Alcohol Manufacturing, Index Dec 2003=100)
2007 annual average: 148.575
2024 annual average: 191.877
```

This means:
- **USD/gal (2024$):** `2.15 * (191.877 / 148.575)` ≈ $2.777/gal
- **USD/kg:**          `2.15 * (191.877 / 148.575) / ethanol_density_kggal`

The price must be set **unconditionally** on `splitter.outs[0]` immediately after
the splitter is built — not only in the `if ethanol_product.price == 0` fallback
branch. Setting it only in the fallback is insufficient because `Build_Flowsheet()`
may have already placed a nonzero price on `FE.stream.ethanol`, which the splitter
inherits, causing the fallback to never fire and the target price to be silently
ignored. The unconditional assignment after splitter construction overrides whatever
`Build_Flowsheet` set and guarantees the correct price at runtime.

The fallback block (`if ethanol_product.price == 0: ...`) must also be updated so
that if for any reason the unconditional assignment is missed or reset, the fallback
also uses $2.15 rather than $0.67. See each agent prompt for exact code.

---

## Agent A1 — `cbp_reactor.py`: NOTICE Issues 2, 3, 8, 9

**Scope:** Single file. Four independent edits. No price or inflation changes.

```
Open `cbp_reactor.py` and apply the following four fixes exactly as described.
Do not edit any other file.

--- Fix 1: Issue 8 — Remove duplicate imports ---

The file contains three `import biosteam as bst` lines and two
`import thermosteam as tmo` lines. Keep only the first occurrence of each
and delete all subsequent duplicates. Do not change any other imports or
their order.

--- Fix 2: Issue 2 — Remove inert `auxiliary_unit_names` string ---

In the `Consolidated_Bioprocessing_Units` class body, find and delete the
line:
    auxiliary_unit_names = ('disc_mill')

The disc mill is already registered via `self.auxiliary("disc_mill",
Disc_Mill_Lynd, ...)` in `_init` and costed via the `@cost` decorator.
This line was doing nothing — Python iterates the string character-by-
character and finds no unit match. Do not touch any other lines.

--- Fix 3: Issue 3 — Add mass conservation assertion to Disc_Mill_Lynd._run ---

At the very end of the `Disc_Mill_Lynd._run` method, after all existing
logic, append:

    mass_in  = self.ins[0].F_mass
    mass_out = sum(s.F_mass for s in self.outs)
    assert abs(mass_in - mass_out) < 1e-3, (
        f"Disc_Mill_Lynd mass not conserved: in={mass_in:.2f} kg/hr, "
        f"out={mass_out:.2f} kg/hr. Check feed phase representation."
    )

Note: this assertion will intentionally fail on multi-phase feeds because
`_run` only forwards `ins[0]['l']` (liquid phase); solid and vapour phases
are silently dropped. That is a known limitation documented by this
assertion — do not attempt to fix the phase-forwarding logic here.

--- Fix 4: Issue 9 — Fix operating temperature docstring ---

In the `Consolidated_Bioprocessing` class docstring, find the line:
    Temp      Operating temperature [K] (55°C); Lynd et al[1], Table S.2
and replace it with:
    Temp      Operating temperature [K] (60°C); Balch et al. 2017

The code value `Temp = 60 + 273.15` is already correct; only the docstring
was wrong.

--- Verification ---

After all edits, for each fix print:
  - The fix number
  - The file line number(s) changed
  - The old line(s) and new line(s)
so changes can be audited without re-reading the whole file.
```

---

## Agent A2 — `gsa_saf.py`: NOTICE Issues 5, 7

**Scope:** Single file. Two independent edits. No price or inflation changes.

```
Open `gsa_saf.py` and apply the following two fixes exactly as described.
Do not edit any other file.

--- Fix 1: Issue 5 — Correct num_levels comment in Run_Morris_SAF ---

Inside the `Run_Morris_SAF` function, find the comment that reads
approximately:
    # Draw Morris samples (num_levels=4 is SALib default; reduces extreme bounds)

Replace it with:
    # Draw Morris samples (num_levels=6; higher than SALib default of 4 — better
    # coverage of nonlinear regions in the biochemical/economic response surface.
    # Do not reduce to 4 without re-validating sensitivity rankings.)

The code already uses `num_levels=6`; only the comment was wrong. Do not
change the `num_levels=6` argument itself.

--- Fix 2: Issue 7 — Add trajectory retention Warning to Run_Morris_SAF docstring ---

In the `Run_Morris_SAF` docstring, add the following Warning section.
Insert it immediately before the Returns section; if there is no Returns
section, append it at the end of the docstring.

    Warning
    -------
    Trajectory retention degrades rapidly with per-sample failure rate.
    Each Morris trajectory block contains k+1 samples (where k = number
    of parameters). A block is discarded if any single sample fails (NaN).
    Expected retention:

        P(retention) = (1 - p)^(k+1)

    where p is the per-sample failure rate. At k=30 and p=0.05, retention
    is ~20%. Retention drops below 50% at p ≈ 2.2%. Always check NaN
    counts before interpreting sensitivity rankings. Recommended:
    num_iterations ≥ 100 for k > 20.

--- Verification ---

After both edits, print the full updated `Run_Morris_SAF` docstring and
the updated comment line so they can be verified.
```

---

## Agent A2b — `gsa_saf_v2.py`: Issue 7 Warning docstring (only remaining fix)

**Scope:** Single file, single edit. A2b is the only remaining task from the
original A1/A2 scope — everything else was already applied when creating the
v2 files. Do NOT edit `gsa_saf.py` or any other file.

**Context:** `gsa_saf_v2.py` is a wider-range GSA variant of `gsa_saf.py`.
It already has `num_levels=6` (Issue 5 done). The only gap is that
`Run_Morris_SAF` has a one-line docstring (`"""Morris OAT against MSSP."""`)
and is missing the trajectory retention Warning section (Issue 7).

```
Open `gsa_saf_v2.py`. Do not edit any other file.

In the `Run_Morris_SAF` function, replace the current one-line docstring:

    """Morris OAT against MSSP."""

with the expanded docstring below. Preserve all existing function body code
exactly — only the docstring changes.

    """
    Morris OAT screening against Minimum SAF Selling Price (MSSP).

    Parameters
    ----------
    model : bst.Model
        BioSTEAM uncertainty model (already constructed and sampled).
    problem : dict
        SALib problem dict returned by model.problem().
    num_iterations : int
        Number of Morris trajectories to generate.
    output_suffix : str, optional
        Appended to output filenames to distinguish runs.

    Warning
    -------
    Trajectory retention degrades rapidly with per-sample failure rate.
    Each Morris trajectory block contains k+1 samples (where k = number
    of parameters). A block is discarded if any single sample fails (NaN).
    Expected retention:

        P(retention) = (1 - p)^(k+1)

    where p is the per-sample failure rate. At k=30 and p=0.05, retention
    is ~20%. Retention drops below 50% at p ≈ 2.2%. Always check NaN
    counts before interpreting sensitivity rankings. Recommended:
    num_iterations ≥ 100 for k > 20.

    Returns
    -------
    pd.DataFrame
        DataFrame with columns Feature, µ*, µ* conf, σ for each parameter.
        Also written to Output/CBP_ETJ_v2/Morris_MSSP_CBP_ETJ_SAF_v2{suffix}.xlsx.
    """

After the edit, print the full updated docstring to confirm it was applied
correctly.
```

---

## Agent A3 — Switchgrass and poplar non-IA files: NOTICE Issues 1, 4 + ethanol price lock + scale variants

**Scope:** Two files. Do NOT touch any other file.

```
Edit these two files only:
  - cbp_etj_biorefinery_switchgrass_BTR.py
  - cbp_etj_biorefinery_poplar_BTR.py

Do NOT edit cbp_etj_biorefinery.py or cbp_etj_biorefinery_43.py —
those files have already been updated.

Apply the following three fixes to BOTH files.

--- Fix 1: Issue 1 — 3-tier etj_waste_gases lookup with RuntimeError ---

In each file, find the block that locates etj_waste_gases and wires it to
FE.BT.ins[1]. It currently looks like:

    etj_waste_gases = FE.stream.search('etj_waste_gases')
    if etj_waste_gases is None:
        for s in etj_sys.outs:
            if 'waste' in s.ID.lower() or 'gas' in s.ID.lower():
                etj_waste_gases = s
                break
    if etj_waste_gases is not None:
        FE.BT.ins[1] = etj_waste_gases

Replace it entirely with:

    # Connect ETJ waste gases to BT as supplemental fuel
    # Tier 1: stream ID lookup — works if ETJ and CBP share the same flowsheet
    etj_waste_gases = FE.stream.search('etj_waste_gases')
    # Tier 2: direct unit reference — S203 is always psa_splitter per etj_no_facilities.py:176
    if etj_waste_gases is None:
        try:
            etj_waste_gases = FE.unit.S203.outs[1]
        except Exception:
            pass
    # Tier 3: scan etj_sys outlets by name pattern
    if etj_waste_gases is None:
        for s in etj_sys.outs:
            if 'waste' in s.ID.lower() or 'gas' in s.ID.lower():
                etj_waste_gases = s
                break
    if etj_waste_gases is None:
        raise RuntimeError(
            "etj_waste_gases stream could not be located via stream ID, "
            "FE.unit.S203.outs[1], or etj_sys.outs scan. "
            "FE.BT.ins[1] is disconnected — energy balance is invalid. "
            "Most likely cause: ETJ and CBP systems are registered on "
            "different flowsheets."
        )
    FE.BT.ins[1] = etj_waste_gases

--- Fix 2: Issue 4 — Explicit SAF_stream.price after solve_price ---

In each file, find the MSSP calculation block:

    MSSP_kg  = tea.solve_price(SAF_stream)
    MSSP_gal = MSSP_kg * SAF_density_kggal

Replace with:

    MSSP_kg  = tea.solve_price(SAF_stream)
    SAF_stream.price = MSSP_kg  # explicit: solve_price mutates stream price; must precede solve_IRR()
    MSSP_gal = MSSP_kg * SAF_density_kggal

--- Fix 3: Lock ethanol co-product price unconditionally at $2.15/gal (2007$) → 2024$ ---

The ethanol co-product price must be fixed at $2.15/gal (2007$) inflated
to 2024$ via PCU325193325193 (PPI Ethyl Alcohol Manufacturing), with
2007 annual average = 148.575 and 2024 annual average = 191.877.

Step A — Unconditional assignment on the splitter outlet.

Find the line immediately after the splitter is built that copies the
ethanol price from the parent stream:

    splitter.outs[0].price = FE.stream.ethanol.price   # USD/kg; set by Build_Flowsheet

Replace it with:

    # Lock ethanol co-product price at $2.15/gal (2007$) inflated to 2024$
    # via PCU325193325193 (PPI Ethyl Alcohol Manufacturing).
    # Set unconditionally — overrides whatever Build_Flowsheet() placed on
    # FE.stream.ethanol so the target price is guaranteed at runtime.
    splitter.outs[0].price = 2.15 * (191.877 / 148.575) / ethanol_density_kggal
    # USD/kg; 191.877 = PCU325193325193 2024 annual avg; 148.575 = 2007 annual avg

Step B — Update the fallback block to also use $2.15.

Find the ethanol co-product fallback block:

    if ethanol_product.price == 0:
        # Restore: $0.67/gal (2007$) × PCU325193325193 inflation × gal→kg
        ethanol_product.price = (0.67 * (191.877 / 148.575) / ethanol_density_kggal)

Replace it with:

    if ethanol_product.price == 0:
        # Restore: $2.15/gal (2007$) × PCU325193325193 (Ethyl Alcohol Mfg PPI) × gal→kg
        # 191.877 = 2024 annual avg; 148.575 = 2007 annual avg → 2024$ ≈ $2.777/gal
        ethanol_product.price = (2.15 * (191.877 / 148.575) / ethanol_density_kggal)

--- Fix 4: Standardise N_samples to 7000 ---

In each file's `__main__` runner block, find the Run_simulation_SAF call
(currently N_samples=2000) and replace with N_samples=7000:

    simulations.append(Run_simulation_SAF(m, N_samples=7000, rule='L'))

Apply to both files.


--- Fix 5 (formerly A8): Scale sensitivity variants ---

Immediately before the `Construct_Model_At_Scales_SAF` call in the
`__main__` block, add:

    SCALE_RANGES = [5, 7, 10, 15, 20]   # → 0.5×, 0.7×, 1.0×, 1.5×, 2.0× baseline
    SCALE_LABELS = [
        'scale_050pct',   # 0.5× baseline throughput
        'scale_070pct',   # 0.7× baseline throughput
        'scale_100pct',   # 1.0× baseline (original single-scale result)
        'scale_150pct',   # 1.5× baseline throughput
        'scale_200pct',   # 2.0× baseline throughput
    ]

Then replace the existing single-scale call:

    models = Construct_Model_At_Scales_SAF(
        [10], integrated_sys, FE, tea, baseline, feedstock_name='<feedstock>'
    )

with:

    models = Construct_Model_At_Scales_SAF(
        SCALE_RANGES, integrated_sys, FE, tea, baseline,
        feedstock_name='<feedstock>'
    )

Replace the simulation/visualization loop:

    simulations = []
    for m in models:
        simulations.append(Run_simulation_SAF(m, N_samples=7000, rule='L'))

    for countvar, sim in enumerate(simulations):
        Visualization_SAF(sim[0], str(countvar))

with:

    simulations = []
    for m in models:
        simulations.append(Run_simulation_SAF(m, N_samples=7000, rule='L'))

    for scale_label, sim in zip(SCALE_LABELS, simulations):
        Visualization_SAF(sim[0], scale_label)

If a Morris screening loop is present, replace `countvar` with `scale_label`
there too, including in the output plot filename:

    for scale_label, sim in zip(SCALE_LABELS, simulations):
        ...
        morris_plot_path = str(
            _OUTPUT_DIR / f'Morris_mustar_sigma_CBP_ETJ_{scale_label}.png'
        )

--- Verification ---

After all edits to both files, for each file print a summary showing:
  - File name
  - Each changed block: old code → new code
  - The computed ethanol price in USD/gal (should be ≈ $2.777/gal)
  - Confirmed N_samples value
  - `SCALE_RANGES = [5, 7, 10, 15, 20]` present
  - `Visualization_SAF` called with `scale_label` not `str(countvar)`

## Agent A4 — `cbp_etj_biorefinery_cornstover_inflation_adjusted.py`: 2025$→2024$ + ethanol price lock + scale variants

**Scope:** Single file only.

```
Edit cbp_etj_biorefinery_cornstover_inflation_adjusted.py only.
Do not touch any other file.

This file currently targets a 2025$ price basis. Convert it fully to 2024$.

The PPI CSV files are located in the same repository. Before applying any
computed ratio, read the corresponding CSV file to calculate the annual
averages yourself. If any computed value differs from the cross-check
values shown below by more than 1%, use your computed value and flag the
discrepancy.

--- Change 1: Electricity price 2025→2024 ---

Find:
    electricity_price: float = 0.08608  # ... 2025 annual avg

Replace with:
    electricity_price: float = 0.0813   # USD/kWh; EIA Table 5.3, 2024 annual avg

--- Change 2: Natural gas price 2025→2024 ---

Read "Henry Hub Natural Gas Spot Price.csv". Compute the 2024 annual
average in $/MMBtu, convert to USD/kg methane
(1 MMBtu = 21.5 kg methane approximately; use exact value from the
conversion already present in the codebase if available).

Find:
    FE.BT.natural_gas_price = 0.1768
    # ... MHHNGSP 2025 annual average $3.527/MMBtu → $0.1768/kg

Replace with the 2024 value you computed, e.g.:
    FE.BT.natural_gas_price = 0.110
    # MHHNGSP 2024 annual average $2.196/MMBtu → $0.110/kg
(Cross-check: expect ~$0.110/kg for 2024)

--- Change 3: CBP stream multipliers 2025→2024 ---

The current multipliers adjust four streams from the WPU0613 2007→2024
blanket level (1.8589) to their own 2007→2025 specific index levels.
Replace them with multipliers that target 2007→2024 specific levels.

For each stream, read its CSV, compute:
    multiplier = (specific_2024_avg / specific_2007_avg) / 1.8589

Apply to these streams (cross-check values in parentheses):

  DAP — read "Producer Price Index by Industry Phosphatic Fertilizer Manufacturing.csv"
    FE.stream.DAP.price *= <computed>     # (cross-check: ≈ 0.9459)
    # PCU325312325312: (2024_avg / 2007_avg) / 1.8589

  CSL — read "Producer Price Index by Commodity Farm Products Corn.csv"
    FE.stream.CSL.price *= <computed>     # (cross-check: ≈ 0.7698)
    # WPU012202: (2024_avg / 2007_avg) / 1.8589

  NaOH — read "Producer Price Index by Industry Other Basic Inorganic Chemical Manufacturing Sodium Hydroxide.csv"
    FE.stream.NaOH.price *= <computed>    # (cross-check: ≈ 0.9116)
    # PCU3251803251804: (2024_avg / 2007_avg) / 1.8589

  Denaturant — read "Producer Price Index by Commodity Fuels and Related Products and Power Gasoline.csv"
    FE.stream.denaturant.price *= <computed>  # (cross-check: ≈ 0.6406)
    # WPU0571: (2024_avg / 2007_avg) / 1.8589

Update all inline comments to say "2024" and show the new ratio.

--- Change 4: ETJ catalyst prices 2025→2024 ---

Read:
  - "Producer Price Index by Commodity Chemicals and Allied Products Industrial Chemicals.csv"
    (WPU061, for R201 dehydration catalyst)
  - "Producer Price Index by Commodity Metals and Metal Products Nonferrous Metals.csv"
    (WPU102, for R202 and R203)

Compute 2022 and 2024 annual averages from each. Then set:
    FE.R201.catalyst_price = 36.81 * (WPU061_2024 / WPU061_2022)   # (cross-check: ≈ $32.97/kg)
    FE.R202.catalyst_price = 158.4 * (WPU102_2024 / WPU102_2022)   # (cross-check: ≈ $162.56/kg)
    FE.R203.catalyst_price = 59.12 * (WPU102_2024 / WPU102_2022)   # (cross-check: ≈ $60.66/kg)

Update inline comments accordingly.

--- Change 5: ETJ product stream prices 2025→2024 ---

Read:
  - "Producer Price Index by Commodity Chemicals and Allied Products Argon and Hydrogen.csv"
    (WPU06790309, for Hydrogen_In)
  - "BASF_naphtha_annual.csv" (for RN renewable naphtha)
  - "Diesel_Spot_price.csv" (for RD renewable diesel)

Compute 2022 and 2024 annual averages from each. Then set:
    FE.stream.Hydrogen_In.price = 8.46  * (WPU06790309_2024 / WPU06790309_2022)  # (cross-check: ≈ $9.846/kg)
    FE.stream.RN.price          = 0.71  * (BASF_naphtha_2024 / BASF_naphtha_2022) # (cross-check: ≈ $0.639/kg)
    FE.stream.RD.price          = 1.888 * (diesel_2024 / diesel_2022)              # (cross-check: ≈ $1.451/kg)

Update inline comments accordingly.

--- Change 6: Cornstover feedstock price 2025→2024 ---

Read "Producer Price Index by Commodity Farm Products Corn.csv" (WPU012202).
Compute 2022 and 2024 annual averages. Then update:

  In the function signature default:
    cornstover_price: float = 70/907.15 * (WPU012202_2024 / WPU012202_2022)
    # cross-check: WPU012202 2024 avg ≈ 209.691; 2022 avg ≈ 289.609

  In the post-Build_Flowsheet override:
    FE.stream["cornstover"].price = 70/907.15 * (WPU012202_2024 / WPU012202_2022)

Update all inline comments.

--- Change 7: Lock ethanol co-product price unconditionally at $2.15/gal (2007$) → 2024$ ---

Step A — Unconditional assignment on the splitter outlet.

Find the line after the splitter is built that reads:
    splitter.outs[0].price = FE.stream.ethanol.price   # USD/kg; set by Build_Flowsheet

Replace with:
    # Lock ethanol co-product price at $2.15/gal (2007$) inflated to 2024$
    # via PCU325193325193 (PPI Ethyl Alcohol Manufacturing).
    # Set unconditionally — overrides whatever Build_Flowsheet() placed on
    # FE.stream.ethanol so the target price is guaranteed at runtime.
    splitter.outs[0].price = 2.15 * (191.877 / 148.575) / ethanol_density_kggal
    # USD/kg; 191.877 = PCU325193325193 2024 annual avg; 148.575 = 2007 annual avg

Step B — Update the fallback block:

    if ethanol_product.price == 0:
        # Restore: $2.15/gal (2007$) × PCU325193325193 (Ethyl Alcohol Mfg PPI) × gal→kg
        # 191.877 = 2024 annual avg; 148.575 = 2007 annual avg → 2024$ ≈ $2.777/gal
        ethanol_product.price = (2.15 * (191.877 / 148.575) / ethanol_density_kggal)

--- Change 8: Update module docstring and print banner ---

  - Change "Price basis (2025$)" → "Price basis (2024$)" in the module docstring.
  - Update all price descriptions in the docstring to reflect the new 2024$ values
    and index ratios.
  - Change the print banner from "(2025$ IA)" → "(2024$ IA)".

--- Change 9: Standardise N_samples to 7000 ---

In the `__main__` runner block, find the Run_simulation_SAF call and set
N_samples=7000:

    simulations.append(Run_simulation_SAF(m, N_samples=7000, rule='L'))


--- Change 10 (formerly A8): Scale sensitivity variants ---

Immediately before the `Construct_Model_At_Scales_SAF` call in the
`__main__` block, add:

    SCALE_RANGES = [5, 7, 10, 15, 20]   # → 0.5×, 0.7×, 1.0×, 1.5×, 2.0× baseline
    SCALE_LABELS = [
        'scale_050pct',   # 0.5× baseline throughput
        'scale_070pct',   # 0.7× baseline throughput
        'scale_100pct',   # 1.0× baseline (original single-scale result)
        'scale_150pct',   # 1.5× baseline throughput
        'scale_200pct',   # 2.0× baseline throughput
    ]

Then replace the existing single-scale call:

    models = Construct_Model_At_Scales_SAF(
        [10], integrated_sys, FE, tea, baseline, feedstock_name='<feedstock>'
    )

with:

    models = Construct_Model_At_Scales_SAF(
        SCALE_RANGES, integrated_sys, FE, tea, baseline,
        feedstock_name='<feedstock>'
    )

Replace the simulation/visualization loop:

    simulations = []
    for m in models:
        simulations.append(Run_simulation_SAF(m, N_samples=7000, rule='L'))

    for countvar, sim in enumerate(simulations):
        Visualization_SAF(sim[0], str(countvar))

with:

    simulations = []
    for m in models:
        simulations.append(Run_simulation_SAF(m, N_samples=7000, rule='L'))

    for scale_label, sim in zip(SCALE_LABELS, simulations):
        Visualization_SAF(sim[0], scale_label)

If a Morris screening loop is present, replace `countvar` with `scale_label`
there too, including in the output plot filename:

    for scale_label, sim in zip(SCALE_LABELS, simulations):
        ...
        morris_plot_path = str(
            _OUTPUT_DIR / f'Morris_mustar_sigma_CBP_ETJ_{scale_label}.png'
        )

--- Verification ---

After all changes, print a summary table:
  parameter | old value | new value | CSV file used | computed ratio
for every numeric value that was changed.
Also print the computed ethanol price in USD/gal (should be ≈ $2.777/gal)
and confirm N_samples=7000.
Confirm SCALE_RANGES = [5, 7, 10, 15, 20] and Visualization_SAF
called with scale_label.
```

---

## Agent A5 — `cbp_etj_biorefinery_switchgrass_BTR_inflation_adjusted.py`: 2025$→2024$ + ethanol price lock + scale variants

**Scope:** Single file only.

```
Edit cbp_etj_biorefinery_switchgrass_BTR_inflation_adjusted.py only.
Do not touch any other file.

This file currently targets a 2025$ price basis. Convert it fully to 2024$.

The PPI CSV files are located in the same repository. Before applying any
computed ratio, read the corresponding CSV file to calculate the annual
averages yourself. If any computed value differs from the cross-check
values shown below by more than 1%, use your computed value and flag the
discrepancy.

--- Change 1: Electricity price 2025→2024 ---

Find:
    electricity_price: float = 0.08608  # ... 2025 annual avg

Replace with:
    electricity_price: float = 0.0813   # USD/kWh; EIA Table 5.3, 2024 annual avg

--- Change 2: Natural gas price 2025→2024 ---

Read "Henry Hub Natural Gas Spot Price.csv". Compute the 2024 annual
average in $/MMBtu and convert to USD/kg using the conversion already
present in the codebase.

Find:
    FE.BT.natural_gas_price = 0.1768

Replace with the 2024 value (cross-check: ≈ 0.110) and update the comment.

--- Change 3: CBP stream multipliers 2025→2024 ---

Same methodology as the cornstover IA agent. For each stream read its CSV,
compute multiplier = (specific_2024_avg / specific_2007_avg) / 1.8589,
and apply:

  DAP — "Producer Price Index by Industry Phosphatic Fertilizer Manufacturing.csv"
    FE.stream.DAP.price         *= <computed>   # (cross-check: ≈ 0.9459)

  CSL — "Producer Price Index by Commodity Farm Products Corn.csv"
    FE.stream.CSL.price         *= <computed>   # (cross-check: ≈ 0.7698)

  NaOH — "Producer Price Index by Industry Other Basic Inorganic Chemical Manufacturing Sodium Hydroxide.csv"
    FE.stream.NaOH.price        *= <computed>   # (cross-check: ≈ 0.9116)

  Denaturant — "Producer Price Index by Commodity Fuels and Related Products and Power Gasoline.csv"
    FE.stream.denaturant.price  *= <computed>   # (cross-check: ≈ 0.6406)

Update all inline comments to say "2024" and show the new ratio.

--- Change 4: ETJ catalyst prices 2025→2024 ---

Same as cornstover IA agent. Read:
  - "Producer Price Index by Commodity Chemicals and Allied Products Industrial Chemicals.csv" (WPU061)
  - "Producer Price Index by Commodity Metals and Metal Products Nonferrous Metals.csv" (WPU102)

Compute 2022 and 2024 annual averages. Then set:
    FE.R201.catalyst_price = 36.81 * (WPU061_2024 / WPU061_2022)   # (cross-check: ≈ $32.97/kg)
    FE.R202.catalyst_price = 158.4 * (WPU102_2024 / WPU102_2022)   # (cross-check: ≈ $162.56/kg)
    FE.R203.catalyst_price = 59.12 * (WPU102_2024 / WPU102_2022)   # (cross-check: ≈ $60.66/kg)

--- Change 5: ETJ product stream prices 2025→2024 ---

Same as cornstover IA agent. Read:
  - "Producer Price Index by Commodity Chemicals and Allied Products Argon and Hydrogen.csv" (WPU06790309)
  - "BASF_naphtha_annual.csv"
  - "Diesel_Spot_price.csv"

Compute 2022 and 2024 annual averages. Then set:
    FE.stream.Hydrogen_In.price = 8.46  * (WPU06790309_2024 / WPU06790309_2022)  # (cross-check: ≈ $9.846/kg)
    FE.stream.RN.price          = 0.71  * (BASF_naphtha_2024 / BASF_naphtha_2022) # (cross-check: ≈ $0.639/kg)
    FE.stream.RD.price          = 1.888 * (diesel_2024 / diesel_2022)              # (cross-check: ≈ $1.451/kg)

--- Change 6: Switchgrass feedstock price 2025→2024 ---

Read "Producer Price Index by Commodity Farm Products.csv" (WPU01).
Compute 2022 and 2024 annual averages. Then update:

  In the function signature default:
    switchgrass_price: float = 70/907.15 * (WPU01_2024 / WPU01_2022)
    # cross-check: WPU01 2024 avg ≈ 222.757; 2022 avg ≈ 250.700

  In the post-Build_Flowsheet override:
    FE.stream["switchgrass"].price = 70/907.15 * (WPU01_2024 / WPU01_2022)

Note: the non-IA sibling already uses WPU01 2024 values (222.757/250.700)
— the result here should match that file exactly.

--- Change 7: Lock ethanol co-product price unconditionally at $2.15/gal (2007$) → 2024$ ---

Step A — Unconditional assignment on the splitter outlet.

Find the line after the splitter is built that reads:
    splitter.outs[0].price = FE.stream.ethanol.price   # USD/kg; set by Build_Flowsheet

Replace with:
    # Lock ethanol co-product price at $2.15/gal (2007$) inflated to 2024$
    # via PCU325193325193 (PPI Ethyl Alcohol Manufacturing).
    # Set unconditionally — overrides whatever Build_Flowsheet() placed on
    # FE.stream.ethanol so the target price is guaranteed at runtime.
    splitter.outs[0].price = 2.15 * (191.877 / 148.575) / ethanol_density_kggal
    # USD/kg; 191.877 = PCU325193325193 2024 annual avg; 148.575 = 2007 annual avg

Step B — Update the fallback block:

    if ethanol_product.price == 0:
        # Restore: $2.15/gal (2007$) × PCU325193325193 (Ethyl Alcohol Mfg PPI) × gal→kg
        # 191.877 = 2024 annual avg; 148.575 = 2007 annual avg → 2024$ ≈ $2.777/gal
        ethanol_product.price = (2.15 * (191.877 / 148.575) / ethanol_density_kggal)

--- Change 8: Update module docstring and print banner ---

  - Change "Price basis (2025$)" → "Price basis (2024$)" in the module docstring.
  - Update all price descriptions and index ratios to reflect the 2024$ values.
  - Change the print banner from "(2025$ IA)" → "(2024$ IA)".

--- Change 9: Standardise N_samples to 7000 ---

In the `__main__` runner block, find the Run_simulation_SAF call and set
N_samples=7000:

    simulations.append(Run_simulation_SAF(m, N_samples=7000, rule='L'))


--- Change 10 (formerly A8): Scale sensitivity variants ---

Immediately before the `Construct_Model_At_Scales_SAF` call in the
`__main__` block, add:

    SCALE_RANGES = [5, 7, 10, 15, 20]   # → 0.5×, 0.7×, 1.0×, 1.5×, 2.0× baseline
    SCALE_LABELS = [
        'scale_050pct',   # 0.5× baseline throughput
        'scale_070pct',   # 0.7× baseline throughput
        'scale_100pct',   # 1.0× baseline (original single-scale result)
        'scale_150pct',   # 1.5× baseline throughput
        'scale_200pct',   # 2.0× baseline throughput
    ]

Then replace the existing single-scale call:

    models = Construct_Model_At_Scales_SAF(
        [10], integrated_sys, FE, tea, baseline, feedstock_name='<feedstock>'
    )

with:

    models = Construct_Model_At_Scales_SAF(
        SCALE_RANGES, integrated_sys, FE, tea, baseline,
        feedstock_name='<feedstock>'
    )

Replace the simulation/visualization loop:

    simulations = []
    for m in models:
        simulations.append(Run_simulation_SAF(m, N_samples=7000, rule='L'))

    for countvar, sim in enumerate(simulations):
        Visualization_SAF(sim[0], str(countvar))

with:

    simulations = []
    for m in models:
        simulations.append(Run_simulation_SAF(m, N_samples=7000, rule='L'))

    for scale_label, sim in zip(SCALE_LABELS, simulations):
        Visualization_SAF(sim[0], scale_label)

If a Morris screening loop is present, replace `countvar` with `scale_label`
there too, including in the output plot filename:

    for scale_label, sim in zip(SCALE_LABELS, simulations):
        ...
        morris_plot_path = str(
            _OUTPUT_DIR / f'Morris_mustar_sigma_CBP_ETJ_{scale_label}.png'
        )

--- Verification ---

After all changes, print a summary table:
  parameter | old value | new value | CSV file used | computed ratio
for every numeric value that was changed.
Also print the computed ethanol price in USD/gal (should be ≈ $2.777/gal)
and confirm N_samples=7000.
Confirm SCALE_RANGES = [5, 7, 10, 15, 20] and Visualization_SAF
called with scale_label.
```

---

## Agent A6 — `cbp_etj_biorefinery_poplar_BTR_inflation_adjusted.py`: 2025$→2024$ + ethanol price lock + scale variants

**Scope:** Single file only.

```
Edit cbp_etj_biorefinery_poplar_BTR_inflation_adjusted.py only.
Do not touch any other file.

This file currently targets a 2025$ price basis. Convert it fully to 2024$.

The PPI CSV files are located in the same repository. Before applying any
computed ratio, read the corresponding CSV file to calculate the annual
averages yourself. If any computed value differs from the cross-check
values shown below by more than 1%, use your computed value and flag the
discrepancy.

--- Change 1: Electricity price 2025→2024 ---

Find:
    electricity_price: float = 0.08608  # ... 2025 annual avg

Replace with:
    electricity_price: float = 0.0813   # USD/kWh; EIA Table 5.3, 2024 annual avg

--- Change 2: Natural gas price 2025→2024 ---

Read "Henry Hub Natural Gas Spot Price.csv". Compute the 2024 annual
average in $/MMBtu and convert to USD/kg using the conversion already
present in the codebase.

Find:
    FE.BT.natural_gas_price = 0.1768

Replace with the 2024 value (cross-check: ≈ 0.110) and update the comment.

--- Change 3: CBP stream multipliers 2025→2024 ---

Same methodology as the cornstover IA agent. For each stream read its CSV,
compute multiplier = (specific_2024_avg / specific_2007_avg) / 1.8589,
and apply:

  DAP — "Producer Price Index by Industry Phosphatic Fertilizer Manufacturing.csv"
    FE.stream.DAP.price         *= <computed>   # (cross-check: ≈ 0.9459)

  CSL — "Producer Price Index by Commodity Farm Products Corn.csv"
    FE.stream.CSL.price         *= <computed>   # (cross-check: ≈ 0.7698)

  NaOH — "Producer Price Index by Industry Other Basic Inorganic Chemical Manufacturing Sodium Hydroxide.csv"
    FE.stream.NaOH.price        *= <computed>   # (cross-check: ≈ 0.9116)

  Denaturant — "Producer Price Index by Commodity Fuels and Related Products and Power Gasoline.csv"
    FE.stream.denaturant.price  *= <computed>   # (cross-check: ≈ 0.6406)

Update all inline comments to say "2024" and show the new ratio.

--- Change 4: ETJ catalyst prices 2025→2024 ---

Same as cornstover IA agent. Read:
  - "Producer Price Index by Commodity Chemicals and Allied Products Industrial Chemicals.csv" (WPU061)
  - "Producer Price Index by Commodity Metals and Metal Products Nonferrous Metals.csv" (WPU102)

Compute 2022 and 2024 annual averages. Then set:
    FE.R201.catalyst_price = 36.81 * (WPU061_2024 / WPU061_2022)   # (cross-check: ≈ $32.97/kg)
    FE.R202.catalyst_price = 158.4 * (WPU102_2024 / WPU102_2022)   # (cross-check: ≈ $162.56/kg)
    FE.R203.catalyst_price = 59.12 * (WPU102_2024 / WPU102_2022)   # (cross-check: ≈ $60.66/kg)

--- Change 5: ETJ product stream prices 2025→2024 ---

Same as cornstover IA agent. Read:
  - "Producer Price Index by Commodity Chemicals and Allied Products Argon and Hydrogen.csv" (WPU06790309)
  - "BASF_naphtha_annual.csv"
  - "Diesel_Spot_price.csv"

Compute 2022 and 2024 annual averages. Then set:
    FE.stream.Hydrogen_In.price = 8.46  * (WPU06790309_2024 / WPU06790309_2022)  # (cross-check: ≈ $9.846/kg)
    FE.stream.RN.price          = 0.71  * (BASF_naphtha_2024 / BASF_naphtha_2022) # (cross-check: ≈ $0.639/kg)
    FE.stream.RD.price          = 1.888 * (diesel_2024 / diesel_2022)              # (cross-check: ≈ $1.451/kg)

--- Change 6: Poplar feedstock price 2025→2024 ---

Read "Producer Price Index by Commodity Lumber and Wood Products Hardwood Lumber.csv" (WPU0812).
Compute 2022 and 2024 annual averages. Then update:

  In the function signature default:
    poplar_price: float = 70/907.185 * (WPU0812_2024 / WPU0812_2022)
    # cross-check: WPU0812 2024 avg ≈ 263.337; 2022 avg ≈ 289.664

  In the post-Build_Flowsheet override:
    FE.stream["poplar"].price = 70/907.185 * (WPU0812_2024 / WPU0812_2022)

Note: the non-IA sibling already uses WPU0812 2024 values (263.337/289.664)
— the result here should match that file exactly.

--- Change 7: Lock ethanol co-product price unconditionally at $2.15/gal (2007$) → 2024$ ---

Step A — Unconditional assignment on the splitter outlet.

Find the line after the splitter is built that reads:
    splitter.outs[0].price = FE.stream.ethanol.price   # USD/kg; set by Build_Flowsheet

Replace with:
    # Lock ethanol co-product price at $2.15/gal (2007$) inflated to 2024$
    # via PCU325193325193 (PPI Ethyl Alcohol Manufacturing).
    # Set unconditionally — overrides whatever Build_Flowsheet() placed on
    # FE.stream.ethanol so the target price is guaranteed at runtime.
    splitter.outs[0].price = 2.15 * (191.877 / 148.575) / ethanol_density_kggal
    # USD/kg; 191.877 = PCU325193325193 2024 annual avg; 148.575 = 2007 annual avg

Step B — Update the fallback block:

    if ethanol_product.price == 0:
        # Restore: $2.15/gal (2007$) × PCU325193325193 (Ethyl Alcohol Mfg PPI) × gal→kg
        # 191.877 = 2024 annual avg; 148.575 = 2007 annual avg → 2024$ ≈ $2.777/gal
        ethanol_product.price = (2.15 * (191.877 / 148.575) / ethanol_density_kggal)

--- Change 8: Update module docstring and print banner ---

  - Change "Price basis (2025$)" → "Price basis (2024$)" in the module docstring.
  - Update all price descriptions and index ratios to reflect the 2024$ values.
  - Change the print banner from "(2025$ IA)" → "(2024$ IA)".

--- Change 9: Standardise N_samples to 7000 ---

In the `__main__` runner block, find the Run_simulation_SAF call and set
N_samples=7000:

    simulations.append(Run_simulation_SAF(m, N_samples=7000, rule='L'))


--- Change 10 (formerly A8): Scale sensitivity variants ---

Immediately before the `Construct_Model_At_Scales_SAF` call in the
`__main__` block, add:

    SCALE_RANGES = [5, 7, 10, 15, 20]   # → 0.5×, 0.7×, 1.0×, 1.5×, 2.0× baseline
    SCALE_LABELS = [
        'scale_050pct',   # 0.5× baseline throughput
        'scale_070pct',   # 0.7× baseline throughput
        'scale_100pct',   # 1.0× baseline (original single-scale result)
        'scale_150pct',   # 1.5× baseline throughput
        'scale_200pct',   # 2.0× baseline throughput
    ]

Then replace the existing single-scale call:

    models = Construct_Model_At_Scales_SAF(
        [10], integrated_sys, FE, tea, baseline, feedstock_name='<feedstock>'
    )

with:

    models = Construct_Model_At_Scales_SAF(
        SCALE_RANGES, integrated_sys, FE, tea, baseline,
        feedstock_name='<feedstock>'
    )

Replace the simulation/visualization loop:

    simulations = []
    for m in models:
        simulations.append(Run_simulation_SAF(m, N_samples=7000, rule='L'))

    for countvar, sim in enumerate(simulations):
        Visualization_SAF(sim[0], str(countvar))

with:

    simulations = []
    for m in models:
        simulations.append(Run_simulation_SAF(m, N_samples=7000, rule='L'))

    for scale_label, sim in zip(SCALE_LABELS, simulations):
        Visualization_SAF(sim[0], scale_label)

If a Morris screening loop is present, replace `countvar` with `scale_label`
there too, including in the output plot filename:

    for scale_label, sim in zip(SCALE_LABELS, simulations):
        ...
        morris_plot_path = str(
            _OUTPUT_DIR / f'Morris_mustar_sigma_CBP_ETJ_{scale_label}.png'
        )

--- Verification ---

After all changes, print a summary table:
  parameter | old value | new value | CSV file used | computed ratio
for every numeric value that was changed.
Also print the computed ethanol price in USD/gal (should be ≈ $2.777/gal)
and confirm N_samples=7000.
Confirm SCALE_RANGES = [5, 7, 10, 15, 20] and Visualization_SAF
called with scale_label.
```

---

## Agent A7 — Parallel runner and MSSP comparison plot

**Scope:** Create two new files:
- `run_all_scenarios_parallel.py` — runs all six biorefinery scenarios in
  parallel subprocesses and collects results
- `plot_mssp_comparison.py` — loads the Monte Carlo output Excel files from
  all six scenarios and produces a single seaborn KDE PDF comparison plot

Do not modify any existing biorefinery or GSA files.

```
Create two new scripts in the CBP_Biorefinery/ root directory (the same
directory that contains gsa_saf.py and cbp_reactor.py).

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
FILE 1: run_all_scenarios_parallel.py
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

This script runs all six biorefinery scenario scripts as independent
subprocesses in parallel using Python's `concurrent.futures.ProcessPoolExecutor`
(or `subprocess` + `concurrent.futures.ThreadPoolExecutor` if inter-process
BioSTEAM flowsheet isolation is a concern — prefer subprocess so each
scenario gets a clean Python interpreter with no shared BioSTEAM state).

The six scenario modules and their locations are:

  Scenario label            | Script file                                              | Feedstock dir
  --------------------------|----------------------------------------------------------|---------------------
  Cornstover (non-IA)       | Biorefinery grouped by feedstock choice/Cornstover/      | cbp_etj_biorefinery.py (or cbp_etj_biorefinery_43.py)
  Cornstover IA             | Biorefinery grouped by feedstock choice/Cornstover/      | cbp_etj_biorefinery_cornstover_inflation_adjusted.py
  Switchgrass BTR (non-IA)  | Biorefinery grouped by feedstock choice/Switchgrass/     | cbp_etj_biorefinery_switchgrass_BTR.py
  Switchgrass BTR IA        | Biorefinery grouped by feedstock choice/Switchgrass/     | cbp_etj_biorefinery_switchgrass_BTR_inflation_adjusted.py
  Poplar BTR (non-IA)       | Biorefinery grouped by feedstock choice/Poplar/          | cbp_etj_biorefinery_poplar_BTR.py
  Poplar BTR IA             | Biorefinery grouped by feedstock choice/Poplar/          | cbp_etj_biorefinery_poplar_BTR_inflation_adjusted.py

Each script already has a `if __name__ == '__main__':` block that runs the
full simulation and writes its Monte Carlo output Excel files to its own
_OUTPUT_DIR. After agents A3–A6 complete, each script's `__main__` block
will already be set to N_samples=7000. The parallel runner should simply
invoke each script as a subprocess with `python <script_path>` and capture
stdout/stderr — no N_samples argument needs to be passed.

Requirements:

1. Resolve all script paths relative to this file's location using pathlib
   — do not hardcode absolute paths.

2. Run all six scenarios in parallel. Use `concurrent.futures.ThreadPoolExecutor`
   with `max_workers=6` to launch subprocesses (one thread per scenario,
   each thread calls `subprocess.run`). This avoids BioSTEAM global
   flowsheet conflicts that arise when multiple scenarios are imported into
   the same Python process.

3. For each scenario, capture stdout and stderr separately. Stream stdout
   lines to the console in real time with a scenario-label prefix so runs
   can be distinguished (e.g. `[Cornstover IA]  MSSP: $X.XXX/gal SAF`).
   Do NOT suppress output — the biorefinery scripts print progress and
   convergence info that is useful to monitor.

4. After all subprocesses complete, print a summary table showing for each
   scenario:
     - Scenario label
     - Return code (0 = success, non-zero = failed)
     - Wall-clock time (seconds)
     - Last MSSP line from stdout if present (grep for "MSSP:")

5. If any scenario exits with a non-zero return code, print its full stderr
   and raise a RuntimeError listing the failed scenarios so the issue is
   immediately visible.

6. At the top of the file include a MODULE-LEVEL DOCSTRING that explains:
   - What the script does
   - That BioSTEAM scenarios must each run in their own subprocess to avoid
     global flowsheet contamination
   - How to run: `python run_all_scenarios_parallel.py`
   - Expected wall-clock time (note that each scenario takes ~5–20 min
     depending on N_samples; all six run concurrently)

7. Make the script importable as a library (all execution under
   `if __name__ == '__main__'`) so plot_mssp_comparison.py can import the
   path constants without triggering a full run.

8. Export a module-level dict `SCENARIO_OUTPUT_DIRS` mapping each scenario
   label (str) to its _OUTPUT_DIR Path, so `plot_mssp_comparison.py` can
   import it without re-specifying paths. The output directories are:

     'Cornstover'         : _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ'
     'Cornstover IA'      : _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_IA'
     'Switchgrass BTR'    : _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_Switchgrass_BTR'
     'Switchgrass BTR IA' : _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_Switchgrass_BTR_IA'
     'Poplar BTR'         : _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_Poplar_BTR'
     'Poplar BTR IA'      : _CBP_BIOREFINERY / 'Output' / 'CBP_ETJ_Poplar_BTR_IA'

   (These match the _OUTPUT_DIR values set in each biorefinery script.)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
FILE 2: plot_mssp_comparison.py
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

This script loads the Monte Carlo uncertainty Excel workbooks written by
each scenario, extracts the MSSP column, and plots all six KDE PDFs on a
single seaborn figure.

Requirements:

1. Import SCENARIO_OUTPUT_DIRS from run_all_scenarios_parallel (so paths
   are defined in one place only).

2. For each scenario, find its Uncertainty Excel workbooks. After Agent A8
   runs, each scenario will have **five** workbooks, one per scale:
     Uncertainty_*_scale_050pct.xlsx
     Uncertainty_*_scale_070pct.xlsx
     Uncertainty_*_scale_100pct.xlsx
     Uncertainty_*_scale_150pct.xlsx
     Uncertainty_*_scale_200pct.xlsx
   Use glob with pattern `Uncertainty_*_scale_*.xlsx` to find all matching
   files in each output directory. Sort results by scale label so they are
   processed in ascending order. If no scale-labelled files exist yet (A8
   not yet run), fall back to `Uncertainty_*.xlsx` (the legacy single-scale
   file) with a printed warning.

3. The MSSP column has a pandas MultiIndex header. The column tuple is:
     ('-', 'Minimum SAF selling price [USD/Gal]')
   Read the Excel file with `pd.read_excel(..., header=[0,1])` and extract
   this column. Drop NaN rows before plotting.

4. Plot all KDE PDFs on a single figure using seaborn:

   - The plot will contain up to 30 curves (6 scenarios × 5 scales). To
     keep it readable, use **color** to distinguish scenario (feedstock +
     IA/non-IA) and **linestyle** to distinguish scale:
       scale_050pct → dotted   (`':' `)
       scale_070pct → dashed   (`'--'`)
       scale_100pct → solid    (`'-' `)  ← baseline
       scale_150pct → dash-dot (`'-.'`)
       scale_200pct → loosely dashed (linewidth=1.5, dashes=(5,2))
   - Color palette (same as before):
       Cornstover      : steelblue  (solid/dashed for non-IA / IA)
       Switchgrass BTR : darkorange (solid/dashed for non-IA / IA)
       Poplar BTR      : forestgreen (solid/dashed for non-IA / IA)
     Distinguish non-IA vs IA within each feedstock color by opacity:
       non-IA: alpha=1.0; IA: alpha=0.6
   - Use `sns.kdeplot` with `fill=False` (lines only).
   - Legend: place outside the plot to the right. Group by scenario first,
     then list scales within each group. Label format:
       '<Scenario> — <scale_label>'
     e.g. 'Cornstover — scale_100pct (baseline)'
     Mark the scale_100pct entries with '(baseline)' in the label.
   - Add a vertical dashed grey line at `SAF_MARKET_PRICE_GAL = 3.00`
     annotated 'Market SAF ~$3.00/gal'.
   - x-axis: "Minimum SAF Selling Price (USD/gal)"
   - y-axis: "Probability Density"
   - Title: "MSSP Distribution — All Feedstock Scenarios × Scales (2024$ basis)"
   - Figure size: (14, 6) inches, dpi=150.
   - Save to:
       _CBP_BIOREFINERY / 'Output' / 'MSSP_comparison_all_scenarios_scales.png'
     and display with plt.show().

   Additionally produce a **second figure** showing only the baseline
   scale (scale_100pct) for all six scenarios on the same axes — this is
   a cleaner version for the main paper figure. Save as:
       _CBP_BIOREFINERY / 'Output' / 'MSSP_comparison_baseline_only.png'

5. Print a summary statistics table to stdout before saving the figure,
   showing for each (scenario, scale) combination:
     - Scenario label
     - Scale label
     - N samples loaded (after NaN drop)
     - Mean MSSP (USD/gal)
     - Median MSSP (USD/gal)
     - P5 (5th percentile)
     - P95 (95th percentile)

6. Handle missing output files gracefully: if a scenario's output directory
   does not exist or contains no matching Uncertainty_*_scale_*.xlsx files,
   skip that scenario/scale combination with a printed warning rather than
   crashing. This allows partial plots while scenarios are still running.

7. Make the script runnable standalone (`python plot_mssp_comparison.py`)
   and also importable. All execution under `if __name__ == '__main__'`.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
VERIFICATION
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

After creating both files:

1. Run `python -c "import run_all_scenarios_parallel; print('import OK')"` to
   confirm the module is importable without triggering simulation runs.

2. Run `python -c "import plot_mssp_comparison; print('import OK')"` to
   confirm the plot module is importable.

3. Print the first 40 lines of each file so the structure can be reviewed.
```

---

## Agent A8 — `cbp_etj_biorefinery.py` (cornstover non-IA): scale variants

**Scope:** Single file. Three targeted changes to the `__main__` block only.
No changes to `build_integrated_biorefinery()`, `Visualization_SAF()`, or
any GSA function.

**Why this agent exists separately:** This file was already updated for the
NOTICE fixes before the other agents were scoped, so it has no parent agent.
A3–A6 each handle scale variants for their own files inline. This agent
handles the one remaining file.

```
Open the cornstover non-IA biorefinery script. Its path is:
  Biorefinery grouped by feedstock choice/Cornstover/cbp_etj_biorefinery.py

Do not edit any other file.

--- Change 1: Define scale ranges and labels ---

In the `__main__` block, immediately before the
`Construct_Model_At_Scales_SAF` call, add:

    SCALE_RANGES = [5, 7, 10, 15, 20]   # → 0.5×, 0.7×, 1.0×, 1.5×, 2.0× baseline
    SCALE_LABELS = [
        'scale_050pct',   # 0.5× baseline throughput
        'scale_070pct',   # 0.7× baseline throughput
        'scale_100pct',   # 1.0× baseline (original single-scale result)
        'scale_150pct',   # 1.5× baseline throughput
        'scale_200pct',   # 2.0× baseline throughput
    ]

--- Change 2: Replace the single-scale Construct_Model_At_Scales_SAF call ---

Find:

    models = Construct_Model_At_Scales_SAF(
        [10], integrated_sys, FE, tea, baseline, feedstock_name='cornstover'
    )

Replace with:

    models = Construct_Model_At_Scales_SAF(
        SCALE_RANGES, integrated_sys, FE, tea, baseline,
        feedstock_name='cornstover'
    )

--- Change 3: Replace the simulation/visualization loop ---

Find:

    simulations = []
    for m in models:
        simulations.append(Run_simulation_SAF(m, N_samples=7000, rule='L'))

    for countvar, sim in enumerate(simulations):
        Visualization_SAF(sim[0], str(countvar))

Replace with:

    simulations = []
    for m in models:
        simulations.append(Run_simulation_SAF(m, N_samples=7000, rule='L'))

    for scale_label, sim in zip(SCALE_LABELS, simulations):
        Visualization_SAF(sim[0], scale_label)

--- Change 4: Update the Morris loop (if present) ---

If a Morris screening loop using `countvar` is present, replace it with
`scale_label` from `zip(SCALE_LABELS, simulations)`, including the output
plot filename:

    for scale_label, sim in zip(SCALE_LABELS, simulations):
        ...
        morris_plot_path = str(
            _OUTPUT_DIR / f'Morris_mustar_sigma_CBP_ETJ_{scale_label}.png'
        )

--- Verification ---

After all changes, print the modified `__main__` block and confirm:
  1. `SCALE_RANGES = [5, 7, 10, 15, 20]` is present
  2. `SCALE_LABELS` contains all five `scale_NNNpct` strings
  3. `Construct_Model_At_Scales_SAF` is called with `SCALE_RANGES`
  4. `Visualization_SAF` is called with `scale_label` not `str(countvar)`
  5. N_samples=7000 is unchanged
```
---

## Agent A9a — Code review: NOTICE fixes, ethanol price, N_samples, scale loop

**Model:** Sonnet 4.6
**Scope:** Shared utility files (A1, A2b) + all six biorefinery files for
ethanol price and scale/N_samples checks (A3–A6, A8). Checklist sections
A, B, and D from the original A9 spec.

**Run after:** A1, A2b, A3, A4, A5, A6, A8 all complete.

``` 
You are a code reviewer. Your only output is a structured findings report.
**Role and constraints:** This agent is a **read-only reviewer**. It reads
code and reports issues. It does **not** write, edit, or create any file.
It produces a structured findings report only. If Claude Code attempts to
make an edit during this session, stop it — the reviewer's job is to flag,
not fix. You may only use read tools (view, bash for grep/cat/wc).

Files to read in full:

  cbp_reactor_v2.py
  gsa_saf_v2.py
  Biorefinery grouped by feedstock choice/Cornstover/cbp_etj_biorefinery.py              ← reference baseline, non-IA
  Biorefinery grouped by feedstock choice/Cornstover/cbp_etj_biorefinery_cornstover_inflation_adjusted.py
  Biorefinery grouped by feedstock choice/Switchgrass/cbp_etj_biorefinery_switchgrass_BTR.py
  Biorefinery grouped by feedstock choice/Switchgrass/cbp_etj_biorefinery_switchgrass_BTR_inflation_adjusted.py
  Biorefinery grouped by feedstock choice/Poplar/cbp_etj_biorefinery_poplar_BTR.py
  Biorefinery grouped by feedstock choice/Poplar/cbp_etj_biorefinery_poplar_BTR_inflation_adjusted.py

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CHECKLIST — Section A: NOTICE fixes
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

A1. cbp_reactor_v2.py: confirm `auxiliary_unit_names = ('disc_mill')` is
    absent. Flag if present.
A2. cbp_reactor_v2.py: confirm the mass conservation assertion is present
    at the end of `Disc_Mill_Lynd._run` with the exact message string
    "Disc_Mill_Lynd mass not conserved". Flag if absent or if the assertion
    logic is always True or always False.
A3. cbp_reactor_v2.py: confirm there is exactly one `import biosteam as bst`
    and one `import thermosteam as tmo`. Flag duplicates.
A4. gsa_saf_v2.py: confirm `Run_Morris_SAF` docstring contains the words
    "Trajectory retention" and the formula `P(retention) = (1 - p)^(k+1)`.
    Flag if absent.
A5. gsa_saf_v2.py: confirm `num_levels=6` is present in the Morris sample
    call and no nearby comment says "num_levels=4". Flag if 4 appears.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CHECKLIST — Section B: Ethanol co-product price (all six biorefinery files)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

B1. Confirm `splitter.outs[0].price` is set unconditionally (not inside an
    `if` block) using an expression equivalent to
    `2.15 * (191.877 / 148.575) / ethanol_density_kggal`.
    Flag any file where this assignment is missing or conditional.
B2. Confirm the fallback block `if ethanol_product.price == 0:` uses 2.15
    not 0.67. Flag any file where 0.67 still appears in a price assignment.
B3. Compute `2.15 * (191.877 / 148.575) / (3.78541 * 0.789)` ≈ 0.9297
    USD/kg. Flag any numeric literal in the ethanol price expressions that
    deviates from this by more than 0.001.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CHECKLIST — Section D: N_samples and scale loop (all six biorefinery files)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

D1. Confirm every `Run_simulation_SAF` call uses `N_samples=7000`.
    Flag any file with a different value.
D2. Confirm `SCALE_RANGES = [5, 7, 10, 15, 20]` is present in the
    `__main__` block of every file. Flag any file missing it or with
    different values.
D3. Confirm `SCALE_LABELS` contains exactly five strings matching the
    pattern `scale_NNNpct`. Flag any file with fewer or different labels.
D4. Confirm `Construct_Model_At_Scales_SAF` is called with `SCALE_RANGES`,
    not `[10]`. Flag any file still passing `[10]`.
D5. Confirm `Visualization_SAF` is called with `scale_label` from a
    `zip(SCALE_LABELS, simulations)` loop, not `str(countvar)`.
    Flag any file still using `str(countvar)`.
D6. Confirm the `for m in models:` simulation loop comes before the
    `zip(SCALE_LABELS, simulations)` visualization loop. Flag if reversed.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OUTPUT FORMAT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Produce a markdown report with this structure:

# Code Review Report — <sub-review title>

## Summary
<one-paragraph overall assessment: how many issues found, severity distribution>

## Findings

For each issue found, one entry in this format:

### [SEVERITY] <short title>
**File:** `<filename>`
**Checklist item:** <e.g. B1>
**Line(s):** <line numbers if known>
**Description:** <what is wrong>
**Suggested fix:** <text description only — no new code, quote existing
  code for comparison only>

Severity levels:
  - CRITICAL: will cause incorrect results or a runtime crash
  - HIGH: wrong value / missing fix that affects TEA outputs
  - MEDIUM: inconsistency, wrong comment, or missing docstring content
  - LOW: style, naming, or minor documentation issue

## Passed checks
<bulleted list of checklist items that passed with no issues>

## Items requiring human judgment
<anything ambiguous that the reviewer cannot resolve from the code alone,
e.g. whether a CSV-derived ratio is correct without seeing the CSV data>
```



---

## Agent A9b — Code review: 2024$ inflation adjustments (IA files)

**Model:** Sonnet 4.6
**Scope:** The three inflation-adjusted biorefinery files only (A4, A5, A6).
Checklist section C from the original A9 spec.

**Run after:** A4, A5, A6 all complete.

```
You are a code reviewer. Your only output is a structured findings report.
**Role and constraints:** This agent is a **read-only reviewer**. It reads
code and reports issues. It does **not** write, edit, or create any file.
It produces a structured findings report only. If Claude Code attempts to
make an edit during this session, stop it — the reviewer's job is to flag,
not fix. You may only use read tools (view, bash for grep/cat/wc).

Files to read in full:

  Biorefinery grouped by feedstock choice/Cornstover/cbp_etj_biorefinery_cornstover_inflation_adjusted.py
  Biorefinery grouped by feedstock choice/Switchgrass/cbp_etj_biorefinery_switchgrass_BTR_inflation_adjusted.py
  Biorefinery grouped by feedstock choice/Poplar/cbp_etj_biorefinery_poplar_BTR_inflation_adjusted.py

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CHECKLIST — Section C: 2024$ inflation adjustments
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

C1. Confirm `electricity_price` default is `0.0813` (not `0.08608`) in
    each file's function signature. Flag any file still showing 0.08608.
C2. Confirm `FE.BT.natural_gas_price` is set to `0.110` (not `0.1768`).
    Flag any file still showing 0.1768.
C3. Confirm the module docstring header says "Price basis (2024$)" not
    "(2025$)". Flag any file still showing 2025$.
C4. Confirm the print banner says "(2024$ IA)" not "(2025$ IA)".
    Flag any file still showing 2025$.
C5. Confirm the CBP stream multipliers (DAP, CSL, NaOH, denaturant) are
    NOT the old 2025$ values (1.1037, 0.6553, 0.9013, 0.5163). Flag any
    file where these exact values remain.
C6. Confirm ETJ product prices are NOT the old 2025$ values
    (Hydrogen_In=11.038, RN=0.5228, RD=1.1959). Flag any file still
    showing these exact values.
C7. Confirm ETJ catalyst prices are NOT the old 2025$ values
    (R201=31.02, R202=184.31, R203=68.74). Flag any file still showing
    these exact values.
C8. Check each feedstock price expression uses the correct PPI series
    and denominator:
    - cornstover IA: WPU012202, denominator 289.609
    - switchgrass IA: WPU01, denominator 250.700
    - poplar IA: WPU0812, denominator 289.664
    Flag any file using the wrong denominator or series.
C9. For each new multiplier computed from a CSV (DAP, CSL, NaOH, denaturant,
    catalysts, product prices, feedstock), check that the inline comment
    documents the new ratio value and says "2024" not "2025". Flag any
    stale comment still referencing 2025.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OUTPUT FORMAT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Produce a markdown report with this structure:

# Code Review Report — <sub-review title>

## Summary
<one-paragraph overall assessment: how many issues found, severity distribution>

## Findings

For each issue found, one entry in this format:

### [SEVERITY] <short title>
**File:** `<filename>`
**Checklist item:** <e.g. B1>
**Line(s):** <line numbers if known>
**Description:** <what is wrong>
**Suggested fix:** <text description only — no new code, quote existing
  code for comparison only>

Severity levels:
  - CRITICAL: will cause incorrect results or a runtime crash
  - HIGH: wrong value / missing fix that affects TEA outputs
  - MEDIUM: inconsistency, wrong comment, or missing docstring content
  - LOW: style, naming, or minor documentation issue

## Passed checks
<bulleted list of checklist items that passed with no issues>

## Items requiring human judgment
<anything ambiguous that the reviewer cannot resolve from the code alone,
e.g. whether a CSV-derived ratio is correct without seeing the CSV data>
```



---

## Agent A9c — Code review: new scripts and cross-file consistency

**Model:** Sonnet 4.6
**Scope:** The two new scripts from A7 plus cross-file consistency checks
across all six biorefinery files. Checklist sections E and F from the
original A9 spec.

**Run after:** A3–A8 all complete.

```
You are a code reviewer. Your only output is a structured findings report.
**Role and constraints:** This agent is a **read-only reviewer**. It reads
code and reports issues. It does **not** write, edit, or create any file.
It produces a structured findings report only. If Claude Code attempts to
make an edit during this session, stop it — the reviewer's job is to flag,
not fix. You may only use read tools (view, bash for grep/cat/wc).

Files to read in full:

  run_all_scenarios_parallel.py
  plot_mssp_comparison.py

Files to scan (grep only — do not read in full, context is limited):
  Biorefinery grouped by feedstock choice/Cornstover/cbp_etj_biorefinery.py
  Biorefinery grouped by feedstock choice/Cornstover/cbp_etj_biorefinery_cornstover_inflation_adjusted.py
  Biorefinery grouped by feedstock choice/Switchgrass/cbp_etj_biorefinery_switchgrass_BTR.py
  Biorefinery grouped by feedstock choice/Switchgrass/cbp_etj_biorefinery_switchgrass_BTR_inflation_adjusted.py
  Biorefinery grouped by feedstock choice/Poplar/cbp_etj_biorefinery_poplar_BTR.py
  Biorefinery grouped by feedstock choice/Poplar/cbp_etj_biorefinery_poplar_BTR_inflation_adjusted.py

For the six biorefinery files use targeted grep commands rather than
reading each file in full — for example:
  grep -n "etj_waste_gases" <file>
  grep -n "SAF_stream.price" <file>
  grep -n "_OUTPUT_DIR" <file>
  grep -rn "import cbp_etj" .

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CHECKLIST — Section E: Parallel runner and plot scripts
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

E1. run_all_scenarios_parallel.py: confirm `SCENARIO_OUTPUT_DIRS` is a
    module-level dict with exactly six keys. Flag if missing or if any
    path does not match `_CBP_BIOREFINERY / 'Output' / '<subdir>'`.
E2. run_all_scenarios_parallel.py: confirm all subprocess launches are
    under `if __name__ == '__main__':`. Flag any module-level subprocess
    call that would trigger on import.
E3. run_all_scenarios_parallel.py: confirm it uses `subprocess.run` inside
    a `ThreadPoolExecutor`, not `ProcessPoolExecutor`. Flag if wrong.
E4. plot_mssp_comparison.py: confirm it imports `SCENARIO_OUTPUT_DIRS`
    from `run_all_scenarios_parallel`, not re-defining paths locally.
    Flag if paths are duplicated.
E5. plot_mssp_comparison.py: confirm it uses `glob` with pattern
    `Uncertainty_*_scale_*.xlsx` and handles missing files gracefully
    without crashing. Flag if a filename is hardcoded or if a missing
    file raises an unhandled exception.
E6. plot_mssp_comparison.py: confirm the MSSP column is extracted using
    the MultiIndex tuple `('-', 'Minimum SAF selling price [USD/Gal]')`.
    Flag if a plain string column name is used (silent empty Series).
E7. plot_mssp_comparison.py: confirm two figures are saved — one full
    (all scenarios × scales) and one baseline-only (`scale_100pct`).
    Flag if only one figure is produced.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CHECKLIST — Section F: Cross-file consistency
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

F1. Grep each of the six biorefinery files for `etj_waste_gases`. Confirm
    all six contain the 3-tier lookup ending in `raise RuntimeError(...)`.
    Flag any file still using the old 2-tier pattern with a silent
    `if etj_waste_gases is not None:` guard.
F2. Grep each file for `SAF_stream.price`. Confirm `SAF_stream.price = MSSP_kg`
    appears immediately after `tea.solve_price(SAF_stream)` in all six.
    Flag any file missing this assignment.
F3. Grep each file for `_OUTPUT_DIR`. List all six output directory paths
    and confirm they are all distinct. Flag any collision.
F4. Grep the repo for cross-module imports between biorefinery scripts
    (e.g. `from cbp_etj_biorefinery_cornstover import ...`). Flag any
    circular or unexpected dependency.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OUTPUT FORMAT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Produce a markdown report with this structure:

# Code Review Report — <sub-review title>

## Summary
<one-paragraph overall assessment: how many issues found, severity distribution>

## Findings

For each issue found, one entry in this format:

### [SEVERITY] <short title>
**File:** `<filename>`
**Checklist item:** <e.g. B1>
**Line(s):** <line numbers if known>
**Description:** <what is wrong>
**Suggested fix:** <text description only — no new code, quote existing
  code for comparison only>

Severity levels:
  - CRITICAL: will cause incorrect results or a runtime crash
  - HIGH: wrong value / missing fix that affects TEA outputs
  - MEDIUM: inconsistency, wrong comment, or missing docstring content
  - LOW: style, naming, or minor documentation issue

## Passed checks
<bulleted list of checklist items that passed with no issues>

## Items requiring human judgment
<anything ambiguous that the reviewer cannot resolve from the code alone,
e.g. whether a CSV-derived ratio is correct without seeing the CSV data>
```
---

## Notes on running the agents

**Recommended models:**
- **A1–A8:** Claude Sonnet 4.6 (`claude-sonnet-4-6`) — fast and cost-effective
  for well-scoped editing tasks with explicit instructions.
- **A9a/A9b/A9c:** Claude Sonnet 4.6 — splitting the review into three
  focused sessions keeps each context small enough that Sonnet handles the
  explicit checklist reliably, at ~$3.05 total vs ~$17.50 for a single Opus
  session reading the full repo.

**Order:** A2b, A3, A4, A5, A6, A7, and A8 can all start immediately once
A1/A2 status is confirmed. A3 should complete before A4–A6 to establish the
ethanol price pattern, but A4, A5, A6, A7, and A8 are all independent of each
other and can run in parallel. A9a, A9b, and A9c all run last, after all writing agents complete.
A9a and A9b can run in parallel with each other. A9c should run after
A9a and A9b so the cross-file section has the benefit of their findings.

**Context tip:** Start each agent in a fresh Claude Code session with only the
target file(s) open. Do not carry conversation history between agents.

**Cross-check after all agents complete:** Run the following check across all
six edited files to confirm the ethanol price is consistent:

```bash
grep -n "191.877 / 148.575" \
  cbp_etj_biorefinery_switchgrass_BTR.py \
  cbp_etj_biorefinery_poplar_BTR.py \
  cbp_etj_biorefinery_cornstover_inflation_adjusted.py \
  cbp_etj_biorefinery_switchgrass_BTR_inflation_adjusted.py \
  cbp_etj_biorefinery_poplar_BTR_inflation_adjusted.py
```

Every file should show exactly two hits: one on the unconditional splitter
assignment and one in the fallback block. If any file shows zero hits or only
one hit, that agent did not complete Fix 3 / Change 7 correctly and needs
to be re-run.

**Cross-check for N_samples:** After A3–A6 complete, verify all six scripts
are set to 7000 samples:

```bash
grep -n "N_samples" \
  "Biorefinery grouped by feedstock choice/Cornstover/cbp_etj_biorefinery.py" \
  "Biorefinery grouped by feedstock choice/Cornstover/cbp_etj_biorefinery_cornstover_inflation_adjusted.py" \
  "Biorefinery grouped by feedstock choice/Switchgrass/cbp_etj_biorefinery_switchgrass_BTR.py" \
  "Biorefinery grouped by feedstock choice/Switchgrass/cbp_etj_biorefinery_switchgrass_BTR_inflation_adjusted.py" \
  "Biorefinery grouped by feedstock choice/Poplar/cbp_etj_biorefinery_poplar_BTR.py" \
  "Biorefinery grouped by feedstock choice/Poplar/cbp_etj_biorefinery_poplar_BTR_inflation_adjusted.py"
```

Every file should show exactly one hit, all reading `N_samples=7000`.
confirm both new files are importable without side effects:

```bash
python -c "import run_all_scenarios_parallel; print('OK')"
python -c "import plot_mssp_comparison; print('OK')"
```

Then, once at least one scenario has finished and written an Uncertainty Excel
file, run `python plot_mssp_comparison.py` to verify it renders correctly for
partial results before all six are done.

---

## Cost estimate

> **Bottom line: ~$10–14 expected, ~$20 worst case. Your $30 budget is
> comfortable. The three-way reviewer split (A9a/b/c) costs ~$3 total vs
> ~$17.50 for a single Opus pass — same coverage, much cheaper.**

All writing agents (A2b–A8) use **Claude Sonnet 4.6** ($3.00/M input,
$15.00/M output). The reviewer (A9) uses **Claude Opus 4.6** (~4× more
expensive per token, but produces no code so output is short).

Cost is driven mainly by input tokens: Claude Code keeps the full
conversation + all files read in context for every turn, so long files and
many tool calls add up quickly.

| Agent | Model | Primary cost driver | Est. cost |
|---|---|---|---|
| A1 `cbp_reactor.py` fixes | Sonnet | Small file, few edits | ~$0.31 |
| A2b `gsa_saf_v2.py` docstring | Sonnet | Single edit | ~$0.15 |
| A3 Switchgrass + Poplar non-IA | Sonnet | Two medium files, 4 fixes each | ~$0.78 |
| A4 Cornstover IA | Sonnet | Large file + 8 CSV reads | ~$1.62 |
| A5 Switchgrass BTR IA | Sonnet | Large file + 8 CSV reads | ~$1.52 |
| A6 Poplar BTR IA | Sonnet | Large file + 8 CSV reads | ~$1.52 |
| A7 Parallel runner + plot | Sonnet | Two new files, creative writing | ~$0.57 |
| A3–A6 (scale variants merged in) | Sonnet | No extra cost — files already in context | ~$0.00 extra |
| A8 Cornstover non-IA scale fix | Sonnet | Single file, 3 __main__ edits | ~$0.20 |
| A9 Code reviewer | Opus | All files in context, long checklist | ~$3.44 |
| **Single-pass total** | | | **~$10.30** |
| **With 40% revision buffer** | | | **~$14.42** |

The 40% revision buffer accounts for agents needing follow-up turns to
correct mistakes — most likely in A4–A6 (CSV parsing can go wrong) and A8
(six-file edit with tight coupling to A3–A6's changes).

**Tips to stay within budget:**

- The former A8 is now a small focused agent (~$0.30) and the A9 split
  into three Sonnet sub-reviews saves ~$14 vs a single Opus pass.
  Together these two changes brought the workflow from a budget risk
  (~$35 expected) to comfortably within $30.
- If A4, A5, or A6 makes a CSV parsing mistake, send a targeted correction
  in the same session rather than starting a new one — restarting reloads
  all the context and costs more.
- Run A9 last and only once — it is a fixed cost regardless of how many
  issues it finds, since it produces text not code.
- If you want to trim further, A9 can be run as Sonnet instead of Opus
  at roughly 1/4 the cost (~$0.86), accepting slightly weaker reasoning
  on subtle cross-file inconsistencies.
