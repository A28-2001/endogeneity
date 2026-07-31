# Endogeneity

**How much of a product metric survives when you correct for who selected into it.**

---

## 0. Read this first

This document is the complete build specification. It is written to be handed to Claude Code and executed phase by phase.

Three rules govern every decision below:

1. **The deliverable is a study with findings, not a product.** No UI. No dashboard app. No general-purpose causal inference library. A reader should open the README, understand the question, see the evidence, and act on the conclusion.
2. **A null result is a legitimate outcome.** If the naive and corrected estimates agree, that is a finding and it gets reported as one. Do not tune the analysis toward a bigger gap.
3. **The simulation must be able to break the method.** If every simulated condition is one matching handles well, the study is circular and worthless. This is the single most important design constraint in this document. See section 5.

---

## 1. The research question

Product teams routinely conclude that a feature causes retention because users of that feature retain better. But nobody was assigned to use the feature. Users chose it, and the users who choose are already the more engaged ones. The headline number therefore mixes real causal effect with pure selection.

In econometric terms the treatment variable is **endogenous**: it is determined inside the same system that determines the outcome, so it correlates with the error term and the coefficient is biased.

**Primary question:**
> Under what conditions do observational causal methods recover a known true effect, and how large is the gap between the naive correlational estimate and the corrected estimate?

Three sub-questions:

- **RQ1 (recovery).** On simulated data with a known planted effect, how accurately do propensity score matching and difference-in-differences recover it, compared to the naive estimate?
- **RQ2 (breakdown).** Under what conditions do these methods fail? Specifically: unobserved confounding, non-linear treatment assignment, and poor overlap.
- **RQ3 (application).** Applied to a real event dataset, how large is the gap between the naive and corrected estimates, and how robust is that gap to specification choices?

---

## 2. Positioning

This is not a causal inference library. DoWhy, causalml, and EconML already exist.

What is uncommon here:

- Ground truth via simulation, which causal inference normally lacks, making method accuracy measurable rather than assumed
- Deliberate stress testing designed to make the methods fail, not just succeed
- Pre-registration of a primary specification before any estimate is produced
- A sensitivity grid reporting the range across specifications rather than one clean number
- Formal treatment of the unobserved confounder question via E-values
- Production orchestration, so the pipeline runs unattended with freshness checks

**One-line pitch:**
> Teams treat correlational product metrics as causal evidence. This measures how wrong that is, and under what conditions the standard corrections stop working.

---

## 3. Constraints and stack

**Everything must be free.** Verify current terms on day one.

| Layer | Tool | Role |
|---|---|---|
| Language | Python 3.11+ | |
| Engine | DuckDB | Analytical engine, in-process, no server |
| Storage | Parquet | Raw and intermediate event storage |
| Event transformation | Polars | Sessionization, gap computation, user timelines |
| Modeling layer | dbt Core (dbt-duckdb adapter) | Cohort and outcome tables, tests |
| Statistics | statsmodels, scipy, numpy | DiD, event study, simulation |
| Causal framework | DoWhy or causalml | Matching and estimation. Choose one in Phase 0 |
| Propensity model | scikit-learn | Logistic regression primarily |
| Orchestration | Dagster | Scheduling, asset lineage, freshness checks |
| Output | Looker Studio | Results view |
| Version control | Git, GitHub | Includes the pre-registration commit |

**No LLM calls anywhere in this project.** Zero API cost.

**Do not use** EconML's advanced estimators, causal forests, or any deep learning method. Sample sizes here do not justify them, and complexity you cannot defend in an interview is worse than none.

---

## 4. Phase 0 decisions. Make these before writing analysis code.

These four choices cause friction all the way through if deferred.

### 4.1 The Polars to dbt handoff

Polars produces the sessionized event tables. dbt reads from DuckDB. Decide the boundary now.

**Recommended:** Polars writes Parquet to `data/intermediate/`. dbt sources read those Parquet files directly via DuckDB's `read_parquet()`. Clean separation, no in-memory coupling, and every intermediate is inspectable on disk.

