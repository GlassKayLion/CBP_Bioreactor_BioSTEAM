POPLAR PELLET-FORMATION CBP BIOREFINERY - KUBIS ET AL. 2023 SCENARIO II IMPLEMENTATION

PURPOSE

Implement Kubis et al. 2023 Scenario II's unit process layout for the
poplar pellet-formation CBP biorefinery. This is a build task, not an
investigation - the prior read-only report
(poplar_pellet_kubis_compliance_findings_report.md) already identified what
is missing; this dispatch is about creating it.

Kubis's scenarios are cumulative: Scenario II equals Scenario I's
heat-recovery redesign plus Scenario II's biogas-turbine split, layered on
top of the Reference case. All of it needs to be built.

CONSTRAINTS - READ BEFORE DOING ANYTHING ELSE

No existing file in the codebase may be modified, in any way, for any
reason. This applies to every file touched by the prior investigation,
including but not limited to cbp_etj_biorefinery_poplar_pellet_4_2.py,
pellet_scenario_poplar.py, pellet_train.py, cbp_etj_biorefinery_poplar.py,
CBP_Biorefinery_Poplar_BTR.py, cbp_reactor.py, parameters.py, and anything
in the installed biorefineries, Cellulosic_Ethanol_BioSTEAM, or ATJ
packages.

All changes must take the form of new files that achieve the Scenario II
layout by importing, subclassing, wrapping, or composing with the existing
code - never by editing it in place, never by monkeypatching existing
objects' methods post-hoc in a way that mutates shared state, and never by
copy-pasting an existing file under a new name and editing the copy (that
creates a second source of truth and defeats the point - extend via
composition or subclassing instead, referencing the original).

- If achieving a Scenario II requirement genuinely appears to be impossible
  without touching an existing file, stop and flag it rather than modifying
  the file anyway. Explain specifically why composition or subclassing
  doesn't work for that case.
- Every new file must clearly document, at the top, which existing file(s)
  it depends on or extends, and why.
- The end state should be: original files completely untouched (verifiable
  by diff or hash against their pre-task state), plus a set of new files
  that, together, assemble into a working Scenario II configuration.

AGENT ROLES - TWO WORKERS, ONE VALIDATOR

Worker agents (2)
- Implement assigned task areas as new files, per the specs below.
- Before writing any code for a task area, verify the relevant existing API
  directly (read the actual source, or run a minimal read-only inspection
  of the installed package) rather than assuming an attribute or method
  exists because a prior report or this document mentions it in passing.
- Cite the Kubis et al. 2023 page/section the implementation is targeting,
  directly in the new file's docstring or comments.
- If a task area turns out to depend on something another Worker is
  building, coordinate the interface (e.g., an expected stream name or
  function signature) rather than each guessing independently.

Validator agent (1)
- Reviews every new file against: (a) does it actually implement the cited
  Kubis spec, checked against the paper directly, not just against this
  document's paraphrase of it; (b) does it genuinely avoid modifying any
  existing file, checked via diff or hash rather than taking the Worker's
  word for it; (c) is the physics or energy balance actually being
  computed, or is it another cost-allocation overlay masquerading as a
  physical implementation (this exact failure mode was found in the
  current code by the prior investigation - do not let it recur in the new
  files).
- Re-derive key numbers rather than trusting the Worker's arithmetic where
  feasible (e.g., if a Worker claims a compressor outlet reaches 124 C,
  check that against the stated inlet conditions and efficiency, rather
  than accepting the docstring).

WORKFLOW, PER TASK AREA

1. Worker implements the task area as new file(s), with source citations.
2. Validator reviews.
   - Confirmed: mark RESOLVED, move to final report.
   - Discrepancy found: Validator states specifically what is wrong (spec
     mismatch, existing-file modification, physics not actually
     implemented, etc.) and returns it to the Worker.
3. Worker revises, addressing the specific discrepancy.
4. Repeat steps 2 and 3. Maximum of 3 loops per task area.
5. If unresolved after 3 loops, stop work on that task area and mark it
   FLAGGED FOR HUMAN REVIEW in the final report, including the Worker's
   last attempt, the Validator's last objection, and what is specifically
   unresolved. Do not proceed to build downstream task areas that depend on
   a flagged one - note the dependency and mark those as blocked, not
   attempted.

TASK AREAS

Task 0: Pre-implementation verification (do this first; blocks everything else)
- Confirm whether the installed BioSTEAM version has a native Brayton-cycle
  gas turbine unit, or whether Task 4 requires building one from scratch
  (e.g., via a bst.Unit subclass with a custom _run and _design). Verify by
  direct inspection of the installed package - do not assume.
- Confirm whether a beer-stillage economizer (preheating beer feed via
  recovered stillage heat) already exists anywhere in the poplar pathway,
  analogous to the one confirmed present in the cornstover pathway earlier
  - this determines whether Task 2 needs to build one from scratch or
  extend an existing analog.
- Confirm the Lr/Hr recovery-spec direction (which key is "light," which
  recovery target maps to which product stream) on the beer and
  rectification columns as currently configured, via direct inspection -
  needed correctly before Task 1 can set bottoms and overhead purity
  targets without silently converging to the wrong column behavior.
- If any of these cannot be resolved confidently, flag immediately rather
  than guessing and letting the guess propagate into every downstream task.

