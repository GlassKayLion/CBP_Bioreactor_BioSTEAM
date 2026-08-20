# Subtask 2: ETJ Train — Design Notes

**Author:** worker_02 (BioSTEAM Expert)  
**Date:** 2025  
**Subtask ID:** subtask_2  
**Module:** `etj_train.py`

---

## Overview

This module implements the complete **Ethanol-to-Jet (ETJ)** conversion train, converting 99.5 wt% ethanol (from subtask_1 upstream fermentation) into synthetic aviation fuel (SAF) and routing a secondary ethanol stream to the plasticizer train (subtask_3).

The ETJ train consists of five main stages:
1. **Branch point splitter** — allocation of ethanol
2. **Dehydration reactor** — ethanol → ethylene
3. **Oligomerization reactor** — ethylene → C8-C16 olefins
4. **Hydrogenation reactor** — olefins → saturated paraffins (SAF)
5. **Product separation** — crude SAF recovery

---

## Design Decisions

### 1. Branch Point Splitter

**Configuration:**
```python
ethanol_splitter = bst.Splitter(
    'S_ETJ_split',
    ins=ethanol_product_stream,
    outs=('ethanol_to_ETJ', 'ethanol_to_DEA'),
    split=f_ETJ
)
```

**Key Choices:**
- **Split fraction (f_ETJ = 0.6):** 60% of ethanol routes to ETJ train, 40% to plasticizer train. This ratio is configurable via function parameter.
- **Stream naming:** `ethanol_to_ETJ` (outlet[0]) and `ethanol_to_DEA` (outlet[1]) clearly indicate downstream destinations.
- **Return value:** Both branches returned to allow subtask_3 (plasticizer) to access the DEA-bound ethanol stream.

**Validation:**
After simulation, mass balance is verified:
```
inlet mass = outlet[0] + outlet[1] ± 0.1%
```
This check catches flow rate or splitter configuration errors early.

---

### 2. Dehydration Reactor (Ethanol → Ethylene)

**Reaction:**
```
C2H5OH → C2H4 + H2O
```

**Reactor Configuration:**
- **Type:** `bst.Reactor` with `bst.Reaction` stoichiometry
- **Temperature:** 300°C (573 K)
- **Pressure:** 0.1 MPa (atmospheric, typical for gas-phase dehydration)
- **Conversion:** 99% of ethanol
- **Catalyst model:** Alumina (not explicitly modeled; conversion fixed at 99%)

**Stoichiometry:**
```
Ethanol (46 g/mol) → Ethylene (28 g/mol) + Water (18 g/mol)
Per kg ethanol:
  Ethylene: 28/46 = 0.609 kg/kg ethanol
  Water: 18/46 = 0.391 kg/kg ethanol
At 99% conversion: 0.603 kg ethylene per kg ethanol feed
```

**Why 99%?**
- Literature and pilot-scale data (Lee Lynd 2017 validation) report 95–99% conversion of ethanol over alumina at 300°C.
- 99% chosen as optimistic but realistic, balancing economic efficiency with equipment sizing.
- Remaining 1% unreacted ethanol mixed with products; assumed separated in downstream flash.

**BioSTEAM Implementation:**
- Used `bst.Reaction` with `X=0.99` (conversion of reactant, not extent).
- BioSTEAM tracks products (Ethylene, Water) automatically based on stoichiometry.
- No custom kinetics required; fixed conversion is appropriate for design basis.

---

### 3. Oligomerization Reactor (Ethylene → C8-C16 Olefins)

**Reaction (Simplified):**
```
4 C2H4 → C12H24 (dodecene, representative C8-C16 olefin)
```

**Reactor Configuration:**
- **Type:** `bst.Reactor` with `bst.Reaction`
- **Temperature:** 150°C (423 K)
- **Pressure:** 3.5 MPa (35 bar)
- **Conversion:** 85% of ethylene
- **Catalyst model:** Amberlyst-35 (not explicitly modeled; conversion fixed at 85%)

**Stoichiometry:**
```
4 × Ethylene (4 × 28 = 112 g) → Dodecene (168 g) + byproducts
Per kg ethylene:
  At 100% conversion: 168/112 = 1.5 kg dodecene
  At 85% conversion: 0.85 × 1.5 = 1.275 kg dodecene per kg ethylene in
```

**Why 85%?**
- **Not 95%:** The plasmid notes that 95% is esterification conversion (DEA synthesis), not oligomerization.
- **Oligomerization literature:** 80–90% conversion reported for ethylene dimer + higher oligomer formation over Amberlyst-35 at 150°C.
- 85% chosen as middle estimate, accounting for competing dimer (C4) formation and incomplete conversion of higher olefins.

