# Policy learning: does the UCB policy change its first lookup in 100 tasks, 27 November 2026

This report reads six recorded long runs again. It started no agent and used no model tokens.
`results/policy-learning-2026-11-27.json` holds each number of this report.

## Why we did it

MemConstruct keeps one part of the MemCon paper: a UCB policy that selects the depth of the first lookup.
The depth is one, two, or three records. The paper reports convergence after about 30 episodes for each state.
No earlier report shows whether the policy changes its choice during a run. The six long runs can answer this question.

## Short result

- The policy does not settle on a depth in 100 tasks. It gives each depth about one third of its choices in each part of each run.
- The mean depth is 2.01 records in the first third and 2.01 in the last third, for the six runs together. The difference is +0.00 (−0.20 to +0.20).
- Of the policy choices, 71% to 82% went to a depth with the fewest judged tasks at that time. This is rotation, not preference.
- Each run has only two states where the policy chooses. They got 34 to 59 judged tasks each, and each depth got 8 to 16.
- The store stayed in one size step for each lookup of each run. So these runs cannot show a change with store size.
- The uncached input per passed task fell by 10.4% from the first third to the last third (−16.9% to −3.3%). The depth mix did not change, so this report cannot assign that decrease to the policy.

## The runs

Each run sent 100 tasks through one store with Codex. `results/finalist-screens.md` describes the runs in section 3 and in the first refreeze section.
All six runs used `gpt-6.2-sol`, `codex-cli 0.171.0-alpha.13`, `MEMORY_ADAPTIVE_POLICY=ucb`, and `MEMORY_ADAPTIVE_INITIAL=learned`.

| Run folder | Seed | Skip rule | Harness commit | Passed | Uncached input per passed task | Searches after the start |
|---|---:|---|---|---:|---:|---:|
| `runs/longrun-guarded` | 0 | `learned` | `f02fce9` | 99 of 100 | 19,058 | 13 |
| `runs/longrun-guarded-noskip` | 0 | `empty` | `d0966dd` | 100 of 100 | 25,355 | 4 |
| `runs/screen3-skip-learned` | 0 | `learned` | `a71e1b3` | 98 of 100 | 24,276 | 14 |
| `runs/screen3-skip-empty` | 0 | `empty` | `a71e1b3` | 100 of 100 | 24,192 | 4 |
| `runs/screen3b-skip-learned` | 1 | `learned` | `a71e1b3` | 100 of 100 | 20,489 | 10 |
| `runs/screen3b-skip-empty` | 1 | `empty` | `a71e1b3` | 100 of 100 | 22,482 | 0 |

- No report records a commit. Each report records the SHA-256 hashes of five MemConstruct modules.
  The table gives the newest harness commit whose modules have these hashes. At that time, MemConstruct was the `project_memory` package of this repository.
- The policy module has the same hash, `94480696`, in all six runs. Its UCB rule is the rule of `memory/domain/policy.py` in MemConstruct today.
- `runs/longrun-guarded` records no `MEMORY_INITIAL_SKIP`. Its code had no such setting and used the rule that later got the name `learned`.
- The four runs of seed 0 have the same 100 prompts. The two runs of seed 1 have the same 100 prompts.

## What each run records

All fields that the question needs are in the run folders.

| Field | Where |
|---|---|
| First-lookup action: `skip`, `recall1`, `recall2`, `recall3`, or `cover` | `report.json`, `cases[].initial_action`, and the `events` table of the store |
| Policy state | The `state` column of the `events` table. `report.json` does not hold it. |
| Pass or fail | `report.json`, `cases[].passed`, and the `outcomes` table |
| Uncached input tokens | `report.json`, `cases[].uncached_input_tokens`, and the `costs` table |
| Searches after the start | `report.json`, `cases[].recall_calls_after_start` |

The report and the store agree on the action, the verdict, and the cost of each of the 600 tasks.
The store also has a `policy` table with `q` values. An earlier rule wrote it, and the UCB rule does not read it. The UCB rule computes its scores from the `events`, `outcomes`, and `costs` tables.

## Method

