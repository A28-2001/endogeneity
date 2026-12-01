# Limitations

Everything here is a reason to trust the result less. Naming your own weaknesses
is more credible than omitting them, and several of these are load-bearing: §1,
§2, §3 and §10 in particular should change how the headline number is read.

Ordered by how much they should affect your reading, not by how comfortable they
are to state. Corrections from 2026-11-26 and 2026-11-30 are marked as such and logged
in [PREREGISTRATION.md §14](PREREGISTRATION.md).

---

## 1. The matched estimate is not a clean causal effect

**Two diagnostics on the matched design say the arms still differ in ways the
covariates never captured. The third row is for the arms before matching.**

| Diagnostic | Finding |
|---|---|
| Negative control | Pre-treatment activity outside the covariate window: treated 23.6 vs matched control 8.3, **2.85×**, SMD **0.237**. Not pre-registered, added in the commit that first reported the estimate |
| Placebo test | **12.91** [9.36, 16.46] units of effect on a fake date, where the true effect is zero |
| Event study, unmatched arms | Treated users **2.7× to 7.2× as active** as controls in each of the four 30-day periods before treatment (2016 cohort) |

Six of the seven covariates the propensity model was given are balanced at 0.049
or below after matching. **The seventh, `tenure_at_index_days`, ends at |SMD| 0.1124,
just over the registered limit of 0.1**: treated users had been on the site 103 days
on average when they adopted, their matches 145. One variable the model was **not**
given sits at 0.237. A balance table can only certify what it was handed.

The likely mechanism: a 30-day covariate window measures **one burst of activity,
not sustained engagement**. A heavy sustained rater and a casual user having an
unusual month look the same to the matcher and have very different futures. A
365-day window shrinks the measured gap: the negative control ends at 0.112, which
still just misses 0.1. **One of the four structural specifications passes both checks**: an
unconditional control index with a 365-day window (covariates 0.0957, negative
control 0.086), at 96.29. It is not a way out. Its index rule is the one this
study rejected as mis-specified, and with a 365-day window the negative control can only
see activity more than a year old.

**How to read the headline.** The matched estimate, 97.26, is smaller than the naive
109.36. Both diagnostics on the matched design point the same way (the treated group was
more active before treatment than its matches), so it is best read as an **upper bound** on the
causal effect, not an estimate of it. This data cannot say how far below 97.26 the
true effect is, or guarantee that it is above zero. The placebo shows that selection
alone produces a positive "effect" in this design; it cannot say how much of the
97.26 is selection.

## 2. The E-value is more reassuring than the situation warrants

E-values are 4.96 (point) and 4.60 (confidence bound). They treat the
ratio of matched means (2.76) as a risk ratio, which is an approximation for a
count outcome. For scale, the strongest observed covariate's association with
**adoption** converts to about RR 1.78 (`pre_event_count`, via the
exp(0.91 × SMD) approximation). That benchmark measures the link to adoption only,
not to the outcome, so it is a rough yardstick, not a like-for-like comparison.

**The E-value answers a narrower question than it appears to.** It asks how strong
a *single* unmeasured confounder would need to be to explain the whole estimate
away. §1 documents residual imbalance that is already measurable, implied RR ≈
1.24 on the same approximate scale, and there is no reason to think it acts
alone. Read the E-value as "no single hidden variable of ordinary strength explains
all of this away", not as "this survives the confounding we know about".

## 3. Difference-in-differences was not estimable

Parallel trends is violated decisively (χ²(3) = 760.37, p < 0.00001), so the
pre-registered rule fired and no DiD estimate is reported as causal.

The reason is structural rather than a modelling choice. Activity is concentrated
in the two 30-day periods around the index date: in the 2016 cohort, treated
users average 99 ratings in the month before it and 162 in the month
containing it, against under 3 a month earlier and under 7
a month after. DiD assumes a stable baseline that treatment perturbs. Here the jump
into the burst happens *inside* the pre-period, and is far larger for the treated
arm, so no choice of reference period makes the pre-trends parallel.

