import json
from pathlib import Path

import pytest

from xp_qa_factory import Factory
from xp_qa_factory.analytics import FeatureLedger, compare, load_report
from xp_qa_factory.integrity import sign_bundle, verify_bundle
from xp_qa_factory.providers.formal import formal_output, mutmut_output
from xp_qa_factory.providers.mutation import cosmic_records
from xp_qa_factory.workspace import digest


def architecture_policy(policy, **kwargs):
    return policy(providers=["architecture"], required=["architecture"], **kwargs)


def test_architecture_contract_and_native_evidence(project):
    root, policy, out = project
    pkg = root / "src/sample"
    (pkg / "a.py").write_text(
        "from . import b\nclass A:\n    def one(self):\n        return self.x\n    def two(self):\n        return self.x\n    def three(self):\n        return self.y\n"
    )
    (pkg / "b.py").write_text("from . import a\n")
    p = architecture_policy(
        policy,
        options={
            "architecture": {
                "forbid_cycles": True,
                "forbidden_imports": [{"id": "layer", "source": "sample.a", "target": "sample.b"}],
            }
        },
    )
    report = Factory().analyze(root, p, out)
    result = report["providers"][0]
    assert report["decision"]["status"] == "rejected"
    assert result["measurements"]["cycles"] == 1
    assert {f["native_rule"] for f in result["findings"]} == {"layer", "policy.forbid_cycles"}
    data = json.loads((out / "architecture.json").read_text())
    assert (
        len(data["modules"]["sample.a"]["classes"][0]["shared_receiver_attribute_components"]) == 2
    )
    assert data["identical_ast_bodies"]
    assert verify_bundle(out)["authenticated"] is False


def test_metric_gate_and_comparison(project):
    root, policy, out = project
    p = architecture_policy(
        policy,
        metric_gates=[{"provider": "architecture", "metric": "modules", "op": "ge", "value": 2}],
    )
    first = Factory().analyze(root, p, out)
    assert first["decision"]["status"] == "rejected"
    (root / "src/sample/another.py").write_text("x = 1\n")
    second = Factory().analyze(root, p, out.with_name("second"))
    assert second["decision"]["status"] == "accepted_by_policy"
    change = compare(first, second)
    assert change["providers"][0]["comparable"]
    assert (
        next(m for m in change["providers"][0]["metrics"] if m["metric"] == "modules")["delta"] == 1
    )
    ledger = FeatureLedger(out.parent / "ledger.jsonl")
    ledger.append("feature-1", "spec-1", out)
    ledger.append("feature-1", "spec-1", out.with_name("second"))
    assert ledger.summarize()["first_pass_yield"] == 0
    assert ledger.summarize()["resubmissions_per_accepted_feature"] == 1
    with pytest.raises(ValueError):
        ledger.append("feature-1", "spec-1", out)
    ledger.path.write_text(ledger.path.read_text().replace("feature-1", "feature-2"))
    with pytest.raises(ValueError, match="integrity"):
        ledger.read()


def test_missing_metric_unknown(project):
    root, policy, out = project
    p = architecture_policy(
        policy,
        metric_gates=[{"provider": "architecture", "metric": "missing", "op": "eq", "value": 0}],
    )
    assert Factory().analyze(root, p, out)["decision"]["status"] == "inconclusive"


def test_bundle_signature_and_tamper(project):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import (
        Encoding,
        NoEncryption,
        PrivateFormat,
        PublicFormat,
    )

    root, policy, out = project
    Factory().analyze(root, architecture_policy(policy), out)
    key = Ed25519PrivateKey.generate()
    private, public = out.parent / "private.pem", out.parent / "public.pem"
    private.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    public.write_bytes(
        key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    )
    sign_bundle(out, private)
    assert verify_bundle(out, public)["authenticated"]
    assert load_report(out)["factory_version"] == "1.0.0.dev0"
    (out / "architecture.json").write_text("{}")
    with pytest.raises(ValueError, match="hash mismatch"):
        verify_bundle(out, public)


