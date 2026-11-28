# Plan for Claude Code: select and compare the memory configuration

This plan continues the component search in `results/screen.md`. Claude Code runs it on this Mac. `CLAUDE.md` loads `AGENTS.md`, and every rule there applies. Do the phases in order. Each phase ends with a gate. Do not start a phase before its gate passes.

The final result is one self-contained HTML report with tables, charts, and explanations. `benchmarks/final_report.py` renders it to `runs/report/index.html`. Run `make final-report` at every gate. Show the user the page with the gate result. A stage without results appears as a pending card, so the report is always complete for the evidence that exists.

## Ground rules

- Work on a new branch. Commit at the end of each phase with a message that names the phase.
- Keep the SQLite store as the single source of truth. A vector index is a derived index over verified records.
- Keep model, embedder, and Laya imports out of `store.py` and `catalog.py` outside the worker. `tests/test_architecture.py` enforces this rule.
- Change one component per experiment. Use the same fixture, budget, and model when you compare arms.
- Select on the dev split and report the test split. Confirm each selection on a fresh fixture seed before you change a default.
- Identify simulated results as simulations.
- Run each arm at least 3 times per case or task in a live comparison. Pool the attempts by case. In Phase 7, the outcome of one arm changed across 3 attempts on 5 to 9 of 28 cases.
- Run the arms of a cost comparison in the same run, in alternate order. The cache of the model provider changes over time. In the no-skip long run, the cached share fell from 85% to 79% between two runs, and the uncached input per pass rose by 33%. Do not compare the cost of runs at different times.
- Before a live run of a VibeMemBench arm, show an offline gain that a live run can detect. With 84 attempts per arm, a gain of 2 or 3 verified fixes stays inside the interval.
- Stop and ask the user before any of these actions:
  - a live Codex run, because the current quota decision is offline only;
  - a new runtime dependency in `pyproject.toml`;
  - a change to a default mode, policy, or prompt;
  - a step that would use more than 30 minutes of model download or compute.

## Outcomes that decide

The memory system exists to improve three outcomes. Report each one against memory off, per task and per correct result. A correct result is a task or case that passed its independent check:

- Correctness: tasks passed.
- Tokens: total input, uncached input, and output tokens. Uncached input per correct result is the main token measure.
- Speed: Codex wall time plus the classifier and retrieval time before Codex starts. End-to-end seconds per correct result is the main speed measure.

Memory can raise tokens and time per task while it lowers them per correct result, because Codex then finishes work that it would otherwise abandon. Report both views. Every live and external comparison includes a memory-off arm on the same tasks. Rank live presets by pass rate, then uncached input per correct result, then end-to-end seconds per correct result. A classifier must pay for its own latency: keep it only if it improves an outcome after its time is counted.

## Phase 0. Prepare

1. Run `git status` and `git log -3`. The component-screen work is staged and uncommitted. Commit it on a new branch, `screens/offline`, before other changes.
2. Run `make setup EXTRAS="laya vectors"`, then `make test`. Record any baseline failure. `make setup` selects Homebrew `python@3.15`, which can load SQLite extensions.
3. Start the Laya worker in a separate terminal: `poetry run project-memory worker .model`.
4. Start the local model with llama.cpp on `127.0.0.1:8080` with the alias `qwen2.5-7b-instruct`. Check it with `curl -s http://127.0.0.1:8080/v1/models`.
5. Run `make screen-env SCREEN_PYTHON=/opt/homebrew/opt/python@3.15/bin/python3.15`. Install it with `brew install python@3.15` if it is missing. This interpreter matches `.python-version` and can load SQLite extensions. The python.org and pyenv builds on this Mac cannot load them, so sqlite-vec fails there. Chroma is skipped on Python 3.15, because `onnxruntime` has no macOS wheel for it.

Gate: `make test` passes, the worker answers, and the model endpoint answers.

## Phase 1. Run the model screens

1. Run `make screen` to refresh the built-in arms. It also rewrites the tracked copies `results/screen-retrieval.json` (without per-query rows, with outcome strings) and `results/screen-qualifier.json`.
2. Run the index check with real hardware: `make screen-indexes`.
3. Send one request to the Laya worker just before the screen starts. A cold worker can miss the 8-second timeout on its first request. Then run the model screen. The first run took 22 minutes on this Mac, including `qwen3-0.6b`. `nomic-v1.5` is left out, because its remote code needs transformers 4.x and sentence-transformers 6.3 requires 5.x.

```sh
make screen-models SCREEN_ARGS="--device mps --laya --laya-model .model \
  --llm-url http://127.0.0.1:8080/v1 --reranker BAAI/bge-reranker-base \
  --embedders hash minilm-l6 bge-small e5-small gte-small bge-base qwen3-0.6b"
```

4. Check `runs/screen/models/labels-laya.json`. Each label has a `fallback` field. If any label fell back, restart the worker and run the screen again.
   Before each gate, run one full screen into a clean `runs/screen/models`. Do not combine files from partial runs into the gate result.
5. Check each `runs/screen/models/indexes-*.json`. Exact indexes must show agreement 1.0 with NumPy.

6. Run `make final-report`. The model-screen reports replace the built-in retrieval and qualifier tables.

Gate: both reports exist, Laya has zero fallbacks, the exact indexes agree, and the HTML report shows the model arms.

### Domain catalog for a real repository

The domain mode labels a task by its catalog. The keyword labeler matches a domain only when every word of its name or of one alias occurs in the prompt. So the catalog decides most of the label quality.

1. Run `make catalog REPO=/path/to/repository`. The script reads the repository only. It works for any programming language and writes `domains.json`, `modules.json`, and `evidence.md` to `runs/catalog/<name>/`.
2. Review `evidence.md` with the project owner. Remove technical areas, merge synonyms, and add the words that people use in tasks.
3. Label 50 to 100 past tasks of that repository by hand with the catalog IDs. Compare the keyword labels with the generated catalog and with the reviewed catalog.
4. Copy the reviewed catalog to `.memory/domains.json` in the repository only after the owner approves it.

## Phase 2. Select the components

Apply these rules to the dev split in `runs/screen/models/retrieval-screen.json` and `qualifier-screen.json`. Then report the test values for each selection.

| Component | Rule |
|---|---|
| Embedder | Highest exact rate among vector and fusion arms. A candidate must keep `id`, `named`, and `alias` complete within 0.02 of the shipped `domain` mode. It must average at most 0.25 extra records per query. Break ties by paraphrase complete, then by query encoding time. |
| Fusion | Choose among `hybrid-rrf-*`, `harness-filenames+*-checked`, and `harness-filenames+*-fallback` with the same rule. |
| Reranker | Keep it only if it raises dev exact by at least 0.03 at a median cost below 200 ms per query. |
| Qualifier | Highest downstream exact rate for `harness-domain+<qualifier>`. Break ties by task-kind accuracy, then by median label time. Compare `laya-labels` with `laya-neutral` to test the option-label effect. |
| Latency | The selected classifier and embedder together must stay below 1 second at the median on this Mac. The hook times out after 15 seconds. |
| Abstention | Report `none_related` abstention for each finalist. If every finalist stays below 0.5, add a dev-tuned cutoff arm before promotion. |

Then confirm the selection on a fresh fixture:

1. Add a `--seed` option to `memory_world.build` callers in `screen_retrieval.py`, `screen_qualifier.py`, and `screen_models.py`. Keep seed 2026 as the default.
2. Run the finalists and the shipped `domain` mode with seed 2027.
3. Keep a selection only if it still beats the shipped `domain` mode on test exact.

Write the selections, the dev and test values, and the seed-2027 values into `results/screen.md`. Add a short "Decisions" section.

Extend `final_report.py` with a "Decisions" section that reads these selections from a tracked file, for example `results/decisions.json`. Show the dev value, the test value, and the seed-2027 value for each decision.

Gate: the user approves the selections.

### Tuning loop with the leaderboard

Tune before you select. `results/leaderboard.json` records every configuration that a screen tries, and the HTML report ranks it.

The ledger records all results:

- Every arm of the retrieval and qualifier screens, the vector index screen, the policy simulation (marked simulated), and every live preset has one entry.
- Each entry keeps a history line for every run that changed its result. Print it with `python benchmarks/leaderboard.py history ARM`.
- Retrieval and qualifier entries keep one 0/1 outcome per query or prompt, in ID order. Any two arms on the same fixture can then be compared query by query.
- The retrieval screen includes two arms without a tool: `memory-off` (no records) and `harness-domain+none` (domain mode without a qualifier). The qualifier screen includes `none`.

Compare with and without a tool, or one tool against another, with `python benchmarks/leaderboard.py compare WITHOUT WITH --split dev`. The command prints the paired difference in points, a 95% bootstrap interval, and the queries gained and lost. While you tune, use the dev split. The report shows the same comparisons on the test split.

