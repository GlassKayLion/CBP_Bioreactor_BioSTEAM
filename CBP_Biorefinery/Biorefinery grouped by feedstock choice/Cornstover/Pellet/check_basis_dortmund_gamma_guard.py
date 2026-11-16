# -*- coding: utf-8 -*-
"""
check_basis_dortmund_gamma_guard.py  (independent checker, 2026-10-23)
=====================================================================
NOT EXECUTED IN KAY'S ENVIRONMENT. It was run by the checker only in a Linux
venv (python 3.9, thermosteam 0.42.2, biosteam 2.44.3, numba 0.60.0) against
the real thermosteam, not in her macOS x86_64/Rosetta conda py39 env.

Run in her py39 env (no project build needed):
    python check_basis_dortmund_gamma_guard.py --guard-dir <folder with dortmund_gamma_guard_2026_10_23.py>
    # optional: also show that the UNGUARDED original segfaults in a child process
    # (macOS will show a "Python quit unexpectedly" crash report for the child; harmless)
    python check_basis_dortmund_gamma_guard.py --guard-dir <...> --confirm-original-crash

Everything that could segfault runs in a child process (subprocess); the parent
only reads the child's JSON / exit code, so a crash cannot kill this script.

What is checked (source lines are thermosteam 0.42.2, read by the checker):
  V1 versions: thermosteam == 0.42.2 (guard raises otherwise, guard:110),
     biosteam 2.44.3 (printed), numba >= 0.57.0 (thermosteam METADATA Requires-Dist),
     numba / numpy / python / platform printed.
  V2 the defect is present: inspect.getsourcelines(gamma_modified_UNIFAC) starts at
     activity_coefficients.py:157 and contains 'if xsum:' (line 168) and
     'value = gamma_sub[i]' (line 178).
  V3 guard installs: DortmundActivityCoefficients.f (property, ac.py:420-422) returns
     gamma_modified_UNIFAC before and gamma_modified_UNIFAC_guarded after
     apply_dortmund_gamma_guard() (guard:118); second apply is a no-op (guard:108);
     an instance created BEFORE apply (cached in DortmundActivityCoefficients._cached,
     ac.py:252-253/290) also returns the guarded function; NISTActivityCoefficients.f
     (ac.py:464, a copy of the ORIGINAL property object) is unchanged (out of scope).
  V4 crash case through the guard returns ones (guard:91-94) via G(x, T) (ac.py:342),
     lle.liquid_activities (lle.py:22-28, njit cache=True) and vle.liquid_fugacity
     (vle.py:1253-1260, njit cache=True); fallback_count() increments once per call.
  V5 equivalence: original vs guarded, bit for bit, on fixed non-crash compositions
     (incl. NaN, -0.0 in one slot, negative entry, single chemical, 1e-300 scaled).
"""
import argparse
import json
import os
import platform
import subprocess
import sys
import textwrap

EXPECTED_TMO = '0.42.2'
EXPECTED_BST = '2.44.3'
MIN_NUMBA = (0, 57, 0)

