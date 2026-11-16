"""
fig3_gsa_tornado_ua_2026_10_21.py
---------------------------------
Adapted copy of Output/fig3_gsa_tornado_3_4.py for the 2026-10-21 UA runs.
Unchanged: the rc settings, LABEL_MAP logic, make_label, read_description and
read_spearman_with_ranges (they read the Spearman_RHO_* and Description_*
workbooks the project's Visualization functions write) and the bar styling.
Changed: the case list (four corn stover configurations instead of three
feedstocks, read from ./<config>/), a 2 x 2 layout, a few LABEL_MAP entries
for parameter names new in this UA, and the output name. Run it from anywhere
after the four ua_runner_2026_10_21.py runs; it reads the workbooks next to it.
"""
import matplotlib
matplotlib.use('Agg')

FONT = 'Arial'

import matplotlib as mpl
mpl.rcParams['font.family'] = FONT
mpl.rcParams['font.size'] = 12
mpl.rcParams['axes.labelsize'] = 12
mpl.rcParams['xtick.labelsize'] = 12
mpl.rcParams['ytick.labelsize'] = 12
mpl.rcParams['legend.fontsize'] = 12
mpl.rcParams['text.color'] = 'black'
mpl.rcParams['axes.labelcolor'] = 'black'
mpl.rcParams['xtick.color'] = 'black'
mpl.rcParams['ytick.color'] = 'black'
mpl.rcParams['text.usetex'] = False
mpl.rcParams['mathtext.default'] = 'regular'

import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
import numpy as np
import openpyxl
import re
import os

# ── Palette ───────────────────────────────────────────────────────────────────
C_STOVER = '#F3C354'
C_POPLAR = '#A280B9'
C_SWITCH = '#79BF82'
C_STOVER_DARK = '#8A6B1A'   # dark yellow for negative corn stover bars
C_POPLAR_DARK = '#4A3A6B'   # dark purple for negative poplar bars
C_SWITCH_DARK = '#2E6B3A'   # dark green for negative switchgrass bars
C_GRID   = '#EEEEEE'

# ── Label map: (element_fragment, param_fragment) -> short display label ──────
# Matching is case-insensitive and is done AFTER stripping [unit] brackets from
# the parameter, so "$/kg" vs "USD/kg" mismatches can never break a rule.
# Order matters (first match wins): element-specific rules for the ambiguous
# "Price" parameter come first, then element-agnostic rules keyed on a unique
# parameter name (these work across all three feedstocks regardless of the
# Stream-<feedstock> element label).
LABEL_MAP = [
    # --- disambiguate the bare "Price" parameter via its element ---
    ('electricity',              'price', 'Electricity price'),
    ('dehydration catalyst',     'price', 'Dehydration catalyst price'),
    ('oligomerization catalyst', 'price', 'Oligomerization catalyst price'),
    ('hydrogenation catalyst',   'price', 'Hydrogenation catalyst price'),
    ('stream-dap',               'price', 'DAP price'),
    ('stream-csl',               'price', 'CSL price'),
    ('water for solids loading', 'price', 'Solids-loading water price'),

    # --- unique parameter names (element-agnostic; valid for every feedstock) ---
    ('', 'lignocellulose price', 'Feedstock price'),
    ('', 'h2 price',             'H$_2$ price'),
    ('', 'rn price',             'RN price'),
    ('', 'rd price',             'RD price'),
    ('', 'saf price',            'SAF price'),
    ('', 'capacity',             'Plant capacity'),

    # --- CBP reactor / equipment scaling parameters ---
    ('feed stock handling', 'system exponent',        'Feedstock handling exponent'),
    ('consolidated', 'reactors exponent',             'CBP reactors exponent'),
    ('consolidated', 'cleaning in place exponent',    'CBP CIP exponent'),
    ('consolidated', 'heat exchangers exponent',      'CBP HX exponent'),
    ('consolidated', 'recirculation pumps base cost', 'CBP recirc. pump base cost'),
    ('consolidated', 'agitators base cost',           'CBP agitators base cost'),
    ('boiler', 'hot process water softener system',   'Hot proc. water softener'),
    ('boiler', 'boiler base cost',                    'Boiler base cost'),
    ('boiler', 'turbogenerator base cost',            'Turbogenerator base cost'),
    ('pressure filter', 'dry air compressor receiver tank exponent',
                                                      'Press. air compr. tank exp.'),
    ('process water', 'process water pump exponent',  'Process water pump exponent'),

    # --- 2026-10-21 UA parameter names (added for this adapted copy) ---
    ('stream-corn stover',       'price',     'Feedstock price'),
    ('stream-corn stover',       'flow rate', 'Plant capacity'),
    ('utilities',                'water price', 'Water price'),
    ('', 'pellet price',         'Pellet price'),
    ('', 'natural gas price',    'Natural gas price'),
    ('', 'disc mill specific energy', 'Disc-mill specific energy'),
    ('stream-hydrogen in',       'price',     'H$_2$ price'),
    ('stream-rn',                'price',     'RN price'),
    ('stream-rd',                'price',     'RD price'),

    # --- 2026-10-24: global parameters (element '-') and ETJ conversions ---
    # (octadec-1-ene before dec-1-ene: the latter is a substring of the former)
    ('', 'cepci',                       'CEPCI'),
    ('dehydration (r201)',    'conversion', 'R201 ethanol dehydration conversion'),
    ('butene (r202)',         'conversion', 'R202 conversion to butene'),
    ('hex-1-ene (r202)',      'conversion', 'R202 conversion to hexene'),
    ('octadec-1-ene (r202)',  'conversion', 'R202 conversion to octadecene'),
    ('dec-1-ene (r202)',      'conversion', 'R202 conversion to decene'),
    ('water + glucan -> glucose', 'conversion', 'Glucan solubilization'),
    ('water + xylan -> xylose',   'conversion', 'Xylan solubilization'),
]