- Script: `runs/policy-learning-2026-11-27.py`, a local file outside Git. It opens each store as read-only.
- Thirds: tasks 1 to 33, 34 to 66, and 67 to 100. Windows of 25: tasks 1 to 25, 26 to 50, 51 to 75, and 76 to 100.
- Depth measures use only the first lookups with `recall1`, `recall2`, or `recall3`. These lookups are always policy choices.
- A `cover` lookup is not a policy choice. The store sends one record for each domain when the task names several domains.
- With `empty`, a skip is not a policy choice. The store skips only when the ranking finds no record.
- With `learned`, the policy has a fourth action, `skip`. A skip counts as a policy choice when the `empty` run with the same prompts did not skip that task.
- Uncached input per passed task is the uncached input of all tasks in the window, divided by the passed tasks.
- Interval: percentile bootstrap over tasks, 10,000 samples, seed 0, as `benchmarks/stats.py` does. A difference is the last third minus the first third. Each draw resamples the tasks of each third separately.
- The pooled rows join the six runs and resample each run and each third separately. Runs with the same seed share prompts, so the pooled tasks are not independent.

## First-lookup actions in each third

Each cell gives the tasks with `skip` / `recall1` / `recall2` / `recall3` / `cover`.

| Run | Tasks 1 to 33 | Tasks 34 to 66 | Tasks 67 to 100 |
|---|---|---|---|
| `longrun-guarded` | 8 / 7 / 7 / 7 / 4 | 5 / 8 / 9 / 9 / 2 | 10 / 7 / 6 / 5 / 6 |
| `longrun-guarded-noskip` | 3 / 9 / 8 / 9 / 4 | 3 / 10 / 10 / 8 / 2 | 9 / 6 / 6 / 7 / 6 |
| `screen3-skip-learned` | 9 / 7 / 6 / 7 / 4 | 3 / 9 / 10 / 9 / 2 | 12 / 6 / 6 / 4 / 6 |
| `screen3-skip-empty` | 3 / 9 / 9 / 8 / 4 | 3 / 7 / 11 / 10 / 2 | 9 / 7 / 6 / 6 / 6 |
| `screen3b-skip-learned` | 8 / 7 / 7 / 7 / 4 | 8 / 9 / 7 / 8 / 1 | 7 / 8 / 7 / 10 / 2 |
| `screen3b-skip-empty` | 5 / 7 / 8 / 9 / 4 | 5 / 10 / 8 / 9 / 1 | 5 / 8 / 8 / 11 / 2 |

The skips and the cover lookups follow the prompts, not the policy. The seed 0 prompts put 9 forced skips and 6 cover lookups in the last third.
For the six runs together, the skip share changed from 18.2% to 25.5%. The difference is +7.3 points (−0.6 to +15.3), which includes zero.

With `learned`, the policy chose to skip 8, 9, and 8 times in the three runs. By third, the counts are 5 / 2 / 1, 6 / 0 / 3, and 3 / 3 / 2.

## Depth of the policy choices

The share columns give `recall1` / `recall2` / `recall3` as a share of the lookups with one of these three actions.

| Run | Share, tasks 1 to 33 | Share, tasks 34 to 66 | Share, tasks 67 to 100 | Mean depth by third | Last minus first, 95% interval |
|---|---|---|---|---|---|
| `longrun-guarded` | 33% / 33% / 33% | 31% / 35% / 35% | 39% / 33% / 28% | 2.00 / 2.04 / 1.89 | −0.11 (−0.62 to +0.40) |
| `longrun-guarded-noskip` | 35% / 31% / 35% | 36% / 36% / 29% | 32% / 32% / 37% | 2.00 / 1.93 / 2.05 | +0.05 (−0.45 to +0.54) |
| `screen3-skip-learned` | 35% / 30% / 35% | 32% / 36% / 32% | 38% / 38% / 25% | 2.00 / 2.00 / 1.88 | −0.12 (−0.65 to +0.40) |
| `screen3-skip-empty` | 35% / 35% / 31% | 25% / 39% / 36% | 37% / 32% / 32% | 1.96 / 2.11 / 1.95 | −0.01 (−0.50 to +0.47) |
| `screen3b-skip-learned` | 33% / 33% / 33% | 38% / 29% / 33% | 32% / 28% / 40% | 2.00 / 1.96 / 2.08 | +0.08 (−0.40 to +0.56) |
| `screen3b-skip-empty` | 29% / 33% / 38% | 37% / 30% / 33% | 30% / 30% / 41% | 2.08 / 1.96 / 2.11 | +0.03 (−0.43 to +0.49) |
| Six runs together | 33% / 33% / 34% | | 34% / 31% / 35% | 2.01 / / 2.01 | +0.00 (−0.20 to +0.20) |

