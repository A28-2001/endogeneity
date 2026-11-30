"""Phase 7e-1: flatten results into tables a BI tool can consume.

Looker Studio joins on flat, tidy tables. The results in results/ are shaped for
analysis -- nested JSON, one file per phase, mixed grain -- which is right for
the study and wrong for a dashboard. This produces one CSV per dashboard page,
each already at the grain its charts need.

Two rules held throughout:

**Every row carries its own label.** A BI tool has no docstrings, and whoever
opens the dashboard in six months will not have this repository open beside it.
`condition` is "Hidden confounding (moderate)", not `hidden_confounding_moderate`.

**Nothing is computed here that isn't already computed upstream.** This is a
reshaping step, not an analysis step. If a number appears on the dashboard it
came from a results file that a test already pins, so the dashboard cannot
quietly disagree with the README.

Usage
-----
    python scripts/export_dashboard_data.py
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS = REPO_ROOT / "results"
OUT = RESULTS / "dashboard"

CONDITION_LABELS = {
    "observed_confounding_only": "Observed confounding only",
    "nonlinear_assignment": "Non-linear assignment",
    "small_true_effect": "Small true effect",
    "zero_true_effect": "Zero true effect",
    "poor_overlap": "Poor overlap",
    "index_misassignment": "Index misassignment",
    "noisy_confounder_proxies": "Noisy confounder proxies",
    "hidden_confounding_moderate": "Hidden confounding (moderate)",
    "hidden_confounding_strong": "Hidden confounding (strong)",
    "zero_effect_hidden_confounding": "Zero effect + hidden confounding",
}

COVARIATE_LABELS = {
    "pre_event_count": "Ratings in prior 30 days",
    "pre_distinct_genres": "Distinct genres rated",
    "pre_days_active": "Active days",
    "pre_n_sessions": "Sessions",
    "pre_mean_session_min": "Mean session length (min)",
    "tenure_at_index_days": "Tenure at index (days)",
    "index_calendar_year": "Calendar year of index",
}


def load(name: str) -> dict:
    return json.loads((RESULTS / name).read_text())


# --------------------------------------------------------------- page 1
def page_headline() -> pd.DataFrame:
    """The ladder: crude -> naive -> matched. One row per estimator.

    `sort_order` exists because Looker Studio sorts alphabetically by default,
    which would put "Crude" between "Corrected" and "Naive" and destroy the
    entire point of the chart.
    """
    n = load("naive_estimate.json")
    m = load("matched_estimate.json")
    naive = next(e for e in n["estimates"] if e["estimand"] == "winsorized_mean_difference")
    crude = next(e for e in n["estimates"] if e["estimand"] == "crude_winsorized_mean_difference")

    rows = [
        {
            "sort_order": 1,
            "estimator": "1. Crude",
            "description": "Ever-adopted vs never, measured from account creation",
            "estimate": round(crude["estimate"], 2),
            "ci_low": round(crude["ci_low"], 2),
            "ci_high": round(crude["ci_high"], 2),
            "ci_method": "bootstrap",
            "alt_ci_low": None, "alt_ci_high": None, "alt_ci_method": None,
            "is_causal_claim": "No: the outcome window starts at signup, not adoption",
        },
        {
            "sort_order": 2,
            "estimator": "2. Naive",
            "description": "Correct index dates, no adjustment for selection",
            "estimate": round(naive["estimate"], 2),
            "ci_low": round(naive["ci_low"], 2),
            "ci_high": round(naive["ci_high"], 2),
            "ci_method": "bootstrap",
            "alt_ci_low": None, "alt_ci_high": None, "alt_ci_method": None,
            "is_causal_claim": "No: the benchmark, knowingly confounded",
        },
        {
            "sort_order": 3,
            "estimator": "3. Matched",
            "description": "Pre-registered propensity matching",
            "estimate": round(m["primary"]["att"], 2),
            "ci_low": round(m["primary"]["ci_low_bootstrap"], 2),
            "ci_high": round(m["primary"]["ci_high_bootstrap"], 2),
            "ci_method": "pre-registered bootstrap",
            # the interval the simulation actually checked; shown beside the
            # registered one, never instead of it
            "alt_ci_low": round(m["primary"]["ci_low_cluster_robust"], 2),
            "alt_ci_high": round(m["primary"]["ci_high_cluster_robust"], 2),
            "alt_ci_method": "cluster-robust",
            "is_causal_claim": "No: an upper bound; diagnostics show residual confounding",
        },
    ]
    return pd.DataFrame(rows)


# --------------------------------------------------------------- page 2
def page_simulation() -> pd.DataFrame:
    """Long format: one row per condition x method. Coverage, bias, RMSE, FPR."""
    s = pd.read_csv(RESULTS / "simulation_summary.csv")
    s = s[s.condition.isin(CONDITION_LABELS)].copy()
    s["condition_label"] = s.condition.map(CONDITION_LABELS)
    s["method_label"] = s.method.map({"naive": "Naive", "matched": "Matched"})
    # Explicit flag rather than a threshold rebuilt inside the BI tool, where it
    # would be invisible and un-versioned.
    s["coverage_verdict"] = s.coverage.apply(
        lambda c: "At nominal" if c >= 0.90 else
                  ("Degraded" if c >= 0.50 else "Intervals are lying"))
    s["nominal_coverage"] = 0.95
    cols = ["condition_label", "method_label", "true_effect", "mean_estimate",
            "bias", "rmse", "coverage", "nominal_coverage", "coverage_verdict",
            "false_positive_rate", "n_replicates"]
    return s[cols].round(4)


# --------------------------------------------------------------- page 3
def page_diagnostics() -> pd.DataFrame:
    """Five checks, one row each, with a verdict COMPUTED from the results.

    Until 2026-11-26 the verdict strings were typed in by hand, which meant a
    re-run that flipped a result would have left the dashboard saying the old
    thing. Now every verdict is derived from the same JSON the README pins.

    This is the page that makes the dashboard a causal-study dashboard rather
    than a metrics dashboard: it answers "should you believe the headline",
    which is a question a metrics dashboard never has to ask.
    """
    m = load("matched_estimate.json")
    p = load("placebo_test.json")
    d = load("did_results.json")
    nc = m["negative_control"]
    pt = d["parallel_trends"]
    pct_trim = m["common_support"]["pct_treated_trimmed"]
    p_text = "p < 0.00001" if pt["p_value"] < 1e-5 else f"p = {pt['p_value']:.3g}"

    rows = [
        {
            "sort_order": 1,
            "diagnostic": "Covariate balance",
            "what_it_checks": "Did matching equalise the covariates it was given?",
            "result": (f"{sum(r['balanced_after'] for r in m['balance']['rows'])} of "
                       f"{len(m['balance']['rows'])} covariates pass, "
                       f"max |SMD| {m['balance']['max_abs_smd_after']:.4f}"),
            "threshold": "< 0.10 for every covariate",
            "verdict": "PASS" if m["balance"]["balanced"] else "FAIL",
        },
        {
            "sort_order": 2,
            "diagnostic": "Common support",
            "what_it_checks": "Does every treated unit have a comparable control?",
            "result": f"{pct_trim:.2f}% of treated trimmed",
            "threshold": "< 15% (pre-registered)",
            "verdict": "PASS" if pct_trim < 15 else "WARN",
        },
        {
            "sort_order": 3,
            "diagnostic": "Negative control",
            "what_it_checks": "A pre-treatment variable NOT matched on: is it balanced too?",
            "result": f"SMD {nc['smd_after']:.3f} "
                      f"({nc['treated_mean']:.1f} vs {nc['matched_control_mean']:.1f}, "
                      f"{nc['ratio']:.2f}x)",
            "threshold": "< 0.10",
            "verdict": "PASS" if nc["balanced"] else "FAIL",
        },
        {
            "sort_order": 4,
            "diagnostic": "Placebo test",
            "what_it_checks": "Fake index date before adoption: effect should be zero",
            "result": f"{p['placebo']['att']:.2f} "
                      f"[{p['placebo']['ci_low']:.2f}, {p['placebo']['ci_high']:.2f}]",
            "threshold": (f"< {p['tolerance_share']:.0%} of the real estimate, interval "
                          "includes 0, balanced (the 15% bar is not pre-registered)"),
            "verdict": p["verdict"],
        },
        {
            "sort_order": 5,
            "diagnostic": "Parallel trends",
            "what_it_checks": "Do the arms move together before treatment?",
            "result": f"chi2({pt['df']}) = {pt['chi2']:.2f}, {p_text}",
            "threshold": "p > 0.05 (pre-registered)",
            "verdict": "FAIL" if pt["violated"] else "PASS",
        },
    ]
    return pd.DataFrame(rows)


def page_balance() -> pd.DataFrame:
    """Long format so a single bar chart can show before and after together."""
    b = pd.read_csv(RESULTS / "balance.csv")
    rows = []
    for r in b.itertuples():
        label = COVARIATE_LABELS.get(r.covariate, r.covariate)
        rows.append({"covariate": label, "stage": "1. Before matching",
                     "abs_smd": round(abs(r.smd_before), 4)})
        rows.append({"covariate": label, "stage": "2. After matching",
                     "abs_smd": round(abs(r.smd_after), 4)})
    df = pd.DataFrame(rows)
    df["balance_threshold"] = 0.10
    return df


# --------------------------------------------------------------- page 4
def page_sensitivity() -> pd.DataFrame:
    """All 72 estimator specs plus the 4 structural ones, in one table.

    Combined deliberately: the question a reader has is "how much does the answer
    move across every choice I could have made", and splitting estimator from
    structural choices invites reading only the tighter of the two ranges.
    """
    g = pd.read_csv(RESULTS / "sensitivity_grid.csv")
    g = g[g.att.notna()].copy()
    g["spec_family"] = "Estimator (" + g.outcome + ")"
    # The log1p specs live on a completely different scale (~0.9 vs ~97). Left
    # unmarked, the combined table invites a chart mixing 0.87 with 114 on one
    # axis, which is meaningless. `outcome_scale` names the scale and
    # `comparable_to_primary` gives the dashboard a safe default filter.
    g["outcome_scale"] = g.outcome.map({
        "winsorized": "ratings (winsorized)",
        "raw": "ratings (raw)",
        "log1p": "log(1 + ratings), NOT comparable",
    })
    g["comparable_to_primary"] = g.outcome != "log1p"
    # g["replace"], not g.replace -- attribute access resolves to DataFrame.replace(),
    # the method, and silently hands back a function instead of the column.
    g["specification"] = ("caliper " + g.caliper.astype(str)
                          + " | ratio 1:" + g.ratio.astype(str)
                          + " | " + g["replace"].map({True: "with", False: "without"})
                          + " replacement | " + g.ps_model)
    est = g[["spec_family", "specification", "att", "max_abs_smd_after", "balanced",
             "outcome_scale", "comparable_to_primary"]]

    s = load("structural_sensitivity.json")
    struct = pd.DataFrame([{
        "spec_family": "Structural (data)",
        "specification": r["specification"],
        "att": r["att"],
        "max_abs_smd_after": r["max_abs_smd_after"],
        "balanced": r["balanced"],
        "outcome_scale": "ratings (winsorized)",
        "comparable_to_primary": True,
    } for r in s["specifications"]])

    out = pd.concat([est, struct], ignore_index=True)
    out["primary_estimate"] = load("matched_estimate.json")["primary"]["att"]
    out["naive_estimate"] = next(
        e for e in load("naive_estimate.json")["estimates"]
        if e["estimand"] == "winsorized_mean_difference")["estimate"]
    return out.round(4)


# --------------------------------------------------------------- page 5
def page_event_study() -> pd.DataFrame:
    """One row per relative period, with the DiD coefficient and its interval."""
    d = load("did_results.json")
    rows = []
    for k in sorted(d["betas"], key=int):
        ki = int(k)
        rows.append({
            "period": ki,
            "period_label": ("reference" if ki == -1 else
                             ("contains index" if ki == 0 else
                              f"{'pre' if ki < 0 else 'post'} {abs(ki)}")),
            "phase": "Pre-treatment" if ki < 0 else "Post-treatment",
            "beta": round(d["betas"][k], 3),
            "ci_low": round(d["ci_low"][k], 3),
            "ci_high": round(d["ci_high"][k], 3),
            "zero_line": 0,
        })
    df = pd.DataFrame(rows)
    df["pretrend_p_value"] = d["parallel_trends"]["p_value"]
    df["parallel_trends_violated"] = d["parallel_trends"]["violated"]
    df["cohort_year"] = d["cohort_year"]
    return df


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    pages = {
        "01_headline": page_headline(),
        "02_simulation": page_simulation(),
        "03_diagnostics": page_diagnostics(),
        "03b_balance": page_balance(),
        "04_sensitivity": page_sensitivity(),
        "05_event_study": page_event_study(),
    }
    print("=" * 68)
    print("DASHBOARD DATA  ->  results/dashboard/")
    print("=" * 68)
    for name, df in pages.items():
        path = OUT / f"{name}.csv"
        df.to_csv(path, index=False)
        print(f"  {path.name:<24} {len(df):>4} rows x {len(df.columns):>2} cols")
    print(f"\n  Upload these six files to Looker Studio as CSV data sources.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
