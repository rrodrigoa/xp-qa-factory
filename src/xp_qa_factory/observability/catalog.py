from dataclasses import dataclass


@dataclass(frozen=True)
class Metric:
    title: str
    meaning: str
    action: str
    unit: str = "count"


COVERAGE = {
    "line": Metric(
        "Executable line coverage",
        "Fraction of executable source statements observed by Coverage.py.",
        "Add behavior-asserting tests for the missing lines; inspect excluded or unreachable code.",
        "%",
    ),
    "branch": Metric(
        "Source branch coverage",
        "Fraction of source-level branch destinations observed by Coverage.py, not Boolean-condition or MC/DC coverage.",
        "Exercise alternate decisions, failure paths and boundary inputs with meaningful assertions.",
        "%",
    ),
    "block": Metric(
        "Bytecode segment coverage",
        "Fraction of partitioned bytecode segments with an observed instruction; not a source control-flow proof.",
        "Inspect missing segment offsets and source lines; reconcile interpreter and subprocess scope before adding tests.",
        "%",
    ),
    "function_entry": Metric(
        "Function entry coverage",
        "Fraction of inventoried function bodies with a matching runtime entry event; includes methods.",
        "Inspect unobserved symbols; test their behavior or investigate runtime attribution and abstract declarations.",
        "%",
    ),
    "class_method_entry": Metric(
        "Class method entry coverage",
        "Fraction of inventoried class methods with an observed entry event, not evidence of correct behavior.",
        "Exercise missing method behavior, including failure cases; verify abstract or generated methods are accounted for.",
        "%",
    ),
    "class_all_methods_entry": Metric(
        "Classes with all methods entered",
        "Fraction of eligible classes for which all inventoried methods were observed entering.",
        "Inspect the missing methods per class; resolve instrumentation gaps and add behavioral tests.",
        "%",
    ),
}

