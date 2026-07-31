"""Phase 0 viability check. Dataset-agnostic.

Answers one question: can this dataset support the study at all?

The study needs, per user: a pre-period to measure covariates, an index date
(the user's first treatment event), and a post-period to observe the outcome.
This script measures whether enough users clear that bar, on any event log that
`endogeneity.datasets` can normalise.

    RetailRocket  treatment = first add-to-cart,  outcome = transaction
    MovieLens     treatment = first rating in a genre, outcome = return activity

Sections A-E follow endogeneity_phase0.md Step 4. Thresholds and the verdict
follow Step 5, encoded as data below so the verdict is computed, not asserted.

Usage
-----
    python scripts/inspect_data.py                                  # retailrocket
    python scripts/inspect_data.py --dataset movielens --list-genres
    python scripts/inspect_data.py --dataset movielens --genre Horror
    python scripts/inspect_data.py --pre-days 14 --post-days 14
    python scripts/inspect_data.py --min-active-days 3
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from endogeneity.datasets import (  # noqa: E402
    load_movielens, load_retailrocket, movielens_genre_table,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = REPO_ROOT / "results"

SESSION_GAP_MIN = 30
MS_PER_DAY = 86_400_000
MS_PER_MIN = 60_000

# Step 5 thresholds, verbatim from the spec.
THRESHOLDS = {
    "pct_users_3plus_active_days": {
        "label": "Users with 3+ active days",
        "pass": lambda v: v > 20.0, "fail": lambda v: v < 10.0,
        "pass_txt": "> 20%", "marginal_txt": "10-20%", "fail_txt": "< 10%", "unit": "%",
    },
    "users_with_full_window": {
        "label": "Users with full pre+post history",
        "pass": lambda v: v > 10_000, "fail": lambda v: v < 3_000,
        "pass_txt": "> 10,000", "marginal_txt": "3,000-10,000", "fail_txt": "< 3,000",
        "unit": "users",
    },
    "pct_users_ever_treated": {
        "label": "Users who ever adopt (treatment)",
        "pass": lambda v: 10.0 <= v <= 60.0,
        "fail": lambda v: v < 5.0 or v > 75.0,
        "pass_txt": "10-60%", "marginal_txt": "5-10% or 60-75%",
        "fail_txt": "< 5% or > 75%", "unit": "%",
    },
    "control_pool_size": {
        "label": "Control pool (never adopt)",
        "pass": lambda v: v > 20_000, "fail": lambda v: v < 5_000,
        "pass_txt": "> 20,000", "marginal_txt": "5,000-20,000", "fail_txt": "< 5,000",
        "unit": "users",
    },
    "pct_post_index_outcome": {
        "label": "Post-index outcome rate",
        "pass": lambda v: v > 2.0, "fail": lambda v: v < 0.5,
        "pass_txt": "> 2%", "marginal_txt": "0.5-2%", "fail_txt": "< 0.5%", "unit": "%",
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
    ap.add_argument("--dataset", choices=("retailrocket", "movielens"),
                    default="retailrocket")
    ap.add_argument("--genre", default=None,
                    help="MovieLens only: genre defining the treatment event")
    ap.add_argument("--list-genres", action="store_true",
                    help="MovieLens only: print per-genre adoption rates and exit")
    ap.add_argument("--pre-days", type=int, default=30)
    ap.add_argument("--post-days", type=int, default=30)
    ap.add_argument("--min-active-days", type=int, default=0,
                    help="Restrict population to users with >= N distinct active days")
    args = ap.parse_args()

    if args.list_genres:
        tbl = movielens_genre_table()
        section("MOVIELENS GENRES (adoption rate = share of users who ever rate it)")
        print(f"  {'genre':<22}{'adopters':>12}{'% of users':>12}{'ratings':>14}")
        print(f"  {'-' * 22}{'-' * 12}{'-' * 12}{'-' * 14}")
        for r in tbl.iter_rows(named=True):
            band = ""
            if 10.0 <= r["pct_users"] <= 60.0:
                band = "  <- in 10-60% pass band"
            print(f"  {r['genre']:<22}{r['adopters']:>12,}{r['pct_users']:>11.2f}%"
                  f"{r['ratings']:>14,}{band}")
        return 0

    if args.dataset == "movielens":
        if not args.genre:
            raise SystemExit("--dataset movielens requires --genre (or --list-genres)")
        ev, meta = load_movielens(args.genre)
    else:
        ev, meta = load_retailrocket()

    pre_ms, post_ms = args.pre_days * MS_PER_DAY, args.post_days * MS_PER_DAY

    out: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": meta["dataset"],
        "treatment_label": meta["treatment_label"],
        "outcome_label": meta["outcome_label"],
        "license": meta["license"],
        "params": {
            "pre_days": args.pre_days, "post_days": args.post_days,
            "session_gap_minutes": SESSION_GAP_MIN,
            "min_active_days": args.min_active_days,
        },
    }

    # ---------------------------------------------------------------- quality
    section(f"DATA QUALITY / SANITY  [{meta['dataset']}]")
    n_events = ev.height
    t_min, t_max = ev["timestamp"].min(), ev["timestamp"].max()
    span_days = (t_max - t_min) / MS_PER_DAY
    row("Treatment event", meta["treatment_label"])
    row("Outcome event", meta["outcome_label"])
    row("Source timestamp unit", meta["timestamp_unit_in_source"])
    row("Total event rows", n_events)
    for k, v in meta["quality"].items():
        row(f"  {k}", v)
    row("Null user_id", int(ev["user_id"].null_count()))
    row("Null timestamp", int(ev["timestamp"].null_count()))
    row("First event (UTC)", ts_to_iso(t_min))
    row("Last event (UTC)", ts_to_iso(t_max))
    row("Observation span (days)", round(span_days, 2))
    row("Treatment-flagged events", int(ev["is_treatment"].sum()))
    row("Outcome-flagged events", int(ev["is_outcome"].sum()))

    out["quality"] = {
        "total_events": n_events,
        "first_event_utc": ts_to_iso(t_min), "last_event_utc": ts_to_iso(t_max),
        "span_days": round(span_days, 2),
        "treatment_flagged_events": int(ev["is_treatment"].sum()),
        **{k: v for k, v in meta["quality"].items()},
    }

    # ------------------------------------------------------- sessionization
    ev = ev.sort(["user_id", "timestamp"])
    ev = ev.with_columns(
        (pl.col("timestamp") - pl.col("timestamp").shift(1).over("user_id")).alias("gap_ms")
    ).with_columns(
        (pl.col("gap_ms").is_null() | (pl.col("gap_ms") > SESSION_GAP_MIN * MS_PER_MIN))
        .cast(pl.Int32).alias("is_new_session")
    ).with_columns(
        pl.col("is_new_session").cum_sum().over("user_id").alias("session_idx")
    ).with_columns(
        (pl.col("timestamp") // MS_PER_DAY).alias("day_idx")
    )

    per_user_sessions = ev.group_by(["user_id", "session_idx"]).agg(
        (pl.col("timestamp").max() - pl.col("timestamp").min()).alias("session_ms"),
    ).group_by("user_id").agg(
        pl.len().alias("n_sessions"),
        (pl.col("session_ms").mean() / MS_PER_MIN).alias("mean_session_min"),
    )

    users = ev.group_by("user_id").agg(
        pl.len().alias("n_events"),
        pl.col("day_idx").n_unique().alias("n_active_days"),
        pl.col("timestamp").min().alias("first_ts"),
        pl.col("is_treatment").sum().alias("n_treatment_events"),
        pl.col("is_outcome").sum().alias("n_outcome_events"),
        pl.col("timestamp").filter(pl.col("is_treatment")).min().alias("index_ts"),
        pl.col("timestamp").filter(pl.col("is_outcome")).max().alias("last_outcome_ts"),
    ).join(per_user_sessions, on="user_id", how="left")

    if args.min_active_days > 0:
        before = users.height
        users = users.filter(pl.col("n_active_days") >= args.min_active_days)
        ev = ev.join(users.select("user_id"), on="user_id", how="semi")
        n_events = ev.height
        print(f"\n  POPULATION RESTRICTED to users with >= {args.min_active_days} "
              f"active days: {users.height:,} of {before:,} "
              f"({pct(users.height, before):.2f}%)")
        out["restriction"] = {
            "min_active_days": args.min_active_days, "users_before": before,
            "users_after": users.height, "pct_retained": pct(users.height, before),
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
    for p in (0.25, 0.5, 0.75, 0.90, 0.99):
        row(f"Events per user: p{int(p * 100)}", q[p])
    row("Users with exactly 1 event", n_1event, f"{pct(n_1event, n_users):.2f}%")
    row("Users with 2+ active days", n_2plus, f"{pct(n_2plus, n_users):.2f}%")
    row("Users with 3+ ACTIVE DAYS", n_3plus,
        f"{pct(n_3plus, n_users):.2f}%  <-- threshold")

    pct_3plus = pct(n_3plus, n_users)
    out["A_repeat_usage"] = {
        "total_users": n_users, "total_events": n_events,
        **{f"events_per_user_p{int(p * 100)}": q[p] for p in q},
        "users_single_event": n_1event,
        "users_3plus_active_days": n_3plus,
        "pct_users_3plus_active_days": pct_3plus,
    }

    # -------------------------------------------------------------- B. window
    section(f"B. OBSERVATION WINDOW ({args.pre_days}d pre / {args.post_days}d post)")
    elig_lo, elig_hi = t_min + pre_ms, t_max - post_ms
    row("Eligible index-date window opens", ts_to_iso(elig_lo))
    row("Eligible index-date window closes", ts_to_iso(elig_hi))
    row("Eligible window width (days)", round((elig_hi - elig_lo) / MS_PER_DAY, 2))

    treated = users.filter(pl.col("n_treatment_events") > 0)
    control = users.filter(pl.col("n_treatment_events") == 0)

    treated_full = treated.filter(
        (pl.col("index_ts") >= elig_lo) & (pl.col("index_ts") <= elig_hi)
    )
    control_elig = control.filter(pl.col("first_ts") <= elig_hi)

    n_treated_full, n_control_elig = treated_full.height, control_elig.height
    users_full_window = n_treated_full + n_control_elig

    row("Treated users with full pre+post window", n_treated_full,
        f"of {treated.height:,} treated")
    row("Control users assignable an index date", n_control_elig,
        f"of {control.height:,} control")
    row("TOTAL users with full pre+post history", users_full_window, "<-- threshold")

    idx_pos = treated.select(
        ((pl.col("index_ts") - t_min) / MS_PER_DAY).alias("day_of_span"))
    idx_q = {p: round(float(idx_pos["day_of_span"].quantile(p)), 2)
             for p in (0.05, 0.25, 0.5, 0.75, 0.95)}
    for p in (0.05, 0.25, 0.5, 0.75, 0.95):
        row(f"Index date, day-of-span p{int(p * 100)}", idx_q[p])

    out["B_window"] = {
        "eligible_window_open_utc": ts_to_iso(elig_lo),
        "eligible_window_close_utc": ts_to_iso(elig_hi),
        "treated_with_full_window": n_treated_full,
        "control_assignable_index": n_control_elig,
        "users_with_full_window": users_full_window,
        "index_day_of_span_quantiles": idx_q,
    }

    # ----------------------------------------------------------- C. treatment
    section(f"C. TREATMENT DEFINITION ({meta['treatment_label']})")
    n_treated, n_control = treated.height, control.height
    pct_treated = pct(n_treated, n_users)

    lag = treated.select(
        ((pl.col("index_ts") - pl.col("first_ts")) / MS_PER_DAY).alias("days_to_index"))
    lag_q = {p: round(float(lag["days_to_index"].quantile(p)), 4)
             for p in (0.25, 0.5, 0.75, 0.90, 0.99)}
    same_session = treated.filter(
        (pl.col("index_ts") - pl.col("first_ts")) <= SESSION_GAP_MIN * MS_PER_MIN).height

    row("Users with 1+ treatment event (TREATED)", n_treated,
        f"{pct_treated:.2f}%  <-- threshold")
    row("Users with no treatment event (CONTROL)", n_control, "<-- threshold")
    for p in (0.25, 0.5, 0.75, 0.90):
        row(f"Days first-event -> index: p{int(p * 100)}", lag_q[p])
    row("Treated adopting within 30min of first event", same_session,
        f"{pct(same_session, n_treated):.2f}% (no usable pre-period)")

    out["C_treatment"] = {
        "treated_users": n_treated, "pct_users_ever_treated": pct_treated,
        "control_pool_size": n_control,
        "days_first_event_to_index_quantiles": lag_q,
        "treated_adopting_in_first_session": same_session,
        "pct_treated_adopting_in_first_session": pct(same_session, n_treated),
    }

    # ------------------------------------------------------------- D. outcome
    section("D. OUTCOME VIABILITY")
    n_any_outcome = users.filter(pl.col("n_outcome_events") > 0).height

    # Count outcome events falling strictly inside (index, index + post_days].
    # Done by joining events to index dates rather than from per-user min/max
    # aggregates: a user active both inside AND beyond the window would be
    # wrongly excluded by a max()-based test.
    idx_only = treated_full.select("user_id", "index_ts")
    post_out = (
        ev.filter(pl.col("is_outcome"))
        .join(idx_only, on="user_id", how="inner")
        .filter(
            (pl.col("timestamp") > pl.col("index_ts"))
            & (pl.col("timestamp") <= pl.col("index_ts") + post_ms)
        )
        .group_by("user_id").agg(pl.len().alias("n_post_outcome"))
    )
    tf_post = post_out.filter(pl.col("n_post_outcome") > 0).height
    treated_post_any = treated.filter(
        pl.col("last_outcome_ts").is_not_null()
        & (pl.col("last_outcome_ts") > pl.col("index_ts"))
    ).height
    control_outcome = control.filter(pl.col("n_outcome_events") > 0).height

    row("Users with 1+ outcome event (any time)", n_any_outcome,
        f"{pct(n_any_outcome, n_users):.2f}%")
    row("Treated with an outcome AFTER index (any time)", treated_post_any,
        f"{pct(treated_post_any, n_treated):.2f}% of treated")
    row(f"  ... within {args.post_days}d, full-window treated", tf_post,
        f"{pct(tf_post, n_treated_full):.2f}% of {n_treated_full:,}  <-- threshold")
    row("Control users with any outcome event", control_outcome,
        f"{pct(control_outcome, n_control):.4f}% of control")

    # A binary outcome saturated near 0% OR near 100% cannot support an effect
    # estimate: there is no variance to explain. The spec's threshold only
    # guards the low side, so check the high side and the count distribution too.
    counts = treated_full.select("user_id").join(post_out, on="user_id", how="left").with_columns(
        pl.col("n_post_outcome").fill_null(0)
    )["n_post_outcome"]
    cnt_q = {p: round(float(counts.quantile(p)), 2) for p in (0.25, 0.5, 0.75, 0.90)}
    print(f"\n  -- Outcome shape (full-window treated, {args.post_days}d post) --")
    for p in (0.25, 0.5, 0.75, 0.90):
        row(f"Post-index outcome COUNT p{int(p * 100)}", cnt_q[p])
    row("Post-index outcome count mean", round(float(counts.mean()), 2))

    horizons = {}
    for h_days in (30, 90, 180, 365):
        h_ms = h_days * MS_PER_DAY
        # Only users whose full h-day window is observable, else churn and
        # right-censoring are indistinguishable.
        obs = treated_full.filter(pl.col("index_ts") <= t_max - h_ms)
        if obs.height == 0:
            continue
        hit = (
            ev.filter(pl.col("is_outcome"))
            .join(obs.select("user_id", "index_ts"), on="user_id", how="inner")
            .filter((pl.col("timestamp") > pl.col("index_ts"))
                    & (pl.col("timestamp") <= pl.col("index_ts") + h_ms))
            .select("user_id").unique().height
        )
        horizons[f"{h_days}d"] = {"observable": obs.height, "retained": hit,
                                  "pct": pct(hit, obs.height)}
        row(f"Binary retention at {h_days}d", hit,
            f"{pct(hit, obs.height):.2f}% of {obs.height:,} observable")

    pct_post = pct(tf_post, n_treated_full)
    out["D_outcome"] = {
        "users_with_any_outcome": n_any_outcome,
        "treated_with_post_index_outcome_anytime": treated_post_any,
        "treated_full_window_post_index_outcome": tf_post,
        "pct_post_index_outcome": pct_post,
        "control_with_any_outcome": control_outcome,
        "pct_control_with_any_outcome": pct(control_outcome, n_control),
        "post_index_outcome_count_quantiles": cnt_q,
        "post_index_outcome_count_mean": round(float(counts.mean()), 2),
        "binary_retention_by_horizon": horizons,
    }

    # ---------------------------------------------------------- E. covariates
    section("E. COVARIATE VIABILITY (strictly pre-index, treated users)")
    pre = ev.join(idx_only, on="user_id", how="inner").filter(
        (pl.col("timestamp") < pl.col("index_ts"))
        & (pl.col("timestamp") >= pl.col("index_ts") - pre_ms)
    )
    pre_sessions = pre.group_by(["user_id", "session_idx"]).agg(
        (pl.col("timestamp").max() - pl.col("timestamp").min()).alias("session_ms")
    ).group_by("user_id").agg(
        pl.len().alias("pre_n_sessions"),
        (pl.col("session_ms").mean() / MS_PER_MIN).alias("pre_mean_session_min"),
    )
    pre_cov = pre.group_by("user_id").agg(
        pl.col("is_covariate").sum().alias("pre_event_count"),
        pl.col("item_id").filter(pl.col("is_covariate")).n_unique().alias("pre_distinct_items"),
        pl.col("day_idx").n_unique().alias("pre_days_active"),
    ).join(pre_sessions, on="user_id", how="left")

    cov = idx_only.join(pre_cov, on="user_id", how="left").with_columns(
        pl.col("pre_event_count").fill_null(0), pl.col("pre_distinct_items").fill_null(0),
        pl.col("pre_days_active").fill_null(0), pl.col("pre_n_sessions").fill_null(0),
        pl.col("pre_mean_session_min").fill_null(0.0),
    )
    n_cov = cov.height
    n_zero_pre = cov.filter(pl.col("pre_event_count") == 0).height

    cov_summary = {}
    for name in ("pre_event_count", "pre_distinct_items", "pre_n_sessions",
                 "pre_days_active", "pre_mean_session_min"):
        s = cov[name]
        nonzero = cov.filter(pl.col(name) > 0).height
        cov_summary[name] = {
            "median": round(float(s.median()), 4), "mean": round(float(s.mean()), 4),
            "p90": round(float(s.quantile(0.90)), 4), "pct_nonzero": pct(nonzero, n_cov),
        }
        row(f"{name}", "",
            f"median={s.median():.2f} mean={s.mean():.2f} p90={s.quantile(0.90):.2f} "
            f"({pct(nonzero, n_cov):.1f}% nonzero)")

    row("Treated w/ full window and ZERO pre-index events", n_zero_pre,
        f"{pct(n_zero_pre, n_cov):.2f}% -- no covariate signal")

    print("\n  -- Pre-period adequacy (treated, full window) --")
    adequacy = {}
    for bar in (1, 3, 5, 10):
        k = cov.filter(pl.col("pre_event_count") >= bar).height
        adequacy[f"pre_event_count_ge_{bar}"] = {"n": k, "pct": pct(k, n_cov)}
        row(f"Treated with >= {bar} pre-index events", k, f"{pct(k, n_cov):.2f}%")
    for bar in (2, 3):
        k = cov.filter(pl.col("pre_days_active") >= bar).height
        adequacy[f"pre_days_active_ge_{bar}"] = {"n": k, "pct": pct(k, n_cov)}
        row(f"Treated with >= {bar} pre-index ACTIVE DAYS", k, f"{pct(k, n_cov):.2f}%")
    k = cov.filter(pl.col("pre_n_sessions") >= 2).height
    adequacy["pre_n_sessions_ge_2"] = {"n": k, "pct": pct(k, n_cov)}
    row("Treated with >= 2 pre-index sessions", k, f"{pct(k, n_cov):.2f}%")

    # DiD feasibility (spec 8.6): the event study needs >= 4 pre-treatment
    # periods per unit. Count distinct 30-day periods with activity before the
    # index date, over the user's WHOLE history (not just the pre-window).
    periods = (
        ev.join(idx_only, on="user_id", how="inner")
        .filter(pl.col("timestamp") < pl.col("index_ts"))
        .with_columns(
            ((pl.col("index_ts") - pl.col("timestamp")) // (30 * MS_PER_DAY)).alias("period_back")
        )
        .group_by("user_id").agg(pl.col("period_back").n_unique().alias("n_pre_periods"))
    )
    pp = idx_only.join(periods, on="user_id", how="left").with_columns(
        pl.col("n_pre_periods").fill_null(0))
    print("\n  -- DiD feasibility: pre-treatment periods (30-day bins) --")
    for bar in (2, 4, 6):
        k = pp.filter(pl.col("n_pre_periods") >= bar).height
        adequacy[f"pre_periods_ge_{bar}"] = {"n": k, "pct": pct(k, n_cov)}
        note = "  <-- spec 8.6 requires >= 4" if bar == 4 else ""
        row(f"Treated with >= {bar} pre-index 30d periods", k, f"{pct(k, n_cov):.2f}%{note}")

    out["E_covariates"] = {
        "treated_full_window_evaluated": n_cov,
        "treated_with_zero_pre_index_events": n_zero_pre,
        "pct_treated_with_zero_pre_index_events": pct(n_zero_pre, n_cov),
        "covariate_summary": cov_summary, "pre_period_adequacy": adequacy,
    }

    # --------------------------------------------------------------- verdict
    section("VERDICT")
    measured = {
        "pct_users_3plus_active_days": pct_3plus,
        "users_with_full_window": users_full_window,
        "pct_users_ever_treated": pct_treated,
        "control_pool_size": n_control,
        "pct_post_index_outcome": pct_post,
    }
    grades = {}
    print(f"  {'Check':<40} {'Value':>14}  {'Pass rule':<18} Grade")
    print(f"  {'-' * 40} {'-' * 14}  {'-' * 18} -----")
    for key, val in measured.items():
        t = THRESHOLDS[key]
        g = grade(key, val)
        grades[key] = g
        shown = f"{val:,.2f}%" if t["unit"] == "%" else f"{val:,}"
        print(f"  {t['label']:<40} {shown:>14}  {t['pass_txt']:<18} {g}")

    if any(g == "FAIL" for g in grades.values()):
        verdict = "FAIL"
    elif any(g == "MARGINAL" for g in grades.values()):
        verdict = "MARGINAL"
    else:
        verdict = "PASS"

    n_f = sum(g == "FAIL" for g in grades.values())
    n_m = sum(g == "MARGINAL" for g in grades.values())
    print(f"\n  {len(grades) - n_f - n_m} pass, {n_m} marginal, {n_f} fail")
    print(f"\n  OVERALL VERDICT: {verdict}\n")

    out.update({
        "thresholds": {k: {"label": v["label"], "pass": v["pass_txt"],
                           "marginal": v["marginal_txt"], "fail": v["fail_txt"]}
                       for k, v in THRESHOLDS.items()},
        "measured": measured, "grades": grades, "verdict": verdict,
    })

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    tag = args.dataset if args.dataset == "retailrocket" else f"movielens_{args.genre.lower()}"
    suffix = ""
    if (args.pre_days, args.post_days) != (30, 30):
        suffix += f"_{args.pre_days}d{args.post_days}d"
    if args.min_active_days > 0:
        suffix += f"_min{args.min_active_days}days"
    dest = RESULTS_DIR / f"phase0_viability_{tag}{suffix}.json"
    dest.write_text(json.dumps(out, indent=2))
    print(f"  Written to {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
