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


def love_plot(rows: list[dict], path: Path, title: str = "Covariate balance") -> Path:
    """Before/after absolute SMD per covariate, with the 0.1 threshold marked."""
    names = [r["covariate"] for r in rows][::-1]
    before = [r["abs_smd_before"] for r in rows][::-1]
    after = [r["abs_smd_after"] for r in rows][::-1]
    y = np.arange(len(names))

    fig, ax = plt.subplots(figsize=(8, 0.5 * len(names) + 2))
    ax.scatter(before, y, s=70, label="before matching",
               facecolors="none", edgecolors="#c0392b", linewidths=1.8)
    ax.scatter(after, y, s=70, label="after matching", color="#2c7fb8")
    for yi, b, a in zip(y, before, after):
        ax.plot([b, a], [yi, yi], color="#bbbbbb", lw=1, zorder=0)

    ax.axvline(BALANCE_THRESHOLD, color="#444444", ls="--", lw=1)
    ax.text(BALANCE_THRESHOLD, len(names) - 0.5, "  0.1 limit", fontsize=9,
            color="#444444", va="top")
    ax.set_ylim(-0.6, len(names) - 0.4)
    ax.set_yticks(y, names, fontsize=9)
    ax.set_xlabel("absolute standardised mean difference")
    ax.set_title(title)
    ax.legend(loc="lower right", fontsize=9)
    ax.set_xlim(left=0)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def propensity_overlap_plot(ps: np.ndarray, t: np.ndarray, path: Path,
                            lo: float | None = None, hi: float | None = None) -> Path:
    """Propensity distributions for both arms on the same axes. Spec 8.2.

    The region of common support is where the two overlap. Units outside it have
    no comparable counterpart, so an estimate that includes them is extrapolating
    rather than matching.
    """
    fig, ax = plt.subplots(figsize=(8, 4.5))
    bins = np.linspace(0, 1, 60)
    ax.hist(ps[t == 0], bins=bins, alpha=0.6, label="control", color="#7fb3d5",
            density=True)
    ax.hist(ps[t == 1], bins=bins, alpha=0.6, label="treated", color="#e59866",
            density=True)
    if lo is not None and hi is not None:
        ax.axvspan(0, lo, color="#cccccc", alpha=0.45, zorder=0)
        ax.axvspan(hi, 1, color="#cccccc", alpha=0.45, zorder=0)
        ax.axvline(lo, color="#444444", lw=1, ls="--")
        ax.axvline(hi, color="#444444", lw=1, ls="--")
        ax.text(0.5 * lo, ax.get_ylim()[1] * 0.9, "trimmed", ha="center",
                fontsize=9, color="#444444")
    ax.set_xlabel("propensity score")
    ax.set_ylabel("density")
    ax.set_title("Propensity score overlap and common support")
    ax.legend()
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path
