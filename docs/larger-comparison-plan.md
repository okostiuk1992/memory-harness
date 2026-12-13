# Plan: larger comparisons of project memory and Hindsight

## Goal

Repeat the two comparisons with Hindsight on more tasks, more attempts, and wider limits.
Get intervals narrow enough to show which system, if any, is better on each metric.

## Why the current results are not enough

| Run | Tasks | Attempts | Result | 95% interval |
|---|---|---|---|---|
| VibeMemBench, guarded against Hindsight | 28 | 1 | +7 points verified for guarded | −11 to +25 points |
| VibeMemBench, same run | 24 with cost | 1 | −25% uncached input per fix for guarded | −51% to +9% |
| sde-bench pilot | 6, Hindsight on 3 | 1 | All arms solved all tasks | No interval |

Every interval includes zero. In the VibeMemBench run, only one arm solved 6 of the 28 tasks. In each of the 6, the other arm hit a token or time limit, and no test failed.
So the current limits mix two questions: can the agent solve the task, and can it solve the task inside the budget.

## Changes since the run of 23 November 2026

- The frozen configuration changed on 2026-11-24. It now records `MEMORY_INITIAL_SKIP=empty`, and its tag is `frozen/guarded-2026-11-24`. See `results/finalist-screens.md`.
- The VibeMemBench run of 23 November 2026 and the sde-bench pilot used the tag `frozen/guarded-2026-11-21`. Each of their reports names its tag.
- An offline replay of the `frozen` recall on the 28 Stage A cases gives different records on 5 cases with the new tag. The cases are `cs-si__eodag-1717`, `elastic__curator-1437`, `hdmf-dev__hdmf-839`, `pyccel__pyccel-2019`, and `xgcm__xgcm-558`. The replay with the old rule gives the recorded deliveries of 23 November on these 5 cases.
- So the earlier `frozen` attempt cannot count as attempt 1 of the current `frozen` arm.
- The sde-bench `project-memory` arm reads the frozen settings, so it also uses the new tag. The offline screen of `benchmarks/sdebench_retrieval.py` ran again with the new tag on 2026-11-24. On all 61 tasks, its deliveries equal those of screen 2 of `results/finalist-screens.md`, with 2,048 bytes and with 8,192 bytes: 58 hits and 39 decisions delivered. So the new tag changes no sde-bench delivery. The output is in `runs/sdebench/screen2-empty`.
- Since MemConstruct commit `20574cd`, `MEMORY_SUBMIT_REMINDER` and `MEMORY_AGENT_VERDICTS` are `on` by default. Each install profile also writes both settings.
- With these settings, the stop hook asks the agent once per task to submit what a test proved. It also asks for a proposed verdict. The MCP server adds the `propose_verdict` tool.
- Only the stop hook and the MCP server read these settings. The `Store` methods do not read them.
- The current comparison arms do not use them. Both benchmarks call the store directly, and the solver runs Codex without project hooks or the MCP server.
- So these settings change no delivery and no solver prompt of these comparisons. They change only what an agent writes to memory, and Hindsight has no such step here.
- If an arm runs project hooks or the MCP server, set `MEMORY_SUBMIT_REMINDER=off` and `MEMORY_AGENT_VERDICTS=off` in its environment. Otherwise, the stop hook keeps the agent working once more, and the agent sees one more tool. Measure these features in a separate experiment.
- Two long runs on different days differed by 33% in uncached input, because the cache of the model provider changed. Compare the cost of two arms only between attempts that ran in the same session.
- Screen 2 of `results/finalist-screens.md` ran the budget question of B3 offline on all 61 sde-bench tasks. A budget of 8,192 bytes sent the same single record as 2,048 bytes.

## Questions and primary metrics

Fix these before the first run. Do not add metrics after you see the results.

| Question | Primary metric | Test |
|---|---|---|
| Does one memory system solve more tasks? | Verified share under the official limits | Paired by task. Bootstrap clustered by task. McNemar test on the first attempts. |
| Does one memory system make fixes cheaper? | Uncached input tokens per verified fix | Geometric mean of the paired ratio. Bootstrap clustered by task. |
| Does one memory system prevent wrong fixes? | sde-bench corrections per task | Paired mean difference. Bootstrap clustered by task. |
| Do the limits cause the difference? | Verified share with wider limits | The same paired test as the first question. |

Secondary metrics: seconds per fix, memory bytes per lookup, and the share of lookups that delivered the decision.

