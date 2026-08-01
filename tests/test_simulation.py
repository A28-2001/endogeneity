"""Tests for the data generating process.

The trivial-case test is required by the spec (Phase 3) and is the most
important test in the project: if the naive estimate cannot recover a planted
effect when there is no confounding, the DGP is broken and every condition built
on it is meaningless. Everything else in the simulation would still produce
confident-looking numbers.
"""

from __future__ import annotations

import numpy as np
import pytest

from endogeneity.propensity import naive_att
from endogeneity.simulate import Condition, build_conditions, simulate


# --------------------------------------------------------------- trivial case
def test_trivial_case_naive_recovers_truth_without_confounding():
    """SPEC-REQUIRED. No confounding, known effect -> the naive estimate is right.

    Averaged over 60 replicates so the test measures the DGP rather than the
    luck of one draw. Tolerance 0.02 against a planted effect of 0.50.
    """
    truth = 0.50
    cond = Condition("trivial", true_effect=truth, confounding_strength=0.0)
    ests = [naive_att(d.outcome, d.treat)[0]
            for d in (simulate(cond, n=4000, seed=s) for s in range(60))]
    assert abs(float(np.mean(ests)) - truth) < 0.02


def test_naive_is_biased_when_confounding_is_present():
    """The complement: with confounding switched on, naive must be visibly wrong.

    Without this, the trivial-case test could pass on a DGP that simply never
    creates confounding at all.
    """
    truth = 0.50
    cond = Condition("confounded", true_effect=truth, confounding_strength=1.0)
    ests = [naive_att(d.outcome, d.treat)[0]
            for d in (simulate(cond, n=4000, seed=s) for s in range(40))]
    assert float(np.mean(ests)) - truth > 0.3    # substantially overstated


# ------------------------------------------------------------------- structure
def test_seed_is_reproducible():
    a = simulate(Condition("c", 0.3), n=500, seed=7)
    b = simulate(Condition("c", 0.3), n=500, seed=7)
    assert np.array_equal(a.outcome, b.outcome)
    assert np.array_equal(a.treat, b.treat)


def test_different_seeds_give_different_draws():
    a = simulate(Condition("c", 0.3), n=500, seed=1)
    b = simulate(Condition("c", 0.3), n=500, seed=2)
    assert not np.array_equal(a.outcome, b.outcome)


def test_hidden_trait_is_always_generated_but_never_handed_over():
    """The hidden/observed switch is the core of RQ2, so pin it explicitly."""
    for cond in build_conditions():
        d = simulate(cond, n=200, seed=0)
        assert d.hidden.shape == (200,)          # always generated
        assert d.x.shape[1] == 3                 # only x1..x3 ever exposed
        assert cond.matcher_sees_hidden() is False


def test_zero_effect_condition_plants_exactly_zero():
    conds = {c.name: c for c in build_conditions()}
    assert conds["zero_true_effect"].true_effect == 0.0
    assert conds["zero_effect_hidden_confounding"].true_effect == 0.0


def test_all_nine_registered_conditions_present():
    """Guards against a condition being quietly dropped from the study."""
    names = {c.name for c in build_conditions()}
    assert names == {
        "observed_confounding_only", "hidden_confounding_moderate",
        "hidden_confounding_strong", "nonlinear_assignment", "poor_overlap",
        "small_true_effect", "zero_true_effect",
        "zero_effect_hidden_confounding", "index_misassignment",
        "noisy_confounder_proxies",
    }


def test_noisier_proxies_track_the_confounder_less_well():
    """The added tenth condition must actually degrade the covariates."""
    clean = simulate(Condition("c", 0.3, proxy_noise=(0.2, 0.3)), n=5000, seed=0)
    noisy = simulate(Condition("n", 0.3, proxy_noise=(0.5, 1.0)), n=5000, seed=0)
    corr = lambda d: abs(np.corrcoef(d.x[:, 0], d.engagement)[0, 1])
    assert corr(noisy) < corr(clean)


# --------------------------------------------------- conditions behave as named
def test_poor_overlap_actually_produces_poor_overlap():
    """A condition named 'poor overlap' must really lack comparable controls."""
    good = simulate(Condition("g", 0.3, overlap="good"), n=4000, seed=3)
    poor = simulate(Condition("p", 0.3, overlap="poor"), n=4000, seed=3)

    def top_decile_treated_share(d):
        cut = np.quantile(d.engagement, 0.9)
        return d.treat[d.engagement >= cut].mean()

    assert top_decile_treated_share(poor) > 0.95
    assert top_decile_treated_share(poor) > top_decile_treated_share(good)


def test_hidden_confounding_strength_moves_the_bias():
    """Stronger hidden confounding must produce more naive bias, not just some."""
    truth = 0.3
    def mean_bias(h):
        c = Condition("h", truth, hidden_confounding_strength=h)
        return float(np.mean([naive_att(d.outcome, d.treat)[0] - truth
                              for d in (simulate(c, n=3000, seed=s) for s in range(30))]))
    assert mean_bias(1.0) > mean_bias(0.0)


def test_nonlinear_assignment_is_not_monotone_in_engagement():
    """If the 'nonlinear' condition were monotone, a logistic model would fit it."""
    d = simulate(Condition("nl", 0.3, assignment="nonlinear"), n=20000, seed=1)
    order = np.argsort(d.engagement)
    p = d.propensity[order]
    binned = p[: (p.size // 20) * 20].reshape(20, -1).mean(axis=1)
    diffs = np.diff(binned)
    assert (diffs > 0).any() and (diffs < 0).any()   # rises AND falls


def test_index_misassignment_distorts_only_controls():
    """Mirrors the real bug: treated index dates were real, only controls assigned."""
    cond = Condition("idx", 0.3, control_index_error=0.5)
    clean = simulate(Condition("idx", 0.3, control_index_error=0.0), n=3000, seed=5)
    dirty = simulate(cond, n=3000, seed=5)
    treated = clean.treat == 1
    assert np.allclose(clean.x[treated], dirty.x[treated])
    assert not np.allclose(clean.x[~treated], dirty.x[~treated])


def test_treated_share_is_usable_in_every_condition():
    """A condition with almost no treated or no control units cannot be estimated."""
    for cond in build_conditions():
        d = simulate(cond, n=3000, seed=11)
        share = d.treat.mean()
        assert 0.05 < share < 0.95, f"{cond.name} produced treated share {share:.3f}"