**Alternative:** register the Polars DataFrame directly into a DuckDB connection. Faster, but couples the two layers and makes debugging harder.

Pick one, write it in the README, do not mix.

### 4.2 DuckDB concurrency under Dagster

**DuckDB is single-writer.** If Dagster materialises assets in parallel and two attempt to write to the same `.duckdb` file, it will lock and fail.

**Fix, apply from the start:** configure the Dagster job to run DuckDB-writing assets with concurrency limited to 1, using an op-level concurrency tag or a single-threaded executor for that asset group. Alternatively give each asset group its own database file. Decide now, not at Phase 6.

### 4.3 Sample size cap

Naive matching implementations are O(n²) in the control pool. Large event datasets will not complete.

**Cap the analysis population at 50,000 users.** Sample with a fixed seed. Record the sampling fraction and state it in limitations. If matching is still slow, drop to 20,000. The statistical conclusions do not need more, and runtime that eats a weekend is a project risk.

### 4.4 DoWhy or causalml

Spend thirty minutes on both, then commit. DoWhy has a cleaner causal-graph API and better identification-assumption tooling. causalml has stronger matching implementations and uplift methods. Either is defensible. Do not use both.

---

## 5. The simulation. Read this section twice.

### 5.1 Why simulation is necessary, not a shortcut

Causal inference has no ground truth. You never observe the counterfactual. If a matched estimate says 12%, you cannot prove 12% is correct.

Simulating data with a planted effect gives you ground truth. You then measure which method recovers it. This is standard practice in causal inference methods research, so the synthetic component here is methodologically required rather than a convenience.

### 5.2 The circularity trap. This is the critical design constraint.

**The failure mode:** you generate data with a confounding structure, then apply a method that corrects for exactly that structure. Of course it recovers the truth. You have proven your method works on data you designed to be fixable by your method. That result is worthless and a sharp reviewer will say so immediately.

**The fix: simulate conditions where the methods should fail.**

The data generating process must be parameterised so you can vary:

| Condition | What it tests |
|---|---|
| Observed confounding only | Baseline. Matching should recover truth here. |
| **Hidden confounding** | A confounder is generated and drives both treatment and outcome, but is NOT passed to the matcher. Matching should fail, and by a predictable amount. |
| **Non-linear assignment** | Treatment probability is a non-linear function of covariates while the propensity model is logistic. Tests misspecification. |
| **Poor overlap** | Treatment probability approaches 1 for high-engagement users, so comparable controls barely exist. Tests positivity. |
| **Small true effect** | Planted effect near zero. Tests whether the method manufactures an effect that isn't there. |
| **Zero true effect** | Planted effect exactly zero. Any non-zero recovered estimate is pure bias. This is the most important single condition. |

**The finding becomes:** matching recovers the planted effect within X percentage points under observed confounding, degrades predictably as hidden confounding strengthens, and breaks entirely under poor overlap. That is non-circular and it is a genuinely useful result.

### 5.3 Data generating process

Generate at the user level:

```
For each simulated user i:
  engagement_i        ~ latent trait, continuous          (the confounder)
  hidden_trait_i      ~ second latent trait               (hidden in some conditions)
  covariates_i        ~ observable proxies for engagement, noisy
  P(treat_i)          = f(engagement_i, hidden_trait_i)   (f linear or non-linear by condition)
  treat_i             ~ Bernoulli(P(treat_i))
  baseline_outcome_i  = g(engagement_i, hidden_trait_i)
  outcome_i           = baseline_outcome_i + TRUE_EFFECT * treat_i + noise
```

`TRUE_EFFECT` is the planted value. It is what every method is scored against.

**Rules:**
- Fixed seed for every run. Non-negotiable.
- Generate at least 500 replicates per condition so you can report bias and variance, not a single draw.
- Store every replicate's estimates, not just summary statistics. You will want to re-analyse without re-simulating.
- The `hidden_trait` is generated always but only passed to the matcher in some conditions. That switch is the core of RQ2.

