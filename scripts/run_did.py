"""Phase 5: difference-in-differences on a single adoption cohort.

Restricts to one adoption cohort (spec 8.5), builds the event study with four
pre-treatment periods (8.6), and applies the parallel-trends decision rule fixed
in PREREGISTRATION section 7 BEFORE any of this ran: joint test of the
pre-treatment coefficients, and if p < 0.05 no DiD point estimate is reported as
causal.

Cohort selection rule, stated before looking: the calendar year inside the study
period with the most eligible treated units whose full -4..+2 panel is
observable. Largest available cohort, chosen on sample size alone, never on the
answer it gives.

Usage
-----
    python scripts/run_did.py
    python scripts/run_did.py --cohort-year 2019
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from endogeneity.config import load_study_config  # noqa: E402
from endogeneity.did import (  # noqa: E402
    PARALLEL_TRENDS_ALPHA, POST_PERIODS, PRE_PERIODS, event_study,
    event_study_plot,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = REPO_ROOT / "data" / "endogeneity.duckdb"
RESULTS_DIR = REPO_ROOT / "results"
FIG_DIR = RESULTS_DIR / "figures"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cohort-year", type=int, default=None)
    ap.add_argument("--bootstrap", type=int, default=500)
    args = ap.parse_args()

    cfg = load_study_config()
    con = duckdb.connect(str(DB_PATH), read_only=True)

    print("=" * 84)
    print("PHASE 5 -- DIFFERENCE-IN-DIFFERENCES, SINGLE ADOPTION COHORT")
    print("=" * 84)

    cohorts = con.sql("""
        select index_calendar_year as yr,
               count(distinct user_id) filter (where is_treated)      as treated,
               count(distinct user_id) filter (where not is_treated)  as control
        from int_did_panel where window_fully_observable
        group by 1 order by 1
    """).df()
    print("  Eligible units by adoption year (full -4..+2 panel observable):")
    print(f"    {'year':<8}{'treated':>10}{'control':>10}")
    for r in cohorts.itertuples():
        print(f"    {r.yr:<8}{r.treated:>10,}{r.control:>10,}")

    year = args.cohort_year or int(cohorts.loc[cohorts.treated.idxmax(), "yr"])
    print(f"\n  COHORT SELECTED: {year} "
          f"({'user-specified' if args.cohort_year else 'largest treated arm'})")

    panel = con.sql(f"""
        select user_id, is_treated, k, n_events
        from int_did_panel
        where window_fully_observable and index_calendar_year = {year}
        order by user_id, k
    """).df()
    con.close()

    n_users = panel.user_id.nunique()
    print(f"  panel: {len(panel):,} user-periods, {n_users:,} users, "
          f"periods {sorted(panel.k.unique())}")
    if n_users < 200:
        print("  *** cohort too small for a credible event study ***")

    print(f"\n  running event study with {args.bootstrap} cluster-bootstrap "
          f"resamples over users ...", flush=True)
    es = event_study(panel, n_boot=args.bootstrap, cohort=str(year))

    print(f"\n  n = {es.n_users:,} ({es.n_treated:,} treated / {es.n_control:,} control)")
    print(f"\n  EVENT STUDY (reference period -1; k=0 contains the index date)")
    print(f"    {'period':<10}{'beta':>10}{'95% CI':>24}")
    for k in sorted(es.betas):
        tag = "  <- pre" if k in PRE_PERIODS else ("  <- ref" if k == -1 else "")
        ci = f"[{es.ci_low[k]:.2f}, {es.ci_high[k]:.2f}]"
        print(f"    {k:<10}{es.betas[k]:>10.2f}{ci:>24}{tag}")

    print(f"\n  PARALLEL TRENDS (pre-registered decision rule, alpha={PARALLEL_TRENDS_ALPHA})")
    print(f"    joint test on periods {list(PRE_PERIODS)}: "
          f"chi2({es.pretrend_df}) = {es.pretrend_stat:.2f}, p = {es.pretrend_p:.5f}")

    event_study_plot(es, FIG_DIR / "event_study.png",
                     f"Event study -- {cfg['design']['genre']}, {year} adoption cohort")

    if es.parallel_trends_violated:
        print("    VERDICT: VIOLATED")
        print("\n  DiD NOT REPORTED AS CAUSAL.")
        print("  PREREGISTRATION section 7 fixed this rule before the test was run:")
        print("  when pre-treatment trends diverge, the parallel-trends assumption")
        print("  the estimator rests on is false, so any number it produces is not a")
        print("  causal effect. Reporting that is a pre-registered acceptable outcome.")
        print(f"\n  (For transparency only, NOT a causal estimate: the mechanical DiD")
        print(f"   value would be {es.did_estimate:.2f} "
              f"[{es.did_ci_low:.2f}, {es.did_ci_high:.2f}].)")
    else:
        print("    VERDICT: not rejected")
        print(f"\n  DiD ESTIMATE (mean effect over periods {list(POST_PERIODS)})")
        print(f"    {es.did_estimate:.2f}  [{es.did_ci_low:.2f}, {es.did_ci_high:.2f}]")
        matched = json.loads((RESULTS_DIR / "matched_estimate.json").read_text())
        print(f"\n  comparison: matched estimate "
              f"{matched['primary']['att']:.2f} over the same 90 days; "
              f"DiD sums to {es.did_estimate * len(POST_PERIODS):.2f}")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "did_results.json").write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "phase": 5, "cohort_year": year,
        "cohort_selection_rule": "largest treated arm among fully observable panels",
        "cohorts_available": cohorts.to_dict(orient="records"),
        "n_users": es.n_users, "n_treated": es.n_treated, "n_control": es.n_control,
        "reference_period": -1,
        "betas": {str(k): v for k, v in es.betas.items()},
        "ci_low": {str(k): v for k, v in es.ci_low.items()},
        "ci_high": {str(k): v for k, v in es.ci_high.items()},
        "parallel_trends": {
            "tested_periods": list(PRE_PERIODS),
            "chi2": es.pretrend_stat, "df": es.pretrend_df, "p_value": es.pretrend_p,
            "alpha": PARALLEL_TRENDS_ALPHA,
            "violated": es.parallel_trends_violated,
        },
        "did": {
            "reported_as_causal": not es.parallel_trends_violated,
            "estimate": es.did_estimate,
            "ci_low": es.did_ci_low, "ci_high": es.did_ci_high,
            "note": ("NOT a causal estimate -- parallel trends violated; shown for "
                     "transparency only" if es.parallel_trends_violated else
                     "mean per-period effect over the post window"),
        },
        "bootstrap_resamples": args.bootstrap,
    }, indent=2))
    print(f"\n  Written to results/did_results.json and figures/event_study.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
