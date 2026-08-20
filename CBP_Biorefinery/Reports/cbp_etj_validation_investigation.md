# CBP-ETJ / Kubis Validation — Multi-Agent Investigation Dispatch

## Purpose

This document is an orchestration spec for Claude Code to dispatch a multi-agent
investigation. The goal is **not** to fix code or change parameters — it is to
produce a trustworthy, source-cited **findings report** answering two questions
for each investigation area below:

1. **What is the correct target value/behavior**, per the literature this model
   is being validated against?
2. **What does the current codebase/environment actually do**, verified by
   reading real files and querying the real installed environment — not
   inferred from filenames, comments, or memory?

Every claim in the final report must be traceable to a specific source: a
paper section/page/table, or a file path + line number. No claim should be
asserted without one.

## Constraints

**This is a read-only investigation. No agent may modify, create, or delete
any file in the codebase, at any point, for any reason.**

- Agents may **read** any file relevant to the investigation.
- Agents may **execute code for verification purposes only** — e.g., importing
  an installed package and printing its version, instantiating a minimal
  object in an isolated scratch script/scope to inspect a real attribute,
  running a read-only query against the environment. This is allowed because
  Area D specifically requires confirming actual installed-package behavior
  rather than trusting comments or assumptions.
- Verification code must not write to, overwrite, or alter any file that is
  part of the actual project codebase. If a throwaway script is useful for
  checking something (e.g., a scratch file to instantiate a test object), it
  must be created in a separate scratch/temp location clearly outside the
  project directory, and should be treated as disposable — not left behind as
  part of the deliverable.
- If answering a question would require changing a parameter, running the
  full model, or editing a file to see what happens, that is out of scope.
  Note it in the report as a follow-up recommendation instead ("this would
  require running X with Y changed — not attempted, per read-only scope").
- The only file this investigation produces is the final findings report
  described below.

## Context (for agent orientation — do not re-derive from scratch)

- Project: BioSTEAM-based TEA of a consolidated bioprocessing ethanol-to-jet
  (CBP-ETJ) pathway. Current manuscript goal: validate the model's ethanol
  results against **Kubis et al. 2023** (corn stover, C-CBP with CCS options),
  which itself builds on **Lynd et al. 2017**'s Case 4 Advanced Case.
- The current model configuration under validation uses **poplar**, not corn
  stover — this is a known, deliberate scope difference, not a bug. Do not
  flag it as an error; do flag anywhere it's silently treated as equivalent.
- Known open threads from prior investigation (starting points, not assumed
  conclusions — re-verify all of them):
  - Glucan/xylan solubilization may be set to 0.60 rather than the Lynd/Kubis
    mature-case 0.88 (arabinan reportedly left at 0.88).
  - The gas boiler + turbogenerator cost basis appears sourced from Kubis
    **Scenario II** specifically, not the plain Reference case — confirm which
    scenario is the actual intended validation target.
  - D403 (rectification column)'s condenser duty may currently reject to a
    `cooling_water` utility (wasted) rather than feeding pasteurization, per a
    prior System Report's Utilities sheet.
  - `HXN=False` was found set in `bst.create_all_facilities(...)` in
    `cellulosic_ethanol.py` — plant-wide heat integration may be fully off.
  - Base biorefinery depends on `atj_saf.atj_bst.cellulosic_tea_etj`,
    `atj_saf.atj_bst.etj_no_facilities`, and `Cellulosic_Ethanol_BioSTEAM`
    (custom chemicals) — these were not available in a prior review session
    and their contents/versions are unverified.

## Agent Roles

### Researcher agent(s)
- Gather target values/methodology from primary sources: the Kubis et al.
  2023 paper (and its SI/appendices if accessible), Lynd et al. 2017,
  Humbird et al. 2011, and any spreadsheet sources referenced in code
  comments (e.g., `TEA_Economics_6_22_23.xlsm`).
- Independently, gather what the codebase and installed environment actually
  contain: read the relevant files directly, run `pip show`/`conda list`
  equivalents for installed package versions, inspect actual object
  attributes (not assumed API) where the investigation touches BioSTEAM
  internals.
- Produce a claim with its source for each investigation area. A claim
  without a citable source is not a finding — it's a hypothesis, and must be
  labeled as such.

### Validator agent(s)
- Independently re-check each Researcher claim against the primary source or
  the live file/environment — do not simply agree with the Researcher's
  framing. Re-derive numbers rather than re-stating them where feasible.
- Explicitly test whether code claims are actually true by reading the file
  at the cited line number, or by executing a minimal, isolated check against
  the real environment (e.g., importing the package and printing its version;
  instantiating a unit and inspecting its real attributes) rather than
  trusting a docstring or variable name.
- Flag any Researcher claim that cannot be verified, that conflicts with the
  primary source, or that conflicts with what the code/environment actually
  shows.

## Workflow (per investigation area)

1. Researcher produces an initial finding with source citation(s).
2. Validator checks it. Outcomes:
   - **Confirmed** — move to final report as RESOLVED.
   - **Discrepancy found** — Validator states specifically what doesn't match
     and why, and returns it to the Researcher.
3. Researcher revises and resubmits addressing the specific discrepancy.
4. Repeat steps 2–3.
5. **Maximum 3 loops per investigation area.** If not resolved after the 3rd
   Validator pass, stop. Mark the area **FLAGGED FOR HUMAN REVIEW** in the
   final report, and include:
   - The Researcher's most recent claim and source.
   - The Validator's most recent objection and source.
   - A one-sentence statement of exactly what's unresolved (not a summary of
     the whole back-and-forth — the specific remaining disagreement).

