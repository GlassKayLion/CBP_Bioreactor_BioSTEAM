SCENARIO II GSA INTEGRATION AND HARDENING - IMPLEMENTATION DISPATCH

PURPOSE

This dispatch builds on two already-completed pieces of work:
1. The Scenario II unit-process layout (Tasks 1-6 of
   scenario_ii_implementation_dispatch.md), delivered as new files in
   scenario_ii_implementation/.
2. The System-cache resim fix (pellet_scenario_resim_fix.py), which has been
   separately authorized for direct application to
   cbp_etj_biorefinery_poplar_pellet_4_2.py (replacing the direct
   integrated_sys_pellet.simulate(update_configuration=False) call with
   resimulate_pellet_system(pellet_result)).

This dispatch has three goals:
A. Confirm the resim fix is actually applied and working.
B. Wire the Scenario II modules into the real GSA/Monte Carlo sweep, so a
   GSA run actually evaluates the Scenario II configuration rather than the
   old Reference-Case/Scenario-II hybrid the compliance investigation found.
C. Fix two specific known gaps before any GSA run is trusted:
   - The rectification column's composition-target search is not reliably
     convergent on arbitrary feeds - this needs to be stress-tested across
     the GSA's actual parameter ranges, not just a single deterministic
     point.
   - The CAPEX Installation Factor fix (CorrectedGasFiredBoilerTurbogenerator)
     needs to actually be what the sweep instantiates, and the separate,
     still-unfixed reference-cost-anchor bug (the Boiler's reference cost
     matches Kubis's "Ref. Case" spreadsheet row, not the "Scenario 2" row
     this whole build targets) needs to be fixed too.

Explicitly NOT in scope for this dispatch, and should not be silently
addressed as a side effect: the solubilization 0.60-vs-0.88 question, and
the pellet-price-for-baseline decision (mode vs. ceiling). Both remain open
and un-decided - do not change either as part of this work, even if it
would be easy to do so while already in the relevant code.

CONSTRAINTS - READ BEFORE DOING ANYTHING ELSE

One specific existing-file edit has already been authorized and should be
treated as settled, not re-litigated: the resim fix swap described in Goal A
above. Confirm it is applied (or apply exactly that one change, and nothing
else, if it has not been applied yet).

Beyond that one pre-authorized edit, the same non-modification constraint
from the original Scenario II dispatch remains in force: no other existing
file may be edited without a separate, explicit approval step.

This matters most for Goal B (wiring Scenario II into the GSA sweep) and
part of Goal C (the reference-cost-anchor fix), since both are likely to
require touching files that were previously off-limits - most plausibly
cbp_etj_biorefinery_poplar_pellet_4_2.py's GSA/Monte Carlo loop,
gsa_saf_hafi.py / Construct_Model_At_Scales_SAF, and/or
pellet_scenario_poplar.py (for the reference-cost anchor, which lives in the
existing GasFiredBoilerTurbogenerator class this build has so far only
subclassed, never edited).

The rule for this dispatch: if achieving a goal genuinely requires editing
an existing file, DO NOT make the edit. Instead, produce a clear, itemized,
proposed-diff report - file, exact lines, exact before/after, and why a
new-file/composition approach does not work for this specific case - and
stop there, flagged for human review. This mirrors exactly how the resim fix
was handled: proposed first, explicitly authorized by name, applied only
after that authorization. Do not treat "the user asked for this to be wired
in" as blanket pre-authorization for every edit that turns out to require -
each additional existing-file edit needs its own explicit go-ahead, the same
way the resim fix got one.

Where a goal CAN be achieved via a new file (a wrapper, a subclass, a new
sweep-construction function that composes the existing pieces differently),
build it that way and it does not need this extra approval step - the
approval gate is specifically for edits to existing files.

AGENT ROLES - TWO WORKERS, ONE VALIDATOR

Same roles and responsibilities as the original Scenario II dispatch:
Workers implement, citing sources (Kubis page/section for physics questions,
exact file/line for code-behavior questions) and verifying claims against
the real installed environment rather than assuming. The Validator
independently re-checks spec match, re-derives numbers rather than trusting
Worker arithmetic, and - specifically for this dispatch - checks that any
"this requires an existing-file edit" claim is actually true and not just
the easiest path the Worker reached for. If a Worker proposes an existing-
file edit, the Validator should independently confirm no composition-based
alternative exists before accepting the proposal into the flagged-for-review
report.

WORKFLOW, PER TASK AREA

1. Worker implements or investigates the task area.
2. Validator reviews.
   - Confirmed: mark RESOLVED, move to final report.
   - Discrepancy found: Validator states specifically what is wrong and
     returns it to the Worker.
3. Worker revises, addressing the specific discrepancy.
4. Repeat steps 2 and 3. Maximum of 3 loops per task area.
5. If unresolved after 3 loops, mark FLAGGED FOR HUMAN REVIEW, including the
   Worker's last attempt, the Validator's last objection, and what is
   specifically unresolved.

TASK AREAS

Task A: Confirm the resim fix
- Verify pellet_scenario_resim_fix.py's fix is actually applied in
  cbp_etj_biorefinery_poplar_pellet_4_2.py (the direct .simulate() call
  replaced with resimulate_pellet_system()). If already done, confirm with
  a live test run rather than just reading the diff. If not yet done, apply
  exactly that pre-authorized change and verify it live.
