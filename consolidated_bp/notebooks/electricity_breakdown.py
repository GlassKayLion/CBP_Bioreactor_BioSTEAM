import matplotlib.pyplot as plt
import pandas as pd

# Extract and aggregate electricity demand by process section
electricity_kw = (
    operating_costs_df.loc[
        operating_costs_df['item'].eq('Electricity (net)')
        & operating_costs_df['rate_units'].eq('kW')
    ]
    .groupby('process_section')['rate']
    .sum()
    .sort_values(ascending=False)
)

# Color palette inspired by the MSP breakdown figure
section_colors = {
    'CBP fermentation': '#8C5D83',
    'Utilities and facilities': '#97ACC4',
    'Distillation and purification': '#73AAA8',
    'Pellet production': '#A36437',
    'Feed and pasteurization': '#E8C961',
    'Wastewater treatment': '#BD9FB5',
    'Product finishing': '#C75251',
}

colors = [section_colors[i] for i in electricity_kw.index]

total_kw = electricity_kw.sum()
shares = electricity_kw / total_kw * 100

# Plot settings
plt.rcParams.update({
    'font.family': 'Arial',
    'font.size': 12,
    'svg.fonttype': 'none',
})

fig, ax = plt.subplots(figsize=(11, 6), facecolor='white')

wedges, texts, autotexts = ax.pie(
    electricity_kw,
    colors=colors,
    startangle=90,
    counterclock=False,
    autopct=lambda p: f'{p:.1f}%' if p >= 3 else '',
    pctdistance=0.78,
    wedgeprops={
        'edgecolor': 'white',
        'linewidth': 1,
        'joinstyle': 'round',
    },
    textprops={'fontsize': 12},
)

# Adjust percentage label formatting
for wedge, label, pct in zip(wedges, autotexts, shares):
    r, g, b, _ = wedge.get_facecolor()
    brightness = 0.2126*r + 0.7152*g + 0.0722*b

    label.set_color('white' if brightness < 0.46 else '#202020')
    label.set_fontweight('semibold')

    if pct < 7:
        label.set_fontsize(10)

# Legend with electricity consumption and percentage
legend_labels = [
    f'{section} — {kw/1000:.3f} MW ({shares[section]:.2f}%)'
    for section, kw in electricity_kw.items()
]

ax.legend(
    wedges,
    legend_labels,
    loc='center left',
    bbox_to_anchor=(1.02, 0.5),
    frameon=False,
    labelspacing=1.4,
    fontsize=11,
    title=f'Total electricity demand: {total_kw/1000:.2f} MW',
    title_fontsize=12,
)

ax.set_title(
    'Electricity demand by process section',
    fontsize=18,
    fontweight='semibold',
    pad=20,
)

ax.set_aspect('equal')

plt.savefig('electricity_breakdown.png', dpi=350,
            bbox_inches='tight')
plt.savefig('electricity_breakdown.svg',
            bbox_inches='tight')

plt.show()