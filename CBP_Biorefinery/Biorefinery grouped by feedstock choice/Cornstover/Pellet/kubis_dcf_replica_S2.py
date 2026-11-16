"""Replicates Kubis TEA_Economics_6.22.23.xlsm 'DCFROI S2' rows 51-82 cell by cell,
to test what MESP the sheet gives with the construction-year interest rows (C56:E56) changed.
Inputs are the sheet's own cached values (B4, B6-B8, B12-B19, B35-B44, G59, OPEX!I34)."""
import numpy as np
from scipy.optimize import brentq

B4 = 276628900.5187993        # FCI (=TCI!F42)
B7 = 7349944.895476542        # other variable opex (=OPEX!F69)
B8 = 10660365.456068873       # fixed opex (=OPEX!H79)
I34 = 62871804.69927525       # feedstock (OPEX!I34)
G59 = 45092834.06490395       # by-product credit (Revenues!E30+G30)
B12, B15, B16 = 0.4, 0.08, 10
B14 = (1 - B12) * B4
B17 = B14 * B15 / (1 - (1 + B15) ** -B16)   # -PMT(B15,B16,B14)
B19 = B17 * B16 - B14
B35, B36, B37 = 0.08, 0.6, 1 - 0.68
B38, B39, B40, B41 = 0.25, 0.5, 0.75, 1
B42, B43, B44 = 0.1, 0.21, 59.98017117356297
E6, B27 = 1848000, 0.05
macrs7 = [0.1429, 0.2449, 0.1749, 0.1249, 0.0893, 0.0892, 0.0893, 0.0446]

def npv(mesp, construction_interest='sheet'):
    years = range(1, 31)
    # loan schedule rows 55-57
    pay = {t: (B17 if t <= B16 else 0.0) for t in years}
    interest = {}; principal = {}
    interest[1] = B4 * (1 - B12) * B15
    principal[1] = B14 - pay[1] + interest[1]
    for t in range(2, 31):
        if t <= B16:
            interest[t] = B15 * principal[t - 1]
            principal[t] = principal[t - 1] - pay[t] + interest[t]
        else:
            interest[t] = 0.0; principal[t] = 0.0
    eth = B44 * mesp * 1e6
    loss_fwd = 0.0; pv = 0.0
    for t in years:
        if t == 1:
            sales = eth * (1 - B38) + eth * B38 * B39 + G59 * (1 - B38) + G59 * B38 * B39
            cost = (I34 * (1 - B38) + I34 * B38 * B39) + (B7 * (1 - B38) + B7 * B38 * B40) + (B8 * (1 - B38) + B8 * B38 * B41)
        else:
            sales = eth + G59
            cost = I34 + B7 + B8
        dep = B4 * macrs7[t - 1] if t <= len(macrs7) else 0.0
        net = sales - cost - dep - interest[t]
        taxable = net + loss_fwd
        tax = max(0.0, taxable * B43)
        loss_fwd = taxable if taxable < 0 else 0.0
        cash = sales - cost - tax - pay[t]
        pv += cash / (1 + B42) ** t
    if construction_interest == 'sheet':
        ci = [B19 * B35, B19 * B36, B19 * B37]       # C56:E56 as written in the workbook
    elif construction_interest == 'none':
        ci = [0.0, 0.0, 0.0]
    elif construction_interest == 'on_drawn_principal':
        drawn = np.cumsum([B14 * B35, B14 * B36, B14 * B37])
        ci = list(B15 * drawn)                        # one year of interest on principal drawn to date
    inv = ((B4 * B35 * B12 + E6 + ci[0]) * (1 + B42) ** 2
           + (B4 * B36 * B12 + ci[1]) * (1 + B42) ** 1
           + (B4 * B37 * B12 + ci[2] + B27 * B4))
    inv += (-B27 * B4 - E6) / (1 + B42) ** 30        # AI81: land + WC recovered
    return pv - inv

if __name__ == '__main__':
    print('B17 annual payment', B17, ' B19 total interest', B19)
    print('NPV at sheet MESP 1.3354662546782399:', npv(1.3354662546782399))
    for mode in ('sheet', 'none', 'on_drawn_principal'):
        m = brentq(lambda x: npv(x, mode), 0.2, 3.0, xtol=1e-10)
        print(f'{mode:20s} MESP = {m:.5f} $/gal')
