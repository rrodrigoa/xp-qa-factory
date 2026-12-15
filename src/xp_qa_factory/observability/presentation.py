from html import escape
import json
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

import yaml

from .summary import summarize, value_text

FILES = ("report.html", "summary.md", "summary.yaml")
PRESENTATION = "xp-qa-factory/presentation/v1"


def presentation_files(report: dict) -> set[str]:
    marker = report.get("presentation")
    if marker is None:
        return set()
    if marker != PRESENTATION:
        raise ValueError("Unsupported presentation schema")
    return set(FILES)


STYLE = """.row{flex-wrap:wrap}.row>*{min-width:0;overflow-wrap:anywhere}.tile{min-width:0;overflow-wrap:anywhere}a:focus-visible,summary:focus-visible{outline:3px solid #14618e;outline-offset:3px}*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:#f3f6fa;color:#17283d;font:15px/1.55 system-ui,sans-serif}header{background:#10273e;color:#fff;padding:40px 5% 32px}header p{max-width:800px;color:#c5d6e7}h1{font-size:36px;letter-spacing:-1px;margin:8px 0}h2{font-size:24px;letter-spacing:-.4px;margin:0 0 16px}h3{margin:0 0 8px;font-size:18px}h4{margin:16px 0 6px}p{margin:8px 0 12px}main{max-width:1240px;margin:auto;padding:26px 24px 60px}nav{position:sticky;top:0;background:#fff;z-index:3;border-bottom:1px solid #dce4ed;padding:12px 5%;display:flex;flex-wrap:wrap;gap:18px;font-size:13px}a{color:#14618e;text-underline-offset:3px}nav a{font-weight:600;text-decoration:none}section{scroll-margin-top:80px;margin-bottom:32px}article,details.panel{background:#fff;border:1px solid #dce4ed;border-radius:12px;padding:20px;margin:12px 0;box-shadow:0 2px 6px #152a4010}.eyebrow{font-size:12px;letter-spacing:1.4px;font-weight:700;text-transform:uppercase}.muted{color:#576b80}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}.tile{background:#fff;border:1px solid #dce4ed;border-radius:10px;padding:18px}.number{font-size:32px;font-weight:700;line-height:1.2;font-variant-numeric:tabular-nums}.pass{color:#08704b}.fail{color:#b22936}.unknown{color:#946300}.observed,.not_required{color:#50657a}.state{font-weight:700;text-transform:uppercase;font-size:12px;letter-spacing:.4px}.bar{height:11px;background:#e5ebf2;border-radius:4px;position:relative;margin:9px 0 5px}.fill{height:100%;border-radius:4px;background:#537ea1}.fill.fail{background:#c45b54}.fill.pass{background:#168664}.marker{position:absolute;top:-3px;height:17px;border-left:2px solid #17283d}.row{display:flex;justify-content:space-between;gap:12px;align-items:baseline}.metric{border-top:1px solid #e4eaf0;padding:12px 0}.small{font-size:13px}.tag{display:inline-block;background:#eef3f7;border-radius:5px;padding:3px 8px;margin:2px 4px 2px 0;font-size:12px}summary{cursor:pointer;font-weight:650}details{margin:10px 0}details>div{padding-top:10px}.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:9px 10px;text-align:left;border-bottom:1px solid #e4eaf0;vertical-align:top}th{background:#edf3f8;white-space:nowrap}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#edf3f8;padding:12px;border-radius:7px;font:12px/1.5 ui-monospace,monospace}code{overflow-wrap:anywhere} .finding{border-top:1px solid #e0e7ef;padding:12px 0}.step{font-size:12px;font-weight:700;color:#607990;letter-spacing:1px;text-transform:uppercase}.hot{font-weight:650}.links{display:flex;flex-wrap:wrap;gap:12px}footer{border-top:1px solid #dce4ed;padding-top:16px;color:#576b80}@media(max-width:650px){header{padding:26px 18px}h1{font-size:28px}main{padding:18px 12px}article,details.panel{padding:14px}nav{gap:10px;position:static}.grid{grid-template-columns:1fr 1fr}}@media print{nav{display:none}body{background:white}article{box-shadow:none}}"""


