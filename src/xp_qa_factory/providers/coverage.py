import ast
import json
import sys
import tokenize
from importlib.metadata import version
from pathlib import Path
from typing import Any

from ..model import Context, Finding, Result, VersionedToolEvidence
from ..runner import CommandRunner
from ..workspace import artifact, write_json


def ratio(covered: int, total: int) -> dict[str, Any]:
    if type(covered) is not int or type(total) is not int or not 0 <= covered <= total:
        raise ValueError("Coverage counts must be integers satisfying 0 <= covered <= total")
    return {"covered": covered, "total": total, "percent": 100 * covered / total if total else None}


def _source_path(root: Path, name: str) -> str:
    return (root / name).resolve().relative_to(root).as_posix()


def _regions(file: Path, runtime: list[dict]) -> tuple[list[dict], list[dict]]:
    with tokenize.open(file) as stream:
        tree = ast.parse(stream.read())
    functions, classes = [], []

    def visit(node, parents=(), owner=None):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = ".".join((*parents, node.name))
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            matches = [
                r
                for r in runtime
                if r["name"].replace(".<locals>.", ".") == name and r["first_line"] == first
            ]
            item = {
                "name": name,
                "line": node.lineno,
                "first_line": first,
                "entered": matches[0]["entered"] if len(matches) == 1 else None,
                "runtime_region": matches[0] if len(matches) == 1 else None,
            }
            if isinstance(node, ast.ClassDef):
                item["methods"] = []
                classes.append(item)
                owner = item
            else:
                functions.append(item)
                if owner is not None:
                    owner["methods"].append(item)
                owner = None
            parents = (*parents, node.name)
        for child in ast.iter_child_nodes(node):
            visit(child, parents, owner)

    visit(tree)
    return functions, classes


