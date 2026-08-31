# Handoff: Cornstover Kubis & Lynd 2023 Scenario II Compliance Audit

**Written:** 2026-08-26, continuing a session started 2026-08-25.
**Purpose:** Let a fresh Claude session pick up this audit at Area 2 and carry it through
Area 8 with the user, working **area-by-area, interactively** (the user explicitly asked
to stay in the loop "so I learn" — do NOT run this as a silent multi-agent Workflow batch
unless the user asks for that instead).

## 0. What this audit is

Kay is doing a dissertation-level validation of her BioSTEAM techno-economic model of a
corn stover CBP (consolidated bioprocessing, *C. thermocellum*) ethanol biorefinery
against **Kubis, M. R. & Lynd, L. R. (2023)**, *"Carbon Capture from Corn Stover Ethanol
Production via Mature CBP Enables Large Negative Biorefinery GHG emissions and Fossil
Fuel-Competitive Economics,"* Sustainable Energy & Fuels (RSC) — specifically **Scenario
II** (biogas → electricity via gas turbine, no CCS).

Her explicit ask: *"I want to match the kubis parameters as much as I possibly can, even
including chemical choices and reaction sets used for the C thermocellum metabolism...
painstakingly validate my attempted recreation of kubis scenario II in BioSTEAM."*

She wants **8 areas** audited, one at a time, in conversation — not delegated wholesale.
For each numeric parameter or design choice: state Kubis's target (with page/table
citation), the code's actual value (with file:line citation), whether they match, and by
how much if not. If you can't find something in the paper after a real search, say so
explicitly — "not stated in the paper" is a valid finding, not a failure.

**Standing user preferences (apply to every response):** include a timestamp
(America/New_York) at the top of direct replies; double-check all generated code/numbers
for hallucinations/errors before presenting them — re-derive, don't just restate.

## 1. Source documents

Two PDFs, already uploaded to this Claude account earlier in the parent session:

- Main paper (11 pages): `/root/.claude/uploads/093d4178-ae29-5787-b7c8-dbd7c09ab367/835d97cd-Kubis__Lynd_2023_SEF_FINAL.pdf`
- Supporting Information (13 pages): `/root/.claude/uploads/093d4178-ae29-5787-b7c8-dbd7c09ab367/5fdb137a-kubis_supplment.pdf`

**If these paths don't resolve in a new session** (uploads can be session-scoped), ask Kay
to re-attach the two Kubis PDFs before proceeding — do not try to re-find them via web
search; they were provided directly.

Both are short — read with the `pages` parameter, a handful of pages at a time, and
actually look at the tables (they're image-rendered in the PDF, not extractable as text).

## 2. Code files — device (source of truth) and local-container paths

Kay's actual files live on her Mac, reached via the `mcp__remote-devices__*` bridge (only
works while her Claude desktop app is open). This container's `/mnt/user-data/uploads/...`
copies were staged from that device by `device_stage_files` earlier in the parent session
and **will not exist in a fresh container** — re-stage them from the device paths below
before reading. If asked, the connected folder root for the reactor/chemicals is:
`/Users/kmg6685/BioSteam_Testing/LCA_TEA_SAF/Biosteam-LCA-TEA-JF/Code_In_Development/Lee Lynd 2017 Validation Case Studies/CBP_Bioreactor_BioSTEAM/CBP_Biorefinery`
and for the Cornstover-specific driver scripts:
`.../CBP_Biorefinery/Biorefinery grouped by feedstock choice/Cornstover`
(`device_list_dir` on either will show current contents — always re-list before staging,
files here get edited between sessions.)