def e(value: Any) -> str:
    return escape(str(value) if value is not None else "Not established", quote=True)


def raw(value: Any) -> str:
    return "<pre>" + e(json.dumps(value, indent=2, ensure_ascii=False, default=str)) + "</pre>"


def status(value: str) -> str:
    css = {
        "pass": "pass",
        "fail": "fail",
        "unknown": "unknown",
        "rejected": "fail",
        "accepted_by_policy": "pass",
        "inconclusive": "unknown",
    }.get(value, "observed")
    return f'<span class="state {css}">{e(value.replace("_", " "))}</span>'


def evidence_link(name: Any, output: Path) -> str:
    if not isinstance(name, str) or not name:
        return "No artifact named"
    rel = PurePosixPath(name)
    target = output / name
    if (
        rel.is_absolute()
        or ".." in rel.parts
        or "\\" in name
        or ":" in name
        or not target.is_file()
        or not target.resolve().is_relative_to(output.resolve())
    ):
        return e(name) + " (not bundled here)"
    return f'<a href="{e(quote(name, safe="/"))}">{e(name)}</a>'


def metric_html(m: dict, compact: bool = False) -> str:
    val = m["value"]
    unit = "%" if m["unit"] == "%" and val is not None else ""
    out = f'<div class="metric"><div class="row"><strong>{e(m["title"])}</strong><strong>{e(value_text(val))}{unit} Â· {status(m["status"])}</strong></div>'
    if m["unit"] == "%" and type(val) in (int, float) and 0 <= val <= 100:
        css = m["status"] if m["status"] in ("pass", "fail") else ""
        gate = m.get("policy_gate") or {}
        required = gate.get("required")
        marker = (
            f'<span class="marker" style="left:{min(required, 99.5)}%" title="Policy target {required}%"></span>'
            if type(required) in (int, float) and 0 <= required <= 100
            else ""
        )
        out += f'<div class="bar" role="img" aria-label="{val:.2f} percent"><div class="fill {css}" style="width:{val}%"></div>{marker}</div>'
    if compact:
        return out + "</div>"
    return (
        out
        + f'<p>{e(m["explanation"])}</p><details><summary class="small">Interpretation and next action</summary><div><p>{e(m["next_action"])}</p>{raw(m["source"])}</div></details></div>'
    )


def finding_html(f: dict, output: Path) -> str:
    ev = f["evidence"]
    return f'<div class="finding" id="{e(f["id"])}"><strong>{e(f["location"])}</strong> <span class="tag">{e(f["group"])}</span><p>{e(f["explanation"])}</p><p class="small"><strong>Suggested investigation:</strong> {e(f["next_action"])}</p><p class="small">Evidence: {evidence_link(ev["artifact"], output)} <code>{e(ev["pointer"])}</code></p><details><summary class="small">Native record</summary>{raw(f["native"])}</details></div>'


def design_html(design: dict) -> str:
    rows = sorted(
        design["modules"], key=lambda m: (-m["classes"], -m["max_function_span"], m["module"])
    )
    body = '<h4>Package distribution</h4><p class="muted">Python modules by parent directory. Counts are structural observations, not automatic design defects.</p>'
    for folder, count in design["directories"].items():
        body += f'<div class="row"><code>{e(folder)}</code><strong>{count}</strong></div><div class="bar"><div class="fill" style="width:{100 * count / max(design["directories"].values()):.2f}%"></div></div>'
    body += '<h4>Module design observations</h4><div class="scroll"><table><thead><tr><th>Module</th><th>Classes</th><th>Free functions</th><th>Longest function</th><th>Fan-out</th></tr></thead><tbody>'
    for m in rows:
        body += f"<tr><td><details><summary>{e(m['module'])}</summary><div>Classes: {e(', '.join(m['class_names']))}<br>Evidence: <code>{e(m['evidence_pointer'])}</code>{raw({'functions': m['functions'], 'classes': m['class_records'], 'cohesion_components': m['cohesion_components']})}</div></details></td><td>{m['classes']}</td><td>{m['top_level_functions']}</td><td>{m['max_function_span']} lines</td><td>{m['fan_out']}</td></tr>"
    return (
        body
        + '</tbody></table></div><p class="muted">Receiver-attribute components are syntactic, not LCOM4 or proof of cohesion. Classes with related data or protocol definitions may appropriately share a module.</p>'
    )