### 5.4 What you report from the simulation

For each condition and each method:

- **Bias:** mean estimate minus true effect
- **RMSE:** root mean squared error across replicates
- **Coverage:** proportion of 95% confidence intervals containing the true effect. Should be near 0.95. If it is 0.60, the intervals are lying.
- **Type S error rate** where relevant: proportion of estimates with the wrong sign

Coverage is the metric most people omit and it is the most diagnostic. An estimator that is roughly unbiased but has 60% coverage is dangerous, because every individual analysis using it will look more certain than it is.

---

## 6. Pre-registration

**Complete this and commit to Git BEFORE producing any estimate on real data.** Timestamped in commit history. This is what separates the project from post-hoc storytelling.

Create `PREREGISTRATION.md`:

```
## Primary hypothesis
H1: The naive correlational estimate of the treatment effect exceeds the
    propensity-matched estimate.

## Primary specification (real data)
Estimator: propensity score matching, 1:1 nearest neighbour, with replacement,
caliper 0.2 standard deviations of the logit of the propensity score.
Propensity model: logistic regression on the pre-treatment covariate set
defined in configs/covariates.yaml.
Outcome: [define exactly, including the measurement window]
Index date: adoption date for treated, matched index date for controls.

## Primary metric
Difference in outcome between matched treated and matched control units.

## Secondary specification
Difference-in-differences on a single adoption cohort, with parallel trends
assessed by event study on at least 4 pre-treatment periods.

## Sensitivity grid
The following are exploratory and reported as a range, not as hypothesis tests:
caliper width {0.1, 0.2, 0.5}, matching ratio {1:1, 1:3}, with and without
replacement, propensity model {logistic, shallow gradient boosting}.

## Unobserved confounding
E-value reported for the primary estimate and for the lower confidence bound.

## Simulation conditions
Pre-specified in configs/simulation.yaml before the simulation is run.
TRUE_EFFECT values and condition definitions are fixed in advance.

## Significance threshold
alpha = 0.05

## What would falsify H1
A matched estimate equal to or larger than the naive estimate, with the
confidence interval excluding the naive point estimate.
```

---

## 7. Real data

### 7.1 The honest problem

Free event-level datasets with user IDs, timestamps, a clean adoption event, and enough history to observe a retention outcome are scarce. This is a genuine risk and it must be resolved in Phase 0, not discovered in Phase 2.

### 7.2 Primary candidate: RetailRocket ecommerce events

Available on Kaggle. Roughly 2.7 million events over 4.5 months, with `visitorid`, `timestamp`, `event` in {view, addtocart, transaction}, and `itemid`.

**The reframe that makes it work.** There is no "feature" in an ecommerce log. Reframe the question to fit the data honestly:

> Does a user's first add-to-cart cause increased subsequent purchasing, or do users who were already going to purchase simply add to cart first?

- **Treatment:** first add-to-cart event
- **Index date:** timestamp of that first add-to-cart. For matched controls, the equivalent index date is derived from their matched treated unit's relative timing.
- **Outcome:** transactions in the N days following the index date, and return visit count
- **Pre-treatment covariates:** view count, distinct items viewed, session count, days active, average session length, all measured strictly before the index date

This is a real product analytics question with the identical confounding structure. State the reframe explicitly in the README. Do not pretend it is a feature adoption study.

### 7.3 Fallbacks, in order

1. **Kaggle "eCommerce behavior data from multi-category store."** Same structure, much larger, requires aggressive sampling.
2. **MovieLens with timestamps.** Treatment could be first rating in a given genre. Weaker framing, but the data is clean and well documented.
3. **Simulation only.** If no real dataset supports the question honestly, drop the application half and ship a pure methods study. This is a legitimate and defensible outcome. A methods paper with rigorous simulation is worth more than a forced application on data that does not fit.

