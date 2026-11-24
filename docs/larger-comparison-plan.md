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

## Questions and primary metrics

Fix these before the first run. Do not add metrics after you see the results.

| Question | Primary metric | Test |
|---|---|---|
| Does one memory system solve more tasks? | Verified share under the official limits | Paired by task. Bootstrap clustered by task. McNemar test on the first attempts. |
| Does one memory system make fixes cheaper? | Uncached input tokens per verified fix | Geometric mean of the paired ratio. Bootstrap clustered by task. |
| Does one memory system prevent wrong fixes? | sde-bench corrections per task | Paired mean difference. Bootstrap clustered by task. |
| Do the limits cause the difference? | Verified share with wider limits | The same paired test as the first question. |

Secondary metrics: seconds per fix, memory bytes per lookup, and the share of lookups that delivered the decision.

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
- Arms: `frozen` (the guarded profile), `hindsight`, and `off`.
- Attempts: 1 to 3 for each arm. The run of 23 November 2026 counts as attempt 1 for `frozen` and `hindsight`. Run attempts 2 and 3 for those arms, and attempts 1 to 3 for `off`.
- Limits: 240 seconds and 80,000 uncached input tokens, as before.
- Codex runs: 28 × (2 + 2 + 3) = 196.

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
- Attempts: 1 to 3.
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

### B3. Larger memory budget

BM25 sent about 17 KB for each task and needed the fewest corrections in the pilot. Test whether a larger budget helps the 2 KB arms:

- Arms: `project-memory` with an 8,192-byte budget, and `hindsight-http` with a recall limit of about 8 KB.
- Tasks: all 61. Attempt 1 only.
- Codex runs: 61 × 2 = 122.
- Code change: let `sdebench_store.py` take the budget from `MEMORY_RECALL_TOKEN_BUDGET` instead of the frozen value. Write the budget into the run name.

## Order and gates

1. Run A1 and B1. They need no API credit. They use about 745 Codex runs.
2. Compute the primary metrics. If an interval still includes zero, decide whether A3 is worth the extra cases.
3. Run A2.
4. Run B2 after you approve the API budget for extraction.
5. Run B3 last. It answers a design question, not the comparison question.

Keep each step reproducible:

- Use a new output folder for each run.
- Pin the runner commit, the dataset commit, the Codex version, and the Hindsight version in each report.
- Run the arms of one task in alternating order, as the VibeMemBench runner does.
- Do not change a setting during a step. If a setting must change, start a new step with a new name.

## Resource estimates

| Step | Codex runs | Uncached input, estimate | Time, estimate |
|---|---|---|---|
| A1 | 196 | about 12 million tokens | about 4 hours, 3 cases at a time |
| A2 | 84 | about 7 million tokens | about 3 hours |
| A3 | 234 | about 14 million tokens | about 5 hours, plus image downloads |
| B1 | 549 | about 12 million tokens | about 9 hours |
| B2 | 183 | about 4 million tokens, plus extraction | about 4 hours, plus about 75 seconds of extraction for each task |
| B3 | 122 | about 3 million tokens | about 2 hours |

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

1. Approve the Codex quota for A1 and B1: about 745 runs.
2. Approve the downloads for A3: the prepared data of 26 cases and their Docker images. Name the size before the download.
3. Approve the API budget and the extraction model for B2.
4. Decide whether B3 runs before or after B2.
