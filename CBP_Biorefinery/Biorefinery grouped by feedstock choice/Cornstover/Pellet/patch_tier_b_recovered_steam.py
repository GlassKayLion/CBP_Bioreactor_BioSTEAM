"""
patch_tier_b_recovered_steam.py
===============================

Applies the demand-first recovered-steam train to
``tier_b_live_splice_cornstover.py``.

Run it from the Pellet directory:

    python3 patch_tier_b_recovered_steam.py          # apply
    python3 patch_tier_b_recovered_steam.py --revert # undo

It backs up to ``tier_b_live_splice_cornstover.py.bak_pre_recovered_steam``
before touching anything, matching the ``.bak_pre_*`` convention already in
that folder, so reverting is a file copy.

WHAT IT CHANGES
---------------
The current order (tier_b_live_splice_cornstover.py:1080-1089) sizes the
clean steam from the SUPPLY and then buys the energy:

    clean_steam      = generate_clean_steam(Q_recovered, ...)   # HXutility!
    steam_compressor = compress_clean_steam(clean_steam, ...)
    feed_pump        = build_pasteurization_feed_pump(slurry_live, ...)
    steam_hx, required_steam_flow = build_pasteurization_steam_heater(
        steam_compressor.outs[0], feed_pump.outs[0], ...)

`clean_steam_generator.generate_clean_steam` (:97-111) builds a standalone
`bst.HXutility`, which BUYS its duty, so the condenser duty is used only as a
number to size the flow while the energy comes from purchased steam -- and the
rectification condenser separately dumps its real duty to cooling water. The
flow is scaled to the available supply rather than the pasteurization demand.

After this patch the order is inverted and the linkage is real:

    feed_pump            -> pasteurization demand is known first
    required_steam_flow  -> sizes the clean water
    SteamGeneratingCondenser on rect._D -> the condenser BOILS that water
    compressor           -> 1.2 atm / 122.6 C (shared module's own constants)
    heater               -> HXprocess on the REAL compressed stream

SCOPE -- SINGLE-FEED PATH ONLY
------------------------------
This applies when ``use_two_feed_column=False`` (the default, line 706). The
two-feed ``RectificationColumn``'s condenser is a real ``bst.HXprocess``, not
a ``BinaryDistillation`` auxiliary ``HXutility``, so the swap does not apply
there; the patched code falls back to the original behaviour and says so.

WHY ``rect._D`` AND NOT ``rect``
--------------------------------
``RectificationColumnBD.condenser`` is a ``_CondenserProxy``
(rectification_column_binarydistillation_adapter.py:105-111, :211), not the
real condenser. The real ``BinaryDistillation`` is ``rect._D`` and its real
condenser is ``rect._D.condenser``. Passing ``rect`` would patch the proxy.

NOT INCLUDED, deliberately
--------------------------
* The recycled-water preheater (33 -> 50 C into the slurry mixer). It belongs
  upstream of pasteurization, not on this steam train, and wiring it creates a
  recycle that needs a tear stream. ``build_recycled_water_preheater`` is in
  recovered_steam_train_cornstover.py when you want it.
* Pricing the process water, and closing the condensate loop. Both are still
  open; the makeup water enters at price 0.
"""

import os
import shutil
import sys

TARGET = 'tier_b_live_splice_cornstover.py'
BACKUP = TARGET + '.bak_pre_recovered_steam'

OLD2 = ("            + [clean_steam.source, steam_compressor, feed_pump, "
        "steam_hx]")
NEW2 = ("            + _steam_source_units + [steam_compressor, feed_pump, "
        "steam_hx]")

OLD = """    clean_steam = generate_clean_steam(Q_recovered, ID='T6_live_clean_steam')
    steam_compressor = compress_clean_steam(clean_steam, ID_prefix='T6_LiveSteamRec')
    steam_compressor.simulate()

    feed_pump = build_pasteurization_feed_pump(slurry_live, ID='T6_LivePastFeedPump')
    feed_pump.simulate()

    steam_hx, required_steam_flow = build_pasteurization_steam_heater(
        steam_compressor.outs[0], feed_pump.outs[0], ID='T6_LivePastSteamHX',
    )
"""

