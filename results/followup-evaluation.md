# Project memory retrieval and token usage

Both revised adaptive modes returned exactly the required records on all eight museum scenarios. Both also passed all four live library tasks. The DDD mode used more uncached Codex input on the library tasks despite sending less memory context.

## Live Codex tasks

The local Codex CLI ran `gpt-6.2-sol` in a fresh worktree for each task. Each implementation used the same library fixture and pinned Laya checkpoint. One task changed domains after Codex read a file. Two tasks referenced a verified example, including one whose rule had changed. One task required no memory. The independent verifier checked the result type and value on 213 inputs per task.

| Implementation | Tasks passed | Required rule recalled | Initial context bytes | Follow-up searches | Total input tokens | Uncached input tokens |
|---|---:|---:|---:|---:|---:|---:|
| Previous fixed | 4/4 | 3/3 | 2,185 | 2 | 624,090 | 97,498 |
| Revised fixed | 4/4 | 3/3 | 2,200 | 2 | 547,414 | 89,174 |
| Previous MemCon + Laya | 4/4 | 3/3 | 1,575 | 3 | 619,396 | 121,604 |
| Revised MemCon + Laya | 4/4 | 3/3 | 1,333 | 4 | 620,049 | 86,161 |
| Previous MemCon + Laya + DDD | 4/4 | 2/3 | 1,575 | 4 | 640,272 | 64,400 |
| Revised MemCon + Laya + DDD | 4/4 | 3/3 | 1,326 | 6 | 739,843 | 92,035 |

The previous DDD implementation missed the downstream rule on every recall. Codex still solved that task by inspecting five records individually. Revised DDD returned the downstream rule on the first follow-up. Both revised adaptive modes started the self-contained task with zero records. Fixed retrieval supplied two.

On the corrected-rule task, revised DDD returned the current rule at the start and on three subsequent searches. That task used 47,279 uncached input tokens, compared with 16,526 previously. Across the four tasks, revised DDD sent 3,830 bytes through recall and inspection tools, down from 5,777. Codex usage also includes tools, repeated input, and cache effects.

Each final configuration ran once on each task. The dispatch and library fixtures informed development. The museum fixture below evaluated the frozen implementation independently. The JSON includes earlier dispatch and library runs, source fingerprints, cache counts, tool calls, and trace hashes. [Evaluation data](followup-evaluation.json)

## Independent retrieval check

The museum fixture uses eight contracts across Loans, Conservation, and Exhibitions. It checks two ordinary lookups, two example keys, one domain change, one joint lookup, and two tasks needing no records. One example key identifies a replacement rule. The evaluator checks the final search against the complete expected set. It records extra and missing records separately.

| Mode | Exact sets before | Exact sets after | Missing records before → after | Extra records before → after |
|---|---:|---:|---:|---:|
| Fixed | 1/8 | 3/8 | 2 → 0 | 7 → 7 |
| MemCon + Laya | 5/8 | 8/8 | 2 → 0 | 1 → 0 |
| MemCon + Laya + DDD | 4/8 | 8/8 | 3 → 0 | 2 → 0 |

Each mode used a fresh store. The evaluator issued no task verdicts. Both adaptive modes used local Laya without a fallback. This check measures retrieval quality without incurring Codex tokens.

## Project history and readiness

Each local benchmark run used 2,000 synthetic rules and 240 distinct tasks. Each task looked up one unique key, checked the returned ID, and recorded a successful verdict. The table reports the median of three run medians. It excludes classification and Codex execution.

| Local operation | Previous median | Revised median |
|---|---:|---:|
| Recall one rule | 5.110 ms | 0.183 ms |
| Record a verified verdict | 0.938 ms | 0.065 ms |

In a separate readiness check, one Codex session fixed refund settlement. A fresh session retrieved the verified settlement rule and used it for refund previews. Both functions produced the expected result for all 211 amounts. After a contract change, recall returned the replacement rule.

All 31 automated tests passed. Sixteen test methods failed against the previous implementation. Coverage includes a real MCP client, linked worktrees, clone isolation, concurrent corrections, and retries after verification. One test also exercises adaptive exploration with synthetic costs and independently checks that both required records arrived.
