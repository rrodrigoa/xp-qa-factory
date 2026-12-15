import json
import sys
from pathlib import Path

from ..model import Context, Result, ToolEvidence
from ..runner import CommandRunner


class GrimpProvider:
    name = "grimp"

    def __init__(self, runner: CommandRunner) -> None:
        self.runner = runner

    def analyze(self, context: Context) -> Result:
        base = ToolEvidence(
            provider=self.name,
            tool="Grimp",
            evidence_type="structural_measurement",
            establishes="Native static import graph and import line details.",
            limitations="Does not resolve all dynamic imports or evaluate architectural intent.",
        )
        packages = context.options.get("packages", [])
        if not packages:
            return Result(
                **base, version=None, status="not_run", detail="options.packages required"
            )
        script = Path(__file__).with_name("grimp_worker.py")
        args = json.dumps(
            {
                "packages": packages,
                "sources": [
                    str(p.parent if (p / "__init__.py").exists() else p) for p in context.sources
                ],
            }
        )
        run = self.runner.run(context, (sys.executable, "-I", "-B", str(script), args), "grimp")
        try:
            if run.status != "completed" or run.exit_code != 0:
                return Result(
                    **base,
                    version=None,
                    status="unavailable"
                    if run.exit_code == 3
                    else run.status
                    if run.status != "completed"
                    else "error",
                    artifacts=run.artifacts,
                    execution=run.record(),
                    detail=run.detail or "Grimp worker failed; see stderr",
                )
            data = json.loads(run.text())
            if (
                not isinstance(data["modules"], list)
                or not data["modules"]
                or any(p not in data["modules"] for p in packages)
            ):
                raise ValueError("Grimp evidence omits requested packages")
            if not isinstance(data["edges"], list) or any(
                e["importer"] not in data["modules"] or e["imported"] not in data["modules"]
                for e in data["edges"]
            ):
                raise ValueError("Grimp edges disagree with module inventory")
            return Result(
                **base,
                version=data["version"],
                status="completed",
                measurements=data,
                artifacts=run.artifacts,
                execution=run.record(),
            )
        except (ValueError, KeyError, TypeError, OSError) as exc:
            return Result(
                **base,
                version=None,
                status="error",
                artifacts=run.artifacts,
                execution=run.record(),
                detail=str(exc),
            )
