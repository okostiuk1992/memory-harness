# World version 2 replay: first-lookup depth and the score margin

Date: 2026-11-28. This is an offline replay. It started no agent and used no model tokens.
The data is in `results/world-v2-replay-2026-11-28.json`.

## Goal

Memory world version 2 (commit `0e25744`) adds lookups where the needed record is at rank 2.
This replay measures fixed depths and the margin rule of `results/margin-replay-2026-11-28.md` on that world.

## Method

- World: memory world version 2, seeds 2026 and 2027, all splits.
- Version 2 keeps each record and query of version 1. Each domain gets one `rank_two` query and one `split` query.
- In a `rank_two` query, a note without the value outranks the needed rule.
- In a `split` query, the fact needs a rule and its exception.
- Stores: `seeded_stores` with the running worker, in the frozen configuration.
- The first lookup is forced to `recall3`. Depth k keeps the first k records.
- The margin rule keeps record k > 1 when it matches at least as many references as record 1, and score 1 ≤ margin × score k.
- Scripts: `runs/world-v2-replay-2026-11-28.py` and the capture patch in `runs/margin-replay-2026-11-28.py`. Both are local files outside Git. The JSON file records their SHA-256 hashes.

## Results

A lookup is complete when it delivers all needed records.

| Rule | `rank_two` complete (38) | `split` complete (38) | Version 1 queries complete (492) | Unneeded per version 1 lookup |
|---|---|---|---|---|
| Depth 1 | 0 | 0 | 452 | 0.08 |
| Depth 2 | 38 | 38 | 462 | 1.02 |
| Depth 3 | 38 | 38 | 462 | 1.97 |
| Margin 1.25 | 28 | 17 | 462 | 0.68 |
| Margin 1.5 | 38 | 38 | 462 | 1.24 |
| Margin 2.0 | 38 | 38 | 462 | 1.61 |

## Findings

- Depth 1 misses each new case. The new records also move 10 version 1 lookups to rank 2.
- Margin 1.5 completes each lookup that depth 2 or 3 completes. It sends 0.73 fewer unneeded records per version 1 lookup than depth 3.
- Margin 1.25 sends fewer unneeded records, but it misses 10 `rank_two` and 21 `split` lookups.
- Depth 2 sends fewer unneeded records than margin 1.5 in this world. The world has no needed fact at rank 3.

## Limits

- The templates of version 2 set the score gaps. Here, rank 1 scores about 1.2 to 1.4 times rank 2.
- On T1, margin 1.25 restored only `arch-752`. The best margin thus depends on real repositories, not on this world.
- No live run tested a depth above 1 or the margin rule after the freeze.