CHILD = textwrap.dedent(r'''
import sys, json, warnings, inspect
warnings.simplefilter('ignore')
import numpy as np
sys.path.insert(0, sys.argv[1])
mode = sys.argv[2]
import thermosteam as tmo
from thermosteam.equilibrium import activity_coefficients as ac, lle, vle
out = {}
chems = tmo.Chemicals(['Water', 'Ethanol', 'Hydrogen'], cache=True)
G = ac.DortmundActivityCoefficients(chems)
out['index'] = [int(i) for i in G._index]
crash_x = np.array([0., 0., 1.])
if mode == 'original_crash':
    print('about to call the unguarded original with', crash_x.tolist(), flush=True)
    r = ac.gamma_modified_UNIFAC(crash_x.copy(), 350., *G.args)
    out['original_crash_result'] = r.tolist()     # only reached if it did NOT crash
    print('JSON' + json.dumps(out)); sys.exit(0)

lines, start = inspect.getsourcelines(ac.gamma_modified_UNIFAC.py_func)
src = ''.join(lines)
out['src_start_line'] = start
out['src_has_if_xsum'] = 'if xsum:' in src
out['src_line_168'] = lines[168 - start].strip() if 0 <= 168 - start < len(lines) else None
out['src_line_178'] = lines[178 - start].strip() if 0 <= 178 - start < len(lines) else None

import dortmund_gamma_guard_2026_10_23 as g
cls = ac.DortmundActivityCoefficients
out['f_before_is_original'] = G.f is ac.gamma_modified_UNIFAC
# equivalence set computed BEFORE apply, with the original (non-crash inputs only)
sets = [['Water', 'Ethanol', 'Hydrogen'],
        ['Hydrogen', 'Water', 'CO2', 'Ethanol', 'Ethylene', 'Octane', 'Dodecane']]
comps = {}
for names in sets:
    n = len(names)
    base = np.linspace(1., 2., n); base /= base.sum()
    xs = [base, base * 1e-300, np.eye(n)[1], base.copy(), base.copy(), base.copy()]
    xs[3][0] = np.nan
    xs[4][0] = -0.0
    xs[5][1] = -0.05
    comps[tuple(names)] = xs
orig_bits = {}
for names, xs in comps.items():
    Gi = ac.DortmundActivityCoefficients(tmo.Chemicals(list(names), cache=True))
    for k, x in enumerate(xs):
        for T in (300., 350., 450.):
            r = ac.gamma_modified_UNIFAC(x.copy(), T, *Gi.args)
            orig_bits[f'{names}|{k}|{T}'] = r.view(np.int64).tolist()

g.apply_dortmund_gamma_guard()
g.apply_dortmund_gamma_guard()            # idempotent
out['flag_set'] = bool(cls.__dict__.get('_ua_gamma_guard_applied', False))
out['f_after_is_guarded'] = cls(chems).f is g.gamma_modified_UNIFAC_guarded
out['preexisting_instance_is_cached_and_guarded'] = (cls(chems) is G) and (G.f is g.gamma_modified_UNIFAC_guarded)
out['nist_f_still_original'] = ac.NISTActivityCoefficients.__dict__['f'].fget(None) is ac.gamma_modified_UNIFAC
c0 = g.fallback_count()
out['G_call_crash'] = G(crash_x, 350.).tolist()
out['liquid_activities_crash'] = lle.liquid_activities(np.array([0., 0., 5.]), 350., G.f, G.args).tolist()
out['liquid_fugacity_crash'] = vle.liquid_fugacity(np.array([0., 0., 5.]), 350., np.ones(3), G.f, G.args).tolist()
out['fallback_delta'] = g.fallback_count() - c0
mism = []
for names, xs in comps.items():
    Gi = ac.DortmundActivityCoefficients(tmo.Chemicals(list(names), cache=True))
    for k, x in enumerate(xs):
        for T in (300., 350., 450.):
            r = Gi(x.copy(), T)                       # through the patched property
            if r.view(np.int64).tolist() != orig_bits[f'{names}|{k}|{T}']:
                mism.append(f'{names}|{k}|{T}')
out['n_equiv_checked'] = len(orig_bits)
out['equiv_mismatches'] = mism
out['fallback_after_equiv'] = g.fallback_count() - c0
print('JSON' + json.dumps(out))
''')


