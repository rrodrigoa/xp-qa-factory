import json
import sys

import pytest

from xp_qa_factory import Factory


@pytest.mark.parametrize(
    "value,expected",
    [
        (True, "accepted_by_policy"),
        (False, "rejected"),
        (None, "inconclusive"),
        (1, "inconclusive"),
    ],
)
def test_opa_native_boolean_not_exit_zero(project, value, expected):
    root, policy, output = project
    native = {
        "result": [
            {
                "expressions": [
                    {"value": value, "text": "data.allow", "location": {"row": 1, "col": 1}}
                ]
            }
        ]
    }
    spec = {
        "name": "opa",
        "tool": "OPA response fixture",
        "argv": [sys.executable, "-c", f"print({json.dumps(native)!r})"],
        "version_argv": [sys.executable, "--version"],
        "format": "opa",
        "establishes": "Operator Boolean policy contract",
        "limitations": "Fixture only",
    }
    report = Factory().analyze(
        root, policy(providers=["opa"], required=["opa"], external=[spec]), output
    )
    assert report["decision"]["status"] == expected
    if type(value) is bool:
        assert report["providers"][0]["measurements"]["native_json"] == native
