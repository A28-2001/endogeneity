# Endogeneity — Phase 0 Execution

**Setup, decisions, and the data viability check.**

Pair this with `endogeneity_project_spec.md`. That document is the full reference. This one is the immediate work.

**Budget: 3 hours. Do not start Phase 1 until every exit criterion here is met.**

---

## Kickoff prompt

Paste this into Claude Code with both markdown files attached.

```
Read endogeneity_project_spec.md and endogeneity_phase0.md.

Execute Phase 0 end to end. Install dependencies yourself, make the four
decisions with written reasoning, build the inspection script, and run the
viability check.

Then STOP and report:
  1. The four decisions and why you made each one
  2. The viability numbers from the inspection script
  3. A clear PASS or FAIL verdict against the thresholds
  4. If FAIL, which fallback you recommend and why

Do NOT proceed to Phase 1 without my confirmation.
```

---

## Step 1. Environment

```bash
mkdir -p endogeneity && cd endogeneity
git init
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
```

Use a virtual environment. Some systems block system-wide installs (PEP 668), and a venv avoids that entirely.

```bash
pip install duckdb polars dbt-core dbt-duckdb dagster dagster-dbt \
            statsmodels scikit-learn scipy numpy pandas pyarrow \
            matplotlib seaborn pyyaml
pip freeze > requirements.txt
```

**Verify the stack actually works together.** Version conflicts between dbt-duckdb, dagster-dbt, and their shared dependencies are a real risk and better found now.

```bash
python -c "import duckdb, polars, statsmodels, sklearn, scipy; print('core ok')"
dbt --version
dagster --version
```

If dbt-duckdb and dagster-dbt conflict, resolve by pinning dbt-core first, then letting dagster-dbt select a compatible version. Record the working versions in `requirements.txt`.

**Directory scaffold:**

```bash
mkdir -p configs scripts endogeneity dbt_project dagster_defs \
         results/figures tests data/raw data/intermediate
```

**`.gitignore`:**

```
.venv/
data/
*.duckdb
*.duckdb.wal
__pycache__/
.env
results/*.parquet
```

Never commit raw data or the DuckDB file.

---

## Step 2. The four decisions

Make all four now. Write each one into the README with its reasoning. Deferring any of these causes friction in later phases.

### 2.1 Polars to dbt handoff

**Recommended: Parquet on disk.** Polars writes to `data/intermediate/*.parquet`. dbt sources read those via DuckDB's `read_parquet()`.

Why: clean separation, every intermediate inspectable, no in-memory coupling between the two layers. The alternative (registering Polars DataFrames directly into a DuckDB connection) is faster but couples the layers and makes debugging harder.

Pick one. Write it down. Do not mix approaches.

### 2.2 DuckDB concurrency under Dagster

**DuckDB is single-writer.** Parallel Dagster assets writing to the same `.duckdb` file will lock and fail.

Configure this now, not in Phase 6. Either:
- Limit concurrency to 1 for the DuckDB-writing asset group via Dagster's concurrency tags, or
- Give each asset group its own database file

Write the choice into `dagster_defs/` config so it is enforced from the first asset.

### 2.3 DoWhy or causalml

Thirty minutes maximum. Install both, run each library's quickstart, pick one.

- **DoWhy** — cleaner causal graph API, better identification-assumption tooling, more explicit about what is being assumed
- **causalml** — stronger matching implementations, better uplift methods

Either is defensible. Do not use both. Record the choice and the reason.

### 2.4 Sample cap

**50,000 users, fixed seed.** Naive matching is O(n²) in the control pool and larger populations will not complete in reasonable time.

If matching still runs slow in Phase 4, drop to 20,000. Record the sampling fraction for the limitations section.

---

## Step 3. Get the data

**RetailRocket ecommerce dataset**, on Kaggle. Requires a Kaggle account.

```
https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset
```

You need `events.csv`. Place it at `data/raw/events.csv`.

Expected schema:

| Column | Meaning |
|---|---|
| `timestamp` | Unix milliseconds |
| `visitorid` | User identifier |
| `event` | One of `view`, `addtocart`, `transaction` |
| `itemid` | Product identifier |
| `transactionid` | Present only on transactions |

Roughly 2.7 million events over about 4.5 months.

**Write `scripts/download_data.py`** documenting the source, the expected schema, and where the file must be placed. Never commit the CSV.

---

## Step 4. The viability check

This is the point of Phase 0. Build `scripts/inspect_data.py` and run it.

### What it must report

**A. Repeat usage**
- Total distinct users
- Total events
- Events per user: median, p25, p75, p90
- **Fraction of users with events on 3 or more distinct days**

**B. Observation window**
- First and last event timestamp, and total span in days
- For a 30-day pre-period and 30-day post-period around a candidate index date, **how many users have sufficient history on both sides**
- Distribution of first-`addtocart` timestamps across the span

**C. Treatment definition**
- **Fraction of users with at least one `addtocart` event**
- Distribution of the timing of each user's first `addtocart`, relative to their own first event
- Count of users who never add to cart (the control pool)

