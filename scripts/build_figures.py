"""Phase 7b: figures for the simulation results.

Three figures, each answering one question a reader will actually ask.

    1. coverage_collapse   Do the confidence intervals tell the truth?
    2. bias_naive_vs_matched   How much of the error does matching remove?
    3. zero_effect_distribution   What happens when there is no effect at all?

Form was chosen before colour, per the data-viz procedure. Figure 1 is an
EMPHASIS chart -- one hue plus a reference line -- because the story is "which
conditions fall below 0.95", not "tell ten categories apart". Figures 2 and 3 are
categorical with two series (naive vs matched), which is where telling series
apart is genuinely the job.

Palette is the validated default: slot 1 blue #2a78d6, slot 2 orange #eb6834.
Validated with scripts/validate_palette.js --mode light: all checks pass, worst
adjacent CVD ΔE 24.7 against a target of 8.

Usage
-----
    python scripts/build_figures.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS = REPO_ROOT / "results"
FIG_DIR = RESULTS / "figures"

# Validated categorical slots (light mode, surface #fcfcfb).
BLUE = "#2a78d6"      # slot 1 -- matched
ORANGE = "#eb6834"    # slot 2 -- naive
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
GRID = "#dddddc"

# Text wears text tokens, never the series colour.
plt.rcParams.update({
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "savefig.facecolor": SURFACE,
    "text.color": INK,
    "axes.labelcolor": INK_2,
    "xtick.color": INK_2,
    "ytick.color": INK_2,
    "font.size": 10,
})

# Human-readable names, and the order a reader should meet them in: the two
# conditions matching is supposed to handle, then the ways it degrades.
LABELS = {
    "observed_confounding_only": "Observed confounding only",
    "nonlinear_assignment": "Non-linear assignment",
    "small_true_effect": "Small true effect",
    "zero_true_effect": "Zero true effect",
    "poor_overlap": "Poor overlap",
    "index_misassignment": "Index misassignment",
    "noisy_confounder_proxies": "Noisy confounder proxies",
    "hidden_confounding_moderate": "Hidden confounding (moderate)",
    "hidden_confounding_strong": "Hidden confounding (strong)",
    "zero_effect_hidden_confounding": "Zero effect + hidden confounding",
}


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


def fig_coverage(summary: pd.DataFrame) -> Path:
    """EMPHASIS form: one hue, a target line, sorted worst-last.

    Coverage is the metric the study exists to report, and the shape of this
    chart is the finding: the bars do not degrade gently alongside bias, they
    fall off a cliff.
    """
    m = summary[summary.method == "matched"].set_index("condition")
    order = [c for c in LABELS if c in m.index]
    cov = [m.loc[c, "coverage"] for c in order]
    names = [LABELS[c] for c in order]

    fig, ax = plt.subplots(figsize=(9.5, 5.6))
    y = np.arange(len(order))[::-1]
    # Below-target bars in the accent hue; at-target bars recede to gray.
    colors = [BLUE if c >= 0.80 else ORANGE for c in cov]
    ax.barh(y, cov, height=0.62, color=colors, zorder=3)

    ax.axvline(0.95, color=INK, lw=1.4, ls="--", zorder=4)
    # Inside the plot area, right-aligned against the line: below the axis it
    # collides with the 1.0 tick, and to the right of the line it runs off the
    # figure.
    ax.text(0.94, len(order) - 0.55, "0.95 nominal ", fontsize=9, color=INK,
            ha="right", va="center")

    # Labels inside long bars, outside short ones. Placing every label outside
    # puts the values near 0.9 straight through the 0.95 reference line, which is
    # the one piece of furniture the reader is meant to compare against.
    for yi, c in zip(y, cov):
        if c > 0.4:
            ax.text(c - 0.015, yi, f"{c:.3f}", va="center", ha="right",
                    fontsize=9.5, color=SURFACE, fontweight="bold", zorder=5)
        else:
            ax.text(c + 0.012, yi, f"{c:.3f}", va="center",
                    fontsize=9.5, color=INK)

    ax.set_yticks(y, names, fontsize=10)
    ax.set_xlim(0, 1.02)
    ax.xaxis.grid(True, color=GRID, lw=0.8, zorder=0)
    ax.set_axisbelow(True)
    tidy(ax, "share of 95% confidence intervals containing the true effect",
         "The intervals lie before the estimates look wrong",
         "Propensity-matched estimator, 500 replicates per condition.\n"
         "Naive coverage is 0.000 in every condition.")
    fig.tight_layout()
    out = FIG_DIR / "coverage_collapse.png"
    fig.savefig(out, dpi=160)
    plt.close(fig)
    return out


def fig_bias(summary: pd.DataFrame) -> Path:
    """CATEGORICAL, two series: how much of the naive error matching removes."""
    n = summary[summary.method == "naive"].set_index("condition")
    m = summary[summary.method == "matched"].set_index("condition")
    order = [c for c in LABELS if c in m.index]
    names = [LABELS[c] for c in order]
    nb = [abs(n.loc[c, "bias"]) for c in order]
    mb = [abs(m.loc[c, "bias"]) for c in order]

    fig, ax = plt.subplots(figsize=(10.5, 6.0))
    y = np.arange(len(order))[::-1]
    h = 0.34
    # 2px surface gap between adjacent fills.
    ax.barh(y + h / 2 + 0.012, nb, height=h, color=ORANGE, label="naive", zorder=3)
    ax.barh(y - h / 2 - 0.012, mb, height=h, color=BLUE, label="matched", zorder=3)

    for yi, v in zip(y + h / 2 + 0.012, nb):
        ax.text(v + 0.03, yi, f"{v:.2f}", va="center", fontsize=8.5, color=INK_2)
    for yi, v in zip(y - h / 2 - 0.012, mb):
        ax.text(v + 0.03, yi, f"{v:.2f}", va="center", fontsize=8.5, color=INK)

    ax.set_yticks(y, names, fontsize=10)
    ax.xaxis.grid(True, color=GRID, lw=0.8, zorder=0)
    ax.set_axisbelow(True)
    ax.set_xlim(0, max(nb) * 1.14)
    ax.legend(frameon=False, loc="lower right", fontsize=10,
              bbox_to_anchor=(1.0, 0.02))
    tidy(ax, "absolute bias  (planted effect = 0.30, or 0.05 / 0.00 where stated)",
         "Matching works, until the confounder is hidden",
         "Lower is better. 500 replicates per condition.")
    fig.tight_layout()
    out = FIG_DIR / "bias_naive_vs_matched.png"
    fig.savefig(out, dpi=160)
    plt.close(fig)
    return out


def fig_zero_effect(replicates: pd.DataFrame) -> Path:
    """The single most important condition: the truth is exactly zero.

    Anything away from the line is invented. A histogram makes that visceral in a
    way a bias column never does.
    """
    z = replicates[replicates.condition == "zero_true_effect"]
    nv = z[z.method == "naive"]["estimate"].to_numpy()
    mt = z[z.method == "matched"]["estimate"].to_numpy()
    announces = ((z.ci_low > 0) | (z.ci_high < 0)).groupby(z.method).mean()

    fig, ax = plt.subplots(figsize=(9.5, 5.0))
    bins = np.linspace(-0.25, 1.55, 70)
    ax.hist(nv, bins=bins, color=ORANGE, alpha=0.9, label="naive", zorder=3)
    ax.hist(mt, bins=bins, color=BLUE, alpha=0.9, label="matched", zorder=3)

    ax.axvline(0.0, color=INK, lw=1.6, zorder=5)
    top = ax.get_ylim()[1]
    ax.set_ylim(0, top * 1.22)          # head-room for direct labels

    # Direct labels above each distribution. The two are far enough apart that
    # leader lines only add clutter -- and one of them had to cross the whole
    # plot to reach its target.
    # Ink, not series colour: the marks below already carry identity, and the
    # legend names them. Colouring the text too is the thing the style guide
    # explicitly forbids.
    ax.text(-0.02, top * 0.55, "truth = 0", fontsize=9.5, color=INK,
            ha="right", va="center")
    ax.text(mt.mean(), top * 1.06, f"matched\nmean {mt.mean():.2f}",
            fontsize=10, color=INK, ha="center", va="bottom", fontweight="bold")
    ax.text(nv.mean(), top * 1.06, f"naive\nmean {nv.mean():.2f}",
            fontsize=10, color=INK, ha="center", va="bottom", fontweight="bold")

    ax.yaxis.grid(True, color=GRID, lw=0.8, zorder=0)
    ax.set_axisbelow(True)
    ax.set_ylabel("replicates", fontsize=10)
    ax.legend(frameon=False, loc="upper right", fontsize=10)
    tidy(ax, "estimated effect  (the true effect is exactly zero)",
         "With no effect to find, the naive estimator finds one every time",
         f"{len(mt)} replicates. Naive announces a non-zero effect in "
         f"{announces['naive']:.0%} of them; matched in {announces['matched']:.1%}.")
    fig.tight_layout()
    out = FIG_DIR / "zero_effect_distribution.png"
    fig.savefig(out, dpi=160)
    plt.close(fig)
    return out


def main() -> int:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    summary = pd.read_csv(RESULTS / "simulation_summary.csv")
    replicates = pd.read_parquet(RESULTS / "simulation_results.parquet")

    outs = [
        fig_coverage(summary),
        fig_bias(summary),
        fig_zero_effect(replicates),
    ]
    for p in outs:
        print(f"  wrote {p.relative_to(REPO_ROOT)}  "
              f"({p.stat().st_size / 1024:.0f} KB)")

    # A table view must exist alongside the figures so identity is never
    # colour-alone and the numbers stay readable without the images.
    m = summary[summary.method == "matched"].set_index("condition")
    n = summary[summary.method == "naive"].set_index("condition")
    rows = []
    for c in LABELS:
        if c not in m.index:
            continue
        rows.append({
            "condition": LABELS[c],
            "true_effect": m.loc[c, "true_effect"],
            "naive_bias": round(n.loc[c, "bias"], 3),
            "matched_bias": round(m.loc[c, "bias"], 3),
            "naive_coverage": round(n.loc[c, "coverage"], 3),
            "matched_coverage": round(m.loc[c, "coverage"], 3),
            "matched_false_positive_rate": round(m.loc[c, "false_positive_rate"], 3),
        })
    tbl = pd.DataFrame(rows)
    tbl.to_csv(RESULTS / "simulation_table.csv", index=False)
    print(f"  wrote results/simulation_table.csv  (table view for the figures)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