def test_bundle_path_escape(project):
    root, policy, out = project
    Factory().analyze(root, architecture_policy(policy), out)
    path = out / "bundle-manifest.json"
    data = json.loads(path.read_text())
    data["files"]["../policy.yaml"] = digest(out / "policy.yaml")
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Unsafe"):
        verify_bundle(out)


def test_protected_input(project):
    import sys

    root, policy, out = project
    spec = out.parent / "theorem.py"
    spec.write_text("approved")
    config = {
        "name": "formal",
        "tool": "fixture",
        "argv": [
            sys.executable,
            "-c",
            'import pathlib,sys; assert pathlib.Path(sys.argv[1]).read_text()=="approved"; print("VERIFICATION SUCCESSFUL")',
            "{trusted:theorem.py}",
        ],
        "version_argv": [sys.executable, "--version"],
        "format": "esbmc",
        "establishes": "Native result",
        "limitations": "Fixture only",
    }
    p = policy(
        providers=["formal"],
        required=["formal"],
        external=[config],
        trusted_inputs={"theorem.py": digest(spec)},
    )
    result = Factory().analyze(root, p, out)
    assert result["providers"][0]["status"] == "completed"
    spec.write_text("changed")
    with pytest.raises(ValueError, match="hash mismatch"):
        Factory().analyze(root, p, out.with_name("other"))


@pytest.mark.parametrize(
    "kind,text,code,expected",
    [
        ("esbmc", "VERIFICATION SUCCESSFUL", 0, "completed"),
        ("esbmc", "VERIFICATION FAILED", 1, "findings"),
        ("esbmc", "VERIFICATION SUCCESSFUL\nVERIFICATION FAILED", 0, "error"),
        ("esbmc", "", 0, "error"),
        ("dafny", "Dafny program verifier finished with 2 verified, 0 errors", 0, "completed"),
        ("dafny", "Dafny program verifier finished with 0 verified, 0 errors", 0, "error"),
        ("dafny", "Dafny program verifier finished with 0 verified, 2 errors", 4, "findings"),
        ("nagini", "Verification successful", 0, "completed"),
        ("nagini", "Verification failed", 1, "findings"),
        ("tlc", "Model checking completed. No error has been found.", 0, "completed"),
        ("tlc", "Error: Invariant Safe is violated.", 12, "findings"),
    ],
)
def test_formal_native_parser(kind, text, code, expected):
    status, findings, metrics = formal_output(kind, text, "raw", code)
    assert status == expected
    assert metrics["proof_claim"].startswith("none")


def test_mutation_parser():
    rows = [
        {
            "job_id": str(i),
            "test_outcome": state,
            "worker_outcome": "normal",
            "operator": "operator",
            "module": "example",
            "line_number": 2,
        }
        for i, state in enumerate(["killed", "survived", "incompetent"])
    ]
    findings, metrics = cosmic_records("\n".join(map(json.dumps, rows)), "dump")
    assert metrics["mutation_score"] == 50
    assert metrics["unresolved"] == 1
    assert findings[0].native == rows[1]
    with pytest.raises(ValueError, match="duplicate"):
        cosmic_records("\n".join([json.dumps(rows[0])] * 2), "dump")
    status, findings, metrics = mutmut_output("a: killed\nb: survived\nc: timeout", "raw")
    assert status == "error"
    assert metrics["mutation_score"] == 50
    with pytest.raises(ValueError):
        mutmut_output("garbage", "raw")


def test_mutation_opt_in(project):
    root, policy, out = project
    p = policy(providers=["cosmic-ray"], required=["cosmic-ray"])
    assert Factory().analyze(root, p, out)["decision"]["status"] == "inconclusive"


def test_protected_acceptance_live(project):
    root, policy, out = project
    test = out.parent / "test_protected.py"
    test.write_text(
        "from sample import evaluate\ndef test_contract():\n    assert evaluate(False) == 2\n"
    )
    p = policy(
        providers=["acceptance"],
        required=["acceptance"],
        trusted_inputs={test.name: digest(test)},
        options={"acceptance_tests": [test.name]},
    )
    report = Factory().analyze(root, p, out, run_tests=True)
    assert report["decision"]["status"] == "accepted_by_policy", report
    assert report["providers"][0]["measurements"]["passed"] == 1
    test.write_text(
        "from sample import evaluate\ndef test_contract():\n    assert evaluate(False) == 5\n"
    )
    p = policy(
        providers=["acceptance"],
        required=["acceptance"],
        trusted_inputs={test.name: digest(test)},
        options={"acceptance_tests": [test.name]},
    )
    report = Factory().analyze(root, p, out.with_name("second"), run_tests=True)
    assert report["decision"]["status"] == "rejected"
    assert report["providers"][0]["findings"][0]["native"]["outcome"] == "failure"


