import ast
import hashlib
import sys
import tokenize
from collections import defaultdict
from pathlib import Path
from typing import Any

import networkx as nx

from ..model import Context, Finding, Result
from ..workspace import artifact, write_json
from .inventory import Symbols, _module


def escape(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


def belongs(module: str, prefix: str) -> bool:
    return module == prefix or module.startswith(prefix + ".")


class BodyVisitor(ast.NodeVisitor):
    def __init__(self, receiver: str | None = None) -> None:
        self.receiver = receiver
        self.fields: set[str] = set()
        self.calls: list[dict[str, Any]] = []

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.value, ast.Name) and node.value.id == self.receiver:
            self.fields.add(node.attr)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        self.calls.append(
            {
                "expression": ast.unparse(node.func),
                "line": node.lineno,
                "resolution": "not_resolved",
            }
        )
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        return None

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        return None

    def visit_Lambda(self, node: ast.Lambda) -> None:
        return None


class ArchitectureProvider:
    name = "architecture"

    def analyze(self, context: Context) -> Result:
        modules: dict[str, dict[str, Any]] = {}
        duplicates: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for file in context.files:
            name = _module(file, context.sources)
            if not name or name in modules:
                raise ValueError(f"Ambiguous module identity: {name}: {file}")
            with tokenize.open(file) as stream:
                tree = ast.parse(stream.read(), filename=str(file))
            visitor = Symbols()
            visitor.visit(tree)
            relative = file.relative_to(context.root).as_posix()
            classes, functions = [], []
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    record = self.class_metrics(node)
                    classes.append(record)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    body = BodyVisitor()
                    for statement in node.body:
                        body.visit(statement)
                    functions.append(
                        {
                            "name": node.name,
                            "line": node.lineno,
                            "end_line": node.end_lineno,
                            "calls": body.calls,
                            "parameters": len(
                                node.args.posonlyargs + node.args.args + node.args.kwonlyargs
                            )
                            + int(node.args.vararg is not None)
                            + int(node.args.kwarg is not None),
                        }
                    )
                    fingerprint = hashlib.sha256(
                        ast.dump(
                            ast.Module(body=node.body, type_ignores=[]), include_attributes=False
                        ).encode()
                    ).hexdigest()
                    duplicates[fingerprint].append(
                        {"file": relative, "name": node.name, "line": node.lineno}
                    )
            modules[name] = {
                "file": relative,
                "imports": visitor.imports,
                "classes": classes,
                "functions": functions,
                "top_level_functions": sum(
                    isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in tree.body
                ),
            }
        graph = nx.DiGraph()
        graph.add_nodes_from(sorted(modules))
        edges, unresolved = [], []
        for name, module in modules.items():
            package = (
                name if Path(module["file"]).name == "__init__.py" else name.rpartition(".")[0]
            )
            for item in module["imports"]:
                target = item["module"]
                if item["level"]:
                    parts = package.split(".") if package else []
                    if item["level"] > len(parts):
                        unresolved.append(
                            {
                                "source": name,
                                **item,
                                "reason": "relative import beyond known package",
                            }
                        )
                        continue
                    target = ".".join(
                        parts[: len(parts) - item["level"] + 1] + ([target] if target else [])
                    )
                candidates = [target, *(f"{target}.{n}" for n in item["names"] if target)]
                resolved = sorted(set(c for c in candidates if c in modules and c != name))
                for destination in resolved:
                    graph.add_edge(name, destination)
                    edges.append(
                        {"source": name, "target": destination, "file": module["file"], **item}
                    )
                if not resolved and target != name:
                    unresolved.append(
                        {"source": name, **item, "reason": "not resolved to a scoped module"}
                    )
        cycles = sorted(sorted(c) for c in nx.strongly_connected_components(graph) if len(c) > 1)
        violations = []
        policy = context.options.get("architecture", {})
        for edge in edges:
            for rule in policy.get("forbidden_imports", []):
                if belongs(edge["source"], rule["source"]) and belongs(
                    edge["target"], rule["target"]
                ):
                    violations.append({"rule": rule["id"], "edge": edge})
        if policy.get("forbid_cycles", False):
            violations.extend({"rule": "policy.forbid_cycles", "component": c} for c in cycles)
        clones = [
            {"sha256": key, "locations": locations}
            for key, locations in sorted(duplicates.items())
            if len(locations) > 1
        ]
        data = {
            "modules": modules,
            "edges": edges,
            "unresolved_imports": unresolved,
            "cycles": cycles,
            "degrees": {
                n: {"in": graph.in_degree(n), "out": graph.out_degree(n)} for n in sorted(graph)
            },
            "identical_ast_bodies": clones,
            "policy_violations": violations,
        }
        path = context.output / "architecture.json"
        write_json(path, data)
        findings = tuple(
            Finding(
                v["rule"],
                "Configured architecture constraint violated",
                path.name,
                f"/policy_violations/{i}",
                v.get("edge", {}).get("file"),
                v.get("edge", {}).get("line"),
                native=v,
            )
            for i, v in enumerate(violations)
        )
        return Result(
            self.name,
            "Python ast + NetworkX",
            f"{sys.version.split()[0]} / {nx.__version__}",
            "findings" if violations else "completed",
            "structural_measurement_and_policy_conformance",
            "Syntactic imports, NetworkX graph metrics, method field references, exact AST body matches and explicit architecture constraints.",
            "Not a resolved call or data-flow graph. Field references are syntactic; duplicate bodies may be intentional. No qualitative design verdict is inferred.",
            findings,
            {
                "modules": len(modules),
                "import_edges": graph.number_of_edges(),
                "cycles": len(cycles),
                "unresolved_imports": len(unresolved),
                "identical_ast_groups": len(clones),
                "policy_violations": len(violations),
                "top_level_functions": sum(m["top_level_functions"] for m in modules.values()),
                "architecture": data,
            },
            (artifact(context.output, path),),
        )

    @staticmethod
    def class_metrics(node: ast.ClassDef) -> dict[str, Any]:
        methods = {}
        for method in node.body:
            if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            args = method.args.posonlyargs + method.args.args
            decorators = {ast.unparse(d) for d in method.decorator_list}
            receiver = (
                args[0].arg
                if args and "staticmethod" not in decorators and "classmethod" not in decorators
                else None
            )
            visitor = BodyVisitor(receiver)
            for statement in method.body:
                visitor.visit(statement)
            methods[f"{method.name}:{method.lineno}"] = {
                "fields": sorted(visitor.fields),
                "calls": visitor.calls,
                "receiver": receiver,
            }
        graph = nx.Graph()
        graph.add_nodes_from(methods)
        for name, record in methods.items():
            for other, target in methods.items():
                if name != other and set(record["fields"]) & set(target["fields"]):
                    graph.add_edge(name, other)
        return {
            "name": node.name,
            "line": node.lineno,
            "bases": [ast.unparse(b) for b in node.bases],
            "methods": methods,
            "shared_receiver_attribute_components": sorted(
                sorted(c) for c in nx.connected_components(graph)
            ),
        }
