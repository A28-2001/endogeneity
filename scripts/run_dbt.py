"""Run dbt with study parameters loaded from configs/study.yaml.

dbt_project.yml deliberately defines no defaults for the study parameters, so
bare `dbt build` fails loudly rather than silently using a stale duplicate of
the config. This wrapper is the supported entry point.

Usage
-----
    python scripts/run_dbt.py build
    python scripts/run_dbt.py test
    python scripts/run_dbt.py build --genre Film-Noir --post-days 90
    python scripts/run_dbt.py build --select int_control_index+
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from endogeneity.config import dbt_vars  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
DBT_DIR = REPO_ROOT / "dbt_project"
DBT_BIN = REPO_ROOT / ".venv" / "bin" / "dbt"


def run(command: str, overrides: dict | None = None,
        passthrough: list[str] | None = None, quiet: bool = False) -> int:
    variables = dbt_vars(overrides)
    argv = [str(DBT_BIN), command, "--vars", json.dumps(variables)]
    argv += passthrough or []
    if quiet:
        argv.append("-q")
    if not quiet:
        print(f"dbt {command}  vars={variables}")
    return subprocess.run(
        argv, cwd=DBT_DIR, env={**os.environ, "DBT_PROFILES_DIR": "."}
    ).returncode


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", help="dbt subcommand: build, run, test, docs, ...")
    ap.add_argument("--genre")
    ap.add_argument("--pre-days", type=int)
    ap.add_argument("--post-days", type=int)
    ap.add_argument("--index-shift-days", type=int)
    ap.add_argument("--control-index-stratified", choices=("true", "false"))
    args, passthrough = ap.parse_known_args()

    overrides = {}
    if args.genre:
        overrides["genre"] = args.genre
    if args.pre_days:
        overrides["pre_days"] = args.pre_days
    if args.post_days:
        overrides["post_days"] = args.post_days
    if args.index_shift_days is not None:
        overrides["index_shift_days"] = args.index_shift_days
    if args.control_index_stratified is not None:
        overrides["control_index_stratified"] = args.control_index_stratified == "true"

    return run(args.command, overrides, passthrough)


if __name__ == "__main__":
    raise SystemExit(main())
