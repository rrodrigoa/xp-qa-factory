import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from xp_qa_factory.integrity import verify_bundle
from xp_qa_factory.engine import Factory
from xp_qa_factory.observability.catalog import definition
from xp_qa_factory.observability.ci import enforce
from xp_qa_factory.observability.comparison import verify_compatibility
from xp_qa_factory.observability.presentation import evidence_link, write_presentation
from xp_qa_factory.observability.summary import summarize
from test_observability import fixture_report
from ci_observability_fixture import generate


def test_nested_measurements_and_exact_pointers():
    report = fixture_report()
    report["providers"][0]["measurements"]["unregistered"] = {"a.b/c~": [None, "λ", 7]}
    report["providers"][0]["measurements"]["exact"] = 1.123456789
    summary = summarize(report)
    rows = {m["id"]: m for m in summary["providers"][0]["metrics"]}
    item = rows["coverage.unregistered.a.b/c~"]
    assert item["value"] == [None, "λ", 7]
    assert item["definition_available"] is False
    assert "Definition unavailable" in item["meaning"]
    assert item["source"]["report_pointer"].endswith("/unregistered/a.b~1c~0")
    assert "1.123456789" in rows["coverage.exact"]["explanation"]


@pytest.mark.parametrize(
    "provider,key",
    [
        ("bandit", "metrics._totals.SEVERITY.HIGH"),
        ("bandit", "metrics._totals.CONFIDENCE.LOW"),
        ("bandit", "metrics.src/x.py.loc"),
        ("mutmut", "native_outcomes.survived"),
        ("mutmut", "records"),
        ("cosmic-ray", "unresolved"),
        ("tlc", "native_outcome"),
        ("dafny", "proof_claim"),
        ("inventory", "graph"),
        ("architecture", "architecture"),
    ],
)
def test_known_native_fields_have_specific_definitions(provider, key):
    metric = definition(provider, key)
    assert metric.unit != "unregistered"
    assert "Definition unavailable" not in metric.meaning


@pytest.mark.parametrize(
    "name",
    [
        "../escape",
        "/absolute",
        "javascript:alert(1)",
        "//remote/a",
        "a\\b",
        "https://example.test",
        "%2e%2e/escape",
    ],
)
def test_native_links_never_escape_bundle(tmp_path, name):
    assert "<a " not in evidence_link(name, tmp_path)


