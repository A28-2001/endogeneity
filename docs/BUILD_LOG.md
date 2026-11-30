# Build log

The phase-by-phase record of how this study was built: every decision with its
reasoning, every diagnostic that was run, and every bug found along the way.

This was the README until Phase 7, when the README became the research report
that `endogeneity_project_spec.md` §11 specifies. It is the detail a reader wants
*after* the report has convinced them to care, and the engineering record an
interviewer would ask about.

**Kept as written at the time.** Some numbers and wording below were corrected later, on
2026-11-26 and 2026-11-30. Where this log and the README differ, the README is current.
The corrections are listed there and in `PREREGISTRATION.md` §14. One example: the Phase 5
section counts three diagnostics, but the event study compares the arms before matching,
so it cannot show what matching left behind. Another: the Stack section lists causalml and
statsmodels, and section 3 picks causalml, but no code in this repository imports either.
A third: every matched number below comes from a propensity model that had not been solved
to the end, which is why the README's are different.

---

# Endogeneity

**How much of a product metric survives when you correct for who selected into it.**

Product teams routinely conclude that a feature causes retention because users of
that feature retain better. But nobody was assigned to the feature. Users chose
it, and the users who choose are already the more engaged ones. The headline
number therefore mixes real causal effect with pure selection.

> **Primary question.** Under what conditions do observational causal methods
> recover a known true effect, and how large is the gap between the naive
> correlational estimate and the corrected estimate?

---

## Status

| Phase | State |
|---|---|
| **Phase 0 — setup and viability** | **Complete.** Verdicts below. |
| **Phase 1 — event modeling** | **Pipeline built.** raw → Polars → Parquet → dbt → analysis table. |
| **Pre-registration** | **Committed** (`cb281cf`) before any estimate existed. |
| **Phase 2 — naive estimate** | **Complete.** The benchmark number, below. |
| **Phase 3 — simulation** | **Complete.** 10 conditions, 10,000 estimates. |
| **Phase 4 — matching** | **Complete.** Estimate, balance, grid, E-values, placebo. |
| **Phase 5 — DiD** | **Complete.** Not estimable: parallel trends violated. |
| **Phase 6 — orchestration** | **Complete.** Dagster graph, checks, idempotency verified. |
| Phase 7 — reporting | Not started. |

Two datasets were inspected with the same script and the same thresholds:

| Dataset | Treatment | Verdict |
|---|---|---|
| RetailRocket ecommerce | first add-to-cart | **FAIL** (2 of 5 thresholds, plus two structural defects) |
| **MovieLens 32M** | **first rating in a genre** | **PASS (5 of 5)** — selected |

Full numbers in `results/phase0_viability_*.json`.

---

## The four Phase 0 decisions

### 1. Polars → dbt handoff: **Parquet on disk**

Polars writes sessionized/intermediate tables to `data/intermediate/*.parquet`.
dbt sources read them through DuckDB's `read_parquet()`.

*Why.* Clean separation with no in-memory coupling between the two layers, and
every intermediate is inspectable on disk when a number looks wrong. The
alternative — registering Polars DataFrames straight into a DuckDB connection —
is faster but couples the layers and makes debugging materially harder. Given
that covariate leakage (§8.1, §Phase 1) is the highest-consequence silent bug in
this project, being able to open any intermediate and check it is worth more than
the speed. **This project does not mix the two approaches.**

### 2. DuckDB concurrency under Dagster: **tag-based limit of 1 on writers**

Configured now, in `dagster_defs/concurrency.py`, not deferred to Phase 6.

DuckDB takes an exclusive lock on the database file, so two parallel
DuckDB-writing assets will fail the run. Assets that write DuckDB carry the
`endogeneity/duckdb_writer` tag, and the executor caps tagged ops at one in
flight:

```python
ENDOGENEITY_EXECUTOR = multiprocess_executor.configured({
    "max_concurrent": 4,
    "tag_concurrency_limits": [
        {"key": "endogeneity/duckdb_writer", "value": "true", "limit": 1},
    ],
})
```

*Why this over a single-threaded executor.* Serialising the whole job would also
serialise the simulation, which is embarrassingly parallel across replicates and
is the most compute-heavy part of the study (500 replicates × 6 conditions). The
tag limit serialises only what actually contends for the lock.

### 3. Causal library: **causalml** (not DoWhy)

Both were installed and run against a known planted effect before choosing
(bake-off in the scratch environment; DoWhy 0.14 and causalml both recovered a
planted effect of 2.0 — DoWhy 2.19, causalml 1.85).

**The decision came down to one thing: DoWhy's PSM estimator cannot express the
pre-registered primary specification.** The spec (§6) fixes the primary estimator
as *1:1 nearest neighbour, with replacement, caliper 0.2 SD of the logit of the
propensity score*, and the sensitivity grid varies caliper {0.1, 0.2, 0.5},
ratio {1:1, 1:3}, and with/without replacement.

| Knob the spec requires | causalml `NearestNeighborMatch` | DoWhy `PropensityScoreMatchingEstimator` |
|---|---|---|
| caliper | `caliper=` | not exposed |
| matching ratio | `ratio=` | not exposed |
| with/without replacement | `replace=` | not exposed |
| SMD balance table | `create_table_one()` | not provided |

DoWhy's exposed constructor arguments are about significance testing and the
propensity model; caliper, ratio, and replacement are simply not parameters. The
entire sensitivity grid — a headline deliverable — would have to be hand-rolled
against DoWhy anyway.

causalml's caliper is implemented as `caliper × std(score_col)`, so passing
`logit(ps)` as the score column expresses "0.2 standard deviations of the logit
of the propensity score" natively, exactly as pre-registered.

*What is given up.* DoWhy's refutation suite and its causal-graph identification
API are genuinely nicer, and its placebo refuter worked well in the bake-off. But
§8.7's placebo test is a specific, different thing — re-running the primary
specification on a fake pre-adoption index date — which is hand-written against
the real data either way. Identification assumptions are documented in
`PREREGISTRATION.md` rather than encoded in a graph object.

