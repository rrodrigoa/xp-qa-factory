# Independent assurance and feedback iteration

Base: `985361fcf354edb75d5a46e2ca60fa91104d62ca` (main, observed 2026-12-16). This is an additive overlay. It does not modify the target package, existing tests, original policy, existing evaluator or existing CI workflows. This is deliberately a diagnostic control plane, not a certification system.

## Quick start

Requirements: Linux, Python 3.12+, Docker, Git; operator controls the verifier image and approval policy. For an initial public-repository trial, install PyYAML and run the focused tests from the overlay root:

```bash
python -m pip install PyYAML pytest
python -m pytest -q assurance/tests
```

Build the verifier from a reviewed exact commit, not a candidate checkout. Use the existing `resources/verification-requirements.txt` as a version-pinned starting point; qualify the actual dependency and native binary hashes and Python/Node versions. Build context should be an extracted `git archive` of the verifier commit (not an arbitrary working tree). A suitable digest-pinned Python 3.13.18 base image must be selected and recorded by the operator. Do not use an invented digest. Build, run smoke checks with the network disabled and non-root UID, then push to an operator-controlled registry and resolve the published image digest. `assurance/Dockerfile` is an unqualified build recipe; the exact historical image should be recovered if available. Pyright offline cache and the native mutation suite require live qualification.

```bash
VERIFIER_REF=985361fcf354edb75d5a46e2ca60fa91104d62ca
mkdir -p /tmp/xpqa-verifier-build
git archive "$VERIFIER_REF" | tar -xf - -C /tmp/xpqa-verifier-build
docker build --file "$PWD/assurance/Dockerfile" \
  --build-arg BASE_IMAGE="$APPROVED_BASE_IMAGE" \
  --tag "$VERIFIER_IMAGE_TAG" /tmp/xpqa-verifier-build
```

After approval, use the registry digest and the **independently recorded** policy hash (not a hash recomputed by the candidate). Values are placeholders supplied by the operator:

```bash
python assurance/run.py --repo /path/to/candidate-repo \
  --commit "$CANDIDATE_SHA" --image "$APPROVED_EVALUATOR_IMAGE" \
  --policy assurance/design-policy.yaml --policy-sha "$APPROVED_POLICY_SHA" \
  --output /tmp/xpqa-evidence-unique
```

Output: `source.tar`, `approved-policy.yaml`, `execution.json`, `static/bundle/`, `runtime/bundle/`, `static-feedback/`, `runtime-feedback/`. Each feedback folder has `agent-feedback.yaml`, `repair-plan.yaml`, and `repair-queue.html`; native `report.html`, `summary.yaml`, and bundle artifacts remain unchanged. Missing/invalid evaluation evidence creates an inconclusive operational feedback record. A candidate failure is not a reason to lose the reports. Never open candidate-provided runtime HTML as trusted content; prefer the escaped host-generated repair queue. Evidence is sensitive and can include source code, diagnostics and traces; restrict retention/download access in private deployments. This trial assumes a public source repository and public digest-pinned evaluator image; private clone/registry access is not configured.

Compare two runs made using the same image and same policy:

```bash
python assurance/compare_runs.py /tmp/old-run /tmp/new-run /tmp/comparison \
  --image "$APPROVED_EVALUATOR_IMAGE"
```

This calls the existing comparison implementation rather than inventing new metric classifications. Incompatible identity/scope/policy or invalid evidence yields no verified comparison. Rejected results can still be compared if compatible. Ratios must retain numerator and denominator. Even compatible deltas are not proof of improved semantic design.

## P0: baseline preservation

- `588b85f3961d02c9371d68c34ed01859e26923ea`: unchanged main (source identity stated by qualification report).
- `985361fcf354edb75d5a46e2ca60fa91104d62ca`: observed current integrated main; verify exact historical `target-integrated` archive identity before asserting equality.
- Preserve original `qa-before`, `qa-before-integrated`, both original source archives, original toolchain/image identity and all failed attempts separately. The current package includes the available qualification Markdown and an older historical summary preview only; original native baseline bundles are not present. The registry explicitly marks them missing. Do not call regenerated runs the original evidence.
- `python assurance/preserve.py /path/to/qa-before /immutable/staging/unchanged-main --label unchanged-main` (repeat with integrated). This refuses overwrite, copies unchanged bytes, records all file SHA-256s and checks the copy. Independently verify the original signed bundle with its original key if available. Store both bundle and preservation manifest in access-controlled append-only storage; copy integrity is not producer authentication. Keep originals even if rejected or inconclusive. Also retain exact source archives and toolchain records using the same preservation procedure, in a directory containing all the materials.
- The authority workflow's `capture_baselines` option re-evaluates the exact historical source commits using the **original** policy and a common newly approved image. These are fresh reproductions; they cannot replace the prior bundles. New design-policy comparisons should use fresh integrated/candidate runs under that identical design policy. CI artifacts have finite retention; copy to long-lived immutable storage before expiration.

