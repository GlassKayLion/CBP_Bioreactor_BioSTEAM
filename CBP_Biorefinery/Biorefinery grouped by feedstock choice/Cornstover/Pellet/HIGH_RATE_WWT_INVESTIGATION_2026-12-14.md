# High-rate WWT + `bd_fix` — investigation status

**Prepared:** Mon Dec 14, 2026, 1:28 PM EST
**Status:** read-only investigation. No scripts written, nothing in the repo changed. **Paused** by Kay to finish other investigations first.
**Inputs:** `BD_FIX_HANDOFF.md`, `bd_fix.py` (from the lab), Kay's repo `CBP_Biorefinery`, installed BioSTEAM 2.44.3 (`venv39`).

---

## Questions asked

- **a)** How hard is it to switch the model to BioSTEAM's high-rate wastewater treatment (WWT)?
- **b)** How hard is it to make a local version of the high-rate WWT so the `bd_fix` patch can be used?
- **c)** Report back before writing any new scripts.

---

## a) Switching to the high-rate WWT: moderate effort

### What already exists
- BioSTEAM 2.44.3 has the high-rate system built in: internal-circulation reactor (IC), anaerobic membrane bioreactor (AnMBR), aerobic polishing filter, belt thickener, sludge centrifuge, reverse osmosis.
- Switch: `bst.create_wastewater_treatment_system(kind='high-rate')` (`biosteam/wastewater/__init__.py` lines 114–118).
- Facilities are created by `bst.create_all_facilities(..., WWT_kwargs=...)`, which passes `WWT_kwargs` on to `create_wastewater_treatment_system(**WWT_kwargs, mockup=True)` (`biosteam/facilities/systems.py`, `create_facilities`, around line 99–103).
- High-rate outlets: `RNG, biogas, sludge, RO_treated_water, brine` (5). Conventional has 4 (no RNG) (`high_rate/system.py` lines 243–251; `conventional.py` lines 512–520).

### Where the pipeline assumes the conventional WWT

| # | What | Where | Effect of switching |
|---|---|---|---|
| 1 | Model is built through `Cellulosic_Ethanol_BioSTEAM.Biorefinery(...)` → `create_cellulosic_ethanol_system` → `bst.create_all_facilities(WWT_kwargs=...)` | `Cornstover/CBP_Modified_Biorefinery.py` line 91; `Cellulosic_Ethanol_BioSTEAM/systems_kay/cellulosic_ethanol*.py` lines 91, 140 | Need `WWT_kwargs={'kind': 'high-rate'}` passed through. **Not checked** whether `Biorefinery` exposes it; may need an edit in `Cellulosic_Ethanol_BioSTEAM`. |
| 2 | ETJ wastewater is spliced into `FE.WWTC.ins[0]` (via `M_ETJ_WWT`) | `Pellet/cbp_etj_biorefinery_cornstover_kubis.py` lines 1281–1287 | High-rate system has **no `WWTC` unit** → SAF builds would fail here. |
| 3 | WWT solver tolerance set on `cbp_sys.find_system(FE.R602)`, fallback `FE.WWTC` | `kubis.py` lines 1137–1141; `Cellulosic_Ethanol_BioSTEAM/biorefinery_t.py` line 112 | `R602` is a different unit in high-rate; `WWTC` fallback gone. Needs checking. |
| 4 | Pellet scenario diverts the AD cake from `S603.outs[1]` | `Pellet/pellet_scenario_poplar.py` ~lines 258–280 | High-rate also has `S603` = `SludgeCentrifuge` (`high_rate/system.py` line 727). **Might** still work; must test. |
| 5 | Kubis anaerobic-only WWT splice | `Pellet/kubis_anaerobic_only_wwt_splice.py` | Built on conventional unit IDs (M601–M604, R601–R602, S601–S604, WWTC). **Recommendation: keep the Kubis 2019 validation on conventional WWT** so it stays like-for-like. |
| 6 | Tier A Task 4 biogas split + gas turbine | `Pellet/scenario_ii_integration_driver_cornstover.py` (uses `BT.ins[1]`) | High-rate adds an RNG outlet (empty unless `BiogasUpgrading.ratio` > 0). Probably fine; must test. |
| 7 | Chemicals | `high_rate/system.py` factory uses `fthermo=append_wwt_chemicals` (`high_rate/utils.py` line 295) | May need extra WWT chemicals in Kay's chemical set. Unknown until a test build. |
| 8 | ~18 check/report scripts + UA rules | reference `WWTC`, `R601`, `S603`, etc. | Update, or keep them for conventional builds only. UA rules not checked. |

