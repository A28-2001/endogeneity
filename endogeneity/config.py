"""Loader for configs/study.yaml, the single source of truth for study parameters.

Every consumer -- dbt (via scripts/run_dbt.py), the analysis scripts, the report
builder -- reads parameters through here. Nothing hardcodes a genre, a window
length, a cap, or a seed.
"""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
STUDY_CONFIG = REPO_ROOT / "configs" / "study.yaml"

# Keys dbt models reference via var(). Flattened from the nested YAML, and
# asserted complete on load so a typo in the config surfaces here rather than as
# a confusing "Required var not found" three models into a build.
REQUIRED_DBT_VARS = (
    "genre", "pre_days", "post_days", "min_pre_events", "n_activity_strata",
    "index_min_date", "index_shift_days", "control_index_stratified",
    "max_users", "seed",
)


def load_study_config(path: Path | None = None) -> dict:
    path = path or STUDY_CONFIG
    if not path.exists():
        raise SystemExit(f"{path} not found -- study parameters are required")
    with path.open() as fh:
        cfg = yaml.safe_load(fh)
    if not isinstance(cfg, dict) or "design" not in cfg or "sampling" not in cfg:
        raise SystemExit(f"{path} must define both 'design' and 'sampling' sections")
    return cfg


def dbt_vars(overrides: dict | None = None, path: Path | None = None) -> dict:
    """Flatten study.yaml into the --vars dict dbt expects.

    `overrides` lets a caller sweep one parameter without editing the config,
    which is how the genre x window decision grid is produced.
    """
    cfg = load_study_config(path)
    flat = {**cfg["design"], **cfg["sampling"]}
    flat.update(overrides or {})

    missing = [k for k in REQUIRED_DBT_VARS if k not in flat]
    if missing:
        raise SystemExit(
            f"configs/study.yaml is missing required parameter(s): {', '.join(missing)}"
        )
    # Only pass what dbt actually uses; fallback_max_users is documentation.
    return {k: flat[k] for k in REQUIRED_DBT_VARS}
