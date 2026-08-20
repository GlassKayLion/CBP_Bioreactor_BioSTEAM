---
phat_version: 1.0
---

# PHAT Task: Cellulosic Ethanol Biorefinery with Plasticizer Co-Product

## Task description

Build a BioSTEAM process simulation and techno-economic analysis (TEA) for a
cellulosic biorefinery that produces ethanol via consolidated bioprocessing (CBP)
and upgrades a fraction of that ethanol via two parallel routes:

1. **ETJ train** — dehydration → oligomerization → hydrogenation → sustainable
   aviation fuel (jet-range hydrocarbons)
2. **Plasticizer train** — esterification of ethanol with adipic acid →
   diethyl adipate (DEA), a bio-based plasticizer

The feedstock is **corn stover** at 2000 MT/day dry basis. CBP uses the
Lynd 2017 design basis. After distillation, purified ethanol is split at a
configurable split fraction: `f_ETJ` goes to the ETJ train, `(1 - f_ETJ)`
goes to the plasticizer train. Baseline `f_ETJ = 0.6`.

All code must be written in Python using BioSTEAM (v2.x). The TEA must report
minimum selling prices (MSSP) for both jet fuel and DEA, using **economic
allocation** to apportion capital and operating costs across both products.

---

## Context

### Process basis
- Feedstock: corn stover, 2000 MT/day dry, composition per NREL 2011
  (glucan 35.05%, xylan 19.53%, lignin 15.76%, ash 4.93%, remainder extractives/water)
- CBP design basis: Lynd 2017 — 88% cellulose/hemicellulose solubilization,
  88.2% monomer-to-ethanol conversion, 37°C fermentation, 7-day residence time
- Pretreatment: cotreatment (disc mill + mild acid, no separate enzymatic hydrolysis)
- Ethanol recovery: beer column + rectifier, 99.5 wt% ethanol product

### ETJ train (existing, adapt from CBP-ETJ model)
- Dehydration: ethanol → ethylene over alumina catalyst, 300°C, 0.1 MPa,
  99% conversion
- Oligomerization: Friedel-Crafts type, ethylene → C8-C16 olefins,
  Amberlyst-35 catalyst, 150°C, 3.5 MPa, 85% conversion
- Hydrogenation: olefins → paraffins, Ni catalyst, 200°C, 5 MPa, 99% conversion
- Product: SAF (jet-range hydrocarbons, C8-C16)

### Plasticizer train (new)
- Reaction: 2 EtOH + adipic acid → diethyl adipate + 2 H₂O
  (Fischer esterification, acid-catalyzed, p-toluenesulfonic acid catalyst)
- Conditions: 120°C, atmospheric pressure, 95% conversion of adipic acid
- Adipic acid is a purchased feedstock at $1.50/kg
- Separation: distillation column to remove water and recover excess ethanol,
  then DEA purification to 99 wt%
- Product: diethyl adipate (DEA), CAS 141-28-6, MW 202.25 g/mol
- DEA selling price: $2.20/kg

### TEA conventions
- Cost year: 2024 (CEPCI 800)
- Lang factor method for capital cost estimation (Lang factor = 4.74 for
  fluid processing)
- Operating hours: 8410 hr/yr
- Utility costs: electricity $0.07/kWh, steam $17.6/GJ, cooling water $0.19/GJ
- Economic allocation: allocate capital + operating costs proportional to
  revenue from each product
- H₂ price for ETJ hydrogenation: $2.00/kg
- Corn stover feedstock price: $71.26/MT

### BioSTEAM conventions (critical)
- Use `bst.System.simulate()` before accessing stream flows or costs
- Access installed equipment costs via `unit.installed_cost`, NOT
  `unit.baseline_purchase_costs` (version-dependent behavior)
- All streams must be connected before simulate() — check for disconnected
  streams with `sys.streams` before running
- Use `bst.TEA` with `IRR=0.10`, `duration=(2023, 2043)`, `depreciation='MACRS7'`
- Report MSSP via `tea.solve_price(product_stream)`
- Disc mill capital cost uses scaling exponent 0.6 with reference cost
  $2.4M at 2000 MT/day reference capacity — do NOT add it twice
