# Poplar Pellet-Formation CBP Biorefinery — Kubis et al. 2023 Compliance Investigation

## Purpose

This document is an orchestration spec for Claude Code to dispatch a multi-agent
investigation. The question: **does the poplar pellet-formation CBP biorefinery
model actually implement Kubis et al. 2023's methodology**, mechanism by
mechanism — not "does it produce a plausible-looking number," but "does the
code do what the paper says, and can each claim be traced to a specific line
and a specific page/section?"

Feedstock type (poplar vs. Kubis's corn stover) is explicitly **out of scope**
as a finding — do not flag composition/yield/ash differences that trace back
to feedstock choice itself. Everything else about process architecture,
economics, and physics is in scope.

## Constraints

**This is a read-only investigation. No agent may modify, create, or delete
any file in the codebase, at any point, for any reason.**

- Agents may **read** any file relevant to the investigation.
- Agents may **execute code for verification purposes only** (e.g., importing
  an installed package and printing its version, instantiating a minimal
  object in an isolated scratch script to inspect a real attribute, running
  a read-only query against the environment). Any such script must live
  outside the project directory and is disposable, not part of the deliverable.
- No file in the actual project codebase may be written to or altered.
- If answering a question would require changing a parameter or running the
  full model to see the effect, that is out of scope — note it as a follow-up
  recommendation instead.
- The only file this investigation produces is the final findings report.

## Critical scoping rule — established the hard way in a prior investigation

**A previous pass on a related pathway silently traced its "live entry point"
through a `demo/` directory that turned out to be an experimental branch not
meant to represent the model being validated.** Do not repeat this mistake.

- Before answering *any* substantive question, agents must first establish
  **which script is the actual, canonical entry point for the poplar
  pellet-formation model** — the one that's actually run for real analysis,
  not merely the one that happens to be reachable by following imports.
- Any directory or filename suggesting it is experimental, a branch, a demo,
  archived, or a stale duplicate (e.g. containing `demo`, `_old`, `_test`,
  `_kay` as a suffix distinct from the main tree, or similar) must **not**
  be treated as canonical without explicit confirmation. If multiple
  same-named files exist (this has happened before — orphaned duplicate
  copies with zero live import references), identify which one is actually
  imported by the real analysis workflow, and say so explicitly with the
  import chain shown.
- If, after reasonable effort, the canonical entry point is genuinely
  ambiguous (e.g., two plausible candidates with no clear way to
  disambiguate from the repo alone), **do not guess**. Report this
  ambiguity as its own top-level finding, FLAGGED, describing the candidates
  and what would resolve the ambiguity — do not silently pick one.
- Every subsequent finding in this report must state which file it was
  verified against, and that file must be the confirmed canonical one.

## Agent Roles

### Researcher agent(s)
- Establish the canonical entry point per the rule above, first.
- For each investigation area, gather what Kubis et al. 2023 (and, where
  relevant, Lynd et al. 2017, since Kubis's reference case is built on it)
  actually specifies, with page/section citations.
- Independently gather what the poplar pellet-formation code actually does,
  read directly from the confirmed canonical files — not inferred from
  filenames, variable names, or comments alone.

### Validator agent(s)
- Independently re-verify the canonical-entry-point determination before
  accepting any downstream claim built on it.
- Re-check each Researcher claim against the primary source or the live file
  — re-derive rather than re-state.
- Explicitly test code claims by reading the cited line, or by executing a
  minimal read-only check against the real environment where the claim is
  about runtime/API behavior rather than static code content.
- Flag any claim that cannot be verified or that conflicts with the source
  or the actual code.

## Workflow (per investigation area)

1. Researcher produces an initial finding with source citation(s).
2. Validator checks it.
   - **Confirmed** → RESOLVED in final report.
   - **Discrepancy** → Validator states specifically what doesn't match and
     why, returns to Researcher.
3. Researcher revises, addressing the specific discrepancy.
4. Repeat 2–3. **Maximum 3 loops per area.**
5. If unresolved after 3 loops, mark **FLAGGED FOR HUMAN REVIEW**, including
   the Researcher's last claim, the Validator's last objection, and a
   one-sentence statement of exactly what's unresolved.

Do not converge on a plausible-sounding answer without a source just to close
a loop. An honest FLAGGED result is more useful than a false RESOLVED.

## Investigation Areas

### A. Canonical entry point (do this first — everything else depends on it)
- Which script is actually run to produce results for the poplar
  pellet-formation configuration, confirmed via real import-chain tracing,
  not assumption.
- Whether `cbp_etj_biorefinery_poplar_pellet_4_2.py`, `pellet_scenario_poplar.py`,
  and `pellet_train.py` are all actually wired into that canonical script, or
  whether any of them are themselves orphaned/experimental.
- Whether `cbp_reactor.py` and `parameters.py` referenced by the poplar
  pathway are the same files used elsewhere in the repo, or poplar-specific
  copies — this matters because a prior investigation found the cornstover
  pathway has its own separate `cbp_reactor.py` with different values.

### B. Which Kubis scenario is actually being targeted
- The gas-boiler + turbogenerator cost constants in `pellet_scenario_poplar.py`
  are sourced (per in-code comments) from Kubis Scenario II. Separately, the
  dispatch-logic comment in the same file references Lynd 2017 Case 4 /
  "reference case" intent. These may be in tension — determine explicitly
  which scenario (Reference, or Scenario II specifically, or something
  else) the model is actually trying to replicate, and note if the code
  currently mixes assumptions from more than one scenario without that being
  a deliberate, stated choice.

### C. Boiler/turbine architecture vs. the targeted scenario
- Kubis Reference through Scenario V: gas-only boiler, solid residue to
  pellet coproduct, no onsite turbogenerator in Reference/I; Scenario II
  adds a ~9 MW gas turbine fed by 39% of surplus biogas (61% to the boiler).
  The separate total-CCS variant is solids-only + a 42.2 MW turbogenerator.
- Confirm what the poplar model's boiler is actually fed (solids, gas, or
  both), whether a turbogenerator is present, and whether its capacity and
  the biogas split fraction match whichever scenario was determined in
  Area B — cite the specific constants (`TURBINE_REF_KW`, boiler duty
  reference, any split-fraction logic) against the paper's numbers.

### D. Electricity dispatch logic
- `satisfy_system_electricity_demand` (or equivalent) setting for the poplar
  pellet model's BT instance — confirm the actual value, not just presence
  of a comment describing intent.
- Does this match Kubis's stated 49%-grid-electricity-reduction target for
  Scenario II specifically (implying the turbine covers part, not all, of
  demand, with the rest from the grid), or a different dispatch philosophy
  (e.g., grid covers 100% of any shortfall, or the plant self-generates
  100%)? State which, with the specific code line.

### E. Pellet coproduct pricing and CAPEX basis
- Kubis: $166/ton, 2019 EIA average price for densified biomass fuel.
- Confirm the poplar model's actual pellet price constant, its stated basis
  and $-year, and whether it's actually applied in the revenue calculation
  used for the final MESP/MSSP (not just defined but unused).
- Confirm the gas-boiler and turbogenerator CAPEX correlations (reference
  cost, reference capacity, scaling exponent, bare-module factor) against
  Kubis's ESI/equipment tables, if accessible.

### F. Solubilization and fermentation conversion parameters
- Kubis/Lynd mature-case target: 88% glucan/xylan solubilization,
  0.46 g ethanol/g solubilized carbohydrate fermentation yield.
- Confirm the actual values in whatever reactor-kinetics file the canonical
  poplar script imports — do not assume this matches or differs from the
  cornstover pathway's `cbp_reactor.py` without checking directly, since a
  prior investigation found poplar's *production default* differs from its
  own experimental sweep values.

### G. Distillation train / heat integration — only relevant if Area B
determines a post-Reference scenario is the target
- If Reference case: Kubis's own reference case does NOT include elevated
  column pressure or condenser-duty-to-pasteurization heat recovery — these
  are Scenario I additions. In that case, confirm the poplar model's
  distillation train is NOT expected to have these features, and don't flag
  their absence as a defect.
- If Scenario I or later: confirm column pressures, stage counts, recovery
  specs, and whether any heat-recovery link from a condenser to pasteurization
  actually exists in the poplar model's code — cite specific units and lines.

### H. Financial/TEA assumptions
- Kubis/Humbird 2011 basis: 40% equity, 10-year loan at 8%, 30-year project
  life, 10% discount rate, 7-year MACRS depreciation, 21% tax rate, 2019$.
- Confirm what financial assumptions are actually passed to whichever
  TEA-creation function the canonical poplar script uses — cite the actual
  argument values, not the function's default signature alone (defaults may
  be overridden at the call site).

