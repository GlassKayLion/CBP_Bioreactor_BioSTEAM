"""
Replicate Kubis's S2 DCFROR (TEA_Economics_6.22.23.xlsm, sheet 'DCFROI S2') and the
BioSTEAM cash-flow convention seen in baseline_report_2019_ethanol.xlsx, then bridge
Kubis's MESP to Kay's MESP one input / one convention at a time.
Money in USD, gallons in gal/yr.
"""
import numpy as np
from scipy.optimize import brentq

R, TAX, LOAN_R, LOAN_N, EQUITY = 0.10, 0.21, 0.08, 10, 0.40
SPEND = [0.08, 0.60, 0.32]                     # years -2, -1, 0
MACRS7 = [0.1429, 0.2449, 0.1749, 0.1249, 0.0893, 0.0892, 0.0893, 0.0446]
NYR = 30
START_T, START_PROD, START_VAR, START_FIX = 0.25, 0.5, 0.75, 1.0


def pmt(rate, n, pv):
    return pv * rate / (1 - (1 + rate) ** -n)


def npv(mesp, x, m):
    """x: inputs dict; m: method switches dict."""
    FCI, WC = x["FCI"], 0.05 * x["FCI"]
    P = (1 - EQUITY) * FCI
    A = pmt(LOAN_R, LOAN_N, P)
    total_int = A * LOAN_N - P
    dep_base = x["DC"] if m["dep_on_DC"] else FCI
    pv = 0.0
    # ---- construction years -2, -1, 0
    for yr, f in zip((-2, -1, 0), SPEND):
        df = (1 + R) ** -yr
        if m["constr_interest"] == "kubis_total":      # Kubis: total life-of-loan interest x spend fraction
            out = EQUITY * FCI * f + total_int * f
        else:                                          # BioSTEAM: 8 % on that year's loan draw
            out = EQUITY * FCI * f + LOAN_R * P * f
        if yr == -2:
            out += x["land"]
        if yr == 0:
            out += WC
        pv -= out * df
    # ---- operating years 1..30
    principal, loss = P, 0.0
    first_frac = (1 - START_T) + START_T * START_PROD          # 0.875
    var_frac = (1 - START_T) + START_T * START_VAR             # 0.9375
    for k in range(1, NYR + 1):
        sales_f = first_frac if k == 1 else 1.0
        sales = (x["gal"] * mesp + x["byp"]) * sales_f
        if k == 1:
            feed = x["feed"] * (var_frac if m["startup_feed_as_var"] else first_frac)
            other = x["other_var"] * var_frac
        else:
            feed, other = x["feed"], x["other_var"]
        cost = feed + other + x["FOC"]
        pay = A if k <= LOAN_N else 0.0
        interest = LOAN_R * principal if k <= LOAN_N else 0.0
        principal = principal - pay + interest if k <= LOAN_N else 0.0
        dep = dep_base * MACRS7[k - 1] if k <= len(MACRS7) else 0.0
        if m["tax_deducts"] == "interest":                     # Kubis
            net = sales - cost - dep - interest
        else:                                                  # BioSTEAM: full loan payment
            net = sales - cost - dep - pay
        taxable = net + loss
        loss = taxable if taxable < 0 else 0.0
        tax = TAX * taxable if taxable > 0 else 0.0
        cash = sales - cost - tax - pay
        if k == NYR:
            cash += WC
        pv += cash * (1 + R) ** -k
    return pv


def mesp(x, m):
    return brentq(lambda p: npv(p, x, m), 0.0, 10.0, xtol=1e-10)


KUBIS_M = dict(constr_interest="kubis_total", tax_deducts="interest", dep_on_DC=False, startup_feed_as_var=False)
BST_M = dict(constr_interest="bst_draw", tax_deducts="loan_payment", dep_on_DC=True, startup_feed_as_var=True)

# Kubis S2 inputs (DCFROI S2 / OPEX / Revenues, exact cell values)
KUBIS = dict(FCI=276628900.5187993, DC=276628900.5187993, land=1848000.0,
             feed=62871804.69927525, other_var=7349944.895476542, FOC=10660365.456068873,
             byp=45092834.06490395, gal=59.98017117356297e6)

# Kay's 2019 validation build (report + run log)
H, GAL_KG = 8410.0, 0.789 * 3.785411784
eth_kg_h = 21164.5                         # log: ethanol_product.F_mass
pel_kg_h = 29088.038                       # report: PLT_pellet_bagged
feed_price = 81.37 / 907.18474 * 0.8       # $81.37/dry short ton, 20 % moisture
KAY = dict(FCI=287409711.0, DC=(21.5557 + 161.668 + 86.2228) * 1e6, land=0.0,
           feed=104229.16 * H * feed_price, other_var=75799810.0 - 104229.16 * H * feed_price,
           FOC=11302885.0, byp=pel_kg_h * H * 0.166, gal=eth_kg_h * H / GAL_KG)

if __name__ == "__main__":
    k0 = mesp(KUBIS, KUBIS_M)
    print(f"Replica, Kubis inputs + Kubis method   : {k0:.5f}  (Kubis sheet 1.33547)")
    b_full = mesp(KAY, BST_M)
    print(f"Replica, Kay inputs + BioSTEAM method  : {b_full:.5f}  (Kay's run 1.3727)")
    print()
    steps = [("Ethanol output (gal/yr)", "gal"), ("Pellet revenue", "byp"), ("Feedstock cost", "feed"),
             ("Other variable opex", "other_var"), ("Fixed opex", "FOC"), ("Fixed capital (and WC)", "FCI"),
             ("Land", "land")]
    x, m = dict(KUBIS), dict(KUBIS_M)
    prev = k0
    print(f"{'step':52s} {'MESP':>8s} {'delta':>8s}")
    print(f"{'Kubis S2 (Kubis inputs, Kubis DCFROR)':52s} {prev:8.4f}")
    for label, key in steps:
        x[key] = KAY[key]
        if key == "FCI":
            x["DC"] = KAY["FCI"]          # Kubis method depreciates FCI
        v = mesp(x, m); print(f"  input: {label:44s} {v:8.4f} {v-prev:+8.4f}"); prev = v
    x["DC"] = KAY["DC"]
    for label, key, val in [("construction interest: 8 % on each draw", "constr_interest", "bst_draw"),
                            ("tax deducts full loan payment", "tax_deducts", "loan_payment"),
                            ("depreciate depreciable capital, not FCI", "dep_on_DC", True),
                            ("start-up year: feedstock at 93.75 %", "startup_feed_as_var", True)]:
        m[key] = val
        v = mesp(x, m); print(f"  method: {label:43s} {v:8.4f} {v-prev:+8.4f}"); prev = v
    print(f"{'= Kay (Kay inputs, BioSTEAM convention)':52s} {prev:8.4f}")
    # each method switch alone, applied to Kubis's own inputs
    print("\nEach convention alone, on Kubis's own inputs:")
    for label, key, val in [("construction interest: 8 % on each draw", "constr_interest", "bst_draw"),
                            ("tax deducts full loan payment", "tax_deducts", "loan_payment")]:
        mm = dict(KUBIS_M); mm[key] = val
        v = mesp(KUBIS, mm); print(f"  {label:45s} {v:8.4f} {v-k0:+8.4f}")
    print("\nInputs:")
    for k in ("FCI", "DC", "land", "feed", "other_var", "FOC", "byp", "gal"):
        print(f"  {k:10s} Kubis {KUBIS[k]/1e6:9.3f}  Kay {KAY[k]/1e6:9.3f}  (MM)")
