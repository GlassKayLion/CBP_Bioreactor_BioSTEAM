# -*- coding: utf-8 -*-
"""
dortmund_gamma_guard_2026_10_23.py
==================================
Guard for a segmentation fault in thermosteam 0.42.2's Dortmund (modified)
UNIFAC activity coefficients. Applied by ua_runner_2026_10_21.py before any
build (Kay Glass, 2026-10-23: keep gamma = 1 for chemicals without Dortmund
groups and guard the crash).

The defect (thermosteam/equilibrium/activity_coefficients.py, 0.42.2)
-------------------------------------------------------------------
``gamma_modified_UNIFAC`` (lines 157-181, numba ``@njit``) builds the
sub-composition ``x_sub`` of the chemicals that have Dortmund groups and
computes ``gamma_sub`` only ``if xsum:`` (line 168). The loop that copies
``gamma_sub`` into the result (lines 177-180) runs in either case. When every
group-bearing chemical has a mole fraction of exactly zero, ``gamma_sub`` is
never assigned and the compiled code reads it through a null pointer:
SIGSEGV at address 0x0, with no Python exception. In plain Python the same
code would raise UnboundLocalError.

Seen on 2026-10-22/23, and consistent with this defect: the saf_A and saf_B
UA runs died within their first few samples (macOS crash reports
python3.9-2026-10-22-211240/211250.ips: EXC_BAD_ACCESS, KERN_INVALID_ADDRESS
at 0x0). The faulthandler trace of the saf_A 20-sample trial ends in
thermosteam/equilibrium/vle.py:47 (xV_iter; that line calls f_gamma and
f_phi, and f_phi is the ideal default with no compiled path) under
biosteam/units/mixing.py:87 (Mixer._run, a rigorous mix_from) inside a
recycle loop. Reproduced outside the project: Water, Ethanol, Hydrogen with
x = [0, 0, 1] at 350 K -> exit code 139. The composition at the crash was
not captured; a guarded saf_A run that reports fallbacks > 0 and finishes
confirms the attribution.

The guard
---------
``gamma_modified_UNIFAC_guarded`` has the same signature. When two or more
chemicals carry Dortmund groups and their mole fractions sum to exactly zero,
it returns ones (gamma = 1 for every chemical); in every other case it calls
the original function with the same arguments, so results are unchanged
bit for bit. Returning ones is what the original function already returns
when fewer than two chemicals carry groups (``if N_chemicals > 1`` at line
163), and what DortmundActivityCoefficients documents for chemicals without
groups ("Activity coefficients of chemicals with missing groups are default
to 1", line 338).

It is installed by replacing the ``f`` property of
DortmundActivityCoefficients (lines 420-422). Every caller reads ``gamma.f``
when it runs, not at construction: vle.py:1198/1201/1232, dew_point.py:126,
lle.py:328/333, and GroupActivityCoefficients.__call__ (line 342; used by
bubble_point.py:120/264, sle.py:325, fugacities.py:55 and
biosteam/units/phase_equilibrium.py:571/1795). Two
callers are themselves numba functions that receive ``f_gamma`` as an
argument (lle.py:23 liquid_activities, vle.py:1254 liquid_fugacity), so the
guard is compiled with numba too (a plain Python wrapper would not work there).

Fallback count: each time the guard returns ones it increments a Python-level
counter through ``numba.objmode`` (only on that branch, so the counter adds
nothing to the normal path; the guard itself adds a small sub-composition sum
and one extra call per evaluation). ``fallback_count()`` reports it, so the runner can say how
often gamma = 1 was substituted.

Scope: only DortmundActivityCoefficients (the BioSTEAM default; the project's
Thermo objects are all built with the default Gamma). NISTActivityCoefficients
keeps its own copy of the original property and is NOT guarded; the runner
stops if any unit uses an activity model other than Dortmund or ideal. UNIFAC, NIST and the
equation-of-state activity models are not touched.
"""
from __future__ import annotations

import numpy as np
import numba
from numba import njit
import thermosteam as tmo
from thermosteam.equilibrium import activity_coefficients as _ac

__all__ = ('apply_dortmund_gamma_guard', 'fallback_count',
           'gamma_modified_UNIFAC_guarded')

# The defect and the line numbers above were read in this exact version.
EXPECTED_THERMOSTEAM_VERSION = '0.42.2'

_ORIGINAL = _ac.gamma_modified_UNIFAC
_COUNTER = [0]


def _increment():
    _COUNTER[0] += 1


@njit(cache=False)
def gamma_modified_UNIFAC_guarded(x, T, interactions,
                                  group_psis, group_mask, qs, rs, Qs,
                                  chemgroups, chem_Qfractions, index):
    N_chemicals = index.size
    if N_chemicals > 1:
        # Same sub-composition and the same sum as the original (lines 165-167).
        x_sub = np.ones(N_chemicals)
        for i, j in enumerate(index):
            x_sub[i] = x[j]
        if x_sub.sum() == 0.:
            with numba.objmode():
                _increment()
            return np.ones(x.size)
    return _ORIGINAL(x, T, interactions, group_psis, group_mask, qs, rs, Qs,
                     chemgroups, chem_Qfractions, index)


def _guarded_f(self):
    return gamma_modified_UNIFAC_guarded


def apply_dortmund_gamma_guard():
    """Install the guard (idempotent). Raises if thermosteam is not the version
    the defect was read in, or if DortmundActivityCoefficients.f is not the
    original function (something else already replaced it)."""
    cls = _ac.DortmundActivityCoefficients
    if cls.__dict__.get('_ua_gamma_guard_applied', False):
        return
    if tmo.__version__ != EXPECTED_THERMOSTEAM_VERSION:
        raise RuntimeError(
            f'thermosteam {tmo.__version__} is installed; the Dortmund gamma guard '
            f'was written against {EXPECTED_THERMOSTEAM_VERSION}. Re-read '
            'thermosteam/equilibrium/activity_coefficients.py before using it.')
    if cls.__dict__['f'].fget(None) is not _ORIGINAL:
        raise RuntimeError('DortmundActivityCoefficients.f is not the original '
                           'gamma_modified_UNIFAC; refusing to stack a second patch.')
    cls.f = property(_guarded_f)
    cls._ua_gamma_guard_applied = True
    print('  [gamma guard] DortmundActivityCoefficients.f -> gamma_modified_UNIFAC_guarded '
          '(gamma = 1 when every group-bearing chemical is at zero; '
          'thermosteam 0.42.2 segfaults there)')


def fallback_count():
    """Number of times the guard returned gamma = 1 in this process."""
    return _COUNTER[0]
