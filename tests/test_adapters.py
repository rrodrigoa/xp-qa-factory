import json
import sys

import pytest

from xp_qa_factory import Factory
from xp_qa_factory.model import Context
from xp_qa_factory.providers.native import diagnostics, sarif_findings
from xp_qa_factory.runner import Runner


@pytest.mark.parametrize(
    "tool,data,rule,severity,line",
    [
        (
            "ruff",
            [
                {
                    "code": "F401",
                    "message": "unused import",
                    "filename": "file.py",
                    "location": {"row": 2, "column": 3},
                    "fix": {"message": "Remove import"},
                }
            ],
            "F401",
            None,
            2,
        ),
        (
            "pyright",
            {
                "generalDiagnostics": [
                    {
                        "rule": "reportArgumentType",
                        "message": "Wrong argument type",
                        "file": "file.py",
                        "severity": "error",
                        "range": {"start": {"line": 4, "character": 1}},
                    }
                ],
                "summary": {"errorCount": 1},
            },
            "reportArgumentType",
            "error",
            5,
        ),
        (
            "bandit",
            {
                "results": [
                    {
                        "test_id": "B101",
                        "issue_text": "Use of assert",
                        "filename": "file.py",
                        "line_number": 7,
                        "col_offset": 0,
                        "issue_severity": "LOW",
                        "issue_confidence": "HIGH",
                    }
                ],
                "metrics": {},
                "errors": [],
            },
            "B101",
            "LOW",
            7,
        ),
        (
            "radon",
            {
                "file.py": [
                    {"name": "run", "complexity": 12, "rank": "C", "lineno": 1, "col_offset": 0}
                ]
            },
            None,
            None,
            1,
        ),
    ],
)
def test_native_record_preserved(tmp_path, tool, data, rule, severity, line):
    findings, metrics = diagnostics(tool, data, "raw.json", tmp_path)
    assert len(findings) == 1
    assert findings[0].native_rule == rule
    assert findings[0].native_severity == severity
    assert findings[0].line == line
    assert findings[0].native
    assert metrics is not None


def test_native_bad_schema(tmp_path):
    with pytest.raises(ValueError):
        diagnostics("ruff", {}, "r.json", tmp_path)
    with pytest.raises(ValueError):
        sarif_findings({"version": "1"}, "r.json")


def test_sarif_native_fields():
    record = {
        "ruleId": "example/rule",
        "message": {"text": "native message"},
        "level": "warning",
        "locations": [
            {"physicalLocation": {"artifactLocation": {"uri": "f.py"}, "region": {"startLine": 9}}}
        ],
    }
    findings = sarif_findings({"version": "2.1.0", "runs": [{"results": [record]}]}, "native.json")
    assert findings[0].native == record
    assert findings[0].line == 9
    assert findings[0].native_rule == "example/rule"


def external(argv, **overrides):
    return {
        "name": "example",
        "tool": "fixture",
        "argv": [sys.executable, "-c", argv],
        "version_argv": [sys.executable, "--version"],
        "format": "json",
        "establishes": "Fixture execution",
        "limitations": "Not proof",
        **overrides,
    }


def test_external_real_execution(project):
    root, policy, output = project
    spec = external("import json; print(json.dumps({'native': 42}))")
    report = Factory().analyze(
        root, policy(providers=["example"], required=["example"], external=[spec]), output
    )
    assert report["providers"][0]["measurements"]["native_json"] == {"native": 42}
    assert report["decision"]["status"] == "accepted_by_policy"


def test_external_invalid_and_missing(project):
    root, policy, output = project
    spec = external("print('invalid json')")
    report = Factory().analyze(
        root, policy(providers=["example"], required=["example"], external=[spec]), output
    )
    assert report["decision"]["status"] == "inconclusive"
    assert report["providers"][0]["status"] == "error"


def test_external_missing_command(project):
    root, policy, output = project
    spec = external("pass", version_argv=["xpqa-command-that-does-not-exist"])
    report = Factory().analyze(
        root, policy(providers=["example"], required=["example"], external=[spec]), output
    )
    assert report["providers"][0]["status"] == "unavailable"


