# Provider evidence and limitations

A provider is an adapter around a native analyzer, not a source of business judgment. Each result records the tool, version, execution state, evidence type, scope statement, limitations, native records, and raw artifact identities.

## Structural inventory

`inventory` walks explicit production roots independently of pytest. AST nodes provide source names, source lines, definition type, decorators and import syntax. NetworkX computes directed graph degrees and strongly connected components on the syntactically resolved internal import graph. An edge from `from a import b` to an existing `a.b` is a static candidate relationship, not guaranteed runtime dispatch. Namespace layouts and duplicate module names can require more precise roots. No unsupported call graph or cohesion classification is inferred. Syntax errors retain the Python exception type and location.

## Runtime coverage

`coverage` runs pytest in a separate process with an operator-generated pytest configuration, plugin autoload disabled, and Coverage.py branch collection. It clears normal coverage exclusion patterns, explicitly asks Coverage.py to report on every discovered production Python file, and preserves the native JSON. Test contexts are captured by switching context at setup. Conftest hooks still run. A candidate can modify Python instrumentation; this is not adversarially secure. Native output is collected for the main process only; subprocess coverage is not combined.

| Metric | Denominator | Numerator |
| --- | --- | --- |
| `line` | Coverage.py executable statements | Coverage.py covered statements |
| `branch` | Coverage.py source branch possibilities | Coverage.py covered branches |
| `function_entry` | AST named function and async-function definitions | matching `PY_START` event |
| `class_method_entry` | AST methods directly owned by classes | matching `PY_START` event |
| `class_all_methods_entry` | Classes with at least one AST-owned method | classes with all such method entries observed |
| `block` | `dis` bytecode segments, split at jumps, returns, raises, yields and exception boundaries | segments with any observed instruction offset |

Class definition execution does not count as class method execution. Nested functions are tracked independently. Abstract, stub and unreachable definitions are not automatically waived. Classes without methods and metrics with no opportunities have no denominator. These are structural observations, not a complete source-level CFG, MC/DC, feasible-path analysis, or proof that a method behaves correctly. Some interpreter-generated segments may not emit observable instructions; evaluate feasibility before using a 100% block threshold. Python compiler versions can change these metrics. Runtime identity is based on path, qualified name and first line; dynamic or rewritten code can collide with this identity. Missing or ambiguous AST mapping is reported as an integrity issue.

Coverage omissions are reported individually with pointers to the native JSON; function-entry and block observations point to reconciled records or raw runtime observations. Native source-level branch output may not list individual missing arcs from entirely unexecuted branches. The denominator retains Coverage.py's native total.

## Static quality

- [Ruff](https://docs.astral.sh/ruff/): `--isolated --ignore-noqa` with explicit source files and operator-selected rule sets; retains native rule code and fix metadata. No severity is fabricated.
- [Radon](https://radon.readthedocs.io/): `cc -j` records native complexity and rank. These are measurements, not violations. No threshold is implicit.
- [Pyright](https://microsoft.github.io/pyright/): strict generated config with type-ignore comments disabled; native severity and rule are retained. Inline Pyright directives and dependency environment can still affect analysis; audit these separately.
- [Bandit](https://bandit.readthedocs.io/): explicit files and `--ignore-nosec`; preserves native severity and confidence; static rule findings do not prove exploitation.
- [Grimp](https://grimp.readthedocs.io/): operator declares package names; native import graph and import details are retained. It does not automatically judge architecture quality.

These optional adapters require live tool qualification in the target environment. Their commands and parsing are version-sensitive. CLI output shape mismatches fail rather than being translated into a pass.

## Additional native tools

The `external` provider uses an explicit executable and arguments, native version probe, exit-code mapping, and optional JSON, JSON Lines, CrossHair diagnostic text or SARIF stdout parser. It does not invent normalized proof, mutation, or architecture classifications from prose. For JSON, the entire native object is retained; for SARIF, native rule IDs, locations, levels and results are retained. JSON Lines preserves each native record (for example `cosmic-ray dump` from an independently produced session). CrossHair diagnostic lines retain the native level, path, line and message; absence of such lines is never a proof. Text output remains raw evidence. A `completed` status only means the configured native success code was observed. Use a protected wrapper that enforces the exact independent proof obligations, required scope and allowed assumptions before making a formal provider mandatory.

| Framework | Integration path | Evidence and limit |
| --- | --- | --- |
| Import Linter | `lint-imports` with protected config | declared import contracts; not architecture optimality |
| Tach | operator-selected `tach check` invocation | configured dependency constraints; not complete runtime coupling |
| Joern | protected CPG query wrapper | native query results; Python analysis is incomplete for dynamic behavior |
| CodeQL | protected CLI/query suite; wrapper emits SARIF | rule-specific data/control-flow findings; not absence of all bugs |
| Mutmut / Cosmic Ray | isolated mutation workspace and tool-native export wrapper | selected killed/surviving mutants; not original-code correctness |
| Hypothesis | pytest tests using protected properties, explicit plugin setup if needed | observed generated cases; not exhaustive proof |
| CrossHair | `crosshair check` | bounded counterexample search; no counterexample is not proof |
| ESBMC | protected harness and explicit bounds | bounded verification under supported semantics |
| Nagini | protected contracts and verifier wrapper | scoped deductive proof under assumptions |
| Dafny | protected source/contract, verification and build wrapper | deductive proof of verified source, not arbitrary Python |
| TLA+/TLC | protected model and model-checking configuration | model properties, not implementation conformance |
| OPA | protected policy wrapper | native policy evaluation; input authenticity is external |
| in-toto / SLSA | independently controlled attestation and verification pipeline | provenance; not correctness |

These are extension integration paths, not dedicated, tested adapters in this release. Use `examples/external-policy.yaml` as a template and adapt commands to installed versions. No generic success exit code is evidence of a mathematical theorem; verify tool-native outputs and obligation completeness in the wrapper.