Task 1: Distillation train redesign (Scenario I prerequisite)
New file(s), building on or wrapping the existing biorefineries.ethanol
columns without editing that package.
- Beer column: 3.2 atm, 16 to 25 stages; remove the overhead condenser
  (conventional stripper - vapor leaves the top stage directly, no
  reflux).
- Rectification column: 3.1 atm, 35 to 24 stages, 0.006 atm per stage
  pressure drop; bottoms fixed at 0.05 mass percent ethanol (vary reboiler
  duty); overhead fixed at 92.5 mass percent ethanol (vary reflux ratio);
  feed stages - wet ethanol vapor at stage 16, molecular sieve recycle at
  stage 10.
- Swap the rectification column's condenser from air-cooled or
  generic-utility to a water-cooled configuration whose duty is captured
  as a real stream, not a utility sink, for Task 3 to consume.
- Raise boiler steam supply from 2.1 to 4.44 atm to fire the
  elevated-pressure columns.
- Cite Kubis et al. 2023's distillation and heat-recovery methodology
  section.

Task 2: Upstream CO2 scrubber loop
New file(s).
- Pump discharging the beer stream at 2 atm into the scrubber recycle
  loop.
- Beer stream preheated to 114 C via a beer-stillage economizer (build new,
  or extend an existing analog per Task 0's finding).
- Adiabatic flash at 2 atm and 114 C recycling separated CO2 back to the
  scrubber, targeting greater than 99.9 percent CO2 removal before
  distillation.
- This compensates for the beer column's lost separation capacity from
  removing its condenser in Task 1 - the Validator should check that this
  is actually true (that overall recovery and purity targets are still met
  end-to-end), not just that the unit exists.

Task 3: Pasteurization heat-recovery completion
New file(s).
- A compressor (75 percent isentropic efficiency) taking Task 1's
  recovered low-pressure steam to 1.2 atm and 124 C.
- An explicit stream and duty link from the compressor outlet into
  pasteurization, replacing the current generic-utility heating - this is
  the mechanism that actually justifies the 105 C, 1.2 atm, 30 minute
  conditions already present as bare parameters in the existing code.
- An additional pump discharging slurry at 1.2 atm feeding the
  pasteurization tank.
- A spiral plate heat exchanger recovering roughly one quarter of
  post-pasteurization heat for feedwater preheat (33 to 50 C target).
- The Validator should specifically check this is not another cost-only
  overlay - confirm an actual duty and mass balance connects the
  distillation condenser to pasteurization, replacing rather than merely
  supplementing the existing generic utility draw.

Task 4: Biogas physical split (Scenario II's defining addition)
New file(s). Flagged in advance as the highest-uncertainty task area -
budget more Validator scrutiny here.
- A real splitter dividing surplus biogas 61 percent to the boiler and 39
  percent to the turbine.
- The turbine must have its own independent energy balance as a genuinely
  separate device, not cost line items layered on one shared unit, which
  is the exact failure mode the prior investigation found in the current
  code. This depends on Task 0's finding about native BioSTEAM turbine
  support.
- If no native unit exists and building one from scratch is a large
  undertaking, it is acceptable to flag this specific sub-requirement as
  needing human review and prioritization, rather than the Worker
  attempting a from-scratch thermodynamic turbine model under time
  pressure - say so explicitly rather than shipping a superficial
  approximation.

Task 5: CAPEX Installation Factor fix
New file - a corrected cost-calculation wrapper or subclass, not an edit to
pellet_scenario_poplar.py.
- The existing GasFiredBoilerTurbogenerator's installed_cost property
  omits the second-stage 1.8x Installation Factor for the Boiler and Gas
  Turbine line items (it applies the factor correctly only for the Heat
  Recovery HX) - confirmed by the prior investigation, understating
  installed CAPEX for those two items by roughly a factor of 1.8.
- The new file should provide a corrected cost calculation (for example, a
  subclass overriding just the installed_cost property, or a standalone
  function applying the missing factor) that reproduces Kubis's
  spreadsheet figures exactly: 2.52 million dollars for the Boiler, 6.70
  million dollars for the Gas Turbine.

Task 6: Integration driver
A new top-level script. Assembles the base biorefinery, the existing
pellet scenario, and all new Task 1 through 5 units into one working
Scenario II configuration, by importing and composing - not modifying -
every file involved. Should run end-to-end (this is a verification step
only - a successful run is not license to skip Validator review of the
individual pieces).

FINAL DELIVERABLE

1. All new files, organized in a clearly-named new directory (for example,
   scenario_ii_implementation/) so it is unambiguous what is new versus
   original.
2. A findings and build report in the same format as the prior
   investigation, with one entry per task area containing: a short title;
   a status of RESOLVED, FLAGGED FOR HUMAN REVIEW, or BLOCKED (naming the
   task area it depends on); the new file path(s); what it implements; the
   Kubis page or section source; an existing-file-modification check (a
   diff or hash confirmation, or an explicit note if the task required
   touching something and was therefore flagged instead); and the number
   of loops used. Flagged entries should additionally include the Worker's
   last attempt, the Validator's last objection, and a one-sentence
   statement of what is unresolved.
3. A closing summary stating which task areas are fully built, which are
   flagged, and, critically, confirmation that every original file listed
   in Constraints is byte-identical to its pre-task state.
