from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

from ...model import Finding


def source_path(root: Path, value: str) -> str:
    path = (root / value).resolve()
    return path.relative_to(root).as_posix() if path.is_relative_to(root) else value


def sarif_findings(data: dict[str, Any], evidence: str, root: Path | None = None) -> tuple[Finding, ...]:
    if data.get("version") != "2.1.0":
        raise ValueError("Expected SARIF 2.1.0")
    findings: list[Finding] = []
    runs: list[dict[str, Any]] = data["runs"]
    for i, run in enumerate(runs):
        results: list[dict[str, Any]] = run.get("results", [])
        for j, record in enumerate(results):
            locations: list[dict[str, Any]] = record.get("locations", [])
            physical: dict[str, Any] = locations[0].get("physicalLocation", {}) if locations else {}
            region: dict[str, Any] = physical.get("region", {})
            message: dict[str, str] = record["message"]
            artifact: dict[str, Any] = physical.get("artifactLocation", {})
            uri = artifact.get("uri")
            if uri is not None and not isinstance(uri, str):
                raise ValueError("SARIF artifact URI must be a string")
            if root is not None and uri:
                parsed = urlsplit(uri)
                if parsed.scheme == "file" and not parsed.netloc:
                    uri = source_path(root, url2pathname(parsed.path))
                elif not parsed.scheme and not parsed.netloc:
                    uri = source_path(root, unquote(parsed.path))
            findings.append(
                Finding(
                    record.get("ruleId"),
                    message.get("text", message.get("markdown", "")),
                    evidence,
                    f"/runs/{i}/results/{j}",
                    uri,
                    region.get("startLine"),
                    region.get("startColumn"),
                    record.get("level"),
                    record,
                )
            )
    return tuple(findings)
