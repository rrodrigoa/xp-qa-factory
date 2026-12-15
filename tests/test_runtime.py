import dis
import sys

import coverage
import pytest

from xp_qa_factory.runtime_worker import Monitor, blocks, iter_code
from xp_qa_factory.runtime_worker import TestObserver as Observer


def test_runtime_monitor_native_events(tmp_path):
    source = tmp_path / "code.py"
    source.write_text("def f(x):\n    if x:\n        return 1\n    return 2\n")
    code = compile(source.read_text(), str(source), "exec")
    monitor = Monitor([str(source)])
    monitor.enable()
    try:
        namespace = {}
        exec(code, namespace)
        assert namespace["f"](True) == 1
    finally:
        monitor.disable()
    report = monitor.report()
    f = next(r for r in report["files"][str(source)] if r["name"] == "f")
    assert f["entered"]
    assert any(b["observed"] for b in f["blocks"])
    assert any(not b["observed"] for b in f["blocks"])
    assert sys.monitoring.get_tool(monitor.tool_id) is None


def test_block_partition_and_exception():
    code = compile(
        "def f():\n    try:\n        return 1 / 0\n    except ZeroDivisionError:\n        return 0\n",
        "sample.py",
        "exec",
    )
    function = next(c for c in iter_code(code) if c.co_name == "f")
    result = blocks(function)
    assert len(result) > 2
    assert [i for b in result for i in b["instructions"]] == [
        i.offset for i in dis.get_instructions(function)
    ]
    assert all(b["instructions"][0] == b["offset"] for b in result)


def test_observer_real_pytest(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    path = tmp_path / "test_demo.py"
    path.write_text("def test_ok():\n    assert 2 + 2 == 4\n")
    config = tmp_path / "pytest.ini"
    config.write_text("[pytest]\n")
    cov = coverage.Coverage(
        config_file=False, source=[str(tmp_path)], data_file=str(tmp_path / "coverage.data")
    )
    obs = Observer(cov)
    cov.start()
    try:
        result = pytest.main(
            ["-c", str(config), str(path), "-p", "no:cacheprovider"], plugins=[obs]
        )
    finally:
        cov.stop()
    assert result == 0
    assert len(obs.collected) == 1
    assert any(e["phase"] == "call" and e["outcome"] == "passed" for e in obs.events)
