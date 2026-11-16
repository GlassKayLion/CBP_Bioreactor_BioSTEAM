# Handoff — biogas gas turbine, CBP-ETJ corn stover (Scenario II)

**Compiled 2026-10-19 17:02 UTC** · for an agent picking up the turbine work
· author: previous Claude session, for Kay Glass (kmg6685@psu.edu)

---

## 0. Verdict first

The turbine's 7% thermal efficiency is **not** a thermodynamics problem, not a
parameter problem, and not a missing unit operation. It is an **electrical
accounting artifact** in BioSTEAM's compressor/turbine classes, and it is
located exactly:

| | | |
|---|---|---|
| `Turbine._set_power` | `biosteam/units/turbine.py:142-144` | multiplies shaft work by `self._efficiency` |
| `Turbine._init` | `biosteam/units/turbine.py:87` | `self.efficiency = 0.65 if efficiency is None else efficiency` |
| `Compressor._set_power` | `biosteam/units/compressor.py:231-232` | `self.power_utility(power / driver_efficiency)` |
| `Screw` cost algorithm | `biosteam/units/compressor.py:88-100` | `'Electric motor': 0.80`, and it is the type selected |

`biogas_gas_turbine.py` never passes `efficiency=`, `driver=`,
`driver_efficiency=` or `compressor_type=` (verified by grep — none of those
keywords appear anywhere in the file). So **every one of those derates is a
silent library default.**

The compounded distortion is exactly `1 / (0.65 × 0.80) = 1.9231`, and the
measured ratio of reported back-work to shaft back-work is **1.9231**. Four
significant figures, closed form. This is not an inference.

**On a shaft-work basis the machine produces 10,963 kW net, 38.6% of LHV** —
precisely where a simple-cycle machine at pressure ratio 15.4 and TIT 1427 °C
belongs. The model reports **−1,980 kW, 7.0%**.

---

## 1. Hard constraint — read before editing anything

`biogas_gas_turbine.py` lives in
`Poplar/scenario_ii_implementation/` and is **SHARED with the Poplar
feedstock case. Do not edit it.** Kay's standing project convention is that
shared modules are not modified; you create a Cornstover-local module
instead. The other files under this rule are `clean_steam_generator.py`,
`pasteurization_steam_heater.py`, `feedwater_preheater.py`,
`steam_recovery_compressor.py`, `cellulosic_tea_etj.py`, and
`biogas_boiler_turbine_split.py`.

Also standing, and non-negotiable:

> **EVERY model parameter must have clear provenance from a reference.** If a
> parameter has no reference, do NOT fill it with engineering judgement or a
> textbook default — tell Kay it is missing and find a reference together.
> Flag any unsourced parameter as soon as it is encountered.

> References must be **adequate quality**: a textbook or a high-impact
> peer-reviewed journal. Lecture notes, course handouts, aggregator
> "overview" pages, and low-impact journals are **not** acceptable.

This directly governs the fix: the generator efficiency you will need is
currently `0.65` **by library default, with no citation at all**. Do not
replace it with a number you picked. See §6.

Two more of Kay's standing rules that bear on this work: never fix or set a
random seed in Monte Carlo / UA runs, and never assert a finding from print
statements or log output alone — read the source into context and verify
there. Everything in this document was verified that way; the code excerpts
below are quoted from the files, and every number is from a run whose script
is named in §8.

---

## 2. Architecture as built

`build_biogas_gas_turbine()` — `biogas_gas_turbine.py:231-319`. A three-unit
open Brayton cycle, built and simulated eagerly inside the builder (each unit
gets its own `.simulate()` call at `:291, :292, :299, :305`):

```
biogas ──> {ID}_FuelComp  ─┐
          (IsentropicCompressor, P=15.4 atm, eta=0.88)
                            ├──> {ID}_Combustor ──> {ID}_Expander ──> exhaust
air    ──> {ID}_AirComp   ─┘    (BiogasCombustor,    (IsentropicTurbine,
          (IsentropicCompressor, adiabatic CH4+2O2)   P=1 atm, eta=0.90)
           P=15.4 atm, eta=0.88)
```

**Air sizing** — `:273-276`. Air is derived from fuel stoichiometry, not from
a compressor swallowing capacity:

```python
CH4_mol = fuel_gas.imol['CH4']
O2_stoich = 2.0 * CH4_mol
O2_supplied = O2_stoich * excess_air_ratio
N2_supplied = O2_supplied * (AIR_N2_MOL_FRAC / AIR_O2_MOL_FRAC)
```

