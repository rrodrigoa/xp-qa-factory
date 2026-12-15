import argparse
from pathlib import Path

import yaml

from .comparison import comparison_report, write_comparison, verify_compatibility
from .presentation import write_presentation


def historical_report(data: dict, stage: str) -> dict:
    providers = data["native_records"][stage]
    decision = (
        data["policy"]["decision"] if stage == "final" else {"status": "not_recorded", "gates": []}
    )
    identity = data["identity"]["source_manifest_sha256"] if stage == "final" else None
    return {
        "schema": "engineering-quality/v1",
        "source_manifest_sha256": identity,
        "policy_sha256": data["policy"]["sha256"],
        "environment": None,
        "scope": {"production_files": list(data["measurements"][stage]["inventory"]["files"])},
        "decision": decision,
        "providers": providers,
        "historical_context": f"Historical attached audit, {data['date']}, {stage} snapshot. Not a fresh execution or authenticated current-main result. Original artifact files are not supplied here.",
        "trust_boundary": "Historical report only; original native evidence bundles are not available for independent verification.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render engineering summaries and compare verified bundles."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    render = sub.add_parser("render")
    render.add_argument("report", type=Path)
    render.add_argument("--output", required=True, type=Path)
    compare = sub.add_parser("compare")
    compare.add_argument("baseline", type=Path)
    compare.add_argument("candidate", type=Path)
    compare.add_argument("--output", required=True, type=Path)
    enforce_parser = sub.add_parser("enforce")
    enforce_parser.add_argument("candidate", type=Path)
    enforce_parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    if args.command == "enforce":
        from .ci import enforce

        enforce(args.candidate, args.baseline)
        return 0
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        parser.error("Output must be empty; do not modify an existing evidence bundle")
    if args.command == "render":
        data = yaml.safe_load(args.report.read_text(encoding="utf-8"))
        if data.get("schema") == "engineering-quality/v1":
            before, after = (historical_report(data, stage) for stage in ("baseline", "final"))
            write_presentation(args.output, after)
            write_comparison(args.output, comparison_report(before, after))
        else:
            write_presentation(args.output, data)
    else:
        from ..analytics import load_report

        before, after = load_report(args.baseline), load_report(args.candidate)
        compatibility = verify_compatibility(before, after)
        write_comparison(
            args.output, comparison_report(before, after, verified_comparison=compatibility)
        )
        if not compatibility["comparable"]:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
