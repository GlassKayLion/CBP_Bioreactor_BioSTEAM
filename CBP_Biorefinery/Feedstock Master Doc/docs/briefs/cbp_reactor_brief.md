# Brief — `cbp_reactor.py`

> Location: `CBP_Biorefinery/cbp_reactor.py`

---

## 1. Purpose and rationale

`cbp_reactor.py` defines the **Consolidated Bioprocessing (CBP) reactor
and its disc-mill feedstock-prep unit** for *C. thermocellum* corn-stover
ethanol production. It is the single most central piece of process
chemistry in this codebase — every downstream biorefinery script
(`CBP_Modified_Biorefinery.py`, `cbp_etj_biorefinery_*.py`,
`gsa_saf.py`) ultimately operates on `R337`, an instance of the
`Consolidated_Bioprocessing_Units` class defined here.

The module also serves as the file BioSTEAM uses as the **path bootstrap
sentinel** (every other script walks upward until it finds a directory
containing `cbp_reactor.py` to anchor `sys.path`).

It does **three things**:

1. Loads the extended chemical property package
   (`Cellulosic_Ethanol_BioSTEAM.chemicals_new`) and sets it as the
   active BioSTEAM thermo basis.
2. Defines a **disc-mill size-reduction unit** (`Disc_Mill_Lynd`) using
   the BioSTEAM `@cost` decorator with cost/scale/power parameters from
   Lynd 2017 Table S.2 (citing Ramirez 2008).
3. Defines a **`BatchBioreactor` subclass** (`Consolidated_Bioprocessing`)
   that runs disc-mill comminution, solubilization, contamination loss,
   ethanol fermentation, and CSL decomposition in one vessel — and a thin
   wrapper subclass (`Consolidated_Bioprocessing_Units`) that adds the
   disc mill as a separately-cost-tracked auxiliary unit.

It is **adapted from** the BioSTEAM biorefineries package (Cortes-Peña
2020), which itself ports the NREL cornstover ethanol template
(Humbird 2011). The header explicitly cites the original copyright
(Cortes-Peña, Bhagwat, Li 2023) under MIT license.

---

## 2. Why this module exists separately

Most BioSTEAM biorefinery scripts can be one file, but here the reactor
is split out so:

- It can be sub-classed, re-imported, or replaced without touching the
  surrounding plant.
- The `cbp_reactor.py` filename can be used as the **path-bootstrap
  sentinel** by every other script (e.g.
  `_find_ancestor_with_file(_HERE, 'cbp_reactor.py')`).
- The reaction stoichiometry — which is the scientific contribution of
  Lynd 2017's CBP scenario — lives in one auditable location.

---

## 3. Module-level state and constants

Created at import time (these are **side effects** of importing the
module):

| Name | Value / Type | Meaning |
|---|---|---|
| `chemicals` | `tmo.Chemicals` | Extended chemical package built from `Cellulosic_Ethanol_BioSTEAM.chemicals_new.create_cellulosic_ethanol_chemicals()`. |
| `bst.settings.set_thermo(chemicals)` | **side-effect** | The active BioSTEAM thermo is set for the **entire process**. Any later module assuming a fresh thermo basis must call `set_thermo` again. |
| `DAP1` | `bst.Stream` | `DAP=600000 kg/hr` — placeholder DAP stream (not connected to anything by default). |
| `CSL1` | `bst.Stream` | `CSL=800000 kg/hr` — placeholder CSL stream. |
| `Rxn`, `ParallelRxn` | aliases | `tmo.reaction.Reaction`, `tmo.reaction.ParallelReaction`. |
| `MJ_to_kW` | `0.277777778` | 1 MJ/hr → kW. |
| `Scale` | `105820` | Reference throughput [kg/hr] for disc-mill cost correlation (Lynd 2017 Table S.2, citing Ramirez 2008). |
| `Cost` | `4700000` | Reference disc-mill purchase cost [USD] at `Scale`, CEPCI = 575.4 (year 2009). |

There is **no `__all__`**: anything imported from the module is public.
The reactor classes are normally imported by name (e.g.
`from cbp_reactor import Consolidated_Bioprocessing_Units`).

**Import duplication.** The module imports `biosteam as bst` and
`thermosteam as tmo` **three times**. Harmless (Python caches modules)
but reads as careless — flag in the final docs.

---

## 4. Classes and functions

