import os

from xp_qa_factory import Factory


def test_mutmut_requires_execution_permission(project):
    root, policy, output = project
    report = Factory().analyze(root, policy(providers=["mutmut"], required=["mutmut"]), output)
    assert report["decision"]["status"] == "inconclusive"
    assert report["providers"][0]["status"] == "not_run"


def test_mutmut_windows_is_explicitly_unsupported(project):
    if os.name != "nt":
        return
    root, policy, output = project
    report = Factory().analyze(
        root, policy(providers=["mutmut"], required=["mutmut"]), output, run_tests=True
    )
    assert report["decision"]["status"] == "inconclusive"
    assert report["providers"][0]["status"] == "unavailable"
