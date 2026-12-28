# Extended assurance capabilities

## Architecture

Enable `architecture` to obtain module import observations, NetworkX strongly connected components and degree measurements, per-function syntactic call expressions and parameter counts, per-class receiver-attribute sharing components, and exact AST body matches. These are derived observations, not native diagnostic severities or a complete resolved call graph. A class with disconnected receiver-attribute components is not necessarily poorly designed; stateless behavior is valid. Calls are explicitly unresolved. Module import targets not mapped to scoped modules are retained. Native Grimp remains a separate provider.

To enforce architectural intent, add `options.architecture.forbid_cycles` and `forbidden_imports`. Each forbidden import has an operator-defined `id`, `source`, and `target` module prefix. Rule identifiers in these findings are policy identifiers, not analyzer-native classifications.

`radon-mi` captures native maintainability index and rank; `radon` captures native complexity classifications and maximum observed complexity. Native Ruff, Pyright and Bandit results retain rule identifiers and original records. Numeric `metric_gates` compare top-level scalar metrics from required providers using `ge`, `le`, or `eq`. Missing, nonnumeric or unavailable evidence produces an unknown gate.

## Mutation testing

Install the verification extra and ensure `cosmic-ray` is on the operator's PATH. Enable `cosmic-ray` and `--run-tests`. Each configured source root is mutated in a fresh disposable workspace, not the original checkout. The provider copies scoped production and test resources, creates a protected pytest launcher and native TOML configuration, then runs `init`, `baseline`, `exec`, and `dump`. The raw output and session database are retained when available. A timeout or nonzero phase prevents successful completion. The score uses only native normal killed and survived outcomes. Other outcomes are unresolved, not silently counted as killed. Add an explicit mutation score gate if effectiveness is required. Projects needing non-Python fixtures or nontrivial package installation need an operator-managed isolated workspace; the built-in workflow currently copies Python files only. The native workflow records an unmutated baseline, initialized job inventory, final job reconciliation, source restoration and native results. Qualification is specific to installed versions and retained external evidence. Native timeout markers remain unresolved even when Cosmic Ray labels them killed.

Enable the `mutmut` provider for fresh native POSIX orchestration and complete per-mutant metadata, including killed jobs. Windows returns unavailable for this workflow. The provider name `mutmut` is reserved; rename any pre-existing external provider using that name. For an operator-managed workflow, use the operator-configured external adapter with `format: mutmut` and a command emitting a complete native mutant inventory. The parser expects a `mutant: outcome` per line. Mutmut version-specific output, inclusion of killed mutants, cache reset, baseline and total-job reconciliation must be qualified before making this provider required. A cached `mutmut results` alone cannot establish provenance of a fresh mutation run. Do not enable it as a mandatory gate until qualified.

## Protected acceptance and formal checks

Place acceptance test files or theorem harnesses in the protected policy directory, outside the candidate checkout. Calculate SHA-256 of each file, and map the file name to the digest under `trusted_inputs`. `acceptance` runs the names declared in `options.acceptance_tests` when `--run-tests` is present. It records native pytest JUnit outcomes. Skipped or empty tests cannot complete successfully. Example:

```yaml
providers: [inventory, acceptance]
required: [inventory, acceptance]
trusted_inputs:
  test_acceptance.py: <replace-with-64-character-sha256>
options:
  acceptance_tests: [test_acceptance.py]
```

External commands may refer to copied protected files using `{trusted:filename}`. The policy and declared files are hashed before and after execution. The formal formats `esbmc`, `dafny`, `nagini`, and `tlc` recognize conservative native result markers. A success requires a zero exit status, a configured success exit code, and an explicit protected input reference. This is not a proof of the actual Python program: no claim is made about the semantic adequacy of the theorem, verifier assumptions, unsupported constructs, or model/implementation conformance. These adapters are fixture-tested, not live-qualified. The external CrossHair adapter retains source diagnostics and explicitly records that no proof claim is made; absence of a counterexample is not proof. External tools run operator-specified commands and may execute arbitrary code. Independently review protected contracts for vacuity, unauthorized assumptions, and domain completeness.

