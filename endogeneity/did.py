"""Difference-in-differences and the event study. Spec 8.5, 8.6.

Two design constraints govern this module.

**Single adoption cohort (8.5).** Two-way fixed effects DiD is provably biased
when units adopt at different times, because already-treated units end up serving
as controls for later adopters. Restricting to one cohort sidesteps the problem
entirely. Modern staggered-adoption estimators exist; a single-cohort design is
simpler to defend and adequate here, and that trade is stated rather than hidden.

**Parallel trends is an assumption, not a fact (8.6).** It is assessed by a joint
test of the pre-treatment event-study coefficients, and the decision rule was
fixed in PREREGISTRATION section 7 BEFORE any of this was run: if p < 0.05 the
assumption is treated as violated and no DiD point estimate is reported as
causal. Reporting "not estimable, and here is the event study showing why" is a
pre-registered acceptable outcome.

Estimation is by direct difference-in-differences at each relative period rather
than a fixed-effects regression. For a balanced panel the two are algebraically
identical, and the direct form makes the quantity being tested obvious:

    beta_k = [mean(y | treated, k)  - mean(y | treated, ref)]
           - [mean(y | control, k)  - mean(y | control, ref)]

Inference is a CLUSTER bootstrap over users -- each resample draws whole users,
never individual user-periods, because a user's periods are anything but
independent of one another.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

from endogeneity.figstyle import (  # noqa: E402
    GRID, INK, INK_2, PATCH, RC, SURFACE, VIOLET, tidy,
)

REFERENCE_PERIOD = -1
PRE_PERIODS = (-4, -3, -2)          # tested for a pre-trend; -1 is the reference
POST_PERIODS = (0, 1, 2)
PARALLEL_TRENDS_ALPHA = 0.05


@dataclass
class EventStudy:
    betas: dict[int, float]
    ci_low: dict[int, float]
    ci_high: dict[int, float]
    pretrend_stat: float
    pretrend_df: int
    pretrend_p: float
    parallel_trends_violated: bool
    did_estimate: float
    did_ci_low: float
    did_ci_high: float
    n_users: int
    n_treated: int
    n_control: int
    cohort: str = ""
    boot: np.ndarray = field(default=None, repr=False)


def _period_means(panel: pd.DataFrame, users: np.ndarray) -> dict[int, float]:
    """beta_k for every k, on the subset of users given."""
    sub = panel[panel.user_id.isin(users)]
    piv = sub.pivot_table(index="k", columns="is_treated", values="n_events",
                          aggfunc="mean")
    if True not in piv.columns or False not in piv.columns:
        return {}
    ref_t = piv.loc[REFERENCE_PERIOD, True]
    ref_c = piv.loc[REFERENCE_PERIOD, False]
    return {int(k): float((piv.loc[k, True] - ref_t) - (piv.loc[k, False] - ref_c))
            for k in piv.index}


def event_study(panel: pd.DataFrame, n_boot: int = 500, seed: int = 20260731,
                cohort: str = "") -> EventStudy:
    """Estimate beta_k for each period, with a cluster bootstrap over users."""
    users = panel[["user_id", "is_treated"]].drop_duplicates()
    treated_users = users.loc[users.is_treated, "user_id"].to_numpy()
    control_users = users.loc[~users.is_treated, "user_id"].to_numpy()

    point = _period_means(panel, users.user_id.to_numpy())
    ks = sorted(point)

    rng = np.random.default_rng(seed)
    boot = np.full((n_boot, len(ks)), np.nan)
    for b in range(n_boot):
        pick = np.concatenate((
            rng.choice(treated_users, treated_users.size, replace=True),
            rng.choice(control_users, control_users.size, replace=True),
        ))
        # value_counts keeps a resampled user's DUPLICATE draws weighted
        # correctly; isin alone would silently collapse them to one.
        counts = pd.Series(pick).value_counts()
        rep = panel[panel.user_id.isin(counts.index)].copy()
        rep["w"] = rep.user_id.map(counts)
        piv = rep.pivot_table(index="k", columns="is_treated", values="n_events",
                              aggfunc=lambda s: np.average(s, weights=rep.loc[s.index, "w"]))
        if True not in piv.columns or False not in piv.columns:
            continue
        rt, rc = piv.loc[REFERENCE_PERIOD, True], piv.loc[REFERENCE_PERIOD, False]
        for j, k in enumerate(ks):
            if k in piv.index:
                boot[b, j] = (piv.loc[k, True] - rt) - (piv.loc[k, False] - rc)

    lo = {k: float(np.nanquantile(boot[:, j], 0.025)) for j, k in enumerate(ks)}
    hi = {k: float(np.nanquantile(boot[:, j], 0.975)) for j, k in enumerate(ks)}

    # ---- joint pre-trend test (the pre-registered decision rule) ----------
    pre_idx = [j for j, k in enumerate(ks) if k in PRE_PERIODS]
    pre_vec = np.array([point[ks[j]] for j in pre_idx])
    pre_boot = boot[:, pre_idx]
    pre_boot = pre_boot[np.isfinite(pre_boot).all(axis=1)]
    if pre_boot.shape[0] > len(pre_idx) + 2:
        cov = np.cov(pre_boot, rowvar=False)
        try:
            stat = float(pre_vec @ np.linalg.pinv(cov) @ pre_vec)
        except np.linalg.LinAlgError:
            stat = float("nan")
    else:
        stat = float("nan")
    dfree = len(pre_idx)
    pval = float(1 - stats.chi2.cdf(stat, dfree)) if np.isfinite(stat) else float("nan")
    violated = bool(np.isfinite(pval) and pval < PARALLEL_TRENDS_ALPHA)

    # ---- DiD estimate: mean post-period effect ---------------------------
    post_idx = [j for j, k in enumerate(ks) if k in POST_PERIODS]
    did = float(np.mean([point[ks[j]] for j in post_idx]))
    did_boot = np.nanmean(boot[:, post_idx], axis=1)
    did_lo, did_hi = np.nanquantile(did_boot, [0.025, 0.975])

    return EventStudy(
        betas=point, ci_low=lo, ci_high=hi,
        pretrend_stat=stat, pretrend_df=dfree, pretrend_p=pval,
        parallel_trends_violated=violated,
        did_estimate=did, did_ci_low=float(did_lo), did_ci_high=float(did_hi),
        n_users=int(users.shape[0]), n_treated=int(treated_users.size),
        n_control=int(control_users.size), cohort=cohort, boot=boot,
    )


@plt.rc_context(RC)
def event_study_plot(es: EventStudy, path: Path, sample: str = "") -> Path:
    ks = sorted(es.betas)
    b, lo, hi = (np.array([d[k] for k in ks]) for d in (es.betas, es.ci_low, es.ci_high))
    ref = np.array(ks) == REFERENCE_PERIOD
    minus = lambda k: str(k).replace("-", "\u2212")      # the sign the axis itself uses

    fig, ax = plt.subplots(figsize=(9.5, 5.4))
    ax.axhline(0, color=INK_2, lw=1, zorder=1)
    ax.axvline(-0.5, color=INK, lw=1.4, ls="--", zorder=1)
    ax.errorbar(np.array(ks)[~ref], b[~ref], yerr=[(b - lo)[~ref], (hi - b)[~ref]], fmt="o",
                capsize=4, color=VIOLET, lw=2, markersize=8, zorder=3)
    ax.plot(REFERENCE_PERIOD, 0, "o", markersize=8, markerfacecolor=SURFACE,
            markeredgecolor=VIOLET, markeredgewidth=2, zorder=3)
    ax.annotate("reference", (REFERENCE_PERIOD, 0), xytext=(0, 10), textcoords="offset points",
                ha="center", fontsize=9.5, color=INK_2)
    # Left of the line: to the right of it the label lands on the period 0 interval.
    ax.text(-0.56, hi.max(), "index date", ha="right", va="top", fontsize=9.5, bbox=PATCH)
    if es.parallel_trends_violated:
        ax.text(np.mean(PRE_PERIODS), hi[np.isin(ks, PRE_PERIODS)].max() + 6,
                "had the arms moved together before\nthe index date, these would sit near 0",
                ha="center", va="bottom", fontsize=9.5, color=INK_2, bbox=PATCH)

    ax.set_xticks(ks)
    ax.yaxis.grid(True, color=GRID, lw=0.8, zorder=0)
    ax.set_axisbelow(True)
    ax.set_ylabel(f"gap in ratings, against period {minus(REFERENCE_PERIOD)}", fontsize=10)
    p = "p < 0.00001" if es.pretrend_p < 1e-5 else f"p = {es.pretrend_p:.4f}"
    tidy(ax, "30-day period, counted from the index date  (period 0 contains it)",
         "Parallel trends fails, so no difference-in-differences estimate"
         if es.parallel_trends_violated else "The test does not reject parallel trends",
         f"{sample}. Treated minus control, average ratings per user.\n"
         "Arms not matched, 95% intervals. Registered test on periods "
         f"{minus(min(PRE_PERIODS))} to {minus(max(PRE_PERIODS))}: "
         f"chi-squared({es.pretrend_df}) = {es.pretrend_stat:.1f}, {p}.")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return path
