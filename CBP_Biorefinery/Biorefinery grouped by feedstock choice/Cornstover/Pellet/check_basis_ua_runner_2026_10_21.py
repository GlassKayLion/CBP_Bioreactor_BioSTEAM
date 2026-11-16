#!/usr/bin/env python3
"""
check_basis_ua_runner_2026_10_21.py  (independent checker, round 2, 2026-10-23;
writer updated two expectations after the round-2 fixes: setters re-applied after the
recycle reset, as in biosteam _model.py:416-419, and the reworded WARNING)

NOT EXECUTED in Kay's environment. It was smoke-run only with --mock (every
import of ua_runner_2026_10_21 stubbed: biosteam, pandas, matplotlib, the gamma
guard, ua_rules, ua_visualization) against a copy of the target in a temporary
fake folder tree. Nothing here builds or simulates a BioSTEAM system.

Round 2 changed no price, constant or cost-year input, so there is no basis
table to assert. This script checks only the cleanup logic, with mock objects:
  T1 _restore_baseline (target lines 247-266): setters run before simulate;
     on a first simulate failure empty_recycles() then reset_cache() then one
     more simulate(); a second failure propagates.
  T2 run() normal path (target lines 314-345): the 'n_ok' and sampling-fallback
     lines print BEFORE the restore; a restore that fails twice prints a WARNING
     and Spearman + Visualization still run.
  T3 run() exception path (target lines 304-312): evaluate() raising is
     re-raised unchanged even when the restore also fails.

Usage, from the Pellet folder (real imports; model/system are mocks; outputs go
to a temporary folder, not CBP_Biorefinery/Output):
    python check_basis_ua_runner_2026_10_21.py
Checker smoke mode (no biosteam needed):
    python check_basis_ua_runner_2026_10_21.py --mock --target /path/to/ua_runner_2026_10_21.py
"""
import argparse
import importlib
import io
import shutil
import sys
import tempfile
import types
from contextlib import redirect_stdout
from pathlib import Path

RESULTS = []


def check(label, cond, detail=''):
    RESULTS.append(bool(cond))
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}" + (f" -- {detail}" if detail else ''))


# ---------------------------------------------------------------- mocks
class MockSystem:
    """Records the call order of simulate / empty_recycles / reset_cache."""
    def __init__(self, fails):
        self.fails, self.n_sim, self.log = fails, 0, []
        unit = types.SimpleNamespace(thermo=types.SimpleNamespace(
            Gamma=type('DortmundActivityCoefficients', (), {})))
        self.units = [unit]

    def simulate(self):
        self.n_sim += 1
        self.log.append('simulate')
        if self.n_sim <= self.fails:
            raise RuntimeError(f'mock R203 infeasible (simulate call {self.n_sim})')

    def empty_recycles(self):
        self.log.append('empty_recycles')

    def reset_cache(self):
        self.log.append('reset_cache')


class MockParam:
    def __init__(self, log):
        self.baseline, self.val, self.log = 1.0, 2.0, log

    def setter(self, v):
        self.val = v
        self.log.append('setter')


class MockModel:
    def __init__(self, system, evaluate_raises=False):
        self.parameters = [MockParam(system.log), MockParam(system.log)]
        self.metrics = [lambda: 6.5136]
        self.evaluate_raises = evaluate_raises
        self.spearman_called = False

    def sample(self, N, rule):
        return list(range(N))

    def load_samples(self, s):
        pass

    def evaluate(self, notify=0):
        if self.evaluate_raises:
            raise ValueError('mock evaluate failure')

    @property
    def table(self):
        import pandas as pd
        cols = pd.MultiIndex.from_tuples([('-', 'Minimum SAF selling price [USD/Gal]')])
        return pd.DataFrame([[6.4], [6.6]], columns=cols)

    def spearman_r(self, filter=None):
        import pandas as pd
        self.spearman_called = True
        rho = pd.DataFrame({'MSSP': [0.5]}, index=pd.MultiIndex.from_tuples([('E', 'p')]))
        return rho, types.SimpleNamespace(to_excel=lambda *a, **k: None)


class _Writer:
    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False


# ---------------------------------------------------------------- loading
def _install_mock_modules():
    bst = types.ModuleType('biosteam')
    bst.settings = types.SimpleNamespace(CEPCI=800, electricity_price=0.0813)
    ev = types.ModuleType('biosteam.evaluation')
    pr = types.ModuleType('biosteam.evaluation._prediction')
    pr.ConvergenceModel = type('ConvergenceModel', (), {'load_responses': lambda self: None})
    bst.evaluation = ev
    ev._prediction = pr
    mpl = types.ModuleType('matplotlib')
    mpl.use = lambda *a, **k: None
    g = types.ModuleType('dortmund_gamma_guard_2026_10_23')
    g.apply_dortmund_gamma_guard = lambda: None
    g.fallback_count = lambda: 0
    rules = types.ModuleType('ua_rules_2026_10_21')
    for n in ('ELECTRICITY_BOUNDS_2019', 'ELECTRICITY_BOUNDS_2024', 'apply_ua_rules',
              'add_r337_reaction_parameters', 'add_etj_reaction_parameters', 'dump_parameters'):
        setattr(rules, n, None)
    sys.modules.update({'biosteam': bst, 'biosteam.evaluation': ev,
                        'biosteam.evaluation._prediction': pr, 'matplotlib': mpl,
                        'dortmund_gamma_guard_2026_10_23': g, 'ua_rules_2026_10_21': rules})
    try:
        import pandas  # noqa: F401  (real pandas is used for the mock table)
    except ImportError:
        sys.exit('pandas is required even in --mock mode')


