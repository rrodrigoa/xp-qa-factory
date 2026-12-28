import argparse
import json
import sys
from pathlib import Path

from .analytics import FeatureLedger, compare, load_report
from .engine import Factory
from .integrity import sign_bundle, verify_bundle
from .handoff.onboarding import command_argv, explain, propose
from .handoff.repair import repair


def main(argv: list[str] | None = None) -> int:
    actual = sys.argv[1:] if argv is None else argv
    if actual and actual[0] in ("init", "explain", "repair"):
        return operator_command(actual)
    if actual and actual[0] in (
        "verify-bundle",
        "sign-bundle",
        "compare",
        "record-feature",
        "feature-metrics",
    ):
        return auxiliary(actual)
    parser = argparse.ArgumentParser(
        prog="xp-qa",
        description="Collect native engineering evidence and evaluate an explicit policy.",
    )
    parser.add_argument("project", type=Path)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--run-tests",
        action="store_true",
        help="Permit execution of candidate Python tests; use an isolated environment",
    )
    args = parser.parse_args(argv)
    try:
        report = Factory().analyze(args.project, args.policy, args.output, run_tests=args.run_tests)
    except (ValueError, OSError) as exc:
        print(f"xp-qa: {exc}", file=sys.stderr)
        return 2
    status = report["decision"]["status"]
    print(f"{status}: {args.output / 'report.yaml'}")
    return {"accepted_by_policy": 0, "rejected": 1, "inconclusive": 2}[status]


def operator_command(argv: list[str]) -> int:
    command = argv[0]
    parser = argparse.ArgumentParser(prog=f"xp-qa {command}")
    if command == "init":
        parser.add_argument("project", nargs="?", type=Path, default=Path("."))
        parser.add_argument("--output", type=Path, default=Path("xpqa-policy.proposed.yaml"))
        parser.add_argument("--type", choices=("python", "javascript", "typescript"), default="python")
        parser.add_argument("--source", action="append", default=[])
    elif command == "explain":
        parser.add_argument("id")
        parser.add_argument("--feedback", type=Path, required=True)
    else:
        parser.add_argument("project", type=Path)
        parser.add_argument("--feedback", type=Path, required=True)
        parser.add_argument("--state", type=Path, required=True)
        parser.add_argument("--agent", type=command_argv, required=True)
        parser.add_argument("--rerun", type=command_argv, required=True)
        parser.add_argument("--max-iterations", type=int, default=3)
        parser.add_argument("--until-clear", action="store_true",
                            help="Consume fresh feedback after each rejected rerun")
        parser.add_argument("--work-item")
        parser.add_argument("--actor", default="github-actions[bot]")
    args = parser.parse_args(argv[1:])
    try:
        if command == "init":
            propose(args.project, args.output, args.type, args.source)
            print(f"Proposed policy: {args.output}")
        elif command == "explain":
            print(json.dumps(explain(args.feedback, args.id), indent=2))
        else:
            for _ in range(max(1, args.max_iterations)):
                receipt, status = repair(
                    args.project, args.feedback, args.state, args.agent, args.rerun,
                    args.max_iterations, args.work_item, args.actor,
                )
                print(json.dumps(receipt, indent=2))
                if status != 1 or not args.until_clear:
                    return status
            return 1
        return 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(f"xp-qa: {exc}", file=sys.stderr)
        return 2


def auxiliary(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="xp-qa " + argv[0])
    command = argv[0]
    if command in ("verify-bundle", "sign-bundle", "record-feature"):
        parser.add_argument("bundle", type=Path)
    if command == "verify-bundle":
        parser.add_argument("--public-key", type=Path)
    if command == "sign-bundle":
        parser.add_argument("--private-key", type=Path, required=True)
    if command == "compare":
        parser.add_argument("baseline", type=Path)
        parser.add_argument("candidate", type=Path)
    if command in ("record-feature", "feature-metrics"):
        parser.add_argument("--ledger", type=Path, required=True)
    if command == "record-feature":
        parser.add_argument("--feature", required=True)
        parser.add_argument("--specification", required=True)
    args = parser.parse_args(argv[1:])
    try:
        if command == "verify-bundle":
            data = verify_bundle(args.bundle, args.public_key)
        elif command == "sign-bundle":
            sign_bundle(args.bundle, args.private_key)
            data = {"signature": str(args.bundle / "bundle-manifest.sig")}
        elif command == "compare":
            data = compare(load_report(args.baseline), load_report(args.candidate))
        elif command == "record-feature":
            data = FeatureLedger(args.ledger).append(args.feature, args.specification, args.bundle)
        else:
            data = FeatureLedger(args.ledger).summarize()
        print(json.dumps(data, indent=2, sort_keys=True))
        return 0
    except Exception as exc:
        print(f"xp-qa: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
