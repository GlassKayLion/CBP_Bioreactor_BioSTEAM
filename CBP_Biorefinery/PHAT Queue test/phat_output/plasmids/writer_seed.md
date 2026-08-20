---
plasmid_id: writer_seed
author: coordinator_01
type: writer_heuristics
domain: biosteam_cbp_general
summary: Seed heuristics for all writers on the CBP + ETJ + plasticizer system
---

# BioSTEAM Writer Seed Plasmid

## Unit connection pattern
Always connect units explicitly before adding to a System:
```python
unit = bst.Unit('tag', ins=upstream-0, outs='stream_name')
```
Never rely on implicit stream creation for multi-output units.

## Simulate before querying
Call `sys.simulate()` before accessing any stream flow, temperature, or
cost attribute. Querying before simulation returns stale or zero values.

## Installed cost, not purchase cost
Use `unit.installed_cost` for TEA capital cost aggregation.
`unit.baseline_purchase_costs` behavior changed across BioSTEAM versions
and may double-count items.

## Biogas is a critical connection
The anaerobic digestion unit produces a biogas stream. It must be explicitly
connected to the CHP (combined heat and power) unit as a fuel input.
A disconnected biogas stream will cause the energy balance to be wrong
and the simulation to appear to converge while giving incorrect utility costs.

## Disc mill capital
The disc mill scaling exponent is 0.6. Reference: $2.4M at 2000 MT/day.
Add it to the system unit list exactly once. It is easy to accidentally
include it in both the pretreatment section and the full system unit list.

## Stream mass balance check (branch point)
After simulate(), always verify:
```python
assert abs(splitter.ins[0].F_mass - sum(s.F_mass for s in splitter.outs)) < 1e-3
```

## Esterification conversion
DEA synthesis uses Fischer esterification. Conversion = 0.95 (of adipic acid).
Do not use the ETJ oligomerization conversion (0.85) here — they are
different reactions with different conversion targets.

## Split fraction polarity
`split=f_ETJ` sends fraction f_ETJ to outlet[0]. Verify outlet[0] is the
stream feeding the ETJ train and outlet[1] feeds the plasticizer train.

## Units in system list
Every unit whose cost must be captured must appear in the System() constructor
unit list. A unit whose output is connected but not in System() will not be costed.