### 4.1 `Disc_Mill_Lynd(bst.Unit)`

Mechanical size-reduction of corn stover prior to CBP fermentation —
replaces NREL's dilute-acid thermochemical pretreatment with a purely
mechanical step per Lynd 2017's "CBP" scenario.

#### `@cost(...)` decorator parameters

| Argument | Value | Source |
|---|---|---|
| metric | `'Flow rate'` (kg/hr) | Lynd 2017 Table S.2 |
| `cost` | `4_700_000` USD | Ramirez 2008 via Lynd 2017 |
| `CE` | `525.4` (year 2007) | Ramirez 2008 p. 95 (was 575.4; changed 2026-12-14) |
| `n` | `0.6` | Six-tenths rule, Seider 2016 (was 0.63; changed 2026-12-14) |
| `S` | `105_820` kg/hr | Ramirez 2008 |
| `kW` | `DISC_MILL_SPECIFIC_ENERGY_MJ_PER_KG × MJ_to_kW × Scale` | 0.5 MJ/kg (Hideno 2009 via Lynd 2017); it was 0.72 between 2026-12-18 and 2026-12-21, which no source supported. Since 2026-12-21 the charge is applied to **dry biomass**, not insoluble solids. The decorator never runs: the real charge is in `Consolidated_Bioprocessing._cost`. |
| `BM` | `1.0` | Ramirez's cost is already installed (was 1.56; changed 2026-12-14) |
| `lifetime` | `30` yr | — |

#### Class attributes

| Attr | Value | Meaning |
|---|---|---|
| `_N_ins` | `2` | feed + recycle |
| `_N_outs` | `2` | ground product + (unused) second outlet |
| `_ins_size_is_fixed` | `False` | allows the BatchBioreactor to feed it `self.ins` of unknown length |

#### Methods

##### `_run(self) -> None`

Treats `ins[0]` as feed and `ins[1:]` as recycle. Copies the **liquid
phase** of the feed onto `outs[0]` (`ground`). The second outlet
(`stream2 = self.outs[1]`) is reassigned but never given content —
effectively a no-op slot reserved for downstream connection.

**Edge cases / non-obvious.**

- Only the liquid phase (`stream1['l']`) is forwarded; vapour or solid
  phases in the feed are silently dropped. For cornstover (single liquid
  phase by convention) this is a no-op, but a multi-phase feed would
  lose mass.
- `recycle.copy()` is called but the copy is never used — a leftover from
  the original Cortes-Peña pattern that allowed for recycled fines.
- No energy balance — temperature and pressure pass through unchanged.

#### Usage example

`Disc_Mill_Lynd` is **not normally instantiated directly**. It is
attached as an auxiliary unit inside `Consolidated_Bioprocessing._init`.
Direct use:

```python
import biosteam as bst
from cbp_reactor import Disc_Mill_Lynd

feed = bst.Stream('feed', Cellulose=1000, Water=500, units='kg/hr')
mill = Disc_Mill_Lynd('U_mill', ins=feed)
mill.simulate()
```

---

### 4.2 `Consolidated_Bioprocessing(bst.BatchBioreactor)`

Subclass of BioSTEAM's `BatchBioreactor` implementing *C. thermocellum*
CBP — simultaneous lignocellulose solubilization + ethanol fermentation
in a single vessel.

#### Class-level design parameters

| Attr | Value | Source |
|---|---|---|
| `auxiliary_unit_names` | `('disc_mill',)` (effectively — see note) | BioSTEAM auxiliary registration |
| `V_wf` | `0.80` | Working volume fraction |
| `_N_ins` | `3` | mixed slurry + CSL + urea (was 4 with DAP; urea replaced DAP) |
| `_ins_size_is_fixed` | `False` | — |
| `days` | `6` | Batch residence time [days]; Lynd 2017 Table S.2 |
| `tau_0` | `24` | Cleaning + unloading [hr]; **REFERENCE PENDING** — 24 since 2026-12-21 (Hafi Wadgama, via Kay Glass); the previous 4 came from Humbird 2011 Table 9, which does not support 24. Drives the vessel count: 21 → 23. |
| `Vol` | `3785` | Max individual vessel volume [m³] (~1 000 000 gal); Lynd 2017 Case 4 spreadsheet, cost basis Humbird 2011 Area 300. The old 757 m³ had referenced the Humbird *pretreatment* vessel; corrected June 2026. |
| `Temp` | `55 + 273.15` | Operating temperature [K]; Kubis & Lynd 2023 (Fermentation Table E5; Aspen FERMCSL 55 °C). Changed 2026-12-14 from 60 °C (Balch 2017) — the discrepancy this table used to flag is resolved. |
| `_units` | dict | Display units for `Flow rate`, `Reactor volume`, `Batch duty`, `Reactor duty`, `Disc mill dry solids`, `Disc mill insoluble solids`, `Disc mill power` |

