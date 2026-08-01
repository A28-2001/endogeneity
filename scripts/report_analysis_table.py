"""Summarise the built analysis table: eligibility funnel and pre-treatment balance.

Deliberately does NOT report the outcome broken down by arm. That comparison is
the Phase 2 naive estimate, and spec section 6 requires PREREGISTRATION.md to be
committed before any estimate is produced on real data. The outcome is reported
POOLED across arms only, as a data-quality check.

Usage
-----
    python scripts/report_analysis_table.py
    python scripts/report_analysis_table.py --sweep     # run the genre x window grid
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb

sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[1]))
from endogeneity.config import dbt_vars  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
DBT_DIR = REPO_ROOT / "dbt_project"
DB_PATH = REPO_ROOT / "data" / "endogeneity.duckdb"
RESULTS_DIR = REPO_ROOT / "results"

COVARIATES = ["pre_event_count", "pre_distinct_genres", "pre_days_active",
              "pre_n_sessions", "pre_mean_session_min",
              "tenure_at_index_days", "index_calendar_year"]


def q(con, sql: str):
    return con.sql(sql).fetchall()


def summarise(con) -> dict:
    (n_all, n_pre, n_post, n_hist, n_period, n_elig) = q(con, """
        select count(*),
               sum(has_full_pre_window::int),
               sum(has_full_post_window::int),
               sum(has_pre_history::int),
               sum(in_study_period::int),
               sum(is_eligible::int)
        from int_analysis_candidates
    """)[0]

    funnel_by_arm = q(con, """
        select is_treated, count(*) as n,
               sum(has_full_pre_window::int)  as full_pre,
               sum(has_full_post_window::int) as full_post,
               sum(has_pre_history::int)      as has_hist,
               sum(in_study_period::int)      as in_period,
               sum(is_eligible::int)          as eligible
        from int_analysis_candidates group by 1 order by 1 desc
    """)

    (n_final, n_t, n_c) = q(con, """
        select count(*), sum(is_treated::int), sum((not is_treated)::int)
        from analysis_users
    """)[0]

    # Pre-treatment covariate means by arm. This is a DESIGN diagnostic (how
    # different the arms are before treatment), not a result.
    bal = {}
    for cov in COVARIATES:
        t_mean, c_mean, t_sd, c_sd = q(con, f"""
            select avg({cov}) filter (where is_treated),
                   avg({cov}) filter (where not is_treated),
                   stddev_samp({cov}) filter (where is_treated),
                   stddev_samp({cov}) filter (where not is_treated)
            from analysis_users
        """)[0]
        pooled = (((t_sd or 0) ** 2 + (c_sd or 0) ** 2) / 2) ** 0.5
        smd = ((t_mean or 0) - (c_mean or 0)) / pooled if pooled else 0.0
        bal[cov] = {"treated_mean": round(t_mean or 0, 3),
                    "control_mean": round(c_mean or 0, 3),
                    "smd": round(smd, 4)}

    # Outcome POOLED only -- see module docstring.
    o = q(con, """
        select avg(post_outcome_count), median(post_outcome_count),
               quantile_cont(post_outcome_count, 0.9), max(post_outcome_count)
        from analysis_users
    """)[0]

    return {
        "candidates": n_all,
        "funnel": {"has_full_pre_window": n_pre, "has_full_post_window": n_post,
                   "has_pre_history": n_hist, "in_study_period": n_period,
                   "eligible": n_elig},
        "funnel_by_arm": [
            {"is_treated": bool(r[0]), "n": r[1], "full_pre": r[2],
             "full_post": r[3], "has_pre_history": r[4],
             "in_study_period": r[5], "eligible": r[6]}
            for r in funnel_by_arm
        ],
        "analysis_table": {"n": n_final, "treated": n_t, "control": n_c,
                           "adoption_pct": round(100 * n_t / n_final, 2) if n_final else 0},
        "pre_treatment_balance": bal,
        "outcome_pooled": {"mean": round(o[0] or 0, 2), "median": o[1],
                           "p90": o[2], "max": o[3]},
    }


def print_summary(s: dict, header: str) -> None:
    print(f"\n{'=' * 76}\n{header}\n{'=' * 76}")
    f = s["funnel"]
    print(f"  Candidates (all users)                    {s['candidates']:>12,}")
    print(f"    with full pre-window                    {f['has_full_pre_window']:>12,}")
    print(f"    with full post-window                   {f['has_full_post_window']:>12,}")
    print(f"    with >=1 pre-index event                {f['has_pre_history']:>12,}")
    print(f"    index date inside study period          {f['in_study_period']:>12,}")
    print(f"    ELIGIBLE (all three)                    {f['eligible']:>12,}")
    print("\n  Eligibility by arm:")
    print(f"    {'arm':<10}{'users':>12}{'full pre':>12}{'full post':>12}"
          f"{'pre hist':>12}{'in period':>12}{'eligible':>12}{'kept %':>9}")
    for r in s["funnel_by_arm"]:
        arm = "treated" if r["is_treated"] else "control"
        kept = 100 * r["eligible"] / r["n"] if r["n"] else 0
        print(f"    {arm:<10}{r['n']:>12,}{r['full_pre']:>12,}{r['full_post']:>12,}"
              f"{r['has_pre_history']:>12,}{r['in_study_period']:>12,}"
              f"{r['eligible']:>12,}{kept:>8.1f}%")

    a = s["analysis_table"]
    print(f"\n  Analysis table (after 50k cap):           {a['n']:>12,}")
    print(f"    treated                                 {a['treated']:>12,}")
    print(f"    control                                 {a['control']:>12,}")
    print(f"    adoption rate                           {a['adoption_pct']:>11.2f}%")

    print("\n  Pre-treatment covariate balance (BEFORE any matching):")
    print(f"    {'covariate':<24}{'treated':>12}{'control':>12}{'SMD':>10}")
    for cov, v in s["pre_treatment_balance"].items():
        flag = "  <-- large" if abs(v["smd"]) > 0.5 else ""
        print(f"    {cov:<24}{v['treated_mean']:>12.2f}{v['control_mean']:>12.2f}"
              f"{v['smd']:>10.3f}{flag}")

    o = s["outcome_pooled"]
    print(f"\n  Outcome, POOLED across arms (not an estimate -- see docstring):")
    print(f"    post_outcome_count  mean={o['mean']}  median={o['median']}  "
          f"p90={o['p90']}  max={o['max']}")


def run_dbt(genre: str, post_days: int) -> None:
    """Rebuild through the same config path everything else uses.

    Goes via endogeneity.config rather than hand-assembling vars, so a sweep can
    never silently run against different parameters than a normal build.
    """
    subprocess.run(
        [str(REPO_ROOT / ".venv" / "bin" / "dbt"), "build",
         "--vars", json.dumps(dbt_vars({"genre": genre, "post_days": post_days}))],
        cwd=DBT_DIR, check=True, capture_output=True,
        env={**os.environ, "DBT_PROFILES_DIR": "."},
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sweep", action="store_true",
                    help="rebuild across the genre x post-window grid and compare")
    args = ap.parse_args()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    if not args.sweep:
        con = duckdb.connect(str(DB_PATH), read_only=True)
        s = summarise(con)
        print_summary(s, "ANALYSIS TABLE (current dbt vars)")
        return 0

    grid = [(g, d) for g in ("Documentary", "Film-Noir") for d in (30, 90)]
    out = {}
    for genre, post_days in grid:
        print(f"\nBuilding: genre={genre}, post_days={post_days} ...", flush=True)
        run_dbt(genre, post_days)
        con = duckdb.connect(str(DB_PATH), read_only=True)
        s = summarise(con)
        con.close()
        out[f"{genre}_{post_days}d"] = s
        print_summary(s, f"genre={genre}   post_days={post_days}")

    print(f"\n{'=' * 76}\nDECISION GRID\n{'=' * 76}")
    print(f"  {'config':<24}{'eligible':>11}{'analysis n':>12}{'treated':>10}"
          f"{'adopt %':>10}{'outcome mean':>14}")
    for k, s in out.items():
        a, o = s["analysis_table"], s["outcome_pooled"]
        print(f"  {k:<24}{s['funnel']['eligible']:>11,}{a['n']:>12,}"
              f"{a['treated']:>10,}{a['adoption_pct']:>9.2f}%{o['mean']:>14.1f}")

    dest = RESULTS_DIR / "phase1_analysis_table_sweep.json"
    dest.write_text(json.dumps(
        {"generated_at": datetime.now(timezone.utc).isoformat(), "grid": out}, indent=2))
    print(f"\n  Written to {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
