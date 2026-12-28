import json
from pathlib import Path
from typing import cast

import yaml


def propose(project: Path, output: Path, project_type: str, sources: list[str]) -> None:
    if not project.is_dir():
        raise ValueError("Project directory does not exist")
    if not sources:
        sources = ["src"] if (project / "src").is_dir() else ["."]
    policy: dict[str, object] = {"schema": 1, "sources": sources, "tests": []}
    if project_type == "python":
        policy.update({
            "providers": ["inventory", "ruff"],
            "required": ["inventory", "ruff"],
            "options": {"ruff_select": ["E9", "F"]},
        })
    else:
        policy.update({
            "file_extensions": [".ts", ".tsx"] if project_type == "typescript" else [".js", ".jsx"],
            "providers": ["eslint"],
            "required": ["eslint"],
            "external": [{
                "name": "eslint",
                "tool": "ESLint with a SARIF formatter",
                "version_argv": ["/opt/qa/bin/eslint", "--version"],
                "argv": ["/opt/qa/bin/eslint", "--no-config-lookup", "--config",
                         "/opt/qa/eslint.config.mjs", "--format", "/opt/qa/sarif.cjs", *sources],
                "format": "sarif",
                "success_codes": [0],
                "finding_codes": [1],
                "establishes": "Native lint diagnostics under the configured ESLint rules.",
                "limitations": "Requires an operator-provisioned executable, config and formatter.",
            }],
        })
    with output.open("x", encoding="utf-8") as stream:
        stream.write("# Proposed policy. Review scope, tooling and gates before approval.\n")
        yaml.safe_dump(policy, stream, sort_keys=False)


def explain(path: Path, finding_id: str) -> dict[str, object]:
    if path.stat().st_size > 25 * 1024 * 1024:
        raise ValueError("Feedback exceeds 25 MiB")
    with path.open(encoding="utf-8") as stream:
        raw = yaml.safe_load(stream)
    feedback = cast(dict[str, object], raw) if isinstance(raw, dict) else {}
    if feedback.get("schema") != "xp-qa-factory/agent-feedback/v1":
        raise ValueError("Expected XP QA agent-feedback.yaml")
    findings = cast(list[dict[str, object]], feedback["findings"])
    matches = [
        {key: finding[key] for key in (
            "id", "provider", "native_rule", "location", "explanation", "action", "validation", "evidence"
        )}
        for finding in findings if finding["id"] == finding_id
    ]
    if not matches:
        raise ValueError("Unknown finding ID")
    return {"finding_id": finding_id, "occurrences": matches}


def command_argv(value: str) -> list[str]:
    values = json.loads(value)
    if not isinstance(values, list) or not values:
        raise ValueError("Expected a JSON array of command arguments")
    args: list[str] = []
    for item in cast(list[object], values):
        if not isinstance(item, str) or not item or "\0" in item:
            raise ValueError("Expected nonempty command arguments without NUL characters")
        args.append(item)
    return args