**Note on `auxiliary_unit_names`.** Written as a single-string literal
(`'disc_mill'`) rather than the tuple `('disc_mill',)`. Python treats it
as the iterable `('d','i','s','c','_','m','i','l','l')`. BioSTEAM's
auxiliary registration code only checks for the name string match via
`self.auxiliary(...)`, so this works in practice but is fragile. Flag for
correction in the final docs.

#### `_init(self, tau=days*24, N=None, V=Vol, T=Temp, P=101325, Nmin=2, Nmax=36, loss=None) -> None`

BioSTEAM `_init` (not `__init__`) hook — called by `bst.Unit.__init__`.

| Param | Type | Default | Meaning |
|---|---|---|---|
| `tau` | `float` | `144 hr` (6 days) | Residence time |
| `N` | `int | None` | `None` | Number of vessels; `None` ⇒ BioSTEAM auto-sizes |
| `V` | `float` | `757 m³` | Max vessel volume |
| `T` | `float` | `333.15 K` | Operating temperature |
| `P` | `float` | `101325 Pa` | Operating pressure |
| `Nmin`, `Nmax` | `int` | `2`, `36` | Min/max vessel count |
| `loss` | unused | `None` | Reserved — silently ignored |

**Side effects.**

1. Calls `super()._init(tau, N, V, T, P, Nmin, Nmax)` (BioSTEAM
   `BatchBioreactor` _init).
2. Sets `self.P = P` (redundant; `super()._init` already does this).
3. Registers the disc-mill as auxiliary:
   `self.disc_mill = self.auxiliary('disc_mill', Disc_Mill_Lynd, ins=self.ins)` —
   making the mill's capex appear in `R337.cost_items` and its utilities
   roll up into the reactor's heat utilities.
4. Builds three `ParallelRxn` blocks and one optional `Rxn`:
   - `self.loss` — 3 % contamination loss converting all C5/C6 sugars to
     lactic acid (Humbird 2011 Table 20 + Cortes-Peña 2020).
   - `self.solubilization` — 16 reactions: primary Glucan/Xylan/Arabinan
     → Glucose/Xylose/Arabinose (X=0.88 each, Lynd 2017) plus minor
     degradation products (Humbird 2011 Table 20).
   - `self.fermentation` — 10 reactions: Glucose → 2 Ethanol +
     2 CO₂ (X=0.882) and Xylose → Ethanol (X=0.85), plus
     biomass growth (Z. mobilis placeholder stoichiometry from
     Humbird 2011 Table 14, flagged in comments as
     "⚠️ placeholder pending C. thermocellum-specific data") and glycerol /
     succinate / xylitol byproducts.
   - `self.CSL_to_constituents` — if `'CSL'` is in the chemicals package,
     decomposes 50 % of CSL into 0.5 H₂O + 0.25 LacticAcid +
     0.25 Protein (basis: mass, converted to mol). Otherwise `None`.

**Conversion values to memorize for downstream uncertainty work.**

| Reaction | X | Source |
|---|---|---|
| Glucan + H₂O → Glucose | 0.88 | Lynd 2017 Table S.2 |
| Xylan + H₂O → Xylose | 0.88 | Lynd 2017 Table S.2 |
| Arabinan + H₂O → Arabinose | 0.88 | Lynd 2017 Table S.2 |
| Glucose → 2 Ethanol + 2 CO₂ | 0.882 | Lynd 2017 Table S.2 |
| 3 Xylose → 5 Ethanol + 5 CO₂ | 0.85 | Lynd 2017 Table S.2 |
| Sucrose → HMF + Glucose | 1.000 | Humbird 2011 Table 20 |
| Acetate → AceticAcid | 1.000 | Humbird 2011 Table 20 |
| All 6 contamination losses | 0.030 | Humbird 2011 Table 20 |

