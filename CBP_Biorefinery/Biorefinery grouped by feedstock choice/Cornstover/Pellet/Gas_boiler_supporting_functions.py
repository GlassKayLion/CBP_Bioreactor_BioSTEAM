"""Gas_boiler_supporting_functions.py

Functions for Gas_boiler_turbogenerator_patch.ipynb (Kay Glass, 2026-12-07).

These turn the NREL solids boiler `BT` into the Kubis & Lynd 2023 Scenario II
gas-fired boiler, one step at a time. Every step calls Kay's existing model
functions, in the same order as
scenario_ii_integration_driver_cornstover.apply_tier_a_live_splices.
Nothing in the model is re-implemented here.

Keep this file in Kay's Pellet folder, next to the notebook.
"""
import os
import sys
import re
import hashlib
import importlib
import importlib.util

import pandas as pd
import biosteam as bst

try:
    from IPython.display import display
except ImportError:          # plain Python: print instead
    def display(*objs):
        for o in objs:
            print(o)

# md5 of every model file the notebook relies on, recorded when it was tested (2026-12-05; updated 2026-12-07).
TESTED_MD5 = {
    'scenario_ii_integration_driver_cornstover': '825fce422479debbd312abf96add531b',   # 2026-12-07 biogas split 0.79
    'pellet_scenario_poplar': 'e60aa5ddceeeba9c1074c7116d0a7b2b',
    'pellet_train': '707e2c0b378697d305d82205b422edd7',
    'gas_boiler_duty_scaling_cornstover': 'e211b1262d83f3991f3e1539dc5b4389',
    'biogas_gas_turbine_cornstover': '71835aec241015ae510cb26b7ea6b2a2',
    'biogas_boiler_turbine_split': '7b41c9b3646d09793a9368c8f0615490',
    'capex_installation_factor_fix': 'db9e7e033c65538e24d7b31333934470',
    'elevated_pressure_steam': 'acb8c4b508e124af25643311f9b940a6',
    'scenario_ii_resim_fix': 'dca0ab649d889f750a115d0f0240018d',
    'pellet_scenario_resim_fix': 'bf9ee52a8785ebb9832d8d10390a422c',
    'cbp_etj_biorefinery_cornstover_kubis': 'd01fdf043481c4b6f22dc191c0035080',   # 2026-12-07 U101, sieve, boiler eff.
    'parameters': 'e8c15460a52463ecd69953f6c88f0523',
    'ethanol_only_mesp_cornstover_kubis_wwt_fork': '460f7aefd20d5dc51511db989c08f91e',
    'kubis_anaerobic_only_wwt_splice': '479d2c05e6120eab59dcaff6c5f53210',
    'corrected_cooling_tower': '98b806a6ce40247c7bd6ef5f4b5a7c36',
    'tier_b_live_splice_cornstover': '1ea01e6e5ace4e108450e217c0532b7d',
}

drv = None                    # scenario_ii_integration_driver_cornstover, set by setup()
apply_pellet_scenario = None  # pellet_scenario_poplar.apply_pellet_scenario, set by setup()


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------
def setup(pellet_dir=None, allow_changed=False):
    """Go to the Pellet folder, import Kay's driver, and check the model files are the tested versions."""
    global drv, apply_pellet_scenario
    if pellet_dir:
        os.chdir(pellet_dir)
    pellet_dir = os.getcwd()
    if not os.path.isfile(os.path.join(pellet_dir, 'scenario_ii_integration_driver_cornstover.py')):
        raise FileNotFoundError(f'{pellet_dir} is not the Pellet folder')
    if pellet_dir not in sys.path:
        sys.path.insert(0, pellet_dir)
    drv = importlib.import_module('scenario_ii_integration_driver_cornstover')
    apply_pellet_scenario = importlib.import_module('pellet_scenario_poplar').apply_pellet_scenario

    changed = []
    for name, want in TESTED_MD5.items():
        m = sys.modules.get(name)                       # read the file; do not import it
        spec = None if m is not None else importlib.util.find_spec(name)
        if m is None and spec is None:
            raise ModuleNotFoundError(f'module {name} not found on sys.path (is this the Pellet folder?)')
        path = m.__file__ if m is not None else spec.origin
        got = hashlib.md5(open(path, 'rb').read()).hexdigest()
        if got != want:
            changed.append(name)
    if changed and not allow_changed:
        raise RuntimeError(f'These model files changed since the notebook was tested: {changed}. '
                           'Check them, then call setup(allow_changed=True).')
    print(f'biosteam {bst.__version__}; model files: '
          f"{'all match the tested versions' if not changed else 'CHANGED: ' + ', '.join(changed)}")