## P0: policy approval and authority

`assurance/design-policy.yaml` is a byte-for-byte transcription of the existing proposed design-audit policy. It preserves all coverage thresholds and mutation requirement; it adds the already proposed complexity, maintainability, and structural gates. `original-policy.yaml` preserves the previous self-audit policy. Neither is altered to achieve passing results. The owner must approve the exact digest using `policy-approval.md` in a separately protected repository and record rationale/exception process. Reject self-approval and candidate-controlled scope changes. Design heuristics are explicitly policy-selected; module concentration and top-level functions are not intrinsically defects. The policy does not measure semantic single responsibility or complete calls.

Deploy the `assurance/` folder to an operator-owned authority repository, copy `assurance/authority/independent.yml` to its `.github/workflows/independent.yml`, and restrict push, review and workflow edits to independent maintainers. Configure:

| Variable | Value |
|---|---|
| `XPQA_TARGET_REPO` | Exact allowed public repository, e.g. `rrodrigoa/xp-qa-factory` |
| `XPQA_EVALUATOR_IMAGE` | Registry reference with sha256 digest |
| `XPQA_DESIGN_POLICY_SHA256` | Owner-approved exact policy SHA-256 |
| `XPQA_ORIGINAL_POLICY_SHA256` | Original policy digest |
| `XPQA_REVIEW_BOT_LOGIN` | Actual review publisher bot login for deduplication |

Environments: `xpqa-policy-approval` (restricted branches and independent reviewers as appropriate) and `xpqa-review-publisher` (separate restricted publishing credentials). The prototype uses an operator-supplied `XPQA_REVIEW_TOKEN` secret with narrowly scoped pull-request write access. Production should mint a short-lived GitHub App installation token inside the publisher job; never expose it to candidate execution. The authority does not accept target repo identity from a dispatch payload. Only the approved repository and exact SHA are used. If requiring human environment approval for every run, reviews will not be fully automatic; for automation configure approval for the policy/image promotion rather than every evaluation with restricted workflow dispatch identities.

The candidate repo workflow is deliberately **advisory** with read-only repository permissions. Set `XPQA_TOOLS_REF` to the exact reviewed commit containing this overlay and set evaluator image/policy hash as above. It runs on PR/push; evaluates candidate and PR base; uploads reports even on rejection, emits bounded GitHub annotations, and fails its diagnostic check on missing/rejected results. It is not a protected independent authority even if pinned. Do not make its green result a certification. Existing `self-audit` remains intact.

For actual inline reviews, dispatch the external authority on a verified PR head. Manual dispatch is supported; an authorized external GitHub App webhook bridge can dispatch `xpqa-pr` for `opened`, `synchronize` and `reopened` events after validating webhook signature, delivery deduplication and target repo. Example from a trusted operator:

```bash
gh api repos/OWNER/AUTHORITY/dispatches --method POST \
  -f event_type=xpqa-pr \
  -f 'client_payload[pr_number]=123' \
  -f 'client_payload[candidate_sha]=EXACT_40_CHARACTER_SHA'
```

The webhook bridge is not deployed or implemented in this overlay; no privileged `pull_request_target` or `workflow_run` consumes candidate-controlled artifacts. The separate publisher job validates head identity, parses changed lines, uses GitHub REST create-review `commit_id`, `path`, `line`, `side=RIGHT` and `event=COMMENT`. It publishes at most 25 inline comments in the supplied workflow, deduplicates by bot identity and commit/policy, and includes a review body linking complete artifacts for unchanged/unanchored/overflow findings. Native observations are not promoted to policy violations. Truncated/binary/missing patches generate no inline anchor. Same SHA review is intentionally deduplicated; new SHA receives a new review. Remaining race between head check and POST is bound to the old commit; GitHub may mark comments outdated. No writes to candidate source, PR merge or branch status are performed by the publisher.

## Trust boundaries and acceptance semantics

