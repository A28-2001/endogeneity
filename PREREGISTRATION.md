# Pre-registration

**Committed before any estimate is produced on real data.**

This document fixes the analysis before the answer is known. Its purpose is to
make it impossible to try several specifications and report whichever looks best.
Anything not specified here and later chosen is, by definition, exploratory, and
is reported as such.

- **Study:** Endogeneity — how much of a product metric survives correcting for
  who selected into it.
- **Registered:** 2026-08-01
- **Status at registration:** Phase 0 and Phase 1 complete. The analysis table is
  built. **No outcome has been compared between arms.** See §11.

---

## 1. Primary hypothesis

**H1.** The naive correlational estimate of the treatment effect exceeds the
propensity-matched estimate.

Directional, because the confounding structure is known in advance: users who
explore a new genre are already the more engaged ones, so the unadjusted
comparison should absorb selection on top of any real effect.

---

## 2. Data and population

- **Dataset:** MovieLens 32M (32,000,204 ratings, 200,948 users, 1995-01 →
  2023-10). GroupLens, research use with citation.
- **Selected in Phase 0** after RetailRocket failed its viability check on 2 of 5
  thresholds plus two structural defects. Recorded in the README.
- **Study period: index dates from 2016-01-01 onward.** MovieLens spans 28 years
  and the platform, catalogue, recommender, and user base all changed materially
  over it; adoption measured 19.5% in 1996, 54.4% in 2005, and 31–38% from 2016.
  Averaging over three decades would answer a question nobody is asking. This
  restricts the **index date only** — pre-index history is kept in full, and a
  user who joined in 2009 and adopted in 2018 is included — so it is a
  pre-treatment condition and induces no selection on anything post-treatment.
  It cost nothing: 54,147 users remain eligible, still above the cap. **The data
  ends 2023-10-12**, so the realised period is 2016-01 → 2023-07 once the 90-day
  outcome window is allowed for; it is not a full decade to the present.
- **Analysis population:** users eligible under §4, capped at **50,000** with seed
  **20260731**, both arms sampled at the same rate. Realised: **49,917 users,
  17,317 treated (34.69%)**.
- **All parameters:** `configs/study.yaml`. Covariates: `configs/covariates.yaml`.

---

## 3. Treatment, index date, and outcome

| Concept | Definition |
|---|---|
| **Treatment** | The user's first rating of a movie tagged **Documentary** |
| **Index date** | Timestamp of that rating |
| **Control index date** | The event at the same *relative position* in the control's own history, drawn from the treated distribution **stratified by pooled activity decile** (§4.3) |
| **Outcome** | Count of ratings in the **90 days** strictly after the index date |
| **Covariates** | The **seven** in `configs/covariates.yaml`. Five measured strictly in the **30 days** before the index date, plus tenure at index and calendar year of index — both strictly pre-index |

**Genre and window were chosen before any outcome comparison**, on Phase 0
evidence: only Documentary (37.00%) and Film-Noir (41.64%) fall in the 10–60%
adoption band, and Documentary has better event-study feasibility (5.07% vs 3.41%
of treated with ≥4 pre-treatment periods). 90 days over 30 because the outcome is
a count, so a longer window adds variance rather than saturating.

---

## 4. Eligibility and design rules, fixed in advance

**4.1 Immortal time.** The outcome is measured from the index date, never from
account creation. Enforced by `assert_no_outcome_at_or_before_index`.

**4.2 Covariate window.** Strictly `event_ts < index_ts`, on timestamp, not
sequence. MovieLens submits batches of ratings sharing one timestamp and the
order within a batch is unknown, so treating earlier-in-sequence rows as "before"
would assume a fact not in evidence. Enforced by
`assert_no_covariate_uses_post_index_data`.

**4.3 Control index assignment.** Stratified by pooled activity decile. An
unconditional draw was measured to be wrong: adoption timing depends on activity
(`corr = −0.31`), so an unconditional draw indexes low-activity controls too early
and high-activity controls too late. Enforced by
`assert_control_index_draw_is_stratified`.

