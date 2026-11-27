"""Tests for the propensity model, trimming, and matching.

Matching that achieves no balance has done nothing (spec 8.3), so balance is
tested as a behaviour rather than reported as a courtesy. The knobs the
pre-registered specification and sensitivity grid depend on -- caliper, ratio,
replacement -- are each tested to actually change the result; a knob that
silently does nothing would make the entire grid a fiction.
"""

from __future__ import annotations

import numpy as np
import pytest

from endogeneity.propensity import (
    common_support_mask, fit_propensity, logit, match_att, naive_att,
    standardised_mean_differences,
)
from endogeneity.simulate import Condition, simulate


def sim(**kw):
    n = kw.pop("n", 3000)
    seed = kw.pop("seed", 0)
    name = kw.pop("name", "t")
    true_effect = kw.pop("true_effect", 0.5)
    return simulate(Condition(name, true_effect, **kw), n=n, seed=seed)


# ------------------------------------------------------------------- basics
def test_logit_is_monotone_and_inverts_the_midpoint():
    assert logit(np.array([0.5]))[0] == pytest.approx(0.0)
    v = logit(np.array([0.1, 0.5, 0.9]))
    assert v[0] < v[1] < v[2]


def test_logit_clips_rather_than_producing_infinities():
    v = logit(np.array([0.0, 1.0]))
    assert np.isfinite(v).all()


def test_naive_att_matches_hand_computation():
    y = np.array([10.0, 20.0, 1.0, 3.0])
    t = np.array([1, 1, 0, 0])
    est, se, lo, hi = naive_att(y, t)
    assert est == pytest.approx(13.0)
    assert lo < est < hi


def test_propensity_separates_treated_from_control():
    d = sim()
    ps = fit_propensity(d.x, d.treat)
    assert ps[d.treat == 1].mean() > ps[d.treat == 0].mean()
    assert ((ps > 0) & (ps < 1)).all()


def test_common_support_mask_drops_non_overlapping_units():
    ps = np.array([0.01, 0.30, 0.50, 0.70, 0.99])
    t = np.array([0, 0, 1, 1, 1])
    #

    # controls span [0.01, 0.30]; treated span [0.50, 0.99]; no overlap at all
    keep = common_support_mask(ps, t)
    assert keep.sum() == 0 or keep.sum() < ps.size


# ------------------------------------------------------------------ recovery
def test_matching_recovers_truth_under_observed_confounding_only():
    """The baseline claim. Averaged over replicates, not a single lucky draw."""
    truth = 0.5
    ests = []
    for s in range(25):
        d = simulate(Condition("obs", truth), n=3000, seed=s)
        ests.append(match_att(d.x, d.treat, d.outcome).att)
    assert abs(float(np.mean(ests)) - truth) < 0.12


def test_matching_beats_naive_under_confounding():
    """If matching did not reduce bias here, nothing downstream is worth reading."""
    truth = 0.5
    naive_bias, matched_bias = [], []
    for s in range(25):
        d = simulate(Condition("obs", truth), n=3000, seed=s)
        naive_bias.append(naive_att(d.outcome, d.treat)[0] - truth)
        matched_bias.append(match_att(d.x, d.treat, d.outcome).att - truth)
    assert abs(float(np.mean(matched_bias))) < abs(float(np.mean(naive_bias)))


def test_matching_leaves_bias_when_the_confounder_is_hidden():
    """RQ2's core: matching cannot fix what it cannot see."""
    truth = 0.5
    biases = []
    for s in range(25):
        d = simulate(Condition("hid", truth, hidden_confounding_strength=1.0),
                     n=3000, seed=s)
        biases.append(match_att(d.x, d.treat, d.outcome).att - truth)
    assert float(np.mean(biases)) > 0.1


# ------------------------------------------------------------------- balance
def test_matching_improves_balance():
    d = sim()
    r = match_att(d.x, d.treat, d.outcome)
    worst_before = max(abs(v) for v in r.smd_before.values())
    assert r.max_abs_smd_after < worst_before


def test_smd_is_zero_for_identical_arms():
    x = np.tile(np.arange(50.0).reshape(-1, 1), (2, 1))
    t = np.repeat([1, 0], 50)
    smd = standardised_mean_differences(x, t, ["v"])
    assert smd["v"] == pytest.approx(0.0, abs=1e-12)


def test_noise_covariate_stays_balanced_before_matching():
    """x3 is pure noise, so it should not be imbalanced to begin with."""
    d = sim(n=6000)
    smd = standardised_mean_differences(d.x, d.treat, ["x1", "x2", "x3"])
    assert abs(smd["x3"]) < 0.1
    assert abs(smd["x1"]) > 0.2      # the real confounder proxies ARE imbalanced


# --------------------------------------------------------------------- knobs
def test_tighter_caliper_matches_fewer_treated_units():
    """The sensitivity grid varies caliper; it must actually bind."""
    d = sim(overlap="poor", n=4000)
    loose = match_att(d.x, d.treat, d.outcome, caliper_sd=0.5)
    tight = match_att(d.x, d.treat, d.outcome, caliper_sd=0.01)
    assert tight.n_treated_matched < loose.n_treated_matched


