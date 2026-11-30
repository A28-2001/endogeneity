"""Estimands and bootstrap intervals, per PREREGISTRATION.md section 6.

Not in the spec's file list; added because these functions produce the headline
numbers and deserve their own tested module rather than living inside a script.

The primary estimand is the WINSORIZED mean difference. The outcome is severely
right-skewed -- on the pooled analysis table, mean 89, median 31, and the top 1%
of users hold roughly 15% of all outcome mass -- so an unwinsorized mean
difference would be substantially decided by a few hundred people. The
winsorization cap is computed ONCE, on the pooled sample, before any split by arm
or any matching, and then held fixed (including across bootstrap resamples) so it
can never be tuned.

Three secondary estimands are reported alongside, all pre-specified: the
unwinsorized mean difference (shows how much the tail mattered), the ratio of
means (the natural scale for a count, and the scale E-values are defined on), and
the median difference (robust to the tail entirely).
"""

from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np

BOOTSTRAP_RESAMPLES = 1000
CI_LEVEL = 0.95
WINSOR_QUANTILE = 0.99


@dataclass
class Estimate:
    """One estimand: point value, interval, and the arm-level inputs behind it."""
    estimand: str
    treated_value: float
    control_value: float
    estimate: float
    ci_low: float
    ci_high: float
    n_treated: int
    n_control: int
    n_resamples: int
    excludes_null: bool

    def as_dict(self) -> dict:
        return asdict(self)


def winsorize_cap(y: np.ndarray, q: float = WINSOR_QUANTILE) -> float:
    """The cap value, computed on the POOLED outcome. Never per arm."""
    return float(np.quantile(y, q))


def apply_cap(y: np.ndarray, cap: float) -> np.ndarray:
    return np.minimum(y, cap)


# --- estimand functions: each takes (outcome, treatment) and returns a scalar ---

def mean_difference(y: np.ndarray, t: np.ndarray) -> float:
    return float(y[t == 1].mean() - y[t == 0].mean())


def ratio_of_means(y: np.ndarray, t: np.ndarray) -> float:
    control = y[t == 0].mean()
    if control == 0:
        return float("nan")
    return float(y[t == 1].mean() / control)


def median_difference(y: np.ndarray, t: np.ndarray) -> float:
    return float(np.median(y[t == 1]) - np.median(y[t == 0]))


def matched_sample(y: np.ndarray, t: np.ndarray,
                   weights: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Outcomes and arms of a 1:1 matched sample, from match_att's weights.

    Each matched treated unit appears once and each control once per use, so the
    estimand functions above can be applied to it unchanged. Only whole-number
    weights have that meaning, so anything else (1:3 matching) is refused.
    """
    uses = np.rint(weights).astype(int)
    if not np.allclose(weights, uses, atol=1e-9, rtol=0):
        raise ValueError("matched_sample needs 1:1 matches (whole-number weights)")
    rows = np.repeat(np.arange(y.size), uses)
    return y[rows], t[rows]


def bootstrap_ci(
    y: np.ndarray,
    t: np.ndarray,
    statistic,
    n_resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = 20260731,
    ci_level: float = CI_LEVEL,
) -> tuple[float, float, np.ndarray]:
    """Stratified nonparametric bootstrap, resampling within each arm.

    Resampling within arm rather than over the pooled sample holds the treated
    and control group sizes fixed at their observed values. Pooled resampling
    would let the treated share wander between resamples, which adds variance
    that has nothing to do with the quantity being estimated.

    Returns (ci_low, ci_high, replicate_values). Replicates are returned so they
    can be stored and re-analysed without re-running the bootstrap.
    """
    rng = np.random.default_rng(seed)
    idx_t = np.flatnonzero(t == 1)
    idx_c = np.flatnonzero(t == 0)
    n_t, n_c = idx_t.size, idx_c.size

    reps = np.empty(n_resamples, dtype=float)
    for b in range(n_resamples):
        pick = np.concatenate((
            rng.choice(idx_t, size=n_t, replace=True),
            rng.choice(idx_c, size=n_c, replace=True),
        ))
        reps[b] = statistic(y[pick], t[pick])

    alpha = (1.0 - ci_level) / 2.0
    lo, hi = np.quantile(reps, [alpha, 1.0 - alpha])
    return float(lo), float(hi), reps


def estimate(
    name: str,
    y: np.ndarray,
    t: np.ndarray,
    statistic,
    null_value: float = 0.0,
    n_resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = 20260731,
) -> tuple[Estimate, np.ndarray]:
    point = statistic(y, t)
    lo, hi, reps = bootstrap_ci(y, t, statistic, n_resamples=n_resamples, seed=seed)
    return (
        Estimate(
            estimand=name,
            treated_value=float(y[t == 1].mean()),
            control_value=float(y[t == 0].mean()),
            estimate=point,
            ci_low=lo,
            ci_high=hi,
            n_treated=int((t == 1).sum()),
            n_control=int((t == 0).sum()),
            n_resamples=n_resamples,
            excludes_null=bool(lo > null_value or hi < null_value),
        ),
        reps,
    )
