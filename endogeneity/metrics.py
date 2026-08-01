"""Simulation scoring: bias, RMSE, coverage, Type S. Spec section 5.4.

Coverage is the one that matters most and the one most analyses omit. An
estimator can be near-unbiased and still have 60% coverage, and that combination
is more dangerous than visible bias: every individual analysis using it looks
more certain than it is, and nothing in a single study reveals the problem.
"""

from __future__ import annotations

import numpy as np


def bias(estimates: np.ndarray, true_effect: float) -> float:
    """Mean estimate minus the truth. Positive means systematic overstatement."""
    return float(np.mean(estimates) - true_effect)


def rmse(estimates: np.ndarray, true_effect: float) -> float:
    return float(np.sqrt(np.mean((estimates - true_effect) ** 2)))


def coverage(ci_low: np.ndarray, ci_high: np.ndarray, true_effect: float) -> float:
    """Share of intervals containing the truth. Should be ~0.95."""
    return float(np.mean((ci_low <= true_effect) & (true_effect <= ci_high)))


def type_s_error_rate(estimates: np.ndarray, true_effect: float) -> float:
    """Share of estimates with the WRONG SIGN.

    Undefined when the true effect is zero -- there is no correct sign to get
    wrong -- so it returns NaN there rather than a meaningless number. For the
    zero-effect conditions, `false_positive_rate` is the quantity of interest.
    """
    if true_effect == 0:
        return float("nan")
    return float(np.mean(np.sign(estimates) != np.sign(true_effect)))


def false_positive_rate(ci_low: np.ndarray, ci_high: np.ndarray) -> float:
    """Share of intervals excluding zero.

    Under a true effect of exactly zero this is the rate at which the method
    announces an effect that does not exist. At a nominal alpha of 0.05 it
    should be ~0.05; anything higher is the method manufacturing findings.
    """
    return float(np.mean((ci_low > 0) | (ci_high < 0)))


def summarise(estimates: np.ndarray, ci_low: np.ndarray, ci_high: np.ndarray,
              true_effect: float) -> dict:
    estimates = np.asarray(estimates, dtype=float)
    ci_low = np.asarray(ci_low, dtype=float)
    ci_high = np.asarray(ci_high, dtype=float)
    ok = np.isfinite(estimates) & np.isfinite(ci_low) & np.isfinite(ci_high)
    e, lo, hi = estimates[ok], ci_low[ok], ci_high[ok]
    return {
        "n_replicates": int(e.size),
        "n_failed": int((~ok).sum()),
        "true_effect": float(true_effect),
        "mean_estimate": float(np.mean(e)) if e.size else float("nan"),
        "bias": bias(e, true_effect) if e.size else float("nan"),
        "rmse": rmse(e, true_effect) if e.size else float("nan"),
        "coverage": coverage(lo, hi, true_effect) if e.size else float("nan"),
        "type_s_error_rate": type_s_error_rate(e, true_effect) if e.size else float("nan"),
        "false_positive_rate": false_positive_rate(lo, hi) if e.size else float("nan"),
        "mean_ci_width": float(np.mean(hi - lo)) if e.size else float("nan"),
    }
