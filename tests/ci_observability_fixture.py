import argparse
from pathlib import Path

import yaml

from xp_qa_factory.engine import Factory
from xp_qa_factory.observability.comparison import (
    comparison_report,
    verify_compatibility,
    write_comparison,
)


def generate(output: Path, scenario: str) -> None:
    output.mkdir(parents=True)
    policy = {
        "schema": 1,
        "sources": ["src"],
        "tests": ["tests"],
        "providers": ["inventory", "architecture"],
        "required": ["inventory", "architecture"],
        "metric_gates": [
            {"provider": "architecture", "metric": "max_classes_per_module", "op": "le", "value": 1}
        ],
    }
    if scenario == "inconclusive":
        policy["metric_gates"][0]["metric"] = "unavailable_fixture_measurement"
    path = output / "policy.yaml"
    path.write_text(yaml.safe_dump(policy), encoding="utf-8")
    reports = []
    for name in ("baseline", "candidate"):
        root = output / (name + "-source")
        (root / "src").mkdir(parents=True)
        (root / "tests").mkdir()
        text = "class A: pass\n"
        if name == "candidate" and scenario == "rejected":
            text += "class B: pass\n"
        (root / "src/x.py").write_text(text, encoding="utf-8")
        reports.append(Factory().analyze(root, path, output / name))
    compatibility = verify_compatibility(*reports)
    write_comparison(
        output / "comparison", comparison_report(*reports, verified_comparison=compatibility)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("scenario", choices=("accepted", "rejected", "inconclusive"))
    args = parser.parse_args()
    generate(args.output, args.scenario)