No interval excludes zero. The intervals of the three depth shares also include zero in each run and for the six runs together.

Windows of 25 tasks give the same picture.

| Run | Mean depth, tasks 1 to 25 | 26 to 50 | 51 to 75 | 76 to 100 |
|---|---:|---:|---:|---:|
| `longrun-guarded` | 2.06 | 1.94 | 2.00 | 1.92 |
| `longrun-guarded-noskip` | 2.00 | 1.95 | 1.95 | 2.08 |
| `screen3-skip-learned` | 2.06 | 1.88 | 1.95 | 2.00 |
| `screen3-skip-empty` | 2.00 | 2.10 | 2.00 | 1.92 |
| `screen3b-skip-learned` | 2.00 | 1.94 | 1.94 | 2.15 |
| `screen3b-skip-empty` | 2.05 | 2.00 | 2.06 | 2.10 |

The order of the choices shows the rotation directly. These are the 38 first lookups of the fix state in `screen3-skip-empty`, in task order:

```text
12332132132132132132132123321231321321
```

## Pass rate, cost, and searches in each third

Each cell gives the first, the middle, and the last third.

| Run | Passed | Uncached input per passed task | Last against first, 95% interval | Searches after the start |
|---|---|---|---|---|
| `longrun-guarded` | 33 of 33 / 32 of 33 / 34 of 34 | 17,458 / 19,771 / 19,939 | +14.2% (−2.1% to +32.4%) | 5 / 4 / 4 |
| `longrun-guarded-noskip` | 33 of 33 / 33 of 33 / 34 of 34 | 25,625 / 26,699 / 23,788 | −7.2% (−23.2% to +11.9%) | 0 / 1 / 3 |
| `screen3-skip-learned` | 32 of 33 / 33 of 33 / 33 of 34 | 26,445 / 24,910 / 21,539 | −18.6% (−33.7% to +0.5%) | 7 / 1 / 6 |
| `screen3-skip-empty` | 33 of 33 / 33 of 33 / 34 of 34 | 26,462 / 24,079 / 22,100 | −16.5% (−30.4% to +0.6%) | 0 / 1 / 3 |
| `screen3b-skip-learned` | 33 of 33 / 33 of 33 / 34 of 34 | 24,353 / 17,098 / 20,030 | −17.8% (−30.8% to −1.8%) | 3 / 4 / 3 |
| `screen3b-skip-empty` | 33 of 33 / 33 of 33 / 34 of 34 | 23,915 / 21,803 / 21,750 | −9.0% (−25.8% to +11.1%) | 0 / 0 / 0 |
| Six runs together | 197 of 198 / / 203 of 204 | 24,031 / / 21,524 | −10.4% (−16.9% to −3.3%) | 15 / / 19 |

- The pass rate did not change. Only 3 of 600 tasks failed, so the reward of the policy is almost constant.
- The searches after the start did not change. For the six runs together, the difference is +0.017 searches per task (−0.043 to +0.081).
- The cost fell in five of six runs. One of the 72 intervals for single runs excludes zero, the cost of `screen3b-skip-learned`. With 72 intervals, chance alone gives about 4 that exclude zero.
- The pooled cost interval excludes zero. The depth mix is the same in the first and the last third, so the depth choice does not explain the decrease.
  Possible causes are the prompt mix, the contract change before task 50, and the cache of the model provider. This report did not test them.

## States and judged tasks

