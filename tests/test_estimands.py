"""Unit tests for the estimand and bootstrap functions.

These produce the headline numbers, so the arithmetic is pinned against hand-
computable cases rather than trusted. The coverage test is the important one: a
bootstrap interval that does not actually cover the truth at roughly the stated
rate is worse than no interval, because every result using it looks more certain
than it is.
"""

from __future__ import annotations

import numpy as np
import pytest

from endogeneity.estimands import (
    apply_cap, bootstrap_ci, estimate, matched_sample, mean_difference, median_difference,
    ratio_of_means, winsorize_cap,
)


def test_mean_difference_hand_computed():
    y = np.array([10.0, 20.0, 1.0, 3.0])
    t = np.array([1, 1, 0, 0])
    assert mean_difference(y, t) == pytest.approx(15.0 - 2.0)


def test_ratio_of_means_hand_computed():
    y = np.array([10.0, 20.0, 1.0, 3.0])
    t = np.array([1, 1, 0, 0])
    assert ratio_of_means(y, t) == pytest.approx(15.0 / 2.0)


def test_median_difference_hand_computed():
    y = np.array([1.0, 10.0, 100.0, 2.0, 4.0, 6.0])
    t = np.array([1, 1, 1, 0, 0, 0])
    assert median_difference(y, t) == pytest.approx(10.0 - 4.0)


def test_ratio_of_means_handles_zero_control():
    y = np.array([5.0, 5.0, 0.0, 0.0])
    t = np.array([1, 1, 0, 0])
    assert np.isnan(ratio_of_means(y, t))


def test_winsorize_cap_is_pooled_not_per_arm():
    """The cap must come from the combined sample, so one arm cannot move it."""
    y = np.concatenate([np.arange(100.0), np.array([10_000.0])])
    cap = winsorize_cap(y, q=0.99)
    assert cap < 1000.0
    capped = apply_cap(y, cap)
    assert capped.max() == pytest.approx(cap)
    assert capped[:50].tolist() == y[:50].tolist()   # untouched below the cap


def test_winsorizing_pulls_a_tail_driven_difference_down():
    """The reason winsorization is the primary: one extreme unit should not decide it."""
    rng = np.random.default_rng(0)
    y = np.concatenate([rng.normal(10, 1, 500), rng.normal(10, 1, 500)])
    t = np.concatenate([np.ones(500), np.zeros(500)])
    y[0] = 100_000.0                       # single treated outlier
    raw = mean_difference(y, t)
    cap = winsorize_cap(y, q=0.99)
    capped = mean_difference(apply_cap(y, cap), t)
    assert raw > 100.0                      # tail dominates
    assert abs(capped) < 1.0                # truth is ~0


def test_bootstrap_is_deterministic_given_seed():
    rng = np.random.default_rng(1)
    y = rng.normal(5, 2, 400)
    t = np.repeat([1, 0], 200)
    a = bootstrap_ci(y, t, mean_difference, n_resamples=100, seed=42)[:2]
    b = bootstrap_ci(y, t, mean_difference, n_resamples=100, seed=42)[:2]
    assert a == b


def test_bootstrap_preserves_arm_sizes():
    """Stratified resampling must hold n_treated and n_control fixed."""
    y = np.arange(30.0)
    t = np.concatenate([np.ones(10), np.zeros(20)])

    seen = {}

    def spy(yy, tt):
        seen["n_t"] = int((tt == 1).sum())
        seen["n_c"] = int((tt == 0).sum())
        return 0.0

    bootstrap_ci(y, t, spy, n_resamples=3, seed=0)
    assert seen == {"n_t": 10, "n_c": 20}


def test_bootstrap_interval_is_centred_and_sized_correctly():
    """The interval must bracket the POINT ESTIMATE and have ~the right width.

    Deliberately NOT asserting that this one interval contains the true value.
    An earlier version of this test did, and failed on seed 7 -- correctly, as it
    turned out: that draw landed 2.55 standard errors from the truth, so a
    well-behaved 95% interval SHOULD miss it. Asserting single-interval coverage
    tests the luck of the seed, not the estimator. Coverage is a property of the
    procedure across many datasets, and is tested as such below.
    """
    rng = np.random.default_rng(7)
    y = np.concatenate([rng.normal(8, 2, 800), rng.normal(5, 2, 800)])
    t = np.repeat([1, 0], 800)
    est, _ = estimate("mean_difference", y, t, mean_difference, n_resamples=300, seed=11)

    assert est.ci_low < est.estimate < est.ci_high
    # SE of the difference = sqrt(2 * sd^2 / n) = sqrt(2*4/800) = 0.1
    expected_width = 2 * 1.96 * 0.1
    assert 0.6 * expected_width < (est.ci_high - est.ci_low) < 1.4 * expected_width
    assert est.excludes_null is True


def test_bootstrap_interval_includes_null_when_there_is_no_effect():
    """The complement: with no true difference, the interval must not exclude zero."""
    rng = np.random.default_rng(3)
    y = np.concatenate([rng.normal(5, 2, 800), rng.normal(5, 2, 800)])
    t = np.repeat([1, 0], 800)
    est, _ = estimate("mean_difference", y, t, mean_difference, n_resamples=300, seed=5)
    assert est.ci_low < 0.0 < est.ci_high
    assert est.excludes_null is False


def test_bootstrap_coverage_is_near_nominal():
    """Across many datasets with a known difference, ~95% of intervals should cover it.

    The metric most analyses omit, and the one this whole study exists to report.
    Measured at 600 trials: 0.953 at 200 resamples, 0.933 at 1,000, with mean
    interval widths of 1.319 and 1.351 against a theoretical 1.358 -- so the
    procedure is calibrated, not merely plausible.

    Bounds are 0.90-0.98: wide enough to absorb Monte Carlo noise at 200 trials
    (SE of a coverage estimate here is ~0.015), tight enough to fail an estimator
    that is genuinely over- or under-covering.
    """
    rng = np.random.default_rng(99)
    truth, covered, trials = 2.0, 0, 200
    widths = []
    for i in range(trials):
        y = np.concatenate([rng.normal(5 + truth, 3, 150), rng.normal(5, 3, 150)])
        t = np.repeat([1, 0], 150)
        lo, hi, _ = bootstrap_ci(y, t, mean_difference, n_resamples=200, seed=i)
        covered += lo <= truth <= hi
        widths.append(hi - lo)

    assert 0.90 <= covered / trials <= 0.98
    # sqrt(2 * 9 / 150) = 0.3464 -> 95% width 1.358
    assert 1.15 < float(np.mean(widths)) < 1.55


def test_matched_sample_counts_a_reused_control_once_per_use():
    y = np.array([10.0, 20.0, 1.0, 5.0, 99.0])
    t = np.array([1, 1, 0, 0, 0])
    weights = np.array([1.0, 1.0, 2.0, 0.0, 0.0])      # both treated matched to the same control
    ym, tm = matched_sample(y, t, weights)
    assert sorted(ym[tm == 1]) == [10.0, 20.0]
    assert sorted(ym[tm == 0]) == [1.0, 1.0]           # used twice; the unmatched 5 and 99 are out
    assert mean_difference(ym, tm) == pytest.approx(14.0)
    assert median_difference(ym, tm) == pytest.approx(14.0)
    assert ratio_of_means(ym, tm) == pytest.approx(15.0)


def test_matched_sample_refuses_fractional_weights():
    with pytest.raises(ValueError):
        matched_sample(np.array([1.0, 2.0]), np.array([1, 0]), np.array([1.0, 1.0 / 3.0]))
