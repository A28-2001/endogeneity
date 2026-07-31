"""Phase 1, leg 1: raw events -> Polars -> Parquet.

Reads the raw log, sessionizes it, and writes the granular tables that dbt will
read from disk via DuckDB's `read_parquet()`. This is the Extract + small-t half
of the pipeline; index dates, pre-index covariates, and the outcome window are
deliberately left to dbt.

Outputs (all in data/intermediate/, all gitignored):
    events_sessionized.parquet   one row per event, + session_idx, day_idx
    sessions.parquet             one row per (user_id, session_idx)
    user_timeline.parquet        one row per user, lifetime totals
    movies.parquet               item_id -> genre list  (MovieLens only)

The treatment definition is NOT baked in here. It depends on the genre choice,
which is a pre-registration decision; keeping it downstream means changing genre
re-runs a small join rather than sessionizing 32M rows again.

Usage
-----
    python scripts/build_events.py --dataset movielens
    python scripts/build_events.py --dataset retailrocket
    python scripts/build_events.py --dataset movielens --gap-minutes 60
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from endogeneity.datasets import load_events, load_movielens_movies  # noqa: E402
from endogeneity.events import (  # noqa: E402
    DEFAULT_GAP_MINUTES, MS_PER_DAY, build_sessions, build_user_timeline, sessionize,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
INTERMEDIATE = REPO_ROOT / "data" / "intermediate"
RESULTS_DIR = REPO_ROOT / "results"


def write(df: pl.DataFrame, path: Path, manifest: dict) -> None:
    df.write_parquet(path, compression="zstd", statistics=True)
    size_mb = path.stat().st_size / (1 << 20)
    manifest[path.name] = {"rows": df.height, "columns": df.width,
                           "size_mb": round(size_mb, 2)}
    print(f"  {path.name:<32} {df.height:>12,} rows  {df.width:>2} cols  {size_mb:>8.1f} MB")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset", choices=("movielens", "retailrocket"), default="movielens")
    ap.add_argument("--gap-minutes", type=int, default=DEFAULT_GAP_MINUTES)
    args = ap.parse_args()

    INTERMEDIATE.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    print(f"Loading raw events [{args.dataset}] ...")
    events, meta = load_events(args.dataset)
    print(f"  {events.height:,} events, {events['user_id'].n_unique():,} users")
    for k, v in meta["quality"].items():
        print(f"  quality.{k}: {v}")

    print(f"\nSessionizing (gap = {args.gap_minutes} min) ...")
    sess = sessionize(events, gap_minutes=args.gap_minutes)
    sessions = build_sessions(sess)
    timeline = build_user_timeline(sess, sessions)

    # ------------------------------------------------------------- invariants
    # Cheap assertions that would catch a broken sessionization before the data
    # ever reaches dbt. Each failure here is a silent-wrong-answer bug later.
    print("\nChecking invariants ...")
    checks: list[tuple[str, bool, str]] = []

    checks.append(("no events lost", sess.height == events.height,
                   f"{sess.height:,} vs {events.height:,}"))
    checks.append(("session_idx >= 1", int(sess["session_idx"].min()) >= 1,
                   f"min={sess['session_idx'].min()}"))
    checks.append(("no null session_idx", sess["session_idx"].null_count() == 0, ""))
    checks.append(("no null day_idx", sess["day_idx"].null_count() == 0, ""))
    checks.append(("user count preserved",
                   timeline.height == events["user_id"].n_unique(),
                   f"{timeline.height:,}"))
    checks.append(("session rows == sum of per-user sessions",
                   sessions.height == int(timeline["lifetime_n_sessions"].sum()),
                   f"{sessions.height:,}"))
    checks.append(("event count reconciles",
                   int(sessions["session_events"].sum()) == sess.height,
                   f"{int(sessions['session_events'].sum()):,}"))
    checks.append(("no negative session spans",
                   int((sessions["session_minutes"] < 0).sum()) == 0, ""))

    # Every user's session_idx must be a gapless 1..n run.
    contiguity = sessions.group_by("user_id").agg(
        pl.col("session_idx").max().alias("mx"), pl.len().alias("cnt")
    ).filter(pl.col("mx") != pl.col("cnt")).height
    checks.append(("session_idx contiguous per user", contiguity == 0,
                   f"{contiguity:,} users violate"))

    # A session must never span more than the gap threshold between consecutive
    # events -- verified by construction, but assert it rather than trust it.
    max_gap = sess.sort(["user_id", "session_idx", "timestamp"]).with_columns(
        (pl.col("timestamp") - pl.col("timestamp").shift(1))
        .over(["user_id", "session_idx"]).alias("g")
    )["g"].max()
    gap_ok = max_gap is None or max_gap <= args.gap_minutes * 60_000
    checks.append(("no intra-session gap exceeds threshold", gap_ok,
                   f"max={0 if max_gap is None else max_gap / 60_000:.1f} min"))

    all_ok = True
    for name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name:<44} {detail}")
        all_ok &= ok
    if not all_ok:
        raise SystemExit("invariant check failed -- not writing Parquet")

    # ----------------------------------------------------------------- write
    print("\nWriting Parquet ...")
    manifest: dict = {}
    write(sess, INTERMEDIATE / "events_sessionized.parquet", manifest)
    write(sessions, INTERMEDIATE / "sessions.parquet", manifest)
    write(timeline, INTERMEDIATE / "user_timeline.parquet", manifest)
    if args.dataset == "movielens":
        write(load_movielens_movies(), INTERMEDIATE / "movies.parquet", manifest)

    # ---------------------------------------------------------------- report
    print("\nShape of the sessionized data:")
    for label, col in (("events per session", sessions["session_events"]),
                       ("session length (min)", sessions["session_minutes"]),
                       ("sessions per user", timeline["lifetime_n_sessions"]),
                       ("active days per user", timeline["lifetime_active_days"])):
        print(f"  {label:<24} p50={float(col.median()):>8.1f}  "
              f"p90={float(col.quantile(0.9)):>8.1f}  max={float(col.max()):>10.1f}")

    elapsed = time.time() - t0
    print(f"\nDone in {elapsed:.1f}s")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / f"phase1_events_manifest_{args.dataset}.json").write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": meta["dataset"],
        "gap_minutes": args.gap_minutes,
        "source_events": events.height,
        "users": int(events["user_id"].n_unique()),
        "sessions": sessions.height,
        "elapsed_seconds": round(elapsed, 1),
        "invariants": {name: ok for name, ok, _ in checks},
        "outputs": manifest,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