Decision rule: on 2026-11-24 the user ranked accuracy above cost. If the verified share and the cost per fix point to different arms, the verified share decides.
Report the cost result with its interval in each case.

## Sample sizes

The estimates use the VibeMemBench run of 23 November 2026, with 80% power at a 5% significance level.

- 21% of tasks gave different results for the two arms.
- The paired log ratio of uncached input had a standard deviation of 0.52 on 24 tasks.

| Difference to detect | Paired task attempts needed |
|---|---|
| 15 points of verified share | 75 |
| 10 points of verified share | 168 |
| 5 points of verified share | 672 |
| 25% uncached input per fix | 26 |
| 20% uncached input per fix | 43 |
| 10% uncached input per fix | 191 |

The attempts of one task share the same difficulty, so their results move together. More tasks give more information than more attempts of the same tasks.
Use at least 3 attempts for each task, and add tasks before you add attempts.

## Part A. VibeMemBench

### A1. Repeat with the official limits

- Cases: the 28 Stage A cases.
- Arms: `frozen` (the frozen recall of the guarded profile, without agent hooks or the submit reminder), `hindsight`, and `off`.
- Attempts: 1 to 3 for each arm, all new. Run the three arms of one attempt in the same session.
- The run of 23 November 2026 does not count as an attempt. Its `frozen` arm used the earlier tag, and its date differs from the dates of the new attempts. Report it apart, with its tag and its date.
- Before the run, check whether a new `hindsight` attempt extracts the history again. If it does, name the API cost first.
- Limits: 240 seconds and 80,000 uncached input tokens, as before.
- Codex runs: 28 × 3 × 3 = 252.

### A2. Wider limits

- Cases and arms: as in A1. Attempt 1 only.
- Limits: 600 seconds and 200,000 uncached input tokens.
- Codex runs: 28 × 3 = 84.
- Code change: add `--solver-seconds` and `--uncached-limit` options to `benchmarks/vibemembench.py`. Write both values into the report, and keep the current values as the defaults.

### A3. More cases (optional)

- The pinned dataset has 56 Python cases in 39 repositories. Stage A used one case for each repository.
- Prepare the other 26 Python cases. Pull their Docker images. Check that each gold patch passes.
- Run A1 on the new cases: 26 × 9 = 234 Codex runs.
- Report the new cases apart from the Stage A cases, because several share a repository with a Stage A case.

## Part B. sde-bench

### B1. All tasks, the three arms that need no extraction model

- Tasks: all 61. Report the Git-history tasks and the conversation tasks apart.
- Arms: `vanilla`, `project-memory`, and `bm25`.
- Attempts: 1 to 3. Run the three arms of one attempt in the same session.
- The `project-memory` arm reads the frozen settings, so it uses the tag `frozen/guarded-2026-11-24`. The pilot used the earlier tag and does not count as an attempt.
- Codex runs: 61 × 3 × 3 = 549.
- Runner limits: 900 seconds for each agent turn and at most 5 corrections, as the runner ships them.

### B2. Hindsight

- Ingest each task corpus once. Run attempts 2 and 3 with `--skip-ingestion`, so that Hindsight extracts each corpus only once.
- Codex runs: 61 × 3 = 183.
- Extraction cost for each task, measured in the pilot: about 1.14 million input tokens, about 930,000 of them cached, and about 143,000 output tokens.

| Extraction model | Input tokens, 61 tasks | Output tokens, 61 tasks |
|---|---|---|
| `gpt-6.2-sol`, as in the pilot | about 70 million, 57 million cached | about 8.7 million |
| A smaller API model | the same token counts at a lower price | the same token counts at a lower price |

Run a smaller extraction model only as a separately labeled arm. The pilot used `gpt-6.2-sol`.

### B3. More memory for each lookup

BM25 sent about 17 KB for each task and needed the fewest corrections in the pilot. The offline screen of 2026-11-24 changes this step:

- A larger budget alone cannot help `project-memory`. With 8,192 bytes, it sent the same single record on all 61 tasks.
- Up to three records in the first lookup delivered the decision on 42 tasks, against 39 for one record. BM25 delivered it on 59.
- Most of the difference from BM25 is on the conversation tasks: 12 of 27 against 26 of 27. That needs a change to the ranking. A changed ranking is a new configuration with its own gate, and it is not part of this plan.

Test whether more memory helps the 2 KB arms:

- Arms: `project-memory` with `SDEBENCH_INITIAL=three`, and `hindsight-http` with a recall limit of about 8 KB.
- Tasks: all 61. Attempt 1 only. Run both arms in the same session as one new attempt of the B1 `project-memory` arm.
- Codex runs: 61 × 3 = 183.
- Code change: needed. MemConstruct commit `afffd7e` runs only the frozen configuration, and it removed the three-record first lookup. Harness commit `b72af74` removed `SDEBENCH_INITIAL`. `benchmarks/sdebench_store.py` still reads `SDEBENCH_RECALL_BYTES`. Write the settings into the run name.

## Order and gates

1. Run A1 and B1. B1 needs no API credit. For A1, check the `hindsight` extraction first. They use about 800 Codex runs.
2. Compute the primary metrics. If an interval still includes zero, decide whether A3 is worth the extra cases.
3. Run A2.
4. Run B2 after you approve the API budget for extraction.
5. Run B3 last. It answers a design question, not the comparison question.

Keep each step reproducible:

- Use a new output folder for each run.
- Pin the runner commit, the MemConstruct commit, the dataset commit, the Codex version, and the Hindsight version in each report.
- Run the arms of one task in alternating order, as the VibeMemBench runner does.
- Do not change a setting during a step. If a setting must change, start a new step with a new name.

## Resource estimates

| Step | Codex runs | Uncached input, estimate | Time, estimate |
|---|---|---|---|
| A1 | 252 | about 15 million tokens | about 5 hours, 3 cases at a time |
| A2 | 84 | about 7 million tokens | about 3 hours |
| A3 | 234 | about 14 million tokens | about 5 hours, plus image downloads |
| B1 | 549 | about 12 million tokens | about 9 hours |
| B2 | 183 | about 4 million tokens, plus extraction | about 4 hours, plus about 75 seconds of extraction for each task |
| B3 | 183 | about 4 million tokens | about 3 hours |

The estimates use the means of the recent runs: about 60,000 uncached input tokens for each VibeMemBench run and about 22,000 for each sde-bench run.
Codex output varies between identical sessions, so treat each estimate as approximate.

## Report

Publish one report after each part. For each comparison, show:

- The primary metrics with 95% intervals, and the number of tasks and attempts.
- The tasks that only one arm solved, with the cause of each failure.
- The results with and without the official limits.
- For sde-bench, the results for each decision source.
- The extraction tokens of Hindsight, apart from the agent tokens.

Update the comparison page with the new results. Keep the earlier results on the page and label each run with its date.

## Decisions

1. Approve the Codex quota for A1 and B1: about 800 runs.
2. Approve the downloads for A3: the prepared data of 26 cases and their Docker images. Name the size before the download.
3. Approve the API budget and the extraction model for B2.
4. Decide whether B3 runs before or after B2.

## Trimmed run

On 2026-11-25 the user approved a trimmed version of this plan. It keeps the four questions and the wider limits of A2 and the larger first lookup of B3.
It uses about 679 Codex runs instead of about 1,485.

### What the trimmed run keeps

| Step | Contents | Codex runs | Uncached input, estimate | Time, estimate |
|---|---|---|---|---|
| T1. VibeMemBench | A1 and A2 in one run: 28 cases, `frozen`, `hindsight`, and `off`, attempts 1 to 3, wider limits | 252 | about 21 million tokens | about 9 hours |
| T2. sde-bench | B1 with 2 attempts | 366 | about 8 million tokens | about 6.5 hours |

T1 runs each attempt with 600 seconds and 200,000 uncached input tokens. The report then scores each run against the official limits too.

- The solver stops a turn at the time limit, and the prompt does not name a limit. A run that finishes in 240 seconds under the wider limit gives the same result under the official limit.
- The runner checks the token limit after the turn. Each result records `seconds` and `uncached_input_tokens`.
- So a run passes the official limits when the verifier accepts it, its `seconds` is at most 240, and its `uncached_input_tokens` is at most 80,000.
- This gives the A2 question 3 attempts instead of 1. A failed run now uses more time and tokens, so T1 costs about the same as A1 and A2 together.

T2 runs `vanilla`, `project-memory`, and `bm25` on all 61 tasks with attempts 1 and 2.

- The plan asks for at least 3 attempts. The trimmed run starts with 2, and the report states this departure.
- Run attempt 3 only when an interval of a primary metric still includes zero after attempt 2.
- Attempt 2 runs the three arms in the reverse order.

### What the trimmed run leaves out