**Decide in Phase 0.** Inspect the data before committing. Do not build two phases on an assumption.

### 7.4 Data handling rules

- Never commit raw dataset files. Commit a download script.
- Fixed seed for all sampling.
- Verify the event log actually contains repeat users with sufficient history. If most users appear once, the retention question is unanswerable and you need a different dataset.

---

## 8. Methodological requirements

These are the things whose absence a reviewer would notice immediately.

### 8.1 Immortal time bias. Gets everything wrong if mishandled.

If treated users are defined as anyone who ever adopted, and the outcome is measured from account creation, then treated users had to survive long enough to adopt. That alone guarantees better retention before any causal effect exists.

**Requirement:** measure the outcome from the **index date**, not from account creation. Treated users get their adoption date. Matched controls get an equivalent index date derived from their matched treated unit. Users who did not survive to the index date are excluded from both arms symmetrically.

Write a unit test that verifies no outcome observation precedes its index date.

### 8.2 Common support and positivity

Matching requires that for every treated unit a comparable control exists. If the most engaged users all adopted, there is nobody to match them to.

**Requirement:**
- Plot the propensity score distributions for treated and control on the same axes
- Identify the region of common support
- Trim units outside it, and **report how many were trimmed**
- If more than roughly 15% of treated units are trimmed, the population has a positivity problem and the estimate applies only to a restricted subpopulation. Say so.

### 8.3 Balance diagnostics. Mandatory.

After matching, you must demonstrate that covariates are actually balanced. Matching that does not achieve balance has done nothing.

**Requirement:**
- Standardised mean difference for every covariate, before and after matching
- A love plot showing both
- Target: absolute standardised mean difference below 0.1 after matching
- If any covariate remains above 0.1, report it and discuss

### 8.4 E-values for unobserved confounding

Matching cannot remove confounding from variables you did not observe. This is the permanent limitation.

**Requirement:** compute the E-value for the primary estimate and for the confidence bound closest to the null. The E-value answers: how strong would an unmeasured confounder's association with both treatment and outcome need to be, on the risk ratio scale, to explain away the observed effect?

The sentence you want to be able to say: "an unmeasured confounder would need to roughly double the odds of both adoption and the outcome to explain this away, which is larger than any observed covariate's association."

### 8.5 Staggered adoption and DiD

Standard two-way fixed effects difference-in-differences is provably biased when units adopt treatment at different times.

**Requirement:** restrict the primary DiD to a **single adoption cohort**, users who adopted within one defined window. State the limitation. Note in the README that modern staggered-adoption estimators exist and why you did not use them, namely that a single-cohort design is simpler to defend and adequate for this question.

### 8.6 Parallel trends

DiD assumes both groups would have moved in parallel absent treatment. This is an assumption, not a fact.

**Requirement:** event study plot with at least four pre-treatment periods. If pre-treatment trends visibly diverge, DiD is invalid for this application and you report that rather than proceeding.

### 8.7 Placebo test

**Requirement:** run the entire primary specification on a fake index date set well before any real adoption occurred. The estimated effect should be near zero. If it is not, something in the pipeline is manufacturing an effect and you must find it before trusting any real result.

This test catches an entire class of silent pipeline bugs.

---

## 9. Repository structure

