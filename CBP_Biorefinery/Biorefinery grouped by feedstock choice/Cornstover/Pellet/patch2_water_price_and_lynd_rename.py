"""
patch2_water_price_and_lynd_rename.py
=====================================

Two independent fixes. Run from the Pellet directory:

    python3 patch2_water_price_and_lynd_rename.py          # apply
    python3 patch2_water_price_and_lynd_rename.py --revert # undo

Each file is backed up to ``<name>.bak_pre_patch2`` before being touched.

FIX 1 -- price the clean-steam feedwater
----------------------------------------
``T6_live_process_water`` (33,182 kg/hr) entered the TEA at price 0. The live
run's own accounting check caught it:

    [WARN] PWC_CACHE: fresh but not cached (missing):
      [('T6_Live_seed_saturated', 1000), ('T6_live_process_water', 33182)]

Cause: ``ProcessWaterCenter._design``
(biosteam/facilities/_process_water_center.py:145-148) scans for unpriced
pure-water feeds ONCE and caches the result; a stream created after that
first scan is never picked up. The patch registers the stream with the PWC
so it is drawn and priced at ``FE.PWC.process_water_price`` -- Kubis OPEX!B25,
2019 basis, set at cbp_etj_biorefinery_cornstover_kubis.py:827. No price is
hardcoded here.

(The companion ``T6_Live_seed_saturated`` phantom is fixed separately, in
recovered_steam_train_cornstover.py: the seed is now built inside a
temporary flowsheet so nothing registers at all.)

FIX 2 -- the 84.9M kJ/hr condenser duty is Lynd 2017, not Kubis
---------------------------------------------------------------
``_KUBIS_REFERENCE_CONDENSER_DUTY_KJ_PER_HR = 84.9e6`` is misnamed. That
figure (-20.3 MMkcal/hr) comes from Lynd 2017's reference-case column
(2 atm, 35 stages). Kubis does not disclose a condenser duty for the revised
Scenario I column (3.1 atm, 24 stages, feeds at 16/10) that this model
implements, so "2.61x Kubis reference" in the run output is really a ratio
against Lynd 2017 -- and against a different column geometry.

This renames the constant and rewords the printed label in every file that
carries it, so the number stops reading as an unclosed Kubis validation gap.
It changes no value and no arithmetic.
"""

import ast
import os
import shutil
import sys

SUFFIX = '.bak_pre_patch2'

# ---- FIX 1 -------------------------------------------------------------
SPLICE = 'tier_b_live_splice_cornstover.py'

W_OLD = """        _fw_pump.simulate()
        # The feedwater pump is a REAL unit and must join the system's unit
        # list."""

W_NEW = """        _fw_pump.simulate()

        # Price this water like any other process water. The PWC scans for
        # unpriced pure-water feeds ONCE and caches the list
        # (biosteam/facilities/_process_water_center.py:145-148), so a
        # stream created after that first scan is invisible to it -- which
        # is why the accounting check reported T6_live_process_water as
        # "fresh but not cached". Registering it here makes the PWC draw it
        # at FE.PWC.process_water_price (Kubis OPEX!B25, 2019 basis, set at
        # cbp_etj_biorefinery_cornstover_kubis.py:827). No price is
        # hardcoded.
        _pwc = getattr(bst.main_flowsheet.unit, 'PWC', None)
        if _pwc is None:
            print("  [recovered steam] WARNING: no PWC on the flowsheet, so "
                  "the clean-steam feedwater stays UNPRICED. Check this "
                  "before trusting the MESP.")
            _water_priced = False
        else:
            if _pwc.process_water_streams is None:
                _pwc.process_water_streams = bst.get_fresh_process_water_streams()
            if not any(s is _process_water
                       for s in _pwc.process_water_streams):
                _pwc.process_water_streams.append(_process_water)
            _water_priced = True
            print(f"  [recovered steam] {_process_water.ID} "
                  f"({_process_water.F_mass:,.0f} kg/hr) registered with "
                  f"{_pwc.ID} at "
                  f"{getattr(_pwc, 'process_water_price', float('nan')):.6g} "
                  f"USD/kg")

        # The feedwater pump is a REAL unit and must join the system's unit
        # list."""

W_FLAG_OLD = "            'process_water_priced': False,"
W_FLAG_NEW = "            'process_water_priced': _water_priced,"

# ---- FIX 2 -------------------------------------------------------------
RENAMES = [
    ('_KUBIS_REFERENCE_CONDENSER_DUTY_KJ_PER_HR',
     '_LYND2017_REFERENCE_CONDENSER_DUTY_KJ_PER_HR'),
    ('x Kubis reference', 'x Lynd 2017 reference-case duty'),
    ("Kubis's  84.9M kJ/hr duty", "Lynd 2017's 84.9M kJ/hr duty"),
    ("Kubis's 84.9M", "Lynd 2017's 84.9M"),
]

