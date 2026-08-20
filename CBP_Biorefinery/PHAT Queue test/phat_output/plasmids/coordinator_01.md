---
plasmid_id: coordinator_01
author: coordinator_01
type: coordinator_heuristics
domain: biosteam_cbp_etj_dea_biorefinery
session: full_run_correction_passes
date: 2025-01-22
---

# Coordinator Heuristics — CBP+ETJ+DEA BioSTEAM Biorefinery

## Task Decomposition Pattern
For a multi-module BioSTEAM biorefinery: decompose by physical train
1. Upstream (CBP fermentation + separation) — highest dependency; do first
2. Downstream trains (ETJ, plasticizer) — parallel, both depend on upstream
3. CHP/Utilities — depends on upstream biogas/solids streams
4. TEA — depends on all physical trains
5. Integration script — depends on all modules; highest coordination complexity
6. Vertical review — always after integration script is complete

## Critical BioSTEAM API Patterns
- `build_upstream()` should return N-tuple explicitly — do not make callers search by stream ID
- `bst.Stream.search()` does NOT exist — use `_find_stream_by_id()` or iterate `system.streams`
- `Unit.baseline_purchase_costs` (dict) does NOT exist — use `Unit._baseline_purchase_cost` (float) for simple override, or `cost_items` dict for multi-item units
- `bst.settings.set_thermo()` RESETS global thermo — downstream modules must inherit, not reset
- Simulation assertions must be guarded by `if stream.F_mass > 0` — raw stream objects have zero flow before simulate()

## Stream Connection Best Practices
- Pass streams directly via function parameters and return tuples — never search by ID in integration
- 4-tuple return `(system, product, biogas, solids)` is the correct pattern for upstream modules with waste streams
- ETJ and DEA trains should accept stream as parameter, not import a global name from upstream module

## Review Protocol Heuristics
- First lateral review often catches API compatibility issues that writers miss (they assume their API calls work)
- Second correction pass is usually needed when lateral review catches BioSTEAM-specific non-existent methods
- Vertical review checklist should have groups: (A) stream linkage, (B) return types, (C) feed prices, (D) capital cost API, (E) assertions, (F) checks, (G) cross-module coherence, (H) overall readiness
- APPROVED WITH NOTES is the most common verdict for well-written BioSTEAM code — don't iterate further unless REQUIRES ADDITIONAL CORRECTION

## Worker Assignment Heuristics
- Return original author to correction passes — they have domain context in their plasmid
- Lateral reviewer should be TEA/API-expert agent (worker_04 pattern worked well)
- Vertical reviewer should be highest-fill idle agent with broad system knowledge
- Don't spawn worker_03 for API-heavy corrections — they have plasticizer domain specialty

## Subtask Dependencies
- Correction passes on upstream must complete before integration script corrections
- Lateral review blocks writer from compressing — always let writer finish correction pass first
- Final vertical review should read correction_notes_v2.md files, not just the corrected code

## Chemical Database Notes
- Dodecene, Dodecane: may not be in BioSTEAM default DB — need dynamic creation
- DiethylAdiapate (DEA): likely not in default DB — add with MW, Hf, Tb estimates
- All custom chemicals need: ID, MW, Hf (J/mol), Tb (K), Cn (heat capacity), rho (kg/m³)

## Pre-Validation Checklist
1. Import chain smoke test: `python -c "from cbp_upstream import build_upstream; s,e,b,g = build_upstream()"`
2. BioSTEAM version: `bst.__version__` >= 2.30.0
3. Chemical availability: Dodecene, Dodecane, DiethylAdiapate in `tmo.settings.chemicals`
4. Biogas flow: `b.imass['CH4'] > 0.1` after simulate()
5. Ethanol purity: `e.imass['Ethanol'] / e.F_mass > 0.995` after simulate()
