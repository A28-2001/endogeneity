# Endogeneity

**How much of a product metric survives when you correct for who selected into
it — and can you tell when the correction has failed?**

---

## The question

Gym members are healthier than non-members. Does the gym make them healthy, or do
healthy people buy memberships?

Everyone sees the problem in that sentence. Almost nobody sees it in this one:

> *"Users who adopt Feature X retain 40% better. We should push Feature X."*

It is the same sentence. Nobody was assigned to Feature X — users chose it, and
the users who choose are already the more engaged ones. The headline number mixes
a real causal effect with pure selection, and no amount of statistical
significance separates them, because the two groups differed *before the feature
existed*.

Econometrics calls this **endogeneity**: the treatment is determined inside the
same system that determines the outcome, so it correlates with the error term and
the coefficient is biased.

The standard fix is to adjust for the differences you can measure — propensity
score matching, difference-in-differences. This study asks two things about that
fix:

1. **Does it work?** Not "does it produce a number", but does it recover the
   *right* number — and how would you know, given that real data has no answer key?
2. **When it fails, does anything warn you?**

The second question turns out to matter more.

---

## Headline findings

**1. The confidence intervals lie long before the estimate looks wrong.**
Under moderate hidden confounding, matching returns 0.58 against a planted truth
of 0.30. Wrong — but not *absurd*; an analyst would report it without alarm. Its
95% intervals contain the truth **7.2%** of the time. The point estimate degrades
gracefully; the uncertainty does not. **Coverage is the diagnostic almost nobody
reports, and it is the one that fires first.**

**2. Getting the model wrong is survivable. Missing a variable is not.**
Non-linear treatment assignment fitted with a plain logistic model: bias **0.016**,
coverage **0.944** — as good as the clean baseline. Moderate hidden confounding:
bias **0.281**, coverage **0.072**. The effort analysts spend on fancier propensity
models is largely misallocated relative to the effort they spend getting the right
covariates.

**3. On real data, matching moved the number by only 9%.**
Naive: **109.36** [106.10, 112.61] extra ratings. Matched: **99.08**
[92.49, 101.16]. Far less shrinkage than the pre-match imbalance implied — and
three independent diagnostics say the remaining number is still not causal.

**4. The simulation predicted the exact failure found in the real data.**
The `noisy_confounder_proxies` condition — matching on noisy measurements of a
real confounder — produced a bias of **0.241**. The real data's negative control
came back at **0.234**. The synthetic half named the applied half's failure mode
before it was measured.

---

## Method

### Two halves, deliberately

Causal inference has no ground truth: you never observe the counterfactual, so a
matched estimate of 12% cannot be *shown* to be right. This study therefore runs
in two halves.

| Half | What it can claim |
|---|---|
| **Simulation** — truth is planted, so accuracy is measurable | Confident, quantified claims |
| **Real data** — truth unknown, assumptions unverifiable | An estimate, with heavy caveats |

The confident claims live in the first half. The second exists to show what the
first half's failure modes look like when they happen to you.

### The simulation, and the trap it avoids

The failure mode that makes most simulation studies worthless: generate data with
a confounding structure, apply a method that corrects for exactly that structure,
declare victory. That proves a method works on data designed to be fixable by it.

So **ten conditions, most of them designed to break the method** — 500 replicates
each, 10,000 estimates stored individually. Registered in
[`configs/simulation.yaml`](configs/simulation.yaml) before any of it ran.

| Condition | What it tests |
|---|---|
| Observed confounding only | Baseline — matching *should* work here |
| Non-linear assignment | Propensity model misspecification |
| Poor overlap | Positivity — few comparable controls at the top |
| Noisy confounder proxies | Measurement error in the covariates |
| Index misassignment | Reproduces a bug found in this project's own pipeline |
| Hidden confounding (2 strengths) | A confounder the matcher never sees |
| Small / **zero** true effect | Does the method manufacture an effect that isn't there? |
| Zero effect **+** hidden confounding | Worst case: nothing to find, and a blind spot |

A **trivial-case unit test** gates the whole thing: with confounding switched off,
the *naive* estimate must recover the planted effect. If it cannot, the data
generator is broken and every condition built on it is meaningless.

### The real data, and the reframe

**MovieLens 32M** — 32,000,204 ratings, 200,948 users. Selected in Phase 0 after
the first candidate (RetailRocket ecommerce) **failed its viability check** on 2 of
5 thresholds plus two structural defects. That check cost about three hours and
saved an estimated thirty.

> **Treatment:** a user's first rating of a **Documentary**
> **Outcome:** ratings in the **90 days** after that moment
> **Covariates:** seven, all measured **strictly before** it

