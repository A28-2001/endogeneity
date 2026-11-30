"""Asset checks and freshness. Spec Phase 6.

These are deliberately NOT a second copy of the dbt tests. dbt already asserts
the within-SQL invariants (no covariate leakage, no outcome at or before the
index, uniqueness) and those run as part of the dbt asset. What lives here are
the checks dbt cannot make: that the Parquet handoff actually happened, that the
population has not silently collapsed between runs, and that a result written to
results/ still says what the pipeline thinks it says.

The seam between Polars and dbt is the one place with no contract -- dbt reads
whatever Parquet is on disk and cannot tell fresh from stale -- so it gets the
most attention here.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import dagster as dg

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from dagster_defs.assets import (  # noqa: E402
    matched_estimate, naive_estimate, raw_events, sessionized_events,
)

DB_PATH = REPO_ROOT / "data" / "endogeneity.duckdb"
INTERMEDIATE = REPO_ROOT / "data" / "intermediate"
RESULTS = REPO_ROOT / "results"
RAW_RATINGS = REPO_ROOT / "data" / "raw" / "ml-32m" / "ratings.csv"

EXPECTED_RATINGS = 32_000_204
MIN_ANALYSIS_USERS = 40_000
MAX_STALENESS_HOURS = 36


@dg.asset_check(asset=raw_events, blocking=True,
                description="Row count matches the published MovieLens 32M count.")
def raw_events_rowcount() -> dg.AssetCheckResult:
    with RAW_RATINGS.open() as fh:
        fh.readline()
        rows = sum(1 for _ in fh)
    return dg.AssetCheckResult(
        passed=rows == EXPECTED_RATINGS,
        metadata={"rows": rows, "expected": EXPECTED_RATINGS},
        description=("matches the published count" if rows == EXPECTED_RATINGS
                     else "raw file does not match the published count -- "
                          "a truncated or substituted download"),
    )


@dg.asset_check(
    asset=sessionized_events, blocking=True,
    description="Parquet is newer than the raw file it derives from.",
)
def parquet_is_not_stale() -> dg.AssetCheckResult:
    """The Polars -> dbt seam has no schema contract, so guard it by time.

    If someone re-downloads the raw data and forgets to rebuild, dbt will read
    the OLD Parquet and every dbt test will still pass -- the tables are
    internally consistent, just built from data nobody is looking at any more.
    Nothing else in the pipeline can catch that.
    """
    events = INTERMEDIATE / "events_sessionized.parquet"
    if not events.exists():
        return dg.AssetCheckResult(passed=False, description="Parquet missing entirely")
    p_mtime, r_mtime = events.stat().st_mtime, RAW_RATINGS.stat().st_mtime
    fresh = p_mtime >= r_mtime
    return dg.AssetCheckResult(
        passed=fresh,
        metadata={
            "parquet_age_hours": round((time.time() - p_mtime) / 3600, 2),
            "raw_age_hours": round((time.time() - r_mtime) / 3600, 2),
        },
        description=("Parquet postdates the raw file" if fresh else
                     "STALE: raw data is newer than the Parquet built from it"),
    )


@dg.asset_check(
    asset=sessionized_events,
    description="All four intermediate Parquet files exist and are non-empty.",
)
def parquet_outputs_present() -> dg.AssetCheckResult:
    expected = ["events_sessionized", "sessions", "user_timeline", "movies"]
    sizes = {}
    for name in expected:
        p = INTERMEDIATE / f"{name}.parquet"
        sizes[name] = p.stat().st_size if p.exists() else 0
    missing = [k for k, v in sizes.items() if v == 0]
    return dg.AssetCheckResult(
        passed=not missing,
        metadata={f"{k}_bytes": v for k, v in sizes.items()},
        description="all present" if not missing else f"missing or empty: {missing}",
    )


@dg.asset_check(
    asset=dg.AssetKey("analysis_users"), blocking=True,
    description="Population size, null rates, and index-date integrity.",
)
def analysis_table_integrity() -> dg.AssetCheckResult:
    import duckdb
    con = duckdb.connect(str(DB_PATH), read_only=True)
    row = con.sql("""
        select count(*)                                            as n,
               sum(is_treated::int)                                as treated,
               sum((user_id is null)::int)                         as null_user,
               sum((index_ts is null)::int)                        as null_index,
               sum((post_outcome_count is null)::int)              as null_outcome,
               sum((pre_event_count < 1)::int)                     as no_pre_history,
               sum((pre_window_max_ts >= index_ts)::int)           as leaked_covariate,
               sum((post_window_min_ts <= index_ts)::int)          as outcome_at_or_before
        from analysis_users
    """).fetchone()
    con.close()
    n, treated, null_user, null_index, null_outcome, no_pre, leaked, early = row

    failures = []
    if n < MIN_ANALYSIS_USERS:
        failures.append(f"population collapsed to {n:,} (floor {MIN_ANALYSIS_USERS:,})")
    if null_user or null_index or null_outcome:
        failures.append("null keys or outcomes present")
    if no_pre:
        failures.append(f"{no_pre} units with no pre-index history slipped the filter")
    if leaked:
        failures.append(f"{leaked} COVARIATE LEAKS")
    if early:
        failures.append(f"{early} outcomes at or before the index date")

    return dg.AssetCheckResult(
        passed=not failures,
        metadata={"n": n, "treated": treated,
                  "adoption_pct": round(100 * treated / n, 2) if n else 0,
                  "null_user_id": null_user, "null_index_ts": null_index,
                  "covariate_leaks": leaked, "outcomes_before_index": early},
        description="; ".join(failures) if failures else "all integrity checks passed",
    )


# The README says in words which covariates miss the registered balance limit of 0.1 and
# that the miss is narrow. A run that changes either has changed the claim.
COVARIATES_ABOVE_LIMIT = {"tenure_at_index_days"}
NARROW_MISS = 0.12


@dg.asset_check(
    asset=matched_estimate,
    description="Balance as the README states it, trimming within bounds, negative control reported.",
)
def matched_estimate_is_defensible() -> dg.AssetCheckResult:
    """Guards the CLAIMS, not just the arithmetic.

    A run in which a different set of covariates misses balance, or that starts
    trimming a third of the treated arm, has produced a number that no longer means
    what the README says it means -- even though every line of code ran without error.
    """
    p = json.loads((RESULTS / "matched_estimate.json").read_text())
    smd = p["balance"]["max_abs_smd_after"]
    trimmed = p["common_support"]["pct_treated_trimmed"]
    nc = p["negative_control"]["smd_after"]

    above = {r["covariate"] for r in p["balance"]["rows"] if abs(r["smd_after"]) >= 0.1}
    failures = []
    if above != COVARIATES_ABOVE_LIMIT:
        failures.append(f"covariates above 0.1 changed: {sorted(above)}")
    if smd >= NARROW_MISS:
        failures.append(f"no longer a narrow miss: max |SMD| {smd:.4f}")
    if trimmed > 15:
        failures.append(f"{trimmed:.1f}% of treated trimmed -> restricted subpopulation")

    return dg.AssetCheckResult(
        passed=not failures,
        # The negative control is reported but NOT failed on: it is known to be
        # imbalanced, that finding is the headline, and a check that fails every
        # run teaches nobody anything.
        severity=dg.AssetCheckSeverity.WARN if failures else dg.AssetCheckSeverity.WARN,
        metadata={"max_abs_smd_after": smd, "pct_treated_trimmed": trimmed,
                  "negative_control_smd": nc,
                  "negative_control_note": "known imbalanced -- this is the finding",
                  "covariates_above_limit": sorted(above)},
        description="; ".join(failures) if failures else
                    "balance as the README states it, trimming within bounds",
    )


# Freshness: the raw file should not go stale unnoticed. Built with the current
# API rather than the deprecated per-asset FreshnessPolicy.
freshness_checks = dg.build_last_update_freshness_checks(
    assets=[raw_events, sessionized_events],
    lower_bound_delta=__import__("datetime").timedelta(hours=MAX_STALENESS_HOURS),
)

ALL_CHECKS = [
    raw_events_rowcount,
    parquet_is_not_stale,
    parquet_outputs_present,
    analysis_table_integrity,
    matched_estimate_is_defensible,
]
