import json
import os
import re
import shutil
import subprocess
from http.client import HTTPSConnection
from pathlib import Path


def git(project: Path, *args: str) -> str:
    return run_command(["git", *args], project, capture=True).stdout.decode().strip()


def run_command(
    argv: list[str],
    project: Path,
    *,
    capture: bool = False,
    prompt: bytes | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    executable = shutil.which(argv[0])
    if not executable or Path(executable).resolve().is_relative_to(project):
        raise ValueError("Use an operator-controlled executable outside the candidate")
    env = None
    if prompt is not None:
        env = {key: value for key, value in os.environ.items()
               if key not in {"GH_TOKEN", "GITHUB_TOKEN"}}
    try:
        return subprocess.run([executable, *argv[1:]], cwd=project, input=prompt, env=env,
                              capture_output=capture, check=check)
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"Operator command {Path(executable).name} exited {exc.returncode}") from exc


def require_work_item(reference: str, actor: str, commit: str) -> None:
    if not re.fullmatch(r"[\w.-]+/[\w.-]+/issues/comments/[1-9][0-9]*", reference):
        raise ValueError("Work item must be owner/repo/issues/comments/ID")
    repo, _, comment = reference.partition("/issues/comments/")
    headers = {"Accept": "application/vnd.github+json"}
    if token := os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    connection = HTTPSConnection("api.github.com", timeout=30)
    try:
        headers["User-Agent"] = "xp-qa-factory"
        connection.request("GET", f"/repos/{repo}/issues/comments/{comment}", headers=headers)
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"GitHub work item lookup returned HTTP {response.status}")
        item = json.loads(response.read(1024 * 1024))
    finally:
        connection.close()
    body = item.get("body", "")
    if (
        item.get("user", {}).get("login") != actor
        or not body.startswith("<!-- xpqa-progress:v1 -->\n")
        or f"Evaluated `{commit}`" not in body
    ):
        raise ValueError("The bot work item does not match the evaluated head")


def read_prompt(feedback: Path, current: str) -> str:
    if feedback.stat().st_size > 1024 * 1024:
        raise ValueError("Oversized feedback")
    prompt = feedback.read_text(encoding="utf-8")
    lines = prompt.splitlines()
    if not prompt.startswith("# XP QA repair tasks\n") or f"Evaluated commit: {current}" not in lines[:5]:
        raise ValueError("Feedback must come from the current evaluated commit")
    if "Engineering outcome: inconclusive" in lines[:6] or "Regression gate: inconclusive" in lines:
        raise ValueError("Resolve evaluator evidence before handing off a repair")
    return prompt


def repair(
    project: Path,
    feedback: Path,
    state: Path,
    agent: list[str],
    rerun: list[str],
    maximum: int,
    work_item: str | None,
    actor: str,
) -> tuple[dict[str, object], int]:
    """Consume one evaluated prompt and allow one rerun after a new repair commit."""
    project, state, feedback = project.resolve(), state.resolve(), feedback.resolve()
    if any(path.is_relative_to(project) for path in (state, feedback)):
        raise ValueError("Keep repair state and evaluator feedback outside the candidate")
    if not 1 <= maximum <= 10:
        raise ValueError("Invalid maximum iterations")
    current = git(project, "rev-parse", "HEAD")
    prompt = read_prompt(feedback, current)
    if git(project, "status", "--porcelain"):
        raise ValueError("Repair starts from a clean candidate checkout")
    if work_item:
        require_work_item(work_item, actor, current)
    state.mkdir(parents=True, exist_ok=True)
    lock = state / "active.json"
    receipt: dict[str, object] = {"base": current, "work_item": work_item, "status": "started"}
    # Reserve the attempt before starting any external command.
    with lock.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream)
    attempt = None
    try:
        history = sorted(state.glob("attempt-*.json"))
        if len(history) >= maximum:
            raise ValueError("Repair iteration cap reached")
        if any(json.loads(record.read_text(encoding="utf-8"))["base"] == current for record in history):
            raise ValueError("This evaluated commit already consumed a repair attempt")
        attempt = state / f"attempt-{len(history) + 1:02d}.json"
        with attempt.open("x", encoding="utf-8") as stream:
            json.dump(receipt, stream)
        run_command(agent, project, prompt=prompt.encode("utf-8"))
        head = git(project, "rev-parse", "HEAD")
        if head == current or git(project, "status", "--porcelain"):
            raise ValueError("The agent must leave a new commit and a clean checkout before rerun")
        git(project, "merge-base", "--is-ancestor", current, head)
        receipt.update(head=head, status="rerun_started")
        attempt.write_text(json.dumps(receipt), encoding="utf-8")
        result = run_command(rerun, project, check=False)
        receipt.update(status="rerun_completed", exit_code=result.returncode)
        return receipt, result.returncode
    finally:
        if attempt is not None:
            attempt.write_text(json.dumps(receipt), encoding="utf-8")
        lock.unlink()
