import json
import sys
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from xp_qa_factory import Factory
from xp_qa_factory.model import Context
from xp_qa_factory.policy import Policy
from xp_qa_factory.providers.coverage import CoverageProvider, ratio
from xp_qa_factory.providers.native import NativeProvider
from xp_qa_factory.runner import Execution, Runner
from xp_qa_factory.runtime_worker import Monitor
from xp_qa_factory.workspace import artifact


def test_pyright_explicit_scope(project):
    root, _, output = project
    output.mkdir()
    source = root / "src/sample/__init__.py"
    context = Context(root, (root / "src",), (), (source,), output, 30, False, {})
    argv = NativeProvider("pyright", Runner()).command(context)
    assert str(source) in argv
    config = json.loads((output / "pyright-config.json").read_text())
    assert all(not Path(p).is_absolute() for p in config.get("include", []))


@pytest.mark.parametrize(
    "summary",
    [
        {"filesAnalyzed": 0, "errorCount": 0, "warningCount": 0, "informationCount": 0},
        {"filesAnalyzed": 1, "errorCount": 1, "warningCount": 0, "informationCount": 0},
    ],
)
def test_pyright_incomplete_evidence(project, summary):
    root, _, output = project
    output.mkdir()

    class FixtureRunner:
        def run(self, context, argv, label):
            out, err = output / (label + ".stdout"), output / (label + ".stderr")
            out.write_text(
                "version"
                if label.endswith("version")
                else json.dumps({"generalDiagnostics": [], "summary": summary})
            )
            err.write_text("")
            return Execution(
                argv, 0, "completed", out, err, (artifact(output, out), artifact(output, err))
            )

    context = Context(
        root, (root / "src",), (), (root / "src/sample/__init__.py",), output, 30, False, {}
    )
    result = NativeProvider("pyright", FixtureRunner()).analyze(context)
    assert result.status == "error"
    assert result.detail


def test_duplicate_module_identity_rejected(project):
    root, policy, output = project
    for source in ("one", "two"):
        (root / source).mkdir()
        (root / source / "same.py").write_text("value = 1\n")
    report = Factory().analyze(
        root,
        policy(sources=["one", "two"], providers=["inventory"], required=["inventory"]),
        output,
    )
    assert report["decision"]["status"] == "rejected"
    assert any("module" in f["message"].lower() for f in report["providers"][0]["findings"])


def test_duplicate_test_events_rejected(project):
    root, policy, output = project
    report = Factory().analyze(root, policy(), output, run_tests=True)
    provider = CoverageProvider(Runner())
    context = Context(
        root,
        (root / "src",),
        (root / "tests",),
        tuple((root / "src").rglob("*.py")),
        output,
        30,
        True,
        {},
    )
    cov = json.loads((output / "coverage.json").read_text())
    runtime = json.loads((output / "runtime.json").read_text())
    tests = json.loads((output / "tests.json").read_text())
    assert report["providers"][1]["status"] == "completed"
    tests["events"].append(next(e for e in tests["events"] if e["phase"] == "call"))
    _, _, reconciled = provider.reconcile(context, cov, runtime, tests)
    assert reconciled["integrity_errors"]


def test_schema_boolean_rejected(tmp_path):
    path = tmp_path / "policy.yaml"
    path.write_text("schema: true\nsources: [src]\n")
    with pytest.raises(ValueError, match="schema"):
        Policy.load(path)


def test_grimp_worker_avoids_module_shadowing(project):
    pytest.importorskip("grimp")
    root, policy, output = project
    report = Factory().analyze(
        root,
        policy(providers=["grimp"], required=["grimp"], options={"packages": ["sample"]}),
        output,
    )
    result = report["providers"][0]
    assert result["status"] == "completed", result
    assert result["measurements"]["modules"] == ["sample"]


