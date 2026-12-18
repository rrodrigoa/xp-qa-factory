import hashlib
import json
import subprocess
from pathlib import Path, PurePosixPath
from urllib.parse import quote
from typing import Any

from feedback import diagnostic_identity_text


def tracked_paths(root: Path, commit: str) -> set[str]:
    output = subprocess.check_output(
        ["git", "-C", str(root), "ls-tree", "-rz", "--full-tree", commit]
    )
    return {
        path.decode("utf-8")
        for entry in output.split(b"\0") if entry
        for mode, path in [entry.split(b"\t", 1)]
        if mode.startswith((b"100644 ", b"100755 "))
    }


def export_sarif(
    feedback: dict[str, Any], paths: set[str], budget: int, prefix: str = ""
) -> dict[str, Any]:
    if not 1 <= budget <= 5000:
        raise ValueError("SARIF result budget must be 1..5000")
    rules: dict[str, dict[str, Any]] = {}
    results = []
    for finding in feedback["findings"]:
        location = finding.get("location") or {}
        relative = location.get("path")
        line = location.get("line")
        if not relative or not isinstance(line, int) or not 1 <= line <= 2147483647:
            continue
        path = (PurePosixPath(prefix) / relative).as_posix()
        if path not in paths:
            continue
        provider = finding["provider"]
        rule = f"{provider}/{finding.get('native_rule') or finding['kind']}"
        rules.setdefault(rule, {"id": rule, "shortDescription": {"text": rule}})
        region = {"startLine": line}
        column = location.get("column")
        if isinstance(column, int) and 1 <= column <= 2147483647:
            region["startColumn"] = column
        message = finding["explanation"]
        identity = [rule, path, finding.get("symbol"), diagnostic_identity_text(finding)]
        fingerprint = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
        severity = str(finding.get("native_severity") or "").lower()
        level = severity if severity in {"error", "warning", "note"} else "note"
        results.append({
            "ruleId": rule,
            "message": {"text": message or rule},
            "level": level,
            "locations": [{"physicalLocation": {
                "artifactLocation": {"uri": quote(path)}, "region": region,
            }}],
            "partialFingerprints": {"xpqaDiagnostic/v1": fingerprint},
            "properties": {
                "occurrence": finding["id"], "provider": provider,
                "nativeSeverity": finding.get("native_severity"),
                "evidence": finding.get("evidence"), "relatedGates": finding["related_gates"],
                "remediation": finding["action"], "verification": finding["validation"],
            },
        })
        if len(results) == budget:
            break
    counts: dict[str, int] = {}
    for result in results:
        key = result["partialFingerprints"]["xpqaDiagnostic/v1"]
        counts[key] = counts.get(key, 0) + 1
    for result in results:
        key = result["partialFingerprints"]["xpqaDiagnostic/v1"]
        if counts[key] > 1:
            result["partialFingerprints"] = {"xpqaOccurrence/v1": result["properties"]["occurrence"]}
    return {
        "$schema": "https://schemastore.azurewebsites.net/schemas/json/sarif-2.1.0-rtm.5.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": "XP QA Factory", "rules": list(rules.values())}},
            "results": results,
        }],
    }
