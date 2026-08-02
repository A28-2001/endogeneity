"""Propensity model, common-support trimming, matching, and the ATT.

Implements the pre-registered primary specification (PREREGISTRATION.md §5):
1:1 nearest neighbour, with replacement, caliper 0.2 standard deviations of the
LOGIT of the propensity score, logistic propensity model.

Matching runs on the logit of the score rather than the score itself. The raw
propensity score is compressed near 0 and 1, so a fixed caliper there is far
stricter in the tails than in the middle; the logit spreads it out and makes one
caliper mean the same thing across the range. causalml's caliper is implemented
as `caliper * std(score_col)`, so passing the logit expresses the pre-registered
"0.2 SD of the logit of the propensity score" natively.

Used by BOTH the simulation and the real-data analysis, deliberately: the whole
claim of the study is that the simulation tells you something about the real
estimate, which only holds if they run the same estimator.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

warnings.filterwarnings("ignore", category=FutureWarning)

CALIPER_SD = 0.2
LOGIT_CLIP = 1e-6


def cluster_robust_se(diffs: np.ndarray, cluster_ids: np.ndarray) -> float:
    """SE of the mean pair-difference, clustering on the matched CONTROL unit.

    Matching with replacement reuses controls, so pairs sharing a control are not
    independent observations. The naive sd(diffs)/sqrt(n) ignores that and is
    anticonservative -- measured across the simulation conditions, the true
    spread of estimates was 1.16x to 3.07x the reported SE, worst under poor
    overlap where a handful of controls get reused the most.

    That matters more than it might seem. Coverage is the headline metric of this
    study, and with the naive SE a coverage failure could not be attributed: it
    would be some unknown mix of real bias and an SE that was simply too small.
    Clustering on the control makes coverage failures attributable to bias, which
    is the thing being studied.

    Standard CR0 estimator with a G/(G-1) small-sample correction.
    """
    n = diffs.size
    if n < 2:
        return float("nan")
    centred = diffs - diffs.mean()
    order = np.argsort(cluster_ids, kind="stable")
    sorted_ids, sorted_vals = cluster_ids[order], centred[order]
    boundaries = np.flatnonzero(np.diff(sorted_ids)) + 1
    cluster_sums = np.add.reduceat(sorted_vals, np.concatenate(([0], boundaries)))
    g = cluster_sums.size
    if g < 2:
        return float("nan")
    var = (cluster_sums ** 2).sum() / (n ** 2)
    return float(np.sqrt(var * g / (g - 1)))


@dataclass
class MatchResult:
    att: float
    se: float
    se_naive_pair: float
    n_control_clusters: int
    ci_low: float
    ci_high: float
    n_treated_matched: int
    n_treated_total: int
    n_control_used: int
    n_trimmed_treated: int
    n_trimmed_control: int
    pct_treated_trimmed: float
    smd_before: dict
    smd_after: dict
    max_abs_smd_after: float
    balanced: bool


def logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, LOGIT_CLIP, 1.0 - LOGIT_CLIP)
    return np.log(p / (1.0 - p))


def fit_propensity(x: np.ndarray, t: np.ndarray, model: str = "logistic") -> np.ndarray:
    """Propensity score. Logistic is the pre-registered primary.

    "gbm" is the shallow gradient boosting alternative named in the sensitivity
    grid. Kept deliberately shallow (depth 3): the spec forbids causal forests and
    deep methods, and the simulation showed propensity misspecification barely
    matters anyway (nonlinear assignment: bias 0.016, coverage 0.944), so a more
    flexible model is not where the risk lives.
    """
    if model == "logistic":
        clf = LogisticRegression(max_iter=1000, solver="lbfgs")
    elif model == "gbm":
        from sklearn.ensemble import HistGradientBoostingClassifier
        clf = HistGradientBoostingClassifier(max_depth=3, max_iter=150,
                                             learning_rate=0.1, random_state=20260731)
    else:
        raise ValueError(f"unknown propensity model {model!r}")
    clf.fit(x, t)
    return clf.predict_proba(x)[:, 1]


def common_support_mask(ps: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Keep units inside the overlap of the two propensity distributions.

    Spec §8.2. Units outside it have no comparable counterpart, so including
    them means extrapolating rather than matching.
    """
    treated_ps, control_ps = ps[t == 1], ps[t == 0]
    if treated_ps.size == 0 or control_ps.size == 0:
        return np.ones_like(ps, dtype=bool)
    lo = max(treated_ps.min(), control_ps.min())
    hi = min(treated_ps.max(), control_ps.max())
    return (ps >= lo) & (ps <= hi)


def standardised_mean_differences(x: np.ndarray, t: np.ndarray,
                                  names: list[str] | None = None,
                                  weights: np.ndarray | None = None) -> dict:
    """SMD per covariate. Spec §8.3 -- matching without balance has done nothing.

    The denominator uses the pooled UNWEIGHTED standard deviation in both the
    before and after tables, which is the convention: letting it move between
    the two would make the numbers incomparable, and matching can shrink the
    within-arm SD enough to make a worse imbalance look better.
    """
    names = names or [f"x{i + 1}" for i in range(x.shape[1])]
    out = {}
    for j, name in enumerate(names):
        col = x[:, j]
        a, b = col[t == 1], col[t == 0]
        if weights is None:
            m_t, m_c = a.mean(), b.mean()
        else:
            wt, wc = weights[t == 1], weights[t == 0]
            m_t = np.average(a, weights=wt) if wt.sum() else 0.0
            m_c = np.average(b, weights=wc) if wc.sum() else 0.0
        pooled = np.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2.0)
        out[name] = float((m_t - m_c) / pooled) if pooled > 0 else 0.0
    return out


