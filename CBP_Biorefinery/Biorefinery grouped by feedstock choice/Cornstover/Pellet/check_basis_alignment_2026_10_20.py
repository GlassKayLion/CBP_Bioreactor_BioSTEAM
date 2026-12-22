"""
check_basis_alignment_2026_10_20.py
===================================
Post-build basis check for the 2026-10-20 Kubis-alignment edits (spec items A-H).

STATUS: this script has NOT been executed against the real model (the full model
could not be built in the checker's environment: missing user modules such as
feedstock_composition, gsa, tier_b_live_splice_cornstover, etc.). It was only
smoke-run against hand-made mock objects (`python check_basis_alignment_2026_10_20.py --mock`).
Run it in your own environment AFTER building, passing the live result dict.

Usage (in your environment, after a run):
    from check_basis_alignment_2026_10_20 import check_alignment
    out = solve_ethanol_only_mesp_with_kubis_wwt_fork()            # or the 2024 sibling
    check_alignment(out['pellet_result'], cost_year='2019', ethanol_only=True)
    # SAF config B (2024): check_alignment(<its pellet_result>, cost_year='2024', ethanol_only=False)
    # SAF config A (no pellet train): pass its baseline result dict (key 'F'); pellet checks are skipped.

`result` must be a dict with key 'F' (the flowsheet) and, for pellet runs,
'pellet_units' (pellet_scenario_poplar.apply_pellet_scenario return dict,
pellet_scenario_poplar.py:849-857). Every attribute read below is cited to the
line in the edited sources (review6/target, target_v2) where it is set.

No random seeds are set anywhere (nothing here is stochastic).
"""
import math
import sys

# ---- expected constants (re-derived by the checker from the cited cells) ----
DISC_MILL_MJ_PER_KG = 0.5            # cbp_reactor.py:65 (Lynd 2017 Table S.2)
DISC_MILL_IDS = ('Glucan', 'Galactan', 'Mannan', 'Xylan', 'Arabinan',
                 'Lignin', 'Acetate', 'Protein', 'Ash')   # cbp_reactor.py:68-69; Fermentors!B45:B53
KUBIS_TRAIN_BASIS = 6000.0           # CAPEX!C101:C107
KUBIS_PER_TRAIN_2008 = 430000 + 44700 + 350000 + 170000 + 18300 + 450000 + 113000  # CAPEX!I101:I107 / G = 1,576,000
KUBIS_INSTALL = 3.0                  # CAPEX!K101:K107
KUBIS_CE_BASE = 575.4                # CAPEX!O101:O107
KUBIS_LIQ_FRAC = 0.117650521985904   # Mastersheet!E76
DRYER_KW_PER_TRAIN = 120.0           # pellet_train.py:231 (_DRYER_KW)
KUBIS_WATER_2019 = 0.000271215       # OPEX!G37:G42 (= B25 0.000123 $/lb x 2.205)

PELLET_KEYS = ('dryer', 'grinder', 'hammer_mill', 'pellet_mill',
               'pellet_cooler', 'screen', 'bagging')   # pellet_train.py:332-340

_fail = []


def _ok(cond, msg):
    print(('  PASS  ' if cond else '  FAIL  ') + msg)
    if not cond:
        _fail.append(msg)


def _close(a, b, rtol=1e-6, atol=1e-9):
    return abs(a - b) <= max(atol, rtol * abs(b))


