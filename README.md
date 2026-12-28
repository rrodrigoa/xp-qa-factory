# xp-qa-factory

Start with the [quickstart](docs/quickstart.md) for policy proposals, the PR workflow and finding IDs.

A Python library and CLI for collecting attributable software-engineering evidence and producing equivalent human-readable Markdown and machine-readable YAML reports. It does not use an LLM, infer code quality from natural language, or claim correctness from a passing analyzer.

## Installation

Python 3.12+ (CPython). Install in an operator-controlled virtual environment, separate from the candidate checkout.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install '.[quality,architecture,verification,integrity]'
```

Core dependencies are Coverage.py, pytest, NetworkX and PyYAML. Optional analyzers are installed through extras or supplied by the operator. Use a resolved lock file in the independent runner image; version ranges are compatibility constraints, not reproducibility locks.

## Usage

Use `xp-qa init` to propose a starter policy or copy `examples/policy.yaml` for Python runtime coverage. Set `sources`, `tests`, `options.packages`, required providers and thresholds to the actual project. Include all production files in the approved scope. For non-Python projects, use `file_extensions` and operator-configured external providers. Run from an independent verifier environment:

```bash
xp-qa /work/candidate --policy /trusted/policy.yaml --output /evidence/run-001 --run-tests
```

Output must be outside the candidate, empty or nonexistent. The library does not write into the candidate intentionally; tests and external commands may do so. Use only trusted candidate code locally, or an externally isolated runner without secrets and with restricted network and filesystem access. Omit `--run-tests` to skip candidate pytest execution. External providers execute commands explicitly configured by the operator regardless of that flag.

Exit codes: `0` accepted by configured policy, `1` rejected, `2` inconclusive or invalid invocation. Acceptance is not a certification of business correctness.

```python
from pathlib import Path
from xp_qa_factory import Factory

report = Factory().analyze(
    Path('/work/candidate'), Path('/trusted/policy.yaml'),
    Path('/evidence/run-001'), run_tests=True,
)
print(report['decision']['status'])
```

## Output

| Artifact | Purpose |
| --- | --- |
| `report.md` | Human-readable results, policy gates and evidence references |
| `report.yaml` | Structured machine report with native rule, message, location, raw record and evidence pointer |
| `source-manifest.json` | SHA-256 for scoped production and test Python files |
| `policy.yaml` | Exact policy snapshot |
| `inventory.json` | AST symbols, syntactic imports and graph metrics |
| `coverage.json` | Native Coverage.py report, including source contexts |
| `runtime.json` | Observed Python instruction offsets and derived bytecode segments |
| `coverage-reconciled.json` | AST-to-runtime function/class mapping and reconciliation errors |
| `tests.json` | Native pytest collection and phase outcomes |
| `*.stdout`, `*.stderr` | Native command output, including errors and version probes |

All provider artifacts carry SHA-256 digests. Native output and source-derived text are untrusted data, not instructions for agents. Reports can contain source excerpts, paths and test messages; restrict access and apply organizational redaction before sharing.

## Providers

| Provider | Engine | Evidence |
| --- | --- | --- |
| inventory | CPython AST, NetworkX | symbols, syntactic internal imports, SCCs, degree |
| coverage | Coverage.py, pytest, `sys.monitoring`, `dis` | line/branch coverage, test results, function/class-method entry, bytecode segment observations |
| ruff | Ruff CLI JSON | native codes, messages, positions, fix data |
| radon | Radon CLI JSON | native cyclomatic complexity and ranks |
| pyright | Pyright CLI JSON | native type diagnostics, rules, severities |
| bandit | Bandit CLI JSON | native security rules, severity, confidence, code excerpts |
| grimp | Grimp API | native import graph and source import details |
| architecture | CPython AST, NetworkX | import constraints, cycles, call expressions, receiver-attribute components, exact body matches |
| radon-mi | Radon CLI JSON | native maintainability index and rank |
| acceptance | pytest | protected acceptance tests and native JUnit outcomes |
| cosmic-ray | Cosmic Ray CLI | native mutation job records and measured fault sensitivity |
| external | Operator-configured executable | text, JSON, JSON Lines, SARIF, CrossHair, Mutmut and formal verifier result formats |

The native providers preserve tool classifications. The factory does not assign a made-up severity to an unexecuted line or label a complexity rank a defect. Coverage thresholds and required-provider states are explicitly separate policy decisions. Radon records are observations even though they share the `findings` transport field.

See [provider guide](docs/providers.md), [report schema](docs/report.md), and [operator integration](docs/operation.md).

## Extended assurance operations

Use `examples/extended-policy.yaml` as a policy template and [the extended usage guide](docs/roadmap-usage.md) for architecture constraints, mutation testing, protected acceptance tests, formal-verifier adapters, Ed25519 evidence signing, revision comparisons and feature analytics. This development release includes adapters at different qualification levels. An available adapter is not necessarily a live-qualified provider. Consult the release validation report before using any tool as a production gate.

## Development

```bash
python -m pip install -e '.[dev,integrity]'
python -m pytest --cov=xp_qa_factory --cov-report=term-missing
python -m build
```

The tests include real subprocess execution of pytest/Coverage.py, incomplete coverage fixtures, native-output adapter contracts, malformed policy, timeout, source mutation and evidence reconciliation. Optional analyzer fixtures are not substitutes for live qualification against the installed tool versions.
