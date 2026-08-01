"""Phase 2: the naive estimate.

The number a product team would report. A flat comparison of adopters against
non-adopters, with no adjustment for the fact that nobody was assigned to adopt.
It is deliberately, knowingly confounded -- that is the point. Every corrected
estimate later in the study is measured against this.

Estimands follow PREREGISTRATION.md section 6. Primary is the winsorized mean
difference; the unwinsorized mean, ratio of means, and median difference are
pre-specified secondaries. The winsorization cap is computed once on the pooled
sample and held fixed, including across bootstrap resamples.

Usage
-----
    python scripts/run_naive_estimate.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from endogeneity.config import load_study_config  # noqa: E402
from endogeneity.estimands import (  # noqa: E402
    BOOTSTRAP_RESAMPLES, WINSOR_QUANTILE, apply_cap, estimate, mean_difference,
    median_difference, ratio_of_means, winsorize_cap,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = REPO_ROOT / "data" / "endogeneity.duckdb"
RESULTS_DIR = REPO_ROOT / "results"


def main() -> int:
    cfg = load_study_config()
    seed = cfg["sampling"]["seed"]

    con = duckdb.connect(str(DB_PATH), read_only=True)
    df = con.sql("""
        select is_treated, post_outcome_count
        from analysis_users
        order by user_id
    """).df()
    con.close()

    t = df["is_treated"].to_numpy().astype(int)
    y_raw = df["post_outcome_count"].to_numpy().astype(float)

    # Cap computed ONCE, on the pooled sample, before any split by arm.
    cap = winsorize_cap(y_raw, q=WINSOR_QUANTILE)
    y_win = apply_cap(y_raw, cap)

    print("=" * 78)
    print("PHASE 2 -- NAIVE ESTIMATE (no adjustment, deliberately confounded)")
    print("=" * 78)
    print(f"  genre                 {cfg['design']['genre']}")
    print(f"  outcome window        {cfg['design']['post_days']} days")
    print(f"  study period          index dates from {cfg['design']['index_min_date']}")
    print(f"  n                     {len(y_raw):,}  "
          f"({int(t.sum()):,} treated / {int((1 - t).sum()):,} control)")
    print(f"  winsorization cap     {cap:,.1f}  (pooled p{WINSOR_QUANTILE:.0%}), "
          f"{int((y_raw > cap).sum()):,} units capped")
    print(f"  bootstrap             {BOOTSTRAP_RESAMPLES:,} resamples, "
          f"stratified by arm, seed {seed}")

    specs = [
        ("winsorized_mean_difference", y_win, mean_difference, 0.0, "PRIMARY"),
        ("raw_mean_difference",        y_raw, mean_difference, 0.0, "secondary"),
        ("ratio_of_means",             y_raw, ratio_of_means,  1.0, "secondary"),
        ("median_difference",          y_raw, median_difference, 0.0, "secondary"),
    ]

    rows, replicates = [], {}
    for name, y, stat, null, role in specs:
        est, reps = estimate(name, y, t, stat, null_value=null,
                             n_resamples=BOOTSTRAP_RESAMPLES, seed=seed)
        d = est.as_dict()
        d["role"] = role
        d["null_value"] = null
        rows.append(d)
        replicates[name] = reps

    print()
    print(f"  {'estimand':<28}{'treated':>10}{'control':>10}{'estimate':>11}"
          f"{'95% CI':>22}")
    print(f"  {'-' * 28}{'-' * 10}{'-' * 10}{'-' * 11}{'-' * 22}")
    for d in rows:
        ci = f"[{d['ci_low']:,.2f}, {d['ci_high']:,.2f}]"
        mark = " *" if d["role"] == "PRIMARY" else "  "
        print(f"{mark}{d['estimand']:<28}{d['treated_value']:>10.2f}"
              f"{d['control_value']:>10.2f}{d['estimate']:>11.2f}{ci:>22}")

    primary = rows[0]
    raw = rows[1]
    print(f"\n  * = pre-registered primary estimand")

    # The pre-registration commits to surfacing a primary/secondary disagreement
    # in the headline rather than burying it.
    tail_share = 100.0 * (1.0 - primary["estimate"] / raw["estimate"]) if raw["estimate"] else 0.0
    print(f"\n  Tail sensitivity: winsorizing moves the difference from "
          f"{raw['estimate']:,.2f} to {primary['estimate']:,.2f} "
          f"({tail_share:+.1f}% change).")
    same_sign = np.sign(primary["estimate"]) == np.sign(raw["estimate"])
    same_call = primary["excludes_null"] == raw["excludes_null"]
    if same_sign and same_call:
        print("  Winsorized and unwinsorized agree in sign and in excluding the null.")
    else:
        print("  *** WINSORIZED AND UNWINSORIZED DISAGREE -- per PREREGISTRATION section 6 "
              "this disagreement is itself the finding and belongs in the headline. ***")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "phase": 2,
        "description": "Naive unadjusted comparison of adopters vs non-adopters.",
        "design": cfg["design"],
        "n_total": int(len(y_raw)),
        "n_treated": int(t.sum()),
        "n_control": int((1 - t).sum()),
        "winsorization": {"quantile": WINSOR_QUANTILE, "cap": cap,
                          "units_capped": int((y_raw > cap).sum())},
        "bootstrap": {"resamples": BOOTSTRAP_RESAMPLES, "seed": seed,
                      "method": "stratified by arm, percentile interval"},
        "estimates": rows,
    }
    (RESULTS_DIR / "naive_estimate.json").write_text(json.dumps(payload, indent=2))

    import csv
    with (RESULTS_DIR / "naive_estimate.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # Every bootstrap replicate, so the intervals can be re-analysed without
    # re-running the bootstrap (same rule the simulation follows).
    np.savez_compressed(RESULTS_DIR / "naive_bootstrap_replicates.npz", **replicates)

    print(f"\n  Written to results/naive_estimate.{{json,csv}} and "
          f"naive_bootstrap_replicates.npz")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