- Also check whether Task 6's Tier A IndexError (from the Scenario II
  integration driver) resolves on its own now that the underlying System-
  cache staleness bug has a general fix available - these appear to be the
  same root cause discovered independently in two places. If Tier A's own
  separate System.from_units() patch becomes redundant, note this but do
  not remove it without checking Task 6's file is even meant to be edited
  further under this dispatch (it is a new file, so editing it further is
  fine).

Task B: Wire Scenario II into the GSA/Monte Carlo sweep
- First, investigate and report: exactly where and how the current sweep
  (run_gsa=True path) constructs its model - which function calls
  apply_pellet_scenario(), which calls Construct_Model_At_Scales_SAF, and
  where the boiler/turbine/distillation/pasteurization units the sweep
  actually simulates get instantiated. Confirm this precisely before
  proposing any change.
- Determine what's needed to route the sweep through the Scenario II
  modules (Tasks 1-5 of the prior build: beer_stripper_column.py,
  rectification_column.py, elevated_pressure_steam.py,
  co2_scrubber_flash_train.py, steam_recovery_compressor.py,
  pasteurization_feed_pump.py, pasteurization_steam_heater.py,
  feedwater_preheater.py, biogas_boiler_turbine_split.py,
  biogas_gas_turbine.py, capex_installation_factor_fix.py) instead of, or
  as a real replacement for, the current pellet-scenario-only path.
- Prefer building this as a new sweep-construction function (a new file)
  that composes the existing GSA parameter-sampling machinery with the
  Scenario II units, if that's achievable without editing
  gsa_saf_hafi.py/Construct_Model_At_Scales_SAF directly. If it genuinely
  is not achievable that way, follow the proposed-diff-and-flag process
  from Constraints rather than editing those files directly.
- Report explicitly on Tier A vs. Tier B from the original Task 6: Tier A
  (live splice into the actual TEA-scored recycle network) is what a real
  GSA sweep needs; Tier B (standalone, disconnected retrofit chain) is not
  sufficient for this purpose. If Tier A's approach cannot be generalized
  into the sweep loop, say so clearly rather than quietly delivering a
  Tier-B-equivalent integration that would not actually produce comparable
  MSSP numbers.

Task C: Distillation convergence stress test (addresses the flagged risk
that the rectification column's composition-target search is not reliably
convergent on arbitrary feeds)
- Build a new standalone test harness (new file) that draws a representative
  sample from the GSA's actual parameter distributions (not arbitrary
  placeholder values - use the real distributions defined in
  gsa_saf_hafi.py) and runs each sample's resulting feed through Task 1's
  rectification and beer-stripper columns' composition-target search,
  logging convergence outcome (achieved_y_top, achieved_x_bot,
  composition_converged) for every sample.
- Report the failure rate honestly. If it's low enough to be acceptable for
  a real sweep, say so with the number. If it's high enough to be a real
  problem, propose a hardening approach (e.g., a fallback tolerance, a
  bounded retry with adjusted initial guesses, or flagging non-convergent
  samples for exclusion/separate reporting rather than silently returning a
  wrong value) - build the hardening as new code, and only escalate to the
  proposed-diff process if it turns out the existing Task 1 files
  (already new, non-original files) need restructuring beyond what a
  wrapper can achieve. Note: Task 1's own files are already new files from
  the prior build, so modifying them further does not require the
  existing-file approval gate - that gate is specifically for the original,
  pre-Scenario-II codebase.

Task D: CAPEX Installation Factor and reference-anchor fixes, wired into
the sweep
- Confirm whether the sweep path (as mapped in Task B) currently
  instantiates the original GasFiredBoilerTurbogenerator or the corrected
  CorrectedGasFiredBoilerTurbogenerator from capex_installation_factor_fix.py.
  If it's still the uncorrected original, this is part of Task B's wiring
  work - flag the dependency explicitly.
- Separately, fix the reference-cost-anchor bug: the parent class's Boiler
  reference cost/capacity currently matches Kubis's spreadsheet "Ref. Case"
  row rather than the "Scenario 2" row this build targets (the Gas Turbine's
  anchor is already correct). Re-derive the correct Scenario 2 Boiler
  reference cost/capacity from the repo's own
  "Equipment breakdown for Kubis et al 2023.xlsx" (the same source Task 5
  used, don't trust the prior report's numbers restated) and build the fix
  as a further addition to the existing CorrectedGasFiredBoilerTurbogenerator
  subclass (a new-file edit, not an original-file edit, since that subclass
  is itself a new file from the prior build).
- Validator should independently re-derive both the Installation Factor
  and reference-cost-anchor figures from the spreadsheet, not just check
  that a number matches the prior report.

FINAL DELIVERABLE

1. All new/further files clearly organized (continuing in or alongside
   scenario_ii_implementation/, or a clearly-named sibling directory for
   this dispatch's additions).
2. A findings and build report in the same format as the two prior reports:
   one entry per task area with status (RESOLVED, FLAGGED FOR HUMAN REVIEW,
   or BLOCKED), what was built or found, source citations, an
   existing-file-modification check for every task (confirming zero
   unauthorized edits, and clearly itemizing the one pre-authorized resim
   fix edit as accounted for, separately from anything else), and loops
   used.
3. Any proposed-but-not-applied existing-file edits (per the Constraints
   process) presented as their own clearly labeled section: exact file,
   exact lines, exact before/after diff, and why no composition-based
   alternative worked - ready for a specific yes/no decision, the same way
   the resim fix was presented before being authorized.
4. A closing summary stating plainly: does a full GSA/Monte Carlo sweep
   through the Scenario II configuration now run end-to-end successfully,
   and if not, exactly what's still blocking it.