Verified working: matching on `logit(ps)` with `caliper=0.2, replace=True,
ratio=1` recovered a planted effect of 2.0 as 2.18, with post-match standardised
mean differences of 0.005 and −0.029 (target: < 0.1).

### 4. Sample cap: **50,000 users, seed 20260731**

Recorded in `configs/study.yaml`. Nearest-neighbour matching is
O(n_treated × n_control); the raw log has ~1.37M never-add-to-cart users, which
is intractable and buys no statistical power. Drops to 20,000 if Phase 4 matching
is still slow. Sampling happens **after** eligibility filtering, never before —
sampling first would silently shrink the treated arm. The realised sampling
fraction gets reported in limitations.

---

## RetailRocket viability check (rejected)

Dataset inspected: **RetailRocket ecommerce events**, 2,756,101 events,
1,407,580 visitors, 2015-05-03 → 2015-09-18 (138 days).
Script: `scripts/inspect_data.py`. Output: `results/phase0_viability_retailrocket.json`.

Data quality was clean: zero duplicate rows, zero null keys, exactly three event
types, `transactionid` present on all and only `transaction` rows, timestamps
correctly Unix **milliseconds**.

### Verdict against the Step 5 thresholds

| Check | Measured | Pass rule | Grade |
|---|---:|---|---|
| Users with 3+ active days | **2.87%** | > 20% | **FAIL** |
| Users with full 30d pre + 30d post window | 1,124,536 | > 10,000 | PASS |
| Users who ever add to cart | **2.68%** | 10–60% | **FAIL** |
| Control pool (never add to cart) | 1,369,858 | > 20,000 | PASS |
| Post-index transaction rate | 27.53% | > 2% | PASS |

**Overall: FAIL** (3 pass, 0 marginal, 2 fail).

The two PASSes on raw counts are not as reassuring as they look — both are large
only because the denominator includes ~1M drive-by visitors. **71.15% of visitors
have exactly one event in the entire log.**

### Two problems the thresholds do not capture

**1. There is almost no pre-treatment period.** The design measures covariates
strictly before the index date and matches on them. But the median treated user's
first add-to-cart comes **0.00 days** after their very first recorded event, and
77.65% of treated users add to cart within 30 minutes of their first event.
Among treated users who clear the full-window requirement:

| Pre-index history | Treated users | Share |
|---|---:|---:|
| ≥ 1 view | 18,795 | 85.90% |
| ≥ 3 views | 6,004 | 27.44% |
| ≥ 5 views | 2,957 | 13.52% |
| ≥ 2 active days | 2,710 | 12.39% |
| ≥ 3 active days | 738 | 3.37% |

Median pre-index covariates are 1 view, 1 distinct item, 1 session, 1 active day.
Propensity matching on covariates with essentially no variance cannot adjust for
confounding — it would produce a clean-looking love plot that means nothing.

**2. The treatment is a funnel prerequisite for the outcome, not a discretionary
adoption.** Computed from the log:

- 90.2% of users who ever transact also added to cart at some point.
- 89.5% of purchased `(user, item)` pairs were carted first by that same user.

Add-to-cart is a near-mandatory mechanical step on the path to purchase. That is
*not* the same confounding structure as feature adoption, where the treatment is
genuinely optional and the outcome reachable without it. Estimating "does step 2
of the funnel cause step 3" produces a large effect that is partly definitional,
and no amount of matching separates the definitional part from the causal part.
This undercuts the reframe itself, not just the sample sizes.

### Does restricting to engaged users rescue it?

`scripts/inspect_data.py --min-active-days N` re-runs the whole check on a
restricted population:

| Population | 3+ days | Full-window users | Adopt % | Control pool | Post-idx txn | Verdict |
|---|---:|---:|---:|---:|---:|---|
| Full log | 2.87% | 1,124,536 | 2.68% | 1,369,858 | 27.53% | **FAIL** |
| ≥ 2 active days | 28.15% | 123,430 | 8.50% | 131,549 | 36.27% | MARGINAL |
| ≥ 3 active days | 100.00% | 35,492 | 13.92% | 34,833 | 39.60% | PASS |

It does clear the thresholds — but **the restriction is not legitimate as
written.** Filtering on *total* active days conditions on a post-treatment
variable: adding to cart causes further activity, so selecting on activity is
collider stratification and induces exactly the kind of bias this study exists to
measure. The defensible version restricts on *pre-index* activity only, which
leaves **2,710 treated users** with ≥2 pre-index active days. That is a workable
number, but it does not touch problem 2 above.

---

## MovieLens 32M viability check

Re-run of the identical script and thresholds against MovieLens 32M
(32,000,204 ratings, 200,948 users, 1995-01 → 2023-10). Treatment is a user's
**first rating of a movie in a chosen genre**; the outcome is subsequent rating
activity. Quality clean: zero duplicate `(user, movie)` pairs, zero ratings
without a movie row, ratings in [0.5, 5.0], timestamps correctly Unix **seconds**
(converted to ms by the adapter).

### This is a reframe, and it is not feature adoption

MovieLens contains no product feature, so the question is reframed to fit the
data honestly:

> Does a user's first documentary rating cause more subsequent rating activity,
> or do users who were already going to keep rating simply try more genres along
> the way?

Rating a documentary is **genre exploration by an existing user**, not adoption
of a product feature. Three differences a reader should hold onto:

- Nobody was shown a documentary and asked to try it. There is no prompt, no
  onboarding, no launch — only a user browsing a catalogue.
- MovieLens raters are a self-selected population who volunteer film ratings.
  They are not typical product users, and the study period is one platform over
  one decade.
- The treatment is partly a by-product of volume: adoption runs from 8.3% in the
  least-active decile of users to 89.9% in the most active, so "ever rated a
  documentary" is substantially "rated a lot of things."

