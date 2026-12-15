from collections import Counter
from dataclasses import replace
from pathlib import PurePosixPath
from typing import Any


def observe_design(data: dict[str, Any]) -> dict[str, Any]:
    modules = data.get("modules", {})
    directories = Counter(str(PurePosixPath(m["file"]).parent) for m in modules.values())
    observations = []
    for name, module in sorted(modules.items()):
        classes = module["classes"]
        methods = [len(c["methods"]) for c in classes]
        spans = [
            f["end_line"] - f["line"] + 1
            for f in module["functions"]
            if f.get("end_line") is not None
        ]
        observations.append(
            {
                "module": name,
                "file": module["file"],
                "classes": len(classes),
                "class_names": [c["name"] for c in classes],
                "class_records": classes,
                "top_level_functions": module["top_level_functions"],
                "max_declared_methods": max(methods, default=0),
                "max_function_span": max(spans, default=0),
                "functions": [
                    {
                        "name": f["name"],
                        "line": f["line"],
                        "end_line": f.get("end_line"),
                        "span": f["end_line"] - f["line"] + 1
                        if f.get("end_line") is not None
                        else None,
                    }
                    for f in module["functions"]
                ],
                "fan_out": data["degrees"][name]["out"],
                "cohesion_components": [
                    {
                        "class": c["name"],
                        "line": c["line"],
                        "components": c["shared_receiver_attribute_components"],
                    }
                    for c in classes
                ],
                "evidence_pointer": "/modules/" + name.replace("~", "~0").replace("/", "~1"),
            }
        )
    maximum = lambda key: max((m[key] for m in observations), default=None)
    return {
        "max_classes_per_module": maximum("classes"),
        "max_top_level_functions_per_module": maximum("top_level_functions"),
        "max_declared_methods_per_class": maximum("max_declared_methods"),
        "max_function_source_span": maximum("max_function_span"),
        "max_internal_fan_out": maximum("fan_out"),
        "max_modules_per_directory": max(directories.values(), default=None),
        "design_details": {
            "modules": observations,
            "directories": dict(sorted(directories.items())),
            "origin": "xp-qa derived from architecture.json; not native design verdict",
        },
    }


def enrich_architecture(result: Any) -> Any:
    if result.provider != "architecture" or result.status not in ("completed", "findings"):
        return result
    data = result.measurements.get("architecture")
    if not isinstance(data, dict):
        return result
    return replace(result, measurements={**result.measurements, **observe_design(data)})