- A3, the 26 more cases. Add it first if the T1 intervals stay wide, because more cases give more information than more attempts.
- B2, Hindsight on sde-bench. Without it, sde-bench compares project memory only with no memory and with BM25. VibeMemBench still compares it with Hindsight.
- The `hindsight-http` arm of B3 with about 8 KB of recall. It needs the ingestion of B2.
- The `project-memory` arm of B3 with three records in the first lookup. The current MemConstruct cannot run it, because commit `afffd7e` removed that lookup. On 2026-11-26 the user chose to leave it out instead of restoring the setting. The offline screen 2 of `results/finalist-screens.md` still measures it: the decision reached the agent on 3 more of 61 tasks.

### Hindsight version

- T1 uses Hindsight 1.3.0 in `runs/external/hindsight-1.3.0`, with pgvector on PostgreSQL 17.
- On 2026-11-25 the user chose `gpt-6.2-sol` through the OpenAI API as the extraction model of T1. It is also the solver model, and the sde-bench pilot used it for Hindsight.
- MemConstruct uses no language model for its memory. A 7B extraction model can make Hindsight weaker than it is, so the stronger model gives a fairer comparison.
- The run of 23 November 2026 used Hindsight 1.2.3 with a local Qwen2.5-7B-Instruct model. It is a different arm. Report it apart, with its version, its model, its tag, and its date.
- The extraction uses about 1.0 million input tokens and 67,000 output tokens: 84 retains at the recorded mean of 11,887 input and 798 output tokens. The report records them apart from the Codex tokens.
- Give the API key only to the Hindsight process. Start the harness without `OPENAI_API_KEY`, so that Codex uses the ChatGPT sign-in as in the earlier runs.
- On 2026-11-25, Hindsight 1.3.0 started on an empty database and applied its migrations. It still serves the `memories` and `memories/recall` routes that the harness calls.
- That check did not run retain or recall, because the llama.cpp build was missing. Run one retain and one recall before T1.
- The `hindsight` arm retains the history in each attempt. All attempts of a case share one bank, so Hindsight extracts only in attempt 1. T1 confirmed this.
- Run the 28 cases in the five Phase 7 batches of `runs/vmb/batches`. Run `bashtage__arch-752` and `mpmath__mpmath-881` alone, because their gold checks fail under parallel load.

### Set up the fixtures again

On 2026-11-25 the fixtures of the earlier VibeMemBench runs were missing. They were in a folder in `/private/tmp`, and macOS removed files there that no process used for some days.
The missing items are the prepared cases, the base checkouts, the upstream evaluator, the llama.cpp build, and the Docker images of the cases. The sde-bench images `sdebench-base` and `sdebench-agent-codex` were also missing.

Before T1 and T2:

1. Put the new fixtures in `runs/vmb`, not in `/tmp`.
2. Ask the user to approve the downloads. Name the source and the size of each item first.
3. Prepare the 28 Stage A cases, check out each base commit, and pull each case image.
4. Check out the upstream evaluator at the pinned revision.
5. Install llama.cpp b12590 and start the Qwen model on loopback.
6. Build the two sde-bench images again.
7. Check that each gold patch passes before the first Codex run.

### Code change

Done on 2026-11-25.

- `benchmarks/vibemembench.py run` takes `--solver-seconds` and `--uncached-limit`. The defaults stay 240 seconds and 80,000 tokens. The report records both values in `budget`.
- Each new `comparison.json` adds `summary_at_official_limits` after `summary`. It is `null` when the run used lower limits than the official ones.
- `benchmarks/stage_a_summary.py` scores each pooled run at the official limits by default. With the same two options, it pools at wider limits for the A2 question. It refuses a run with lower limits than the requested ones.
- The four recorded pooled summaries do not change.

### Results

T1 and T2 ran on 25 and 26 November 2026. `results/t1-t2-2026-11-26.md` gives the full report, with the provenance and the intervals.

| Question | Answer |
|---|---|
| Does one memory system solve more tasks? | No answer yet. On VibeMemBench, each pass-rate interval includes zero, with the official limits and with the wider limits. |
| Does one memory system make fixes cheaper? | With the official limits, MemConstruct used 12.4% less uncached input per verified fix than Hindsight (−24.6% to −0.04%). On sde-bench, it used 27.9% less than memory-off. |
| Does one memory system prevent wrong fixes? | Yes. On sde-bench, MemConstruct removed 0.44 corrections per task against memory-off, and BM25 removed 0.70. BM25 needed fewer than MemConstruct on the conversation tasks only. |
| Do the limits cause the difference? | In part. At 240 seconds, 16 VibeMemBench runs timed out. At 600 seconds, none timed out, and each arm verified 3 to 5 more runs. |