The air stream (`:278-281`) is O2 + N2 only — no argon, no humidity — at
298.15 K and 101325 Pa.

**Combustor** — `BiogasCombustor`, `:193-228`. A custom `bst.Unit`, 2-in
1-out, whose `_run` is two lines:

```python
def _run(self):
    fuel, air = self.ins
    flue = self.outs[0]
    flue.mix_from([fuel, air])
    self.reaction.adiabatic_reaction(flue)
```

Reaction set in `_init` (`:214-218`): `CH4 + 2O2 -> CO2 + 2H2O`, `X=1.0`,
reactant `CH4`. CO2 already in the biogas and any trace H2S pass through
inert. **The combustor has no pressure drop** — the expander inlet sits at the
full 15.4 atm. Real GT combustors lose 3-5%; this is a known second-order
omission, not the bug.

**Net power** — `:307-311`:

```python
net_power_kW = (turbine.power_utility.rate
                + air_compressor.power_utility.rate
                + fuel_compressor.power_utility.rate)
```

Sign convention: expansion negative, so a healthy machine returns a negative
`net_power_kW` (net export). The module's own `__main__` block asserts this at
`:387`.

**Where it is consumed.** Called from
`Cornstover/Pellet/scenario_ii_integration_driver_cornstover.py:309`, inside
`_apply_tier_a_task4_biogas_split_turbine`. `net_power_kW` goes into a report
dict only (`:329`) — but the **units themselves join the system** via
`task4_new_units` (`:370-380`), routed through
`resimulate_pellet_system_with_added_units`. So each unit's `power_utility`
*is* summed into `tea.units` and **does** reach the MESP. Fixing the derates
will move the MESP; it is not a display-only change.

The driver feeds the turbine a cleaned CH4/CO2-only stream
(`T6_BiogasTurbine_cleaned_fuel`, `:301-306`) because the raw biogas carries
trace broth organics that break this code path. The unfiltered 61% boiler
fraction is unaffected.

---

## 3. Parameter provenance

`biogas_gas_turbine.py:183-190`, verbatim:

```python
PRESSURE_RATIO = 15.4
EXCESS_AIR_RATIO = 2.0
ISENTROPIC_EFFICIENCY_TURBINE = 0.90
ISENTROPIC_EFFICIENCY_COMPRESSOR = 0.88
AMBIENT_P_PA = 101325.0
AMBIENT_T_K = 298.15
AIR_O2_MOL_FRAC = 0.21
AIR_N2_MOL_FRAC = 0.79
```

| parameter | value | source | status |
|---|---|---|---|
| `PRESSURE_RATIO` | 15.4 | Kubis et al. 2023, ESI App. A.3 Table 3, "Compressor Pressure Ratio" | sourced |
| `ISENTROPIC_EFFICIENCY_TURBINE` | 0.90 | Kubis ESI App. A.3 Table 3, "Turbine Isentropic Efficiency" | sourced |
| `ISENTROPIC_EFFICIENCY_COMPRESSOR` | 0.88 | Kubis ESI App. A.3 Table 3, "Compressor Isentropic Efficiency" | sourced |
| `EXCESS_AIR_RATIO` | 2.0 | **Lefebvre & Ballal, *Gas Turbine Combustion*, 3rd ed., §1.3 p.8** | **sourced 2026-10-19** |
| `AMBIENT_P_PA` / `AMBIENT_T_K` | 101325 / 298.15 | standard atmosphere / standard condition | convention |
| `AIR_O2_MOL_FRAC` / `AIR_N2_MOL_FRAC` | 0.21 / 0.79 | dry-air composition; Lefebvre & Ballal §2.14 p.70 | convention |
| generator efficiency | **0.65** | **none — BioSTEAM default, never set by this module** | **UNSOURCED, blocks the fix** |
| motor efficiency (×2) | **0.80** | **none — BioSTEAM `Screw` table default** | **UNSOURCED, and physically wrong here** |
| compressor type | **`Screw`** | **none — auto-selected on psig** | **UNSOURCED, see §5** |

### `EXCESS_AIR_RATIO` was closed out on 2026-10-19

This parameter was previously the module's own undocumented assumption — its
docstring (`:105-124`) says so outright. It is now textbook-validated.
Lefebvre & Ballal 3rd ed. §1.3 p.8:

> "the overall chamber air/fuel ratio must normally be around 30–40"

Stoichiometric AFR for methane is 17.34, computed from the book's own 23 wt%
O₂ figure (§2.14 p.70). So AFR 30–40 → **λ = 1.73 to 2.31**. The model's 2.0
sits inside that band, not at an edge. The AFR method was cross-checked
against the book's own worked example: it reproduces AFR 14.88 for C₁₂H₂₄
against the book's 14.79, a 0.6% agreement.

Kay rejected three earlier candidate sources for this value — a Martinez 2011
paper (not high-impact), a ScienceDirect topic-overview page (aggregator), and
the NETL handbook (lecture-note grade). Do not re-propose those. The
`parameters_provenance.csv` row for `EXCESS_AIR_RATIO` was updated to
`LITERATURE` / Lefebvre & Ballal p.8 the same day; it is no longer one of the
open items.

---

## 4. The root cause, measured

Script: `turb_diag.py` (§8). biosteam 2.44.3, 7,896 kg/hr biogas at 48.92
mol% CH₄, LHV in 28,385 kW.

### 4a. Energy conservation across each machine

`dH` is the enthalpy change the unit imposes on its own stream — pure
thermodynamics, straight from `_run`. `power_utility.rate` is what the TEA
sees, set in `_design` via `_set_power`.

| machine | shaft work (stream `dH`) | reported | reported / shaft |
|---|---|---|---|
| fuel compressor | 753.3 kW | 941.6 kW | **1.2500** |
| air compressor | 7,822.9 kW | 9,778.6 kW | **1.2500** |
| expander | −19,539.0 kW | −12,700.4 kW | **0.6500** |

1.2500 is exactly `1/0.80`. 0.6500 is exactly the `Turbine` default
`efficiency`. `design_results` confirms it directly:

```
fuel/air compressor : Type 'Screw' · Driver 'Electric motor' · Driver efficiency 0.8
expander            : Motor efficiency 0.65
```

### 4b. What that does to the cycle

| | shaft basis | as reported |
|---|---|---|
| turbine work out | 19,539 kW | 12,700 kW |
| compressor work in | 8,576 kW | 10,720 kW |
| **net** | **10,963 kW** | **−1,980 kW** |
| **% of LHV** | **38.6%** | **7.0%** |
| back-work ratio | **0.439** | 0.844 |

A textbook simple-cycle back-work ratio is 0.40–0.60. The shaft value of
0.439 is squarely inside it; the reported 0.844 is not physical for any gas
turbine. And `0.439 / (0.65 × 0.80) = 0.8442` against a measured 0.844.

### 4c. The sign flip — independent confirmation

`sweep_shaft.py` sweeps λ and reports both bases:

| λ | TIT °C | exhaust °C | comp shaft | turb shaft | **NET SHAFT** | **η_shaft** | BWR | reported | η_reported |
|---|---|---|---|---|---|---|---|---|---|
| 1.5 | 1674.3 | 906.5 | 6,620 | 17,542 | **10,921** | **38.5%** | 0.377 | −3,127 | 11.0% |
| 1.8 | 1513.1 | 792.7 | 7,794 | 18,757 | **10,963** | **38.6%** | 0.416 | −2,450 | 8.6% |
| **2.0** | **1427.0** | **732.8** | **8,576** | **19,539** | **10,963** | **38.6%** | 0.439 | **−1,980** | **7.0%** |
| 2.2 | 1353.6 | 682.2 | 9,358 | 20,304 | **10,945** | **38.6%** | 0.461 | −1,499 | 5.3% |
| 2.5 | 1261.6 | 619.5 | 10,532 | 21,427 | **10,895** | **38.4%** | 0.492 | −763 | 2.7% |
| 3.0 | 1142.9 | 539.7 | 12,488 | 23,251 | **10,763** | **37.9%** | 0.537 | **+496** | 1.7% |
| 3.5 | 1053.6 | 480.5 | 14,443 | 25,035 | **10,592** | **37.3%** | 0.577 | +1,781 | 6.3% |

Net shaft work is **flat to within 3.5% across the whole range** — exactly
what theory predicts, since at fixed pressure ratio and fixed fuel, extra air
buys proportionally more expansion work than it costs in compression. The
reported figure meanwhile falls from 11.0% to 1.7%, **changes sign at λ=3.0**
(the machine apparently becoming a net power *consumer*), then rises again.
A monotonic physical input producing a non-monotonic, sign-flipping output is
an accounting artifact. No thermodynamic mechanism does that.