Do not let a Researcher/Validator pair silently converge on a plausible-sounding
number without a source just to close out a loop. An honest FLAGGED result is
more useful than a false RESOLVED.

## Investigation Areas

### A. Kubis et al. 2023 — target values
- MESP by scenario (Reference, I–V), and which scenario's assumptions
  (gas boiler + turbogenerator, biogas split fraction) the current model's
  cost basis actually corresponds to.
- Fixed conversion parameters: solids loading, carbohydrate solubilization,
  fermentation yield, ethanol yield per dry ton.
- Feedstock cost basis (source, units, year$).
- Financial/TEA assumptions (equity split, loan terms, discount rate,
  depreciation schedule, tax rate, plant life, $-year basis).
- Scenario I heat-recovery/distillation redesign specifics: column pressures,
  stage counts, recovery specs, pasteurization conditions, steam compression
  target conditions.
- Scenario II biogas-to-electricity split fraction and grid-electricity
  reduction target.
- Pellet coproduct price, its source, and its $-year basis.
- Total capital investment range reported.

### B. Lynd et al. 2017 — target values
- Case 4 Advanced Case parameters, to the extent the current poplar model is
  explicitly built to replicate this case rather than Kubis directly.
- Where Lynd 2017's assumptions diverge from Kubis 2023's (the two are
  related but not identical — do not assume every Kubis parameter traces
  back unchanged to Lynd).

### C. Current codebase — actual state
- Solubilization parameters as currently coded (glucan, xylan, arabinan) —
  read the actual reaction definitions, don't infer from comments alone.
- Boiler/turbine dispatch logic — confirm whether `satisfy_system_electricity_demand`
  or equivalent is set, and what that implies for grid electricity reliance.
- Distillation train: current `Lr`/`Hr`/`P`/`k` values on the relevant
  columns, and whether an overhead condenser is currently modeled on the beer
  column.
- Heat integration: current `HXN` setting, and whether any explicit
  process-to-process heat recovery (e.g., condenser duty routed to
  pasteurization) exists anywhere in the flowsheet.
- Pellet price and boiler/turbogenerator CAPEX constants as currently coded,
  with their in-code source citations.

### D. Software installation and environment
- Installed versions: `biosteam`, `thermosteam`, `biorefineries` (or
  whichever custom fork/package provides `create_ethanol_purification_system`
  and `create_cellulosic_ethanol_system`).
- Presence, location, and contents of `atj_saf.atj_bst.cellulosic_tea_etj`,
  `atj_saf.atj_bst.etj_no_facilities`, and `Cellulosic_Ethanol_BioSTEAM`
  (chemicals module) — these were unresolved dependencies in a prior session.
- Whether the installed BioSTEAM version's distillation column API matches
  what the code assumes (e.g., `is_divided`, `.condenser` as an auxiliary
  `HXutility`, `IsentropicCompressor` availability) — verify by direct
  inspection of the installed package, not by assuming the code is correct
  because it presumably ran before.
- Any version mismatches between what the code appears to have been written
  against and what's actually installed.

## Final Deliverable

A single markdown report, one section per investigation area (A–D), each
finding formatted as:

```
### [Area letter].[N] <short finding title>
**Status:** RESOLVED | FLAGGED FOR HUMAN REVIEW
**Finding:** <the value/behavior>
**Source:** <paper section/page/table, or file:line, or verified command output>
**Loops used:** <1-3>
<if FLAGGED:>
**Researcher's last claim:** ...
**Validator's last objection:** ...
**Unresolved because:** <one sentence>
```

Areas resolved in loop 1 should say so plainly — do not pad them with
unnecessary discussion. The report's value is in flagging what's genuinely
uncertain, not in appearing exhaustive.
