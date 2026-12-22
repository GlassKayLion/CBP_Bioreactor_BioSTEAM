# Parameter provenance — CBP-ETJ corn stover, Kubis 2019 validation

**Companion to `parameters_provenance.csv`** · compiled 2026-10-19, updated 2026-10-20 · 122 rows (parameters plus a few rows recording code defects and structural decisions)

Every parameter in the live 2019 validation path, with its file, line, value and
the actual source it came from. Where there is no source, the row says so in
plain words rather than implying one.

Scope: the modules exercised by `ethanol_only_mesp_cornstover_kubis_wwt_fork.py`
(baseline build → Kubis anaerobic-only WWT splice → pellet scenario → Tier A →
Tier B live splice). Compiled by reading each source file, not from logs.

Complements `parameters_2019.csv`, which tracks declared TEA parameters and
their cost-year basis. This file covers process and design parameters and the
economic inputs' primary sources.

## Provenance classes

| class | meaning | count |
|---|---|---|
| `KUBIS_PAPER` | stated in Kubis & Lynd 2023 main text or Fig. 1 | 17 |
| `KUBIS_WORKBOOK` | Kubis's own spreadsheets (OPEX, CAPEX, TEA_Economics) | 21 |
| `KUBIS_ESI` | Kubis ESI Appendix A.3 Table 3 | 5 |
| `LYND2017` | Lynd et al. 2017 (the original design basis) | 12 |
| `HUMBIRD2011` | Humbird et al. 2011 NREL report | 3 |
| `SULTANA2010` | Sultana et al. 2010, Bioresource Technology 101, 5609-5621 | 11 |
| `TEXTBOOK` | a named textbook page (Lefebvre & Ballal; Seider et al.) | 5 |
| `LITERATURE` | a named external paper (e.g. Balch et al. 2017) | 3 |
| `GOVT_DATA` | EIA / BLS / PPI / Billion-Ton Report | 2 |
| `PUBLISHED_INDEX` | CEPCI | 3 |
| `DERIVED` | computed from other sourced values | 4 |
| `OWNER_JUDGEMENT` | Kay's own decision, recorded as such (includes the 2026-10-19 costing decisions) | 5 |
| `PHYSICAL_CONSTANT` / `STANDARD_CONDITION` / `CONVENTION` | standard atmosphere, standard ambient, six-tenths rule | 3 |
| `NUMERICAL_TOLERANCE` | solver thresholds, not physical parameters | 2 |
| `FIXED_VERIFIED_LIVE` | a code defect, fixed and checked on a live run | 1 |
| **`NO_REFERENCE`** | **no source exists** | **2** |
| **`MIS_SOURCED`** | **cites a source that does not state it in that form** | **1** |
| **`INHERITED_UNSOURCED`** | **sourced to another parameter that is itself uncited** | **1** |
| **`CODEBASE_DEFAULT`** | **a library or template default, no external citation** | **3** |
| **`NEEDS_VERIFICATION`** | **no citation located; may exist, not yet found** | **0** |

## The 7 that need attention

**No reference at all**

1. **`SLURRY_SPLIT_TO_PREHEAT = 0.25`** — Claude-introduced, 2026-10-19.
   Measured to have **no effect on duty** (identical to six figures at splits
   0.19 / 0.25 / 0.50 / 1.00), so it is a topology choice, not a calibration.
   Kubis Fig. 1 shows no splitter, so `split=1.0` reproduces the figure.
2. **`Y_TOP_STANDIN = 0.90`** — `beer_column_binarydistillation.py:62`, named a
   stand-in in its own source. Not yet confirmed whether this module is live.

**Mis-sourced**

3. **`SPIRAL_SPLIT_FRACTION = 0.25`** — `feedwater_preheater.py:123`. The
   comment reads `Kubis: "roughly a quarter"`, but Kubis's quarter is a
   fraction of **heat**, not of mass. Same error as item 2, in the shared
   Poplar module.

**Uncited defaults**

4-6. **`DT_PINCH = 5.0`** in `pasteurization_steam_heater.py:142` and
`feedwater_preheater.py:124`, and **`CBP_V_WF = 0.80`** at `parameters.py:145`.
Conventional values with no external citation. `DT_PINCH` equals BioSTEAM's own
`HXprocess` default.