What carries over to feature adoption is the **confounding structure** — an
optional action, chosen disproportionately by the already-engaged, followed by an
outcome that engagement also drives. That is what makes the methodological
findings transferable. The effect size itself is about MovieLens and documentaries,
and should not be read as an estimate of what any feature does to retention.

### Genre selection

Selection rule, fixed before looking at results: the genre's adoption rate must
fall in the 10–60% pass band, it must be discretionary rather than near-universal,
and mid-band is preferred for a balanced treated/control split. All 19 genres are
reported by `--list-genres`. Only **two** clear the band — everything else is
≥67% because MovieLens users rate broadly:

| Genre | Adopters | % of users |
|---|---:|---:|
| Film-Noir | 83,671 | 41.64% |
| Documentary | 74,356 | 37.00% |
| *(next nearest: Western)* | *134,707* | *67.04%* |

Both were run. **Both pass 5 of 5**, so the verdict is not an artefact of genre choice.

### Verdict (Film-Noir)

| Check | Measured | Pass rule | Grade |
|---|---:|---|---|
| Users with 3+ active days | 29.75% | > 20% | PASS |
| Users with full 30d pre + post window | 200,566 | > 10,000 | PASS |
| Users who ever adopt | 41.64% | 10–60% | PASS |
| Control pool | 117,277 | > 20,000 | PASS |
| Post-index outcome rate | 98.42% | > 2% | PASS |

**Overall: PASS (5 pass, 0 marginal, 0 fail).**

It also fixes both defects that killed RetailRocket:

- **Real pre-treatment covariates.** Median treated user has **35** pre-index
  ratings (RetailRocket: 1 view); 82.29% have ≥10. There is genuine variation to
  build a propensity model on.
- **Treatment is discretionary, not a funnel step.** Rating a Film-Noir movie is
  in no way required to keep rating movies, so the near-definitional
  treatment→outcome path that disqualified add-to-cart is absent.

### Three findings that change the design

Passing all five thresholds did not end the inspection. Three things need
decisions before Phase 1.

**1. The binary outcome is saturated and must be replaced by a count.**
98.42% of treated users have a rating within 30 days of index — and the rate does
not decay with horizon (98.42% at 30d, 98.67% at 90d, 98.77% at 180d, 98.85% at
365d). The reason is that MovieLens users rate in bursts, so the index date
usually sits mid-session and "did they rate again" is almost always yes. A binary
outcome at 98% has essentially no variance to explain.

The **count** outcome is healthy — ratings in the 30 days after index: p25 = 24,
median = 68, p75 = 169, p90 = 341, mean = 140.75. The spec already contemplates
this (§7.2 names "return visit count" alongside a binary), so the primary outcome
should be the post-index rating count, not binary retention.

**2. Strong confounding, with a positivity caveat at the tails.** Adoption rises
monotonically with total rating volume:

| Activity decile | Ratings range | Adoption |
|---|---:|---:|
| 0 (lowest) | 20–25 | 10.5% |
| 4 | 56–73 | 30.3% |
| 6 | 101–138 | 51.3% |
| 8 | 209–364 | 78.7% |
| 9 (highest) | 365–33,332 | 93.2% |

This is exactly the selection structure the study exists to measure, and it is
strong — the naive estimate should be badly inflated. But the top decile is 93.2%
treated and the bottom 10.5%, so comparable controls are thin at both tails.
Deciles 2–8 (~139,000 users, adoption 16.8–78.7%) give a large well-overlapped
middle, comfortably above the 50,000 cap. §8.2's common-support trimming is not a
formality here; the trimmed count must be reported.

**3. DiD (Phase 5) applies to a restricted subpopulation.** §8.6 requires an event
study with ≥4 pre-treatment periods. Counting 30-day periods with activity before
the index date, only **3.41%** of treated users (2,849) clear that bar for
Film-Noir, and 5.07% (3,763) for Documentary. MovieLens's burst structure means
most users simply do not have four distinct periods of prior activity. 2,849 units
is a workable DiD sample, but it is a restricted subpopulation and must be stated
as such. This restriction is on *pre-index* history, so unlike the RetailRocket
activity filter it is a legitimate pre-treatment condition.

**Covariate note.** For MovieLens, pre-index event count and pre-index distinct
items are *perfectly collinear* (both median 35, mean 55.96) because a user rates
each movie at most once. The covariate set in `configs/covariates.yaml` must drop
one and should substitute something genuinely independent — distinct *genres*
rated pre-index is the natural replacement.

---

## Phase 1: the pipeline

```
  data/raw/ratings.csv          32,000,204 ratings, never edited, never committed
         │  EXTRACT + sessionize (Polars, ~25s)
         ▼
  data/intermediate/*.parquet   4 files, 180 MB, byte-identical across re-runs
         │  LOAD -- dbt reads in place via DuckDB read_parquet(), no load step
         ▼
  DuckDB: staging → intermediate → marts        11 models, 33 tests, ~7s
         ▼
  analysis_users                ~50,000 rows: treatment flag, index date,
                                strictly-pre-index covariates, post-index outcome
```

This is **ELT with one transform before the load**. The Parquet files are the
boundary (Phase 0 decision 4.1): everything above them is Polars, everything
below is SQL. Sessionization happens in Polars; index dates, covariates, and the
outcome window happen in dbt, where they are reviewable as models and testable
as assertions rather than buried in Python.

```bash
python scripts/build_events.py --dataset movielens     # raw -> Parquet
python scripts/run_dbt.py build                        # Parquet -> analysis table
python scripts/report_analysis_table.py                # funnel + balance
```

### Two design decisions that were not obvious

**1. Control index dates are relative, stratified by activity.**

Controls never adopt, so they have no natural index date — and without one there
is no pre-period to measure covariates in. Spec §7.2 says to derive it from the
treated unit's *relative timing*, and here that word decides the design:
MovieLens users are active on a median of **one day** across a 28-year span, so
assigning a treated user's *calendar* index date would land outside a control's
active window nearly always and discard the control pool.

