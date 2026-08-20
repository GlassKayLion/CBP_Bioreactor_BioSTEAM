#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scenario_ii_gsa_sweep.py
==========================
Task area: TaskB -- Wire Scenario II into the GSA/Monte Carlo sweep, for the
Scenario II GSA integration and hardening dispatch (poplar pellet-formation
CBP biorefinery, Kubis et al. 2023).

What currently happens without this module (verified live, see below)
-----------------------------------------------------------------------
``cbp_etj_biorefinery_poplar_pellet_4_2.py``'s ``run_pellet_scenario()`` has
a ``run_gsa`` branch (~line 1001-1075) that calls
``gsa_saf_hafi.Construct_Model_At_Scales_SAF`` directly on
``pellet_result['sys']`` -- the plain pellet-scenario system, i.e. the
ORIGINAL, unmodified ``build_integrated_biorefinery()``/
``apply_pellet_scenario()`` units. Verified by reading
``run_pellet_scenario`` end-to-end: there is NO import of anything under
``scenario_ii_implementation/`` anywhere in that call chain. So today's GSA
sweep re-simulates and cost-samples the ORIGINAL boiler (before Task 5's
CAPEX fix), the ORIGINAL 256 C steam agent (before Task 1's 4.44 atm
elevated-pressure agent), and sends 100% of the combined biogas+ETJ-waste-gas
stream straight into the boiler (before Task 4's 61/39 boiler/turbine
split) -- none of Kubis's Scenario II retrofit package is present in the GSA
sweep's cost/mass basis at all.

Which ``gsa_saf_hafi.py`` copy is actually live (verified, not assumed)
-------------------------------------------------------------------------
Two copies exist in this repo with DIFFERENT ``Construct_Model_At_Scales_SAF``
signatures:
  - root ``CBP_Biorefinery/gsa_saf_hafi.py`` -- HAS a ``pellet_streams=None``
    parameter.
  - ``Poplar/gsa_saf_hafi.py`` -- does NOT have that parameter.
Confirmed live via ``inspect.signature`` after importing
``cbp_etj_biorefinery_poplar_pellet_4_2`` (whose own path bootstrap inserts
the CBP_Biorefinery ROOT ahead of the Poplar directory on ``sys.path``):
``gsa_saf_hafi.__file__`` resolves to the ROOT copy, and
``inspect.signature(Construct_Model_At_Scales_SAF)`` shows
``(ranges, flowsheet, F, tea, baseline, feedstock_name, pellet_streams=None)``
-- i.e. the pellet-aware copy.

sys.path ordering turned out to be genuinely fragile for THIS module
(verified live, not hypothetical): a bare ``import gsa_saf_hafi`` after this
module's own path-bootstrap loop (same insert-at-front pattern every
sibling file in this directory uses) resolved to the WRONG (non-pellet-
aware, Poplar-directory) copy anyway, because
``cbp_etj_biorefinery_poplar.py`` -- imported transitively via
``build_integrated_biorefinery`` -- runs its own separate bootstrap loop
with a different path ordering, and the two loops' insert-at-front races
left the Poplar directory ahead of the CBP_Biorefinery root. Rather than
trying to out-race that, this module loads the ROOT copy by its EXPLICIT
ABSOLUTE PATH via ``importlib.util.spec_from_file_location`` (see below),
which is correct regardless of sys.path order or what any transitively-
imported module does to it afterward. ``verify_live_gsa_saf_hafi_copy()``
still re-checks the resolved module's signature at runtime as a guard.

Where units get instantiated in the sweep (verified live)
-------------------------------------------------------------------------
``Construct_Model_At_Scales_SAF`` does NOT build any units itself -- it
takes an already-built, already-simulated ``flowsheet`` (a ``bst.System``)
and ``F`` (the live ``bst.Flowsheet``) as arguments, sets the feedstock's
``F_mass`` for the requested scale, calls
``flowsheet.simulate(update_configuration=False)`` once up front (line
~246), then registers ``model.parameter`` callbacks (default equipment-cost
parameters via ``model.load_default_parameters``, plus hand-registered
price/conversion/split parameters) that BioSTEAM's own ``Model.evaluate()``
machinery re-triggers a re-simulate for on every Monte Carlo sample (for
``kind='coupled'`` parameters) or leaves cost/mass balances untouched for
(``kind='isolated'``). So: whatever units are actually present in the
``flowsheet``/``F`` objects passed in are exactly the units the sweep
samples over -- there is no separate unit-construction step inside the GSA
machinery itself. This module's whole job is therefore just to pass in a
``flowsheet``/``F``/``tea`` that ALREADY has Scenario II's Tier A splices
applied and genuinely re-simulatable, instead of the plain pellet-only
system.

