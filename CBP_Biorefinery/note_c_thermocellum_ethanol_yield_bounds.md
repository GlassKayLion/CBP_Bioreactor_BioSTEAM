# Research Note: *C. thermocellum* Ethanol Yield — Literature-Justified GSA Parameter Bounds

**Date:** 2026-05-28  
**Context:** CBP-ETJ SAF BioSTEAM model — justification for widening fermentation conversion parameter bounds in GSA

## Summary

The current GSA uses ±10% triangular bounds around the model's 88% glucose-to-ethanol conversion assumption (Triangle(0.794, 0.882, 0.969)), from lee lynd's. This range does not reflect the actual demonstrated performance of *Clostridium thermocellum* in the literature, which spans a much wider range depending on strain engineering, substrate loading, and culture configuration. This note documents the literature basis for widening these bounds.

---

## Literature Survey

### Wild-type performance

Wild-type *C. thermocellum* strains are well-documented as poor ethanol producers due to significant carbon flux to competing products including acetate, lactate, formate, and H₂. Ethanol yields for wild-type strains typically fall in the range of **10–35% of theoretical maximum**¹. This establishes the lower bound of the plausible performance range — the floor below which no engineered process would be expected to operate.

### Engineered pure-culture performance

Significant metabolic engineering effort has been directed at improving ethanol yield by eliminating competing pathways. Elimination of hydrogenase activity, lactate dehydrogenase, and organic acid-producing pathways has produced strains with substantially improved yields. Engineered strain AG553 (*C. thermocellum* Δhpt ΔhydG Δldh Δpfl Δpta-ack) exceeded **70% of theoretical yield** at lower cellulose loadings (5 g/L Avicel), with a maximum titer of 73.4 mM ethanol on 20 g/L Avicel, compared to 14.1 mM for wild type²,³. Further engineering via introduction of pyruvate ferredoxin oxidoreductase (*pforA*) from *Thermoanaerobacterium saccharolyticum* enabled high-yield (~75% of theoretical) ethanol production at substrate loadings up to 50 g/L⁴.

An evolved engineered strain under controlled fermentation conditions with crystalline cellulose as substrate achieved **22.4 ± 1.4 g/L ethanol from 60 g/L cellulose** (~74% of theoretical maximum)¹. This represents a reasonable estimate of current best-practice pure-culture performance at industrially relevant substrate loadings.

### Co-culture performance

The CBP model uses a co-culture configuration (*C. thermocellum* + co-culture organism, analogous to *T. saccharolyticum*), which is the configuration most relevant to the model. Co-culture performance substantially exceeds pure-culture performance. A co-culture of engineered *C. thermocellum* and *T. saccharolyticum* fermented **83 g/L cellulose to 38 g/L ethanol — approximately 80% of theoretical maximum**⁵. This is the closest experimental analogue to the model's assumed process configuration and represents a reasonable estimate of near-term achievable performance.

### Model assumption and target

The model's current assumption of **88% glucose-to-ethanol conversion** is derived from the Humbird 2011 NREL design⁶, which represents a techno-economic target rather than a demonstrated experimental result. The literature consensus target for cost-effective cellulosic ethanol production is **>90% of theoretical yield** with a titer of >40 g/L and rate of 1 g/L/h¹. Neither the titer nor the yield target has been demonstrated simultaneously at industrially relevant substrate loadings.

---

## Proposed GSA Parameter Bounds

Based on the literature above, the following bounds are proposed for the glucose→ethanol and xylose→ethanol conversion parameters in the GSA, replacing the current ±10% triangular distributions:

| Parameter | Current bounds | Proposed bounds | Basis |
|---|---|---|---|
| Glucose → ethanol | Triangle(0.794, 0.882, 0.969) | Triangle(0.35, 0.75, 0.90) | Lower: best engineered pure culture at scale; mode: best co-culture demonstrated; upper: Humbird target |
| Xylose → ethanol | Triangle(0.766, 0.850, 0.934) | Triangle(0.25, 0.65, 0.88) | Lower bound reduced further as xylose fermentation is typically less efficient than glucose in *C. thermocellum* |