**D. Outcome viability**
- Fraction of users with at least one `transaction`
- Among users with an `addtocart`, how many have a transaction afterward
- Among users without an `addtocart`, transaction rate

**E. Covariate viability**

Confirm these are computable strictly before an index date, per user:
- View count
- Distinct items viewed
- Session count (30-minute inactivity gap)
- Days active
- Mean session length

### Implementation notes

- Use Polars or DuckDB, not pandas. The file is large enough that it matters, and this is your first contact with the tools you will use throughout.
- Convert `timestamp` from Unix milliseconds properly. Getting this wrong silently breaks everything downstream.
- Sessionization uses a window function over `visitorid` ordered by `timestamp`: a new session starts when the gap from the previous event exceeds 30 minutes.
- Print results as a clean table. Also write to `results/phase0_viability.json` so the numbers are recorded rather than scrolled past.

---

## Step 5. Verdict

Compare the numbers against these thresholds.

| Check | Pass | Marginal | Fail |
|---|---|---|---|
| Users with 3+ active days | above 20% | 10–20% | below 10% |
| Users with 30d pre and 30d post history | above 10,000 | 3,000–10,000 | below 3,000 |
| Users who ever add to cart | 10–60% | 5–10% or 60–75% | below 5% or above 75% |
| Control pool (never add to cart) | above 20,000 | 5,000–20,000 | below 5,000 |
| Post-index transaction rate | above 2% | 0.5–2% | below 0.5% |

**Why each threshold exists:**

- **Repeat usage.** Retention needs a before and an after for the same person. Mostly one-time users means there is no after.
- **Window.** You need a pre-period for covariates, an index date, and a post-period for the outcome. Users adopting near the end of the data have no post-period and get excluded.
- **Adoption rate.** Too low and there are few treated units. Too high and there is no control pool. Matching needs both sides populated.
- **Outcome rate.** If almost nobody transacts, the outcome is too rare to estimate an effect on.

### If the verdict is PASS

Proceed to Phase 1. Record every viability number in the README, they belong in the methods section.

### If the verdict is MARGINAL

Report the specific numbers and stop for a decision. Options: loosen the pre/post windows to 14 days, change the outcome to return visits rather than transactions, or move to a fallback dataset.

### If the verdict is FAIL

Move down the fallback list. Do not force it.

1. **Kaggle "eCommerce behavior data from multi-category store."** Same structure, much larger, needs aggressive sampling.
2. **MovieLens with timestamps.** Treatment is first rating in a given genre. Weaker framing, clean and well-documented data.
3. **Simulation only.** Drop the application half and ship a pure methods study.

**On option 3, read this carefully.** Simulation-only is a legitimate outcome, not a consolation prize. The core contribution of this project is measuring whether causal methods recover a known truth and finding where they break. That stands entirely on its own, and it is what most causal inference methods research actually looks like. Forcing a real-data application onto data that does not support the question would weaken the study, not strengthen it.

---

## Step 6. The reframe, and being honest about it

RetailRocket contains no product feature. The question must be reframed to fit the data:

> Does a user's first add-to-cart cause increased subsequent purchasing, or do users who were already going to purchase simply add to cart first?

Mapping:

| Concept | RetailRocket implementation |
|---|---|
| Treatment | First `addtocart` event |
| Index date | Timestamp of that first `addtocart` |
| Control index date | Derived from the matched treated unit's relative timing |
| Outcome | Transactions in the 30 days after the index date |
| Covariates | View count, distinct items, session count, days active, mean session length — all strictly pre-index |

This has the identical confounding structure as feature adoption, which is what matters methodologically.

**State the reframe explicitly in the README.** Do not describe it as a feature adoption study. Describing it accurately is more credible than the framing you originally wanted.

---

## Exit criteria

Do not start Phase 1 until all of these are true.

- [ ] Virtual environment created, full stack installed, `requirements.txt` pinned
- [ ] All three verification commands run clean
- [ ] Directory scaffold and `.gitignore` in place
- [ ] Polars to dbt handoff decided and written into the README
- [ ] Dagster DuckDB concurrency configured
- [ ] DoWhy or causalml chosen, with reasoning recorded
- [ ] Sample cap set at 50,000 with a fixed seed
- [ ] `events.csv` in `data/raw/`, not committed
- [ ] `scripts/inspect_data.py` written and run
- [ ] All viability numbers reported and written to `results/phase0_viability.json`
- [ ] A clear PASS, MARGINAL, or FAIL verdict stated
- [ ] The reframe documented in the README

---

## What to report back before Phase 1

1. The four decisions, each with one line of reasoning
2. The full viability table
3. The verdict, and if not PASS, the recommended fallback and why
4. Any stack version conflicts encountered and how they were resolved
5. Anything in the data that looked unexpected, timestamps in the wrong unit, duplicate rows, unexpected event types

**Stop there.** Phase 1 begins only after that report is reviewed.