**4.4 Eligibility.** Full 30-day pre-window and 90-day post-window inside the
observation period, at least one pre-index event, and an index date inside the
study period (§2).

**4.5 Two covariates added after the design review, before registration.** Both
were measured to be materially imbalanced while omitted, and both are strictly
pre-index, so leaving them out would have meant knowingly ignoring a confounder:

| Covariate | Imbalance when omitted |
|---|---|
| `tenure_at_index_days` | treated mean 67.4 days vs control 22.5 |
| `index_calendar_year` | adoption 19.5% (1996) → 54.4% (2005) → 31–38% (2016+) |

After the study-period restriction, calendar year is close to balanced
(SMD 0.022) and tenure remains the larger of the two (SMD 0.164). Both are
retained.

---

## 5. Primary specification (real data)

- **Estimator:** propensity score matching, **1:1 nearest neighbour, with
  replacement, caliper 0.2 standard deviations of the logit of the propensity
  score**.
- **Propensity model:** logistic regression on the covariate set in
  `configs/covariates.yaml`.
- **Common support:** trim units outside the region of overlap; **report the
  number and share trimmed**. If more than 15% of treated units are trimmed, the
  estimate applies to a restricted subpopulation and will be reported as such.

  **Expected to bite, stated in advance.** Adoption rises monotonically with
  activity — 8.3% in the least-active decile to **89.9%** in the most-active. The
  top decile is therefore ~90% treated, with few comparable controls, and the
  bottom decile is thin the other way. A substantial trim is anticipated, and the
  honest reading of the result is that it applies to the **middle of the activity
  range**, not to the whole population. Recording that expectation now means it
  cannot be presented later as an incidental footnote.
- **Balance:** absolute standardised mean difference below 0.1 after matching for
  every covariate. Any covariate above 0.1 is reported and discussed, not hidden.
- **Uncertainty:** bootstrap, **1,000 resamples**, seed 20260731, resampling
  treated units and repeating the full match within each resample.

---

## 6. Primary metric — the estimand

**Primary: the difference in mean post-index rating count between matched
treated and matched control units, with the outcome winsorized at the pooled 99th
percentile.**

Winsorization is pre-specified because the outcome is severely right-skewed, and
this was measured before registration on the **pooled** distribution, without
reference to treatment: mean 73.2, median 27, SD 151.2, p99 694, max 4,227 — and
**the top 1% of users hold 15.1% of all outcome mass**. An unwinsorized mean
difference would be substantially determined by roughly 500 users, which is a
fragile basis for a headline number.

The winsorization point is computed **once, on the pooled eligible sample, before
matching**, so it cannot be tuned per arm or per specification.

Reported alongside the primary, all pre-specified:

| Quantity | Purpose |
|---|---|
| **Unwinsorized** mean difference | Transparency — shows exactly how much the tail mattered |
| **Ratio of means** (rate ratio) | The natural scale for a count, and the scale the E-value is defined on |
| **Difference in medians** | Robustness against the tail entirely |

If the winsorized and unwinsorized estimates disagree in sign or in whether the
interval excludes zero, that disagreement is the finding and is reported in the
headline, not buried.

---

## 7. Secondary specification: difference-in-differences

- Restricted to a **single adoption cohort** — users adopting within one defined
  window — because two-way fixed effects DiD is provably biased under staggered
  adoption.
- **Event study with at least 4 pre-treatment periods** (30-day bins).
- **Known constraint, stated in advance:** only ~5.07% of treated users have ≥4
  pre-index periods, so the DiD applies to a restricted subpopulation. This is a
  pre-treatment restriction and therefore legitimate, but it limits
  generalisability and will be reported as a limitation, not a footnote.
- **Decision rule, fixed now:** parallel trends are assessed by a joint test of
  the pre-treatment event-study coefficients against zero. **If p < 0.05, the
  parallel trends assumption is treated as violated and no DiD point estimate is
  reported as causal.** Reporting "DiD not estimable here, and here is the event
  study showing why" is a pre-registered acceptable outcome.