Consequence: the study has **one** usable estimator on the real data, not two. The
cross-check that would have caught a matching-specific error does not exist. For
the record, the mechanical DiD value is **-19.51**, the opposite sign to the
matched estimate, which is itself a warning against over-trusting either.

## 4. The placebo test does not pass cleanly (corrected 2026-11-26)

The spec asks for a placebo effect "near zero". The result is **12.91**
[9.36, 16.46], and:

- the interval **excludes zero**
- the sample collapses to **846 users, 1.7%** of the analysis population
- it is **13.3%** of the real estimate

The script checks the estimate against a 15% tolerance, and **that tolerance is not
pre-registered**. PREREGISTRATION.md contains no placebo rule, and the constant was
added in the same commit that first reported the result, so the history cannot show
it came first. An earlier version of this file called the bar "fixed in advance"
and the result a "qualified pass"; both overstated it. The verdict is now computed,
and PASS requires all three: within tolerance, an interval that includes zero, and a
balanced match. The result is **WARN**, because of the interval. (The match on this
sample is balanced, max |SMD| 0.0868. Before the propensity model was solved fully it was
not, at 0.1344.)

What the result is consistent with: the residual selection in §1. People who will
adopt were already rating more before they adopted, and that shows up as an
"effect" before any treatment existed.

## 5. The registered interval has no theoretical guarantee (revised 2026-11-30)

The pre-registration specifies a bootstrap that resamples treated units and re-runs
the full match each time. Until 2026-11-26 the code resampled the controls as well,
which is not what was registered. It now follows the registration; the earlier
interval, [92.49, 101.16], is kept in §14.

**The lopsidedness this section used to report was a sign of something else.** Until
2026-11-30 it said that 82% of the 1,000 replicates fell below the published 99.09. The
replicates have hardly moved since (mean 97.41 then, 97.14 now). What was off was the
estimate they were compared with: the propensity model had stopped early, the match is
sensitive to that (§10), and the estimate came out high. 52% of the replicates fall
below 97.26, and 44% to 62% below the other fully solved fits. It had been
written down here on 2026-11-26 as a limitation instead of being traced.

Two problems remain with the registered interval, **[93.46, 100.56]**:

- **It has no theoretical guarantee.** The standard bootstrap is not valid for
  nearest-neighbour matching (Abadie and Imbens, 2008), and holding the control pool fixed
  leaves control-sampling variability out.
- **The same bootstrap is lopsided for two of the registered secondaries.** 71%
  of the replicates fall below the ratio of means (replicate mean 2.98), and
  69% fall above the difference in medians (mean 42.0). For the uncapped
  difference it is 62% below.

The cluster-robust interval, **[93.23, 101.29]**, is the one the simulation
actually tested (coverage 0.910 under observed confounding). Both are reported
wherever the estimate appears, and neither replaces the other. They differ by
0.2 points at the lower end and 0.7 at the upper.

## 6. This is a reframe, and it is not feature adoption

Rating a documentary is **genre exploration by an existing user**. Nobody was shown
a prompt; there was no launch and no onboarding.

- MovieLens raters are a **self-selected population** who volunteer film ratings.
  They are not typical product users.
- The treatment is partly a **by-product of volume**: adoption runs from 8.3% in the
  least-active decile to 89.9% in the most active, so "ever rated a documentary" is
  substantially "rated a lot of things".
- One platform, one genre, one decade.

What transfers to feature adoption is the **confounding structure**: an optional
action, chosen disproportionately by the already-engaged, followed by an outcome
that engagement also drives. **The effect size does not transfer** and should not be
read as an estimate of what any feature does to retention.

## 7. The analysis population is a filtered slice

| Stage | Users |
|---|---:|
| MovieLens 32M | 200,948 |
| Eligible (full windows, pre-index history, study period) | 54,147 |
| **Analysis table after the 50,000 cap** | **49,917** |

**24.8% of all MovieLens users; 92.2% of eligible ones.** The cap is a tractability
choice (Phase 0, decision 2.4), and the eligibility rules are design requirements,
but the result describes this slice and not the platform.