The draw is stratified by activity, and that correction mattered. Adoption timing
depends strongly on how much a user rates — heavy raters hit a 353-movie genre
early in their own history, light raters late or never
(`corr(lifetime_n_events, index_rel_position) = −0.31`):

| Activity quintile | Treated: mean relative position | Unconditional draw gave controls |
|---|---:|---:|
| 1 (20–68 ratings) | 0.506 | 0.370 |
| 3 (126–215) | 0.391 | 0.373 |
| 5 (397–33,332) | **0.185** | 0.368 |

An unconditional draw looks fine in aggregate — both arms average ~0.37 — while
indexing low-activity controls **too early** and high-activity controls **too
late**, distorting `pre_event_count` (the primary confounder and main propensity
model input) in *opposite directions at the two ends*. That is worse than a
uniform bias, because it never shows up as a mean shift. Stratifying the draw by
pooled activity decile closes the within-stratum gap to ≤0.01 everywhere, with
zero controls needing the global fallback.

**2. One source of truth for study parameters.**

`configs/study.yaml` holds genre, windows, cap, and seed. `dbt_project.yml`
deliberately defines **no defaults** for them, so a bare `dbt build` fails with
"Required var not found" instead of silently using a stale duplicate. Everything
goes through `scripts/run_dbt.py`, which loads the config and passes it as
`--vars`.

This replaced a real bug: the previous `configs/sampling.yaml` declared
`stratify_by_treatment: true` while the SQL sampled both arms equally — and
nothing read the YAML at all. Fail loud beats fail quiet.

### Correctness

33 tests. The ones that matter are not the not-nulls:

| Test | What it catches |
|---|---|
| `assert_no_covariate_uses_post_index_data` | Covariate leakage (spec §8.1). The silent bug that inflates every downstream estimate while all diagnostics look healthy. |
| `assert_no_outcome_at_or_before_index` | Immortal time bias. |
| `assert_treated_index_is_first_genre_rating` | Join bugs that shift index dates later. |
| `assert_control_index_draw_is_stratified` | Regression of the activity-stratification fix above. |
| `assert_stratum_fallback_is_rare` | `n_activity_strata` too high for a rarer genre. |

**Every invariant test above was verified to actually fail when its invariant is
broken**, rather than being trusted because it was green. Changing the covariate
window from `<` to `<=` flagged all 200,948 rows; forcing the control draw to be
unconditional flagged 8 of 10 strata. A test that cannot fail is worse than no
test, because it buys false confidence.

Two further habits worth naming, since both paid off within a day:

- **`int_analysis_candidates` keeps ineligible rows** rather than filtering them.
  That is how differential attrition stays visible — and it is what surfaced an
  earlier bug where the control-index clamp was dropping low-activity controls
  (5.61% vs 1.47% of treated), shrinking the very treated-vs-control gap the
  study exists to measure.
- **The outcome is never reported by arm.** Spec §6 requires `PREREGISTRATION.md`
  committed before any real-data estimate, so `report_analysis_table.py` reports
  the outcome pooled only. The constraint is enforced in code, not memory.

### Decision grid

All four configurations produce a healthy table; pre-match SMD on
`pre_event_count` is ≈0.58–0.60 in every one, so the confounding is large and
matching has real work to do.

| Config | Eligible | Analysis n | Treated | Adoption |
|---|---:|---:|---:|---:|
| Documentary 30d | 196,233 | 50,096 | 18,556 | 37.04% |
| Documentary 90d | 195,345 | 50,079 | 18,567 | 37.08% |
| Film-Noir 30d | 194,040 | 50,054 | 20,779 | 41.51% |
| Film-Noir 90d | 193,147 | 50,054 | 20,776 | 41.51% |

---

## Phase 2: the naive estimate

**This is the benchmark, not a finding.** It is the number a product team would
report — adopters versus non-adopters, no adjustment for the fact that nobody was
assigned to adopt. It is knowingly confounded. Everything corrected later is
measured against it.

| Estimand | Treated | Control | Estimate | 95% CI |
|---|---:|---:|---:|---|
| **Winsorized mean difference** (primary) | 154.4 | 45.1 | **109.36** | [106.10, 112.61] |
| Raw mean difference | 172.3 | 45.3 | 126.99 | [122.25, 131.62] |
| Ratio of means | 172.3 | 45.3 | 3.81× | [3.68, 3.93] |
| Median difference | — | — | 47.00 | [45.00, 49.00] |

n = 49,917 (17,317 treated / 32,600 control). Bootstrap 1,000 resamples,
stratified within arm, seed 20260731, percentile intervals. Reproduces exactly.

Winsorizing at the pooled 99th percentile (cap 917; 499 units affected) reduces
the difference by 13.9% but changes neither the sign nor whether the interval
excludes zero. `PREREGISTRATION.md` §6 required that check and required a
disagreement to be headlined; there was none.

### Selection is already visible, before any method is applied

| | Pre-index, per day | Post-index, per day |
|---|---:|---:|
| Treated | 3.15 | 1.91 |
| Control | 1.25 | 0.50 |

Treated users were rating **2.5× more than controls before they ever watched a
documentary**. That gap cannot have been caused by the treatment — it precedes
it. Both arms then slow down, because the index date sits inside a burst of
activity, but the ratio widens from 2.5× to 3.8×. Whether that widening is a real
effect or more selection is exactly what Phase 4 has to adjudicate.

### What index-date discipline alone buys you

Spec §8.1 calls immortal time bias the error that "gets everything wrong if
mishandled." Rather than assert that, the pipeline reproduces the mistake on
purpose (`int_crude_immortal_time`) so its size can be measured: treated = *ever*
watched a documentary, outcome measured from **account creation** rather than
from adoption. A user who joins, rates for two years, and only then watches a
documentary has their first 90 days credited to a treatment that had not happened.

