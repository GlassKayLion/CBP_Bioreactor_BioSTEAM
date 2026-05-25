# POET_Retrofit

POET-retrofit variants of the CBP cornstover modules. These files mirror the
canonical Cornstover scripts but are reconfigured for the POET Ohio
side-stream study: smaller throughput, no global Excel writes, configurable
CBP reactor sizing, and a single source of truth for ethanol price.

## File hierarchy

```
CBP_Biorefinery/
├── cbp_reactor.py                 ← canonical CBP reactor
├── cbp_reactor_v2.py              ← configurable-Vol/N variant for the
│                                    regular cbp_etj_biorefinery.py
├── gsa_saf.py                     ← canonical GSA
├── gsa_saf_v2.py                  ← wider-range GSA variant for the
│                                    regular cbp_etj_biorefinery.py
└── Biorefinery grouped by feedstock choice/
    └── Cornstover/
        ├── CBP_Modified_Biorefinery.py    ← canonical CBP flowsheet
        ├── cbp_etj_biorefinery.py         ← canonical integrated CBP+ETJ
        ├── poet_retrofit_tea_1.py         ← POET driver script (uses POET_Retrofit/)
        └── POET_Retrofit/                 ← this folder
            ├── README.md
            ├── cbp_reactor_POET.py
            ├── CBP_Modified_Biorefinery_POET.py
            └── gsa_saf_POET.py
```

`poet_retrofit_tea_1.py` lives in `Cornstover/` (its parent). On import it
prepends `POET_Retrofit/` to `sys.path` so the three modules below resolve
without package machinery.

## Scripts in this folder

### `cbp_reactor_POET.py`

**What it does.** Defines the CBP reactor and disc-mill auxiliary used in the
POET retrofit flowsheet. Same C. thermocellum reactions and same disc-mill
cost decorator as `cbp_reactor.py`.

**Changes vs. `cbp_reactor.py`**

| Aspect                           | Canonical                                                | POET variant                                                                                                                                |
| -------------------------------- | -------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| Vessel volume                    | Class attribute `Vol = 757` (m³), no per-instance override path | `Vol` is a class attribute *and* a constructor argument (`V=…`). Hard-capped at 757 m³; `ValueError` on overshoot. |
| Number of reactors               | `N` is a constructor arg but never plumbed from the call site | `N` is a constructor arg AND can be baked into a subclass via the factory below.                                                            |
| Configuring a custom reactor     | Edit class attributes globally                           | `make_consolidated_bioprocessing_units(max_volume_m3=…, N_reactors=…, tau_days=…, T_K=…)` returns a tailored subclass that drops into existing flowsheet construction code with no extra kwargs. |
| 757 m³ basis                     | Comment only                                              | Hard-enforced (Humbird Appendix A, 200,000 gal stainless fermenter cap).                                                                    |

### `CBP_Modified_Biorefinery_POET.py`

**What it does.** Patched build of the CBP cornstover ethanol flowsheet.
Splices the CBP reactor (`R337`) into the NREL cellulosic ethanol template,
removes Areas 200 (dilute-acid pretreatment) and 300 (SSCF), applies the
WPU0613 PPI inflation loop, then runs the TEA. Same topology as
`CBP_Modified_Biorefinery.py`.

**Changes vs. `CBP_Modified_Biorefinery.py`**

