from pathlib import Path
import yaml

from .catalog import definition
from .presentation import e, STYLE, md_text
from .summary import summarize, value_text


def verify_compatibility(before: dict, after: dict) -> dict:
    from ..analytics import compare

    result = compare(before, after)
    identity = before.get("evaluation_identity")
    result["evaluator_identity_equal"] = bool(
        identity and identity == after.get("evaluation_identity")
    )
    result["provider_inventory_equal"] = {p["provider"] for p in before["providers"]} == {
        p["provider"] for p in after["providers"]
    }
    shared = all(
        result[key]
        for key in (
            "policy_equal",
            "environment_equal",
            "factory_equal",
            "scope_equal",
            "evaluator_identity_equal",
            "provider_inventory_equal",
        )
    )
    for provider in result["providers"]:
        provider["comparable"] = shared and provider["comparable"]
    result["comparable"] = (
        bool(result["providers"])
        and shared
        and all(provider["comparable"] for provider in result["providers"])
    )
    return result


def comparison_report(
    before: dict, after: dict, *, verified_comparison: dict | None = None
) -> dict:
    old, new = summarize(before), summarize(after)
    compatibility = {
        p["provider"]: p["comparable"] for p in (verified_comparison or {}).get("providers", [])
    }
    a = {m["id"]: m for p in old["providers"] for m in p["metrics"]}
    b = {m["id"]: m for p in new["providers"] for m in p["metrics"]}
    rows = []
    for key in sorted(a.keys() | b.keys()):
        x, y = a.get(key, {}), b.get(key, {})
        v, w = x.get("value"), y.get("value")
        if type(v) not in (int, float) and type(w) not in (int, float):
            continue
        provider = key.partition(".")[0]
        comparable = (
            compatibility.get(provider, False)
            and type(v) in (int, float)
            and type(w) in (int, float)
        )
        rows.append(
            {
                "metric": key,
                "title": (y or x)["title"],
                "meaning": (y or x)["meaning"],
                "unit": (y or x)["unit"],
                "before": v,
                "after": w,
                "before_ratio": x.get("ratio"),
                "after_ratio": y.get("ratio"),
                "comparable": comparable,
                "delta": w - v if comparable else None,
                "before_status": x.get("status"),
                "after_status": y.get("status"),
                "explanation": (
                    f"{value_text(v)} to {value_text(w)}. "
                    + (
                        "Same reported tool, environment, scope and policy; changed denominators may explain differences."
                        if comparable
                        else "Historical or incompatible runs; no verified delta or improvement claim."
                    )
                ),
            }
        )
    return {
        "schema": "xp-qa-factory/comparison/v1",
        "baseline_source": old["source_manifest_sha256"],
        "candidate_source": new["source_manifest_sha256"],
        "before_outcome": old["outcome"],
        "after_outcome": new["outcome"],
        "compatibility": verified_comparison,
        "metrics": rows,
        "limitations": "Comparison does not establish causality. Comparable means existing bundle comparison checks passed, not independently authenticated evidence. A change in a proxy is not proof of better design.",
    }


def write_comparison(output: Path, comparison: dict) -> None:
    output.mkdir(parents=True, exist_ok=True)
    (output / "comparison.yaml").write_text(
        yaml.safe_dump(comparison, sort_keys=False), encoding="utf-8"
    )
    lines = [
        "# Before and after",
        "",
        comparison["limitations"],
        "",
        f"Policy outcomes: {comparison['before_outcome']} → {comparison['after_outcome']}",
        "",
        "| Metric | Before | After | Verified delta |",
        "| --- | ---: | ---: | ---: |",
    ]
    rows = []
    for m in comparison["metrics"]:
        values = [value_text(m[k]) for k in ("before", "after", "delta")]
        lines.append(
            f"| {md_text(m['title'])} | {' | '.join(md_text(value) for value in values)} |"
        )
        rows.append(
            f"<tr><td><strong>{e(m['title'])}</strong><br>{e(m['metric'])}</td><td>{e(values[0])}</td><td>{e(values[1])}</td><td>{e(values[2])}</td><td>{e(m['explanation'])}<details><summary>Definition and denominators</summary>{e(m['meaning'])}<br>Before: {e(m['before_ratio'])}<br>After: {e(m['after_ratio'])}</details></td></tr>"
        )
    (output / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (output / "comparison.html").write_text(
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\';style-src \'unsafe-inline\'"><title>XP QA | Before and after</title><style>{STYLE}</style></head><body><header><div class="eyebrow">XP QA Factory / Revision comparison</div><h1>Before and after</h1><p>{e(comparison["before_outcome"])} → {e(comparison["after_outcome"])}</p></header><main><article><p>{e(comparison["limitations"])}</p><div class="scroll"><table><thead><tr><th>Metric</th><th>Before</th><th>After</th><th>Verified delta</th><th>Interpretation</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></article></main></body></html>',
        encoding="utf-8",
    )
