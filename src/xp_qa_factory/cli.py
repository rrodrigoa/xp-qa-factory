import argparse
import json
import sys
from pathlib import Path

from .analytics import FeatureLedger, compare, load_report
from .engine import Factory
from .integrity import sign_bundle, verify_bundle


def main(argv: list[str] | None = None) -> int:
    actual = sys.argv[1:] if argv is None else argv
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