---

## 5. Two further defects found on the way — both CAPEX, both real

Surfaced as warnings during the diagnostic run. Independent of the power bug.

**5a. The air compressor is costed as a screw compressor, 17× out of
bounds.** Type selection (`compressor.py:205-212`) keys only on discharge
pressure: `psig = (P − 101325) × 14.6959 / 101325` = 211.6 psig for 15.4 atm,
which is under `Screw`'s `psig_max=400`, so `Screw` wins on dict order. The
run emits:

```
CostWarning: <IsentropicCompressor: DX_AirComp> power (1.311e+04 hp) is out
of bounds (10 to 750 hp) for cost correlation
```

13,110 hp against a correlation valid to 750 hp. The cost is being
extrapolated **17.5× past its upper bound**. A gas-turbine air compressor is
axial in reality; BioSTEAM has no axial type, and the nearest (`Centrifugal`)
defaults to a **steam-turbine** driver at efficiency 0.65 — which would make
the power bug *worse* if someone switches type without also setting `driver`
explicitly. Whoever fixes this must set type, driver and efficiency together
or the change will backfire.

Also: `Compressors in parallel = 2` for the air compressor (34,900 acfm
against a 20,000 acfm upper bound), so the cost is split across two units.
That part is working as designed.

**5b. The turbine has no bare-module factor.**

```
RuntimeWarning: the purchase cost item, 'Turbines(s)', has no defined
bare-module factor in the 'IsentropicTurbine.F_BM' dictionary; bare-module
factor now has a default value of 1
```

`F_BM = 1` means installed cost equals purchase cost — no installation,
piping, instrumentation or foundations. Every other unit in the model carries
a bare-module factor. This understates turbine installed capital. Note the
project has a `capex_installation_factor_fix.py` module (referenced at
`scenario_ii_integration_driver_cornstover.py:57`) — check whether it already
covers this before writing anything new.

---

## 6. The task

### 6a. What to fix

The three machines in a gas turbine sit on **one shaft**. The compressor is
not driven by a 0.80-efficient electric motor, and the expander does not feed
a 0.65-efficient generator with the compressors hanging off a separate
electrical bus. The correct accounting is:

```
net_shaft      = turbine_shaft − compressor_shaft        (both on dH)
net_electrical = net_shaft × η_generator                 (ONE generator, on the NET)
```

Not `turbine_shaft × 0.65 − compressor_shaft / 0.80`, which is what the model
does today.

### 6b. How to fix it, given the do-not-edit constraint

Create a **Cornstover-local** module —
`Cornstover/Pellet/biogas_gas_turbine_cornstover.py` is the natural name and
matches the convention used for `steam_generating_condenser_cornstover.py`
and `recovered_steam_train_cornstover.py`. Import the shared module's
constants and `BiogasCombustor` rather than duplicating them, so the
provenance chain stays single-sourced, and wrap or re-implement the builder.

Either of two mechanisms works; both are supported by the library as read:

1. **Pass the parameters explicitly at construction.** `IsentropicTurbine`
   accepts `efficiency=` (`turbine.py:77-78`) and `IsentropicCompressor`
   accepts `driver=` and `driver_efficiency=` (`compressor.py:130-131`).

   **Mind the algebra here — this is a trap.** The TEA sums *per-unit*
   `power_utility` values, but the generator physically sees only the *net*
   shaft work. You want `net_elec = (W_t − W_c) · η_gen`, and per-unit you get
   `W_t·a − W_c·b`. These agree **only if `a = b = η_gen`**.

   So set the turbine's `efficiency = η_gen` **and** each compressor's
   `driver_efficiency = 1/η_gen` (since `_set_power` *divides*: reported =
   `W_c / (1/η_gen) = W_c·η_gen`). A `driver_efficiency` above 1.0 looks
   strange and needs a comment saying it is a shaft-coupling device, not a
   claim about a motor.

   The tempting shortcut — turbine `efficiency = η_gen`, compressors
   `driver_efficiency = 1.0` — is **not** equivalent; it derates the turbine's
   *gross* work and so over-penalizes. At η_gen = 0.97 it gives
   `19,539·0.97 − 8,576 = 10,377 kW` against the correct
   `(19,539 − 8,576)·0.97 = 10,634 kW`, i.e. **2.4% low**. That is small
   enough to accept *if you document it*, and not small enough to accept
   silently.
