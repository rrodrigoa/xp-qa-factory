import re
from typing import Any

from ..model import Finding


def formal_output(
    kind: str, text: str, evidence: str, exit_code: int | None
) -> tuple[str, tuple[Finding, ...], dict[str, Any]]:
    lines = text.splitlines()
    records = []
    status = "error"
    outcome = "unresolved"
    if kind == "esbmc":
        success = [i for i, s in enumerate(lines, 1) if s.strip() == "VERIFICATION SUCCESSFUL"]
        failure = [i for i, s in enumerate(lines, 1) if s.strip() == "VERIFICATION FAILED"]
        if failure and not success:
            status, outcome = "findings", "native_verification_failed"
            records = failure
        elif success and not failure and exit_code == 0:
            status, outcome = "completed", "native_bounded_verification_successful"
            records = success
    elif kind == "dafny":
        matches = [
            (i, re.search(r"Dafny program verifier finished with (\d+) verified, (\d+) errors?", s))
            for i, s in enumerate(lines, 1)
        ]
        matches = [(i, m) for i, m in matches if m]
        if len(matches) == 1:
            i, m = matches[0]
            records = [i]
            verified, errors = map(int, m.groups())
            if errors:
                status, outcome = "findings", "native_verification_errors"
            elif verified and exit_code == 0:
                status, outcome = "completed", "native_verifier_reported_success"
    elif kind == "nagini":
        failure = [i for i, s in enumerate(lines, 1) if re.search(r"Verification failed", s, re.I)]
        success = [
            i for i, s in enumerate(lines, 1) if re.search(r"Verification successful", s, re.I)
        ]
        if failure and not success:
            status, outcome, records = "findings", "native_verification_failed", failure
        elif success and not failure and exit_code == 0:
            status, outcome, records = "completed", "native_verifier_reported_success", success
    elif kind == "tlc":
        success = [
            i
            for i, s in enumerate(lines, 1)
            if "Model checking completed. No error has been found." in s
        ]
        failure = [
            i
            for i, s in enumerate(lines, 1)
            if re.search(
                r"Error: (Invariant .* is violated|Deadlock reached|Temporal properties were violated)",
                s,
            )
        ]
        if failure and not success:
            status, outcome, records = "findings", "native_model_violation", failure
        elif success and not failure and exit_code == 0:
            status, outcome, records = "completed", "native_model_check_completed", success
    findings = tuple(
        Finding(None, lines[i - 1], evidence, f"line:{i}", native={"line": lines[i - 1]})
        for i in records
        if status == "findings"
    )
    return (
        status,
        findings,
        {
            "native_outcome": outcome,
            "native_summary_lines": [lines[i - 1] for i in records],
            "proof_claim": "none; native tool result only; specification and assumptions require independent qualification",
        },
    )


def mutmut_output(text: str, evidence: str) -> tuple[str, tuple[Finding, ...], dict[str, Any]]:
    counts = {}
    records = []
    for index, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        match = re.fullmatch(
            r"\s*(\S+):\s*(killed|survived|timeout|suspicious|skipped|no tests|not checked|no_tests|not_checked|segfault|type_check_error)\s*",
            line,
        )
        if not match:
            raise ValueError("Unrecognized Mutmut results line: " + line)
        symbol, state = match.groups()
        if symbol in counts:
            raise ValueError("Duplicate mutant: " + symbol)
        counts[symbol] = state
        if state != "killed":
            records.append(
                Finding(
                    None,
                    f"Mutmut native outcome: {state}",
                    evidence,
                    f"line:{index}",
                    native={"mutant": symbol, "outcome": state, "line": line},
                )
            )
    killed = sum(s == "killed" for s in counts.values())
    survived = sum(s == "survived" for s in counts.values())
    unresolved = len(counts) - killed - survived
    return (
        ("completed" if counts and not unresolved else "error"),
        tuple(records),
        {
            "killed": killed,
            "survived": survived,
            "unresolved": unresolved,
            "mutation_score": 100 * killed / (killed + survived) if killed + survived else None,
        },
    )