CATALOG = {
    **{f"coverage.{k}": v for k, v in COVERAGE.items()},
    "coverage.tests_collected": Metric(
        "Tests collected",
        "Number of test items collected by pytest.",
        "Check collection scope and unexpected omissions.",
    ),
    "coverage.test_calls.passed": Metric(
        "Passed test calls",
        "Number of recorded pytest call-phase successes.",
        "Inspect assertions and mutation evidence; passing calls do not prove correctness.",
    ),
    "coverage.test_calls.failed": Metric(
        "Failed test calls",
        "Number of recorded pytest call-phase failures.",
        "Inspect failed test identities and native traceback.",
    ),
    "coverage.test_calls.skipped": Metric(
        "Skipped test calls",
        "Number of recorded pytest call-phase skips; setup-phase skips may differ.",
        "Inspect test events and approved exclusions.",
    ),
    "coverage.instrumentation_scope": Metric(
        "Runtime instrumentation scope",
        "Scope of the runtime collector; code outside this scope may execute without being observed.",
        "Resolve instrumentation limits before treating unobserved code as dead code.",
        "text",
    ),
    "coverage.test_exit_code": Metric(
        "Test process exit code",
        "Native pytest process exit code; nonzero requires investigation.",
        "Inspect test events and process output.",
    ),
    "inventory.files_expected": Metric(
        "Expected source files",
        "Number of production Python files discovered in the configured scope.",
        "Check the approved production scope.",
    ),
    "inventory.files_parsed": Metric(
        "Parsed source files",
        "Number of source files parsed by Python AST.",
        "Investigate syntax errors and omitted files.",
    ),
    "inventory.symbols": Metric(
        "Declared symbols",
        "Number of source declarations inventoried by AST.",
        "Review symbol scope and compare coverage inventory.",
    ),
    "architecture.modules": Metric(
        "Modules",
        "Number of scoped AST module identities.",
        "Inspect module distribution and declared responsibilities.",
    ),
    "architecture.import_edges": Metric(
        "Internal import edges",
        "Distinct directed internal module dependencies in the syntactic graph.",
        "Inspect source and target import relationships.",
    ),
    "architecture.cycles": Metric(
        "Import cycles",
        "Number of multi-module strongly connected components in the scoped import graph.",
        "Inspect the cycle members and dependency directions.",
    ),
    "architecture.unresolved_imports": Metric(
        "Imports outside resolved scope",
        "Import observations not resolved to a scoped module; includes external libraries.",
        "Distinguish legitimate external dependencies from unresolved internal imports.",
    ),
    "architecture.identical_ast_groups": Metric(
        "Identical AST body groups",
        "Groups of functions with exact matching AST bodies; not necessarily defects.",
        "Inspect each group for intentional stubs or redundant behavior.",
    ),
    "architecture.policy_violations": Metric(
        "Architecture policy violations",
        "Number of explicit configured dependency or cycle violations, not a general design verdict.",
        "Inspect violated rules and their source edges.",
    ),
    "architecture.top_level_functions": Metric(
        "Module-level functions",
        "Count of direct module-level function declarations; pure functions can be good Python design.",
        "Review concentrations of functions for cohesive responsibilities.",
    ),
    "architecture.max_classes_per_module": Metric(
        "Most classes in a module",
        "Maximum syntactically declared classes in any module, including data classes, protocols and nested classes.",
        "Inspect the module and class names; separate unrelated behavioral responsibilities, not related data models automatically.",
    ),
    "architecture.max_top_level_functions_per_module": Metric(
        "Most module-level functions",
        "Maximum direct module-level function count in any module.",
        "Inspect whether the functions share a cohesive purpose; do not force pure functions into classes.",
    ),
    "architecture.max_declared_methods_per_class": Metric(
        "Most declared methods in a class",
        "Maximum count of directly declared methods including special methods.",
        "Review class responsibility and cohesion; count alone does not establish a design flaw.",
    ),
    "architecture.max_function_source_span": Metric(
        "Longest function source span",
        "Maximum inclusive AST source-line span of a function or method, including blank lines and nested content.",
        "Inspect the affected symbol for distinct responsibilities; preserve behavior during decomposition.",
        "lines",
    ),
    "architecture.max_internal_fan_out": Metric(
        "Highest internal fan-out",
        "Maximum distinct outgoing internal import edges of any scoped module.",
        "Inspect dependency direction and whether orchestration depends unnecessarily on concrete components.",
    ),
    "architecture.max_modules_per_directory": Metric(
        "Most modules in a directory",
        "Maximum number of scoped Python module files sharing a parent directory, including package initializers.",
        "Inspect package boundaries; avoid creating empty directories solely to improve this count.",
    ),
    "radon.maximum_complexity": Metric(
        "Maximum cyclomatic complexity",
        "Highest native Radon complexity among returned symbols; approximates decision-path complexity, not exact path count.",
        "Inspect high-complexity symbols and reduce distinct decisions while preserving behavior.",
        "complexity",
    ),
    "radon.symbols": Metric(
        "Radon symbol records",
        "Number of native Radon records, including classes and methods.",
        "Check scope against the source inventory.",
    ),
    "radon-mi.minimum_mi": Metric(
        "Minimum maintainability index",
        "Lowest native Radon maintainability index (0–100); combines size, complexity and Halstead metrics.",
        "Inspect low-index modules alongside complexity and responsibility boundaries.",
        "index",
    ),
    "radon-mi.files": Metric(
        "Maintainability files",
        "Number of files with native maintainability index results.",
        "Check analyzed scope.",
    ),
    "ruff.diagnostics": Metric(
        "Ruff diagnostics",
        "Count of native findings for enabled Ruff rules.",
        "Review native rule descriptions, locations and fixes.",
    ),
    "pyright.errorCount": Metric(
        "Static type errors",
        "Number of errors reported by Pyright under the selected configuration.",
        "Resolve type contracts, missing types and incompatible operations without weakening checks.",
    ),
    "pyright.warningCount": Metric(
        "Static type warnings",
        "Number of native Pyright warnings.",
        "Inspect native warning records.",
    ),
    "pyright.informationCount": Metric(
        "Type information records",
        "Number of informational native Pyright diagnostics.",
        "Inspect native informational records.",
    ),
    "pyright.filesAnalyzed": Metric(
        "Type-checked files",
        "Native Pyright analyzed-file count.",
        "Reconcile checked scope with inventory.",
    ),
    "pyright.timeInSec": Metric(
        "Type-check duration",
        "Native elapsed analysis time; not an engineering quality score.",
        "Compare only under comparable execution environments.",
        "seconds",
    ),
    "cosmic-ray.killed": Metric(
        "Killed mutants",
        "Native mutation jobs detected by tests under the provider outcome contract.",
        "Inspect mutation operators and matched test outcomes.",
    ),
    "cosmic-ray.survived": Metric(
        "Surviving mutants",
        "Native mutations that were not detected by the executed tests.",
        "Inspect each surviving mutant for missing or weak assertions and potential equivalence.",
    ),
    "cosmic-ray.unresolved": Metric(
        "Unresolved mutation jobs",
        "Jobs without an eligible final native outcome; do not count these as killed.",
        "Investigate timeouts, errors and missing records.",
    ),
    "cosmic-ray.mutation_score": Metric(
        "Mutation score",
        "Provider-reported percentage of detected mutations under its outcome accounting.",
        "Inspect killed, survived and unresolved mutations; a missing score is not zero or a pass.",
        "%",
    ),
    "mutmut.mutation_score": Metric(
        "Mutation score",
        "Provider-reported percentage of detected mutations under its outcome accounting.",
        "Inspect surviving mutations and incomplete jobs.",
        "%",
    ),
}


