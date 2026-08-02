"""Tests for the failure-alerting sensor. Spec Phase 6.

The sensor's job is to make an unattended 04:00 failure discoverable at 09:00.
Its logic is tested directly here rather than only end-to-end, because the
end-to-end path depends on daemon scheduling and on the run being launched from
the same code location -- neither of which is this code's behaviour to prove, and
both of which make for a slow, flaky test.

What IS this code's responsibility: that given a failure, it writes a durable,
parseable line containing the run id, the job name, and the error.
"""

from __future__ import annotations

import sys
from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from dagster_defs import schedules  # noqa: E402


@pytest.fixture
def alert_log(tmp_path, monkeypatch):
    log = tmp_path / "nested" / "dagster_failures.log"
    monkeypatch.setattr(schedules, "ALERT_LOG", log)
    return log


def record(run_id="abc123", job_name="real_data_job", message="boom: it broke"):
    return schedules.record_failure(run_id, job_name, message)


def test_writes_an_alert_line(alert_log):
    record()
    assert alert_log.exists()
    line = alert_log.read_text().strip()
    assert "run_id=abc123" in line
    assert "job=real_data_job" in line
    assert "boom: it broke" in line


def test_creates_the_log_directory_if_absent(alert_log):
    """04:00 is the wrong time to discover logs/ was never created."""
    assert not alert_log.parent.exists()
    record()
    assert alert_log.parent.is_dir()


def test_appends_rather_than_overwrites(alert_log):
    """A second failure must not erase the first -- that is the whole point."""
    record(run_id="first")
    record(run_id="second")
    lines = alert_log.read_text().strip().splitlines()
    assert len(lines) == 2
    assert "run_id=first" in lines[0]
    assert "run_id=second" in lines[1]


def test_line_is_tab_separated_and_single_line(alert_log):
    """Grep-able and one record per line, so a multi-line traceback cannot
    fracture the log into fake records."""
    record(message="line one\nline two\nline three")
    lines = alert_log.read_text().strip().splitlines()
    assert len(lines) == 1
    assert lines[0].count("\t") == 3
    assert "line two" not in lines[0]      # only the first line is kept


def test_handles_an_empty_error_message(alert_log):
    """A failure with no message must still be recorded, not swallowed."""
    record(message="")
    assert "run_id=abc123" in alert_log.read_text()


def test_long_messages_are_truncated(alert_log):
    record(message="x" * 5000)
    line = alert_log.read_text().strip()
    assert len(line) < 700


def test_sensor_is_armed_by_default():
    """A sensor that must be switched on by hand is not alerting.

    The first time anyone notices it was off is the run they needed it for.
    """
    import dagster as dg
    assert (schedules.failure_alert_sensor.default_status
            == dg.DefaultSensorStatus.RUNNING)


def test_sensor_monitors_all_code_locations():
    """The setting that made the difference between silence and an alert.

    It defaults to OFF, meaning the sensor watches only its own code location.
    A run launched from the CLI carries a different origin, so every failure was
    correctly recorded, correctly detected as a failure, and then filtered out
    before the sensor function ever ran -- the daemon ticked every 30 seconds and
    reported nothing for an hour.

    Pinned as a test because the symptom of a regression is SILENCE. Nothing
    errors, nothing looks wrong, and the alerting is simply gone.
    """
    # Reads a private attribute: RunStatusSensorDefinition exposes no public
    # accessor for this. A deliberate trade -- coupling to a private name is
    # worth it to guard a setting whose failure mode is total silence, and the
    # test breaking loudly on a Dagster upgrade is itself useful information.
    assert schedules.failure_alert_sensor._monitor_all_code_locations is True


def test_schedule_is_NOT_armed_by_default():
    """The complement: a schedule that starts itself on import surprises people."""
    import dagster as dg
    assert (schedules.daily_schedule.default_status
            == dg.DefaultScheduleStatus.STOPPED)
