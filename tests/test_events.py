"""Unit tests for the sessionization leg.

The 30-minute gap rule is easy to get subtly wrong (off-by-one at the boundary,
sessions bleeding across users, non-deterministic ordering on tied timestamps),
and every downstream covariate depends on it. These tests pin the behaviour.
"""

from __future__ import annotations

import polars as pl
import pytest

from endogeneity.events import (
    MS_PER_DAY, MS_PER_MIN, build_sessions, build_user_timeline, sessionize,
)


def make_events(rows: list[tuple[int, int, int]]) -> pl.DataFrame:
    """rows = [(user_id, timestamp_ms, item_id), ...]"""
    return pl.DataFrame(
        {"user_id": [r[0] for r in rows],
         "timestamp": [r[1] for r in rows],
         "item_id": [r[2] for r in rows]},
        schema={"user_id": pl.Int64, "timestamp": pl.Int64, "item_id": pl.Int64},
    )


def test_events_close_together_are_one_session():
    ev = make_events([(1, 0, 10), (1, 10 * MS_PER_MIN, 11), (1, 20 * MS_PER_MIN, 12)])
    out = sessionize(ev)
    assert out["session_idx"].to_list() == [1, 1, 1]


def test_gap_over_threshold_starts_new_session():
    ev = make_events([(1, 0, 10), (1, 31 * MS_PER_MIN, 11)])
    out = sessionize(ev)
    assert out["session_idx"].to_list() == [1, 2]


def test_gap_exactly_at_threshold_stays_in_same_session():
    """Boundary: 'exceeds 30 minutes' is strict, so exactly 30 does not split."""
    ev = make_events([(1, 0, 10), (1, 30 * MS_PER_MIN, 11)])
    out = sessionize(ev)
    assert out["session_idx"].to_list() == [1, 1]


def test_session_index_is_one_based():
    ev = make_events([(1, 0, 10)])
    assert sessionize(ev)["session_idx"].to_list() == [1]


def test_sessions_do_not_bleed_across_users():
    """User 2's first event must open their own session 1, not continue user 1."""
    ev = make_events([
        (1, 0, 10),
        (1, 5 * MS_PER_MIN, 11),
        (2, 6 * MS_PER_MIN, 12),          # close in time to user 1, different user
        (2, 100 * MS_PER_MIN, 13),
    ])
    out = sessionize(ev).sort(["user_id", "timestamp"])
    assert out.filter(pl.col("user_id") == 1)["session_idx"].to_list() == [1, 1]
    assert out.filter(pl.col("user_id") == 2)["session_idx"].to_list() == [1, 2]


def test_long_gap_then_burst():
    ev = make_events([
        (1, 0, 10),
        (1, 2 * MS_PER_MIN, 11),
        (1, 90 * MS_PER_MIN, 12),         # new session
        (1, 92 * MS_PER_MIN, 13),
        (1, 400 * MS_PER_MIN, 14),        # another new session
    ])
    assert sessionize(ev)["session_idx"].to_list() == [1, 1, 2, 2, 3]


def test_day_idx_counts_utc_days():
    ev = make_events([(1, 0, 10), (1, MS_PER_DAY, 11), (1, MS_PER_DAY + 1, 12)])
    assert sessionize(ev)["day_idx"].to_list() == [0, 1, 1]


def test_deterministic_under_row_shuffle():
    """Phase 6 requires byte-identical re-runs.

    MovieLens users submit many ratings sharing one timestamp; without a
    tie-break the order among them is arbitrary. Shuffling the input must not
    change the output.
    """
    rows = [(1, 0, 10), (1, 0, 11), (1, 0, 12),          # tied timestamps
            (1, 60 * MS_PER_MIN, 13), (2, 0, 14)]
    a = sessionize(make_events(rows))
    b = sessionize(make_events(list(reversed(rows))))
    assert a.equals(b)


def test_custom_gap_minutes():
    ev = make_events([(1, 0, 10), (1, 45 * MS_PER_MIN, 11)])
    assert sessionize(ev, gap_minutes=30)["session_idx"].to_list() == [1, 2]
    assert sessionize(ev, gap_minutes=60)["session_idx"].to_list() == [1, 1]


def test_rejects_nonpositive_gap():
    with pytest.raises(ValueError):
        sessionize(make_events([(1, 0, 10)]), gap_minutes=0)


def test_build_sessions_spans_and_counts():
    ev = make_events([
        (1, 0, 10), (1, 10 * MS_PER_MIN, 11),   # session 1: 10 min, 2 events
        (1, 90 * MS_PER_MIN, 12),               # session 2: 0 min, 1 event
    ])
    s = build_sessions(sessionize(ev)).sort("session_idx")
    assert s["session_events"].to_list() == [2, 1]
    assert s["session_minutes"].to_list() == [10.0, 0.0]


def test_user_timeline_totals():
    ev = make_events([
        (1, 0, 10), (1, 10 * MS_PER_MIN, 10),   # same item twice
        (1, MS_PER_DAY, 11),
        (2, 0, 12),
    ])
    sess = sessionize(ev)
    tl = build_user_timeline(sess, build_sessions(sess)).sort("user_id")
    u1 = tl.filter(pl.col("user_id") == 1).to_dicts()[0]
    assert u1["lifetime_n_events"] == 3
    assert u1["lifetime_distinct_items"] == 2      # item 10 counted once
    assert u1["lifetime_active_days"] == 2
    assert u1["lifetime_n_sessions"] == 2          # day-apart events split
    u2 = tl.filter(pl.col("user_id") == 2).to_dicts()[0]
    assert u2["lifetime_n_events"] == 1
