"""Dagster assets for the full pipeline. Spec Phase 6.

    raw_events ──► sessionized_events ──► [dbt models] ──► naive_estimate
                        (Polars)           (DuckDB)     └─► matched_estimate

    simulation_results ── independent of the real-data chain

Everything that touches DuckDB carries DUCKDB_WRITER_TAGS, so the executor caps
those at one in flight (Phase 0 decision 4.2). The simulation is deliberately
untagged: it never opens the database, it is the heaviest asset, and serialising
it along with everything else would throw away the parallelism for no reason.

Assets shell out to the same scripts a human runs. That is intentional. If the
orchestrated path and the manual path were different code, the thing that runs
nightly would not be the thing that was verified by hand.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import dagster as dg
from dagster_dbt import DbtCliResource, dbt_assets

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from dagster_defs.concurrency import DUCKDB_WRITER_TAGS  # noqa: E402
from dagster_defs.dbt_manifest import (  # noqa: E402
    DBT_DIR, ensure_manifest, study_vars_json,
)

PY = REPO_ROOT / ".venv" / "bin" / "python"
RAW_RATINGS = REPO_ROOT / "data" / "raw" / "ml-32m" / "ratings.csv"
INTERMEDIATE = REPO_ROOT / "data" / "intermediate"
RESULTS = REPO_ROOT / "results"

# Transient failures worth retrying are I/O ones -- a locked DuckDB file, a
# half-written Parquet. Backoff so a retry does not immediately re-contend.
RETRY = dg.RetryPolicy(max_retries=2, delay=5, backoff=dg.Backoff.EXPONENTIAL)


def run_script(context, args: list[str]) -> str:
    """Run a repo script, streaming failures into the Dagster log."""
    cmd = [str(PY), *args]
    context.log.info(f"running: {' '.join(str(c) for c in cmd)}")
    result = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True)
    if result.returncode != 0:
        context.log.error(result.stdout[-4000:])
        context.log.error(result.stderr[-4000:])
        raise dg.Failure(f"{args[0]} failed with exit code {result.returncode}")
    return result.stdout


@dg.asset(
    group_name="raw",
    description="The MovieLens ratings file on disk. Never modified, never committed.",
)
def raw_events(context) -> dg.MaterializeResult:
    if not RAW_RATINGS.exists():
        raise dg.Failure(
            f"{RAW_RATINGS} not found. Run: python scripts/download_data.py "
            f"--dataset movielens"
        )
    stat = RAW_RATINGS.stat()
    with RAW_RATINGS.open() as fh:
        fh.readline()
        rows = sum(1 for _ in fh)
    return dg.MaterializeResult(metadata={
        "path": str(RAW_RATINGS),
        "rows": rows,
        "size_mb": round(stat.st_size / (1 << 20), 1),
    })


@dg.asset(
    group_name="events",
    deps=[raw_events],
    retry_policy=RETRY,
    description="Sessionized events, sessions, user timeline, movies -> Parquet.",
)
def sessionized_events(context) -> dg.MaterializeResult:
    run_script(context, ["scripts/build_events.py", "--dataset", "movielens"])
    manifest = json.loads(
        (RESULTS / "phase1_events_manifest_movielens.json").read_text())
    return dg.MaterializeResult(metadata={
        "source_events": manifest["source_events"],
        "users": manifest["users"],
        "sessions": manifest["sessions"],
        "elapsed_seconds": manifest["elapsed_seconds"],
        **{f"out/{k}": v["rows"] for k, v in manifest["outputs"].items()},
    })


@dbt_assets(
    manifest=ensure_manifest(),
    op_tags=DUCKDB_WRITER_TAGS,
)
def dbt_models(context, dbt: DbtCliResource):
    """All dbt models and tests, as individual Dagster assets.

    Vars come from configs/study.yaml through the same loader the manifest was
    parsed with, so the graph Dagster displays and the SQL it runs can never be
    built from different parameters.
    """
    yield from dbt.cli(["build", "--vars", study_vars_json()], context=context).stream()


@dg.asset(
    group_name="estimates",
    deps=[dg.AssetKey("analysis_users")],
    op_tags=DUCKDB_WRITER_TAGS,
    retry_policy=RETRY,
    description="Phase 2: the unadjusted benchmark, plus the immortal-time ladder.",
)
def naive_estimate(context) -> dg.MaterializeResult:
    run_script(context, ["scripts/run_naive_estimate.py"])
    payload = json.loads((RESULTS / "naive_estimate.json").read_text())
    primary = next(e for e in payload["estimates"]
                   if e["estimand"] == "winsorized_mean_difference")
    return dg.MaterializeResult(metadata={
        "estimate": primary["estimate"],
        "ci_low": primary["ci_low"],
        "ci_high": primary["ci_high"],
        "n": payload["n_total"],
    })


@dg.asset(
    group_name="estimates",
    deps=[dg.AssetKey("analysis_users"), naive_estimate],
    op_tags=DUCKDB_WRITER_TAGS,
    retry_policy=RETRY,
    description="Phase 4: matched estimate, balance, sensitivity grid, E-values.",
)
def matched_estimate(context) -> dg.MaterializeResult:
    run_script(context, ["scripts/run_real_analysis.py"])
    p = json.loads((RESULTS / "matched_estimate.json").read_text())
    return dg.MaterializeResult(metadata={
        "att": p["primary"]["att"],
        "ci_low": p["primary"]["ci_low_bootstrap"],
        "ci_high": p["primary"]["ci_high_bootstrap"],
        "pct_treated_trimmed": p["common_support"]["pct_treated_trimmed"],
        "max_abs_smd_after": p["balance"]["max_abs_smd_after"],
        "balanced": p["balance"]["balanced"],
        "negative_control_smd": p["negative_control"]["smd_after"],
        "e_value": p["e_values"]["e_value_point"],
    })


@dg.asset(
    group_name="estimates",
    deps=[dg.AssetKey("analysis_users")],
    op_tags=DUCKDB_WRITER_TAGS,
    retry_policy=RETRY,
    description="Phase 5: event study and the parallel-trends decision rule.",
)
def did_results(context) -> dg.MaterializeResult:
    run_script(context, ["scripts/run_did.py"])
    p = json.loads((RESULTS / "did_results.json").read_text())
    return dg.MaterializeResult(metadata={
        "cohort_year": p["cohort_year"],
        "n_users": p["n_users"],
        "pretrend_p": p["parallel_trends"]["p_value"],
        "parallel_trends_violated": p["parallel_trends"]["violated"],
        "did_reported_as_causal": p["did"]["reported_as_causal"],
    })


@dg.asset(
    group_name="simulation",
    retry_policy=RETRY,
    description=(
        "Phase 3: 10 conditions x 500 replicates. Deliberately NOT tagged as a "
        "DuckDB writer -- it never opens the database, so serialising it would "
        "cost parallelism for nothing."
    ),
)
def simulation_results(context) -> dg.MaterializeResult:
    run_script(context, ["scripts/run_simulation.py"])
    p = json.loads((RESULTS / "simulation_run.json").read_text())
    return dg.MaterializeResult(metadata={
        "conditions": len(p["conditions"]),
        "replicates_per_condition": p["replicates_per_condition"],
        "total_estimates": p["total_estimates"],
        "matching_failures": p["matching_failures"],
        "elapsed_seconds": p["elapsed_seconds"],
    })


ALL_ASSETS = [
    raw_events, sessionized_events, dbt_models,
    naive_estimate, matched_estimate, did_results, simulation_results,
]
