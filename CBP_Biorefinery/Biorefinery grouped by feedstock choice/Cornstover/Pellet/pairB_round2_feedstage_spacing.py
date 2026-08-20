#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pairB_round2_feedstage_spacing.py

Pair B, round 2 -- NEW evidence, distinct from
pairB_round1_singlefeed_check.py / pairB_round1_convergence_check.py /
pairB_round2_split_vs_pooled_realfeed.py (this script does not reuse
their output; it runs a new, wider controlled comparison).

Holds feed COMPOSITION, total mass, N_stages, per-stage pressure
profile, VLE model/thermo (bst.settings.set_thermo(['Water','Ethanol'])),
and MESH solver settings (maxiter/fallback_maxiter/molar_tolerance/
relative_molar_tolerance) IDENTICAL across every configuration tested
-- i.e. every variable the seeded facts say is already ruled out
(feed composition, feed pressure, VLE model) is controlled to be
literally the same in every run below, on the SAME clean binary
Water/Ethanol material. The ONLY thing varied is how that single fixed
mass of feed is introduced to the column:

  (a) POOLED   -- both streams mixed into ONE feed at ONE stage (mid-column, 12)
  (b) SPLIT-ADJACENT -- same two streams kept separate but fed to
      ADJACENT stages (12, 11)
  (c) SPLIT-PRODUCTION -- same two streams fed to RectificationColumn's
      actual production stages (15, 9) -- 6 stages apart
  (d) SPLIT-EXTREME -- same two streams fed to the top and bottom of
      the column (23, 0) -- maximally apart

For every configuration, biosteam's own `.converged` flag is read and
printed (checklist item 3); results are reported for BOTH converged and
non-converged points, labeled, not filtered silently.

Run
----
    python3 pairB_round2_feedstage_spacing.py
