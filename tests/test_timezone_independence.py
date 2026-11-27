"""The analysis table must not depend on the machine's time zone.

Found 2026-11-26: index_calendar_year was computed with to_timestamp(), which
returns a zone-aware timestamp, so DuckDB took the calendar year from the
operating system's zone. The August build (New York) and a November rebuild
(Chicago) disagreed for users indexed near midnight on 1 January, and the matched
estimate moved in the second decimal with no code change at all.
"""

from __future__ import annotations

import re
from pathlib import Path

import duckdb
import yaml

DBT = Path(__file__).resolve().parents[1] / "dbt_project"


def test_no_model_uses_zone_aware_to_timestamp():
    def code(p: Path) -> str:              # SQL with -- comments stripped
        return re.sub(r"--[^\n]*", "", p.read_text())
    offenders = [p.name for p in (DBT / "models").rglob("*.sql")
                 if re.search(r"\bto_timestamp\s*\(", code(p))]
    assert not offenders, f"zone-aware to_timestamp() in {offenders}; use epoch_ms()"


def test_dbt_session_time_zone_is_pinned_to_utc():
    prof = yaml.safe_load((DBT / "profiles.yml").read_text())
    dev = prof["endogeneity"]["outputs"]["dev"]
    assert dev.get("settings", {}).get("TimeZone") == "UTC"


def test_the_hazard_is_real_and_epoch_ms_avoids_it():
    """Documents WHY: the same instant, two calendar years, depending on zone."""
    ms = 1451617200000                      # 2016-01-01 03:00 UTC
    con = duckdb.connect()
    con.sql("set TimeZone = 'America/Chicago'")
    aware, plain = con.sql(
        f"select extract(year from to_timestamp({ms} / 1000))::int, "
        f"extract(year from epoch_ms({ms}::bigint))::int").fetchone()
    assert aware == 2015      # the bug
    assert plain == 2016      # the fix
