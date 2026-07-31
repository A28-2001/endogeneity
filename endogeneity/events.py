"""Polars event transformation: sessionization and per-user timelines.

This is the first leg of the pipeline. It takes canonical events from
`endogeneity.datasets` and produces the granular, sessionized fact table that
dbt reads from Parquet.

Deliberately NOT done here: index dates, pre-index covariates, the outcome
window. Those are the in-warehouse ("big T") half and live in dbt/SQL, where
they are reviewable and testable as models. This module only adds facts that are
true of an event regardless of any treatment definition.

Session definition: a new session starts when the gap from a user's previous
event exceeds `gap_minutes` (default 30). A gap of exactly 30 minutes stays in
the same session.

Keys: `session_idx` is 1-based and restarts per user, so the session key is the
composite **(user_id, session_idx)**. There is no global session id on purpose —
a single opaque id invites accidental cross-user grouping.
"""

from __future__ import annotations

import polars as pl

MS_PER_MIN = 60_000
MS_PER_DAY = 86_400_000
DEFAULT_GAP_MINUTES = 30

# Sort key for sessionization. item_id is included purely as a deterministic
# tie-breaker: MovieLens users submit many ratings sharing one timestamp, and
# without a tie-break the row order among them is arbitrary, which would make
# session assignment differ between runs. Phase 6 requires byte-identical
# re-runs, so this matters.
SORT_KEY = ["user_id", "timestamp", "item_id"]


def sessionize(events: pl.DataFrame, gap_minutes: int = DEFAULT_GAP_MINUTES) -> pl.DataFrame:
    """Assign `session_idx` and `day_idx` to each event.

    Adds:
        session_idx  1-based session counter within each user
        day_idx      whole UTC days since epoch (for counting active days)
    """
    if gap_minutes <= 0:
        raise ValueError(f"gap_minutes must be positive, got {gap_minutes}")

    gap_ms = gap_minutes * MS_PER_MIN
    return (
        events.sort(SORT_KEY)
        .with_columns(
            (pl.col("timestamp") - pl.col("timestamp").shift(1).over("user_id"))
            .alias("_gap_ms")
        )
        .with_columns(
            # null gap = the user's first event, which always opens a session
            (pl.col("_gap_ms").is_null() | (pl.col("_gap_ms") > gap_ms))
            .cast(pl.Int32).alias("_new_session")
        )
        .with_columns(
            pl.col("_new_session").cum_sum().over("user_id").alias("session_idx"),
            (pl.col("timestamp") // MS_PER_DAY).alias("day_idx"),
        )
        .drop("_gap_ms", "_new_session")
    )


def build_sessions(sessionized: pl.DataFrame) -> pl.DataFrame:
    """One row per (user_id, session_idx): span, event count, boundaries."""
    return (
        sessionized.group_by(["user_id", "session_idx"])
        .agg(
            pl.col("timestamp").min().alias("session_start_ts"),
            pl.col("timestamp").max().alias("session_end_ts"),
            pl.len().alias("session_events"),
            pl.col("item_id").n_unique().alias("session_distinct_items"),
        )
        .with_columns(
            ((pl.col("session_end_ts") - pl.col("session_start_ts")) / MS_PER_MIN)
            .alias("session_minutes")
        )
        .sort(["user_id", "session_idx"])
    )


def build_user_timeline(sessionized: pl.DataFrame, sessions: pl.DataFrame) -> pl.DataFrame:
    """One row per user: whole-history summary.

    These are lifetime totals, NOT covariates. Anything used as a covariate must
    be recomputed strictly before that user's index date, which happens in dbt.
    The distinction matters enough that the columns are prefixed `lifetime_`.
    """
    per_user_sessions = sessions.group_by("user_id").agg(
        pl.len().alias("lifetime_n_sessions"),
        pl.col("session_minutes").mean().alias("lifetime_mean_session_min"),
        pl.col("session_minutes").sum().alias("lifetime_total_session_min"),
    )
    return (
        sessionized.group_by("user_id")
        .agg(
            pl.len().alias("lifetime_n_events"),
            pl.col("item_id").n_unique().alias("lifetime_distinct_items"),
            pl.col("day_idx").n_unique().alias("lifetime_active_days"),
            pl.col("timestamp").min().alias("first_event_ts"),
            pl.col("timestamp").max().alias("last_event_ts"),
        )
        .join(per_user_sessions, on="user_id", how="left")
        .with_columns(
            ((pl.col("last_event_ts") - pl.col("first_event_ts")) / MS_PER_DAY)
            .alias("lifetime_span_days")
        )
        .sort("user_id")
    )