def test_timeout_and_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("XP_TEST_SECRET", "secret")
    output = tmp_path / "out"
    output.mkdir()
    context = Context(tmp_path, (), (), (), output, 15, False, {})
    run = Runner().run(
        context, (sys.executable, "-c", "import os; print(os.getenv('XP_TEST_SECRET'))"), "env"
    )
    assert run.text().strip() == "None"
    context = Context(tmp_path, (), (), (), output, 1, False, {})
    run = Runner().run(context, (sys.executable, "-c", "import time; time.sleep(10)"), "timeout")
    assert run.status == "timeout"


@pytest.mark.parametrize(
    "tool,data,exit_code,expected",
    [
        (
            "ruff",
            [
                {
                    "code": "F401",
                    "message": "unused",
                    "filename": "f.py",
                    "location": {"row": 1, "column": 1},
                }
            ],
            1,
            "findings",
        ),
        ("ruff", [], 0, "completed"),
        (
            "pyright",
            {
                "generalDiagnostics": [],
                "summary": {
                    "filesAnalyzed": 1,
                    "errorCount": 0,
                    "warningCount": 0,
                    "informationCount": 0,
                },
            },
            0,
            "completed",
        ),
        (
            "radon",
            {"src/sample/__init__.py": [{"name": "f", "rank": "A", "complexity": 1, "lineno": 1}]},
            0,
            "completed",
        ),
        ("bandit", {"results": [], "metrics": {}, "errors": [{"reason": "failed"}]}, 0, "error"),
        (
            "bandit",
            {"results": [], "metrics": {"src/sample/__init__.py": {}}, "errors": []},
            0,
            "completed",
        ),
        ("bandit", {"results": [], "metrics": {}, "errors": []}, 0, "error"),
        ("radon", {}, 0, "error"),
    ],
)
def test_native_adapter_contract(project, tool, data, exit_code, expected):
    from xp_qa_factory.providers.native import NativeProvider
    from xp_qa_factory.runner import Execution
    from xp_qa_factory.workspace import artifact

    root, policy, output = project
    output.mkdir()

    class FixtureRunner:
        def run(self, context, argv, label):
            out, err = output / (label + ".stdout"), output / (label + ".stderr")
            out.write_text("fixture-version" if label.endswith("-version") else json.dumps(data))
            err.write_text("")
            return Execution(
                argv,
                0 if label.endswith("-version") else exit_code,
                "completed",
                out,
                err,
                (artifact(output, out), artifact(output, err)),
            )

    source = root / "src" / "sample" / "__init__.py"
    result = NativeProvider(tool, FixtureRunner()).analyze(
        Context(root, (root / "src",), (), (source,), output, 30, False, {})
    )
    assert result.status == expected
    assert result.version == "fixture-version"
    assert result.execution["exit_code"] == exit_code


def test_crosshair_and_json_lines(project):
    root, policy, output = project
    spec = external("print('src/sample/a.py:17: error: false postcondition')", format="crosshair")
    report = Factory().analyze(
        root, policy(providers=["example"], required=["example"], external=[spec]), output
    )
    result = report["providers"][0]
    assert result["status"] == "findings"
    assert result["findings"][0]["pointer"] == "line:1"
    assert result["findings"][0]["native_severity"] == "error"
    spec = external('print(\'[{"job":1},{"outcome":"SURVIVED"}]\')', format="jsonl")
    report = Factory().analyze(
        root,
        policy(providers=["example"], required=["example"], external=[spec]),
        output.with_name("other"),
    )
    assert (
        report["providers"][0]["measurements"]["native_json_lines"][0][1]["outcome"] == "SURVIVED"
    )


def test_external_exit_mapping(project):
    root, policy, output = project
    spec = external(
        "import sys; print('native diagnostic'); sys.exit(1)", format="text", finding_codes=[1]
    )
    report = Factory().analyze(
        root, policy(providers=["example"], required=["example"], external=[spec]), output
    )
    assert report["decision"]["status"] == "rejected"
    assert report["providers"][0]["execution"]["exit_code"] == 1
