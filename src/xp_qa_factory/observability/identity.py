import hashlib
import importlib.metadata
from pathlib import Path


def evaluation_identity() -> dict:
    package = Path(__file__).resolve().parents[1]
    files = {
        path.relative_to(package).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(package.rglob("*.py"))
    }
    dependencies = sorted(
        (distribution.metadata["Name"], distribution.version)
        for distribution in importlib.metadata.distributions()
    )
    return {
        "schema": "xp-qa-factory/evaluator/v1",
        "files": files,
        "dependencies": dependencies,
        "authority": "Observed local installation; not authenticated independent provenance",
    }