| Rung | Treated | Control | Difference | Ratio |
|---|---:|---:|---:|---:|
| **1. Crude** — measured from account creation | 260.6 | 83.8 | **176.86** | 3.33× |
| **2. Naive** — measured from the index date | 154.4 | 45.1 | **109.36** | 3.81× |
| 3. Matched | *Phase 4* | | | |

**Fixing only the index date, with no matching at all, removes 38% of the
apparent effect** (176.9 → 109.4). That is the single cheapest correction
available, and it is available to any analyst before they touch a causal method.

**The two scales disagree in direction, and that is itself the lesson.** On the
difference scale the crude version inflates; on the ratio scale it slightly
*deflates* (3.33× vs 3.81×). The reason is visible in the arm means: measuring
from account creation captures everyone's onboarding burst, so *both* arms rise
(treated 154→261, control 45→84) and the ratio compresses even as the gap widens.
An analyst reporting only a ratio would conclude immortal time bias was harmless
here. It is not — it is a 62% overstatement of the absolute effect.

Populations differ by construction (rung 1 filters on first event, rung 2 on
index date), so this is not a like-for-like decomposition. Descriptive, not a
pre-registered estimand; logged in `PREREGISTRATION.md` §14.

### Coverage of the interval procedure, verified

The study's central claim in Phase 3 is *about* confidence interval coverage, so
the bootstrap was calibrated before being trusted rather than after. Across 600
datasets with a known difference:

| Resamples | Coverage | Mean CI width | Theoretical |
|---|---:|---:|---:|
| 200 | 0.953 | 1.319 | 1.358 |
| 1,000 | 0.933 | 1.351 | 1.358 |

A unit test enforces this. An earlier version of that test asserted a *single*
fixed-seed interval contains the truth, and failed — correctly: that draw landed
2.55 standard errors from the truth, so a well-calibrated 95% interval should
miss it. The test was measuring the luck of the seed, not the estimator, and was
rewritten. Coverage is a property of a procedure across datasets, never of one
interval.

---

## Phase 3: the simulation

Causal inference has no ground truth — you never observe the counterfactual — so
on real data a matched estimate cannot be *shown* to be right. Planting a known
effect makes accuracy measurable rather than assumed.

The design constraint that governs this phase (spec §5.2) is that the conditions
must include cases the method should **fail** on. A simulation containing only
structures matching handles well proves nothing, because the data was designed to
be fixable by the method being tested. Ten conditions, 500 replicates each,
**10,000 estimates stored individually** so results can be re-analysed without
re-simulating. Runs in 46 seconds; zero matching failures.

| Condition | Truth | Naive bias | Matched bias | Matched coverage |
|---|---:|---:|---:|---:|
| observed confounding only | 0.30 | 1.240 | **0.044** | **0.912** |
| nonlinear assignment | 0.30 | 0.583 | **0.016** | **0.944** |
| poor overlap | 0.30 | 2.157 | 0.141 | 0.798 |
| noisy confounder proxies | 0.30 | 1.240 | 0.241 | 0.150 |
| index misassignment | 0.30 | 1.240 | 0.215 | 0.144 |
| hidden confounding (moderate) | 0.30 | 1.396 | 0.281 | 0.072 |
| hidden confounding (strong) | 0.30 | 1.817 | 0.872 | 0.000 |
| small true effect | 0.05 | 1.240 | 0.044 | 0.912 |
| **zero true effect** | 0.00 | 1.240 | 0.044 | 0.912 |
| **zero effect + hidden confounding** | 0.00 | 1.817 | 0.872 | 0.000 |

Naive coverage is **0.000 in every single condition**, and its false-positive rate
is **1.000** — under a true effect of exactly zero, the unadjusted comparison
announces an effect it does not have, every single time.

### Four findings

**1. Matching works when its assumptions hold — and only then.** With the
confounder observed, it removes **96.5%** of the naive bias (1.240 → 0.044) and
covers at 0.912. That is the baseline the other conditions are read against.

**2. Coverage collapses long before the point estimate looks wrong.** Under
moderate hidden confounding the matched estimate is 0.58 against a truth of 0.30 —
wrong, but not obviously absurd; an analyst would report it without alarm.
Coverage there is **0.072**. Fewer than one interval in thirteen contains the
truth, while every one of them looks perfectly respectable. This is why coverage
is the metric that matters and the one almost nobody reports.

**3. Misspecifying the propensity model barely matters; missing a confounder is
fatal.** The nonlinear-assignment condition — where the true assignment rule is
non-monotone and the model is logistic — gives bias 0.016 and coverage 0.944,
essentially as good as the baseline. Hidden confounding of moderate strength gives
bias 0.281 and coverage 0.072. **Getting the functional form wrong is survivable.
Not observing a confounder is not.** The effort an analyst spends on fancier
propensity models is mostly misallocated.

**4. The Phase 1 bug was worth 0.215 of bias — 72% of the entire planted effect.**
The `index_misassignment` condition reproduces the control-index error found and
fixed during Phase 1, and prices it: coverage 0.144. Had it shipped, the real-data
estimate would have been badly wrong in a way no balance table would have shown.

### On the standard error

Coverage is only interpretable if the intervals are honestly sized. The first
implementation used the naive matched-pair SE, and the simulation exposed it: the
true spread of estimates was **1.16× to 3.07×** the reported SE, worst under poor
overlap where a few controls are reused heavily. Matching with replacement means
pairs sharing a control are not independent observations.

Switching to a cluster-robust SE, clustering on the matched control, brought the
ratio to **0.78–1.29** (0.91–0.98 in most conditions; poor overlap 3.07 → 0.98).
That matters for attribution: with the naive SE, a coverage failure was some
unknowable mix of real bias and an SE that was simply too small. Now the coverage
numbers above are attributable to bias, which is the thing being studied.

---

## Phase 4: matching on real data

The pre-registered primary specification: 1:1 nearest neighbour, with
replacement, caliper 0.2 SD of the logit of the propensity score, logistic
propensity model on seven pre-index covariates. Bootstrap of 1,000 resamples
**re-running the full match inside each** (53 minutes; 1,000/1,000 succeeded).

