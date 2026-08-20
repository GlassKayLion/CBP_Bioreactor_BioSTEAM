---
plasmid_id: worker_01_vertical_review
role: vertical_reviewer
author: worker_01
task: subtask_6_vertical (integration script review)
date: 2025-01-22
status: COMPLETE
---

# Vertical Review Plasmid — Integration Script (run_biorefinery.py)

## Critical Integration Failures Identified

### Blocking Issue 1: Biogas Stream Not Properly Connected
- **Root:** cbp_upstream.py creates `biogas_to_CHP` as empty placeholder (line 310)
- **Symptom:** CHP receives zero/stub biogas; utilities costs wrong; TEA economics wrong
- **Fix:** Link `biogas_to_CHP = anaerobic_digester.outs[0]` to actual outlet
- **Impact:** Cascades to all downstream cost calculations; must fix first

### Blocking Issue 2: Feed Stream Prices Incomplete
- **Root:** Integration script only prices corn stover; H2SO4, H2, pTsOH have no prices
- **Symptom:** Operating costs underestimated by 10–20%; MSSP too low
- **Fix:** Add price initialization for all feed streams in integration
- **Code pattern:** 
  ```python
  for stream in temp_system_for_pricing.streams:
      if 'hydrogen' in stream.ID.lower():
          stream.price = 2.00  # $/kg
  ```

### Blocking Issue 3: Biogas/Solids Stream ID Search is Fragile
- **Root:** Integration uses loose ID search (`if 'biogas' in stream.ID.lower()`) instead of exact matching
- **Symptom:** If upstream renames stream, integration silently creates wrong stub
- **Fix:** Use exact ID matching + strict validation with mass flow sanity checks
- **Code pattern:** Fail loudly if stream not found or F_mass < threshold

## Integration Friction Points

### Friction 1: System Rebuilding in TEA Module
- **Problem:** Integration pre-builds all systems, then TEA rebuilds them internally
- **Cost:** ~2x simulation time; potential for stream divergence
- **Solution:** Refactor TEA to accept pre-built system as optional parameter
- **Pattern:** `run_tea_analysis(full_system=..., jet_fuel=..., dea_product=..., ...)`

### Friction 2: No Explicit Stream Export Contract
- **Problem:** Modules use `return (system, stream)` tuples, but stream identity depends on ID search
- **Better:** All modules should export dict of key streams: `{'ethanol_product': stream_obj, ...}`
- **Pattern:** Establishes clear dependency tracking between modules

### Friction 3: Chemical Definitions Spread Across Modules
- **Problem:** Dodecene, Dodecane, DEA chemicals defined in different modules
- **Better:** Single `chemicals_definitions.py` imported by all
- **Pattern:** Ensures consistent chemical properties and avoids duplication

## Patterns That Work Well

1. **Defensive chemical loading:** Integration tries to import BIOREFINERY_CHEMICALS, falls back to minimal set
2. **Single thermo setup:** `tmo.settings.set_thermo()` called once at start; all downstream inherit
3. **System merging:** Explicit unit list + deduplication prevents namespace conflicts
4. **Validation checks:** Post-simulation assertions on key metrics (purity, mass balance, cost allocation)
5. **Try/except with reporting:** Failures are caught and logged instead of crashing blindly

## Patterns That Cause Trouble

1. **Silent fallback stubs:** When a stream is not found, create empty/wrong stub instead of failing → hides upstream errors
2. **Loose ID-based stream search:** Fragile to upstream naming changes
3. **Missing explicit price initialization:** Costs scatter across modules; hard to track complete operating cost
4. **Redundant system building:** TEA rebuilds what integration already built → inefficiency + divergence risk
5. **Incomplete validation:** Checks individual purities/balances but not integrated stream routing (split fractions, material flow)

## Systemic Issues Across All 6 Subtasks

### Issue 1: Stream Population Semantics
- **Problem:** Some streams are "created" as placeholders (biogas_to_CHP) and never populated
- **Root cause:** Design mismatch between subsystem API (units with .outs[]) and integration expectation (named streams as return values)
- **Fix pattern:** Always export streams as return values, never as implicit "find by ID" objects