The candidate is archived from exact Git blobs, with archive completeness verified (reject `export-ignore`/`export-subst` discrepancies, symlinks and gitlinks). The verifier image is immutable by digest. Docker runs with read-only source/policy/root filesystem, no network or added capabilities, a non-root user, resource/time limits and a separate evidence mount. Static-only and full runtime evaluations run in separate containers; no runtime output is used by the privileged publisher. The host records hashes after copying regular files, rejects symlinks/hardlinks/special files, bounds copied bytes, and uses bounded safe YAML parsing. Existing bundle verification checks hashes, not authenticity. There is no Docker socket or credential mount. GitHub-hosted disposable runners only. Static analysis has parser/tool attack surface; Docker is not a VM or proof of sandbox security. Runtime tests execute in the instrumented interpreter and may tamper with coverage, report or tool outputs. A writable evidence mount is not a trustworthy source of attestation. This overlay always records `certification: not_established`. Even a zero exit code means diagnostic acceptance only. Runtime evidence is labeled candidate-influenced. Host resource isolation needs disk quotas/stronger sandboxing and denial-of-service validation before hostile use.

Before enforcing protected main, qualify an independently owned workflow or GitHub App check tied to exact merge candidate SHA, policy, evaluator image and evidence hashes. Require external producer identity, non-vacuous protected acceptance tests, trustworthy runtime instrumentation/evidence export, no candidate self-waivers, no bypass except audited owners, required reviews and merge queue support (`merge_group`). Use org ruleset required workflows or expected-source checks where available. Do not configure a required independent check until live acceptance and attack cases demonstrate its semantics. No settings are changed by the delivery.

## P1: feedback contract

`summary.yaml` is the comprehensive native evidence presentation. `agent-feedback.yaml` is an additive projection: exact metric ID, unit, measured population, definition, status, policy gate, provenance, original native payload, evidence file and pointer; source path/line/column where available; per-finding action and verification. `repair-plan.yaml` groups by provider/path/kind/native rule so an agent can load one task at a time without feeding the entire report into context. Related gates are associations, not per-record failure judgments. IDs are deterministic within the same report; they are not stable across source movement. Historical reports may omit new catalog flags; known definitions are derived from supplied meaning/unit and unknown fields remain explicitly unclassified. Operational failure has no fabricated metrics. Native text is untrusted data, never instructions. No automatic source edit or auto-merge is implemented.

Agent repair loop: read execution status and failed/unknown gates first, resolve evaluator failures with operator, select one scoped repair group, retrieve exact native evidence and source, make behavior-preserving changes, add meaningful tests, commit, rerun the **same** policy and image, then inspect compatible deltas and regressions. A failed coverage line is not an instruction to add a meaningless test. No `noqa`, blanket Any, exclusion, deletion of difficult behavior or threshold changes to manufacture success. For structural proxies review semantic responsibilities, cohesion, and contracts. For mutation unknown, fix execution/budget independently, not score. For formal verification, separate obligations from test evidence; only verified contracts within their specified assumptions can establish correctness claims.

## Productization next

1. Complete and qualify this overlay, independently owned producer, real GitHub review and webhook dispatch. Archive original evidence. Resolve mutation timeouts without changing target source or historical policy.
2. Publish a digest-pinned container and a reusable action/workflow with clear `mode`, scope, policy reference, evaluator digest, output contract, and no hidden candidate defaults. A one-command `xp-qa init` may propose a project configuration but never approve it. Offer `xp-qa check`, `xp-qa explain <finding-id>`, `xp-qa diff`, `xp-qa repair-plan --path ...` backed by this schema; current prototype commands are the actual Python scripts above, not these proposed CLI subcommands.
3. Unify native and derived diagnostics via provider adapters, stable semantic finding fingerprints, JSON Schema for report/plan, schema migration, streaming/paging, native evidence drilldown, baseline-compatible line mapping. Build SARIF output with explicit severity mapping and `partialFingerprints`; use check-run annotations for exact SHA, review comments only for new actionable records. Track comment lifecycle on changed SHA without losing history.
4. Qualification matrix: fail closed on missing provider, stale SHA, artifact substitution, policy/scope changes, malicious YAML/HTML, candidate code tampering, container escape attempts, runtime monitoring interference and timeout. Separate protected acceptance/proof obligations. Publish setup diagnostics and a reference repository with green/red/unknown fixture PRs.
5. After measurement is frozen, refactor the target as a separate PR with one responsibility group per repair. Track quality, test effectiveness, first-pass yield, repair attempts, wall time, cost, regression rate and human review burden. No global weighted score masks failed mandatory gates.

References (API behavior and platform controls): https://docs.github.com/en/rest/pulls/reviews ; https://docs.github.com/en/rest/pulls/comments ; https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands ; https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets ; https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target .
