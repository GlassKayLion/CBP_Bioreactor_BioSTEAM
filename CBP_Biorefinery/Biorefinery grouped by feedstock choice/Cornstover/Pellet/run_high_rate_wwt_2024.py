#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_high_rate_wwt_2024.py  (Kay Glass, 2026-12-14; NEW FILE, no existing file changed)

Runs the 2024 ethanol build or SAF configuration B with BioSTEAM's high-rate wastewater
treatment (high_rate_wwt_splice.py) in place of the conventional NREL WWT.

How: the existing driver's WWT-splice slot (the call to
apply_kubis_anaerobic_only_wwt_splice, after the build and before the pellet scenario)
is pointed at apply_high_rate_wwt_splice for this run only. Everything else is the existing driver, unchanged. The original
function is put back afterwards.

Note: the existing drivers' printouts still say "Kubis WWT splice" for this slot; the
summary printed at the end of this script is the one to read. Like every run of the
existing builds, this rewrites the build's own Excel outputs in this folder
(Scale_performance_CBP_final.xlsx, COST_BREAKDOWN_CS_updated.xlsx, VOC_cs_3.xlsx).

Usage (one build per Python process):
    python run_high_rate_wwt_2024.py ethanol            # 2024 ethanol, high-rate WWT
    python run_high_rate_wwt_2024.py saf_b              # SAF config B, high-rate WWT
    python run_high_rate_wwt_2024.py ethanol --skip-AeF # NOT supported: raises (the skipped
                                                        # polishing filter drops the recycle)
    python run_high_rate_wwt_2024.py ethanol --no-ic-fix # BioSTEAM's IC as is (biogas counted twice)
    python run_high_rate_wwt_2024.py ethanol --no-escalation # Shoener items left unescalated
    python run_high_rate_wwt_2024.py ethanol --series-digestion # BioSTEAM's IC/AnMBR reactions
                                                        # (series; IC sludge overwrite + decay), still
                                                        # with the duplicate-biogas fix unless --no-ic-fix
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import high_rate_wwt_splice as hr  # noqa: E402  (also imports bd_fix)


def solve(config='ethanol', skip_AeF=False, fix_ic_biogas=True, escalate_shoener_2014=True,
          parallel_digestion=True, **kwargs):
    if config == 'ethanol':
        import ethanol_only_mesp_cornstover_kubis_wwt_fork_2024cost as base
        fn = base.solve_ethanol_only_mesp_with_kubis_wwt_fork_2024cost
    elif config == 'saf_b':
        import saf_config_b_2024_kubis_wwt_pellet as base
        fn = base.solve_saf_mssp_config_b_2024
    else:
        raise ValueError(f"config must be 'ethanol' or 'saf_b', not {config!r}")
    original = base.apply_kubis_anaerobic_only_wwt_splice
    base.apply_kubis_anaerobic_only_wwt_splice = hr.apply_high_rate_wwt_splice
    try:
        return fn(apply_wwt_splice=True,
                  wwt_splice_kwargs={'skip_AeF': skip_AeF, 'fix_ic_biogas': fix_ic_biogas,
                                     'escalate_shoener_2014': escalate_shoener_2014,
                                     'parallel_digestion': parallel_digestion},
                  **kwargs)
    finally:
        base.apply_kubis_anaerobic_only_wwt_splice = original


