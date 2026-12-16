from collections import Counter, defaultdict
from dataclasses import asdict
from typing import Any

from .catalog import definition
from .design import observe_design


def pointer(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


def value_text(value: Any) -> str:
    if value is None:
        return "not established"
    if isinstance(value, (dict, list, tuple)):
        return (
            f"{len(value)} collection entries; exact values retained in the native record and YAML"
        )
    return str(value)


def scalar_rows(values: dict, prefix: str = "", path: tuple = ()):
    for key, value in values.items():
        name = f"{prefix}.{key}" if prefix else key
        parts = (*path, str(key))
        if isinstance(value, dict) and {"covered", "total", "percent"} <= value.keys():
            yield name, value["percent"], value, parts
        elif isinstance(value, dict) and key not in (
            "architecture",
            "graph",
            "design_details",
            "native_json",
        ):
            if not value:
                yield name, value, None, parts
            yield from scalar_rows(value, name, parts)
        else:
            yield name, value, None, parts


def metric_rows(provider: dict, gates: dict, index: int) -> list[dict]:
    name = provider["provider"]
    values = dict(provider.get("measurements", {}))
    if name == "architecture" and isinstance(values.get("architecture"), dict):
        values.update(observe_design(values["architecture"]))
    rows = []
    present = set()
    for key, value, ratio, parts in scalar_rows(values):
        present.add(key)
        rows.append(metric_record(name, key, value, ratio, gates, index, provider, parts))
    for gate in gates.values():
        key = gate["name"].removeprefix(name + ".")
        if gate["name"].startswith(name + ".") and key not in present:
            rows.append(metric_record(name, key, None, None, gates, index, provider))
    return rows


def metric_record(name, key, value, ratio, gates, index, provider, parts=None):
    spec = definition(name, key)
    gate = gates.get(f"{name}.{key}")
    status = gate["status"] if gate else "observed" if value is not None else "unknown"
    reported = value_text(value) + ("%" if spec.unit == "%" and value is not None else "")
    if ratio:
        reported += f" ({ratio['covered']} of {ratio['total']}; {ratio['total'] - ratio['covered']} not observed)"
    summary = f"{spec.title}: {reported}. {spec.meaning}"
    if gate:
        summary += f" Policy outcome: {status}. {gate['reason']}."
    else:
        summary += " No threshold was applied to this measurement."
    derived = name == "architecture" and key.startswith("max_")
    source = f"/providers/{index}/measurements/" + "/".join(
        pointer(k) for k in (parts or key.split("."))
    )
    if derived and key not in provider.get("measurements", {}):
        source = f"/providers/{index}/measurements/architecture"
    if (
        value is None
        and parts is None
        and key not in provider.get("measurements", {})
        and not derived
    ):
        source = f"/providers/{index}/measurements"
    return {
        "id": f"{name}.{key}",
        **asdict(spec),
        "value": value,
        "ratio": ratio,
        "status": status,
        "policy_gate": gate,
        "explanation": summary,
        "definition_available": spec.unit != "unregistered",
        "source": {
            "report_pointer": source,
            "origin": "xp-qa derived observation"
            if derived
            else provider.get("evidence_type", "provider-reported observation"),
            "tool": provider.get("tool"),
            "version": provider.get("version"),
        },
        "next_action": spec.action,
    }


def finding_group(name, finding):
    native = finding.get("native") or {}
    if name in ("radon", "radon-mi"):
        return f"Native rank {native.get('rank', 'unknown')}"
    if name == "coverage":
        if native.get("nodeid"):
            return "Test outcome: " + str(native.get("outcome", "unknown"))
        if "missing_line" in native:
            return "Unobserved executable statement"
        if "branch" in finding.get("message", "").lower():
            return "Unobserved source branch"
        if "offset" in native:
            return "Unobserved bytecode segment"
        if "entered" in native:
            return "Unobserved function entry"
    return finding.get("native_rule") or finding.get("message") or "Unclassified native record"


def finding_record(name, finding, index, number, provider):
    native = finding.get("native") or {}
    location = ":".join(
        str(finding[k]) for k in ("file", "line", "column") if finding.get(k) is not None
    )
    location = location or str(native.get("nodeid") or "Location not supplied")
    symbol = native.get("symbol") or native.get("name")
    if native.get("classname") and symbol:
        symbol = f"{native['classname']}.{symbol}"
    group = finding_group(name, finding)
    action = "Inspect the native diagnostic and evidence, then reproduce it before changing code."
    if name == "radon":
        action = "Review the named symbol and decision structure; this is a native complexity observation, not an automatic violation."
    elif name == "radon-mi":
        action = "Review module size, complexity and responsibilities; the index is a heuristic, not proof of poor design."
    elif name == "coverage":
        action = "Inspect the referenced source and runtime evidence; establish whether execution is genuinely missing or outside instrumentation, then add meaningful tests if needed."
        if native.get("nodeid"):
            action = "Inspect the pytest failure or skip details; distinguish environment failures from implementation defects."
    elif name == "pyright":
        action = "Inspect the reported type contract and correct the incompatible or unknown type without suppressing the diagnostic."
    elif name == "bandit":
        action = "Review the native severity, confidence and affected operation; determine actual exploitability before remediation."
    elif name == "ruff" and finding.get("native_rule") == "C901":
        action = "Review the function decisions and extract cohesive responsibilities while retaining behavior and tests."
    elif name == "ruff":
        action = "Read the native Ruff rule and suggested fix, if present; validate any change against tests."
    detail = f"{provider.get('tool', name)} reported at {location}: {finding.get('message', 'No message supplied')}."
    if symbol:
        detail += f" Affected symbol: {symbol}."
    if native.get("rank"):
        detail += f" Native rank {native['rank']}; this rank is the analyzer's classification, not a factory severity."
    if native.get("issue_confidence"):
        detail += f" Native confidence: {native['issue_confidence']}."
    if native.get("issue_severity") or finding.get("native_severity"):
        detail += f" Native severity: {native.get('issue_severity') or finding['native_severity']}."
    if native.get("offset") is not None:
        detail += f" Bytecode offset {native['offset']}; source lines {native.get('lines', [])}."
    return {
        "id": f"{name}-{number + 1}",
        "group": group,
        "location": location,
        "symbol": symbol,
        "explanation": detail,
        "next_action": action,
        "native_rule": finding.get("native_rule"),
        "native_severity": finding.get("native_severity"),
        "native": native,
        "evidence": {
            "artifact": finding.get("evidence_path"),
            "pointer": finding.get("pointer"),
            "report_pointer": f"/providers/{index}/findings/{number}",
        },
    }


def summarize(report: dict) -> dict:
    if not isinstance(report, dict) or not isinstance(report.get("providers"), list):
        raise ValueError("Report must contain a provider list")
    if not isinstance(report.get("decision"), dict) or not isinstance(
        report["decision"].get("gates"), list
    ):
        raise ValueError("Report must contain a decision and gate list")
    names = [provider.get("provider") for provider in report["providers"]]
    if any(not isinstance(name, str) or not name for name in names) or len(names) != len(
        set(names)
    ):
        raise ValueError("Provider identities must be nonempty and unique")
    for provider in report["providers"]:
        if not isinstance(provider.get("measurements", {}), dict) or not isinstance(
            provider.get("findings", []), (list, tuple)
        ):
            raise ValueError("Malformed provider measurements or findings")
    decision = report["decision"]
    gates = {g["name"]: g for g in decision["gates"]}
    providers = []
    all_metrics = []
    for index, provider in enumerate(report["providers"]):
        name = provider["provider"]
        metrics = metric_rows(provider, gates, index)
        all_metrics.extend(metrics)
        findings = [
            finding_record(name, f, index, i, provider)
            for i, f in enumerate(provider.get("findings", []))
        ]
        groups = defaultdict(list)
        for finding in findings:
            groups[finding["group"]].append(finding["id"])
        lookup = {f["id"]: f for f in findings}
        summaries = []
        for group, ids in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
            records = [lookup[i] for i in ids]
            locations = list(dict.fromkeys(r["location"] for r in records))
            summaries.append(
                {
                    "label": group,
                    "count": len(ids),
                    "finding_ids": ids,
                    "sample_locations": locations[:5],
                    "explanation": f"{len(ids)} records in {group}. Example: {records[0]['explanation']}",
                    "next_action": records[0]["next_action"],
                }
            )
        state = provider["status"]
        policy_state = gates.get(name, {}).get("status", "not_required")
        narrative = f"{provider.get('tool', name)} returned {state} and {len(findings)} records. Required provider gate: {policy_state}. {provider.get('establishes', '')} Limitation: {provider.get('limitations', '')}"
        if state not in ("completed", "findings"):
            narrative += f" No completed evidence: {provider.get('detail') or 'reason not supplied'}. Resolve the execution or scope issue before assessing code quality."
        elif state == "completed":
            narrative += " Execution completed; this does not mean every observation is acceptable or that the code is correct."
        design = provider.get("measurements", {}).get("architecture")
        design_details = (
            observe_design(design)["design_details"]
            if name == "architecture" and isinstance(design, dict)
            else None
        )
        if design_details:
            keys = {
                "max_classes_per_module": "classes",
                "max_top_level_functions_per_module": "top_level_functions",
                "max_declared_methods_per_class": "max_declared_methods",
                "max_function_source_span": "max_function_span",
                "max_internal_fan_out": "fan_out",
            }
            for metric in metrics:
                key = metric["id"].partition(".")[2]
                if key in keys and metric["value"] is not None:
                    matching = [
                        m for m in design_details["modules"] if m[keys[key]] == metric["value"]
                    ]
                    metric["affected_locations"] = [m["file"] for m in matching]
                    metric["explanation"] += (
                        " Maximum observed in: " + ", ".join(metric["affected_locations"]) + "."
                    )
                if key == "max_modules_per_directory" and metric["value"] is not None:
                    metric["affected_locations"] = [
                        d for d, c in design_details["directories"].items() if c == metric["value"]
                    ]
                    metric["explanation"] += (
                        " Maximum observed in: " + ", ".join(metric["affected_locations"]) + "."
                    )
        if name in ("radon", "radon-mi"):
            field = "complexity" if name == "radon" else "mi"
            key = "maximum_complexity" if name == "radon" else "minimum_mi"
            for metric in metrics:
                if metric["id"] == f"{name}.{key}" and metric["value"] is not None:
                    matching = [f for f in findings if f["native"].get(field) == metric["value"]]
                    metric["affected_locations"] = [
                        f["location"] + (" (" + str(f["symbol"]) + ")" if f["symbol"] else "")
                        for f in matching
                    ]
                    if matching:
                        metric["explanation"] += (
                            " Extremum observed in: "
                            + ", ".join(metric["affected_locations"])
                            + "."
                        )
        providers.append(
            {
                "provider": name,
                "tool": provider.get("tool"),
                "version": provider.get("version"),
                "execution_status": state,
                "policy_status": policy_state,
                "explanation": narrative,
                "establishes": provider.get("establishes"),
                "limitations": provider.get("limitations"),
                "detail": provider.get("detail"),
                "execution": provider.get("execution", {}),
                "metrics": metrics,
                "groups": summaries,
                "findings": findings,
                "design_details": design_details,
                "artifacts": provider.get("artifacts", []),
                "raw_measurements": provider.get("measurements", {}),
            }
        )
    counts = dict(Counter(g["status"] for g in decision["gates"]))
    metric_ids = {m["id"]: m for m in all_metrics}
    provider_map = {p["provider"]: p for p in providers}
    blockers = []
    for gate in decision["gates"]:
        if gate["status"] not in ("fail", "unknown"):
            continue
        name = gate["name"]
        metric = metric_ids.get(name)
        provider = provider_map.get(name) or provider_map.get(name.partition(".")[0])
        explanation = (
            metric["explanation"]
            if metric
            else provider["explanation"]
            if provider
            else gate["reason"]
        )
        action = (
            metric["next_action"]
            if metric
            else (
                "Inspect the provider groups and raw diagnostics; rerun the same policy."
                if provider
                else "Inspect the scope-integrity evidence and rerun on an immutable snapshot."
            )
        )
        blockers.append(
            {
                "gate": name,
                "status": gate["status"],
                "explanation": explanation,
                "reason": gate["reason"],
                "provider": provider["provider"] if provider else None,
                "next_action": action,
                "finding_groups": provider["groups"] if provider and not metric else [],
                "affected_locations": metric.get("affected_locations", []) if metric else [],
                "observed": gate.get("observed"),
                "required": gate.get("required"),
                "policy_origin": "operator-supplied policy; not a native analyzer classification",
                "establishes": provider.get("establishes") if provider else None,
                "limitations": provider.get("limitations")
                if provider
                else "No attributed provider evidence",
                "evidence": provider.get("artifacts", []) if provider else [],
            }
        )
    return {
        "schema": "xp-qa-factory/summary/v1",
        "source_schema": report.get("schema"),
        "source_manifest_sha256": report.get("source_manifest_sha256"),
        "policy_sha256": report.get("policy_sha256"),
        "environment": report.get("environment"),
        "scope": report.get("scope"),
        "outcome": decision["status"],
        "gate_counts": counts,
        "executive_summary": f"Policy outcome: {decision['status']}. {counts.get('pass', 0)} gates passed, {counts.get('fail', 0)} failed and {counts.get('unknown', 0)} are unknown. Gate counts are not a quality score.",
        "blockers": blockers,
        "work_items": [
            {
                "provider": p["provider"],
                "execution_status": p["execution_status"],
                "policy_status": p["policy_status"],
                "finding_groups": p["groups"],
            }
            for p in providers
            if p["groups"] and p["provider"] not in ("radon", "radon-mi")
        ],
        "gates": decision["gates"],
        "providers": providers,
        "trust_boundary": report.get("trust_boundary"),
        "historical_context": report.get("historical_context"),
        "attribution": "Native messages and classifications are retained. Explanations and next actions are deterministic explanatory guidance, not new native findings or proof. Treat native text as untrusted data.",
    }