1. Change one setting. Examples: the embedder, the vector depth or cutoff, the RRF constant or the fusion weights, the reranker cutoff, module-name evidence, the Laya kind threshold, Laya option labels, and `MEMORY_RECALL_TOKEN_BUDGET`.
2. Run the affected screen, then `make leaderboard` and `make final-report`.
3. Read the dev columns only while you tune. Do not change a setting because of a test value. A change counts as a gain only when the dev interval against the previous setting is above zero.
4. Keep the losing entries in the ledger. The attempt count shows how much tuning the lead had.
5. Stop tuning a family after three attempts without a dev gain of at least one point.
6. Run the seed-2027 fixture for the top three eligible entries. Add those reports with `make leaderboard`.

A configuration can advance to Phase 3 only if it meets all of these conditions:

- It is eligible on the main fixture.
- It beats the shipped domain mode on dev exact.
- It also beats the shipped domain mode on test exact.
- It also beats the shipped domain mode in the seed-2027 column.

Phase 4 adds the live presets to the same ledger. Phase 5 starts only after the top live preset holds its lead in repeated paired runs.

### Result of the first pass

`results/decisions.json` and `results/screen.md` hold the proposed selections. The leader is `harness-filenames+minilm-l6-fallback`: the shipped domain mode with module-name labels, then the `minilm-l6` top 1 when the domain finds nothing. Its dev, test, and seed-2027 exact rates are 77.7%, 79.2%, and 80.1%. The shipped domain mode has 66.9%, 69.7%, and 68.1%. No reranker, RRF arm, or abstention cutoff helped.

The leader still fails 15 of 20 dev paraphrase queries. A qualifier can name a paraphrased domain. On dev prompts with a paraphrased domain, the local model is correct on 83%, and `centroid-minilm-l6` on 67%. Retrieval with those domains still completes 0% of paraphrase queries, because the shipped ranking inside a domain is lexical. The leader's 25% comes from a vector fallback over the whole project.

### Next attempt: scoped vector fallback

Run this family before the Phase 2 gate. It can change the selection.

1. Add the arm `harness-filenames+<embedder>-scoped` to `retrieval_arms` in `screen_models.py`. When the shipped ranking finds nothing, label the domain with `centroid-<embedder>`. Then rank only the records of that domain with the same embedder. Tune the vector cutoff on dev, as the fallback arm does.
2. Compare it with the leader: `python benchmarks/leaderboard.py compare harness-filenames+minilm-l6-fallback harness-filenames+minilm-l6-scoped --split dev`. It is a gain only when the dev interval is above zero.
3. If it gains, try the local model labels as the second attempt in this family. Count the label time against the latency rule.
4. Apply the stop rule of the tuning loop. Run the seed-2027 fixture for a new leader, and update `results/decisions.json` and `results/screen.md`.

## Phase 3. Build the selected components

Build only the approved components. Put each one behind a setting that is off by default. Give module names and the embedder separate settings, so that Phase 4 can test each one alone.

1. Embedder and index:
   - Run the embedder in the worker process, the same way as Laya. The core asks the worker for vectors through the existing socket.
   - Ask the user to choose the vector storage before you build it. Option A stores float32 vectors as BLOBs in a store table and ranks them by exact cosine in the core. It needs no extension and no new dependency. Option B uses a sqlite-vec table. It needs a new runtime dependency and a Python that can load SQLite extensions. The project's pyenv build cannot load them. sqlite-vec takes 10.7 ms at 50,000 records on this Mac. The fixture has 133 records.
   - Normalize each vector to unit length in float32 before you store it. Float16 embedders return norms that differ from 1 by about 5e-4.
   - Write a vector in the transaction that verifies the record. Remove it when a record is forgotten or superseded.
   - Index existing verified records when an older store opens, like the examples migration.
   - Add a setting, for example `MEMORY_RETRIEVAL=lexical|hybrid`. The selected arm uses vectors only when the shipped ranking finds nothing.
2. Qualifier: Phase 2 selected module names. Add them as weak evidence behind `MEMORY_CLASSIFIER`, only when keywords find no domain.
3. Abstention: Phase 2 found no useful cutoff, so do not add one. Record the vector score of each fallback record in the event history. Phase 4 uses these scores.
4. Tests: cover older stores, retries, forget and supersede, linked worktrees, and project isolation. Run `make test` and `make eval-retrieval`.
5. Add a preset for each built step to the presets in `benchmarks/fixed_rounds.py`, so that `make compare` can run it. Give each preset the same name as its offline arm: `harness-domain+keywords-filenames` for module names, and the selected embedder arm, for example `harness-filenames+minilm-l6-fallback`. The tuning board and the finalists join offline and live results by this exact name.
6. Add the built configuration as an arm to `screen_retrieval.py`. Its results must match the Phase 2 prediction-file arm within 0.01 exact.

Gate: `make test` passes, and the built arm matches the screened arm.

### Result of the build

Commit `014ab61` builds two settings that are off by default.

- `MEMORY_CLASSIFIER=rules-modules` adds module names as weak domain evidence when the keywords find no domain.
- `MEMORY_RETRIEVAL=hybrid` adds the `minilm-l6` fallback to the first lookup of a domain-mode task. The worker embeds the text. The store keeps the vectors in a sqlite-vec table and records each fallback score in `vector_scores`. It needs the `vectors` extra.

`make screen-built` checks the built settings. Both built arms deliver the same records as their screened arms on all 352 queries. With the default settings, `make eval-retrieval` is unchanged. With `hybrid`, the `counter` task, which needs no memory, receives one record at similarity 0.595.

Phase 4 found that this extra record costs tokens live. `MEMORY_VECTOR_GUARD=on` skips the fallback when an informative request word occurs in an active record. The preset `harness-filenames+minilm-l6-guarded` uses it. Its built arm matches its screened arm on all 352 queries.

## Phase 4. Live checks with Codex

Compare three presets, so that each tool has its own measured effect: `learned` (the shipped `domain` mode), `harness-domain+keywords-filenames` (module names), and `harness-filenames+minilm-l6-fallback` (module names and the embedder). Include the `off` preset on the same tasks. The embedder's own offline gain is clear on dev and seed 2027, but its test interval includes zero (+2.6 pts, 95% −0.4 to +5.6).

The earlier live runs had one round of 4 tasks per arm. The shipped `domain` mode passed 4 of 4 on each suite, and memory off passed 1 of 4. Pass rate can therefore show only a loss. The token measure decides the gate.

### Check the deliveries before any live run

This step uses no Codex quota.

1. Send each case of the `print`, `library`, and `dispatch` suites through `Store.start` and `Store.recall` with each preset. Use the records that the suite seeds, as `benchmarks/heldout.py` and `benchmarks/followup.py` do. Record the delivered IDs, the label sources, and `vector_scores`.
2. Compare the deliveries of each preset pair. If two presets deliver the same records on every case, their live comparison measures only Codex variance. Do not run it.
3. If a tool changes no delivery, add live cases that exercise it. Use the fixture types where it helped offline: a paraphrase of a rule, a task that names only its module file, and a task that needs no memory but uses related words. Give each case an independent check. Real-repository tasks from the Phase 5 VibeMemBench subset are another source.
4. Report the delivery differences to the user with the quota request.

### Run the live comparisons

Ask the user for a quota before the first live task. State the task count of each part: the comparisons, the memory-off arm, the readiness check, and the long run.

1. Start the worker. Set `MEMORY_CLASSIFIER` and `MEMORY_RETRIEVAL` from the preset in the hook and MCP environment. The MCP process receives `MEMORY_RETRIEVAL` from the forwarded settings.
2. Run the readiness check with the embedder settings and a fresh output directory: `MEMORY_CLASSIFIER=rules-modules MEMORY_RETRIEVAL=hybrid poetry run python checks/readiness.py runs/readiness-hybrid --mode domain`.
3. Run two rounds of each comparison that the delivery check kept, on each suite.

```sh
make compare BASELINE=learned CANDIDATE=harness-domain+keywords-filenames SUITE=print ROUNDS=2 COMPARE_OUTPUT=runs/live-print-modules
make compare BASELINE=harness-domain+keywords-filenames CANDIDATE=harness-filenames+minilm-l6-fallback SUITE=print ROUNDS=2 COMPARE_OUTPUT=runs/live-print-embedder
```

4. Repeat for `library` and `dispatch`. Combine the reports with `benchmarks/stats.py`. Report accuracy, uncached input per verified success, and repeat searches.
5. Size the remaining rounds from the measured spread. Compute how many rounds give a 95% interval for uncached input per verified success that can exclude a harm of 10%. Ask the user for that quota before more rounds.
6. Run `benchmarks/live_longrun.py` with at least 100 tasks in one store for the leading preset, `harness-filenames+minilm-l6-guarded`. The script generates its own synthetic stream and changes a quarter of the contracts halfway. Ask the user for the task count and the `--max-input-tokens` budget first. Run it only after the direct comparison below. A replay without Codex showed that module names change 32 of 120 first deliveries on this stream and the vector fallback changes none. The run therefore tests module names, the learned policy, and the vector index over many tasks, but not the fallback.
7. Measure abstention live. Use `vector_scores` in the event history to find fallback records on tasks that need no memory. Compare the pass rate, tokens, and time of those tasks with the tasks that received no record. If those records cost an outcome, test a need-memory decision before Phase 5.

