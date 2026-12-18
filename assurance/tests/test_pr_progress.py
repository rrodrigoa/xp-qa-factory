from copy import deepcopy

import pytest

from pr_progress import publish
from test_assurance import SHA, build, summary


class PullAPI:
    def __init__(self):
        self.sha = SHA
        self.comments = []
        self.summaries = []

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
                self.comments.append({**c, "id": len(self.comments) + 1, "user": actor})
        else:
            self.summaries.append({**payload, "id": 1, "user": actor})


def test_progress_retains_one_summary_and_does_not_resolve_missing_provider():
    api = PullAPI()
    feedback = build(summary(), SHA, "isolated_static_diagnostic")
    feedback["providers"] = {"coverage": {"status": "completed", "version": "fixture"}}
    url = "https://github.com/example/repo/actions/runs/1"
    publish(api, 1, feedback, SHA, url)
    publish(api, 1, feedback, SHA, url)
    assert len(api.comments) == len(api.summaries) == 1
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
    api.sha = "b" * 40
    with pytest.raises(ValueError, match="head changed"):
        publish(api, 1, feedback, SHA, url)
