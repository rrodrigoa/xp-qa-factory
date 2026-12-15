import pytest

from xp_qa_factory.isolation import ContainerExecution


def test_container_requires_immutable_image(project):
    root, policy, out = project
    with pytest.raises(ValueError, match="digest"):
        ContainerExecution("python:latest").command(root, policy(), out, ("python", "--version"))


def test_container_constrains_mounts_and_resources(project):
    root, policy, out = project
    command = ContainerExecution("sha256:" + "a" * 64).command(
        root, policy(), out, ("python", "--version")
    )
    assert "--network=none" in command
    assert "--read-only" in command
    assert "--cap-drop=ALL" in command
    assert "--user=65532:65532" in command
    assert sum("readonly" in item for item in command) == 2
