import json

import pytest
import yaml

from xp_qa_factory import Factory
from xp_qa_factory.cli import main


def test_real_coverage_and_yaml(project):
    root, policy, output = project
    report = Factory().analyze(
        root, policy(thresholds={"function_entry": 100}), output, run_tests=True
    )
    assert report["decision"]["status"] == "rejected"
    coverage = report["providers"][1]
    assert coverage["status"] == "completed"
    assert coverage["measurements"]["function_entry"]["covered"] == 1
    assert coverage["measurements"]["function_entry"]["total"] == 2
    assert coverage["measurements"]["branch"]["percent"] == 50
    assert coverage["measurements"]["class_all_methods_entry"]["percent"] == 0
    assert coverage["measurements"]["block"]["percent"] < 100
    assert any(f["native"].get("symbol") == "Handler.unused" for f in coverage["findings"])
    assert yaml.safe_load((output / "report.yaml").read_text()) == json.loads(json.dumps(report))
    assert "Handler" in (output / "coverage-reconciled.json").read_text()
    assert "rejected" in (output / "report.md").read_text()
    for finding in coverage["findings"]:
        value = json.loads((output / finding["evidence_path"]).read_text())
        for part in finding["pointer"].split("/")[1:]:
            key = part.replace("~1", "/").replace("~0", "~")
            value = value[int(key)] if isinstance(value, list) else value[key]
        assert value is not None


def test_full_live_coverage(project):
    root, policy, output = project
    (root / "tests" / "test_sample.py").write_text(
        "from sample import evaluate, Handler\n\ndef test_all():\n    assert evaluate(True) == 1\n    assert evaluate(False) == 2\n    assert Handler().unused() == 3\n"
    )
    report = Factory().analyze(
        root,
        policy(
            thresholds={
                "line": 100,
                "branch": 100,
                "function_entry": 100,
                "block": 100,
                "class_all_methods_entry": 100,
            }
        ),
        output,
        run_tests=True,
    )
    assert report["decision"]["status"] == "accepted_by_policy", report["decision"]


def test_unimported_file_and_no_cover(project):
    root, policy, output = project
    (root / "src" / "sample" / "other.py").write_text(
        "def never():\n    return 99  # pragma: no cover\n"
    )
    report = Factory().analyze(
        root, policy(thresholds={"function_entry": 100}), output, run_tests=True
    )
    c = report["providers"][1]
    assert c["measurements"]["function_entry"]["total"] == 3
    assert any(
        f["file"].endswith("other.py") and f["native"].get("missing_line") == 2
        for f in c["findings"]
    )


def test_skipped_and_failed(project):
    root, policy, output = project
    (root / "tests" / "test_sample.py").write_text(
        "import pytest\n\n@pytest.mark.skip\ndef test_a(): pass\n\ndef test_b(): assert False\n"
    )
    report = Factory().analyze(root, policy(), output, run_tests=True)
    assert report["decision"]["status"] == "rejected"
    assert report["providers"][1]["status"] == "findings"
    assert report["providers"][1]["measurements"]["integrity_errors"]


def test_execution_is_opt_in(project):
    root, policy, output = project
    report = Factory().analyze(root, policy(), output)
    assert report["providers"][1]["status"] == "not_run"
    assert report["decision"]["status"] == "inconclusive"


def test_inventory_graph_and_syntax(project):
    root, policy, output = project
    package = root / "src" / "sample"
    (package / "a.py").write_text("from . import b\n")
    (package / "b.py").write_text("from . import a\n")
    (package / "broken.py").write_text("def bad(:\n")
    report = Factory().analyze(
        root, policy(providers=["inventory"], required=["inventory"]), output
    )
    result = report["providers"][0]
    assert result["status"] == "findings"
    assert ["sample.a", "sample.b"] in result["measurements"]["graph"][
        "strongly_connected_components"
    ]
    assert result["findings"][0]["native_rule"] == "SyntaxError"


def test_source_mutation_rejected(project):
    root, policy, output = project
    (root / "tests" / "test_sample.py").write_text(
        "from pathlib import Path\n\ndef test_modify():\n    Path('src/sample/new.py').write_text('x = 1')\n"
    )
    report = Factory().analyze(root, policy(), output, run_tests=True)
    assert report["decision"]["gates"][0]["status"] == "fail"


def test_output_and_path_guards(project):
    root, policy, output = project
    with pytest.raises(ValueError, match="outside"):
        Factory().analyze(root, policy(), root / "report")
    with pytest.raises(ValueError, match="inside project"):
        Factory().analyze(root, policy(sources=["../"]), output)
    output.mkdir()
    (output / "existing").touch()
    with pytest.raises(ValueError, match="empty"):
        Factory().analyze(root, policy(), output)


def test_cli_exit(project):
    root, policy, output = project
    assert main([str(root), "--policy", str(policy()), "--output", str(output)]) == 2


def test_generator_and_async_regions(project):
    root, policy, output = project
    (root / "src" / "sample" / "__init__.py").write_text(
        "async def async_value():\n    return 4\n\ndef gen():\n    yield 1\n    yield 2\n"
    )
    (root / "tests" / "test_sample.py").write_text(
        "import asyncio\nfrom sample import gen, async_value\n\ndef test_gen():\n    assert list(gen()) == [1, 2]\n    assert asyncio.run(async_value()) == 4\n"
    )
    report = Factory().analyze(
        root, policy(thresholds={"function_entry": 100}), output, run_tests=True
    )
    assert report["decision"]["status"] == "accepted_by_policy", report