```
endogeneity/
├── README.md                       # The study writeup. Main deliverable.
├── PREREGISTRATION.md              # Committed before any real-data estimate
├── LIMITATIONS.md
├── requirements.txt                # Pinned versions
├── .gitignore                      # Excludes data/, *.duckdb
│
├── configs/
│   ├── simulation.yaml             # Conditions, TRUE_EFFECT values, replicate count
│   ├── covariates.yaml             # Pre-treatment covariate set
│   └── matching.yaml               # Primary spec plus sensitivity grid
│
├── scripts/
│   ├── download_data.py
│   ├── inspect_data.py             # Phase 0 viability check
│   ├── run_simulation.py
│   ├── run_real_analysis.py
│   └── build_report.py
│
├── endogeneity/
│   ├── events.py                   # Polars sessionization, timelines
│   ├── simulate.py                 # Data generating process
│   ├── propensity.py               # Model, matching, trimming
│   ├── balance.py                  # SMD, love plot
│   ├── did.py                      # DiD, event study
│   ├── sensitivity.py              # E-values, specification grid
│   └── metrics.py                  # Bias, RMSE, coverage
│
├── dbt_project/
│   ├── models/
│   │   ├── staging/
│   │   ├── intermediate/
│   │   └── marts/
│   └── tests/
│
├── dagster_defs/
│   ├── assets.py
│   ├── checks.py                   # Freshness and data quality asset checks
│   └── schedules.py
│
├── results/
│   ├── simulation_results.parquet  # Every replicate, not summaries
│   ├── real_estimates.csv
│   ├── balance.csv
│   ├── sensitivity_grid.csv
│   └── figures/
│
└── tests/
    ├── test_index_dates.py         # Immortal time guard
    ├── test_simulation.py          # DGP recovers truth in trivial case
    └── test_matching.py
```

---

## 10. Build phases

### Phase 0. Setup and viability. ~3 hours

- [ ] Create repo, initialise Git, pinned `requirements.txt`
- [ ] Install DuckDB, Polars, dbt-core, dbt-duckdb, Dagster, statsmodels, scikit-learn
- [ ] **Decide the Polars to dbt handoff** per 4.1. Write it in the README.
- [ ] **Configure Dagster DuckDB concurrency to 1** per 4.2. Do this now.
- [ ] **Choose DoWhy or causalml** per 4.4. Thirty minutes maximum.
- [ ] Download the candidate dataset and run `inspect_data.py`
- [ ] **Viability check.** Confirm: repeat users exist, history is long enough to observe an outcome after an index date, and an adoption event can be defined. If any fails, move to the next fallback in 7.3 immediately.

**Exit criteria:** the four decisions are written down, and you have confirmed on real data that the question is answerable. Do not proceed on assumption.

---

### Phase 1. Event modeling. ~10 hours

Your largest new-skill phase. Polars and DuckDB are both new to you.

- [ ] Load raw events into Polars, write Parquet
- [ ] Sessionize: assign session IDs using a 30-minute inactivity gap. Window functions over user and timestamp.
- [ ] Build per-user timelines: cumulative event counts, distinct items, session counts, active days
- [ ] Identify the adoption event per user and its timestamp
- [ ] **Compute all covariates strictly before the index date.** Any covariate leaking post-index information invalidates everything downstream.
- [ ] Build the outcome table, measured in a fixed window after the index date
- [ ] dbt models: staging, intermediate, marts
- [ ] dbt tests: not-null and unique on user keys, accepted values on event types, a singular test asserting no covariate uses post-index data
- [ ] Cap the population at 50,000 users, fixed seed

**Exit criteria:** a user-level analysis table with treatment flag, index date, pre-treatment covariates, and outcome. Every covariate verifiably pre-index.

---

### Phase 2. Naive estimate. ~4 hours

- [ ] Compute the unadjusted difference in outcome between adopters and non-adopters
- [ ] Compute it the way a product team would: simple group comparison, no adjustment
- [ ] Confidence interval via bootstrap
- [ ] Save it. This is the number everything else is measured against.

**Exit criteria:** the naive estimate, with an interval, stored in `results/`.

---

### Phase 3. Simulation harness. ~12 hours

The core of the study. Budget generously.

- [ ] Implement the DGP per 5.3, fully parameterised
- [ ] Implement all six conditions per 5.2, including the hidden-confounding switch
- [ ] **Trivial-case test:** with zero confounding and a known effect, the naive estimate must recover the truth. If it does not, the DGP is wrong. Write this as a unit test.
- [ ] Run 500 replicates per condition, fixed seeds
- [ ] Store every replicate's estimate, not summaries
- [ ] Compute bias, RMSE, and **coverage** per 5.4

