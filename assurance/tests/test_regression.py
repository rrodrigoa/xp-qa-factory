from copy import deepcopy

from compare_runs import regression
from pr_progress import publish_check
from test_assurance import SHA, build, summary


def test_source_identity_survives_move_rename_and_format(tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    path = source / "a.py"
    path.write_text("def x():\n    if True:\n        return unknown(1, 2)\n")
    report = summary()
    finding = build(report, SHA, "isolated_static_diagnostic", tmp_path)["findings"][0]
    path.rename(source / "renamed.py")
    (source / "renamed.py").write_text("\n\ndef x():\n    return unknown( 1,\n        2 )\n")
    item = report["providers"][0]["findings"][0]
    item.update(location="src/renamed.py:5", explanation="Reworded", native={"missing_line": 5})
    moved = build(report, SHA, "isolated_static_diagnostic", tmp_path)["findings"][0]
    assert finding["id"] == moved["id"]
    (source / "renamed.py").write_text("\n\ndef x():\n    return unknown( 1,\n        3 )\n")
    changed = build(report, SHA, "isolated_static_diagnostic", tmp_path)["findings"][0]
    assert finding["id"] != changed["id"]


def test_regression_uses_finding_counts_metric_direction_and_complete_evidence(tmp_path):
    old = build(summary(), SHA, "isolated_static_diagnostic")
    report = {"policy_sha256": "a", "environment": {}, "factory_version": "1",
              "source_manifest_sha256": "b", "scope": {"sources": ["src"], "tests": []},
              "providers": [{"provider": "coverage", "status": "findings", "version": "1",
                             "tool": "coverage", "measurements": {"line": {"percent": 50}}}]}
    policy = {"thresholds": {"line": 95}}
    output = tmp_path / "comparison.yaml"
    assert regression(old, old, report, report, policy, output)["status"] == "clear"
    new = deepcopy(old)
    new["findings"].extend(deepcopy(new["findings"]))
    worse = deepcopy(report)
    worse["providers"][0]["measurements"]["line"]["percent"] = 49
    result = regression(old, new, report, worse, policy, output)
    assert result["status"] == "regression"
    assert list(result["new_findings"].values()) == [1]
    assert result["degraded_metrics"][0]["metric"] == "coverage.line"
    worse["providers"][0]["status"] = "timeout"
    assert regression(old, new, report, worse, policy, output)["status"] == "inconclusive"


def test_check_annotations_are_batched_and_use_finding_ids():
    class Checks:
        calls = []

        def request(self, path, payload, method=None):
            self.calls.append((path, payload, method))
            return {"id": 1}

    api = Checks()
    feedback = build(summary(), SHA, "isolated_static_diagnostic")
    feedback["findings"] *= 51
    feedback["enforcement"] = "fail"
    publish_check(api, feedback, SHA, "https://github.com/x/y/actions/runs/1", "1:1")
    assert [len(p["output"]["annotations"]) for _, p, _ in api.calls[1:3]] == [50, 1]
    assert feedback["findings"][0]["id"] in api.calls[1][1]["output"]["annotations"][0]["message"]
    assert api.calls[-1][1]["conclusion"] == "failure"