2. **Subclass and override `_set_power`.** More explicit about intent, more
   code to maintain. Only worth it if (1) turns out to interact badly with the
   cost correlations, which use `power_utility.get_property('consumption',
   'hp')` at `compressor.py:267` — note that changing driver efficiency to
   1.0 *will* change the costed horsepower and therefore the CAPEX. Check that
   this is what you want; arguably the cost correlation should see the real
   motor-free shaft power anyway, but say so explicitly rather than letting it
   happen silently.

Mechanism (1) is recommended. Whichever you choose, leave a comment naming
`turbine.py:142-144` and `compressor.py:231-232` so the next reader knows what
is being overridden and why.

### 6c. The parameter you must source first — do not guess

**You need a generator efficiency, and you may not invent one.** The current
0.65 has no citation; neither does 0.80. Under Kay's standing rule you must
find a reference before writing a number, and tell her if you cannot.

Search order:

1. **Kubis et al. 2023, ESI Appendix A.3, Table 3.** This table already
   supplied the pressure ratio and both isentropic efficiencies. Check it for
   a generator, mechanical, or electrical efficiency row — if it is there,
   that is the right source and the parameter is closed.
2. **A gas-turbine textbook.** Saravanamuttoo, Rogers & Cohen, *Gas Turbine
   Theory* is the standard reference and satisfies the quality rule. Lefebvre
   & Ballal is a *combustion* text and will not have generator efficiencies.
3. If neither has it, **stop and tell Kay.** Do not substitute.

Note also that the 0.80 motor efficiency should not be "corrected" to a
better motor efficiency — the point is that **there is no motor**. Setting it
to 1.0 is a statement that the compressor's reported power is shaft power, not
a claim about any motor, and the comment should say exactly that.

### 6d. What the fix will and will not achieve — be honest about this

Expected result: net shaft 10,963 kW × a generator efficiency in the
plausible 0.95–0.98 range → **roughly 10,400–10,750 kW electrical, 36.7–37.9%
of LHV**.

Kubis's reference is **8,830 kW, 31.1%**. So the corrected model **overshoots
Kubis by about 18–22%** — it does not land on it. Do not tune λ or anything
else to close that gap; λ is now textbook-sourced and, per §4c, moving it
barely changes net shaft power anyway. Candidate explanations for the residual
worth *investigating but not fitting*: the missing combustor pressure drop
(3-5% in reality, zero here), inlet and exhaust duct losses, mechanical and
gearbox losses, and whatever basis Kubis used for his own 8,830 kW.

Kay's explicit standing heuristic applies here, and it is the right frame:

> "if it is within ± 5-10% I'd say its fine. Remember that these TEA's have an
> assumed uncertainty of ±30% anyway, so if you cannot get it to match due to
> a limitation of the code, its fine. What I need to know on all of these
> items is if they are the result of the code working as intended, or if there
> are any hallucinations causing issues. If each step is doing what it should
> be doing, and the results are different, that is science."

An 18-22% overshoot sits inside ±30%. The 7% figure did not, and was a bug.
Report the corrected number against Kubis and stop; do not fit.

### 6e. Secondary, and genuinely optional

λ=2.0 gives TIT 1427 °C. The module's own docstring (`:112-120`) frets that
this exceeds the ~900-1400 °C ceiling it had previously claimed, and flags it
for Kay's judgment. §4c shows λ=2.5 gives TIT 1262 °C and a much more typical
620 °C exhaust at a cost of only 0.6% in net shaft work (10,963 → 10,895 kW).
So **retuning λ for TIT realism is nearly free in power terms** — but 2.0 is
now textbook-sourced and 2.5 would not be, so changing it would *remove*
provenance. Leave it at 2.0 unless Kay asks, and if she does, source the new
value first.

---

## 7. Hypotheses ruled out — do not re-investigate these

Each cost real time this session. They are closed.

**`EXCESS_AIR_RATIO` is not the cause.** The sweep in §4c covers λ = 1.5 to
3.5. No value brings reported efficiency anywhere near 31%; the best is 11.0%
at λ=1.5, and that λ implies a 1674 °C TIT no machine survives. Net shaft work
is flat, so λ cannot be the lever.

