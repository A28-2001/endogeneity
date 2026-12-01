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

import ast
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from endogeneity.propensity import SOLVED_WITHIN

REPO_ROOT = Path(__file__).resolve().parents[1]
README = REPO_ROOT / "README.md"
LIMITATIONS = REPO_ROOT / "LIMITATIONS.md"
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
        ("bootstrap CI low", f"{m['primary']['ci_low_bootstrap']:.2f}"),
        ("bootstrap CI high", f"{m['primary']['ci_high_bootstrap']:.2f}"),
        ("cluster-robust CI low", f"{m['primary']['ci_low_cluster_robust']:.2f}"),
        ("cluster-robust CI high", f"{m['primary']['ci_high_cluster_robust']:.2f}"),
        ("pct treated trimmed", f"{m['common_support']['pct_treated_trimmed']:.2f}"),
        ("max SMD after matching", f"{m['balance']['max_abs_smd_after']:.4f}"),
        ("negative control SMD", f"{m['negative_control']['smd_after']:.3f}"),
        ("E-value, point", f"{m['e_values']['e_value_point']:.2f}"),
        ("E-value, CI bound", f"{m['e_values']['e_value_ci_bound']:.2f}"),
        ("placebo estimate", f"{p['placebo']['att']:.2f}"),
        ("placebo verdict", p["verdict"]),
        ("DiD pre-trend chi2", f"{d['parallel_trends']['chi2']:.2f}"),
        ("DiD cohort year", str(d["cohort_year"])),
        ("structural range low", f"{s['att_range'][0]:.2f}"),
        ("structural range high", f"{s['att_range'][1]:.2f}"),
        ("share removed by matching", f"{m['naive_comparison']['pct_removed_by_matching']:.1f}"),
    ]


def limitations_claims() -> list[tuple[str, str]]:
    """The numbers LIMITATIONS.md leans on; it drifted unpinned until 2026-11-26."""
    m = load("matched_estimate.json")
    p = load("placebo_test.json")
    return [
        ("matched ATT", f"{m['primary']['att']:.2f}"),
        ("bootstrap CI low", f"{m['primary']['ci_low_bootstrap']:.2f}"),
        ("cluster-robust CI low", f"{m['primary']['ci_low_cluster_robust']:.2f}"),
        ("negative control SMD", f"{m['negative_control']['smd_after']:.3f}"),
        ("E-value, point", f"{m['e_values']['e_value_point']:.2f}"),
        ("placebo estimate", f"{p['placebo']['att']:.2f}"),
        ("placebo verdict", p["verdict"]),
    ]


@pytest.mark.parametrize("label,value", limitations_claims(),
                         ids=[c[0] for c in limitations_claims()])
def test_limitations_quotes_the_current_value(label: str, value: str):
    assert value in LIMITATIONS.read_text(), (
        f"LIMITATIONS.md does not contain {value!r} for '{label}'. Update both.")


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


def test_placebo_is_not_reported_as_a_pass_or_as_pre_registered():
    """The placebo clears a 15% tolerance, but its interval excludes zero and the
    tolerance was never pre-registered.

    Until 2026-11-26 the README called it a "qualified pass" and LIMITATIONS
    called the bar "fixed in advance". Both overstated it, so both are pinned.
    """
    p = load("placebo_test.json")
    assert p["tolerance_preregistered"] is False
    assert "placebo" not in (REPO_ROOT / "PREREGISTRATION.md").read_text().split("## 14.")[0].lower()
    lo, hi = p["placebo"]["ci_low"], p["placebo"]["ci_high"]
    if p["verdict"] != "PASS":
        assert "qualified pass" not in README.read_text().lower()
        assert "not pre-registered" in LIMITATIONS.read_text()
    if not (lo <= 0 <= hi):
        assert p["verdict"] != "PASS"


