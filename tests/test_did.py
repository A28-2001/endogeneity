"""Tests for the event study and the parallel-trends decision rule.

The parallel-trends test produces a verdict that decides whether a DiD estimate
is reported at all, so it is checked in BOTH directions: it must fire on data
with a planted pre-trend, and it must NOT fire on data without one. A test that
only ever rejects is as useless as one that never does.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from endogeneity.did import PRE_PERIODS, REFERENCE_PERIOD, event_study


def make_panel(n_treated=300, n_control=300, effect=0.0, pretrend=0.0,
               seed=0, periods=(-4, -3, -2, -1, 0, 1, 2)) -> pd.DataFrame:
    """Balanced panel. `pretrend` tilts treated activity BEFORE treatment."""
    rng = np.random.default_rng(seed)
    rows = []
    for uid in range(n_treated + n_control):
        treated = uid < n_treated
        base = rng.normal(10, 2)
        for k in periods:
            mu = base
            if treated and pretrend:
                mu += pretrend * k          # a slope only treated units have
            if treated and k >= 0:
                mu += effect
            rows.append({"user_id": uid, "is_treated": treated, "k": k,
                         "n_events": mu + rng.normal(0, 1)})
    return pd.DataFrame(rows)


def test_reference_period_beta_is_exactly_zero():
    es = event_study(make_panel(seed=1), n_boot=40)
    assert es.betas[REFERENCE_PERIOD] == pytest.approx(0.0, abs=1e-9)


def test_no_pretrend_is_not_rejected():
    """Parallel data must NOT trip the rule -- otherwise it always rejects."""
    es = event_study(make_panel(effect=3.0, pretrend=0.0, seed=2), n_boot=200)
    assert es.pretrend_p > 0.05
    assert es.parallel_trends_violated is False


def test_planted_pretrend_is_detected():
    """The complement: a real pre-trend must be caught."""
    es = event_study(make_panel(effect=3.0, pretrend=1.5, seed=3), n_boot=200)
    assert es.pretrend_p < 0.05
    assert es.parallel_trends_violated is True


def test_recovers_a_planted_effect_when_trends_are_parallel():
    es = event_study(make_panel(effect=4.0, pretrend=0.0, seed=4), n_boot=200)
    assert es.did_estimate == pytest.approx(4.0, abs=0.6)
    assert es.did_ci_low < 4.0 < es.did_ci_high


def test_no_effect_gives_an_interval_containing_zero():
    es = event_study(make_panel(effect=0.0, pretrend=0.0, seed=5), n_boot=200)
    assert es.did_ci_low < 0.0 < es.did_ci_high


def test_pre_period_betas_are_near_zero_without_a_pretrend():
    es = event_study(make_panel(effect=3.0, pretrend=0.0, seed=6), n_boot=100)
    for k in PRE_PERIODS:
        assert abs(es.betas[k]) < 1.0


def test_arm_counts_are_reported_correctly():
    es = event_study(make_panel(n_treated=120, n_control=250, seed=7), n_boot=30)
    assert es.n_treated == 120
    assert es.n_control == 250
    assert es.n_users == 370


def test_bootstrap_is_reproducible():
    a = event_study(make_panel(seed=8), n_boot=50, seed=99)
    b = event_study(make_panel(seed=8), n_boot=50, seed=99)
    assert a.did_ci_low == pytest.approx(b.did_ci_low)
    assert a.pretrend_p == pytest.approx(b.pretrend_p)


def test_a_spike_at_the_reference_period_trips_the_rule():
    """The real-data failure mode, reproduced.

    MovieLens users are inactive for months, then rate a hundred films at once.
    The index date lands inside that burst, so the reference period is a spike
    rather than a baseline -- and treated units spike harder. This is not a
    'trend' in any DiD sense, and the rule must reject it.
    """
    panel = make_panel(effect=0.0, pretrend=0.0, seed=10)
    spike = (panel.k == REFERENCE_PERIOD) & panel.is_treated
    panel.loc[spike, "n_events"] += 80.0
    es = event_study(panel, n_boot=200)
    assert es.parallel_trends_violated is True
    for k in PRE_PERIODS:
        assert es.betas[k] < -50    # every pre-period sits far below the spike
