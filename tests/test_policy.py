import pytest
import yaml

from xp_qa_factory.policy import Policy
from xp_qa_factory.workspace import discover


@pytest.mark.parametrize(
    "patch",
    [
        {"schema": 2},
        {"sources": []},
        {"required": ["unavailable"]},
        {"providers": ["bogus"]},
        {"thresholds": {"line": 101}},
        {"thresholds": {"line": True}},
        {"thresholds": {"line": float("nan")}},
        {"thresholds": {"bogus": 100}},
        {"timeout": 0},
        {"options": {"unknown": []}},
        {"unknown": True},
    ],
)
def test_invalid_policy(tmp_path, patch):
    path = tmp_path / "policy.yaml"
    path.write_text(yaml.safe_dump({"schema": 1, "sources": ["src"], **patch}))
    with pytest.raises(ValueError):
        Policy.load(path)


def test_duplicate_keys(tmp_path):
    path = tmp_path / "policy.yaml"
    path.write_text("schema: 1\nsources: [src]\nsources: [other]\n")
    with pytest.raises(ValueError, match="duplicate"):
        Policy.load(path)


def test_symlink_scope(tmp_path):
    (tmp_path / "outside.py").write_text("x=1")
    root = tmp_path / "src"
    root.mkdir()
    (root / "linked.py").symlink_to(tmp_path / "outside.py")
    with pytest.raises(ValueError, match="Symlink"):
        discover((root,))


def test_malformed_yaml(tmp_path):
    path = tmp_path / "policy.yaml"
    path.write_text("schema: [")
    with pytest.raises(ValueError, match="Invalid YAML"):
        Policy.load(path)
