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


def record_failure(run_id: str, job_name: str, message: str) -> str:
    """Append one failure record and return the line written.

    Kept as a plain function so it can be tested without a Dagster context: the
    decorated sensor below type-checks its argument, which makes the alerting
    logic -- the part that is actually this project's responsibility -- awkward
    to exercise directly. Framework wiring is Dagster's to get right; whether a
    failure produces a durable, parseable record is ours.

    One record per line, tab separated, first line of the error only. A
    multi-line traceback written raw would fracture the log into fake records
    and make it unparseable exactly when someone is trying to read it quickly.
    """
    ALERT_LOG.parent.mkdir(parents=True, exist_ok=True)
    first_line = (message or "").splitlines()
    detail = first_line[0][:400] if first_line else ""
    line = (
        f"{dt.datetime.now(dt.timezone.utc).isoformat()}\t"
        f"run_id={run_id}\tjob={job_name}\terror={detail}\n"
    )
    with ALERT_LOG.open("a") as fh:
        fh.write(line)
    return line


@dg.run_failure_sensor(
    name="failure_alert_sensor",
    description="Appends every run failure to logs/dagster_failures.log.",
    # RUNNING, unlike the schedule. Sensors are stopped by default, and an
    # alerting sensor that has to be switched on by hand is not alerting -- the
    # first time anyone notices it is off is the run they needed it for. A
    # schedule defaulting to stopped is courteous; alerting defaulting to
    # stopped is a silent failure, and writing to a log file has no side effect
    # worth guarding against.
    default_status=dg.DefaultSensorStatus.RUNNING,
    # THE reason the sensor ticked every 30 seconds and never reported anything.
    # It defaults to watching only its OWN code location, and a run launched from
    # the CLI carries a different origin than the one `dagster dev` loads -- so
    # every failure was correctly recorded, correctly detected as a failure, and
    # then filtered out before the sensor function ever saw it.
    #
    # True is the right setting for alerting regardless of how this project
    # launches runs: the question an on-call reader asks is "did anything fail?",
    # never "did anything fail within this particular code location?".
    monitor_all_code_locations=True,
)
def failure_alert_sensor(context: dg.RunFailureSensorContext) -> None:
    """Failure alerting. Spec Phase 6 accepts a sensor logging to file or console.

    Deliberately writes to a file rather than only the Dagster UI: an unattended
    daily job fails at 04:00 and nobody is watching the UI at 04:00. A file can
    be tailed, grepped, or shipped somewhere later without changing this code.
    """
    run = context.dagster_run
    line = record_failure(run.run_id, run.job_name, context.failure_event.message or "")
    context.log.error(f"run failure recorded in {ALERT_LOG}: {line.strip()}")