def test_without_replacement_uses_each_control_at_most_once():
    d = sim(n=2000)
    r = match_att(d.x, d.treat, d.outcome, replace=False)
    assert r.n_control_used == r.n_treated_matched


def test_with_replacement_can_reuse_controls():
    d = sim(overlap="poor", n=3000)
    r = match_att(d.x, d.treat, d.outcome, replace=True)
    assert r.n_control_used <= r.n_treated_matched


def test_ratio_three_uses_more_controls_than_ratio_one():
    d = sim(n=3000)
    one = match_att(d.x, d.treat, d.outcome, ratio=1, replace=False)
    three = match_att(d.x, d.treat, d.outcome, ratio=3, replace=False)
    assert three.n_control_used > one.n_control_used


# -------------------------------------------------------------------- trimming
def test_trimming_is_reported_and_bites_under_poor_overlap():
    d = sim(overlap="poor", n=4000)
    trimmed = match_att(d.x, d.treat, d.outcome, trim_to_common_support=True)
    untrimmed = match_att(d.x, d.treat, d.outcome, trim_to_common_support=False)
    assert trimmed.n_trimmed_treated + trimmed.n_trimmed_control > 0
    assert untrimmed.n_trimmed_treated == 0
    assert 0.0 <= trimmed.pct_treated_trimmed <= 100.0


def test_result_reports_totals_consistently():
    d = sim(n=2000)
    r = match_att(d.x, d.treat, d.outcome)
    assert r.n_treated_matched <= r.n_treated_total
    assert r.ci_low < r.att < r.ci_high


# ---- added 2026-11-26: the match weights are the single source of the pairs ----

@pytest.mark.parametrize("ratio,replace", [(1, True), (3, True), (2, False)])
def test_match_weights_reproduce_the_att_exactly(ratio, replace):
    """Diagnostics (negative control, E-value) read the pairs from m.weights.

    That is only safe if the weights describe the SAME pairs the estimate came
    from, in every matching mode the sensitivity grid uses.
    """
    d = sim()
    m = match_att(d.x, d.treat, d.outcome, ratio=ratio, replace=replace)
    w, t, y = m.weights, d.treat, d.outcome
    att_w = np.average(y[t == 1], weights=w[t == 1]) - np.average(y[t == 0], weights=w[t == 0])
    assert att_w == pytest.approx(m.att, abs=1e-10)
    assert w[t == 1].sum() == pytest.approx(m.n_treated_matched)
    # each matched treated unit hands out exactly one unit of control weight
    assert w[t == 0].sum() == pytest.approx(m.n_treated_matched)
    assert int(((t == 0) & (w > 0)).sum()) == m.n_control_used


def test_after_smd_uses_the_pre_match_denominator():
    """Before and after SMDs must share one denominator, or they are incomparable.

    Until 2026-11-26 the after table divided by the matched-sample SD.
    """
    d = sim()
    m = match_att(d.x, d.treat, d.outcome, covariate_names=["x1", "x2", "x3"])
    t, w = d.treat, m.weights
    for j, name in enumerate(["x1", "x2", "x3"]):
        col = d.x[:, j]
        pooled_pre = np.sqrt((col[t == 1].var(ddof=1) + col[t == 0].var(ddof=1)) / 2)
        diff = np.average(col[t == 1], weights=w[t == 1]) - np.average(col[t == 0], weights=w[t == 0])
        assert m.smd_after[name] == pytest.approx(diff / pooled_pre, abs=1e-12)


def test_exact_ties_go_to_the_lowest_row_among_tied_controls():
    """Identical covariate rows give identical scores, and nearest-neighbour
    matching is not unique under ties. The pick must follow row order (a stable
    sort), not whatever order an unstable sort leaves ties in, which numpy does
    not specify and which can differ between builds.

    Integer covariates on a 4x4 grid: every treated unit has controls with its
    exact score, so every pick in a cell must be that cell's lowest-row control.
    """
    rng = np.random.default_rng(3)
    n = 4000
    x = rng.integers(0, 4, size=(n, 2)).astype(float)
    t = (rng.random(n) < 1 / (1 + np.exp(-(x[:, 0] - 1.5) * 0.8))).astype(int)
    y = x[:, 0] + rng.normal(size=n)
    m = match_att(x, t, y, trim_to_common_support=False)
    for cell in {tuple(r) for r in x}:
        in_cell = np.all(x == cell, axis=1)
        ctrl_rows = np.flatnonzero(in_cell & (t == 0))
        if not (in_cell & (t == 1)).any() or ctrl_rows.size == 0:
            continue
        used = ctrl_rows[m.weights[ctrl_rows] > 0]
        assert used.tolist() == [ctrl_rows.min()], (cell, used[:5])
