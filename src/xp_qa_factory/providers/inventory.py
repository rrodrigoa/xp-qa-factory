import ast
import sys
import tokenize
from pathlib import Path
from typing import Any

import networkx as nx

from ..model import Context, Finding, Result
from ..workspace import artifact, write_json


class Symbols(ast.NodeVisitor):
    def __init__(self) -> None:
        self.stack: list[str] = []
        self.items: list[dict[str, Any]] = []
        self.imports: list[dict[str, Any]] = []

    def _symbol(
        self, node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef, kind: str
    ) -> None:
        self.items.append(
            {
                "name": ".".join([*self.stack, node.name]),
                "kind": kind,
                "line": node.lineno,
                "end_line": node.end_lineno,
                "column": node.col_offset,
                "decorator_lines": [d.lineno for d in node.decorator_list],
            }
        )
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._symbol(node, "class")

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._symbol(node, "function")

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._symbol(node, "async_function")

    def visit_Import(self, node: ast.Import) -> None:
        self.imports.extend(
            {
                "module": a.name,
                "line": node.lineno,
                "level": 0,
                "names": [],
                "scope": ".".join(self.stack),
            }
            for a in node.names
        )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self.imports.append(
            {
                "module": node.module or "",
                "level": node.level,
                "line": node.lineno,
                "names": [a.name for a in node.names],
                "scope": ".".join(self.stack),
            }
        )


def _module(path: Path, roots: tuple[Path, ...]) -> str:
    root = next(p for p in roots if path == p or path.is_relative_to(p))
    relative = path.relative_to(
        root.parent if root.is_file() or (root / "__init__.py").exists() else root
    )
    parts = list(relative.with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


class InventoryProvider:
    name = "inventory"

    def analyze(self, context: Context) -> Result:
        data: dict[str, Any] = {
            "files": {},
            "syntax_errors": [],
            "module_collisions": [],
            "graph": {},
        }
        path = context.output / "inventory.json"
        findings = []
        graph = nx.DiGraph()
        for file in context.files:
            relative = file.relative_to(context.root).as_posix()
            try:
                with tokenize.open(file) as stream:
                    tree = ast.parse(stream.read(), filename=relative)
                visitor = Symbols()
                visitor.visit(tree)
                module = _module(file, context.sources)
                data["files"][relative] = {
                    "module": module,
                    "symbols": visitor.items,
                    "imports": visitor.imports,
                }
                graph.add_node(module)
            except (SyntaxError, UnicodeError, ValueError) as exc:
                record = {
                    "type": type(exc).__name__,
                    "message": str(exc),
                    "file": relative,
                    "line": getattr(exc, "lineno", None),
                    "column": getattr(exc, "offset", None),
                }
                findings.append(
                    Finding(
                        record["type"],
                        record["message"],
                        path.name,
                        f"/syntax_errors/{len(data['syntax_errors'])}",
                        relative,
                        record["line"],
                        record["column"],
                        native=record,
                    )
                )
                data["syntax_errors"].append(record)
        edges = []
        identities: dict[str, list[str]] = {}
        for file, info in data["files"].items():
            identities.setdefault(info["module"], []).append(file)
        for module, files in identities.items():
            if len(files) > 1:
                record = {"module": module, "files": files}
                findings.append(
                    Finding(
                        None,
                        f"Ambiguous module identity: {module}",
                        path.name,
                        f"/module_collisions/{len(data['module_collisions'])}",
                        native=record,
                    )
                )
                data["module_collisions"].append(record)
        for file, info in data["files"].items():
            source = info["module"]
            package = (
                source
                if file.endswith("/__init__.py") or file == "__init__.py"
                else source.rpartition(".")[0]
            )
            for item in info["imports"]:
                target = item["module"]
                if item["level"]:
                    parts = package.split(".") if package else []
                    if item["level"] > len(parts):
                        continue
                    prefix = parts[: len(parts) - item["level"] + 1]
                    target = ".".join(prefix + ([target] if target else []))
                candidates = [target] + [f"{target}.{n}" for n in item["names"] if target]
                for candidate in candidates:
                    if candidate in graph and candidate != source:
                        graph.add_edge(source, candidate)
                        edges.append({"source": source, "target": candidate, "file": file, **item})
        data["graph"] = {
            "nodes": sorted(graph.nodes),
            "edges": edges,
            "strongly_connected_components": sorted(
                sorted(c) for c in nx.strongly_connected_components(graph) if len(c) > 1
            ),
            "degrees": {
                n: {"in": graph.in_degree(n), "out": graph.out_degree(n)}
                for n in sorted(graph.nodes)
            },
        }
        write_json(path, data)
        return Result(
            self.name,
            "Python ast + NetworkX",
            f"{sys.version.split()[0]} / {nx.__version__}",
            "findings" if findings else "completed",
            "structural_measurement",
            "Parsed source symbols and syntactic internal import relationships; NetworkX graph metrics.",
            "Imports are not a complete call/data-flow graph; cycles and degrees are measurements, not design verdicts.",
            tuple(findings),
            {
                "files_expected": len(context.files),
                "files_parsed": len(data["files"]),
                "symbols": sum(len(i["symbols"]) for i in data["files"].values()),
                "graph": data["graph"],
            },
            (artifact(context.output, path),),
        )
