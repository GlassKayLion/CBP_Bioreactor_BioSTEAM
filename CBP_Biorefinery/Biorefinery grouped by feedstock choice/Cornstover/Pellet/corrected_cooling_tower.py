#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
corrected_cooling_tower.py
==========================

Fixes a confirmed defect in BioSTEAM 2.44.3's ``CoolingTower._design`` that
collapses the cooling-water flow to zero over repeated simulation passes, so
the cooling tower ends up with no capital cost, no fan or pump power, and no
cooling tower chemicals while still serving the plant's entire cooling load.

THE DEFECT
----------
``biosteam/facilities/_cooling_tower.py`` lines 96-98 (version 2.44.3)::

    return_cooling_water.imol['7732-18-5'] = \\
    self.design_results['Flow rate'] = \\
    cooling_tower_chemicals.imass['Water'] = 2 * return_cooling_water.F_mol / 4.4e+05

Python evaluates the right-hand side once and then assigns left to right, so
the expression reads ``return_cooling_water.F_mol`` -- the stream's own value
from the PREVIOUS pass -- and writes the result back into that same stream.
Every ``_design`` call therefore multiplies the cooling-water flow by
2/4.4e5 = 4.5455e-6. The ``2/4.4e5`` factor belongs to the cooling tower
chemicals alone; the chained assignment applied it to the flow rate as well
and made it recursive.

A ``UtilityAgent.to_stream()`` starts at 1 kmol/hr, so after n passes the flow
is 4.5455e-6 ** n. Reproduced directly on biosteam 2.44.3 with a one-exchanger
test system: pass 1 gives 4.545455e-06 kmol/hr, pass 11 gives 1.711396e-59
kmol/hr and 7.774531969219287e-62 kW. Both corn stover baseline records
(2026-10-09) hold power 7.774531969219287e-62 kW, matching that pass exactly.
For the flow, the 2019 ethanol record's JSON holds 1.7113959935614865e-59
(unit_design_results) and the 2024 config B workbook shows
1.711395993561487e-59 at Excel's stored precision -- the same quantity, and
the same 11 passes of decay.

Fixed upstream. BioSTEAM 2.53.11 reads::

    cooling_water_flow = self.design_results['Flow rate'] = hu.flow
    cooling_tower_chemicals.imass['Water'] = 2 * cooling_water_flow / 4.4e+05

WHY THIS FILE RATHER THAN UPGRADING
-----------------------------------
2.53.11 also changed ``CoolingTower._N_ins`` from 3 to 2, dropping the
``return_cooling_water`` inlet, so its ``_design`` cannot be copied verbatim
into 2.44.3. This override keeps 2.44.3's three-inlet signature and changes
only the flow computation. The py312/2.53.11 migration branch is a separate,
unfinished piece of work: the most recent run log in that branch,
``BioSTEAM updated fork/baseline_run14.log``, reports an ethanol MESP of
$68,385.466/gal, a TCI of $30.5 trillion and a Tier B condenser duty 7.34x
Kubis. So it is not a route to this fix today.

WHAT CHANGES IN THE TEA
-----------------------
The cooling tower regains a real size, so expect its installed cost and its
pump/fan power to appear, and ``cooling_tower_chemicals`` to carry a real
flow. All three raise MESP and MSSP. This is a correction, not a tuning knob.

USAGE
-----
Import and apply after the system is built but before the TEA is solved::

    from corrected_cooling_tower import apply_corrected_cooling_tower
    apply_corrected_cooling_tower(FE)          # FE is the flowsheet

It must be applied BEFORE the simulate()/solve_price() calls whose results you
intend to keep, because the fix takes effect on the next ``_design`` pass.
Applying it is idempotent and reversible: ``revert_cooling_tower(FE)`` puts
the stock class back.

