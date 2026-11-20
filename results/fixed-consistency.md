# Fixed retrieval consistency in local Codex

The revised fixed retrieval used less uncached input in both rounds against the previous release. Both versions passed every coding trial.

| Round | Previous uncached input | Revised uncached input | Tokens saved | Reduction | Tasks passed per version | Repeat searches per version |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 243,929 | 212,880 | 31,049 | 12.7% | 12/12 | 0 |
| 2 | 249,361 | 228,169 | 21,192 | 8.5% | 12/12 | 0 |
| **Both** | **493,290** | **441,049** | **52,241** | **10.6%** | **24/24** | **0** |

Total input fell by 74,129 tokens. Cached input fell by 21,888. The cached share rose from 81.3% to 82.8%.
The revised version saved tokens in 16 of 24 paired trials. Across both rounds, library saved 42,590 tokens and dispatch saved 15,124.
Print used 5,473 more tokens (+3.5%) despite sending fewer records and making five fewer shell calls.

All required rules arrived at startup on 18/18 revised trials that needed memory, up from 16/18. The two dispatch handoffs no longer needed follow-up searches.
Extra startup records fell from six to two. Both versions made zero repeat inspections.
Shell output contained the complete starting source file in 24/24 earlier trials and 0/24 revised trials. Total shell commands rose from 76 to 78.

## Why uncached input rose 5.9% in the earlier first round

Total input fell by 132,225 tokens. Cached input fell by 146,048 tokens. The difference added 13,823 uncached tokens, from 235,776 to 249,599.

| Earlier first round | Uncached input before | Uncached input after | Change |
|---|---:|---:|---:|
| Library | 109,840 | 62,505 | −47,335 |
| Dispatch | 55,497 | 95,914 | +40,417 |
| Print | 70,439 | 91,180 | +20,741 |

Dispatch used 17 shell commands across four tasks, up from 12. Its handoff received a Billing rule at startup and needed another search for the Dispatch rule.
Print made zero memory calls in either version. Its stock task received the same two records and made four shell calls in both versions.
The stock task used 22,837 more uncached tokens in the first round and 29,799 fewer in the second.
The CLI reports total and cached tokens for each completed turn. It does not identify the server's reason for a cache miss. [Earlier comparison](fixed-laya-cache.md)

## What changed

Fixed retrieval now checks a named contract for a distinctive phrase when the contract has no example identifier.
A unique active rule with a confirmed example can match “outbound lane tag” to “outbound lane tags.” The startup packet identifies that rule for Codex.
For tasks that name one scope, fixed retrieval can omit a second rule from an unrelated domain when its matching words add no information.
The print stock and approval tasks now receive one rule each. The combined job still receives both required rules.
The headless runner can also supply the current contents of a small tracked source file when the request explicitly names it for editing.

## Method

Each round used 12 distinct coding tasks across library, dispatch, and print. Both versions ran each task in fresh local Codex sessions with `gpt-6.2-sol`.
Each task pair ran consecutively within its suite. The first version alternated by task and reversed in the second round. The three suites ran concurrently.
Both versions used the same prompts, fixture code, commit timestamp, and independent code checks. Each trial checked 211 or 213 inputs.
A repeat search or inspection starts after Codex already has every rule required by the task.
Uncached input equals total input minus cached input. The two rounds repeated the same tasks, and server cache placement was outside experimental control.

An earlier candidate used the source snapshot and exact phrase matching. It missed the singular dispatch phrase and retained the extra print rules.
It passed all 24 coding trials with zero repeat searches or inspections. Its uncached input rose from 206,540 to 208,208 in round one and from 239,432 to 258,008 in round two.

All 52 automated tests passed. Both versions retrieved the expected records in all eight separate retrieval cases.
Fresh Codex sessions also passed the rule transfer and correction checks on the revised version.
The evidence includes both candidate comparisons, per-task token counts, execution order, source fingerprints, and verified trace hashes. [Benchmark evidence](fixed-consistency.json)
