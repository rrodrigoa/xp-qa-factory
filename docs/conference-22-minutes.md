# Conference talk: deterministic engineering verification for autonomous AI implementation

**Suggested title:** Beyond Passing Tests: Deterministic Code Quality Evaluation for Autonomous AI Software Factories

**Audience:** engineering leaders, staff/principal engineers, agent-platform builders. Target 22 minutes plus optional 3 minutes questions. The study is a work in progress; do not imply that a production independent verifier or formal proof of arbitrary Python has already been established. Use public open-source examples, not proprietary GEICO data or internal implementation details, unless approved.

## Abstract

Autonomous coding agents can produce working code and passing tests while leaving functions unexecuted, weakening assertions, introducing hidden dependencies, or accumulating design debt. The challenge is not to make generation deterministic; it is to make engineering acceptance independently measurable. This talk presents an evidence-first evaluation architecture that combines executable-line, branch, function, class-method and bytecode-block coverage, native static analysis, mutation testing, and explicit architectural constraints. A shared evidence contract exposes what each analyzer establishes and what it cannot establish, then turns findings into actionable repair steps for the next agent iteration. We will examine a real open-source self-audit in which regression tests passed but engineering acceptance failed, and demonstrate how source-level feedback can guide an agent without allowing it to change the rules by which it is evaluated. We will discuss reproducibility, trust boundaries, limitations of coverage and proof, and the experimental design needed to establish whether this closed loop improves outcomes.

## Slide-by-slide narrative (22 minutes)

| Time | Slide | What to say/show |
|---|---|---|
| 0:00–1:30 | 1. The problem | An agent writes code and tests. The tests pass. Ask: what did we actually establish? Show a function omitted from tests. |
| 1:30–3:00 | 2. The failure mode | Tests can miss whole functions/classes/branches, weak assertions can pass, and a refactor can simply move complexity. Skills and lint help but cannot certify behavior. |
| 3:00–4:30 | 3. Architectural thesis | Non-deterministic generation, reproducible measurements, explicit acceptance policy. Different authority for builder vs evaluator. No overall score that hides a mandatory failure. |
| 4:30–6:30 | 4. Coverage is hierarchical | Explain denominators: line, branch, function entry, class method entry, all methods per class entry, bytecode segments. Coverage is observation, not correctness or tamper-proof. |
| 6:30–8:00 | 5. From coverage to correctness | Show a meaningful assertion and a surviving mutation. Explain bounded counterexample search/proof obligations (not proof of arbitrary Python), native tool limitations and protected specifications. |
| 8:00–10:00 | 6. Design as measurable evidence | AST/import graph, complexity, cohesion proxies, concentration of classes/functions, fan-out. Distinguish native facts, explicit policy gates and semantic design review. |
| 10:00–12:00 | 7. The real self-audit | Show original qualification: 184/184 Linux tests, still rejected. Integrated observed coverage below. Show `summarize` complexity 68/F and `CoverageProvider.reconcile` 59/F. Unknown mutation result remains unknown. |
| 12:00–14:00 | 8. Evidence contract | Open HTML overview, choose a gate, metric definition, exact location, native payload, provenance and limitations. Show the matching YAML repair record; no LLM judgment changes the result. |
| 14:00–16:30 | 9. Closed-loop demo | One intentionally uncovered behavior; run a prequalified fixture; show native diagnostic -> repair plan -> agent patch/test -> rerun same verifier/policy. Show PR inline feedback and artifact link if live qualified. Use recorded demo if network/time unavailable. |
| 16:30–18:30 | 10. Independence and failure states | Separate evaluator/authority, immutable image/policy/source, diagnostic vs certification, sandbox limitations, candidate can tamper with in-process tracing, unknown is not pass. |
| 18:30–20:30 | 11. The study design | Same task, model, skills, tool/time budgets; compare test-only, test+lint, and full evidence feedback; repeated trials and fixed holdout; measure accepted quality and rework, not just PR counts. |
| 20:30–22:00 | 12. Conclusion | The AI writes the code; it does not determine whether its own code is good. Show the next work needed for protected independent acceptance and reproducible results. |

## Evidence to use, exactly as measured

From the supplied observability qualification (integrated baseline, before architecture refactor): line 1910/2271 (84.10%); branch 698/894 (78.08%); block 2647/3706 (71.42%); function entry 124/142 (87.32%); class method entry 49/62 (79.03%); classes with every declared method entered 17/23 (73.91%). All under existing policy. Linux 3.13: 184 passed, 0 failed, 0 skipped. Windows 3.12 and 3.13: 183 passed, 1 failed (existing symlink privilege issue), 0 skipped. Mutation integrated baseline timed out and is not a qualified score. Structural maxima: classes/module 7, top-level functions/module 13, declared methods/class 7, function span 194, internal fan-out 15, modules/directory 13. These are structural observations, not proof of bad design or a claim the approved policy is deployed. Do not conflate the older historical HTML preview with the integrated baseline; use original baseline HTML recovered from Codex for the final talk.

## Live demo protocol

Use a small public fixture, not the full mutation run on stage. Freeze model, policy and evaluator, prepare a rejected baseline where a function is not entered and a test suite passes. Prepare a real agent attempt with an observable behavior assertion that also kills a specific mutation. Record exact source SHAs, native output and both before/after evidence; show same-policy compatible comparison. Do not stage a successful report by modifying thresholds. Show a second fixture with a real static diagnostic on an added PR line and actual GitHub review; validate comments and artifact links before recording. If a step fails live, show the recorded qualified result, not an invented green. Use a short 90-second video backup.

## Study before the conference

- Hypothesis: deterministic evidence feedback reduces missed code and repair cycles versus test-only feedback at fixed resources, without increasing false assurance or encouraging metric gaming.
- Cohorts: A tests only, B tests + static lint/type diagnostics, C full evidence/repair queue. Optionally D full evidence + protected holdout obligations. All use same model version, harness, task, skills, context allowance, retries, time and token budget. Randomize order, fresh worktree each, repeated seeds (e.g. 10–20 per task initially; justify sample size with pilot variance). No selection of best-looking runs.
- Tasks: add functionality, fix known defect, restructure modules, strengthen tests, implement error handling, concurrency/state invariants. Include seeded dead functions, weak assertions, type mismatch, bad dependency edge, adversarial suppression and timeout. Independent human reviewers blind to cohort adjudicate semantic design and correctness on a sample; protected holdout tests and mutation cases not supplied to builder.
- Metrics: first-pass policy acceptance, independent holdout pass, coverage numerator/denominator by granularity, killed/survived/unresolved mutants, native static findings, approved architecture violations, regression count, repair submissions per accepted feature, median/p90 time and tokens/cost, unknown/infrastructure failure fraction, reviewer time. Track agent action category and evidence IDs. Report distribution and uncertainty, not just averages. Do not equate more PRs or lines with productivity.
- Threats: model variance, changing tool versions, changed denominator, task difficulty, prompt leakage, instrumentation tampering, correlated tests, policy proxy gaming, observer effect, incomplete call graph and runtime attribution. Separate results on benign code vs adversarial candidate code.
- Key comparison: unchanged-main and integrated baselines are before-refactoring evidence; next target refactor must use same qualified image/policy and protected acceptance. No final after-refactor data exists yet. Publish methodology, commits, manifests, failed attempts, limitations, negative results and analysis scripts, subject to company review.

**Closing sentence:** We do not need to make the generator deterministic to make its engineering decisions evidence-driven. We do need independent measurement, explicit acceptance criteria, and feedback that an agent can act on.
