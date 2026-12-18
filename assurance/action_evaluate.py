import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from feedback import write_feedback
from github_feedback import annotations
from sarif_export import export_sarif, tracked_paths


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mode", choices=["observe", "strict"], required=True)
    parser.add_argument("--run-tests", choices=["true", "false"], required=True)
    parser.add_argument("--sarif-budget", type=int, required=True)
    parser.add_argument("--timeout", type=int, required=True)
    args = parser.parse_args()
    if not 1 <= args.sarif_budget <= 5000 or not 1 <= args.timeout <= 7200:
        parser.error("SARIF budget or evaluation timeout outside supported bounds")
    workspace = args.workspace.resolve()
    project = (workspace / args.project).resolve()
    prefix = project.relative_to(workspace).as_posix()
    policy = (workspace / args.policy).resolve(strict=True)
    policy.relative_to(workspace)
    sha = subprocess.check_output(
        ["git", "-C", str(workspace), "rev-parse", "HEAD"], text=True
    ).strip()
    paths = tracked_paths(workspace, sha)
    args.output.mkdir(parents=True, exist_ok=False)
    identity = {
        "repository": os.getenv("GITHUB_REPOSITORY"),
        "commit": sha,
        "run_id": os.getenv("GITHUB_RUN_ID"),
        "run_attempt": os.getenv("GITHUB_RUN_ATTEMPT"),
    }
    (args.output / "identity.json").write_text(json.dumps(identity, indent=2), encoding="utf-8")
    with (args.output / "toolchain.txt").open("wb") as toolchain:
        subprocess.run([sys.executable, "-m", "pip", "freeze"], stdout=toolchain, check=True)
    bundle = args.output / "bundle"
    command = ["xp-qa", str(project), "--policy", str(policy), "--output", str(bundle)]
    if args.run_tests == "true":
        command.append("--run-tests")
    with (args.output / "evaluation.log").open("wb") as log:
        try:
            status = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT,
                                    timeout=args.timeout, check=False).returncode
        except subprocess.TimeoutExpired:
            status = 2
    outcome = "inconclusive"
    sarif = ""
    feedback_path = ""
    verified = subprocess.run(["xp-qa", "verify-bundle", str(bundle)], check=False).returncode
    if verified == 0 and (bundle / "summary.yaml").is_file():
        feedback = write_feedback(bundle / "summary.yaml", args.output / "feedback",
                                  sha, "candidate_influenced_runtime_diagnostic")
        reported = feedback["outcome"]
        if reported in {"accepted_by_policy", "rejected", "inconclusive"}:
            outcome = reported
        target = args.output / "results.sarif"
        target.write_text(json.dumps(export_sarif(feedback, paths, args.sarif_budget, prefix),
                                     indent=2), encoding="utf-8")
        sarif = str(target)
        feedback_path = str(args.output / "feedback/agent-feedback.yaml")
        for finding in feedback["findings"]:
            location = finding.get("location")
            if location:
                path = (Path(prefix) / location["path"]).as_posix()
                finding["location"] = {**location, "path": path} if path in paths else None
        annotations(feedback, 25)
    passed = (status, outcome) == (0, "accepted_by_policy") or (
        args.mode == "observe" and (status, outcome) == (1, "rejected")
    )
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"commit={sha}\noutcome={outcome}\nenforcement={'pass' if passed else 'fail'}\nsarif={sarif}\nfeedback={feedback_path}", file=output)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        print(f"## XP QA Factory\n\nCommit: `{sha}`\n\nEngineering outcome: `{outcome}`\n\n"
              f"Enforcement: `{'pass' if passed else 'fail'}` ({args.mode}). "
              "See the retained evidence artifact for metrics and repair guidance.", file=summary)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
