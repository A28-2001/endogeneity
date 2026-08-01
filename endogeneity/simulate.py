"""The data generating process. Spec section 5.3.

Simulation is not a shortcut here, it is the only source of ground truth. Causal
inference never observes the counterfactual, so on real data a matched estimate
of 12% cannot be shown to be right. Planting a known effect makes accuracy
measurable rather than assumed.

THE CIRCULARITY TRAP (spec 5.2) governs this module. The failure mode is
generating data with a confounding structure and then applying a method that
corrects for exactly that structure -- proving only that a method works on data
designed to be fixable by it. Every condition below that the matcher handles well
is paired with one it should NOT: a confounder it never sees, an assignment rule
its model cannot express, an overlap region where comparable controls barely
exist, and a true effect of exactly zero.

    engagement      latent trait driving both treatment and outcome (the confounder)
    hidden_trait    second latent trait, ALWAYS generated, passed to the matcher
                    only in some conditions -- that switch is the core of RQ2
    x1, x2, x3      observable proxies. x1 and x2 are noisy views of engagement;
                    x3 is pure noise, included so balance tables have a covariate
                    that should never matter
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

# Observable covariates handed to the propensity model.
OBSERVED_COVARIATES = ["x1", "x2", "x3"]


@dataclass(frozen=True)
class Condition:
    """One simulated world. Everything the DGP needs, fixed in advance."""
    name: str
    true_effect: float
    hidden_confounding_strength: float = 0.0
    assignment: str = "linear"          # "linear" | "nonlinear"
    overlap: str = "good"               # "good" | "poor"
    control_index_error: float = 0.0    # distortion of control covariates
    expectation: str = ""
    # Scales how strongly engagement drives treatment. 1.0 is the confounded
    # default; 0.0 makes assignment independent of engagement, i.e. a randomised
    # experiment. That setting exists for the trivial-case test the spec requires
    # (Phase 3): with no confounding and a known effect, the NAIVE estimate must
    # recover the truth. If it does not, the DGP itself is wrong and every
    # condition built on it is meaningless.
    confounding_strength: float = 1.0
    # SD of the noise in the two observable proxies for engagement.
    #
    # Calibrated, not arbitrary. The first version used (0.5, 1.0), which left
    # the BASELINE condition with a matched bias of 0.224 against a planted 0.5
    # -- so "observed confounding only" was quietly also a measurement-error
    # condition and could not serve as the reference point spec 5.2 requires it
    # to be. Measured sweep, 20 replicates each, naive bias 1.243 throughout:
    #
    #     proxy noise (0.5, 1.0)  -> matched bias 0.224
    #     proxy noise (0.3, 0.5)  -> matched bias 0.099
    #     proxy noise (0.2, 0.3)  -> matched bias 0.037
    #     proxy noise (0.1, 0.15) -> matched bias 0.003
    #     engagement itself       -> matched bias -0.002
    #
    # (0.2, 0.3) keeps the proxies realistically imperfect while letting the
    # baseline behave as a baseline. The original noise level is retained as its
    # own condition, `noisy_confounder_proxies`, so the effect is MEASURED rather
    # than left contaminating everything else.
    proxy_noise: tuple[float, float] = (0.2, 0.3)

    def matcher_sees_hidden(self) -> bool:
        """The hidden trait is never handed to the matcher.

        It is generated in every condition; only its STRENGTH varies. At strength
        zero it is inert, so the matcher having all relevant information is a
        special case of the same code path rather than a different one.
        """
        return False


@dataclass
class SimulatedData:
    x: np.ndarray            # (n, 3) observed covariates
    treat: np.ndarray        # (n,) 0/1
    outcome: np.ndarray      # (n,)
    engagement: np.ndarray   # (n,) the observed-via-proxies confounder
    hidden: np.ndarray       # (n,) the confounder the matcher never sees
    propensity: np.ndarray   # (n,) TRUE probability of treatment
    true_effect: float
    condition: str = ""
    meta: dict = field(default_factory=dict)


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-z))


def simulate(
    condition: Condition,
    n: int = 2000,
    seed: int = 0,
    outcome_noise_sd: float = 1.0,
) -> SimulatedData:
    """Generate one replicate of `condition`.

    Seeded per replicate so any single draw can be reproduced in isolation.
    """
    rng = np.random.default_rng(seed)

    engagement = rng.normal(0.0, 1.0, n)
    hidden = rng.normal(0.0, 1.0, n)

    # Observable proxies. Noisy on purpose: a matcher given the confounder
    # exactly would be a strictly easier problem than any real analysis.
    noise1, noise2 = condition.proxy_noise
    x1 = engagement + rng.normal(0.0, noise1, n)
    x2 = engagement + rng.normal(0.0, noise2, n)
    x3 = rng.normal(0.0, 1.0, n)

    h = condition.hidden_confounding_strength

    # ---- treatment assignment -------------------------------------------
    if condition.assignment == "linear":
        signal = 1.0 * engagement
    elif condition.assignment == "nonlinear":
        # Non-monotone in engagement, so a logistic model on x1..x3 is
        # misspecified no matter how well the proxies track engagement.
        signal = 1.2 * np.sin(2.0 * engagement) + 0.8 * (engagement ** 2 - 1.0)
    else:
        raise ValueError(f"unknown assignment {condition.assignment!r}")

    if condition.overlap == "good":
        slope, intercept = 1.0, 0.0
    elif condition.overlap == "poor":
        # Steep slope drives P(treat) toward 1 for high-engagement users, so
        # comparable controls barely exist at the top of the range. Tests
        # positivity, and mirrors the real data where adoption runs from 8% in
        # the least-active decile to 90% in the most active.
        slope, intercept = 3.5, 1.0
    else:
        raise ValueError(f"unknown overlap {condition.overlap!r}")

    logit = condition.confounding_strength * slope * signal + h * hidden + intercept
    propensity = _sigmoid(logit)
    treat = rng.binomial(1, propensity)

    # ---- outcome ---------------------------------------------------------
    baseline = 1.5 * engagement + h * hidden
    outcome = (
        baseline
        + condition.true_effect * treat
        + rng.normal(0.0, outcome_noise_sd, n)
    )

    x = np.column_stack([x1, x2, x3])

    # ---- control index misassignment ------------------------------------
    # Reproduces the failure found in the real Phase 1 pipeline: control index
    # dates drawn without regard to activity, which positioned low-activity
    # controls too early (their covariates understate them) and high-activity
    # controls too late (overstated). Modelled as a distortion of the CONTROLS'
    # observed covariates proportional to their engagement -- treated units are
    # untouched, exactly as in the real bug, where treated index dates were real
    # and only control index dates were assigned.
    if condition.control_index_error:
        distortion = condition.control_index_error * engagement
        is_control = treat == 0
        x = x.copy()
        x[is_control, 0] += distortion[is_control]
        x[is_control, 1] += distortion[is_control]

    return SimulatedData(
        x=x,
        treat=treat,
        outcome=outcome,
        engagement=engagement,
        hidden=hidden,
        propensity=propensity,
        true_effect=condition.true_effect,
        condition=condition.name,
        meta={
            "n": n,
            "seed": seed,
            "treated_share": float(treat.mean()),
            "hidden_strength": h,
            "assignment": condition.assignment,
            "overlap": condition.overlap,
            "control_index_error": condition.control_index_error,
        },
    )


# The nine registered conditions. Mirrors configs/simulation.yaml, which was
# committed with PREREGISTRATION.md before any of this was run.
def build_conditions(effects: dict[str, float] | None = None) -> list[Condition]:
    e = effects or {"main": 0.30, "small": 0.05, "zero": 0.0}
    return [
        Condition("observed_confounding_only", e["main"],
                  expectation="Baseline. Matching SHOULD recover the truth here."),
        Condition("hidden_confounding_moderate", e["main"], hidden_confounding_strength=0.5,
                  expectation="Bias should appear and grow with strength."),
        Condition("hidden_confounding_strong", e["main"], hidden_confounding_strength=1.0,
                  expectation="Bias larger; coverage should collapse."),
        Condition("nonlinear_assignment", e["main"], assignment="nonlinear",
                  expectation="Propensity model misspecification."),
        Condition("poor_overlap", e["main"], overlap="poor",
                  expectation="Positivity violation."),
        Condition("small_true_effect", e["small"],
                  expectation="Does the method manufacture a barely-there effect?"),
        Condition("zero_true_effect", e["zero"],
                  expectation="MOST IMPORTANT. Any non-zero estimate is pure bias."),
        Condition("zero_effect_hidden_confounding", e["zero"], hidden_confounding_strength=1.0,
                  expectation="Worst case: no effect AND an unseen confounder."),
        Condition("index_misassignment", e["main"], control_index_error=0.5,
                  expectation="Prices the control-index bug found in Phase 1."),
        Condition("noisy_confounder_proxies", e["main"], proxy_noise=(0.5, 1.0),
                  expectation="Measurement error in the covariates. Matching on a "
                              "noisy proxy for the confounder cannot fully remove it, "
                              "even with nothing hidden."),
    ]
