# XP QA Factory quickstart

Install the reviewed Factory revision in Python 3.12 or later with `python -m pip install '.[quality]'`. Generate a proposed policy, review its scope and rules, then place the approved file on the target branch before enabling PR enforcement.

```bash
xp-qa init . --type python --source src --output xpqa-policy.proposed.yaml
xp-qa . --policy xpqa-policy.proposed.yaml --output ../xpqa-evidence
```

| Project | Proposal |
| --- | --- |
| Python | Inventory and Ruff checks for syntax and common Python errors. |
| JavaScript | Scoped JS/JSX evidence with an operator-provisioned ESLint and SARIF formatter. |
| TypeScript | Scoped TS/TSX evidence with an operator-provisioned ESLint TypeScript configuration and SARIF formatter. |

The JavaScript and TypeScript proposals use `--type javascript` and `--type typescript`. Supply the executable, configuration and formatter at the paths in the proposal or change the policy to match your evaluator image. The stock image provides the Python toolchain.

## GitHub pull requests

Replace every `FACTORY_SHA` placeholder with the same complete, reviewed Factory commit SHA. Set `XPQA_EVALUATOR_IMAGE` to the `ghcr.io/OWNER/REPO@sha256:…` reference recorded by the evaluator release, and commit your reviewed policy at `.github/xpqa-policy.yaml` on the base branch.

```yaml
name: Engineering verification
on: pull_request
permissions:
  contents: read
jobs:
  qa:
    if: github.event.pull_request.head.repo.full_name == github.repository
    permissions:
      contents: write
      checks: write
      pull-requests: write
    uses: rrodrigoa/xp-qa-factory/.github/workflows/xpqa-pr.yml@FACTORY_SHA
    with:
      action-ref: FACTORY_SHA
      image: ${{ vars.XPQA_EVALUATOR_IMAGE }}
      policy: .github/xpqa-policy.yaml
      mode: regression
      publish: review
  fork-qa:
    if: github.event.pull_request.head.repo.full_name != github.repository
    uses: rrodrigoa/xp-qa-factory/.github/workflows/xpqa-reusable.yml@FACTORY_SHA
    with:
      action-ref: FACTORY_SHA
      image: ${{ vars.XPQA_EVALUATOR_IMAGE }}
      policy: .github/xpqa-policy.yaml
      mode: regression
```

The evaluator reads the exact base policy and runs both Git snapshots with the same image. Regression mode fails on added findings, degraded configured metrics, new failed gates or inconclusive evidence. A verified base rejection can pass the regression check if head preserves its results. The evidence keeps the absolute outcome and individual gates visible.

Checks, inline comments and SARIF carry the finding ID. Find the record with `xp-qa explain FINDING_ID --feedback agent-feedback.yaml`. Source findings from a fork appear on the evaluation job when GitHub limits its token to read access. See [GitHub integration](github-integration.md) for publication, agent handoff and release verification.

Certification stays `not_established`. Analyzer results are diagnostic evidence, not proof.
