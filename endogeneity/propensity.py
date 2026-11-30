"""Propensity model, common-support trimming, matching, and the ATT.

Implements the pre-registered primary specification (PREREGISTRATION.md §5):
1:1 nearest neighbour, with replacement, caliper 0.2 standard deviations of the
LOGIT of the propensity score, logistic propensity model.

Matching runs on the logit of the score rather than the score itself. The raw
propensity score is compressed near 0 and 1, so a fixed caliper there is far
stricter in the tails than in the middle; the logit spreads it out and makes one
caliper mean the same thing across the range. The caliper below is
`caliper_sd * np.std(logit)`, which is the pre-registered "0.2 SD of the logit of
the propensity score". The matching is written here on NumPy; causalml was tried
in Phase 0 and is not used.

Used by BOTH the simulation and the real-data analysis, deliberately: the whole
claim of the study is that the simulation tells you something about the real
estimate, which only holds if they run the same estimator.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

warnings.filterwarnings("ignore", category=FutureWarning)

CALIPER_SD = 0.2
LOGIT_CLIP = 1e-6
SOLVED_WITHIN = 1e-9      # how far above its minimum a fitted objective may be


def cluster_robust_se(diffs: np.ndarray, cluster_ids: np.ndarray) -> float:
    """SE of the mean pair-difference, clustering on the matched CONTROL unit.

    Matching with replacement reuses controls, so pairs sharing a control are not
    independent observations. The naive sd(diffs)/sqrt(n) ignores that and is
    anticonservative: in every simulation condition the true spread of estimates
    is well above the SE it reports, worst under poor overlap where a handful of
    controls get reused the most (spread_over_naive_pair_se in
    results/simulation_summary.csv, beside spread_over_se for this one).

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
    # ATT weight for every row of the INPUT sample, in input order: 1 for a
    # matched treated unit, the sum of 1/k over its uses for a control (k = that
    # treated unit's number of matches), 0 for anything unmatched or trimmed.
    # Diagnostics read the matches from here instead of re-deriving them, so a
    # negative control is checked on exactly the pairs the estimate came from.
    weights: np.ndarray | None = field(default=None, repr=False, compare=False)
    # One row per matched treated unit: its row in the input and the row of its
    # nearest control.
    pairs: np.ndarray | None = field(default=None, repr=False, compare=False)


def logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, LOGIT_CLIP, 1.0 - LOGIT_CLIP)
    return np.log(p / (1.0 - p))


def above_minimum(clf: LogisticRegression, x: np.ndarray, t: np.ndarray) -> float:
    """How far a fitted logistic regression is above the minimum of its objective.

    Half the squared Newton decrement: the drop one more exact Newton step would
    give. It does not depend on the units of the columns, so one limit works for
    a calendar year and for session minutes alike.
    """
    a = np.column_stack([np.ones(len(x)), x])
    w = np.concatenate([clf.intercept_, clf.coef_[0]])
    p = clf.predict_proba(x)[:, 1]
    ridge = np.concatenate([[0.0], np.full(x.shape[1], 1.0 / clf.C)])
    gradient = a.T @ (p - t) + ridge * w
    hessian = (a * (p * (1.0 - p))[:, None]).T @ a + np.diag(ridge)
    scale = np.sqrt(np.diag(hessian))
    step = np.linalg.solve(hessian / np.outer(scale, scale), gradient / scale)
    return float(0.5 * (gradient / scale) @ step)