class CoverageProvider:
    name = "coverage"

    def __init__(self, runner: CommandRunner) -> None:
        self.runner = runner

    def analyze(self, context: Context) -> Result:
        base = VersionedToolEvidence(
            provider=self.name,
            tool="Coverage.py + pytest + sys.monitoring + dis + ast",
            version=f"coverage {version('coverage')}; pytest {version('pytest')}; Python {sys.version.split()[0]}",
            evidence_type="runtime_measurement",
            establishes="Observed source lines, source branches, function entries, class method entries and bytecode block segments.",
            limitations="Single interpreter/process; no behavioral correctness proof; bytecode segments are not source CFG or MC/DC. In-process tracing is not tamper-proof.",
        )
        if not context.run_tests or not context.tests:
            return Result(
                **base,
                status="not_run",
                detail="Explicit test execution permission and test paths are required",
            )
        config = context.output / "runtime-config.json"
        write_json(
            config,
            {
                "root": str(context.root),
                "output": str(context.output),
                "sources": [str(p.parent if p.is_file() else p) for p in context.sources],
                "files": [str(p) for p in context.files],
                "tests": [str(p) for p in context.tests],
            },
        )
        (context.output / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        worker = Path(__file__).resolve().parents[1] / "runtime_worker.py"
        run = self.runner.run(
            context, (sys.executable, "-B", str(worker), str(config)), "coverage-run"
        )
        files = [
            context.output / n
            for n in (
                "coverage.json",
                "runtime.json",
                "tests.json",
                "coverage.data",
                "pytest.ini",
                "runtime-config.json",
            )
        ]
        artifacts = (*run.artifacts, *(artifact(context.output, p) for p in files if p.is_file()))
        if run.status != "completed":
            return Result(
                **base,
                status=run.status,
                execution=run.record(),
                artifacts=artifacts,
                detail=run.detail,
            )
        if run.exit_code not in (0, 1) or not all(p.is_file() for p in files[:3]):
            return Result(
                **base,
                status="error",
                execution=run.record(),
                artifacts=artifacts,
                detail="pytest or coverage collection did not complete with usable evidence",
            )
        try:
            cov = json.loads(files[0].read_text())
            runtime = json.loads(files[1].read_text())
            tests = json.loads(files[2].read_text())
            metrics, findings, report = self.reconcile(context, cov, runtime, tests)
            path = context.output / "coverage-reconciled.json"
            write_json(path, report)
            artifacts = (*artifacts, artifact(context.output, path))
            return Result(
                **base,
                status="findings"
                if run.exit_code == 1 or report["integrity_errors"]
                else "completed",
                findings=tuple(findings),
                measurements=metrics,
                artifacts=artifacts,
                execution=run.record(),
            )
        except (KeyError, ValueError, TypeError, OSError, SyntaxError) as exc:
            return Result(
                **base,
                status="error",
                execution=run.record(),
                artifacts=artifacts,
                detail=f"Reconciliation failed: {exc}",
            )

    def reconcile(self, context, cov, runtime, tests):
        raw = {
            _source_path(context.root, name): (name, info) for name, info in cov["files"].items()
        }
        findings = []
        counts = {
            key: [0, 0]
            for key in (
                "line",
                "branch",
                "function_entry",
                "block",
                "class_method_entry",
                "class_all_methods_entry",
            )
        }
        errors, reconciled = [], {}
        expected_files = {file.relative_to(context.root).as_posix() for file in context.files}
        if set(raw) != expected_files or len(raw) != len(cov["files"]):
            errors.append("Native coverage file inventory differs from requested scope")
        if set(runtime["files"]) != {str(file) for file in context.files}:
            errors.append("Runtime file inventory differs from requested scope")
        if runtime.get("identity_collisions"):
            errors.append(
                "Ambiguous runtime code identities; observations cannot be attributed uniquely"
            )

        def add(metric, covered, total):
            counts[metric][0] += covered
            counts[metric][1] += total

        for file in context.files:
            name = file.relative_to(context.root).as_posix()
            if name not in raw or str(file) not in runtime["files"]:
                errors.append(f"Missing native evidence: {name}")
                continue
            raw_name, info = raw[name]
            pointer = "/files/" + raw_name.replace("~", "~0").replace("/", "~1")
            summary = info["summary"]
            if summary["covered_lines"] != len(info["executed_lines"]) or summary[
                "num_statements"
            ] != len(info["executed_lines"]) + len(info["missing_lines"]):
                errors.append(f"Native line counts disagree with line evidence: {name}")
            add("line", summary["covered_lines"], summary["num_statements"])
            add("branch", summary["covered_branches"], summary["num_branches"])
            if info.get("excluded_lines"):
                errors.append(f"Coverage excluded lines in {name}: {info['excluded_lines']}")
            for i, line in enumerate(info["missing_lines"]):
                findings.append(
                    Finding(
                        None,
                        "Coverage.py reports an unexecuted statement",
                        "coverage.json",
                        f"{pointer}/missing_lines/{i}",
                        name,
                        line,
                        native={"missing_line": line},
                    )
                )
            for i, branch in enumerate(info["missing_branches"]):
                findings.append(
                    Finding(
                        None,
                        "Coverage.py reports a missing source branch",
                        "coverage.json",
                        f"{pointer}/missing_branches/{i}",
                        name,
                        branch[0],
                        native={"missing_branch": branch},
                    )
                )
            regions = runtime["files"][str(file)]
            functions, classes = _regions(file, regions)
            for i, function in enumerate(functions):
                entered = function["entered"]
                add("function_entry", int(entered is True), 1)
                if entered is None:
                    errors.append(
                        f"Unresolved runtime region: {name}:{function['line']} {function['name']}"
                    )
                if entered is not True:
                    findings.append(
                        Finding(
                            None,
                            "No matching function entry was observed"
                            if entered is False
                            else "Function runtime mapping unresolved",
                            "coverage-reconciled.json",
                            f"/files/{name.replace('~', '~0').replace('/', '~1')}/functions/{i}",
                            name,
                            function["line"],
                            native={"symbol": function["name"], "entered": entered},
                        )
                    )
            for cls in classes:
                methods = cls["methods"]
                if methods:
                    add(
                        "class_method_entry",
                        sum(m["entered"] is True for m in methods),
                        len(methods),
                    )
                    add(
                        "class_all_methods_entry",
                        int(all(m["entered"] is True for m in methods)),
                        1,
                    )
            for region_index, region in enumerate(regions):
                for block_index, block in enumerate(region["blocks"]):
                    add("block", int(block["observed"]), 1)
                    if not block["observed"]:
                        rptr = str(file).replace("~", "~0").replace("/", "~1")
                        findings.append(
                            Finding(
                                None,
                                "No instruction in this bytecode segment was observed",
                                "runtime.json",
                                f"/files/{rptr}/{region_index}/blocks/{block_index}",
                                name,
                                min(block["lines"], default=region["first_line"]),
                                native={
                                    "symbol": region["name"],
                                    "offset": block["offset"],
                                    "lines": block["lines"],
                                },
                            )
                        )
            reconciled[name] = {
                "functions": functions,
                "classes": classes,
                "native_summary": summary,
            }
        if len(tests["collected"]) != len(set(tests["collected"])):
            errors.append("Duplicate collected test identities")
        for nodeid in tests["collected"]:
            phases = [e["phase"] for e in tests["events"] if e["nodeid"] == nodeid]
            if phases != ["setup", "call", "teardown"]:
                errors.append(f"Missing, duplicate or unordered test phases: {nodeid}: {phases}")
        if set(tests["collected"]) != {e["nodeid"] for e in tests["events"]}:
            errors.append("Test events contain unknown or missing identities")
        if set(tests["collected"]) != {
            e["nodeid"] for e in tests["events"] if e["phase"] == "call"
        }:
            errors.append("Collected tests and observed test calls differ")
        for index, event in enumerate(tests["events"]):
            if event["outcome"] not in ("passed", "failed", "skipped") or event["phase"] not in (
                "setup",
                "call",
                "teardown",
            ):
                errors.append("Invalid native pytest event classification")
            if event["outcome"] != "passed" or event.get("wasxfail"):
                findings.append(
                    Finding(
                        None,
                        f"pytest {event['phase']}: {event['outcome']} {event['nodeid']}",
                        "tests.json",
                        f"/events/{index}",
                        native=event,
                    )
                )
        if tests["exit_code"] not in (0, 1):
            errors.append("Unexpected pytest exit code")
        if tests["exit_code"] == 0 and any(e["outcome"] == "failed" for e in tests["events"]):
            errors.append("Successful pytest exit contradicts failed test events")
        if not tests["collected"] or not any(
            e["phase"] == "call" and e["outcome"] == "passed" and not e.get("wasxfail")
            for e in tests["events"]
        ):
            errors.append("No passing ordinary test call observed")
        if any(e["outcome"] == "skipped" or e.get("wasxfail") for e in tests["events"]):
            errors.append("Skipped or expected-failure tests require independent review")
        metrics: dict[str, Any] = {key: ratio(*value) for key, value in counts.items()}
        metrics["test_exit_code"] = tests["exit_code"]
        metrics["instrumentation_scope"] = "single interpreter/process; subprocesses not combined"
        metrics["tests_collected"] = len(tests["collected"])
        metrics["test_calls"] = {
            outcome: sum(e["phase"] == "call" and e["outcome"] == outcome for e in tests["events"])
            for outcome in ("passed", "failed", "skipped")
        }
        metrics["integrity_errors"] = errors
        return metrics, findings, {"files": reconciled, "integrity_errors": errors}