def build_demo():
    """Kubis 2019 ethanol build up to the pellet step (same calls as ethanol_only_mesp_cornstover_kubis_wwt_fork.py).

    Returns (result, pellet_price, natural_gas_price, product_ID).
    """
    kf = importlib.import_module('ethanol_only_mesp_cornstover_kubis_wwt_fork')
    result = kf.build_integrated_biorefinery(
        cepci=kf.KUBIS_CEPCI_2019,
        cornstover_price=kf.KUBIS_CORNSTOVER_PRICE_USD_PER_KG,
        build_etj=False,
    )
    kf._axe_denaturant(result['F'])
    kf.apply_corrected_cooling_tower(result['F'])
    wwt = kf.apply_kubis_anaerobic_only_wwt_splice(result)
    if not (wwt.get('applied') and wwt.get('resimulate_ok', True)):
        raise RuntimeError(f"WWT splice did not apply: {wwt.get('abort_reason')}")
    return (result, kf.KUBIS_PELLET_PRICE_USD_PER_KG,
            kf.KUBIS_NATURAL_GAS_PRICE_2019_USD_PER_KG, 'ethanol_product')


# ---------------------------------------------------------------------------
# Checks and snapshots (read-only)
# ---------------------------------------------------------------------------
def start(result, pellet_price, natural_gas_price):
    """Check the system can be patched, print the streams that will move, and snapshot BT. Returns `state`."""
    if drv is None:
        raise RuntimeError('call setup() first')
    F = result['F']
    BT = F.unit.BT
    problems = []
    if not isinstance(BT, bst.BoilerTurbogenerator):
        problems.append(f'BT is {type(BT).__name__}, not a BoilerTurbogenerator')
    if _is_gas_fired(BT):
        problems.append('BT is already gas-fired: this system has been patched already')
    if getattr(F.unit, 'S401', None) is None:
        problems.append('no S401: the press cake is taken from S401.outs[0]')
    if getattr(F.unit, 'S603', None) is None:
        print('note: no S603, so the AD cake will not go to pellets')
    if BT.ins[1].F_mass <= 0:
        problems.append('BT.ins[1] (biogas) is empty: step 5 would skip the biogas split and gas turbine')
    for k in ('F', 'sys', 'tea', 'SAF_stream'):
        if k not in result:
            problems.append(f"result has no '{k}'")
    unit_clash = sorted(u.ID for u in F.unit
                        if u.ID in ('M_PLT_FEED', 'D_PLT1', 'BiogasSplit') or re.fullmatch(r'U_PLT\d+', u.ID)
                        or u.ID.startswith('BiogasTurbine_'))
    stream_clash = sorted(s.ID for s in F.stream if s.ID.startswith(('PLT_', 'BiogasSplit_', 'BiogasTurbine_')))
    if unit_clash or stream_clash:
        problems.append(f'IDs the patch creates already exist: units {unit_clash}, streams {stream_clash}')
    if problems:
        raise RuntimeError('cannot patch this system:\n  - ' + '\n  - '.join(problems))

    # Same inlet choice as _swap_to_gas_boiler: the press cake's own BT inlet if it has one, else ins[0].
    slot = next((i for i, s in enumerate(BT.ins) if s is F.unit.S401.outs[0]), 0)
    moving = [('S401.outs[0] -> pellets', F.unit.S401.outs[0])]
    if getattr(F.unit, 'S603', None) is not None:
        moving.append(('S603.outs[1] -> pellets', F.unit.S603.outs[1]))
    moving.append((f'BT.ins[{slot}] -> emptied', BT.ins[slot]))
    print('Checks passed. Make sure these are the streams you expect to move:')
    for label, s in moving:
        print(f"  {label:24s} {s.ID:12s} from {getattr(s.source, 'ID', None)} to {getattr(s.sink, 'ID', None)}, "
              f'{s.F_mass:,.0f} kg/h')

    state = {'result': result, 'F': F, 'pellet_price': pellet_price, 'natural_gas_price': natural_gas_price,
             'snaps': {}, 'report': {}, 'new_units': [], 'pellet_result': None}
    snapshot(state, '0 before', result['sys'])
    return state