def test_native_unicode_and_malicious_large_report(tmp_path):
    report = fixture_report()
    original = report["providers"][0]["findings"][0]
    original.update(
        message="λ 東京 </summary><script>alert(1)</script> [x](javascript:bad)",
        native_severity="NATIVE",
        native={"rank": "C", "issue_confidence": "HIGH", "name": "λ"},
    )
    report["providers"][0]["findings"] = [dict(original, line=n) for n in range(1500)]
    write_presentation(tmp_path, report)
    first = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    write_presentation(tmp_path, report)
    assert first == {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "<script>" not in html and "東京" in html
    summary = yaml.safe_load((tmp_path / "summary.yaml").read_text(encoding="utf-8"))
    findings = summary["providers"][0]["findings"]
    assert len(findings) == 1500
    assert findings[1499]["location"].endswith(":1499")
    assert findings[0]["native"] == original["native"]
    assert findings[0]["native_severity"] == "NATIVE"


@pytest.mark.parametrize("bad", [None, {}, {"providers": None}, {"providers": [], "decision": {}}])
def test_malformed_reports_fail_closed(bad):
    with pytest.raises(ValueError):
        summarize(bad)


def test_missing_provider_remains_explicit_unknown():
    report = fixture_report()
    report["providers"] = []
    result = summarize(report)
    assert result["outcome"] == "rejected"
    assert result["blockers"][1]["status"] == "unknown"
    assert result["blockers"][1]["provider"] is None


@pytest.mark.parametrize("scenario", ["accepted", "rejected", "inconclusive"])
def test_ci_live_bundle_enforcement(tmp_path, scenario):
    output = tmp_path / scenario
    generate(output, scenario)
    if scenario == "accepted":
        assert enforce(output / "candidate", output / "baseline")["accepted_by_policy"]
    else:
        with pytest.raises(ValueError, match="failed or is inconclusive"):
            enforce(output / "candidate", output / "baseline")
    verify_bundle(output / "candidate")


@pytest.mark.parametrize("file", ["report.html", "summary.md", "summary.yaml"])
@pytest.mark.parametrize("action", ["modify", "remove"])
def test_presentation_integrity_is_mandatory(tmp_path, file, action):
    generate(tmp_path / "run", "accepted")
    target = tmp_path / "run/candidate" / file
    if action == "modify":
        target.write_text("changed", encoding="utf-8")
    else:
        target.unlink()
    with pytest.raises(ValueError):
        verify_bundle(target.parent)


@pytest.mark.parametrize(
    "change", ["policy", "environment", "dependencies", "evaluator", "scope", "missing", "version"]
)
def test_comparison_compatibility_fails_closed(tmp_path, change):
    generate(tmp_path / "run", "accepted")
    before = yaml.safe_load((tmp_path / "run/baseline/report.yaml").read_text(encoding="utf-8"))
    after = copy.deepcopy(before)
    if change == "policy":
        after["policy_sha256"] = "different"
    if change == "environment":
        after["environment"]["python"] = "other"
    if change == "dependencies":
        after["evaluation_identity"]["dependencies"].append(["other", "1"])
    if change == "evaluator":
        after["evaluation_identity"]["files"]["engine.py"] = "other"
    if change == "scope":
        after["scope"]["sources"] = ["other"]
    if change == "missing":
        after["providers"].pop()
    if change == "version":
        after["providers"][0]["version"] = "other"
    assert verify_compatibility(before, after)["comparable"] is False


def test_comparison_command_produces_real_fixture_artifacts(tmp_path):
    generate(tmp_path / "run", "accepted")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "xp_qa_factory.observability",
            "compare",
            str(tmp_path / "run/baseline"),
            str(tmp_path / "run/candidate"),
            "--output",
            str(tmp_path / "comparison"),
        ],
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr.decode()
    data = yaml.safe_load((tmp_path / "comparison/comparison.yaml").read_text(encoding="utf-8"))
    assert data["compatibility"]["comparable"]
    assert (tmp_path / "comparison/comparison.html").is_file()


@pytest.mark.parametrize(
    "metric",
    [
        "max_classes_per_module",
        "max_top_level_functions_per_module",
        "max_declared_methods_per_class",
        "max_function_source_span",
        "max_internal_fan_out",
        "max_modules_per_directory",
    ],
)
def test_each_structural_gate_accepts_and_rejects_actual_source(tmp_path, metric):
    root = tmp_path / "project"
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src/x.py").write_text(
        "import y\nimport z\nclass A:\n    def one(self):\n        return 1\n    def two(self):\n        return 2\nclass B: pass\ndef f():\n    return 1\ndef g():\n    return 2\n"
    )
    for module in ("y", "z"):
        (root / f"src/{module}.py").write_text("value = 1\n")
    policy = {
        "schema": 1,
        "sources": ["src"],
        "providers": ["inventory", "architecture"],
        "required": ["inventory", "architecture"],
    }
    path = tmp_path / "policy.yaml"
    path.write_text(yaml.safe_dump(policy))
    observation = Factory().analyze(root, path, tmp_path / "observe")
    measured = next(p for p in observation["providers"] if p["provider"] == "architecture")[
        "measurements"
    ][metric]
    assert measured > 0
    for label, threshold in [("good", measured), ("bad", measured - 1)]:
        policy["metric_gates"] = [
            {"provider": "architecture", "metric": metric, "op": "le", "value": threshold}
        ]
        path.write_text(yaml.safe_dump(policy))
        report = Factory().analyze(root, path, tmp_path / label)
        gate = next(g for g in report["decision"]["gates"] if g["name"] == "architecture." + metric)
        assert gate["observed"] == measured
        assert gate["status"] == ("pass" if label == "good" else "fail")
