#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Bioindustrial-Park: BioSTEAM's Premier Biorefinery Models and Results
# Copyright (C) 2021-, Yalin Li <mailto.yalin.li@gmail.com>
#
# Part of this module is based on the cornstover biorefinery:
# https://github.com/BioSTEAMDevelopmentGroup/Bioindustrial-Park/tree/master/BioSTEAM%202.x.x/biorefineries/cornstover
#
# This module is under the UIUC open-source license. See
# github.com/BioSTEAMDevelopmentGroup/biosteam/blob/master/LICENSE.txt
# for license details.

"""Audit upstream high-rate WWT biodegradability using cornstover wastewater.

Default: run BioSTEAM's native documented cornstover/high-rate example and
compare unmodified defaults, the historical examples' explicit BD=1, and a
clearly labeled diagnostic with the dictionary retained correctly. No local
consolidated_bp reactor classes or WWT factory are used.

The original comparison functions below remain available for environments with
biorefineries.wwt. The exact linked historical sources are in wwt_reference/.
"""

from pathlib import Path
import os
import sys
import tempfile

# A short writable path avoids both environment permissions and Windows path limits.
os.environ.setdefault('NUMBA_CACHE_DIR', str(Path(tempfile.gettempdir()) / 'cbp_numba_cache'))

# Support both direct execution and importing from the repository root.
if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def _legacy_wwt():
    """Load the optional comparison API from older Bioindustrial-Park releases."""
    try:
        from biorefineries import wwt
    except ImportError as error:
        raise RuntimeError(
            'The legacy comparison needs biorefineries.wwt. '
            'The default run audits the installed native cornstover/high-rate example.'
        ) from error
    return wwt

info = {
    'abbr': 'cs',
    'WWT_ID': '6',
    'is2G': True,
    'FERM_product': ['ethanol',],
    'add_BT': False,
    'ww_price': None,
    }

CF_dct = { # all streams are feeds
    'ammonia': ('NH4OH',), # NH4OH
    'caustic': ('NaOH', 0.5), # NaOH and water
    'cellulase': ('Cellulase', 0.05), # cellulase and water
    'cornstover': ('CornStover',), # adjust for the moisture content
    'CSL': ('CSL',),
    'DAP': ('DAP',),
    'denaturant': ('Denaturant'),
    'FGD_lime': ('Lime', 0.4513), # lime and water
    'natural_gas': ('CH4',), # CH4 actually not used due to heat surplus
    'sulfuric_acid': ('H2SO4',),
    }


# %%

# =============================================================================
# Systems
# =============================================================================

def create_cs_comparison_systems(biodegradability=1): # will be multiplied by 0.86/0.05 for biogas/cell mass
    from biorefineries import cornstover as cs
    create_comparison_systems = _legacy_wwt().create_comparison_systems
    wwt_kwdct = dict.fromkeys(('IC_kwargs', 'AnMBR_kwargs',), {'biodegradability': biodegradability,})
    sys_dct = {
        'system_name': 'cornstover_sys',
        'create_wastewater_process': wwt_kwdct,
        'BT': 'BT',
        'new_wwt_connections': {'sludge': ('slurry_mixer', 0), 'biogas': ('gas_mixer', 0)},
        'CF_dct': CF_dct,
        }
    exist_sys, new_sys = create_comparison_systems(info, cs, sys_dct)
    return exist_sys, new_sys


def simulate_cs_systems(**sys_kwdct):
    global exist_sys, new_sys
    exist_sys, new_sys = create_cs_comparison_systems(**sys_kwdct)
    # If using conservative biodegradability,
    # ~235 mg/L COD, mostly (~200/>85%) due to soluble lignin, arabinose, and extract
    _legacy_wwt().simulate_systems(exist_sys, new_sys, info)
    return exist_sys, new_sys


# %%

# =============================================================================
# Models
# =============================================================================

def create_cs_comparison_models():
    create_comparison_models = _legacy_wwt().create_comparison_models
    exist_sys, new_sys = create_cs_comparison_systems()

    ##### Existing system #####
    exist_model_dct = {
        'abbr': info['abbr'],
        'CF_dct': CF_dct,
        'feedstock': 'cornstover',
        'FERM_product': info['FERM_product'],
        'sludge': 'sludge',
        'biogas': 'methane',
        'PT_solids_mixer': 'M203',
        'PT_rx': 'R201',
        'EH_mixer': 'M301',
        'fermentor': 'R303',
        'reactions': {
            'PT glucan-to-glucose': ('reactions', 0),
            'PT xylan-to-xylose': ('reactions', 8),
            'EH glucan-to-glucose': ('saccharification', 2),
            'FERM glucose-to-product': ('cofermentation', 0),
            'FERM xylose-to-product': ('cofermentation', 4),
            },
        'BT': 'BT',
        'BT_eff': ('boiler_efficiency', 'turbogenerator_efficiency'),
        'wwt_system': 'exist_sys_wwt',
        'wwt_ID': info['WWT_ID'],
        'is2G': info['is2G'],
        }
    exist_model = create_comparison_models(exist_sys, exist_model_dct)

    ##### With the new wastewater treatment process #####
    new_model_dct = exist_model_dct.copy()
    new_model_dct['biogas'] = 'biogas'
    new_model_dct['wwt_system'] = 'new_sys_wwt'
    new_model = create_comparison_models(new_sys, new_model_dct)
    return exist_model, new_model