A state is the task kind and mode, the lookup number, the stuck flag, the store size step, and the several-domains flag.
Each run has four first-lookup states: feature and fix, each with one domain or with several domains. The policy chooses only in the two states with one domain.

"Judged tasks for each action" gives `recall1` / `recall2` / `recall3`, and then `skip` for the `learned` runs. The skip count there includes forced skips, as the store credits them.
The value spread is the largest action value minus the smallest. The value is the reward plus the efficiency term, without the exploration bonus.

| Run | State | Judged tasks | Judged tasks for each action | Value spread | Smallest exploration bonus |
|---|---|---:|---|---:|---:|
| `longrun-guarded` | feature | 50 | 11 / 11 / 11 / 17 | 0.042 | 0.672 |
| `longrun-guarded` | fix | 38 | 11 / 11 / 10 / 6 | 0.308 | 0.805 |
| `longrun-guarded-noskip` | feature | 50 | 12 / 11 / 12 | 0.045 | 0.762 |
| `longrun-guarded-noskip` | fix | 38 | 13 / 13 / 12 | 0.067 | 0.741 |
| `screen3-skip-learned` | feature | 50 | 11 / 12 / 10 / 17 | 0.055 | 0.672 |
| `screen3-skip-learned` | fix | 38 | 11 / 10 / 10 / 7 | 0.250 | 0.805 |
| `screen3-skip-empty` | feature | 50 | 11 / 13 / 11 | 0.053 | 0.732 |
| `screen3-skip-empty` | fix | 38 | 12 / 13 / 13 | 0.042 | 0.741 |
| `screen3b-skip-learned` | feature | 59 | 15 / 13 / 16 / 15 | 0.065 | 0.707 |
| `screen3b-skip-learned` | fix | 34 | 9 / 8 / 9 / 8 | 0.081 | 0.876 |
| `screen3b-skip-empty` | feature | 59 | 14 / 14 / 16 | 0.074 | 0.681 |
| `screen3b-skip-empty` | fix | 34 | 11 / 10 / 13 | 0.077 | 0.729 |

- With `empty`, the feature state has 15 forced skips in each run. So the policy chose in 35 tasks of seed 0 and in 44 tasks of seed 1.
- The two states with several domains got 8 and 4 judged tasks for seed 0, and 5 and 2 for seed 1. Each of these tasks got a `cover` lookup.
- States of later lookups got 9 judged tasks or fewer. A run has 4 to 10 distinct states in total.
- The store size step is 3 in each event of each run, which means 30 to 39 active records.
- The share of policy choices that took a least-tried action is 81%, 74%, 71%, 82%, 78%, and 81%, in the order of the first table.

## What it tells us

- In 100 tasks, the policy explores and does not exploit. At the end of a run, the smallest exploration bonus of a state is 0.67 to 0.88. The value spread is 0.04 to 0.08 where no action failed.
- The count of judged tasks is not the limit. Two states got more than the 30 episodes of the paper, and the choice stayed uniform.
  The limit is the reward. Almost every task passes at each depth, so only the efficiency term separates the depths, and it is at most 0.3.
- With equal counts, the bonus is still 0.54 at 30 judged tasks for each of three actions. For the six `empty` states, the bonus falls below the value spread only after about 3,000 to 12,000 judged tasks for each action. This is arithmetic on the UCB rule, not a measurement.
- A failure does not stop an action in this range. In the fix state of two `learned` runs, a failed skip put the skip value 0.25 to 0.31 below the best value. The larger bonus of the skip action kept its score at the level of the other scores.
- The first lookup of these runs is thus a rotation through one, two, and three records. The pass rates and the costs of the long runs describe the ranking rules and this rotation. They do not describe a learned depth.

## What is not answered

- Does the policy settle with more tasks? No recorded run has more than 100 tasks in one store.
- Does the choice change with store size? No run left the size step 3.
- Would the policy learn where the depths differ in pass rate? The fixture tasks pass at each depth, so these runs cannot show it.
- Why did the uncached input per passed task fall during the runs? The depth mix does not explain it, and this report tested no other cause.
- Is the best depth by cost stable? The action with the best value differs between runs of the same prompts, which agrees with noise. No test of this ran.
