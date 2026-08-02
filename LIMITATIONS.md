# Limitations

Everything here is a reason to trust the result less. Naming your own weaknesses
is more credible than omitting them, and several of these are load-bearing —
§1 and §2 in particular should change how the headline number is read.

Ordered by how much they should affect your reading, not by how comfortable they
are to state.

---

## 1. The matched estimate is not a clean causal effect

**Three independent diagnostics say the arms remain different in pre-treatment
ways the covariates never captured.**

| Diagnostic | Finding |
|---|---|
| Negative control | Pre-treatment activity outside the covariate window: treated 23.6 vs matched control 7.6 — **3.10×**, SMD **0.234** |
| Placebo test | **11.32** [7.35, 15.28] units of effect where zero is structurally required |
| Event study | Treated **3–7× more active** in periods that are *entirely* pre-treatment |

Every covariate the propensity model was given is balanced below 0.07 after
matching. One it was **not** given sits at 0.234. A balance table can only
certify what it was handed, and here it is reassuring about the wrong thing.

The mechanism: a 30-day covariate window measures **one burst of activity, not
sustained engagement**. A heavy sustained rater and a casual user having an
unusual month are indistinguishable to the matcher and have completely different
futures. Lengthening the window to a year does **not** close the gap (still ~6×).

**How to read the headline.** The effect is positive and materially smaller than
the naive 109.36. The matched 99.08 is an **upper bound** on the causal effect,
not an estimate of it. The residual confounding is of unknown but non-trivial
size, and the placebo's 11.32 is a floor on how much of the estimate is artefact.

## 2. The E-value is more reassuring than the situation warrants

E-values are 5.02 (point) and 4.42 (confidence bound), against a strongest
observed covariate association of ~1.78. Read naively, that says an unmeasured
confounder would need to be implausibly strong to explain the result away.

**But the E-value answers a narrower question than it appears to.** It asks what a
*single* unmeasured confounder would need to look like. §1 documents residual
imbalance that is already present and measurable — implied RR ≈ 1.24 on the same
scale — and there is no reason to think it acts alone. The E-value should be read
as "no single hidden variable of ordinary strength explains this away", not as
"this survives the confounding we know about".

## 3. Difference-in-differences was not estimable

Parallel trends is violated decisively (χ²(3) = 710.77, p < 0.00001), so the
pre-registered rule fired and no DiD estimate is reported as causal.

The reason is structural rather than a modelling choice: both arms are
essentially inactive except in the two periods around the index date. Users
appear, rate ~100 films in two months, and leave. DiD assumes a stable baseline
that treatment perturbs; here the baseline is ≈0 and the index sits at the peak of
a one-off burst. **No choice of reference period or cohort rescues this.**

Consequence: the study has **one** usable estimator on the real data, not two.
The cross-check that would have caught a matching-specific error does not exist.
For the record, the mechanical DiD value is **−19.55** — the opposite sign to the
matched estimate — which is itself a warning against over-trusting either.

## 4. The placebo test is a qualified pass, not a clean one

It clears the numeric threshold fixed in advance (11.4% of the real estimate
against a 15% bar), so it is recorded as a pass. It fails the *spirit* of the
test, which asks for an effect "near zero":

- the interval **excludes zero**
- the sample collapses to **846 users — 1.7%** of the analysis population
- matching does **not** achieve balance on it (max SMD 0.1344)

A stricter pre-registered threshold would have failed it. The threshold was fixed
before the test ran, which is the only reason this is a pass rather than a
judgement call made after seeing the number.

## 5. This is a reframe, and it is not feature adoption

Rating a documentary is **genre exploration by an existing user**. Nobody was
shown a prompt, there was no launch, no onboarding.

- MovieLens raters are a **self-selected population** who volunteer film ratings.
  They are not typical product users.
- The treatment is partly a **by-product of volume**: adoption runs from 8.3% in
  the least-active decile to 89.9% in the most active, so "ever rated a
  documentary" is substantially "rated a lot of things".
- One platform, one genre, one decade.

What transfers to feature adoption is the **confounding structure** — an optional
action, chosen disproportionately by the already-engaged, followed by an outcome
that engagement also drives. **The effect size does not transfer** and should not
be read as an estimate of what any feature does to retention.

## 6. The analysis population is a filtered slice

| Stage | Users |
|---|---:|
| MovieLens 32M | 200,948 |
| Eligible (full windows, pre-index history, study period) | 54,147 |
| **Analysis table after the 50,000 cap** | **49,917** |

**24.8% of all MovieLens users; 92.2% of eligible ones.** The cap is a tractability
choice (§4.3), and the eligibility rules are design requirements, but the result
describes this slice and not the platform.

