# Endogeneity

**How much of a product metric survives when you correct for who selected into
it, and can you tell when the correction has failed?**

**The short version is a 32-second film with a test you can try:
[mehtaakash.com/endogeneity](https://mehtaakash.com/endogeneity/).** It is built from this
study's results.

---

## The question

Gym members are healthier than non-members. Does the gym make them healthy, or do
healthy people buy memberships?

Everyone sees the problem in that sentence. Almost nobody sees it in this one:

> *"Users who adopt Feature X retain 40% better. We should push Feature X."*

It is the same sentence. Nobody was assigned to Feature X. Users chose it, and the
users who choose are already the more engaged ones. The headline number mixes a real
causal effect with pure selection, and no amount of statistical significance
separates them, because the two groups differed *before the feature existed*.

Econometrics calls this **endogeneity**: the treatment is determined inside the same
system that determines the outcome, so it correlates with the error term and the
coefficient is biased.

The standard fix is to adjust for the differences you can measure: propensity score
matching, difference-in-differences. This study asks two things about that fix:

1. **Does it work?** Not "does it produce a number", but does it recover the *right*
   number, and how would you know, given that real data has no answer key?
2. **When it fails, does anything warn you?**

The second question turns out to matter more.

---

## Headline findings

**1. A biased estimate looks about as confident as an unbiased one.**
Under moderate hidden confounding, matching returns 0.58 against a planted truth
of 0.30, and its 95% intervals contain the truth **6.8%** of the time. Bias
does not widen an interval, so nothing in the output looks wrong. Coverage can only
be measured when the truth is known, which on real data it never is. That is why the
real-data half leans on checks that can fire without the truth: a negative control
and a placebo.

**2. A missing confounder is fatal. A wrong model form can be too.**
With the confounder measured, matching removes **96.5%** of the naive bias.
With one hidden, 0.281 of bias remains and coverage is 0.068. The registered
simulation also found a misspecified propensity model nearly harmless (bias 0.015),
but that is an artefact of its single confounder. In an exploratory check where two
confounders *jointly* drive adoption, a main-effects model removed under a tenth of
the bias while its balance table still passed in 95% of replicates.

**3. On real data, matching moved the number by only 11%.**
Naive: **109.36** [106.10, 112.61] extra ratings. Matched: **97.26**, with a
pre-registered bootstrap interval of [93.46, 100.56] and a cluster-robust
interval of [93.23, 101.29]. One of the seven matched covariates just misses the
registered balance limit, and two diagnostics on the matched design, a negative control
and a placebo, show selection the matching did not remove.

**4. The real data looks like a failure the simulation had already shown.**
In the `noisy_confounder_proxies` condition, matching on noisy measurements of a
confounder passes the balance table in 95% of replicates while the true
confounder stays imbalanced (mean SMD 0.18). The real data has nearly the same
shape: six of the seven matched covariates pass, the seventh just misses (0.1124
against a limit of 0.1), and a pre-treatment variable left out of the match fails by
much more, at SMD **0.237**. The simulation shows how this can happen; it cannot say how
large the real bias is.

---

## Method

### Two halves, deliberately

Causal inference has no ground truth: you never observe the counterfactual, so a
matched estimate of 12% cannot be *shown* to be right. This study therefore runs in
two halves.

| Half | What it can claim |
|---|---|
| **Simulation:** truth is planted, so accuracy is measurable | Confident, quantified claims |
| **Real data:** truth unknown, assumptions unverifiable | An estimate, with heavy caveats |

The confident claims live in the first half. The second exists to show what the first
half's failure modes look like when they happen to you.

### The simulation, and the trap it avoids

The failure mode that makes most simulation studies worthless: generate data with a
confounding structure, apply a method that corrects for exactly that structure,
declare victory. That proves a method works on data designed to be fixable by it.

So **ten conditions, most of them designed to break the method**: 500 replicates
each, 10,000 estimates stored individually, registered in
[`configs/simulation.yaml`](configs/simulation.yaml) and the pre-registration. Three
changes after registration are logged in [PREREGISTRATION.md §14](PREREGISTRATION.md):
one calibration change, one added condition, and the size of each simulated dataset
(registered at 5,000 users, run at 2,000).

| Condition | What it tests |
|---|---|
| Observed confounding only | Baseline: matching *should* work here |
| Non-linear assignment | Propensity model misspecification |
| Poor overlap | Positivity: few comparable controls at the top |
| Noisy confounder proxies | Measurement error in the covariates |
| Index misassignment | Reproduces a bug found in this project's own pipeline |
| Hidden confounding (2 strengths) | A confounder the matcher never sees |
| Small / **zero** true effect | Does the method manufacture an effect that isn't there? |
| Zero effect **+** hidden confounding | Worst case: nothing to find, and a blind spot |

A **trivial-case unit test** gates the whole thing: with confounding switched off,
the *naive* estimate must recover the planted effect. If it cannot, the data
generator is broken and every condition built on it is meaningless.

### The real data, and the reframe

**MovieLens 32M**: 32,000,204 ratings, 200,948 users. Selected in Phase 0 after the
first candidate (RetailRocket ecommerce) **failed its viability check** on 2 of 5
thresholds plus two structural defects.

> **Treatment:** a user's first rating of a **Documentary**
> **Outcome:** ratings in the **90 days** after that moment
> **Covariates:** seven, all measured **strictly before** it

**This is a reframe, and it is not feature adoption.** Rating a documentary is genre
exploration by an existing user: no prompt, no launch, no onboarding. MovieLens
raters are self-selected volunteers, and adoption runs from 8.3% in the least-active
decile of users to 89.9% in the most active, so "ever rated a documentary" is
substantially "rated a lot of things".

What transfers is the **confounding structure**: an optional action, chosen
disproportionately by the already-engaged, followed by an outcome that engagement
also drives. **The effect size does not transfer.**

### Specification

Fixed in [`PREREGISTRATION.md`](PREREGISTRATION.md) and committed to git (`cb281cf`)
**before any estimate on real data existed**. The timestamp is the point.

- **Estimator:** 1:1 nearest neighbour, with replacement, caliper 0.2 SD of the logit
  of the propensity score, logistic propensity model
- **Primary estimand:** winsorized mean difference, because the outcome is severely
  right-skewed, with the top 1% of users holding about 15% of all outcome mass
- **Uncertainty:** 1,000 bootstrap resamples of the treated units, **re-running the
  full match inside each one**. The cluster-robust interval the simulation tested is
  reported beside it.
- **Decided in advance:** what would falsify the hypothesis, when
  difference-in-differences would be abandoned, and that a null result gets reported
  as a finding

---

## Results

### RQ1: Do the methods recover a known effect?

**Yes, when their assumptions hold, and that qualifier does all the work.**

![Bias, naive versus matched, across ten simulated conditions](results/figures/bias_naive_vs_matched.png)

With the confounder observed, matching removes **96.5%** of the naive bias
(1.240 to 0.044) and covers at 0.910. That is the baseline
everything else is read against.

**At the registered size of 5,000 users coverage is lower and the balance table passes more often.**
Coverage is 0.836 in the baseline, 0.008 with noisy proxies and 0.000
under moderate hidden confounding, while the balance table passes in every replicate of
those last two. Every other simulation number here is for 2,000 users; both
sizes are in [`results/simulation_registered_size.csv`](results/simulation_registered_size.csv).

The naive estimator fails everywhere: **coverage 0.000 in every single condition**,
and a false-positive rate of **1.000**. Under a true effect of exactly zero it
announces an effect every single time.

![Distribution of estimates when the true effect is exactly zero](results/figures/zero_effect_distribution.png)

### RQ2: Where do they break?

![Coverage by condition against the 0.95 nominal line](results/figures/coverage_collapse.png)

**Coverage falls much faster than bias grows**, because bias does not widen the
interval. What matters is bias measured in standard errors. At this simulation's
sample size, index misassignment's bias of 0.216 is about 3 standard
errors, and its interval covers 16% of the time. With more data the standard
error shrinks, and the same bias covers even less often. Full numbers in
[`results/simulation_table.csv`](results/simulation_table.csv).

| Condition | Matched bias | Coverage |
|---|---:|---:|
| Observed confounding only | 0.044 | 0.910 |
| Non-linear assignment | 0.015 | 0.958 |
| Poor overlap | 0.140 | 0.796 |
| Index misassignment | 0.216 | 0.156 |
| Noisy confounder proxies | 0.241 | 0.154 |
| Hidden confounding (moderate) | 0.281 | **0.068** |
| Hidden confounding (strong) | 0.873 | 0.000 |

Three things to take away:

- **A blind spot is expensive. A wrong model form can be too.** Non-linear assignment
  cost almost nothing here, but only because this simulation has one confounder: any
  score that rises with it balances it. When adoption depends on two variables jointly
  (exploratory check, not pre-registered), a main-effects logistic model cut the bias
  only from 0.860 to 0.782, while a gradient-boosted model brought it
  to -0.035.
- **Nothing in a single analysis flags the problem.** At moderate hidden confounding
  the estimate looks like a plausible answer and the balance table passes. Only the
  simulation, where the truth is known, shows the intervals missing.
- **A simulated version of a bug found in this project's own pipeline produced a bias
  of 0.216**, 72% of the planted effect. The size depends on the
  severity chosen for the simulation; the point is that the fix was worth making.

### RQ3: How large is the gap on real data?

| | Estimate | 95% CI |
|---|---:|---|
| Crude (outcome measured from account creation) | 176.86 | [172.96, 180.84] |
| **Naive** (correct index dates, no adjustment) | **109.36** | [106.10, 112.61] |
| **Matched** (pre-registered primary) | **97.26** | [93.46, 100.56] bootstrap (registered) |
| | | [93.23, 101.29] cluster-robust |

**Fixing the design, with no matching at all, cuts the apparent effect by 38%.**
The crude version measures the outcome from account creation rather than from
adoption, which builds in *immortal time bias*, and it also defines treatment as
"ever adopted" over a broader population. So 38% is the combined effect of
doing the design right, not a clean measure of immortal time bias alone. It is still
the cheapest correction available to any analyst, and it happens before any causal
method is involved.

Matching then removes a further **11.1%**. Common support trimmed only
**0.18%** of treated units. The two arms share almost all scores, but thinly at the top:
few controls reach the highest scores, so the same ones are matched several times.

![Propensity scores of treated and control users, mirrored: most scores are shared, few controls score above 0.8](results/figures/propensity_overlap.png)

**One of the seven balance checks fails, narrowly.** The registered limit is an absolute
SMD below 0.1 for every covariate, and `tenure_at_index_days` ends at **0.1124**:
treated users had been on the site 103 days on average when they adopted, their
matches 145. The other six are at 0.049 or below. The registration says a
covariate above the limit is reported and discussed, not hidden, so: the miss is small,
it holds in every fully solved fit tried (0.104 to 0.113 in 8 others),
and every winsorized specification that does balance gives a smaller estimate, [90.43,
94.78] in the grid and 95.69 and 96.29 among the structural ones. Across the
72-specification grid, 54 balance; the 18 that miss are the logistic
ones with replacement, like the primary, at max |SMD| 0.104 to 0.113.

![Balance of the seven covariates before and after matching: six end below the registered limit, tenure just above it](results/figures/love_plot.png)

E-values are **4.96** and **4.60**; for scale, the strongest observed
covariate's association with adoption converts to about RR 1.78.

**And the estimate is still not a causal effect.**

Two diagnostics on the matched design go further than the balance table. The third row is
for the arms **before** matching, and shows how far apart they started:

| Diagnostic | Finding |
|---|---|
| **Negative control** | A strictly pre-treatment variable kept *out* of the matching set: treated 23.6 vs matched control 8.3, **2.85×**, SMD **0.237**. Not pre-registered: it was added in the commit that first reported the estimate |
| **Placebo test** | **12.91** [9.36, 16.46] units of effect on a fake date where the true effect is zero. Verdict **WARN**: small, but the interval excludes zero, and the 15% tolerance it is checked against is not pre-registered |
| **Event study** (unmatched arms, 2016 cohort) | Treated users **2.7× to 7.2× as active** as controls in each of the four 30-day periods before treatment |

Of the seven covariates the model was *given*, the worst sits at 0.1124. One it was
**not** given sits at 0.237. **A balance table can only certify what it was handed.**

The likely cause is the mechanism the simulation had already shown: a 30-day covariate
window measures **one burst of activity, not sustained engagement**. A heavy sustained
rater and a casual user having an unusual month look the same to the matcher and have
very different futures. A 365-day window shrinks the gap: the negative control ends at
0.112 and just misses the same limit. One of the four structural specifications passes both
the covariate balance check and the negative control, at 96.29. It is not a way
out: it uses the control index rule this study rejected
([LIMITATIONS.md §1](LIMITATIONS.md)).

**Difference-in-differences was not estimable.** Parallel trends is violated
decisively (χ²(3) = **760.37**, p < 0.00001) on the **2016** adoption cohort, so the
pre-registered rule fired and no DiD estimate is reported as causal. The reason is
structural rather than a modelling choice: activity is concentrated in the two 30-day
periods around the index date (treated users average 99 ratings in the month
before it and 162 in the month containing it, against under 3 a month
earlier). There is no stable baseline for the method to work with.

![Event study: the gap between the arms in each 30-day period, against the period before the index date](results/figures/event_study.png)

**Specification robustness.** Across the 24 winsorized specifications the estimate
spans [90.43, 97.80], a range more than half as wide as the whole correction
matching made (109.36 to 97.26). The two structural dimensions (control index rule, covariate
window) span [**95.69**, **97.26**], a spread of 1.57. Every winsorized and
structural specification stays below the naive 109.36 and far above zero, so the sign
and rough size are stable; the exact value is not. The pre-registered primary sits near the *top* of its
range (median 93.92), so reporting it alone flatters the result by about
3.3 points.

**The three registered secondaries**, on the same pairs, with the registered bootstrap
([`results/registered_secondaries.json`](results/registered_secondaries.json)):

| Registered quantity | Naive | Matched |
|---|---:|---:|
| Difference in means without the cap | 126.99 | **114.01** [107.84, 118.47] |
| Ratio of means without the cap | 3.81 | **3.04** [2.81, 3.15] |
| Difference in medians | 47 | **41** [40, 44] |

The middle treated user gave 69 ratings and the middle matched control 28: a
gap of 41, **less than half of 97.26**. The headline is an average that heavy raters
pull up. The capped and uncapped estimates agree in sign and in excluding zero, so the
registered disagreement rule does not fire.
The upper-bound reading of 97.26 is for the capped outcome; without the cap the
cluster-robust interval is [108.59, 119.43]. Two of the three bootstrap intervals are
lopsided ([LIMITATIONS.md §5](LIMITATIONS.md)).

**How many digits mean anything.** Nearest-neighbour matching among 32,600 closely packed
scores turns tiny score differences into different neighbours. Random errors of 0.0001 in
the scores move the estimate with a standard deviation of 0.56 ratings, and would have
let the balance check pass in 32% of 100 draws. 8 other fully solved fits
of the same regression (other solvers, centred or standardised columns, another ridge
penalty or none) give 96.92 to 97.85
([`results/solver_check.json`](results/solver_check.json)). Read the estimate as 97 or 98.
The decimals are printed so the text can be checked against the files.

---

## What this means in practice

**When the naive number is roughly trustworthy:**

- When you can measure the thing that drives both adoption and the outcome: not a
  proxy for it, the thing itself
- When adoption is not a near-deterministic function of the outcome's own driver
- When treated and untreated groups overlap in the middle of the distribution

**When it is not, and matching on what you have will not fix it:**

- **When the covariates are a noisy proxy for engagement.** Matching on a noisy
  measurement leaves residual confounding, and the balance table may not tell you,
  because it certifies only the covariates you supplied.
- **When adoption depends on combinations of variables.** A main-effects propensity
  model cannot see an interaction, and its balance table can pass while the bias
  stays.
- **When the action is a required step toward the outcome.** RetailRocket's
  add-to-cart was rejected for exactly this: 90.2% of purchasers carted first, so
  "does step 2 cause step 3" is partly definitional.
- **When users appear in bursts** rather than sustained activity. It breaks
  difference-in-differences outright and makes short covariate windows misleading.

**Four things worth doing on Monday, in rough order of value per hour:**

1. **Fix the index date first.** Measure the outcome from *adoption*, not from signup.
   Here the design fix as a whole cut 38% of the apparent effect, before any
   method.
2. **Build a negative control.** Pick a pre-treatment variable, deliberately keep it
   *out* of the matching set, and check its balance afterwards. It was the cheapest
   diagnostic in this study and the clearest signal of the problem.
3. **Simulate your own setup before trusting an interval.** Plant a known effect in
   data shaped like yours and check how often the interval contains it. You cannot
   measure that on real data, so measure it where you can.
4. **Write the specification down before you see the answer.** Here the primary sits
   near the top of its own robustness range; pre-registration is what stops that being
   a choice.

---

## Limitations

Full accounting in **[LIMITATIONS.md](LIMITATIONS.md)**: 14 substantive, 6
engineering. The four that should change how you read the headline:

1. **The matched estimate is best read as an upper bound, not an estimate**, for the
   reasons in RQ3. The placebo shows selection alone produces a positive "effect" in
   this design; it cannot say how much of the 97.26 is selection.
2. **The E-value is more reassuring than the situation warrants.** 4.96 sounds
   bulletproof, but it asks what a *single* unmeasured confounder would need to look
   like. The residual imbalance already measurable implies about 1.24 on the same
   approximate scale, and there is no reason it acts alone.
3. **One usable estimator on the real data, not two.** DiD was unavailable, so the
   cross-check that would have caught a matching-specific error does not exist.
4. **The decimals are not known.** The match is so sensitive to the scores that the
   estimate should be read as 97 or 98, and the balance miss as a narrow one.

The honest one-paragraph summary:

> Rating a first documentary is associated with substantially more subsequent
> rating activity. Correcting for observed selection removes about 11% of
> that association (10% to 27% on the other registered scales). Diagnostics
> show meaningful selection remains uncorrected, so the
> true causal effect is most likely smaller than the corrected estimate, by an amount
> this design cannot measure.

The simulation half, where the truth is planted and therefore knowable, does not
carry these caveats. It has its own, narrower ones: a simple data generator and a
chosen set of conditions (LIMITATIONS §11 and §12).

---

## Corrections (2026-11-26 audit)

Four months after publication, an audit re-checked every number and claim against the
code and data. What changed, in brief (full record in
[PREREGISTRATION.md §14](PREREGISTRATION.md)):

- **The bootstrap now follows the registration.** It had resampled controls as well as
  treated units. The registered version gave [93.76, 100.88] (was [92.49, 101.16]), and the
  cluster-robust interval is now reported beside it.
- **The table no longer depends on the laptop's time zone.** The index calendar year
  came from a zone-aware timestamp, so 55 users got a different index year
  on a machine set to US Eastern time than in UTC (62 on US Central), and
  the August and November builds disagreed. Everything is now UTC.
- **Ties are broken by row order** (a stable sort), not by numpy's unspecified order.
- **One SMD scale everywhere.** Balance after matching now uses the same denominator as
  before matching, and the negative control is measured on the primary's exact pairs.
  Worst covariate |SMD| moved from 0.0696 to 0.0818 and the negative control from 0.234 to
  0.248; both verdicts held then. Six of the 72 grid specifications narrowly missed balance.
- **Claims scoped.** Headline 2 (model misspecification) and headline 4 (the simulation
  "predicting" the real failure) overreached and are rewritten; the placebo is no longer
  called a pass; the dashboard's verdicts are computed rather than typed.

Net effect of that audit on the headline estimate: 99.08 to 99.09. Its numbers are
history now: the first correction below changed them again.

### Further corrections (2026-11-30)

- **The propensity model had not been solved to the end.** A calendar year that is not
  centred is nearly a copy of the intercept, and on such columns lbfgs stopped 0.27 above
  the minimum of its objective, without a warning. No score was off by more than
  0.0042, but the match is so sensitive that 92% of the pairs changed, and the
  estimate had been 99.09 instead of **97.26**. Solved fully, one of the seven covariates
  misses the balance limit (0.1124, was 0.0818) and matching removes 11.1% of the
  naive gap (was 9.4%). The lopsided interval the audit had reported was a sign of it: the
  bootstrap replicates averaged 97.41 then and 97.14 now, and it was 99.09 that was
  high. Every result that uses the model was re-run. The fit is now checked on every call
  and refused if it stops early. The old numbers are in §14.
- **Registered secondaries.** On the matched pairs, the ratio of means was only inside the
  E-value (capped) and the difference in medians was not reported. Both are now.
- **Simulation size.** Registered at 5,000 users per dataset, run at 2,000, and not logged
  until now. Both sizes are reported above and in §14.
- **Event study.** It compares the arms before matching, so it cannot show what matching
  left behind. It is no longer counted among the diagnostics that do.
- **Uncapped estimate.** Registered as a secondary and only in the sensitivity grid; now
  stated beside the primary.
- **Negative control** is labelled as not pre-registered.
- **Tool list.** The stack named causalml and statsmodels, and the Phase 0 table called
  causalml the causal library. No code in this repository imports either one. The matching
  is this project's own code.

---

## Reproducing

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python scripts/download_data.py --dataset movielens   # ~250 MB, no account needed
python scripts/build_events.py --dataset movielens    # raw -> Parquet      ~25s
python scripts/run_dbt.py build                       # Parquet -> table    ~10s
python scripts/run_simulation.py                      # 10,000 estimates    ~15s
python scripts/run_registered_size_check.py           # both dataset sizes  ~40s
python scripts/run_naive_estimate.py                  # Phase 2             ~10s
python scripts/run_real_analysis.py                   # Phase 4            ~2 min
python scripts/run_placebo_test.py                    # placebo             ~30s
python scripts/run_structural_sensitivity.py          # 4 rebuilds         ~2 min
python scripts/run_did.py                             # Phase 5             ~30s
python scripts/run_exploratory_checks.py              # not pre-registered ~1 min
python scripts/run_registered_secondaries.py          # registered, §6       ~40s
python scripts/run_solver_check.py                    # not pre-registered   ~15s
python scripts/build_figures.py                       # figures              ~5s
python scripts/export_dashboard_data.py               # dashboard CSVs       ~2s
```

Orchestrated, with checks and a daily schedule:

```bash
export DAGSTER_HOME=$PWD/.dagster_home
dagster dev -f dagster_defs/definitions.py
```

Verify the pipeline is deterministic:

```bash
python scripts/verify_idempotency.py --snapshot   # then re-run the pipeline, then:
python scripts/verify_idempotency.py --compare
```

**137 tests** (`pytest`) and 22 dbt tests. Every seed fixed, all time handling in
UTC; re-running reproduces all 26 tracked artefacts.

---

## Engineering notes

The pipeline is **ELT with one transform before the load**: Polars sessionizes 32M
events to Parquet, dbt reads that in place through DuckDB and builds index dates,
covariates and the outcome window in SQL, then Python estimates.

```
data/raw/ratings.csv ──► Polars ──► Parquet ──► dbt/DuckDB ──► analysis_users
   32M ratings           ~25s       4 files     13 models       ~50k users
                                                22 tests
```

**Why the file boundary.** Covariate leakage is the highest-consequence silent bug
available here, so every intermediate is inspectable on disk rather than passed in
memory. The dbt half is SQL because "which rows, which joins, which filters" is easier
to review, and to test, as models.

### The four Phase 0 decisions

| Decision | Choice | Why |
|---|---|---|
| Polars → dbt handoff | Parquet on disk | Every intermediate inspectable when a number looks wrong |
| DuckDB concurrency | Tag-based limit of 1 on writers | Single-writer lock. **Verified:** zero overlaps across four writer steps |
| Causal library | causalml over DoWhy, **and in the end neither** | DoWhy's PSM exposes no caliper, ratio or replacement, so the pre-registered spec is inexpressible in it. The matching was then written directly on NumPy and scikit-learn, and no code here imports causalml |
| Sample cap | 50,000 users, seed 20260731 | Matching is O(n_treated × n_control) |

### Selected problems found by building it

A study is only as good as the bugs it caught. These were found by instrumentation
rather than luck:

- **The control index rule was mis-specified.** Adoption timing depends on activity
  (corr −0.31), but the draw was unconditional, indexing low-activity controls too
  early and high-activity ones too late and distorting the main confounder in
  *opposite directions at the two ends*. Invisible to any mean-based check. Found via
  the eligibility funnel; a simulated version of it produced 0.216 bias.
- **A test that passed vacuously.** Every invariant test here has been deliberately
  broken to confirm it can fail. One "verification" turned out to have been
  **skipped**, not passed: green-vs-red is not the signal; ran-vs-skipped is.
- **A failing test that was the test's fault.** A bootstrap test asserted that a single
  fixed-seed interval contains the truth. Seed 7 drew a sample 2.55 SE off, so a
  *correct* 95% interval should miss it. Coverage is a property of a procedure across
  datasets, never of one interval.
- **Silent alerting.** The failure sensor ticked every 30 seconds for an hour and
  reported nothing: `monitor_all_code_locations` defaults to off, so every failure was
  detected and then filtered out before the alert code ran. Now pinned by a test,
  because the symptom of a regression is *silence*.
- **A result that depended on the laptop's time zone.** Found by the 2026-11-26 audit
  when a rebuild, with no code change, moved the estimate in the second decimal. The
  cause was one zone-aware timestamp; now pinned by a test.
- **A solver that stopped early.** The propensity model's solver quit 0.27 short of its
  minimum without a warning. That moved the headline by 1.8 and turned a narrow
  balance miss into a pass. It was found when a separate fit of the propensity model, made to
  check a new number, gave a different estimate. Every fit is now checked against its own
  minimum.
- **A stale number in this file.** The DiD statistic was quoted from a manual run; the
  orchestrated asset later re-ran it and the value moved. Every headline number is now
  pinned to its results file by a test.

Full phase-by-phase record, including every decision and its reasoning, in
**[docs/BUILD_LOG.md](docs/BUILD_LOG.md)**. The spoken version of the study is in
**[docs/90_SECOND_STORY.md](docs/90_SECOND_STORY.md)**.

### Stack

Python 3.11 · DuckDB 1.5.5 · Polars 1.43 · dbt-core 1.11 / dbt-duckdb 1.10 ·
Dagster 1.13 · NumPy 2.4 · pandas 3.0 · scikit-learn 1.9 · SciPy 1.17 · Matplotlib 3.11

All pinned in `requirements.txt`, `pip check` clean. **No LLM calls anywhere in this
project, so zero API cost.** `requirements.txt` also pins causalml and statsmodels, which
were installed in Phase 0 and which no code here imports.

Two dependency conflicts worth recording, because a naive install of the Phase 0 packages
produces a broken environment that still imports: `dagster-dbt` requires
`dbt-core<1.12`, so installing the latest dbt-core silently backtracks Dagster to a
2023 release that crashes on pendulum 3; and `causalml≥0.16` declares a `black`
dependency whose `pathspec` requirement contradicts dbt-core's.

---

## Repository

```
README.md              this file: the study
LICENSE                MIT (code and analysis); data is not redistributed
PREREGISTRATION.md     the plan, committed before any estimate existed
LIMITATIONS.md         14 substantive limitations, 6 engineering
docs/BUILD_LOG.md      phase-by-phase record of how it was built
docs/90_SECOND_STORY.md  the study as a 90-second spoken story

configs/               study parameters, single source of truth
endogeneity/           simulate · propensity · balance · sensitivity · did · metrics
dbt_project/           13 models, 22 tests
dagster_defs/          assets, checks, schedule, failure alerting
scripts/               one entry point per phase
tests/                 137 tests
results/               every estimate, every replicate, figures
```

---

## Data and attribution

**MovieLens 32M**, GroupLens Research, University of Minnesota:
<https://grouplens.org/datasets/movielens/32m/>. Research use with citation;
redistribution not permitted, so raw data is never committed
(`scripts/download_data.py` fetches it).
**RetailRocket ecommerce dataset**: evaluated and rejected in Phase 0,
CC BY-NC-SA 4.0.

> F. Maxwell Harper and Joseph A. Konstan. 2015. *The MovieLens Datasets: History
> and Context.* ACM Transactions on Interactive Intelligent Systems 5, 4: 19:1–19:19.
