"""The two sensitivity dimensions that require rebuilding the analysis table.

PREREGISTRATION section 8 lists seven grid dimensions. Five of them -- caliper,
ratio, replacement, propensity model, outcome transform -- change only the
estimator and were run inside run_real_analysis.py. The remaining two change the
DATA, so each needs its own dbt build:

    control index rule   stratified vs unconditional
    covariate window     30 days vs long (365 days)

These are the two dimensions added beyond the original spec, and they were added
for a reason: Phase 1 measured the control index rule to be the largest
researcher degree of freedom in the applied half, larger in its effect on the
covariates than any matching knob, and the fixed 30-day window was measured to
truncate treated history more than control history (12.4% vs 4.9%), biasing
toward under-correction. Leaving them unrun would understate specification
uncertainty in exactly the place it is largest.

A note on "full pre-index history": the pre-registration says full history, but
literally unbounded is not implementable -- the eligibility rule requires the
covariate window to sit inside the observation period, so a 28-year window would
exclude the entire sample. 365 days is used instead. For this population that IS
effectively full history: mean tenure at index is ~103 days and only 12.4% of
treated have any history older than 30 days. The substitution is recorded in
PREREGISTRATION section 14.

Always restores the registered design, including on failure.

Usage
-----
    python scripts/run_structural_sensitivity.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from endogeneity.config import dbt_vars  # noqa: E402
from endogeneity.estimands import WINSOR_QUANTILE, apply_cap, winsorize_cap  # noqa: E402
from endogeneity.propensity import match_att, standardised_mean_differences  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
DBT_DIR = REPO_ROOT / "dbt_project"
DB_PATH = REPO_ROOT / "data" / "endogeneity.duckdb"
RESULTS_DIR = REPO_ROOT / "results"

LONG_WINDOW_DAYS = 365


def rebuild(overrides: dict) -> None:
    r = subprocess.run(
        [str(REPO_ROOT / ".venv" / "bin" / "dbt"), "build",
         "--vars", json.dumps(dbt_vars(overrides)), "-q"],
        cwd=DBT_DIR, env={**os.environ, "DBT_PROFILES_DIR": "."},
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise SystemExit(f"dbt build failed for {overrides}:\n{r.stdout[-2500:]}")


def estimate(names: list[str]) -> dict:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    df = con.sql("select * from analysis_users order by user_id").df()
    con.close()
    x = df[names].to_numpy(float)
    t = df["is_treated"].to_numpy().astype(int)
    y_raw = df["post_outcome_count"].to_numpy(float)
    y = apply_cap(y_raw, winsorize_cap(y_raw, q=WINSOR_QUANTILE))
    m = match_att(x, t, y, covariate_names=names)

    # The negative control travels with every specification: a spec that changes
    # the estimate without changing residual imbalance is telling a different
    # story from one that fixes the imbalance.
    #
    # MATCHED means come from m.weights (the exact pairs behind the estimate), on
    # the same SMD scale as the main analysis. Until 2026-11-26 this reported the
    # UNMATCHED arm means only, so its ratios (5-6x) were not comparable with the
    # main analysis's matched 3.1x, yet the two were quoted side by side. Both
    # are kept now, with names that say which is which.
    nc = df["diag_events_before_cov_window"].to_numpy(float)
    w = m.weights
    nc_smd = standardised_mean_differences(nc[:, None], t, ["nc"], weights=w)["nc"]
    return {
        "n": int(len(df)), "n_treated": int(t.sum()),
        "att": m.att, "ci_low": m.ci_low, "ci_high": m.ci_high,
        "max_abs_smd_after": m.max_abs_smd_after, "balanced": m.balanced,
        "pct_treated_trimmed": m.pct_treated_trimmed,
        "negative_control_matched_treated_mean": float(np.average(nc[t == 1], weights=w[t == 1])),
        "negative_control_matched_control_mean": float(np.average(nc[t == 0], weights=w[t == 0])),
        "negative_control_smd_after": float(nc_smd),
        "negative_control_unmatched_treated_mean": float(nc[t == 1].mean()),
        "negative_control_unmatched_control_mean": float(nc[t == 0].mean()),
    }


def main() -> int:
    names = [c["name"] for c in
             yaml.safe_load((REPO_ROOT / "configs" / "covariates.yaml").read_text())
             ["propensity_covariates"]]

    specs = [
        ("registered (stratified, 30d)", {}),
        ("unconditional control index", {"control_index_stratified": False}),
        (f"long covariate window ({LONG_WINDOW_DAYS}d)", {"pre_days": LONG_WINDOW_DAYS}),
        (f"unconditional + {LONG_WINDOW_DAYS}d",
         {"control_index_stratified": False, "pre_days": LONG_WINDOW_DAYS}),
    ]

    print("=" * 90)
    print("STRUCTURAL SENSITIVITY -- the two grid dimensions that rebuild the data")
    print("=" * 90)

    out = []
    try:
        for label, overrides in specs:
            print(f"\n  building: {label} ...", flush=True)
            rebuild(overrides)
            r = estimate(names)
            r["specification"] = label
            r["overrides"] = overrides
            out.append(r)
            print(f"    n={r['n']:,}  ATT={r['att']:.2f}  "
                  f"[{r['ci_low']:.2f}, {r['ci_high']:.2f}]  "
                  f"maxSMD={r['max_abs_smd_after']:.4f}")
    finally:
        print("\n  restoring the registered design ...", flush=True)
        rebuild({})

    print("\n" + "=" * 90)
    print(f"  {'specification':<34}{'n':>9}{'ATT':>10}{'95% CI':>20}"
          f"{'neg-ctrl matched T/C':>22}{'SMD':>7}")
    print("  " + "-" * 100)
    for r in out:
        ci = f"[{r['ci_low']:.1f}, {r['ci_high']:.1f}]"
        nc = (f"{r['negative_control_matched_treated_mean']:.1f}/"
              f"{r['negative_control_matched_control_mean']:.1f}")
        print(f"  {r['specification']:<34}{r['n']:>9,}{r['att']:>10.2f}{ci:>20}{nc:>22}"
              f"{r['negative_control_smd_after']:>7.3f}")

    atts = [r["att"] for r in out]
    print(f"\n  range across structural specifications: "
          f"[{min(atts):.2f}, {max(atts):.2f}]  spread {max(atts) - min(atts):.2f}")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "structural_sensitivity.json").write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "long_window_days": LONG_WINDOW_DAYS,
        "specifications": out,
        "att_range": [min(atts), max(atts)],
    }, indent=2))
    print(f"  Written to results/structural_sensitivity.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
