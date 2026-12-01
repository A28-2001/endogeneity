"""Balance diagnostics and the love plot. Spec section 8.3.

Matching that does not achieve balance has done nothing. Reporting an estimate
without demonstrating balance is reporting a number whose only justification is
that a matching function ran without raising.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from endogeneity.figstyle import (  # noqa: E402
    AQUA, BLUE, GRID, INK, INK_2, ORANGE, PATCH, RC, SURFACE, VIOLET, tidy,
)

BALANCE_THRESHOLD = 0.1


def balance_table(smd_before: dict, smd_after: dict) -> list[dict]:
    rows = []
    for name in smd_before:
        b, a = smd_before[name], smd_after.get(name, float("nan"))
        rows.append({
            "covariate": name,
            "smd_before": b,
            "smd_after": a,
            "abs_smd_before": abs(b),
            "abs_smd_after": abs(a),
            "improved": abs(a) < abs(b),
            "balanced_after": abs(a) < BALANCE_THRESHOLD,
        })
    return sorted(rows, key=lambda r: -r["abs_smd_before"])


@plt.rc_context(RC)
def love_plot(rows: list[dict], path: Path) -> Path:
    """Before/after absolute SMD per covariate, with the registered limit marked."""
    rows = rows[::-1]
    y = np.arange(len(rows))
    before = [r["abs_smd_before"] for r in rows]
    after = [r["abs_smd_after"] for r in rows]

    fig, ax = plt.subplots(figsize=(9.5, 0.5 * len(rows) + 1.9))
    ax.hlines(y, after, before, color=GRID, lw=2, zorder=2)
    ax.scatter(before, y, s=70, label="before matching", facecolors=SURFACE,
               edgecolors=ORANGE, linewidths=2, zorder=3, clip_on=False)
    ax.scatter(after, y, s=70, label="after matching", color=BLUE, zorder=4, clip_on=False)
    for yi, r in zip(y, rows):
        if not r["balanced_after"]:
            ax.annotate(f"{r['abs_smd_after']:.3f}", (r["abs_smd_after"], yi), xytext=(0, 9),
                        textcoords="offset points", ha="left", fontsize=9.5, zorder=5)

    ax.axvline(BALANCE_THRESHOLD, color=INK, lw=1.4, ls="--", zorder=1)
    ax.text(BALANCE_THRESHOLD, len(rows) - 0.45, f"  registered limit {BALANCE_THRESHOLD}",
            fontsize=9, va="center")
    ax.set_ylim(-0.6, len(rows) - 0.1)
    ax.set_yticks(y, [r["covariate"] for r in rows])
    ax.set_xlim(left=0)
    ax.xaxis.grid(True, color=GRID, lw=0.8, zorder=0)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="lower right")
    tidy(ax, "absolute standardised mean difference  (0 = same average)",
         f"{sum(r['balanced_after'] for r in rows)} of {len(rows)} covariates balance after matching",
         "Treated users against all controls (before) and against their matched controls (after).")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return path


@plt.rc_context(RC)
def propensity_overlap_plot(ps: np.ndarray, t: np.ndarray, path: Path,
                            lo: float, hi: float, thin_above: float = 0.8) -> Path:
    """Propensity distributions of the two arms, mirrored about one axis. Spec 8.2.

    The region of common support is where the two overlap. Units outside it have
    no comparable counterpart, so an estimate that includes them is extrapolating
    rather than matching. Inside it the arms can still be very unequal, which is
    what the counts above `thin_above` are for.
    """
    arms = {1: ("treated", VIOLET), 0: ("control", AQUA)}
    bins = np.linspace(0, 1, 51)
    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    for arm, (_, colour) in arms.items():
        share = 100 * np.histogram(ps[t == arm], bins=bins)[0] / (t == arm).sum()
        ax.bar(bins[:-1], share if arm else -share, width=np.diff(bins) * 0.92, align="edge",
               color=colour, zorder=3)
    ax.axhline(0, color=INK, lw=1, zorder=4)
    ax.set_xlim(0, 1)

    edge = max(abs(v) for v in ax.get_ylim())
    ax.set_ylim(-edge, edge)
    ticks = [v for v in ax.get_yticks() if abs(v) <= edge]
    ax.set_yticks(ticks, [f"{abs(v):.0f}%" for v in ticks])
    ax.set_ylabel("share of the arm", fontsize=10)
    for arm, (name, _) in arms.items():
        n, above = int((t == arm).sum()), int(((t == arm) & (ps > thin_above)).sum())
        side = 1 if arm else -1
        ax.text(0.02, side * edge * 0.9, f"{name} users\n{n:,}", fontweight="bold", va="center")
        ax.text(0.995, side * edge * 0.3, f"{above:,} {name} users\nscore above {thin_above}",
                ha="right", va="center", color=INK_2, fontsize=9.5, bbox=PATCH)
    ax.axvline(thin_above, color=INK_2, lw=1, ls=":", zorder=2)

    out = {arm: int(((t == arm) & ((ps < lo) | (ps > hi))).sum()) for arm in arms}
    tidy(ax, "propensity score: modelled chance of being treated, given the covariates",
         "Nearly all scores are shared, but few controls score high",
         f"Scores shared by both arms: {lo:.3f} to {hi:.4f}. Outside that range and dropped: "
         f"{out[1]} treated and {out[0]} controls.")
    ax.yaxis.grid(True, color=GRID, lw=0.8, zorder=0)
    ax.set_axisbelow(True)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return path