def provider_html(p: dict, output: Path, index: int) -> str:
    name = p["provider"]
    body = f'<article id="provider-{index}"><div class="row"><h3>{e(name)} Â· {e(p["tool"])}</h3>{status(p["policy_status"])}</div><p>{e(p["explanation"])}</p><p class="small muted">Version: {e(p["version"])} Â· {len(p["findings"])} native or derived records</p>'
    body += (
        "<details><summary>Measurements and definitions</summary>"
        + "".join(metric_html(m) for m in p["metrics"])
        + "</details>"
    )
    if p["design_details"]:
        body += design_html(p["design_details"])
    lookup = {f["id"]: f for f in p["findings"]}
    for g in p["groups"]:
        body += (
            f"<details><summary>{e(g['label'])} Â· {g['count']} records</summary><div><p>{e(g['explanation'])}</p><p>{e(g['next_action'])}</p>"
            + "".join(finding_html(lookup[i], output) for i in g["finding_ids"])
            + "</div></details>"
        )
    body += (
        "<details><summary>Raw measurements, execution and evidence inventory</summary>"
        + raw(p["execution"])
        + raw(p["raw_measurements"])
    )
    for a in p["artifacts"]:
        body += f'<p class="small">{evidence_link(a["path"], output)} Â· <code>{e(a["sha256"])}</code></p>'
    return body + "</details></article>"


def render_html(summary: dict, output: Path) -> str:
    counts = summary["gate_counts"]
    parts = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'"><title>XP QA Factory | Engineering assurance</title><style>',
        STYLE,
        '</style></head><body><header><div class="eyebrow">XP QA Factory / Engineering assurance</div><h1>Software quality observability</h1><p>',
        e(summary["executive_summary"]),
        '</p><p class="small">',
        e(
            summary.get("historical_context")
            or "Generated from the current verification report. No overall quality score."
        ),
        '</p></header><nav><a href="#overview">01 Overview</a><a href="#blockers">02 What needs attention</a><a href="#providers">03 Drill down</a><a href="#evidence">04 Evidence & scope</a></nav><main><section id="overview"><div class="step">01 / Decision</div><h2>Engineering overview</h2><div class="grid">',
    ]
    for label, key in [
        ("Passed gates", "pass"),
        ("Failed gates", "fail"),
        ("Unknown gates", "unknown"),
    ]:
        parts.append(
            f'<div class="tile"><div class="muted">{label}</div><div class="number {key}">{counts.get(key, 0)}</div></div>'
        )
    parts.append(
        f'<div class="tile"><div class="muted">Policy outcome</div><div>{status(summary["outcome"])}</div></div></div>'
    )
    parts.append("<article><h3>Coverage at a glance</h3>")
    for p in summary["providers"]:
        if p["provider"] == "coverage":
            parts.extend(
                metric_html(m, compact=True) for m in p["metrics"] if m["ratio"] is not None
            )
    parts.append('</article><article><h3>Provider navigation</h3><div class="grid">')
    for i, p in enumerate(summary["providers"]):
        parts.append(
            f'<div><a href="#provider-{i}">{e(p["provider"])}</a><div class="small">{status(p["policy_status"])} Â· {len(p["findings"])} records</div></div>'
        )
    parts.append(
        '</div></article></section><section id="blockers"><div class="step">02 / Priorities</div><h2>Why the policy did not pass</h2>'
    )
    indexes = {p["provider"]: i for i, p in enumerate(summary["providers"])}
    for b in summary["blockers"]:
        link = (
            f'<a href="#provider-{indexes[b["provider"]]}">Drill into provider</a>'
            if b["provider"] in indexes
            else ""
        )
        groups = "".join(
            f'<span class="tag">{e(g["label"])} Â· {g["count"]}</span>' for g in b["finding_groups"]
        )
        parts.append(
            f'<article><div class="row"><h3>{e(b["gate"])}</h3>{status(b["status"])}</div><p>{e(b["explanation"])}</p>{groups}<p><strong>Next action:</strong> {e(b["next_action"])}</p><p><strong>Establishes:</strong> {e(b["establishes"])}</p><p><strong>Limitations:</strong> {e(b["limitations"])}</p>{link}</article>'
        )
    if not summary["blockers"]:
        parts.append(
            "<p>No failed or unknown configured gates were recorded. This is not proof of correctness.</p>"
        )
    parts.append(
        '</section><section id="providers"><div class="step">03 / Analysis</div><h2>Provider metrics and individual findings</h2>'
    )
    parts.extend(provider_html(p, output, i) for i, p in enumerate(summary["providers"]))
    parts.append(
        '</section><section id="evidence"><div class="step">04 / Provenance</div><h2>Evidence, scope and limitations</h2><article>'
    )
    parts.append(
        f'<p>{e(summary["attribution"])}</p><p>{e(summary["trust_boundary"])}</p><div class="links">'
    )
    parts.extend(
        evidence_link(name, output)
        for name in ("summary.yaml", "summary.md", "report.yaml", "report.md")
    )
    parts.append(
        "</div>"
        + raw(
            {
                k: summary[k]
                for k in (
                    "source_manifest_sha256",
                    "policy_sha256",
                    "environment",
                    "scope",
                    "gates",
                )
            }
        )
        + "</article></section><footer>XP QA Factory Â· Evidence-driven engineering Â· Native observations are not universal quality judgments.</footer></main></body></html>"
    )
    return "".join(parts)