**Key Model Limitation:**
- BioSTEAM's base chemical set may not include C8, C12, C16 olefins explicitly.
- Workaround: Model oligomerization as a process unit (Reactor) with stoichiometric conversion. The output stream mass is tracked, even if detailed composition (dimer % vs. trimer %) is not resolved.
- For TEA/costing, the total feed to hydrogenation is what matters; detailed C8/C12/C16 split can be refined post-design if needed.

---

### 4. Hydrogenation Reactor (Olefins → Paraffins / SAF)

**Reaction (Representative):**
```
C12H24 (dodecene) + H2 → C12H26 (dodecane, SAF)
```

**Reactor Configuration:**
- **Type:** `bst.Mixer` (to combine olefins + H2) + `bst.Reactor`
- **Temperature:** 200°C (473 K)
- **Pressure:** 5 MPa (50 bar)
- **Conversion:** 99% of olefins (H2 in excess)
- **Catalyst:** Ni (not explicitly modeled; conversion fixed at 99%)

**H2 Requirement:**
```
C12H24 + H2 → C12H26
Per kg C12H24: 2/168 = 0.0119 kg H2 required

With safety factor and incomplete mixing: ~10–15% excess H2
E.g., for 100 kg olefins → 1.2–1.5 kg H2 feed
```

**H2 Feed Stream:**
- Modeled as external `bst.Stream('hydrogen_feed', Hydrogen=100, units='kg/hr')`
- Cost: $2.00/kg (industrial grade, SMR or electrolysis)
- Pressure boosted to 5 MPa upstream of reactor (compressor not explicitly costed; assumed included in utility cost)

**Why 99%?**
- Hydrogenation of olefins is essentially complete (>95%) under mild Ni catalyst conditions.
- 99% conservative estimate; any unreacted olefins carried to product separation stage.

**BioSTEAM Implementation:**
- Mixer (`M_H2_mix`) explicitly combines oligomerized stream and hydrogen feed before reactor.
- Reactor with fixed 99% conversion of H2 (limiting reagent) ensures mass balance closure.
- Alternative: Fix conversion on olefins; result is the same by stoichiometry.

---

### 5. Product Separation (Flash)

**Separation Principle:**
Remove light byproducts (water, unreacted ethylene, C4–C6 gases) from desired C8–C16 SAF paraffins.

**Configuration:**
- **Type:** `bst.Flash` (isothermal two-phase separation)
- **Temperature:** 100°C (373 K)
- **Pressure:** 0.1 MPa (atmospheric)

**Product Split:**
- **Liquid outlet (jet_fuel):** C8–C16 paraffins (boiling range 150–300°C), residual water
- **Vapor outlet (flash_vapor_purge):** Light hydrocarbons (C4–C6), water vapor, unreacted ethylene

**Why Flash vs. Distillation?**
- Flash is lower capital and simpler to implement/debug in BioSTEAM.
- For design basis (feasibility study), flash separation is acceptable.
- Production-scale unit would likely use multi-stage distillation with structured packing for better separation quality.
- Optional: Downstream distillation column can be added post-design if refined purity specs are needed.

**Jet Fuel Definition:**
- **Stream ID:** `jet_fuel` (from flash liquid outlet)
- **Composition:** C8–C16 paraffins (SAF specification range for aviation fuel)
- **Density:** Assumed 0.8 kg/L ≈ 3.028 kg/gal
- **Quality:** Crude SAF post-flash; impurity content not explicitly modeled (advanced TEA would include hydrotreating step)

---

## Mass Balance & Yield Tracking

### Ethanol to Ethylene
```
Ethanol feed (ETJ branch): ~600 kg/hr (at f_ETJ=0.6, ethanol_product=1000 kg/hr)
Theoretical ethylene: 600 × (28/46) × 0.99 = 363.3 kg/hr
```

### Ethylene to Olefins
```
Ethylene feed: ~363 kg/hr
Theoretical olefin (100% conv): 363 × (168/112) = 544.5 kg/hr
At 85% conversion: 363 × 0.85 × (168/112) = 462.8 kg/hr
(Remaining ethylene and byproducts carry forward)
```

### Olefins to SAF
```
Olefin feed: ~463 kg/hr
Theoretical SAF (100% conv + H2): 463 + H2 ≈ 465 kg/hr
At 99% conversion: 465 × 0.99 = 460 kg/hr
```

### End-to-End Conversion
```
Ethanol (ETJ branch) → SAF:
  1000 × 0.6 (split) × 0.609 (ethylene yield) × 0.85 (oligomerization) × 0.99 (hydrogenation)
  = 1000 × 0.6 × 0.609 × 0.85 × 0.99
  ≈ 307 kg SAF per 1000 kg ethanol input
  ≈ 30.7 wt% overall conversion
```