### I. Feedstock price basis (methodology only, not feedstock type)
- Kubis: $81.37/dry metric ton, INL nth-supply SOT report, 2019$.
- Confirm the poplar model's feedstock price constant, its source, ton basis
  (short vs. metric), and $-year — report the mismatch if one exists, as a
  methodology/units finding, not a "wrong feedstock" finding.

## Final Deliverable

A single markdown report, structured identically to the prior investigation's
format: one section per area (A–I), each finding as:

```
### [Area letter].[N] <short finding title>
**Status:** RESOLVED | FLAGGED FOR HUMAN REVIEW
**Finding:** <the value/behavior, and how it does or doesn't match Kubis>
**Source:** <paper section/page/table, or file:line, or verified command output>
**Loops used:** <1-3>
<if FLAGGED:>
**Researcher's last claim:** ...
**Validator's last objection:** ...
**Unresolved because:** <one sentence>
```

Close with a summary table: for each mechanism checked (boiler architecture,
electricity dispatch, pellet pricing, solubilization, financials, feedstock
price basis, and distillation train if applicable), state plainly **MATCHES
KUBIS**, **DOES NOT MATCH — [scenario] expects X, code does Y**, or **CANNOT
DETERMINE — [reason]**. This summary table is the part most likely to get
read closely — keep it blunt and free of hedging language the per-area
findings don't already support.
