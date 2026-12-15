import ast
import json
import re
import tokenize
from pathlib import Path
from typing import Any

from ..model import Context, Finding, Result, Status, ToolEvidence
from ..policy import ExternalTool
from ..runner import CommandRunner


def _pointer(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


def _path(root: Path, value: str | None) -> str | None:
    if not value:
        return None
    path = (root / value).resolve()
    return path.relative_to(root).as_posix() if path.is_relative_to(root) else value


def diagnostics(
    tool: str, data: Any, evidence: str, root: Path
) -> tuple[tuple[Finding, ...], dict]:
    findings = []
    if tool == "ruff":
        if not isinstance(data, list):
            raise ValueError("Ruff JSON must be an array")
        for i, d in enumerate(data):
            location = d["location"]
            findings.append(
                Finding(
                    d.get("code"),
                    d["message"],
                    evidence,
                    f"/{i}",
                    _path(root, d["filename"]),
                    location["row"],
                    location["column"],
                    native=d,
                )
            )
        return tuple(findings), {"diagnostics": len(findings)}
    if tool == "pyright":
        for i, d in enumerate(data["generalDiagnostics"]):
            start = d.get("range", {}).get("start", {})
            findings.append(
                Finding(
                    d.get("rule"),
                    d["message"],
                    evidence,
                    f"/generalDiagnostics/{i}",
                    _path(root, d.get("file")),
                    start["line"] + 1 if "line" in start else None,
                    start["character"] + 1 if "character" in start else None,
                    d["severity"],
                    d,
                )
            )
        return tuple(findings), data["summary"]
    if tool == "bandit":
        for i, d in enumerate(data["results"]):
            findings.append(
                Finding(
                    d["test_id"],
                    d["issue_text"],
                    evidence,
                    f"/results/{i}",
                    _path(root, d["filename"]),
                    d["line_number"],
                    d.get("col_offset", 0) + 1,
                    d["issue_severity"],
                    d,
                )
            )
        return tuple(findings), {"metrics": data["metrics"], "errors": data["errors"]}
    if tool == "radon-mi":
        if not isinstance(data, dict):
            raise ValueError("Radon MI JSON must be an object")
        errors, indices = [], []
        for filename, record in data.items():
            if "error" in record:
                errors.append({"file": filename, "error": record["error"]})
                continue
            index = record["mi"]
            indices.append(index)
            findings.append(
                Finding(
                    None,
                    f"Radon maintainability index {index} (rank {record['rank']})",
                    evidence,
                    f"/{_pointer(filename)}",
                    _path(root, filename),
                    native=record,
                )
            )
        return tuple(findings), {
            "files": len(indices),
            "minimum_mi": min(indices) if indices else None,
            "errors": errors,
        }
    if tool == "radon":
        if not isinstance(data, dict):
            raise ValueError("Radon JSON must be an object")
        errors = []
        for filename, records in data.items():
            if isinstance(records, dict) and "error" in records:
                errors.append({"file": filename, "error": records["error"]})
                continue
            for i, d in enumerate(records):
                if not isinstance(d, dict) or "complexity" not in d or "rank" not in d:
                    raise ValueError("Invalid Radon complexity record")
                findings.append(
                    Finding(
                        None,
                        f"Radon cyclomatic complexity {d['complexity']} (rank {d['rank']})",
                        evidence,
                        f"/{_pointer(filename)}/{i}",
                        _path(root, filename),
                        d["lineno"],
                        d.get("col_offset", 0) + 1,
                        None,
                        d,
                    )
                )
        return tuple(findings), {
            "symbols": len(findings),
            "errors": errors,
            "maximum_complexity": max((f.native["complexity"] for f in findings), default=None),
            "classification": "Radon native rank; observations, not violations",
        }
    raise ValueError(f"Unknown structured tool: {tool}")


def sarif_findings(data: Any, evidence: str) -> tuple[Finding, ...]:
    if data.get("version") != "2.1.0":
        raise ValueError("Expected SARIF 2.1.0")
    findings = []
    for i, run in enumerate(data["runs"]):
        for j, record in enumerate(run.get("results", [])):
            locations = record.get("locations", [])
            physical = locations[0].get("physicalLocation", {}) if locations else {}
            region = physical.get("region", {})
            message = record["message"]
            findings.append(
                Finding(
                    record.get("ruleId"),
                    message.get("text", message.get("markdown", "")),
                    evidence,
                    f"/runs/{i}/results/{j}",
                    physical.get("artifactLocation", {}).get("uri"),
                    region.get("startLine"),
                    region.get("startColumn"),
                    record.get("level"),
                    record,
                )
            )
    return tuple(findings)


def crosshair_findings(text: str, evidence: str, root: Path) -> tuple[Finding, ...]:
    findings = []
    for number, line in enumerate(text.splitlines(), 1):
        match = re.fullmatch(r"(.+):(\d+): (error|info|warning): (.*)", line)
        if match:
            file, location, level, message = match.groups()
            findings.append(
                Finding(
                    None,
                    message,
                    evidence,
                    f"line:{number}",
                    _path(root, file),
                    int(location),
                    native_severity=level,
                    native={"line": line},
                )
            )
    return tuple(findings)


DESCRIPTIONS = {
    "ruff": (
        "Native lint rule diagnostics.",
        "Only configured Ruff rules; no proof of overall correctness.",
    ),
    "radon-mi": (
        "Native maintainability index and rank for analyzed files.",
        "A heuristic metric, not proof of maintainability.",
    ),
    "radon": (
        "Native cyclomatic complexity and rank for analyzed symbols.",
        "Complexity rank is a measurement, not proof of maintainability.",
    ),
    "pyright": (
        "Native type-checker diagnostics under the supplied type configuration.",
        "Static type checking does not establish runtime behavior or business correctness.",
    ),
    "bandit": (
        "Native security rule findings with severity and confidence.",
        "Pattern-based findings do not prove exploitability or absence of vulnerabilities.",
    ),
}


class NativeProvider:
    def __init__(self, name: str, runner: CommandRunner) -> None:
        self.name = name
        self.runner = runner

    def command(self, context: Context) -> tuple[str, ...]:
        paths = tuple(str(p) for p in context.files)
        if self.name == "ruff":
            select = ",".join(
                context.options.get("ruff_select", ["E4", "E7", "E9", "F", "C90", "B", "S"])
            )
            return (
                "ruff",
                "check",
                "--isolated",
                "--ignore-noqa",
                "--no-cache",
                "--output-format",
                "json",
                "--select",
                select,
                *paths,
            )
        if self.name in ("radon", "radon-mi"):
            return ("radon", "cc" if self.name == "radon" else "mi", "-j", *paths)
        if self.name == "pyright":
            from ..workspace import write_json

            config = context.output / "pyright-config.json"
            write_json(
                config,
                {
                    "typeCheckingMode": "strict",
                    "enableTypeIgnoreComments": False,
                    "extraPaths": [
                        str(p.parent if p.is_file() or (p / "__init__.py").exists() else p)
                        for p in context.sources
                    ],
                },
            )
            return ("pyright", "--project", str(config), "--outputjson", *paths)
        return ("bandit", "--ignore-nosec", "-f", "json", *paths)

    def analyze(self, context: Context) -> Result:
        establishes, limitations = DESCRIPTIONS[self.name]
        base = ToolEvidence(
            provider=self.name,
            tool=self.name,
            evidence_type="native_analysis",
            establishes=establishes,
            limitations=limitations,
        )
        ver = self.runner.run(
            context,
            ("radon" if self.name == "radon-mi" else self.name, "--version"),
            f"{self.name}-version",
        )
        if ver.status != "completed" or ver.exit_code != 0:
            return Result(
                **base,
                version=None,
                status=ver.status if ver.status != "completed" else "error",
                artifacts=ver.artifacts,
                execution=ver.record(),
                detail=ver.detail or "Version command failed",
            )
        version = ver.text().strip() or ver.stderr.read_text(errors="replace").strip()
        run = self.runner.run(context, self.command(context), self.name)
        artifacts = (*ver.artifacts, *run.artifacts)
        if self.name == "pyright":
            from ..workspace import artifact

            artifacts = (
                *artifacts,
                artifact(context.output, context.output / "pyright-config.json"),
            )
        if run.status != "completed" or run.exit_code not in (0, 1):
            return Result(
                **base,
                version=version,
                status=run.status if run.status != "completed" else "error",
                artifacts=artifacts,
                execution=run.record(),
                detail=run.detail or "Unexpected native exit code",
            )
        try:
            findings, metrics = diagnostics(
                self.name, json.loads(run.text()), run.stdout.name, context.root
            )
            if self.name == "pyright":
                _validate_pyright(metrics, findings, len(context.files), run.exit_code)
            if self.name == "bandit":
                scanned = {
                    _path(context.root, name) for name in metrics["metrics"] if name != "_totals"
                }
                expected = {p.relative_to(context.root).as_posix() for p in context.files}
                if scanned != expected and not metrics["errors"]:
                    raise ValueError("Bandit scanned-file inventory differs from requested scope")
            if self.name == "radon":
                _validate_radon(context, json.loads(run.text()))
            status: Status = (
                "error"
                if metrics.get("errors")
                else "findings"
                if run.exit_code == 1
                else "completed"
            )
            if self.name in ("ruff", "bandit") and findings and run.exit_code == 0:
                status = "findings"
            if self.name == "pyright" and metrics.get("errorCount", 0):
                status = "findings"
            return Result(
                **base,
                version=version,
                status=status,
                findings=findings,
                measurements=metrics,
                artifacts=artifacts,
                execution=run.record(),
            )
        except (ValueError, KeyError, TypeError, OSError, AttributeError, SyntaxError) as exc:
            return Result(
                **base,
                version=version,
                status="error",
                artifacts=artifacts,
                execution=run.record(),
                detail=f"Native output invalid: {exc}",
            )


def _validate_radon(context: Context, data: dict) -> None:
    scanned = {_path(context.root, name) for name in data}
    for file in context.files:
        name = file.relative_to(context.root).as_posix()
        if name in scanned:
            continue
        with tokenize.open(file) as stream:
            tree = ast.parse(stream.read())
        if any(
            isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            for n in ast.walk(tree)
        ):
            raise ValueError(f"Radon omitted a file with declared symbols: {name}")
    if scanned - {p.relative_to(context.root).as_posix() for p in context.files}:
        raise ValueError("Radon returned out-of-scope files")


def _validate_pyright(
    metrics: dict, findings: tuple[Finding, ...], expected: int, exit_code: int
) -> None:
    analyzed = metrics.get("filesAnalyzed")
    if type(analyzed) is not int or analyzed < expected:
        raise ValueError(f"Pyright analyzed {analyzed} files; expected at least {expected}")
    for severity, key in (
        ("error", "errorCount"),
        ("warning", "warningCount"),
        ("information", "informationCount"),
    ):
        count = metrics.get(key)
        if (
            type(count) is not int
            or count < 0
            or count != sum(f.native_severity == severity for f in findings)
        ):
            raise ValueError(f"Pyright {key} disagrees with native diagnostics")
    if (exit_code == 1) != (metrics["errorCount"] > 0):
        raise ValueError("Pyright exit status disagrees with native error count")


class ExternalProvider:
    def __init__(self, spec: ExternalTool, runner: CommandRunner) -> None:
        self.spec = spec
        self.name = spec.name
        self.runner = runner

    def analyze(self, context: Context) -> Result:
        spec = self.spec
        base = ToolEvidence(
            provider=self.name,
            tool=spec.tool,
            evidence_type="operator_configured_native_execution",
            establishes=spec.establishes,
            limitations=spec.limitations,
        )
        ver = self.runner.run(context, spec.version_argv, f"{self.name}-version")
        if ver.status != "completed" or ver.exit_code != 0:
            return Result(
                **base,
                version=None,
                status=ver.status if ver.status != "completed" else "error",
                artifacts=ver.artifacts,
                execution=ver.record(),
                detail=ver.detail or "Version command failed",
            )
        version = ver.text().strip() or ver.stderr.read_text(errors="replace").strip()
        if spec.format == "mutmut" and not context.run_tests:
            return Result(
                **base,
                version=version,
                status="not_run",
                artifacts=ver.artifacts,
                detail="Explicit candidate execution permission required",
            )

        def expand(arg: str) -> str:
            arg = arg.replace("{root}", str(context.root)).replace("{output}", str(context.output))
            for name in context.options.get("trusted_inputs", {}):
                arg = arg.replace(
                    "{trusted:" + name + "}", str(context.output / "trusted-inputs" / name)
                )
            if "{trusted:" in arg:
                raise ValueError("Unknown protected input placeholder")
            return arg

        argv = tuple(expand(arg) for arg in spec.argv)
        run = self.runner.run(context, argv, self.name)
        artifacts = (*ver.artifacts, *run.artifacts)
        status: Status = (
            run.status
            if run.status != "completed"
            else "completed"
            if run.exit_code in spec.success_codes
            else "findings"
            if run.exit_code in spec.finding_codes
            else "error"
        )
        try:
            findings = ()
            metrics = {}
            if run.status == "completed" and spec.format == "opa":
                native = json.loads(run.text())
                expressions = [
                    expression
                    for result in native["result"]
                    for expression in result["expressions"]
                ]
                if not expressions or any(
                    type(expression.get("value")) is not bool for expression in expressions
                ):
                    raise ValueError("OPA must supply nonempty Boolean expression results")
                metrics = {
                    "native_json": native,
                    "all_expressions_true": all(expression["value"] for expression in expressions),
                    "decision_contract": "Operator-selected OPA adapter requires every expression to be true; this is a policy decision",
                }
                if status == "completed" and not metrics["all_expressions_true"]:
                    status = "findings"
            elif run.status == "completed" and spec.format in ("esbmc", "dafny", "nagini", "tlc"):
                from .formal import formal_output

                status, findings, metrics = formal_output(
                    spec.format, run.text(), run.stdout.name, run.exit_code
                )
                if status == "completed" and (
                    not context.options.get("trusted_inputs")
                    or not any("{trusted:" in arg for arg in spec.argv)
                    or run.exit_code not in spec.success_codes
                ):
                    status = "error"
            elif run.status == "completed" and spec.format == "mutmut":
                from .formal import mutmut_output

                parsed, findings, metrics = mutmut_output(run.text(), run.stdout.name)
                status = parsed if status == "completed" else status
            elif run.status == "completed" and spec.format == "crosshair":
                findings = crosshair_findings(run.text(), run.stdout.name, context.root)
                metrics = {
                    "native_messages": len(findings),
                    "proof_claim": "none; counterexample search only",
                }
                if status == "completed" and not findings:
                    status = "error"
                    metrics["scope_error"] = (
                        "No attributed native search outcome; use protected contracts and report_all"
                    )
                if any(f.native_severity == "error" for f in findings) and status == "completed":
                    status = "findings"
            elif run.status == "completed" and spec.format == "jsonl":
                metrics = {
                    "native_json_lines": [
                        json.loads(line) for line in run.text().splitlines() if line.strip()
                    ]
                }
                if not metrics["native_json_lines"]:
                    raise ValueError("JSON Lines output contains no native records")
            elif run.status == "completed" and spec.format != "text":
                native = json.loads(run.text())
                if spec.format == "sarif":
                    findings = sarif_findings(native, run.stdout.name)
                    metrics = {"native_results": len(findings)}
                    if findings and status == "completed":
                        status = "findings"
                else:
                    metrics = {"native_json": native}
            return Result(
                **base,
                version=version,
                status=status,
                findings=findings,
                measurements=metrics,
                execution=run.record(),
                artifacts=artifacts,
                detail=run.detail,
            )
        except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
            return Result(
                **base,
                version=version,
                status="error",
                artifacts=artifacts,
                execution=run.record(),
                detail=f"Native output invalid: {exc}",
            )
