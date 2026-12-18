# Policy approval record — proposed, NOT approved

- Target: `rrodrigoa/xp-qa-factory`
- Policy: `assurance/design-policy.yaml`
- Proposed SHA-256: `36caa6ff782aa777a20dd771d9b23705f09f8bb2071943d96741fdfe3f36522e`
- Historical original policy SHA-256: `936d3dc46e62367a11853487d53895218268202bd3530b3348841165f507cb2c`
- Status: awaiting independent engineering-owner approval. No GitHub protections or variables changed by this package.

| Gate | Proposed requirement | Rationale and limitation |
|---|---:|---|
| Line, branch, bytecode block | >=95% each | Observe behavior across statements and paths; execution is not correctness, and bytecode segments are not source basic blocks or MC/DC. |
| Function, class method, all methods per class entry | 100% each | Reveal untested declared behavior; entry is not complete behavior coverage. Classes without declared methods need separate scope discussion. |
| Mutation score | >=90% | Detect weak tests; unresolved/timeout results are unknown, not killed. |
| Radon maximum cyclomatic complexity | <=10 | Flag branching concentration for review; extraction may move complexity without improving design. |
| Radon minimum maintainability index | >=20 | Native heuristic, not proof of maintainability. |
| Maximum classes per module | <=4 | Concentration proxy; do not mandate OO wrappers or arbitrary files. |
| Maximum top-level functions per module | <=8 | Responsibility concentration proxy; functional design may be appropriate. |
| Maximum function source span | <=80 | Readability/reviewability proxy; not statement count or semantic complexity. |
| Maximum internal fan-out | <=10 | Syntactic internal dependency breadth; not a complete call graph. |
| Maximum modules per directory | <=10 | Organization proxy; do not create empty hierarchy just to pass. |
| No configured import cycles | required | Enforce declared architecture; unresolved/dynamic calls still need qualification. |

All existing required providers stay required. Do not change thresholds based on observed failures to manufacture green. Any change is a new policy revision, reviewed independently and evaluated on both baseline and candidate. Explicit exceptions must identify scope, reason, risk, evidence, reviewer, expiry and remediation. This overlay does not implement a waiver mechanism; no unapproved waiver is allowed.

Approval fields to complete in a protected operator repo (never candidate PR): policy SHA, evaluator image digest, reviewer identity, date, approval decision, rationale for each threshold, approved source/test scope, required protected tests, exception register, next review date. Protect the authority repository, restrict who changes approval variables and promote new image/policy only after regression and adversarial qualification. Do not treat setting the SHA variable by itself as evidence of independent review.