def summary(r, config):
    """Print the final price and WWT figures. Everything is read from the LIVE objects at
    the end of the run (after pellet scenario, Tier A/B), not the splice-time report."""
    price = r['ethanol_MESP_gal_after_full_scenario_ii'] if config == 'ethanol' else r['MSSP_gal']
    w = r['wwt_splice_report']
    tea = r['pellet_result']['tea']
    FE = r['pellet_result']['F']
    print('\n' + '=' * 70)
    print(f"HIGH-RATE WWT SUMMARY ({config})")
    print('=' * 70)
    import biosteam as bst
    if not w.get('applied'):
        note = ''
    elif w.get('escalate_shoener_2014'):
        note = ('; AnMBR/polishing-filter items escalated from 2014 (Shoener et al. 2016); '
                'belt thickener and AnMBR membrane lines unescalated, see high_rate_wwt_splice.py')
    else:
        note = '; AnMBR/polishing-filter capital NOT escalated (unstated year)'

    print(f"  {'MESP' if config == 'ethanol' else 'MSSP'}: {price:.4f} USD/gal "
          f"(CEPCI {bst.CE:g} basis{note}),  TCI {tea.TCI / 1e6:.1f} MM USD")
    if not w.get('applied'):
        print(f"  WWT: conventional (high-rate splice not applied: {w.get('abort_reason')})")
        return price
    if w.get('resimulate_ok') is False:
        print(f"  *** WWT splice re-simulation FAILED: {w.get('resimulate_error')} -- "
              "the price above is not trustworthy")
        return price
    units = set(tea.system.units)
    wwt = [FE.unit[i] for i in w['new_unit_ids'] if FE.unit[i] in units]
    W = set(wwt)
    print(f"  WWT units in the TEA system: {[u.ID for u in wwt]}")
    print("  wastewater in: "
          f"{[(sid, src, round(FE.stream[sid].F_mass, 1)) for sid, src, _f in w['wastewater_streams']]}")
    print(f"  reconnected: {w['reconnected_sinks']}")
    print(f"  WWT installed cost {sum(u.installed_cost for u in wwt) / 1e6:.2f} MM USD, "
          f"power {sum(u.power_utility.rate for u in wwt):,.0f} kW")
    for u in sorted(wwt, key=lambda u: -u.installed_cost)[:6]:
        print(f"      {u.ID:>10}: {u.installed_cost / 1e6:8.2f} MM USD")
    up, s603, s604 = FE.unit['Upgrading'], FE.unit['S603'], FE.unit['S604']
    print(f"  biogas {up.outs[1].F_mass:,.1f} kg/h, RNG {up.outs[0].F_mass:,.1f}, "
          f"sludge cake {s603.outs[1].F_mass:,.1f}, RO water {s604.outs[0].F_mass:,.0f}, "
          f"brine {s604.outs[1].F_mass:,.0f} kg/h")
    m_in = sum(s.F_mass for u in wwt for s in u.ins if s.source not in W)
    m_out = sum(s.F_mass for u in wwt for s in u.outs if s.sink not in W)
    print(f"  WWT mass out/in = {m_out / m_in:.6f}")
    from biosteam.wastewater.high_rate.utils import compute_stream_COD
    ww = [FE.stream[sid] for sid, _src, _f in w['wastewater_streams']]
    cod_in = sum(compute_stream_COD(s) * s.F_vol for s in ww)  # kg/m3 * m3/h = kg/h
    ch4 = up.outs[1].imass['CH4'] + up.outs[0].imass['CH4']
    print(f"  influent COD {cod_in:,.0f} kg/h, CH4 {ch4:,.1f} kg/h = {4 * ch4:,.0f} kg COD/h "
          f"({4 * ch4 / cod_in:.2f} of influent COD; must be < 1)")
    gains = {u.ID: round(sum(s.F_mass for s in u.outs) - sum(s.F_mass for s in u.ins), 1)
             for u in wwt}
    gains = {k: v for k, v in gains.items() if abs(v) > 1}
    print(f"  units with |out - in| > 1 kg/h: {gains or 'none'}")
    print(f"  IC run: {w.get('ic_run')}; AnMBR reactions: "
          f"{'parallel' if w.get('parallel_digestion') else 'BioSTEAM (series)'}")
    bd = FE.unit['R601'].biodegradability
    print(f"  bd_fix check (IC): Arabinose {bd.get('Arabinose')}, "
          f"SolubleLignin {bd.get('SolubleLignin')}")
    print('=' * 70)
    return price


if __name__ == '__main__':
    args = sys.argv[1:]
    cfg = args[0] if args and not args[0].startswith('--') else 'ethanol'
    result = solve(cfg, skip_AeF='--skip-AeF' in args, fix_ic_biogas='--no-ic-fix' not in args,
                   escalate_shoener_2014='--no-escalation' not in args,
                   parallel_digestion='--series-digestion' not in args)
    summary(result, cfg)
