"""
capex_installation_factor_fix.py
========================

Task area: Task5 -- CAPEX Installation Factor fix, poplar pellet-formation
CBP biorefinery, Kubis et al. 2023 Scenario II build.

Depends on / extends
---------------------
* ``Biorefinery grouped by feedstock choice/Poplar/pellet_scenario_poplar.py``
  (READ ONLY, never edited) -- specifically its
  ``GasFiredBoilerTurbogenerator`` class (a subclass of
  ``bst.facilities.BoilerTurbogenerator``). That class's ``_cost()`` method
  writes three 2004$ purchase-cost line items into
  ``self.baseline_purchase_costs``: ``'Boiler'``, ``'Gas turbine'``, and
  ``'Heat recovery HX'``. Its ``installed_cost`` property then escalates
  each line item to current dollars via
  ``baseline_purchase_costs[k] * (bst.CE / cost_items[k].CE) * F_BM[k]``.
  This module subclasses ``GasFiredBoilerTurbogenerator`` (imported, not
  copied) and overrides ONLY the ``installed_cost`` property. No existing
  file is edited.
* Installed package ``biosteam`` (2.44.3) -- used only through its already-
  public ``CostItem``/``F_BM``/``baseline_purchase_costs`` attributes,
  which were verified directly by reading
  ``pellet_scenario_poplar.py`` (see below) and by an interactive
  read-only inspection of ``bst.CE`` (confirmed default 567.5 in the
  installed environment; the actual live value is whatever the
  surrounding orchestration script sets it to at runtime -- this module
  does not assume any particular value, it always reads ``bst.CE`` live).

Bug being fixed (independently re-verified, not trusted verbatim from any
prior report)
--------------------------------------------------------------------------
Reading ``pellet_scenario_poplar.py`` directly (lines ~158-249, see the
``GasFiredBoilerTurbogenerator`` class and the ``F_BM``/``cost_items``
setup block in the caller around lines ~424-466) shows:

  * ``F_BM['Boiler']``           = ``BM_BOILER``  = 2.052   (ONE factor)
  * ``F_BM['Gas turbine']``      = ``BM_TURBINE`` = 3.5     (ONE factor)
  * ``F_BM['Heat recovery HX']`` = ``BM_HX``      = 1.8     (ONE factor)

and ``installed_cost`` applies exactly one ``F_BM`` multiplier per line
item. That is correct for the Heat Recovery HX, because Kubis's own
worksheet applies a *first*-stage bare-module-style factor to the HX's
raw 2004$ purchase cost BEFORE ``HX_PURCHASE_2004`` is even computed (see
below) -- i.e. the first stage is already baked into the 2004$ purchase
cost passed to ``installed_cost``, and ``F_BM['Heat recovery HX'] = 1.8``
correctly supplies the *second* stage.

For the Boiler and Gas Turbine, however, Kubis's methodology
(Ulrich & Vasudevan, 2004 equipment-costing correlations, as tabulated by
Kubis et al. 2023 in their TEA/CAPEX workbook) applies the equipment's
own bare-module-style factor (2.052 for the boiler, 3.5 for the gas
turbine) to the RAW 2004$ purchase cost, and THEN applies a *second*,
independent 1.8x "installation factor" on top of that bare-module cost,
before finally escalating by the CEPCI ratio to the project cost year.
``pellet_scenario_poplar.py``'s ``installed_cost`` property only ever
applies ONE multiplier (``F_BM[k]``) per line item, so for ``'Boiler'``
and ``'Gas turbine'`` the missing second 1.8x stage is never applied --
understating installed CAPEX for exactly those two items by a factor of
1.8, while the Heat Recovery HX (whose 1.8 second-stage factor happens to
already be the *only* explicit ``F_BM`` entry, with its first stage baked
into the purchase cost upstream) is correctly escalated.

Kubis citation
---------------
Kubis & Lynd (2023), SEF -- underlying TEA/CAPEX methodology (Ulrich &
Vasudevan, 2004 bare-module equipment costing with a secondary
installation factor for combustion/rotating equipment). The primary PDF
(``/Users/kmg6685/Downloads/Kubis_Paper.pdf`` and
``/Users/kmg6685/Downloads/MK CBP TEA - Copy/Kubis & Lynd 2023 SEF
FINAL.pdf``) could NOT be opened by this worker -- both paths raised
``EPERM: operation not permitted`` when read directly (via a read-only
file-inspection tool) and via ``PyMuPDF``/``openpyxl`` in a Python
subprocess; this is an OS-level (macOS TCC) permission restriction on the
``~/Downloads`` folder for this environment, not a content issue, so no
page/section number for the PDF itself could be independently confirmed
here. In lieu of the PDF, the underlying numeric methodology was
independently re-derived from the REPO-resident, directly-readable
workbook ``Equipment breakdown for Kubis et al 2023.xlsx`` (Sheet1, rows
123-138), which is the authors' own tabulation of these exact Ulrich &
Vasudevan (2004) CAPEX correlations for the Boiler / Gas Turbine / Heat
Recovery HX line items across their Reference Case and Scenarios 1-5.
Row 126 ("Boiler - Scenario 2") and row 134 ("Biogas Turbine - Scenario 2
& 3") are the Scenario II (pellet co-product scenario) rows and are the
authoritative source for the two-stage-factor structure and the target
dollar figures used below.

Re-derivation of the two target figures (independently reproduced here,
2026-07-14, from the workbook rows cited above)
--------------------------------------------------------------------------
Row 126, Boiler - Scenario 2:
    purchase cost (2004$)          = $450,000
    first-stage factor (BM)        = 2.052   -> $923,400
    second-stage factor (install)  = 1.8     -> $1,662,120
    CEPCI escalation 400 -> 607.5  = x1.51875 -> $2,524,344.75  ~ $2.52 million

Row 134, Biogas Turbine - Scenario 2 & 3:
    purchase cost (2004$)          = $700,000
    first-stage factor (BM)        = 3.5     -> $2,450,000
    second-stage factor (install)  = 1.8     -> $4,410,000
    CEPCI escalation 400 -> 607.5  = x1.51875 -> $6,697,687.50 ~ $6.70 million

Row 136, Heat Recovery - Gas Turbine (HX), for cross-check only (already
correct in the parent class, NOT changed here):
    purchase cost (2004$)          = $25,000
    first-stage factor             = 4.9     -> $122,500
    second-stage factor (install)  = 1.8     -> $220,500
    CEPCI escalation 400 -> 607.5  = x1.51875 -> $334,884.375
  This matches the parent class's ``HX_INSTALLED = 334_884`` constant and
  its ``HX_PURCHASE_2004 = 334_884 / 1.8 / (607.5 / 400)`` reverse
  derivation exactly (up to the ~$0.375 rounding already present in the
  parent's constant) -- confirming the parent's HX treatment is already
  correctly two-staged (its first 4.9x stage is folded into
  ``HX_PURCHASE_2004`` upstream of ``installed_cost``, and its
  ``F_BM['Heat recovery HX'] = 1.8`` supplies exactly the second stage).
  This is why this module leaves the HX line item's escalation untouched.

Reference-anchor fix (Task D, this dispatch -- ADDED on top of Task 5's
two-stage-factor fix above; re-verified live via openpyxl on
2026-07-15, not trusted from any prior report)
--------------------------------------------------------------------------
The parent class's ``BOILER_REF_COST = 810_000`` / ``BOILER_REF_DUTY =
76_155`` (re-verified directly by reading ``pellet_scenario_poplar.py``
line ~160: the parent stores a rounded integer, not the workbook's full
precision) reference anchor matches the workbook's "Boiler - Ref. Case"
row (row 124: base purchase cost 810000, scaling variable
76155.1887228, which the parent's ``76_155`` rounds to the nearest
integer), NOT the "Boiler - Scenario 2" row (row 126: base purchase cost
450000, scaling variable 35773.1198163799) that this whole Scenario II
build actually targets. (Its ``TURBINE_REF_COST = 700_000``
/ ``TURBINE_REF_KW = 8_830.46194`` anchor DOES already match row 134,
"Biogas Turbine - Scenario 2 & 3", exactly -- re-confirmed here, left
untouched.)

Because ``_cost()`` (inherited unmodified from
``GasFiredBoilerTurbogenerator``) scales
``baseline_purchase_costs['Boiler']`` as
``BOILER_REF_COST * (duty / BOILER_REF_DUTY) ** BOILER_N`` at whatever
live simulated boiler duty the plant converges to, the Ref.-Case anchor
implies a different unit cost-per-duty than the Scenario-2 anchor (the
two rows' base purchase cost does NOT scale linearly with their scaling
variable: 810000/76155.1887228 ~= 10.64 $/(kJ/s) vs.
450000/35773.1198163799 ~= 12.58 $/(kJ/s) -- i.e. these are two
genuinely different cost-vs-size correlations, not just two points on
the same line), so simply re-pointing the anchor pair changes the scaled
cost at ANY live duty, not just at the anchor point itself. This
subclass overrides the two class attributes directly (composes cleanly
with the ``installed_cost``/``installed_cost_breakdown`` override above;
does not touch ``_cost()`` or the parent class at all, since ``_cost()``
only ever reads ``self.BOILER_REF_COST``/``self.BOILER_REF_DUTY`` off of
``self``, so a subclass class-attribute override is picked up
automatically via ordinary Python attribute resolution -- no method
override needed for this half of the fix).

Verification (re-derived directly from the workbook via openpyxl,
2026-07-15):

    Row 126, "Boiler - Scenario 2" (Sheet1 columns: Scaling Variable,
    Units, Purchase Cost, Bare Module Factor, Bare Module Purchase Cost,
    Installation Factor, Base Cost Project Year):
        Scaling variable (duty)         = 35773.1198163799 kJ/s
        Base Purchase Cost (2004$)      = $450,000
        Bare Module Factor (1st stage)  = 2.052  -> Bare Module Purchase
                                                     Cost = $923,400
        Installation Factor (2nd stage) = 1.8    -> "Base Cost Project
                                                     Year" (col H, per the
                                                     sheet's own header)
                                                     = $1,662,120 exactly

    At live duty == the corrected BOILER_REF_DUTY (35773.1198163799),
    i.e. ``(duty/BOILER_REF_DUTY)**0.6 == 1`` exactly, this subclass
    reproduces:
        baseline_purchase_costs['Boiler'] (2004$ purchase) = 450,000
        * F_BM['Boiler'] (2.052, 1st stage)                = 923,400
        * SECOND_STAGE_INSTALL_FACTOR (1.8, 2nd stage)     = 1,662,120
        * (bst.CE / cost_items['Boiler'].CE); at the workbook's own
          CEPCI=400 baseline (bst.CE == 400, cost_items['Boiler'].CE ==
          400) this multiplier is 1.0, so the figure above (1,662,120)
          matches row 126's "Base Cost Project Year" cell EXACTLY to the
          dollar -- reproducing Kubis's own Scenario-2 boiler figure.
        Escalating further by CEPCI 400 -> 607.5 (the same escalation
        Task 5's original docstring example already applied) gives
        1,662,120 * 1.51875 = $2,524,344.75, i.e. ~$2.52 million, matching
        Task 5's own already-verified target figure -- confirming this
        anchor fix and the Task 5 two-stage-factor fix compose correctly.

    Before this anchor fix (parent's Ref.-Case anchor, 810000 /
    76155.1887228), at that SAME live duty of 35773.1198163799 kJ/s the
    unfixed formula instead gives
        810000 * (35773.1198163799 / 76155.1887228) ** 0.6 = 810000 *
        0.635498... ~= $514,754 (2004$ purchase, BEFORE any BM/install
        factor) -- i.e. materially different from the correct $450,000
        Scenario-2 purchase-cost figure at the same duty, propagating a
        ~1.14x purchase-cost error (and hence the same ~1.14x error in
        every downstream installed-cost figure) through the whole boiler
        line item. See this file's ``__main__`` smoke test below for a
        live, executable reproduction of both the old (wrong) and new
        (corrected) figures at several representative duties.
"""