---

## 8. Sensitivity grid

Exploratory. Reported as a **range across specifications**, never as hypothesis
tests, and never substituted for the primary.

| Dimension | Values |
|---|---|
| Caliper | 0.1, 0.2, 0.5 |
| Matching ratio | 1:1, 1:3 |
| Replacement | with, without |
| Propensity model | logistic, shallow gradient boosting |
| Outcome transform | winsorized mean, raw mean, log(1+count) |
| **Control index rule** | **stratified, unconditional** |
| **Covariate window** | **30 days, full pre-index history** |

The last two rows are **not in the original spec** and were added deliberately.

*Control index rule.* Phase 1 showed this is the largest researcher degree of
freedom in the applied half — larger in its effect on the covariates than any
matching knob — so leaving it out would understate specification uncertainty.

*Covariate window.* The 30-day window truncates history asymmetrically: 12.4% of
treated users have history older than 30 days versus 4.9% of controls, so the
fixed window discards more of the treated group's past and would tend to make
them look less engaged than they are — biasing toward under-correction. Rather
than guess which window is right, both are run and the range reported.

---

## 9. Unobserved confounding

E-values computed for the primary estimate and for the confidence bound closest
to the null, on the rate-ratio scale. Reported as: how strongly would an
unmeasured confounder need to be associated with **both** adoption and the
outcome to explain the estimate away, benchmarked against the strongest observed
covariate association.

---

## 10. Simulation

Conditions, planted effects, and replicate counts are fixed in
`configs/simulation.yaml`, registered with this document.

Nine conditions, 500 replicates each. The non-negotiable ones: **zero true
effect** (any recovered effect is pure bias), **zero effect with hidden
confounding** (the false positive the method produces in the field), **poor
overlap**, and **hidden confounding at two strengths**.

Reported per condition and method: **bias, RMSE, coverage, and Type S error
rate**. Coverage is reported for every condition — an estimator that is roughly
unbiased but has 60% coverage is dangerous precisely because every individual
analysis using it looks more certain than it is.

**Trivial-case test:** with zero confounding and a known effect, the naive
estimate must recover the truth. If it does not, the DGP is wrong. Written as a
unit test, run before any condition is analysed.

---

## 11. What has and has not been looked at, as of registration

Stated explicitly, because a pre-registration written after peeking is worthless.

**Looked at:** dataset viability numbers for RetailRocket and MovieLens; the
eligibility funnel by arm; pre-treatment covariate means and SMDs by arm; the
**pooled** outcome distribution; index position by activity stratum by arm;
adoption rate by calendar era and by activity decile; tenure at index by arm.

Those last three drove the study-period restriction and the two added covariates.
All are properties of treatment assignment and of the covariates — none involves
the outcome — which is precisely why they could be inspected and acted on before
registration without compromising it.

**Not looked at:** the outcome broken down by treatment arm, in any form, under
any specification. No naive estimate, no matched estimate, no DiD estimate exists.

This is enforced in code, not by memory: `scripts/report_analysis_table.py`
reports the outcome pooled only, and says so in its docstring.

---

## 12. Significance threshold

alpha = 0.05. Two-sided intervals throughout, despite H1 being directional.

---

## 13. What would falsify H1

A matched estimate **equal to or larger than** the naive estimate, with a
confidence interval excluding the naive point estimate.

A null result — naive and corrected agreeing within their intervals — is a
legitimate outcome and is reported as one. The analysis will not be tuned toward
a larger gap.

---

## 14. Deviations

Any departure from this document after registration is recorded here, with a
date and a reason, and surfaced in the README. An empty section at publication
means the registered plan was followed exactly.

**2026-08-01 — addition, not a change.** A descriptive third comparison was added
to Phase 2 (`int_crude_immortal_time`): "ever adopted" vs "never adopted" with the
outcome measured from account creation rather than the index date, deliberately
reproducing immortal time bias so §8.1's magnitude can be measured rather than
asserted. It alters no pre-registered specification, estimand, or hypothesis, and
is reported as descriptive. Recorded here because it produces a real-data number
that did not exist at registration.

