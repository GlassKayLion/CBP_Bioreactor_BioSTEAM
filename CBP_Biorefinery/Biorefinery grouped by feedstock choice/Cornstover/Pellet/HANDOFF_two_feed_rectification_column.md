# Handoff: Build a genuine two-feed rectification column for Tier B

## Read this first

This document is a handoff for continuing work on the corn stover
ethanol-only, Kubis et al. (2023) Scenario II MESP validation. It exists
because the current single-feed rectification column approximation has
just been diagnosed as the root cause of a large, unexplained MESP
divergence ($4.006/gal vs. Kubis's $1.34/gal) — not a splice bug, not a
costing bug, but a genuine modeling simplification that needs to be
replaced with a real two-feed column design.

**Before writing any code, review these files in this order.** They are
listed with exactly what to look for in each.

1. `rectification_column_binarydistillation_adapter.py` (Pellet dir) —
   the current, working, single-feed approximation. Understand its
   external interface (constructor signature, `.outs`, `.condenser.Q`,
   `.achieved_y_top`/`.achieved_x_bot`, `._mixer`/`._D` as the two real
   `bst.Unit` objects it owns) before changing anything, since whatever
   replaces it either needs to match this interface or the caller needs
   updating too.
2. `tier_b_live_splice_cornstover.py` (Pellet dir) — the live splice that
   constructs and wires this column into the real system. Shows exactly
   how `ins=[vapor_feed, sieve_recycle]` are captured (from the real beer
   stripper overhead and the real U401 mol-sieve reject stream), how
   `.condenser.Q` is consumed downstream (pasteurization steam sizing),
   and the pattern for adding new units to the live system
   (`_resimulate_with_replaced_units`, which supports both adding *and*
   removing units — a real fix made partway through this work; see Bug
   History below).
3. The original, non-convergent two-feed attempt, if it still exists in
   the codebase — referenced throughout this project's history as
   `rectification_column.py`, built on `bst.units.BinaryDistillation`'s
   `RigorousDistillation`/`MESHDistillation` class using `feed_stages` to
   specify two physical feed points. This was investigated and abandoned
   earlier in the project as "never converging" for this system. **Find
   this file if it exists and understand exactly what was tried and why
   it failed** before assuming a fresh implementation is the only path —
   it's possible the earlier failure was itself caused by one of the
   bugs described below (e.g. the mass/mole-fraction confusion) and is
   worth revisiting with fresh eyes now that composition targets are
   confirmed correct with `BinaryDistillation`.
4. `cellulosic_ethanol.py` (the `biorefineries.cellulosic` package, not
   local code) — shows the real, live plant topology this column sits
   inside: `create_ethanol_purification_system` with `IDs={'Beer column':
   'D402', 'Distillation': 'D403', 'Recycle mixer': 'M402', ...}`. Useful
   for understanding what a "real" two-feed design needs to interface
   with (D403's position, M402's former role, U401's reject loop).
5. Kubis et al. 2023 (`Sustainable Energy & Fuels`, DOI 10.1039/d3se00353a)
   and its ESI Appendix — the actual design target. Relevant passage
   (Scenario I): *"In the revised rectifying column: operating pressure
   was also increased to 3.1 atm, and the stage number was reduced from
   35 to 24... the feed stages for the wet ethanol vapor and molecular
   sieve recycle loop were set to stages 16 and 10, respectively. Ethanol
   leaving in the bottoms was fixed at 0.05% mass fraction by varying the
   distillate rate. The ethanol-rich vapor was fixed at 92.5% mass
   fraction by varying the reflux ratio."*

---

## Project context

**Goal:** produce a corn stover ethanol-only MESP, on Kubis's own economic
basis (2019$, CEPCI 607.5, $81.37/dry Mg feedstock, $166/ton pellets),
that reflects Kubis et al. 2023 Scenario II's actual process design —
Tier A (CAPEX fix, elevated-pressure steam agent, biogas boiler/turbine
split — **done, validated, working**) plus Tier B (revised distillation
train + pasteurization heat recovery — **mechanically working, but
producing a materially wrong number due to the single-feed
approximation**).

**Owner / researcher:** Kay Glass, corn stover ethanol-only Kubis
validation is part of a larger CBP-ETJ SAF techno-economic dissertation.

**Kubis's target MESP (Scenario II, their basis):** $1.34/gal.

**Current model output (Tier A + Tier B live, single-feed column):**
$4.006/gal — clearly wrong, diagnosed as follows.

---

## The diagnosis (read this carefully — it's the whole reason for this handoff)

Instrumented `ethanol_product.F_mass` immediately before and after the
Tier B splice, in a single live run:

```
Ethanol product mass flow BEFORE Tier B: 21,831.60 kg/hr
Ethanol product mass flow AFTER  Tier B:  8,257.01 kg/hr
```

**A 62.2% drop in ethanol recovery**, even though the column's
*composition* targets were hit almost exactly:

```
Tier B rectification: achieved y_top=0.9250 (target mass frac 0.925),
                       x_bot=0.000495 (target 0.0005)
Tier B condenser duty: 272,020,284 kJ/hr (3.20x Kubis reference 84,900,000 kJ/hr)
```

**Why this happens, mechanically:** `bst.units.BinaryDistillation`, given
fixed `y_top` and `x_bot` targets and a fixed feed composition `zF`, has
its distillate:bottoms split **fully determined by mass balance**:

```
D = F * (zF - xB) / (xD - xB)
```

There is no remaining degree of freedom to independently tune recovery
once both composition targets and the feed are fixed. The current
adapter (`RectificationColumnBD`) pools its two real inputs — the beer
stripper's overhead vapor and U401's mol-sieve reject — into **one**
combined feed stream via an internal `bst.Mixer`, then runs a standard
single-feed binary distillation. That collapses exactly the degree of
freedom that a genuine two-feed column has: **feeding the vapor and the
liquid reject at different stages lets the column hit the same
composition targets while recovering far more ethanol into the top
product**, because the two streams don't have to share one bulk
composition before separation even begins.

This also explains the **3.20x condenser duty vs. Kubis's reference**
that has shown up consistently in *every* test of this adapter, not just
this run — a column forced to work harder (more internal reflux) to hit
target purity from a poorly-positioned pooled feed is expected to show
exactly this kind of duty inflation.

**Conclusion: this is not a splice bug, not a costing bug, and not a
sizing/units bug (those have all been checked and ruled out — see Bug
History).** It's a genuine, structural modeling gap: the adapter's
"single-equivalent-feed approximation" — explicitly flagged as such in
its own original docstring — needs to be replaced with a real two-feed
column that feeds the wet ethanol vapor and the mol-sieve reject at
separate stages, matching Kubis's actual design (stages 16 and 10 of a
24-stage column at 3.1 atm).

---

## File structure

All paths below are relative to:
`.../Lee Lynd 2017 Validation Case Studies/CBP_Bioreactor_BioSTEAM/CBP_Biorefinery/Biorefinery grouped by feedstock choice/`

```
Cornstover/
  CBP_Modified_Biorefinery.py          # Builds Cellulosic_Ethanol_BioSTEAM.Biorefinery;
                                        # inserts pasteurization via _insert_pasteurization_unit
                                        # (in cbp_etj_biorefinery_cornstover_kubis.py, see below)
  cbp_etj_biorefinery_cornstover.py    # 2024$ basis -- DO NOT TOUCH, other work depends on it
  Pellet/                              # <-- ACTIVE WORK HAPPENS HERE
    cbp_etj_biorefinery_cornstover_kubis.py
                                        # Kubis-year (2019$) fork of the biorefinery builder.
                                        # Contains _insert_pasteurization_unit -- confirmed by
                                        # direct inspection: PastPump -> PastHX (plain
                                        # bst.HXutility, generic utility-agent heated, T=105C,
                                        # rigorous=False) -> PastTank1 -> PastTank2 -> R337.
    scenario_ii_integration_driver_cornstover.py
                                        # apply_tier_a_live_splices() -- Tier A, WORKING.
                                        # KUBIS_* economic-basis constants live here.
                                        # NOTE: likely has its own path-bootstrap block with the
                                        # same forward-loop insert(0,...) ordering bug described
                                        # below -- not yet confirmed/fixed, worth checking.
    scenario_ii_resim_fix.py           # resimulate_pellet_system_with_added_units() -- the
                                        # ADD-only version. Superseded for Tier B purposes by
                                        # the add-and-remove version now living inline in
                                        # tier_b_live_splice_cornstover.py
                                        # (_resimulate_with_replaced_units) -- consider
                                        # promoting that generalized version back into this
                                        # file if it'll be needed elsewhere.
    pellet_scenario_resim_fix.py       # Original stale-_connections-cache fix (imported by
                                        # scenario_ii_resim_fix.py, never edited). Not directly
                                        # inspected in this project; exists per that file's
                                        # own docstring reference.
    pellet_scenario_poplar.py          # apply_pellet_scenario() -- imported cross-feedstock
                                        # from the Poplar tree (see risk note below).
    rectification_column_binarydistillation_adapter.py
                                        # <-- THE FILE TO REPLACE/EXTEND. Current single-feed
                                        # approximation. See "Current adapter" section below
                                        # for its full interface.
    clean_steam_generator.py           # generate_clean_steam(), compress_clean_steam() --
                                        # CONFIRMED WORKING, reuse as-is. Consumes
                                        # rect.condenser.Q directly.
    tier_b_live_splice_cornstover.py   # The live splice. Constructs/wires the rectification
                                        # column (and beer stripper, CO2 loop, pasteurization
                                        # chain) directly into the real system before TEA
                                        # solve. See "Splice interface" section below.
    ethanol_only_mesp_cornstover_full_scenario_ii.py
                                        # Top-level driver: build -> pellet scenario -> Tier A
                                        # -> Tier B live splice -> solve price -> report.
    ethanol_only_mesp_cornstover.py    # Earlier driver, Tier A only (no live Tier B splice) --
                                        # kept as a working fallback/reference.
    ethanol_only_uncertainty_cornstover.py
                                        # Monte Carlo / GSA harness, Tier A only currently.
    beer_stripper_column.py            # NOT YET DIRECTLY INSPECTED in this project -- referenced
                                        # and used successfully (BeerStripperColumn class,
                                        # confirmed to be a real bst.Unit via its usage pattern),
                                        # but its actual source has never been read here.
    co2_scrubber_flash_train.py        # NOT YET DIRECTLY INSPECTED -- create_co2_scrubber_loop(),
                                        # confirmed working via live runs (mockup=True System-like
                                        # object with .units, .ins, .outs).
    pasteurization_feed_pump.py        # NOT YET DIRECTLY INSPECTED -- build_pasteurization_feed_pump(),
                                        # confirmed working via live runs.
    pasteurization_steam_heater.py     # NOT YET DIRECTLY INSPECTED -- build_pasteurization_steam_heater(),
                                        # confirmed working; returns (hx_unit, required_steam_flow_kg_hr).
    feedwater_preheater.py             # NOT YET DIRECTLY INSPECTED -- build_feedwater_preheater(),
                                        # confirmed working as a diagnostic; its split/recombine
                                        # semantics are NOT understood and its output is
                                        # deliberately NOT wired into the live slurry path.

Poplar/
  scenario_ii_implementation/          # "Shared" module location -- SEE RISK NOTE BELOW
    rectification_column_binarydistillation_adapter.py
                                        # STALE COPY. Caused a multi-hour debugging saga (see
                                        # Bug History #8/#9). Does NOT yet have the two-feed fix
                                        # once it's built for Pellet -- will need the same
                                        # update if Poplar's own Tier B work is ever revisited.
    scenario_ii_integration_driver.py  # Poplar's own Tier B chain (standalone, not live-spliced)
    pellet_scenario_poplar.py          # Imported cross-feedstock by the Cornstover driver

(sibling directory, NOT nested under CBP_Biorefinery)
../ATJ/                                # Also on sys.path; not inspected for stray duplicate files
```

### RISK NOTE: Pellet/Poplar file duplication

Several files exist in **two places** — a Cornstover/Pellet copy and a
Poplar/scenario_ii_implementation copy — with the same filename. This
caused a serious, multi-step debugging problem (Bug History #8/#9 below)
because `sys.path` ordering AND Python's module-cache (`sys.modules`)
both silently preferred the stale Poplar copy over the fixed Pellet copy,
even after the Pellet copy was correctly updated. **If any file touched
during this two-feed rework also exists under Poplar, keep both in sync
or be aware only one is ever actually being loaded** (verify with the
diagnostic pattern in `tier_b_live_splice_cornstover.py`'s own import
block, which loads its co-located adapter by direct absolute file path
via `importlib.util`, deliberately bypassing both `sys.path` and
`sys.modules` — the most robust pattern found for this problem; consider
extending the same direct-file-load pattern to any new coupled file this
work introduces).

---

## Current adapter's interface (what to match or deliberately change)

From `rectification_column_binarydistillation_adapter.py`:

```python
class RectificationColumnBD:
    def __init__(self, ID, ins, outs, **_ignored_kwargs):
        # ins = [vapor_feed, sieve_recycle]
        # outs = (out0_name, out1_name)  -- name strings, not existing streams
        ...
        self._mixer = bst.Mixer(f"{ID}_mixer", ins=[vapor_feed, sieve_recycle],
                                 outs=f"{ID}_combined_equivalent_feed")
        self._D = bst.units.BinaryDistillation(
            ID, ins=self._mixer-0, outs=(dist, bot),
            LHK=("Ethanol", "Water"),
            y_top=Y_TOP_MOLE_TARGET, x_bot=X_BOT_MOLE_TARGET,  # MOLAR, not mass -- see Bug History #1
            k=K_REFLUX, P=P_TARGET_ATM * 101325,
        )
        self.outs = self._D.outs
        self.condenser = None  # populated after first simulate()
        self.achieved_y_top = None
        self.achieved_x_bot = None
        self.composition_converged = False

    def _solve_composition_targets(self, n_coarse=None, n_refine=None):
        # args accepted/ignored -- matches an older interface's call signature
        self._mixer.simulate()
        self._D.simulate()
        ...
        self.condenser = _CondenserProxy(real_condenser.outs[0], real_condenser.Q)

    def simulate(self):
        self._solve_composition_targets()
```

Key constants (Kubis's real targets, already correctly converted from
mass to mole fraction for `BinaryDistillation`'s API):

```python
Y_TOP_MASS_TARGET = 0.925
X_BOT_MASS_TARGET = 0.0005
P_TARGET_ATM = 3.1
K_REFLUX = 1.2   # gives ~25 theoretical stages against Kubis's 24 --
                 # this may need reconsideration for a two-feed design,
                 # since K_REFLUX was tuned for the single-feed case
```

**What consumes this interface** (`tier_b_live_splice_cornstover.py`):
- `rect.outs[0]`, `rect.outs[1]` — rewired into the live H402 and P403
  (bottoms pump) connections respectively.
- `rect.condenser.Q` — read directly to size the pasteurization clean-steam
  chain (`generate_clean_steam(abs(rect.condenser.Q))`).
- `rect._mixer` and `rect._D` — **both** must be added to the live
  system's unit list (`added_units` in the splice) for BioSTEAM's own
  recycle solver to actually re-converge the U401 mol-sieve loop on every
  simulate() call. This was a real, previously-shipped bug (see Bug
  History #6) — **whatever replaces this adapter must own real
  `bst.Unit` objects that get added to the system's unit list; a
  one-time Python-level stream mix that isn't backed by a real Unit will
  silently break the recycle loop the same way.**
- `rect.achieved_y_top`, `rect.achieved_x_bot` — reported for validation.

If the two-feed replacement changes this interface (e.g. drops the
`_mixer` concept entirely because a real two-feed column doesn't need
pre-mixing), **`tier_b_live_splice_cornstover.py`'s construction and
`added_units` list must be updated to match** — don't assume the splice
file is frozen; it almost certainly needs coordinated changes.

---

## Known-working, reusable pieces (do not rebuild)

- **`clean_steam_generator.py`** — `generate_clean_steam(Q_kJ_per_hr,
  P_low_atm=1.0)` and `compress_clean_steam(stream)`. Validated: produces
  a compressor outlet of ~122.6°C vs. Kubis's 124°C target (within
  1.4°C). Consumes `rect.condenser.Q` directly — whatever replaces the
  column just needs to expose an equivalent `.condenser.Q` (or the caller
  updated to read duty differently).
- **Pasteurization live splice** — confirmed working end-to-end with
  physically correct results matching Kubis's paper exactly: pasteurized
  slurry out at 105.0°C (target ~105°C), feedwater preheater diagnostic
  out at 50.0°C (Kubis's paper states 50°C explicitly). No changes needed
  here regardless of the rectification column rework, **except** that its
  sizing depends on `rect.condenser.Q`, so a corrected column's (likely
  different) duty will change the required steam flow — re-verify the
  33,157 kg/hr steam flow number once the column is fixed.
- **Live-splice topology verification pattern** (`_verify_topology` in
  `tier_b_live_splice_cornstover.py`) — prints and checks real
  connectivity before touching anything; distinguishes `critical=True`
  checks (splice logic actually depends on the result) from informational
  ones (printed for audit, don't block). Confirmed real topology
  (discovered via live runs, not assumption): `D402.outs[1]` →
  **`P402`** (bottoms product pump) → `H401` (economizer) → ... → `S401`;
  `D403.outs[1]` → **`P403`** (bottoms product pump) → `M1` → ... → PWC.
  Reuse this pattern for any new connection points a two-feed column
  introduces.
- **`_resimulate_with_replaced_units`** (in
  `tier_b_live_splice_cornstover.py`) — extends the add-only resim helper
  to also *remove* units, needed because this splice disconnects
  D402/M402/D403/PastPump/PastHX from the live system. Reuse this
  directly; it correctly preserves `operating_hours` and the
  `tea.system`/`system._TEA` back-references that BioSTEAM needs.

---

## Bug history (full chronology, for context on what's already been ruled out)

1. **Mass vs. molar fraction confusion** — `BinaryDistillation`'s
   `y_top`/`x_bot` are molar fractions, not mass. Root cause of the
   *original* two-feed rigorous column's apparent non-convergence
   investigations early in this project. Fixed via explicit
   `_mass_frac_to_mole_frac()` conversion, still in use today. **Worth
   double-checking this wasn't also somehow at play in whatever caused
   the original rigorous two-feed column to be abandoned** — see item 3
   in "Read this first."
2. **Steam recovery compressor pressure-direction bug** — an
   `IsentropicCompressor` was being fed the real condensate at 3.1 atm
   and asked to go to 1.2 atm — a decrease, not compression. Fixed by
   generating a separate clean water stream at low pressure and
   compressing *that* instead (`clean_steam_generator.py`).
3. **Non-rigorous flash bug** — `generate_clean_steam`'s internal
   `HXutility` needed `rigorous=True`; without it, `.T` stayed at the
   unflashed inlet value, corrupting the downstream compressor's entropy
   calc.
4. **Missing pasteurization heat recovery, discovered late** — initially
   assumed already implemented; direct inspection of
   `cbp_etj_biorefinery_cornstover_kubis.py`'s `_insert_pasteurization_unit`
   showed `PastHX` was a plain generic-utility-heated exchanger. Now
   fixed via live splice using the real Task 3 functions.
5. **Live-splice construction-order bug** — `bst.Unit.__init__` never
   auto-simulates; a chain of newly-constructed units (`co2_loop`,
   `P_final`, `stripper`) must be explicitly `.simulate()`'d, in
   dependency order, before their outputs are read by anything
   downstream (including the rectification column's own feed).
6. **Broken recycle loop (the most important prior bug, structurally
   similar to what's being fixed now)** — the adapter originally mixed
   its two feeds *once*, into a plain `tmo.Stream`, at construction time
   — invisible to BioSTEAM's own recycle solver, since only `self._D`
   (not the mixing step) was ever added to the system's unit list.
   Silently froze the U401 mol-sieve recycle loop at whatever
   composition existed at construction time on every subsequent
   `.simulate()` call. Fixed by replacing the manual mix with a real
   `bst.Mixer` (`self._mixer`), with **both** `self._mixer` and
   `self._D` added to the system's unit list.
7. **Topology assumption errors** — assumed `D402`'s stillage and
   `D403`'s bottoms fed `S401`/`PWC` directly; live runs showed they
   actually route through bottoms product pumps `P402`/`P403` first
   (confirmed by the `IDs` mapping in `cellulosic_ethanol.py`: "Beer
   column bottoms product pump" / "Distillation bottoms product pump" —
   should have been caught from the naming alone). Fixed via
   `_rewire()`'s dynamic sink lookup (looks up the real sink and index at
   the moment of rewiring, never hardcodes either) and by downgrading the
   two-hops-downstream checks to informational-only, since `_rewire()`
   never actually depended on them being right.
8. **`sys.path` ordering bug** — a bootstrap loop calling
   `sys.path.insert(0, _p)` repeatedly in a forward loop reverses the
   intended priority order (whatever's inserted *last* ends up *first*).
   Copied verbatim from Kay's own original driver file, so likely present
   in multiple scripts, not just the ones touched here. Partially fixed
   (reversed iteration order) in `ethanol_only_mesp_cornstover_full_scenario_ii.py`.
9. **`sys.modules` caching bug (the actual root cause of a long,
   confusing debugging session)** — fixing `sys.path` ordering wasn't
   sufficient, because Python caches imported modules by name and never
   re-consults `sys.path` for an already-cached name. Something imported
   earlier in the chain (very likely `scenario_ii_integration_driver_cornstover.py`,
   itself likely containing `from rectification_column_binarydistillation_adapter
   import ...`) cached the stale Poplar copy before `tier_b_live_splice_cornstover.py`'s
   own corrected import ever ran. **Definitive fix**: bypass the module
   cache entirely via `importlib.util.spec_from_file_location`, loading
   the exact file by absolute path under a private module name. Verified
   working via a standalone reproduction before shipping.
10. **The current finding (this handoff's subject)** — single-feed
    pooling in the rectification column causes ~62% ethanol recovery
    loss despite hitting composition targets almost exactly, because
    fixing both `y_top` and `x_bot` on a single-feed column with a fixed
    feed composition fully determines the distillate:bottoms split via
    mass balance, removing the degree of freedom a genuine two-feed
    column would have.

---

## What "done" looks like for this task

1. A rectification column implementation that:
   - Takes the real beer-stripper overhead vapor and the real U401
     mol-sieve reject as **two separate feeds at two separate stages**
     (Kubis: stage 16 for vapor, stage 10 for reject, in a 24-stage
     column), not pre-mixed.
   - Hits Kubis's targets: `y_top = 0.925` mass fraction, `x_bot =
     0.0005` mass fraction, `P = 3.1 atm`.
   - Recovers ethanol at a rate consistent with the real plant's beer
     stripper overhead composition — i.e., does **not** reproduce the
     ~62% loss seen with the single-feed approximation. (There's no
     independent "correct" recovery number from Kubis to check against
     directly, but a sane result should land in a similar ballpark to
     the ~21,800 kg/hr seen entering Tier B, not drop by more than half.)
   - Owns real `bst.Unit` object(s) that get added to the live system's
     unit list, so the U401 mol-sieve recycle loop genuinely reconverges
     on every `.simulate()` call (per Bug History #6 — do not repeat this
     mistake in a new form).
   - Exposes `.condenser.Q` (or equivalent, with `tier_b_live_splice_cornstover.py`
     updated to match) for the pasteurization heat-recovery chain to
     consume.
2. `tier_b_live_splice_cornstover.py` updated to construct and wire in
   whatever the new interface actually is.
3. A live run showing: topology checks passing, ethanol recovery *not*
   collapsing across the splice, condenser duty closer to Kubis's 84.9M
   kJ/hr reference (not 3.2x), and a resulting MESP that's at least in a
   plausible range relative to Kubis's $1.34/gal (exact match isn't
   expected given known separate CAPEX gaps found earlier in this
   project — see below — but it shouldn't be off by 3x).

## Related, still-open items (not this task, but worth being aware of)

Found during earlier work in this same project, not yet resolved,
independent of the two-feed column problem:
- Cooling tower (`CT`): $0 capital cost in the itemized cost report
  despite servicing the single largest cooling duty in the plant (~300M
  kJ/hr) — looks like a real missing-capex bug in the live system,
  unrelated to Tier B.
- Feedstock handling (`U101`): $0 purchase cost despite real throughput —
  same category of issue.
- Distillation train CAPEX (pre-fix): was found running at ~43% of
  Kubis's own Appendix B cost figure for the equivalent equipment
  package — may partially resolve itself once the column design is
  corrected (different stage count/geometry → different costing), but
  worth re-checking once the two-feed column is in place rather than
  assuming it's fixed.
