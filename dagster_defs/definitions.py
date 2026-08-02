"""The Dagster entry point.

    dagster dev -f dagster_defs/definitions.py

The executor is the one configured back in Phase 0 (decision 4.2), not a fresh
one: DuckDB-writing assets are capped at one in flight by op tag, while
everything untagged -- notably the simulation -- still runs in parallel.
"""

from __future__ import annotations

import sys
from pathlib import Path

import dagster as dg
from dagster_dbt import DbtCliResource

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from dagster_defs.assets import ALL_ASSETS  # noqa: E402
from dagster_defs.checks import ALL_CHECKS, freshness_checks  # noqa: E402
from dagster_defs.concurrency import ENDOGENEITY_EXECUTOR  # noqa: E402
from dagster_defs.dbt_manifest import DBT_DIR  # noqa: E402
from dagster_defs.schedules import (  # noqa: E402
    daily_schedule, failure_alert_sensor, real_data_job, simulation_job,
)

# Also RUNNING: a freshness check that never evaluates cannot report staleness.
freshness_sensor = dg.build_sensor_for_freshness_checks(
    freshness_checks=freshness_checks,
    name="freshness_check_sensor",
    default_status=dg.DefaultSensorStatus.RUNNING,
)

defs = dg.Definitions(
    assets=ALL_ASSETS,
    asset_checks=[*ALL_CHECKS, *freshness_checks],
    jobs=[real_data_job, simulation_job],
    schedules=[daily_schedule],
    sensors=[failure_alert_sensor, freshness_sensor],
    executor=ENDOGENEITY_EXECUTOR,
    resources={
        # dbt_executable is explicit: Dagster runs without the venv activated,
        # so a bare "dbt" would not resolve on PATH.
        "dbt": DbtCliResource(
            project_dir=str(DBT_DIR),
            profiles_dir=str(DBT_DIR),
            dbt_executable=str(REPO_ROOT / ".venv" / "bin" / "dbt"),
        ),
    },
)