| Estimate | Value | 95% CI |
|---|---:|---|
| Naive (winsorized mean difference) | 109.36 | [106.10, 112.61] |
| **Matched (primary specification)** | **99.08** | **[92.49, 101.16]** |

**Matching removes only 9.4% of the naive estimate.** H1 — that the naive
estimate exceeds the matched one — is directionally supported, but by far less
than the pre-match imbalance would suggest.

### Everything the specification asked for

- **Common support:** [0.188, 0.9999]. Only **32 treated units trimmed (0.18%)**,
  far below the 15% threshold that would restrict the population. The severe
  positivity problem anticipated in `PREREGISTRATION.md` §5 did **not**
  materialise once the seven-covariate model was fitted.
- **Balance:** all seven covariates below 0.1 after matching, worst 0.0696.
  `pre_event_count` went 0.6338 → 0.0167. See `results/figures/love_plot.png`.
- **Sensitivity grid, 72 specifications**, all achieving balance:

  | Outcome scale | Range | Median |
  |---|---|---:|
  | Winsorized | [90.20, 99.76] | 93.64 |
  | Raw | [104.70, 117.09] | 109.98 |
  | log(1+count) | [0.87, 0.97] | 0.93 |

  The pre-registered primary (99.08) sits at the **top** of its family's range,
  with the median at 93.64. Reporting the primary alone would flatter the result
  by roughly 5 points.
- **E-values:** 5.02 for the point estimate, 4.42 for the confidence bound
  nearest the null, against a strongest observed covariate association of ~1.78.

### The two structural specifications

Five of the seven pre-registered grid dimensions change only the estimator and
ran inside the main analysis. The remaining two change the **data**, so each
needs its own dbt build — and these are the two dimensions added beyond the
original spec, because Phase 1 measured them to be where the discretion lives.

| Specification | n | ATT | 95% CI |
|---|---:|---:|---|
| Registered (stratified, 30d) | 49,917 | 99.08 | [95.1, 103.0] |
| Unconditional control index | 49,931 | 96.80 | [93.0, 100.6] |
| Long covariate window (365d) | 49,928 | 95.19 | [90.8, 99.5] |
| Unconditional + 365d | 49,913 | 96.43 | [92.5, 100.3] |

**Range [95.19, 99.08], spread 3.89.** Worth stating plainly, because it corrects
something claimed earlier: Phase 1 called the control index rule the largest
researcher degree of freedom in the applied half. That was true of its effect on
the **covariates**, and is *not* true of its effect on the **estimate**, which it
moves by 2.4.

Combined with the 72-specification estimator grid, the whole defensible range is
roughly **[90, 100]**. The estimate is robust to specification. What it is not
robust to is the confounding that no specification addresses — and lengthening
the covariate window to a full year does **not** close the negative-control gap
(treated 11.0 vs control 1.8, still ~6×). More covariate history is not the fix.

### Why the estimate still should not be read as causal

Two checks disagree with the balance table, and they are the ones that matter.

**1. The negative control fails.** A strictly pre-treatment variable deliberately
kept *out* of the matching set — activity before the 30-day covariate window even
opens — remains badly imbalanced after matching:

> treated **23.6** vs matched control **7.6** — a ratio of **3.10×**, SMD **0.234**

Every covariate the model was given sits below 0.07. One it was not given sits at
0.234. The balance table can only certify what it was handed, and here it is
reassuring about the wrong thing. The mechanism is the one flagged during the
design review: a 30-day window measures **one burst**, not sustained engagement,
so a heavy sustained rater and a casual user having an unusual month are
indistinguishable to the matcher and have completely different futures.

**The simulation predicted this.** Its `noisy_confounder_proxies` condition —
matching on noisy measurements of a genuine confounder — produced a bias of
**0.241**. The real data shows a residual imbalance of **0.234**. The synthetic
half called the failure mode in the applied half, which is exactly what it was
built to do.

**2. The placebo test is a qualified pass at best.** Running the entire primary
specification on index dates shifted back 180 days, so the outcome window ends 90
days *before* adoption could have occurred:

| | Value |
|---|---|
| Placebo estimate | **11.32**, CI [7.35, 15.28] |
| Share of the real estimate | 11.4% (pre-specified threshold: 15%) |
| Sample surviving the shift | **846 — 1.7%** of the real n |
| Balance achieved | **No** — max SMD 0.1344 |

It clears the numeric threshold fixed in advance, so it is recorded as a pass.
But it fails the *spirit* of §8.7, which asks for an effect "near zero": the
interval **excludes zero**, the sample collapses to 1.7%, and matching does not
achieve balance on it. The pipeline produces ~11 units of apparent effect where
none can exist. That is consistent in size and direction with the residual
confounding the negative control found, and it should be read as a floor on how
much of the 99.08 is artefact.

The sample collapse is itself informative: shifting the index back 180 days
requires activity in a window most users simply do not have, which is the burst
structure asserting itself again.

### What this adds up to

The naive 109.36 is not mostly selection — matching moves it by only 9.4%. But
the corrected 99.08 cannot be called the causal effect either: two independent
diagnostics show the arms remain different in pre-treatment ways the covariates
never captured, and the E-value's apparent robustness (5.02 against an observed
maximum of 1.78) is answering a question about a *single* unmeasured confounder
when the measured residual is already 1.24 on the same scale.

The defensible statement is the interval, not a point: **the true effect is
positive and materially smaller than the naive number, with residual
confounding of unknown but non-trivial size still in it.**

---

## Phase 5: difference-in-differences — not estimable, and why

**Verdict: parallel trends violated. No DiD estimate is reported as causal.**

This was the pre-registered outcome for exactly this case. `PREREGISTRATION.md`
§7 fixed the rule before the test ran: a joint test of the pre-treatment
event-study coefficients, and if p < 0.05 the assumption the estimator rests on
is false, so no number it produces is a causal effect.

