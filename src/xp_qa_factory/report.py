from pathlib import Path
from typing import Any

import yaml

from .observability.presentation import PRESENTATION, write_presentation
from .observability.identity import evaluation_identity


def _text(value: Any) -> str:
    text = (
        str(value)
        .replace("\\", "\\\\")
        .replace("&", "&amp;")
        .replace("\r", " ")
        .replace("\n", " ")
        .replace("|", "\\|")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("`", "&#96;")
    )
    for marker in ("[", "]", "!", "*", "_", "#"):
        text = text.replace(marker, "\\" + marker)
    return text


def write_reports(output: Path, report: dict[str, Any]) -> None:
    report["evaluation_identity"] = evaluation_identity()
    report["presentation"] = PRESENTATION
    (output / "report.yaml").write_text(
        yaml.safe_dump(report, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    lines = [
        "# XP QA Factory report",
        "",
        f"Policy outcome: **{report['decision']['status']}**",
        "",
        f"Source manifest SHA-256: `{report['source_manifest_sha256']}`",
        "",
        "A completed analyzer is not a proof of software correctness. See each provider's scope and limitations.",
        "",
        "## Providers",
        "",
        "| Provider | Tool | Status | Records |",
        "| --- | --- | --- | ---: |",
    ]
    for r in report["providers"]:
        lines.append(
            f"| {_text(r['provider'])} | {_text(r['tool'])} | {r['status']} | {len(r['findings'])} |"
        )
    lines += ["", "## Policy decisions", ""]
    for gate in report["decision"]["gates"]:
        lines.append(f"- **{gate['status']}** — {_text(gate['name'])}: {_text(gate['reason'])}")
    for r in report["providers"]:
        lines += [
            "",
            f"## {_text(r['provider'])}",
            "",
            f"Tool version: {_text(r['version'])}",
            "",
            f"**Establishes:** {_text(r['establishes'])}",
            "",
            f"**Limitations:** {_text(r['limitations'])}",
            "",
        ]
        if r["detail"]:
            lines.append(_text(r["detail"]))
        for key, value in r["measurements"].items():
            if isinstance(value, dict) and {"covered", "total", "percent"} <= value.keys():
                pct = value["percent"]
                lines.append(
                    f"- {_text(key)}: {value['covered']}/{value['total']} ({pct:.2f}%)"
                    if pct is not None
                    else f"- {_text(key)}: not applicable (empty denominator)"
                )
            elif isinstance(value, (str, int, float, bool)):
                lines.append(f"- {_text(key)}: {_text(value)}")
            elif key == "integrity_errors" and value:
                lines.extend(f"- Reconciliation: {_text(item)}" for item in value)
            elif key == "architecture":
                lines.extend(
                    f"- Import cycle: {_text(', '.join(component))}"
                    for component in value["cycles"]
                )
                for module, details in value["modules"].items():
                    for cls in details["classes"]:
                        components = cls["shared_receiver_attribute_components"]
                        lines.append(
                            f"- Receiver-attribute components: {_text(module)}.{_text(cls['name'])}: {len(components)} (syntactic observation)"
                        )
            elif key == "graph":
                lines.append(
                    f"- Static graph: {len(value['nodes'])} nodes; {len(value['edges'])} import observations"
                )
                lines.extend(
                    f"- Strongly connected component: {_text(', '.join(component))}"
                    for component in value["strongly_connected_components"]
                )
        if r["findings"]:
            lines += [
                "",
                "| Location | Native rule | Evidence / observation |",
                "| --- | --- | --- |",
            ]
            for f in r["findings"]:
                location = f"{f['file'] or ''}:{f['line'] or ''}" if f["file"] else "—"
                lines.append(
                    f"| {_text(location)} | {_text(f['native_rule'] or '—')} | {_text(f['message'])} ({_text(f['evidence_path'])}{_text(f['pointer'])}) |"
                )
        lines += ["", "Raw evidence:"]
        for a in r["artifacts"]:
            lines.append(f"- `{_text(a['path'])}` — SHA-256 `{a['sha256']}`")
    lines += ["", "## Trust boundary", "", _text(report["trust_boundary"]), ""]
    (output / "report.md").write_text("\n".join(lines), encoding="utf-8")
    write_presentation(output, report)
