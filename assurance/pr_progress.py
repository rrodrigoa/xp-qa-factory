import argparse
import os
import re
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError

from feedback import diagnostic_identity_text, load_yaml
from github_feedback import GitHub, changed_lines, eligible, plain
from source_identity import hash_fields


SUMMARY = "<!-- xpqa-progress:v1 -->"
MARKER = re.compile(r"<!-- xpqa-progress:v1:([0-9a-f]{64}):([0-9a-f]{64}):([\w-]+):(open|resolved) -->")


def legacy_identity(finding):
    return hash_fields(finding["provider"], finding["native_rule"], finding["kind"],
                       finding["location"]["path"], finding["symbol"], diagnostic_identity_text(finding))


def provider_identity(feedback, provider):
    data = feedback["providers"].get(provider, {})
    if data.get("status") not in {"completed", "findings"}:
        return None
    return hash_fields(feedback["policy_sha256"], data.get("version"))


def publish(api, pr, feedback, sha, url, actor="github-actions[bot]", limit=25):
    pull = f"/pulls/{pr}"
    def current():
        if api.request(pull)["head"]["sha"] != sha:
            raise ValueError("PR head changed; refusing stale review feedback")

    current()
    if feedback["evidence_status"] != "isolated_static_diagnostic":
        raise ValueError("Inline reviews require isolated static evidence")
    source = {f["filename"]: changed_lines(f.get("patch") or "") for f in api.pages(pull + "/files")}
    findings = list(eligible(feedback))
    keys = Counter(f["id"] for f in findings)
    aliases = Counter(legacy_identity(f) for f in findings)
    previous = {}
    for comment in api.pages(pull + "/comments"):
        match = MARKER.match(comment.get("body") or "")
        if match and (comment.get("user") or {}).get("login") == actor:
            previous[match[1]] = (comment, match)
    new, reopened, migrated, persistent, resolved, uncertain = [], [], [], 0, [], 0
    for finding in findings:
        key = finding["id"]
        loc = finding["location"]
        provider = finding["provider"]
        context = provider_identity(feedback, provider)
        if keys[key] != 1 or context is None:
            uncertain += 1
            continue
        old = legacy_identity(finding)
        previous_key = key if key in previous else old
        if previous_key in previous:
            comment, match = previous[previous_key]
            if match[2] != context or (previous_key != key and aliases[old] != 1):
                uncertain += 1
            elif match[4] == "resolved":
                reopened.append((comment, match, key))
            else:
                persistent += 1
                if previous_key != key:
                    migrated.append((comment, match, key))
            continue
        if loc["line"] not in source.get(loc["path"], set()):
            continue
        body = (
            f"<!-- xpqa-progress:v1:{key}:{context}:{provider}:open -->\n\n"
            f"**XP QA · {plain(provider)} / {plain(finding['native_rule'] or finding['kind'])}**\n\n"
            f"Finding ID: `{key}`\n\n"
            f"{plain(finding['explanation'])}\n\n**Investigate:** {plain(finding['action'])}\n\n"
            f"**Verify:** {plain(finding['validation'])}\n\n"
            f"**Related gates:** {plain(', '.join(finding['related_gates']) or 'none')}\n\n"
            f"**Evidence:** {plain(finding['evidence'])} · [Run artifacts]({url})"
        )
        new.append({"path": loc["path"], "line": loc["line"], "side": "RIGHT", "body": body})
    for key, (comment, match) in previous.items():
        if key in keys or key in aliases or match[4] == "resolved":
            continue
        if feedback["outcome"] == "inconclusive" or provider_identity(feedback, match[3]) != match[2]:
            uncertain += 1
        else:
            resolved.append((comment, match, key))
    if new:
        current()
        api.request(pull + "/reviews", {
            "commit_id": sha, "event": "COMMENT", "body": f"XP QA diagnostics for `{sha[:12]}`.",
            "comments": new[:limit],
        })
    threads = dict(api.threads(pr)) if resolved or reopened else {}
    for entries, state, message in (
        (resolved, "resolved", "Resolved in this evaluation"),
        (reopened, "open", "Observed again in this evaluation"),
    ):
        for comment, match, key in entries:
            current()
            thread = threads.get(comment["id"]) or threads.get(comment.get("node_id"))
            if thread is None:
                raise ValueError("Could not locate the GitHub review thread")
            if thread["isResolved"] != (state == "resolved"):
                api.set_thread(thread["id"], state == "resolved")
            marker = f"<!-- xpqa-progress:v1:{key}:{match[2]}:{match[3]}:{state} -->"
            original = comment["body"][match.end():].split("\n\n<!-- xpqa-update -->", 1)[0]
            body = f"{marker}{original}\n\n<!-- xpqa-update -->\n**{message}:** [`{sha[:12]}`]({url})."
            api.request(f"/pulls/comments/{comment['id']}", {"body": body}, method="PATCH")
    for comment, match, key in migrated:
        current()
        body = f"<!-- xpqa-progress:v1:{key}:{match[2]}:{match[3]}:open -->{comment['body'][match.end():]}"
        api.request(f"/pulls/comments/{comment['id']}", {"body": body}, method="PATCH")
    summaries = [
        comment for comment in api.pages(f"/issues/{pr}/comments")
        if (comment.get("user") or {}).get("login") == actor
        and (comment.get("body") or "").startswith(SUMMARY)
    ]
    blockers = ", ".join(plain(b["gate"]) for b in feedback["blockers"][:8]) or "none"
    body = (
        f"{SUMMARY}\n## XP QA Factory\n\nEvaluated `{sha}` · **{plain(feedback['outcome'])}**\n\n"
        f"Inline: {min(limit, len(new))} new, {persistent} persistent, {len(resolved)} resolved, "
        f"{len(reopened)} reopened, {uncertain} indeterminate.\n\n"
        f"Policy blockers: {blockers}.\n\n[HTML, AI feedback, repair plan, SARIF and native evidence]({url})"
    )
    current()
    if summaries:
        api.request(f"/issues/comments/{summaries[0]['id']}", {"body": body}, method="PATCH")
    else:
        api.request(f"/issues/{pr}/comments", {"body": body})


