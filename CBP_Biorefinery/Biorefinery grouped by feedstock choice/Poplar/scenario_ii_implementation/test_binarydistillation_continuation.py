"""
test_binarydistillation_continuation.py

Different from every prior test tonight: instead of holding the hard
target (y_top=0.925, x_bot=0.0005) fixed and varying pressure or k, this
starts from a deliberately EASY target at 1 atm (confirmed-working
baseline) and walks BOTH pressure and target purity toward the real Kubis
values together, in small steps -- checking convergence at every step to
find exactly where it breaks, rather than only knowing it fails at the
endpoint.

Run:
    conda activate py39
    cd .../scenario_ii_implementation
    python3 test_binarydistillation_continuation.py
"""

import biosteam as bst
import thermosteam as tmo

bst.settings.set_thermo(["Water", "Ethanol"], cache=True)

# Real Kubis targets -- where we're trying to get to
Y_TOP_FINAL = 0.925
X_BOT_FINAL = 0.0005
P_FINAL_ATM = 3.1

# Easy starting point -- confirmed-achievable, not from the paper
Y_TOP_START = 0.60
X_BOT_START = 0.05
P_START_ATM = 1.0

K = 9  # already confirmed to be a genuinely high, properly-computed reflux


def build_combined_feed():
    wet_vapor = tmo.Stream("wet_ethanol_vapor", Water=6800, Ethanol=2650, phase="g", T=356.0)
    sieve_recycle = tmo.Stream("sieve_recycle", Water=1100, Ethanol=190, phase="l", T=320.0)
    combined = tmo.Stream("combined_equivalent_feed")
    combined.mix_from([wet_vapor, sieve_recycle])
    return combined


def massfrac(stream, chem="Ethanol"):
    return stream.imass[chem] / stream.F_mass if stream.F_mass else 0.0


def try_point(y_top, x_bot, P_atm, k=K):
    feed = build_combined_feed()
    dist, bot = tmo.Stream("distillate"), tmo.Stream("bottoms")
    try:
        D = bst.units.BinaryDistillation(
            None, ins=feed, outs=(dist, bot), LHK=("Ethanol", "Water"),
            y_top=y_top, x_bot=x_bot, k=k, P=P_atm * 101325,
        )
        D.simulate()
        return True, D.N_stages, massfrac(dist), massfrac(bot)
    except Exception as e:
        return False, None, None, None


def main():
    print("=" * 70)
    print("STEP 0 -- confirm the easy baseline actually works")
    print("=" * 70)
    ok, n, y, x = try_point(Y_TOP_START, X_BOT_START, P_START_ATM)
    if not ok:
        print(f"  FAILED even at the easy baseline (y_top={Y_TOP_START}, "
              f"x_bot={X_BOT_START}, P={P_START_ATM} atm). Something more "
              f"fundamental is wrong -- stop here and report this exact "
              f"failure rather than continuing.")
        return
    print(f"  Baseline OK: N_stages={n}, y_top={y:.4f}, x_bot={x:.4f}\n")

    print("=" * 70)
    print("STEP 1 -- walk both pressure and targets toward Kubis's real")
    print("values together, in 10 steps, reporting every step")
    print("=" * 70)

    n_steps = 10
    last_success = None
    for i in range(n_steps + 1):
        frac = i / n_steps
        y_top = Y_TOP_START + frac * (Y_TOP_FINAL - Y_TOP_START)
        x_bot = X_BOT_START + frac * (X_BOT_FINAL - X_BOT_START)
        P_atm = P_START_ATM + frac * (P_FINAL_ATM - P_START_ATM)

        ok, n, y, x = try_point(y_top, x_bot, P_atm)
        if ok:
            print(f"  step {i:>2}/{n_steps} (frac={frac:.1f}): y_top_target={y_top:.4f} "
                  f"x_bot_target={x_bot:.5f} P={P_atm:.2f}atm -> SUCCESS "
                  f"N_stages={n}")
            last_success = (i, frac, y_top, x_bot, P_atm, n)
        else:
            print(f"  step {i:>2}/{n_steps} (frac={frac:.1f}): y_top_target={y_top:.4f} "
                  f"x_bot_target={x_bot:.5f} P={P_atm:.2f}atm -> FAILED "
                  f"(stages > 100)")

    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    if last_success is None:
        print("Failed at step 0 already (frac=0.0) -- shouldn't happen "
              "given STEP 0 passed; something is inconsistent, worth "
              "reporting exactly as printed above.")
    elif last_success[0] == n_steps:
        print("Succeeded all the way to the real Kubis target! "
              "N_stages at the endpoint:", last_success[5])
    else:
        i, frac, y_top, x_bot, P_atm, n = last_success
        print(f"Got as far as step {i}/{n_steps} (frac={frac:.1f}) before "
              f"failing on the next step. Last successful point: "
              f"y_top_target={y_top:.4f}, x_bot_target={x_bot:.5f}, "
              f"P={P_atm:.2f} atm, N_stages={n}.")
        print("This tells us specifically how close to the real target "
              "the shortcut method can actually get -- worth reporting "
              "this exact breakpoint rather than just 'it fails'.")


if __name__ == "__main__":
    main()
