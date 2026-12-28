import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

from compare_runs import regression
from feedback import agent_prompt, load_yaml, write_feedback
from github_feedback import annotations
from run import IMAGE, SHA, digest, execute, safe_copy, snapshot, static_policy, verify
from sarif_export import export_sarif, tracked_paths


def isolated(args, workspace, sha, policy, work):
    if not (IMAGE.fullmatch(args.image) or
            args.image.startswith("sha256:") and IMAGE.fullmatch("local@" + args.image)):
        raise ValueError("Expected a registry digest or an already-built local image ID")
    if IMAGE.fullmatch(args.image):
        subprocess.run(["docker", "pull", args.image], check=True, timeout=600)
    policy_copy = work / "policy.yaml"
    original = policy.read_bytes()
    effective = static_policy(yaml.safe_load(original)) if args.static_policy else None
    policy_copy.write_bytes(yaml.safe_dump(effective).encode() if effective is not None else original)
    policy_copy.chmod(0o644)
    meta = {"image": args.image, "policy_sha256": digest(policy_copy), "input_policy_sha256": digest(policy),
            "certification": "not_established", "commit": sha, "base": args.base or None}
    (args.output / "evaluator.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    args.project = Path(args.project.as_posix())
    if args.project.is_absolute() or ".." in args.project.parts:
        raise ValueError("Project must be relative to the repository")

    def one(commit, name, output):
        checkout, _ = snapshot(workspace, commit, work / name)
        raw = work / f"{name}-raw"
        status = execute(args.image, checkout, policy_copy, raw,
                         args.run_tests == "true", args.timeout, args.project.as_posix())
        safe_copy(raw, output)
        bundle = output / "bundle"
        if status not in (0, 1, 2) or not (bundle / "summary.yaml").is_file() or not verify(args.image, bundle):
            raise ValueError(f"{name} did not produce a verified evidence bundle (exit {status})")
        evidence = ("isolated_static_diagnostic" if args.run_tests == "false"
                    else "candidate_influenced_runtime_diagnostic")
        feedback = write_feedback(bundle / "summary.yaml", output / "feedback",
                                  commit, evidence, checkout / args.project, args.feedback_limit,
                                  prompt=name == "head")
        report = load_yaml(bundle / "report.yaml")
        if feedback["policy_sha256"] != meta["policy_sha256"] or (
            status != {"accepted_by_policy": 0, "rejected": 1, "inconclusive": 2}.get(feedback["outcome"])
        ):
            raise ValueError(f"{name} returned inconsistent evaluation evidence")
        return feedback, report

    head, report = one(sha, "head", args.output / "head")
    if args.mode == "regression":
        base, baseline = one(args.base, "base", args.output / "base")
        result = regression(base, head, baseline, report, yaml.safe_load(policy_copy.read_bytes()),
                            args.output / "regression.yaml")
        head["regression"] = {key: value for key, value in result.items() if key != "comparison"}
        passed = result["status"] == "clear"
    else:
        passed = head["outcome"] == "accepted_by_policy" or (
            args.mode == "observe" and head["outcome"] == "rejected"
        )
    return head, passed, args.output / "head/feedback"


def finish(args, sha, feedback, passed, feedback_dir, paths, prefix):
    feedback["enforcement"] = "pass" if passed else "fail"
    if "regression" in feedback:
        (feedback_dir / "agent-feedback.md").write_text(
            agent_prompt(feedback, args.feedback_limit), encoding="utf-8"
        )
    target = args.output / "results.sarif"
    target.write_text(json.dumps(export_sarif(feedback, paths, args.sarif_budget, prefix),
                                 indent=2), encoding="utf-8")
    publication = args.output / "publication.yaml"
    for finding in feedback["findings"]:
        location = finding.get("location")
        if location:
            path = (Path(prefix) / location["path"]).as_posix()
            finding["location"] = {**location, "path": path} if path in paths else None
    if feedback["evidence_status"] == "isolated_static_diagnostic":
        publication.write_text(yaml.safe_dump(feedback, sort_keys=False), encoding="utf-8")
    annotations(feedback, 25)
    emit(args, sha, feedback["outcome"], passed, target, feedback_dir / "agent-feedback.yaml",
         feedback_dir / "agent-feedback.md")


def emit(args, sha, outcome, passed, sarif="", feedback="", prompt=""):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"commit={sha}\noutcome={outcome}\nenforcement={'pass' if passed else 'fail'}"
              f"\nsarif={sarif}\nfeedback={feedback}\nprompt={prompt}", file=output)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        print(f"## XP QA Factory\n\nCommit: `{sha}`\n\nEngineering outcome: `{outcome}`\n\n"
              f"Enforcement: `{'pass' if passed else 'fail'}` ({args.mode}). "
              "Certification: not_established. Diagnostic evidence, not proof.", file=summary)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mode", choices=["observe", "strict", "regression"], required=True)
    parser.add_argument("--run-tests", choices=["true", "false"], required=True)
    parser.add_argument("--sarif-budget", type=int, required=True)
    parser.add_argument("--timeout", type=int, required=True)
    parser.add_argument("--image", default="")
    parser.add_argument("--base", default="")
    parser.add_argument("--feedback-limit", type=int, default=20)
    parser.add_argument("--static-policy", choices=["true", "false"], default="false")
    args = parser.parse_args()
    args.static_policy = args.static_policy == "true"
    if args.static_policy and (not args.image or args.run_tests == "true"):
        parser.error("Static policy derivation requires an image and disabled runtime tests")
    if not 1 <= args.sarif_budget <= 5000 or not 1 <= args.timeout <= 7200:
        parser.error("SARIF budget or evaluation timeout outside supported bounds")
    if not 1 <= args.feedback_limit <= 100:
        parser.error("Feedback limit must be 1..100")
    if args.mode == "regression" and not (args.image and SHA.fullmatch(args.base)):
        parser.error("Regression mode requires an immutable image and a full base commit SHA")
    workspace = args.workspace.resolve()
    project = (workspace / args.project).resolve()
    prefix = project.relative_to(workspace).as_posix()
    if args.policy.is_absolute() or ".." in args.policy.parts or args.policy == Path("."):
        parser.error("Policy must be an explicit repository-relative file")
    policy = workspace / args.policy
    if not (args.base and args.image):
        policy = policy.resolve(strict=True)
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
    if args.image:
        try:
            with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
                work = Path(temp)
                work.chmod(0o755)
                if args.base:
                    # Read the exact base blob, including when the PR deletes the policy.
                    relative = policy.relative_to(workspace)
                    if not SHA.fullmatch(args.base):
                        raise ValueError("Invalid policy base SHA")
                    spec = f"{args.base}:{relative.as_posix()}"
                    size = int(subprocess.check_output(["git", "-C", str(workspace), "cat-file", "-s", spec]))
                    if not 1 <= size <= 1024 * 1024:
                        raise ValueError("Base policy exceeds bounds")
                    policy = work / "base-policy.yaml"
                    policy.write_bytes(subprocess.check_output(
                        ["git", "-C", str(workspace), "cat-file", "blob", spec]))
                feedback, passed, directory = isolated(args, workspace, sha, policy, work)
                finish(args, sha, feedback, passed, directory, paths, prefix)
                return 0 if passed else 1
        except (OSError, ValueError, KeyError, subprocess.SubprocessError, yaml.YAMLError) as exc:
            (args.output / "evaluation-error.txt").write_text(str(exc), encoding="utf-8")
            emit(args, sha, "inconclusive", False)
            return 1
    policy.relative_to(workspace)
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
    verified = subprocess.run(["xp-qa", "verify-bundle", str(bundle)], check=False).returncode
    if verified == 0 and (bundle / "summary.yaml").is_file():
        feedback = write_feedback(bundle / "summary.yaml", args.output / "feedback",
                                  sha, "candidate_influenced_runtime_diagnostic", project,
                                  args.feedback_limit)
        reported = feedback["outcome"]
        if reported in {"accepted_by_policy", "rejected", "inconclusive"}:
            outcome = reported
    passed = (status, outcome) == (0, "accepted_by_policy") or (
        args.mode == "observe" and (status, outcome) == (1, "rejected")
    )
    if verified == 0 and (bundle / "summary.yaml").is_file():
        finish(args, sha, feedback, passed, args.output / "feedback", paths, prefix)
    else:
        emit(args, sha, outcome, passed)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
