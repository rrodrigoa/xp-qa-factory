from pathlib import Path

from ..analytics import load_report
from .comparison import verify_compatibility


def enforce(candidate: Path, baseline: Path | None = None) -> dict:
    report = load_report(candidate)
    decision = report["decision"]
    if (
        decision["status"] != "accepted_by_policy"
        or not decision["gates"]
        or any(gate["status"] != "pass" for gate in decision["gates"])
    ):
        raise ValueError("Mandatory verification failed or is inconclusive")
    compatibility = None
    if baseline is not None:
        compatibility = verify_compatibility(load_report(baseline), report)
        if not compatibility["comparable"]:
            raise ValueError("Baseline and candidate measurements are incompatible or incomplete")
    return {"bundle_validated": True, "accepted_by_policy": True, "compatibility": compatibility}