NEW = """    # --- DEMAND-FIRST RECOVERED STEAM (patched) -------------------------
    # The pasteurization demand is computed BEFORE any steam is generated,
    # and the condenser duty is transferred to the water through a real
    # exchanger energy balance rather than bought from a utility. See
    # steam_generating_condenser_cornstover.py and
    # recovered_steam_train_cornstover.py for the full rationale and for the
    # two constraints this ordering exists to satisfy.
    feed_pump = build_pasteurization_feed_pump(slurry_live, ID='T6_LivePastFeedPump')
    feed_pump.simulate()

    _use_recovered_steam = not use_two_feed_column
    if _use_recovered_steam:
        from recovered_steam_train_cornstover import (
            required_recovered_steam_flow, build_recovered_steam_heater,
            _compressed_steam_seed, P_PASTEURIZATION_ATM, ETA_ISENTROPIC,
            T_RECYCLED_WATER_IN,
        )
        from steam_generating_condenser_cornstover import (
            install_steam_generating_condenser,
        )

        # 1. DEMAND. A seed at the compressor's real outlet state, derived by
        #    compressing saturated 1 atm steam rather than hardcoded.
        _seed = _compressed_steam_seed('T6_Live')
        required_steam_flow = required_recovered_steam_flow(
            _seed, feed_pump.outs[0])
        print(f"  [recovered steam] pasteurization demand = "
              f"{required_steam_flow:,.1f} kg/hr "
              f"(supply-sized would have been "
              f"{Q_recovered / 2.4e3:,.0f} kg/hr order-of-magnitude)")

        # 2. Clean water fixed to that demand, with a real source so it is
        #    registered as a system feed.
        _process_water = bst.Stream(
            'T6_live_process_water', Water=required_steam_flow,
            units='kg/hr', T=T_RECYCLED_WATER_IN, P=101325.)
        _fw_pump = bst.units.Pump(
            'T6_LiveCleanSteamFeedPump', ins=_process_water,
            outs='T6_live_process_water_pumped', P=101325.)
        _fw_pump.simulate()
        # The feedwater pump is a REAL unit and must join the system's unit
        # list. The steam-generating condenser does NOT: it is an auxiliary
        # of rect._D, which is already added via rect_units.
        _steam_source_units = [_fw_pump]

        # 3. THE LINKAGE. rect._D is the real BinaryDistillation;
        #    rect.condenser is only a _CondenserProxy (adapter :211).
        _sgc = install_steam_generating_condenser(rect._D, _fw_pump.outs[0])
        rect._D.simulate()
        # Refresh the adapter's proxy so rect.condenser reflects the new unit.
        try:
            rect.simulate()
        except Exception as _e:
            print(f"  [recovered steam] NOTE: rect.simulate() after the swap "
                  f"raised {_e!r}; rect._D was simulated directly.")

        steam_compressor = bst.units.IsentropicCompressor(
            'T6_LiveSteamRec_Compressor', ins=_sgc.outs[1],
            outs='T6_LiveSteamRec_compressed_steam',
            P=P_PASTEURIZATION_ATM * 101325., eta=ETA_ISENTROPIC, vle=True)
        steam_compressor.simulate()

        steam_hx = build_recovered_steam_heater(
            steam_compressor.outs[0], feed_pump.outs[0],
            ID='T6_LivePastSteamHX')
        steam_hx.simulate()

        # The water-side train MUST be simulated after the column; this
        # raises if any unit on the steam path ran against a stale state.
        _sgc.assert_water_side_current()

        print(f"  [recovered steam] condenser duty "
              f"{(_sgc.Q_residual - _sgc.Q_to_water) / 1e6:,.3f} GJ/hr; "
              f"to water {_sgc.Q_to_water / 1e6:,.3f}; residual to cooling "
              f"{_sgc.Q_residual / 1e6:,.3f}; shortfall "
              f"{_sgc.shortfall / 1e6:,.3f}; approach "
              f"{_sgc.approach_K:+.2f} K")
        print(f"  [recovered steam] compressor {steam_compressor.outs[0].T - 273.15:.2f} C, "
              f"{steam_compressor.power_utility.rate:,.1f} kW "
              f"(was ~1,282 kW supply-sized)")
        print(f"  [recovered steam] pasteurization heater heat_utilities = "
              f"{steam_hx.heat_utilities} (empty = no utility steam bought)")
        report['tier_b_recovered_steam'] = {
            'required_steam_flow_kg_hr': required_steam_flow,
            'Q_to_water_kJ_per_hr': _sgc.Q_to_water,
            'Q_residual_kJ_per_hr': _sgc.Q_residual,
            'shortfall_kJ_per_hr': _sgc.shortfall,
            'approach_K': _sgc.approach_K,
            'compressor_kW': steam_compressor.power_utility.rate,
            'condenser_area_ft2': _sgc.design_results.get('Area'),
            'process_water_kg_hr': _process_water.F_mass,
            'process_water_priced': False,
            'condensate_loop_closed': False,
        }
    else:
        # Two-feed path: RectificationColumn's condenser is a real
        # bst.HXprocess, not a BinaryDistillation auxiliary HXutility, so the
        # steam-generating swap does not apply. Original behaviour, stated
        # plainly rather than silently.
        print("  [recovered steam] SKIPPED: use_two_feed_column=True uses an "
              "HXprocess condenser, which this patch does not handle. Falling "
              "back to the ORIGINAL supply-sized generate_clean_steam(), "
              "which buys its duty from a utility.")
        clean_steam = generate_clean_steam(Q_recovered, ID='T6_live_clean_steam')
        _steam_source_units = [clean_steam.source]
        steam_compressor = compress_clean_steam(clean_steam, ID_prefix='T6_LiveSteamRec')
        steam_compressor.simulate()
        steam_hx, required_steam_flow = build_pasteurization_steam_heater(
            steam_compressor.outs[0], feed_pump.outs[0], ID='T6_LivePastSteamHX',
        )
    # --- end demand-first recovered steam -------------------------------
"""


