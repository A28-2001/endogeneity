"""Every number quoted in the README must match the results file it came from.

This exists because a stale number was found exactly once, and the way it
happened will happen again. The DiD chi-squared statistic was quoted from a
manual run at 200 bootstrap resamples; the Dagster asset later re-ran the same
analysis at 500, the statistic moved from 720.38 to 710.77, and the README went
on asserting the old value. Nothing failed. No test caught it. The number was
simply wrong.

Phase 7 turns the README into the deliverable and will quote far more numbers
than it does today, so the drift surface only grows.

Each entry pins one claim to its source of truth. When a result legitimately
changes, this test fails, and the fix is to update BOTH the README and the entry
here -- which is the point: it forces the README to be edited rather than
forgotten.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
README = REPO_ROOT / "README.md"
RESULTS = REPO_ROOT / "results"


def load(name: str) -> dict:
    return json.loads((RESULTS / name).read_text())


def naive_primary() -> dict:
    payload = load("naive_estimate.json")
    return next(e for e in payload["estimates"]
                if e["estimand"] == "winsorized_mean_difference")


def claims() -> list[tuple[str, str]]:
    """(human label, string that must appear literally in the README)."""
    m = load("matched_estimate.json")
    d = load("did_results.json")
    p = load("placebo_test.json")
    s = load("structural_sensitivity.json")
    n = naive_primary()

    return [
        ("naive estimate", f"{n['estimate']:.2f}"),
        ("matched ATT", f"{m['primary']['att']:.2f}"),
        ("pct treated trimmed", f"{m['common_support']['pct_treated_trimmed']:.2f}"),
        ("max SMD after matching", f"{m['balance']['max_abs_smd_after']:.4f}"),
        ("negative control SMD", f"{m['negative_control']['smd_after']:.3f}"),
        ("E-value, point", f"{m['e_values']['e_value_point']:.2f}"),
        ("E-value, CI bound", f"{m['e_values']['e_value_ci_bound']:.2f}"),
        ("placebo estimate", f"{p['placebo']['att']:.2f}"),
        ("DiD pre-trend chi2", f"{d['parallel_trends']['chi2']:.2f}"),
        ("DiD cohort year", str(d["cohort_year"])),
        ("structural range low", f"{s['att_range'][0]:.2f}"),
        ("structural range high", f"{s['att_range'][1]:.2f}"),
    ]


@pytest.mark.parametrize("label,value", claims(), ids=[c[0] for c in claims()])
def test_readme_quotes_the_current_value(label: str, value: str):
    text = README.read_text()
    assert value in text, (
        f"README does not contain {value!r} for '{label}'. Either the analysis "
        f"was re-run and the README is now stale, or this pin is out of date. "
        f"Update both."
    )


def test_readme_does_not_claim_the_did_is_causal():
    """The pre-registered rule fired; the README must not walk that back."""
    d = load("did_results.json")
    assert d["parallel_trends"]["violated"] is True
    assert d["did"]["reported_as_causal"] is False
    text = README.read_text().lower()
    assert "not estimable" in text or "not reported as causal" in text


def test_readme_records_the_placebo_as_qualified_not_clean():
    """The placebo clears its numeric threshold but its interval excludes zero.

    Reporting it as a clean pass would be the single most misleading thing this
    README could do, so the qualification is pinned.
    """
    p = load("placebo_test.json")
    assert p["passed"] is True
    lo, hi = p["placebo"]["ci_low"], p["placebo"]["ci_high"]
    assert not (lo <= 0 <= hi), "placebo CI now contains zero; update the README"
    text = README.read_text().lower()
    assert "qualified" in text


def test_no_orphaned_precision_in_headline_numbers():
    """Guards a specific past mistake: 99.12 lingering after the value became 99.08.

    Every 99.xx in the README must trace to a current result. The allow-list is
    derived from the results files rather than hardcoded, so a legitimate value
    (the sensitivity grid's upper bound happens to be 99.76) passes while a
    superseded one does not.
    """
    m = load("matched_estimate.json")
    s = load("structural_sensitivity.json")

    legitimate = {f"{m['primary']['att']:.2f}"}
    grid = m.get("sensitivity_grid", {}).get("winsorized_range")
    if grid:
        legitimate |= {f"{v:.2f}" for v in grid}
    legitimate |= {f"{v:.2f}" for v in s["att_range"]}
    legitimate |= {f"{spec['att']:.2f}" for spec in s["specifications"]}
    legitimate |= {f"{spec['ci_high']:.1f}" for spec in s["specifications"]}

    text = README.read_text()
    found = set(re.findall(r"\b99\.\d{2}\b", text))
    wrong = found - legitimate
    assert not wrong, (
        f"README contains 99.xx values that match no current result: {wrong}. "
        f"Current legitimate values: {sorted(legitimate)}"
    )
