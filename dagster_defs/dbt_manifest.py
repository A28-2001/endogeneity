"""Ensure a dbt manifest exists for dagster-dbt to load assets from.

dagster-dbt reads the manifest at DEFINITION time -- when this module is
imported -- so it has to be on disk before Dagster can describe the graph.

That collides with a deliberate choice made earlier: dbt_project.yml defines no
defaults for the study parameters, so bare `dbt parse` fails with "Required var
not found". Fail-loud is the right behaviour for a human running dbt by hand, and
it stays; this module simply supplies the same configs/study.yaml values Dagster
will run with, so definition time and run time can never disagree about them.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
from endogeneity.config import dbt_vars  # noqa: E402

DBT_DIR = REPO_ROOT / "dbt_project"
MANIFEST_PATH = DBT_DIR / "target" / "manifest.json"
DBT_BIN = REPO_ROOT / ".venv" / "bin" / "dbt"


def study_vars_json() -> str:
    """The single source of study parameters, as dbt expects them."""
    return json.dumps(dbt_vars())


def ensure_manifest(force: bool = False) -> Path:
    """Parse the dbt project if the manifest is missing or older than the models.

    Staleness is checked against model and config mtimes rather than assumed:
    a manifest that predates a model edit would describe a graph that no longer
    exists, and Dagster would happily show it.
    """
    if MANIFEST_PATH.exists() and not force:
        newest_source = max(
            (p.stat().st_mtime for p in [
                *DBT_DIR.rglob("models/**/*.sql"),
                *DBT_DIR.rglob("models/**/*.yml"),
                DBT_DIR / "dbt_project.yml",
                REPO_ROOT / "configs" / "study.yaml",
            ] if p.exists()),
            default=0.0,
        )
        if MANIFEST_PATH.stat().st_mtime >= newest_source:
            return MANIFEST_PATH

    result = subprocess.run(
        [str(DBT_BIN), "parse", "--vars", study_vars_json(), "-q"],
        cwd=DBT_DIR,
        env={**os.environ, "DBT_PROFILES_DIR": "."},
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or not MANIFEST_PATH.exists():
        raise RuntimeError(
            "dbt parse failed while building the manifest Dagster needs:\n"
            + (result.stdout or "")[-3000:]
        )
    return MANIFEST_PATH