def match_att(
    x: np.ndarray,
    t: np.ndarray,
    y: np.ndarray,
    covariate_names: list[str] | None = None,
    caliper_sd: float = CALIPER_SD,
    ratio: int = 1,
    replace: bool = True,
    trim_to_common_support: bool = True,
    balance_threshold: float = 0.1,
    ci_level: float = 0.95,
    ps_model: str = "logistic",
) -> MatchResult:
    """Estimate the ATT by propensity matching. Returns the estimate and diagnostics.

    The interval uses a CLUSTER-ROBUST SE, clustering on the matched control unit,
    because matching with replacement reuses controls and pairs sharing a control
    are not independent. The naive matched-pair SE is reported alongside as
    `se_naive_pair` -- it is what an ordinary analyst computes, and the gap
    between the two is itself worth reporting.
    """
    covariate_names = covariate_names or [f"x{i + 1}" for i in range(x.shape[1])]
    n_treated_total = int((t == 1).sum())
    smd_before = standardised_mean_differences(x, t, covariate_names)

    ps = fit_propensity(x, t, model=ps_model)

    if trim_to_common_support:
        keep = common_support_mask(ps, t)
    else:
        keep = np.ones_like(t, dtype=bool)

    n_trimmed_treated = int(((t == 1) & ~keep).sum())
    n_trimmed_control = int(((t == 0) & ~keep).sum())

    xk, tk, yk, psk = x[keep], t[keep], y[keep], ps[keep]
    if (tk == 1).sum() == 0 or (tk == 0).sum() == 0:
        raise ValueError("common support removed an entire arm")

    lps = logit(psk)
    caliper = caliper_sd * float(np.std(lps))

    treated_idx = np.flatnonzero(tk == 1)
    control_idx = np.flatnonzero(tk == 0)
    control_scores = lps[control_idx]
    order = np.argsort(control_scores)
    sorted_scores = control_scores[order]
    sorted_control = control_idx[order]

    used_control: list[int] = []
    pair_diffs: list[float] = []
    pair_cluster: list[int] = []      # primary matched control, for clustering
    matched_treated: list[int] = []
    available = np.ones(sorted_control.size, dtype=bool)

    for ti in treated_idx:
        target = lps[ti]
        pool = np.flatnonzero(available) if not replace else np.arange(sorted_scores.size)
        if pool.size == 0:
            break
        # nearest neighbours by absolute distance on the logit scale
        dists = np.abs(sorted_scores[pool] - target)
        take = min(ratio, pool.size)
        nearest = pool[np.argpartition(dists, take - 1)[:take]]
        nearest = nearest[np.abs(sorted_scores[nearest] - target) <= caliper]
        if nearest.size == 0:
            continue  # no acceptable match within the caliper: treated unit dropped
        picks = sorted_control[nearest]
        matched_treated.append(ti)
        used_control.extend(picks.tolist())
        pair_cluster.append(int(picks[0]))
        pair_diffs.append(float(yk[ti] - yk[picks].mean()))
        if not replace:
            available[nearest] = False

    if not pair_diffs:
        raise ValueError("no treated unit found a match inside the caliper")

    diffs = np.asarray(pair_diffs)
    clusters = np.asarray(pair_cluster)
    att = float(diffs.mean())
    se_naive = float(diffs.std(ddof=1) / np.sqrt(diffs.size)) if diffs.size > 1 else float("nan")
    se = cluster_robust_se(diffs, clusters)
    if not np.isfinite(se):
        se = se_naive
    z = 1.959963984540054 if ci_level == 0.95 else float(
        __import__("scipy.stats", fromlist=["norm"]).norm.ppf(0.5 + ci_level / 2)
    )

    # Balance after matching, weighting controls by how often they were used.
    mt = np.asarray(matched_treated)
    uc, counts = np.unique(np.asarray(used_control), return_counts=True)
    idx_after = np.concatenate([mt, uc])
    w_after = np.concatenate([np.ones(mt.size), counts.astype(float)])
    t_after = np.concatenate([np.ones(mt.size, dtype=int), np.zeros(uc.size, dtype=int)])
    smd_after = standardised_mean_differences(
        xk[idx_after], t_after, covariate_names, weights=w_after
    )
    max_abs = max(abs(v) for v in smd_after.values())

    return MatchResult(
        att=att,
        se=se,
        se_naive_pair=se_naive,
        n_control_clusters=int(np.unique(clusters).size),
        ci_low=att - z * se,
        ci_high=att + z * se,
        n_treated_matched=int(mt.size),
        n_treated_total=n_treated_total,
        n_control_used=int(uc.size),
        n_trimmed_treated=n_trimmed_treated,
        n_trimmed_control=n_trimmed_control,
        pct_treated_trimmed=100.0 * n_trimmed_treated / n_treated_total if n_treated_total else 0.0,
        smd_before=smd_before,
        smd_after=smd_after,
        max_abs_smd_after=float(max_abs),
        balanced=bool(max_abs < balance_threshold),
    )


def naive_att(y: np.ndarray, t: np.ndarray, ci_level: float = 0.95) -> tuple[float, float, float, float]:
    """Unadjusted difference in means, with a Welch standard error."""
    a, b = y[t == 1], y[t == 0]
    est = float(a.mean() - b.mean())
    se = float(np.sqrt(a.var(ddof=1) / a.size + b.var(ddof=1) / b.size))
    z = 1.959963984540054
    return est, se, est - z * se, est + z * se