The study period is **index dates from 2016-01-01**, chosen because adoption varied
enormously across the full 28-year span (19.5% in 1996, 54.4% in 2005, 31% to 38%
from 2016). **MovieLens 32M ends 2023-10-12**, so the realised window is 2016-01 to
2023-07 once the outcome window is allowed for. It is not a decade to the present
day.

## 8. Common support did not bite, contrary to expectation

The pre-registration anticipated heavy trimming from the positivity problem. Only
**0.18%** of treated units were trimmed.

This is recorded as a limitation rather than a success because it is *surprising*,
and surprising diagnostics deserve suspicion. The estimated scores of the two arms
overlap, so almost every treated unit finds a control with a similar score
inside the caliper. At the top of the range the overlap is thin: few controls score that
high, and the same ones are matched several times
([chart](results/figures/propensity_overlap.png)). And §1 shows those matches are not as
comparable as the scores suggest. **A trimming rate this low may mean the propensity model
is not capturing the dimension along which the arms actually differ**, rather than that the
arms genuinely overlap.

## 9. The estimand is a choice, and the primary sits high in its range

The outcome is severely right-skewed: the top 1% of users hold about 15% of all
outcome mass. The primary estimand is therefore the **winsorized** mean difference
at the pooled 99th percentile, a pre-registered choice, but a choice.

The pre-registered primary (**97.26**) sits near the **top** of its family's range:
the 24 winsorized specifications in the 72-specification grid span [90.43,
97.80], with a **median of 93.92**. Reporting the primary alone flatters
the result by about 3.3 points. The defensible summary is the range, not the
point.

The cap matters too. Without it, the same pairs give **114.01** ([107.84,
118.47] registered bootstrap, [108.59, 119.43] cluster-robust), the registered
unwinsorized secondary. The upper-bound reading in §1 is for the capped outcome only.

And an average is not a typical user. The registered difference in medians is **41**
(69 against 28), less than half of the difference in means.

## 10. Matching is not unique, and the decimals are not known

About 1.2% of control propensity scores are exact ties (identical covariate
rows), so some treated units have several equally near controls with different
outcomes, and nearest-neighbour matching has no unique answer for them.

Until 2026-11-26 the order among tied controls was whatever numpy's default sort
left, which numpy does not specify. It is now a stable sort, so ties go by row
position on every machine; on the same data the switch moved the estimate by under
0.03. Tie-breaking is now deterministic and reproducible. It is still not canonical.

**Ties are the small part.** The scores of the 32,600 controls are packed so closely that
tiny differences change who is nearest. Solving the propensity model fully changed no score
by more than 0.0042, replaced 60% of the matched controls, changed 92%
of the pairs, and moved the estimate by 1.8 (2026-11-30). Random errors of 0.0001 in the scores give a standard
deviation of 0.56 ratings across 100 draws, and the balance check passes in
32% of them, so the miss in §1 is a narrow one. 8 other fully solved fits of the
same regression (other solvers, centred or standardised columns, another ridge penalty or
none) give 96.92 to 97.85, and every one of them misses the limit
([`results/solver_check.json`](results/solver_check.json)). **Read the estimate as 97 or
98.**

The ridge penalty is scikit-learn's default (C = 1). It was never registered or chosen.
Without it the estimate is 96.92.

## 11. Simulation conditions are chosen, not exhaustive

Ten conditions, 500 replicates each, 2,000 users per replicate. **The registered size was
5,000, and the change was not logged until 2026-11-30.** It matters: at 5,000 users the
baseline covers at 0.836 instead of 0.910, moderate hidden confounding at 0.000
instead of 0.068, and noisy proxies at 0.008 instead of 0.154
([`results/simulation_registered_size.csv`](results/simulation_registered_size.csv)). The
conclusions point the same way and the baseline looks weaker. The conditions cover hidden confounding at two strengths,
non-linear assignment, poor overlap, small and zero true effects, noisy proxies, and
index misassignment. **Other failure modes exist and are not tested**, among them
time-varying confounding, interference between units, effect heterogeneity, and
outcome measurement error.

