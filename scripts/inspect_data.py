"""Phase 0 viability check on the RetailRocket event log.

Answers one question: can this dataset support the study at all?

The reframed causal question is

    Does a user's first add-to-cart cause increased subsequent purchasing,
    or do users who were already going to purchase simply add to cart first?

which needs, per user: a pre-period to measure covariates, an index date
(the first add-to-cart for treated users), and a post-period to observe the
outcome. This script measures whether enough users clear that bar.

Sections A-E follow endogeneity_phase0.md Step 4. Thresholds and the verdict
follow Step 5, and are encoded as data below so the verdict is computed rather
than asserted.

Everything runs in Polars. `timestamp` is Unix MILLISECONDS.

Usage
-----
    python scripts/inspect_data.py
    python scripts/inspect_data.py --pre-days 14 --post-days 14
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import polars as pl

REPO_ROOT = Path(__file__).resolve().parents[1]
EVENTS_CSV = REPO_ROOT / "data" / "raw" / "events.csv"
RESULTS_DIR = REPO_ROOT / "results"

SESSION_GAP_MIN = 30
MS_PER_DAY = 86_400_000
MS_PER_MIN = 60_000

# Step 5 thresholds. Each entry: (label, direction, pass_rule, fail_rule).
# `direction` documents how to read the number; the rules are callables.
THRESHOLDS = {
    "pct_users_3plus_active_days": {
        "label": "Users with 3+ active days",
        "pass": lambda v: v > 20.0,
        "fail": lambda v: v < 10.0,
        "pass_txt": "> 20%",
        "marginal_txt": "10-20%",
        "fail_txt": "< 10%",
        "unit": "%",
    },
    "users_with_full_window": {
        "label": "Users with full pre+post history",
        "pass": lambda v: v > 10_000,
        "fail": lambda v: v < 3_000,
        "pass_txt": "> 10,000",
        "marginal_txt": "3,000-10,000",
        "fail_txt": "< 3,000",
        "unit": "users",
    },
    "pct_users_ever_addtocart": {
        "label": "Users who ever add to cart",
        "pass": lambda v: 10.0 <= v <= 60.0,
        "fail": lambda v: v < 5.0 or v > 75.0,
        "pass_txt": "10-60%",
        "marginal_txt": "5-10% or 60-75%",
        "fail_txt": "< 5% or > 75%",
        "unit": "%",
    },
    "control_pool_size": {
        "label": "Control pool (never add to cart)",
        "pass": lambda v: v > 20_000,
        "fail": lambda v: v < 5_000,
        "pass_txt": "> 20,000",
        "marginal_txt": "5,000-20,000",
        "fail_txt": "< 5,000",
        "unit": "users",
    },
    "pct_post_index_transaction": {
        "label": "Post-index transaction rate",
        "pass": lambda v: v > 2.0,
        "fail": lambda v: v < 0.5,
        "pass_txt": "> 2%",
        "marginal_txt": "0.5-2%",
        "fail_txt": "< 0.5%",
        "unit": "%",
    },
}


def grade(key: str, value: float) -> str:
    t = THRESHOLDS[key]
    if t["fail"](value):
        return "FAIL"
    if t["pass"](value):
        return "PASS"
    return "MARGINAL"


def ts_to_iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat()


def pct(numer: float, denom: float) -> float:
    return round(100.0 * numer / denom, 4) if denom else 0.0


def section(title: str) -> None:
    print(f"\n{'=' * 78}\n{title}\n{'=' * 78}")


def row(label: str, value, note: str = "") -> None:
    if isinstance(value, float):
        shown = f"{value:,.2f}"
    elif isinstance(value, int):
        shown = f"{value:,}"
    else:
        shown = str(value)
    print(f"  {label:<52} {shown:>16}  {note}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pre-days", type=int, default=30)
    ap.add_argument("--post-days", type=int, default=30)
    ap.add_argument("--events", type=Path, default=EVENTS_CSV)
    ap.add_argument(
        "--min-active-days", type=int, default=0,
        help="Restrict the analysis population to users with at least this many "
             "distinct active days. 0 (default) = every visitor in the log. "
             "Use to test whether an at-risk-population restriction rescues a FAIL.",
    )
    args = ap.parse_args()

    if not args.events.exists():
        raise SystemExit(
            f"{args.events} not found. Run: python scripts/download_data.py"
        )

    pre_ms = args.pre_days * MS_PER_DAY
    post_ms = args.post_days * MS_PER_DAY

    out: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_file": str(args.events),
        "params": {
            "pre_days": args.pre_days,
            "post_days": args.post_days,
            "session_gap_minutes": SESSION_GAP_MIN,
            "min_active_days": args.min_active_days,
        },
    }

    print(f"Reading {args.events} ...")
    ev = pl.read_csv(
        args.events,
        schema_overrides={
            "timestamp": pl.Int64,
            "visitorid": pl.Int64,
            "event": pl.Categorical,
            "itemid": pl.Int64,
            "transactionid": pl.Float64,  # blank on non-transaction rows
        },
    )

    # ---------------------------------------------------------------- quality
    section("DATA QUALITY / SANITY")
    n_events = ev.height
    n_dupes = n_events - ev.unique().height
    ev_types = ev["event"].value_counts().sort("count", descending=True)
    t_min, t_max = ev["timestamp"].min(), ev["timestamp"].max()
    span_days = (t_max - t_min) / MS_PER_DAY

    row("Total event rows", n_events)
    row("Exact duplicate rows", n_dupes,
        "identical on all 5 columns" if n_dupes else "")
    for r in ev_types.iter_rows(named=True):
        row(f"  event = {r['event']}", r["count"], f"{pct(r['count'], n_events):.2f}%")
    row("Null visitorid", int(ev["visitorid"].null_count()))
    row("Null timestamp", int(ev["timestamp"].null_count()))
    row("Null itemid", int(ev["itemid"].null_count()))
    row("First event (UTC)", ts_to_iso(t_min))
    row("Last event (UTC)", ts_to_iso(t_max))
    row("Observation span (days)", round(span_days, 2))

    # transactionid must be present only on transaction rows
    txid_on_non_txn = ev.filter(
        (pl.col("event") != "transaction") & pl.col("transactionid").is_not_null()
    ).height
    txid_missing_on_txn = ev.filter(
        (pl.col("event") == "transaction") & pl.col("transactionid").is_null()
    ).height
    row("transactionid set on non-transaction rows", txid_on_non_txn, "expect 0")
    row("transactionid missing on transaction rows", txid_missing_on_txn, "expect 0")

    out["quality"] = {
        "total_events": n_events,
        "duplicate_rows": n_dupes,
        "event_type_counts": {r["event"]: r["count"] for r in ev_types.iter_rows(named=True)},
        "null_visitorid": int(ev["visitorid"].null_count()),
        "first_event_utc": ts_to_iso(t_min),
        "last_event_utc": ts_to_iso(t_max),
        "span_days": round(span_days, 2),
        "transactionid_on_non_transaction_rows": txid_on_non_txn,
        "transactionid_missing_on_transaction_rows": txid_missing_on_txn,
    }

    # ------------------------------------------------------- sessionization
    # 30-minute inactivity gap, window function over visitorid ordered by time.
    ev = ev.sort(["visitorid", "timestamp"])
    ev = ev.with_columns(
        (pl.col("timestamp") - pl.col("timestamp").shift(1).over("visitorid")).alias("gap_ms")
    ).with_columns(
        (pl.col("gap_ms").is_null() | (pl.col("gap_ms") > SESSION_GAP_MIN * MS_PER_MIN))
        .cast(pl.Int32)
        .alias("is_new_session")
    ).with_columns(
        pl.col("is_new_session").cum_sum().over("visitorid").alias("session_idx")
    ).with_columns(
        (pl.col("timestamp") // MS_PER_DAY).alias("day_idx")
    )

    sessions = ev.group_by(["visitorid", "session_idx"]).agg(
        (pl.col("timestamp").max() - pl.col("timestamp").min()).alias("session_ms"),
        pl.len().alias("session_events"),
    )
    per_user_sessions = sessions.group_by("visitorid").agg(
        pl.len().alias("n_sessions"),
        (pl.col("session_ms").mean() / MS_PER_MIN).alias("mean_session_min"),
    )

    users = ev.group_by("visitorid").agg(
        pl.len().alias("n_events"),
        pl.col("day_idx").n_unique().alias("n_active_days"),
        pl.col("timestamp").min().alias("first_ts"),
        pl.col("timestamp").max().alias("last_ts"),
        (pl.col("event") == "view").sum().alias("n_views"),
        pl.col("itemid").filter(pl.col("event") == "view").n_unique().alias("n_distinct_items_viewed"),
        (pl.col("event") == "addtocart").sum().alias("n_addtocart"),
        (pl.col("event") == "transaction").sum().alias("n_transactions"),
        pl.col("timestamp").filter(pl.col("event") == "addtocart").min().alias("first_atc_ts"),
        pl.col("timestamp").filter(pl.col("event") == "transaction").min().alias("first_txn_ts"),
        pl.col("timestamp").filter(pl.col("event") == "transaction").max().alias("last_txn_ts"),
    ).join(per_user_sessions, on="visitorid", how="left")

    if args.min_active_days > 0:
        before = users.height
        users = users.filter(pl.col("n_active_days") >= args.min_active_days)
        ev = ev.join(users.select("visitorid"), on="visitorid", how="semi")
        n_events = ev.height
        print(
            f"\n  POPULATION RESTRICTED to users with >= {args.min_active_days} "
            f"active days: {users.height:,} of {before:,} "
            f"({pct(users.height, before):.2f}%)"
        )
        out["restriction"] = {
            "min_active_days": args.min_active_days,
            "users_before": before,
            "users_after": users.height,
            "pct_retained": pct(users.height, before),
        }

    n_users = users.height

    # -------------------------------------------------------------- A. repeat
    section("A. REPEAT USAGE")
    q = {p: float(users["n_events"].quantile(p)) for p in (0.25, 0.5, 0.75, 0.90, 0.99)}
    n_3plus = users.filter(pl.col("n_active_days") >= 3).height
    n_2plus = users.filter(pl.col("n_active_days") >= 2).height
    n_1event = users.filter(pl.col("n_events") == 1).height

    row("Total distinct users", n_users)
    row("Total events", n_events)
    row("Events per user: p25", q[0.25])
    row("Events per user: median", q[0.5])
    row("Events per user: p75", q[0.75])
    row("Events per user: p90", q[0.90])
    row("Events per user: p99", q[0.99])
    row("Users with exactly 1 event", n_1event, f"{pct(n_1event, n_users):.2f}%")
    row("Users with 2+ active days", n_2plus, f"{pct(n_2plus, n_users):.2f}%")
    row("Users with 3+ ACTIVE DAYS", n_3plus, f"{pct(n_3plus, n_users):.2f}%  <-- threshold")

    pct_3plus = pct(n_3plus, n_users)
    out["A_repeat_usage"] = {
        "total_users": n_users,
        "total_events": n_events,
        "events_per_user_p25": q[0.25],
        "events_per_user_median": q[0.5],
        "events_per_user_p75": q[0.75],
        "events_per_user_p90": q[0.90],
        "events_per_user_p99": q[0.99],
        "users_single_event": n_1event,
        "users_2plus_active_days": n_2plus,
        "users_3plus_active_days": n_3plus,
        "pct_users_3plus_active_days": pct_3plus,
    }

    # -------------------------------------------------------------- B. window
    section(f"B. OBSERVATION WINDOW ({args.pre_days}d pre / {args.post_days}d post)")
    elig_lo, elig_hi = t_min + pre_ms, t_max - post_ms
    row("Data start (UTC)", ts_to_iso(t_min))
    row("Data end (UTC)", ts_to_iso(t_max))
    row("Eligible index-date window opens", ts_to_iso(elig_lo))
    row("Eligible index-date window closes", ts_to_iso(elig_hi))
    row("Eligible window width (days)", round((elig_hi - elig_lo) / MS_PER_DAY, 2))

    treated = users.filter(pl.col("n_addtocart") > 0)
    control = users.filter(pl.col("n_addtocart") == 0)

    # Treated: index date = first add-to-cart. Needs a full calendar pre-window
    # and a full calendar post-window inside the observation period.
    treated_full = treated.filter(
        (pl.col("first_atc_ts") >= elig_lo) & (pl.col("first_atc_ts") <= elig_hi)
    )
    # Control: index date is assigned from a matched treated unit, so the
    # binding requirement is that the user existed before the window closes,
    # i.e. an index date can be placed after their first event with a full
    # post-window still observable.
    control_elig = control.filter(pl.col("first_ts") <= elig_hi)

    n_treated_full = treated_full.height
    n_control_elig = control_elig.height
    users_full_window = n_treated_full + n_control_elig

    row("Treated users with full pre+post window", n_treated_full,
        f"of {treated.height:,} treated")
    row("Control users assignable an index date", n_control_elig,
        f"of {control.height:,} control")
    row("TOTAL users with full pre+post history", users_full_window, "<-- threshold")

    # Distribution of first-addtocart across the span
    atc_pos = treated.select(
        ((pl.col("first_atc_ts") - t_min) / MS_PER_DAY).alias("day_of_span")
    )
    atc_q = {p: round(float(atc_pos["day_of_span"].quantile(p)), 2)
             for p in (0.05, 0.25, 0.5, 0.75, 0.95)}
    row("First add-to-cart, day-of-span p05", atc_q[0.05])
    row("First add-to-cart, day-of-span p25", atc_q[0.25])
    row("First add-to-cart, day-of-span median", atc_q[0.5])
    row("First add-to-cart, day-of-span p75", atc_q[0.75])
    row("First add-to-cart, day-of-span p95", atc_q[0.95])

    out["B_window"] = {
        "data_start_utc": ts_to_iso(t_min),
        "data_end_utc": ts_to_iso(t_max),
        "eligible_window_open_utc": ts_to_iso(elig_lo),
        "eligible_window_close_utc": ts_to_iso(elig_hi),
        "eligible_window_days": round((elig_hi - elig_lo) / MS_PER_DAY, 2),
        "treated_with_full_window": n_treated_full,
        "control_assignable_index": n_control_elig,
        "users_with_full_window": users_full_window,
        "first_addtocart_day_of_span_quantiles": atc_q,
    }

    # ----------------------------------------------------------- C. treatment
    section("C. TREATMENT DEFINITION (first add-to-cart)")
    n_treated = treated.height
    n_control = control.height
    pct_atc = pct(n_treated, n_users)

    lag = treated.select(
        ((pl.col("first_atc_ts") - pl.col("first_ts")) / MS_PER_DAY).alias("days_to_atc")
    )
    lag_q = {p: round(float(lag["days_to_atc"].quantile(p)), 4)
             for p in (0.25, 0.5, 0.75, 0.90, 0.99)}
    same_session_atc = treated.filter(
        (pl.col("first_atc_ts") - pl.col("first_ts")) <= SESSION_GAP_MIN * MS_PER_MIN
    ).height

    row("Users with 1+ addtocart (TREATED)", n_treated, f"{pct_atc:.2f}%  <-- threshold")
    row("Users with no addtocart (CONTROL POOL)", n_control, "<-- threshold")
    row("Days first-event -> first-addtocart: p25", lag_q[0.25])
    row("Days first-event -> first-addtocart: median", lag_q[0.5])
    row("Days first-event -> first-addtocart: p75", lag_q[0.75])
    row("Days first-event -> first-addtocart: p90", lag_q[0.90])
    row("Treated whose first ATC is within 30min of", same_session_atc,
        f"{pct(same_session_atc, n_treated):.2f}% of treated")
    row("  their very first event", "", "(no usable pre-period)")

    out["C_treatment"] = {
        "treated_users": n_treated,
        "pct_users_ever_addtocart": pct_atc,
        "control_pool_size": n_control,
        "days_first_event_to_first_atc_quantiles": lag_q,
        "treated_atc_in_first_session": same_session_atc,
        "pct_treated_atc_in_first_session": pct(same_session_atc, n_treated),
    }

    # ------------------------------------------------------------- D. outcome
    section("D. OUTCOME VIABILITY (transactions)")
    n_any_txn = users.filter(pl.col("n_transactions") > 0).height

    # Treated: transaction strictly after the index date, within the post window.
    treated_post_txn = treated.filter(
        pl.col("last_txn_ts").is_not_null()
        & (pl.col("last_txn_ts") > pl.col("first_atc_ts"))
    ).height
    # Restricted to those with a full observable post-window.
    tf_post_txn = treated_full.filter(
        pl.col("last_txn_ts").is_not_null()
        & (pl.col("last_txn_ts") > pl.col("first_atc_ts"))
        & (pl.col("last_txn_ts") <= pl.col("first_atc_ts") + post_ms)
    ).height
    control_txn = control.filter(pl.col("n_transactions") > 0).height

    row("Users with 1+ transaction (any time)", n_any_txn, f"{pct(n_any_txn, n_users):.2f}%")
    row("Treated with a transaction AFTER first ATC", treated_post_txn,
        f"{pct(treated_post_txn, n_treated):.2f}% of treated")
    row(f"  ... within {args.post_days}d, full-window treated only", tf_post_txn,
        f"{pct(tf_post_txn, n_treated_full):.2f}% of {n_treated_full:,}  <-- threshold")
    row("Control users with any transaction", control_txn,
        f"{pct(control_txn, n_control):.4f}% of control")

    pct_post_txn = pct(tf_post_txn, n_treated_full)
    out["D_outcome"] = {
        "users_with_any_transaction": n_any_txn,
        "pct_users_with_any_transaction": pct(n_any_txn, n_users),
        "treated_with_post_index_transaction": treated_post_txn,
        "pct_treated_with_post_index_transaction": pct(treated_post_txn, n_treated),
        "treated_full_window_post_index_transaction": tf_post_txn,
        "pct_post_index_transaction": pct_post_txn,
        "control_with_any_transaction": control_txn,
        "pct_control_with_any_transaction": pct(control_txn, n_control),
        "naive_unadjusted_gap_pct_points": round(
            pct(treated_post_txn, n_treated) - pct(control_txn, n_control), 4
        ),
    }

    # ---------------------------------------------------------- E. covariates
    section("E. COVARIATE VIABILITY (strictly pre-index, treated users)")
    # Recompute the five covariates using only events strictly before the
    # index date, for treated users with a full window. This is the real test:
    # not "can the column be built" but "is it non-degenerate pre-index".
    idx = treated_full.select(["visitorid", "first_atc_ts"])
    pre = ev.join(idx, on="visitorid", how="inner").filter(
        (pl.col("timestamp") < pl.col("first_atc_ts"))
        & (pl.col("timestamp") >= pl.col("first_atc_ts") - pre_ms)
    )
    pre_sessions = pre.group_by(["visitorid", "session_idx"]).agg(
        (pl.col("timestamp").max() - pl.col("timestamp").min()).alias("session_ms")
    ).group_by("visitorid").agg(
        pl.len().alias("pre_n_sessions"),
        (pl.col("session_ms").mean() / MS_PER_MIN).alias("pre_mean_session_min"),
    )
    pre_cov = pre.group_by("visitorid").agg(
        (pl.col("event") == "view").sum().alias("pre_view_count"),
        pl.col("itemid").filter(pl.col("event") == "view").n_unique().alias("pre_distinct_items"),
        pl.col("day_idx").n_unique().alias("pre_days_active"),
    ).join(pre_sessions, on="visitorid", how="left")

    # Treated users with NO pre-index events get structural zeros, not nulls.
    cov = idx.join(pre_cov, on="visitorid", how="left").with_columns(
        pl.col("pre_view_count").fill_null(0),
        pl.col("pre_distinct_items").fill_null(0),
        pl.col("pre_days_active").fill_null(0),
        pl.col("pre_n_sessions").fill_null(0),
        pl.col("pre_mean_session_min").fill_null(0.0),
    )
    n_cov = cov.height
    n_zero_pre = cov.filter(pl.col("pre_view_count") == 0).height

    cov_summary = {}
    for name in ("pre_view_count", "pre_distinct_items", "pre_n_sessions",
                 "pre_days_active", "pre_mean_session_min"):
        s = cov[name]
        nonzero = cov.filter(pl.col(name) > 0).height
        cov_summary[name] = {
            "median": round(float(s.median()), 4),
            "mean": round(float(s.mean()), 4),
            "p90": round(float(s.quantile(0.90)), 4),
            "pct_nonzero": pct(nonzero, n_cov),
        }
        row(f"{name}: median / mean / p90", "", "")
        row(f"    median={s.median():.2f}  mean={s.mean():.2f}  p90={s.quantile(0.90):.2f}",
            "", f"{pct(nonzero, n_cov):.1f}% nonzero")

    row("Treated w/ full window and ZERO pre-index events", n_zero_pre,
        f"{pct(n_zero_pre, n_cov):.2f}% -- no covariate signal")
    row("Treated w/ any pre-index signal", n_cov - n_zero_pre,
        f"{pct(n_cov - n_zero_pre, n_cov):.2f}%")

    # Pre-period adequacy. Matching can only work if the pre-index covariates
    # carry variation. Count treated units clearing progressively harder bars.
    print("\n  -- Pre-period adequacy (treated, full window) --")
    adequacy = {}
    for bar in (1, 3, 5, 10):
        k = cov.filter(pl.col("pre_view_count") >= bar).height
        adequacy[f"pre_view_count_ge_{bar}"] = {"n": k, "pct": pct(k, n_cov)}
        row(f"Treated with >= {bar} pre-index views", k, f"{pct(k, n_cov):.2f}%")
    for bar in (2, 3):
        k = cov.filter(pl.col("pre_days_active") >= bar).height
        adequacy[f"pre_days_active_ge_{bar}"] = {"n": k, "pct": pct(k, n_cov)}
        row(f"Treated with >= {bar} pre-index ACTIVE DAYS", k, f"{pct(k, n_cov):.2f}%")
    k = cov.filter(pl.col("pre_n_sessions") >= 2).height
    adequacy["pre_n_sessions_ge_2"] = {"n": k, "pct": pct(k, n_cov)}
    row("Treated with >= 2 pre-index sessions", k, f"{pct(k, n_cov):.2f}%")

    out["E_covariates"] = {
        "treated_full_window_evaluated": n_cov,
        "treated_with_zero_pre_index_events": n_zero_pre,
        "pct_treated_with_zero_pre_index_events": pct(n_zero_pre, n_cov),
        "covariate_summary": cov_summary,
        "pre_period_adequacy": adequacy,
    }

    # --------------------------------------------------------------- verdict
    section("VERDICT")
    measured = {
        "pct_users_3plus_active_days": pct_3plus,
        "users_with_full_window": users_full_window,
        "pct_users_ever_addtocart": pct_atc,
        "control_pool_size": n_control,
        "pct_post_index_transaction": pct_post_txn,
    }
    grades = {}
    print(f"  {'Check':<40} {'Value':>14}  {'Pass rule':<18} Grade")
    print(f"  {'-' * 40} {'-' * 14}  {'-' * 18} -----")
    for key, val in measured.items():
        t = THRESHOLDS[key]
        g = grade(key, val)
        grades[key] = g
        shown = f"{val:,.2f}{'%' if t['unit'] == '%' else ''}" if t["unit"] == "%" else f"{val:,}"
        print(f"  {t['label']:<40} {shown:>14}  {t['pass_txt']:<18} {g}")

    if any(g == "FAIL" for g in grades.values()):
        verdict = "FAIL"
    elif any(g == "MARGINAL" for g in grades.values()):
        verdict = "MARGINAL"
    else:
        verdict = "PASS"

    n_fail = sum(g == "FAIL" for g in grades.values())
    n_marg = sum(g == "MARGINAL" for g in grades.values())
    n_pass = sum(g == "PASS" for g in grades.values())
    print(f"\n  {n_pass} pass, {n_marg} marginal, {n_fail} fail")
    print(f"\n  OVERALL VERDICT: {verdict}\n")

    out["thresholds"] = {
        k: {"label": v["label"], "pass": v["pass_txt"],
            "marginal": v["marginal_txt"], "fail": v["fail_txt"]}
        for k, v in THRESHOLDS.items()
    }
    out["measured"] = measured
    out["grades"] = grades
    out["verdict"] = verdict

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    suffix = ""
    if (args.pre_days, args.post_days) != (30, 30):
        suffix += f"_{args.pre_days}d{args.post_days}d"
    if args.min_active_days > 0:
        suffix += f"_min{args.min_active_days}days"
    dest = RESULTS_DIR / f"phase0_viability{suffix}.json"
    dest.write_text(json.dumps(out, indent=2))
    print(f"  Written to {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
