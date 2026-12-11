# Memory harness

This repository holds the benchmarks, evaluations, and results of [MemConstruct](https://github.com/okostiuk1992/mem-construct).
Make product changes in the MemConstruct repository, and follow its `AGENTS.md`.
`pyproject.toml` installs MemConstruct from `../mem-construct` in develop mode.

Keep project memory scoped to its Git repository. Linked worktrees share the same store.
Keep a memory out of retrieval until a verifier or the user confirms it.

## Development

Check the branch and working tree before editing. Preserve existing work.
Check the branch and working tree of `../mem-construct` before a benchmark run. Record its commit with the results.
For a substantial change, trace the affected entry points and their callers before choosing where to edit.
Use the read-only `explorer` role for a bounded investigation when delegation is authorized.
Codex loads `explorer` from `.codex/agents/explorer.toml`. Claude Code loads it from `.claude/agents/explorer.md`.
Use the Python version in `.python-version` and the Poetry version specified in `pyproject.toml`.
Run `make setup` to install the locked development environment.
Install and start the worker in `../mem-construct` for checks that need embeddings.
Run `make lock` after changing dependency requirements. Review and include the resulting `poetry.lock` changes.
Keep each change single-purpose. Do not mix a behavior change and a refactor in one commit.
After validation, use the read-only `reviewer` role when delegation is authorized.
Codex loads `reviewer` from `.codex/agents/reviewer.toml`. Claude Code loads it from `.claude/agents/reviewer.md`.
The Claude Code `reviewer` has no shell.
For this reviewer, include the full diff against the comparison baseline in the invocation message.
Also include the list of untracked files and the validation results.
Run the focused checks that the reviewer instructions require, and include their results.
Confirm each finding against the source. Rerun affected checks after a fix.

## Architecture

Put evaluation code in the `src/memory_harness` package. Enforce each checkable rule in `tests/test_architecture.py`.
Keep `benchmarks/*.py` and `checks/readiness.py` as thin entry scripts. The Make targets, the docs, and recorded commands run them by path.
`benchmarks/sdebench_provider.py`, `benchmarks/sdebench_retrieval.py`, and `benchmarks/sdebench_corpus.py` are the exceptions. They run in the Python of the agent-memory-benchmark runner, which does not have this package.

Bounded contexts in `src/memory_harness`:

- `retrieval`: offline retrieval evaluations, fixture worlds, delivery replays, and selector bounds.
- `live`: live agent comparisons that run Codex, the VibeMemBench cases, the repository replay, and the readiness check.
- `sdebench`: the store helper that the SDE-bench provider runs, and the gate replays on task stores. The provider, the retrieval screen, and the corpus export stay in `benchmarks/` and run in the runner's Python.
- `catalog`: domain catalog drafts for target repositories.
- `reporting`: statistics, summaries, the leaderboard, and the final report.
- `shared`: the run environment record and file helpers without an evaluation rule. It has no layer folders.

Layers in each context:

- `<context>/domain`: case definitions, scoring, metrics, and statistics. Use only the standard library and other domain modules.
- `<context>/application`: one evaluation, summary, or report run. It orders the steps and owns the output it writes.
- `<context>/infrastructure`: adapters to MemConstruct, Codex, Git, the embedding worker, and result files.
- `<context>/interface`: argument parsing, Markdown and HTML rendering, and console output.

Create a layer folder only when it holds a module. A `__init__.py` file holds only a docstring.

Dependency rules:

- Domain code imports only domain code of any context.
- Application code does not import interface code.
- Infrastructure code does not import application or interface code.
- An entry script parses no data and holds no evaluation rule. It calls one application or interface function.
- Find the repository with `REPOSITORY_ROOT` from `shared/paths.py`. Do not compute it from the path of a module file.
- Import `mem_construct` only in infrastructure modules. Map its records to harness types at that boundary.
- Domain and application code do not read or change the process environment. Read and set settings in infrastructure, and pass the values inward.
- A dependency across contexts follows the same layer direction. Prefer a change in one context.

Evaluations and results:

- Treat MemConstruct and Codex as external systems. Keep their payload shapes out of the domain.
- Treat each file in `results/` as a recorded contract. Keep its JSON fields, units, and order unless the change states the new format.
- Validate a result, a fixture, a trace, or a third-party file in the code that reads it. Trust the typed values after that boundary.
- Do not edit a recorded result to make a check pass. Fix the producer, or record a new run.
- Give each run one application function that names its goal, for example `summarize_live_runs`. Do not add generic `*Service`, `*Manager`, or `*Helper` classes.
- Keep rendering separate from computation. A renderer receives computed values and does no statistics.
- Pass seeds, budgets, and fixture paths as explicit arguments. Record them with the results.
- Do not add a fallback that hides a failed run. Report the failure, and keep partial output marked as partial.
- When you change a context, a layer, or a dependency rule, update this section and `tests/test_architecture.py` in the same change.

## Coding

- Reuse existing configuration, contracts, and helpers. Prefer the standard library before adding a dependency.
- Name constants and configuration fields for the project concept they represent. Trace producers and consumers before changing a field.
- Keep verification and persistence rules in `Store`. Keep CLI, hook, and MCP input validation at their existing boundaries.
- Use one authoritative source for each stored fact. Preserve compatibility with existing SQLite stores, tool payloads, and benchmark reports.
- Keep SQLite transactions short. Run classifier, model, and external command calls outside write transactions. Make retryable writes idempotent.
- Annotate the parameters and the return type of each function in `src/memory_harness`. Include the package in the mypy check.
- Validate external data before narrowing its type. Use a `TypedDict` or a dataclass for a structured value that crosses a module boundary.
- Write small functions with one purpose. Split a function when it has more than one reason to change, not only because it is long.
- Use early returns for exclusive cases. Keep the main path at the lowest indentation level.
- Prefer clear local duplication to a generic abstraction. Extract a helper when two callers apply the same rule.
- Name a limit, a threshold, or a repeated literal as a module constant. Keep one definition for each constant.
- Put the unit in the name of a measured value, for example `latency_ms` or `uncached_tokens`.
- Keep imports at module scope. Explain a local import when it avoids a cycle or defers an optional dependency.
- Separate the logical phases of a long function with one blank line, as PEP 8 recommends. Phases include input checks, reads, computation, writes, and the result.
- Use blank lines sparingly. Do not split a short function or tightly coupled lines. Do not put a blank line after a line that ends with a colon.
- Use a loop when a comprehension hides branching.
- Name a predicate when a guard combines more than two conditions or when its name explains a project rule.
  Keep simple checks inline. Preserve short-circuit evaluation and type narrowing.
- Remove code and names in the change that makes them unused.

## Validation

- Run `make pre-commit` after editing the hook configuration.
- Run `make typecheck` to check the package types.
- Run `make test` for code changes. Use `make docker-test` for the Linux environment.
- Exercise changed behavior through its normal entry point. Use raw inputs when testing CLI, hook, or MCP parsing.
- For changed persistence or state transitions, cover relevant older stores, retries, partial failures, and project isolation.
- Keep new checks reachable through an existing Make target or a documented evaluation command.
- For retrieval changes, run `make eval-retrieval` and compare missing and extra records. Use `make docker-eval` for the Linux check.
- For a MemConstruct change, run `make live-deliveries` and `make screen-built` before and after the change. Compare the delivered records.
- For benchmark changes, run the affected evaluation with temporary stores. Use matching fixtures and budgets when comparing versions.
- Report accuracy, uncached input per verified success, and repeat searches when comparing live runs. Identify simulated results as simulations.
- For live verification of the Codex integration, run `checks/readiness.py` with a fresh output directory.
- Diagnose failures and rerun the original check after a fix. Report baseline failures and checks that could not run.

## Writing

Use ASD-STE100 guidance for technical English. On this Mac, read `~/.codex/skills/asd-ste100/SKILL.md` before writing.
Use active voice, complete sentences, and one instruction per sentence.
Limit procedural sentences to 20 words and descriptive sentences to 25 words when meaning permits.
Keep temporary investigation notes and transcripts out of Git.