def _is_gas_fired(BT):
    return any(c.__name__ == 'GasFiredBoilerTurbogenerator' for c in type(BT).__mro__)


def _expect(state, cls_name):
    got = type(state['F'].unit.BT).__name__
    if got != cls_name:
        raise RuntimeError(f'BT is {got}; this step expects {cls_name}. Run the steps once, in order.')


def _done(state, label):
    s = snapshot(state, label, show=False)
    print(f"{label}: BT is now {s['class']}")


def _fmt(v):
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return v
    try:
        v = float(v)
    except (TypeError, ValueError):
        return v
    return f'{v:,.4g}' if abs(v) < 10 else f'{v:,.0f}'


def _fmt_frame(df):
    return df.apply(lambda col: col.map(_fmt))


def snapshot(state, label, system=None, show=True):
    """Record (and optionally show) what BT is right now. Read-only."""
    BT = state['F'].unit.BT
    s = {
        'class': type(BT).__name__,
        'gas-fired': _is_gas_fired(BT),
        'sized to cover plant power': getattr(BT, 'satisfy_system_electricity_demand', None),
        'natural gas price (USD/kg)': BT.natural_gas_price,
        'natural gas burned (kg/h)': BT.natural_gas.F_mass,
        'solid fuel in (kg/h)': BT.ins[0].F_mass,
        'biogas in (kg/h)': BT.ins[1].F_mass,
        'steam agent': f'{BT.agent.ID} ({BT.agent.T - 273.15:.1f} C, {BT.agent.P / 101325:.2f} atm)',
        'steam duty seen (kW)': sum(hu.duty for hu in BT.steam_utilities) / 3600,
        'turbine Work (kW)': BT.design_results.get('Work'),
        'BT power (kW, - = made)': BT.power_utility.rate,
        'cost lines': ', '.join(BT.baseline_purchase_costs),
        'installed cost (USD)': BT.installed_cost,
    }
    if system is not None:
        s['units in system'] = len(system.units)
        s['plant power (kW, + = bought)'] = sum(u.power_utility.rate for u in system.units)
    state['snaps'][label] = s
    if show:
        with pd.option_context('display.max_colwidth', 80):
            display(_fmt_frame(pd.Series(s, dtype=object).to_frame(label)))
    return s


# ---------------------------------------------------------------------------
# Steps (each mirrors apply_pellet_scenario / apply_tier_a_live_splices)
# ---------------------------------------------------------------------------
def step1_create(state):
    """Cakes to the pellet train; BT re-classed as the Kubis gas-fired boiler."""
    if _is_gas_fired(state['F'].unit.BT):
        raise RuntimeError('step 1 already ran')
    pr = apply_pellet_scenario(state['result'], pellet_price=state['pellet_price'],
                               natural_gas_price=state['natural_gas_price'])
    state['pellet_result'] = pr
    state['F'] = pr['F']
    snapshot(state, '1 created', pr['sys'])


def step2_capex_fix(state):
    """CAPEX installation-factor fix (Task 5)."""
    _expect(state, 'GasFiredBoilerTurbogenerator')
    drv._apply_tier_a_task5_capex_fix(state['F'], state['report'])
    _done(state, '2 CAPEX fix')


def step3_duty_scaling(state):
    """Boiler cost scaled on its live steam duty."""
    _expect(state, 'CorrectedGasFiredBoilerTurbogenerator')
    state['report']['gas_boiler_duty_scaling'] = drv.apply_gas_boiler_duty_scaling(state['F'].unit.BT)
    _done(state, '3 duty scaling')


def step4_steam_agent(state):
    """Steam agent set to Kubis's 4.44 atm agent."""
    _expect(state, 'DutyScaledCorrectedGasFiredBoilerTurbogenerator')
    if 'task1_elevated_steam' in state['report']:
        raise RuntimeError('step 4 already ran')
    drv._apply_tier_a_task1_elevated_steam(state['F'], state['report'])
    _done(state, '4 steam agent')