STATUS
------
Written and exercised against biosteam 2.44.3 in a container, on a synthetic
one-exchanger system, NOT against the corn stover model. The numbers it will
produce in the real model are unverified until you run it.
"""

from __future__ import annotations

import biosteam as bst

__all__ = ('CorrectedCoolingTower', 'apply_corrected_cooling_tower',
           'revert_cooling_tower')

# Water's CAS number, as the stock _design uses it for the cooling-water flow.
_WATER_CAS = '7732-18-5'

# Cooling tower chemicals per unit of cooling water, from the stock code and
# unchanged in 2.53.11: 2 / 4.4e5 (mass of chemicals per kmol/hr of water).
_CHEMICALS_PER_FLOW = 2.0 / 4.4e+05


class CorrectedCoolingTower(bst.facilities.CoolingTower):
    """
    bst.facilities.CoolingTower with ``_design`` corrected so the cooling
    water flow comes from the mixed cooling utility instead of from the
    stream's own previous value.

    Everything else is inherited untouched: the two ``@cost`` items ('Cooling
    water pump' S=609624, kW=1021, cost=283671, CE=551, n=0.8, BM=3.1;
    'Cooling tower' S=557183, kW=1598, cost=1375e3, CE=551, n=0.7, BM=1.5),
    ``_N_ins = 3``, ``_N_outs = 3``, ``_units``, ``evaporation = 0.01``,
    ``blowdown = 0.001``, ``__init__``, ``_run`` and
    ``_load_utility_agents``. ``ticket_name`` and ``line`` are re-declared
    because BioSTEAM regenerates them for any subclass. Because no attribute
    layout changes, an existing instance can be converted by assigning to
    ``__class__``; see ``apply_corrected_cooling_tower``.
    """

    # BioSTEAM regenerates these two on any subclass: without them
    # ticket_name becomes 'U' and line becomes 'Corrected cooling tower', so a
    # directly instantiated CorrectedCoolingTower() would get ID 'U' and
    # FE.CT would not find it. Pinned to the stock values.
    ticket_name = 'CT'
    line = 'Cooling tower'

    def _design(self):
        """
        Same as bst.facilities.CoolingTower._design (biosteam 2.44.3, lines
        89-105) except for the flow computation, which follows 2.53.11.

        Line-by-line correspondence with the stock method is deliberate; the
        only behavioural change is that 'Flow rate', the return-cooling-water
        flow and the chemicals flow are all derived from ``hu.flow`` rather
        than from ``return_cooling_water.F_mol``.
        """
        self._load_utility_agents()
        cwu = self.cooling_water_utilities
        return_cooling_water, makeup_water, cooling_tower_chemicals = self._ins
        hu = self.create_heat_utility()
        # The stock method calls _load_utility_agents() a second time here,
        # after create_heat_utility(). It is a provable no-op: the method
        # iterates self.other_units and skips self
        # (biosteam/facilities/_cooling_tower.py:83-84), other_units is a
        # frozen snapshot built once with self discarded
        # (biosteam/_system.py:1626-1627, biosteam/_facility.py:48-49), and
        # create_heat_utility() only appends to self.heat_utilities
        # (biosteam/_unit.py:467-474). It is kept solely for line-by-line
        # fidelity with the stock method, so this override differs from it in
        # exactly one place.
        self._load_utility_agents()
        hu.mix_from(cwu)

        # THE FIX. Stock 2.44.3 computed this as
        #     2 * return_cooling_water.F_mol / 4.4e+05
        # in a chained assignment that also wrote the result back into
        # return_cooling_water, so each pass scaled the flow by 4.5455e-6.
        # hu.flow is the molar flow of the mixed cooling utility, i.e. the
        # cooling water the plant actually circulates, and it does not depend
        # on this stream's previous state.
        cooling_water_flow = hu.flow
        self.design_results['Flow rate'] = cooling_water_flow
        cooling_tower_chemicals.imass['Water'] = (
            cooling_water_flow * _CHEMICALS_PER_FLOW)

        # ins[0]/outs[0] are deliberately left at ZERO rather than set to the
        # circulating flow. Three reasons, each measured on biosteam 2.44.3:
        #   1. Nothing reads them. Flow rate, installed_cost, power, the
        #      chemicals flow and makeup/blowdown/evaporation are bit-identical
        #      whether or not ins[0] is written, once the flow comes from
        #      hu.flow.
        #   2. Writing them does NOT help the mass balance. outs[0] is a
        #      flow_proxy of ins[0] (CoolingTower.__init__, _cooling_tower.py:
        #      51-52), so the pair cancels at any value; the unit's residual is
        #      the cooling_tower_chemicals mass either way, exactly as in stock
        #      2.44.3 and in 2.53.11.
        #   3. Setting them re-creates a large phantom feed/product pair -- the
        #      whole plant cooling circulation -- that upstream 2.53.11 removed
        #      on purpose when it cut _N_ins from 3 to 2. On a one-exchanger
        #      test system it took gross system feed mass from 117,990 to
        #      559,878 kg/hr. That would corrupt any mass-based aggregate (the
        #      baseline record's Streams sheet and its F_mass_kg_per_hr column,
        #      water-footprint sums, per-kg LCA normalization over feeds), and
        #      if ins[0] ever picked up a price it would become a cost error:
        #      at price 1e-4 USD/kg, tea.material_cost went from 2,663 to
        #      352,639 USD/hr in that same test.
        # In the stock class these streams had already decayed to ~3e-58 kg/hr,
        # so the existing baseline records contain no such feed; zeroing them
        # keeps it that way. They remain a vestigial closed loop on this unit
        # and should be excluded from feed/product aggregates.
        return_cooling_water.imol[_WATER_CAS] = 0.

        # Unchanged from the stock method below this point.
        self.return_cooling_water.T = hu.inlet_utility_stream.T
        self.evaporation_water.mol[0] = evaporation = hu.flow * self.evaporation
        self.blowdown_water.mol[0] = blowdown = hu.flow * self.blowdown
        self.makeup_water.mol[0] = evaporation + blowdown
        self.evaporation_water.T = self.cooling_water.T = \
            self.blowdown_water.T = hu.outlet_utility_stream.T
        self.evaporation_water.phase = 'g'
        hu.reverse()


def _find_cooling_tower(FE):
    """Return the flowsheet's CoolingTower instance, or raise with context."""
    ct = getattr(FE, 'CT', None)
    if ct is None:
        for unit in getattr(FE, 'unit', ()):
            if isinstance(unit, bst.facilities.CoolingTower):
                return unit
        raise AttributeError(
            "no CoolingTower found on this flowsheet: FE.CT is absent and no "
            "unit is an instance of bst.facilities.CoolingTower. Has the "
            "system been built yet?")
    if not isinstance(ct, bst.facilities.CoolingTower):
        raise TypeError(
            f"FE.CT is a {type(ct).__name__}, not a CoolingTower; refusing to "
            f"swap its class.")
    return ct