# Parameter names that are too generic to stand alone on a tornado axis; when
# the fallback hits one of these it prepends the (cleaned) element name so two
# different streams never both render as e.g. "Price".
GENERIC_PARAMS = {'price', 'conversion', 'exponent', 'base cost', 'capacity'}


def clean_element(element):
    """Human-readable element name: drop the 'Stream-' prefix and, for reaction
    elements ('A + B -> C'), keep the reactant side as the identifier."""
    e = re.sub(r'^\s*stream-', '', element or '', flags=re.I).strip()
    if '->' in e:
        e = e.split('->')[0].strip()
    return e


def make_label(element, param):
    e = (element or '').strip()
    p = (param or '').strip()
    p_nounit = re.sub(r'\s*\[.*?\]', '', p).strip()   # parameter without units
    ke, kp = e.lower(), p_nounit.lower()

    for ef, pf, label in LABEL_MAP:
        if ef.lower() in ke and pf.lower() in kp:
            return label

    # Element-aware fallback: a generic or very short parameter name is
    # disambiguated by its element so labels are never ambiguous.
    if kp in GENERIC_PARAMS or len(p_nounit) <= 6:
        base = f'{clean_element(e)} {p_nounit.lower()}'.strip()
    else:
        base = p_nounit

    if len(base) > 38:
        base = base[:36] + '..'
    return base


def extract_units(feature_name):
    """Extract unit string from brackets in feature name, e.g. 'Price [USD/kg]' -> 'USD/kg'.
    Returns 'unitless' if no brackets found."""
    m = re.search(r'\[(.+?)\]', feature_name or '')
    return m.group(1) if m else 'unitless'


def fmt_range(lo, hi):
    """Format a min-max range with appropriate sig figs."""
    def fmt(v):
        av = abs(v)
        if av == 0:
            return '0'
        elif av >= 1000:
            return f'{v:,.0f}'
        elif av >= 1:
            return f'{v:.2f}'
        elif av >= 0.01:
            return f'{v:.3f}'
        elif av >= 0.001:
            return f'{v:.4f}'
        else:
            return f'{v:.2e}'
    return f'[{fmt(lo)}–{fmt(hi)}]'


def read_description(filepath):
    """Read description xlsx and return dict keyed by (element, feature) -> (min, max, units)."""
    wb = openpyxl.load_workbook(filepath, read_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))

    element_row = rows[0]
    feature_row = rows[1]
    # Find min and max rows by label in col 0
    min_row = max_row = None
    for r in rows:
        if r[0] == 'min':
            min_row = r
        elif r[0] == 'max':
            max_row = r

    desc = {}
    current_element = None
    for i, (el, feat) in enumerate(zip(element_row, feature_row)):
        # 2026-10-24: keep '-' (global parameters such as Electricity price and CEPCI)
        # as its own element; skipping it attached them to the previous unit, so the
        # range lookup for Electricity price found nothing.
        if el and el not in ('Element', None):
            current_element = el
        if not feat or feat in ('Feature', None):
            continue
        if min_row is None or max_row is None:
            continue
        lo = min_row[i]
        hi = max_row[i]
        if not isinstance(lo, (int, float)) or not isinstance(hi, (int, float)):
            continue
        units = extract_units(feat)
        key = (current_element or '', feat)
        desc[key] = (float(lo), float(hi), units)

    return desc