def fit_propensity(x: np.ndarray, t: np.ndarray, model: str = "logistic") -> np.ndarray:
    """Propensity score. Logistic is the pre-registered primary.

    "gbm" is the shallow gradient boosting alternative named in the sensitivity
    grid, kept deliberately shallow (depth 3): the spec forbids causal forests and
    deep methods.

    The logistic model is solved by Newton's method and checked. Until 2026-11-30
    it used lbfgs, which stopped early without a warning: a calendar year that is
    not centred is nearly a copy of the intercept, and lbfgs makes no progress
    along that direction. The objective was 0.27 above its minimum. The scores were
    almost right and the matched estimate was still 99.09 instead of 97.26, because
    nearest-neighbour matching turns tiny score differences into different
    neighbours. PREREGISTRATION section 14 has the record and
    scripts/run_solver_check.py the comparison.
    """
    if model == "logistic":
        clf = LogisticRegression(max_iter=1000, solver="newton-cholesky", tol=1e-8)
        clf.fit(x, t)
        gap = above_minimum(clf, x, t)
        if not gap < SOLVED_WITHIN:
            raise RuntimeError(f"propensity model not solved: objective {gap:.3g} above its minimum")
    elif model == "gbm":
        from sklearn.ensemble import HistGradientBoostingClassifier
        clf = HistGradientBoostingClassifier(max_depth=3, max_iter=150,
                                             learning_rate=0.1, random_state=20260731)
        clf.fit(x, t)
    else:
        raise ValueError(f"unknown propensity model {model!r}")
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

    The denominator is the pooled UNWEIGHTED standard deviation of the sample
    passed in. For the after-matching table, pass the FULL pre-match sample with
    match weights (zero for unmatched rows), not the matched subset: the
    denominator is then identical in the before and after tables, which is the
    convention. Letting it move between the two makes the numbers incomparable,
    and matching can shrink the within-arm SD enough to make a worse imbalance
    look better. (Until 2026-11-26 match_att passed the matched subset, so the
    denominator moved; PREREGISTRATION section 14 records the change.)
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
    ps: np.ndarray | None = None,
) -> MatchResult:
    """Estimate the ATT by propensity matching. Returns the estimate and diagnostics.

    `ps` is for checking the match on scores fitted elsewhere; left out, the scores
    come from fit_propensity.

    The interval uses a CLUSTER-ROBUST SE, clustering on the matched control unit,
    because matching with replacement reuses controls and pairs sharing a control
    are not independent. The naive matched-pair SE is reported alongside as
    `se_naive_pair` -- it is what an ordinary analyst computes, and the gap
    between the two is itself worth reporting.
    """
    covariate_names = covariate_names or [f"x{i + 1}" for i in range(x.shape[1])]
    n_treated_total = int((t == 1).sum())
    smd_before = standardised_mean_differences(x, t, covariate_names)

    if ps is None:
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
    # kind="stable": about 1.2% of control scores are exact ties (identical
    # covariate rows), and numpy's default sort leaves the order of ties
    # unspecified, so which tied control gets matched could change with the
    # numpy build or CPU. A stable sort orders ties by row position, always.
    order = np.argsort(control_scores, kind="stable")
    sorted_scores = control_scores[order]
    sorted_control = control_idx[order]

    # ---- fast path: with replacement -------------------------------------
    # Matching WITH replacement has no order dependence -- each treated unit
    # picks its nearest controls independently of every other -- so the whole
    # assignment can be done in one vectorised pass instead of a Python loop
    # that rescans the entire control pool per treated unit.
    #
    # This matters beyond tidiness: the pre-registered bootstrap re-runs the
    # full match 1,000 times, which took 53 minutes on the loop. Phase 6 puts
    # that on a schedule, and a 53-minute asset is not something that runs
    # unattended.
    #
    # Correctness rests on one fact about sorted arrays: for insertion point
    # `pos`, the k nearest values to the target must lie within
    # [pos - k, pos + k), because at most k values on either side can be closer
    # than anything outside that span. So a window of width 2k always contains
    # them.
    #
    # VERIFIED, not assumed: checked against an exhaustive |ss - target|.min()
    # over all 17,285 treated units on the real data -- zero picks landed off the
    # true minimum, max discrepancy 0.0. 7.9x faster than the loop it replaced.
    #
    # TIE-BREAKING. Swapping the loop for this changed the ATT by 0.047 on 116
    # (0.04%), and the cause is worth stating rather than hiding: about 1.2% of
    # control propensity scores are exact ties, so ~0.2% of treated units have
    # several EQUALLY NEAREST controls with different outcomes. Nearest-neighbour
    # matching is genuinely not unique under ties -- both implementations return
    # valid matches, they simply pick different ones. Here the stable argsort
    # over a window ordered by ascending index makes the choice deterministic and
    # reproducible, which the previous np.argpartition did not guarantee.
    if replace:
        n_c = sorted_scores.size
        targets = lps[treated_idx]
        pos = np.searchsorted(sorted_scores, targets)
        offsets = np.arange(-ratio, ratio)                      # width 2*ratio
        cand = np.clip(pos[:, None] + offsets[None, :], 0, n_c - 1)
        dist = np.abs(sorted_scores[cand] - targets[:, None])
        # de-duplicate the clipping at the array edges so a boundary value
        # cannot be selected twice as its own neighbour
        dup = np.zeros_like(dist, dtype=bool)
        dup[:, 1:] = cand[:, 1:] == cand[:, :-1]
        dist = np.where(dup, np.inf, dist)

        take = min(ratio, n_c)
        order_d = np.argsort(dist, axis=1, kind="stable")[:, :take]
        rows = np.arange(targets.size)[:, None]
        picked = cand[rows, order_d]
        picked_dist = dist[rows, order_d]

        within = picked_dist <= caliper
        keep_treated = within[:, 0]                             # needs >=1 match
        if not keep_treated.any():
            raise ValueError("no treated unit found a match inside the caliper")

        mt = treated_idx[keep_treated]
        pk = picked[keep_treated]
        wn = within[keep_treated]
        # control means over only the neighbours inside the caliper
        masked = np.where(wn, yk[sorted_control[pk]], 0.0)
        counts = wn.sum(axis=1)
        ctrl_mean = masked.sum(axis=1) / counts
        diffs = yk[mt] - ctrl_mean
        clusters = sorted_control[pk[:, 0]]
        matched_treated = mt.tolist()
        used_control = sorted_control[pk[wn]].tolist()
        # row-major order of pk[wn] lines up with repeating 1/k per treated row
        use_weight = np.repeat(1.0 / counts, counts).tolist()
    else:
        # ---- sequential path: WITHOUT replacement -------------------------
        # Order-dependent by nature: once a control is consumed it is gone, so
        # the result depends on the sequence treated units are processed in.
        # That cannot be vectorised without changing the estimator, so the loop
        # stays. Only used by the sensitivity grid, never by the bootstrap.
        matched_treated, used_control, use_weight = [], [], []
        pair_diffs, pair_cluster = [], []
        available = np.ones(sorted_control.size, dtype=bool)
        for ti in treated_idx:
            target = lps[ti]
            pool = np.flatnonzero(available)
            if pool.size == 0:
                break
            dists = np.abs(sorted_scores[pool] - target)
            take = min(ratio, pool.size)
            nearest = pool[np.argpartition(dists, take - 1)[:take]]
            nearest = nearest[np.abs(sorted_scores[nearest] - target) <= caliper]
            if nearest.size == 0:
                continue    # nothing inside the caliper: treated unit dropped
            picks = sorted_control[nearest]
            matched_treated.append(int(ti))
            used_control.extend(picks.tolist())
            use_weight.extend([1.0 / picks.size] * picks.size)
            pair_cluster.append(int(picks[0]))
            pair_diffs.append(float(yk[ti] - yk[picks].mean()))
            available[nearest] = False
        diffs = np.asarray(pair_diffs, dtype=float)
        clusters = np.asarray(pair_cluster)

    diffs = np.asarray(diffs, dtype=float)
    clusters = np.asarray(clusters)
    if diffs.size == 0:
        raise ValueError("no treated unit found a match inside the caliper")

    att = float(diffs.mean())
    se_naive = float(diffs.std(ddof=1) / np.sqrt(diffs.size)) if diffs.size > 1 else float("nan")
    se = cluster_robust_se(diffs, clusters)
    if not np.isfinite(se):
        se = se_naive
    z = 1.959963984540054 if ci_level == 0.95 else float(
        __import__("scipy.stats", fromlist=["norm"]).norm.ppf(0.5 + ci_level / 2)
    )

    # ATT weights on the FULL input sample: treated 1, each control use 1/k.
    # Balance is then measured on the full pre-match sample, so the SMD
    # denominator is the same one the before table used.
    mt = np.asarray(matched_treated)
    kept_rows = np.flatnonzero(keep)
    weights = np.zeros(t.size, dtype=float)
    weights[kept_rows[mt]] = 1.0
    np.add.at(weights, kept_rows[np.asarray(used_control, dtype=int)],
              np.asarray(use_weight, dtype=float))
    smd_after = standardised_mean_differences(x, t, covariate_names, weights=weights)
    max_abs = max(abs(v) for v in smd_after.values())
    n_control_used = int(((t == 0) & (weights > 0)).sum())

    return MatchResult(
        att=att,
        se=se,
        se_naive_pair=se_naive,
        n_control_clusters=int(np.unique(clusters).size),
        ci_low=att - z * se,
        ci_high=att + z * se,
        n_treated_matched=int(mt.size),
        n_treated_total=n_treated_total,
        n_control_used=n_control_used,
        n_trimmed_treated=n_trimmed_treated,
        n_trimmed_control=n_trimmed_control,
        pct_treated_trimmed=100.0 * n_trimmed_treated / n_treated_total if n_treated_total else 0.0,
        smd_before=smd_before,
        smd_after=smd_after,
        max_abs_smd_after=float(max_abs),
        balanced=bool(max_abs < balance_threshold),
        weights=weights,
        pairs=np.column_stack((kept_rows[mt], kept_rows[np.asarray(clusters, dtype=int)])),
    )


def naive_att(y: np.ndarray, t: np.ndarray, ci_level: float = 0.95) -> tuple[float, float, float, float]:
    """Unadjusted difference in means, with a Welch standard error."""
    a, b = y[t == 1], y[t == 0]
    est = float(a.mean() - b.mean())
    se = float(np.sqrt(a.var(ddof=1) / a.size + b.var(ddof=1) / b.size))
    z = 1.959963984540054
    return est, se, est - z * se, est + z * se