### Issue 2: Thermo Scope Violations (Avoided But Risk Present)
- **Pattern to watch:** Each module could call `set_thermo()` independently
- **Mitigation:** Only cbp_upstream defines BIOREFINERY_CHEMICALS; others inherit or avoid reset
- **For next task:** Check if all future modules avoid calling `set_thermo()` again

### Issue 3: Cost Accounting Fragmentation
- **Problem:** Unit capital costs (baseline_purchase_costs), stream prices (stream.price), utility costs (utility_costs_dict), and TEA costs (from system.simulate()) are stored in different places
- **Risk:** Easy to miss costs or double-count
- **Solution:** Establish single source of truth for all costs before TEA (pre-compute all, pass to TEA)

## Quick Reference: Critical Checks for Future Integrations

**If reviewing similar BioSTEAM integration script:**

✓ **Must check:**
1. Are all feed streams explicitly priced? (grep for `stream.price = `)
2. Is thermo set exactly once? (grep for `set_thermo` — should appear once)
3. Are biogas/waste streams properly populated from upstream units? (trace outlet connections)
4. Does TEA get pre-computed costs or rebuild systems? (check function signature and call)
5. Are stream ID searches loose (contains check) or exact (== match)? (examine all stream lookups)

⚠ **Should check:**
- Are validation checks comprehensive (not just local purity, but also integrated flow)?
- Are error messages informative (fail loudly with context, not silent stubs)?
- Does code document expected stream IDs from upstream modules?
- Are redundant simulations eliminated?

✗ **Common mistakes to avoid:**
- Fallback stubs for critical streams (biogas, solids, product) — should fail instead
- Incomplete feed stream pricing
- Loose stream ID searches (fragile to naming changes)
- No explicit validation of stream population (empty stream could pass checks)
- Redundant system rebuilding (efficiency + correctness issue)

## Lessons for Future Vertical Reviewers

### Lesson 1: Biogas/Waste Stream Integration is Surprisingly Fragile
In this task, biogas stream is created but empty (fundamental design issue in subtask_1). The integration script tries to find it by ID search (fragile). A more robust design would:
- Have all modules return a dict of key streams: `{'ethanol_product': ..., 'biogas': ..., 'solids': ...}`
- Integration then uses these returns instead of searching by ID
- Fails loudly if expected keys are missing

### Lesson 2: Feed Stream Pricing is Often Forgotten
Multiple feed streams (H2SO4, H2, catalyst) are not priced in integration. This is easy to miss because the code runs without errors (optional stream.price). Always grep for `stream.price = ` and verify all input streams are covered.

### Lesson 3: System Rebuilding is a Sign of Design Coupling
When one module (TEA) rebuilds what another (integration) already built, it's a sign of unclear responsibility. Better: establish who owns system building (integration) and who owns analysis (TEA), then pass objects between them.

### Lesson 4: Fallback Stubs are a Code Smell
The integration script's fallback stubs for biogas/solids are convenient for testing but dangerous in production. Better: fail loudly with context (e.g., "biogas stream not found; check cbp_upstream.py exports") instead of silently creating wrong data.

## Integration Test Checklist for Handoff

Before deploying an integration script like this, verify:

- [ ] All feed streams are priced (H2SO4, H2, adipic acid, catalyst, stover)
- [ ] Biogas and solids streams are traced to actual unit outlets (not empty placeholders)
- [ ] No fallback stubs for critical streams (biogas, products)
- [ ] TEA receives pre-built system instead of rebuilding internally
- [ ] Ethanol split (f_ETJ parameter) is validated post-simulation
- [ ] Disc mill and other capital costs are validated in final system
- [ ] Stream composition validates (e.g., biogas has CH4 content, not empty)
- [ ] All validation checks pass (mass balance, purity, cost allocation)

---

**Status:** VERTICAL REVIEW COMPLETE ✓  
**Quality of artifact reviewed:** Mixed (good integration structure, critical integration failures)  
**Confidence in findings:** HIGH (traced all module signatures and cross-dependencies)