def read_spearman_with_ranges(spearman_path, description_path, n=10):
    """
    Read spearman xlsx for MSSP column.
    Cross-reference description xlsx for min/max/units.
    Return top-n by |rho| as list of (display_label, rho, range_str).
    """
    desc = read_description(description_path)

    wb = openpyxl.load_workbook(spearman_path, read_only=True)
    ws = wb.active

    results = []
    current_element = None

    for row in ws.iter_rows(values_only=True):
        element, param, mssp = row[0], row[1], row[2]

        if element and element not in ('Element', None):
            current_element = element
        if param in (None, 'Parameter', 'Metric', '-'):
            continue
        if not isinstance(mssp, (int, float)):
            continue

        short_label = make_label(current_element, param)

        # Look up range from description — match on element + param.
        # Substring match on element makes this robust to minor element-label
        # differences between the spearman and description files.
        range_str = ''
        e = current_element or ''
        for (de, df), (lo, hi, units) in desc.items():
            if (de.lower() in e.lower() or e.lower() in de.lower()) and df.lower() == param.lower():
                if param and param.lower() == 'capacity':
                    units = 'kg/hr'
                range_str = f'{fmt_range(lo, hi)} {units}'
                break

        results.append((short_label, float(mssp), range_str))

    results.sort(key=lambda x: abs(x[1]), reverse=True)
    return results[:n]


# ── Cases (the four 2026-10-21 UA configurations) ────────────────────────────
base = os.path.dirname(os.path.abspath(__file__))

CASES = [
    # title, colour, dark colour (negative bars), Spearman workbook, Description workbook
    ('Ethanol, 2019 (Kubis basis)', C_STOVER, C_STOVER_DARK,
     os.path.join(base, '2019_ethanol/Spearman_RHO_ethanol_only_2019_ethanol.xlsx'),
     os.path.join(base, '2019_ethanol/Description_ethanol_only_kubis_2019_ethanol.xlsx')),
    ('Ethanol, 2024', C_SWITCH, C_SWITCH_DARK,
     os.path.join(base, '2024_ethanol/Spearman_RHO_ethanol_only_2024_ethanol.xlsx'),
     os.path.join(base, '2024_ethanol/Description_ethanol_only_kubis_2024_ethanol.xlsx')),
    ('SAF, configuration A (2024)', C_POPLAR, C_POPLAR_DARK,
     os.path.join(base, 'saf_A/Spearman_RHO_CBP_ETJ_past_SAF_saf_A.xlsx'),
     os.path.join(base, 'saf_A/Description_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_saf_A.xlsx')),
    ('SAF, configuration B (2024)', '#E07B5F', '#7A3523',
     os.path.join(base, 'saf_B/Spearman_RHO_CBP_ETJ_past_SAF_saf_B.xlsx'),
     os.path.join(base, 'saf_B/Description_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_saf_B.xlsx')),
]
TOP_N = 5

datasets = {}
for title, color, dark, sp_path, desc_path in CASES:
    if not (os.path.exists(sp_path) and os.path.exists(desc_path)):
        print(f'\n{title}: workbooks not found yet, panel skipped ({sp_path})')
        continue
    datasets[title] = read_spearman_with_ranges(sp_path, desc_path, n=TOP_N)
    print(f'\n{title} top {TOP_N}:')
    for label, rho, rng in datasets[title]:
        print(f'  {rho:+.4f}  {label}  {rng}')

# ── Figure ────────────────────────────────────────────────────────────────────
BAR_HEIGHT = 0.55
fig, axes = plt.subplots(2, 2, figsize=(22, 14), sharey=False)

for ax, (title, color, neg_color, _, __) in zip(axes.flat, CASES):
    if title not in datasets:
        ax.set_visible(False)
        continue
    top10  = datasets[title]
    rhos   = [r for _, r, _ in top10]
    # Y-axis label: "Short name\n[min–max] units"
    ylabels = []
    for lbl, _, rng in top10:
        ylabels.append(f'{lbl}\n{rng}' if rng else lbl)

    n = len(top10)
    y = np.arange(n - 1, -1, -1)

    bar_colors = [color if r >= 0 else neg_color for r in rhos]
    ax.barh(y, rhos, height=BAR_HEIGHT,
            color=bar_colors, linewidth=0, zorder=3)

    ax.axvline(0, color='black', linewidth=0.8, zorder=4)

    ax.set_yticks(y)
    ax.set_yticklabels(ylabels, fontsize=12, linespacing=1.3)
    ax.set_xlabel(r'$\rho$', labelpad=6)

    ax.xaxis.set_major_locator(ticker.MultipleLocator(0.2))
    ax.xaxis.set_major_formatter(
        ticker.FuncFormatter(lambda v, _: f'{v:.1f}'))

    max_abs = max(abs(r) for r in rhos)
    ax.set_xlim(-max_abs * 1.3, max_abs * 1.3)

    ax.set_title(f'Spearman rank coefficients, {title}', fontsize=13, pad=8, color='black')

    ax.set_axisbelow(True)
    ax.xaxis.grid(True, color=C_GRID, linewidth=0.8, zorder=0)
    ax.yaxis.grid(False)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.spines['left'].set_color('black')
    ax.spines['left'].set_linewidth(1.0)
    ax.spines['bottom'].set_color('black')
    ax.spines['bottom'].set_linewidth(1.0)

plt.tight_layout()
plt.savefig(os.path.join(base, 'fig3_gsa_tornado_ua_2026_10_21.png'),
            dpi=300, bbox_inches='tight', facecolor='white')
print('\nSaved.')
