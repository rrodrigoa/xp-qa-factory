import re
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


@dataclass(frozen=True)
class ContainerExecution:
    image: str
    timeout: int = 600
    memory: str = "2g"
    cpus: float = 2
    pids: int = 128
    policy_target: str = "/policy.yaml"

    def command(
        self, candidate: Path, policy: Path, evidence: Path, argv: tuple[str, ...]
    ) -> tuple[str, ...]:
        if not re.fullmatch(r"(?:[^\s]+@)?sha256:[0-9a-f]{64}", self.image):
            raise ValueError("An immutable image digest is required")
        target = PurePosixPath(self.policy_target)
        if (
            not target.is_absolute()
            or ".." in target.parts
            or self.policy_target in ("/", "/candidate", "/evidence", "/tmp")
        ):
            raise ValueError("Protected policy needs a distinct absolute container file path")
        candidate, policy, evidence = candidate.resolve(), policy.resolve(), evidence.resolve()
        if not candidate.is_dir() or not policy.is_file() or policy.is_relative_to(candidate):
            raise ValueError("Candidate and protected policy must be separate")
        if evidence.is_relative_to(candidate) or candidate.is_relative_to(evidence):
            raise ValueError("Evidence must be separate from candidate")
        if not argv or self.timeout <= 0 or self.cpus <= 0 or self.pids <= 0:
            raise ValueError("Explicit command and positive resource limits required")
        return (
            "docker",
            "run",
            "--rm",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user=65532:65532",
            "--memory=" + self.memory,
            "--cpus=" + str(self.cpus),
            "--pids-limit=" + str(self.pids),
            "--tmpfs=/tmp:rw,noexec,nosuid,size=256m",
            "--workdir=/tmp",
            "--env=HOME=/tmp",
            "--env=PYTHONDONTWRITEBYTECODE=1",
            "--env=PYTEST_DISABLE_PLUGIN_AUTOLOAD=1",
            "--mount",
            f"type=bind,source={candidate},target=/candidate,readonly",
            "--mount",
            f"type=bind,source={policy},target={self.policy_target},readonly",
            "--mount",
            f"type=bind,source={evidence},target=/evidence",
            self.image,
            *argv,
        )

    def execute(
        self, candidate: Path, policy: Path, evidence: Path, argv: tuple[str, ...]
    ) -> subprocess.CompletedProcess:
        command = self.command(candidate, policy, evidence, argv)
        evidence.mkdir(parents=True, exist_ok=True)
        name = "xpqa-" + uuid.uuid4().hex
        command = (*command[:2], "--name", name, *command[2:])
        try:
            return subprocess.run(command, timeout=self.timeout, capture_output=True, check=False)
        except subprocess.TimeoutExpired:
            subprocess.run(
                ("docker", "rm", "--force", name), capture_output=True, timeout=30, check=False
            )
            raise
