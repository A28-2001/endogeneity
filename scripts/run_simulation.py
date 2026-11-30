"""Phase 3: run the simulation. The core of the study.

Causal inference has no ground truth -- you never observe the counterfactual --
so on real data a matched estimate cannot be shown to be right. Planting a known
effect makes accuracy measurable. The conditions are registered in
configs/simulation.yaml, committed with PREREGISTRATION.md before this ran.

EVERY REPLICATE'S ESTIMATE IS STORED, not summaries, so results can be
re-analysed without re-simulating (spec 5.3).

Usage
-----
    python scripts/run_simulation.py
    python scripts/run_simulation.py --replicates 50      # quick smoke run
    python scripts/run_simulation.py --condition zero_true_effect
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from endogeneity.metrics import summarise  # noqa: E402
from endogeneity.propensity import match_att, naive_att  # noqa: E402
from endogeneity.simulate import build_conditions, simulate  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
SIM_CONFIG = REPO_ROOT / "configs" / "simulation.yaml"
RESULTS_DIR = REPO_ROOT / "results"


def run_replicate(condition, n: int, seed: int, noise_sd: float) -> list[dict]:
    """One draw, scored by both methods. Failures are recorded, never silently skipped."""
    d = simulate(condition, n=n, seed=seed, outcome_noise_sd=noise_sd)
    rows = []

    est, se, lo, hi = naive_att(d.outcome, d.treat)
    rows.append({
        "condition": condition.name, "method": "naive", "replicate": seed,
        "true_effect": condition.true_effect, "estimate": est, "se": se,
        "ci_low": lo, "ci_high": hi, "se_naive_pair": np.nan,
        "n_control_clusters": np.nan, "treated_share": float(d.treat.mean()),
        "n_treated_matched": np.nan, "pct_treated_trimmed": np.nan,
        "max_abs_smd_after": np.nan, "balanced": np.nan, "error": "",
    })

    try:
        m = match_att(d.x, d.treat, d.outcome)
        rows.append({
            "condition": condition.name, "method": "matched", "replicate": seed,
            "true_effect": condition.true_effect, "estimate": m.att, "se": m.se,
            "ci_low": m.ci_low, "ci_high": m.ci_high,
            "se_naive_pair": m.se_naive_pair,
            "n_control_clusters": m.n_control_clusters,
            "treated_share": float(d.treat.mean()),
            "n_treated_matched": m.n_treated_matched,
            "pct_treated_trimmed": m.pct_treated_trimmed,
            "max_abs_smd_after": m.max_abs_smd_after,
            "balanced": m.balanced, "error": "",
        })
    except ValueError as exc:  # a condition can legitimately defeat matching
        rows.append({
            "condition": condition.name, "method": "matched", "replicate": seed,
            "true_effect": condition.true_effect, "estimate": np.nan, "se": np.nan,
            "ci_low": np.nan, "ci_high": np.nan, "se_naive_pair": np.nan,
            "n_control_clusters": np.nan, "treated_share": float(d.treat.mean()),
            "n_treated_matched": np.nan, "pct_treated_trimmed": np.nan,
            "max_abs_smd_after": np.nan, "balanced": np.nan,
            "error": f"{type(exc).__name__}: {exc}",
        })
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--replicates", type=int, default=None)
    ap.add_argument("--n", type=int, default=None)
    ap.add_argument("--condition", default=None, help="run a single condition")
    args = ap.parse_args()

    cfg = yaml.safe_load(SIM_CONFIG.read_text())
    dgp = cfg["dgp"]
    n = args.n or dgp["n_users_per_replicate"]
    reps = args.replicates or dgp["replicates_per_condition"]
    base_seed = dgp["base_seed"]
    noise_sd = dgp["outcome_noise_sd"]

    conditions = build_conditions(cfg["true_effects"])
    if args.condition:
        conditions = [c for c in conditions if c.name == args.condition]
        if not conditions:
            raise SystemExit(f"unknown condition {args.condition!r}")

    print("=" * 92)
    print("PHASE 3 -- SIMULATION")
    print("=" * 92)
    print(f"  conditions {len(conditions)}   replicates {reps}   n per replicate {n:,}")
    print(f"  base seed {base_seed}   outcome noise sd {noise_sd}")
    print(f"  proxy noise {tuple(dgp['proxy_noise'])}   "
          f"planted effects {cfg['true_effects']}")

    all_rows: list[dict] = []
    t0 = time.time()
    for cond in conditions:
        c0 = time.time()
        for r in range(reps):
            all_rows.extend(run_replicate(cond, n, base_seed + r, noise_sd))
        print(f"  [{time.time() - c0:5.1f}s] {cond.name}")

    df = pd.DataFrame(all_rows)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    df.to_parquet(RESULTS_DIR / "simulation_results.parquet", index=False)

    # ------------------------------------------------------------- summarise
    summary_rows = []
    for cond in conditions:
        for method in ("naive", "matched"):
            sub = df[(df.condition == cond.name) & (df.method == method)]
            s = summarise(sub["estimate"].to_numpy(), sub["ci_low"].to_numpy(),
                          sub["ci_high"].to_numpy(), cond.true_effect)
            s.update({"condition": cond.name, "method": method,
                      "expectation": cond.expectation})
            if method == "matched":
                s["mean_pct_treated_trimmed"] = float(
                    np.nanmean(sub["pct_treated_trimmed"].to_numpy()))
                s["share_balanced"] = float(
                    np.nanmean(sub["balanced"].to_numpy().astype(float)))
                # Is the interval honestly sized? The spread of the estimates over
                # the mean standard error each kind of SE reports; 1 is calibrated.
                spread = float(np.nanstd(sub["estimate"].to_numpy(), ddof=1))
                s["spread_over_se"] = spread / float(np.nanmean(sub["se"].to_numpy()))
                s["spread_over_naive_pair_se"] = spread / float(
                    np.nanmean(sub["se_naive_pair"].to_numpy()))
            summary_rows.append(s)

    summary = pd.DataFrame(summary_rows)
    summary.to_csv(RESULTS_DIR / "simulation_summary.csv", index=False)

    # ---------------------------------------------------------------- report
    print("\n" + "=" * 92)
    print("RESULTS -- bias, RMSE, and COVERAGE (coverage should be ~0.95)")
    print("=" * 92)
    print(f"  {'condition':<32}{'method':<9}{'truth':>7}{'est':>8}{'bias':>8}"
          f"{'rmse':>8}{'cover':>8}{'FPR':>7}")
    print(f"  {'-' * 32}{'-' * 9}{'-' * 7}{'-' * 8}{'-' * 8}{'-' * 8}{'-' * 8}{'-' * 7}")
    for cond in conditions:
        for method in ("naive", "matched"):
            s = summary[(summary.condition == cond.name) & (summary.method == method)].iloc[0]
            flag = ""
            if method == "matched":
                if s["coverage"] < 0.80:
                    flag = "  <-- intervals lying"
                elif abs(s["bias"]) > 0.15:
                    flag = "  <-- biased"
            print(f"  {cond.name if method == 'naive' else '':<32}{method:<9}"
                  f"{s['true_effect']:>7.2f}{s['mean_estimate']:>8.3f}"
                  f"{s['bias']:>8.3f}{s['rmse']:>8.3f}{s['coverage']:>8.3f}"
                  f"{s['false_positive_rate']:>7.3f}{flag}")
        print()

    elapsed = time.time() - t0
    (RESULTS_DIR / "simulation_run.json").write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "n_per_replicate": n, "replicates_per_condition": reps,
        "base_seed": base_seed, "proxy_noise": dgp["proxy_noise"],
        "true_effects": cfg["true_effects"],
        "conditions": [c.name for c in conditions],
        "total_estimates": int(len(df)),
        "matching_failures": int((df.error != "").sum()),
        "elapsed_seconds": round(elapsed, 1),
    }, indent=2))

    print(f"  {len(df):,} estimates stored, "
          f"{int((df.error != '').sum())} matching failures, {elapsed:.1f}s")
    print(f"  Written to results/simulation_results.parquet and simulation_summary.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
