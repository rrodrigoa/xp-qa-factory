import json
import sys
from importlib.metadata import version


def main():
    try:
        import grimp
    except ImportError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    config = json.loads(sys.argv[1])
    sys.path[:0] = config["sources"]
    graph = grimp.build_graph(*config["packages"], cache_dir=None)
    edges = []
    for module in sorted(graph.modules):
        for imported in sorted(graph.find_modules_directly_imported_by(module)):
            edges.append(
                {
                    "importer": module,
                    "imported": imported,
                    "details": graph.get_import_details(importer=module, imported=imported),
                }
            )
    print(
        json.dumps({"version": version("grimp"), "modules": sorted(graph.modules), "edges": edges})
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
