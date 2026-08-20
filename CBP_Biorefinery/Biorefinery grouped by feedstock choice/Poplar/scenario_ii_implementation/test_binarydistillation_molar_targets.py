"""
test_binarydistillation_molar_targets.py

CRITICAL FIX: help(bst.units.BinaryDistillation) confirms y_top/x_bot are
MOLAR fractions -- every test tonight passed MASS fraction targets (0.925,
0.0005, etc.), which BinaryDistillation was silently misinterpreting as
molar. This retests with correctly converted molar-fraction targets before
drawing any final conclusion about whether the shortcut method works here.

Run:
    conda activate py39
    cd .../scenario_ii_implementation
    python3 test_binarydistillation_molar_targets.py
"""

import biosteam as bst
import thermosteam as tmo

bst.settings.set_thermo(["Water", "Ethanol"], cache=True)

MW_ETHANOL = 46.07
MW_WATER = 18.02


def mass_frac_to_mole_frac(mass_frac_ethanol):
    """Convert a binary ethanol/water mass fraction to mole fraction."""
    mol_ethanol = mass_frac_ethanol / MW_ETHANOL
    mol_water = (1 - mass_frac_ethanol) / MW_WATER
    return mol_ethanol / (mol_ethanol + mol_water)


# Kubis's real targets, as given in the paper (mass fraction)
Y_TOP_MASS_TARGET = 0.925
X_BOT_MASS_TARGET = 0.0005

# Correctly converted to molar fraction for BinaryDistillation's actual API
Y_TOP_MOLE_TARGET = mass_frac_to_mole_frac(Y_TOP_MASS_TARGET)
X_BOT_MOLE_TARGET = mass_frac_to_mole_frac(X_BOT_MASS_TARGET)

print(f"Mass fraction {Y_TOP_MASS_TARGET} ethanol -> mole fraction {Y_TOP_MOLE_TARGET:.4f}")
print(f"Mass fraction {X_BOT_MASS_TARGET} ethanol -> mole fraction {X_BOT_MOLE_TARGET:.6f}")
print()


def build_combined_feed():
    wet_vapor = tmo.Stream("wet_ethanol_vapor", Water=6800, Ethanol=2650, phase="g", T=356.0)
    sieve_recycle = tmo.Stream("sieve_recycle", Water=1100, Ethanol=190, phase="l", T=320.0)
    combined = tmo.Stream("combined_equivalent_feed")
    combined.mix_from([wet_vapor, sieve_recycle])
    return combined


def massfrac(stream, chem="Ethanol"):
    return stream.imass[chem] / stream.F_mass if stream.F_mass else 0.0


def molefrac(stream, chem="Ethanol"):
    return stream.imol[chem] / stream.F_mol if stream.F_mol else 0.0


def try_point(y_top_mol, x_bot_mol, P_atm, k=9, label=""):
    feed = build_combined_feed()
    dist, bot = tmo.Stream("distillate"), tmo.Stream("bottoms")
    try:
        D = bst.units.BinaryDistillation(
            None, ins=feed, outs=(dist, bot), LHK=("Ethanol", "Water"),
            y_top=y_top_mol, x_bot=x_bot_mol, k=k, P=P_atm * 101325,
        )
        D.simulate()
        print(f"  {label}: SUCCESS -- N_stages={D.N_stages}")
        print(f"    Achieved: y_top={molefrac(dist):.4f} mol frac "
              f"({massfrac(dist):.4f} mass frac), "
              f"x_bot={molefrac(bot):.6f} mol frac "
              f"({massfrac(bot):.6f} mass frac)")
        return True, D.N_stages
    except Exception as e:
        print(f"  {label}: FAILED -- {e!r}")
        return False, None


if __name__ == "__main__":
    print("=" * 70)
    print("Retesting with corrected MOLAR targets at real Kubis conditions")
    print("=" * 70)
    try_point(Y_TOP_MOLE_TARGET, X_BOT_MOLE_TARGET, P_atm=3.1, k=9,
              label="P=3.1atm, k=9, molar targets (corrected)")

    print()
    print("=" * 70)
    print("Sanity check: also retry the STEP 0 'easy' baseline from the")
    print("continuation test, properly converted this time")
    print("=" * 70)
    easy_y_mol = mass_frac_to_mole_frac(0.60)
    easy_x_mol = mass_frac_to_mole_frac(0.05)
    try_point(easy_y_mol, easy_x_mol, P_atm=1.0, k=9,
              label="P=1.0atm, k=9, 'easy' molar targets (corrected)")
