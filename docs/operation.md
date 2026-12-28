# Operator integration

## Trust boundary

Install the factory and analyzer dependencies in a protected environment; do not install the candidate's build configuration as a trusted factory dependency. Supply the policy from an independently controlled repository. Run candidate tests in a separate restricted execution environment with no production credentials, network access only as explicitly authorized, and immutable source and policy where practical. The current Python process runner is not a sandbox. Candidate tests can execute arbitrary code, forge in-process evidence, modify files, or launch child processes. Environment filtering and before/after hashes are defense in depth, not an isolation guarantee. The manifest covers scoped Python files and policy only, not all dependencies or repository content. Bind the report to an independently verified Git commit/tree and environment digest in CI. Publish evidence using a separate trusted job and attestation mechanism; this library does not sign artifacts.

Tool commands run with a restricted inherited environment and dedicated HOME; raw output may contain secrets from the target itself. Keep output access-controlled. Timeout kills the POSIX process group; Windows descendant termination is not guaranteed. No execution size cap is applied to raw logs; enforce disk and CPU quotas externally. Parser input is bounded at 32 MiB for native stdout. Source and runtime analysis are not designed to consume hostile arbitrarily large projects without resource limits.

## CI integration

1. Check out the exact candidate commit in a disposable runner. Install locked verifier and application test dependencies from trusted locations.
2. Fetch approved policy independently, run `xp-qa` against that checkout, and archive the entire output regardless of exit code.
3. Enforce required status checks on the verified candidate revision and independently authenticate the report/artifacts. Never allow a candidate workflow to replace the protected verifier or publish the required check itself.
4. Return the YAML to the implementation agent for remediation; submit each new candidate to the same protected evaluator.
5. Record each feature ID, specification revision, candidate commit, attempt number, report digest and gate decision in the external audit ledger. Rework analytics are intentionally owned by the orchestration system, not inferred from an isolated report.

## Provider qualification

For each installed optional tool version, execute a known-good and known-defective fixture. Test invalid configuration, parser failure, suppression behavior, absent input, native failure exit codes and required missing evidence. Verify raw evidence pointers and compare against native CLI output. Pin the qualified versions in the protected runner. A native tool status is not a substitute for verifying analysis scope.

The design follows the XP development skills' guidance for typed provider boundaries, evidence provenance, independent policy decisions, non-fabricated findings, source layout, and positive/negative/adversarial tests. The library uses a small composition root (`Factory`), provider protocol, command runner and separate presentation layer. It intentionally has no universal score or automatic code modification.