def apply_corrected_cooling_tower(FE, verbose: bool = True):
    """
    Swap the flowsheet's cooling tower onto ``CorrectedCoolingTower``.

    Same mechanism as the pellet scenario's boiler swap
    (pellet_scenario_poplar.py:437, ``BT.__class__ = ...``): only ``_design``
    differs, and no attribute layout changes, so reassigning ``__class__`` is
    safe and reversible. Cost items and F_BM are inherited and NOT modified.

    Returns the cooling tower unit. Idempotent: applying twice is a no-op.
    """
    ct = _find_cooling_tower(FE)
    if type(ct) is CorrectedCoolingTower:
        if not hasattr(ct, '_stock_cooling_tower_class'):
            # Swapped by some route other than this function, so revert had no
            # stock class to go back to. Recover it from the MRO.
            ct._stock_cooling_tower_class = type(ct).__mro__[1]
        if verbose:
            print(f"  [cooling tower] {ct.ID} is already a "
                  f"CorrectedCoolingTower; nothing to do.")
        return ct
    stock = type(ct)
    if not hasattr(ct, '_stock_cooling_tower_class'):
        ct._stock_cooling_tower_class = stock
    ct.__class__ = CorrectedCoolingTower
    if verbose:
        before = ct.design_results.get('Flow rate')
        print(f"  [cooling tower] {ct.ID}.__class__ swapped "
              f"{stock.__name__} -> CorrectedCoolingTower "
              f"(biosteam 2.44.3 recursive-flow fix)")
        if before is None:
            print(f"  [cooling tower] no design Flow rate yet, so this unit "
                  f"has not been simulated and nothing has decayed. This is "
                  f"the right time to swap.")
        else:
            # flow_n = (2/4.4e5)**n starting from the agent's 1 kmol/hr, so
            # n = log(flow) / log(2/4.4e5).
            import math
            try:
                passes = math.log(before) / math.log(_CHEMICALS_PER_FLOW)
            except ValueError:
                passes = float('nan')
            print(f"  [cooling tower] pre-swap design Flow rate was "
                  f"{before:.6e} kmol/hr, which is about {passes:.1f} decay "
                  f"pass(es) of the 2.44.3 defect; it is recomputed from the "
                  f"mixed cooling utility on the next simulate()")
        print(f"  [cooling tower] expect a real installed cost, pump/fan "
              f"power and cooling_tower_chemicals flow to appear, which will "
              f"RAISE MESP/MSSP")
    return ct