def test_radon_maintainability_native(tmp_path):
    from xp_qa_factory.providers.native import diagnostics

    records = {"src.py": {"mi": 76.4, "rank": "A"}}
    findings, metrics = diagnostics("radon-mi", records, "raw", tmp_path)
    assert findings[0].native == records["src.py"]
    assert metrics["minimum_mi"] == 76.4


def test_cli_auxiliary_commands(project, capsys):
    from xp_qa_factory.cli import main

    root, policy, out = project
    Factory().analyze(root, architecture_policy(policy), out)
    assert main(["verify-bundle", str(out)]) == 0
    assert json.loads(capsys.readouterr().out)["authenticated"] is False
    assert main(["compare", str(out), str(out)]) == 0
    assert json.loads(capsys.readouterr().out)["policy_equal"]
    ledger = out.parent / "ledger"
    assert (
        main(
            [
                "record-feature",
                str(out),
                "--feature",
                "F1",
                "--specification",
                "S1",
                "--ledger",
                str(ledger),
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["attempt"] == 1
    assert main(["feature-metrics", "--ledger", str(ledger)]) == 0
    assert json.loads(capsys.readouterr().out)["first_pass_yield"] == 100
    assert main(["verify-bundle", str(out / "missing")]) == 2


def test_cosmic_workflow_fixture(project):
    from xp_qa_factory.runner import Execution
    from xp_qa_factory.workspace import artifact

    root, policy, out = project

    class NativeFixtureRunner:
        def run(self, context, argv, label):
            stdout, stderr = [
                context.output / (label + "." + suffix) for suffix in ("stdout", "stderr")
            ]
            stdout.write_text(
                "fixture-version"
                if label.endswith("version")
                else json.dumps(
                    {
                        "job_id": "1",
                        "test_outcome": "survived",
                        "worker_outcome": "normal",
                        "operator": "fixture",
                        "line_number": 1,
                    }
                )
                if label.endswith("dump")
                else ""
            )
            stderr.write_text("")
            if label.endswith("init"):
                Path(argv[-1]).write_bytes(b"fixture db")
            return Execution(
                argv,
                0,
                "completed",
                stdout,
                stderr,
                (artifact(context.output, stdout), artifact(context.output, stderr)),
            )

    p = policy(
        providers=["cosmic-ray"],
        required=["cosmic-ray"],
        metric_gates=[
            {"provider": "cosmic-ray", "metric": "mutation_score", "op": "ge", "value": 90}
        ],
    )
    report = Factory(NativeFixtureRunner()).analyze(root, p, out, run_tests=True)
    assert report["providers"][0]["measurements"]["mutation_score"] == 0
    assert report["decision"]["status"] == "rejected"
    assert len(report["providers"][0]["execution"]["steps"]) == 7
    assert (out / "mutation-workspace/src/sample/__init__.py").read_bytes() == (
        root / "src/sample/__init__.py"
    ).read_bytes()


def test_bundle_missing_provider_evidence_rejected(project):
    root, policy, out = project
    Factory().analyze(root, architecture_policy(policy), out)
    path = out / "bundle-manifest.json"
    data = json.loads(path.read_text())
    del data["files"]["architecture.json"]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="reference mismatch"):
        verify_bundle(out)


def test_cosmic_line_pointer_with_blank_lines():
    record = {
        "job_id": "1",
        "worker_outcome": "normal",
        "test_outcome": "survived",
        "operator": "native",
    }
    findings, metrics = cosmic_records("\n" + json.dumps(record), "raw")
    assert findings[0].pointer == "line:2"
    assert metrics["mutation_score"] == 0