**This is a reframe, and it is not feature adoption.** Rating a documentary is
genre exploration by an existing user — no prompt, no launch, no onboarding.
MovieLens raters are self-selected volunteers, and adoption runs from 8.3% in the
least-active decile of users to 89.9% in the most active, so "ever rated a
documentary" is substantially "rated a lot of things".

What transfers is the **confounding structure**: an optional action, chosen
disproportionately by the already-engaged, followed by an outcome that engagement
also drives. **The effect size does not transfer.**

### Specification

Fixed in [`PREREGISTRATION.md`](PREREGISTRATION.md) and committed to git
(`cb281cf`) **before any estimate on real data existed** — the timestamp is the
point.

- **Estimator:** 1:1 nearest neighbour, with replacement, caliper 0.2 SD of the
  logit of the propensity score, logistic propensity model
- **Primary estimand:** winsorized mean difference — the outcome is severely
  right-skewed, with the top 1% of users holding ~15% of all outcome mass
- **Uncertainty:** 1,000 bootstrap resamples, **re-running the full match inside
  each one**
- **Decided in advance:** what would falsify the hypothesis, when
  difference-in-differences would be abandoned, and that a null result gets
  reported as a finding

---

## Results

### RQ1 — Do the methods recover a known effect?

**Yes, when their assumptions hold — and that qualifier does all the work.**

![Bias, naive versus matched, across ten simulated conditions](results/figures/bias_naive_vs_matched.png)

With the confounder observed, matching removes **96.5%** of the naive bias
(1.240 → 0.044) and covers at 0.912. That is the baseline everything else is read
against.

The naive estimator is catastrophic everywhere: **coverage 0.000 in every single
condition**, and a false-positive rate of **1.000** — under a true effect of
exactly zero it announces an effect every single time.

![Distribution of estimates when the true effect is exactly zero](results/figures/zero_effect_distribution.png)

### RQ2 — Where do they break?

![Coverage by condition against the 0.95 nominal line](results/figures/coverage_collapse.png)

**The shape of that chart is the finding.** Coverage does not degrade gently
alongside bias — it falls off a cliff. Full numbers in
[`results/simulation_table.csv`](results/simulation_table.csv).

| Condition | Matched bias | Coverage |
|---|---:|---:|
| Observed confounding only | 0.044 | 0.912 |
| Non-linear assignment | 0.016 | 0.944 |
| Poor overlap | 0.141 | 0.798 |
| Index misassignment | 0.215 | 0.144 |
| Noisy confounder proxies | 0.241 | 0.150 |
| Hidden confounding (moderate) | 0.281 | **0.072** |
| Hidden confounding (strong) | 0.872 | 0.000 |

Three things to take away:

- **Misspecification is cheap; blind spots are expensive.** Non-linear assignment
  costs almost nothing. A missing confounder is fatal.
- **The warning arrives through coverage, not through the estimate.** At moderate
  hidden confounding the estimate still looks like a plausible answer.
- **A bug in this project's own pipeline cost 0.215 of bias** — 72% of the entire
  planted effect. `index_misassignment` reproduces it deliberately, so the fix has
  a price tag rather than a shrug.

### RQ3 — How large is the gap on real data?

| | Estimate | 95% CI |
|---|---:|---|
| Crude (outcome measured from account creation) | 176.86 | — |
| **Naive** (correct index dates, no adjustment) | **109.36** | [106.10, 112.61] |
| **Matched** (pre-registered primary) | **99.08** | [92.49, 101.16] |

**Index-date discipline alone — with no matching at all — removes 38% of the
apparent effect.** That is the cheapest correction available to any analyst, and
it happens before any causal method is involved. Measuring the outcome from
account creation instead of from adoption is *immortal time bias*; here it
overstates the effect by 62%.

Matching then removes a further **9.4%**. Every standard diagnostic passes: common
support trimmed only **0.18%** of treated units, every covariate balanced (worst
|SMD| **0.0696**), 72 specifications all balanced, E-values **5.02** and **4.42**
against a strongest observed covariate association of 1.78.

**And the estimate is still not a causal effect.**

Three independent diagnostics disagree with the balance table:

| Diagnostic | Finding |
|---|---|
| **Negative control** | A strictly pre-treatment variable kept *out* of the matching set: treated 23.6 vs matched control 7.6 — **3.10×**, SMD **0.234** |
| **Placebo test** | **11.32** [7.35, 15.28] units of effect where zero is structurally required — a **qualified** pass at best |
| **Event study** | Treated users **3–7× more active** in periods that are *entirely* pre-treatment |

