"""Jobs, the daily schedule, and failure alerting. Spec Phase 6.

Two jobs rather than one. The real-data chain depends on the raw file and is
worth running daily; the simulation depends on nothing external and its inputs
are fixed in configs/simulation.yaml, so re-running it nightly would burn compute
to reproduce a byte-identical answer. It gets its own job, run on demand.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import dagster as dg

REPO_ROOT = Path(__file__).resolve().parents[1]
ALERT_LOG = REPO_ROOT / "logs" / "dagster_failures.log"

simulation_job = dg.define_asset_job(
    name="simulation_job",
    selection=dg.AssetSelection.groups("simulation"),
    description="Phase 3 only. Inputs are fixed, so this is on demand, not nightly.",
)

real_data_job = dg.define_asset_job(
    name="real_data_job",
    selection=dg.AssetSelection.all() - dg.AssetSelection.groups("simulation"),
    description="raw -> Parquet -> dbt -> estimates, with all asset checks.",
)

daily_schedule = dg.ScheduleDefinition(
    name="daily_real_data_refresh",
    job=real_data_job,
    # 04:00 UTC: after any overnight data drop, before anyone reads the results.
    cron_schedule="0 4 * * *",
    execution_timezone="UTC",
    default_status=dg.DefaultScheduleStatus.STOPPED,
    description="Daily rebuild of the real-data chain.",
)


@dg.run_failure_sensor(
    name="failure_alert_sensor",
    description="Appends every run failure to logs/dagster_failures.log.",
)
def failure_alert_sensor(context: dg.RunFailureSensorContext) -> None:
    """Failure alerting. Spec Phase 6 accepts a sensor logging to file or console.

    Deliberately writes to a file rather than only the Dagster UI: an unattended
    daily job fails at 04:00 and nobody is watching the UI at 04:00. A file can
    be tailed, grepped, or shipped somewhere later without changing this code.
    """
    ALERT_LOG.parent.mkdir(parents=True, exist_ok=True)
    run = context.dagster_run
    line = (
        f"{dt.datetime.now(dt.timezone.utc).isoformat()}\t"
        f"run_id={run.run_id}\tjob={run.job_name}\t"
        f"error={(context.failure_event.message or '').splitlines()[0][:400]}\n"
    )
    with ALERT_LOG.open("a") as fh:
        fh.write(line)
    context.log.error(f"run failure recorded in {ALERT_LOG}: {line.strip()}")
