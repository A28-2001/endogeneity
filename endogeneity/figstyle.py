"""One look for every figure: palette, text colours and title layout.

Blue and orange mean matched and naive in every figure. The treated and control arms get
violet and aqua, so one colour never names two things. Worst CVD separation is ΔE 24.7 for
the first pair and 27.1 for the second, against a target of 8. Aqua is under 3:1 on this
surface, so whatever wears it is also labelled.
"""

from __future__ import annotations

import matplotlib
matplotlib.use("Agg")

BLUE = "#2a78d6"      # matched
ORANGE = "#eb6834"    # naive
VIOLET = "#6250d6"    # treated
AQUA = "#1baf7a"      # control
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
GRID = "#dddddc"

# Text wears text tokens, never the series colour.
RC = {
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "savefig.facecolor": SURFACE,
    "text.color": INK,
    "axes.labelcolor": INK_2,
    "xtick.color": INK_2,
    "ytick.color": INK_2,
    "font.size": 10,
}

# Behind a label that has to sit on the plot, so no gridline runs through it.
PATCH = {"facecolor": SURFACE, "edgecolor": "none", "pad": 1.5}


def tidy(ax, xlabel: str = "", title: str = "", subtitle: str = ""):
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(GRID)
    ax.tick_params(length=0)
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=10)
    if title:
        pad = 8 + 13 * (subtitle.count("\n") + 1) if subtitle else 8
        ax.set_title(title, fontsize=13, fontweight="bold", loc="left", pad=pad)
    if subtitle:
        ax.text(0, 1.02, subtitle, transform=ax.transAxes, fontsize=10,
                color=INK_2, va="bottom")
