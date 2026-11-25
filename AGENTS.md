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
Use the Python version in `.python-version` and the Poetry version specified in `pyproject.toml`.
Run `make setup` to install the locked development environment.
Install and start the worker in `../mem-construct` for checks that need embeddings.
Run `make lock` after changing dependency requirements. Review and include the resulting `poetry.lock` changes.
After validation, use the read-only `reviewer` role when delegation is authorized.
Confirm each finding against the source. Rerun affected checks after a fix.

## Coding

- Reuse existing configuration, contracts, and helpers. Prefer the standard library before adding a dependency.
- Name constants and configuration fields for the project concept they represent. Trace producers and consumers before changing a field.
- Keep verification and persistence rules in `Store`. Keep CLI, hook, and MCP input validation at their existing boundaries.
- Use one authoritative source for each stored fact. Preserve compatibility with existing SQLite stores, tool payloads, and benchmark reports.
- Keep SQLite transactions short. Run classifier, model, and external command calls outside write transactions. Make retryable writes idempotent.
- Add type annotations to new interfaces. Validate external data before narrowing its type.
- Keep imports at module scope. Explain a local import when it avoids a cycle or defers an optional dependency.
- Separate the logical phases of a long function with one blank line, as PEP 8 recommends. Phases include input checks, reads, computation, writes, and the result.
- Use blank lines sparingly. Do not split a short function or tightly coupled lines. Do not put a blank line after a line that ends with a colon.
- Use a loop when a comprehension hides branching.
- Name a complex predicate when its name explains a project rule. Keep simple checks inline.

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
