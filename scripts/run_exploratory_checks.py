"""Two exploratory simulation checks, added 2026-11-26 after an audit of the README.

NOT part of the pre-registered simulation (PREREGISTRATION section 10). Nothing
here changes a registered result; section 14 records why each check exists.
Each one tests a sentence the README used to make.

Check 1: the noisy-proxy SIGNATURE
    The README claimed the noisy_confounder_proxies condition "predicted" the
    real negative control because a bias of 0.241 sat next to an SMD of 0.234.
    Those are different quantities on different scales, so the closeness was a
    coincidence. The comparison that IS like for like: after matching on noisy
    proxies, do the proxies pass balance while the true confounder (which the
    simulation knows) stays imbalanced? That is the pattern the real data shows
    (six of seven matched covariates pass and one just misses, while an
    unmatched pre-period variable fails by more).

Check 2: when a wrong propensity model DOES cost you
    The registered DGP has a single confounder. With one confounder, any score
    that rises with it is a balancing score, so a misspecified logistic model
    barely matters, which is what the nonlinear_assignment condition found.
    This check uses two confounders whose INTERACTION drives adoption (think
    long tenure AND high activity). A main-effects logistic model cannot see an
    interaction; a gradient-boosted model can. If the README's "model choice is
    misallocated effort" generalised, the two would perform alike here.

Usage
-----
    python scripts/run_exploratory_checks.py            # 300 replicates each
    python scripts/run_exploratory_checks.py --reps 100
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from endogeneity.metrics import summarise  # noqa: E402
from endogeneity.propensity import match_att, naive_att, standardised_mean_differences  # noqa: E402
from endogeneity.simulate import build_conditions, simulate  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = REPO_ROOT / "results"
TRUE_EFFECT = 0.30


def signature_check(reps: int, n: int, base_seed: int) -> dict:
    conds = {c.name: c for c in build_conditions()}
    out = {}
    for name in ("observed_confounding_only", "noisy_confounder_proxies"):
        cond = conds[name]
        proxy_max, conf_smd, balanced, est, lo, hi = [], [], [], [], [], []
        for r in range(reps):
            d = simulate(cond, n=n, seed=base_seed + r)
            m = match_att(d.x, d.treat, d.outcome, ["x1", "x2", "x3"])
            proxy_max.append(m.max_abs_smd_after)
            balanced.append(m.balanced)
            conf_smd.append(standardised_mean_differences(
                d.engagement[:, None], d.treat, ["e"], weights=m.weights)["e"])
            est.append(m.att); lo.append(m.ci_low); hi.append(m.ci_high)
        s = summarise(np.array(est), np.array(lo), np.array(hi), cond.true_effect)
        conf = np.array(conf_smd)
        out[name] = {
            "share_proxies_balanced": float(np.mean(balanced)),
            "mean_max_abs_smd_proxies": float(np.mean(proxy_max)),
            "mean_smd_true_confounder": float(conf.mean()),
            "share_true_confounder_above_0_1": float(np.mean(np.abs(conf) > 0.1)),
            "bias": s["bias"], "coverage": s["coverage"],
        }
    return out


def interaction_dgp(rng: np.random.Generator, n: int):
    """Two confounders; adoption depends on their PRODUCT, outcome on both."""
    e1, e2 = rng.normal(size=n), rng.normal(size=n)
    x = np.column_stack([e1 + rng.normal(0, 0.25, n),       # measured, lightly noisy
                         e2 + rng.normal(0, 0.25, n),
                         rng.normal(size=n)])               # irrelevant covariate
    treat = (rng.random(n) < 1 / (1 + np.exp(-1.5 * e1 * e2))).astype(int)
    y = e1 * e2 + 0.5 * e1 + 0.5 * e2 + TRUE_EFFECT * treat + rng.normal(size=n)
    return x, treat, y, e1 * e2


def interaction_check(reps: int, n: int, base_seed: int) -> dict:
    res = {k: {"est": [], "lo": [], "hi": [], "balanced": [], "inter_smd": []}
           for k in ("naive", "logistic", "gbm")}
    for r in range(reps):
        rng = np.random.default_rng(base_seed + 10_000 + r)
        x, t, y, inter = interaction_dgp(rng, n)
        att, _, lo, hi = naive_att(y, t)
        res["naive"]["est"].append(att); res["naive"]["lo"].append(lo); res["naive"]["hi"].append(hi)
        for model in ("logistic", "gbm"):
            m = match_att(x, t, y, ["x1", "x2", "x3"], ps_model=model)
            res[model]["est"].append(m.att); res[model]["lo"].append(m.ci_low)
            res[model]["hi"].append(m.ci_high); res[model]["balanced"].append(m.balanced)
            res[model]["inter_smd"].append(standardised_mean_differences(
                inter[:, None], t, ["e1e2"], weights=m.weights)["e1e2"])
    out = {}
    for k, v in res.items():
        s = summarise(np.array(v["est"]), np.array(v["lo"]), np.array(v["hi"]), TRUE_EFFECT)
        row = {"mean_estimate": s["mean_estimate"], "bias": s["bias"], "coverage": s["coverage"]}
        if v["balanced"]:
            row["share_balance_table_passes"] = float(np.mean(v["balanced"]))
            row["mean_smd_interaction_after"] = float(np.mean(v["inter_smd"]))
        out[k] = row
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reps", type=int, default=300)
    args = ap.parse_args()
    dgp = yaml.safe_load((REPO_ROOT / "configs" / "simulation.yaml").read_text())["dgp"]
    n, base_seed = dgp["n_users_per_replicate"], dgp["base_seed"]

    t0 = time.time()
    sig = signature_check(args.reps, n, base_seed)
    inter = interaction_check(args.reps, n, base_seed)

    print("=" * 78)
    print(f"EXPLORATORY CHECKS  ({args.reps} replicates each, n={n})  [{time.time() - t0:.0f}s]")
    print("=" * 78)
    print("\n  1. Noisy-proxy signature: proxies pass balance, true confounder does not?")
    for name, r in sig.items():
        print(f"     {name:<28} proxies balanced {r['share_proxies_balanced']:>5.1%}   "
              f"true-confounder SMD {r['mean_smd_true_confounder']:.3f} "
              f"(>0.1 in {r['share_true_confounder_above_0_1']:.0%})   "
              f"bias {r['bias']:.3f}  coverage {r['coverage']:.3f}")
    print("\n  2. Interaction-driven adoption: main-effects logistic vs gradient boosting")
    for k, r in inter.items():
        extra = ""
        if "share_balance_table_passes" in r:
            extra = (f"   balance table passes {r['share_balance_table_passes']:>5.1%}"
                     f"   interaction SMD {r['mean_smd_interaction_after']:.3f}")
        print(f"     {k:<9} estimate {r['mean_estimate']:.3f}  bias {r['bias']:+.3f}  "
              f"coverage {r['coverage']:.3f}{extra}")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "exploratory_checks.json").write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "exploratory, added 2026-11-26; not pre-registered (see PREREGISTRATION s14)",
        "replicates": args.reps, "n_per_replicate": n, "true_effect": TRUE_EFFECT,
        "noisy_proxy_signature": sig,
        "interaction_selection": inter,
    }, indent=2))
    print("\n  Written to results/exploratory_checks.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
