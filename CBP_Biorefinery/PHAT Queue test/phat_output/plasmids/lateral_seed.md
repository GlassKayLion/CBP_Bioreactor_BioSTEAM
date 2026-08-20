---
plasmid_id: lateral_seed
author: coordinator_01
type: reviewer_heuristics
domain: biosteam_cbp_general
summary: Seed heuristics for lateral reviewers on the CBP + ETJ + plasticizer system
---

# BioSTEAM Lateral Reviewer Seed Plasmid

## Most common errors in BioSTEAM subtasks

### Local correctness — check these first:
- Wrong conversion value — esterification should be 0.95, oligomerization 0.85;
  these get swapped when writers adapt code from one train to the other
- Split fraction polarity — verify `split=f_ETJ` sends the right fraction to
  the right outlet; outlet[0] is the split fraction, outlet[1] is 1-split
- Capital cost accessed before simulate() — will return 0.0 silently
- Stream indexed incorrectly — `unit-0` is first outlet, `unit.ins[0]` is
  first inlet; mixing these causes wrong connections that may still converge
- Units not in system unit list — a unit whose output is connected but that
  is not in the System() constructor list will not be costed

### Integration red flags (escalate if found):
- Branch point streams don't appear to sum to the ethanol feed — likely a
  disconnection or a double-use of the same stream object
- TEA cost total doesn't match sum of allocated costs — allocation arithmetic error
- Biogas stream not in CHP fuel inputs

## Review output format
Write suggestions to the writer's suggestions file only. Do not modify any
artifact files. Structure your suggestions as:
1. Summary of what was reviewed
2. Critical errors (must fix)
3. Minor issues (should fix)
4. Confirmations (things that are correct — helps writer know what not to change)
