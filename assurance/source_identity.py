import ast
import hashlib
import json
import tokenize
from copy import copy
from functools import lru_cache


def hash_fields(*values):
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def source_lookup(root):
    @lru_cache(maxsize=32)
    def parse(relative):
        path = root / relative
        if not path.resolve().is_relative_to(root.resolve()) or path.stat().st_size > 2_000_000:
            return [], []
        with tokenize.open(path) as stream:
            source = stream.read()
        try:
            nodes = list(ast.walk(ast.parse(source)))
        except SyntaxError:
            nodes = []
        return nodes, source.splitlines()

    def anchor(location):
        if root is None or not location or not location["line"]:
            return None, None
        try:
            nodes, lines = parse(location["path"])
            line = location["line"]
            candidates = [n for n in nodes if isinstance(n, ast.stmt) and n.lineno <= line <= n.end_lineno]
            if candidates:
                node = min(candidates, key=lambda n: (n.end_lineno - n.lineno, -n.col_offset))
                named = [n.name for n in candidates if isinstance(
                    n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                )]
                target = None
                if column := location["column"]:
                    position = line, len(lines[line - 1][:column - 1].encode("utf-8"))
                    names = [n for n in ast.walk(node) if isinstance(n, ast.Name)
                             and (n.lineno, n.col_offset) <= position < (n.end_lineno, n.end_col_offset)]
                    if names:
                        target = names[0].id
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    # Definition-level diagnostics stay anchored when the body changes.
                    node = copy(node)
                    node.body = []
                return hash_fields(ast.dump(node, include_attributes=False), target), ".".join(named)
            if line <= len(lines):
                return hash_fields(" ".join(lines[line - 1].split())), None
        except (OSError, ValueError, SyntaxError, RecursionError):
            pass
        return None, None

    return anchor