8. Extend the live section of `final_report.py`. Read the `benchmarks/stats.py` output and draw each paired difference with its 95% interval, like the policy chart.

### Results so far

- The delivery check found that module names changed no first delivery on `print`, `dispatch`, or `library`. The `transfer` suite adds four cases that exercise the tools.
- The unguarded embedder added a rule to tasks that need no memory. Codex passed all 12 such pairs, but used +5,150 uncached tokens per task (95% +394 to +9,693).
- `MEMORY_VECTOR_GUARD=on` skips the fallback when an informative request word occurs in an active record. The preset `harness-filenames+minilm-l6-guarded` uses it.
- Against module names, the guarded preset passed 47 of 48 tasks, against 44 of 48. Its uncached input per verified success changed by −18.5% (95% −29.2% to −7.5%).
- Against `learned`, the guarded preset passed 48 of 48 tasks, against 45 of 48. Its uncached input per verified success changed by −13.0% (95% −31.0% to +3.1%). The upper bound is below the 10% harm margin, so the gate passes. The interval does not exclude every increase.
- The long run passed 99 of 100 tasks in one store with the guarded preset. It used 12.6 million input tokens, 1.9 million of them uncached. After the contract change, the vector index held one vector for each of the 36 active records and none for the 8 superseded records. The one failure followed a `skip` from the learned first lookup.

The `transfer` suite hides each rule from the shipped ranking by design. Its gains show that a tool works. They do not show how often it helps in real work. Phase 5 measures that on real repositories.

### Direct comparison with the shipped mode

The leading preset has not been compared live with `learned`, the shipped `domain` mode. A chain of two comparisons is not a direct test. Run it before the long run.

```sh
make compare BASELINE=learned CANDIDATE=harness-filenames+minilm-l6-guarded SUITE=transfer ROUNDS=6 COMPARE_OUTPUT=runs/live-transfer-leader
make compare BASELINE=learned CANDIDATE=harness-filenames+minilm-l6-guarded SUITE=library ROUNDS=6 COMPARE_OUTPUT=runs/live-library-leader
```

Then run `make final-report`. `results/live-summary.json` pools the rounds by preset pair.

Gate: the candidate does not lose accuracy, and its uncached input per verified success is not worse with a 95% interval that excludes harm. `benchmarks/stats.py` resamples tasks with all their repeats, so failed attempts keep their cost. The report applies this rule to the interval of the relative change:

- It passes when the upper bound is below +10%, the harm margin. An upper bound below zero also excludes any increase.
- It fails when fewer tasks pass, or when the whole interval is above zero.
- Otherwise it is not decided.

The gate applies to the leading preset against `learned`.

## Phase 5. Freeze and compare with other systems

1. Tag the frozen configuration. Record the commit, the settings, and the model revisions in `results/frozen-config.json`. If the Phase 4 gate holds, the frozen configuration is `harness-filenames+minilm-l6-guarded`: `MEMORY_MODE=domain`, `MEMORY_CLASSIFIER=rules-modules`, `MEMORY_RETRIEVAL=hybrid`, `MEMORY_VECTOR_GUARD=on`, `MEMORY_ADAPTIVE_INITIAL=learned`, and `MEMORY_ADAPTIVE_POLICY=ucb`. Making these settings the default is a change that needs the user's approval.
2. Prepare a larger VibeMemBench subset. Start with 30 targets from different repositories. Use the existing `vibemembench.py prepare` flow.
3. Add arms one at a time. Give every arm the same history text, a 2,048-byte memory budget, one target lookup, and one Codex turn.
   - Frozen configuration
   - Hindsight, with the existing local setup
   - Mem0, self-hosted with a local model
   - Letta or Zep, self-hosted. Ask the user which one first.
   - No memory
   - Full history in context, truncated to the same model input limit
   - A hand-written notes file from the history
4. Report verified fixes, tokens and end-to-end seconds per correct result, memory lookup time, and the one-time memory preparation time and extraction tokens of each external system. Keep extraction tokens separate from Codex tokens.

5. Extend the external section of `final_report.py`. Add a chart of verified fixes per system with a 95% interval, and charts of uncached input and end-to-end seconds per correct result. Keep the table view.

Gate: the user reviews the comparison before any claim leaves the repository.

### Stage A result

Stage A ran 5 arms on 28 of the 30 selected cases: 140 Codex runs. Each arm made one attempt per case. `make stage-a-summary` pools the runs into `results/stage-a-summary.json`. The arms are frozen, frozen with a generated catalog, memory off, generated notes, and full history.

| Arm | Verified (95%) | Tests pass at any cost | Uncached input per fix | End-to-end seconds per fix |
|---|---|---|---|---|
| Frozen | 19/28 (50% to 86%) | 20 | ≥67,399 | 196 |
| Generated notes | 19/28 (50% to 86%) | 19 | ≥60,607 | 184 |
| Memory off | 18/28 (46% to 82%) | 21 | ≥81,375 | 199 |
| Full history | 18/28 (46% to 82%) | 22 | ≥86,355 | 208 |
| Frozen + generated catalog | 16/28 (39% to 75%) | 19 | ≥77,281 | 233 |

A timeout reports no tokens. So each cost is a lower bound.

- Frozen against memory off: 3 cases only off verified, and 4 cases only frozen verified. The pass rate changed by +3.6 points (95% −14.3 to +21.4). Uncached input per fix changed by −19.4% (95% −45.5% to +12.8%), on 26 cases without a timeout.
- Generated notes against memory off: +3.6 points (95% −14.3 to +21.4). The cost changed by −22.7% (95% −47.9% to +9.7%).
- Frozen with the generated catalog against frozen: −10.7 points (95% −32.1 to +10.7). The cost changed by +31.4% (95% −16.5% to +119.4%). The catalog gave 22 of 28 queries a domain scope. Nobody reviewed the catalogs.
- No frozen run delivered a vector record. The VibeMemBench bases have no domain catalog. So the frozen arm tested keyword recall and the policy only.
- No interval excludes zero. Stage A does not show that the frozen configuration is better than memory off on these repositories.

Changes to the protocol during Stage A:

- The scoring now uses the upstream rule: the expected tests match, with no verifier error. The earlier rule also required container exit code 0. That rule left out 3 cases that upstream counts as resolved.
- The containers run without network. The upstream evaluator uses the host network. Two cases need network: `dbt-labs__dbt-redshift-420` and `http-apis__hydrus-556`. They stay out.
- Two cases failed the gold check under parallel load: `bashtage__arch-752` and `mpmath__mpmath-881`. They passed when they ran alone, so their arms ran alone.

Hindsight and Mem0 need a separate approval and setup. Letta and Zep are not in scope.

## Phase 6. Publish the final report

1. Run `make final-report`. Open `runs/report/index.html` in a browser.
2. Check the page in light and dark mode. Check that no label overlaps a mark, that every chart has a table view, and that hover details appear.
3. Check every number in the summary tiles and the candidates table against its source JSON.
4. Copy the page to `results/final-report.html` and add that path to the allowed results in `.gitignore`.
   The page is 532 KB, and the pre-commit hook rejects files above 500 KB. The user chose to keep the page untracked. Run `make final-report` to build `runs/report/index.html` from the tracked results.
5. Report the page path and a five-line summary to the user.

Report rules:

- Keep this section order: Impact of memory, Impact of each tool offline, Status, Decisions so far, Leaderboard, Component evidence (retrieval, qualifiers, indexes, policy), Live run details, Other memory systems, Method and limits.
- In "Impact of each tool, offline", compare each tool with the configuration without it, as the live impact table compares memory with memory off. Pick the configuration with the tool on dev. Show test values, the paired difference with its 95% interval, and a result: better, worse, or no clear difference. Add one tool-against-tool matrix for retrieval and one for qualifiers. List steps without data as pending, with the command that fills them.
- Show each fact in one place. Before you add a chart or table, check that no other section already shows the same numbers.
- Take every pick in "Decisions so far" from the leaderboard or a result file. Never pick by a test value.
- Leave out runs that stopped early, where the arms did not run the same tasks or cases. Name each skipped run in a note.

- Keep the page self-contained. Use no network fonts, scripts, or images.
- Label every simulated number as simulated. Name the source file of each section.
- State the number of tasks or cases next to every live or external result.
- Use one color per entity across all charts. Use at most six series in one chart. Use a table when there are more.
- Give every chart a legend or direct labels, hover details, and a table view.
- Show every comparison of systems or configurations as a table with one row per measure and one column per system. Use these rows when the data exists: memory records returned at task start, initial memory text in characters, follow-up memory searches, total Codex input including cached input, uncached Codex input, tokens and end-to-end seconds per correct result, and tasks passed. The coding, live, and external sections already follow this layout.
- In the offline sections, show a finalists table in the same layout. Each column is the best arm of one family on the dev split, with test values. The first column is the arm without the tool (memory off, or no qualifier), and the correctness rows show changes against it in points. Include the shipped baseline and the true-domain ceiling. Keep the all-arms charts below it.
- Show "not recorded" for a measure that a run did not record. Never estimate it. New live runs record initial memory characters and follow-up searches through `make compare`.

