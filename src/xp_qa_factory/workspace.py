import json
import os
from hashlib import sha256
from pathlib import Path

from .model import Evidence


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return sha256(stream.read()).hexdigest()


def resolve_paths(root: Path, values: tuple[str, ...]) -> tuple[Path, ...]:
    paths = []
    for value in values:
        relative = Path(value)
        path = root / relative
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or not path.resolve().is_relative_to(root)
        ):
            raise ValueError(f"Path must remain inside project: {value}")
        if any(
            p.is_symlink() or p.is_junction()
            for p in (path, *path.parents)
            if p != root and p.is_relative_to(root)
        ):
            raise ValueError(f"Symlink scope not supported: {value}")
        if not path.exists():
            raise ValueError(f"Missing scope: {value}")
        paths.append(path.resolve())
    return tuple(paths)


def discover(paths: tuple[Path, ...], extensions: tuple[str, ...] = (".py",)) -> tuple[Path, ...]:
    files: set[Path] = set()
    for path in paths:
        if path.is_file():
            if path.suffix not in extensions:
                raise ValueError(f"File is outside the configured source types: {path}")
            files.add(path)
            continue
        for directory, dirs, names in os.walk(path, followlinks=False):
            base = Path(directory)
            for name in dirs + names:
                if (base / name).is_symlink() or (base / name).is_junction():
                    raise ValueError(f"Symlink inside scope: {base / name}")
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            files.update(base / name for name in names if (base / name).suffix in extensions)
    return tuple(sorted(files))


def manifest(root: Path, files: tuple[Path, ...]) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): digest(p) for p in files}


def artifact(root: Path, path: Path) -> Evidence:
    return Evidence(path.relative_to(root).as_posix(), digest(path), path.stat().st_size)


def write_json(path: Path, data: object) -> None:
    path.write_text(
        json.dumps(data, indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