**Exit criteria:** simulation results showing where each method recovers truth and where it fails. The zero-true-effect condition must be included.

---

### Phase 4. Propensity matching. ~12 hours

- [ ] Fit the propensity model on pre-treatment covariates
- [ ] **Plot propensity distributions and identify common support** per 8.2
- [ ] Trim outside common support, report the count
- [ ] Match per the pre-registered primary specification
- [ ] **Balance diagnostics: SMD before and after, love plot** per 8.3
- [ ] Estimate the treatment effect with a bootstrap interval
- [ ] Run the full sensitivity grid, report the range
- [ ] **Compute E-values** per 8.4
- [ ] **Run the placebo test** per 8.7

**Exit criteria:** a matched estimate with balance demonstrated, common support reported, sensitivity range, E-value, and a passing placebo test.

---

### Phase 5. Difference-in-differences. ~8 hours

- [ ] Restrict to a single adoption cohort per 8.5
- [ ] Build the panel: pre and post periods per user
- [ ] **Event study plot with at least 4 pre-treatment periods** per 8.6
- [ ] Assess parallel trends. If violated, report it and do not proceed to the DiD estimate.
- [ ] Estimate DiD with clustered standard errors
- [ ] Compare against the matched estimate

**Exit criteria:** a DiD estimate with parallel trends explicitly assessed, or a documented reason it was not estimated.

---

### Phase 6. Dagster orchestration. ~8 hours

- [ ] Define assets: raw events, sessionized events, covariates, outcomes, estimates
- [ ] Wire dbt models as Dagster assets via `dagster-dbt`
- [ ] **Concurrency limited to 1 for DuckDB writers** per 4.2
- [ ] Asset checks: row count thresholds, null rate bounds, index date integrity
- [ ] **Freshness policy** on the source asset
- [ ] Idempotency: re-running any asset must produce identical output. Test it.
- [ ] Retry policy with backoff
- [ ] Failure alerting: a Dagster sensor logging to file or console is sufficient
- [ ] A daily schedule

**Exit criteria:** `dagster dev` runs the full graph, checks pass, and re-running produces byte-identical results.

---

### Phase 7. Reporting. ~8 hours

- [ ] Export results to Looker Studio
- [ ] Report pages: simulation recovery by condition, naive versus corrected on real data, balance, sensitivity range, event study
- [ ] Write the README as a research writeup per section 11
- [ ] Write limitations honestly, including everything in section 12

**Exit criteria:** a reader understands the question, the evidence, and the conclusion without asking you anything.

---

**Total: 55 to 65 hours.**

---

## 11. README structure

The README **is** the deliverable. Write it like a paper.

```
# Endogeneity

One-sentence summary.

## The question
Why teams get this wrong. The gym membership intuition, or the promotion
example. Make the confound obvious before introducing any method.

## Headline findings
Three or four bullets, with intervals. Lead with the most surprising.

## Method
Simulation design and conditions. Real data and the reframe. Matching
specification. Link to PREREGISTRATION.md.

## Results
### RQ1: Do the methods recover a known effect?
### RQ2: Where do they break?
### RQ3: How large is the gap on real data?

## What this means in practice
When a naive product metric is roughly trustworthy, and when it is not.

## Limitations
Everything in section 12. State them plainly.

## Reproducing
Setup, run instructions, expected runtime.
```

---

## 12. Limitations to state explicitly

Do not hide any of these. Naming your own weaknesses is more credible than omitting them.

- Matching corrects only for observed confounders. The E-value quantifies how strong a hidden one would need to be, but cannot rule it out.
- The real-data framing is a reframe. Add-to-cart is not feature adoption. State what it actually is.
- Single adoption cohort for DiD, which avoids the staggered treatment problem but limits generalisability.
- Sample capped for tractability. Report the fraction.
- Simulation conditions are chosen, not exhaustive. Other failure modes exist.
- If common support trimming removed a material share of treated units, the estimate applies to a restricted subpopulation.
- Observational methods estimate association under assumptions. They do not prove causation.