| Aspect                       | Canonical                                                                                                  | POET variant                                                                                                                                                              |
| ---------------------------- | ---------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Build_Flowsheet()` signature | `Build_Flowsheet()` — no parameters                                                                       | `Build_Flowsheet(stover_kghr, scenario_label, save_outputs, output_dir, ethanol_price_usd_per_kg, cbp_max_vessel_m3, cbp_N_reactors, cbp_tau_days, cbp_T_K)`              |
| Throughput                   | Hard-coded 104,000 kg/hr (Lynd 2017 reference)                                                            | Accepts any `stover_kghr` at flowsheet construction. POET side-stream studies pass ~20,833 kg/hr. **No after-the-fact rescaling** — equipment/TEA reflect the true scale. |
| Excel outputs                | Always writes `VOC_cs_3.xlsx`, `COST_BREAKDOWN_CS_updated.xlsx`, `Scale_performance_CBP_final.xlsx`        | Off by default (`save_outputs=False`). When enabled, filenames embed scale + scenario: `VOC_CBP_POET_stover20833kghr_base.xlsx`, etc., into `output_dir`.                  |
| Ethanol price                | `0.67 × 191.877 / 148.575` assigned to `stream.price` (BioSTEAM `$/kg`) — ambiguous vs. POET's `$/kg` conversion | Exports `DEFAULT_ETHANOL_PRICE_USD_PER_KG` (the 2024-`$`-per-kg value, after $/gal → $/kg conversion). `Build_Flowsheet` accepts `ethanol_price_usd_per_kg` so the driver script and CBP module share one value. |
| CBP reactor sizing           | Uses `Consolidated_Bioprocessing_Units` with default 757 m³ vessels                                       | Builds the reactor class via `make_consolidated_bioprocessing_units(...)`, so `cbp_max_vessel_m3` / `cbp_N_reactors` / `cbp_tau_days` / `cbp_T_K` flow through from the caller. |
| GSA imports                  | `from gsa import Construct_Model_At_Scales, Run_Morris, Run_simulation` (CBP-only)                        | No GSA import — POET driver wires GSA explicitly when needed.                                                                                                              |

### `gsa_saf_POET.py`

**What it does.** Global Sensitivity Analysis (Latin Hypercube + Morris OAT)
against MSSP (Minimum SAF Selling Price) for the integrated CBP+ETJ system.
Same entry points (`Construct_Model_At_Scales_SAF`, `Run_simulation_SAF`,
`Run_Morris_SAF`) as `gsa_saf.py`, so it can be used as a drop-in.

**Changes vs. `gsa_saf.py`**

| Parameter                          | Canonical range | POET variant                                          |
| ---------------------------------- | --------------- | ----------------------------------------------------- |
| SAF selling price                  | ±10%            | ±10% (unchanged)                                      |
| RN (renewable naphtha)             | ±10%            | **±30%** (configurable via `WIDER_RANGE_PCT`)         |
| RD (renewable diesel)              | ±10%            | **±30%**                                              |
| `Hydrogen_In` price                | *not a parameter* | **New — ±30%**                                       |
| Ethanol product price              | *not a parameter* | **New — ±30%**                                       |
| Splitter_ETJ split fraction        | ±10%            | **±30%** (clamped to `[0.01, 0.99]`)                  |
| R337 fermentation conversions      | ±10%            | **±30%**                                              |
| R337 solubilization conversions    | ±10%            | **±30%**                                              |
| Cornstover feedstock price         | ±10%            | ±10% (unchanged)                                      |
| Cornstover throughput              | ±10%            | ±10% (unchanged)                                      |
| Excel output directory             | `Output/CBP_ETJ/`  | `Output/CBP_ETJ_POET/` (so canonical runs are not clobbered) |
| Output filenames                   | Fixed           | Accept `output_suffix=` to disambiguate batched runs  |

`WIDER_RANGE_PCT = 0.30` and `NARROW_RANGE_PCT = 0.10` are module-level
constants — edit at the top of the file to tune the study envelope.

## How `poet_retrofit_tea_1.py` uses these files

```python
# At the top of poet_retrofit_tea_1.py (one folder up):
sys.path.insert(0, str(Path(__file__).resolve().parent / 'POET_Retrofit'))

from CBP_Modified_Biorefinery_POET import DEFAULT_ETHANOL_PRICE_USD_PER_KG
import CBP_Modified_Biorefinery_POET as CBP_POET

df, teA, sys_, FE, baseline = CBP_POET.Build_Flowsheet(
    stover_kghr=20_833,
    scenario_label='poet_sidestream_base',
    save_outputs=False,                  # ← canonical CBP outputs untouched
    ethanol_price_usd_per_kg=PRICES['ethanol'],  # ← one source of truth
    cbp_max_vessel_m3=757,               # ← Humbird hard cap
    cbp_N_reactors=None,                 # ← BioSTEAM auto-sizes
)
```

## Regular-flow counterparts (not in this folder)

`CBP_Biorefinery/cbp_reactor_v2.py` and `CBP_Biorefinery/gsa_saf_v2.py`
carry the same configurable-reactor and wider-range-GSA semantics for the
regular `cbp_etj_biorefinery.py` flow. They live next to the canonical
sources rather than inside `POET_Retrofit/` because they target the
non-POET pipeline.