"""
from __future__ import annotations
import os
import importlib.util
import biosteam as bst

print("biosteam version:", bst.__version__)
assert bst.__version__ == '2.44.3', "version mismatch -- evidence invalid"

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load(fn, tag):
    p = os.path.join(_HERE, fn)
    spec = importlib.util.spec_from_file_location(f'pairB_r2spacing__{tag}', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    print(f"  [LOAD] {fn} -> {m.__file__}")
    return m


bst.settings.set_thermo(['Water', 'Ethanol'], cache=True)
print("Gamma class (VLE activity model):", bst.settings.thermo.Gamma)

MAXITER = 200
FALLBACK_MAXITER = 50
MOLAR_TOL = 1e-4
RELMOLAR_TOL = 1e-6
N_STAGES = 24
P_TOP = 3.1 * 101325.0
DP = 0.006 * 101325.0

REFLUX_POINTS = [1.67, 2.5, 3.5, 4.83]
BOILUP_POINTS = [0.5, 1.5, 2.5, 3.4]


def massfrac(stream, chem='Ethanol'):
    F = stream.F_mass
    return (stream.imass[chem] / F) if F > 0 else 0.0


def build_clean_feeds(tag):
    """Same clean binary streams used by pairB_round1_convergence_check.py
    and pairB_round1_singlefeed_check.py (verified identical total mass
    below), rebuilt fresh per call so no state leaks between trials."""
    wet_vapor = bst.Stream(f'wet_ethanol_vapor_{tag}', Water=6800, Ethanol=2650,
                            phase='g', T=356.0)
    sieve_recycle = bst.Stream(f'sieve_recycle_{tag}', Water=1100, Ethanol=190,
                                phase='l', T=320.0)
    return wet_vapor, sieve_recycle


def run_config(tag, feed_stages, pooled, reflux, boilup):
    v, l = build_clean_feeds(tag)
    if pooled:
        pooled_feed = bst.Stream(f'pooled_{tag}')
        pooled_feed.mix_from([v, l])
        ins = [pooled_feed]
    else:
        ins = [v, l]
    col = bst.MESHDistillation(
        None, ins=ins, outs=[f'.{tag}_top', f'.{tag}_bot'],
        LHK=('Ethanol', 'Water'), N_stages=N_STAGES,
        feed_stages=feed_stages, reflux=reflux, boilup=boilup,
        P=P_TOP, maxiter=MAXITER,
    )
    col.fallback_maxiter = FALLBACK_MAXITER
    col.molar_tolerance = MOLAR_TOL
    col.relative_molar_tolerance = RELMOLAR_TOL
    for i, stage in enumerate(col.stages):
        stage.P = P_TOP + i * DP
    col._specifications = []
    col.simulate()
    y = massfrac(col.outs[0])
    x = massfrac(col.outs[1])
    conv = getattr(col, 'converged', None)
    F_in = sum(s.F_mass for s in col.ins)
    F_out = col.outs[0].F_mass + col.outs[1].F_mass
    mb_err = abs(F_out - F_in) / F_in if F_in > 0 else float('nan')
    return y, x, conv, mb_err


CONFIGS = [
    ('POOLED (1 stage=12)',        [12],      True),
    ('SPLIT-ADJACENT (12,11)',     [12, 11],  False),
    ('SPLIT-PRODUCTION (15,9)',    [15, 9],   False),
    ('SPLIT-EXTREME (23,0)',       [23, 0],   False),
]


def main():
    # Confirm total feed mass/composition is identical across all
    # configurations before running anything.
    v0, l0 = build_clean_feeds('check')
    total = v0.F_mass + l0.F_mass
    etoh = v0.imass['Ethanol'] + l0.imass['Ethanol']
    print(f"\nFixed feed material for ALL configurations: "
          f"total={total:,.1f} kg/hr, overall ethanol wt%={etoh/total*100:.2f}%")
    print("(identical in every run below -- composition is not varied)\n")

    all_rows = {}
    for label, feed_stages, pooled in CONFIGS:
        print("=" * 100)
        print(f"CONFIG: {label}  feed_stages={feed_stages}  pooled={pooled}")
        print("=" * 100)
        print(f"{'reflux':>8} {'boilup':>8} {'y_top':>10} {'x_bot':>12} "
              f"{'converged':>10} {'mass_bal_err':>13}")
        rows = []
        for r in REFLUX_POINTS:
            for b in BOILUP_POINTS:
                import re as _re
                raw_tag = f"{label.split()[0]}_{r}_{b}".replace('.', 'p')
                tag = _re.sub(r'[^A-Za-z0-9_]', '', raw_tag)
                try:
                    y, x, conv, mb = run_config(tag, feed_stages, pooled, r, b)
                except Exception as e:
                    print(f"{r:>8.2f} {b:>8.2f}   FAILED: {e!r}")
                    continue
                print(f"{r:>8.2f} {b:>8.2f} {y:>10.4f} {x:>12.6f} "
                      f"{str(conv):>10} {mb:>13.2e}")
                rows.append((r, b, y, x, conv, mb))
        all_rows[label] = rows

    print("\n" + "=" * 100)
    print("SUMMARY -- same fixed feed material, varying ONLY feed-stage structure")
    print("=" * 100)
    print(f"{'config':>28} {'n_points':>9} {'n_converged':>12} "
          f"{'max_y_top(all)':>15} {'max_y_top(conv.only)':>21} {'n_points_y>=0.99':>18}")
    for label, rows in all_rows.items():
        n = len(rows)
        conv_rows = [r for r in rows if r[4] is True]
        n_conv = len(conv_rows)
        max_y_all = max((r[2] for r in rows), default=float('nan'))
        max_y_conv = max((r[2] for r in conv_rows), default=float('nan'))
        n_azeo = sum(1 for r in rows if r[2] >= 0.99)
        print(f"{label:>28} {n:>9} {n_conv:>12} {max_y_all:>15.4f} "
              f"{max_y_conv:>21.4f} {n_azeo:>18}")


if __name__ == '__main__':
    main()