- Biogas from anaerobic digestion must be connected to the CHP system;
  a disconnected biogas stream is a common critical error

### Branch point setup
```python
# After distillation, split ethanol stream
ethanol_splitter = bst.Splitter('S_ETJ_split',
    ins=rectifier-0,      # rectifier overhead = pure ethanol
    outs=('ethanol_to_ETJ', 'ethanol_to_DEA'),
    split=f_ETJ            # fraction to ETJ train
)
```
The split must conserve mass: `ethanol_to_ETJ.F_mass + ethanol_to_DEA.F_mass`
must equal `rectifier-0.F_mass` after simulation.

---

## Success criteria

1. **Simulation converges** without errors on `sys.simulate()`
2. **Mass balance closes** at branch point — streams sum to inlet within 0.1%
3. **ETJ train MSSP** reported in $/gal jet fuel (baseline range: $4.50–6.00/gal
   at f_ETJ = 0.6 is plausible given prior CBP-ETJ results)
4. **DEA MSSP** reported in $/kg (should be below market price of $2.20/kg
   at reasonable f_ETJ to indicate economic viability)
5. **Economic allocation** applied correctly — allocated costs sum to total
   system cost within 1%
6. **Sensitivity output** — MSSP for both products reported at
   f_ETJ ∈ [0.3, 0.5, 0.6, 0.7, 0.9] as a table
7. **All unit operations documented** with brief inline comments identifying
   stream connections

---

## Suggested subtask decomposition

- subtask_1: CBP upstream section — feedstock handling through distillation
  (adapt from existing CBP-ETJ model; establish and validate ethanol stream
  before branch point)
- subtask_2: Branch point and ETJ train — splitter setup + ETJ unit operations
  (dehydration, oligomerization, hydrogenation); validate ETJ stream flows.
  Develop against the ethanol-stream interface convention documented above —
  does not need subtask_1's actual code complete, only the agreed interface.
- subtask_3: Plasticizer train — esterification reactor, water removal column,
  DEA purification; validate DEA product purity and yield. Same interface-
  contract note as subtask_2 — parallel-eligible with it.
- subtask_4: Utilities and heat integration — CHP, cooling water, steam;
  must account for both downstream trains; validate biogas connection.
  [depends: subtask_1, subtask_2, subtask_3]
- subtask_5: TEA — economic allocation, MSSP calculation for both products,
  sensitivity table across f_ETJ values.
  [depends: subtask_1, subtask_2, subtask_3, subtask_4]
- subtask_6: Integration validation — confirm mass balance at branch point,
  check allocated costs sum, verify unit connections, run full system simulate().
  [depends: subtask_1, subtask_2, subtask_3, subtask_4, subtask_5]

---

## Initial plasmids

### writer