for provider in ("cosmic-ray", "mutmut"):
    for key, meaning in {
        "total": "Number of mutation jobs in the reconciled native inventory.",
        "killed": "Completed eligible mutations detected by executed tests; not proof of test adequacy.",
        "survived": "Completed eligible mutations not detected by executed tests; equivalence is not inferred.",
        "unresolved": "Mutation jobs without an eligible killed or survived outcome; a qualified score is unavailable when required jobs are unresolved.",
        "records": "Native per-job IDs, outcomes, source spans and evidence pointers; retained as a collection without invented severity.",
        "source_restored": "Whether copied mutation sources match the pre-mutation snapshot after execution.",
    }.items():
        CATALOG[f"{provider}.{key}"] = Metric(
            key.replace("_", " ").capitalize(),
            meaning,
            "Inspect native job records and reproduce under the same toolchain.",
            "native" if key in ("records", "source_restored") else "count",
        )

for provider, fields in {
    "inventory": {
        "graph": "AST declaration and source inventory; syntax does not establish runtime execution or call resolution."
    },
    "architecture": {
        "architecture": "Scoped syntactic import graph, declarations, unresolved calls, SCCs and receiver-field observations. This is not a complete call graph or semantic cohesion proof.",
        "design_details": "Per-module derived structural counts and symbol spans with architecture.json pointers; not a native design verdict.",
    },
    "coverage": {
        "integrity_errors": "Runtime attribution and reconciliation errors; an empty list does not authenticate the collector."
    },
    "radon": {
        "errors": "Native Radon execution or parsing errors.",
        "classification": "Native Radon classification description; ranks must not be interpreted as Factory severity.",
    },
    "radon-mi": {
        "errors": "Native maintainability analysis errors; missing modules are not passing measurements."
    },
    "bandit": {
        "errors": "Native Bandit analysis errors with affected files.",
        "metrics": "Native per-file and aggregate severity, confidence, LOC and suppression counts.",
    },
    "grimp": {
        "version": "Installed Grimp version used to build the native import graph.",
        "modules": "Native Grimp module identities in the analyzed package.",
        "edges": "Native directed import relations with source locations; not runtime calls.",
    },
}.items():
    for key, meaning in fields.items():
        CATALOG[f"{provider}.{key}"] = Metric(
            key.replace("_", " ").capitalize(),
            meaning,
            "Inspect the source artifact, exact scope and tool version.",
            "native",
        )

