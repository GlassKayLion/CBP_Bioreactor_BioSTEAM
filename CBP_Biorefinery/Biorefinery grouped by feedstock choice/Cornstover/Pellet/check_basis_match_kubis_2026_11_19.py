"""
check_basis_match_kubis_2026_11_19.py
=====================================
Independent post-build check of the 2026-11-19 "match Kubis" edits
(cbp_reactor.py: Kubis solubilization branch; pellet_train.py: Kubis dryer split).

STATUS: NOT executed against Kay's model. (Line refs and the Urea split updated by the writer
after checker rounds 1-2, 2026-11-19.) It was only smoke-run in the checker's
sandbox (py3.9, biosteam 2.44.3 / thermosteam 0.42.2 / biorefineries 2.35.1) on
a stand-alone R337 built from the edited cbp_reactor.py with biorefineries
cellulosic chemicals plus stand-in Urea / C_thermocellum / Arabitol (Kay's
chemicals_new module was not available), and on a stand-alone pellet train from
the edited pellet_train.py fed a synthetic press cake. Treat any FAIL or error
from her real model as something to look at, not as a bug in her model by default.

HOW TO RUN (in her own py39 env, AFTER the integrated system is built, the
pellet scenario applied and the system simulated):

    import check_basis_match_kubis_2026_11_19 as chk
    chk.main()                      # looks up R337 and D_PLT1 in bst.main_flowsheet
    # or: chk.check_R337(F.R337); chk.check_dryer(F.D_PLT1)

Every attribute used below was traced in source this session:
  cbp_reactor.py (edited)  : 160 self._match_kubis_solubilization, 432 read-only
                             property; 249-268 the 18-reaction Kubis list; 440
                             `vent, effluent = self.outs`; 444 effluent.mix_from(feeds);
                             445 solubilization applied first; loss / fermentation /
                             CSL_to_constituents after it do not touch the
                             polysaccharides, Sucrose, Acetate or Lignin; 452
                             vent.receive_vent(effluent).
  pellet_train.py (edited) : 519-528 KUBIS_DRYER_SPLIT_TO_VAPOR; 602 moisture_content;
                             615 dryer._isplit reassignment.
  biosteam 2.44.3 units/drying.py : 168-174 isplit -> _isplit, split -> _isplit.data;
                             207-210 `dry_solids, hot_air, emissions = self.outs`,
                             wet_solids.split_to(hot_air, dry_solids, self.split)
                             (split = fraction to hot air), then
                             adjust_moisture_content(dry_solids, ...) sets the water.
  thermosteam 0.42.2 _stream.py:1456 split_to(s1, s2, split): s1 gets split.
No random numbers are used anywhere in this script.
"""
import biosteam as bst

# Expected Kubis solubilization list, cbp_reactor.py:250-268 (index: reactant, X)
EXPECTED_SOLUB = [
    ('Glucan', 0.88), ('Glucan', 0.), ('Glucan', 0.),
    ('Galactan', 0.88), ('Galactan', 0.), ('Galactan', 0.),
    ('Mannan', 0.88), ('Mannan', 0.), ('Mannan', 0.),
    ('Sucrose', 0.98),
    ('Xylan', 0.88), ('Xylan', 0.), ('Xylan', 0.),
    ('Arabinan', 0.88), ('Arabinan', 0.), ('Arabinan', 0.),
    ('Acetate', 0.88),
    ('Lignin', 0.),
]
# Net conversion on the actual R337 feed (Aspen STR4 -> 106A, aspen_s2.xlsx 'Material')
EXPECTED_CONV = {'Glucan': 0.88, 'Galactan': 0.88, 'Mannan': 0.88, 'Xylan': 0.88,
                 'Arabinan': 0.88, 'Acetate': 0.88, 'Sucrose': 0.98, 'Lignin': 0.0}
MUST_NOT_FORM = ['HMF', 'Furfural', 'GlucoseOligomer', 'GalactoseOligomer',
                 'MannoseOligomer', 'XyloseOligomer', 'ArabinoseOligomer', 'SolubleLignin']
# pellet_train.py:519-528 (derived from aspen_s2.xlsx as 1 - PELLETS/(SOLIDS+623))
EXPECTED_DRYER_SPLIT = {'Ethanol': 0.994756, 'AceticAcid': 0.915570, 'LacticAcid': 0.143811,
                        'Urea': 0.439544, 'CO2': 1.0, 'O2': 1.0, 'N2': 1.0, 'CH4': 1.0}
EXPECTED_MOISTURE = 0.09778892699672442  # pellet_train.py KUBIS_PELLET_WATER_FRACTION (Aspen PELLETS H2O/total; changed 2026-11-19)


class _Tally:
    def __init__(self):
        self.fails = []

    def ok(self, cond, msg):
        print(('  PASS  ' if cond else '  FAIL  ') + msg)
        if not cond:
            self.fails.append(msg)


def _feed_kg(unit, ID):
    # cbp_reactor.py:444 -- effluent.mix_from(feeds); sum the inlets the same way.
    return sum(s.imass[ID] for s in unit.ins if ID in s.chemicals)


