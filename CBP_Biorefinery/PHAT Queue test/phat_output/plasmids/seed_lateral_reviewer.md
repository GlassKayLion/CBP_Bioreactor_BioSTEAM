---
plasmid_id: seed_lateral_reviewer
author: coordinator_01
type: reviewer_heuristics
domain: biosteam_cbp_etj_dea
---

# BioSTEAM Lateral Reviewer Heuristics — CBP + ETJ + Plasticizer

## Most common local errors — check first

### Wrong conversion value
- Esterification (DEA train): 0.95
- Oligomerization (ETJ train): 0.85
These are swapped when writers copy code between trains. Confirm explicitly.

### Split fraction polarity
Verify `split=f_ETJ` sends the correct fraction to the correct outlet.
`splitter.outs[0]` → ETJ train (f_ETJ fraction)
`splitter.outs[1]` → DEA/plasticizer train (1 - f_ETJ fraction)

### Capital cost queried before simulate()
Returns 0.0 silently. Confirm simulate() is called before any cost query.

### Stream indexed incorrectly
`unit-0` = first outlet (outs[0])
`unit.ins[0]` = first inlet
Mixing these causes wrong connections that may still converge.

### Unit not in System unit list
A unit whose output is connected but not listed in System() will not be costed.
Check every unit appears exactly once in the system unit list.

## Integration red flags — escalate to coordinator if found

- Branch point streams don't sum to ethanol feed → disconnection or
  double-use of same stream object
- TEA cost total doesn't match sum of allocated costs → allocation arithmetic error
- Biogas stream not in CHP fuel inputs
- Utility cost suspiciously close to ETJ-only baseline → plasticizer train
  utilities not included
- Sensitivity table missing one product or missing f_ETJ edge cases (0.3, 0.9)

## Reviewer output format
Write suggestions to `/tmp/phat/suggestions/{writer_id}.md`.
Do NOT write to artifact directories or modify writer code directly.
Flag severity: [CRITICAL] | [WARNING] | [MINOR]
