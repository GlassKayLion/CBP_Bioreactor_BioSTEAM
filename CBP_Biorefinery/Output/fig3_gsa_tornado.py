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
# First match wins. Used for both spearman and description files.
LABEL_MAP = [
    ('Stream-Cornstover',  'Lignocellulose [$/kg]',   'Feedstock price'),
    ('Stream-Poplar',      'Lignocellulose [$/kg]',   'Feedstock price'),
    ('Stream-Switchgrass', 'Lignocellulose [$/kg]',   'Feedstock price'),
    ('Stream-Corn_stover',  'Lignocellulose [$/kg]',   'Feedstock price'),
    ('Stream-Corn_stover',  'Capacity',         'Plant capacity'),
    ('Stream-Poplar',      'Capacity',         'Plant capacity'),
    ('Stream-Switchgrass', 'Capacity',         'Plant capacity'),
    ('Stream-Hydrogen',    'H2 [$/kg]',               'H$_2$ price'),
    ('Stream-RN',          'Rn price [$/kg]',         'RN price'),
    ('Stream-RD',          'Rd price [$/kg]',         'RD price'),
    ('Electricity',        'Electrcity price [USD/kWh]', 'Electricity_price'),
    ('Consolidated',       'Disc mill exponent',      'Disc mill exponent'),
    ('Consolidated',       'Disc mill base cost',     'Disc mill base cost'),
    ('Consolidated',       'Disc mill electricity',   'Disc mill elec. rate'),
    ('Consolidated',       'Reactors exponent',       'Reactors exponent'),
    ('Consolidated',       'Agitators base cost',     'CBP agitators base cost'),
    ('Boiler',             'Hot process water softener system base cost',
                           'Hot proc. water softener base cost'),
    ('Boiler',             'Boiler base cost',         'Boiler base cost'),
    ('Boiler',             'Turbogenerator base cost', 'Turbogenerator base cost'),
    ('Process water',      'Process water pump base cost',
                           'Process water pump base cost'),
    ('Pressure filter',    'Pressing air compressor receiver tank exponent',
                           'Press. air compr. tank exponent'),
    ('Pressure filter',    'Pressing air compressor receiver tank base cost',
                           'Press. air compr. tank base cost'),
    ('Pressure filter',    'Recycled water tank exponent',
                           'Recycled water tank exponent'),
    ('Pressure filter',    'Stillage tank 531 base cost',
                           'Stillage tank base cost'),
    ('Pressure filter',    'Mafifold flush pump electricity',
                           'Manifold flush pump elec. rate'),
    ('Dehydration catalyst','Catalyst price',            'Dehydration catalyst price'),
    ('Stream-DAP',         ' DAP price',             'DAP price'),
    ('Stream-Water for solids loading', 'Water price','Water (solids loading) price'),
    ('Stream-SAF',         'Saf price',         'SAF price'),
]

def make_label(element, param):
    e = element or ''
    p = param or ''
    for ef, pf, label in LABEL_MAP:
        if ef.lower() in e.lower() and pf.lower() in p.lower():
            return label
    # Fallback: strip units from param name
    label = re.sub(r'\s*\[.*?\]', '', p).strip()
    if len(label) > 38:
        label = label[:36] + '..'
    return label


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
        if el and el not in ('Element', '-', None):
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

        # Look up range from description — match on element + param
        range_str = ''
        e = current_element or ''
        for (de, df), (lo, hi, units) in desc.items():
            if de.lower() == e.lower() and df.lower() == param.lower():
                if param and param.lower() == 'capacity':
                    units = 'kg/hr'
                range_str = f'{fmt_range(lo, hi)} {units}'
                break

        results.append((short_label, float(mssp), range_str))

    results.sort(key=lambda x: abs(x[1]), reverse=True)
    return results[:n]


# ── File paths (relative to this script) ─────────────────────────────────────
base = os.path.dirname(os.path.abspath(__file__))

feedstocks = [
    ('Corn stover', C_STOVER,
     os.path.join(base, 'corn_stover/Spearman_RHO_CBP_ETJ_past_SAF_baseline.xlsx'),
     os.path.join(base, 'corn_stover/Description_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_baseline.xlsx')),
    ('Poplar', C_POPLAR,
     os.path.join(base, 'poplar_solids_adjustment/Spearman_RHO_CBP_ETJ_past_SAF_baseline_poplar.xlsx'),
     os.path.join(base, 'poplar_solids_adjustment/Description_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_baseline.xlsx')),
    ('Switchgrass', C_SWITCH,
     os.path.join(base, 'switchgrass/Spearman_RHO_CBP_ETJ_past_SAF_baseline_switchgass.xlsx'),
     os.path.join(base, 'switchgrass/Description_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_baseline.xlsx')),
]

datasets = {}
for title, color, sp_path, desc_path in feedstocks:
    datasets[title] = read_spearman_with_ranges(sp_path, desc_path, n=10)
    print(f'\n{title} top 10:')
    for label, rho, rng in datasets[title]:
        print(f'  {rho:+.4f}  {label}  {rng}')

# ── Figure ────────────────────────────────────────────────────────────────────
BAR_HEIGHT = 0.55
fig, axes = plt.subplots(1, 3, figsize=(22, 7), sharey=False)

for ax, (title, color, _, __) in zip(axes, feedstocks):
    top10  = datasets[title]
    rhos   = [r for _, r, _ in top10]
    # Y-axis label: "Short name\n[min–max] units"
    ylabels = []
    for lbl, _, rng in top10:
        ylabels.append(f'{lbl}\n{rng}' if rng else lbl)

    n = len(top10)
    y = np.arange(n - 1, -1, -1)

    dark_colors = {'Corn stover': C_STOVER_DARK, 'Poplar': C_POPLAR_DARK, 'Switchgrass': C_SWITCH_DARK}
    neg_color = dark_colors[title]
    bar_colors = [color if r >= 0 else neg_color for r in rhos]
    ax.barh(y, rhos, height=BAR_HEIGHT,
            color=bar_colors, linewidth=0, zorder=3)

    ax.axvline(0, color='black', linewidth=0.8, zorder=4)

    ax.set_yticks(y)
    ax.set_yticklabels(ylabels, fontsize=9, linespacing=1.3)
    ax.set_xlabel(r'$\rho$', labelpad=6)

    ax.xaxis.set_major_locator(ticker.MultipleLocator(0.2))
    ax.xaxis.set_major_formatter(
        ticker.FuncFormatter(lambda v, _: f'{v:.1f}'))

    max_abs = max(abs(r) for r in rhos)
    ax.set_xlim(-max_abs * 1.3, max_abs * 1.3)

    ax.set_title(f'Spearman rank coefficients for {title}', fontsize=13, pad=8, color='black')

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
plt.savefig('fig3_gsa_tornado.png',
            dpi=300, bbox_inches='tight', facecolor='white')
print('\nSaved.')