def check_R337(R337, rtol_X=1e-6, abs_kg=1e-6, T=None):
    T = T or _Tally()
    print(f'\n=== R337 ({R337.ID}, {type(R337).__name__}) ===')
    T.ok(getattr(R337, 'match_kubis_solubilization', None) is True,
         f'match_kubis_solubilization is True (cbp_reactor.py:432): '
         f'{getattr(R337, "match_kubis_solubilization", "<missing>")}')
    rxns = list(R337.solubilization)     # ParallelReaction has no len(); iterate (tmo 0.42.2)
    T.ok(len(rxns) == len(EXPECTED_SOLUB), f'solubilization has {len(rxns)} reactions (expect 18)')
    for i, (rx, (reactant, X)) in enumerate(zip(rxns, EXPECTED_SOLUB)):
        print(f'    [{i:2}] X={rx.X:.4f}  {rx.reactant:9}  {rx}')
        T.ok(rx.reactant == reactant and abs(rx.X - X) < 1e-12,
             f'index {i}: reactant {rx.reactant} X {rx.X} (expect {reactant} {X})')
    # index meaning used by external scripts (spec: wrappers use [0] and [8])
    print(f'    NOTE index [8] is "{rxns[8]}" (reactant {rxns[8].reactant}), NOT xylan; '
          f'xylan->xylose is index [10]: "{rxns[10]}"')

    vent, effluent = R337.outs          # cbp_reactor.py:440
    chems = effluent.chemicals
    print('  conversions on the actual feed (effluent + vent vs. sum of ins):')
    for ID, Xexp in EXPECTED_CONV.items():
        if ID not in chems:
            T.ok(False, f'{ID} not in chemicals'); continue
        fin = _feed_kg(R337, ID)
        out = effluent.imass[ID] + vent.imass[ID]
        if fin <= 0:
            print(f'    {ID:9} feed 0 kg/hr -- conversion undefined (skipped)')
            continue
        X = 1 - out / fin
        T.ok(abs(X - Xexp) <= rtol_X + 1e-9,
             f'{ID:9} feed {fin:12.3f} out {out:12.3f} kg/hr  X={X:.6f} (expect {Xexp})')
    print('  side products formed in R337 (out - in) and present in effluent:')
    for ID in MUST_NOT_FORM:
        if ID not in chems:
            print(f'    {ID:18} not in chemicals (cannot form)'); continue
        formed = effluent.imass[ID] + vent.imass[ID] - _feed_kg(R337, ID)
        T.ok(abs(formed) <= abs_kg and effluent.imass[ID] <= abs_kg,
             f'{ID:18} formed {formed:.3e} kg/hr, effluent {effluent.imass[ID]:.3e} kg/hr')
    return T


def check_dryer(D, abs_kg=1e-6, T=None):
    T = T or _Tally()
    print(f'\n=== Dryer ({D.ID}, {type(D).__name__}) ===')
    chems = D.chemicals
    T.ok(abs(D.moisture_content - EXPECTED_MOISTURE) < 1e-15,
         f'moisture_content {D.moisture_content} (expect {EXPECTED_MOISTURE})')
    isplit = D.isplit                    # drying.py:168-170
    split = D.split                      # drying.py:172-174 (= _isplit.data, used in _run:209)
    for ID, x in EXPECTED_DRYER_SPLIT.items():
        if ID not in chems:
            T.ok(False, f'{ID} missing from chemicals -> split not applied'); continue
        T.ok(abs(isplit[ID] - x) < 1e-12, f'split[{ID}] = {isplit[ID]} (expect {x})')
    listed = {chems.index(ID) for ID in EXPECTED_DRYER_SPLIT if ID in chems}
    others = [chems.IDs[i] for i in range(len(split)) if i not in listed and split[i] != 0.]
    T.ok(not others, f'all unlisted chemicals split 0 to hot air (nonzero: {others})')

    feed = D.ins[0]
    pellets = D.outs[0]                   # drying.py:207-209 (outs[1] = hot air)
    print('  retention in pellets (pellets / feed):')
    for ID in ['Lignin', 'Ash', 'Glucan', 'Xylan', 'Protein', 'Extract', 'Glucose', 'Acetate', 'Urea']:
        if ID not in chems or feed.imass[ID] <= 0:
            continue
        r = pellets.imass[ID] / feed.imass[ID]
        if ID in ('Lignin', 'Ash'):
            T.ok(abs(pellets.imass[ID] - feed.imass[ID]) <= abs_kg + 1e-9 * feed.imass[ID],
                 f'{ID:10} retained {r:.9f} (must be 1)')
        else:
            print(f'    {ID:10} retained {r:.9f}')
    for ID, x in EXPECTED_DRYER_SPLIT.items():
        if ID in chems and feed.imass[ID] > 0:
            r = pellets.imass[ID] / feed.imass[ID]
            T.ok(abs(r - (1 - x)) < 1e-9, f'{ID:10} retained {r:.6f} (expect 1 - split = {1 - x:.6f})')
    wf = pellets.imass['Water'] / pellets.F_mass if pellets.F_mass else float('nan')
    T.ok(abs(wf - EXPECTED_MOISTURE) < 1e-9, f'pellet water mass fraction {wf:.9f}')
    return T


def main(R337_ID='R337', dryer_ID='D_PLT1'):
    F = bst.main_flowsheet
    T = _Tally()
    check_R337(getattr(F.unit, R337_ID), T=T)
    check_dryer(getattr(F.unit, dryer_ID), T=T)
    print(f'\nTOTAL FAILS: {len(T.fails)}')
    for m in T.fails:
        print('  - ' + m)
    return T.fails


if __name__ == '__main__':
    raise SystemExit(
        'Import this module after building/simulating the model and call main(); '
        'running it standalone has no model to check.')
