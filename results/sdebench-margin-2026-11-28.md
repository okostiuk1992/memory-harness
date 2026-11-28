# SDE-bench score gaps: the margin rule on real first lookups

Date: 2026-11-28. This is an offline replay. It started no agent and used no model tokens.
The data is in `results/sdebench-margin-2026-11-28.json`.

## Goal

The margin rule of `results/margin-replay-2026-11-28.md` depends on the score gap between rank 1 and rank 2.
T1 has only 27 lookups, and memory world version 2 sets its gaps by template.
This replay measures the gaps and the byte cost on the kept SDE-bench stores.

## Method

- Stores: each kept project-memory store of C1, C2, and G1 in `runs/sdebench/`, 275 in all. Each store was copied before use.
- Query: the recorded first query of the target task in each store.
- The replay runs that query at depth 1, 2, and 3 under the SDE-bench store policy.
- The script captures the records that `_select` picks and their scores from the last ranking. Source parts join the delivery after that step.
- The margin rule keeps record k > 1 when it matches at least as many references as record 1, and score 1 ≤ margin × score k.
- Bytes: the UTF-8 size of the delivered records, with their source parts.
- Scripts: `runs/sdebench-margin-2026-11-28.py` and the capture patch in `runs/margin-replay-2026-11-28.py`. Both are local files outside Git. The JSON file records their SHA-256 hashes.

## Checks

- Each of the 275 depth-1 replays delivers the same records as the recorded run.
- In 223 lookups, depth 3 picked two or more records. The other 52 had one candidate, or the next record did not fit the recall budget.
- The 223 lookups hold 99 unique queries, because the attempts of a run repeat the tasks.

## Results

The ratio of the rank-1 score to the rank-2 score has a median of 2.81. Its quartiles are 1.78 and 5.49.
On T1 and on world version 2, the ratio was mostly 1.2 to 1.6.

| Rule | Lookups with extra records (of 223) | Added bytes per lookup | Added bytes when the rule adds |
|---|---|---|---|
| Margin 1.25 | 5 | 13 | 581 |
| Margin 1.5 | 30 | 371 | 3,478 |
| Margin 2.0 | 64 | 794 | 3,416 |
| Depth 3 | 223 | 2,557 | — |

The mean delivery is 1,850 bytes at depth 1, 4,223 bytes at depth 2, and 4,407 bytes at depth 3.

| Run | Lookups | Margin 1.25 adds | Margin 1.5 adds | Margin 2.0 adds |
|---|---|---|---|---|
| C1 | 96 | 0 | 10 | 22 |
| C2 | 97 | 0 | 10 | 22 |
| G1 | 30 | 5 | 10 | 20 |

## Findings

- SDE-bench rankings are more decisive than the T1 rankings. The margin rule seldom adds a record there.
- Margin 1.25 keeps the SDE-bench behavior of depth 1 in 218 of 223 lookups.
- Margin 1.5 adds about 3.5 KB in 13% of the lookups. An extra record brings the other parts of its source.
- Depth 3 adds about 2.6 KB to each lookup, which is the largest byte cost.

## Limits

- SDE-bench lookups have no gold file. This replay cannot show if an extra record helps.
- The replay did not check if the G1 extras include the planted wrong notes.
- No live run tested the margin rule.
