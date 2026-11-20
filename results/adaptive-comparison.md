# Adaptive project memory evaluation

The local Codex CLI ran Sol 6.2 in fresh Git worktrees. Each configuration received the same four print tasks and eight project rules. Two tasks needed one domain. One needed two domains. One needed no memory.

| Configuration | Hidden checks passed | Initial records | Initial context bytes | Total input tokens | Uncached input tokens | Uncached input per success |
|---|---:|---:|---:|---:|---:|---:|
| Previous MemCon + Laya | 4/4 | 6 | 2,050 | 680,902 | 120,518 | 30,130 |
| Revised MemCon + Laya | 4/4 | 5 | 1,927 | 608,653 | 89,997 | 22,499 |
| Previous MemCon + Laya + DDD | 4/4 | 6 | 2,045 | 695,728 | 91,184 | 22,796 |
| Revised MemCon + Laya + DDD | 4/4 | 5 | 1,927 | 550,286 | 88,334 | 22,084 |
| Fixed retrieval with verified examples | 4/4 | 8 | 2,350 | 582,303 | 76,319 | 19,080 |

The context byte count includes the task ID, memory instructions, verified examples when available, and source revisions. Total input includes cached tokens. The cost per success includes all attempts.

Earlier runs on a dispatch project exposed an ambiguity between the verb “return” and the Returns domain. The print project tested the revised ranking. Two subsequent changes preserved cross-domain coverage for synonyms and shortened the prompt. The release column values come from the final live comparison. The machine-readable results also include all 60 earlier development and print trials.

The verified examples and other changes were evaluated together. Fixed retrieval received the same verified examples as the revised modes. The original implementations used verified claims without a separate example field. Four distinct tasks give limited evidence about other projects.

Neither revised mode needed a follow-up search in the release comparison. Unit tests verify the policy preference for lower measured usage at equal verified success rates.

Revised MemCon + Laya delivered every expected record at task start on 3 of 3 tasks that needed memory. The classifier used the fallback on 0 tasks.

Revised MemCon + Laya + DDD delivered every expected record at task start on 3 of 3 tasks that needed memory. The classifier used the fallback on 0 tasks.

The classifier comparison alternated the order of the two modes on eight labeled prompts. [Classifier timings](adaptive-classifier.json)

Two separate Codex sessions verified, retrieved, and applied the refund rule. [Readiness check](adaptive-readiness.json)

Per-task results include tool usage, retrieval IDs, cache counts, source fingerprints, and trace hashes. [Machine-readable results](adaptive-comparison.json)
