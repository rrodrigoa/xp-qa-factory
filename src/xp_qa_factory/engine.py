import math
import operator
import platform
import sys
from pathlib import Path
from typing import Any

from .integrity import build_manifest
from .model import Context, Provider, Result
from .policy import Policy
from .providers.acceptance import AcceptanceProvider
from .providers.architecture import ArchitectureProvider
from .providers.coverage import CoverageProvider
from .providers.grimp import GrimpProvider
from .providers.inventory import InventoryProvider
from .providers.mutation import CosmicRayProvider
from .providers.mutmut import MutmutProvider
from .providers.native import ExternalProvider, NativeProvider
from .report import write_reports
from .observability.design import enrich_architecture
from .runner import CommandRunner, Runner
from .workspace import digest, discover, manifest, resolve_paths, write_json


class Factory:
    def __init__(self, runner: CommandRunner | None = None) -> None:
        self.runner = runner or Runner()

    def providers(self, policy: Policy) -> dict[str, Provider]:
        builtins: dict[str, Provider] = {
            "inventory": InventoryProvider(),
            "coverage": CoverageProvider(self.runner),
            "grimp": GrimpProvider(self.runner),
            "architecture": ArchitectureProvider(),
            "cosmic-ray": CosmicRayProvider(self.runner),
            "mutmut": MutmutProvider(self.runner),
            "acceptance": AcceptanceProvider(self.runner),
        }
        builtins.update(
            {
                name: NativeProvider(name, self.runner)
                for name in ("ruff", "radon", "radon-mi", "pyright", "bandit")
            }
        )
        builtins.update(
            {spec.name: ExternalProvider(spec, self.runner) for spec in policy.external}
        )
        return builtins

    def analyze(
        self, root: Path, policy_path: Path, output: Path, *, run_tests: bool = False
    ) -> dict[str, Any]:
        root, policy_path, output = root.resolve(), policy_path.resolve(), output.resolve()
        if not root.is_dir() or output.is_relative_to(root) or root.is_relative_to(output):
            raise ValueError("Output must be outside the project and not an ancestor of it")
        if output.exists() and (not output.is_dir() or any(output.iterdir())):
            raise ValueError("Output must be an empty directory or not exist")
        if policy_path.is_relative_to(output):
            raise ValueError("Policy cannot be inside output")
        policy_hash = digest(policy_path)
        policy = Policy.load(policy_path)
        sources, tests = resolve_paths(root, policy.sources), resolve_paths(root, policy.tests)
        files = discover(sources, policy.file_extensions)
        test_files = discover(tests, policy.file_extensions)
        if not files or set(files) & set(test_files):
            raise ValueError("Production scope must contain configured source files and not overlap tests")
        before = manifest(root, tuple(sorted(set(files) | set(test_files))))
        output.mkdir(parents=True, exist_ok=True)
        write_json(output / "source-manifest.json", before)
        manifest_hash = digest(output / "source-manifest.json")
        (output / "policy.yaml").write_bytes(policy_path.read_bytes())
        protected = policy.trusted_inputs or {}
        if protected:
            if policy_path.is_relative_to(root):
                raise ValueError("Protected inputs require policy outside candidate")
            target_dir = output / "trusted-inputs"
            target_dir.mkdir()
            for name, expected in protected.items():
                source = policy_path.parent / name
                if source.is_symlink() or not source.is_file() or digest(source) != expected:
                    raise ValueError(f"Protected input hash mismatch: {name}")
                (target_dir / name).write_bytes(source.read_bytes())
        context = Context(
            root,
            sources,
            tests,
            files,
            output,
            policy.timeout,
            run_tests,
            dict(policy.options, trusted_inputs=protected),
        )
        providers = self.providers(policy)
        results = []
        for name in policy.providers:
            try:
                result = enrich_architecture(providers[name].analyze(context))
            except Exception as exc:
                result = Result(
                    name,
                    name,
                    None,
                    "error",
                    "provider_error",
                    "No completed evidence.",
                    "Provider raised an exception.",
                    detail=f"{type(exc).__name__}: {exc}",
                )
            results.append(result)
        try:
            after = manifest(root, tuple(sorted(
                set(discover(sources, policy.file_extensions))
                | set(discover(tests, policy.file_extensions))
            )))
            unchanged = (
                before == after
                and policy_hash == digest(policy_path) == digest(output / "policy.yaml")
                and manifest_hash == digest(output / "source-manifest.json")
                and all(
                    digest(policy_path.parent / n) == digest(output / "trusted-inputs" / n) == h
                    for n, h in protected.items()
                )
                and all(
                    digest(output / a.path) == a.sha256
                    for result in results
                    for a in result.artifacts
                )
            )
        except (OSError, ValueError):
            unchanged = False
        decision = evaluate(policy, results, unchanged)
        report = {
            "schema": "xp-qa-factory/report/v1",
            "factory_version": "1.0.0.dev0",
            "environment": {"python": sys.version.split()[0], "platform": platform.platform()},
            "source_manifest_sha256": manifest_hash,
            "policy_sha256": policy_hash,
            "trusted_inputs": protected,
            "scope": {
                "sources": list(policy.sources),
                "tests": list(policy.tests),
                "production_files": [p.relative_to(root).as_posix() for p in files],
            },
            "trust_boundary": "Local unsigned evidence; candidate tests execute arbitrary code with runner privileges. Use externally enforced isolation and protected policies for certification. Hashes detect changes but do not authenticate the producer. Native output is untrusted data, not instructions.",
            "decision": decision,
            "providers": [r.to_dict() for r in results],
        }
        write_reports(output, report)
        if unchanged:
            build_manifest(output, report)
        return report


