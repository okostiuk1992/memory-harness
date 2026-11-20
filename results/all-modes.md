# Memory retrieval and Codex token usage

## Final coding comparison

| Mode | Verified tasks before → after | Uncached input before → after | Change | Repeat searches before → after | Repeat inspections before → after |
|---|---:|---:|---:|---:|---:|
| Fixed retrieval | 12/12 → 12/12 | 227,818 → 228,508 | +0.3% | 2 → 0 | 4 → 0 |
| MemCon | 12/12 → 12/12 | 238,405 → 222,918 | −6.5% | 4 → 0 | 5 → 0 |
| MemCon + Laya | 11/12 → 12/12 | 181,145 → 185,143 | +2.2% | 3 → 0 | 4 → 0 |
| MemCon + Laya + DDD | 12/12 → 12/12 | 277,283 → 232,779 | −16.1% | 0 → 0 | 0 → 0 |
| All modes | 47/48 → 48/48 | 924,651 → 869,348 | −6.0% | 9 → 0 | 13 → 0 |

All 36 revised trials that needed project memory received every required rule. Each of the 13 further searches began while a required rule was still missing.
On the 12 self-contained trials, memory searches changed from 3 to 0.
Memory submissions on those trials changed from 12 to 0.

| Suite | Total input before → after | Cached share before → after | Uncached input before → after | Change |
|---|---:|---:|---:|---:|
| Print | 2,346,983 → 1,953,465 | 88.0% → 85.3% | 282,727 → 287,673 | +1.7% |
| Library | 2,326,128 → 1,648,869 | 86.3% → 83.0% | 317,552 → 281,061 | −11.5% |
| Dispatch | 2,647,572 → 2,230,854 | 87.7% → 86.5% | 324,372 → 300,614 | −7.3% |
| All suites | 7,320,683 → 5,833,188 | 87.4% → 85.1% | 924,651 → 869,348 | −6.0% |

Total input fell in every mode. Fixed retrieval and MemCon + Laya had smaller cached shares, and their uncached totals rose. MemCon + Laya used 6.3% fewer uncached tokens per verified success.

On print tasks, DDD used 72,346 uncached tokens, down from 78,466. Across all modes, print used 393,518 fewer input tokens and received 398,464 fewer cached tokens. The difference added 4,946 uncached tokens. Turn totals do not identify individual cache decisions.

## Retrieval and same-project reuse

| Mode | Exact retrieval before → after | Extra records before → after | Missing records before → after | Fresh-session transfer |
|---|---:|---:|---:|---:|
| Fixed retrieval | 3/8 → 8/8 | 7 → 0 | 0 → 0 | Passed |
| MemCon | 3/8 → 8/8 | 5 → 0 | 2 → 0 | Passed |
| MemCon + Laya | 8/8 → 8/8 | 0 → 0 | 0 → 0 | Passed |
| MemCon + Laya + DDD | 8/8 → 8/8 | 0 → 0 | 0 → 0 | Passed |

The museum fixture compares complete record sets. An extra record or a missing record fails the case.
The transfer check starts with an empty store. One Codex session implements settlement, and an independent check verifies the proposed rule.
A fresh session uses the rule for a preview feature in another worktree of the same repository. The check then replaces the rule and verifies retrieval.

All 44 automated tests passed. A final correction reapplies the byte budget when rules-only MemCon replays an earlier lookup with explicit domain tags.
The coding runs contained zero rules-only coverage events. A regression test, all 32 retrieval cases, and a fresh rules-only transfer check exercised the shipped code.

## First coding comparison

| Mode | Verified tasks before → after | Uncached input before → after | Change | Repeat searches before → after | Repeat inspections before → after |
|---|---:|---:|---:|---:|---:|
| Fixed retrieval | 12/12 → 12/12 | 269,084 → 210,926 | −21.6% | 6 → 0 | 3 → 0 |
| MemCon | 12/12 → 12/12 | 267,292 → 216,512 | −19.0% | 3 → 0 | 5 → 0 |
| MemCon + Laya | 11/12 → 12/12 | 301,488 → 288,496 | −4.3% | 10 → 0 | 7 → 0 |
| MemCon + Laya + DDD | 12/12 → 12/12 | 203,858 → 222,609 | +9.2% | 0 → 0 | 0 → 0 |
| All modes | 47/48 → 48/48 | 1,041,722 → 938,543 | −9.9% | 19 → 0 | 15 → 0 |

The first revision prioritized verified example references, suppressed duplicate evidence, and shared stable instructions across all four modes.
The rules-only museum check missed both records in a request that named two domains. An intermediate correction supplied both but returned an extra record for a single domain.
The final revision honors both single-domain and multiple-domain tags. It also directs Codex to read the named files together and omit routine edits from memory submissions.

## Method and limits

Each comparison ran 12 distinct tasks per version and mode. Each task used a fresh local Codex session and worktree.
Both comparisons used the previous release as their baseline. The final comparison reversed which version ran first in each of the 12 mode and suite pairs.
The baseline source fingerprints matched the previous cache evaluation. Each paired run used the same fixture, commit timestamp, model, and CLI version.
The local CLI used `gpt-6.2-sol`. Each Laya trial used the pinned local classifier. The fixed and rules-only trials used the rules classifier.
Print checked 211 inputs per coding trial. Library and dispatch each checked 213. The evaluator checked types and values.
The evaluator verified each trace hash and its reported usage. It counted searches and inspections that began after Codex had received all required rules.
Uncached input equals total input minus cached input. Totals include failed trials. Readiness checks and local retrieval tests are separate.
Each version ran each task once per comparison. The same 12 tasks recur across modes. Cache usage can vary between fresh sessions.
The two revisions used different instructions. Their results appear separately. The coding totals cover the four memory-enabled modes.
The evidence includes per-task usage, tool counts, source fingerprints, execution order, and trace hashes. [Benchmark data](all-modes.json)
