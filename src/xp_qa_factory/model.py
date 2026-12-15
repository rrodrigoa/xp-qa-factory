from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol, TypedDict

Status = Literal["completed", "findings", "unavailable", "error", "timeout", "not_run"]


class ToolEvidence(TypedDict):
    provider: str
    tool: str
    evidence_type: str
    establishes: str
    limitations: str


class VersionedToolEvidence(ToolEvidence):
    version: str | None


@dataclass(frozen=True)
class Evidence:
    path: str
    sha256: str
    bytes: int


@dataclass(frozen=True)
class Finding:
    native_rule: str | None
    message: str
    evidence_path: str
    pointer: str
    file: str | None = None
    line: int | None = None
    column: int | None = None
    native_severity: str | None = None
    native: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Result:
    provider: str
    tool: str
    version: str | None
    status: Status
    evidence_type: str
    establishes: str
    limitations: str
    findings: tuple[Finding, ...] = ()
    measurements: dict[str, Any] = field(default_factory=dict)
    artifacts: tuple[Evidence, ...] = ()
    execution: dict[str, Any] = field(default_factory=dict)
    detail: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Context:
    root: Path
    sources: tuple[Path, ...]
    tests: tuple[Path, ...]
    files: tuple[Path, ...]
    output: Path
    timeout: int
    run_tests: bool
    options: dict[str, Any]


class Provider(Protocol):
    name: str

    def analyze(self, context: Context) -> Result: ...
