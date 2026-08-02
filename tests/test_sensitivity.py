"""Tests for E-values. Spec section 8.4.

The E-value is a headline number and its formula is easy to get subtly wrong --
particularly the inversion for ratios below 1 and the CI-bound case, where an
interval spanning the null must give exactly 1 rather than some large reassuring
number. Values below are checked against VanderWeele & Ding (2017).
"""

from __future__ import annotations

import numpy as np
import pytest

from endogeneity.sensitivity import (
    approximate_rate_ratio_from_smd, benchmark_covariate_associations,
    e_value, e_value_ci_bound,
)


def test_no_effect_needs_no_confounding():
    """RR of exactly 1 means nothing to explain away."""
    assert e_value(1.0) == pytest.approx(1.0)


def test_known_values_from_the_paper():
    # E = RR + sqrt(RR * (RR - 1))
    assert e_value(2.0) == pytest.approx(2.0 + np.sqrt(2.0), rel=1e-9)
    assert e_value(3.0) == pytest.approx(3.0 + np.sqrt(6.0), rel=1e-9)
    assert e_value(1.25) == pytest.approx(1.25 + np.sqrt(1.25 * 0.25), rel=1e-9)


def test_symmetric_under_inversion():
    """A protective RR of 0.5 takes the same confounding to explain as 2.0."""
    assert e_value(0.5) == pytest.approx(e_value(2.0), rel=1e-9)
    assert e_value(0.25) == pytest.approx(e_value(4.0), rel=1e-9)


def test_stronger_effects_need_stronger_confounding():
    vals = [e_value(r) for r in (1.1, 1.5, 2.0, 4.0, 10.0)]
    assert all(a < b for a, b in zip(vals, vals[1:]))


def test_e_value_always_at_least_one():
    for rr in (0.01, 0.5, 1.0, 1.5, 50.0):
        assert e_value(rr) >= 1.0


def test_invalid_ratios_return_nan():
    assert np.isnan(e_value(0.0))
    assert np.isnan(e_value(-1.0))
    assert np.isnan(e_value(float("nan")))


# ------------------------------------------------------------- CI bound case
def test_interval_spanning_the_null_needs_no_confounding():
    """The important edge case: if the CI already includes 1, the answer is 1.

    Returning a large E-value here would be actively misleading -- it would
    suggest the result is robust when the data are compatible with no effect at
    all.
    """
    assert e_value_ci_bound(0.8, 1.4) == pytest.approx(1.0)
    assert e_value_ci_bound(1.0, 2.0) == pytest.approx(1.0)


def test_ci_bound_uses_the_end_closest_to_the_null():
    """For an interval entirely above 1, the LOWER bound is the honest one."""
    assert e_value_ci_bound(1.5, 3.0) == pytest.approx(e_value(1.5), rel=1e-9)
    # entirely below 1: the upper bound is closest to the null
    assert e_value_ci_bound(0.3, 0.7) == pytest.approx(e_value(0.7), rel=1e-9)


def test_ci_bound_is_never_above_the_point_estimate():
    """The bound's E-value is the more conservative of the two, always."""
    for lo, hi in [(1.2, 2.5), (1.8, 4.0), (2.0, 2.5)]:
        point = e_value((lo + hi) / 2)
        assert e_value_ci_bound(lo, hi) <= point + 1e-9


def test_ci_bound_handles_non_finite():
    assert np.isnan(e_value_ci_bound(float("nan"), 2.0))


# ---------------------------------------------------------------- benchmark
def test_smd_to_rate_ratio_is_monotone_and_anchored():
    assert approximate_rate_ratio_from_smd(0.0) == pytest.approx(1.0)
    assert (approximate_rate_ratio_from_smd(0.1)
            < approximate_rate_ratio_from_smd(0.5)
            < approximate_rate_ratio_from_smd(1.0))


def test_benchmark_identifies_the_strongest_covariate():
    """An E-value is only meaningful next to what a real confounder looks like."""
    out = benchmark_covariate_associations(
        {"weak": 0.05, "strong": 0.63, "middling": 0.28})
    assert out["strongest_covariate"] == "strong"
    assert out["strongest_approx_rr"] > out["per_covariate"]["middling"]["approx_rr"]


def test_benchmark_uses_absolute_value_of_smd():
    """A negative imbalance is just as much of a confounder as a positive one."""
    pos = benchmark_covariate_associations({"a": 0.4})["per_covariate"]["a"]
    neg = benchmark_covariate_associations({"a": -0.4})["per_covariate"]["a"]
    assert pos["approx_rr"] == pytest.approx(neg["approx_rr"])
