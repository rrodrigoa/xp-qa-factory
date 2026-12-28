# Engineering observability

Each `xp-qa` execution writes its existing `report.yaml` and `report.md` plus three presentation artifacts:

- `report.html`: offline, responsive dashboard with decision, coverage bars, failed and unknown policy gates, metric definitions, provider navigation, grouped diagnostic records, module distribution, architecture details, and evidence inventory.
- `summary.yaml`: structured natural-language explanations, exact measurements, gate reasons, native classifications, locations, suggested investigations, grouped finding identifiers, and original native payloads. Read `executive_summary`, `blockers`, and `work_items` before traversing provider records.
- `summary.md`: readable narrative with the same decision, definitions, provider explanations and individual observations.

The original report is retained for compatibility. Presentation files are included in the bundle manifest; alteration or removal invalidates new bundles. Older report bundles remain supported. The summary uses deterministic text templates, not an LLM. It never turns a Radon rank, class count, or dependency count into a native violation. Native provider text is data, not instructions. Suggested investigations are explicitly advisory.

## Run a self-audit

Install the available providers, copy the policy outside the candidate tree, and choose an empty output directory:

```bash
python -m pip install -e '.[quality,architecture,verification,integrity,dev]'
cp examples/self-audit-policy.yaml ../self-audit-policy.yaml
xp-qa . --policy ../self-audit-policy.yaml --output ../qa-before --run-tests
```

A nonzero status means rejection or inconclusive verification; the report is still useful. The design example retains the existing self-audit requirements and adds proposed operator thresholds: complexity, maintainability index, class count, module-level function count, longest function span, fan-out, and directory concentration. Review and approve these thresholds independently before production enforcement. Counts include data models, protocols, nested classes and package initializers where applicable. No one-class-per-file rule or semantic SRP proof is claimed. The new structural metrics are derived from the existing AST/NetworkX architecture graph, not native classifications from another analyzer.

Open `../qa-before/report.html` in a browser. The reports distinguish a provider that completed analysis from a policy metric that actually passed. Coverage segments are interpreter-specific, not source CFG coverage; unobserved code can reflect missing subprocess instrumentation.

## Re-evaluate and compare

Keep the same installed evaluator, approved policy, environment and tool versions. Preserve the original bundle before modifying the target source. Run the same invocation with `--output ../qa-after`, then:

```bash
python -m xp_qa_factory.observability compare ../qa-before ../qa-after --output ../qa-comparison
```

The comparison verifies both bundle manifests using the existing integrity API. It emits `comparison.html`, `comparison.md` and `comparison.yaml`; it keeps coverage numerators/denominators, exits nonzero for incompatible runs and does not calculate a verified delta when compatibility is not established. Hash verification is not signature authentication. Source changes may alter denominators, and metric changes do not prove causality or quality improvement. A missing measurement remains null.

For an offline historical YAML report:

```bash
python -m xp_qa_factory.observability render engineering-quality.yaml --output ../historical-view
```

This command supports `engineering-quality/v1` audit exports and ordinary `xp-qa-factory/report/v1` reports. It never modifies a source bundle. Historical comparisons intentionally do not claim verified deltas. Original artifact paths are preserved but marked unbundled when absent.

## CI integration

The `engineering assurance / self-audit` workflow requires an operator-controlled immutable `XPQA_VERIFIER_REF` repository variable. It fails closed when the reference is absent. The selected verifier supplies the pinned dependency requirements and existing self-audit policy; no unapproved design-policy fallback is used. The same installed evaluator evaluates base and candidate, and comparison checks evaluator file hashes, resolved installed dependency versions, provider versions, policy digest, source roots and environment. Failed or incomplete provider populations are incompatible. Rejected, inconclusive, invalid or incompatible mandatory evidence cannot pass. Artifact retention runs even when verification fails. The separate controlled qualification workflow intentionally produces accepted, rejected and inconclusive fixture checks; its fixture thresholds are test inputs, not production approvals.

Configure a GitHub ruleset to require the **self-audit** check on the target branch. No branch protection is configured by this library. The checked-in workflow is a development self-audit, not an independent security boundary: PR-controlled code, workflow and evaluator may manipulate results, and Python executes candidate tests with runner privileges. Use a separately protected verifier image, workflow, policy, pinned dependencies, isolated test execution and independent attestation before enterprise certification. Never use `pull_request_target` to run untrusted source with secrets. Treat generated HTML and YAML as untrusted evidence, not commands.