def evaluate_cs_models(**eval_kwdct):
    global exist_model, new_model
    exist_model, new_model = create_cs_comparison_models()
    _legacy_wwt().evaluate_models(exist_model, new_model, info['abbr'], **eval_kwdct)
    return exist_model, new_model


# %%

# =============================================================================
# Run
# =============================================================================


def _historical_function(path, name, class_name=None):
    """Extract one exact upstream function without importing obsolete package APIs."""
    import ast
    tree = ast.parse(path.read_text(encoding='utf-8'))
    nodes = tree.body
    if class_name:
        nodes = next(n for n in nodes if isinstance(n, ast.ClassDef)
                     and n.name == class_name).body
    function = next(n for n in nodes if isinstance(n, ast.FunctionDef)
                    and n.name == name and (not class_name or len(n.args.args) == 2))
    function.decorator_list = []
    from biosteam.wastewater.high_rate import utils
    scope = vars(utils).copy()
    exec(compile(ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[])),
                 str(path), 'exec'), scope)
    return scope[name]


def audit_historical_sources(feed):
    """Execute the archived setters and reaction helper, preserving their bugs."""
    import ast
    revision = '4f554d1840083a0ffcc7cc005f1327166249f1bf'
    root = Path(__file__).with_name('wwt_reference') / revision / 'wwt'
    source_results = {'revision': revision, 'example_defaults': {}, 'setters': {}}
    for name in ('corn', 'cornstover', 'lactic', 'oilcane1g', 'oilcane2g',
                 'sugarcane1g', 'sugarcane2g'):
        tree = ast.parse((root / f'{name}.py').read_text(encoding='utf-8'))
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                  and n.name.endswith('_comparison_systems'))
        source_results['example_defaults'][name] = ast.literal_eval(fn.args.defaults[-1])
    get_BD_dct = _historical_function(root / '_utils.py', 'get_BD_dct')
    intended = get_BD_dct(feed.chemicals)
    source_results['historical_Arabinose_BD'] = intended['Arabinose']
    for filename, class_name in (('_internal_circulation_rx.py', 'InternalCirculationRx'),
                                 ('_membrane_bioreactor.py', 'AnMBR')):
        setter = _historical_function(root / filename, 'biodegradability', class_name)
        class Probe:
            chemicals = feed.chemicals
            def _refresh_rxns(self):
                pass
        obj = Probe()
        setter(obj, intended)
        source_results['setters'][class_name] = obj._biodegradability
    digest = _historical_function(root / '_utils.py', 'get_digestion_rxns')
    try:
        digest(feed, None, 0.86, 0., 'WWTsludge')
    except AttributeError as error:
        source_results['historical_helper_with_None'] = f'{type(error).__name__}: {error}'
    else:
        source_results['historical_helper_with_None'] = 'accepted'
    for label, mapping in (('component_dictionary', intended), ('explicit_1', 1.0)):
        reactions = digest(feed, mapping, 0.86, 0., 'WWTsludge')
        source_results[f'historical_arabinose_biogas_X_{label}'] = next(
            float(r.X) for r in reactions if r.reactant == 'Arabinose')
    print('Archived example BD defaults:', source_results['example_defaults'], flush=True)
    print('Archived dictionary setters:', source_results['setters'], flush=True)
    print('Archived helper with None:', source_results['historical_helper_with_None'], flush=True)
    return source_results