def revert_cooling_tower(FE, verbose: bool = True):
    """Put the stock CoolingTower class back, for an A/B comparison."""
    ct = _find_cooling_tower(FE)
    stock = getattr(ct, '_stock_cooling_tower_class', None)
    if stock is None:
        if verbose:
            print(f"  [cooling tower] {ct.ID} was never swapped by this "
                  f"module; leaving it as {type(ct).__name__}.")
        return ct
    ct.__class__ = stock
    if verbose:
        print(f"  [cooling tower] {ct.ID} reverted to {stock.__name__}")
    return ct


if __name__ == '__main__':
    # Self-check on a synthetic system -- NOT the corn stover model. Shows the
    # stock class decaying and the corrected class holding steady.
    bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)

    def _run(cls_swap, label, passes=6):
        bst.main_flowsheet.set_flowsheet(bst.Flowsheet(label))
        feed = bst.Stream('feed', Water=5000, Ethanol=500, T=400, phase='l')
        hx = bst.HXutility('H1', ins=feed, outs='cooled', T=320,
                           rigorous=False)
        ct = bst.facilities.CoolingTower('CT')
        if cls_swap:
            ct.__class__ = CorrectedCoolingTower
        sys = bst.System(f'sys_{label}', path=[hx], facilities=[ct])
        print(f"\n  {label}: pass -> Flow rate (kmol/hr), installed USD, kW")
        for i in range(1, passes + 1):
            sys.simulate()
            print(f"    {i}: {ct.design_results['Flow rate']:.6e}  "
                  f"{ct.installed_cost:.6e}  {ct.power_utility.rate:.6e}")
        return ct.design_results['Flow rate']

    stock_flow = _run(False, 'stock')
    fixed_flow = _run(True, 'corrected')
    print(f"\n  stock final flow     : {stock_flow:.6e} kmol/hr")
    print(f"  corrected final flow : {fixed_flow:.6e} kmol/hr")
    assert fixed_flow > 1.0, "corrected flow collapsed; the fix did not work"
    # A real decay test, not just 'smaller than the fixed value': six passes of
    # the defect must land within a factor of two of (2/4.4e5)**6.
    expected = _CHEMICALS_PER_FLOW ** 6
    assert 0.5 * expected < stock_flow < 2.0 * expected, (
        f"stock flow {stock_flow:.6e} is not the expected "
        f"{expected:.6e} after 6 decay passes")
    print("  SELF-CHECK PASSED (synthetic system only).")