def step5_split_and_turbine(state):
    """Biogas split between the boiler and a new gas-turbine train (driver BIOGAS_SPLIT_TO_BOILER, 0.79)."""
    _expect(state, 'DutyScaledCorrectedGasFiredBoilerTurbogenerator')
    F = state['F']
    if 'task1_elevated_steam' not in state['report']:
        raise RuntimeError('run step 4 first')
    if getattr(F.unit, 'BiogasSplit', None) is not None:
        raise RuntimeError('step 5 already ran')
    new_units = state['new_units']
    t4 = drv._apply_tier_a_task4_biogas_split_turbine(F, state['report'])
    if t4 is not None:                                  # same unpacking as apply_tier_a_live_splices
        splitter, train = t4
        if splitter is not None:
            new_units.append(splitter)
        if isinstance(train, dict):
            new_units.extend(u for u in train.values() if hasattr(u, 'ID'))
    print('new units:', [u.ID for u in new_units])
    _done(state, '5 split + turbine')


def step6_steam_only(state):
    """Boiler made steam-only; the one gas turbine is costed on the train."""
    _expect(state, 'DutyScaledCorrectedGasFiredBoilerTurbogenerator')
    if getattr(state['F'].unit, 'BiogasSplit', None) is None:
        raise RuntimeError('run step 5 first')
    if any(isinstance(u, drv.KubisPackageExpander) for u in state['new_units']):
        state['report']['single_gas_turbine_costing'] = drv.apply_single_gas_turbine_costing(state['F'].unit.BT)
    else:
        state['report']['single_gas_turbine_costing'] = {'applied': False, 'reason': 'no KubisPackageExpander built'}
    _done(state, '6 steam-only')


def set_biogas_split(state, to_boiler):
    """Optional, after step 5: change the share of biogas sent to the boiler (builds use 0.79; Kubis & Lynd 2023 use 0.61, p. 3847).

    The rest goes to the gas turbine. Natural gas is not split: the boiler buys whatever its steam
    demand still needs after the biogas, so less biogas to the boiler means more natural gas.
    If step 7 already ran, the system is re-simulated and a new snapshot is added.
    """
    F = state['F']
    splitter = getattr(F.unit, 'BiogasSplit', None)
    if splitter is None:
        raise RuntimeError('run step 5 first')
    if not 0. <= to_boiler <= 1.:
        raise ValueError('to_boiler must be between 0 and 1')
    splitter.split = to_boiler
    splitter.simulate()
    print(f'biogas to boiler {to_boiler:.0%}: {splitter.outs[0].F_mass:,.0f} kg/h; '
          f'to turbine: {splitter.outs[1].F_mass:,.0f} kg/h')
    if '7 re-simulated' in state['snaps']:
        sysG = state['pellet_result']['sys']
        sysG.simulate()
        snapshot(state, f'7 re-simulated, {to_boiler:.0%} to boiler', sysG)


def step7_resimulate(state):
    """Rebuild the system with the new units, re-simulate, and re-sync the TEA."""
    pr = state['pellet_result']
    drv.resimulate_pellet_system_with_added_units(pr, state['new_units'])
    sysG = pr['sys']
    missing = [u.ID for u in state['new_units'] if u not in sysG.units]
    if missing or pr['tea'].system is not sysG:
        raise RuntimeError(f'new units missing from the system or TEA not re-synced: {missing}')
    snapshot(state, '7 re-simulated', sysG)


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------
def show_all(state):
    """All snapshots side by side, then the boiler and the new units."""
    with pd.option_context('display.max_colwidth', 60, 'display.width', 250):
        display(_fmt_frame(pd.DataFrame(state['snaps'])))
    rows = []
    for u in [state['F'].unit.BT] + state['new_units']:
        rows.append({'unit': u.ID, 'class': type(u).__name__, 'installed cost (USD)': u.installed_cost,
                     'power (kW, - = made)': u.power_utility.rate,
                     'in': ', '.join(f'{s.ID} {s.F_mass:,.0f}' for s in u.ins if s.F_mass),
                     'out': ', '.join(f'{s.ID} {s.F_mass:,.0f}' for s in u.outs if s.F_mass)})
    with pd.option_context('display.max_colwidth', 90, 'display.width', 250):
        display(_fmt_frame(pd.DataFrame(rows)))


def solve_price(state, product_ID):
    """Solve the product price (USD/kg) after the patch. Gas-boiler steps only, not the full Scenario II."""
    tea = state['pellet_result']['tea']
    price = tea.solve_price(getattr(state['F'].stream, product_ID))
    print(f'{product_ID}: {price:.4f} USD/kg')
    if product_ID == 'ethanol_product':
        from parameters import ETHANOL_DENSITY_KGL, LITER_PER_GALLON
        print(f'  = {price * ETHANOL_DENSITY_KGL * LITER_PER_GALLON:.4f} USD/gal')
    return price