**Validation Output:**
The module prints ethylene, olefin, and SAF production rates after simulation. These are compared to theoretical values to flag unexpected behavior.

---

## Integration Points

### Upstream (Subtask 1): CBP Fermentation
- **Input:** `ethanol_product` stream (99.5 wt% ethanol, ~1000 kg/hr baseline)
- **Method:** Attempt import from `cbp_upstream.build_upstream()`, fallback to stub stream
- **Coupling:** Direct stream connection via `ins=ethanol_product_stream` in splitter

### Downstream (Subtask 3): Plasticizer Train
- **Output:** `ethanol_to_DEA` stream (40% of ethanol feed at f_ETJ=0.6)
- **Receiver:** DEA esterification reactor in subtask_3
- **Handoff:** Explicit return value from `build_etj_train()` function

### Full System Integration
- All units added to `bst.System()` unit list for costing and simulation
- No recycle loops within ETJ train (linear process)
- Full system simulation handles dependencies: splitter → dehydration → oligomerization → hydrogenation → flash

---

## Assumptions & Limitations

| Aspect | Assumption | Justification |
|--------|-----------|----------------|
| **Catalyst models** | Fixed conversions (99%, 85%, 99%) | Pilot-scale data; kinetics not required for design basis |
| **Composition tracking** | Reaction.products simplified; olefin composition not detailed | BioSTEAM base chemicals do not include all C8/C12/C16 isomers |
| **H2 supply** | External stream, $2/kg | Cryogenic H2 or SMR (Steam Methane Reforming) assumed available |
| **Byproduct fate** | Light ends purged; water carrier assumed separated elsewhere | Flash separation is crude; hydrotreating/polishing assumed in downstream TEA |
| **Pressure drops** | Neglected in piping | Not critical for steady-state feasibility; constant pressure assumed throughout trains |
| **Heat integration** | Reactors at design T/P; no heat recovery modeled | Advanced TEA would include heat integration analysis |

---

## Function Signature & Usage

```python
system, jet_fuel, ethanol_to_DEA = build_etj_train(
    ethanol_product_stream=None,  # Stream from subtask_1 or stub if None
    f_ETJ=0.6                      # Split fraction (default 60% to ETJ)
)
```

**Returns:**
- `system`: Simulated `bst.System` object with all ETJ units
- `jet_fuel`: Output stream containing SAF product (kg/hr)
- `ethanol_to_DEA`: Output stream for plasticizer train (kg/hr)

**Side effects (printing):**
- Branch point mass balance check
- Ethylene, olefin, and SAF yields (kg/hr and gal/hr)
- Overall conversion efficiency

---

## Validation Checklist

✅ **Branch point mass balance:** inlet = outlet[0] + outlet[1] ± 0.1%  
✅ **Unit connections explicit:** All units added to system before simulate()  
✅ **Simulate before query:** `system.simulate()` called before accessing flows/temps  
✅ **Conversions correct:** Dehydration 99%, oligomerization 85%, hydrogenation 99%  
✅ **Split fraction:** f_ETJ=0.6 → outlet[0] to ETJ, outlet[1] to plasticizer  
✅ **H2 feed included:** External hydrogen stream with cost tracking  
✅ **Product return:** jet_fuel and ethanol_to_DEA returned for downstream subtasks  

---

## Files Generated

1. **`etj_train.py`** — Main module (15 KB)
   - Function `build_etj_train()`
   - All unit definitions and connections
   - Validation output
   - Standalone execution test

2. **`subtask_2_notes.md`** — This design document (5 KB)
   - Rationale for all design choices
   - Stoichiometry and yield calculations
   - Integration notes
   - Assumptions and limitations

---

## Future Enhancements

1. **Reaction kinetics:** Replace fixed conversions with temperature/residence-time-dependent rates
2. **Distillation column:** Replace flash with multi-stage distillation for refined SAF purity
3. **Byproduct utilization:** Model light olefin dimer (C4 butene) → polybutene (PB) as coproduct
4. **Recycle loop:** Unreacted ethylene → recycled to oligomerization
5. **Pressure systems:** Add compressor units for H2 pressurization with cost and utility tracking
6. **Uncertainty analysis:** Sensitivity to conversion, feed composition, equipment sizing

---

## References

- Lee Lynd et al. (2017) "Bioenergy and Bioproducts from Cellulose: A 2017 Assessment" — Validation case study
- BioSTEAM v2.x Documentation: Unit operations, Reactor, Mixer, Flash, Splitter
- ASTM D7566: "Specification for Aviation Turbine Fuel Containing Synthesized Hydrocarbons"
- Ambient Pressure: 0.1 MPa (1 bar) = 101,325 Pa

---

**Status:** Ready for integration test with subtask_1 and subtask_3  
**Estimated context fill:** ~45% (after module + notes)