The study period is **index dates from 2016-01-01**, chosen because adoption
varied enormously across the full 28-year span (19.5% in 1996, 54.4% in 2005,
31–38% from 2016). **MovieLens 32M ends 2023-10-12**, so the realised window is
2016-01 → 2023-07 once the outcome window is allowed for. It is not a decade to
the present day.

## 7. Common support did not bite, contrary to expectation

The pre-registration anticipated heavy trimming from the positivity problem.
Only **0.18%** of treated units were trimmed.

This is recorded as a limitation rather than a success because it is *surprising*,
and surprising diagnostics deserve suspicion. With seven covariates the propensity
model separates the arms well enough that almost every treated unit finds a match
inside the caliper — but §1 shows those matches are not as comparable as the
scores suggest. **A trimming rate this low may indicate the propensity model is
not capturing the dimension along which the arms actually differ**, rather than
indicating good overlap.

## 8. The estimand is a choice, and the primary sits high in its range

The outcome is severely right-skewed: the top 1% of users hold ~15% of all
outcome mass. The primary estimand is therefore the **winsorized** mean difference
at the pooled 99th percentile — a pre-registered choice, but a choice.

The pre-registered primary (**99.08**) sits near the **top** of its family's range;
the 72-specification grid spans [90.20, 99.76] with a **median of 93.64**.
Reporting the primary alone flatters the result by roughly 5 points. The
defensible summary is the range, not the point.

## 9. Matching is not unique under ties

About 0.8% of control propensity scores are exact ties, so ~0.2% of treated units
have several equally-nearest controls with different outcomes. Two correct
implementations returned valid matches and differed by **0.047** on 116 purely in
how they broke ties.

Small, but it means "the" matched estimate has an implementation-dependent
component. Tie-breaking is now deterministic; it is not canonical.

## 10. Simulation conditions are chosen, not exhaustive

Ten conditions, 500 replicates each. They cover hidden confounding at two
strengths, non-linear assignment, poor overlap, small and zero true effects,
noisy proxies, and index misassignment. **Other failure modes exist and are not
tested** — time-varying confounding, interference between units, effect
heterogeneity, and outcome measurement error among them.

The DGP is also *simple*: three observed covariates, one hidden trait, additive
effects, Gaussian noise. Real data is not this tidy. The simulation establishes
that the method fails in these specific ways, not that these are the only ways.

## 11. Simulation intervals rely on a chosen standard error

Coverage is the study's headline metric, and it depends on how the interval is
built. The naive matched-pair SE understated the true spread by **1.16×–3.07×**
because matching with replacement reuses controls. A cluster-robust SE on the
matched control brought the ratio to 0.78–1.29.

That is calibrated, not exact — the strong-confounding conditions run slightly
*conservative* (0.78). Coverage numbers are therefore accurate to roughly a few
percentage points, not to the third decimal.

## 12. What the whole design cannot do

Observational methods estimate association under assumptions. They do not prove
causation. Everything here rests on the assumption that treatment is as good as
random **given the measured covariates**, and §1 demonstrates directly that this
assumption is false in this dataset.

The honest summary of the applied half:

> Watching a first documentary is associated with substantially more subsequent
> rating activity. Correction for observed selection removes about 9% of that
> association. Diagnostics show meaningful selection remains uncorrected, so the
> true causal effect is smaller than the corrected estimate by an amount this
> design cannot measure.

The methodological half — where the truth is planted and therefore knowable —
does not carry these caveats, and is where the study's confident claims live.

---

## Engineering limitations

- **`dagster dev` startup depends on `dagster-webserver`**, which was missing from
  the original stack and is now pinned. A fresh environment must install from
  `requirements.txt`, not from the phase-0 package list in the spec.
- **The failure sensor needs `monitor_all_code_locations=True`**; the default of
  off silently filtered out every failure. Pinned by a test, because the symptom
  of a regression is silence.
- **Idempotency is verified on numbers, not literally byte-for-byte.** Parquet is
  compared byte-for-byte; JSON has `generated_at` and `elapsed_seconds` stripped
  first. Figures are excluded — PNG encoders embed non-deterministic bytes.
- **The Polars → dbt seam has no schema contract.** `parquet_is_not_stale` guards
  it by timestamp, which catches a forgotten rebuild but would not catch a
  renamed column until dbt failed at runtime.
- **`match_att` has two code paths.** With replacement is vectorised and verified
  against an exhaustive scan; without replacement is order-dependent by nature and
  keeps its loop, so it is slower and used only by the sensitivity grid.