**2026-08-01 — DGP calibration and one added simulation condition.** On first run
the `observed_confounding_only` baseline showed a matched bias of 0.224 against a
planted effect of 0.50, so the condition spec §5.2 designates as "matching should
recover truth here" did not recover truth, and could not serve as the reference
point the other eight conditions are read against.

Diagnosed rather than tuned: the cause is measurement error in the observable
proxies for the confounder. Sweeping the proxy noise, with naive bias 1.243
throughout, gave matched bias 0.224 at (0.5, 1.0), 0.099 at (0.3, 0.5), 0.037 at
(0.2, 0.3), 0.003 at (0.1, 0.15), and −0.002 when handed the confounder itself.
A clean monotone relationship, and a well-known result: matching on a noisy
measurement of a confounder leaves residual confounding.

Two changes follow. The DGP's default proxy noise moves to **(0.2, 0.3)**, so the
baseline implements its own definition while the proxies stay realistically
imperfect. And the original noise level is promoted to a **tenth condition,
`noisy_confounder_proxies`**, so the effect is measured explicitly instead of
silently contaminating all nine others.

This changes no hypothesis, estimand, specification, or planted effect. It is
recorded because the noise level was changed *after* seeing a simulation result,
which is exactly the kind of step that must be visible rather than silent.

**2026-08-01 — "full pre-index history" implemented as a 365-day window.** The §8
grid names a covariate window of "30 days, full pre-index history". Literally
unbounded is not implementable: §4.4 requires the covariate window to sit inside
the observation period, so a 28-year window would exclude the entire sample. A
365-day window is used instead, which for this population is effectively full
history — mean tenure at index is ~103 days, and only 12.4% of treated users have
any history older than 30 days at all.

Both structural dimensions (control index rule, covariate window) were run and
are reported in `results/structural_sensitivity.json`. The estimate moves very
little across them: range [95.19, 99.12], spread 3.93. Worth stating plainly,
because Phase 1 called the control index rule the largest researcher degree of
freedom in the applied half — that was true of its effect on the COVARIATES, and
is not true of its effect on the final estimate, which shifts by 2.4.

**2026-11-26: audit corrections.** An audit four months after publication re-checked
every number and claim against the code and the data. Nothing in the registered plan
above changes. These are corrections to how the plan was implemented and reported,
each with its effect on the results.

1. **Bootstrap brought into line with §5.** §5 registers "resampling treated units and
   repeating the full match within each resample". The Phase 4 code resampled the
   controls as well, while its docstring said it did not. The registered scheme now
   runs. Interval: [92.49, 101.16] before, [93.76, 100.88] now. In both, the
   replicates centre below the point estimate (82% fall below it now), so the
   percentile interval is lopsided, and the standard bootstrap has no validity guarantee
   for nearest-neighbour matching (Abadie and Imbens, 2008). The cluster-robust interval,
   [95.13, 103.06], which is the one the simulation evaluated, is now reported beside
   the registered interval everywhere. It is an addition, not a replacement: the
   registered interval stays primary.
2. **Time-zone dependence removed.** `index_calendar_year` was computed from a
   zone-aware timestamp, so DuckDB took the calendar year from the operating system's
   zone. 55 analysis users have a different index year under US Eastern time
   than under UTC, and 62 under US Central. The August build (commit
   timestamps are UTC−4) and a November rebuild (US Central) therefore produced
   different tables from the same data, with no code change. The year is now computed in
   UTC and the dbt session is pinned to UTC.
3. **Deterministic tie-breaking.** Control scores were sorted with numpy's default sort,
   which leaves the order of exact ties unspecified. A stable sort now orders ties by
   row position. On a fixed table this moved the estimate by under 0.03.
