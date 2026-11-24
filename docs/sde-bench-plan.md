# Plan: run project memory on sde-bench

## Goal

Compare project memory with Hindsight on sde-bench. Use the same coding agent, model, and task set for each arm.
Report solved tasks, corrections per task, tokens, cost, and time. Report each decision source separately.

## What sde-bench supplies

- 61 bug-fix tasks on the boltons library. Each task needs one project decision to pass a hidden test.
- The decision source of each task is one of these:
  - Git history: 28 tasks.
  - A past developer conversation: 27 tasks.
  - A conversation that a later conversation amends: 6 tasks.
- Each task corpus also has 140 decoy conversations and the last 100 host commits as noise.
- The runner builds the task repository and starts the agent in Docker.
- The runner grades each attempt with the visible test and the hidden test. A failed grade sends the pytest output back to the agent.
  The runner stops after a pass or after 5 corrections.

Sources:

- Runner and memory providers: `vectorize-io/agent-memory-benchmark`. Public. No license file.
- Tasks and codebase builders: `vectorize-io/hindsight-datasets`. Public. No license file. Git submodule `datasets`.
- Dataset card: `hindsight-ai/sde-bench` on Hugging Face. MIT license.
- Host fixture: `vectorize-io/boltons`, a fork of boltons. BSD-3-Clause.

Use these repositories locally only. Do not copy their code into this repository, because two of them have no license.

## How the runner delivers memory

The coding mode of the runner has three paths:

| Path | Memory provider | Delivery |
|---|---|---|
| `full` | `vanilla` | No memory. The agent has the full Git history. The past conversations are files in `/root/project-history`, and the prompt does not mention them. |
| `provided` | Any generic provider, for example `bm25` or `hindsight` | The runner ingests the task corpus. Then it calls `retrieve(bug_report, k=10)` once and adds the result to the prompt. |
| `hscoding` | `hindsight-coding` | The Hindsight coding-agent plugin runs inside the agent container. Its own engine reads the repository and the conversations. It injects a `reflect` answer at the first prompt. |

The `provided` path is the same for all generic providers. The `hscoding` path is the Hindsight product integration.

## Phases

### Phase 0. Set up the runner (no Codex quota)

1. Clone the runner with its `datasets` submodule into a folder outside this repository. Pin both commits in the report.
2. Run `uv sync` in the runner.
3. Build the Docker images `sdebench-base` and `sdebench-agent-codex` from the runner.
4. Run one task with the `vanilla` provider and a dry model call disabled, to check the build and the grader.
   If the runner cannot skip the agent, run one task with one attempt.

Downloads need approval before this phase. Section "Decisions" lists them.

### Phase 1. Add a generic project-memory provider

Add a provider that the runner loads from this repository. Keep the code in `benchmarks/sdebench_provider.py`.
Register it in the local runner checkout with a small patch to `src/memory_bench/memory/__init__.py`. Keep the patch in this repository as `benchmarks/sdebench-provider.patch`.

Provider behavior:

- `prepare(store_dir, unit_ids)`: create one empty Git repository for each task under `store_dir`. The store needs a Git root.
  Set `MEMORY_STATE` to a folder under `store_dir`. Each task then has its own store.
- `ingest(documents)`: write each document as an active record in the store of its task.
  - A decision commit becomes a `decision` record.
  - A noise commit becomes a `fact` record.
  - A conversation becomes `fact` records. Split it at turn boundaries into parts of at most 2,000 characters, because the store refuses longer text.
  - Use the evidence text "sde-bench corpus document ID". Make each record active with that evidence through the `verify` operation. VibeMemBench uses the same rule for its history.
- `retrieve(query, k, user_id)`: start the task with the bug report in `domain` mode. Recall once with the guarded profile settings.
  Return the delivered records. Our byte budget of 2,048 bytes applies, not `k`.
- Run without the model worker, and record that in the report. The guarded vector fallback then does nothing, as in the VibeMemBench run.

Tests for the provider:

- Ingest a decision commit, a long conversation, and decoys for two tasks. Check that each task store has only its own records.
- Check that a conversation over 2,000 characters becomes several records and that no record exceeds the limit.
- Check that `retrieve` returns the decision record first for a query that names the decision.
- Run the tests through `make test`.

### Phase 2. Pilot (small Codex quota)

Run 6 tasks with 1 attempt per arm: 3 Git-history tasks and 3 conversation tasks.

| Arm | Provider | Path |
|---|---|---|
| No memory | `vanilla` | `full` |
| Keyword baseline | `bm25` | `provided` |
| Hindsight, generic | `hindsight` | `provided` |
| Project memory | `project-memory` | `provided` |

That is 24 agent runs. Each run can use up to 6 agent turns.
Check that every memory arm delivered memory. Check the cost of one run before the full pass.

### Phase 3. Full pass

Run all 61 tasks with 1 attempt per arm: 244 agent runs. Add attempts 2 and 3 only if the first pass shows a gap worth a closer look.
Pool the results with the same bootstrap method as Stage A. Report these values for each arm and for each decision source:

- Solved tasks.
- Corrections per task. This is the main sde-bench metric.
- Uncached input tokens and cost per task.
- Seconds per task.
- Delivered memory bytes, and whether the delivered memory contained the decision.

### Phase 4. Native arms (optional)

The `provided` path tests retrieval only. The product integrations work inside the agent. Compare them in a second step:

- `hscoding`: the Hindsight plugin as the runner ships it.
- `pmcoding`: our prompt hook and MCP server inside the Codex container. This needs a local change to `sdebench/harness/run.py` and a new agent image.
  - The image needs Python 3.15 with SQLite extension loading. Install it with `uv python install 3.15` in the image.
  - The image needs our wheel. Build it with `make build`.
  - Pre-populate the store from the same corpus as Phase 1.

Phase 4 is larger than Phases 1 to 3. Decide on it after Phase 3.

## Fairness rules

- Give every arm the same agent, model, reasoning effort, timeout, and correction limit.
- Use the same task subset and the same attempt numbers for every arm.
- Compare `project-memory` with `hindsight` on the `provided` path first, because both then use the same delivery.
- Do not compare a `provided` arm with `hscoding` as equals. Label that comparison as a comparison of integrations.
- Report that our adapter stores conversations as records. Our product does not read transcripts.
- Report that the corpus records skip our verification gate. sde-bench has no checks to run.
- Count Hindsight's extraction tokens separately from the agent tokens.

## Decisions

1. **Downloads.** Phase 0 needs these downloads:
   - The runner repository and its `datasets` submodule: about 40 MB.
   - The Python packages of the runner through `uv sync`.
   - The base images of the Docker builds: `node:22-slim` and a Python image.
   - For Phase 4 only: a newer Hindsight version and the `hindsight-coding-agents` plugin.
2. **Agent authentication.** The runner copies `~/.codex/auth.json` into each agent container. That file holds your ChatGPT session.
   The other option is an API key login inside the container. That option bills the agent to your API credits and cannot use Codex-branded models.
3. **Agent model.** The runner default for Codex is `gpt-5.4-mini`. Use `gpt-6.2-sol` to match the VibeMemBench run, or keep the default to match the published sde-bench numbers.
4. **Hindsight server model.** The generic `hindsight` arm needs a running Hindsight server. It can use `gpt-6.2-sol` through your API key, as in the VibeMemBench run.
5. **Scope.** Approve Phases 0 to 2 first. Approve Phase 3 after the pilot shows the cost.

## Estimates

| Phase | Agent runs | Time |
|---|---|---|
| 0. Set up | 1 | About 1 hour |
| 1. Provider and tests | 0 | About 2 hours |
| 2. Pilot | 24 | About 1 hour |
| 3. Full pass | 244 | 6 to 10 hours, run in batches |
| 4. Native arms | 122 or more | 1 to 2 days, including the image work |

Each agent run can use up to 6 turns: one initial attempt and up to 5 corrections. Use the pilot to measure the real cost.