def md_text(value):
    text = (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", " ")
        .replace("\r", " ")
    )
    for marker in ("\\", "`", "*", "_", "[", "]", "!", "#", "|"):
        text = text.replace(marker, "\\" + marker)
    return text


def render_markdown(summary: dict) -> str:
    lines = [
        "# Engineering quality summary",
        "",
        md_text(summary["executive_summary"]),
        "",
        md_text(summary["attribution"]),
        "",
        "## What needs attention",
        "",
    ]
    for b in summary["blockers"]:
        lines += [
            f"### {md_text(b['gate'])} â€” {b['status']}",
            "",
            md_text(b["explanation"]),
            "",
            "Suggested investigation: " + md_text(b["next_action"]),
            "",
        ]
    for p in summary["providers"]:
        lines += [f"## {md_text(p['provider'])}", "", md_text(p["explanation"]), ""]
        lines += [
            "- " + md_text(m["explanation"]) + " Next action: " + md_text(m["next_action"])
            for m in p["metrics"]
        ]
        lines += ["", "### Finding groups", ""]
        lines += [f"- {md_text(g['label'])}: {g['count']} records" for g in p["groups"]]
        lines += ["", "### Individual evidence", ""]
        for f in p["findings"]:
            lines += [
                "- "
                + md_text(f["explanation"])
                + " Suggested investigation: "
                + md_text(f["next_action"])
                + " Evidence: "
                + md_text(f["evidence"]["artifact"])
                + " "
                + md_text(f["evidence"]["pointer"])
            ]
    lines += [
        "",
        "## Trust boundary",
        "",
        md_text(summary["trust_boundary"]),
        "",
        "For full native payloads and architecture observations, see summary.yaml and report.html.",
        "",
    ]
    return "\n".join(lines)


def write_presentation(output: Path, report: dict) -> None:
    summary = summarize(report)
    (output / "summary.yaml").write_text(
        yaml.safe_dump(summary, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    (output / "summary.md").write_text(render_markdown(summary), encoding="utf-8")
    (output / "report.html").write_text(render_html(summary, output), encoding="utf-8")
