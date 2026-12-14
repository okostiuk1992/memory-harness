# The margin rule on follow-up searches

Date: 2026-12-13. This report has no agent run on a benchmark. It gives counts only, with no prompt or transcript text.

## Goal

Find a signal that can train the follow-up policy in interactive chats. Decide the rule of a follow-up search.

## Method

- Read-only counts on the three MemConstruct stores with real use on one machine: 140 tasks.
- A replay of `ucb_action` on the recorded sde-bench results of T2, C1, C2, E1, E2 and B2. Each arm is one action. Each of 2,000 seeds trains on a random half of the 61 tasks for 120 pulls. The most used arm gets its score on the other half.
- Labels by one reader on 100 random later turns of the interactive stores.
- A run of the Codex judge on 10 interactive transcripts with a prompt that counts corrections.
- The delivery checks before and after MemConstruct `159e4de`.

## Results

### Interactive stores

| Count | Value |
|---|---|
| Tasks | 140 |
| Pass verdicts | 91 |
| Fail verdicts | 1 |
| Stuck lookups | 0 |
| Tasks with an agent recall | 8 |
| Recorded turns | 1,637 |
| Turns that are machine messages | 563 |
| Tasks with more than one user turn | 101 |

- The prompt hook makes one lookup for each recorded turn. A later lookup thus shows a new turn, not a need of the agent.
- A machine message is a subagent report, a task notification, or shell output.
- Later lookups used `recall1` 579 times, `recall2` 381 times, `recall3` 209 times, and `skip` 148 times. The policy rotated.

### Reward replay on sde-bench

Each arm solved every attempt. A solved reward thus gave the policy no preference between arms.

| Session | Held-out corrections per task: solved reward | Zero-corrections reward | Best arm |
|---|---|---|---|
| T2 | 0.066 | 0.067 | 0.066 |
| C1 | 0.041 | 0.041 | 0.041 |
| C2 | 0.066 | 0.053 | 0.041 |
| E1 | 0.320 | 0.127 | 0.123 |
| E2 | 0.131 | 0.065 | 0.050 |
| B2 | 0.108 | 0.083 | 0.064 |

- These values have no cost bonus. With a solved reward, the policy always takes the first arm by name, so its T2 and C1 values are chance.
- With the cost bonus, the solved reward takes the cheapest arm. In T2 that arm has 0.272 corrections per task against 0.066 for the best arm.
- The zero-corrections reward took the arm with fewer corrections in 61% to 100% of the seeds.
- The correction count comes from the tests of the runner. An interactive chat has no such oracle.

### Corrections in interactive chats

- Of 100 labelled later turns, 36 were machine messages. Of the 64 user turns, 2 were clear corrections and 5 were weak ones.
- A rule that matches a negation at the start of a turn found none of the 7.
- The judge counted 2 corrections in 1 of 10 transcripts. The reader counted 5 in 5 transcripts with a wide definition, and 0 with a strict one. They agree on 1 turn.

### Delivery checks of `159e4de`

- `make live-deliveries` gives the same summary before and after.
- `make screen-built` gives the same cases and outcomes. Only the lookup time differs.
- `make eval-retrieval` gives the same output with the source of `5d52e4f` and of `159e4de`.
- The 1,068 kept project-memory stores of T2, C1, C2, E1, E2, G1 and B2 hold one lookup for each task. Their reports thus describe the new freeze.
- MemConstruct `make test` passes 725 tests. The harness unit tests pass 145 tests.

## Limits

- The checks exercise first lookups. No live run measures follow-up searches with the margin rule.
- One reader made the labels, on 100 turns and 10 transcripts.
- The replay uses delivery arms as actions. sde-bench has no follow-up search, so the replay does not exercise the actions of the removed policy.
- The original decision did not count VibeMemBench or the repository replay. The audit below covers VibeMemBench T1 and the repository replay.

## Decision

On 2026-12-13 the user approved these rules:

- A follow-up search uses the rule of the first lookup: the best record and the records within the score margin 1.25.
- A stuck search retries with up to two records.
- No lookup runs `consolidate`, `forget`, or procedure ranking. A task verdict changes no lookup.

MemConstruct `159e4de` applies the rules. MemConstruct `8a5542e` records the freeze with the tag `frozen/guarded-fixed-followup-2026-12-13`.

## Check after the freeze (2026-12-14)

The audit used memory-harness `0338033` and MemConstruct `a68d923`.
It opened the retained SQLite stores in immutable, read-only mode.
It counted rows in `events` for `task='target'` in each store and excluded warmup tasks.

| MemConstruct attempts | Stores | Initial lookups | Follow-up lookups |
| --- | ---: | ---: | ---: |
| VibeMemBench T1 (2026-11-25) | 84 | 84 | 0 |
| Repository replay (30 commits, 2026-11-29) | 90 | 90 | 0 |
| sde-bench T2, C1, C2, E1, E2, G1 and B2 | 1,068 | 1,068 | 0 |

Every store had exactly one target event with `event='initial'`.
No target query contained an explicit `@domain(ID)` tag.
For T1 and the repository replay, the audit compared each saved query with the first 2,000 characters of the prepared input.
It checked the full T1 problem statements and replay issues after `hidden_problem` formatting for tags.
All sde-bench target queries fit in the saved field.

MemConstruct `7af6028` changed searches with one explicit domain tag after the freeze.
At `a68d923`, the tests in `tests/test_retrieval.py` cover tied records on initial and later searches and unseen records on a stuck retry.
These controlled checks do not measure live agent performance.
The historical scores still describe the versions that ran. Neither the follow-up change nor the single-tag change requires repeating these runs.