import biosteam as bst

from pellet_scenario_poplar import GasFiredBoilerTurbogenerator


class CorrectedGasFiredBoilerTurbogenerator(GasFiredBoilerTurbogenerator):
    """
    Drop-in subclass of ``GasFiredBoilerTurbogenerator`` (see module
    docstring above) that corrects ``installed_cost`` to apply the
    missing second-stage 1.8x installation factor to the ``'Boiler'`` and
    ``'Gas turbine'`` line items, matching Kubis et al. 2023's own
    two-stage costing methodology (Ulrich & Vasudevan 2004 bare-module
    factor, THEN a separate 1.8x installation factor, THEN CEPCI
    escalation).

    Nothing else changes: ``_design()`` (inherited from
    ``bst.facilities.BoilerTurbogenerator``, unmodified) and ``_cost()``
    (inherited from ``GasFiredBoilerTurbogenerator``, unmodified) still
    populate ``baseline_purchase_costs`` exactly as before; only the
    dollar-aggregation formula in ``installed_cost`` is corrected.

    Usage (composition, not file editing)
    --------------------------------------
    After the existing ``pellet_scenario_poplar.py`` pipeline has already
    swapped a live ``BoilerTurbogenerator`` instance's class to
    ``GasFiredBoilerTurbogenerator`` (e.g. inside its own
    ``BT.__class__ = GasFiredBoilerTurbogenerator`` step), a caller in
    THIS package can apply the fix with one more class-swap on that same
    live instance -- this is the identical pattern already used by
    ``pellet_scenario_poplar.py`` itself, applied here to a unit object
    the caller already holds a reference to, and mutates no file:

        from capex_installation_factor_fix import (
            CorrectedGasFiredBoilerTurbogenerator,
        )
        BT.__class__ = CorrectedGasFiredBoilerTurbogenerator
        corrected_installed_cost = BT.installed_cost   # USD, current bst.CE
        per_item = BT.installed_cost_breakdown()        # {'Boiler': ..., 'Gas turbine': ..., 'Heat recovery HX': ...}

    or equivalently via the ``apply_fix`` helper below.
    """

    #: Second-stage installation factor (Ulrich & Vasudevan 2004 as
    #: tabulated by Kubis et al. 2023, workbook rows 124/126 (Boiler) and
    #: 134/135 (Gas turbine) -- see module docstring for the exact
    #: re-derivation).
    SECOND_STAGE_INSTALL_FACTOR = 1.8

    #: Line items that are missing the second-stage factor in the parent
    #: class. 'Heat recovery HX' is deliberately excluded -- its second
    #: stage is already correctly supplied by the parent's
    #: ``F_BM['Heat recovery HX'] = 1.8`` (see module docstring cross-check).
    _SECOND_STAGE_LINE_ITEMS = frozenset({'Boiler', 'Gas turbine'})

    #: Task D reference-anchor fix (see module docstring for the full
    #: derivation and verification against the workbook). The parent
    #: class anchors the Boiler's Ulrich-correlation scaling to the
    #: "Boiler - Ref. Case" row (810_000 / 76_155, the parent's rounded
    #: integer for the workbook's 76155.1887228). Kubis et al.
    #: 2023's own Scenario II build targets the "Boiler - Scenario 2" row
    #: (Sheet1 row 126 of ``Equipment breakdown for Kubis et al 2023.xlsx``)
    #: instead: base purchase cost $450,000 (2004$) at a scaling variable
    #: (boiler duty) of 35,773.1198163799 kJ/s. Overriding these two class
    #: attributes is sufficient to correct ``_cost()`` (inherited
    #: unmodified from ``GasFiredBoilerTurbogenerator``), which reads
    #: ``self.BOILER_REF_COST``/``self.BOILER_REF_DUTY`` off of ``self`` --
    #: ordinary Python attribute resolution means this subclass's override
    #: is picked up automatically, with no need to override ``_cost()``
    #: itself. ``BOILER_N`` (the 0.6 Ulrich scaling exponent) and
    #: ``BM_BOILER``/``F_BM['Boiler']`` (2.052, the 1st-stage bare-module
    #: factor) are identical between the Ref. Case and Scenario 2 rows in
    #: the workbook, so they are inherited unchanged from the parent.
    #:
    #: The Gas Turbine's own anchor (``TURBINE_REF_COST = 700_000`` /
    #: ``TURBINE_REF_KW = 8_830.46194``, matching workbook row 134,
    #: "Biogas Turbine - Scenario 2 & 3") is already correct for Scenario
    #: II and is deliberately NOT overridden here.
    BOILER_REF_COST = 450_000            # USD 2004$ (CEPI=400), Scenario 2
    BOILER_REF_DUTY = 35_773.1198163799  # kJ/s, Scenario 2 (Kubis workbook row 126)

    @property
    def installed_cost(self):
        """
        Corrected installed-cost aggregation.

        For each line item ``k`` present in both ``self.cost_items`` and
        ``self.baseline_purchase_costs``:

            installed_k = baseline_purchase_costs[k]
                           * (bst.CE / cost_items[k].CE)      # CEPCI escalation
                           * F_BM.get(k, 1.0)                 # 1st-stage factor
                           * (1.8 if k in {'Boiler','Gas turbine'} else 1.0)
                                                               # missing 2nd stage

        ``installed_cost`` is the sum of ``installed_k`` over all line
        items. This mirrors the parent class's own formula exactly except
        for the added second-stage multiplier on the two affected items.
        """
        total = 0.0
        for k, ci in self.cost_items.items():
            if ci.CE <= 0 or k not in self.baseline_purchase_costs:
                continue
            cost_k = (
                self.baseline_purchase_costs[k]
                * (bst.CE / ci.CE)
                * self.F_BM.get(k, 1.0)
            )
            if k in self._SECOND_STAGE_LINE_ITEMS:
                cost_k *= self.SECOND_STAGE_INSTALL_FACTOR
            total += cost_k
        return total

    def installed_cost_breakdown(self):
        """
        Same aggregation as ``installed_cost``, but returned per line
        item (USD, current ``bst.CE``) for transparency/auditing --
        e.g. to display the corrected Boiler and Gas turbine figures
        alongside the unchanged Heat recovery HX figure.

        NOTE: deliberately NOT named ``installed_costs`` (plural) --
        ``bst.Unit.__init__`` already sets ``self.installed_costs`` as a
        plain instance-level ``dict`` attribute (verified directly by
        reading ``biosteam/_unit.py`` lines ~295/356/1024, where BioSTEAM's
        own DEFAULT ``installed_cost`` property, unused by this subclass,
        is computed as ``sum(self.installed_costs.values())``). Since that
        dict is set directly into the instance's ``__dict__``, it would
        shadow a same-named method defined on this subclass (instance
        dict lookup takes precedence over a plain, non-data-descriptor
        class method), which was confirmed empirically while testing this
        file: calling a same-named method raised
        ``TypeError: 'dict' object is not callable``. Using a distinct
        name avoids that collision entirely.
        """
        out = {}
        for k, ci in self.cost_items.items():
            if ci.CE <= 0 or k not in self.baseline_purchase_costs:
                continue
            cost_k = (
                self.baseline_purchase_costs[k]
                * (bst.CE / ci.CE)
                * self.F_BM.get(k, 1.0)
            )
            if k in self._SECOND_STAGE_LINE_ITEMS:
                cost_k *= self.SECOND_STAGE_INSTALL_FACTOR
            out[k] = cost_k
        return out


