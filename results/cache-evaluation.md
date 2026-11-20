# DDD memory prompts and Codex cache usage

The revised DDD runner used **19.3% fewer uncached input tokens** across the matched coding trials. Both versions passed all 24 trials. The revised version made zero repeat searches and zero repeat inspections after receiving the required rules.

## Matched rerun

| Suite | Uncached input before | Uncached input after | Change | Cached share before → after | Accuracy before → after |
|---|---:|---:|---:|---:|---:|
| Print | 264,011 | 175,738 | −33.4% | 77.2% → 83.9% | 8/8 → 8/8 |
| Library | 148,889 | 143,677 | −3.5% | 87.6% → 85.9% | 8/8 → 8/8 |
| Dispatch | 194,042 | 170,593 | −12.1% | 85.9% → 85.7% | 8/8 → 8/8 |
| **All** | **606,942** | **490,008** | **−19.3%** | **83.8% → 85.2%** | **24/24 → 24/24** |

Total input fell from 3,737,438 to 3,303,576 tokens. Print benefited from lower total input and a higher cached share. Library and dispatch used less total input despite slightly lower cached shares. Recorded shell commands fell from 94 to 81 across the three suites.

Both versions made eight memory searches and delivered all required rules on all 18 trials that needed memory. Neither version searched again after receiving all required rules. Inspections after delivery fell from two to zero. Uncached input fell in five of six matched pairs. In the first library pair, it rose from 60,158 to 79,736 tokens.

Each suite ran four distinct tasks twice per version, with the execution order reversed on the second pair. The local Codex CLI used `gpt-6.2-sol` and the pinned local Laya classifier. Each coding task used a fresh session and worktree. Matched fixtures used the same commit timestamp. The baseline matched the previous release's source fingerprints. Each task's independent verifier checked at least 211 inputs.

All 39 automated tests passed. The museum fixture returned the exact required records on all eight scenarios. A separate readiness check passed settlement, cross-session rule reuse, and corrected-rule retrieval. The coding totals exclude readiness and diagnostic calls. [Per-trial evidence](cache-evaluation.json)

## Investigation of the earlier print result

Across the original eight print trials per version, uncached input increased by 89,658 tokens. Total input increased by 15,290 tokens, and cached input decreased by 74,368. Neither version repeated a memory lookup after receiving the required rules.

| Earlier print pair | Cached tokens before | Cached tokens after | Uncached tokens before | Uncached tokens after |
|---|---:|---:|---:|---:|
| Previous version ran first | 424,704 | 343,680 | 85,594 | 170,368 |
| Revised version ran first | 435,072 | 441,728 | 86,368 | 91,252 |

The first pair accounted for 84,774 of the extra uncached tokens. The self-contained task had the same 135-byte memory instruction in all four runs. Its uncached usage increased by 19,609 tokens in the first pair and decreased by 7,309 in the second. The traces also recorded different shell commands and outputs across coding runs.

A separate read-only control repeated one print question four times from the same directory. The harness supplied identical inputs. Each session returned XL and issued the same shell command with identical output. Uncached input ranged from 10,457 to 26,591 tokens. The generated messages varied. Codex reported turn-level usage, which does not identify individual cache hits or explain server-side cache decisions. [Codex non-interactive mode](https://developers.openai.com/codex/noninteractive)

## Implementation

The previous headless runner embedded the task ID, rules, examples, and source revision in developer instructions. Across 12 distinct requests, those instructions shared only their first 24 bytes. The revised runner uses the same 560-byte developer policy for every DDD task. It appends the task ID and verified records to the user message as JSON. Source revisions remain available through inspection.

The policy tells Codex that the initial lookup already ran and that a self-contained task can proceed directly. A matching domain rule or example completes a lookup. The cache can reuse an unchanged input prefix. The byte counts above measure only the instructions supplied by the harness. [OpenAI prompt caching guide](https://developers.openai.com/api/docs/guides/prompt-caching)
