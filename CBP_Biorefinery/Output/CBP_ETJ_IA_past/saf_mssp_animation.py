"""
SAF MSSP – Sorted Sample Animation
====================================
Plots MSSP values sorted ascending, revealing points left-to-right at 60 fps.
X-axis = sample rank (1 to 2000), Y-axis = MSSP [USD/Gal].

Usage
-----
    python saf_mssp_animation.py

Dependencies
------------
    pip install matplotlib openpyxl pandas pillow
"""

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.animation as animation

# ── Configuration ─────────────────────────────────────────────────────────────

FILE_PATH        = "Uncertainty_CBP_ETJ_past_SAF_CEPCI_elec_feedstock_baseline.xlsx"
POINTS_PER_FRAME = 10      # new points revealed per frame
FPS              = 60      # frames per second
SAVE_PATH        = None    # e.g. "mssp_animation.gif" or None for live view

# ── Load & sort ───────────────────────────────────────────────────────────────

df   = pd.read_excel(FILE_PATH, header=None, skiprows=3)
mssp = df.iloc[:, 191].to_numpy(dtype=float)
mssp_sorted = np.sort(mssp)

n        = len(mssp_sorted)
ranks    = np.arange(1, n + 1)
n_frames = int(np.ceil(n / POINTS_PER_FRAME))

# Colour points by value (low = cool, high = warm)
norm   = plt.Normalize(mssp_sorted.min(), mssp_sorted.max())
colors = plt.cm.plasma(norm(mssp_sorted))

# ── Figure setup ──────────────────────────────────────────────────────────────

fig, ax = plt.subplots(figsize=(10, 5.5), dpi=110)
fig.patch.set_facecolor("#0e1117")
ax.set_facecolor("#161b22")

for spine in ax.spines.values():
    spine.set_edgecolor("#30363d")
ax.tick_params(colors="#8b949e", labelsize=9)
ax.xaxis.label.set_color("#c9d1d9")
ax.yaxis.label.set_color("#c9d1d9")
ax.title.set_color("#f0f6fc")

ax.set_xlim(0, n + 10)
ax.set_ylim(mssp_sorted.min() - 0.15, mssp_sorted.max() + 0.15)
ax.set_xlabel("Sample rank  (sorted by MSSP)", fontsize=11)
ax.set_ylabel("Min. SAF Selling Price  [USD/Gal]", fontsize=11)
ax.set_title("SAF Techno-Economic Uncertainty  –  MSSP by Sample Rank", fontsize=13, pad=12)
ax.grid(color="#21262d", linewidth=0.6, linestyle="--")

# Mean reference line
ax.axhline(mssp_sorted.mean(), color="#58a6ff", linewidth=0.9,
           linestyle="--", alpha=0.6, label=f"Mean  {mssp_sorted.mean():.2f} USD/Gal")
ax.legend(fontsize=9, facecolor="#161b22", labelcolor="#8b949e", framealpha=0.7)

scat = ax.scatter([], [], s=14, linewidths=0)
counter = ax.text(0.98, 0.02, "", transform=ax.transAxes,
                  ha="right", va="bottom", fontsize=9, color="#8b949e")

# ── Animation update ──────────────────────────────────────────────────────────

def update(frame):
    end = min((frame + 1) * POINTS_PER_FRAME, n)
    scat.set_offsets(np.column_stack([ranks[:end], mssp_sorted[:end]]))
    scat.set_color(colors[:end])
    counter.set_text(f"{end:,} / {n:,}")
    return scat, counter

ani = animation.FuncAnimation(
    fig, update,
    frames=n_frames,
    interval=int(1000 / FPS),
    blit=True,
    repeat=False,
)

if SAVE_PATH:
    print(f"Saving to {SAVE_PATH} …")
    writer = (
        animation.PillowWriter(fps=FPS)
        if SAVE_PATH.endswith(".gif")
        else animation.FFMpegWriter(fps=FPS, bitrate=1800)
    )
    ani.save(SAVE_PATH, writer=writer)
    print("Done.")
else:
    plt.tight_layout()
    plt.show()
