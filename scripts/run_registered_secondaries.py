"""The secondary quantities registered beside the primary, on the matched sample.

PREREGISTRATION section 6 registers three, "reported alongside the primary": the
unwinsorized mean difference, the ratio of means, and the difference in medians. Until
2026-11-30 they were reported for the naive comparison only (results/naive_estimate.json),
apart from the unwinsorized difference, which was in the sensitivity grid.

Nothing is re-specified here. The pairs are the primary pairs, the three functions are the
ones the naive estimate uses (so the ratio and the medians are on the uncapped outcome),
and the interval is the registered bootstrap of section 5: 1,000 resamples of treated
units, the full match repeated inside each, seed 20260731. The script stops before writing
anything unless it first reproduces the published estimate, every stored bootstrap
replicate and the sensitivity grid's unwinsorized value.

A control used more than once counts once per use, in the medians as in the means.

Usage
-----
    python scripts/run_registered_secondaries.py      # ~40 s
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from endogeneity.config import load_study_config  # noqa: E402
from endogeneity.estimands import (  # noqa: E402
    BOOTSTRAP_RESAMPLES, WINSOR_QUANTILE, apply_cap, matched_sample, mean_difference,
    median_difference, ratio_of_means, winsorize_cap,
)
from endogeneity.propensity import match_att  # noqa: E402
from run_real_analysis import RESULTS_DIR, load_analysis_table, load_covariate_names  # noqa: E402

# name -> (statistic, value meaning no difference, what one arm is summarised by)
SECONDARIES = {
    "raw_mean_difference": (mean_difference, 0.0, np.mean),
    "ratio_of_means": (ratio_of_means, 1.0, np.mean),
    "median_difference": (median_difference, 0.0, np.median),
}


def main() -> int:
    seed = load_study_config()["sampling"]["seed"]
    names = load_covariate_names()
    df = load_analysis_table()
    x = df[names].to_numpy(float)
    t = df["is_treated"].to_numpy().astype(int)
    y_raw = df["post_outcome_count"].to_numpy(float)
    y_win = apply_cap(y_raw, winsorize_cap(y_raw, q=WINSOR_QUANTILE))

    published = json.loads((RESULTS_DIR / "matched_estimate.json").read_text())
    stored = np.load(RESULTS_DIR / "matched_bootstrap_replicates.npz")["att"]
    naive = {e["estimand"]: e for e in
             json.loads((RESULTS_DIR / "naive_estimate.json").read_text())["estimates"]}

    # ---- the primary pairs, proved to be the published ones
    m = match_att(x, t, y_win, covariate_names=names)
    assert abs(m.att - published["primary"]["att"]) < 1e-9, (m.att, published["primary"]["att"])
    raw = match_att(x, t, y_raw, covariate_names=names)
    assert np.array_equal(raw.weights, m.weights), "the match must not depend on the outcome"
    ym, tm = matched_sample(y_raw, t, m.weights)
    assert (tm == 1).sum() == (tm == 0).sum() == published["primary"]["n_treated_matched"]

    # ---- the registered bootstrap, proved to be the published resamples
    rng = np.random.default_rng(seed)
    idx_t, idx_c = np.flatnonzero(t == 1), np.flatnonzero(t == 0)
    reps = {name: np.full(BOOTSTRAP_RESAMPLES, np.nan) for name in SECONDARIES}
    for b in range(BOOTSTRAP_RESAMPLES):
        pick = np.concatenate((rng.choice(idx_t, idx_t.size, replace=True), idx_c))
        r = match_att(x[pick], t[pick], y_win[pick], names)
        assert abs(r.att - stored[b]) < 1e-9, (b, r.att, stored[b])
        yb, tb = matched_sample(y_raw[pick], t[pick], r.weights)
        for name, (statistic, _, _) in SECONDARIES.items():
            reps[name][b] = statistic(yb, tb)

    rows = []
    for name, (statistic, null, summary) in SECONDARIES.items():
        lo, hi = np.quantile(reps[name], [0.025, 0.975])
        rows.append({
            "estimand": name,
            "treated_value": float(summary(ym[tm == 1])),
            "control_value": float(summary(ym[tm == 0])),
            "estimate": statistic(ym, tm),
            "ci_low": float(lo), "ci_high": float(hi),
            "bootstrap_mean": float(reps[name].mean()),
            "bootstrap_share_below_point": float(np.mean(reps[name] < statistic(ym, tm))),
            "bootstrap_share_above_point": float(np.mean(reps[name] > statistic(ym, tm))),
            "null_value": null,
            "excludes_null": bool(lo > null or hi < null),
            "naive_estimate": naive[name]["estimate"],
            "naive_ci_low": naive[name]["ci_low"], "naive_ci_high": naive[name]["ci_high"],
            "pct_removed_by_matching": 100.0 * (1 - (statistic(ym, tm) - null)
                                                / (naive[name]["estimate"] - null)),
        })
    uncapped = rows[0]
    uncapped["ci_low_cluster_robust"], uncapped["ci_high_cluster_robust"] = raw.ci_low, raw.ci_high
    grid = pd.read_csv(RESULTS_DIR / "sensitivity_grid.csv")
    row = grid[(grid.outcome == "raw") & (grid.caliper == 0.2) & (grid.ratio == 1)
               & grid["replace"] & (grid.ps_model == "logistic")]
    assert len(row) == 1 and abs(row.att.item() - uncapped["estimate"]) < 1e-9
    assert abs(raw.att - uncapped["estimate"]) < 1e-9

    # Section 6: a disagreement between the capped and uncapped estimates, in sign or in
    # whether the interval excludes zero, would be the finding.
    p = published["primary"]
    capped_excludes = bool(p["ci_low_bootstrap"] > 0 or p["ci_high_bootstrap"] < 0)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "description": "Registered secondaries (PREREGISTRATION section 6) on the primary matched pairs.",
        "n_pairs": int((tm == 1).sum()),
        "bootstrap": {"resamples": BOOTSTRAP_RESAMPLES, "seed": seed,
                      "scheme": published["primary"]["bootstrap_scheme"],
                      "reproduced_published_replicates": True},
        "primary_att": p["att"],
        "estimates": rows,
        "capped_and_uncapped_agree": {
            "in_sign": bool(np.sign(p["att"]) == np.sign(uncapped["estimate"])),
            "in_excluding_zero": capped_excludes == uncapped["excludes_null"],
        },
    }
    (RESULTS_DIR / "registered_secondaries.json").write_text(json.dumps(payload, indent=2))

    print(f"  {payload['n_pairs']:,} pairs, {BOOTSTRAP_RESAMPLES:,} resamples, "
          f"published replicates reproduced")
    for r in rows:
        print(f"  {r['estimand']:<22} treated {r['treated_value']:8.2f}  control {r['control_value']:8.2f}"
              f"  estimate {r['estimate']:8.3f}  [{r['ci_low']:.3f}, {r['ci_high']:.3f}]"
              f"  boot mean {r['bootstrap_mean']:8.3f}  naive {r['naive_estimate']:8.3f}"
              f"  removed {r['pct_removed_by_matching']:.1f}%")
    print(f"  {payload['capped_and_uncapped_agree']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
