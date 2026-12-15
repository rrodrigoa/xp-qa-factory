from pathlib import Path

import pytest
import yaml


@pytest.fixture
def project(tmp_path: Path):
    root = tmp_path / "candidate"
    (root / "src" / "sample").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src" / "sample" / "__init__.py").write_text(
        "def evaluate(flag):\n    if flag:\n        return 1\n    return 2\n\nclass Handler:\n    def unused(self):\n        return 3\n"
    )
    (root / "tests" / "test_sample.py").write_text(
        "from sample import evaluate\n\ndef test_eval():\n    assert evaluate(True) == 1\n"
    )

    def policy(**overrides):
        data = {
            "schema": 1,
            "sources": ["src"],
            "tests": ["tests"],
            "providers": ["inventory", "coverage"],
            "required": ["inventory", "coverage"],
            "timeout": 30,
            **overrides,
        }
        p = tmp_path / "policy.yaml"
        p.write_text(yaml.safe_dump(data))
        return p

    return root, policy, tmp_path / "report"
