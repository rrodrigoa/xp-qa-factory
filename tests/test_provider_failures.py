import sys

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from xp_qa_factory import Factory
from xp_qa_factory.engine import evaluate
from xp_qa_factory.model import Context, Result
from xp_qa_factory.policy import Policy
from xp_qa_factory.providers.native import NativeProvider
from xp_qa_factory.runner import Execution
from xp_qa_factory.workspace import artifact


@pytest.mark.parametrize("tool", ["ruff", "radon", "pyright", "bandit"])
@pytest.mark.parametrize(
    "status,code,text",
    [
        ("unavailable", None, ""),
        ("timeout", None, ""),
        ("completed", 7, "{}"),
        ("completed", 0, "{broken"),
        ("completed", 0, "null"),
    ],
)
def test_native_failures_cannot_complete(project, tool, status, code, text):
    root, _, output = project
    output.mkdir()

    class FixtureRunner:
        def run(self, context, argv, label):
            out, err = output / (label + ".stdout"), output / (label + ".stderr")
            version = label.endswith("-version")
            out.write_text("fixture-version" if version else text)
            err.write_text("")
            return Execution(
                argv,
                0 if version else code,
                "completed" if version else status,
                out,
                err,
                (artifact(output, out), artifact(output, err)),
            )

    context = Context(
        root, (root / "src",), (), (root / "src/sample/__init__.py",), output, 30, False, {}
    )
    result = NativeProvider(tool, FixtureRunner()).analyze(context)
    assert result.status in ("error", "unavailable", "timeout")
    assert result.artifacts


@pytest.mark.parametrize(
    "format,text,code",
    [
        ("json", "{broken", 0),
        ("crosshair", "", 0),
        ("jsonl", "", 0),
        ("jsonl", '{"valid":true}\n{broken', 0),
        ("sarif", '{"version":"2.1.0"}', 0),
        ("sarif", '{"version":"2.1.0","runs":[{"results":[{}]}]}', 0),
        ("text", "native output", 9),
    ],
)
def test_external_live_incomplete_evidence(project, format, text, code):
    root, policy, output = project
    spec = {
        "name": "fixture",
        "tool": "controlled fixture",
        "version_argv": [sys.executable, "--version"],
        "argv": [sys.executable, "-c", f"import sys; print({text!r}); sys.exit({code})"],
        "format": format,
        "establishes": "Configured execution only",
        "limitations": "No proof claim",
    }
    report = Factory().analyze(
        root, policy(providers=["fixture"], required=["fixture"], external=[spec]), output
    )
    assert report["decision"]["status"] == "inconclusive"
    assert report["providers"][0]["status"] == "error"


@settings(max_examples=30, derandomize=True)
@given(st.sampled_from(["error", "unavailable", "not_run", "timeout", "findings"]), st.booleans())
def test_policy_fails_closed(status, unchanged):
    policy = Policy(("src",), (), ("inventory",), ("inventory",), {}, 30, {}, ())
    result = Result(
        "inventory", "fixture", "1", status, "fixture", "Fixture only", "No qualification"
    )
    assert evaluate(policy, [result], unchanged)["status"] != "accepted_by_policy"


def test_unsafe_yaml_tag_is_rejected(tmp_path):
    path = tmp_path / "policy.yaml"
    path.write_text("!!python/object/apply:builtins.str [unsafe]\n")
    with pytest.raises(ValueError, match="Invalid YAML"):
        Policy.load(path)
