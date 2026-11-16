# Finding: BioSTEAM 2.44.3 zeroes the cooling tower

**Date:** 2026-10-13
**Status:** root cause confirmed by execution; local patch written and reviewed,
NOT yet run against the corn stover model
**Affects:** every run on py39/biosteam 2.44.3 — the 2019 Kubis validation and
the 2024 SAF configurations alike
**Patch:** `corrected_cooling_tower.py` (this folder)

## What is wrong

`biosteam/facilities/_cooling_tower.py:96-98`, version 2.44.3:

```python
return_cooling_water.imol['7732-18-5'] = \
self.design_results['Flow rate'] = \
cooling_tower_chemicals.imass['Water'] = 2 * return_cooling_water.F_mol / 4.4e+05
```

Python evaluates the right-hand side once and then assigns left to right. The
expression reads `return_cooling_water.F_mol` — the stream's own value from the
previous pass — and writes the result back into that same stream. So every
`_design` call multiplies the cooling water flow by `2/4.4e5 = 4.5455e-6`.

The `2/4.4e5` factor belongs to the cooling tower chemicals alone. The chained
assignment applied it to the flow rate as well, and made it recursive.

A `UtilityAgent.to_stream()` starts at 1 kmol/hr, so after n passes the flow is
`4.5455e-6 ** n`.

## Evidence

Executed on biosteam 2.44.3 with a one-exchanger synthetic system:

| pass | Flow rate (kmol/hr) | installed (USD) | power (kW) |
|---|---|---|---|
| 1 | 4.545455e-06 | 3.79e-02 | 2.06e-08 |
| 6 | 8.819905e-33 | 7.36e-21 | 4.01e-35 |
| 11 | **1.7113959935614865e-59** | 1.47e-39 | **7.774531969219287e-62** |

Both baseline records of 2026-10-09 hold power `7.774531969219287e-62` kW,
matching pass 11 exactly. The 2019 ethanol record's JSON holds flow
`1.7113959935614865e-59`; the 2024 config B workbook shows
`1.711395993561487e-59` at Excel's stored precision. So the pipeline simulates
the cooling tower 11 times and the flow decays to nothing.

What that costs us: the tower ends up with no installed cost, no pump or fan
power, and no cooling tower chemicals, while still serving the plant's entire
cooling load — 479.95 GJ/hr in the 2024 config B record, 387.02 GJ/hr in the
2019 ethanol record.

This also explains the long-standing `cooling_tower_chemicals` flow of
"0.0 kg/hr". It is the same defect, not a reporting artifact: that stream is set
to the same decayed scalar.

## Fixed upstream

biosteam 2.53.11, `_cooling_tower.py:85-86`:

```python
cooling_water_flow = self.design_results['Flow rate'] = hu.flow
cooling_tower_chemicals.imass['Water'] = 2 * cooling_water_flow / 4.4e+05
```

The flow now comes from the mixed cooling utility, and the chemicals factor
applies only to chemicals.

## Why we patched rather than upgraded

2.53.11 also cut `CoolingTower._N_ins` from 3 to 2, dropping the
`return_cooling_water` inlet, so its `_design` cannot be dropped into 2.44.3
verbatim.

The py312/2.53.11 migration branch is a separate unfinished piece of work. Its
most recent run log, `BioSTEAM updated fork/baseline_run14.log`, reports an
ethanol MESP of $68,385.466/gal, a TCI of $30.5 trillion and a Tier B condenser
duty 7.34x Kubis. `PHASE4_SWEEP_SUMMARY.md` in that folder records the migrated
`RectificationColumn` converging at 5.3x to 21.1x Kubis across six
configurations, at roughly 9 minutes per `.simulate()`. The column migration is
the blocker there, not the cooling tower.

## The patch

`corrected_cooling_tower.py` defines `CorrectedCoolingTower`, a subclass of the
2.44.3 class overriding `_design` only, and
`apply_corrected_cooling_tower(FE)` / `revert_cooling_tower(FE)`, which swap
`__class__` the same way the pellet scenario swaps the boiler
(`pellet_scenario_poplar.py:437`). Cost items, `F_BM`, `_N_ins`, `evaporation`
and `blowdown` are all inherited unchanged.

Equivalence, measured on the same synthetic system, patched 2.44.3 against
native 2.53.11:

| | patched 2.44.3 | native 2.53.11 |
|---|---|---|
| Flow rate, kmol/hr | 24529.551115481616 | 24529.551115481616 |
| installed cost, USD | 307960.6086564556 | 307960.6086564556 |
| power, kW | 111.4328770520514 | 111.4328770520514 |
| chemicals, kg/hr | 0.11149795961582552 | 0.11149795961582552 |
| system feed mass, kg/hr | 117971.70554577648 | 117971.70554577648 |

Identical, and stable across passes.

One deliberate decision, which the independent review changed: `ins[0]` and
`outs[0]` are left at **zero** rather than set to the circulating flow. Nothing
the unit computes reads them; writing them does not help the mass balance
(`outs[0]` is a flow proxy of `ins[0]`, so the pair cancels at any value); and
setting them re-creates the large phantom feed/product pair that 2.53.11
removed on purpose, which would corrupt feed-mass aggregates and, if that
stream ever picked up a price, the material cost. They remain a vestigial
closed loop and should be excluded from feed and product aggregates.

## Expected effect on the TEA

Order-of-magnitude only, scaled from the recorded cooling duties using the
class's own cost items:

| | cooling duty | flow | installed | power | electricity |
|---|---|---|---|---|---|
| 2024 config B | 441 GJ/hr | ~301,000 kmol/hr | ~$2.7M | ~1,370 kW | ~$0.94M/yr |
| 2019 ethanol | 387 GJ/hr | ~264,000 kmol/hr | ~$1.9M | ~1,200 kW | ~$0.69M/yr |

These use 2.53.11's default cooling-water span (305.37 → 324.817 K). Our
`cooling_water` agent sits at 301.15 K and the records do not store its
`T_limit`, so the real flow and cost may differ. MESP and MSSP both rise. Since
the 2019 validation is affected too, part of the $1.59 vs $1.34 MESP gap may
close here.

## Not yet established

- The patch has not been run against the corn stover model. Every number it
  will produce there is unverified.
- The equivalence above is on a one-consumer system. 2.44.3 stores
  `cooling_water_utilities` as a `set` and 2.53.11 as a `list`, so with many
  exchangers the summation order differs and last-digit agreement with upstream
  is not guaranteed. That is inherited from stock 2.44.3, not introduced here.
- Whether anything downstream aggregates `system.feeds` mass or applies
  characterization factors to blank-ID streams was not run against a patched
  model.
- `parameters_2019.csv` does not cover this. The registry tracks declared
  parameters and their year basis; this is a code defect in a facility's design
  method, with no parameter to declare.

## Review

Written with the writer-checker workflow. The independent review returned two
HIGH findings, both fixed: a fabricated rationale for a duplicated
`_load_utility_agents()` call (it is a provable no-op, kept only for fidelity),
and the `ins[0]` assignment described above. Five medium findings were also
fixed: a misquoted record figure, an untested "stale" claim in the swap message,
`ticket_name`/`line` regenerating on subclassing, a `revert` path that could
silently leave the corrected class installed, and an unsourced py312 claim.

The post-review edits — zeroing `ins[0]`, pinning `ticket_name`/`line`, the
decay-pass arithmetic in the swap message, and the recovery on the early-return
path — were verified by execution against both biosteam versions but have not
been through a second independent review.