Every covariate the model was *given* is balanced below 0.07. One it was **not**
given sits at 0.234. **A balance table can only certify what it was handed.**

The cause is the mechanism the simulation had already priced: a 30-day covariate
window measures **one burst of activity, not sustained engagement**. A heavy
sustained rater and a casual user having an unusual month look identical to the
matcher and have completely different futures. Extending the window to a full year
does not close the gap.

**Difference-in-differences was not estimable.** Parallel trends is violated
decisively (χ²(3) = **710.77**, p < 0.00001) on the **2016** adoption cohort, so
the pre-registered rule fired and no DiD estimate is reported as causal. The reason
is structural rather than a modelling choice: both arms are essentially inactive
except in the two periods around the index date. Users appear, rate ~100 films in
two months, and leave. There is no stable baseline for the method to work with, and
no choice of reference period rescues it.

**Specification robustness.** The estimate barely moves — 72 estimator
specifications span [90.20, 99.76], and the two structural dimensions (control
index rule, covariate window) span [**95.19**, **99.08**], a spread of 3.89. **It
is robust to specification and not robust to the confounding no specification
addresses.** The pre-registered primary sits near the *top* of its range, median
93.64 — reporting it alone flatters the result by ~5 points.

---

## What this means in practice

**When the naive number is roughly trustworthy:**

- When you can measure the thing that drives both adoption and the outcome — not a
  proxy for it, the thing itself
- When adoption is not a near-deterministic function of the outcome's own driver
- When treated and untreated groups overlap in the middle of the distribution

**When it is not, and no amount of matching will save you:**

- **When the covariates are a noisy proxy for engagement.** Matching on a noisy
  measurement leaves residual confounding, and the balance table will not tell you
  — it certifies only the covariates you supplied.
- **When the action is a required step toward the outcome.** RetailRocket's
  add-to-cart was rejected for exactly this: 90.2% of purchasers carted first, so
  "does step 2 cause step 3" is partly definitional.
- **When users appear in bursts** rather than sustained activity. It breaks
  difference-in-differences outright and makes short covariate windows misleading.

**Four things worth doing on Monday, in rough order of value per hour:**

1. **Fix the index date first.** Measure the outcome from *adoption*, not from
   signup. Here that alone removed 38% of the apparent effect, before any method.
2. **Build a negative control.** Pick a pre-treatment variable, deliberately keep
   it *out* of the matching set, and check its balance afterwards. It is the
   cheapest high-value diagnostic here, and the only one that caught the real
   problem.
3. **Report coverage, not just the estimate**, if you have any way to simulate.
   It is the metric that fires first.
4. **Write the specification down before you see the answer.** Here the primary
   sits at the top of its own robustness range; pre-registration is what stops that
   being a choice.

---

## Limitations

Full accounting in **[LIMITATIONS.md](LIMITATIONS.md)** — 12 substantive, 5
engineering. The three that should change how you read the headline:

1. **The matched estimate is an upper bound, not an estimate**, for the reasons in
   RQ3. The placebo's 11.32 is a floor on how much is artefact.
2. **The E-value is more reassuring than the situation warrants.** 5.02 sounds
   bulletproof, but it asks what a *single* unmeasured confounder would need to look
   like. The residual imbalance already measurable implies ~1.24 on the same scale,
   and there is no reason it acts alone.
3. **One usable estimator on the real data, not two.** DiD was unavailable, so the
   cross-check that would have caught a matching-specific error does not exist.

The honest one-paragraph summary:

> Watching a first documentary is associated with substantially more subsequent
> rating activity. Correcting for observed selection removes about 9% of that
> association. Diagnostics show meaningful selection remains uncorrected, so the
> true causal effect is smaller than the corrected estimate by an amount this
> design cannot measure.

The methodological half — where the truth is planted and therefore knowable —
carries none of these caveats.

---

## Reproducing

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python scripts/download_data.py --dataset movielens   # ~250 MB, no account needed
python scripts/build_events.py --dataset movielens    # raw -> Parquet      ~25s
python scripts/run_dbt.py build                       # Parquet -> table    ~10s
python scripts/run_simulation.py                      # 10,000 estimates    ~46s
python scripts/run_naive_estimate.py                  # Phase 2             ~10s
python scripts/run_real_analysis.py                   # Phase 4            ~4 min
python scripts/run_did.py                             # Phase 5             ~30s
python scripts/build_figures.py                       # figures              ~5s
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

**99 tests** (`pytest`) and 35 dbt tests. Every seed fixed; re-running reproduces
all 21 artefacts.

---

## Engineering notes

The pipeline is **ELT with one transform before the load**: Polars sessionizes 32M
events to Parquet, dbt reads that in place through DuckDB and builds index dates,
covariates and the outcome window in SQL, then Python estimates.