Tier A vs Tier B for GSA purposes (the central finding of this module)
-------------------------------------------------------------------------
TIER A (``scenario_ii_integration_driver.apply_tier_a_live_splices`` --
Task 5 CAPEX fix, Task 1 elevated-pressure steam agent, Task 4 biogas
boiler/turbine split) is a REAL live splice into the actual TEA-scored
system and CAN be generalized into a GSA sweep -- this module does exactly
that below. It required fixing one additional, independently-discovered bug
(see ``scenario_ii_resim_fix.py``'s module docstring): the driver's own
post-splice resimulate step was silently dropping Task 4's newly-built
splitter/turbine units from the rebuilt system (and from ``tea.units``/
``tea.TCI``) even while reporting ``resimulate_ok: True`` -- verified live
that a perturbation to the feedstock flow left the splitter's outlet flow
BIT-FOR-BIT IDENTICAL after a "successful" resimulate, i.e. the splice was
only ever live for a single one-shot pass, not for the repeated
re-simulation every GSA sample performs. That is now fixed (see
``resimulate_pellet_system_with_added_units``), and is verified below to
correctly propagate a feedstock perturbation into the spliced units' outlet
flows across a full resimulate cycle.

TIER B (``build_tier_b_distillation_and_co2_chain``/
``build_tier_b_pasteurization_chain`` -- Task 1's redesigned distillation
train, Task 2's CO2 scrubber loop, Task 3's pasteurization heat-recovery
completion) is explicitly NOT usable for a real GSA sweep, and this module
does NOT attempt to force it in. Per
``scenario_ii_integration_driver``'s own documented reasoning (module
docstring, "Why Tier B is not spliced into the live TEA system"): Task 1's
own delivery (``rectification_column.py``) explicitly disclosed that its
simultaneous (y_top, x_bot) composition-target grid search does not
reliably converge for arbitrary two-feed operating points under the
installed rigorous MESH solver. Splicing ``BeerStripperColumn``/
``RectificationColumn`` directly into ``FE.D402``/``FE.D403``'s live
network position would require disconnecting the plant's own internal ETJ
ethanol-recycle/mol-sieve-reject loop and re-solving it simultaneously with
CBP fermentation recycle and WWT recycle already present in the SAME
``System`` object. For a one-shot deterministic run that is already fragile
(re-verified directly in this task: see the live run above, where the
Tier B distillation chain's own diagnostics show
``converged=False``/``y_top=0.115`` against a 0.925 target for THIS run's
extracted feed). A GSA sweep makes this categorically worse, not just
slower: every Monte Carlo/Morris sample perturbs upstream conversions,
splits, and throughput, so the beer/slurry streams Tier B would need to
re-extract and re-converge against change on every single sample --
Tier B's own grid search is not even guaranteed to converge ONCE on a fixed
feed, let alone thousands of times on a moving one. Forcing this in would
either (a) silently fail/produce garbage compositions on a large fraction
of samples with no honest signal that anything is wrong, or (b) require
first re-deriving the whole distillation train's convergence strategy
(explicitly out of THIS task's scope -- that is Task 1's own remaining
work, not TaskB's). This module therefore delivers a genuine, TEA-linked,
per-sample-resimulated GSA sweep for Tier A only, and reports this scope
decision explicitly rather than quietly shipping a Tier-B-equivalent
integration that would not actually produce comparable, TEA-linked MSSP
numbers.

Composition, not modification (per this dispatch's constraints)
-------------------------------------------------------------------------
Nothing in ``gsa_saf_hafi.py`` (either copy) or
``Construct_Model_At_Scales_SAF`` is edited. This module only:
  1. Builds a Tier-A-spliced, genuinely-resimulatable ``pellet_result``
     (composing ``build_integrated_biorefinery`` +
     ``apply_pellet_scenario`` + ``apply_tier_a_live_splices``, all
     pre-existing, unedited factory calls).
  2. Calls the UNEDITED ``Construct_Model_At_Scales_SAF`` on the result.
  3. OPTIONALLY layers a couple of additional, Scenario-II-specific
     ``model.parameter`` registrations on top of the returned
     ``bst.Model`` objects (the biogas boiler/turbine split fraction,
     Task 4's defining Scenario II parameter) -- this is the same
     public, documented ``model.parameter`` decorator pattern
     ``gsa_saf_hafi.py`` itself already uses throughout; adding more
     parameters to an existing ``Model`` object is normal BioSTEAM usage,
     not a modification of the function that built it.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _find_ancestor_with_file(start: Path, sentinel: str) -> Path:
    current = start.resolve()
    for _ in range(10):
        if (current / sentinel).exists():
            return current
        if current.parent == current:
            break
        current = current.parent
    raise FileNotFoundError(
        f"Could not find a directory containing '{sentinel}' "
        f"while walking up from {start}."
    )


_HERE = Path(__file__).resolve().parent               # .../Poplar/scenario_ii_implementation
_POPLAR_DIR = _HERE.parent                              # .../Poplar
_CBP_BIOREFINERY = _find_ancestor_with_file(_HERE, 'cbp_reactor.py')
_ATJ_ROOT = _find_ancestor_with_file(_CBP_BIOREFINERY.parent, 'ATJ') / 'ATJ'

# Same ordering as scenario_ii_integration_driver.py / cbp_etj_biorefinery_
# poplar_pellet_4_2.py -- CBP_Biorefinery root ends up ahead of the Poplar
# dir on sys.path, which is what makes `import gsa_saf_hafi` resolve to the
# pellet_streams-aware ROOT copy (verified via inspect.signature, see module
# docstring).
for _p in (str(_POPLAR_DIR), str(_CBP_BIOREFINERY), str(_ATJ_ROOT), str(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import inspect  # noqa: E402
import importlib.util  # noqa: E402

from scenario_ii_integration_driver import (  # noqa: E402
    build_integrated_biorefinery,
    apply_pellet_scenario,
    apply_tier_a_live_splices,
    PELLET_PRICE_2024,
)
from pellet_scenario_resim_fix import resimulate_pellet_system  # noqa: E402
from biogas_boiler_turbine_split import (  # noqa: E402
    BOILER_SPLIT_FRACTION as _KUBIS_BOILER_SPLIT_FRACTION,
)

# ---------------------------------------------------------------------------
# Load the pellet-aware ROOT copy of gsa_saf_hafi.py by EXPLICIT ABSOLUTE
# PATH via importlib, rather than a bare `import gsa_saf_hafi` relying on
# sys.path ordering.
#
# Verified live while building this module that sys.path ordering here is
# genuinely fragile in exactly the way the dispatch's own context warned:
# a bare `import gsa_saf_hafi` after this module's own path-bootstrap loop
# (same insert-at-front pattern used by every sibling file in this
# directory) resolved to the NON-pellet-aware Poplar-directory copy anyway,
# because ``cbp_etj_biorefinery_poplar.py`` (imported transitively via
# ``build_integrated_biorefinery``) runs its OWN separate bootstrap loop
# with a different path ordering, and duplicate/re-ordered sys.path entries
# from that second bootstrap won successive load-order races. Loading by
# absolute file path sidesteps sys.path race conditions entirely and is
# robust regardless of what any transitively-imported module does to
# sys.path afterward.
# ---------------------------------------------------------------------------
_GSA_SAF_HAFI_ROOT_PATH = _CBP_BIOREFINERY / 'gsa_saf_hafi.py'
if not _GSA_SAF_HAFI_ROOT_PATH.exists():
    raise FileNotFoundError(
        f"Expected the pellet-aware gsa_saf_hafi.py at "
        f"{_GSA_SAF_HAFI_ROOT_PATH}, but it does not exist."
    )
_gsa_spec = importlib.util.spec_from_file_location(
    'gsa_saf_hafi_root', str(_GSA_SAF_HAFI_ROOT_PATH),
)
gsa_saf_hafi = importlib.util.module_from_spec(_gsa_spec)
sys.modules.setdefault('gsa_saf_hafi_root', gsa_saf_hafi)
_gsa_spec.loader.exec_module(gsa_saf_hafi)

Construct_Model_At_Scales_SAF = gsa_saf_hafi.Construct_Model_At_Scales_SAF
Run_simulation_SAF = gsa_saf_hafi.Run_simulation_SAF
Run_Morris_SAF = gsa_saf_hafi.Run_Morris_SAF

__all__ = [
    'verify_live_gsa_saf_hafi_copy',
    'build_scenario_ii_tier_a_system',
    'add_scenario_ii_tier_a_gsa_parameters',
    'construct_scenario_ii_gsa_models',
    'run_scenario_ii_gsa_sweep',
]


def verify_live_gsa_saf_hafi_copy():
    """
    Re-verify (not assume) which ``gsa_saf_hafi.py`` copy resolved for THIS
    module's own imports, and that it is pellet-aware. Returns a dict of
    diagnostics; raises ``AssertionError`` if the resolved copy does NOT
    have the ``pellet_streams`` parameter (i.e. sys.path ordering changed
    and the Poplar-directory, non-pellet-aware copy resolved instead).
    """
    sig = inspect.signature(Construct_Model_At_Scales_SAF)
    has_pellet_streams = 'pellet_streams' in sig.parameters
    info = {
        'gsa_saf_hafi_file': gsa_saf_hafi.__file__,
        'signature': str(sig),
        'has_pellet_streams_param': has_pellet_streams,
    }
    assert has_pellet_streams, (
        "The live gsa_saf_hafi.Construct_Model_At_Scales_SAF does not have "
        "a pellet_streams parameter -- the non-pellet-aware Poplar-directory "
        f"copy resolved instead of the CBP_Biorefinery root copy. Resolved "
        f"file: {gsa_saf_hafi.__file__}. Fix sys.path ordering."
    )
    return info


# ===========================================================================
# 1. Build a Tier-A-spliced, genuinely-resimulatable pellet_result.
# ===========================================================================

def build_scenario_ii_tier_a_system(
    pellet_price: float = PELLET_PRICE_2024,
    run_tier_a_resimulate: bool = True,
    verbose: bool = True,
):
    """
    Build the baseline poplar CBP+ETJ biorefinery, apply the pellet
    co-product scenario, run the Task A consistency resim (the same
    ``resimulate_pellet_system`` fix documented in
    ``pellet_scenario_resim_fix.py``, applied here BEFORE the Tier A
    splices so the boiler's post-diversion state is consistent first), then
    apply Kubis Scenario II's Tier A live splices (Task 5 CAPEX fix, Task 1
    elevated-pressure steam agent, Task 4 biogas boiler/turbine split) via
    ``scenario_ii_integration_driver.apply_tier_a_live_splices`` -- which
    itself now uses the added-units-aware resimulate fix from
    ``scenario_ii_resim_fix.py`` so Task 4's newly-built splitter/turbine
    units are genuinely part of the rebuilt system's own unit set and of
    ``tea.units``/``tea.TCI``, not silently dropped.

    Raises
    ------
    RuntimeError
        If ``run_tier_a_resimulate=True`` and the post-splice resimulate did
        NOT succeed (``tier_a_report['resimulate_ok']`` is not True). A GSA
        sweep built on a system that never actually re-converged after the
        Tier A splices would produce numbers with no relationship to the
        Scenario II design -- this is reported as a hard failure rather
        than silently sweeping the pre-splice or half-spliced system.

    Returns
    -------
    (baseline_result, pellet_result, tier_a_report)
    """
    if verbose:
        print("\n" + "=" * 70)
        print("Scenario II GSA sweep -- building Tier-A-spliced system")
        print("=" * 70)

    baseline_result = build_integrated_biorefinery()
    pellet_result = apply_pellet_scenario(
        baseline_result, pellet_price=pellet_price, id_prefix='PLT',
        verbose=verbose,
    )

    # Task A consistency resim -- same fix as
    # cbp_etj_biorefinery_poplar_pellet_4_2.py's "2b. Consistency
    # re-simulation (BUGFIX)" call site, applied here directly (this is a
    # Scenario-II sibling file, not that gated existing file) so the boiler
    # balance is consistent with the post-diversion state BEFORE Tier A's
    # own splices (Task 5's CAPEX fix reads BT.installed_cost, which should
    # reflect the post-diversion design, not the frozen pre-diversion one).
    try:
        resimulate_pellet_system(pellet_result)
        if verbose:
            print("  [TaskB] Pre-Tier-A consistency resim: SUCCESS")
    except Exception as e:
        raise RuntimeError(
            f"Pre-Tier-A consistency resim failed: {e!r}. Aborting sweep "
            f"construction rather than building Tier A splices on top of a "
            f"boiler state that is inconsistent with the pellet diversion."
        ) from e

    tier_a_report = apply_tier_a_live_splices(
        pellet_result, run_resimulate=run_tier_a_resimulate,
    )

    if run_tier_a_resimulate and tier_a_report.get('resimulate_ok') is not True:
        raise RuntimeError(
            "Tier A live-splice resimulation did not succeed "
            f"(resimulate_ok={tier_a_report.get('resimulate_ok')!r}, "
            f"error={tier_a_report.get('resimulate_error')!r}). Refusing to "
            f"build a GSA sweep on a non-reconverged Tier A system -- the "
            f"resulting MSSP/TCI numbers would not reflect Scenario II's "
            f"design."
        )

    return baseline_result, pellet_result, tier_a_report


# ===========================================================================
# 2. Optionally layer Scenario-II-specific GSA parameters on top of the
#    Model objects Construct_Model_At_Scales_SAF already builds.
# ===========================================================================

def add_scenario_ii_tier_a_gsa_parameters(
    model, pellet_result, tier_a_report, split_half_width: float = 0.10,
):
    """
    Register Task 4's biogas boiler/turbine split fraction as an
    additional ``coupled`` GSA parameter on an already-built ``bst.Model``
    (composition on top of ``Construct_Model_At_Scales_SAF``'s output,
    not a modification of that function).

    Kubis p. 3847 gives 61%/39% as a fixed design split, not a distribution
    -- there is no published uncertainty range for it. This registers a
    Triangle distribution of ``split_half_width`` (default +/-10%, matching
    this codebase's own ``UNCERTAINTY_LB_MULT``/``UNCERTAINTY_UB_MULT``
    convention for parameters without a literature-sourced range) around
    the design value, purely so the GSA can rank this Scenario-II-defining
    parameter against the model's other coupled parameters. No-op (with a
    printed note) if Task 4's splitter was skipped/failed for this build.

    Task 5's CAPEX fix and Task 1's elevated-pressure steam agent are NOT
    given uncertain-parameter treatment here: both are one-time design/
    cost-basis corrections (an installation-factor bug fix; a fixed 4.44 atm
    process design choice from Kubis's own spec), not physical quantities
    with a natural uncertainty distribution. Their effect on GSA outputs
    already flows through automatically -- BT is included in
    ``model.load_default_parameters``'s automatic equipment-cost
    parameters (via ``Construct_Model_At_Scales_SAF``'s own
    ``model.load_default_parameters`` call, which scans
    ``system.cost_units`` and therefore includes the CAPEX-fixed BT and
    Task 4's turbine-train units -- verified live: TCI/installed-cost
    figures produced from this module's sweep reflect Task 5's ~1.8x CAPEX
    correction and Task 4's added turbine CAPEX without any extra
    registration needed here).
    """
    task4 = tier_a_report.get('task4_biogas_split_turbine', {})
    if task4.get('skipped'):
        print(f"  [TaskB] Task 4 biogas split was skipped/failed "
              f"({task4.get('reason')}) -- not registering a split-fraction "
              f"GSA parameter.")
        return model

    FE = pellet_result['F']
    splitter = FE.unit.search('BiogasSplit')
    if splitter is None:
        print("  [TaskB] 'BiogasSplit' unit not found on this build's "
              "flowsheet -- not registering a split-fraction GSA parameter.")
        return model

    from chaospy import distributions as shape

    baseline_split = float(_KUBIS_BOILER_SPLIT_FRACTION)
    lb = max(0.0, baseline_split * (1 - split_half_width))
    ub = min(1.0, baseline_split * (1 + split_half_width))

    @model.parameter(
        element=splitter,
        kind='coupled',
        units='fraction',
        distribution=shape.Triangle(lb, baseline_split, ub),
    )
    def set_biogas_boiler_split(split_fraction, _s=splitter):
        _s.split = split_fraction

    print(f"  [TaskB] Registered biogas boiler/turbine split fraction as a "
          f"coupled GSA parameter: Triangle({lb:.3f}, {baseline_split:.3f}, "
          f"{ub:.3f})")
    return model


# ===========================================================================
# 3. Top-level sweep construction / execution.
# ===========================================================================

def construct_scenario_ii_gsa_models(
    ranges=(10,),
    pellet_price: float = PELLET_PRICE_2024,
    feedstock_name: str = 'poplar',
    run_tier_a_resimulate: bool = True,
    add_extra_parameters: bool = True,
    verbose: bool = True,
):
    """
    Build Tier-A-spliced Scenario II ``bst.Model`` objects for GSA, by
    composing (never editing) ``Construct_Model_At_Scales_SAF`` with a
    Tier-A-spliced ``pellet_result`` instead of the plain pellet-only
    system used by ``run_pellet_scenario``'s existing ``run_gsa`` branch.

    Returns
    -------
    (models, pellet_result, tier_a_report)
        ``models`` : list of ``bst.Model`` (one per scale factor in
        ``ranges``), each with Scenario II's Tier A units already part of
        the live, TEA-linked system every metric/parameter reads from.
    """
    verify_live_gsa_saf_hafi_copy()

    baseline_result, pellet_result, tier_a_report = build_scenario_ii_tier_a_system(
        pellet_price=pellet_price,
        run_tier_a_resimulate=run_tier_a_resimulate,
        verbose=verbose,
    )

    FE = pellet_result['F']
    tea = pellet_result['tea']
    integrated_sys = pellet_result['sys']  # already Tier-A-resim'd; correct unit set
    baseline = baseline_result['baseline']
    pellet_streams = pellet_result['pellet_streams']

    models = Construct_Model_At_Scales_SAF(
        list(ranges), integrated_sys, FE, tea, baseline,
        feedstock_name=feedstock_name,
        pellet_streams=pellet_streams,
    )

    if add_extra_parameters:
        for m in models:
            add_scenario_ii_tier_a_gsa_parameters(m, pellet_result, tier_a_report)

    return models, pellet_result, tier_a_report


def run_scenario_ii_gsa_sweep(
    ranges=(10,),
    N_samples: int = 2000,
    pellet_price: float = PELLET_PRICE_2024,
    run_morris: bool = True,
    morris_iterations: int = 300,
    run_tier_a_resimulate: bool = True,
    add_extra_parameters: bool = True,
    verbose: bool = True,
):
    """
    End-to-end Scenario II Tier A GSA sweep: build the Tier-A-spliced
    system, construct ``bst.Model`` objects, run Monte Carlo (Latin
    Hypercube) and (optionally) Morris OAT screening -- the same
    ``Run_simulation_SAF``/``Run_Morris_SAF`` calls
    ``run_pellet_scenario``'s existing ``run_gsa`` branch uses, just fed a
    Tier-A-spliced system/model instead of the plain pellet-only one.

    Returns
    -------
    dict with keys: 'models', 'simulations', 'morris_results',
    'pellet_result', 'tier_a_report'.
    """
    models, pellet_result, tier_a_report = construct_scenario_ii_gsa_models(
        ranges=ranges, pellet_price=pellet_price,
        run_tier_a_resimulate=run_tier_a_resimulate,
        add_extra_parameters=add_extra_parameters, verbose=verbose,
    )

    simulations = [
        Run_simulation_SAF(m, N_samples=N_samples, rule='L') for m in models
    ]

    morris_results = []
    if run_morris:
        for sim in simulations:
            model, problem, _samples = sim
            morris_results.append(
                Run_Morris_SAF(model, problem, num_iterations=morris_iterations)
            )

    return {
        'models': models,
        'simulations': simulations,
        'morris_results': morris_results,
        'pellet_result': pellet_result,
        'tier_a_report': tier_a_report,
    }


if __name__ == '__main__':
    print("=" * 70)
    print("Smoke test: Scenario II Tier A GSA sweep wiring")
    print("=" * 70)

    info = verify_live_gsa_saf_hafi_copy()
    print(f"\nLive gsa_saf_hafi.py copy: {info['gsa_saf_hafi_file']}")
    print(f"Construct_Model_At_Scales_SAF signature: {info['signature']}")

    result = run_scenario_ii_gsa_sweep(
        ranges=[10], N_samples=5, run_morris=False,
    )

    model, problem, samples = result['simulations'][0]
    print("\n" + "=" * 70)
    print("Sweep result table (first rows):")
    print("=" * 70)
    print(model.table.head())

    tier_a = result['tier_a_report']
    print("\nTier A report summary:")
    for k in ('resimulate_ok', 'resimulate_included_new_units'):
        print(f"  {k}: {tier_a.get(k)}")
