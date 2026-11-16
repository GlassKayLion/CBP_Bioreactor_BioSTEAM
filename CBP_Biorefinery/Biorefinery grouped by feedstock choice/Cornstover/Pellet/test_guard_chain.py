"""The stale-heater case the round-3 checker demonstrated. ASSERTS, not prints."""
import biosteam as bst
from steam_generating_condenser_cornstover import install_steam_generating_condenser
from recovered_steam_train_cornstover import (
    build_recovered_steam_heater, P_PASTEURIZATION_ATM, ETA_ISENTROPIC,
    P_PAST_PA, T_RECYCLED_WATER_IN)
bst.settings.set_thermo(['Water','Ethanol'], cache=True); bst.CE = 596.2
P_COL = 3.1*101325.

slurry = bst.Stream('slurry', Water=416916., units='kg/hr', T=317.0, P=P_PAST_PA)
feed = bst.Stream('feed', Water=6800, Ethanol=2650, T=400.0, phase='l', P=P_COL)
col = bst.units.BinaryDistillation('Rect', ins=feed, outs=('d','b'),
    LHK=('Ethanol','Water'), y_top=0.80, x_bot=0.01, k=2.0, Rmin=0.6, P=P_COL)
col.simulate()
pw = bst.Stream('process_water', Water=42551., units='kg/hr', T=T_RECYCLED_WATER_IN, P=101325.)
pump = bst.units.Pump('FWPump', ins=pw, outs='pw_pumped', P=101325.)
sgc = install_steam_generating_condenser(col, pump.outs[0], verbose=False)
comp = bst.units.IsentropicCompressor('K', ins=sgc.outs[1], outs='compressed',
    P=P_PASTEURIZATION_ATM*101325., eta=ETA_ISENTROPIC, vle=True)
htr = build_recovered_steam_heater(comp.outs[0], slurry, ID='PastHX')
pump.simulate(); col.simulate(); comp.simulate(); htr.simulate()

chain = sgc.downstream_chain()
assert [u.ID for u in chain] == ['K','PastHX'], [u.ID for u in chain]
print(f"chain auto-discovered: {[u.ID for u in chain]}")

sgc.assert_water_side_current()          # clean
print("clean when everything is current")

# --- the checker's case: move the steam, re-run the compressor, NOT the heater
pw.F_mass = 52842.
pump.simulate(); col.simulate(); comp.simulate()      # htr deliberately stale
stale_mass = htr.outs[0].F_mass
try:
    sgc.assert_water_side_current()
    raise AssertionError(
        f"GUARD MISSED the stale heater: it still carries {stale_mass:,.1f} "
        f"kg/hr while the compressor delivers {comp.outs[0].F_mass:,.1f}")
except RuntimeError as e:
    assert 'PastHX' in str(e), str(e)
    print(f"caught stale heater: {str(e)[:110]}")

htr.simulate()
sgc.assert_water_side_current()
print("clean again after the heater re-runs")

# --- and the original case: compressor stale too
pw.F_mass = 61000.
pump.simulate(); col.simulate()           # neither comp nor htr re-run
try:
    sgc.assert_water_side_current()
    raise AssertionError("GUARD MISSED a stale compressor")
except RuntimeError as e:
    assert 'K' in str(e), str(e)
    print(f"caught stale compressor: {str(e)[:110]}")

comp.simulate(); htr.simulate()
sgc.assert_water_side_current()
assert abs(htr.outs[0].F_mass - comp.outs[0].F_mass) < 1e-6
assert abs(htr.outs[1].T - 378.15) < 1e-3, htr.outs[1].T
print("clean after both re-run; pasteurized slurry back at 105.000 C")
print("\nALL ASSERTIONS PASSED")
