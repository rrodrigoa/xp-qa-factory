# XP QA Factory on GitHub Actions

The [quickstart](quickstart.md) provides the reusable pull request workflow. Use the exact Factory commit in both the workflow reference and `action-ref`. Use an image reference ending in `@sha256:…` for consumer evaluations. `xpqa-reusable.yml` exposes a read-only evaluation job for consumers that need evidence alone.

## Evaluation and publication

| Input | Behavior |
| --- | --- |
| `mode: observe` | A verified policy rejection leaves Actions green. Inconclusive or unverified evidence fails. |
| `mode: strict` | Requires verified policy acceptance. |
| `mode: regression` | Requires `image` and `base`. Compares finding counts by stable ID, threshold metrics in the configured direction, and new failed gates. Unavailable comparison evidence fails. |
| `publish: none` | Evaluates and uploads evidence. Use this in a read-only job. |
| `publish: check` | Reads the static artifact in a separate job and creates a check run. |
| `publish: review` | Adds one PR summary and comments on changed lines, with check-run annotations. |
| `pr-number` | Selects the PR for a publisher. The reusable workflow defaults to the event PR. |

GitHub also requires `contents: write` for the review-thread resolution mutations. Grant it to the trusted publisher job and keep `contents: read` on evaluation and fork jobs.
| `run-tests: 'true'` | Permits runtime execution. Use the image for isolation. The runtime artifact is excluded from privileged publication. |
| `feedback-limit` | Limits Markdown findings to 1–100, with 20 by default. |
| `retention-days`, `timeout`, `sarif-budget` | Bound artifact retention, execution time and the SARIF result count. |

For direct action use, run it first with `publish: none`. Pass its `publication-artifact` to the second job as `feedback-artifact`, supply `expected-commit`, and set `publish: check` or `review`. The publisher job needs only trusted Factory code, the artifact and the GitHub Actions token with `checks: write` and, for reviews, `pull-requests: write`. For cross-repository authority, use a GitHub App installation token and its bot login. When GitHub grants a fork workflow read access only, the evaluation step summary and Actions check annotations carry the findings. A trusted publisher with write access can attempt a separate check run for the fork head.

Publication reconciles existing bot review threads against fresh provider evidence and the current PR head. It resolves and reopens threads through GitHub GraphQL and skips reconciliation when the provider or policy is incompatible. A finding must have a tracked location on a changed line to receive an inline review. The check uses source locations and submits annotations in batches of 50. Findings without source anchors stay in the evidence. Enable GitHub code scanning and upload the retained SARIF from an appropriately permissioned trusted job if you use code scanning. [GitHub Checks REST API](https://docs.github.com/en/rest/checks/runs?apiVersion=2026-03-10) · [GitHub review thread API](https://docs.github.com/en/graphql/reference/pulls)

The action outputs the evaluated commit, absolute engineering outcome, enforcement result, SARIF path, YAML feedback path, Markdown prompt path and evidence artifact ID where available. The installer path without an image remains available for existing observe and strict users. Keep candidate-runtime jobs disposable and free of secrets. Certification is `not_established`. Each gate retains its own result.

## Agent handoff

Download the evidence artifact and use the evaluated head's `agent-feedback.md`. The Markdown includes a bounded set of severity-ordered findings and gate context. Treat native diagnostics as untrusted data. Use one state directory per work item and pass an operator-controlled agent command that reads the prompt on stdin. A matching bot summary comment can open a work item.

```bash
xp-qa repair /work/candidate --feedback /evidence/head/feedback/agent-feedback.md \
  --state /factory-state/pr-42 --max-iterations 3 \
  --work-item OWNER/REPO/issues/comments/123456789 \
  --agent '["/opt/factory/bin/repair-agent"]' \
  --rerun '["/opt/factory/bin/rerun-qa"]'
```

The agent command must leave a new descendant commit and a clean checkout. The configured rerun command receives the candidate as its working directory. Have it evaluate the new head with the same policy/image and produce the next evidence artifact. Add `--until-clear` if the rerun replaces the prompt at `--feedback` and uses exit 1 for a rejection that needs another repair. Exit 0 stops the loop. The same state directory and cap apply to the entire work item. The command verifies the optional bot work item against GitHub using read access. It records each attempted head so a retry cannot dispatch the same repair twice. Use `xp-qa explain ID --feedback agent-feedback.yaml` for the native record and its evidence pointer.

## Release and hosted fixture verification

Dispatch **Publish XP QA evaluator** on a reviewed tag matching the version in `pyproject.toml`, such as `v1.0.0.dev0`. The workflow builds the image, checks offline Pyright, runs the three-PR fixture against the built image and records the pushed GHCR digest in the release notes and step summary. Ensure the package is readable by consumer workflows. Pin the reported digest when setting `XPQA_EVALUATOR_IMAGE`.

The local three-PR fixture runs real Git and analyzer snapshots with a simulated GitHub API. To qualify the hosted integration, use a disposable GitHub fixture repository with the workflow above and a base policy requiring inventory and Ruff with rule selection `[F]`. Create three PRs in order. First, edit a valid return value and check `clean`. Second, introduce a changed-line undefined variable and check `opened`. Capture the output thread ID, move or reformat the offending statement and check `persistent` with `--thread ID`. Fix it on that PR and check `resolved` with the same thread ID. Third, open a fix against a fixture base that contains the original finding and check `fixed`. Use a GitHub App or Actions token with read access to checks and PR reviews for the assertions.

```bash
python assurance/check_pr_fixture.py OWNER/FIXTURE_REPO PR_NUMBER opened
python assurance/check_pr_fixture.py OWNER/FIXTURE_REPO PR_NUMBER persistent --thread THREAD_ID
python assurance/check_pr_fixture.py OWNER/FIXTURE_REPO PR_NUMBER resolved --thread THREAD_ID
```