## Phase 7. Combine the notes with the frozen recall

Stage A found no arm that beats memory off. Generated notes matched the frozen configuration at a lower cost. Phase 7 tests whether the two together beat the notes alone.

1. Add the `frozen-notes` arm to `vibemembench.py`. It sends the frozen recall first and then the generated notes. It keeps the 2,048-byte budget and all other frozen settings.
2. Check the deliveries offline before any Codex run. Measure the bytes of each part, the history that both parts repeat, and the notes that the budget cuts. Stop the arm if its context equals the context of an existing arm in most cases.
3. Run `notes`, `frozen`, and `frozen-notes` three times on the 28 usable Stage A cases. The Stage A runs count as the first attempt of `notes` and `frozen`. Run `bashtage__arch-752` and `mpmath__mpmath-881` alone, because their gold checks fail under parallel load.
4. Pool the attempts by case with `stage_a_summary.py`. The intervals resample cases with all their attempts.
5. Gate: `frozen-notes` must have at least as many verified fixes as `notes`. The 95% upper bound of its change in uncached input per verified fix must be below +10%. Otherwise, keep the notes alone as the recommendation for a repository without a reviewed catalog.

The single-match rule from the Codex report sends one record when the policy skips and exactly one verified record matches. In Stage A, the frozen recall skips on 4 cases, with 0, 0, 0, and 2 candidates. So the rule changes no Stage A delivery. Test it on the next internal long run instead.

### Offline check

| Measure | Result |
|---|---|
| `frozen-notes` context differs from `frozen` | 28 of 28 cases |
| `frozen-notes` context differs from `notes` | 24 of 28 cases |
| Cases where the notes name a pull request that the frozen recall does not deliver | 28 of 28 |
| Notes that the 2,048-byte budget cuts | 0 |
| Combined context size | 294 to 1,479 bytes |

The arm can change what Codex receives, so step 3 runs.

### Result

Each arm ran 3 attempts on each of 28 cases: 252 attempts in all. `make phase7-summary` writes `results/phase7-summary.json`.

| Arm | Verified (95%) | Tests pass at any cost | Over budget / timeouts | Uncached input per fix (95%) | End-to-end seconds per fix |
|---|---|---|---|---|---|
| Generated notes | 60/84, 71% (57% to 85%) | 61 | 3 / 5 | ≥60,762 (50,338 to 76,902) | 179 |
| Frozen recall + notes | 56/84, 67% (51% to 81%) | 60 | 7 / 5 | ≥71,414 (56,613 to 96,277) | 191 |
| Frozen | 51/84, 61% (44% to 77%) | 58 | 10 / 8 | ≥75,856 (56,253 to 110,036) | 216 |

| Comparison | Cases better for each arm | Verified fixes (95%) | Uncached input per fix (95%) |
|---|---|---|---|
| Frozen recall + notes against notes | notes 4, combined 2 | −4.8 pts (−15.5 to +4.8) | +19.1% (+0.4% to +46.3%), 24 cases |
| Frozen against notes | notes 8, frozen 3 | −10.7 pts (−22.6 to +1.2) | +17.3% (−8.2% to +52.6%), 23 cases |
| Frozen recall + notes against frozen | frozen 6, combined 7 | +6.0 pts (−7.1 to +19.0) | +0.3% (−23.9% to +29.0%), 23 cases |

Gate: the gate fails. The combined arm verified fewer fixes than the notes alone, and its cost interval is above zero. Keep the notes alone as the recommendation for a repository without a reviewed catalog.

- The frozen recall adds cost and no accuracy when the notes are present. The recalled records take 352 bytes on average, and the combined context is 864 bytes.
- With three attempts, the frozen arm falls behind the notes. Stage A, with one attempt, showed a tie at 19 of 28.
- One attempt is noisy. The outcome changed across the three attempts on 7 notes cases, 5 frozen cases, and 9 combined cases of 28. Compare single-attempt results with this noise in mind.

## Phase 8. Judge which records apply

The guarded arm still fails on 27 of 121 dev queries. A proposal names four kinds of failure:

- A paraphrase gets the wrong record or no record.
- A related task that needs no memory still gets a record.
- A two-domain task misses one domain.
- An unrelated task that needs no memory gets a fallback record.

The proposal says that more thresholds cannot fix these failures, and that a judge of applicability can. Phase 8 tests that claim. The frozen configuration does not change. Each new arm builds on `harness-filenames+minilm-l6-guarded`.

Run the model screens of this phase only when no live run is active. A local model or Laya slows the Docker verifier, and the Phase 7 gold checks already fail under load.

1. Check the proposal against the stored screen results before you write an arm. Count the failures of the guarded arm by query type on dev and test. Measure how often the right record is in the top 3 of minilm-l6, gte-small, and bge-small on dev paraphrases. Compute the upper bound of a perfect verifier and of a perfect selector. Record each number with its source file. Stop the phase if the bounds are below +3 pts on dev.
2. Add a verifier arm to `screen_models.py`. For each record that the guarded arm delivers, the judge answers yes or no: does this rule govern the requested work? The arm drops each record that the judge rejects. Use neutral option labels, because the Laya label test showed a label bias. Test the local model through `--llm-url` and Laya with its yes, no, or abstain question.
3. Add a selector arm. Its candidates are the records of the guarded arm and the top 3 of one embedder. Compare minilm-l6, gte-small, and bge-small as the candidate source. The local model reads the task and the candidates in one prompt. It returns the IDs that apply, at most 2, or "none".
4. Correctness decides. Latency is not a cutoff: report it, and use it only to break a tie in correctness and tokens. A skip rule is optional. It skips the judge call when the harness and the vector agree and the lexical match is strong. Keep a skip rule only if it loses no dev query against the arm that always calls the judge. Report how many queries call the judge and the median lookup time.
5. Tune the prompt, the pool size, and the skip rule on dev only. Leave out the cross-encoder reranker, because Phase 2 found no useful threshold for it.
6. Gate: an arm advances when its paired dev difference against the guarded arm has a 95% interval above zero. Test and seed 2027 must show the same result. The id, named, and alias guardrails of Phase 2 apply.
7. Ask the user before a live comparison. The live check compares the arm with `harness-filenames+minilm-l6-guarded` through `make compare`.

### Step 1 result

`make selector-bounds` writes `results/selector-bounds.json` from the stored screen in `runs/screen/models`. It runs no model. Each number of the proposal agrees with the stored results.

| Measure | Dev (121 queries) | Test (231 queries) |
|---|---|---|
| Guarded arm, exact | 94 (77.7%) | 182 (78.8%) |
| Failures: paraphrase | 15 of 20 | 29 of 37 |
| Failures: related task that needs no memory | 7 of 7 | 12 of 12 |
| Failures: two-domain task | 5 of 9 | 5 of 21 |
| Failures: unrelated task that needs no memory | 0 of 6 | 3 of 12 |
| Perfect verifier | 101 (83.5%, +5.8 pts) | 197 (85.3%, +6.5 pts) |
| Perfect selector, guarded + minilm-l6 top 3 | 107 (88.4%, +10.7 pts) | 212 (91.8%, +13.0 pts) |
| Perfect selector, guarded + gte-small top 3 | 115 (95.0%, +17.4 pts) | 214 (92.6%, +13.9 pts) |
| Perfect selector, guarded + bge-small top 3 | 114 (94.2%, +16.5 pts) | 213 (92.2%, +13.4 pts) |
| Paraphrases with the expected records in the top 3: minilm-l6 / gte-small / bge-small | 45% / 80% / 75% | 54% / 59% / 59% |
| Related no-memory queries where the minilm-l6 top 1 is the delivered record | 6 of 7 | 12 of 12 |

Decision: every bound is above +3 pts, so Phase 8 continues.

- The advantage of gte-small and bge-small as a candidate source is mostly a dev effect. On test, the three top-3 pools hold the expected records about equally often. Do not change the candidate source on dev alone. Start with minilm-l6, which the store already uses.
- On related tasks that need no memory, the vector agrees with the delivered record in 19 of 19 cases. So an agreement rule cannot find these cases, and only a judge can.
- The seed-2027 screen has no per-query cases for the guarded arm. Before step 6, screen the guarded arm on seed 2027, so that its bounds and the arm results can be compared there.

### Step 2 result

`make screen-judges` runs `benchmarks/screen_judges.py`. The verifier needs no embedder, so it is a separate script, not an arm of `screen_models.py`. It reads the stored deliveries of the guarded arm, caches each judgment, and tunes the keep cutoff on dev. `leaderboard.py add` records each arm. The judges are qwen2.5-7b-instruct through llama.cpp and Laya in process.