**The expander's isentropic efficiency is correctly applied.** Measured
directly: actual expansion ΔT = 694.19 K; re-run at `eta=1.0` gives ΔT =
776.00 K. Implied η = 694.19/776.00 = **0.8946** against the 0.90 set. The
0.5% residual is real-gas cp(T) curvature. `_run` at `turbine.py:196-210`
applies `dH_actual = dH_isentropic * self.eta` to the *stream*, which is why
the thermodynamics is right while the *reported power* is not — the derate
lives in `_design`, not `_run`. These are separate code paths. That
distinction is the whole bug.

**The combustion balance is sound.** Flue gas 2,686 kmol/hr, independently
hand-reproduced from 260.35 kmol/hr fuel + 2,425.7 kmol/hr air to the kmol.
Adiabatic flame temperature responds correctly to λ across the sweep.

**Missing exhaust recuperation is NOT the explanation.** This was the leading
hypothesis for about an hour and it is wrong — recorded here so nobody
re-derives it. The exhaust does leave at 733 °C and is rejected, and Kubis's
Scenario II text does say *"Recovering heat from turbine exhaust enables a
larger fraction of biogas... to be routed towards the turbine"*. But at 38.6%
shaft efficiency the simple cycle already clears Kubis's 31.1% without any
recuperation, so recuperation is not needed to explain the gap. Rejecting a
733 °C exhaust is *normal* for a simple-cycle machine. Kubis's sentence is
about biogas **allocation** between boiler and turbine, not about the
turbine's own efficiency. Reading it as a recuperator is a misreading.

---

## 8. Reproduction

Both scripts are in the session scratchpad and are self-contained; neither
touches Kay's files. They need `biogas_gas_turbine.py` importable.

```
/tmp/claude-0/-home-claude/4e8bd8cb-c114-58a8-889c-873d3d2c661e/scratchpad/turb/turb_diag.py
/tmp/claude-0/-home-claude/4e8bd8cb-c114-58a8-889c-873d3d2c661e/scratchpad/turb/sweep_shaft.py
```

Run against biosteam **2.44.3** (production; the container venv used was
`scratchpad/venv_bst`). Kay's own environment is conda `py39` on her Mac.
**2.53.11 is also installed in the container (`scratchpad/v253`) — do not
validate against it**, several of these defaults changed upstream and you will
get different numbers than production.

The fuel stream is reconstructed as 7,896 kg/hr at 48.92 mol% CH₄ to match the
live Tier A run; the driver builds the real one at
`scenario_ii_integration_driver_cornstover.py:301-306`. The LHV denominator
used for every efficiency in this document is CH₄ at 802.3 MJ/kmol — a
**diagnostic choice made for this analysis, not a model parameter**, and it
needs its own citation if any of these efficiencies go into the dissertation.

The test that matters, and the one to re-run after the fix: **`dH` across each
unit must equal that unit's reported power.** If the ratios are not 1.0000,
the accounting is still wrong.

---

## 9. State of the wider model, for context

The turbine is the last open item of a larger validation pass. Current MESP is
**$1.4796/gal, +10.4% against Kubis's $1.34**, after the steam-generating
condenser and recovered-steam train closed roughly half the original gap.
The turbine's power credit flows into that MESP through `tea.units`, so fixing
it will move the number — most likely *downward*, since the plant currently
books the turbine as a near-break-even unit instead of a ~10 MW exporter.

Other known-open items, none of which touch the turbine:

- `ProcessWaterCenter` double-counts facility makeup water, ~$338k/yr. A
  BioSTEAM 2.44.3 bug, fixed upstream in 2.52.
- A misleading `NG makeup ACTUAL ... 0.0 kg/hr` log line, measured before
  Tier A/B apply. Cosmetic, needs relocating.
- 8 flagged rows in `parameters_provenance.csv`. `EXCESS_AIR_RATIO` was one of
  them and is now closed; the remaining 7 are documented in
  `PARAMETERS_PROVENANCE_README.md` §"The 8 that need attention". None moves a
  result.
- The 2024 cost-year config (`saf_config_b_2024_kubis_wwt_pellet.py`) has not
  been run.

Also worth knowing: the 84.9M kJ/hr condenser-duty reference figure is from
**Lynd et al. 2017**, not Kubis — Kubis discloses no condenser duty for his
revised column. The constant was renamed `_LYND2017_REFERENCE_...` on
2026-10-19. Do not reintroduce it as a Kubis validation gap.
