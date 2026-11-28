# Rank depth: does a deeper first lookup find a record that depth 1 misses, 28 November 2026

This report tests the depth of the first lookup offline. It started no agent and used no model tokens.
`results/rank-depth-2026-11-28.json` holds each number of this report.

## Why we ran it

The UCB policy of MemConstruct selects one, two, or three records for the first lookup.
The analysis in `results/policy-learning-2026-11-27.md` found that the policy rotates through the three depths and does not settle.
In those long runs, the expected record was first in each of the 423 policy choices. So the runs could not show whether a deeper lookup ever helps.
This test asks the question on the retrieval-screen splits, which include harder queries.

## Short result

- In 368 depth lookups, depth 2 or 3 delivered no needed record that depth 1 missed.
- When the expected record was in the first three records, it was always first. In 24 lookups, it was not in the first three.
- All 24 misses are paraphrase queries. A deeper lookup does not help them, because the ranking puts the expected record below rank 3.
- Each slot after the first added about one unneeded record. At depth 3, a lookup got 1.80 to 1.95 unneeded records.
- On shared-topic lookups, depth 3 added 23, 41, and 45 records from another domain.
- The rescue rate of depth 3 is 0. Its 95% upper bound is 1.0% for the 368 lookups together.
- So these splits support a fixed depth of 1. They do not support depth 2 or 3.

## The test

- World: the memory world of `results/screen.md`, version 1. Seed 2026 gives the dev and test splits. Seed 2027 gives a second test split.
- Stores: `seeded_stores` in `src/memory_harness/retrieval/infrastructure/screen_stores.py`, with the running worker. They run the frozen configuration.
- Change: the first-lookup depth choice always returns `recall3`. The script replaces `Store._adaptive_action` for that choice only.
  The store keeps the rank order in a delivery. So the first k records of a depth-3 delivery are the depth-k delivery.
- Counted lookups: a depth lookup has the action `recall3` and at least one expected record.
  Cover lookups and queries without an expected record do not take a depth choice. The tables count them but do not score them.
- Interval: percentile bootstrap over lookups, 10,000 samples, seed 0. A rescue count of zero gets the Clopper-Pearson 95% upper bound.
- Script: `runs/rank-depth-2026-11-28.py`, a local file outside Git. The JSON file records its SHA-256 hash.
- Harness commit `d87c9ba`. MemConstruct commit `e06e4ca`, with uncommitted changes in its UI files, README, and UI tests only. The test does not use these files.
- Python 3.15.2, SQLite 3.54.1, Darwin arm64.

## Rank of the first expected record

| Split | Depth lookups | Rank 1 | Rank 2 | Rank 3 | Not in the first three | Cover lookups | Queries without an expected record |
|---|---:|---:|---:|---:|---:|---:|---:|
| Seed 2026, dev | 85 | 79 | 0 | 0 | 6 | 9 | 13 |
| Seed 2026, test | 159 | 149 | 0 | 0 | 10 | 21 | 24 |
| Seed 2027, test | 124 | 116 | 0 | 0 | 8 | 22 | 25 |

## Complete lookups and unneeded records by depth

A lookup is complete when it delivers all expected records.

| Split | Complete at depth 1, 2, and 3 | Unneeded at depth 1 | Unneeded at depth 2 | Unneeded at depth 3 | Rescued by depth 3 | Rescue rate, 95% upper bound |
|---|---|---|---|---|---:|---:|
| Seed 2026, dev | 0.929 (0.871 to 0.976) | 0.071 (0.024 to 0.129) | 0.965 (0.871 to 1.047) | 1.800 (1.647 to 1.941) | 0 | 4.3% |
| Seed 2026, test | 0.937 (0.899 to 0.975) | 0.063 (0.025 to 0.101) | 0.994 (0.937 to 1.050) | 1.862 (1.767 to 1.950) | 0 | 2.3% |
| Seed 2027, test | 0.935 (0.887 to 0.976) | 0.065 (0.024 to 0.113) | 1.048 (1.016 to 1.089) | 1.952 (1.887 to 2.016) | 0 | 2.9% |

- The complete share is the same at each depth, so one column gives it.
- The unneeded records at depth 1 are the deliveries of the paraphrase misses.
- Some depth-3 deliveries hold fewer than three records, because the ranking found fewer candidates or the size budget stopped the delivery.

## Other observations

- Shared-topic lookups are 62, 106, and 100 of the depth lookups. Depth 3 gave them 23, 41, and 45 records from another domain.
  Such a record has scopes that differ from the scopes of the expected record. This is the same-topic confusion that `results/screen.md` models as `p_confuse`.
- Of the queries without an expected record, 7 of 13, 15 of 24, and 16 of 25 got records. These lookups did not skip.
  The skip rule decides this, not the depth. But a depth of 3 sends more wrong records to these queries.

## What it tells us

- On these splits, the depth does not change which needed records reach the agent. The ranking decides it.
- A deeper lookup only adds records that the task does not need, and some of them come from another domain.
- This agrees with the long runs, where pass rate, repeat searches, and uncached input did not differ between depths.
- A fixed depth of 1 is the choice that these results support. The policy cannot learn a better depth where no depth is better.

## What is not answered

- The fixture text is synthetic, and its module names match the domain IDs. A real repository can put the expected record at rank 2 more often.
- The fixture has no wrong or stale notes. So this test cannot show whether depth 1 reduces the exposure to them.
- Multi-domain queries take the cover lookup and are outside this test.
- No live run compared a fixed depth of 1 with the UCB policy. A paired SDE-bench run would measure corrections, repeat searches, and uncached input per verified success.
