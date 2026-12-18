# XP QA Factory on GitHub Actions

Use an immutable factory commit SHA in the workflow reference. This integration is a prerelease interface. Check out the candidate and select a policy explicitly.

```yaml
name: Engineering verification
on: [pull_request, push, workflow_dispatch]
permissions:
  contents: read
jobs:
  qa:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
        with:
          ref: ${{ github.event.pull_request.head.sha || github.sha }}
          persist-credentials: false
      - uses: rrodrigoa/xp-qa-factory@FACTORY_COMMIT_SHA
        id: qa
        with:
          policy: .github/xpqa-policy.yaml
          mode: observe
```

Alternatively call `rrodrigoa/xp-qa-factory/.github/workflows/xpqa-reusable.yml@FACTORY_COMMIT_SHA` as a job and pass `action-ref` with the same SHA plus `policy`. The workflow uses a read-only token. Use a base-controlled policy and evaluator for enforcement in repositories where contributors can change the policy or workflow. Policies that configure external provider commands can execute those commands independently of the `run-tests` input. Review the policy before running it.

Start with the existing example policies. Choose required providers for your repository and enable `run-tests: 'true'` if the policy requires runtime evidence. The default leaves candidate pytest disabled. The default project is the repository root and the evaluator runs on Linux with Python 3.13.18. Set `project` for a subdirectory, `retention-days` for a 1–90 day artifact lifetime within repository limits, `timeout` for a bounded evaluation, and `sarif-budget` to cap source diagnostics.

Observe mode retains a rejected engineering decision and allows the Actions check to pass when a verified bundle records that rejection. Missing, invalid or inconclusive evidence fails the check. Strict mode requires verified acceptance. The step outputs the evaluated commit, engineering outcome, enforcement result, SARIF file path and evidence artifact ID where available. Reports and underlying native evidence are retained before the composite action returns.

## PR feedback and code scanning

Annotations come from source diagnostics in tracked Python files. The independent review publisher accepts only static diagnostics from its operator workflow and anchors comments to lines added or edited in the exact evaluated PR head. It checks the head before posting and deduplicates reviews for the same commit and policy. Follow the authority deployment and manual dispatch steps in [Independent assurance](independent-assurance.md). Write access and the configured review identity are required. A fork PR can still use the read-only evaluator to generate evidence.

SARIF contains bounded source locations, rule identifiers, native severity when present, evidence pointers and repair guidance. Ambiguous repeated diagnostics use occurrence identities. Records with no reliable source anchor remain in the ordinary reports. Severity defaults to note when the native value has no direct SARIF equivalent.

For a Code Scanning enabled repository, upload the retained SARIF in a trusted publication job with `security-events: write`, a stable category and the evaluated commit. Keep this permission out of the candidate execution job. Use GitHub's [upload-sarif integration](https://docs.github.com/en/code-security/how-tos/find-and-fix-code-vulnerabilities/integrate-with-existing-tools/upload-sarif-file) for commit attribution and eligibility details. The composite action exposes the SARIF file and leaves publication to the caller.

## Qualification status

The action provides observe and strict modes. Regression-only enforcement, cross-revision review lifecycle, a separately authenticated check run and live Code Scanning and review publication qualification remain open. The read-only workflow produces a normal GitHub Actions check and can run on fork PRs. The authority workflow remains a separate deployment.