The DGP is also *simple*: three observed covariates, one hidden trait, additive
effects, Gaussian noise. One consequence matters for a headline claim. With a single
confounder, any propensity score that rises with it is a valid matching score, so
the `nonlinear_assignment` condition could only show a wrong propensity model as
harmless. An exploratory check (not pre-registered;
[`scripts/run_exploratory_checks.py`](scripts/run_exploratory_checks.py)) uses two
confounders whose *interaction* drives adoption. There, a main-effects logistic model
cut the bias only from 0.860 to 0.782, while its balance table still
passed in 95% of replicates; a gradient-boosted model brought the bias to
-0.035. **Model choice can matter a great deal, and the registered DGP is
built in a way that hides it.**

## 12. Simulation intervals rely on a chosen standard error

Coverage is the study's headline simulation metric, and it depends on how the
interval is built. The naive matched-pair SE understated the true spread by
**1.49× to 3.32×** because matching with replacement reuses controls. A
cluster-robust SE on the matched control brings that ratio to 0.95 to 1.06, one value
per condition (`spread_over_se` in `results/simulation_summary.csv`). Until 2026-11-30 this
section quoted 1.16× to 3.07× and 0.78 to 1.29, from an early run. The replicates behind
the published tables did not give those (they gave 1.51× to 3.31× and 0.96 to 1.06).

That is calibrated, not exact. Coverage numbers are therefore accurate to roughly a few
percentage points, not to the third decimal. And the real-data headline also
carries the pre-registered bootstrap interval, which the simulation never tested
(§5).

## 13. Controls get a drawn pseudo-index date (new, 2026-11-26)

Treated users have a real index date: their first documentary rating. Controls never
adopt, so each is given a pseudo-index, a relative position in their own rating
history drawn from treated users in the same activity stratum. That draw is a
modelling choice. A design that compares each adopter with users who were still at
risk of adopting on the same date (a sequential-trial or risk-set design) would not
need one. The structural sensitivity run swaps the draw rule and the estimate moves
by 0.83; neither rule is the risk-set design, which is the natural next
version of this study.

## 14. What the whole design cannot do

Observational methods estimate association under assumptions. They do not prove
causation. Everything here rests on the assumption that treatment is as good as
random **given the measured covariates**, and §1 demonstrates directly that this
assumption is false in this dataset.

The honest summary of the applied half:

> Rating a first documentary is associated with substantially more subsequent
> rating activity. Correction for observed selection removes about 11%
> of that association (10% to 27% on the other registered scales). Diagnostics
> show meaningful selection remains uncorrected, so
> the true causal effect is most likely smaller than the corrected estimate, by an
> amount this design cannot measure.

The methodological half, where the truth is planted and therefore knowable, does not
carry these caveats. It carries its own, narrower ones (§11, §12), and it is where
the study's confident claims live.

---

## Engineering limitations

- **`dagster dev` startup depends on `dagster-webserver`**, which was missing from
  the original stack and is now pinned. A fresh environment must install from
  `requirements.txt`, not from the phase-0 package list in the spec.
- **The failure sensor needs `monitor_all_code_locations=True`**; the default of off
  silently filtered out every failure. Pinned by a test, because the symptom of a
  regression is silence.
- **The pipeline used to depend on the machine's time zone** (fixed 2026-11-26).
  The index calendar year came from a zone-aware timestamp, so a build in New York
  and one in Chicago disagreed for users indexed near New Year. Everything is now UTC
  and pinned by a test. Nothing yet re-runs the pipeline on a second machine, so
  other environment dependencies could still be undetected.
- **Idempotency is verified on numbers, not literally byte-for-byte.** Parquet is
  compared byte-for-byte; JSON has `generated_at` and `elapsed_seconds` stripped
  first. Figures are excluded, because PNG encoders embed non-deterministic bytes.
- **The Polars to dbt seam has no schema contract.** `parquet_is_not_stale` guards
  it by timestamp, which catches a forgotten rebuild but would not catch a renamed
  column until dbt failed at runtime.
- **`match_att` has two code paths.** With replacement is vectorised and verified
  against an exhaustive scan; without replacement is order-dependent by nature and
  keeps its loop, so it is slower and used only by the sensitivity grid.
