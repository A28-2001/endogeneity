"""How much the matched estimate depends on how the propensity model is solved.

Until 2026-11-30 the model was fitted with lbfgs, which stopped early: a calendar year that
is not centred is nearly a copy of the intercept (PREREGISTRATION section 14). Three
questions, all answered on the primary specification:

1. Fits. The same logistic regression on the same seven covariates, fitted in other
   standard ways. "above_minimum" says how far each is from its own solution. Scaling the
   columns without centring them does not help; centring them without scaling does.
2. Change. How different the old fit's scores and pairs were.
3. Noise. Random errors of a given size added to the solved scores, 100 draws each. The
   scores of 32,600 controls sit so close together that tiny errors change who is nearest.

Nothing here feeds the primary estimate. It is the evidence for how many of its digits
mean anything.

Usage
-----
    python scripts/run_solver_check.py      # ~15 s
"""

from __future__ import annotations

import json
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from endogeneity.estimands import WINSOR_QUANTILE, apply_cap, winsorize_cap  # noqa: E402
from endogeneity.propensity import (  # noqa: E402
    SOLVED_WITHIN, above_minimum, fit_propensity, match_att, standardised_mean_differences,
)
from run_real_analysis import RESULTS_DIR, load_analysis_table, load_covariate_names  # noqa: E402

DRAWS = 100
NOISE_SDS = (1e-6, 1e-5, 1e-4, 1e-3)
SEED = 20260731


def main() -> int:
    names = load_covariate_names()
    df = load_analysis_table()
    x = df[names].to_numpy(float)
    t = df["is_treated"].to_numpy().astype(int)
    y_raw = df["post_outcome_count"].to_numpy(float)
    y = apply_cap(y_raw, winsorize_cap(y_raw, q=WINSOR_QUANTILE))
    outside = df["diag_events_before_cov_window"].to_numpy(float)

    def matched(scores: np.ndarray) -> dict:
        m = match_att(x, t, y, names, ps=scores)
        worst = max(m.smd_after, key=lambda k: abs(m.smd_after[k]))
        nc = standardised_mean_differences(outside[:, None], t, ["nc"], weights=m.weights)["nc"]
        return {"att": m.att, "ci_low": m.ci_low, "ci_high": m.ci_high,
                "max_abs_smd_after": m.max_abs_smd_after, "worst_covariate": worst,
                "balanced": m.balanced, "negative_control_smd": nc,
                "n_treated_matched": m.n_treated_matched}

    centred, scaled, z = x - x.mean(0), x / x.std(0), (x - x.mean(0)) / x.std(0)
    from_2016 = x.copy()
    from_2016[:, names.index("index_calendar_year")] -= 2016

    # label, columns the model sees, settings
    fits = [
        ("Newton (the study, from 2026-11-30)", x, dict(solver="newton-cholesky", tol=1e-8)),
        ("lbfgs on raw columns (the study, until 2026-11-30)", x, dict(solver="lbfgs")),
        ("lbfgs on raw columns, tolerance 1e-10", x, dict(solver="lbfgs", tol=1e-10)),
        ("lbfgs, columns scaled but not centred", scaled, dict(solver="lbfgs", tol=1e-10)),
        ("lbfgs, columns centred but not scaled", centred, dict(solver="lbfgs", tol=1e-10)),
        ("lbfgs, year counted from 2016", from_2016, dict(solver="lbfgs", tol=1e-10)),
        ("Newton conjugate gradient", x, dict(solver="newton-cg", tol=1e-8)),
        ("Newton, no ridge penalty", x, dict(solver="newton-cholesky", tol=1e-8, C=np.inf)),
        ("Newton, ridge on standardised columns", z, dict(solver="newton-cholesky", tol=1e-8)),
        ("lbfgs, standardised columns", z, dict(solver="lbfgs", tol=1e-10)),
        ("sag, standardised columns", z, dict(solver="sag", tol=1e-8)),
        ("saga, standardised columns", z, dict(solver="saga", tol=1e-8)),
    ]
    rows = []
    for label, columns, settings in fits:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            clf = LogisticRegression(max_iter=100_000, random_state=SEED, **settings).fit(columns, t)
        row = {"fit": label, "above_minimum": above_minimum(clf, columns, t)}
        row.update(matched(clf.predict_proba(columns)[:, 1]))
        rows.append(row)

    published = json.loads((RESULTS_DIR / "matched_estimate.json").read_text())
    assert abs(rows[0]["att"] - published["primary"]["att"]) < 1e-9, "not the study's own fit"

    solved = fit_propensity(x, t)
    stopped = LogisticRegression(max_iter=1000, solver="lbfgs").fit(x, t).predict_proba(x)[:, 1]
    now, then = match_att(x, t, y, names, ps=solved), match_att(x, t, y, names, ps=stopped)
    used_now, used_then = now.weights[t == 0] > 0, then.weights[t == 0] > 0
    partner_now, partner_then = dict(now.pairs.tolist()), dict(then.pairs.tolist())
    both = partner_now.keys() & partner_then.keys()
    replicates = np.load(RESULTS_DIR / "matched_bootstrap_replicates.npz")["att"]
    change = {
        "largest_score_difference": float(np.abs(solved - stopped).max()),
        "share_of_old_controls_replaced": float((used_then & ~used_now).sum() / used_then.sum()),
        "share_of_pairs_changed": float(np.mean([partner_now[k] != partner_then[k] for k in both])),
        "att_then": then.att, "att_now": now.att,
        "share_of_replicates_below_each_solved_fit": {
            r["fit"]: float((replicates < r["att"]).mean()) for r in rows
            if r["above_minimum"] < SOLVED_WITHIN},
    }
    rng = np.random.default_rng(SEED)
    noise = []
    for sd in NOISE_SDS:
        runs = [matched(np.clip(solved + rng.normal(0, sd, solved.size), 1e-9, 1 - 1e-9))
                for _ in range(DRAWS)]
        att = np.array([r["att"] for r in runs])
        worst = np.array([r["max_abs_smd_after"] for r in runs])
        noise.append({"score_error_sd": sd, "draws": DRAWS, "att_mean": float(att.mean()),
                      "att_sd": float(att.std(ddof=1)), "att_min": float(att.min()),
                      "att_max": float(att.max()), "max_abs_smd_mean": float(worst.mean()),
                      "share_balanced": float((worst < 0.1).mean())})

    (RESULTS_DIR / "solver_check.json").write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "description": "Sensitivity of the primary matched estimate to how the propensity model is solved.",
        "fits": rows, "change": change, "noise": noise}, indent=2))

    for r in rows:
        print(f"  {r['fit']:<52} above min {r['above_minimum']:9.2g}  ATT {r['att']:7.2f}  "
              f"worst |SMD| {r['max_abs_smd_after']:.4f} {'pass' if r['balanced'] else 'FAIL'} "
              f"({r['worst_covariate']})  neg.control {r['negative_control_smd']:.3f}")
    print(f"  change: {change}")
    for n in noise:
        print(f"  score error sd {n['score_error_sd']:g}: ATT {n['att_mean']:.2f} sd {n['att_sd']:.2f} "
              f"[{n['att_min']:.2f}, {n['att_max']:.2f}]  passes balance in {n['share_balanced']:.0%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
