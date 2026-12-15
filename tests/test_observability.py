from pathlib import Path
import copy
import json

import pytest
import yaml

from xp_qa_factory.observability.summary import summarize
from xp_qa_factory.observability.presentation import write_presentation, evidence_link
from xp_qa_factory.observability.comparison import comparison_report, write_comparison
from xp_qa_factory.observability.design import observe_design
from xp_qa_factory.integrity import verify_bundle
from xp_qa_factory.engine import Factory


def fixture_report():
    return {
        "schema": "xp-qa-factory/report/v1",
        "source_manifest_sha256": "source",
        "policy_sha256": "policy",
        "decision": {
            "status": "rejected",
            "gates": [
                {
                    "name": "coverage.line",
                    "status": "fail",
                    "reason": "Observed 50; required >= 95",
                    "observed": 50,
                    "required": 95,
                },
                {
                    "name": "cosmic-ray.mutation_score",
                    "status": "unknown",
                    "reason": "Observed None; required ge 90",
                    "observed": None,
                    "required": 90,
                },
            ],
        },
        "providers": [
            {
                "provider": "coverage",
                "tool": "Coverage.py",
                "version": "fixture",
                "status": "findings",
                "establishes": "Observed execution",
                "limitations": "single process",
                "measurements": {"line": {"covered": 1, "total": 2, "percent": 50}},
                "findings": [
                    {
                        "message": "Coverage.py reports an unexecuted statement",
                        "file": "<script>alert(1)</script>",
                        "line": 2,
                        "native_rule": None,
                        "evidence_path": "coverage.json",
                        "pointer": "/files/a/missing_lines/0",
                        "native": {"missing_line": 2},
                    }
                ],
            },
            {
                "provider": "cosmic-ray",
                "tool": "Cosmic Ray",
                "status": "timeout",
                "detail": "budget expired",
                "measurements": {},
                "findings": [],
            },
        ],
    }


def test_summary_explains_missing_coverage_and_unknown_mutation():
    r = fixture_report()
    before = copy.deepcopy(r)
    s = summarize(r)
    assert r == before
    assert s["gate_counts"] == {"fail": 1, "unknown": 1}
    m = s["providers"][0]["metrics"][0]
    assert "1 of 2" in m["explanation"] and "1 not observed" in m["explanation"]
    assert s["providers"][1]["metrics"][0]["value"] is None
    assert "budget expired" in s["providers"][1]["explanation"]
    assert s["providers"][0]["findings"][0]["native"]["missing_line"] == 2


def test_html_escaping_and_determinism(tmp_path):
    write_presentation(tmp_path, fixture_report())
    html = (tmp_path / "report.html").read_text()
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html
    assert "Content-Security-Policy" in html and "01 / Decision" in html
    snapshot = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    write_presentation(tmp_path, fixture_report())
    assert snapshot == {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    assert yaml.safe_load((tmp_path / "summary.yaml").read_text())["outcome"] == "rejected"
    assert "<a " not in evidence_link("../outside", tmp_path)


def test_design_is_measurement_not_classification():
    data = {
        "modules": {
            "a": {
                "file": "src/pkg/a.py",
                "classes": [
                    {
                        "name": "A",
                        "line": 1,
                        "methods": {},
                        "shared_receiver_attribute_components": [],
                    }
                ],
                "functions": [{"name": "f", "line": 4, "end_line": 10}],
                "top_level_functions": 1,
            }
        },
        "degrees": {"a": {"out": 2}},
    }
    d = observe_design(data)
    assert (
        d["max_classes_per_module"] == 1
        and d["max_function_source_span"] == 7
        and d["max_internal_fan_out"] == 2
    )
    assert "not native design verdict" in d["design_details"]["origin"]


def test_comparison_refuses_incompatible_delta(tmp_path):
    a = fixture_report()
    b = copy.deepcopy(a)
    b["providers"][0]["measurements"]["line"] = {"covered": 2, "total": 2, "percent": 100}
    report = comparison_report(a, b)
    metric = next(m for m in report["metrics"] if m["metric"] == "coverage.line")
    assert metric["delta"] is None and metric["after_ratio"]["total"] == 2
    result = comparison_report(
        a, b, verified_comparison={"providers": [{"provider": "coverage", "comparable": True}]}
    )
    assert next(m for m in result["metrics"] if m["metric"] == "coverage.line")["delta"] == 50
    write_comparison(tmp_path, result)
    assert (tmp_path / "comparison.html").is_file()


def test_live_reports_and_integrity(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "x.py").write_text("class A: pass\nclass B: pass\n")
    policy = tmp_path / "policy.yaml"
    policy.write_text(
        "schema: 1\nsources: [src]\nproviders: [inventory, architecture]\nrequired: [inventory, architecture]\nmetric_gates:\n  - {provider: architecture, metric: max_classes_per_module, op: le, value: 1}\n"
    )
    output = tmp_path / "audit"
    report = Factory().analyze(root, policy, output)
    assert report["decision"]["status"] == "rejected"
    assert (
        next(
            g
            for g in report["decision"]["gates"]
            if g["name"] == "architecture.max_classes_per_module"
        )["observed"]
        == 2
    )
    verify_bundle(output)
    manifest = json.loads((output / "bundle-manifest.json").read_text())
    assert {"summary.yaml", "summary.md", "report.html"} <= manifest["files"].keys()
    (output / "report.html").write_text("altered")
    with pytest.raises(ValueError, match="hash mismatch"):
        verify_bundle(output)