Single adoption cohort (spec §8.5): the 2016 adopters, chosen on sample size
alone — the largest treated arm among fully observable panels — never on the
answer it gives. 9,538 users (3,178 treated / 6,360 control), four pre-treatment
periods as §8.6 requires.

> Joint test on periods {−4, −3, −2}: **χ²(3) = 710.77, p < 0.00001**

### The event study shows something worse than diverging trends

Mean ratings per 30-day period, raw levels:

| Period | Treated | Control | Ratio |
|---|---:|---:|---:|
| −4 | 0.9 | 0.3 | 2.98× |
| −3 | 1.7 | 0.2 | 7.17× |
| −2 | 2.5 | 0.7 | 3.53× |
| **−1** (reference) | **99.3** | **36.9** | 2.69× |
| **0** (contains index) | **162.4** | **43.7** | 3.71× |
| 1 | 6.8 | 0.8 | 8.90× |
| 2 | 4.1 | 0.4 | 9.82× |

**Both arms are essentially inactive except in the two periods around the index
date.** Users appear, rate a hundred films in a couple of months, and leave.

That is not a trend that fails to be parallel. It is the absence of any trend at
all. DiD assumes a stable baseline that treatment perturbs; here the baseline is
approximately zero, the index date sits at the peak of a one-off burst, and
everything after it is decay. The pre-periods −4 to −2 are flat *relative to each
other* — the violation is driven entirely by the reference period being a spike
rather than a baseline. No choice of reference period rescues this, because the
problem is the data's shape, not the specification.

**This is the honest, documented reason the estimate was not produced**, which
spec §5 Phase 5 explicitly permits as an exit criterion.

### It independently confirms the Phase 4 diagnosis

Look at the ratio column in the three periods that are *entirely pre-treatment*:
treated users are **3× to 7× more active than controls before the treatment
happens at all**. That cannot be caused by a treatment that has not occurred.

So three separate diagnostics now agree:

| Diagnostic | What it found |
|---|---|
| Negative control (Phase 4) | Pre-treatment activity outside the covariate window: 3.10× imbalance, SMD 0.234 |
| Placebo test (Phase 4) | 11.32 units of effect where zero is structurally required |
| **Event study (Phase 5)** | **Treated 3–7× more active in every pre-treatment period** |

Matching balanced the covariates it was handed. It did not make the groups
comparable.

### The two methods disagree in sign

For transparency only — **not a causal estimate**, since the assumption it rests
on is false — the mechanical DiD value is **−19.55** [−24.32, −14.99], against a
matched estimate of **+99.08**. Opposite signs.

That is not a contradiction to be resolved by picking a favourite. It is what
happens when two estimators lean on different assumptions and *both* assumptions
are strained by the same underlying feature of the data. Matching compares levels
and inherits the residual confounding. DiD compares changes from a reference
period that is itself an artefact of how the index date was defined. Reporting
one number and quietly dropping the other would have hidden precisely the
information a reader needs.

---

## Phase 6: orchestration

```bash
export DAGSTER_HOME=$PWD/.dagster_home
dagster dev -f dagster_defs/definitions.py
```

```
  raw_events ──► sessionized_events ──► [11 dbt models] ─┬─► naive_estimate
   (source)          (Polars)              (DuckDB)      ├─► matched_estimate
                                                          └─► did_results

  simulation_results ──── independent, untagged, runs in parallel
```

Full graph: **RUN_SUCCESS in ~5 minutes**, every dbt test and asset check passing.

**Concurrency.** The executor configured back in Phase 0 is the one used here —
DuckDB-writing assets carry `endogeneity/duckdb_writer` and are capped at one in
flight, while the simulation is deliberately *untagged*: it never opens the
database, it is the heaviest asset, and serialising it alongside everything else
would cost parallelism for nothing.

**Assets shell out to the same scripts a human runs.** If the orchestrated path
and the manual path were different code, the thing running nightly would not be
the thing that was verified by hand.

### Asset checks

These are not a second copy of the dbt tests. dbt already asserts the within-SQL
invariants and those run as part of the dbt asset. What lives in Dagster is what
dbt *cannot* see:

| Check | Catches |
|---|---|
| `raw_events_rowcount` | Truncated or substituted download |
| **`parquet_is_not_stale`** | **Raw data re-downloaded, Parquet not rebuilt** |
| `parquet_outputs_present` | A missing or empty handoff file |
| `analysis_table_integrity` | Population collapse, null keys, covariate leaks, outcomes before index |
| `matched_estimate_is_defensible` | Balance silently lost, trimming blowing past 15% |
| freshness checks | Source going stale unnoticed (36-hour bound) |

`parquet_is_not_stale` guards the one seam with no contract. If someone
re-downloads the raw file and forgets to rebuild, dbt reads the **old** Parquet
and every dbt test still passes — the tables are internally consistent, just
built from data nobody is looking at any more. Nothing else in the pipeline can
catch that.

`matched_estimate_is_defensible` guards the *claims*, not the arithmetic. A run
that quietly stops achieving balance has produced a number that no longer means
what this README says it means, even though every line of code ran without error.
It deliberately does **not** fail on the negative control: that imbalance is known,
it is the headline finding, and a check that fails every run teaches nobody
anything.

### Idempotency — the exit criterion

```
  identical : 21      CHANGED : 0      added : 0      removed : 0
  VERDICT: PASS -- re-running reproduces every artefact
```

`scripts/verify_idempotency.py` snapshots every artefact, and after a full re-run
of the job all 21 match. Parquet is compared **byte-for-byte** by SHA-256; JSON
results have `generated_at` and `elapsed_seconds` stripped first, because a
wall-clock field is not a result. That is a weaker claim than literal byte
identity and is stated as such: what is verified is that **every number the
pipeline produces is unchanged**. Figures are excluded — PNG encoders embed
non-deterministic bytes, and the numbers they plot are covered by the JSON.

### Failure handling