| Key | Device path (source of truth) | Local staged path (this container, re-stage if missing) |
|---|---|---|
| rootReactor | `.../CBP_Biorefinery/cbp_reactor.py` | `/mnt/user-data/uploads/CBP_Biorefinery/cbp_reactor.py` |
| hafiReactorOrphan (NOT canonical — see §3) | `.../Cornstover/cbp_reactor_hafi.py` | `/mnt/user-data/uploads/Cornstover/cbp_reactor_hafi.py` |
| cbpModified | `.../Cornstover/CBP_Modified_Biorefinery.py` | `/mnt/user-data/uploads/Cornstover/CBP_Modified_Biorefinery.py` |
| parameters | `.../Cornstover/parameters.py` | `/mnt/user-data/uploads/Cornstover/parameters.py` |
| parametersKubisTea | `.../Cornstover/parameters_kubis_tea_economics.py` | `/mnt/user-data/uploads/Cornstover/parameters_kubis_tea_economics.py` |
| kubisBiorefinery | `.../Cornstover/Pellet/cbp_etj_biorefinery_cornstover_kubis.py` | `/mnt/user-data/uploads/Cornstover/Pellet/cbp_etj_biorefinery_cornstover_kubis.py` |
| cellulosicTea | `.../Cornstover/Pellet/cellulosic_tea_etj_kubis.py` | `/mnt/user-data/uploads/Cornstover/Pellet/cellulosic_tea_etj_kubis.py` |
| tierBSplice | `.../Cornstover/Pellet/tier_b_live_splice_cornstover.py` | `/mnt/user-data/uploads/Cornstover/Pellet/tier_b_live_splice_cornstover.py` |
| scenarioIIDriver | `.../Cornstover/Pellet/scenario_ii_integration_driver_cornstover.py` | `/mnt/user-data/uploads/Cornstover/Pellet/scenario_ii_integration_driver_cornstover.py` |
| beerStripper | `.../Cornstover/Pellet/beer_stripper_column.py` | `/mnt/user-data/uploads/Cornstover/Pellet/beer_stripper_column.py` |
| rectAdapter | `.../Cornstover/Pellet/rectification_column_binarydistillation_adapter.py` | `/mnt/user-data/uploads/Cornstover/Pellet/rectification_column_binarydistillation_adapter.py` |
| entryPoint | `.../Cornstover/Pellet/ethanol_only_mesp_cornstover_full_scenario_ii.py` | `/mnt/user-data/uploads/Cornstover/Pellet/ethanol_only_mesp_cornstover_full_scenario_ii.py` |
| chemicalsNew (canonical chemicals module — see §3) | `.../CBP_Biorefinery/Cellulosic_Ethanol_BioSTEAM/chemicals_new.py` | `/mnt/user-data/uploads/Cellulosic_Ethanol_BioSTEAM/chemicals_new.py` |