def run_native_cornstover_audit(output_dir=None):
    """Run the installed BioSTEAM example, not the custom local WWT implementation.

    This is the current API equivalent, not a numerical reproduction of the old
    paper's full plant. The linked historical package cannot import unchanged
    into this environment. Its exact functions are audited separately above.
    Equipment design/cost is skipped because this diagnostic concerns stream
    balances and substrate conversion only.
    """
    import csv
    import json
    import biosteam as bst
    import thermosteam as tmo
    import biorefineries
    from biorefineries import cornstover as cs
    from biosteam.wastewater.high_rate import InternalCirculationRx, AnMBR
    from biosteam.wastewater.high_rate.utils import get_BD_dct

    bst.main_flowsheet.set_flowsheet('native_cornstover_bd_audit')
    bst.settings.set_thermo(cs.create_chemicals())
    cs.load_process_settings()
    print('Building installed cornstover example with native high-rate WWT...', flush=True)
    system = cs.create_system(WWT_kwargs=dict(kind='high-rate', process_ID=6))
    reactor = system.flowsheet.unit.R601
    assert type(reactor) is InternalCirculationRx
    anaerobic_units = [u for u in system.units if type(u) in (InternalCirculationRx, AnMBR)]
    assert len(anaerobic_units) == 2
    output_dir = Path(output_dir) if output_dir else Path(__file__).with_name('wwt_native_results')
    output_dir.mkdir(parents=True, exist_ok=True)
    summary = dict(
        biosteam_version=bst.__version__, thermosteam_version=tmo.__version__,
        biorefineries_version=biorefineries.__version__,
        reactor_source=__import__('inspect').getfile(type(reactor)),
        model='Installed documented cornstover/high-rate example; not archived paper reproduction',
        scenarios=[],
    )
    rows = []
    for case in ('native_default', 'historical_example_BD_1', 'corrected_dictionary_diagnostic'):
        if case == 'historical_example_BD_1':
            for unit in anaerobic_units:
                unit.biodegradability = 1.0
        elif case == 'corrected_dictionary_diagnostic':
            # Explicit diagnostic only: bypass the defective setter. No package
            # source is modified. Missing components have zero biodegradability,
            # matching get_digestion_rxns's documented missing-key behavior.
            for unit in anaerobic_units:
                mapping = dict.fromkeys(unit.chemicals.IDs, 0.0)
                mapping.update(get_BD_dct(unit.chemicals))
                unit._biodegradability = mapping
                unit._refresh_rxns()
        print(f'Simulating {case}...', flush=True)
        system.simulate(design_and_cost=False)
        if case == 'native_default':
            summary['historical_source_audit'] = audit_historical_sources(reactor.ins[0])
        def record(location, stream):
            rows.append(dict(
                case=case, location=location, stream=stream.ID,
                Arabinose_kg_hr=float(stream.imass['Arabinose']),
                Arabinose_kmol_hr=float(stream.imol['Arabinose']),
                Arabinose_mg_L=(float(stream.imass['Arabinose']/stream.F_vol*1000)
                                if stream.F_vol else 0.0),
            ))
        for unit in anaerobic_units:
            for i, stream in enumerate(unit.ins):
                record(f'{unit.ID} inlet {i}', stream)
            for i, stream in enumerate(unit.outs):
                record(f'{unit.ID} outlet {i}', stream)
        # Integrated plant construction may rename stream IDs; use connections.
        units = system.flowsheet.unit
        for stream in (*units.Upgrading.outs, units.S603.outs[1], *units.S604.outs):
            record('WWT outlet', stream)
        incoming = float(sum(s.imass['Arabinose'] for s in reactor.ins))
        outgoing = float(sum(s.imass['Arabinose'] for s in reactor.outs))
        growth_X = next(float(r.X) for r in reactor.growth_rxns if r.reactant == 'Arabinose')
        biogas_X = next(float(r.X) for r in reactor.biogas_rxns if r.reactant == 'Arabinose')
        expected_remaining = incoming * (1-growth_X) * (1-biogas_X)
        assert abs(outgoing-expected_remaining) < 1e-6, 'IC arabinose balance differs from reactions'
        bd = reactor.biodegradability
        result = dict(
            case=case, stored_BD_is_None=bd is None,
            stored_Arabinose_BD=None if bd is None else bd['Arabinose'],
            intended_Arabinose_BD=get_BD_dct(reactor.chemicals)['Arabinose'],
            IC_inlet_kg_hr=incoming,
            IC_biogas_kg_hr=float(reactor.outs[0].imass['Arabinose']),
            IC_effluent_kg_hr=float(reactor.outs[1].imass['Arabinose']),
            IC_sludge_kg_hr=float(reactor.outs[2].imass['Arabinose']),
            IC_consumed_kg_hr=incoming-outgoing,
            IC_consumed_percent=100*(incoming-outgoing)/incoming,
            growth_X=growth_X, biogas_X=biogas_X,
        )
        summary['scenarios'].append(result)
        print(json.dumps(result, indent=2), flush=True)
    with (output_dir / 'arabinose_streams.csv').open('w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (output_dir / 'biodegradability_audit.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(f'Reports: {output_dir.resolve()}', flush=True)
    return system, summary, rows


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=None)
    parser.add_argument('--legacy-bmp', action='store_true',
                        help='Original BMP evaluation; requires the historical biorefineries.wwt environment.')
    args = parser.parse_args()
    if args.legacy_bmp:
        exist_model, new_model = evaluate_cs_models(include_BMP=True, N_BMP=100)
    else:
        cornstover_sys, bd_audit, arabinose_rows = run_native_cornstover_audit(args.output_dir)