def check_alignment(result, cost_year, ethanol_only, CE=None, process_water_price=None):
    """Print a basis table from live objects and assert the 2026-10-20 constants."""
    del _fail[:]
    FE = result['F']
    if CE is None:
        import biosteam as bst
        CE = bst.CE
    if process_water_price is None and cost_year == '2024':
        import biosteam as bst
        process_water_price = bst.stream_utility_prices['Process water']
    print('=' * 72)
    print(f'Basis check 2026-10-20 (cost_year={cost_year}, ethanol_only={ethanol_only}, CE={CE})')
    print('=' * 72)

    # --- A. R337 disc-mill power (cbp_reactor.py:479-485) ---
    R337 = FE.unit.R337
    feed = R337.ins[0]
    ins_ids = set(feed.chemicals.IDs)
    # CHANGED 2026-12-21: the specific energy is applied to DRY BIOMASS (total mass less
    # water), not to the insoluble solids, so the expected power moved with it. The
    # insoluble-solids flow is still reported and still checked below.
    insol = sum(feed.imass[i] for i in DISC_MILL_IDS if i in ins_ids)
    dry = feed.F_mass - feed.imass['Water']
    exp_kW = DISC_MILL_MJ_PER_KG * dry / 3.6
    got_kW = R337.design_results.get('Disc mill power')
    print(f'  R337 dry biomass {dry:,.2f} kg/hr, insoluble solids {insol:,.2f} kg/hr; '
          f'Disc mill power {got_kW} kW (expected {exp_kW:,.2f}); '
          f'R337 total power {R337.power_utility.rate:,.1f} kW')
    _ok(got_kW is not None and _close(got_kW, exp_kW, rtol=1e-6),
        "R337 'Disc mill power' = 0.5 x dry biomass / 3.6")
    _ok(_close(R337.design_results.get('Disc mill insoluble solids', -1), insol, rtol=1e-9),
        "R337 'Disc mill insoluble solids' equals live ins[0] sum")
    _ok(R337.power_utility.consumption >= exp_kW * (1 - 1e-6),
        'R337 power_utility includes the disc-mill power (not overwritten)')

    # --- B. no NREL pretreatment H201 (CBP_Modified_Biorefinery.py:207-219) ---
    wvc = [u for u in FE.unit if type(u).__name__ == 'WasteVaporCondenser']
    _ok(not wvc, f'no WasteVaporCondenser registered (found {[u.ID for u in wvc]})')
    sysobj = result.get('sys')
    if sysobj is not None:
        in_sys = [u.ID for u in sysobj.units if type(u).__name__ == 'WasteVaporCondenser']
        _ok(not in_sys, f'no WasteVaporCondenser in result sys (found {in_sys})')

    # --- C/H. water_for_solids_loading price (kubis builder :932 / target_v2 :1031) ---
    w = FE.stream.water_for_solids_loading
    if cost_year == '2019':
        exp_w, basis = KUBIS_WATER_2019, '2019$ OPEX!B25 restated'
    else:
        exp_w, basis = process_water_price, "bst.stream_utility_prices['Process water'] (not 2024-rebased)"
    print(f'  water_for_solids_loading price {w.price:.9g} $/kg, flow {w.F_mass:,.0f} kg/hr; expected {exp_w:.9g} ({basis})')
    _ok(_close(w.price, exp_w, rtol=1e-9), 'water_for_solids_loading price on expected basis')
    if hasattr(FE, 'PWC') or 'PWC' in getattr(FE.unit, 'data', {}):
        PWC = FE.unit.PWC
        print(f"  PWC process_water_price {PWC.process_water_price:.9g}; RO {PWC.reverse_osmosis_water_price:.9g}")
        # --- G. PWC process-water list pruned (target_v2 CBP_Modified_Biorefinery.py:365-381) ---
        pws = PWC.process_water_streams or []
        reg = FE.unit.data
        stale = [s.ID for s in pws if s.sink is None or reg.get(s.sink.ID) is not s.sink]
        _ok(not stale, f'PWC.process_water_streams has no stream feeding an unregistered unit (stale: {stale})')

    # --- D/E. pellet alignment (pellet_train.py:467-546) ---
    pu = result.get('pellet_units')
    if pu is not None:
        dryer = pu['dryer']
        f = dryer.ins[0]
        dry = f.F_mass - f.imass['Water']
        n_exp = int(math.ceil(dry / KUBIS_TRAIN_BASIS - 1e-9)) if dry > 0 else 0
        exp_inst = n_exp * KUBIS_PER_TRAIN_2008 * CE / KUBIS_CE_BASE * KUBIS_INSTALL
        got_inst = sum(pu[k].installed_cost for k in PELLET_KEYS)
        print(f'  dryer-feed dry solids {dry:,.1f} kg/hr -> trains {n_exp} '
              f"(unit says {dryer.design_results.get('Kubis pellet trains')}); Kubis D101 = 27,155.46")
        print(f'  pellet-area installed {got_inst:,.2f} (expected {exp_inst:,.2f}; '
              f'Kubis TCI!F14 = 24,958,811.26 at CE 607.5, 5 trains)')
        _ok(dryer.design_results.get('Kubis pellet trains') == n_exp, 'train count = ROUNDUP(dry/6000)')
        _ok(_close(got_inst, exp_inst, rtol=1e-6), 'pellet-area installed = trains x per-train x CE/575.4 x 3.0')
        for k in ('grinder', 'hammer_mill'):
            _ok(pu[k].installed_cost == 0, f'{k} carries no capital')
        _ok(_close(dryer.moisture_content, KUBIS_LIQ_FRAC, rtol=1e-12), 'dryer moisture_content = Mastersheet!E76')
        out = dryer.outs[0]
        if out.F_mass > 0:
            print(f"  dried-solids water fraction {out.imass['Water'] / out.F_mass:.6f}")
            _ok(_close(out.imass['Water'] / out.F_mass, KUBIS_LIQ_FRAC, rtol=1e-4),
                'dried-solids water fraction realised')
        _ok(_close(dryer.power_utility.consumption, n_exp * DRYER_KW_PER_TRAIN, rtol=1e-9),
            'dryer power = trains x 120 kW')

    # --- F. denaturant (ethanol-only drivers _axe_denaturant / _check_denaturant_axed) ---
    d = FE.stream.denaturant
    print(f'  denaturant flow {d.F_mass:.6g} kg/hr, price {d.price:.6g} $/kg; '
          f"M701.denaturant_fraction {getattr(FE.unit.M701, 'denaturant_fraction', None)}")
    if ethanol_only:
        _ok(d.F_mass <= 1e-6, 'denaturant flow 0 in ethanol-only run')
        _ok(getattr(FE.unit.M701, 'denaturant_fraction', None) == 0, 'M701.denaturant_fraction == 0')
    print('-' * 72)
    print('RESULT:', 'ALL PASS' if not _fail else f'{len(_fail)} FAIL(S)')
    return list(_fail)


