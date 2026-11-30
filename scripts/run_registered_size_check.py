"""Re-run the simulation at the registered size, beside the size that was published.

configs/simulation.yaml was registered in cb281cf with n_users_per_replicate: 5000. The
value became 2000 in 436b086, sixteen minutes later, and the change was not logged until
2026-11-30 (PREREGISTRATION section 14). Every published simulation table uses 2,000.
This runs the same ten conditions, seeds and estimator at both sizes and writes one row
per condition and size, so what the change did is on record.

Usage
-----
    python scripts/run_registered_size_check.py      # ~40 s
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from endogeneity.metrics import summarise  # noqa: E402
from endogeneity.simulate import build_conditions  # noqa: E402
from run_simulation import RESULTS_DIR, SIM_CONFIG, run_replicate  # noqa: E402

REGISTERED_N = 5000


def main() -> int:
    cfg = yaml.safe_load(SIM_CONFIG.read_text())
    dgp = cfg["dgp"]
    rows = []
    for n in (dgp["n_users_per_replicate"], REGISTERED_N):
        for condition in build_conditions(cfg["true_effects"]):
            runs = pd.DataFrame([
                row for r in range(dgp["replicates_per_condition"])
                for row in run_replicate(condition, n, dgp["base_seed"] + r, dgp["outcome_noise_sd"])
                if row["method"] == "matched"
            ])
            scored = summarise(runs["estimate"].to_numpy(), runs["ci_low"].to_numpy(),
                               runs["ci_high"].to_numpy(), condition.true_effect)
            rows.append({
                "condition": condition.name, "n_users": n, "replicates": len(runs),
                "true_effect": condition.true_effect, "bias": scored["bias"],
                "coverage": scored["coverage"],
                "share_balanced": float(np.nanmean(runs["balanced"].astype(float))),
            })
    table = pd.DataFrame(rows).sort_values(["condition", "n_users"]).reset_index(drop=True)
    table.to_csv(RESULTS_DIR / "simulation_registered_size.csv", index=False)
    print(table.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
