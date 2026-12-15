import sys
from importlib.metadata import version
from xml.etree import ElementTree

from ..model import Context, Finding, Result
from ..runner import Runner
from ..workspace import artifact


class AcceptanceProvider:
    name = "acceptance"

    def __init__(self, runner: Runner) -> None:
        self.runner = runner

    def analyze(self, context: Context) -> Result:
        base = dict(
            provider=self.name,
            tool="pytest",
            version=version("pytest"),
            evidence_type="protected_behavioral_test",
            establishes="Native pytest outcomes against hash-pinned, operator-supplied acceptance tests.",
            limitations="Only evaluated scenarios; test intent and candidate imports must be independently reviewed. In-process candidate execution is not a security sandbox.",
        )
        names = context.options.get("acceptance_tests", [])
        trusted = context.options.get("trusted_inputs", {})
        if (
            not context.run_tests
            or not names
            or any(n not in trusted or not n.endswith(".py") for n in names)
        ):
            return Result(
                **base,
                status="not_run",
                detail="Explicit execution permission and trusted acceptance_tests required",
            )
        config = context.output / "acceptance.ini"
        config.write_text("[pytest]\n", encoding="utf-8")
        xml = context.output / "acceptance.xml"
        sources = [
            str(p.parent if p.is_file() or (p / "__init__.py").exists() else p)
            for p in context.sources
        ]
        tests = [str(context.output / "trusted-inputs" / n) for n in names]
        command = (
            sys.executable,
            "-B",
            "-c",
            "import sys,pytest; sys.path[:0] = "
            + repr(sources)
            + "; raise SystemExit(pytest.main(sys.argv[1:]))",
            "-c",
            str(config),
            "-p",
            "no:cacheprovider",
            "--junitxml",
            str(xml),
            "-q",
            *tests,
        )
        run = self.runner.run(context, command, "acceptance")
        evidence = (*run.artifacts, artifact(context.output, config))
        if run.status != "completed" or run.exit_code not in (0, 1) or not xml.is_file():
            return Result(
                **base,
                status=run.status if run.status != "completed" else "error",
                execution=run.record(),
                artifacts=evidence,
                detail="Acceptance execution did not produce usable test evidence",
            )
        evidence = (*evidence, artifact(context.output, xml))
        if xml.stat().st_size > 32 * 1024 * 1024:
            return Result(
                **base,
                status="error",
                artifacts=evidence,
                detail="Acceptance XML exceeds parsing budget",
            )
        tree = ElementTree.parse(xml)
        cases = tree.findall(".//testcase")
        counts = {"passed": 0, "failure": 0, "error": 0, "skipped": 0}
        findings = []
        for i, case in enumerate(cases, 1):
            outcome = next(
                (tag for tag in ("error", "failure", "skipped") if case.find(tag) is not None),
                "passed",
            )
            counts[outcome] += 1
            if outcome != "passed":
                record = case.find(outcome)
                native = {
                    "testcase": dict(case.attrib),
                    "outcome": outcome,
                    "message": record.get("message"),
                    "text": record.text,
                }
                findings.append(
                    Finding(
                        None,
                        f"pytest JUnit {outcome}: {case.get('name')}",
                        xml.name,
                        f"xpath:(.//testcase)[{i}]/{outcome}",
                        native=native,
                    )
                )
        if (
            not cases
            or counts["skipped"]
            or (run.exit_code == 1 and not (counts["failure"] or counts["error"]))
        ):
            status = "error"
        else:
            status = "findings" if counts["failure"] or counts["error"] else "completed"
        return Result(
            **base,
            status=status,
            findings=tuple(findings),
            measurements=dict(counts, total=len(cases)),
            artifacts=evidence,
            execution=run.record(),
        )
