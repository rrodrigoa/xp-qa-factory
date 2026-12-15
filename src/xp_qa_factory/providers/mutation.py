import json
import shlex
import shutil
import sys
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..model import Context, Finding, Result
from ..runner import Runner
from ..workspace import artifact, discover, manifest


def cosmic_records(text: str, evidence: str) -> tuple[tuple[Finding, ...], dict[str, Any]]:
    records = [
        (index, json.loads(line)) for index, line in enumerate(text.splitlines(), 1) if line.strip()
    ]
    outcomes: Counter[str] = Counter()
    findings = []
    seen = set()
    for index, record in records:
        native = record
        if isinstance(record, list) and len(record) == 2 and isinstance(record[0], dict):
            work, result = record
            result = result if isinstance(result, dict) else {}
            mutations = work.get("mutations", [])
            mutation = mutations[0] if mutations else {}
            record = {
                "job_id": work.get("job_id"),
                "test_outcome": result.get("test_outcome"),
                "worker_outcome": result.get("worker_outcome"),
                "operator": mutation.get("operator_name"),
                "module": mutation.get("module_path"),
                "line_number": mutation.get("start_pos", [None])[0],
            }
        if (
            not isinstance(record, dict)
            or not isinstance(record.get("job_id"), str)
            or record["job_id"] in seen
        ):
            raise ValueError("Invalid or duplicate Cosmic Ray job")
        seen.add(record["job_id"])
        outcome = record.get("test_outcome")
        worker = record.get("worker_outcome")
        state = (
            outcome
            if worker == "normal"
            and outcome in ("killed", "survived")
            and not (
                isinstance(native, list)
                and isinstance(native[1], dict)
                and native[1].get("output") == "timeout"
            )
            else "unresolved"
        )
        outcomes[state] += 1
        if state != "killed":
            findings.append(
                Finding(
                    record.get("operator"),
                    f"Cosmic Ray test_outcome={outcome}; worker_outcome={worker}",
                    evidence,
                    f"line:{index}",
                    record.get("module"),
                    record.get("line_number"),
                    native={"record": native} if isinstance(native, list) else native,
                )
            )
    evaluated = outcomes["killed"] + outcomes["survived"]
    return tuple(findings), {
        "total": len(records),
        "killed": outcomes["killed"],
        "survived": outcomes["survived"],
        "unresolved": outcomes["unresolved"],
        "mutation_score": 100 * outcomes["killed"] / evaluated if evaluated else None,
    }