for provider in ("dafny", "tlc", "nagini", "esbmc"):
    for key, meaning in {
        "native_outcome": "Exact native summary interpretation under the adapter contract; not a proof of the Python implementation.",
        "native_summary_lines": "Attributed native summary lines retained verbatim as untrusted evidence.",
        "proof_claim": "Explicit boundary of the verification claim. Specification consistency, assumptions, obligation completeness and Python correspondence need separate evidence.",
    }.items():
        CATALOG[f"{provider}.{key}"] = Metric(
            key.replace("_", " ").capitalize(),
            meaning,
            "Inspect native output and independently qualify every protected obligation and assumption.",
            "text",
        )


def definition(provider: str, key: str) -> Metric:
    registered = CATALOG.get(f"{provider}.{key}")
    if registered:
        return registered
    common = {
        "native_json": "Exact JSON returned by the configured external command. Its domain semantics are not inferred.",
        "native_json_lines": "Exact parsed JSON Lines returned by the external command; records remain untrusted data.",
        "native_results": "Number of native SARIF results parsed under the configured adapter; no severity is inferred.",
        "native_messages": "Number of attributed native counterexample-search messages, including native informational messages.",
        "scope_error": "Adapter-reported execution or scope limitation; not an implementation finding.",
        "all_expressions_true": "Whether every nonempty native Boolean OPA expression is true under the explicit operator adapter contract.",
        "decision_contract": "Operator-selected acceptance interpretation; separate from native analyzer classifications.",
        "native_outcome": "Adapter-attributed native verification outcome; no correspondence to the Python implementation is established.",
        "native_summary_lines": "Exact attributed native verification summary text, retained as untrusted data.",
        "proof_claim": "Explicit verification scope and proof limitations supplied by the adapter; protected obligations require independent qualification.",
    }
    if key in common:
        return Metric(
            key.replace("_", " ").capitalize(),
            common[key],
            "Inspect the configured command, adapter contract, protected inputs and native version.",
            "native",
        )
    if provider == "bandit" and key.startswith("metrics."):
        field = key.rsplit(".", 1)[-1]
        if field in ("loc", "nosec", "skipped_tests"):
            return Metric(
                "Bandit " + field,
                {
                    "loc": "Native analyzed lines of code for this file or total population.",
                    "nosec": "Native count of nosec annotations; annotations do not constitute approved waivers.",
                    "skipped_tests": "Native skipped-check count; not a passing check.",
                }[field],
                "Inspect the file-specific native metrics and enabled checks.",
            )
        if (
            field.startswith(("SEVERITY.", "CONFIDENCE."))
            or "SEVERITY." in key
            or "CONFIDENCE." in key
        ):
            return Metric(
                "Bandit native classification count",
                "Native finding count in the named severity or confidence bucket, for this file or total population. Buckets are native classifications, not new Factory severity.",
                "Inspect matching native findings and confidence before assessing exploitability.",
            )
    if provider in ("mutmut", "cosmic-ray") and key.startswith("native_outcomes."):
        return Metric(
            "Native mutation outcome: " + key.partition(".")[2],
            "Count retaining the exact native mutation status. Only eligible completed outcomes contribute to a qualified score; unresolved jobs cannot be assumed killed.",
            "Reconcile native per-job records, baseline and initialized inventory.",
        )
    return Metric(
        key.replace("_", " ").replace(".", " / "),
        "Definition unavailable for this provider field. The exact source value is retained without inferred semantics.",
        "Consult the native output and version-specific provider documentation before drawing a conclusion.",
        "unregistered",
    )
