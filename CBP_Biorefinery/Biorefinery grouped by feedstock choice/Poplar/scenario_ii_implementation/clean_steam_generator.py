"""
clean_steam_generator.py

Fixes a real, confirmed problem: steam_recovery_compressor.py takes the
REAL rectification-column condensate directly (at 3.1 atm) and asks an
IsentropicCompressor to bring it to 1.2 atm -- a pressure DECREASE, not the
compression Kubis describes. Confirmed live: BioSTEAM didn't error, it
silently computed a physically backwards expansion (compressor produced
power instead of consuming it, outlet cooled from 110.1 C to 83.0 C,
opposite of Kubis's target: compression that HEATS low-pressure steam up
to 124 C).

Kubis's actual mechanism (p. 3843-3844): the condensing duty boils a
SEPARATE, clean water stream at low pressure into saturated steam; THAT
steam is what gets compressed to 1.2 atm / 124 C for pasteurization
injection -- not the real ethanol/water condensate itself (which would
also contaminate the corn stover slurry with ethanol if injected directly).

This module generates that clean steam stream, sized so it absorbs the
SAME real duty magnitude the rectification column's condenser recovers
(read dynamically from rect.condenser.Q -- never hardcoded), at a starting
pressure genuinely below the compressor's 1.2 atm target, so passing it to
the EXISTING, UNMODIFIED build_steam_recovery_compressor() performs a real
compression this time.

Interface:
    generate_clean_steam(Q_recovered, P_low_atm=1.0) -> bst.Stream
        Q_recovered : float, kJ/hr, the duty to absorb (from
                      rect.condenser.Q -- note sign: condenser Q is
                      typically negative (heat REMOVED from the process
                      side); this function expects the POSITIVE magnitude
                      to be absorbed by the clean water side, so pass
                      abs(rect.condenser.Q) or verify sign convention
                      directly before use -- see the __main__ smoke test.
        P_low_atm : starting pressure for the clean steam, must be BELOW
                    steam_recovery_compressor.py's P_PASTEURIZATION_ATM
                    (1.2 atm) for the downstream compressor to perform a
                    real compression. Default 1.0 atm -- with the feed
                    stream rigorously flashed to its true saturation
                    temperature (see `rigorous=True` below), this gives
                    clean superheated vapor (phase='g', vapor_fraction=1.0)
                    with a compressor outlet of ~122.6 C, within 1.4 C of
                    Kubis's 124 C target -- consistent with
                    steam_recovery_compressor.py's own independent
                    re-derivation (122.59 C) for this exact case. An
                    earlier pass concluded 0.4 atm was correct instead;
                    that conclusion relied on a non-rigorous flash that
                    left the feed's T attribute at the unflashed inlet
                    value, corrupting the compressor's entropy calc -- see
                    the `rigorous=True` comment in generate_clean_steam().

Then feed the RETURNED stream into the existing, unmodified
build_steam_recovery_compressor(clean_steam) -- no changes to that file.
"""

import biosteam as bst
import thermosteam as tmo

P_LOW_DEFAULT_ATM = 1.0  # CORRECTED (see rigorous=True fix above): the
# earlier "0.4 atm is correct" conclusion was itself an artifact of the
# non-rigorous-flash bug -- it fed the compressor a feed stream stuck at
# T=25 C instead of the true saturation T, corrupting the entropy
# calculation. Once the feed is properly flashed (rigorous=True,
# verified to agree exactly with a manual .vle() flash), 1.0 atm gives
# clean superheated vapor (phase='g', vapor_fraction=1.0) with a
# compressor outlet of ~122.6 C -- within 1.4 C of Kubis's 124 C target,
# and consistent with steam_recovery_compressor.py's own independent
# re-derivation (122.59 C) for compressing 1 atm/100 C saturated steam
# to 1.2 atm at eta=0.75. 0.4 atm, once correctly flashed, overshoots to
# ~217.7 C -- not a match for the target.