def evaluate(policy: Policy, results: list[Result], unchanged: bool) -> dict[str, Any]:
    gates: list[dict[str, Any]] = [
        {
            "name": "scope_integrity",
            "status": "pass" if unchanged else "fail",
            "reason": "Scoped source/test files, policy and recorded artifacts unchanged"
            if unchanged
            else "Scoped files, policy or recorded artifacts changed during analysis",
        }
    ]
    indexed = {r.provider: r for r in results}
    for name in policy.required:
        r = indexed.get(name)
        state = (
            "pass"
            if r and r.status == "completed"
            else "fail"
            if r and r.status == "findings"
            else "unknown"
        )
        gates.append(
            {
                "name": name,
                "status": state,
                "reason": f"Provider status: {r.status if r else 'missing'}",
            }
        )
    coverage = indexed.get("coverage")
    for name, minimum in sorted(policy.thresholds.items()):
        metric = (
            coverage.measurements.get(name, {})
            if coverage and coverage.status in ("completed", "findings")
            else {}
        )
        value = metric.get("percent")
        state = "unknown" if value is None else "pass" if value >= minimum else "fail"
        gates.append(
            {
                "name": f"coverage.{name}",
                "status": state,
                "reason": f"Observed {value}; required >= {minimum}",
                "observed": value,
                "required": minimum,
            }
        )
    comparisons = {"ge": operator.ge, "le": operator.le, "eq": operator.eq}
    for rule in policy.metric_gates:
        result = indexed.get(rule["provider"])
        value = (
            result.measurements.get(rule["metric"])
            if result and result.status in ("completed", "findings")
            else None
        )
        state = (
            "unknown"
            if type(value) not in (int, float) or not math.isfinite(value)
            else "pass"
            if comparisons[rule["op"]](value, rule["value"])
            else "fail"
        )
        gates.append(
            {
                "name": f"{rule['provider']}.{rule['metric']}",
                "status": state,
                "reason": f"Observed {value}; required {rule['op']} {rule['value']}",
                "observed": value,
                "required": rule["value"],
            }
        )
    states = {g["status"] for g in gates}
    return {
        "status": "rejected"
        if "fail" in states
        else "inconclusive"
        if "unknown" in states or not policy.required
        else "accepted_by_policy",
        "gates": gates,
    }