These conversion values are exactly what `gsa_saf.py` perturbs by ±10 %
in its Morris/LHS screens via
`Construct_Model_At_Scales_SAF` → `F.unit.R337.fermentation` / `.solubilization`.

##### `_run(self) -> None`

Per-iteration mass balance.

1. `self.disc_mill._run()` — fire the auxiliary's `_run` first to push
   ground feed to the reactor.
2. Read all `self.ins`, route to two outlets (`vent`, `effluent`).
3. Set `vent.phase = 'g'`; both outlets get `self.P`, `self.T`.
4. `effluent.mix_from(feeds, energy_balance=False)` — combine all inlets
   with no T re-equilibration (BioSTEAM convention for reactors with
   externally-set T).
5. Apply reactions **in order**: `solubilization → loss → fermentation`.
   Sequential application is significant: solubilization happens before
   loss, so contamination losses operate on the fermentable sugar pool
   that solubilization just produced.
6. `effluent.empty_negative_flows()` — defensive cleanup of any
   numerically-negative trace components.
7. If `self.CSL_to_constituents` is registered, apply it.
8. `vent.empty()` then `vent.receive_vent(effluent, energy_balance=False)` —
   strips light gases (CO₂, O₂) from the effluent into the vent stream.

**Edge cases / non-obvious behaviour.**

- Reaction order matters: changing it changes the carbon split.
- `energy_balance=False` in both `mix_from` and `receive_vent` means
  reactor temperature is **assumed isothermal** at `T = 333.15 K`. Heat
  duty is computed elsewhere by `BatchBioreactor._design`.
- `empty_negative_flows` masks small numerical issues but can hide
  stoichiometry bugs if reactions are mis-typed — be cautious when
  debugging.

##### `_design(self) -> None`

Sets `Design['Flow rate'] = self._outs.liq.F_mol` (mol/hr), then calls
`super()._design()`. The parent `BatchBioreactor._design` performs:

- Total volume = `flow_rate × tau / V_wf`
- `N_reactors = ceil(total_volume / Vol)`
- Heat duties for batch + reactor

##### `_cost(self) -> None`

Pure pass-through to `super()._cost()` — `BatchBioreactor._cost` handles
vessel cost via standard cost correlations.

#### Usage example

Normally instantiated via `Consolidated_Bioprocessing_Units` (see
below). Direct use:

```python
import biosteam as bst
from cbp_reactor import Consolidated_Bioprocessing

bst.settings.set_thermo(chemicals)  # already done at import
R337 = Consolidated_Bioprocessing(
    'R337',
    ins=(feed_stream, recycle, CSL_stream, DAP_stream),
    outs=('vent', 'beer'),
    T=333.15, P=101325,
)
R337.simulate()
print(R337.results())
```

---

### 4.3 `Consolidated_Bioprocessing_Units(Consolidated_Bioprocessing)`

**This subclass carries no `@cost` decorator of its own.** It had one until
2026-12-14, when it was removed because it duplicated the disc-mill cost already
charged by `Consolidated_Bioprocessing._cost`. The table below records what the
removed decorator used to carry, for history only — none of it is live.

#### `@cost(...)` decorator parameters — REMOVED 2026-12-14, history only

| Argument | Value | Notes |
|---|---|---|
| metric | `'Flow rate'`, name `'Disc Mill'` | removed 2026-12-14 |
| units | `'m3/hr'` | removed 2026-12-14 (was rescaled from kg/hr by ~1222 kg/m³ slurry density) |
| `cost` | `4_700_000` | removed 2026-12-14 |
| `CE` | `575.4` | removed 2026-12-14 |
| `n` | `0.63` | removed 2026-12-14 |
| `S` | `105820 / 1222` | removed 2026-12-14 (reference throughput in m³/hr) |
| `kW` | `0.5 × MJ_to_kW × Scale / 1222` | removed 2026-12-14 |
| `BM` | `1.56` | removed 2026-12-14 |
| `lifetime` | `30` | removed 2026-12-14 |

#### Methods

`_run`, `_design` and `_cost` all just call `super().*`. `_cost` does **not**
call `self._decorated_cost()` — there is no decorator left to materialize
(`cbp_reactor.py:841-844`); it only calls `super()._cost()`, which is where the
disc-mill capital and power are set.

**Edge cases / non-obvious behaviour.**

