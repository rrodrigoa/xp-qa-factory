import argparse
import hashlib
import json
import os
import re
from collections import Counter
from pathlib import Path

from feedback import diagnostic_identity_text, load_yaml
from github_feedback import GitHub, changed_lines, eligible, plain


SUMMARY = "<!-- xpqa-progress:v1 -->"
MARKER = re.compile(r"<!-- xpqa-progress:v1:([0-9a-f]{64}):([0-9a-f]{64}):([a-z-]+):(open|resolved) -->")


def hash_fields(*values):
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def identity(finding):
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
    source = {f["filename"]: changed_lines(f.get("patch") or "") for f in api.pages(pull + "/files")}
    findings = list(eligible(feedback))
    keys = Counter(identity(f) for f in findings)
    previous = {}
    for comment in api.pages(pull + "/comments"):
        match = MARKER.match(comment.get("body") or "")
        if match and (comment.get("user") or {}).get("login") == actor:
            previous[match[1]] = (comment, match)
    new, reopened, persistent, resolved, uncertain = [], [], 0, [], 0
    for finding in findings:
        key = identity(finding)
        loc = finding["location"]
        provider = finding["provider"]
        context = provider_identity(feedback, provider)
        if keys[key] != 1 or context is None:
            uncertain += 1
            continue
        if key in previous:
            comment, match = previous[key]
            if match[2] != context:
                uncertain += 1
            elif match[4] == "resolved":
                reopened.append((comment, match))
            else:
                persistent += 1
            continue
        if loc["line"] not in source.get(loc["path"], set()):
            continue
        body = (
            f"<!-- xpqa-progress:v1:{key}:{context}:{provider}:open -->\n\n"
            f"**XP QA · {plain(provider)} / {plain(finding['native_rule'] or finding['kind'])}**\n\n"
            f"{plain(finding['explanation'])}\n\n**Investigate:** {plain(finding['action'])}\n\n"
            f"**Verify:** {plain(finding['validation'])}\n\n"
            f"**Related gates:** {plain(', '.join(finding['related_gates']) or 'none')}\n\n"
            f"**Evidence:** {plain(finding['evidence'])} · [Run artifacts]({url})"
        )
        new.append({"path": loc["path"], "line": loc["line"], "side": "RIGHT", "body": body})
    for key, (comment, match) in previous.items():
        if key in keys or match[4] == "resolved":
            continue
        if feedback["outcome"] == "inconclusive" or provider_identity(feedback, match[3]) != match[2]:
            uncertain += 1
        else:
            resolved.append((comment, match))
    if new:
        current()
        api.request(pull + "/reviews", {
            "commit_id": sha, "event": "COMMENT", "body": f"XP QA diagnostics for `{sha[:12]}`.",
            "comments": new[:limit],
        })
    for entries, state, message in (
        (resolved, "resolved", "Resolved in this evaluation"),
        (reopened, "open", "Observed again in this evaluation"),
    ):
        for comment, match in entries:
            current()
            marker = f"<!-- xpqa-progress:v1:{match[1]}:{match[2]}:{match[3]}:{state} -->"
            original = comment["body"][match.end():].split("\n\n<!-- xpqa-update -->", 1)[0]
            body = f"{marker}{original}\n\n<!-- xpqa-update -->\n**{message}:** [`{sha[:12]}`]({url})."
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("feedback", type=Path)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", required=True, type=int)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--run-id", required=True, type=int)
    args = parser.parse_args()
    data = load_yaml(args.feedback)
    if (not re.fullmatch(r"[0-9a-f]{40}", args.commit)
            or data.get("schema") != "xp-qa-factory/agent-feedback/v1"
            or data.get("candidate_commit") != args.commit
            or data.get("historical_context")
            or not re.fullmatch(r"[0-9a-f]{64}", data.get("policy_sha256") or "")):
        raise ValueError("Invalid PR evaluation identity")
    url = f"https://github.com/{args.repo}/actions/runs/{args.run_id}"
    publish(GitHub(args.repo, os.environ["XPQA_REVIEW_TOKEN"]), args.pr, data, args.commit, url)


if __name__ == "__main__":
    main()