def main():
    revert = '--revert' in sys.argv
    if not os.path.isfile(TARGET):
        sys.exit(f"ERROR: {TARGET} not found. Run this from the Pellet "
                 f"directory.")

    if revert:
        if not os.path.isfile(BACKUP):
            sys.exit(f"ERROR: no backup at {BACKUP}; nothing to revert to.")
        shutil.copy2(BACKUP, TARGET)
        print(f"Reverted {TARGET} from {BACKUP}.")
        return

    text = open(TARGET).read()

    if NEW.split('\n')[1] in text:
        sys.exit("Already patched (the demand-first block is present). "
                 "Use --revert first if you want to re-apply.")

    count = text.count(OLD)
    count2 = text.count(OLD2)
    if count != 1 or count2 != 1:
        sys.exit(
            f"ERROR: expected exactly 1 occurrence of each target "
            f"(generation block: {count}, unit-list line: {count2}). The "
            f"file has changed since this patch was written (it was built "
            f"against md5 4b3432161f325c36f8e3bec540c7e98a). Nothing was "
            f"modified.")

    if not os.path.isfile(BACKUP):
        shutil.copy2(TARGET, BACKUP)
        print(f"Backed up {TARGET} -> {BACKUP}")
    else:
        print(f"Backup already exists at {BACKUP}; left as is.")

    open(TARGET, 'w').write(text.replace(OLD, NEW).replace(OLD2, NEW2))
    print(f"Patched {TARGET}.")
    print("\nThis applies on the single-feed path (use_two_feed_column=False, "
          "the default).\nThe two-feed path falls back to the original code "
          "and says so at runtime.")
    print("\nStill open and NOT addressed by this patch:")
    print("  - the process water enters at price 0 (no define_utility)")
    print("  - the condensate loop is not closed (heater outs[0] has no sink)")
    print("  - the recycled-water preheater (33 -> 50 C) is not wired in")


if __name__ == '__main__':
    main()