- The double-accounting risk this section used to warn about was real and was
  resolved on 2026-12-14 by deleting the decorator. There is now a single source
  of truth: `Consolidated_Bioprocessing._cost`. The `Disc_Mill_Lynd` auxiliary
  registered in `_init` still carries a `@cost` decorator, but BioSTEAM 2.44.3
  never runs an auxiliary unit's own `_design`/`_cost`, so it contributes nothing.
- Unit IDs follow the BioSTEAM convention `R337` (used everywhere in
  GSA/biorefinery code: `F.unit.R337`, `F.stream.cornstover` → `R337.ins`).

#### Usage example

This is the class actually instantiated by the biorefinery template:

```python
import biosteam as bst
from cbp_reactor import Consolidated_Bioprocessing_Units

R337 = Consolidated_Bioprocessing_Units(
    'R337',
    ins=(disc_mill_feed, recycle, CSL_in, DAP_in),
    outs=('vent', 'beer'),
)
R337.simulate()
print(R337.cost_items)   # 'Disc Mill' now visible as a line item
```

---

## 5. Inter-class relationships

```
Disc_Mill_Lynd  (bst.Unit, @cost-decorated)
        │
        │ used as auxiliary unit
        ▼
Consolidated_Bioprocessing  (bst.BatchBioreactor)
        │ self.disc_mill = self.auxiliary('disc_mill', Disc_Mill_Lynd, ins=self.ins)
        │
        │ adds @cost decorator → exposes Disc Mill as separate line item
        ▼
Consolidated_Bioprocessing_Units   ← imported and instantiated as F.unit.R337
```

`R337` is referenced **everywhere** downstream:

- `CBP_Modified_Biorefinery.Build_Flowsheet()` instantiates the chain.
- `cbp_etj_biorefinery_*.py` does not touch `R337` directly but inherits
  it via `Build_Flowsheet`.
- `gsa_saf.Construct_Model_At_Scales_SAF` perturbs
  `F.unit.R337.fermentation` and `.solubilization` as ±10 % Triangle
  parameters, and registers `_normalize_conversions` as a
  `pre-_run` specification on `R337`.

---

## 6. Edge cases / gotchas to highlight in final docs

1. **Set-thermo side effect at import.** Importing `cbp_reactor` calls
   `bst.settings.set_thermo(chemicals)` — every script that imports it
   inherits this thermo. Re-importing or re-running in the same kernel
   will not reset it.
2. **Triple-import of `bst` and `tmo`.** Harmless but reads as careless.
3. **`auxiliary_unit_names = ('disc_mill')` is a string, not a tuple.**
   Works only because BioSTEAM iterates character-by-character without
   strict membership checks. Fragile — write `('disc_mill',)`.
4. **`Temp = 60 + 273.15` (333.15 K)** in code; **docstring says 55 °C**
   (328.15 K). The 60 °C value is cited as Balch 2017 but the
   surrounding doc cites Lynd 2017 Table S.2 (which is 55 °C).
   Either change the constant or correct the docstring — this is a
   factual scientific discrepancy, not a stylistic one.
5. **`loss=None` parameter to `_init` is unused.** If you remove it,
   make sure no external caller passes `loss=...`.
6. **Reaction order in `_run` (`solubilization → loss → fermentation`)**
   is load-bearing: contamination losses operate on the fermentable
   sugars that solubilization just produced. Reordering changes mass
   balance.
7. **`Disc_Mill_Lynd._run` drops vapour/solid phases** — only the liquid
   phase is forwarded. Safe for the cornstover slurry but would silently
   lose mass on a multi-phase feed.
8. **Z. mobilis placeholder biomass stoichiometry** in `fermentation` —
   flagged in comments. Pending real *C. thermocellum* data.
9. **Disc-mill double-accounting risk** between the `@cost` decorator
   on `Consolidated_Bioprocessing_Units` and the `self.auxiliary(...)`
   call inside `Consolidated_Bioprocessing._init`. Pick one source of
   truth before refactoring cost code.
10. **`DAP1` and `CSL1` module-level placeholder streams** (600 000 and
    800 000 kg/hr) are gigantic relative to realistic flow rates. They
    are not used by the reactor itself — but if a script imports
    `cbp_reactor` and then later refers to `DAP1`/`CSL1` thinking they
    are real, mass balances will blow up. They appear to be vestigial.