```
data/raw/ratings.csv ──► Polars ──► Parquet ──► dbt/DuckDB ──► analysis_users
   32M ratings           ~25s       4 files     11 models       ~50k users
                                                35 tests
```

**Why the file boundary.** Covariate leakage is the highest-consequence silent bug
available here, so every intermediate is inspectable on disk rather than passed in
memory. The dbt half is SQL because "which rows, which joins, which filters" is
easier to review — and to test — as models.

### The four Phase 0 decisions

| Decision | Choice | Why |
|---|---|---|
| Polars → dbt handoff | Parquet on disk | Every intermediate inspectable when a number looks wrong |
| DuckDB concurrency | Tag-based limit of 1 on writers | Single-writer lock. **Verified** — zero overlaps across four writer steps |
| Causal library | **causalml**, not DoWhy | DoWhy's PSM exposes no caliper, ratio or replacement — the pre-registered spec is inexpressible in it |
| Sample cap | 50,000 users, seed 20260731 | Matching is O(n_treated × n_control) |

### Selected problems found by building it

A study is only as good as the bugs it caught. These were found by instrumentation
rather than luck:

- **The control index rule was mis-specified.** Adoption timing depends on activity
  (corr −0.31), but the draw was unconditional — indexing low-activity controls too
  early and high-activity ones too late, distorting the main confounder in *opposite
  directions at the two ends*. Invisible to any mean-based check. Found via the
  eligibility funnel; later priced by the simulation at 0.215 bias.
- **A test that passed vacuously.** Every invariant test here has been deliberately
  broken to confirm it can fail. One "verification" turned out to have been
  **skipped**, not passed — green-vs-red is not the signal; ran-vs-skipped is.
- **A failing test that was the test's fault.** A bootstrap test asserted that a
  single fixed-seed interval contains the truth. Seed 7 drew a sample 2.55 SE off,
  so a *correct* 95% interval should miss it. Coverage is a property of a procedure
  across datasets, never of one interval.
- **Silent alerting.** The failure sensor ticked every 30 seconds for an hour and
  reported nothing: `monitor_all_code_locations` defaults to off, so every failure
  was detected and then filtered out before the alert code ran. Now pinned by a
  test, because the symptom of a regression is *silence*.
- **A stale number in this file.** The DiD statistic was quoted from a manual run;
  the orchestrated asset later re-ran it and the value moved. Every headline number
  is now pinned to its results file by a test.

Full phase-by-phase record, including every decision and its reasoning, in
**[docs/BUILD_LOG.md](docs/BUILD_LOG.md)**.

### Stack

Python 3.11 · DuckDB 1.5.5 · Polars 1.43 · dbt-core 1.11 / dbt-duckdb 1.10 ·
Dagster 1.13 · causalml 0.15.3 · scikit-learn 1.9 · statsmodels 0.14.6

All pinned in `requirements.txt`, `pip check` clean. **No LLM calls anywhere in
this project — zero API cost.**

Two dependency conflicts worth recording, because a naive install of the stated
stack produces a broken environment that still imports: `dagster-dbt` requires
`dbt-core<1.12`, so installing the latest dbt-core silently backtracks Dagster to a
2023 release that crashes on pendulum 3; and `causalml≥0.16` declares a `black`
dependency whose `pathspec` requirement contradicts dbt-core's.

---

## Repository

```
README.md              this file — the study
LICENSE                MIT (code and analysis); data is not redistributed
PREREGISTRATION.md     the plan, committed before any estimate existed
LIMITATIONS.md         12 substantive limitations, 5 engineering
docs/BUILD_LOG.md      phase-by-phase record of how it was built

configs/               study parameters — single source of truth
endogeneity/           simulate · propensity · balance · sensitivity · did · metrics
dbt_project/           11 models, 35 tests
dagster_defs/          assets, checks, schedule, failure alerting
scripts/               one entry point per phase
tests/                 99 tests
results/               every estimate, every replicate, figures
```

---

## Data and attribution

**MovieLens 32M**, GroupLens Research, University of Minnesota —
<https://grouplens.org/datasets/movielens/32m/>. Research use with citation;
redistribution not permitted, so raw data is never committed
(`scripts/download_data.py` fetches it).
**RetailRocket ecommerce dataset** — evaluated and rejected in Phase 0,
CC BY-NC-SA 4.0.

> F. Maxwell Harper and Joseph A. Konstan. 2015. *The MovieLens Datasets: History
> and Context.* ACM Transactions on Interactive Intelligent Systems 5, 4: 19:1–19:19.
