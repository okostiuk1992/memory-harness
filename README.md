# Memory harness

This repository holds the benchmarks, the evaluations, and the recorded results of [pebbletrail](https://github.com/okostiuk1992/pebbletrail). pebbletrail is verified project memory for coding agents. Its code, install steps, and usage are in the pebbletrail repository. [Related work](docs/related-work.md) describes which parts of the published methods the package uses.

## Setup

Use Python 3.15.2 from `.python-version` and Poetry 2.5.1. On macOS, use Homebrew Python, because the sqlite-vec index needs a Python that loads SQLite extensions.
Put the pebbletrail checkout next to this repository, at `../pebbletrail`. `pyproject.toml` installs it from that folder in develop mode. Edits in that checkout take effect without a reinstall.
Run these commands from this directory.

```sh
make setup
make test
```

For the Laya classifier and hybrid retrieval, install the extras and start the worker. The worker reads the Laya checkpoint from `.model`.

```sh
make setup EXTRAS="laya vectors"
poetry run pebbletrail worker .model
```

The environment has the `pebbletrail` command and its old name, `project-memory`. The benchmarks and the checks import the package as `project_memory`.

## Checks and evaluations

Run `make test` for lint, type checking, and automated tests. Use `make typecheck` to check the types of the pebbletrail package in `../pebbletrail`. Run `make lock` after changes to dependency requirements.
Run `make eval-retrieval` for the host retrieval check with keyword classification. It writes `runs/retrieval-local.json`.
Run the following evaluations from this directory with the environment active. Use new output directories for live runs. Live checks consume the account's Codex model quota.

```sh
python checks/readiness.py runs/readiness
python benchmarks/classification.py runs/classifier.json
python benchmarks/classification.py runs/classifier-comparison.json --compare
python benchmarks/classification.py runs/classifier-heldout.json --compare --suite heldout
python benchmarks/coding.py runs/coding --jobs 2
python benchmarks/cross_domain.py runs/coding --jobs 2
python benchmarks/heldout.py runs/print-domain --mode domain --suite print
python benchmarks/followup.py runs/library-domain --mode domain --suite library
python benchmarks/history.py --rules 2000 --tasks 240
```

The classification report compares each Laya label with the keyword rules on the same prompt. It reports `keyword_kind_accuracy`, `keyword_scope_accuracy`, `cases_model_fixed`, and `cases_model_broke`. The original eight prompts start with a kind verb and name a catalog domain. The keywords alone label all eight kinds and seven of eight scopes correctly. The `heldout` suite has ten prompts without these cues. The keywords alone label zero of ten kinds and two of ten scopes correctly. Use the `heldout` suite to decide whether Laya adds value for your project. The held-out labels reflect one author's judgment. Have a second person review them before you rely on the result.

### Git hooks

Run `make install-hooks` after `make setup` to enable the checks on each commit.
Run `make pre-commit` to check all tracked files and staged additions.
The first run downloads the shared hooks.
Run `make test` for the full test suite.

### Run checks in Docker

Use Docker with the Compose plugin to run the same locked Python environment on Linux.
The image build copies the pebbletrail package from `../pebbletrail`.
Run these commands from this directory.

```sh
make docker-test
make docker-eval
make docker-simulate
```

`docker-test` runs lint and the automated tests.
`docker-eval` writes the retrieval fixture results to `runs/retrieval.json`.
`docker-simulate` runs the policy simulation with 80 tasks per seed and writes `runs/simulation.json`.
Compose writes these reports as your user. Each command replaces its previous report.

The image build downloads dependencies. The container runs each check without network access.
The image installs the `vectors` extra, because the frozen guarded arm uses hybrid retrieval.
The retrieval fixtures and simulation use the keyword classifier.
Run Laya classifier evaluations and live Codex benchmarks from the host environment.

### Compare memory policies

Run a paired comparison with local Codex.

```sh
make compare BASELINE=fixed CANDIDATE=learned SUITE=print ROUNDS=1 COMPARE_OUTPUT=runs/fixed-vs-learned
```

The presets are `off`, `fixed`, `learned`, and `learned-laya`. Both learned presets use domain ranking and UCB.
Start the local classifier worker before using `learned-laya`. Check the classifier labels in the report for fallback.
Each arm has its own store. The runner alternates arm order and writes `comparison.json` with trace checks and paired differences.
Use a new output directory for each comparison. A one-round comparison checks the workflow.

Use `benchmarks/live_longrun.py` to train a policy over successive tasks in one store.
Resume with the same model, CLI, fixture, source files, and policy settings.
The runner restores the store checkpoint before retrying an interrupted attempt.
Use `--mode off --oracle` in a separate run to test execution when Codex receives the known-correct rules.
The input limit counts completed attempts. An interrupted turn can incur usage before it writes a completed trace.

### Internal experiments

Run `make experiment` to compare SQLite FTS5 BM25 with an in-memory keyword scan on the same verified records.
The evaluator reports exact retrieval, missing and extra records, reciprocal rank, context bytes, and median lookup time.
It uses the final query from each scenario as a standalone input. It measures lookup time after the index is ready.

Each run publishes a static HTML page and raw JSON under `runs/experiments`.
Each page links to the preceding experiment in its series when one exists.
The report shows changes for matching protocols, arms, and trial counts.
`make compare` publishes a separate series for each live Codex suite.
Publish an existing internal report with `make experiment-report REPORT=path/to/report.json`.

Export the ranking queries and eligible records before testing another store, embedder, or ranker.

```sh
poetry run python benchmarks/rank_eval.py runs/ranking.json --export-queries runs/ranking-queries.json
poetry run python benchmarks/rank_eval.py runs/ranking-vector.json --predictions vector=runs/vector-predictions.json
make experiment-report REPORT=runs/ranking-vector.json
```

The prediction file needs the exported `fixture_sha256` and `limit`, a `configuration` string, and `ranked_ids`.
Set `ranked_ids` to a map from query ID to an ordered list of record IDs.
The evaluator checks ranking quality for imported results. It measures lookup time for the built-in rankers.

Use the held-out qualifier evaluator to compare task classes and domain labels from a classifier.

```sh
poetry run python benchmarks/qualifier_eval.py runs/qualifier.json --export-cases runs/qualifier-cases.json
poetry run python benchmarks/qualifier_eval.py runs/qualifier-candidate.json --predictions candidate=runs/candidate-labels.json
make experiment-report REPORT=runs/qualifier-candidate.json
```

The label file needs `fixture_sha256`, a `configuration` string, and a `labels` map keyed by case ID.
Give each case a `kind` and a list of `scopes`. Use null for an abstained task class and an empty list for abstained scopes.
Set `fallback` to a boolean when the classifier reports fallback provenance.

### Memory boundaries and experiment order

- Keep verification, supersession, and project ownership in the memory store. Project ownership limits access. Domain labels guide ranking within the project.
- Give rankers the eligible records or IDs. Let the harness enforce the prompt budget after ranking.
- Give classifiers the task text and the project's domain catalog. Score task class, domain or subdomain, abstention, and fallback separately.
- Change one component per experiment. Compare stores with the same records and ranking method. Compare embedders with the same index and ranker.
- Check qualifier candidates, including Jev or another implementation, against the keyword baseline on held-out task labels.
- Advance promising configurations to paired Codex runs. Compare verified fixes, uncached input per verified fix, and repeat searches.
- Freeze the selected internal configuration before comparing it with external memory systems.

### Component screens

The component screens use a larger labeled fixture, `benchmarks/memory_world.py`. It has three projects, 133 verified records, 352 retrieval queries, and 150 qualifier prompts. Each retrieval query has a type: reference ID, domain name, alias, paraphrase, module name, two domains, or no memory needed. Each arm returns the records that it would deliver, so abstention counts. Arms can tune thresholds on the dev split. The exports contain dev labels only, and the headline scores use the test split.

Run the screens that need no model with the project environment:

```sh
make screen
```

The command writes `runs/screen/retrieval-builtin.json` and `runs/screen/qualifier-builtin.json`. It also writes the exports for external predictors. The built-in retrieval arms are keyword overlap, SQLite FTS5 BM25, TF-IDF, and the shipped `fixed`, `rules`, and `domain` modes. Two further arms supply domain labels to the shipped `domain` mode: the true domains, and keywords with module names as weak evidence.

The model screens need packages that the harness does not use. They run in a separate environment. The default interpreter is the project interpreter. Chroma is skipped on Python 3.15, because `onnxruntime` has no macOS wheel for it.

```sh
make screen-env
make screen-indexes
make screen-models SCREEN_ARGS="--device mps --laya --llm-url http://127.0.0.1:8080/v1"
```

`screen-indexes` compares NumPy, sqlite-vec, FAISS, LanceDB, and Chroma as derived indexes. The SQLite store stays the source of truth. `screen-models` embeds the fixture with each local embedder in `--embedders`. For each embedder, it scores vector top-k, a dev-tuned cutoff, BM25 and vector fusion, and the shipped `domain` mode with an embedder check. Add `--reranker NAME` to score a cross-encoder. The qualifier arms are an embedding classifier for each embedder, Laya through the running worker, and a local model through an OpenAI-compatible endpoint. Start the Laya worker before you use `--laya`. Add a label file from another typed decision model with `--labels NAME=PATH`. Use the format that `screen_models.py` writes for `labels-laya.json`.

Download each model before an offline run. The `hash` embedder needs no model. It checks the pipeline and serves as a lexical control.

### External VibeMemBench comparison

Run this comparison after internal experiments select a configuration.

The [public smoke manifest](benchmarks/vibemembench-smoke.json) pins three Python cases, their base commits, and four earlier pull requests per case.
Both arms receive the same merged pull request titles and changed files.
The learned arm uses keyword classification, domain ranking, and UCB. Eight labeled retrieval examples per case train UCB on the preceding history.
Hindsight extracts facts from the same text and uses the verified merge dates. It searches as of the target issue date.
Run Hindsight on a loopback address.
See the [Hindsight installation guide](https://hindsight.vectorize.io/developer/installation).

The local run used Hindsight 1.2.3, pgvector on PostgreSQL 17, and Qwen2.5-7B-Instruct Q4_K_M.
Run the [Qwen model](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/tree/bb5d59e06d9551d752d08b292a50eb208b07ab1f) with [llama.cpp b12590](https://github.com/ggml-org/llama.cpp/releases/tag/b12590).
Bind the model to loopback and set its alias to `qwen2.5-7b-instruct`.
Install `hindsight-api==1.2.3` in a separate Python 3.13 environment.
Set `HINDSIGHT_API_DATABASE_URL` to the pgvector database URL.
Set `HINDSIGHT_API_LLM_PROVIDER=openai` and point `HINDSIGHT_API_LLM_BASE_URL` at the local model's `/v1` endpoint.
Set `HINDSIGHT_API_LLM_MODEL=qwen2.5-7b-instruct` and `HINDSIGHT_API_LLM_API_KEY=local`.
Start Hindsight with `hindsight-api --host 127.0.0.1 --port 8888`. Hindsight downloads its default local embedding and reranking models.

Download `test.parquet` from the [pinned dataset revision](https://huggingface.co/datasets/Tongyi-ConvAI/VibeMemBench/tree/11164976b4f920cdb0d0cd570ca572e49acea1e8).
Use an interpreter with PyArrow to prepare the fixtures. The runner uses the project's normal environment.

```sh
PYTHONPATH=../pebbletrail/src /path/to/pyarrow/bin/python benchmarks/vibemembench.py prepare /tmp/test.parquet /tmp/vmb/prepared
```

Create a clean checkout for each case at its pinned base commit. Name each directory with the case's `instance_id`.
Pull each prepared case's `spec.image_name` with `docker pull --platform linux/amd64`.
Check out [the upstream evaluator revision](https://github.com/AlibabaResearch/DAMO-ConvAI/tree/faf754671f5b850e1b4d1ff870db37a6a2480df6/VibeMemBench).

```sh
poetry run python benchmarks/vibemembench.py run runs/vibemembench-01 \
  --prepared /tmp/vmb/prepared --bases /tmp/vmb/bases \
  --upstream /tmp/DAMO-ConvAI/VibeMemBench \
  --hindsight-url http://127.0.0.1:8888 \
  --hindsight-version '1.2.3, local Qwen2.5-7B-Instruct'
```

Each arm gets one target lookup, up to 2,048 UTF-8 bytes of memory, and one fresh Sol 6.2 turn.
The turn has a 240-second timeout. The runner checks the 80,000 uncached input token limit after the turn.
Codex leaves test files unchanged so the verifier can apply its independent tests.
The verifier runs with Docker networking disabled. It scores the published reference patch before either solver attempt.
Read `comparison.json` for per-case test results, memory latency, and uncached input per verified success.
The report calculates uncached input per verified success when every attempt in the arm reports usage.
Codex token totals exclude Hindsight's extraction model. The report records its retain usage separately.
One trial per task measures the smoke suite only.

### External sde-bench comparison

sde-bench has 61 bug-fix tasks. Each task needs one project decision from the Git history or from a past developer conversation. The [agent-memory-benchmark](https://github.com/vectorize-io/agent-memory-benchmark) runner builds each task, runs Codex in Docker, and counts the corrections that the agent needs. See [the plan](docs/sde-bench-plan.md) for the arms and the fairness rules.
[The larger comparison plan](docs/larger-comparison-plan.md) gives the sample sizes, limits, and order for more precise results on both benchmarks.

The runner uses Python 3.12. Its `project-memory` provider runs `benchmarks/sdebench_store.py` with this project's interpreter. `make setup` installs pebbletrail in that interpreter's environment. The helper loads each task corpus into a separate store with the frozen guarded configuration and runs one recall.

Clone the runner with its `datasets` submodule into `runs/sdebench`. Clone `vectorize-io/boltons` beside it and check out commit `979fa9b`. Then link and register the provider:

```sh
cd runs/sdebench/agent-memory-benchmark
ln -s "$OLDPWD/benchmarks/sdebench_provider.py" src/memory_bench/memory/project_memory.py
git apply "$OLDPWD/benchmarks/sdebench-provider.patch"
docker build -t sdebench-base -f sdebench/Dockerfile sdebench
docker build -t sdebench-agent-codex -f sdebench/Dockerfile.agent-codex sdebench
```

Run one arm from the runner checkout:

```sh
SDEBENCH_BOLTONS_HOST=../boltons SDE_AGENT=codex SDE_MODEL=gpt-6.2-sol SDE_CODEX_SUBSCRIPTION=1 \
GEMINI_API_KEY=placeholder-not-used-in-coding-mode OMB_ANSWER_LLM=gemini \
uv run amb run --dataset sdebench --split boltons --mode coding --memory project-memory \
  --output-dir ../pilot --name pilot-project-memory
```

`SDE_CODEX_SUBSCRIPTION=1` copies `~/.codex/auth.json` into each agent container. A ChatGPT login cannot use `gpt-5.4-mini`, the runner default. `amb run` checks for a Gemini key in every mode, but coding mode does not call Gemini. Set `SDE_TASK_FILTER` to a comma-separated list such as `=boltons-budget,=boltons-budget-history` to run a subset.

To screen retrieval without an agent, run `benchmarks/sdebench_retrieval.py` from the runner checkout. Each `--arm NAME=CHARS:BYTES` sets the record size and the recall budget, and `:three` sends up to three records on the first lookup.

```sh
uv run python ../../../benchmarks/sdebench_retrieval.py ../screen/retrieval.json \
  --arm frozen=2000:2048 --arm three=2000:2048:three --provider bm25
```

For the generic Hindsight arm, use `--memory hindsight-http` with `HINDSIGHT_HTTP_URL`. Set `AMB_RECALL_MAX_TOKENS=300` and `AMB_RECALL_MAX_CHUNK_TOKENS=0` to return about 2,048 bytes. Hindsight extracts each 241-document task corpus with its model. In the pilot, one task used about 1.1 million input tokens and 143,000 output tokens.

### Repeated runs

Codex usage varies between fresh sessions with identical inputs. In one recorded control, four identical sessions used from 10,457 to 26,591 uncached input tokens. A single run per condition cannot separate a real change from this variation. Run each condition several times, then compare the reports with `benchmarks/stats.py`.

```sh
python benchmarks/stats.py runs/stats.json --baseline fixed \
  --group fixed=runs/a/report.json,runs/b/report.json \
  --group laya=runs/c/report.json,runs/d/report.json
```

The script reads `report.json` files and coding `tasks.json` files. It reports the pass rate, uncached input per success, mean input, and mean output, each with a 95% bootstrap interval. It identifies a task by its suite and its task name, because suites reuse names such as `handoff`. It reads the suite from the report, or the stream from a `manifest.json` beside a `tasks.json` file. It stops with an error when it finds neither. When two groups ran the same tasks, it pairs them by task and averages repeats within each task. It sets `ci_excludes_zero` for each difference. A difference with an interval that includes zero is not evidence of a change. Use at least ten trials per group. The `--seed` option makes the intervals reproducible.

To compare two fixed-mode installations, supply a Python interpreter for each installation. Run this command for each of `library`, `dispatch`, and `print` with the same output root.

```sh
python benchmarks/fixed_rounds.py runs/fixed-comparison --suite library --before-python /path/to/before/bin/python --after-python /path/to/after/bin/python
```

The coordinator runs each task twice per version in fresh sessions. It pairs the versions within each suite and reverses their order in the second round. Each pair directory contains both reports, traces, and the actual execution order.

Run the evaluator separately for each round to compare uncached input, accuracy, and repeat searches.

```sh
python benchmarks/rule_reuse.py runs/fixed-comparison/round1.json runs/fixed-comparison/r1-fixed-*
python benchmarks/rule_reuse.py runs/fixed-comparison/round2.json runs/fixed-comparison/r2-fixed-*
```

Run the print suite in separate output directories for `fixed`, `rules`, `laya`, and `domain`. Aggregate their `report.json` files with `python benchmarks/metrics.py OUTPUT REPORT [REPORT ...]`. The report divides total uncached input, including failed attempts, by the number of verified successes. Use `--legacy` only with a harness installation that predates verified examples.

The library suite checks domain changes, example references, corrected rules, and tasks that need no memory. Each task uses a fresh Codex session. The evaluator checks 213 inputs per task. To compare versions, run the same fixture with each installation. Keep each run's database and traces beside its report. From the revised installation, run `python benchmarks/metrics.py OUTPUT REVISED_REPORTS... --baseline PREVIOUS_REPORTS...`.

To measure repeat calls, save each matched run under `PAIR/before` and `PAIR/after`. Use the same memory mode and suite in each pair. Run `python benchmarks/rule_reuse.py OUTPUT PAIR [PAIR ...]`. The evaluator counts calls that start after Codex receives every rule required by the fixture. It reports totals by suite and memory mode.

The report also compares cached input, uncached input, and recorded shell output. Run `python benchmarks/cache_probe.py RUN_DIRECTORY` for a read-only cache control. It sends the same question four times from the same directory and records the usage for each fresh session.

Add `--compare-guidance` to compare the same read-only question across eight fresh sessions. Four sessions receive the required base guidance at startup. Each group uses identical harness inputs.

The museum fixture checks eight retrieval scenarios without invoking Codex. Run the Laya worker for both adaptive modes. The history benchmark measures local recall and verdict times as the project accumulates verified outcomes. It uses synthetic records and excludes model inference.

The release check runs two fresh Sol 6.2 sessions against distinct worktrees. It tests whether a verified settlement rule transfers to a preview feature. Use `--mode` to select the memory mode for this check. The default is `domain`. The coding suite runs seven tasks per stream across five memory configurations and two streams. The cross-domain evaluation then checks whether Codex combines two different rounding rules in each stream. It uses the stores from the coding suite. The suite saves per-task model usage, retrieval IDs, elapsed time, and verifier results. Monetary cost depends on the account's pricing. Set `MEMORY_CODEX` to override the executable. The default on macOS prefers the CLI bundled with the ChatGPT app.

The paper runner uses a separate Python environment and a pinned MemCon checkout. It stages each cell in its own temporary clone. Keep model data and benchmark results outside that checkout.

```sh
git clone https://github.com/ericjiang18/MemCon.git /tmp/MemCon
git -C /tmp/MemCon checkout aa15afc9406aab8854b957ebfea08816997de882
python3.12 -m venv /tmp/memcon-paper-env
/tmp/memcon-paper-env/bin/pip install -r /tmp/MemCon/requirements.txt alfworld scikit-image
/tmp/memcon-paper-env/bin/python -m nltk.downloader -d /tmp/memcon-paper-env/share/nltk_data punkt punkt_tab
/tmp/memcon-paper-env/bin/alfworld-download
/tmp/memcon-paper-env/bin/python benchmarks/paper.py /tmp/MemCon runs/paper --phase smoke
/tmp/memcon-paper-env/bin/python benchmarks/paper.py /tmp/MemCon runs/paper --phase full
```

Start with a single workload if desired, for example `--workloads triviaqa --memories empty`. The full phase requires successful smoke checks for the selected cells. A full pass involves thousands of tasks and can make many more model requests. The paper's 100-task PDDL split differs from the 60 tasks enumerated by the pinned loader. The runner reports this discrepancy. The checkout also omits its PDDL annotation file. Set `MEMCON_PDDL_LABELS` to the [AgentBoard annotations](https://github.com/ECNU-ICALK/DiscernMem/blob/main/data/pddl/test.jsonl) to run a PDDL smoke check. Published QA scoring uses the bundled question and answer data. It does not reproduce browser navigation or missing GAIA attachments.

The implementation adapts the [MemCon policy](https://github.com/ericjiang18/MemCon/tree/aa15afc9406aab8854b957ebfea08816997de882/hmf/mcp_framework) and uses [Laya](https://github.com/NandhaKishorM/laya) with its [typed-decisions checkpoint](https://huggingface.co/convaiinnovations/laya-typed-decisions).

## Recorded results

The frozen configuration ships with pebbletrail, in `src/project_memory/frozen-config.json`. The benchmarks read it from the installed package. Older records name `results/frozen-config.json`, its earlier location.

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
- A simulation of 400 tasks per store favors domain ranking with a learned first lookup under four sets of agent assumptions. [Policy simulation](results/policy-simulation.json)