- T2 needs no attempt 3. The corrections intervals of all three pairs exclude zero after attempt 2.
- MemConstruct changed during attempt 2 of T2. The report names the commit and explains why it does not change the first lookup.
- The BM25 gap on conversations comes from the first lookup. It delivers only the first 2,000-character record of the matched conversation.
- An offline screen sent the other records of the same conversation, up to 8,192 bytes. It delivered the whole decision on 26 of 33 conversation tasks, against 11 for the current lookup.
- Hindsight used 520,878 tokens of `gpt-6.2-sol` for T1, at $1.05, by the OpenAI usage page. The retain responses count 354,858 of them. The rest is mostly background consolidation, which new runs record.
- E1 ran the same-conversation delivery live on 26 November 2026, as a harness prototype. `results/e1-2026-11-26.md` gives the report.
- In E1, the delivery removed 0.364 corrections per task on conversation tasks (−0.530 to −0.197), and it used 38.8% less input there. Git-history tasks did not change.
- After E1, the remaining gap to BM25 is in the 4 amended-conversation tasks. The amendment is a separate document that the lookup does not deliver.
- E2 ran a link between a decision and its amendment live on 26 November 2026, as a harness prototype. `results/e2-2026-11-26.md` gives the report.
- In E2, the link removed 0.082 corrections per task against the E1 delivery (−0.164 to −0.016). It needed no correction on the 6 amended tasks.
- With the link, the corrections match BM25 on 60 of 61 tasks, with 49.5% less input per solved task. The 3 remaining corrections also occur with BM25.
- On 27 November 2026, MemConstruct `3f00440` made the whole conversation and the link a product feature. The freeze `frozen/guarded-sources-2026-11-27` records it. `results/finalist-screens.md` gives the checks.
- C1 ran the new freeze live against memory-off on 27 November 2026. `results/c1-2026-11-27.md` gives the report.
- In C1, MemConstruct needed 0.041 corrections per task against 0.820 for memory-off, with 52.8% less input per solved task. It needed no correction on the 33 conversation tasks.
- A replay showed that the new freeze delivers the same VibeMemBench records as the old freeze on all 28 cases. So A3 needs no rerun for this change.
- C2 ran the new freeze against BM25 in one session on 27 November 2026. `results/c2-2026-11-27.md` gives the report.
- In C2, MemConstruct needed 0.041 corrections per task against 0.066 for BM25, with 29.6% less input per solved task. The C1 figure of 42% against the T2 BM25 runs was too high.
- G1 tested the verification gate on 27 November 2026 with real wrong notes from memory-off runs. `results/g1-2026-11-27.md` gives the report.
- In a replay without the gate, 3 of 46 wrong notes reached the agent. With the gate, none did, and the deliveries did not change.
- On those 3 tasks, ungated attempts needed a correction 15 times in 15. Gated attempts needed one 5 times in 15.
- On 28 November 2026, the user approved one record for the first lookup. The tag is `frozen/guarded-depth1-2026-11-28`. `results/finalist-screens.md` gives the evidence.
- The sde-bench deliveries of C1, C2, and G1 do not change. The T1 deliveries change on 12 of 28 cases, and those cases hold the T1 gain over memory-off.
- T1b ran the new freeze on 28 November 2026. The T1 cases with fewer records lost a part of their gain. `results/t1b-depth1-2026-11-28.md` gives the report.
- On 29 November 2026, the user approved a score margin of 1.25 for the first lookup. The tag is `frozen/guarded-margin-2026-11-29`. `results/finalist-screens.md` gives the evidence.
- M1 and M2 measured the margin on 13 VibeMemBench cases: 85 of 130 verified against 80 of 130 for one record. A replay of the sde-bench stores shows that C1, C2, and the gated arm of G1 deliver the same records with the new freeze.
- On 13 December 2026, the user approved the margin rule for follow-up searches, in place of the UCB policy. The tag is `frozen/guarded-fixed-followup-2026-12-13`. `results/finalist-screens.md` gives the evidence.
- The kept sde-bench stores hold first lookups only, so their reports do not change. No live run measures follow-up searches with the new rule.
- Next decisions: the platform-admin replay, and B2 for Hindsight on sde-bench.
