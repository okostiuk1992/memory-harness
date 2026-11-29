# Repository replay: real commits with hidden tests

Date: 2026-11-29. This is a live run, not a simulation.
The data is in `results/repo-replay-2026-11-29.json`.

## Goal

Measure MemConstruct on real tasks of a private TypeScript app repository, with memory on and off.
Each task is a real commit. The agent gets the code before the commit and must make the change.

## Method

- Tasks: 30 commits from 2026-09-28 to 2026-11-28, sampled with seed 2026 from 92 usable commits.
- A usable commit changes `src/` and unit tests, and at least one of its tests starts to pass.
- The task base is the parent tree without the commit's new tests.
- A read-only Codex turn wrote one issue for each task, from the commit message, the test diff, and the failing test names. It did not see the source change.
- The leak check found no issue with a code block, a test file name, a test name, or a copied test line.
- After the agent finishes, the grader adds the commit's tests. An attempt is verified when each fail-to-pass and pass-to-pass test passes.
- For each task, the commit's own source change passed the grading before the run.
- Arms: `frozen` (MemConstruct) loads the 60 latest earlier commits as records and recalls once, within 2,048 bytes. `off` (memory-off) gets no memory.
- Both arms use the freeze `frozen/guarded-margin-2026-11-29`, `gpt-6.2-sol` with medium reasoning, 600 seconds, and 200,000 uncached input tokens.
- Runner: `runs/replay-hidden-run.sh` runs `benchmarks/repo_replay.py run` with 3 jobs and attempts 1 to 3 for each arm. The run has 180 attempts.
- The run started at 2026-11-29T13:19:05Z and ended at 2026-11-29T18:28:27Z.
- Harness `f19ecb9`, clean. Codex `0.171.0-alpha.13.2`. Node `v24.19.0`.
- Mem-construct `b72076d`. Its checkout had uncommitted changes in the README, `docs/usage.md`, and the UI files. The retrieval code had no changes.
- The intervals are percentile bootstrap intervals over tasks, with 10,000 samples and seed 0.

## Results

| Measure | MemConstruct | memory-off | Difference |
|---|---|---|---|
| Verified attempts | 82/90 | 82/90 | 0.000 (−0.033 to +0.033) per attempt |
| Uncached input per verified fix | 71,865 | 71,705 | +0.2% (−9.4% to +10.9%) |
| Uncached input per attempt | 65,477 | 65,331 | |
| Median time per attempt | 294 s | 279 s | |
| Median memory delivered | 584 bytes | 0 | |
| Memory lookups per attempt | 1 | 0 | |
| Attempts that edited the test files | 0 | 0 | |

MemConstruct used less uncached input than memory-off on 12 of the 30 tasks.
One memory-off attempt of `51ae065a2013` stopped at the 600-second limit. It counts as a failure. Codex reported no token usage for it, so the memory-off cost leaves it out.

## Failures

Four tasks hold all 16 failures.

| Task | MemConstruct | memory-off | Cause |
|---|---|---|---|
| `027fcf3ef039` | 0/3 | 0/3 | Each attempt breaks a pass-to-pass test. |
| `3b5961300dab` | 0/3 | 0/3 | The tests need a large product catalog. An issue cannot give that data. |
| `1e216d5f0310` | 1/3 | 2/3 | A fail-to-pass test about saved user edits fails. |
| `51ae065a2013` | 3/3 | 2/3 | The timeout above. |

In `027fcf3ef039`, the commit adds a test that the parent code already passes.
The test enforces an earlier migration rule for old IDs in saved user data. The issue does not state this rule.
This is the only task where an earlier rule decided the result. The commit records of MemConstruct do not hold the rule.

## Outside reads

The run marked 17 attempts as `contaminated`. None read the source repository.
A dev server from the source repository ran on the same Mac. Process lists in the agents' commands showed its folder.
Commit `e76e984` now counts only the agent's commands and changed file paths. With this rule, none of the 180 traces uses the source repository or the prepared folder.
The table above uses the grading verdict of these 17 attempts.

## Visible-test pilot

Before this run, a pilot showed the commit's tests to the agent. It used the same 30 tasks, arms, and limits, with harness `3ac30eb`.
The pilot stopped after 85 of 180 attempts, from 2026-11-29T10:48:52Z, so its result is partial.

| Measure | MemConstruct | memory-off |
|---|---|---|
| Verified attempts | 43/43 | 42/42 |
| Uncached input per verified fix | 65,465 | 69,280 |

All attempts passed, so the pilot could not measure accuracy.
On the 16 tasks with attempts in both arms, MemConstruct used 5.5% less uncached input per verified fix (−16.2% to +6.2%).

## Conclusion

On these real tasks, commit-history memory did not change accuracy or cost.
The records hold commit messages and changed files. The issue already names the files and the exports that the change needs.
The replay therefore does not test the intended use of MemConstruct: knowledge from earlier work that the code and the issue do not give.
`docs/learning-replay-plan.md` describes a replay that tests that use.
