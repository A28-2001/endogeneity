"""E-values for unobserved confounding, and the specification grid. Spec 8.4, 6.

Matching cannot remove confounding from a variable that was never observed. That
is the permanent limitation of the whole design, and the simulation quantifies it:
with a confounder hidden from the matcher, the matched estimate keeps most of a
bias its intervals almost never cover (hidden_confounding_moderate in
results/simulation_summary.csv).

The E-value converts that worry into a number an ordinary reader can weigh: how
strongly would an unmeasured confounder need to be associated with BOTH the
treatment and the outcome, on the risk-ratio scale, to fully explain away the
observed estimate? Benchmarked against the strongest association actually
observed, it becomes a sentence like "a hidden confounder would need to be
stronger than anything we measured."

Reference: VanderWeele & Ding (2017), Annals of Internal Medicine.
"""

from __future__ import annotations

import numpy as np


def e_value(rr: float) -> float:
    """E-value for a risk/rate ratio.

    E = RR + sqrt(RR * (RR - 1)).  Ratios below 1 are inverted first, since the
    measure is symmetric in direction: a protective effect of 0.5 takes the same
    strength of confounding to explain away as a harmful one of 2.0.
    """
    if not np.isfinite(rr) or rr <= 0:
        return float("nan")
    if rr < 1.0:
        rr = 1.0 / rr
    return float(rr + np.sqrt(rr * (rr - 1.0)))


def e_value_ci_bound(ci_low: float, ci_high: float) -> float:
    """E-value for the confidence bound CLOSEST TO THE NULL.

    The more honest of the two numbers. The point estimate's E-value says what it
    would take to explain away the best guess; this says what it would take to
    explain away the weakest effect still compatible with the data. If the
    interval already spans the null, no confounding is required at all and the
    E-value is 1.
    """
    if not (np.isfinite(ci_low) and np.isfinite(ci_high)):
        return float("nan")
    if ci_low <= 1.0 <= ci_high:
        return 1.0
    bound = ci_low if ci_low > 1.0 else ci_high
    return e_value(bound)


def approximate_rate_ratio_from_smd(d: float) -> float:
    """Convert a standardised mean difference to an approximate risk ratio.

    VanderWeele & Ding's approximation, RR ~ exp(0.91 * d), for continuous
    outcomes where no natural ratio exists. Not needed for the primary estimand
    here -- the outcome is a count and the ratio of means is directly
    interpretable -- but used to benchmark COVARIATE associations on the same
    scale as the effect, which is what makes the E-value comparison meaningful.
    """
    return float(np.exp(0.91 * d))


def benchmark_covariate_associations(smd_before: dict) -> dict:
    """Strongest observed covariate association, on the E-value's own scale.

    An E-value only means something relative to what a realistic confounder looks
    like. If the E-value is 1.8 but the strongest measured covariate corresponds
    to 2.4, then a confounder of the required strength is entirely plausible and
    the estimate is fragile.
    """
    out = {}
    for name, smd in smd_before.items():
        rr = approximate_rate_ratio_from_smd(abs(smd))
        out[name] = {"smd": smd, "approx_rr": rr, "e_value_equivalent": e_value(rr)}
    strongest = max(out.items(), key=lambda kv: kv[1]["approx_rr"]) if out else (None, {})
    return {"per_covariate": out,
            "strongest_covariate": strongest[0],
            "strongest_approx_rr": strongest[1].get("approx_rr", float("nan"))}
