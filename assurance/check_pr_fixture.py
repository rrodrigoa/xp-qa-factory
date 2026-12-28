"""Assert the live GitHub state of one stage in the three-PR fixture."""

import argparse
import json
import os

from github_feedback import GitHub
from pr_progress import MARKER, SUMMARY


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo")
    parser.add_argument("pr", type=int)
    parser.add_argument("state", choices=("clean", "opened", "persistent", "resolved", "fixed"))
    parser.add_argument("--thread", help="Thread ID returned by the opened stage")
    args = parser.parse_args()
    if args.state in {"persistent", "resolved"} and not args.thread:
        parser.error("Pass the thread ID printed when the fixture opened the review")
    api = GitHub(args.repo, os.environ["GITHUB_TOKEN"])
    sha = api.request(f"/pulls/{args.pr}")["head"]["sha"]
    def is_bot(item):
        return (item.get("user") or {}).get("login") == "github-actions[bot]"
    summaries = [item for item in api.pages(f"/issues/{args.pr}/comments")
                 if is_bot(item) and item["body"].startswith(SUMMARY)]
    if len(summaries) != 1 or f"Evaluated `{sha}`" not in summaries[0]["body"]:
        raise SystemExit("Expected one bot summary for the current head")
    inline = [item for item in api.pages(f"/pulls/{args.pr}/comments")
              if is_bot(item) and MARKER.match(item["body"])]
    expected = int(args.state not in {"clean", "fixed"})
    if len(inline) != expected:
        raise SystemExit(f"Expected {expected} inline findings, observed {len(inline)}")
    check = api.request(f"/commits/{sha}/check-runs?check_name=XP%20QA%20diagnostic%20findings")
    conclusion = "failure" if args.state in {"opened", "persistent"} else "success"
    if not check["check_runs"] or check["check_runs"][0]["conclusion"] != conclusion:
        raise SystemExit(f"Expected the current XP QA check to conclude {conclusion}")
    result = {"head": sha, "summary": summaries[0]["id"], "check": check["check_runs"][0]["id"]}
    if inline:
        threads = dict(api.threads(args.pr))
        thread = threads.get(inline[0]["id"]) or threads.get(inline[0]["node_id"])
        if not thread or thread["isResolved"] != (args.state == "resolved"):
            raise SystemExit("Unexpected GraphQL review thread resolution")
        if args.thread and thread["id"] != args.thread:
            raise SystemExit("The finding switched review threads")
        result["thread"] = thread["id"]
    print(json.dumps(result))


if __name__ == "__main__":
    main()
