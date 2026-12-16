import json
from pathlib import Path
from typing import Any

import yaml

from .workspace import digest, write_json
from .observability.presentation import presentation_files

MANIFEST = "bundle-manifest.json"
SIGNATURE = "bundle-manifest.sig"


def _safe_path(root: Path, name: str) -> Path:
    relative = Path(name)
    path = root / relative
    if (
        relative.is_absolute()
        or ".." in relative.parts
        or not path.resolve().is_relative_to(root.resolve())
    ):
        raise ValueError(f"Unsafe evidence path: {name}")
    if (
        any(p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(root))
        or not path.is_file()
    ):
        raise ValueError(f"Invalid evidence file: {name}")
    return path


def build_manifest(root: Path, report: dict[str, Any]) -> dict[str, Any]:
    root = root.resolve()
    names = {"report.yaml", "report.md", "source-manifest.json", "policy.yaml"}
    names.update(presentation_files(report))
    names.update(a["path"] for provider in report["providers"] for a in provider["artifacts"])
    names.update("trusted-inputs/" + n for n in report.get("trusted_inputs", {}))
    files = {name: digest(_safe_path(root, name)) for name in sorted(names)}
    for provider in report["providers"]:
        for item in provider["artifacts"]:
            if files[item["path"]] != item["sha256"]:
                raise ValueError("Provider evidence hash mismatch: " + item["path"])
    data = {"schema": "xp-qa-factory/bundle/v1", "files": files}
    write_json(root / MANIFEST, data)
    return data


def verify_bundle(root: Path, public_key: Path | None = None) -> dict[str, Any]:
    root = root.resolve()
    manifest_path = _safe_path(root, MANIFEST)
    data = json.loads(manifest_path.read_bytes())
    if data.get("schema") != "xp-qa-factory/bundle/v1" or not isinstance(data.get("files"), dict):
        raise ValueError("Invalid bundle manifest")
    required = {"report.yaml", "report.md", "source-manifest.json", "policy.yaml"}
    if not required <= data["files"].keys():
        raise ValueError("Missing mandatory bundle entries")
    for name, expected in data["files"].items():
        if digest(_safe_path(root, name)) != expected:
            raise ValueError("Bundle hash mismatch: " + name)
    report = yaml.safe_load(_safe_path(root, "report.yaml").read_text(encoding="utf-8"))
    if not isinstance(report, dict) or report.get("schema") != "xp-qa-factory/report/v1":
        raise ValueError("Invalid bundle report schema")
    expected_names = set(required) | presentation_files(report)
    for provider in report["providers"]:
        for item in provider["artifacts"]:
            name = item["path"]
            expected_names.add(name)
            if (
                data["files"].get(name) != item["sha256"]
                or _safe_path(root, name).stat().st_size != item["bytes"]
            ):
                raise ValueError("Provider evidence reference mismatch: " + name)
    for name, expected in report.get("trusted_inputs", {}).items():
        relative = "trusted-inputs/" + name
        expected_names.add(relative)
        if data["files"].get(relative) != expected:
            raise ValueError("Protected input evidence mismatch: " + name)
    if set(data["files"]) != expected_names:
        raise ValueError("Bundle entries do not match the report evidence inventory")
    if (
        data["files"]["source-manifest.json"] != report["source_manifest_sha256"]
        or data["files"]["policy.yaml"] != report["policy_sha256"]
    ):
        raise ValueError("Report source or policy digest mismatch")
    authenticated = False
    if public_key is not None:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from cryptography.hazmat.primitives.serialization import load_pem_public_key

        key = load_pem_public_key(public_key.read_bytes())
        if not isinstance(key, Ed25519PublicKey):
            raise ValueError("Expected Ed25519 public key")
        key.verify(_safe_path(root, SIGNATURE).read_bytes(), manifest_path.read_bytes())
        authenticated = True
    return {
        "files_verified": len(data["files"]),
        "authenticated": authenticated,
        "manifest_sha256": digest(manifest_path),
    }


def sign_bundle(root: Path, private_key: Path) -> None:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    root = root.resolve()
    verify_bundle(root)
    key = load_pem_private_key(private_key.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("Expected Ed25519 private key")
    signature = root / SIGNATURE
    with signature.open("xb") as stream:
        stream.write(key.sign(_safe_path(root, MANIFEST).read_bytes()))
