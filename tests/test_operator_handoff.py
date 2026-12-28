import json
import subprocess
import sys

import yaml

from xp_qa_factory.cli import main
from xp_qa_factory.engine import Factory
from xp_qa_factory.policy import Policy


def test_proposed_typescript_policy_collects_external_evidence(tmp_path):
    project = tmp_path / "candidate"
    (project / "src").mkdir(parents=True)
    (project / "src/main.ts").write_text("export const value = 1;\n", encoding="utf-8")
    proposal = tmp_path / "proposed.yaml"
    assert main(["init", str(project), "--type", "typescript", "--output", str(proposal)]) == 0
    assert Policy.load(proposal).file_extensions == (".ts", ".tsx")
    assert main(["init", str(project), "--output", str(proposal)]) == 2
    policy = yaml.safe_load(proposal.read_bytes())
    external = policy["external"][0]
    native = {"version": "2.1.0", "runs": [{"results": [{
        "ruleId": "fixture-rule", "message": {"text": "Fixture diagnostic"},
        "locations": [{"physicalLocation": {
            "artifactLocation": {"uri": "src/main.ts"}, "region": {"startLine": 1},
        }}],
    }]}]}
    external["argv"] = [sys.executable, "-c", f"print({json.dumps(json.dumps(native))})"]
    external["version_argv"] = [sys.executable, "--version"]
    proposal.write_text(yaml.safe_dump(policy), encoding="utf-8")
    output = tmp_path / "evidence"
    result = Factory().analyze(project, proposal, output)
    assert result["decision"]["status"] == "rejected", result["providers"][0].get("detail")
    assert "src/main.ts" in json.loads((output / "source-manifest.json").read_bytes())
    provider = result["providers"][0]
    assert provider["status"] == "findings"
    assert provider["findings"][0]["file"] == "src/main.ts"


def test_repair_dispatch_requires_new_commit_and_obeys_cap(tmp_path):
    project = tmp_path / "candidate"
    project.mkdir()

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=project, text=True).strip()

    git("init")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "fixture@example.invalid")
    git("commit", "--allow-empty", "-m", "Before")
    feedback = tmp_path / "agent-feedback.md"
    state = tmp_path / "state"
    result = tmp_path / "rerun.txt"
    agent = [
        sys.executable, "-c",
        "import subprocess, sys; "
        "assert sys.stdin.read().startswith('# XP QA repair tasks'); "
        "subprocess.run(['git', 'commit', '--allow-empty', '-m', 'Repair'], check=True)",
    ]
    rerun = [sys.executable, "-c", f"from pathlib import Path; Path({str(result)!r}).touch()"]

    def run(agent_argv, directory=state):
        sha = git("rev-parse", "HEAD")
        feedback.write_text(f"# XP QA repair tasks\n\nEvaluated commit: {sha}\n", encoding="utf-8")
        return main(["repair", str(project), "--feedback", str(feedback), "--state", str(directory),
                     "--max-iterations", "1", "--agent", json.dumps(agent_argv),
                     "--rerun", json.dumps(rerun)])

    assert run([sys.executable, "-c", "pass"], tmp_path / "failed-attempt") == 2
    assert not result.exists()
    assert run(agent) == 0
    assert result.exists()
    assert run(agent) == 2