4. **One SMD denominator.** The after-matching balance table divided by the matched
   sample's unweighted SD, while the before table used the full pre-match pooled SD.
   Both now use the pre-match pooled SD, and control weights under 1:k matching are 1/k
   per use. Worst covariate |SMD| after matching: 0.0696 before, 0.0818 now (still
   balanced). In the grid, 66 of 72 specifications balance (72 before); the six
   that miss are the 1:3 logistic specifications at calipers 0.2 and 0.5, at max |SMD|
   0.101 and 0.104.
5. **Negative control on the primary's exact pairs.** It had re-derived the matches
   inline, with a different tie order, and divided by a third SD. It now reads the
   primary match's weights. SMD 0.234 before, 0.248 now (still imbalanced). The
   structural sensitivity run had reported only unmatched arm means for the negative
   control; it now reports matched means and the SMD.
6. **E-value on the matched sample.** The numerator was the mean over all treated
   units, including the 168 that were trimmed or found no match. It is
   now the matched treated mean. E-values 5.02 and 4.42 before, 5.15 and
   4.62 now.
7. **Placebo tolerance labelled honestly.** The 15% tolerance in `run_placebo_test.py`
   is not in this document; it was added in the same commit that first reported the
   placebo result, and LIMITATIONS.md had described it as fixed in advance. The verdict
   is now computed (PASS needs the tolerance, an interval that includes zero, and a
   balanced match) and is WARN.
8. **Exploratory checks added, not registered.** `scripts/run_exploratory_checks.py`
   tests two README claims: the noisy-proxy failure signature, and propensity-model
   misspecification when two confounders interact. Both are labelled exploratory
   wherever they appear and change no registered result.

Net effect on the primary estimate: 99.08 before, 99.09 now. The event-study
pre-trend statistic moved from 710.77 to 760.37 on the slightly changed 2016 cohort; it
is sensitive to the cluster-bootstrap draw, and the pre-registered verdict (violated,
p < 0.00001) did not change. The 2026-08-01 entry above quotes the structural range as
[95.19, 99.12]; that was correct for its date and is superseded by [95.29, 99.09].

**2026-11-30: one unlogged deviation, and corrections to how results were described.** A
second critique round found the following. Nothing in the registered plan above changes.

1. **Simulation size, unlogged until today.** `configs/simulation.yaml` was registered
   (cb281cf, 2026-08-01 17:47) with `n_users_per_replicate: 5000`. Commit 436b086, sixteen
   minutes later, set it to 2000, and every simulation run since has used 2000. The change was
   not recorded here, in the README or in LIMITATIONS.
   `scripts/run_registered_size_check.py` now runs both sizes with the same conditions, seeds
   and estimator (`results/simulation_registered_size.csv`). Coverage at 2,000 and at the
   registered 5,000: observed confounding 0.912 and 0.826, noisy proxies 0.150 and 0.010,
   moderate hidden confounding 0.072 and 0.000. The balance table passes in 95.4% and
   99.6% of replicates, 94.2% and 99.8%, and 96.2% and 100.0%. A passing balance
   table protects the estimate even less at the registered size. The baseline that the
   method is read against is also weaker there.
2. **The event study is for unmatched arms.** README headline 3, README RQ3 and LIMITATIONS
   section 1 counted it among three diagnostics of what matching left behind. It compares
   the arms before matching, so it cannot show that. The text now says two.
3. **The unwinsorized matched difference**, registered in section 6 as reported alongside the
   primary, appeared only in the sensitivity grid. It is 116.06 [110.66, 121.46], and is now
   stated beside the primary. Of the other two registered quantities on the matched sample, the
   ratio of means appears only on the winsorized outcome, inside the E-value (2.85), and the
   difference in medians is not reported. Both remain open.
4. **The negative control was not registered.** It was added in cc97e01, the commit that first
   reported the matched estimate. README and LIMITATIONS now say so.

**2026-11-30, second entry: the propensity model had not been solved to the end.** Found
while the two quantities left open above were being computed. Nothing in the registered
plan above changes.