Also relevant, not yet staged: `cbp_etj_biorefinery_cornstover_solubilization_sweep.py` in
the `BioSTEAM updated fork/` folder (a standalone sweep script — check in Area 1 follow-up
whether it's ever imported by the live chain, or is purely a diagnostic side-script).

There is also a separate, verified-py39-independent copy of biosteam 2.53.11 installed at
`/tmp/bstenv` in earlier container sessions, used ONLY to ground BioSTEAM API claims
(`TEA`, `System`, `Stream`, `ReverseOsmosis` etc.) in real source rather than guesses. Kay's
actual production environment is py39 (the `Pellet/` copies) plus a py312 migration branch
(`BioSTEAM updated fork/` copies) — do not conflate the two; a fresh container won't have
`/tmp/bstenv` unless you reinstall it, and installing it again purely for source-reading is
fine and encouraged before making any BioSTEAM-API claim you're not 100% sure of.

## 3. Facts already directly verified — cite these, don't re-derive, but spot-check if in doubt

1. **Canonical entry point / reactor file (CONFIRMED, full chain traced):** running
   `entryPoint` → `build_integrated_biorefinery()` in `kubisBiorefinery` →
   `from CBP_Modified_Biorefinery import Build_Flowsheet` → `cbpModified` line 47:
   `from cbp_reactor import Consolidated_Bioprocessing_Units`. `kubisBiorefinery`'s
   bootstrap (`_find_ancestor_with_file(_HERE, 'cbp_reactor.py')`) inserts ONLY the
   `CBP_Biorefinery/` root into `sys.path[0]` before `CBP_Modified_Biorefinery` is
   imported. There is no bare `cbp_reactor.py` inside `Cornstover/` (only
   `cbp_reactor_hafi.py`, a different filename `from cbp_reactor import ...` cannot
   match). **The live, canonical reactor file is the ROOT-level `cbp_reactor.py`, NOT
   `cbp_reactor_hafi.py`**, which is an unused/orphaned duplicate never imported by this
   chain. This overturns an earlier, less rigorous session's finding that "cbp_reactor.py
   hardcodes solubilization at 0.60" — that finding never established which file it read.

2. **Canonical chemicals module (CONFIRMED, read directly):** `cbp_reactor.py` does
   `import Cellulosic_Ethanol_BioSTEAM` (the package). Its `__init__.py` does
   `from . import chemicals_new` — **not** `_chemicals.py` or `chemicals_ATJ_old.py`,
   both of which also exist in that directory and are red herrings. `chemicals_new.py`
   is the file to read for Area 3.

3. **Two copies of `Cellulosic_Ethanol_BioSTEAM` exist** (top-level `mnt/` and inside
   `mnt/CBP_Biorefinery/`) — confirmed byte-for-byte identical via `diff -rq`. Not a live
   compliance risk.

4. **From `corn_stover_validation_whitepaper.docx`** (already extracted, in Kay's
   `Pellet/` folder): current headline result MESP = $1.536/gal vs Kubis $1.34/gal
   (+14.6%); rectification column pressure 3.1 atm (matches Kubis exactly); beer column
   stage count 25 (matches Kubis exactly); recovered-heat steam compression outlet 122.6°C
   vs Kubis's 124°C (1.13% gap); rectification condenser duty 223.4M kJ/hr vs Kubis's
   stated 84.9M kJ/hr (2.63×). The whitepaper's own **unverified** hypothesis: Kubis's
   84.9M kJ/hr figure (p.3843) may be an uncorrected carryover from Lynd 2017's original
   reference-case column (2 atm, 35 stages) rather than freshly computed for the actual
   Scenario I/II column (3.1 atm, 24 stages) this model implements. Area 5 needs to read
   p.3843 and its surrounding methods text directly and state plainly whether the paper's
   own text supports or contradicts that.

## 4. Area 1 — COMPLETE, here's the writeup (paste into the final report as-is or refine)

**Status:** RESOLVED (core finding), two sub-items left open (noted below).

**Finding 1 — citation provenance, resolved:** the code's stoichiometry comments cite
*"Lynd et al.[1], Table S.2"* — Lynd 2017, a *different* paper from Kubis 2023. This
looked like a wrong/stale citation but isn't: Kubis's own Methods section (p.2,
"Scenario definitions and methods") states explicitly:

> *"This study builds on the previous report of Lynd et al. (2017)... In the updated
> technoeconomic analysis presented here, changes were made to the process simulation
> **without changing major conversion parameters** related to ethanol bioconversion
> efficiency, e.g., solid loading (19.5 wt%), carbohydrate solubilization (**88%**),
> fermentation yield (**0.46 g g⁻¹** solubilized carbohydrate or 85.6 gal/dry metric ton
> feedstock), and ethanol throughput (60 MGY)."*
> — Kubis & Lynd 2023, main text p.2

So citing Lynd 2017's Table S.2 is correct provenance — Kubis explicitly kept these
numbers unchanged from Lynd 2017. Code's `Glucan/Xylan/Arabinan + H2O → sugar` at
`X=0.88` (`cbp_reactor.py:174,182,185`) matches Kubis's stated 88% solubilization
exactly. **Verdict: MATCHES. Confidence: high.**

**Finding 2 — independent re-derivation (the strongest check in this area):** Kubis's SI
Appendix A.2, "Table 2. Fermentation Conditions and Assumed Conversions," reports: Total
Conversion 98.06%, **Conversion to Products 85.55%**, Conversion to Cells 4.75%,
Conversion to Byproducts 4.75%, Losses to Contamination 3%.

Composing the code's *own* reaction network by hand (not trusting the comments): `loss`
ParallelRxn removes 3% of sugars to lactic acid first (`X=0.03`, `cbp_reactor.py:155-159`
— matches Kubis's 3% exactly), then `fermentation` applies `Glucose → 2 Ethanol` at
`X=0.882` (`cbp_reactor.py:207-208`) to what remains:

`0.882 × (1 − 0.03) = 0.882 × 0.97 = 0.8555 = 85.55%`

Exact match to 4 significant figures against Kubis's independently-reported "Conversion
to Products," derived from two separately-sourced code parameters composing correctly —
this is a much stronger signal than a single number matching by itself. **Verdict:
MATCHES. Confidence: high.**

**Two items left open — hand these to whichever area fits, don't drop them:**

- **DAP vs. Urea nitrogen source.** Kubis's same SI Table 2 has "Original" vs "Revised"
  columns: nitrogen source DAP 0.261 g/L (Original) vs **Urea** 0.387 g/L (Revised); CSL
  loading 0.155% (Original) vs 0.64% (Revised). The code only has DAP, no Urea chemical
  at all. Since Kubis's text says conversion parameters were "not changed" from Lynd
  2017, "Original"/DAP is likely right — but this hasn't been confirmed against Lynd
  2017's own baseline definition. Worth resolving before/during Area 8 (TEA reagent
  costs — DAP is a priced reagent; if Urea should be used instead this could be a real
  cost-and-mass-balance gap, not just a labeling nuance).
- **Possibly-dead loss reactions.** `cbp_reactor.py`'s `loss` ParallelRxn includes
  `Galactose → 2 LacticAcid` and `Mannose → 2 LacticAcid` (lines ~158-159), but
  `solubilization` never produces free Galactose or Mannose monomers — only
  `GalactoseOligomer`/`MannoseOligomer`. These two loss reactions may be dead code unless
  free galactose/mannose enter directly from the feedstock stream. Resolve this in Area 4
  (feedstock composition) — check whether `parameters.py`'s corn stover composition
  includes free Galactose/Mannose in the feed.
- **Fermentation-yield cross-check, not yet closed exactly.** Kubis states 0.46 g ethanol
  per g solubilized carbohydrate. A hand stoichiometric estimate from the code
  (theoretical max ~0.511 g ethanol/g sugar for both glucose and xylose fermentation,
  scaled by X and the 3% loss, weighted roughly by corn stover's glucan:xylan ratio) lands
  around 0.42-0.44 g/g — a ~5-10% gap depending on the exact feedstock composition
  weighting used. This needs Area 4's real composition numbers to compute precisely rather
  than estimate — don't present a final verdict on this without doing that math for real,
  and show the arithmetic in the report so it can be checked.

**Not yet checked in Area 1** (technically listed in the original scope, didn't get to
these before the interactive session paused): every OTHER solubilization/fermentation
byproduct reaction beyond the primary glucan/xylan/arabinan/glucose/xylose ones —
Sucrose, Acetate, Lignin→SolubleLignin, Glycerol, SuccinicAcid, Xylitol — against Kubis
Table S.2 / Humbird 2011 Table 20. Also: does
`cbp_etj_biorefinery_cornstover_solubilization_sweep.py` ever get imported by the live
chain, or is it a standalone diagnostic that never touches the real Scenario II run? (See
the code comment at `cbp_reactor.py:174`: *"originally set to 0.88, 0.6 represents a near
term 'base case' scenario"* — this is the thing that sweep script probably exists to
explore; confirm it doesn't silently override the live 0.88 value.)

## 5. Area 2 — START HERE (already in_progress in the task list)

**Title:** C. thermocellum biomass/growth stoichiometry fidelity (organism-specific vs.
placeholder) — **flagged high-stakes**, this is the most direct test of Kay's explicit
"chemical choices and reaction sets used for the C. thermocellum metabolism" ask.

**Files:** `rootReactor` (`cbp_reactor.py`), `parameters` (`parameters.py`)

**The code in question** (`cbp_reactor.py:192-239`, already read and quoted in full in
the parent session — re-read it yourself to confirm nothing's changed):

```python
# ── Fermentation reactions ────────────────────────────────────────────
# NOTE: Biomass growth stoichiometry (rows 2 and 6 below) is adapted
# from the Z. mobilis growth reaction in Humbird et al[2], Table 14.
# This is a placeholder pending C. thermocellum-specific data.
# correct_atomic_balance=False suppresses BioSTEAM elemental closure
# check for these reactions.
self.fermentation = ParallelRxn([
    Rxn('Glucose -> 2 Ethanol + 2 CO2', reactant='Glucose', X=0.882, ...),
    # Biomass growth — Z. mobilis placeholder stoichiometry; Humbird et al[2], Table 14
    Rxn('Glucose + 0.047 CSL + 0.018 DAP -> 6 C_thermocellum + 2.4 H2O',
        reactant='Glucose', X=0.0200, chemicals=chemicals,
        correct_atomic_balance=False),                    # [2], Table 14 (placeholder)
    ...
    Rxn('3 Xylose -> 5 Ethanol + 5 CO2', 'Xylose', 0.8500, ...),
    # T. saccharolyticum biomass — ⚠️ Z. mobilis placeholder; Humbird et al[2], Table 14
    Rxn('Xylose + 0.039 CSL + 0.015 DAP -> 5 C_thermocellum + 2 H2O',
        reactant='Xylose', X=0.0190, chemicals=chemicals,
        correct_atomic_balance=False),                    # [2], Table 14 (placeholder)
    ...
])
```

**Your head start:** Kubis's own SI Table 2 (§4 above, already extracted) reports
**"Conversion to Cells (%) = 4.75"** as an aggregate figure — this is a real number to
check the placeholder against, and it's *from Kubis*, not Humbird, so it's the right
comparison target.

Quick hand math already done (verify it yourself, don't just trust it): glucose-route
biomass conversion = `0.02 × 0.97 = 1.94%` of original glucose; xylose-route =
`0.019 × 0.97 = 1.843%` of original xylose. Neither alone matches 4.75%, and a rough
glucan-weighted blend (~65/35 glucose/xylose split, typical corn stover) lands around
1.9% — **well under half** of Kubis's reported 4.75% cells conversion. This is a
real, quantifiable gap worth running down properly (with actual feedstock composition
weights, not my rough guess) before concluding the placeholder under-predicts biomass
yield by roughly 2.4×.

**What to actually determine (from the original audit script's Area 2 prompt, verbatim):**

(a) Does Kubis & Lynd 2023 (or its SI) state its OWN C. thermocellum-specific biomass
yield/growth stoichiometry anywhere — check the SI carefully (Appendix A.2's Table 2 is
one source, already found; check whether Appendix A.1-A.5 or the main text state a
biomass yield coefficient or elemental formula anywhere else too).

(b) If Kubis reports one, quantify precisely how far the Z. mobilis placeholder's
stoichiometry/yield diverges from it — do the full weighted calc using Area 4's real
feedstock composition (glucan:xylan:arabinan mass ratios), not a rough guess.

(c) If Kubis does NOT report a reaction-level stoichiometry (only the aggregate 4.75%
"Conversion to Cells" from Table 2), say plainly that full reaction-level C. thermocellum
stoichiometry is inherited, unaddressed modeling debt independent of the Kubis validation
— **do not force a MATCHES/DOES_NOT_MATCH verdict onto a comparison Kubis never makes at
that level of detail.** Use CANNOT_DETERMINE for the *reaction stoichiometry* fidelity
specifically, while still reporting the *aggregate cells-percentage* gap (1.9% vs 4.75%)
as a separate, real, MATCHES/DOES_NOT_MATCH-able finding, since Kubis does report that
number.

(d) Also worth checking: is `C_thermocellum`'s chemical definition (its MW / elemental
formula, in `chemicals_new.py`) itself a real biomass formula, a copy of a different
organism's generic "Cells" pseudo-component, or something else? This overlaps with Area
3 — if you get to Area 3 material while doing this, cross-reference rather than
duplicating work.

## 6. Areas 3-8 — full prompts, not yet started

Work these one at a time, same rigor as Area 1/2: real page/table citations from the
PDFs, real file:line citations from the code, explicit MATCHES / DOES_NOT_MATCH /
CANNOT_DETERMINE verdict per finding, "not stated in the paper" is a valid answer.

### Area 3 — Chemical/species selection and thermo property basis
Files: `rootReactor`, `parameters`, `kubisBiorefinery`, `chemicalsNew`

List every distinct chemical species referenced in the canonical reactor's reaction set
(Glucan, Glucose, Xylan, Xylose, Arabinan, Arabinose, Galactan, Mannan, Sucrose, HMF,
Furfural, Acetate/AceticAcid, Lignin/SolubleLignin, Ethanol, CO2, C_thermocellum,
Glycerol, SuccinicAcid, Xylitol, LacticAcid, CSL, DAP, Protein, plus whatever else you
find) and determine where each chemical's THERMODYNAMIC definition comes from
(`chemicals_new.py` — confirmed canonical, §3 above — vs. thermosteam's built-in
database, vs. a hand-defined placeholder/pseudo-component). For `C_thermocellum`
specifically — how is it defined (a real chemical formula/MW, or a generic biomass
placeholder copied from a different organism's property data)? Does Kubis's paper/SI
specify a biomass composition or elemental formula for C. thermocellum at all? Be
thorough about where each species' PROPERTY DATA actually originates, not just a name
list.

### Area 4 — Feedstock composition and price basis
Files: `parameters`, `parametersKubisTea`, `kubisBiorefinery`

Two things: (1) Corn stover ultimate/proximate/carbohydrate composition
(glucan/xylan/arabinan/lignin/ash/extractives % dry basis, moisture as-received) as
coded, vs. whatever Kubis states or references (Kubis may point to a specific NREL/INL
feedstock report rather than tabulating it itself — find and cite whichever it is). (2)
Feedstock PRICE basis — the whitepaper states "feedstock $81.37/dry Mg" in one place but
an earlier finding (from `kubisBiorefinery`'s own docstring) states "$81.37/dry SHORT
ton" — these are NOT the same (1 Mg = 1.102 short tons, so a unit mismatch here hides a
~10% error inside an apparently "exact match" number). Read Kubis's own text/table VERY
carefully for the exact unit it uses for feedstock price, then trace the actual numeric
value and unit in the code's price computation (not just a docstring claim). Also resolve
the two Area-1 open items handed off here: free Galactose/Mannose in the feed
composition, and the real glucan:xylan:arabinan mass weights needed to close the
fermentation-yield cross-check precisely.

### Area 5 — Distillation train design specs and condenser duty gap
Files: `beerStripper`, `rectAdapter`, `tierBSplice`, `scenarioIIDriver`

Re-verify (independently, don't just trust the whitepaper) column pressure (3.1 atm
claimed), beer column stage count (25 claimed), rectification column geometry (stage
count, feed stage), y_top/x_bot composition targets and their mass-vs-mole basis, reflux
ratio and R_min, and reboiler/condenser duty. Then specifically investigate the
whitepaper's condenser-duty hypothesis (§3 fact #4): read Kubis p.3843 and its
surrounding methods text carefully and state plainly whether the 84.9M kJ/hr figure is
tied to the ORIGINAL Lynd 2017 reference-case column geometry (2 atm, 35 stages) or
presented as the duty for the REVISED Scenario I/II column (3.1 atm, 24 stages) this
model implements. This determines whether the 2.63× gap is a genuine modeling
discrepancy or an artifact of comparing against a stale number in Kubis's own paper —
get this right, it materially changes how the gap should be reported. (Note: main paper
p.2-3, already read in the parent session, describes the beer/rectification column
pressure and stage changes in detail under "Scenario I — enhanced heat recovery" — start
there, it's likely more direct than p.3843 alone.)

### Area 6 — Boiler/turbogenerator architecture, biogas split, and electricity dispatch
Files: `scenarioIIDriver`, `kubisBiorefinery`

Confirm the boiler/turbogenerator architecture actually built for Cornstover Scenario II.
Cite the actual split-fraction constant and turbine capacity constant in the code, with
file:line, and compare to Kubis's own numbers (main paper "Scenario II — biogas
electricity generation," p.3, and SI Appendix A.3 Table 3 "Gas Turbine Performance
Parameters," already extracted in §7 below — Net Power Generation 8,830 kWh for the
Biogas Turbine column "II & III"). Separately, confirm the electricity dispatch logic
(satisfy_system_electricity_demand or equivalent) — does the code setting imply partial
self-generation with the rest from grid, matching Kubis's stated electricity-reduction
target for Scenario II? Quote the actual line, don't infer from a comment.

### Area 7 — Pellet coproduct pricing and CAPEX basis
Files: `kubisBiorefinery`, `scenarioIIDriver`

Confirm the pellet coproduct price constant, its $-year basis, and its source, against
Kubis's stated $166/ton (confirm ton basis: short vs metric — same trap as the feedstock
area) and confirm 2019 EIA densified-biomass-fuel sourcing per Kubis's own citation.
Confirm it's actually applied in the revenue calculation used for the final MESP, not
just defined and unused. Also confirm the gas-boiler and turbogenerator CAPEX correlation
basis (reference cost, reference capacity, scaling exponent, BM factor) against Kubis's
ESI equipment tables (Appendix B, not yet read — check there first).

### Area 8 — Financial/TEA assumptions and cost-year/CEPCI basis
Files: `cellulosicTea`, `parametersKubisTea`, `kubisBiorefinery`

Confirm the ACTUAL argument values passed to whichever TEA-creation function the
canonical chain uses (equity fraction, loan term/rate, project life, discount rate,
depreciation schedule/method, tax rate, $-year basis, CEPCI) — cite the real call-site
arguments, not just the function's default signature (defaults can be silently
overridden at the call site, or vice versa — check both). Compare against
Kubis/Humbird's stated basis (40% equity, 10-yr loan at 8%, 30-yr life, 10% discount
rate, 7-yr MACRS, 21% tax, 2019$, CEPCI=607.5 — verify these against the paper directly,
don't just trust this list). Separately, the whitepaper claims a prior pricing-basis bug
(electricity, natural gas, a blanket chemicals PPI index, and four reagent multipliers
all silently using 2024$ instead of Kubis's 2019$) was found and fixed. Independently
re-verify this fix is ACTUALLY in the currently staged code — find the actual
electricity_price and natural_gas_price constants/call-site overrides and confirm their
values and stated basis-year match Kubis's own reported 2019 figures, and spot-check at
least two of the four PPI-based reagent multipliers (DAP, CSL, NaOH, denaturant). Also
resolve the DAP-vs-Urea open item from Area 1 here if it hasn't been resolved in Area 4
— it affects a priced reagent stream.

## 7. Kubis SI tables already extracted (paste these directly, don't re-read the PDF pages
unless you need to double-check a value)

**SI Appendix A.2, Table 2 — Fermentation Conditions and Assumed Conversions:**

| Parameter | Original | Revised |
|---|---|---|
| Temperature (°C) | 55 | 55 |
| Initial Solid Loading (wt.%) | 19.5% total (59.7% carbohydrates, 23.8% insolubles, 16.5% extractives) | same |
| Residence Time (days) | 6 | 6 |
| CSL Loading (wt.%) | 0.155 | 0.64 |
| Inorganic N Loading (g/L) | 0.261 (DAP) | 0.387 (urea) |
| Carbohydrate Solubilization (%) | 88 | 88 |
| Total Conversion (%) | 98.06 | 98.06 |
| Conversion to Products (%) | 85.55 | 85.55 |
| Conversion to Cells (%) | 4.75 | 4.75 |
| Conversion to Byproducts (%) | 4.75 | 4.75 |
| Losses to Contamination (%) | 3 | 3 |
| Ethanol Titer (g/L) | 50.26 | 50.26 |
| Ethanol Productivity (g/L-day) | 8.36 | 8.36 |
| Ethanol Annual Production (MGY) | 60.03 | 60.03 |

**SI Appendix A.3, Table 3 — Gas Turbine Performance Parameters** (columns: "Biogas
Turbine" = Scenarios II & III; "RNG Turbine" = Scenario V):

| Parameter | Biogas Turbine (II & III) | RNG Turbine (V) |
|---|---|---|
| Ambient Temp (°C) / Pressure (bar) | 25 / 1.013 | 25 / 1.013 |
| Fuel Temp (°C) / Pressure (bar) | 28 / 1.2 | 28 / 20 |
| Air Feed Rate (kg/s) | 18.1 | 17.6 |
| Fuel Feed Rate (kg/s) | 0.48 | 0.46 |
| Compressor Pressure Ratio | 15.4 | 15.4 |
| Compressor Mechanical Efficiency (%) | 99 | 99 |
| Compressor Isentropic Efficiency (%) | 88 | 88 |
| Combustor Efficiency (%) | 99.5 | 99.5 |
| Turbine Inlet Temp (°C) | 1342 | 1400 |
| Turbine Exhaust Temp (°C) | 675 | 698 |
| Turbine Exhaust Gas Rate (kg/s) | 18.6 | 18.1 |
| Turbine Isentropic Efficiency (%) | 90 | 90 |
| Generator Efficiency (%) | 98.5 | 98.5 |
| **Net Power Generation (kWh)** | **8,830** | 8,922 |
| Thermal Efficiency (%) | 37.0 | 38.6 |

**Main paper p.2-3 excerpts already read** (Methodology, "Scenario definitions and
methods" through "Scenario II — biogas electricity generation"): covers the ASPEN
PLUS/Humbird-2011 modeling basis; distillation pressure/stage changes (Scenario I, beer
+ rectification both raised to operate at 3.2 atm text / 3.1 atm figure — note this
discrepancy exists IN KUBIS'S OWN PAPER, worth a footnote if Area 5 hits it: body text
says "increasing the operating pressure of the distillation train... from 1 to 3.2 atm,"
but Fig. 1's diagram and other passages say 3.1 atm — check which is the actual design
value Kubis uses downstream); pasteurization revisions; Scenario II gas turbine
description (biogas split, ~9 MW-class, exhaust heat recovery 675-698°C exhaust used to
preheat pasteurization condensate). Full page images were viewed but not transcribed
verbatim beyond what's captured above — re-read pages 2-4 of the main PDF if you need
exact wording.

## 8. Report format expected at the end (matches this project's established convention)

```
# Cornstover Kubis Scenario II Compliance Audit

[context paragraph: canonical entry point, environment, date, most important
correction/discovery]

## [N]. [Area title]
### [N].[i] <finding title>
**Status:** RESOLVED | FLAGGED FOR HUMAN REVIEW
**Finding:** <value/behavior, how it does/doesn't match Kubis>
**Source:** <paper page/table, file:line>
**Confidence:** <high/medium/low, with reasoning if not high>

## Summary table
One row per mechanism/area: MATCHES KUBIS / DOES NOT MATCH -- [specifics] / CANNOT
DETERMINE -- [reason]. Blunt, no hedging beyond what findings support.

## Most consequential findings (top 5, ranked)
Ranked by how much each affects whether this model is a faithful Kubis Scenario II
replication, one sentence each on why.

## Recommended next actions
Concrete, prioritized. Anything requiring an actual model run is out of scope for a
read-only audit -- flag as a follow-up, don't attempt it.
```

Do not soften a FLAGGED finding to make the report read better. Do not invent a citation
that isn't actually in the source. If two areas' findings contradict each other, say so
explicitly rather than silently picking one.

**Delivery, once all 8 areas are done:** the project's convention for a document like
this is a Word doc (see `docx` skill, `corn_stover_validation_whitepaper.docx` for house
style) delivered via SendUserFile, and — since a folder is connected — also committed
back into Kay's Cornstover folder (root of the `Cornstover` folder, or beside
`corn_stover_validation_whitepaper.docx` in `Cornstover/Pellet/` — there is no `Reports`
subfolder under `Cornstover` itself; that name only exists one level up, under the
`CBP_Biorefinery` root).

## 9. A note on pace

Kay explicitly wants to go area-by-area in conversation, not receive a single giant
report at the end. After each area, present the findings plainly (real numbers, real
citations, what's still open) and ask whether to keep going or dig into something further
before moving on — same as Area 1 above. Don't batch multiple areas into one response
unless she asks you to speed up.
