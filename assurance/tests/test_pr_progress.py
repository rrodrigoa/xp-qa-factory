from copy import deepcopy

import pytest

from github_feedback import GitHub
from pr_progress import publish
from test_assurance import SHA, build, summary


class PullAPI:
    def __init__(self):
        self.sha = SHA
        self.comments = []
        self.summaries = []
        self.resolutions = {}

    def threads(self, pr):
        return [(c["node_id"], {"id": c["node_id"], "isResolved": self.resolutions[c["node_id"]]})
                for c in self.comments]

    def set_thread(self, thread, resolved):
        self.resolutions[thread] = resolved

    def pages(self, path):
        if path.endswith("/files"):
            return [{"filename": "src/a.py", "patch": "@@ -2 +3 @@\n-old\n+new"}]
        return self.summaries if path.startswith("/issues") else self.comments

    def request(self, path, payload=None, method=None):
        if payload is None:
            return {"head": {"sha": self.sha}}
        actor = {"login": "github-actions[bot]"}
        if method == "PATCH":
            collection = self.summaries if path.startswith("/issues") else self.comments
            next(c for c in collection if c["id"] == int(path.rsplit("/", 1)[1])).update(payload)
        elif path.endswith("/reviews"):
            for c in payload["comments"]:
                number = len(self.comments) + 1
                node = f"thread-{number}"
                self.comments.append({**c, "id": number, "node_id": node, "user": actor})
                self.resolutions[node] = False
        else:
            self.summaries.append({**payload, "id": 1, "user": actor})


def test_progress_retains_one_summary_and_does_not_resolve_missing_provider():
    api = PullAPI()
    feedback = build(summary(), SHA, "isolated_static_diagnostic")
    feedback["providers"] = {"coverage": {"status": "findings", "version": "fixture"}}
    url = "https://github.com/example/repo/actions/runs/1"
    publish(api, 1, feedback, SHA, url)
    publish(api, 1, feedback, SHA, url)
    assert len(api.comments) == len(api.summaries) == 1
    assert api.comments[0]["line"] == 3
    assert "<script>" not in api.comments[0]["body"]
    incomplete = deepcopy(feedback)
    incomplete["findings"] = []
    incomplete["providers"]["coverage"]["status"] = "error"
    publish(api, 1, incomplete, SHA, url)
    assert "Resolved in this evaluation" not in api.comments[0]["body"]
    assert "1 indeterminate" in api.summaries[0]["body"]
    complete = deepcopy(feedback)
    complete["findings"] = []
    publish(api, 1, complete, SHA, url)
    assert "Resolved in this evaluation" in api.comments[0]["body"]
    assert "1 resolved" in api.summaries[0]["body"]
    assert api.resolutions == {"thread-1": True}
    publish(api, 1, feedback, SHA, url)
    assert api.resolutions == {"thread-1": False}
    assert len(api.comments) == 1
    api.sha = "b" * 40
    with pytest.raises(ValueError, match="head changed"):
        publish(api, 1, feedback, SHA, url)


def test_graphql_thread_lookup_and_mutations(monkeypatch):
    api = GitHub("owner/repo", "fixture-token")
    requests = []

    def request(url, payload, method):
        requests.append((url, payload, method))
        nodes = [{"id": "thread", "isResolved": False,
                  "comments": {"nodes": [{"id": "new-node-id", "fullDatabaseId": "3000000010"}]}}]
        return {"data": {"repository": {"pullRequest": {"reviewThreads": {
            "nodes": nodes, "pageInfo": {"hasNextPage": False},
        }}}}}

    monkeypatch.setattr(api, "_request", request)
    assert dict(api.threads(2))[3000000010]["id"] == "thread"
    api.set_thread("thread", True)
    api.set_thread("thread", False)
    assert requests[0][1]["variables"]["pr"] == 2
    for call, operation in zip(requests[1:], ("resolveReviewThread", "unresolveReviewThread")):
        url, payload, method = call
        assert url == "https://api.github.com/graphql" and method == "POST"
        assert operation + "(input:" in payload["query"]
        assert payload["variables"] == {"id": "thread"}