def generate_clean_steam(Q_recovered_kJ_per_hr, P_low_atm=P_LOW_DEFAULT_ATM,
                          ID='clean_steam_source'):
    """
    Builds a pure-water stream and heats it (via an HXutility duty target)
    at P_low_atm until it absorbs Q_recovered_kJ_per_hr, producing
    saturated/superheated steam at that pressure -- ready to feed into the
    existing compressor step unchanged.
    """
    if Q_recovered_kJ_per_hr <= 0:
        raise ValueError(
            f"Q_recovered_kJ_per_hr must be positive (the magnitude of duty "
            f"to absorb); got {Q_recovered_kJ_per_hr}. If you passed "
            f"rect.condenser.Q directly, check its sign convention first -- "
            f"condenser duties are often reported as negative (heat "
            f"REMOVED from the process side); pass abs(rect.condenser.Q) "
            f"if that's the case."
        )

    feed_water = bst.Stream(f'{ID}_feed_water', Water=1.0, units='kg/hr',
                             T=298.15, P=P_low_atm * 101325)

    # Seed a generous initial mass flow, then scale it to hit the target
    # duty exactly via a direct enthalpy balance -- avoids an iterative
    # solve for what is a simple single-stream heating problem.
    heater = bst.HXutility(
        f'{ID}_heater', ins=feed_water, outs=f'{ID}_steam',
        T=None, V=1.0,  # target: fully vaporized (saturated steam) at P_low_atm
        rigorous=True,  # REQUIRED: non-rigorous mode leaves .T at the inlet
        # value (silently mislabeling phase='g' without actually flashing to
        # the true saturation temperature) -- confirmed directly against a
        # manual .vle(V=1.0, P=P_low_atm) flash, which agrees exactly with
        # rigorous=True and disagrees with the non-rigorous default. This
        # corrupts the entropy IsentropicCompressor computes downstream,
        # since it reads T off this stream -- e.g. at 0.4 atm the
        # non-rigorous feed reports T=25 C (the unflashed inlet T) instead
        # of the true 76.2 C saturation point, producing a compressor
        # result that looked plausible but was not physically grounded.
    )
    heater.simulate()

    # H_out - H_in per unit mass at the current (arbitrary seed) flow rate
    # gives the specific duty; scale flow to match the real target duty.
    duty_per_kg_at_seed_flow = heater.outs[0].H - heater.ins[0].H
    if duty_per_kg_at_seed_flow <= 0:
        raise RuntimeError(
            "Computed non-positive specific duty for vaporizing the clean "
            "water stream -- something is wrong with the seed stream setup, "
            "not the target duty. Investigate before trusting this result."
        )
    scale_factor = Q_recovered_kJ_per_hr / duty_per_kg_at_seed_flow
    feed_water.F_mass = feed_water.F_mass * scale_factor
    heater.simulate()

    achieved_duty = heater.outs[0].H - heater.ins[0].H
    print(f"  Clean steam generated: {feed_water.F_mass:,.1f} kg/hr at "
          f"{P_low_atm} atm, T={heater.outs[0].T-273.15:.1f} C, "
          f"achieved duty={achieved_duty:,.0f} kJ/hr "
          f"(target {Q_recovered_kJ_per_hr:,.0f} kJ/hr)")
    return heater.outs[0]


def compress_clean_steam(clean_steam_stream, ID_prefix='SteamRec'):
    """
    Compresses an already-pure-vapor clean steam stream directly, skipping
    build_steam_recovery_compressor's PhaseSplitter step -- that step exists
    to handle the REAL, genuinely mixed-phase condensate from the old
    design; it's unnecessary (and errors: 'number of phases in feed must
    equal number of outlets') for clean steam that's already 100% vapor by
    construction, confirmed via a real run.

    Imports P_PASTEURIZATION_ATM and ETA_ISENTROPIC directly from
    steam_recovery_compressor.py rather than duplicating them, so this
    stays consistent with that file's settings if they're ever changed.
    """
    from steam_recovery_compressor import P_PASTEURIZATION_ATM, ETA_ISENTROPIC

    compressor = bst.IsentropicCompressor(
        f'{ID_prefix}_Compressor', ins=clean_steam_stream,
        outs=f'{ID_prefix}_compressed_steam',
        P=P_PASTEURIZATION_ATM * 101325.0, eta=ETA_ISENTROPIC, vle=True,
    )
    return compressor


if __name__ == "__main__":
    bst.settings.set_thermo(["Water", "Ethanol"], cache=True)

    from rectification_column_binarydistillation_adapter import RectificationColumnBD
    from steam_recovery_compressor import build_steam_recovery_compressor

    vapor_feed = bst.Stream("wet_ethanol_vapor", Water=6800, Ethanol=2650, phase="g", T=356.0)
    sieve_recycle = bst.Stream("sieve_recycle", Water=1100, Ethanol=190, phase="l", T=320.0)

    rect = RectificationColumnBD(
        "T6_RectificationColumn", ins=[vapor_feed, sieve_recycle],
        outs=("T6_ethanol_rich_vapor", "T6_recycle_process_water"),
    )
    rect._solve_composition_targets()

    Q_real = rect.condenser.Q
    print(f"Real condenser Q (raw, as reported): {Q_real:,.0f} kJ/hr")
    Q_to_absorb = abs(Q_real)
    print(f"Using magnitude: {Q_to_absorb:,.0f} kJ/hr\n")

    clean_steam = generate_clean_steam(Q_to_absorb)  # uses P_LOW_DEFAULT_ATM

    print("\nCompressing clean steam directly (no phase-splitter needed):")
    comp = compress_clean_steam(clean_steam)
    comp.simulate()
    print(f"  Compressor outlet: P={comp.outs[0].P/101325:.2f} atm, "
          f"T={comp.outs[0].T-273.15:.1f} C (target ~124 C)")
    print(f"  Compressor power: {comp.power_utility}")
    print(f"  (should now show POSITIVE consumption, not production -- "
          f"a real compression this time)")