7. **`DT_APPROACH_MIN = 5.0`** — Claude-introduced; deliberately set equal to
   `DT_PINCH` so the feasibility gate adds no new constant, but it inherits
   that parameter's uncited status.

**Resolved 2026-10-19** — `EXCESS_AIR_RATIO = 2.0` (`biogas_gas_turbine.py:184`)
is now `TEXTBOOK`: Lefebvre & Ballal, *Gas Turbine Combustion*, 3rd ed., sec. 1.3
p. 8 ("overall chamber air/fuel ratio ... around 30-40", i.e. lambda 1.73-2.31
for methane). It was not the cause of the turbine's former 6.7% efficiency; that
was an electrical-accounting defect, fixed (see below).

**Resolved 2026-10-19** — the five pellet-train parameters are now sourced to
Sultana et al. 2010 (owner supplied the PDF). All five check out, but three
carry a naming or attribution problem worth knowing:

* `_SCREEN_KW = 5.0` — Table 4 has **no screener power row**; the 5 kW is the
  **Cooling** duty. Value correct, constant misnamed.
* `_SCREEN_SEIDER_BASE_COST / _N / _BASE_FLOW` — named for **Seider**, but the
  values are Sultana Table 5 ("Screener/shaker", 18,300 USD, scale 0.6, base
  6 tonne/h). Values correct, attribution wrong.
* `_DRYER_SPLIT = 0.05` — Sultana states this as **overall material loss during
  the pelleting process**; the code applies it narrowly as a dryer fines split.
* `_SCREEN_FINES_SPLIT = 0.03` — stated in the paper as the **threshold above
  which there is a problem**, not a design recycle rate.
* `_DRYER_MOISTURE = 0.10` — the **top** of Sultana's 8-10% post-drying range.
  Do not confuse with the 5-8% final pellet moisture after cooling.

## Changes on 2026-10-19 (gas turbine and gas boiler), approved by Kay Glass

All code changes are Cornstover-local; no shared Poplar module was edited.
Live-verified in the 2026-10-19 16:43 EDT run (MESP 1.3649 USD/gal, +1.9% vs
Kubis 1.34).

**Turbine electrical accounting (defect, `FIXED_VERIFIED_LIVE`).** BioSTEAM
2.44.3 silently derated the expander by 0.65 and charged the compressors as
if driven by 0.80 electric motors. `biogas_gas_turbine_cornstover.py` now
applies one generator to the net shaft work:
`GENERATOR_EFFICIENCY = 0.985` and `COMPRESSOR_MECHANICAL_EFFICIENCY = 0.99`
(both `KUBIS_ESI`, Table 3). Net -10,378 kW, 37.7% of CH4 LHV vs Kubis 37.0%.

**Gas turbine costed once (`OWNER_JUDGEMENT` + `KUBIS_WORKBOOK` + `TEXTBOOK`).**
Kubis's package cost (CAPEX row 152: 700,000 USD 2004 at 8,830.46 kW, BM 3.5,
install 1.8, CEPCI 400) now sits on the train's `KubisPackageExpander`, scaled
with `GAS_TURBINE_COST_SCALING_EXPONENT = 0.81` (Seider Table 16.32 p. 483, gas
expanders). The duplicate 'Gas turbine' line on the boiler unit and the train's
out-of-range BioSTEAM compressor costs are removed. Caveats: the exponent is
from an expander row applied to a whole package, and is used above its
5,000 hp range; C152 is read as net power because it equals ESI "Net Power
Generation" 8,830.

**Steam-only gas boiler (`KUBIS_PAPER`, p. 4).** The boiler unit no longer
carries a (never-credited) steam turbogenerator; surplus heat, if any, is
rejected to cooling with a warning. Solids boilers (`saf_config_a`) are
untouched.

**Boiler cost scales with steam duty (`TEXTBOOK` + `KUBIS_WORKBOOK`).**
`gas_boiler_duty_scaling_cornstover.py` fixes the fallback that always costed
the boiler at the reference duty (`pellet_scenario_poplar.py:196`, positive-duty
filter on negative supply utilities). `GAS_BOILER_COST_SCALING_EXPONENT = 0.77`
(Seider Table 16.32 p. 482, steam boiler) on the Scenario 2 anchor (CAPEX
E144/C144). Caveats: used above Seider's 70 million Btu/hr range (Kubis ~122,
model ~287); the equivalence of Kubis's Boil1-3 duties with the model's steam
duty is assumed. Kubis's own Ref.-vs-S2 rows imply 0.778 (corroboration only).

