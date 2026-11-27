"""Phase 4: the placebo test. Spec section 8.7.

Runs the ENTIRE primary specification on a fake index date set well before any
real adoption occurred. Every index date moves backwards by `--shift-days`, so
the outcome window lands completely before the treatment could have happened.
The estimated effect must come out near zero.

If it does not, something in the pipeline is manufacturing an effect and no real
result can be trusted. This catches an entire class of silent bugs that balance
tables, coverage checks, and unit tests all pass straight through: a leaky
covariate window, an outcome that quietly includes the index event, controls
positioned differently from treated units.

Rebuilds dbt with the shift, matches, then ALWAYS restores the real design --
including on failure, so an interrupted run cannot leave a placebo table sitting
where the real analysis table belongs.

Usage
-----
    python scripts/run_placebo_test.py
    python scripts/run_placebo_test.py --shift-days -365
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from endogeneity.config import dbt_vars, load_study_config  # noqa: E402
from endogeneity.estimands import WINSOR_QUANTILE, apply_cap, winsorize_cap  # noqa: E402
from endogeneity.propensity import match_att  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
DBT_DIR = REPO_ROOT / "dbt_project"
DB_PATH = REPO_ROOT / "data" / "endogeneity.duckdb"
RESULTS_DIR = REPO_ROOT / "results"

# Near-zero threshold for the placebo estimate, as a share of the real matched
# estimate. NOT pre-registered: PREREGISTRATION.md has no placebo rule, and the
# spec (section 8.7) asks only for "near zero". The constant was added in the
# same commit that first reported the placebo result, so the history cannot
# prove it came first. That is why the verdict below asks for more than this
# one number before it says PASS.
PLACEBO_TOLERANCE_SHARE = 0.15


def rebuild(shift_days: int) -> None:
    import os
    variables = dbt_vars({"index_shift_days": shift_days})
    r = subprocess.run(
        [str(REPO_ROOT / ".venv" / "bin" / "dbt"), "build",
         "--vars", json.dumps(variables), "-q"],
        cwd=DBT_DIR, env={**os.environ, "DBT_PROFILES_DIR": "."},
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise SystemExit(f"dbt build failed for shift={shift_days}:\n{r.stdout[-3000:]}")


def matched_att(names: list[str]) -> dict:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    df = con.sql("select * from analysis_users order by user_id").df()
    con.close()
    x = df[names].to_numpy(float)
    t = df["is_treated"].to_numpy().astype(int)
    y_raw = df["post_outcome_count"].to_numpy(float)
    y = apply_cap(y_raw, winsorize_cap(y_raw, q=WINSOR_QUANTILE))
    m = match_att(x, t, y, covariate_names=names)
    return {
        "n": int(len(df)), "n_treated": int(t.sum()),
        "att": m.att, "se": m.se,
        "ci_low": m.ci_low, "ci_high": m.ci_high,
        "n_treated_matched": m.n_treated_matched,
        "pct_treated_trimmed": m.pct_treated_trimmed,
        "max_abs_smd_after": m.max_abs_smd_after, "balanced": m.balanced,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--shift-days", type=int, default=-180)
    args = ap.parse_args()

    cfg = load_study_config()
    names = [c["name"] for c in
             yaml.safe_load((REPO_ROOT / "configs" / "covariates.yaml").read_text())
             ["propensity_covariates"]]

    print("=" * 80)
    print("PLACEBO TEST -- primary specification on a fake, pre-adoption index date")
    print("=" * 80)
    print(f"  index dates shifted by {args.shift_days} days, so the "
          f"{cfg['design']['post_days']}-day outcome window ends "
          f"{abs(args.shift_days) - cfg['design']['post_days']} days BEFORE "
          f"real adoption")

    real = json.loads((RESULTS_DIR / "matched_estimate.json").read_text())
    real_att = real["primary"]["att"]

    try:
        print(f"\n  rebuilding with shift {args.shift_days} ...", flush=True)
        rebuild(args.shift_days)
        placebo = matched_att(names)
    finally:
        # Always restore, even on failure: a placebo table left in place of the
        # real one would silently poison every later phase.
        print("  restoring the real design (shift 0) ...", flush=True)
        rebuild(0)

    share = abs(placebo["att"]) / abs(real_att) if real_att else float("nan")
    within_tolerance = bool(share <= PLACEBO_TOLERANCE_SHARE)
    ci_excludes_zero = not (placebo["ci_low"] <= 0 <= placebo["ci_high"])
    # PASS needs all three: small, statistically indistinguishable from zero, and
    # estimated on a balanced match. WARN = small, but one of the other two fails.
    if within_tolerance and not ci_excludes_zero and placebo["balanced"]:
        verdict = "PASS"
    elif within_tolerance:
        verdict = "WARN"
    else:
        verdict = "FAIL"

    print(f"\n  real matched estimate      {real_att:>9.2f}")
    print(f"  PLACEBO estimate           {placebo['att']:>9.2f}  "
          f"[{placebo['ci_low']:.2f}, {placebo['ci_high']:.2f}]")
    print(f"  placebo n                  {placebo['n']:>9,} "
          f"({placebo['n_treated']:,} treated, {placebo['n_treated_matched']:,} matched)")
    print(f"  balance after matching     max |SMD| {placebo['max_abs_smd_after']:.4f}")
    print(f"\n  placebo is {share:.1%} of the real estimate "
          f"(threshold {PLACEBO_TOLERANCE_SHARE:.0%})")
    print(f"  interval excludes zero     {ci_excludes_zero}")
    print(f"  balanced                   {placebo['balanced']}")
    print(f"  VERDICT: {verdict}")
    if verdict == "FAIL":
        print("  *** The pipeline produces an effect where none can exist. "
              "No real estimate can be trusted until this is explained. ***")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "placebo_test.json").write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "shift_days": args.shift_days,
        "tolerance_share": PLACEBO_TOLERANCE_SHARE,
        "tolerance_preregistered": False,
        "real_matched_att": real_att,
        "placebo": placebo,
        "placebo_share_of_real": share,
        "within_tolerance": within_tolerance,
        "ci_excludes_zero": ci_excludes_zero,
        "verdict": verdict,
    }, indent=2))
    print(f"\n  Written to results/placebo_test.json")
    return 1 if verdict == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