Unit-ID reference counts in `Pellet/*.py` (files mentioning each ID): WWTC 18, R601 13, S603 9, R602 7, S604 7, M601 6, H602 6, M603 5, S601 4, S602 2, M602 2, M604 2.

---

## b) `bd_fix`: easy; no local copy of the WWT needed

### How it works
`bd_fix.py` replaces the `biodegradability` property on the installed `InternalCirculationRx` and `AnMBR` classes when imported. Installed BioSTEAM files are not edited.

### Checked against installed BioSTEAM 2.44.3 (source read, not run)
- Import paths in `bd_fix.py` exist: `biosteam.wastewater.high_rate.internal_circulation_rx.InternalCirculationRx`, `...membrane_bioreactor.AnMBR`, `...utils.get_BD_dct` (`utils.py` line 405).
- The bug is present:
  - `internal_circulation_rx.py` line 357: `self._biodegradability = dict.fromkeys(self.chemicals.IDs, i).update(i)` → `None`
  - `membrane_bioreactor.py` line 1289: same line
  - `utils.py` line 455: `BD = 1. if not BD else BD` → every chemical BD = 1.0
  - Default path: `_init` passes `get_BD_dct(...)` (a dict) into the setter (`internal_circulation_rx.py` lines 116–117; `membrane_bioreactor.py` lines 220–221), so the default is hit.
  - The handoff's line numbers (355, 1289, 458) are from a newer BioSTEAM commit; offsets of 2–3 lines.
- `bd_fix.py` is **already in** `Cornstover/Pellet/`, identical to the lab's copy (md5 `18607a0c5409…`).
- Only matters when the high-rate WWT is used. Current (conventional) builds are unaffected.

### To use it
1. `import bd_fix` **before** any high-rate unit is created, in every build entry script **and** the UA runner.
2. Check `bd_fix.is_patched()` is `True`.
3. After building, check each IC/AnMBR: `biodegradability` is a dict; `['Arabinose']` ≈ 0.233; `['SolubleLignin']` ≈ 0.0012.
4. Compare biogas and effluent COD with and without the patch (expect less biogas, more COD).

### "Local version" alternatives (not recommended unless needed)
- Copy `biosteam/wastewater/high_rate/` into the repo and edit the setters, or
- Editable BioSTEAM clone (`pip install -e .`) with the option-B setter.
Both add upkeep and risk two BioSTEAM versions; the runtime patch avoids this. **Never use the clone and `bd_fix` together.**

### Not done
- `bd_fix` has **never been run against real BioSTEAM** (handoff §6). The first real build is the first test.

---

## Provenance flags (Kay's reference rule)

- **BD table source:** Kontos 2021, M.S. thesis (UIUC) — not adequate alone; cite the primary sources in its Table 4 (refs 55–62), not yet checked against the papers.
- **No source:** SolubleLignin BD (Method 3 value 0.1% contradicts itself), XyloseOligomer (table contradicts itself), Galactose/Mannose monomers (code authors' estimate), Tar, every chemical defaulting to BD = 1 that is not in Table 4.
- **Mismatches with Table 4:** ArabinoseOligomer (code 75% vs table 18%), Galactose/Mannose oligomers (code 81% vs table 100%). Small concentrations.
- **`Y_biogas = 0.86`:** no reference in the code. **`Y_biomass = 0.05`:** points to "ref [1]" range 0.02–0.08, not checked.
- **Biggest sensitivity:** "Extract" (~52% of wastewater COD in Kontos's stream) assumed 100% biodegradable; Kontos (p. 33) says it is likely lower.

---

## Open decisions for Kay (before any scripts)

1. **Which builds switch?** Suggested: 2024 builds only; Kubis 2019 validation stays conventional.
2. **How to switch?** (a) pass `WWT_kwargs` through `Cellulosic_Ethanol_BioSTEAM` (edit to that package; cleaner), or (b) replace the WWT after the build.
3. **Trial build first?** Build one 2024 config with `kind='high-rate'` + `bd_fix` on a scratch copy (no repo changes) to see exactly what breaks.
4. **Upstream issue:** not filed with BioSTEAM; Kay decides.

## Working rules carried over
Tell Kay before any git action; no lock files; verify by reading source; triage bug vs. science; ±5–10% is fine; never fix a random seed in UA.