**Superseded, no longer used:** `TURBINE_N = 0.6` and `BOILER_N = 0.6` in
`pellet_scenario_poplar.py` (their cited workbook rows contain no exponent).

**Natural-gas log line corrected.** The `[pellet] NG makeup` line is now labelled
as the pellet-stage value (before Tier A/B); the final value (4,586 kg/hr in
the 2026-10-19 runs) is printed in the BASELINE REPORT.

## Changes on 2026-10-20 (Kubis alignment), approved by Kay Glass

17 rows added (121 total) and 7 existing rows annotated. Not yet confirmed by a
run; the effects quoted below are offline estimates. Apply to the 2019 and 2024
ethanol-only forks and to `saf_config_a` / `saf_config_b`.

**Disc-mill electricity now charged (`LYND2017` + `KUBIS_WORKBOOK`).** The mill
is an auxiliary unit, and BioSTEAM 2.44.3 never runs an auxiliary's own
`_design`/`_cost` (`_unit.py:955-965`), so its power was 0 kW in every run.
`cbp_reactor.py` now charges a specific energy x a mass flow in the CBP inlet
(`DISC_MILL_SPECIFIC_ENERGY_MJ_PER_KG`). The specific energy is **0.5 MJ/kg**,
which is LYND2017 Table S.2 (citing Hideno et al. 2009). It was 0.72 MJ/kg
between 2026-12-18 and 2026-12-21; no source supported that, and it is reverted.
CHANGED 2026-12-21 (Hafi Wadgama, via Kay Glass): the **mass basis** is now the
**dry biomass** flow (total mass less water, 83,383.3 kg/h) rather than the
insoluble-solids flow (70,525.6 kg/h, `DISC_MILL_INSOLUBLE_IDS`). That dry flow
equals the plant feedstock's dry flow exactly, since only water is added upstream
of the mill. Disc-mill power is 11,581 kW.

The basis is therefore no longer Kubis's. Kubis applied 0.5 MJ/kg to the CISOLID
flow (Elec.!AD22 = 0.5 x Fermentors!D26 / 3.6 = 9,789.35 kW), so the model now
charges +18.3% on Kubis and the cotreatment-electricity line is a DEPARTURE from
Kubis & Lynd 2023 -- because of the basis, not the specific energy. The
insoluble-solids flow is still reported as a design result
(`Disc mill insoluble solids`) so that cross-check can still be made, and the
comparison scripts now test the kW against Kubis rather than the constant.
This is the shared module, so poplar and switchgrass runs change too. Disc-mill
capital is unchanged (Lynd 2017 references).

**Ghost stream and stale water demands removed (code defects).** In
`CBP_Modified_Biorefinery.py`, H201 and its stale NREL pretreatment feed are
removed, and the process-water center's cached demand list is pruned to units
still in the flowsheet (it was buying 338,048 kg/hr for removed Area 200/300
units).

**Water price.** Solids-loading water is priced at Kubis OPEX!B25
(0.000271 USD/kg) on the 2019 path, and at the process-water price on the 2024
path.

**Pellet train on Kubis's per-train basis (`KUBIS_WORKBOOK`).** With
`kubis_pellet_alignment=True` (the default) the pellet area is costed per
6,000 kg/hr train from CAPEX rows 101-107 (installation factor 3.0, CE 575.4),
dryer power is 120 kW per train, and pellet moisture is Kubis's 0.1177. This
reproduces Kubis TCI!F14 at 5 trains. The Sultana correlations remain for
`kubis_pellet_alignment=False`.

**Denaturant dropped from the ethanol-only Kubis comparison only.** Kubis sells
undenatured ethanol. The ethanol-to-jet refinery and SAF configs keep it.