---

## 13. Non-negotiables checklist

Confirm every item before publishing.

**Design**
- [ ] Pre-registration committed before any real-data estimate
- [ ] Simulation includes at least one condition where the method should fail
- [ ] Simulation includes a zero-true-effect condition
- [ ] Coverage reported, not just bias

**Correctness**
- [ ] All covariates verifiably measured before the index date
- [ ] Unit test asserting no outcome precedes its index date
- [ ] Trivial-case simulation test passes
- [ ] Placebo test on a pre-adoption index date returns approximately zero

**Matching validity**
- [ ] Common support plotted and trimming reported
- [ ] Standardised mean differences reported before and after
- [ ] Love plot included
- [ ] E-value computed for the estimate and the confidence bound

**DiD validity**
- [ ] Single adoption cohort
- [ ] Event study with at least 4 pre-treatment periods
- [ ] Parallel trends explicitly assessed, not assumed

**Engineering**
- [ ] Dagster DuckDB concurrency limited to 1
- [ ] Idempotency verified by re-running
- [ ] Freshness checks configured
- [ ] Fixed seeds throughout
- [ ] Pinned dependencies
- [ ] No raw data committed

---

## 14. The 90-second story

**Write this before writing code. Build toward it.**

> Product teams constantly conclude that a feature causes retention because the people who use it retain better. But nobody assigned anyone to that feature. Users chose it, and the ones who choose were already the engaged ones. In econometrics that's called endogeneity, the treatment is determined inside the same system as the outcome.
>
> So I wanted to know two things. How wrong is the naive number, and do the standard corrections actually work.
>
> The second question is harder than it sounds, because causal inference has no ground truth. You never see the counterfactual. So I simulated data with a known effect planted in it, and deliberately included conditions where the correction should fail: hidden confounding the matcher never sees, non-linear treatment assignment, and poor overlap where comparable controls barely exist. That last part matters, because if you only simulate conditions your method handles, you've proven nothing.
>
> [Insert your simulation finding here. Example shape: matching recovered the planted effect within two points under observed confounding, but under hidden confounding it retained roughly forty percent of the bias, and confidence interval coverage dropped from ninety-four to sixty-one percent. So the intervals were lying long before the point estimate looked wrong.]
>
> Then I applied the validated specification to a real event dataset. [Insert the naive versus corrected gap.] I pre-registered the specification before running it, reported the range across twelve alternative specifications rather than one clean number, and computed an E-value so I could say how strong a hidden confounder would need to be to explain the result away.
>
> The practical takeaway is that the naive number isn't just imprecise, it's systematically inflated by exactly the thing that makes the product decision feel obvious.

**If you cannot tell this story crisply, the repo existing does not help you.**

---

## 15. Failure modes

| Risk | Mitigation |
|---|---|
| Circular simulation proving nothing | Conditions where the method must fail. Section 5.2. This is the top risk. |
| Real dataset does not support the question | Viability check in Phase 0. Fallbacks in 7.3. Simulation-only is acceptable. |
| Immortal time bias silently inflates everything | Index date discipline plus a unit test. Section 8.1. |
| Covariate leakage from post-index data | dbt singular test. Phase 1. |
| Matching achieves no balance | SMD and love plot mandatory. Section 8.3. |
| Positivity violation ignored | Common support plot and trimming report. Section 8.2. |
| DuckDB lock under parallel Dagster assets | Concurrency 1, set in Phase 0. |
| Matching runtime explodes | Cap at 50,000 users. Section 4.3. |
| Specification search dressed as a result | Pre-registered primary, grid reported as a range. |
| Pipeline manufacturing an effect | Placebo test. Section 8.7. |
| Scope creep into a causal inference library | The deliverable is a study. Refuse library work. |
| Building instead of applying and interviewing | Build alongside the job search, not instead of it. |