**Rationale for lower bound (0.35):** This reflects the best demonstrated engineered pure-culture performance (~70% of theoretical) discounted for the difference between lab-scale crystalline cellulose and real lignocellulosic feedstock at industrial-relevant loadings, where performance consistently drops. It is conservative relative to wild-type (10–35%) but realistic for an engineered strain not yet at the co-culture configuration.

**Rationale for mode (0.75):** This reflects the best demonstrated co-culture performance (~80% of theoretical) with a modest discount for scale-up uncertainty, placing the most likely value slightly below the best demonstrated lab result.

**Rationale for upper bound (0.90):** This is the Humbird target and the literature consensus for commercial viability, retained as the upper bound since it represents the design target rather than a hard physical limit.

**Important caveat:** These bounds reflect fermentation conversion only (monomers → ethanol), not the end-to-end conversion from feedstock. The 30–40% end-to-end figure reported in informal CBI communications folds in solubilization efficiency as well. If solubilization is genuinely ~88% as the model assumes, the implied fermentation conversion consistent with 30–40% end-to-end would be approximately 34–45% — lower than even the proposed lower bound above. This discrepancy warrants direct investigation (see Brian Davison email) before the bounds are finalized.

---

## References

1. Tian, L. *et al.* Simultaneous achievement of high ethanol yield and titer in *Clostridium thermocellum*. *Biotechnol. Biofuels* **9**, 116 (2016). https://doi.org/10.1186/s13068-016-0528-8

2. Rydzak, T. *et al.* Elimination of hydrogenase active site assembly blocks H₂ production and increases ethanol yield in *Clostridium thermocellum*. *Biotechnol. Biofuels* **8**, 221 (2015). https://doi.org/10.1186/s13068-015-0837-y

3. Papanek, B. *et al.* Elimination of metabolic pathways to all traditional fermentation products increases ethanol yields in *Clostridium thermocellum*. *Metab. Eng.* **32**, 49–54 (2015). https://doi.org/10.1016/j.ymben.2015.09.002

4. Liang, L. *et al.* Expressing the *Thermoanaerobacterium saccharolyticum pforA* in engineered *Clostridium thermocellum* improves ethanol production. *Biotechnol. Biofuels* **11**, 234 (2018). https://doi.org/10.1186/s13068-018-1245-2

5. Argyros, D. A. *et al.* High ethanol titers from cellulose by using metabolically engineered thermophilic, anaerobic microbes. *Appl. Environ. Microbiol.* **77**, 8288–8294 (2011). [Referenced via exometabolome study: Verbeke, T. J. *et al.* The exometabolome of *Clostridium thermocellum* reveals overflow metabolism at high cellulose loading. *Biotechnol. Biofuels* **6**, 155 (2013). https://doi.org/10.1186/1754-6834-6-155]

6. Humbird, D. *et al.* Process Design and Economics for Biochemical Conversion of Lignocellulosic Biomass to Ethanol. NREL/TP-5100-47764. National Renewable Energy Laboratory, Golden, CO (2011).

---

## Action Items

- [ ] Update `gsa_saf.py` to replace current ±10% glucose→ethanol and xylose→ethanol bounds with the proposed Triangle distributions above
- [ ] Confirm with Brian Davison or CBI contacts whether the 30–40% end-to-end figure reflects poor solubilization, poor fermentation, or both — this will determine whether the lower bound needs further revision
- [ ] When writing up the sensitivity analysis, cite this note as justification for the parameter bounds
- [ ] Consider running a discrete "current state" scenario using the mode values (0.75 glucose, 0.65 xylose) as fixed parameters to show the MSSP under current demonstrated co-culture performance vs. model target performance