Retry policy of 2 attempts with exponential backoff on the I/O-bound assets — a
locked DuckDB file or a half-written Parquet is worth retrying; a statistical
result is not.

The failure path was **tested, not assumed**: hiding the raw ratings file
produced `STEP_FAILURE` → `RUN_FAILURE` with an actionable message naming the
script that fixes it, rather than a silent pass or an opaque stack trace.

A `run_failure_sensor` appends every failure to `logs/dagster_failures.log`,
deliberately to a file rather than only the UI — an unattended job fails at 04:00
and nobody is watching a dashboard at 04:00. It is registered
`default_status=RUNNING`, unlike the schedule: a schedule that starts itself
surprises somebody, but **an alerting sensor that must be switched on by hand is
not alerting** — the first time anyone notices it was off is the run they needed
it for.

**Verified end to end.** A deliberately triggered failure at 17:10:07Z produced
an alert line at 17:10:18Z — 11 seconds later — with the correct run id, job
name, and error:

```
2026-08-02T17:10:18Z  run_id=ebf69d73-...  job=__ASSET_JOB
error=Execution of run for "__ASSET_JOB" failed. Steps failed: ['raw_events'].
```

Getting there took finding a genuinely silent misconfiguration. The sensor ticked
every 30 seconds for an hour and reported nothing, while runs failed on demand and
were correctly recorded with `FAILURE` status. The cause was
`monitor_all_code_locations`, which **defaults to off**: the sensor watches only
its own code location, and a run launched from the CLI carries a different origin,
so every failure was detected and then filtered out before the sensor function
ever ran.

That is the worst shape a bug can take — nothing errors, nothing looks wrong, and
the alerting is simply absent. It is now pinned by a test, because the symptom of
a regression here is silence.

The alerting logic itself is covered by 9 unit tests
(`tests/test_failure_sensor.py`): it appends rather than overwrites, creates the
log directory, keeps one grep-able record per line so a multi-line traceback
cannot fracture the log into fake records, truncates long messages, survives an
empty error, and is armed by default while the schedule is not.

The daily schedule is registered **stopped** by default. A schedule that starts
itself on import is a schedule that surprises somebody.

---

## The RetailRocket reframe, stated plainly

RetailRocket contains no product feature. Had the study proceeded on it, the
question would have been reframed as:

> Does a user's first add-to-cart cause increased subsequent purchasing, or do
> users who were already going to purchase simply add to cart first?

| Concept | RetailRocket implementation |
|---|---|
| Treatment | First `addtocart` event |
| Index date | Timestamp of that first `addtocart` |
| Control index date | Derived from the matched treated unit's relative timing |
| Outcome | Transactions in the 30 days after the index date |
| Covariates | View count, distinct items, session count, days active, mean session length — all strictly pre-index |

This is **not** a feature adoption study and would not have been described as
one. Phase 0 found that even this honest reframe does not hold up, for the reason
in problem 2 above.

---

## Stack

Python 3.11.7, all dependencies pinned in `requirements.txt` (138 packages,
`pip check` clean).

| Layer | Tool | Version |
|---|---|---|
| Engine | DuckDB | 1.5.5 |
| Event transformation | Polars | 1.43.1 |
| Modeling | dbt-core / dbt-duckdb | 1.11.12 / 1.10.1 |
| Orchestration | Dagster / dagster-dbt | 1.13.16 / 0.29.16 |
| Statistics | statsmodels / scipy / numpy | 0.14.6 / 1.17.1 / 2.4.6 |
| Causal | causalml | 0.15.3 |
| Propensity model | scikit-learn | 1.9.0 |

**No LLM calls anywhere in this project. Zero API cost.**

### Two dependency conflicts, and how they were resolved

Both are worth recording because a naive `pip install` of the listed stack
produces a broken environment that still imports.

1. **dagster silently downgraded to 1.3.2.** `dagster-dbt` requires
   `dbt-core<1.12`. Installing latest `dbt-core` (1.12.0) made pip backtrack
   `dagster-dbt` to 0.19.2, which pins `dagster==1.3.2` (2023). That version
   crashes on import against pendulum 3.x — `dagster --version` failed with
   `AttributeError: Pendulum`. Resolved as the spec prescribes: pin `dbt-core`
   first (`>=1.11,<1.12`), then let `dagster-dbt` select its matched pair
   (0.29.16 / dagster 1.13.16).

2. **causalml 0.17 vs dbt-core, via `black`.** causalml ≥0.16 declares
   `black>=26.1.0`, which requires `pathspec>=1.1`, which violates dbt-core's
   `pathspec<0.13`. causalml never imports `black` anywhere in its source, so the
   dependency is spurious — but it still breaks resolution. Pinned
   `causalml==0.15.3`, the most recent release with no `black` dependency;
   verified it works against numpy 2.4.6 and scikit-learn 1.9.0, and that
   `NearestNeighborMatch` and `create_table_one` behave as required.

---

## Data

`events.csv` is **never committed** (see `.gitignore`). Fetch it with:

```bash
python scripts/download_data.py
```

Source: [Retailrocket recommender system dataset](https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset),
published by Retail Rocket, licensed **CC BY-NC-SA 4.0** (non-commercial,
attribution, share-alike). This study is non-commercial research. Because Kaggle
requires an account, the script defaults to a public Hugging Face mirror carrying
the identical file set, and verifies the download against the published row count
(2,756,101) and a pinned SHA-256 so a tampered or truncated mirror fails loudly.
`--source kaggle` uses Kaggle directly if credentials are configured.

---

## Reproducing Phase 0

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/download_data.py
python scripts/inspect_data.py
python scripts/inspect_data.py --min-active-days 3          # restricted-population sensitivity
python scripts/download_data.py --dataset movielens
python scripts/inspect_data.py --dataset movielens --list-genres
python scripts/inspect_data.py --dataset movielens --genre Film-Noir
```

Runtime: the inspection is ~30 seconds on the full 2.76M-event log.
