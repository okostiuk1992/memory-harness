# Memory harness

This repository holds the benchmarks, the evaluations, and the recorded results of [MemConstruct](https://github.com/okostiuk1992/mem-construct). MemConstruct is verified project memory for coding agents. Its code, install steps, and usage are in the MemConstruct repository. [Related work](docs/related-work.md) describes which parts of the published methods the package uses.

The name is from the history of the project. The memory system started in this repository and then moved to MemConstruct. This repository is now a benchmark suite, not a memory system.

## Setup

Use Python 3.15.2 from `.python-version` and Poetry 2.5.1. On macOS, use Homebrew Python, because the sqlite-vec index needs a Python that loads SQLite extensions.
Put the MemConstruct checkout next to this repository, at `../mem-construct`. `pyproject.toml` installs it from that folder in develop mode. Edits in that checkout take effect without a reinstall.
Run these commands from this directory.

```sh
make setup
make test
```

MemConstruct runs only its frozen configuration, `harness-filenames+minilm-l6-guarded`. The worker computes its embeddings. Install the worker in the MemConstruct checkout, and start it there.

```sh
make -C ../mem-construct setup EXTRAS=embeddings
../mem-construct/.venv/bin/mem-construct download-model
../mem-construct/.venv/bin/mem-construct worker
```

The environment has the `mem-construct` command and its short name, `memc`. The benchmarks and the checks import the package as `mem_construct`.

## Checks and evaluations

Run `make test` for lint, type checking, and automated tests. Use `make typecheck` to check the types of the MemConstruct package in `../mem-construct`. Run `make lock` after changes to dependency requirements.
These checks run the frozen configuration and need no Codex task:

- `make eval-retrieval` checks eleven retrieval cases of the museum fixture without the worker. It writes `runs/retrieval-local.json`.
- `make live-deliveries` replays the four live suites and records the first deliveries. Start the worker first.
- `make screen-built` screens the frozen configuration on the labeled fixture of `src/memory_harness/retrieval/domain/memory_world.py`. `benchmarks/memory_world.py` writes that fixture to a file. Start the worker first.

The fixture has three projects, 133 verified records, and 352 retrieval queries. Each query has a type: reference ID, domain name, alias, paraphrase, module name, two domains, or no memory needed. The arm returns the records that it would deliver, so abstention counts. The export contains dev labels only, and the headline scores use the test split.
To find the cases that a MemConstruct change affects, run a check before and after the change, and compare the reports.

Run the live checks from this directory with the environment active. Use a new output directory for each run. Live checks consume the account's Codex model quota.

```sh
python checks/readiness.py runs/readiness
python benchmarks/heldout.py runs/print --suite print
python benchmarks/followup.py runs/library --suite library
```

The release check runs two fresh Sol 6.2 sessions against distinct worktrees. It tests whether a verified settlement rule transfers to a preview feature. The library suite checks domain changes, example references, corrected rules, and tasks that need no memory. Each task uses a fresh Codex session. Set `MEMORY_CODEX` to override the executable. The default on macOS prefers the CLI bundled with the ChatGPT app.

### Git hooks

Run `make install-hooks` after `make setup` to enable the checks on each commit.
Run `make pre-commit` to check all tracked files and staged additions.
The first run downloads the shared hooks.
Run `make test` for the full test suite.

### Run checks in Docker

Use Docker with the Compose plugin to run the same locked Python environment on Linux.
The image build copies the MemConstruct package from `../mem-construct`.
Run these commands from this directory.

```sh
make docker-test
make docker-eval
```

`docker-test` runs lint and the automated tests.
`docker-eval` writes the retrieval fixture results to `runs/retrieval.json`.
Compose writes these reports as your user. Each command replaces its previous report.

The image build downloads dependencies. The container runs each check without network access.
Run live Codex benchmarks from the host environment.

### Retired benchmarks

MemConstruct no longer has the other memory modes, classifiers, and policies. The benchmarks that compared them were removed. Their recorded results stay in `results/` and in `docs/`. Commit `0c37022` has their code, for example the component screens, the classifier evaluation, the coding suite, the paper runner, and the policy simulation.

### External VibeMemBench comparison

The comparison has three arms: `frozen`, `hindsight`, and `off`. The default arms are `frozen` and `hindsight`.

The [public smoke manifest](benchmarks/vibemembench-smoke.json) pins three Python cases, their base commits, and four earlier pull requests per case.
The memory arms receive the same merged pull request titles and changed files.
The `frozen` arm uses the frozen configuration of MemConstruct. Runs before 13 December 2026 also trained a UCB policy on eight labeled examples per case. MemConstruct no longer has that policy.
Hindsight extracts facts from the same text and uses the verified merge dates. It searches as of the target issue date.
The `off` arm sends no memory.
Run Hindsight on a loopback address.
See the [Hindsight installation guide](https://hindsight.vectorize.io/developer/installation).

New runs use Hindsight 1.3.0 and pgvector on PostgreSQL 17. Hindsight extracts facts with `gpt-6.2-sol` through the OpenAI API.
MemConstruct uses no language model for its memory. The extraction model is the solver model, so that a weak extraction model does not handicap Hindsight.
The run of 23 November 2026 used Hindsight 1.2.3 with a local [Qwen2.5-7B-Instruct Q4_K_M model](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/tree/bb5d59e06d9551d752d08b292a50eb208b07ab1f) on [llama.cpp b12590](https://github.com/ggml-org/llama.cpp/releases/tag/b12590). It is a different arm.
Install `hindsight-api==1.3.0` in a separate Python 3.13 environment, for example `runs/external/hindsight-1.3.0`.
Do not put the environment or the fixtures in `/tmp`, because macOS removes old files there.
Save the OpenAI key in `runs/external/openai.env` with mode 600, for example in an interactive zsh terminal:

```sh
read -rs "KEY?OpenAI API key: " && (umask 077; printf 'HINDSIGHT_API_LLM_API_KEY=%s\n' "$KEY" > runs/external/openai.env); unset KEY
```

Give the key only to the Hindsight process. Start the harness without `OPENAI_API_KEY`, so that Codex uses the ChatGPT sign-in.
Set `HINDSIGHT_API_DATABASE_URL` to the pgvector database URL.
Set `HINDSIGHT_API_LLM_PROVIDER=openai` and `HINDSIGHT_API_LLM_MODEL=gpt-6.2-sol`.
Start Hindsight with `hindsight-api --host 127.0.0.1 --port 8888`. Hindsight downloads its default local embedding and reranking models.

Download `test.parquet` from the [pinned dataset revision](https://huggingface.co/datasets/Tongyi-ConvAI/VibeMemBench/tree/11164976b4f920cdb0d0cd570ca572e49acea1e8).
Use an interpreter with PyArrow to prepare the fixtures. Put `src` and the MemConstruct source on its path. The runner uses the project's normal environment.

```sh
PYTHONPATH=src:../mem-construct/src /path/to/pyarrow/bin/python benchmarks/vibemembench.py prepare /tmp/test.parquet /tmp/vmb/prepared
```

Create a clean checkout for each case at its pinned base commit. Name each directory with the case's `instance_id`.
Pull each prepared case's `spec.image_name` with `docker pull --platform linux/amd64`.
Check out [the upstream evaluator revision](https://github.com/AlibabaResearch/DAMO-ConvAI/tree/faf754671f5b850e1b4d1ff870db37a6a2480df6/VibeMemBench).

```sh
poetry run python benchmarks/vibemembench.py run runs/vibemembench-01 \
  --prepared /tmp/vmb/prepared --bases /tmp/vmb/bases \
  --upstream /tmp/DAMO-ConvAI/VibeMemBench \
  --hindsight-url http://127.0.0.1:8888 \
  --hindsight-version '1.3.0, gpt-6.2-sol extraction through the OpenAI API'
```

Each arm gets one target lookup, up to 2,048 UTF-8 bytes of memory, and one fresh Sol 6.2 turn.
The turn has a 240-second timeout. The runner checks the 80,000 uncached input token limit after the turn.
Use `--solver-seconds` and `--uncached-limit` to change these limits. The report records both values in its `budget` field.
A run with wider limits also scores each result at the official limits, in `summary_at_official_limits`. A turn longer than 240 seconds counts as a timeout there.
`benchmarks/stage_a_summary.py` scores pooled runs at the official limits by default. It takes the same two options to pool them at wider limits.
Codex leaves test files unchanged so the verifier can apply its independent tests.
The verifier runs with Docker networking disabled. It scores the published reference patch before either solver attempt.
Read `comparison.json` for per-case test results, memory latency, and uncached input per verified success.
The report calculates uncached input per verified success when every attempt in the arm reports usage.
Codex token totals exclude Hindsight's extraction model. Each Hindsight row records the usage of its retain.
All attempts of a case share one Hindsight bank, so only the first attempt extracts facts.
After the last attempt of a case, the run waits for the background operations of the bank. Then `hindsight_usage` records every chat-model call of the bank, consolidation included.
One trial per task measures the smoke suite only.

### Repository replay

The replay turns non-merge commits of a local repository into tasks with failing tests.
A task commit changes `src/` and a `tests/unit` or `tests/integration` test file.
With visible tests, the task base is the parent tree with the commit's test files, and the agent must make them pass.
With hidden tests, the task base is the parent tree, and the agent gets an issue that Codex wrote.
The issue writer runs read-only in the base. It gets the commit message, the test diff, and the failing test names, not the source change.
The run leaves out an issue that has a code block, a test file name, a test name, or a copied test line.
The base drops `.codex`, `.claude`, and `.memory`, so no hook of the repository runs.
The `frozen` arm loads the 60 latest earlier commits as memory records and recalls once.
It reads the repository's `.memory/domains.json` from outside the workspace. The `off` arm gets no memory.
The verifier puts the commit's test files in place, runs them, and needs each fail-to-pass and pass-to-pass test.
`prepare` grades the commit's own source change on each base, and stops when it fails.
An attempt whose commands or changed files name the source repository or the prepared folder gets the status `contaminated`. Command output does not count.

```bash
poetry run python benchmarks/repo_replay.py prepare /path/to/repo runs/replay/app --cache runs/replay/node-cache
poetry run python benchmarks/repo_replay.py run runs/replay/app runs/replay/app-run-01 --jobs 3 --attempts frozen=1-3 off=1-3
```

For hidden tests, prepare with `--tests hidden`, and write the issues before the run:

```bash
poetry run python benchmarks/repo_replay.py prepare /path/to/repo runs/replay/app-hidden --cache runs/replay/node-cache --tests hidden
poetry run python benchmarks/repo_replay.py issues runs/replay/app-hidden --jobs 4
poetry run python benchmarks/repo_replay.py run runs/replay/app-hidden runs/replay/app-hidden-run-01 --jobs 3 --attempts frozen=1-3 off=1-3
```

The `issues` step writes `issues.json` after each issue. Run it again to write the missing ones.

`prepare` installs `node_modules` once for each lockfile. It reads the repository with `git log`, `git archive`, and `git show` only.
`screen.json` holds the screen of each candidate commit. `tasks.json` holds a seeded sample of usable tasks with at most 10 fail-to-pass tests.

### External sde-bench comparison

sde-bench has 61 bug-fix tasks. Each task needs one project decision from the Git history or from a past developer conversation. The [agent-memory-benchmark](https://github.com/vectorize-io/agent-memory-benchmark) runner builds each task, runs Codex in Docker, and counts the corrections that the agent needs. See [the plan](docs/sde-bench-plan.md) for the arms and the fairness rules.
[The larger comparison plan](docs/larger-comparison-plan.md) gives the sample sizes, limits, and order for more precise results on both benchmarks.

The runner uses Python 3.12. Its `project-memory` provider runs `benchmarks/sdebench_store.py` with this project's interpreter. `make setup` installs MemConstruct in that interpreter's environment. The helper loads each task corpus into a separate store with the frozen guarded configuration and runs one recall.

Clone the runner with its `datasets` submodule into `runs/sdebench`. Clone `vectorize-io/boltons` beside it and check out commit `979fa9b`. Then link and register the provider:

```sh
cd runs/sdebench/agent-memory-benchmark
ln -s "$OLDPWD/benchmarks/sdebench_provider.py" src/memory_bench/memory/project_memory.py
git apply "$OLDPWD/benchmarks/sdebench-provider.patch"
docker build -t sdebench-base -f sdebench/Dockerfile sdebench
sed 's#npm i -g @openai/codex$#npm i -g @openai/codex@0.171.0-alpha.13.2#' sdebench/Dockerfile.agent-codex \
  | docker build -t sdebench-agent-codex -f - sdebench
```

The shipped agent image installs the latest Codex. The command above pins the Codex version of the VibeMemBench solver.
The sde-bench runs before 2026-11-25 did not record their Codex version.

Run one arm from the runner checkout:

```sh
SDEBENCH_BOLTONS_HOST=../boltons SDE_AGENT=codex SDE_MODEL=gpt-6.2-sol SDE_CODEX_SUBSCRIPTION=1 \
GEMINI_API_KEY=placeholder-not-used-in-coding-mode OMB_ANSWER_LLM=gemini \
uv run amb run --dataset sdebench --split boltons --mode coding --memory project-memory \
  --output-dir ../pilot --name pilot-project-memory
```

`SDE_CODEX_SUBSCRIPTION=1` copies `~/.codex/auth.json` into each agent container. A ChatGPT login cannot use `gpt-5.4-mini`, the runner default. `amb run` checks for a Gemini key in every mode, but coding mode does not call Gemini. Set `SDE_TASK_FILTER` to a comma-separated list such as `=boltons-budget,=boltons-budget-history` to run a subset.

To compare repeated runs, put the attempt in each run name, for example `t2-a1-vanilla`. Then pool the runs from this repository:

```sh
.venv/bin/python benchmarks/sdebench_summary.py runs/t2-summary.json \
  --runs runs/sdebench/t2/sdebench --glob 't2-a*'
```

The summary gives corrections per task, solved tasks, uncached input, and seconds for each arm. It shows all tasks, the Git-history tasks, and the conversation tasks. The intervals resample tasks with all their attempts. A run that failed before grading is listed as an error, and the summary is marked partial.

To screen retrieval without an agent, run `benchmarks/sdebench_retrieval.py` from the runner checkout. Each `--arm NAME=CHARS:BYTES` sets the record size and the recall budget.

```sh
uv run python ../../../benchmarks/sdebench_retrieval.py ../screen/retrieval.json \
  --arm frozen=2000:2048 --arm small=1000:2048 --provider bm25
```

To replay the verification gate with many wrong notes in each task store, write the task corpora from the runner checkout. Then start the embedding worker and run the replay from this repository. No agent runs.

```sh
uv run python ../../../benchmarks/sdebench_corpus.py ../corpus.json
```

```sh
make gate-doses CORPUS=runs/sdebench/corpus.json
```

The replay stores 1, 5, 15, and 46 wrong notes of `results/gate-notes-2026-11-27.json` in each store. It writes the deliveries with the gate and without it to `runs/gate-doses-*.json`. `results/g1-polluted-2026-11-27.md` gives the recorded result.

For the generic Hindsight arm, use `--memory hindsight-http` with `HINDSIGHT_HTTP_URL`. Set `AMB_RECALL_MAX_TOKENS=300` and `AMB_RECALL_MAX_CHUNK_TOKENS=0` to return about 2,048 bytes. Hindsight extracts each 241-document task corpus with its model. In the pilot, one task used about 1.1 million input tokens and 143,000 output tokens.

### Repeated runs

Codex usage varies between fresh sessions with identical inputs. In one recorded control, four identical sessions used from 10,457 to 26,591 uncached input tokens. A single run per condition cannot separate a real change from this variation. Run each condition several times, then compare the reports with `benchmarks/stats.py`.

```sh
python benchmarks/stats.py runs/stats.json --baseline before \
  --group before=runs/a/report.json,runs/b/report.json \
  --group after=runs/c/report.json,runs/d/report.json
```

The script reads `report.json` files and coding `tasks.json` files. It reports the pass rate, uncached input per success, mean input, and mean output, each with a 95% bootstrap interval. It identifies a task by its suite and its task name, because suites reuse names such as `handoff`. It reads the suite from the report, or the stream from a `manifest.json` beside a `tasks.json` file. It stops with an error when it finds neither. When two groups ran the same tasks, it pairs them by task and averages repeats within each task. It sets `ci_excludes_zero` for each difference. A difference with an interval that includes zero is not evidence of a change. Use at least ten trials per group. The `--seed` option makes the intervals reproducible.

The implementation adapts the [MemCon policy](https://github.com/ericjiang18/MemCon/tree/aa15afc9406aab8854b957ebfea08816997de882/hmf/mcp_framework).

## Recorded results

The frozen configuration ships with MemConstruct, in `src/mem_construct/frozen-config.json`. The benchmarks read it from the installed package. Older records name `results/frozen-config.json`, its earlier location.

- A third comparison ran the same tasks on 0.6.1 and 0.7.1. It shows no change in tokens or time. 0.7.1 failed one of 60 sessions. [Release 0.7.1](results/release-071-2026-12-26.md)
- A second comparison ran the same tasks on 0.6.0 and 0.6.1. Each version solved all tasks. Uncached input for each task fell by 17.0% in 0.6.1. [Release 0.6.1](results/release-061-2026-12-24.md)
- The release comparison ran 12 small tasks five times on MemConstruct 0.5.0 and 0.6.0, through the installed Codex hooks. Each version solved all tasks. Uncached input for each solved task rose by 20.7% in 0.6.0. [Release 0.6.0](results/release-060-2026-12-24.md)
- C1, C2 and B2 are the most recent sde-bench comparisons. Each one ran 61 sde-bench tasks twice for each arm. They used configurations from 27 November to 1 December 2026, before MemConstruct 0.6.0.
  - Against no memory, uncached input for each solved task fell by 52.8%. [C1](results/c1-2026-11-27.md)
  - Against BM25 search, it fell by 29.6%. [C2](results/c2-2026-11-27.md)
  - Against Hindsight, the difference includes zero. [B2](results/b2-2026-12-01.md)
- The fixed retrieval investigation compares two rounds of paired tasks and traces the earlier increase in uncached input. [Fixed retrieval consistency](results/fixed-consistency.md)
- The fixed retrieval and Laya comparison measures uncached input, verified rule delivery, and repeat searches over two rounds. [Fixed retrieval and Laya results](results/fixed-laya-cache.md)
- The four-mode comparison measures verified rule reuse, coding accuracy, and uncached input. [Four-mode benchmark](results/all-modes.md)
- The cache investigation compares print traces and measures uncached usage across three coding suites. [Cache results](results/cache-evaluation.md)
- The DDD comparison measures repeat searches, inspections, task accuracy, and token usage. [Rule reuse results](results/rule-reuse.md)
- The library evaluation measures follow-up retrieval, direct inspections, context size, and Codex token usage. [Follow-up results](results/followup-evaluation.md)
- The revised evaluation compares both adaptive modes with their previous implementations and fixed retrieval. [Release comparison](results/adaptive-comparison.md)

- Two fresh Codex sessions passed the refund transfer check. [Readiness evidence](results/readiness.json)
- The coding evaluation covers 70 single-task trials and ten cross-domain trials. [Coding results](results/coding/report.md)
- Local classification matched seven of eight task types and seven of eight domain labels. For five of the seven correct domain labels, Laya returned `unknown` and a catalog alias supplied the scope. The keyword rules alone match seven of eight domain labels and all eight task types. [Classifier results](results/classifier-local.json)
- In a bootstrap comparison of the coding trials, fixed retrieval raised the pass rate from 8 of 14 to 14 of 14. No memory mode differed from fixed retrieval in uncached input. Domain ranking used more total input per trial than fixed retrieval. [Coding statistics](results/coding/bootstrap.json)
- All 18 paper workload configurations completed a one-task smoke check. [Paper smoke scores](results/paper/smoke.md)
- The offline component screens compare retrieval arms, qualifiers, and vector indexes on the labeled fixture. No lexical arm completes a paraphrase query, and no arm abstains on a related task that needs no memory. Module names as weak domain evidence raise the shipped `domain` mode to the true-domain bound on this fixture. [Component screens](results/screen.md)
- A simulation of 400 tasks per store favors domain ranking with a learned first lookup under four sets of agent assumptions. MemConstruct removed the learned policy on 13 December 2026. [Policy simulation](results/policy-simulation.json)
