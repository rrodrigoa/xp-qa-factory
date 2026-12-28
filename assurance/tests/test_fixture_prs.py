import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from pr_progress import publish
from test_pr_progress import PullAPI
from xp_qa_factory.cli import main


@pytest.mark.skipif(not os.environ.get("XPQA_FIXTURE_IMAGE"), reason="Requires local Docker evaluator")
def test_three_fixture_prs(tmp_path):
    image = os.environ["XPQA_FIXTURE_IMAGE"]
    repo = tmp_path / "fixture"
    repo.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

    def commit(code, label):
        (repo / "src" / "a.py").write_text(code, encoding="utf-8")
        git("add", ".")
        git("commit", "-m", label)
        return git("rev-parse", "HEAD")

    def evaluate(name, head, base, exit_code):
        git("switch", "--detach", head)
        evidence = tmp_path / name
        env = {
            **os.environ,
            "GITHUB_OUTPUT": str(tmp_path / "outputs.txt"),
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
        }
        script = Path(__file__).resolve().parents[1] / "action_evaluate.py"
        run = subprocess.run(
            [sys.executable, str(script), "--workspace", str(repo), "--project", ".",
             "--policy", "policy.yaml", "--mode", "regression", "--base", base,
             "--image", image, "--output", str(evidence), "--run-tests", "false",
             "--sarif-budget", "50", "--timeout", "60"],
            check=False, env=env,
        )
        error = evidence / "evaluation-error.txt"
        assert run.returncode == exit_code, error.read_text() if error.exists() else name
        feedback = yaml.safe_load((evidence / "publication.yaml").read_text(encoding="utf-8"))
        comparison = yaml.safe_load((evidence / "regression.yaml").read_text(encoding="utf-8"))
        assert comparison["status"] == ("regression" if exit_code else "clear")
        sarif = json.loads((evidence / "results.sarif").read_text(encoding="utf-8"))
        results = sarif["runs"][0]["results"]
        assert len(results) == len(feedback["findings"])
        if results:
            finding_id = results[0]["properties"]["findingId"]
            assert finding_id == feedback["findings"][0]["id"]
            assert main(["explain", finding_id, "--feedback",
                         str(evidence / "head/feedback/agent-feedback.yaml")]) == 0
        assert len(list(evidence.rglob("agent-feedback.md"))) == 1
        return feedback

    git("init")
    git("config", "user.name", "QA fixture")
    git("config", "user.email", "fixture@example.invalid")
    git("config", "core.autocrlf", "false")
    (repo / "src").mkdir()
    (repo / "policy.yaml").write_text(
        "schema: 1\nsources: [src]\nproviders: [inventory, ruff]\n"
        "required: [inventory, ruff]\noptions: {ruff_select: [F]}\n", encoding="utf-8",
    )
    base = commit("def x():\n    return 1\n", "Base")
    clean = commit("def x():\n    return 2\n", "Clean PR")
    git("switch", "--detach", base)
    regression = commit("def x():\n    pass\n    return missing(1, 2)\n", "Regressing PR")
    move = commit("\n\ndef x():\n    return missing(1,\n                   2)\n", "Move and format")
    fixed = commit("def x():\n    return 3\n", "Fix the regression")

    url = "https://github.com/example/qa/actions/runs/1"
    api = PullAPI()
    api.sha = clean
    publish(api, 1, evaluate("clean", clean, base, 0), clean, url)
    assert not api.comments

    api = PullAPI()
    api.sha = regression
    feedback = evaluate("regressing", regression, base, 1)
    assert [f["native_rule"] for f in feedback["findings"]] == ["F821"]
    publish(api, 2, feedback, regression, url)
    assert len(api.comments) == 1 and not api.resolutions["thread-1"]
    api.sha = move
    publish(api, 2, evaluate("persistent", move, base, 1), move, url)
    assert len(api.comments) == 1 and "1 persistent" in api.summaries[0]["body"]
    api.sha = fixed
    feedback = evaluate("repaired", fixed, base, 0)
    publish(api, 2, feedback, fixed, url)
    assert api.resolutions["thread-1"] and len(api.summaries) == 1

    api = PullAPI()
    api.sha = fixed
    publish(api, 3, evaluate("fixed", fixed, regression, 0), fixed, url)
    assert not api.comments and len(api.summaries) == 1
