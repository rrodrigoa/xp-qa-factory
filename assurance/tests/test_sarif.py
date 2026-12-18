from sarif_export import export_sarif

from test_assurance import SHA, build, summary


def test_sarif_uses_tracked_source_and_keeps_observations_as_notes():
    feedback = build(summary(), SHA, "isolated_static_diagnostic")
    finding = feedback["findings"][0]
    report = export_sarif(feedback, {"project/src/a.py"}, 1, "project")
    result = report["runs"][0]["results"][0]
    assert result["level"] == "note"
    assert result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == "project/src/a.py"
    assert result["properties"]["evidence"] == finding["evidence"]
    finding["location"]["line"] += 1
    moved = export_sarif(feedback, {"project/src/a.py"}, 1, "project")
    assert moved["runs"][0]["results"][0]["partialFingerprints"] == result["partialFingerprints"]
    assert export_sarif(feedback, {"src/a.py"}, 1, "project")["runs"][0]["results"] == []