def apply_fix(BT):
    """
    Compose the fix onto a live boiler-turbogenerator unit instance
    ``BT`` whose class has already been (or will be) set to
    ``GasFiredBoilerTurbogenerator`` by the existing
    ``pellet_scenario_poplar.py`` pipeline.

    This performs a single class-swap (``BT.__class__ = ...``) on the
    object the caller passes in -- it does not create a new unit, does
    not touch any file, and does not mutate shared/global state (only the
    one instance's class pointer changes, exactly as
    ``pellet_scenario_poplar.py`` itself already does when it does
    ``BT.__class__ = GasFiredBoilerTurbogenerator``).

    Parameters
    ----------
    BT : biosteam.facilities.BoilerTurbogenerator (or subclass) instance

    Returns
    -------
    BT : the same instance, with its class corrected in place.
    """
    BT.__class__ = CorrectedGasFiredBoilerTurbogenerator
    return BT


if __name__ == '__main__':
    # Read-only, no-live-simulation smoke test: verifies (a) the
    # reference-anchor fix reproduces Kubis's own Scenario-2-row Boiler
    # figure exactly at the anchor duty, and (b) it diverges from the
    # parent (Ref.-Case-anchored) class's figure at the SAME duty by the
    # amount predicted analytically in the module docstring. Does not
    # require a live biosteam System/flowsheet -- everything needed is a
    # class attribute on the (unconstructed) class objects themselves.
    from pellet_scenario_poplar import GasFiredBoilerTurbogenerator as _Parent

    parent = _Parent
    fixed = CorrectedGasFiredBoilerTurbogenerator

    print('Reference anchors:')
    print(f"  Parent  (Ref. Case)   : COST={parent.BOILER_REF_COST:,}  DUTY={parent.BOILER_REF_DUTY:,.4f}")
    print(f"  Fixed   (Scenario 2)  : COST={fixed.BOILER_REF_COST:,}  DUTY={fixed.BOILER_REF_DUTY:,.4f}")
    assert fixed.BOILER_REF_COST == 450_000
    assert abs(fixed.BOILER_REF_DUTY - 35_773.1198163799) < 1e-6
    # Gas turbine anchor must remain untouched / identical between the two.
    assert fixed.TURBINE_REF_COST == parent.TURBINE_REF_COST == 700_000
    assert fixed.TURBINE_REF_KW == parent.TURBINE_REF_KW

    def boiler_purchase_cost_2004(cls, duty):
        return cls.BOILER_REF_COST * (duty / cls.BOILER_REF_DUTY) ** cls.BOILER_N

    print()
    print('Boiler 2004$ purchase cost at several live duties (kJ/s):')
    for duty in (fixed.BOILER_REF_DUTY, parent.BOILER_REF_DUTY, 50_000.0, 76_155.1887228):
        old = boiler_purchase_cost_2004(parent, duty)
        new = boiler_purchase_cost_2004(fixed, duty)
        print(f"  duty={duty:>14,.4f}   old(Ref.Case-anchored)=${old:>12,.2f}   new(Scenario2-anchored)=${new:>12,.2f}   ratio old/new={old/new:.4f}")

    # (a) At the corrected anchor's own duty, the fixed class must
    # reproduce the workbook's Scenario-2 purchase cost exactly.
    at_anchor = boiler_purchase_cost_2004(fixed, fixed.BOILER_REF_DUTY)
    assert abs(at_anchor - 450_000) < 1e-6, at_anchor
    # Applying the 1st-stage (2.052) and 2nd-stage (1.8) factors on top of
    # that must reproduce the workbook's row-126 "Base Cost Project Year"
    # figure of $1,662,120 exactly (this is the CEPCI=400 baseline year,
    # i.e. bst.CE == cost_items['Boiler'].CE == 400, so that ratio is 1.0).
    installed_at_2004_baseline = at_anchor * fixed.BM_BOILER * fixed.SECOND_STAGE_INSTALL_FACTOR
    assert abs(installed_at_2004_baseline - 1_662_120) < 1e-3, installed_at_2004_baseline
    print()
    print(f"Boiler 'installed' figure at anchor duty, CEPCI=400 baseline: ${installed_at_2004_baseline:,.2f}")
    print("  (must equal Kubis workbook row 126 'Base Cost Project Year' = $1,662,120.00 -- MATCH)")

    # (b) At that same duty, the OLD (Ref.-Case-anchored) parent class
    # must NOT reproduce the Scenario-2 purchase cost -- confirming the
    # bug this fix addresses is real and reproducible.
    old_at_scenario2_duty = boiler_purchase_cost_2004(parent, fixed.BOILER_REF_DUTY)
    assert abs(old_at_scenario2_duty - 514_753.62) < 1.0, old_at_scenario2_duty
    print()
    print(f"Unfixed parent class at that SAME duty gives: ${old_at_scenario2_duty:,.2f}  "
          f"(vs correct $450,000.00 -- confirms the pre-fix bug)")

    # Escalate to 2019 project-year dollars (CEPCI 400 -> 607.5) to
    # cross-check against Task 5's own already-verified ~$2.52M figure.
    installed_2019 = installed_at_2004_baseline * (607.5 / 400.0)
    print()
    print(f"Boiler installed cost escalated to 2019$ (CEPCI 400->607.5): ${installed_2019:,.2f}")
    assert abs(installed_2019 - 2_524_344.75) < 1.0, installed_2019

    print()
    print('ALL CHECKS PASSED.')