| Arm | Dev, paired against guarded (95%) | Test, paired against guarded (95%) | Median judge call |
|---|---|---|---|
| LLM, question "needs" | +2.5 pts (+0.0 to +5.8), 3 gained, 0 lost | +3.0 pts (+0.4 to +5.6), 8 gained, 1 lost | 383 ms |
| Laya, question "needs" | +0.0 pts | +1.3 pts (−0.4 to +3.5) | 140 ms |
| LLM, question "governs" | −2.5 pts (−6.6 to +0.8) | −4.3 pts (−7.8 to −1.3) | 259 ms |
| Laya, question "governs" | +0.0 pts | +0.4 pts (+0.0 to +1.3) | 130 ms |

- The first question was "Does this rule govern the requested work?" The LLM scored all 19 wrong related records as certain to apply. In the fixture, a related task renames or annotates the function that the rule governs, so the answer yes is true for that question.
- The second question asks whether the task needs the value or constraint of the rule to do the work right. Claude wrote it after a look at dev examples. The test values of the first question were also visible at that time.
- With the second question, the LLM verifier removes the record on 3 of 7 dev and 5 of 12 test related tasks. On test, the arm now gets all 12 unrelated tasks exact. It loses one two-domain query on test. The id, named, alias, and file queries stay at 100%.
- Laya separates the records only weakly: the median score is 0.42 for wrong related records and 0.49 for expected records.

Gate: the LLM verifier with the second question does not pass, because the lower bound of its dev interval is 0, not above 0. It is the only arm without a dev loss.

Seed-2027 check. `screen_models.py --embedders minilm-l6 --seed 2027` screened the guarded arm into `runs/screen/models-seed2027-guarded`. Its test exact is 79.6%, the same value as the leaderboard. `screen_judges.py --seed 2027 --cutoff 0.9` then applied the LLM verifier with the dev cutoff of the main fixture.

| Seed 2027 | Guarded | LLM verifier | Paired difference (95%) | Gained / lost |
|---|---|---|---|---|
| Dev, 167 queries | 141 | 141 | +0.0 pts (−3.0 to +3.0) | 3 / 3 |
| Test, 191 queries | 152 | 155 | +1.6 pts (−1.6 to +5.2) | 7 / 4 |

The seed-2027 fixture does not show the gain. On related tasks, exact goes from 0 to 3 of 6 on dev and from 0 to 4 of 13 on test. On unrelated tasks, it goes from 9 to 12 of 12 on test. The verifier also removes a needed record from two-domain tasks. There, exact goes from 11 to 8 of 14 on dev and from 17 to 13 of 22 on test. A judge that reads one record at a time cannot see that a task needs two rules. Step 3 gives the judge all candidates in one prompt, so it can keep two records.

### Step 3 result

`screen_judges.py --mode select` runs the selector. Its pool is the records of the guarded arm, then the top k records of minilm-l6. The local model reads the task and the pool, with letters as labels. It returns the letters of the rules that the task needs, at most two, or an empty list. The question uses the wording of the second verifier question.

| Arm, main fixture | Dev exact | Test exact | Related tasks that need no memory, exact |
|---|---|---|---|
| Guarded | 94 of 121 | 182 of 231 | 0 of 7 dev, 0 of 12 test |
| Selector, guarded + top 1 | 65 of 121 | 128 of 231 | 7 of 7 dev, 11 of 12 test |
| Selector, guarded + top 2 | 57 of 121 | 99 of 231 | 3 of 7 dev, 3 of 12 test |
| Selector, guarded + top 3 | 33 of 121 | 70 of 231 | 1 of 7 dev, 3 of 12 test |

The selector does not pass, so it gets no seed-2027 check. It returns no rule for tasks that need one, such as "Check `batch_size()` in `billing.py`". On the main fixture with the top 1, this happens on 33 file, 20 alias, 6 named, and 6 id queries. It also adds a second record to 14 id queries. The sentence about work that only touches the same code makes the model refuse too often. The verifier asks the same question for one record at a time and keeps these records. The median selector call takes 1.0 seconds.

The bounds of step 1 assume a perfect judge, so a small local model gains less. The fixture also overstates paraphrases: each paraphrase shares no word with its record. Check the share of paraphrases in real tasks before you claim a gain for a real repository.

### Sol as the selector

The user approved one dev screen with Sol, the live Codex model, on 2026-11-22. `screen_judges.py --mode select --selector codex --splits dev --pool-sizes 3` asked Sol once for each of the 121 dev queries. Each call is a read-only Codex turn with medium reasoning, an isolated home, and an empty folder. The pool is the records of the guarded arm, then the minilm-l6 top 3. The baseline is the stored guarded arm, before the cover fix.

| Arm | Dev exact | Paired against guarded (95%) | Gained / lost |
|---|---|---|---|
| Guarded | 94 of 121 | | |
| Sol selector | 70 of 121 | −19.8 pts (−29.8 to −9.9) | 9 / 33 |
| Sol first pick only | 93 of 121 | −0.8 pts (−7.4 to +5.0) | 7 / 8 |
| Guarded when Sol keeps one of its records, else Sol first pick | 97 of 121 | +2.5 pts (−2.5 to +8.3) | 7 / 4 |

- Sol fixes some failures of the guarded arm. Paraphrases go from 5 to 8 of 20, and two-domain tasks from 4 to 6 of 9. Related tasks that need no memory go from 0 to 3 of 7.
- Sol often adds a second record. Named queries fall from 22 to 12 of 22, and file queries from 20 to 6 of 20. Alias queries fall from 18 to 10 of 18.
- The two lower rows reuse the cached answers, so they used no more quota. Claude chose them after a look at the dev results, so their values are optimistic.
- Gate: fails. No arm has a dev interval above zero.
- Each call took a median of 4.6 seconds and 4,651 uncached input tokens. The 121 calls used 563,017 uncached input tokens. In the long run, a task used about 19,000 to 25,000 uncached input tokens, so one call per task adds about 20%.
- Decision: do not add a Sol selector. Do not screen test or seed 2027. Perfect domain labels also add nothing on this fixture: the true domains and the keyword labels both reach 76.6% test exact. So Sol as a domain labeler cannot gain here either.

## Phase 9. Generated notes as a harness feature

Phase 7 found that generated notes lead on a repository without a domain catalog. In Phase 7, the benchmark built the notes from pinned pull requests. Phase 9 builds them in the harness from the git history of the repository, and tests two ways to deliver them. Phase 8 stays paused, because no judge arm passed.

1. Add `project-memory notes`. It reads the first-parent git history before `HEAD`. It prefers the latest commits that change a file that the task names, and then fills with the latest commits. It groups the commit titles by top-level folder, newest first, in the Phase 7 format. It keeps whole lines within 2,048 bytes and writes nothing.
2. Add a skill for Codex and Claude, `skills/project-notes/SKILL.md`. It tells the agent to run `project-memory notes` with the task text before it starts and to read the output as reference data.
3. Check the notes offline on the 28 usable Stage A cases. Measure the bytes and the selected commits. Make sure that each commit is older than the base commit, so the notes cannot show the fix.
4. Run four arms three times on the 28 cases, with the isolated solver home:
   - `harness-notes`: the harness runs the generator and sends its output.
   - `skill-notes`: the solver home holds the skill, and the harness sends no memory.
   - `learned-keywords`: the keyword rules with UCB. It sets `MEMORY_CLASSIFIER=rules`, `MEMORY_ADAPTIVE_POLICY=ucb`, `MEMORY_ADAPTIVE_INITIAL=learned`, and lexical retrieval. These settings are not the code defaults.
   - `off`: no memory.
5. Gate: `harness-notes` must have at least as many verified fixes as `learned-keywords`. The 95% upper bound of its change in uncached input per verified fix must be below +10%. If it passes, propose notes as the start context for a repository without a reviewed catalog. Report `skill-notes` against `harness-notes` to decide whether the skill is a usable delivery without the harness.

### Offline check

- The 28 base checkouts are at their pinned base commits. So each commit in the notes is older than the fix.
- No note is empty. The notes have a median of 350 bytes and a maximum of 918 bytes.
- Only 3 of 28 issues name a file that a recent commit changes. For the other 25, the generator takes the 4 latest commits.
- The generator picks a median of 0% of the Phase 7 pull requests, with a mean of 21%. The Phase 7 notes used the pull requests that changed a file of the gold patch. A harness cannot know those files. So Phase 9 tests notes without that knowledge.
- One live Codex turn checked the skill arm. Codex read `skills/project-notes/SKILL.md` from the isolated home, ran `project-memory notes` with the issue text, and continued with the task.

### Result

The run finished on 2026-11-22, in `runs/vibemembench-phase9-*`. Each arm ran 3 attempts on each of the 28 cases. `make phase9-summary` pools all 84 attempts of each arm into `results/phase9-summary.json`. The intervals resample cases with all their attempts.