1. **What was wrong.** Section 5 registers a logistic regression. The code fitted it with
   scikit-learn's lbfgs solver on raw columns. The calendar year was not centred, so it was
   nearly a copy of the intercept, and lbfgs stopped early without a warning: its objective
   was 0.27 above the minimum. (Scaling the columns without centring them leaves the
   problem in place; centring them without scaling removes it.) No score was off by more than
   0.0042. Nearest-neighbour matching turns such differences into different neighbours:
   92% of the pairs changed, and 60% of the matched controls were different people.
2. **What was done.** The same model, with the same columns and the same default ridge
   penalty, is solved by Newton's method. Every fit is compared with its own minimum and
   refused if it is not there. Other fully solved fits were seen before this choice was
   made. The choice is the one that changes the solver and nothing else, and none of the
   others restores the old result: 8 other fits give 96.92 to 97.85, with the worst
   covariate at 0.104 to 0.113 (`results/solver_check.json`).
3. **What changed.** Every result that uses the model was re-run. Until today, then now:

   | Quantity | Until 2026-11-30 | Now |
   |---|---|---|
   | Matched estimate | 99.09 | 97.26 |
   | Registered bootstrap interval | [93.76, 100.88] | [93.46, 100.56] |
   | Cluster-robust interval | [95.13, 103.06] | [93.23, 101.29] |
   | Replicates below the estimate | 82% | 52% |
   | Replicate mean | 97.41 | 97.14 |
   | Naive gap removed | 9.4% | 11.1% |
   | Worst covariate, limit 0.1 | 0.0818, passes | 0.1124, fails (`tenure_at_index_days`) |
   | Negative control | 0.248 | 0.237 |
   | E-values | 5.15 and 4.62 | 4.96 and 4.60 |
   | Placebo | 11.32 [7.35, 15.28], unbalanced, WARN | 12.91 [9.36, 16.46], balanced, WARN |
   | Winsorized grid | [90.43, 99.78], median 94.06 | [90.43, 97.80], median 93.92 |
   | Grid specifications balanced | 66 of 72 | 54 of 72 |
   | Structural range | [95.29, 99.09] | [95.69, 97.26] |
   | Uncapped difference, cluster-robust interval | 116.06 [110.66, 121.46] | 114.01 [108.59, 119.43] |
   | Simulation coverage, observed confounding | 0.912 | 0.910 |
   | Simulation coverage, moderate hidden | 0.072 | 0.068 |
   | Simulation coverage, noisy proxies | 0.150 | 0.154 |
   | The same three at 5,000 users | 0.826, 0.000, 0.010 | 0.836, 0.000, 0.008 |

4. **Registered consequence.** Section 5 says a covariate above 0.1 is reported and
   discussed, not hidden. `tenure_at_index_days` is above it and is reported in README RQ3
   and LIMITATIONS section 1. Every winsorized specification that balances gives a smaller
   estimate than the primary: [90.43, 94.78] in the grid, 95.69 and 96.29 among the structural
   ones.
5. **The lopsided interval.** LIMITATIONS section 5 reported since 2026-11-26 that 82% of
   the bootstrap replicates fell below the estimate. That was a sign of this: the replicates
   have hardly moved, and it was the estimate that was high. It was written down instead of
   being traced. The same bootstrap is still lopsided for two of the registered secondaries,
   which LIMITATIONS section 5 now says.
6. **Registered secondaries.** The uncapped ratio of means and the difference in medians, left
   open above, are now reported on the matched pairs with the section 5 bootstrap
   (`results/registered_secondaries.json`): 3.04 [2.81, 3.15] and
   41 [40, 44] (69 against 28). The capped and uncapped
   estimates agree in sign and in excluding zero, so section 6's disagreement rule does not
   fire.
7. **Found on the way.** One figure had a typed-in number (8.8% false positives for matching
   under a zero effect; it is now computed). LIMITATIONS section 12 quoted two standard-error ratios (1.16 to
   3.07 and 0.78 to 1.29) that the published replicates do not give. They are now computed
   into `results/simulation_summary.csv`: 1.49 to 3.32 and 0.95 to 1.06.