def _load(mock, target):
    if not mock:
        return importlib.import_module('ua_runner_2026_10_21')
    _install_mock_modules()
    root = Path(tempfile.mkdtemp(prefix='ua_restore_chk_'))
    (root / 'ATJ').mkdir()
    pellet = root / 'CBP' / 'sub' / 'Pellet'
    pellet.mkdir(parents=True)
    (root / 'CBP' / 'cbp_reactor.py').write_text('')
    shutil.copy(target, pellet / 'ua_runner_2026_10_21.py')
    sys.path.insert(0, str(pellet))
    return importlib.import_module('ua_runner_2026_10_21')


# ---------------------------------------------------------------- tests
def t1(r):
    print('T1 _restore_baseline')
    for fails, expect_raise, expect_log in (
            (0, False, ['setter', 'setter', 'simulate']),
            (1, False, ['setter', 'setter', 'simulate', 'empty_recycles', 'reset_cache', 'setter', 'setter', 'simulate']),
            (2, True, ['setter', 'setter', 'simulate', 'empty_recycles', 'reset_cache', 'setter', 'setter', 'simulate'])):
        s = MockSystem(fails)
        m = MockModel(s)
        b = {'tea': types.SimpleNamespace(system=s), 'metric': 'Minimum SAF selling price'}
        raised = False
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                r._restore_baseline(m, b)
        except RuntimeError:
            raised = True
        check(f'fails={fails}: raised={expect_raise}', raised == expect_raise, f'raised={raised}')
        check(f'fails={fails}: call order', s.log == expect_log, str(s.log))
        check(f'fails={fails}: parameters at baseline', all(p.val == 1.0 for p in m.parameters))


def _patch_run(r, fails, evaluate_raises, vis_calls):
    s = MockSystem(fails)
    m = MockModel(s, evaluate_raises)
    b = {'tea': types.SimpleNamespace(system=s, save_report=lambda *a: None),
         'metric': 'Minimum SAF selling price', 'saf': True}
    r.build_model = lambda config: (m, {}, b)
    r._check_baseline = lambda model, b: 6.5
    r.dump_parameters = lambda *a, **k: None
    r.fallback_count = lambda: 0
    r.pd = types.SimpleNamespace(ExcelWriter=_Writer)
    vis = types.ModuleType('ua_visualization_2026_10_21')
    vis.Visualization = vis.Visualization_SAF = lambda model, name, output_dir: vis_calls.append(name)
    sys.modules['ua_visualization_2026_10_21'] = vis
    return m, s


def t2_t3(r):
    tmp = Path(tempfile.mkdtemp(prefix='ua_restore_out_'))
    r._CBP_BIOREFINERY = tmp          # run() writes under _CBP_BIOREFINERY/Output (target line 270)
    print('T2 run() normal path, restore fails twice')
    vis_calls = []
    m, s = _patch_run(r, fails=2, evaluate_raises=False, vis_calls=vis_calls)
    buf = io.StringIO()
    err = None
    try:
        with redirect_stdout(buf):
            r.run('mockcheck', 2, notify=0)
    except Exception as e:
        err = e
    out = buf.getvalue()
    check('run() completes', err is None, repr(err))
    i_ok = out.find('samples evaluated successfully')
    i_fb = out.find('fallbacks during sampling')
    i_retry = out.find('emptying recycles and retrying once')
    i_warn = out.find('WARNING: restoring the baseline failed (')
    check('n_ok and fallback lines print before the restore', -1 < i_ok < i_retry and -1 < i_fb < i_retry,
          f'positions ok={i_ok} fb={i_fb} retry={i_retry}')
    check('WARNING printed after the retry', i_warn > i_retry > -1)
    check('Spearman ran', m.spearman_called)
    check('Visualization ran', vis_calls == ['mockcheck'], str(vis_calls))
    print('T3 run() exception path: evaluate raises, restore fails twice')
    vis_calls = []
    _patch_run(r, fails=2, evaluate_raises=True, vis_calls=vis_calls)
    err = None
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            r.run('mockcheck', 2, notify=0)
    except BaseException as e:
        err = e
    check('original ValueError re-raised', isinstance(err, ValueError) and 'mock evaluate' in str(err), repr(err))
    check('restore WARNING printed', 'restoring the baseline also failed' in buf.getvalue())
    check('Visualization not run', vis_calls == [])
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--mock', action='store_true')
    ap.add_argument('--target', default='ua_runner_2026_10_21.py')
    a = ap.parse_args()
    r = _load(a.mock, a.target)
    t1(r)
    t2_t3(r)
    print('\nRESULT:', 'ALL PASS' if all(RESULTS) else f'{RESULTS.count(False)} FAIL')
    sys.exit(0 if all(RESULTS) else 1)