| Arm | Verified | Tests pass at any cost | Over budget | Uncached input per fix (95%) |
|---|---|---|---|---|
| `learned-keywords` | 61/84 (72.6%) | 63 | 3 | 53,004 (42,733 to 68,827) |
| `harness-notes` | 60/84 (71.4%) | 64 | 6 | 61,679 (47,653 to 84,500) |
| `off` | 58/84 (69.0%) | 60 | 3 | 56,738 (45,398 to 74,418) |
| `skill-notes` | 55/84 (65.5%) | 61 | 7 | 63,792 (48,612 to 88,021) |

| Candidate against baseline | Cases better: baseline, candidate | Verified fixes (95%) | Uncached input per fix (95%) |
|---|---|---|---|
| `harness-notes` against `learned-keywords` | 3, 3 | −1.2 pts (−10.7 to +7.1) | +13.5% (−6.4% to +39.6%) |
| `harness-notes` against `off` | 3, 6 | +2.4 pts (−6.0 to +10.7) | +8.5% (−12.3% to +36.2%) |
| `skill-notes` against `harness-notes` | 7, 2 | −6.0 pts (−13.1 to +1.2) | −2.7% (−14.5% to +10.1%) |
| `learned-keywords` against `off` | 4, 6 | +3.6 pts (−4.8 to +11.9) | −8.1% (−21.2% to +6.3%) |

Gate: fails. `harness-notes` has 60 verified fixes, and `learned-keywords` has 61. The upper bound of its cost change is +39.6%, above the +10% limit. So `learned-keywords` stays the start context, and no default changes.

- The notes pass the tests on 64 attempts, the most of any arm. But 6 of these attempts exceed the token budget, against 3 for `learned-keywords`. The notes from the harness do not know the files of the fix, so they add reading without a gain.
- `skill-notes` is not a usable delivery without the harness. It verifies 5 fixes fewer than `harness-notes`, and the solver must run a command before it starts.
- No interval against `off` excludes zero. Memory of any kind does not change the verified fixes on these 28 cases by a measurable amount.

## Phase 10. Measure the git-notes-memory package

