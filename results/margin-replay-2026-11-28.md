# Margin replay: a score rule for extra records on the first lookup

Date: 2026-11-28. This is an offline replay. It started no agent and used no model tokens.
The data is in `results/margin-replay-2026-11-28.json`.

## Goal

The T1 rerun in `results/t1b-depth1-2026-11-28.md` lost a useful rank-2 record in `bashtage__arch-752`.
This replay tests a rule that sends rank 2 or 3 only when its score is close to the score of rank 1.

## Method

- The script `runs/margin-replay-2026-11-28.py` forces the first lookup to `recall3` and captures the ranking scores.
- The script patches `Store._rank` in memory to read the scores. The product code did not change.
- The rule keeps record k > 1 when it matches at least as many references as record 1, and score 1 ≤ margin × score k.
- T1: the 28 prepared cases, warmed up as `learned_recall` does. 27 lookups delivered ranked records.
- Fixture: the screen world for seeds 2026 and 2027, all splits. 492 lookups have an expected record and took `recall3`.
- Gold files: the files in the gold patch of each T1 case, found by name in the record text.

## Results

| Margin | T1 lookups with an extra record (of 27) | T1 extras that name a new gold file | Fixture unneeded extras (492 lookups) | Fixture needed records gained |
|---|---|---|---|---|
| 1.25 | 7 | `arch-752` | 176 (0.36 per lookup) | 0 |
| 1.5 | 14 | `arch-752`, `curator-1437` | 522 (1.06 per lookup) | 0 |
| 2.0 | 23 | 5 cases | 761 | 0 |
| 3.0 | 24 | 5 cases | 761 | 0 |

The rank test in `results/rank-depth-2026-11-28.md` gives about 1.9 unneeded records per lookup for fixed depth 3.

## Findings

- At margin 1.25, the rule restores the second gold file of `arch-752`. It sends about one fifth of the fixture extras of depth 3.
- At margin 1.5, it also restores `curator-1437`, but the fixture extras triple.
- `hdmf-839` gets no extra record at margins up to 1.5. This agrees with the reading that its T1 loss is noise.
- On the fixture, each extra record is unneeded at every margin. The fixture has no needed fact at rank 2.

## Limits

- The T1 support for the rule is one case, `arch-752`.
- T1 scores are small and close, from 0.03 to 0.2. The margin is thus sensitive, and it can differ in other repositories.
- The fixture cannot show a gain until it has queries with the needed fact at rank 2.
- No live run tested the rule.
