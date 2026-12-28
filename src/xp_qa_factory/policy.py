import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

BUILTINS = (
    "inventory",
    "coverage",
    "ruff",
    "radon",
    "pyright",
    "bandit",
    "grimp",
    "architecture",
    "cosmic-ray",
    "mutmut",
    "acceptance",
    "radon-mi",
)
METRICS = {
    "line",
    "branch",
    "function_entry",
    "block",
    "class_method_entry",
    "class_all_methods_entry",
}


class UniqueLoader(yaml.SafeLoader):
    pass


def _unique_mapping(loader: UniqueLoader, node: yaml.MappingNode) -> dict[Any, Any]:
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if not isinstance(key, str) or key in result:
            raise ValueError(f"Invalid or duplicate YAML key: {key!r}")
        result[key] = loader.construct_object(value_node, deep=True)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def _mapping(value: Any, name: str, allowed: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) - allowed:
        raise ValueError(f"Invalid {name}; allowed keys: {sorted(allowed)}")
    return value


def _strings(value: Any, name: str, empty: bool = False) -> tuple[str, ...]:
    if (
        not isinstance(value, list)
        or (not value and not empty)
        or any(not isinstance(v, str) or not v.strip() for v in value)
        or len(set(value)) != len(value)
    ):
        raise ValueError(f"{name} must be a list of distinct nonempty strings")
    return tuple(value)


@dataclass(frozen=True)
class ExternalTool:
    name: str
    tool: str
    argv: tuple[str, ...]
    version_argv: tuple[str, ...]
    format: str
    success_codes: tuple[int, ...]
    finding_codes: tuple[int, ...]
    establishes: str
    limitations: str


@dataclass(frozen=True)
class Policy:
    sources: tuple[str, ...]
    tests: tuple[str, ...]
    providers: tuple[str, ...]
    required: tuple[str, ...]
    thresholds: dict[str, float]
    timeout: int
    options: dict[str, Any]
    external: tuple[ExternalTool, ...]
    metric_gates: tuple[dict[str, Any], ...] = ()
    trusted_inputs: dict[str, str] | None = None
    file_extensions: tuple[str, ...] = (".py",)

    @classmethod
    def load(cls, path: Path) -> "Policy":
        if path.stat().st_size > 1024 * 1024:
            raise ValueError("Policy exceeds 1 MiB")
        try:
            loader = UniqueLoader(path.read_text(encoding="utf-8"))
            try:
                loaded = loader.get_single_data()
            finally:
                loader.dispose()
        except yaml.YAMLError as exc:
            raise ValueError(f"Invalid YAML: {exc}") from exc
        data = _mapping(
            loaded,
            "policy",
            {
                "schema",
                "sources",
                "tests",
                "providers",
                "required",
                "thresholds",
                "timeout",
                "options",
                "external",
                "metric_gates",
                "trusted_inputs",
                "file_extensions",
            },
        )
        if type(data.get("schema")) is not int or data["schema"] != 1:
            raise ValueError("Policy schema must be 1")
        sources = _strings(data.get("sources"), "sources")
        tests = _strings(data.get("tests", []), "tests", empty=True)
        providers = _strings(data.get("providers", ["inventory", "coverage"]), "providers")
        required = _strings(data.get("required", ["inventory", "coverage"]), "required", True)
        thresholds = _mapping(data.get("thresholds", {}), "thresholds", METRICS)
        for key, val in thresholds.items():
            if type(val) not in (int, float) or not math.isfinite(val) or not 0 <= val <= 100:
                raise ValueError(f"Invalid threshold: {key}")
        timeout = data.get("timeout", 120)
        if type(timeout) is not int or not 1 <= timeout <= 86400:
            raise ValueError("timeout must be an integer between 1 and 86400")
        options = _mapping(
            data.get("options", {}),
            "options",
            {"ruff_select", "packages", "architecture", "mutation_timeout", "acceptance_tests"},
        )
        for key in ("ruff_select", "packages", "acceptance_tests"):
            if key in options:
                options[key] = list(_strings(options[key], key))
        if "architecture" in options:
            arch = _mapping(
                options["architecture"], "architecture", {"forbid_cycles", "forbidden_imports"}
            )
            if type(arch.get("forbid_cycles", False)) is not bool or not isinstance(
                arch.get("forbidden_imports", []), list
            ):
                raise ValueError("Invalid architecture policy")
            ids = set()
            for item in arch.get("forbidden_imports", []):
                rule = _mapping(item, "architecture rule", {"id", "source", "target"})
                if (
                    any(
                        not isinstance(rule.get(k), str) or not rule[k].strip()
                        for k in ("id", "source", "target")
                    )
                    or rule["id"] in ids
                ):
                    raise ValueError("Invalid or duplicate architecture rule")
                ids.add(rule["id"])
        if "mutation_timeout" in options and (
            type(options["mutation_timeout"]) is not int
            or not 1 <= options["mutation_timeout"] <= 3600
        ):
            raise ValueError("Invalid mutation_timeout")
        external_data = data.get("external", [])
        if not isinstance(external_data, list):
            raise ValueError("external must be a list")
        external = tuple(_external(item) for item in external_data)
        names = [e.name for e in external]
        if len(set(names)) != len(names) or set(names) & set(BUILTINS):
            raise ValueError("External provider names must be unique and not reserved")
        if set(providers) - set(BUILTINS) - set(names) or set(required) - set(providers):
            raise ValueError("Unknown provider or required provider not enabled")
        extensions = _strings(data.get("file_extensions", [".py"]), "file_extensions")
        if any(not re.fullmatch(r"\.[A-Za-z0-9]+", ext) for ext in extensions):
            raise ValueError("file_extensions must contain suffixes such as .ts")
        if extensions != (".py",) and (set(providers) & set(BUILTINS) or not required):
            raise ValueError("Non-Python scopes require operator-configured external providers")
        if thresholds and "coverage" not in required:
            raise ValueError("Coverage thresholds require coverage as a required provider")
        gates = data.get("metric_gates", [])
        if not isinstance(gates, list):
            raise ValueError("metric_gates must be a list")
        for item in gates:
            gate = _mapping(item, "metric gate", {"provider", "metric", "op", "value"})
            if (
                gate.get("provider") not in required
                or not isinstance(gate.get("metric"), str)
                or not gate["metric"]
                or gate.get("op") not in ("ge", "le", "eq")
                or type(gate.get("value")) not in (int, float)
                or not math.isfinite(gate["value"])
            ):
                raise ValueError("Invalid metric gate; provider must be required")
        inputs = data.get("trusted_inputs", {})
        if not isinstance(inputs, dict) or any(
            not isinstance(k, str)
            or not k
            or Path(k).name != k
            or k in (".", "..")
            or not isinstance(v, str)
            or len(v) != 64
            or any(c not in "0123456789abcdef" for c in v)
            for k, v in inputs.items()
        ):
            raise ValueError("trusted_inputs must map file names to lowercase SHA-256 digests")
        return cls(
            sources,
            tests,
            providers,
            required,
            cast(dict[str, float], dict(thresholds)),
            timeout,
            options,
            external,
            tuple(cast(list[dict[str, Any]], gates)),
            cast(dict[str, str], inputs),
            extensions,
        )