class CosmicRayProvider:
    name = "cosmic-ray"

    def __init__(self, runner: Runner) -> None:
        self.runner = runner

    def analyze(self, context: Context) -> Result:
        base = dict(
            provider=self.name,
            tool="Cosmic Ray",
            evidence_type="fault_sensitivity",
            establishes="Native Cosmic Ray outcomes for independently generated mutations.",
            limitations="Only selected operators and scoped files; score excludes unresolved jobs, which prevent completion. Test expectations remain untrusted. Runs candidate code in a disposable copy, not a security sandbox.",
        )
        if not context.run_tests or not context.tests:
            return Result(
                **base,
                version=None,
                status="not_run",
                detail="Explicit candidate execution permission and test paths required",
            )
        ver = self.runner.run(context, ("cosmic-ray", "--version"), "cosmic-version")
        if ver.status != "completed" or ver.exit_code != 0:
            return Result(
                **base,
                version=None,
                status=ver.status if ver.status != "completed" else "error",
                artifacts=ver.artifacts,
                execution=ver.record(),
            )
        version = ver.text().strip()
        evidence = list(ver.artifacts)
        executions = [ver.record()]
        findings = []
        totals = Counter()
        scratch = context.output / "mutation-workspace"
        scratch.mkdir()
        discover(context.tests)
        resources = set(context.files)
        for source in (*context.sources, *context.tests):
            resources.update(
                [source]
                if source.is_file()
                else (p for p in source.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
            )
        scoped = tuple(sorted(resources))
        for file in scoped:
            target = scratch / file.relative_to(context.root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, target)
        copied = tuple(scratch / p.relative_to(context.root) for p in scoped)
        before = manifest(scratch, copied)
        local = replace(context, root=scratch)
        pytest_config = context.output / "cosmic-pytest.ini"
        pytest_config.write_text("[pytest]\n", encoding="utf-8")
        launcher = context.output / "cosmic-test.py"
        paths = [str(scratch / p.relative_to(context.root)) for p in context.sources]
        paths = [
            str(Path(p).parent) if Path(p).is_file() or (Path(p) / "__init__.py").exists() else p
            for p in paths
        ]
        tests = [str(scratch / p.relative_to(context.root)) for p in context.tests]
        launcher.write_text(
            "import sys\nimport pytest\nsys.path[:0] = "
            + repr(paths + [str(scratch)])
            + "\nraise SystemExit(pytest.main("
            + repr(["-c", str(pytest_config), "-p", "no:cacheprovider", "-q", *tests])
            + "))\n",
            encoding="utf-8",
        )
        evidence.extend(artifact(context.output, p) for p in (pytest_config, launcher))
        roots = tuple(sorted(set(context.sources)))
        roots = tuple(
            source
            for source in roots
            if not any(
                source != parent and parent.is_dir() and source.is_relative_to(parent)
                for parent in roots
            )
        )
        deadline = time.monotonic() + context.timeout
        for i, source in enumerate(roots):
            prefix = f"cosmic-{i}"
            config = context.output / (prefix + ".toml")
            session = context.output / (prefix + ".sqlite")
            command = shlex.join([Path(sys.executable).as_posix(), launcher.as_posix()])
            config.write_text(
                "[cosmic-ray]\nmodule-path = "
                + json.dumps(str(scratch / source.relative_to(context.root)))
                + "\ntimeout = "
                + str(context.options.get("mutation_timeout", 30))
                + "\nexcluded-modules = []\ntest-command = "
                + json.dumps(command)
                + '\n[cosmic-ray.distributor]\nname = "local"\n',
                encoding="utf-8",
            )
            evidence.append(artifact(context.output, config))
            expected_jobs = None
            for phase, argv in [
                (
                    "baseline",
                    (
                        "cosmic-ray",
                        "baseline",
                        "--session-file",
                        str(session.with_suffix(".baseline.sqlite")),
                        str(config),
                    ),
                ),
                (
                    "baseline-dump",
                    ("cosmic-ray", "dump", str(session.with_suffix(".baseline.sqlite"))),
                ),
                ("init", ("cosmic-ray", "init", str(config), str(session))),
                ("inventory-dump", ("cosmic-ray", "dump", str(session))),
                ("exec", ("cosmic-ray", "exec", str(config), str(session))),
                ("dump", ("cosmic-ray", "dump", str(session))),
            ]:
                remaining = max(1, int(deadline - time.monotonic()))
                if time.monotonic() >= deadline:
                    return Result(
                        **base,
                        version=version,
                        status="timeout",
                        artifacts=tuple(evidence),
                        execution={"steps": executions},
                        detail="Total mutation execution budget exhausted",
                    )
                run = self.runner.run(replace(local, timeout=remaining), argv, prefix + "-" + phase)
                evidence.extend(run.artifacts)
                executions.append(run.record())
                if run.status != "completed" or run.exit_code != 0:
                    evidence.extend(
                        artifact(context.output, path)
                        for path in (session, session.with_suffix(".baseline.sqlite"))
                        if path.is_file()
                    )
                    return Result(
                        **base,
                        version=version,
                        status=run.status if run.status != "completed" else "error",
                        artifacts=tuple(evidence),
                        execution={"steps": executions},
                        detail=f"Cosmic Ray {phase} did not complete successfully",
                    )
                if phase == "baseline-dump":
                    _, baseline = cosmic_records(run.text(), run.stdout.name)
                    if (
                        baseline["total"] != 1
                        or baseline["survived"] != 1
                        or baseline["unresolved"]
                    ):
                        evidence.extend(
                            artifact(context.output, path)
                            for path in (session, session.with_suffix(".baseline.sqlite"))
                            if path.is_file()
                        )
                        return Result(
                            **base,
                            version=version,
                            status="error",
                            artifacts=tuple(evidence),
                            execution={"steps": executions},
                            detail="Native unmutated baseline did not pass",
                        )
                if phase == "inventory-dump":
                    expected_jobs = _job_ids(run.text())
            records, metrics = cosmic_records(run.text(), run.stdout.name)
            if not expected_jobs or expected_jobs != _job_ids(run.text()):
                raise ValueError("Initialized and completed Cosmic Ray inventories differ")
            findings.extend(records)
            totals.update({k: metrics[k] for k in ("total", "killed", "survived", "unresolved")})
            evidence.extend(
                artifact(context.output, p)
                for p in (session, session.with_suffix(".baseline.sqlite"))
                if p.is_file()
            )
            if before != manifest(scratch, copied):
                return Result(
                    **base,
                    version=version,
                    status="error",
                    artifacts=tuple(evidence),
                    execution={"steps": executions},
                    detail="Mutation workspace was not restored",
                )
        denominator = totals["killed"] + totals["survived"]
        metrics = dict(
            totals, mutation_score=100 * totals["killed"] / denominator if denominator else None
        )
        status = "error" if totals["unresolved"] or not denominator else "completed"
        return Result(
            **base,
            version=version,
            status=status,
            findings=tuple(findings),
            measurements=metrics,
            artifacts=tuple(evidence),
            execution={"steps": executions},
        )


def _job_ids(text: str) -> set[str]:
    records = [json.loads(line) for line in text.splitlines() if line.strip()]
    identifiers = [
        record[0]["job_id"] if isinstance(record, list) else record["job_id"] for record in records
    ]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("Duplicate initialized Cosmic Ray jobs")
    return set(identifiers)