def run_child(guard_dir, mode):
    p = subprocess.run([sys.executable, '-c', CHILD, guard_dir, mode],
                       capture_output=True, text=True, cwd=guard_dir)
    data = None
    for line in p.stdout.splitlines():
        if line.startswith('JSON'):
            data = json.loads(line[4:])
    return p.returncode, data, p.stdout, p.stderr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--guard-dir', default=os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument('--confirm-original-crash', action='store_true')
    a = ap.parse_args()
    guard_dir = os.path.abspath(a.guard_dir)
    if not os.path.isfile(os.path.join(guard_dir, 'dortmund_gamma_guard_2026_10_23.py')):
        sys.exit(f'dortmund_gamma_guard_2026_10_23.py not found in {guard_dir}')

    fails = []

    def check(name, ok, detail=''):
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f' -- {detail}' if detail else ''))
        if not ok:
            fails.append(name)

    import numpy, numba, thermosteam, biosteam
    nb = tuple(int(p) for p in numba.__version__.split('.')[:3] if p.isdigit())
    print('V1 versions')
    print(f'  python {platform.python_version()} | {platform.platform()} | machine {platform.machine()}')
    print(f'  thermosteam {thermosteam.__version__} | biosteam {biosteam.__version__} | '
          f'numba {numba.__version__} | numpy {numpy.__version__}')
    check('thermosteam == 0.42.2', thermosteam.__version__ == EXPECTED_TMO)
    check('biosteam == 2.44.3', biosteam.__version__ == EXPECTED_BST)
    check('numba >= 0.57.0 (thermosteam 0.42.2 requirement)', nb >= MIN_NUMBA, numba.__version__)

    rc, d, so, se = run_child(guard_dir, 'guarded')
    print(f'child (guarded checks) exit code {rc}')
    if d is None:
        print(so[-3000:]); print(se[-3000:])
        check('guarded child produced results (no crash)', False, f'exit code {rc}')
    else:
        print('V2 defect present in the installed thermosteam')
        check('gamma_modified_UNIFAC decorator at activity_coefficients.py:157',
              d['src_start_line'] == 157, str(d['src_start_line']))
        check("line 168 is 'if xsum:'", d['src_line_168'] == 'if xsum:', repr(d['src_line_168']))
        check("line 178 is 'value = gamma_sub[i]'", d['src_line_178'] == 'value = gamma_sub[i]',
              repr(d['src_line_178']))
        print('V3 guard installs')
        check('f is original before apply', d['f_before_is_original'])
        check('class flag set', d['flag_set'])
        check('f is guarded after apply', d['f_after_is_guarded'])
        check('pre-existing cached instance picks up the guard', d['preexisting_instance_is_cached_and_guarded'])
        check('NIST f untouched (still original; outside the guard scope)', d['nist_f_still_original'])
        print('V4 crash composition [0, 0, 1] (Water, Ethanol, Hydrogen; index %s) through the guard' % d['index'])
        check('G(x, T) returns ones', d['G_call_crash'] == [1.0, 1.0, 1.0], str(d['G_call_crash']))
        check('lle.liquid_activities returns x * 1', d['liquid_activities_crash'] == [0.0, 0.0, 1.0],
              str(d['liquid_activities_crash']))
        check('vle.liquid_fugacity returns x * 1 * pcf_Psats', d['liquid_fugacity_crash'] == [0.0, 0.0, 1.0],
              str(d['liquid_fugacity_crash']))
        check('fallback_count incremented exactly 3 times', d['fallback_delta'] == 3, str(d['fallback_delta']))
        print('V5 equivalence (bit for bit) on non-crash compositions')
        check(f"{d['n_equiv_checked']} cases identical", not d['equiv_mismatches'], str(d['equiv_mismatches'][:5]))
        check('no fallback on non-crash cases', d['fallback_after_equiv'] == 3, str(d['fallback_after_equiv']))

    if a.confirm_original_crash:
        rc0, d0, so0, se0 = run_child(guard_dir, 'original_crash')
        crashed = rc0 in (-11, 139, -10, 138)   # SIGSEGV (or SIGBUS on macOS)
        print(f'child (UNGUARDED original, crash case) exit code {rc0}')
        check('unguarded original crashes on [0, 0, 1] (confirms the defect in this env)', crashed,
              'did not crash' if d0 else '')

    print('\nRESULT:', 'ALL PASS' if not fails else f'{len(fails)} FAIL: {fails}')
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