RENAME_FILES = [
    'ethanol_only_mesp_cornstover_kubis_wwt_fork.py',
    'ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost.py',
    'kubis_saf_biorefinery.py',
    'ethanol_only_mesp_cornstover_full_scenario_ii.py',
    'saf_config_a_2024_solids_bt_full_wwt.py',
    'check_reflux.py',
]

NOTE = """# NOTE: this 84.9e6 kJ/hr (-20.3 MMkcal/hr) figure is from LYND 2017's
# reference-case rectification column (2 atm, 35 stages), NOT from Kubis.
# Kubis does not disclose a condenser duty for the revised Scenario I column
# (3.1 atm, 24 stages, feeds at 16/10) that this model implements, so any
# ratio against it is a comparison with Lynd 2017 across a different column
# geometry -- not an open Kubis validation gap.
"""


def _write_checked(path, new_text):
    """Write, then ast.parse. Roll the file back if it no longer parses.

    A rename can break syntax: "Kubis's" -> "Lynd 2017's" inside a
    SINGLE-quoted string leaves an unescaped apostrophe. Caught by testing
    this patch against a synthetic file; validating is cheaper than
    assuming every occurrence sits in a double-quoted string.
    """
    original = open(path).read()
    open(path, 'w').write(new_text)
    try:
        ast.parse(new_text)
    except SyntaxError as e:
        open(path, 'w').write(original)
        return f"REVERTED -- the edit broke syntax (line {e.lineno}: {e.msg})"
    return None


def _backup(path):
    bak = path + SUFFIX
    if not os.path.isfile(bak):
        shutil.copy2(path, bak)
        return f"backed up -> {os.path.basename(bak)}"
    return "backup already existed"


def revert():
    n = 0
    for name in [SPLICE] + RENAME_FILES:
        bak = name + SUFFIX
        if os.path.isfile(bak):
            shutil.copy2(bak, name)
            print(f"  reverted {name}")
            n += 1
    if not n:
        sys.exit("No .bak_pre_patch2 backups found; nothing to revert.")
    print(f"\nReverted {n} file(s).")


def main():
    if '--revert' in sys.argv:
        revert()
        return

    # --- FIX 1 ---
    if not os.path.isfile(SPLICE):
        sys.exit(f"ERROR: {SPLICE} not found. Run from the Pellet directory.")
    text = open(SPLICE).read()
    if 'registered with' in text and 'process_water_streams' in text:
        print(f"{SPLICE}: already has the water-pricing fix; skipped.")
    elif text.count(W_OLD) != 1 or text.count(W_FLAG_OLD) != 1:
        sys.exit(
            f"ERROR in {SPLICE}: expected 1 occurrence of each water-fix "
            f"anchor, found {text.count(W_OLD)} and "
            f"{text.count(W_FLAG_OLD)}. Apply "
            f"patch_tier_b_recovered_steam.py first. Nothing modified.")
    else:
        print(f"{SPLICE}: {_backup(SPLICE)}")
        problem = _write_checked(
            SPLICE, text.replace(W_OLD, W_NEW).replace(W_FLAG_OLD, W_FLAG_NEW))
        print(f"  {problem if problem else 'water pricing applied'}")
        if problem:
            sys.exit("Aborting: the splice edit did not parse.")

    # --- FIX 2 ---
    print()
    for name in RENAME_FILES:
        if not os.path.isfile(name):
            print(f"{name}: not present, skipped")
            continue
        t = open(name).read()
        hits = {o: t.count(o) for o, _ in RENAMES if t.count(o)}
        if not hits:
            print(f"{name}: nothing to rename (already done?)")
            continue
        print(f"{name}: {_backup(name)}")
        for old, new in RENAMES:
            t = t.replace(old, new)
        # Put the provenance note above the constant, once.
        marker = '_LYND2017_REFERENCE_CONDENSER_DUTY_KJ_PER_HR = 84.9e6'
        if marker in t and NOTE not in t:
            t = t.replace(marker, NOTE + marker, 1)
        problem = _write_checked(name, t)
        print(f"  {problem if problem else f'renamed: {hits}'}")

    print("\nDone. No value or arithmetic changed by FIX 2 -- only the name "
          "and the printed label.")
    print("Re-run ethanol_only_mesp_cornstover_kubis_wwt_fork.py; the MESP "
          "should rise slightly as the feedwater is now paid for.")


if __name__ == '__main__':
    main()
