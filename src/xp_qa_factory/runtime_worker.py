import dis
import json
import sys
import tokenize
from collections import defaultdict
from pathlib import Path
from types import CodeType

import coverage
import pytest


def code_key(code: CodeType) -> tuple[str, str, int]:
    return (str(Path(code.co_filename).resolve()), code.co_qualname, code.co_firstlineno)


def blocks(code: CodeType) -> list[dict]:
    instructions = list(dis.get_instructions(code))
    if not instructions:
        return []
    offsets = {i.offset for i in instructions}
    leaders = {instructions[0].offset}
    jumps = set(dis.hasjabs) | set(dis.hasjrel) | set(getattr(dis, "hasjump", []))
    for index, instruction in enumerate(instructions):
        target = instruction.argval
        if instruction.opcode in jumps and isinstance(target, int) and target in offsets:
            leaders.add(target)
        if (
            instruction.opcode in jumps
            or instruction.opname.startswith(("RETURN", "RAISE", "RERAISE", "YIELD"))
        ) and index + 1 < len(instructions):
            leaders.add(instructions[index + 1].offset)
    for entry in getattr(dis.Bytecode(code), "exception_entries"):
        leaders.update(x for x in (entry.start, entry.end, entry.target) if x in offsets)
    result = []
    for instruction in instructions:
        if instruction.offset in leaders:
            result.append({"offset": instruction.offset, "instructions": [], "lines": []})
        result[-1]["instructions"].append(instruction.offset)
        line = instruction.positions.lineno if instruction.positions else None
        if line is not None and line > 0 and line not in result[-1]["lines"]:
            result[-1]["lines"].append(line)
    return result


def iter_code(code: CodeType):
    yield code
    for value in code.co_consts:
        if isinstance(value, CodeType):
            yield from iter_code(value)


class Monitor:
    def __init__(self, files: list[str]) -> None:
        self.files = set(files)
        self.hits: dict[tuple, set[int]] = defaultdict(set)
        self.entries: set[tuple] = set()
        self.cache: dict[int, tuple[CodeType, tuple | None]] = {}
        tool_id = next((i for i in (4, 3, 5, 2, 1, 0) if sys.monitoring.get_tool(i) is None), None)
        if tool_id is None:
            raise RuntimeError("No sys.monitoring tool ID available")
        self.tool_id = tool_id

    def key(self, code: CodeType):
        identity = id(code)
        if identity not in self.cache:
            key = code_key(code)
            self.cache[identity] = (code, key if key[0] in self.files else None)
        return self.cache[identity][1]

    def start(self, code: CodeType, offset: int):
        key = self.key(code)
        if key is not None:
            self.entries.add(key)
            sys.monitoring.set_local_events(self.tool_id, code, sys.monitoring.events.INSTRUCTION)

    def instruction(self, code: CodeType, offset: int):
        key = self.key(code)
        if key is not None:
            self.hits[key].add(offset)

    def enable(self):
        sys.monitoring.use_tool_id(self.tool_id, "xp-qa-factory")
        sys.monitoring.register_callback(self.tool_id, sys.monitoring.events.PY_START, self.start)
        sys.monitoring.register_callback(
            self.tool_id, sys.monitoring.events.INSTRUCTION, self.instruction
        )
        sys.monitoring.set_events(self.tool_id, sys.monitoring.events.PY_START)

    def disable(self):
        sys.monitoring.set_events(self.tool_id, 0)
        for code, key in self.cache.values():
            if key is not None:
                sys.monitoring.set_local_events(self.tool_id, code, 0)
        sys.monitoring.register_callback(self.tool_id, sys.monitoring.events.PY_START, None)
        sys.monitoring.register_callback(self.tool_id, sys.monitoring.events.INSTRUCTION, None)
        sys.monitoring.free_tool_id(self.tool_id)

    def report(self) -> dict:
        files = {}
        collisions = []
        for filename in sorted(self.files):
            with tokenize.open(filename) as stream:
                root = compile(stream.read(), filename, "exec", dont_inherit=True)
            regions = []
            identities = set()
            for code in iter_code(root):
                key = code_key(code)
                if key in identities:
                    collisions.append({"file": filename, "name": key[1], "first_line": key[2]})
                identities.add(key)
                hit = self.hits.get(key, set())
                region_blocks = blocks(code)
                for block in region_blocks:
                    block["observed_offsets"] = sorted(hit.intersection(block["instructions"]))
                    block["observed"] = bool(block["observed_offsets"])
                regions.append(
                    {
                        "name": code.co_qualname,
                        "first_line": code.co_firstlineno,
                        "entered": key in self.entries,
                        "blocks": region_blocks,
                    }
                )
            files[filename] = regions
        return {
            "files": files,
            "tool": "sys.monitoring + dis",
            "python": sys.version.split()[0],
            "identity_collisions": collisions,
            "scope": "single interpreter/process; threads included; subprocesses not combined",
        }


class TestObserver:
    def __init__(self, cov: coverage.Coverage) -> None:
        self.cov = cov
        self.collected: list[str] = []
        self.events: list[dict] = []

    def pytest_collection_finish(self, session):
        self.collected = [item.nodeid for item in session.items]

    def pytest_runtest_setup(self, item):
        self.cov.switch_context(item.nodeid)

    def pytest_runtest_logreport(self, report):
        self.events.append(
            {
                "nodeid": report.nodeid,
                "phase": report.when,
                "outcome": report.outcome,
                "longrepr": report.longreprtext if report.failed or report.skipped else None,
                "wasxfail": getattr(report, "wasxfail", None),
            }
        )


def main():
    config = json.loads(Path(sys.argv[1]).read_text())
    output = Path(config["output"])
    root = Path(config["root"])
    for source in reversed(config["sources"]):
        path = Path(source)
        sys.path.insert(
            0, str(path.parent if path.is_file() or (path / "__init__.py").exists() else path)
        )
    sys.path.insert(0, str(root))
    cov = coverage.Coverage(
        config_file=False,
        branch=True,
        source=config["sources"],
        data_file=str(output / "coverage.data"),
    )
    cov.clear_exclude()
    cov.clear_exclude("partial")
    observer = TestObserver(cov)
    monitor = Monitor(config["files"])
    monitor.enable()
    cov.start()
    try:
        code = pytest.main(
            [
                "-c",
                str(output / "pytest.ini"),
                "--rootdir",
                str(root),
                "-p",
                "no:cacheprovider",
                "-o",
                "addopts=",
                "-q",
                *config["tests"],
            ],
            plugins=[observer],
        )
    finally:
        cov.stop()
        monitor.disable()
        cov.save()
    (output / "tests.json").write_text(
        json.dumps(
            {"exit_code": int(code), "collected": observer.collected, "events": observer.events},
            indent=2,
        )
    )
    (output / "runtime.json").write_text(json.dumps(monitor.report(), indent=2))
    cov.json_report(
        morfs=config["files"], outfile=str(output / "coverage.json"), show_contexts=True
    )
    return int(code)


if __name__ == "__main__":
    raise SystemExit(main())
