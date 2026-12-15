import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from typing import Any

import yaml

from .integrity import verify_bundle


def _hash(data: dict[str, Any]) -> str:
    return sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def load_report(bundle: Path) -> dict[str, Any]:
    verify_bundle(bundle)
    data = yaml.safe_load((bundle / "report.yaml").read_text())
    if data.get("schema") != "xp-qa-factory/report/v1":
        raise ValueError("Unsupported report schema")
    return data


def _numeric(result: dict[str, Any]) -> dict[str, int | float]:
    values = {}
    for name, value in result["measurements"].items():
        if isinstance(value, dict) and "percent" in value:
            value = value["percent"]
        if type(value) in (int, float):
            values[name] = value
    return values


def compare(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    policy_equal = baseline["policy_sha256"] == candidate["policy_sha256"]
    environment_equal = baseline["environment"] == candidate["environment"]
    factory_equal = baseline["factory_version"] == candidate["factory_version"]
    scope_equal = all(baseline["scope"][k] == candidate["scope"][k] for k in ("sources", "tests"))
    a, b = ({p["provider"]: p for p in report["providers"]} for report in (baseline, candidate))
    records = []
    for name in sorted(a.keys() | b.keys()):
        old, new = a.get(name), b.get(name)
        comparable = bool(
            policy_equal
            and environment_equal
            and factory_equal
            and scope_equal
            and old
            and new
            and old["version"] == new["version"]
            and old["tool"] == new["tool"]
            and old["status"] in ("completed", "findings")
            and new["status"] in ("completed", "findings")
        )
        before, after = _numeric(old) if old else {}, _numeric(new) if new else {}
        metrics = [
            {
                "metric": k,
                "before": before.get(k),
                "after": after.get(k),
                "delta": after[k] - before[k]
                if comparable and k in before and k in after
                else None,
            }
            for k in sorted(before.keys() | after.keys())
        ]
        records.append(
            {
                "provider": name,
                "comparable": comparable,
                "metrics": metrics,
                "before_status": old["status"] if old else None,
                "after_status": new["status"] if new else None,
            }
        )
    return {
        "policy_equal": policy_equal,
        "environment_equal": environment_equal,
        "factory_equal": factory_equal,
        "scope_equal": scope_equal,
        "baseline_source": baseline["source_manifest_sha256"],
        "candidate_source": candidate["source_manifest_sha256"],
        "providers": records,
        "limitations": "No causal claim; different code or test inventories may change denominators. Unauthenticated evidence unless separately verified with trusted public key.",
    }


class FeatureLedger:
    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        records = []
        previous = None
        for line in self.path.read_text().splitlines():
            record = json.loads(line)
            body = {k: v for k, v in record.items() if k != "hash"}
            if body.get("previous") != previous or record.get("hash") != _hash(body):
                raise ValueError("Ledger integrity mismatch")
            records.append(record)
            previous = record["hash"]
        return records

    def append(self, feature: str, specification: str, bundle: Path) -> dict[str, Any]:
        if not feature.strip() or not specification.strip():
            raise ValueError("Feature and approved specification identifiers required")
        report = load_report(bundle)
        verified = verify_bundle(bundle)
        records = self.read()
        prior = [
            r for r in records if (r["feature"], r["specification"]) == (feature, specification)
        ]
        if any(r["bundle"] == verified["manifest_sha256"] for r in prior):
            raise ValueError("Duplicate evaluated bundle")
        if prior and prior[-1]["outcome"] == "accepted_by_policy":
            raise ValueError(
                "Accepted feature/specification already closed; use a new approved scope identifier"
            )
        body = {
            "feature": feature,
            "specification": specification,
            "attempt": len(prior) + 1,
            "source": report["source_manifest_sha256"],
            "policy": report["policy_sha256"],
            "bundle": verified["manifest_sha256"],
            "outcome": report["decision"]["status"],
            "failed_gates": [
                g["name"] for g in report["decision"]["gates"] if g["status"] == "fail"
            ],
            "unknown_gates": [
                g["name"] for g in report["decision"]["gates"] if g["status"] == "unknown"
            ],
            "previous": records[-1]["hash"] if records else None,
        }
        record = dict(body, hash=_hash(body))
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, sort_keys=True) + "\n")
        return record

    def summarize(self) -> dict[str, Any]:
        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for record in self.read():
            groups.setdefault((record["feature"], record["specification"]), []).append(record)
        completed = [v for v in groups.values() if v[-1]["outcome"] == "accepted_by_policy"]
        first = sum(v[0]["outcome"] == "accepted_by_policy" for v in groups.values())
        distribution = Counter(len(v) - 1 for v in completed)
        failures = Counter(g for v in groups.values() for r in v for g in r["failed_gates"])
        return {
            "evaluated_feature_scopes": len(groups),
            "accepted_feature_scopes": len(completed),
            "first_pass_accepted": first,
            "first_pass_yield": 100 * first / len(groups) if groups else None,
            "resubmissions_per_accepted_feature": sum(len(v) - 1 for v in completed)
            / len(completed)
            if completed
            else None,
            "resubmission_distribution": dict(sorted(distribution.items())),
            "failed_gate_counts": dict(sorted(failures.items())),
            "limitations": "Counts submitted bundles, not all agent iterations or confirmed corrective rework. No human intervention or escaped-defect data. Single writer; external immutable storage required to detect truncation and unauthorized rewriting.",
        }