def _argv(value: Any) -> tuple[str, ...]:
    if (
        not isinstance(value, list)
        or not value
        or any(not isinstance(x, str) or not x for x in value)
    ):
        raise ValueError("argv must be a nonempty string list")
    return tuple(value)


def _external(value: Any) -> ExternalTool:
    d = _mapping(
        value,
        "external provider",
        {
            "name",
            "tool",
            "argv",
            "version_argv",
            "format",
            "success_codes",
            "finding_codes",
            "establishes",
            "limitations",
        },
    )
    for k in ("name", "tool", "establishes", "limitations"):
        if not isinstance(d.get(k), str) or not d[k].strip():
            raise ValueError(f"External provider requires {k}")
    if not d["name"].replace("-", "").replace("_", "").isalnum():
        raise ValueError("Invalid external provider name")
    fmt = d.get("format", "text")
    if fmt not in (
        "text",
        "json",
        "sarif",
        "jsonl",
        "crosshair",
        "opa",
        "esbmc",
        "dafny",
        "nagini",
        "tlc",
        "mutmut",
    ):
        raise ValueError("Invalid external format")
    success, findings = d.get("success_codes", [0]), d.get("finding_codes", [])
    if (
        not isinstance(success, list)
        or not isinstance(findings, list)
        or not success
        or any(type(x) is not int or not 0 <= x <= 255 for x in success + findings)
        or set(success) & set(findings)
    ):
        raise ValueError("Invalid external exit code mapping")
    return ExternalTool(
        d["name"],
        d["tool"],
        _argv(d.get("argv")),
        _argv(d.get("version_argv")),
        fmt,
        tuple(success),
        tuple(findings),
        d["establishes"],
        d["limitations"],
    )