The notes generator is now a separate package, [git-notes-memory](https://github.com/okostiuk1992/git-notes-memory). The package is only this memory system: the notes, and a `project-notes` skill that delivers them. Phase 10 measures the package against the Phase 9 notes, against no memory, and against other memory systems. Start it after the Phase 9 gate.

Version 0.3.0 of the package differs from `project-memory notes` in three ways:

- Files at the top of the repository, such as `README.md` and `Makefile`, share one `(root)` area. Before, each of these files was an area, so one commit showed on many lines. On the package repository, the notes fell from 1,672 to 900 bytes and from 22 to 12 commit mentions, with the same 4 commits. On this repository, they fell from 898 to 780 bytes.
- A path in the task keeps its leading dot. Before, `.github/workflows/ci.yml` became `github/workflows/ci.yml` and matched no commit.
- The skill runs its own script, `python3 <skill folder>/scripts/notes.py`. It does not need a command on `PATH`. The script needs Python 3.11 or later.

Steps:

1. Get the script from tag `v0.3.0` of the package. Record the commit of the package in each report. Do not copy the script into this repository.
2. Check the notes offline on the 28 usable Stage A cases. Run `project-memory notes` and the package script with `--json` and the issue text. For each case, compare the bytes, the lines, the commit mentions, and the selected commits. Count the cases where the two outputs differ.
3. Gate for the live run: the outputs must differ on at least 10 of the 28 cases. With fewer cases, a live run cannot show a difference. Then report the offline result, and skip steps 4 and 5.
4. Run these arms three times on the 28 cases, with the isolated solver home and the Phase 9 budget:
   - `package-notes`: the harness runs the package script and sends its output.
   - `package-skill`: install the skill with `CODEX_HOME=<isolated home> git-notes-memory install --global --agent codex --skill project-notes`. The harness sends no memory.
   - Reuse the Phase 9 attempts of `harness-notes`, `skill-notes`, `learned-keywords`, and `off` when the model, the budget, and the solver home are the same. Otherwise, run them again.
5. Optional arm `package-notes-8`: the package script with `--limit 8`. The new `(root)` area makes the notes shorter, so 8 commits can fit within 2,048 bytes. Run it only if step 2 shows that 8 commits fit on most cases.
6. Add the Hindsight arm of Phase 5 on the same 28 cases. It needs the separate approval of Phase 5. Report the extraction tokens of Hindsight apart from the Codex tokens.
7. Gate: `package-notes` must have at least as many verified fixes as `harness-notes`. The 95% upper bound of its change in uncached input per verified fix must be below +10%. Report each package arm against `off` with a 95% interval. The package README can claim that the notes help only when the interval against `off` excludes zero.
8. Write the summary to `results/phase10-summary.json`. Copy it to the `results/` folder of the package, and update the Results section of the package README.

### Offline check

`make package-notes PACKAGE=<checkout>` ran on 2026-11-22 with tag `v0.3.0`, commit `e0041c6`. The checkout is outside this repository. The result is in `results/phase10-offline.json`.

| Measure, over 28 cases | `project-memory notes` | Package, 4 commits | Package, 8 commits |
|---|---|---|---|
| Median bytes (maximum) | 350 (918) | 339 (914) | 706 (1,669) |
| Lines in all cases | 103 | 91 | 104 |
| Commit mentions in all cases | 209 | 203 | 404 |

- The text differs on 17 of 28 cases. So the gate of step 3 passes, because it needs 10.
- The selected commits are the same on all 28 cases. The package changes only the areas. On 9 cases, it joins the lines of top-level files into one `(root)` line. On the other 8, it gives one line the name `(root)` in place of a file name.
- Thus `package-notes` sends the same commits as `harness-notes`, in 5% fewer bytes over all cases. A live run of `package-notes` can show only the effect of the layout.
- With 8 commits, all lines fit within 2,048 bytes on all 28 cases. So `package-notes-8` can run. It is the only package arm that sends different commits.
- The user approved two live arms on 2026-11-22: `package-skill` and `package-notes-8`. The user did not approve `package-notes`, because it sends the same commits as `harness-notes`. The other arms reuse the Phase 9 attempts.
- One live Codex turn checked `package-skill`. Codex read the `SKILL.md` of the package from the isolated home and ran its `scripts/notes.py` with the issue text. Then it continued with the task.

### Live run

The run starts after the no-skip long run of item 7 in "Current leaders and next steps". It writes `runs/vibemembench-phase10-*`, with 3 attempts of each arm on the 28 cases. `--package` names a clean checkout of tag `v0.3.0`, and each report records its commit. The benchmark installs the skill with the installer of the package into a staging Codex home. It then copies the skill folder into each solver home. `make phase10-summary` pools the Phase 10 attempts with the Phase 9 attempts.

Gate: `package-notes-8` must have at least as many verified fixes as `harness-notes`. The 95% upper bound of its change in uncached input per verified fix must be below +10%. Report `package-skill` against `skill-notes`, and each package arm against `off`.

### Result

The run finished on 2026-11-22, in `runs/vibemembench-phase10-*`. It used tag `v0.3.0` of the package, commit `e0041c6`, and an isolated solver home. Each package arm ran 3 attempts on each of the 28 cases. `make phase10-summary` pools these attempts with the Phase 9 attempts into `results/phase10-summary.json`. The intervals resample cases with all their attempts.

| Arm | Verified | Tests pass at any cost | Over budget | Uncached input per fix (95%) |
|---|---|---|---|---|
| `learned-keywords` | 61/84 (72.6%) | 63 | 3 | 53,004 (42,833 to 68,804) |
| `harness-notes` | 60/84 (71.4%) | 64 | 6 | 61,679 (47,756 to 84,010) |
| `package-notes-8` | 59/84 (70.2%) | 62 | 3 | 56,413 (44,877 to 73,358) |
| `off` | 58/84 (69.0%) | 60 | 3 | 56,738 (45,403 to 74,379) |
| `skill-notes` | 55/84 (65.5%) | 61 | 7 | 63,792 (48,643 to 88,414) |
| `package-skill` | 54/84 (64.3%) | 58 | 10 | 67,950 (51,160 to 95,667) |

| Candidate against baseline | Cases better: baseline, candidate | Verified fixes (95%) | Uncached input per fix (95%) |
|---|---|---|---|
| `package-notes-8` against `harness-notes` | 6, 4 | −1.2 pts (−10.7 to +9.5) | −4.5% (−25.3% to +20.5%) |
| `package-skill` against `skill-notes` | 4, 5 | −1.2 pts (−10.7 to +7.1) | +15.3% (−7.2% to +48.5%) |
| `package-notes-8` against `off` | 3, 3 | +1.2 pts (−4.8 to +8.3) | +0.3% (−12.9% to +16.0%) |
| `package-skill` against `off` | 7, 4 | −4.8 pts (−13.1 to +3.6) | +23.1% (+2.3% to +51.3%) |
| `package-notes-8` against `learned-keywords` | 4, 2 | −2.4 pts (−8.3 to +3.6) | +8.3% (−7.6% to +25.9%) |

Gate: fails. `package-notes-8` has 59 verified fixes, and `harness-notes` has 60. The upper bound of its cost change is +20.5%, above the +10% limit. So the package does not replace the notes of the harness, and no default changes.

- `package-notes-8` exceeds the token budget on 3 attempts, against 6 for `harness-notes`. Its cost per fix is 4.5% lower, but the interval is wide. The 8 commits change the result on 10 cases in both directions, with no clear pattern. For example, `bashtage__arch-752` goes from 0 to 2 fixes, and `sdv-dev__rdt-875` goes from 3 to 1.
- `package-skill` is the weakest arm. It exceeds the token budget on 10 attempts. Its cost against `off` rises by 23.1%, and this interval excludes zero. A skill that the solver must start costs tokens and adds no fixes.
- No interval of verified fixes against `off` excludes zero. So the package README cannot claim that the notes help.
- The keyword rules with UCB, `learned-keywords`, keep the most verified fixes at the lowest cost per fix. They stay the start context of a repository without a catalog.

## Current leaders and next steps

The best configuration depends on the setting.

| Setting | Leader | Evidence |
|---|---|---|
| A project with a domain catalog and verified rules that recur | `harness-filenames+minilm-l6-guarded` | Offline exact: 77.7% dev, 78.8% test, 79.6% seed-2027 test. Live against `learned`: 48 of 48 against 45 of 48, and −13.0% uncached input per verified success (95% −31.0% to +3.1%). |
| A repository without a domain catalog | The keyword rules with UCB, `learned-keywords` | Phase 9: 61 of 84 attempts verified, at the lowest uncached input per fix. Notes from the git history verified 60 of 84 at +13.5% cost. The Phase 7 notes verified 60 of 84, but they used the files of the fix, which a harness cannot know. |

Do these steps in order. Each step keeps the gates of its phase and the stop-and-ask rules.

1. Phase 8 has no arm that passes yet. The verifier with the second question gains on the main fixture, but seed 2027 does not show the gain. The first selector refuses too many needed records. Rank the next arms by correctness first. Latency is not a cutoff.
2. Done. The store embeds the query only when the vector search can run. That is the first lookup of a domain-mode task when the shipped ranking finds nothing. The guard must also allow the fallback. A read-only check before the write transaction decides this. On the 352 fixture queries, the built guarded arm made 57 query embeddings instead of 352. Its median lookup fell from 6.95 ms to 0.85 ms. `make screen-built` shows the same deliveries as the screen for all 352 queries.
3. Done. The traces of the 252 Phase 7 attempts show no single cause for the extra tokens of the frozen arm.
   - The median attempt uses about the same uncached input: 44,156 tokens for frozen and 43,535 for the notes. Both run a median of 22 commands of the same kinds.
   - Frozen uses more on 15 of 27 cases, by a median of 7,811 tokens. The over-budget attempts are 10 of 76 for frozen and 3 of 79 for the notes (Fisher two-sided p = 0.044). Five of the 10 come from two expensive cases: `hdmf-dev__hdmf-839` and `bashtage__arch-752`. Three cases exceed the budget in both arms.
   - A frozen record names the changed files of its pull request, about 6.6 files per attempt. Codex opens or searches 2.8 of them. The token use does not rise with that count. The notes group the same pull requests by area and name fewer files.
   - Every attempt of every arm reads the global Codex instructions in `~/.codex/AGENTS.md` and the ASD-STE100 skill that they name. Codex reads `AGENTS.md` about 3.4 times per attempt. These reads add about 11,700 tokens, about a quarter of the median uncached input. `codex.run` passes `--ignore-user-config`, but Codex still loads the global `AGENTS.md`.
4. Done. Phase 9 failed its gate. Notes from the git history verified 60 of 84 attempts, and `learned-keywords` verified 61 of 84. The upper bound of the cost change is +39.6%. `learned-keywords` stays the start context of a repository without a catalog. Phase 7 found a gain only for notes that knew the files of the fix. Phase 10 measured the git-notes-memory package. Its offline check passed: the text differs on 17 of 28 cases, but the commits are the same on all 28. Phase 10 then failed its gate. The package notes with 8 commits verified 59 of 84 attempts, against 60 for the harness notes. The upper bound of their cost change is +20.5%. The package skill verified 54 of 84 and costs 23.1% more per fix than no memory (95% +2.3% to +51.3%). Branch `docs/phase10-results` of the package repository completes step 8 of Phase 10. Pull request okostiuk1992/git-notes-memory#1 holds it.
5. Done. The two-domain screen found no cheap gain. The guarded arm fails 5 of 9 dev and 5 of 21 test two-domain queries, in two ways.
   - In 4 of the 10 failures, the task names a child domain and its parent, such as Subscriptions and Billing. The labeler keeps only the child. A screen rule that keeps the parent changed the labels on 4 queries for seed 2026 and on 3 for seed 2027, but no delivery. The store treats the parent scope as a cover of its children, so it delivers the top record of the child again. A fix needs a change to the cover rule in `Store` for at most 2 dev and 2 test queries.
   - Fixed on 2026-11-22. `rule_labels` keeps a parent when the task names it in words outside the alias of the child. In `Store`, a record of one named domain no longer covers its named parent or child. So each named domain gets its own record.
   - On seed 2026, the built guarded arm gains 2 dev and 2 test queries, with no loss and no extra record. On seed 2027, it gains 3 dev queries, with no change on test. `make eval-retrieval` gives the same deliveries.
   - In 6 of the 10 failures, the labeler finds both domains, but cover picks a wrong record in one domain. The topic of the other domain matches it better. The task joins each topic to its domain in the fixture template "X for Domain". A rule that reads that template would fit the fixture, not real tasks, so the screen does not build it.
6. Done in code, with the user's approval. `codex.isolated_home()` gives each VibeMemBench solver a private `CODEX_HOME`. It holds only a link to the user's `auth.json`, so the solver loads no global `AGENTS.md`, skills, memories, or rules. If Codex refreshes the sign-in, the new file goes back to the user's home. Each report records `solver_home: isolated`. Earlier runs used the user's home, so do not pool them with later runs. `make compare` still uses the user's home. One live run on 2026-11-22 checked it. Codex signed in through the isolated home, wrote the requested file, and ran no command that read `~/.codex`. `isolated_home()` then removed the isolated folder. The user's `auth.json` kept its mode 0600 and its time stamp.
7. Done. The single-match rule fires on none of the 23 first lookups that chose skip in the 100-task run, so it is not built. The replay rebuilt the store as each task saw it, with the rule before the contract change at task 50.
   - On 8 skips, the shipped ranking found candidates. The expected record was first in all 8. `t0038` had 8 candidates, and record 3 was first.
   - On 15 skips, the ranking found no candidate. All 15 were tasks that need no memory.
   - Proposal: the learned first lookup does not skip when the shipped ranking finds a candidate, and sends the first record instead. In this replay, it fixes `t0038`, adds one record to 7 tasks that passed, and changes no task that needs no memory. The user approved one long run after Phase 9. `MEMORY_INITIAL_SKIP=empty` adds the rule, and the default `learned` keeps the old behavior. The run repeats the guarded long run: seed 0, 100 tasks, the guarded settings, and `--max-input-tokens 15000000`. Only the rule changes. Since that run, the store embeds a query only when the vector search can run, which changes no delivery. Compare the passed tasks, uncached input per passed task, and the deliveries of the 8 tasks with a skip and a candidate.
   - Result, in `runs/longrun-guarded-noskip`: the run finished on 2026-11-22 with the same 100 tasks, model, and Codex version.
   - Passed tasks: 100 of 100, against 99 of 100. `t0038` now passes, because it gets record 3 first.
   - The 8 tasks with a skip and a candidate get the expected record first. All 8 pass. Their recall calls after the start fall from 9 to 0. In all tasks, these calls fall from 13 to 4.
   - The 15 tasks that need no memory still skip, and all pass.
   - Uncached input per passed task rises from 19,058 to 25,355: +33% (95% +19% to +48%, resampled by task). The rule does not cause this rise. On the 58 tasks with the same first delivery, the uncached input rises by 40%. The total input falls by 2.7%, but the cached share falls from 85% to 79%. So the cache of the model provider explains the rise, and two runs at different times cannot measure the cost of the rule.
   - Decision: the user approved `empty` as the default of `MEMORY_INITIAL_SKIP` on 2026-11-22. `learned` keeps the old rule. The VibeMemBench arms `learned-keywords` and `frozen` keep `learned`, because Phase 10 reuses their Phase 9 attempts. A long-run report now records `empty` when the setting is unset. `make eval-retrieval` gives the same deliveries with both values, because it does not use the learned first lookup.
   - Refreeze: on 2026-11-24 the user approved `empty` for the frozen configuration. The tag is `frozen/guarded-2026-11-24`. The `frozen` arms now use `empty`. The `learned-keywords` arm keeps `learned`. The tag `frozen/guarded-2026-11-21` stays for the earlier reports. See `results/finalist-screens.md`.
   - Refreeze: on 2026-11-27 the user approved the source delivery and the amendment link of MemConstruct `3f00440` for the frozen configuration. The tag is `frozen/guarded-sources-2026-11-27`. Records without a source deliver the same records as before. The tag `frozen/guarded-2026-11-24` stays for T1, T2, E1, and E2. See `results/finalist-screens.md`.
   - Refreeze: on 2026-11-28 the user approved one record for the first lookup of MemConstruct `68777c4`. The tag is `frozen/guarded-depth1-2026-11-28`. `MEMORY_ADAPTIVE_INITIAL` is `fixed`, and follow-up searches keep UCB. The sde-bench deliveries do not change. T1 deliveries change on 12 of 28 cases. The tag `frozen/guarded-sources-2026-11-27` stays for C1, C2, and G1. See `results/finalist-screens.md`.
8. Done. The defaults now match the settings of every live run. The user approved this change on 2026-11-22.
   - `MEMORY_CLASSIFIER` is `rules`, not `laya`. `MEMORY_ADAPTIVE_INITIAL` is `learned`, not `fixed`. `MEMORY_ADAPTIVE_POLICY` is `ucb`, not `greedy`.
   - `MEMORY_RETRIEVAL` stays `lexical`, and `MEMORY_VECTOR_GUARD` stays `off`. The live gains of the guarded hybrid come from synthetic suites. These suites hide each rule from the shipped ranking, and their module names match the domain IDs.
   - `make eval-retrieval`, the retrieval screen, the built screen, and `benchmarks/history.py` give the same output with the old and the new defaults. The variants of `benchmarks/longrun.py` now set the policy and the first lookup, so the simulation also gives the same output.
   - A long-run report records the new defaults when the settings are unset.
9. Done offline. Notes from guessed fix files do not need a live run now.
   - A prototype guesses the files of the fix from the issue text. It matches module paths and definitions of the named identifiers, and rare names in the file text. It runs no model.
   - On the 28 Stage A cases, a file of the fix is in its top 3 on 22 cases. These cases also tuned the prototype. On 22 held-out cases of the same repositories, the rate is 15 of 22. The rule of the notes, a file that the issue names, finds a fix file on 3 of 28 and 1 of 22.
   - With 8 commits, notes from the guessed files share 45 of the 112 pull requests of the Phase 7 notes. The harness notes with 8 commits share 31.
   - The Phase 7 notes used these pull requests and verified 60 of 84 attempts. The harness notes also verified 60, and `off` verified 58. Thus even the history of the fix files shows no gain against no memory. A live run of the guessed notes is not likely to show a larger gain, so it does not meet the ground rule for a live run.
   - The prototype stays out of Git.
10. Built behind a setting, off by default. `MEMORY_LEARNED_WORDING=on` teaches a record the wording of a verified task that found it. It targets the main failure of the guarded arm. On the screen, only 5 of 20 dev paraphrases and 8 of 37 test paraphrases get the right record.
   - The rule reads only the events and the outcomes. After a task passes, its first query teaches its informative words to one record. That record is the first new record of a follow-up search, or the single record of the vector fallback. Events after the verdict do not count.
   - `make learned-wording` runs the rule in task order on the screen fixture. It is a simulation. When the first lookup misses, a simulated agent searches again with the topic and the domain name. The check fixes the first lookup at one record, because the policy also learns from the simulated verdicts.
   - Guarded arm, a paraphrase that returns, right record first: seed 2026 dev 5 to 14 of 20, test 8 to 28 of 37. Seed 2027 dev 5 to 17 of 23, test 9 to 23 of 28. The other paraphrase of the topic: seed 2026 dev 7 to 5 of 20, test 10 to 13 of 37. Seed 2027 dev 4 to 6 of 23, test 7 to 12 of 28. No other query type changes.
   - Lexical arm: the same gains, but 3 of 12 test tasks that need no memory now get a record on both seeds.
   - Keep the default off. The gain needs wording that returns, and no live run measured the rule. A live run needs tasks that repeat a wording, so the templated long run cannot show the rule.
11. Done. A long simulation tested whether the learned policy helps before a team shares it. `benchmarks/longrun.py` ran 1,200 tasks per store on 5 seeds, with windows of 100 tasks. The baseline is `domain-greedy`: the greedy rule with the fixed first lookup. These results are a simulation. The agent model assumes that a missing rule lowers the pass rate from 0.97 to 0.45.
   - `domain-greedy-learned` passed 95.3% of tasks, +7.1 pts against the baseline (95% over seeds +6.7 to +7.5). It improved by +6.2 pts from the first window to the last (+5.0 to +7.2), and it settled after about 200 tasks. At the end, it chose 3 records on 341 of 500 first lookups.
   - `domain-ucb-learned`, the new default, passed 93.9%, +5.7 pts against the baseline (+5.0 to +6.3). It kept its exploration, so it improved by only +1.4 pts over time (−0.8 to +3.6). Against `domain-greedy-learned`, it passed 1.4 pts fewer tasks (95% 1.0 to 1.8).
   - `domain-ucb` with the fixed first lookup passed 0.3 pts fewer tasks than the baseline. So UCB alone adds nothing, and the gain comes from the learned depth of the first lookup.
   - With 5,150 uncached tokens per record, the live cost of one unneeded record, the policies still chose 3 records. The learned greedy arm then used 36,219 uncached tokens per success, against 33,805 for the baseline. The policy ranks success first, so it never trades a pass for tokens.
   - Conclusion: the policy learns in about 200 tasks in one store. A team of five can share that horizon, but the policy learns only one fact: deliver more records. A fixed first lookup of 3 records can test that fact without a shared policy. No variant runs that lookup yet.
   - The default stays `ucb` until a live comparison exists. Every live comparison used `ucb`, and this result comes from a simulation.
12. Done. `MEMORY_ADAPTIVE_INITIAL=three` returns up to three records on the first lookup, with no policy choice. The simulation variant `domain-greedy-three` tests it with the same 1,200 tasks, 5 seeds, and assumptions as item 11. These results are a simulation.
   - `three` passed 96.8% of tasks from the first window on. It passed 1.5 pts more than `domain-greedy-learned` (95% over seeds 1.1 to 1.9), and 2.9 pts more than `domain-ucb-learned` (2.5 to 3.4).
   - At 700 uncached tokens per record, `three` used 26,530 uncached tokens per success, against 26,878 for `domain-greedy-learned`. At 5,150 tokens per record, it used 36,619, against 36,219 for the learned arm and 33,805 for one record.
   - The other variants gave the same results as in item 11 with the changed code.
   - Conclusion: under these assumptions, a fixed rule does what the learned policy learns, without a learning period. So a team does not need to share the policy. The shared records carry the value.
   - The default stays `learned`. The gain of three records depends on the assumption that a missing rule costs more than two extra records. A live comparison of `three` and `learned` must confirm it, with the arms at the same time.
13. Done. The user approved one live comparison of `learned` and `learned-three` on 2026-11-22. `learned-three` is the `learned` preset with `MEMORY_ADAPTIVE_INITIAL=three`.
   - `make live-deliveries` first showed that `three` changes the first delivery of 2 of 4 `print` tasks, 1 of 4 `dispatch` tasks, and 1 of 4 `library` tasks. It changes no `transfer` task, so the run left that suite out. In each changed task, `three` adds records after the same first records.
   - `make compare` ran 4 rounds of each of the three suites: 48 paired trials per arm, in alternate order. The run took 31 minutes. `results/live-summary.json` pools it.
   - Both arms passed 48 of 48 trials. Uncached input per verified success changed by +7.1% (95% −8.6% to +27.3%), from 22,447 to 24,040.
   - Gate: not decided. The arm loses no task, but the cost interval includes harm above +10%.
   - On the 4 tasks with extra records, the uncached input changed by −1.7%. On the 8 tasks with the same deliveries in both arms, it changed by +12.7%. So the noise between runs is larger than the effect of the extra records.
   - The extra records rescued no task. In the two `handoff` tasks, the required record was not in the first three, and both arms found it with one follow-up search. In the two `print` tasks, the first record was already the required record.
   - Conclusion: these suites cannot test the assumption of the simulation, because no task misses a rule that the next two records hold. The default stays `learned`, and a team does not need a shared policy.

## Kickoff prompt

Paste this into Claude Code at the repository root:

> Read `docs/claude-code-plan.md` and follow it from Phase 0. Obey every stop-and-ask rule. At the end of each phase, run `make final-report`, then report the gate result, the commands that you ran, and the numbers that support each decision. Do not start Phase 4 or Phase 5 without my approval. The final deliverable is the HTML report from Phase 6.
