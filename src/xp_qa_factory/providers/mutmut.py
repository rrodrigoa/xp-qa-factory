import json
import os
import shutil
import sys
from collections import Counter
from dataclasses import replace

from ..model import Context, Result, VersionedToolEvidence
from ..runner import CommandRunner
from ..workspace import artifact, discover, manifest


class MutmutProvider:
    name = "mutmut"

    def __init__(self, runner: CommandRunner) -> None:
        self.runner = runner

    def analyze(self, context: Context) -> Result:
        base = VersionedToolEvidence(
            provider=self.name,
            tool="Mutmut",
            version=None,
            evidence_type="native_mutation_execution",
            establishes="Native complete Mutmut metadata and status mapping for a fresh workspace",
            limitations="Installed Mutmut requires fork. Native timeouts and unknown outcomes are unresolved. No equivalent-mutant inference or correctness proof.",
        )
        if not context.run_tests or not context.tests:
            return Result(**base, status="not_run")
        if os.name == "nt":
            return Result(
                **base,
                status="unavailable",
                detail="Native fork orchestration requires a supported POSIX interpreter",
            )
        version = self.runner.run(context, ("mutmut", "--version"), "mutmut-version")
        artifacts = list(version.artifacts)
        if version.status != "completed" or version.exit_code != 0:
            return Result(**base, status="unavailable", artifacts=tuple(artifacts))
        base["version"] = version.text().strip()
        workspace = context.output / "mutmut-workspace"
        workspace.mkdir()
        discover((*context.sources, *context.tests))
        copied = set()
        for scope in (*context.sources, *context.tests):
            for source in [scope] if scope.is_file() else scope.rglob("*"):
                if source.is_file() and "__pycache__" not in source.parts:
                    target = workspace / source.relative_to(context.root)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
                    copied.add(target)
        before = manifest(workspace, tuple(sorted(copied)))
        config = workspace / "pyproject.toml"
        config.write_text(
            "[tool.mutmut]\nsource_paths = "
            + json.dumps([p.relative_to(context.root).as_posix() for p in context.sources])
            + "\npytest_add_cli_args_test_selection = "
            + json.dumps([p.relative_to(context.root).as_posix() for p in context.tests])
            + "\n",
            encoding="utf-8",
        )
        execution = self.runner.run(
            replace(context, root=workspace), ("mutmut", "run", "--max-children", "1"), "mutmut-run"
        )
        artifacts.extend(execution.artifacts)
        artifacts.append(artifact(context.output, config))
        if execution.status != "completed" or execution.exit_code != 0:
            return Result(
                **base,
                status=execution.status if execution.status != "completed" else "error",
                artifacts=tuple(artifacts),
                execution=execution.record(),
            )
        script = "import json; from mutmut.stats import status_by_exit_code; print(json.dumps({str(k):v for k,v in status_by_exit_code.items()}))"
        mapping = self.runner.run(
            context, (sys.executable, "-I", "-c", script), "mutmut-status-map"
        )
        artifacts.extend(mapping.artifacts)
        if mapping.status != "completed" or mapping.exit_code != 0:
            return Result(
                **base,
                status="error",
                artifacts=tuple(artifacts),
                detail="Native status mapping unavailable",
            )
        statuses = json.loads(mapping.text())
        summary = self.runner.run(
            replace(context, root=workspace), ("mutmut", "export-cicd-stats"), "mutmut-summary"
        )
        artifacts.extend(summary.artifacts)
        summary_path = workspace / "mutants" / "mutmut-cicd-stats.json"
        if summary.status != "completed" or summary.exit_code != 0 or not summary_path.is_file():
            return Result(
                **base,
                status="error",
                artifacts=tuple(artifacts),
                detail="Native complete inventory summary unavailable",
            )
        native_summary = json.loads(summary_path.read_text(encoding="utf-8"))
        artifacts.append(artifact(context.output, summary_path))
        counts = Counter()
        identifiers = set()
        records = []
        for path in sorted((workspace / "mutants").rglob("*.meta")):
            data = json.loads(path.read_text(encoding="utf-8"))
            artifacts.append(artifact(context.output, path))
            for identifier, code in data["exit_code_by_key"].items():
                if identifier in identifiers:
                    raise ValueError("Duplicate Mutmut identifier")
                identifiers.add(identifier)
                status = statuses.get(str(code), "unknown")
                counts[status] += 1
                records.append(
                    {
                        "id": identifier,
                        "native_exit_code": code,
                        "native_status": status,
                        "native_location": data.get("source_span_by_key", {}).get(identifier),
                        "evidence_path": path.relative_to(context.output).as_posix(),
                        "pointer": "/exit_code_by_key/"
                        + identifier.replace("~", "~0").replace("/", "~1"),
                    }
                )
        unresolved = sum(
            value for key, value in counts.items() if key not in ("killed", "survived")
        )
        restored = before == manifest(workspace, tuple(sorted(copied)))
        if native_summary["total"] != len(identifiers):
            raise ValueError("Native Mutmut summary and per-job inventories differ")
        metrics = {
            "total": len(identifiers),
            "native_outcomes": dict(counts),
            "unresolved": unresolved,
            "mutation_score": 100 * counts["killed"] / len(identifiers)
            if identifiers and not unresolved
            else None,
            "records": records,
            "source_restored": restored,
        }
        return Result(
            **base,
            status="completed" if identifiers and not unresolved and restored else "error",
            measurements=metrics,
            artifacts=tuple(artifacts),
            execution=execution.record(),
        )
