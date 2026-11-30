"""Phase 4: propensity matching on the real data.

Runs the pre-registered primary specification, then everything required to judge
whether it can be believed: common support and trimming, balance before and
after, a bootstrap interval, the full sensitivity grid, E-values, and the placebo
test.

Usage
-----
    python scripts/run_real_analysis.py
    python scripts/run_real_analysis.py --bootstrap 100    # quick pass
    python scripts/run_real_analysis.py --skip-grid
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from endogeneity.balance import balance_table, love_plot, propensity_overlap_plot  # noqa: E402
from endogeneity.config import load_study_config  # noqa: E402
from endogeneity.estimands import WINSOR_QUANTILE, apply_cap, winsorize_cap  # noqa: E402
from endogeneity.propensity import (  # noqa: E402
    common_support_mask, fit_propensity, match_att, standardised_mean_differences,
)
from endogeneity.sensitivity import (  # noqa: E402
    benchmark_covariate_associations, e_value, e_value_ci_bound,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = REPO_ROOT / "data" / "endogeneity.duckdb"
RESULTS_DIR = REPO_ROOT / "results"
FIG_DIR = RESULTS_DIR / "figures"


def load_covariate_names() -> list[str]:
    cfg = yaml.safe_load((REPO_ROOT / "configs" / "covariates.yaml").read_text())
    return [c["name"] for c in cfg["propensity_covariates"]]


def load_analysis_table() -> pd.DataFrame:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    df = con.sql("select * from analysis_users order by user_id").df()
    con.close()
    return df


def bootstrap_matched_att(x, t, y, names, n_resamples: int, seed: int,
                          **match_kw) -> tuple[float, float, np.ndarray]:
    """Resample TREATED units, keep the control pool fixed, re-run the full match.

    This is the procedure PREREGISTRATION section 5 registers: "resampling
    treated units and repeating the full match within each resample".
    Re-running the match captures the uncertainty in WHICH controls get chosen,
    which a bootstrap over already-formed pairs silently treats as fixed.

    Until 2026-11-26 this function also resampled the controls, which is not
    what was registered. Section 14 records the change and the old interval.

    Two caveats travel with this interval. Holding the control pool fixed leaves
    control-sampling variability out. And the bootstrap is not a valid method
    for nearest-neighbour matching in theory (Abadie and Imbens 2008), so the
    cluster-robust interval, the one the simulation actually checked, is
    reported beside it everywhere.
    """
    rng = np.random.default_rng(seed)
    idx_t = np.flatnonzero(t == 1)
    idx_c = np.flatnonzero(t == 0)
    reps = np.full(n_resamples, np.nan)
    for b in range(n_resamples):
        pick = np.concatenate((rng.choice(idx_t, idx_t.size, replace=True), idx_c))
        try:
            reps[b] = match_att(x[pick], t[pick], y[pick], names, **match_kw).att
        except ValueError:
            pass  # a resample can legitimately defeat matching; recorded as NaN
    lo, hi = np.nanquantile(reps, [0.025, 0.975])
    return float(lo), float(hi), reps


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bootstrap", type=int, default=1000)
    ap.add_argument("--skip-grid", action="store_true")
    args = ap.parse_args()

    cfg = load_study_config()
    seed = cfg["sampling"]["seed"]
    names = load_covariate_names()
    df = load_analysis_table()

    x = df[names].to_numpy(float)
    t = df["is_treated"].to_numpy().astype(int)
    y_raw = df["post_outcome_count"].to_numpy(float)
    cap = winsorize_cap(y_raw, q=WINSOR_QUANTILE)
    y = apply_cap(y_raw, cap)          # PRIMARY estimand is winsorized

    print("=" * 84)
    print("PHASE 4 -- PROPENSITY MATCHING ON REAL DATA")
    print("=" * 84)
    print(f"  genre {cfg['design']['genre']}   outcome window "
          f"{cfg['design']['post_days']}d   index dates from {cfg['design']['index_min_date']}")
    print(f"  n = {len(df):,} ({int(t.sum()):,} treated / {int((1 - t).sum()):,} control)")
    print(f"  covariates ({len(names)}): {', '.join(names)}")
    print(f"  winsorization cap {cap:,.1f} (pooled p99), {int((y_raw > cap).sum()):,} capped")

    # ------------------------------------------------- primary specification
    t0 = time.time()
    m = match_att(x, t, y, covariate_names=names)
    primary_seconds = time.time() - t0
    print(f"\n  PRIMARY: 1:1 NN, with replacement, caliper 0.2 SD of logit(PS), "
          f"logistic PS  [{time.time() - t0:.1f}s]")

    # ---------------------------------------------------- common support 8.2
    ps = fit_propensity(x, t)
    keep = common_support_mask(ps, t)
    lo_ps, hi_ps = ps[keep].min(), ps[keep].max()
    print(f"\n  COMMON SUPPORT [{lo_ps:.4f}, {hi_ps:.4f}]")
    print(f"    treated trimmed  {m.n_trimmed_treated:,} "
          f"({m.pct_treated_trimmed:.2f}% of {m.n_treated_total:,})")
    print(f"    control trimmed  {m.n_trimmed_control:,}")
    print(f"    treated matched  {m.n_treated_matched:,}, "
          f"distinct controls used {m.n_control_used:,}")
    if m.pct_treated_trimmed > 15:
        print("    *** >15% of treated trimmed: the estimate applies to a "
              "RESTRICTED SUBPOPULATION ***")
    propensity_overlap_plot(ps, t, FIG_DIR / "propensity_overlap.png", lo_ps, hi_ps)

    # ---------------------------------------------------------- balance 8.3
    rows = balance_table(m.smd_before, m.smd_after)
    for r in rows:
        column = x[:, names.index(r["covariate"])]
        r["treated_mean"] = float(np.average(column[t == 1], weights=m.weights[t == 1]))
        r["matched_control_mean"] = float(np.average(column[t == 0], weights=m.weights[t == 0]))
    print(f"\n  BALANCE (target |SMD| < 0.1 after matching)")
    print(f"    {'covariate':<26}{'before':>10}{'after':>10}   status")
    for r in rows:
        status = "ok" if r["balanced_after"] else "ABOVE 0.1"
        print(f"    {r['covariate']:<26}{r['smd_before']:>10.4f}"
              f"{r['smd_after']:>10.4f}   {status}")
    print(f"    max |SMD| after = {m.max_abs_smd_after:.4f} -> "
          f"{'BALANCED' if m.balanced else 'NOT BALANCED'}")
    # ---- NEGATIVE CONTROL COVARIATE -------------------------------------
    # A strictly pre-treatment variable deliberately kept OUT of the matching
    # set. If the arms are genuinely comparable after matching, this should be
    # balanced too. If it is not, the balance table above is reassuring about
    # the wrong thing: it can only certify the covariates it was given.
    #
    # Read from m.weights, i.e. the exact pairs the estimate came from, and on
    # the same SMD scale as the balance table (pre-match pooled SD). Until
    # 2026-11-26 this block re-derived the matches inline, with a different tie
    # order, and divided by the matched-sample SD; section 14 has the old value.
    nc = df["diag_events_before_cov_window"].to_numpy(float)
    w = m.weights
    nc_t = float(np.average(nc[t == 1], weights=w[t == 1]))
    nc_c = float(np.average(nc[t == 0], weights=w[t == 0]))
    nc_smd = standardised_mean_differences(nc[:, None], t, ["nc"], weights=w)["nc"]
    print(f"\n  NEGATIVE CONTROL (pre-treatment activity NOT matched on)")
    print(f"    treated {nc_t:.1f}   matched control {nc_c:.1f}   "
          f"ratio {nc_t / nc_c if nc_c else float('nan'):.2f}   SMD {nc_smd:.3f}")
    if abs(nc_smd) > 0.1:
        print("    *** IMBALANCED. The covariate set has missed part of the "
              "confounding; the balance table above certifies only what it was given. ***")

    love_plot(rows, FIG_DIR / "love_plot.png",
              f"Covariate balance -- {cfg['design']['genre']}, "
              f"{cfg['design']['post_days']}d outcome")

    # ------------------------------------------------------ bootstrap interval
    # estimate from the primary match just timed, not a constant that goes stale
    print(f"\n  BOOTSTRAP {args.bootstrap:,} resamples (treated units, controls fixed), "
          f"re-matching inside each (~{args.bootstrap * primary_seconds / 60:.0f} min) ...",
          flush=True)
    t0 = time.time()
    b_lo, b_hi, reps = bootstrap_matched_att(x, t, y, names, args.bootstrap, seed)
    n_ok = int(np.isfinite(reps).sum())
    print(f"    done in {(time.time() - t0) / 60:.1f} min, {n_ok:,}/{args.bootstrap:,} "
          f"resamples succeeded")

    # ---------------------------------------------------------------- E-values
    # Ratio on the MATCHED sample: the matched treated mean over the weighted
    # matched control mean. (Until 2026-11-26 the numerator was the mean over ALL
    # treated, including the 168 that were trimmed or found no match.)
    matched_treated_mean = float(np.average(y[t == 1], weights=w[t == 1]))
    matched_control_mean = float(np.average(y[t == 0], weights=w[t == 0]))
    assert abs((matched_treated_mean - matched_control_mean) - m.att) < 1e-8
    rr_matched = matched_treated_mean / matched_control_mean if matched_control_mean else float("nan")
    rr_lo = matched_treated_mean / (matched_treated_mean - b_lo) if (matched_treated_mean - b_lo) else float("nan")
    rr_hi = matched_treated_mean / (matched_treated_mean - b_hi) if (matched_treated_mean - b_hi) else float("nan")
    ev_point = e_value(rr_matched)
    ev_bound = e_value_ci_bound(min(rr_lo, rr_hi), max(rr_lo, rr_hi))
    bench = benchmark_covariate_associations(m.smd_before)

    # ------------------------------------------------------------------ output
    print("\n" + "=" * 84)
    print("RESULT")
    print("=" * 84)
    naive = json.loads((RESULTS_DIR / "naive_estimate.json").read_text())
    naive_primary = next(e for e in naive["estimates"]
                         if e["estimand"] == "winsorized_mean_difference")
    print(f"  naive (winsorized mean difference)  {naive_primary['estimate']:>9.2f}  "
          f"[{naive_primary['ci_low']:.2f}, {naive_primary['ci_high']:.2f}]")
    print(f"  MATCHED (primary specification)     {m.att:>9.2f}  [{b_lo:.2f}, {b_hi:.2f}]"
          f"  pre-registered bootstrap")
    print(f"  {'':36}{'':>9}  [{m.ci_low:.2f}, {m.ci_high:.2f}]"
          f"  cluster-robust (the one the simulation checked)")
    print(f"  bootstrap replicates: mean {np.nanmean(reps):.2f}, "
          f"{100 * np.mean(reps[np.isfinite(reps)] < m.att):.0f}% fall below the point estimate")
    reduction = 100.0 * (1 - m.att / naive_primary["estimate"])
    print(f"  matching removes {reduction:.1f}% of the naive estimate")
    print(f"\n  matched rate ratio {rr_matched:.3f}")
    print(f"  E-value, point estimate     {ev_point:.2f}")
    print(f"  E-value, CI bound near null {ev_bound:.2f}")
    print(f"  strongest observed covariate association "
          f"({bench['strongest_covariate']}) ~ RR {bench['strongest_approx_rr']:.2f}")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "phase": 4, "design": cfg["design"],
        "n": int(len(df)), "n_treated": int(t.sum()), "n_control": int((1 - t).sum()),
        "covariates": names,
        "winsorization": {"quantile": WINSOR_QUANTILE, "cap": cap},
        "primary": {
            "att": m.att, "se_cluster_robust": m.se,
            "se_naive_pair": m.se_naive_pair,
            "ci_low_bootstrap": b_lo, "ci_high_bootstrap": b_hi,
            "bootstrap_scheme": "treated units resampled, control pool fixed "
                                "(PREREGISTRATION section 5)",
            "bootstrap_resamples": args.bootstrap, "bootstrap_succeeded": n_ok,
            "bootstrap_mean": float(np.nanmean(reps)),
            "bootstrap_sd": float(np.nanstd(reps, ddof=1)),
            "bootstrap_share_below_point": float(np.mean(reps[np.isfinite(reps)] < m.att)),
            "ci_low_cluster_robust": m.ci_low, "ci_high_cluster_robust": m.ci_high,
            "n_treated_matched": m.n_treated_matched,
            "n_treated_total": m.n_treated_total,
            "n_control_used": m.n_control_used,
        },
        "common_support": {
            "ps_low": float(lo_ps), "ps_high": float(hi_ps),
            "n_trimmed_treated": m.n_trimmed_treated,
            "n_trimmed_control": m.n_trimmed_control,
            "pct_treated_trimmed": m.pct_treated_trimmed,
            "restricted_subpopulation": bool(m.pct_treated_trimmed > 15),
        },
        "balance": {"rows": rows, "max_abs_smd_after": m.max_abs_smd_after,
                    "balanced": m.balanced},
        "negative_control": {
            "covariate": "diag_events_before_cov_window",
            "treated_mean": float(nc_t), "matched_control_mean": float(nc_c),
            "ratio": float(nc_t / nc_c) if nc_c else None, "smd_after": nc_smd,
            "balanced": bool(abs(nc_smd) < 0.1),
        },
        "e_values": {"matched_treated_mean": matched_treated_mean,
                     "matched_control_mean": matched_control_mean,
                     "ci_bound_source": "pre-registered bootstrap lower bound",
                     "rate_ratio_matched": rr_matched, "e_value_point": ev_point,
                     "e_value_ci_bound": ev_bound,
                     "covariate_benchmark": bench},
        "naive_comparison": {"naive_att": naive_primary["estimate"],
                             "pct_removed_by_matching": reduction},
    }
    (RESULTS_DIR / "matched_estimate.json").write_text(json.dumps(payload, indent=2))
    pd.DataFrame(rows).to_csv(RESULTS_DIR / "balance.csv", index=False)
    np.savez_compressed(RESULTS_DIR / "matched_bootstrap_replicates.npz", att=reps)

    # ------------------------------------------------------- sensitivity grid
    if not args.skip_grid:
        print("\n" + "=" * 84)
        print("SENSITIVITY GRID")
        print("=" * 84)
        grid_rows = []
        transforms = {"winsorized": y, "raw": y_raw, "log1p": np.log1p(y_raw)}
        combos = list(itertools.product(
            [0.1, 0.2, 0.5], [1, 3], [True, False], ["logistic", "gbm"],
            transforms.keys()))
        t0 = time.time()
        for caliper, ratio, replace, psm, tname in combos:
            try:
                r = match_att(x, t, transforms[tname], names, caliper_sd=caliper,
                              ratio=ratio, replace=replace, ps_model=psm)
                grid_rows.append({
                    "caliper": caliper, "ratio": ratio, "replace": replace,
                    "ps_model": psm, "outcome": tname, "att": r.att, "se": r.se,
                    "ci_low": r.ci_low, "ci_high": r.ci_high,
                    "n_treated_matched": r.n_treated_matched,
                    "pct_treated_trimmed": r.pct_treated_trimmed,
                    "max_abs_smd_after": r.max_abs_smd_after,
                    "balanced": r.balanced, "error": "",
                })
            except ValueError as exc:
                grid_rows.append({
                    "caliper": caliper, "ratio": ratio, "replace": replace,
                    "ps_model": psm, "outcome": tname, "att": np.nan,
                    "error": f"{type(exc).__name__}: {exc}",
                })
        grid = pd.DataFrame(grid_rows)
        grid.to_csv(RESULTS_DIR / "sensitivity_grid.csv", index=False)
        print(f"  {len(grid)} specifications in {(time.time() - t0) / 60:.1f} min")
        for tname in transforms:
            sub = grid[(grid.outcome == tname) & grid.att.notna()]
            if sub.empty:
                continue
            print(f"    {tname:<12} range [{sub.att.min():8.2f}, {sub.att.max():8.2f}]  "
                  f"median {sub.att.median():8.2f}   "
                  f"balanced in {int(sub.balanced.sum())}/{len(sub)}")
        payload["sensitivity_grid"] = {
            "n_specifications": int(len(grid)),
            "winsorized_range": [float(grid[(grid.outcome == 'winsorized') & grid.att.notna()].att.min()),
                                 float(grid[(grid.outcome == 'winsorized') & grid.att.notna()].att.max())],
        }
        (RESULTS_DIR / "matched_estimate.json").write_text(json.dumps(payload, indent=2))

    print(f"\n  Written to results/matched_estimate.json, balance.csv, "
          f"sensitivity_grid.csv, figures/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