# ----------------------------------------------------------------------------
# Mock smoke-run (NOT the real model)
# ----------------------------------------------------------------------------
def _mock():
    from types import SimpleNamespace as NS

    class Imass(dict):
        def __getitem__(self, k):
            return dict.get(self, k, 0.)

    class Reg:
        def __init__(self, **kw):
            self.data = dict(kw)

        def __getattr__(self, k):
            try:
                return self.__dict__['data'][k]
            except KeyError:
                raise AttributeError(k)

        def __iter__(self):
            return iter(self.data.values())

        def __contains__(self, k):
            return k in self.data

    def stream(ID, price=0., **m):
        im = Imass(m)
        return NS(ID=ID, price=price, imass=im, F_mass=sum(m.values()), sink=None,
                  chemicals=NS(IDs=tuple(m)))

    slurry = stream('slurry_mixed', Water=333533., Glucan=29222.4, Galactan=1192.2, Mannan=500.2,
                    Xylan=16282.8, Arabinan=1984.3, Lignin=13139.7, Acetate=1509.1,
                    Protein=2584.6, Ash=4110.3, Extract=12215.6)
    insol = sum(slurry.imass[i] for i in DISC_MILL_IDS)
    kW = 0.5 * insol * 0.277777778
    R337 = NS(ID='R337', ins=[slurry], design_results={'Disc mill power': kW,
              'Disc mill insoluble solids': insol},
              power_utility=NS(consumption=kW + 598., rate=kW + 598.))
    cake = stream('PLT_mixed_cake', Water=16905.2, Lignin=12409.6, Ash=4086.3, Glucan=3311.9,
                  Protein=2860.7, Extract=460.2, Other=3874.5)
    dry = cake.F_mass - cake.imass['Water']
    n = math.ceil(dry / 6000)
    CE = 607.5
    per = {'dryer': 430000, 'pellet_mill': 394700, 'pellet_cooler': 170000, 'screen': 18300,
           'bagging': 563000, 'grinder': 0, 'hammer_mill': 0}
    dried = stream('dried', Water=0.117650521985904 * dry / (1 - 0.117650521985904), Solids=dry)
    pu = {k: NS(installed_cost=n * v * CE / 575.4 * 3.0) for k, v in per.items()}
    pu['dryer'] = NS(installed_cost=pu['dryer'].installed_cost, ins=[cake], outs=[dried],
                     design_results={'Kubis pellet trains': n}, moisture_content=0.117650521985904,
                     power_utility=NS(consumption=n * 120.))
    M701 = NS(ID='M701', denaturant_fraction=0.)
    D401 = NS(ID='D401')
    sw = stream('stripping_water', Water=28621.); sw.sink = D401
    PWC = NS(ID='PWC', process_water_streams=[sw], process_water_price=2.7e-4,
             reverse_osmosis_water_price=5.6e-4)
    units = Reg(R337=R337, M701=M701, D401=D401, PWC=PWC)
    streams = NS(water_for_solids_loading=stream('water_for_solids_loading', price=0.000271215, Water=312687.),
                 denaturant=stream('denaturant'))
    FE = NS(unit=units, stream=streams, PWC=PWC)
    print('### MOCK smoke-run (mock objects, not the model) -- expect ALL PASS')
    f1 = check_alignment({'F': FE, 'pellet_units': pu}, '2019', True, CE=CE)
    print('### MOCK negative test (denaturant left on, wrong water price) -- expect FAILs')
    streams.denaturant = stream('denaturant', Denaturant=469.)
    streams.water_for_solids_loading.price = 0.000381121
    f2 = check_alignment({'F': FE, 'pellet_units': pu}, '2019', True, CE=CE)
    return not f1 and len(f2) == 2


if __name__ == '__main__':
    if '--mock' in sys.argv:
        ok = _mock()
        print('MOCK SELF-TEST', 'OK' if ok else 'UNEXPECTED')
    else:
        print(__doc__)