def publish_check(api, feedback, sha, url, run_key):
    outcome = feedback["outcome"]
    enforcement = feedback.get("enforcement")
    conclusion = {"pass": "success", "fail": "failure"}.get(enforcement, "neutral")
    name = "XP QA diagnostic findings"
    # A completed check is a snapshot. If publication is interrupted, a fresh
    # attempt avoids appending duplicate annotations to a partial check.
    annotations = []
    for finding in feedback["findings"]:
        loc = finding.get("location") or {}
        line = loc.get("line")
        path = loc.get("path")
        if not path or type(line) is not int or not 1 <= line <= 2147483647:
            continue
        level = str(finding.get("native_severity")).lower()
        annotations.append({
            "path": path, "start_line": line, "end_line": line,
            "annotation_level": {"error": "failure", "warning": "warning"}.get(level, "notice"),
            "title": f"{finding['provider']} / {finding['native_rule'] or finding['kind']}"[:255],
            "message": f"{finding['id']} {finding['explanation']}"[:4000],
        })
    check = api.request("/check-runs", {
        "name": name, "head_sha": sha, "details_url": url, "external_id": run_key,
        "status": "in_progress",
    })
    endpoint = f"/check-runs/{check['id']}"
    summary = (f"Engineering outcome: {outcome}. Enforcement: {enforcement}. "
               "Certification: not_established. Diagnostic evidence, not proof.")
    for start in range(0, len(annotations), 50):
        api.request(endpoint, {"output": {
            "title": name, "summary": summary, "annotations": annotations[start:start + 50],
        }}, method="PATCH")
    api.request(endpoint, {"status": "completed", "conclusion": conclusion,
                           "output": {"title": name, "summary": summary}}, method="PATCH")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("feedback", type=Path)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", type=int)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--run-id", required=True, type=int)
    parser.add_argument("--run-url")
    parser.add_argument("--publish", choices=("none", "check", "review"), default="review")
    parser.add_argument("--actor", default="github-actions[bot]")
    parser.add_argument("--check", action="store_true", help="Include a check run in review mode")
    args = parser.parse_args()
    data = load_yaml(args.feedback)
    if (not re.fullmatch(r"[0-9a-f]{40}", args.commit)
            or data.get("schema") != "xp-qa-factory/agent-feedback/v1"
            or data.get("candidate_commit") != args.commit
            or data.get("historical_context")
            or not re.fullmatch(r"[0-9a-f]{64}", data.get("policy_sha256") or "")):
        raise ValueError("Invalid PR evaluation identity")
    if args.publish == "none":
        return
    url = args.run_url or f"https://github.com/{args.repo}/actions/runs/{args.run_id}"
    api = GitHub(args.repo, os.environ.get("XPQA_REVIEW_TOKEN") or os.environ["GITHUB_TOKEN"])
    pull = api.request(f"/pulls/{args.pr}") if args.pr else None
    if pull and pull["head"]["sha"] != args.commit:
        raise ValueError("PR head changed; refusing stale publication")
    fork = bool(pull and ((pull["head"].get("repo") or {}).get("full_name", "").lower()
                          != args.repo.lower()))
    if args.publish == "check" or args.check or fork:
        try:
            publish_check(api, data, args.commit, url,
                          f"{args.run_id}:{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}")
        except HTTPError as exc:
            if not fork or exc.code not in (403, 404, 422):
                raise
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
                print(f"GitHub declined a separate check run for the fork head (HTTP {exc.code}). "
                      f"See the evaluation job annotations and [evidence]({url}).", file=summary)
    if args.publish == "review" and pull and not fork:
        publish(api, args.pr, data, args.commit, url, args.actor)


if __name__ == "__main__":
    main()