**Global thermo state — do not reset it**
Never call `tmo.settings.set_thermo(...)` or `bst.settings.set_thermo(...)`
unconditionally. This silently destroys chemicals registered by other
subtasks that ran before you. Accept a `thermo` parameter in your build
function; if it's provided, extend it (add your subtask's chemicals to it),
never replace it. Only create+set a brand-new thermo object if `thermo is
None` (i.e. you're running standalone for testing). This exact mistake was
independently made by three different subtasks in a prior run — it is the
single most common integration blocker in this task.

**No-op reactions are not synthesis steps**
A `bst.Reaction('X -> X', ...)` or a `bst.Splitter` with `split=1.0` does NOT
create a new chemical species — it's a mass-preserving pass-through. If your
subtask needs to produce a chemical that isn't already in the thermo set
(e.g. a custom pseudo-component), you must (1) add that chemical to the
thermo set first, then (2) write a reaction whose product is that chemical,
e.g. `'A + B -> C'` with `reactant='A'`. After `simulate()`, assert
`outlet_stream.imass['YourProduct'] > 0` — do not validate against a
separately hand-computed float; validate against the real stream. This exact
mistake (oligomerization, hydrogenation, and esterification each written as a
no-op) was independently made in two different subtasks in a prior run.

**BioSTEAM unit connection pattern**
Always connect units explicitly before adding to a System:
```python
unit = bst.Unit('tag', ins=upstream-0, outs='stream_name')
```
Never rely on implicit stream creation for multi-output units.

**Simulate before querying**
Call `sys.simulate()` before accessing any stream flow, temperature, or
cost attribute. Querying before simulation returns stale or zero values.

**Installed cost, not purchase cost**
Use `unit.installed_cost` for TEA capital cost aggregation.
`unit.baseline_purchase_costs` behavior changed across BioSTEAM versions
and may double-count items.

**Biogas is a critical connection**
The anaerobic digestion unit produces a biogas stream. It must be explicitly
connected to the CHP (combined heat and power) unit as a fuel input.
A disconnected biogas stream will cause the energy balance to be wrong
and the simulation to appear to converge while giving incorrect utility costs.

**Disc mill capital**
The disc mill scaling exponent is 0.6. Reference: $2.4M at 2000 MT/day.
Add it to the system unit list exactly once. It is easy to accidentally
include it in both the pretreatment section and the full system unit list.

**Stream mass balance check (branch point)**
After simulate(), always verify:
```python
assert abs(splitter.ins[0].F_mass - sum(s.F_mass for s in splitter.outs)) < 1e-3
```

**Esterification conversion**
DEA synthesis uses Fischer esterification. Conversion = 0.95 (of adipic acid).
Do not use the ETJ oligomerization conversion (0.85) here — they are
different reactions with different conversion targets.

### lateral_reviewer

**Most common errors in BioSTEAM subtasks**

*Local correctness — check these first:*
- Wrong conversion value — esterification should be 0.95, oligomerization 0.85;
  these get swapped when writers adapt code from one train to the other
- Split fraction polarity — verify `split=f_ETJ` sends the right fraction to
  the right outlet; outlet[0] is the split fraction, outlet[1] is 1-split
- Capital cost accessed before simulate() — will return 0.0 silently
- Stream indexed incorrectly — `unit-0` is first outlet, `unit.ins[0]` is
  first inlet; mixing these causes wrong connections that may still converge
- Units not in system unit list — a unit whose output is connected but that
  is not in the System() constructor list will not be costed

*Integration red flags (escalate if found):*
- Branch point streams don't appear to sum to the ethanol feed — likely a
  disconnection or a double-use of the same stream object
- TEA cost total doesn't match sum of allocated costs — allocation arithmetic error
- Biogas stream not in CHP fuel inputs

### vertical_reviewer

**Integration checks for this system**

*Branch point conservation:*
The ethanol splitter is the highest-risk integration point. After simulate(),
`ethanol_to_ETJ.F_mass + ethanol_to_DEA.F_mass` must equal the rectifier
overhead mass within 0.1%. If this fails, the TEA costs will be wrong for
both products.

*Utility accounting across both trains:*
Steam and electricity demands from the plasticizer train (esterification,
distillation, DEA purification) must appear in the system utility summary.
If the utility cost is suspiciously close to the ETJ-only baseline, the
plasticizer train utility load was likely not included.

*Economic allocation consistency:*
Allocated cost fractions must sum to 1.0. Verify:
`(ETJ_allocated_cost + DEA_allocated_cost) / total_system_cost ≈ 1.0 ± 0.01`
Allocation is by revenue: `ETJ_revenue = jet_price × jet_mass_flow × hours/yr`

*CEPCI and cost year:*
All capital cost references must be escalated to CEPCI 800 (2024). A common
error is mixing CEPCI years — the ETJ equipment may use one reference year
and the plasticizer equipment a different one.

*Interface between subtask_1 and subtask_2:*
The ethanol stream handed off from distillation to the splitter must be
99.5 wt% ethanol. If composition is wrong at this interface, both downstream
trains produce incorrect results.

*Sensitivity table completeness:*
The final output must include MSSP for BOTH products at all five f_ETJ values.
A common gap is reporting only one product's sensitivity or omitting edge cases
(f_ETJ = 0.3 or 0.9).

*Silent stub substitution:*
Check whether any integration script falls back to a hardcoded placeholder
stream (e.g. `ethanol_product_stub`, `Ethanol=10000`) when a subtask import or
build fails, and whether downstream validation then runs against that
placeholder without a clear top-level flag. A validation check that passes
against fabricated data is worse than one that fails loudly — flag any
`except:` block that manufactures a plausible-looking stream instead of
raising, since it will make a broken subsystem look like a working one.