## Evidence bundles

An intact analysis writes `bundle-manifest.json`, which lists hashes for report files, the scoped source manifest, policy, protected inputs and provider evidence. Runtime scratch directories are not signed as evidence. A run with detected scope or evidence mutation is rejected and does not receive a bundle manifest.

```bash
xp-qa verify-bundle /evidence/run-001
xp-qa sign-bundle /evidence/run-001 --private-key /signer/key.pem
xp-qa verify-bundle /evidence/run-001 --public-key /trusted/public.pem
```

Use the integrity extra for Ed25519 support. Generate keys with the organization-approved key management system. Sign only after a protected verifier has independently reviewed the execution and transferred the bundle to the signer. Never give candidate code access to the signing key. An unsigned hash manifest detects accidental changes but cannot authenticate its producer. A signature authenticates the manifest, not the truth of the measurements. The library does not implement an OS sandbox, remote attestation, a transparency log or SLSA certification.

## Revision comparisons and feature analytics

```bash
xp-qa compare /evidence/base /evidence/head > comparison.json
xp-qa record-feature /evidence/head --feature ADO-123 --specification spec-v1 --ledger /trusted/feature-ledger.jsonl
xp-qa feature-metrics --ledger /trusted/feature-ledger.jsonl
```

Comparison calculates deltas only for comparable policy, scope, environment, factory and provider versions. The source and test inventories may still differ. Compare evidence rather than attributing causality to a change. The local feature ledger uses hash-linked append records, rejects duplicate bundles and records failed and unknown gate identities. First-pass yield is first-submission acceptance divided by evaluated feature/specification scopes. Resubmission counts include infrastructure or analysis retries and must not be called confirmed rework without external event classification. The ledger is single-writer; store its trusted head externally to detect truncation or deliberate rewriting. It is not an authenticated event store or a full factory orchestration service.

## Other frameworks

The external provider accepts text, JSON, JSON Lines, SARIF and named diagnostic formats. It can retain native results from Import Linter, Tach, Joern, CodeQL, OPA, in-toto, Hypothesis and other frameworks using explicit operator configuration. These are extension points, not dedicated qualified adapters. For tools that produce artifacts rather than stdout, configure a trusted wrapper that emits the native artifact and retain the actual exit code. Never turn a wrapper's success into a mathematical proof.

Primary native interface references: [Cosmic Ray commands](https://cosmic-ray.readthedocs.io/en/stable/reference/commands.html), [Cosmic Ray tutorial](https://cosmic-ray.readthedocs.io/en/stable/tutorials/intro/index.html), [Mutmut](https://mutmut.readthedocs.io/en/latest/), [CrossHair contracts](https://crosshair.readthedocs.io/en/stable/contracts.html), [ESBMC Python](https://esbmc.github.io/docs/python/), [ESBMC verification algorithms](https://esbmc.github.io/docs/theory/verification-algorithms/), [Dafny reference](https://dafny.org/latest/DafnyRef/DafnyRef.html). Verify against the exact pinned installed versions before accepting native results.

## Independent container execution

`xp_qa_factory.isolation.ContainerExecution` executes an explicit command using an immutable Docker image digest, read-only candidate and protected policy mounts, a separate evidence mount, disabled networking, a non-root user and resource limits. Set `policy_target` for tool-specific protected file extensions. Timeout cleanup removes the named container. The standard Factory runner is not automatically containerized. A writable evidence mount does not authenticate its producer; keep signing authority and trusted checkpoints outside candidate execution.

The external `opa` format requires nonempty Boolean expression results and accepts only when every expression is true. This is an operator-selected policy contract; OPA exit zero alone can contain a false value. Native JSON is retained without invented diagnostic severity.