**Recorded, not changed:** wastewater-treatment electricity (BioSTEAM basis, not
re-derived for the anaerobic-only train) and the cash-flow method (BioSTEAM DCF
kept; Kubis's DCFROI counts the loan interest twice, see the `TEA cash-flow
method` row).

**Open items from this round:**
- The 2024 process-water price (also now the 2024 solids-loading water price)
  is a BioSTEAM default with no reference — needs one.
- The facility make-up water streams are still double counted in the
  process-water list (BioSTEAM 2.44.3 behaviour, not changed).
- Pellet moisture basis: Kubis's liquid fraction includes dissolved organics;
  the model's is water only (about 0.15 vs 0.118 on Kubis's basis).
- Pellet train count basis differs slightly from Kubis's Aspen solids substream
  (both give 5 trains here).

## UA default range (2026-10-20), decided by Kay Glass

Every uncertainty parameter without a sourced range gets Triangle(0.85 x base, base, 1.30 x base),
the same -15%/+30% the 2019 UA script already uses for equipment costs. Basis: DOE cost-estimate
guidance for a Class 3 estimate (DOE G 413.3-21, Tables 4-2/4-3). Open points are listed in the
`UA default range` CSV row: confirm the Table 4-3 numbers, the range is a cost-estimate range so it
is an owner decision for non-cost parameters, the Class 3 vs Class 4 wording in parameters.py:378,
and physical caps on fractions.

Scope decided 2026-10-21: scaling exponents held fixed; income tax varied; disc-mill, pellet, boiler and
gas-turbine reference costs, distillation column capital and labor/fixed operating costs added; Kubis AD
conversions and the ethanol-to-SAF split held fixed. Full list: `ua_parameter_inventory_2026-10-20.csv`.

## Two nuances worth carrying into any discussion

**The 84.9M kJ/hr condenser duty is Lynd 2017, not Kubis.** Kubis does not
disclose a condenser duty for the revised Scenario I column (3.1 atm, 24
stages). The figure quoted at p.3844 as −20.3 MMkcal/hr belongs to Lynd 2017's
reference-case column (2 atm, 35 stages). Any "N× reference" ratio therefore
compares across different column geometries and is **not** a Kubis validation
gap. The constant was renamed accordingly on 2026-10-19.

**`P_LOW_DEFAULT_ATM = 1.0` was justified only on the compressor outlet.** Its
source comment reasons entirely from matching Kubis's 124 °C compressor
discharge, and never checks that the condenser can boil water at that pressure
— which the predecessor code never had to, because its `HXutility` bought the
duty. With a real thermal linkage the column pressure becomes binding: at 1 atm
a 92.5 wt% overhead condenses at 78.3 °C and cannot boil 1 atm water at all; at
Kubis's 3.1 atm it condenses at 110.07 °C, a +10.10 K approach. The minimum
column pressure for a 5 K approach is **2.63 atm**. This is why Kubis raises the
distillation train from 1 to 3.2 atm.


## Update 2026-10-28

Corrected:
- `CBP_VOL` is 3785 m3 (~1,000,000 gal), set in `cbp_reactor.py:129`. The live reactor does not read
  `parameters.py:148` (still 757 m3). `CBP_V_WF` location also corrected to `cbp_reactor.py:124`.

Added (all flagged, none sourced yet):
- `low_pressure_steam` heat-transfer efficiency 0.9, P 4.4e6 Pa and T 529.2 K, set in
  `Cellulosic_Ethanol_BioSTEAM/load_process_settings_kay.py:19-21` (live via `CBP_Modified_Biorefinery.py:81`).
- Boiler efficiency 0.80, a BioSTEAM default (`_boiler_turbogenerator.py:169`); Kubis uses 0.97.
- MVR compressor driver efficiency 0.80, a BioSTEAM default (screw compressor, electric motor).
- `elevated_pressure_steam` heat-transfer efficiency 0.95 and regeneration price 0.2378 USD/kg,
  copied from BioSTEAM defaults (`elevated_pressure_steam.py:117-118`).

New class `OPEN_DEFECT`: a code defect that is known and not yet fixed. First entry: the biogas turbine fuel
is a one-time copy of the turbine-bound biogas split (`scenario_ii_integration_driver_cornstover.py:322-327`,
finding F10).

The class counts in the table above were not recounted for this update.

## Update 2026-10-28 (b): ETJ H2 storage tank re-cost and ETJ equipment UA

- (SUPERSEDED 2026-10-29, see below.) T102 (ETJ H2 storage tank) now uses Hafi's CEPCI-escalated basis
  (`etj_h2_tank_escalated_cost_2026_10_28.py`, applied by both SAF drivers):
  one item, 600 USD/lb x 500 lb x (capacity/227.27 kg)^0.75 x CEPCI/381.1 / 5.04.
  About 7.75 M USD installed at CEPCI 800 instead of 47.7 M (43 vessels), first-order.
- Flagged inside that basis: the /5.04 has NO reference; the 600 USD/lb and the 500 lb
  tank are not stated in Amos 1998 (MIS_SOURCED; 600 lies inside Amos's 280-940 USD/lb);
  the 7-day storage period has no reference (Hafi lists 0.5 d, no reference).
- Every ETJ unit with purchase lines of its own (20 units plus T102; the four ETJ columns keep
  their existing multiplier) now has a purchase-cost multiplier in the UA (-15%/+30%, no
  ETJ-specific range found); T102 uses Amos's 280-940 USD/lb range instead. The reactors'
  'Catalyst loading cost' line is not scaled.

## Update 2026-10-29: T102 costed as in Hafi's current code (SUPERSEDED 2026-10-30, see below)

- The 2026-10-28 escalated basis was copied from Hafi's OLD QSDsan code
  (`atj_baseline/units/storage_tanks.py`). His current code does not use it. That module
  (`etj_h2_tank_escalated_cost_2026_10_28.py`) is no longer imported.
- T102 now copies Hafi's current `HydrogenStorageTank` (H-Wadgama/ATJ main, commit ee80062,
  `lignin_saf/ligsaf_units.py:1271-1334`) in `etj_h2_tank_hafi_current_cost_2026_10_29.py`,
  applied by both SAF drivers:
  vessels of 1,300 kg; per vessel 600 USD/lb x CEPCI/381.1 x 500 lb x (1300/227.27)^0.75;
  times ceil(H2 kg/h x storage days x 24 / 1300) vessels; F_BM 1. No /5.04.
- Storage period: 0.5 d, Hafi's current default (NO_REFERENCE; his comment on that line reads
  "[days] 7 days of storage - assumed, as no good heuristic yet for hydrogen storage").
  It was 7 d on the live basis. Not decided. First-order at CEPCI 800: 0.5 d gives about
  9.3 M USD (4 vessels); 7 d gives about 100 M (43 vessels). The UA does not vary it
  (Hafi varies it Uniform(0.25, 3) d).
- (CORRECTED 2026-10-30: 1,300 kg is also Amos's stated practical limit for compressed gas, p. 26.)
  New flag: the 1,300 kg vessel size is MIS_SOURCED. Amos gives 1,300 kg for a low-pressure
  (1.2-1.6 MPa) tank; Hafi's docstring says 20 MPa and his comment says 5 MPa.
- Rows changed: T102 costing basis, CEPCI_1995 (was AMOS_CEPCI_1995), HAFI_USD_PER_LB_1995 and
  HAFI_REF_TANK_LB (were HAFI_TANK_COST_USD and HAFI_TANK_CAPACITY_KG), new HAFI_MAX_CAPACITY_KG,
  T102 tank_exp, T102 storage_period (7 -> 0.5), T102 F_BM. LANG_FACTOR_REMOVED is kept only
  as a superseded, not-used record.
- The T102 UA multiplier is unchanged: Triangle(280/600, 1, 940/600) on the per-vessel cost.
  It varies Hafi's 600 USD/lb reference input. The modelled 1,300 kg vessel is 388 USD/lb (1995)
  after the 0.75 scale-up, so sampled vessels span 181-608 USD/lb, not Amos's 280-940. Open: keep, or
  use bounds on the vessel's own USD/lb (0.722-2.423).
- 600 USD/lb and 500 lb: Amos Table 4 p.20 also lists Oy 1992 (20-2,000 lb, 430-640 USD/lb), which
  contains both. Secondary citation; Oy 1992 not checked. Class left MIS_SOURCED pending Kay.
- Vessel-count step: at 0.5 d, 4 vessels need H2 above 325 kg/h (now 332.3, a 2.3 % margin);
  below that T102 is 3 vessels, about 6.99 M instead of 9.32 M.

## Update 2026-10-30: T102 costed with Amos (1998)'s own method

- Correction: 600 USD/lb, the 500 lb (227 kg) base tank, the 0.75 exponent, 20 MPa and the 0.44
  pressure factor ARE in Amos 1998 (Table 10, p. 28; App. A.0, p. A-2; App. D.0, p. D-2). The
  2026-10-28 and 2026-10-29 rows called 600 USD/lb and 500 lb mis-sourced; only pp. 1-27 had been read.
- Amos costs compressed-gas storage as ONE item scaled on total storage (App. A.1, p. A-4), with no
  vessel count. T102 now uses that formula (`etj_h2_tank_amos_cost_2026_10_30.py`, applied by both SAF
  drivers), escalated with CEPCI/381.1; no /5.04 and no split into 1,300 kg vessels. The formula
  reproduces Amos's App. D.1 English-unit tank costs (p. D-5) to the dollar.
- First-order at CEPCI 800: about 5.41 M at 0.5 d (was 9.32 M on 2026-10-29) and 39.1 M at 7 d.
- Still flagged: storage period 0.5 d (NO_REFERENCE; Amos p. 26 says only "several hours to several
  days"); 1995 year basis of Table 10 (inferred); storage pressure (20 MPa assumed, feed at 3 MPa;
  x1.80 = ~9.74 M at 3 MPa); Amos's 20 MPa compressor not costed (~2.16 M plus electricity);
  F_BM 1 (NO_REFERENCE). 5.41 M is the low end of these readings.
- Applicability: Amos p. 26: compressed gas storage is "generally limited to 1,300 kg" of H2 (Taylor et al. 1986);
  T102 stores ~3,990 kg at 0.5 d (3x) and ~55,800 kg at 7 d (43x).
- 1,300 kg is in Amos twice (p. 13 low-pressure sphere; p. 26 practical limit) -- what is not in
  Amos is splitting storage into 1,300 kg vessels and costing each with the formula.
- UA: unchanged Triangle(280/600, 1, 940/600) on Amos's 600 USD/lb base cost across his literature
  range (Sec. 3.4, p. 19). This mapping is an assumption, not Amos's. The modelled tank is 293 USD/lb
  at 0.5 d, so the UA samples 137-459 USD/lb.
- Rows replaced: T102 costing basis, CEPCI_1995, AMOS_TANK_COST_USD_PER_LB, AMOS_TANK_SIZE_LB, the
  pressure constants (new), T102 tank_exp, T102 storage_period, T102 F_BM. HAFI_MAX_CAPACITY_KG removed
  (not used). LANG_FACTOR_REMOVED kept as a superseded record.

## Update 2026-11-02: engineering judgement calls documented (parameters kept as is)

New class `ENGINEERING_JUDGEMENT`: a value or modelling choice that has no source for this plant
and was kept by Kay Glass's decision (2026-11-02) after being flagged. The class counts in the table
at the top were not recounted for this update. Rows now in this class:
- EJ-1 T102 storage period 0.5 d (was NO_REFERENCE).
- EJ-2 T102 storage pressure 20 MPa (new row; feed at 3 MPa, x1.80 at 3 MPa).
- EJ-3 Amos's 20 MPa compressor not costed (new row; ~2.16 M plus electricity).
- EJ-4 T102 bare-module factor 1 (was NO_REFERENCE).
- EJ-5 1995 cost year of Amos Table 10 / App. D (new row; inferred).
- EJ-6 Amos's 280-940 USD/lb range applied to his 600 USD/lb base in the UA (new row).
- EJ-7 storing ~3,990 kg as compressed gas, above Amos's ~1,300 kg limit (new row).
- The -15/+30 % rule applied to the 20 ETJ units (row "ETJ equipment purchase-cost multipliers";
  was OWNER_JUDGEMENT).
The same EJ labels are in the docstring of `etj_h2_tank_amos_cost_2026_10_30.py`, in `ua_rules_2026_10_21.py`
and in both SAF drivers. The UA parameter workbook (Output/UA_2026-10-21/UA_added_parameters_all_builds.xlsx)
now has the ETJ rows for saf_A and saf_B, a `basis` column, and an "Engineering judgement" sheet.