def test_dashboard_verdicts_are_computed_from_results():
    """The export used to type verdicts in by hand; a flipped result would not
    have flipped the dashboard. Now each verdict must follow from the JSON."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "export_dashboard_data", REPO_ROOT / "scripts" / "export_dashboard_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    diag = mod.page_diagnostics().set_index("diagnostic")["verdict"]
    m, p, d = load("matched_estimate.json"), load("placebo_test.json"), load("did_results.json")
    assert diag["Covariate balance"] == ("PASS" if m["balance"]["balanced"] else "FAIL")
    assert diag["Negative control"] == ("PASS" if m["negative_control"]["balanced"] else "FAIL")
    assert diag["Placebo test"] == p["verdict"]
    assert diag["Parallel trends"] == ("FAIL" if d["parallel_trends"]["violated"] else "PASS")


def test_no_orphaned_precision_in_headline_numbers():
    """Guards a specific past mistake: 99.12 lingering after the value became 99.08.

    The estimate and everything near it live between 90 and 100, so every number of
    that shape in the README must trace to a current result. The allow-list is
    derived from the results files rather than hardcoded, so a legitimate value
    passes while a superseded one does not.
    """
    m, s, sc = (load(n) for n in ("matched_estimate.json", "structural_sensitivity.json", "solver_check.json"))
    grid = pd.read_csv(RESULTS / "sensitivity_grid.csv")
    winsorized = grid[grid.outcome == "winsorized"]

    values = [m["primary"][k] for k in ("att", "ci_low_bootstrap", "ci_high_bootstrap", "bootstrap_mean",
                                        "ci_low_cluster_robust", "ci_high_cluster_robust")]
    values += [*winsorized.att, winsorized.att.median(), *s["att_range"]]
    values += [spec["att"] for spec in s["specifications"]] + [r["att"] for r in sc["fits"]]
    legitimate = {f"{v:.2f}" for v in values}
    # Superseded values that the README quotes deliberately, as history, in its two
    # "Corrections" sections. Listed by hand so that adding one is a visible decision.
    historical = {"99.08", "99.09", "97.41", "93.76", "92.49"}

    results, corrections = README.read_text().split("## Corrections (2026-11-26 audit)")
    shape = r"(?<![\d.])9\d\.\d{2}(?![\d%])"
    wrong = set(re.findall(shape, results)) - legitimate
    assert not wrong, f"README quotes {wrong}, which match no current result"
    wrong = set(re.findall(shape, corrections)) - legitimate - historical
    assert not wrong, f"the corrections sections quote {wrong}, neither current nor listed as history"


def test_ninety_second_story_quotes_current_figures():
    """docs/90_SECOND_STORY.md says its exact figures are pinned. These are they."""
    story = (REPO_ROOT / "docs" / "90_SECOND_STORY.md").read_text()
    m, d = load("matched_estimate.json"), load("did_results.json")
    assert f"{m['primary']['att']:.2f}" in story
    assert f"{d['parallel_trends']['chi2']:.2f}" in story


def test_no_em_dashes_in_published_prose():
    """House style for this portfolio. PREREGISTRATION.md is exempt: its registered
    text is frozen, and editing it would break the point of registering it."""
    for name in ("README.md", "LIMITATIONS.md", "docs/90_SECOND_STORY.md", "LICENSE"):
        assert "—" not in (REPO_ROOT / name).read_text(), name


def test_every_figure_is_shown_in_the_readme():
    """Until 2026-12-01 the three real-data figures were drawn and never shown."""
    shown = re.findall(r"!\[[^\]]+\]\((results/figures/[^)]+)\)", README.read_text())
    drawn = [str(p.relative_to(REPO_ROOT)) for p in (REPO_ROOT / "results" / "figures").glob("*.png")]
    assert sorted(shown) == sorted(drawn)


def test_simulation_size_deviation_is_recorded_and_current():
    """Registered at 5,000 users per replicate, run at 2,000, unlogged until 2026-11-30."""
    both = pd.read_csv(REPO_ROOT / "results" / "simulation_registered_size.csv").set_index(
        ["condition", "n_users"])
    published = pd.read_csv(REPO_ROOT / "results" / "simulation_summary.csv")
    published = published[published.method == "matched"].set_index("condition")
    for condition, row in published.iterrows():
        assert both.loc[(condition, 2000), "coverage"] == pytest.approx(row["coverage"]), condition
        assert both.loc[(condition, 2000), "bias"] == pytest.approx(row["bias"]), condition
    for name in ("observed_confounding_only", "noisy_confounder_proxies", "hidden_confounding_moderate"):
        value = f"{both.loc[(name, 5000), 'coverage']:.3f}"
        for path in (README, LIMITATIONS, REPO_ROOT / "PREREGISTRATION.md"):
            assert value in path.read_text(), f"{path.name} does not state {value} for {name} at 5,000"


def test_event_study_is_not_counted_as_evidence_about_the_matched_sample():
    """It compares the arms before matching (endogeneity/did.py never matches)."""
    for path in (README, LIMITATIONS):
        assert "three separate diagnostics" not in path.read_text().lower(), path.name
        assert "unmatched arms" in path.read_text(), path.name


def test_registered_uncapped_estimate_is_reported():
    grid = pd.read_csv(REPO_ROOT / "results" / "sensitivity_grid.csv")
    row = grid[(grid.outcome == "raw") & (grid.caliper == 0.2) & (grid.ratio == 1)
               & grid["replace"] & (grid.ps_model == "logistic")]
    assert len(row) == 1
    for path in (README, LIMITATIONS):
        assert f"{row.att.item():.2f}" in path.read_text(), path.name


def test_readme_stack_lists_only_tools_the_code_uses():
    """Until 2026-11-30 the stack named causalml and statsmodels, which no code imports."""
    modules = {"DuckDB": "duckdb", "Polars": "polars", "Dagster": "dagster", "NumPy": "numpy",
               "pandas": "pandas", "scikit-learn": "sklearn", "SciPy": "scipy",
               "Matplotlib": "matplotlib"}
    code = "\n".join(p.read_text() for folder in ("endogeneity", "scripts", "dagster_defs")
                     for p in sorted((REPO_ROOT / folder).rglob("*.py")))
    imported = set(re.findall(r"^\s*(?:import|from)\s+([A-Za-z_0-9]+)", code, re.M))
    stack = README.read_text().split("### Stack")[1].split("All pinned")[0]
    named = [item.strip() for item in stack.replace("\n", " ").split("·") if item.strip()]
    for item in named:
        if item.startswith("Python "):
            continue
        if item.startswith("dbt-core"):
            assert (REPO_ROOT / "dbt_project" / "dbt_project.yml").exists()
            continue
        tool = item.split(" ")[0]
        assert modules.get(tool) in imported, f"README names {tool}, but no code imports it"
    assert not {"causalml", "statsmodels"} & imported, "now used: put it back on the README stack"


def test_the_covariate_that_misses_balance_is_named_everywhere():
    """Until 2026-11-30 an unsolved propensity model made all seven pass."""
    # read, not imported: importing the pipeline needs a built dbt project
    pipeline = ast.parse((REPO_ROOT / "dagster_defs" / "checks.py").read_text())
    named = {n.targets[0].id: ast.literal_eval(n.value) for n in pipeline.body
             if isinstance(n, ast.Assign) and n.targets[0].id in ("COVARIATES_ABOVE_LIMIT", "NARROW_MISS")}
    m = load("matched_estimate.json")
    above = {r["covariate"] for r in m["balance"]["rows"] if abs(r["smd_after"]) >= 0.1}
    assert above == named["COVARIATES_ABOVE_LIMIT"] and not m["balance"]["balanced"]
    assert 0.1 <= m["balance"]["max_abs_smd_after"] < named["NARROW_MISS"]
    for path in (README, LIMITATIONS, REPO_ROOT / "PREREGISTRATION.md"):
        text = path.read_text()
        for name in above:
            assert name in text, f"{path.name} does not name {name}"
        assert f"{m['balance']['max_abs_smd_after']:.4f}" in text, path.name
    for path in (README, LIMITATIONS, REPO_ROOT / "docs" / "90_SECOND_STORY.md"):
        text = " ".join(path.read_text().lower().split())
        for gone in ("every covariate is balanced", "all seven matched covariates pass",
                     "the standard diagnostics pass", "balance checks all passed",
                     "balanced below 0.1 after matching"):
            assert gone not in text, f"{path.name} still says {gone!r}"


def test_registered_secondaries_are_reported_and_current():
    s = load("registered_secondaries.json")
    by_name = {r["estimand"]: r for r in s["estimates"]}
    m = load("matched_estimate.json")
    assert s["primary_att"] == m["primary"]["att"] and s["n_pairs"] == m["primary"]["n_treated_matched"]
    ratio, median = by_name["ratio_of_means"], by_name["median_difference"]
    readme = README.read_text()
    for value in (f"{by_name['raw_mean_difference']['estimate']:.2f}", f"**{ratio['estimate']:.2f}** "
                  f"[{ratio['ci_low']:.2f}, {ratio['ci_high']:.2f}]",
                  f"**{median['estimate']:g}** [{median['ci_low']:g}, {median['ci_high']:g}]"):
        assert value in readme, value
    assert f"({median['treated_value']:g} against {median['control_value']:g})" in LIMITATIONS.read_text()


def test_solver_check_belongs_to_the_published_estimate_and_supports_the_text():
    sc, m = load("solver_check.json"), load("matched_estimate.json")
    used = sc["fits"][0]
    assert used["fit"].startswith("Newton (the study")
    assert used["att"] == pytest.approx(m["primary"]["att"], abs=1e-9)
    solved = [r for r in sc["fits"][1:] if r["above_minimum"] < SOLVED_WITHIN]
    assert len(solved) >= 5 and not any(r["balanced"] for r in solved)
    span = f"{min(r['att'] for r in solved):.2f} to {max(r['att'] for r in solved):.2f}"
    for path in (README, LIMITATIONS, REPO_ROOT / "PREREGISTRATION.md"):
        text = " ".join(path.read_text().split())
        assert span in text and f"{len(solved)} other" in text, f"{path.name} does not say {len(solved)} other, {span}"
    old = next(r for r in sc["fits"] if "until 2026-11-30" in r["fit"])
    assert f"{old['att']:.2f}" == "99.09" and old["balanced"] and old["above_minimum"] > 0.2
    # the cause: scaling alone does not help, not centring is what hurts
    by_name = {r["fit"]: r["above_minimum"] for r in sc["fits"]}
    assert by_name["lbfgs, columns scaled but not centred"] > 0.2
    assert by_name["lbfgs, columns centred but not scaled"] < SOLVED_WITHIN


def test_standard_error_ratios_are_current():
    """LIMITATIONS section 12 quoted ratios the replicates did not give until 2026-11-30."""
    s = pd.read_csv(RESULTS / "simulation_summary.csv")
    s = s[s.method == "matched"]
    text = LIMITATIONS.read_text()
    for column in ("spread_over_se", "spread_over_naive_pair_se"):
        for value in (s[column].min(), s[column].max()):
            assert f"{value:.2f}" in text, (column, value)