@settings(max_examples=100, derandomize=True, deadline=None)
@given(st.integers(min_value=1, max_value=10**9), st.integers(min_value=0, max_value=10**9))
def test_ratio_arithmetic(total, value):
    covered = min(total, value)
    result = ratio(covered, total)
    assert result["covered"] == covered
    assert result["total"] == total
    assert result["percent"] == 100 * covered / total
    assert 0 <= result["percent"] <= 100


@pytest.mark.parametrize("covered,total", [(-1, 1), (2, 1), (1, 0), (0, -1), (True, 1)])
def test_ratio_rejects_impossible_counts(covered, total):
    with pytest.raises(ValueError):
        ratio(covered, total)


def test_runtime_duplicate_code_identity_reported(tmp_path):
    path = tmp_path / "duplicate.py"
    path.write_text("first, second = (lambda: 1), (lambda: 2)\n")
    result = Monitor([str(path)]).report()
    assert result["identity_collisions"] == [
        {"file": str(path), "name": "<lambda>", "first_line": 1}
    ]


def test_monitor_distinguishes_equal_code_from_different_files(tmp_path):
    first, second = tmp_path / "verifier.py", tmp_path / "candidate.py"
    source = "def observed():\n    return 7\nobserved()\n"
    first.write_text(source)
    second.write_text(source)
    verifier = compile(source, str(first), "exec")
    candidate = compile(source, str(second), "exec")
    assert verifier == candidate
    assert verifier is not candidate
    monitor = Monitor([str(second)])
    monitor.enable()
    try:
        exec(verifier, {})
        exec(candidate, {})
    finally:
        monitor.disable()
    region = next(r for r in monitor.report()["files"][str(second)] if r["name"] == "observed")
    assert region["entered"] is True
    assert any(b["observed"] for b in region["blocks"])


def test_threaded_monitor_entries(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    path = tmp_path / "threaded.py"
    path.write_text("def work():\n    return 17\n")
    monitor = Monitor([str(path)])
    monitor.enable()
    try:
        namespace = {}
        exec(compile(path.read_text(), str(path), "exec"), namespace)
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(namespace["work"]).result() == 17
    finally:
        monitor.disable()
    assert next(r for r in monitor.report()["files"][str(path)] if r["name"] == "work")["entered"]


def test_timeout_terminates_descendants(tmp_path):
    import time

    output = tmp_path / "out"
    output.mkdir()
    marker = tmp_path / "descendant.txt"
    child = f"import time; from pathlib import Path; time.sleep(3); Path({str(marker)!r}).write_text('alive')"
    parent = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(20)"
    context = Context(tmp_path, (), (), (), output, 1, False, {})
    run = Runner().run(context, (sys.executable, "-c", parent), "descendant-timeout")
    assert run.status == "timeout"
    time.sleep(3)
    assert not marker.exists()


def test_native_text_cannot_create_markdown_links():
    from xp_qa_factory.report import _text

    text = _text(
        "![image](https://example.invalid) [link](javascript:alert(1)) <script> &lt; | `code`\nnext"
    )
    assert text.startswith("\\!\\[image\\]")
    assert "\\[link\\]" in text
    assert "<script>" not in text
    assert "&amp;lt;" in text
    assert "\n" not in text


def test_windows_junction_scope_rejected(tmp_path):
    import os
    import subprocess

    from xp_qa_factory.workspace import discover, resolve_paths

    if os.name != "nt":
        return
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "target.py").write_text("value = 1\n")
    root = tmp_path / "root"
    root.mkdir()
    junction = root / "linked"
    command = f'mklink /J "{junction}" "{outside}"'
    result = subprocess.run(
        f'"{os.environ["COMSPEC"]}" /d /c {command}', capture_output=True, check=False
    )
    assert result.returncode == 0, result.stderr
    with pytest.raises(ValueError, match="Symlink"):
        discover((root,))
    with pytest.raises(ValueError):
        resolve_paths(root, ("linked",))
