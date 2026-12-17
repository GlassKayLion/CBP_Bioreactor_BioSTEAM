import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

# --- Kubis: Scenario I (raw results) ---
kubis_feedstock_carbon = 37427.49825  # kg-C/hr

kubis_carbon_flows = {
    "Other":               560.4174505,
    "Ethanol":           11096.90981,
    "Fuel pellets":      13910.195,
    "Fermentation CO₂":   5748.945558,
    "Surplus biogas":     1169.182307,
    "Boiler exhaust":     5504.804279,
    "Nutrients":          -692.5126723,
    "Denaturant":            0.0,
}

# Normalize all flows by the Kubis feedstock-carbon input. Nutrients are a
# non-biomass carbon input and therefore appear below zero in the plot.
kubis = {
    category: carbon_flow / kubis_feedstock_carbon
    for category, carbon_flow in kubis_carbon_flows.items()
}

# --- BioSTEAM carbon flows ---
feedstock_carbon = 37439.93

carbon_flows = {
    "Other":               187.2783,
    "Ethanol":           11405.18,
    "Fuel pellets":      13568.67,
    "Fermentation CO₂":   5528.599,
    "Surplus biogas":     1481.77,
    "Boiler exhaust":     6425.768,
    "Nutrients":         -891.9078,
    "Denaturant":        -393.6286,
}

# Normalize by feedstock carbon
biosteam = {
    k: v / feedstock_carbon
    for k, v in carbon_flows.items()
}

# --- Color palette ---
colors = {
    "Other":              "#E5C75E",
    "Ethanol":            "#76AAA5",
    "Fuel pellets":       "#A5653B",
    "Fermentation CO₂":   "#98AEC5",
    "Surplus biogas":     "#BC9DB1",
    "Boiler exhaust":     "#C75551",
    "Nutrients":          "#895B80",
    "Denaturant":         "#707C83",
}

# --- Figure settings ---
plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "DejaVu Sans"],
    "font.size": 12,
    "svg.fonttype": "none",
})

fig, ax = plt.subplots(figsize=(7.6, 5.5))

fig.subplots_adjust(
    left=0.15, right=0.66,
    bottom=0.15, top=0.96
)

# --- Create stacked bars ---
for x, data in enumerate([kubis, biosteam]):

    positive_bottom = 0
    negative_bottom = 0

    for label in colors:

        value = data.get(label, 0)

        if value == 0:
            continue

        bottom = (
            positive_bottom if value > 0
            else negative_bottom
        )

        ax.bar(
            x,
            value,
            bottom=bottom,
            width=0.54,
            color=colors[label],
            edgecolor="none",
            linewidth=0,
            zorder=3
        )

        if value > 0:
            positive_bottom += value
        else:
            negative_bottom += value

# --- Axis settings ---
ax.set_xlim(-0.52, 1.52)
ax.set_ylim(-0.1, 1.1)

ax.set_yticks(
    np.round(np.arange(-0.1, 1.11, 0.1), 1)
)

ax.set_ylabel("Fraction of feedstock carbon")

ax.set_xticks([0, 1])
ax.set_xticklabels([
    "Kubis\n(Scenario I)",
    "BioSTEAM"
])

# --- Gridlines and zero line ---
ax.set_axisbelow(True)
ax.grid(axis="y", color="#E7E7E7", linewidth=0.8)

ax.axhline(
    0, color="#4A4A4A",
    linewidth=1, zorder=4
)

# Remove plot borders
for spine in ax.spines.values():
    spine.set_visible(False)

ax.tick_params(axis="both", length=0, pad=8)

# --- Legend ---
legend_order = [
    "Boiler exhaust",
    "Surplus biogas",
    "Fermentation CO₂",
    "Fuel pellets",
    "Ethanol",
    "Other",
    "Nutrients",
    "Denaturant",
]

handles = [
    Patch(
        facecolor=colors[k],
        edgecolor="none",
        label=k
    )
    for k in legend_order
]

ax.legend(
    handles=handles,
    loc="center left",
    bbox_to_anchor=(1.04, 0.52),
    frameon=False,
    handlelength=1.4,
    labelspacing=0.85,
    borderaxespad=0,
    fontsize=11
)

# --- Save figures ---
fig.savefig(
    "carbon_balance_comparison.png",
    dpi=600,
    bbox_inches="tight",
    facecolor="white"
)

fig.savefig(
    "carbon_balance_comparison.svg",
    bbox_inches="tight",
    facecolor="white"
)

plt.show()
