# Reusing verified domain rules in Codex

The revised DDD mode made zero repeat memory calls across 24 live trials. The previous version made 10 repeat searches and 14 repeat inspections. The revised version passed all 24 tasks. Total input fell 8.4%, and total uncached input rose 2.5%.

The DDD prompt identifies each verified rule's domain and confirmed example. When a rule covers the requirement, Codex proceeds to implementation and tests. The recall tool gives the same guidance after a successful search. Missing requirements, contract changes, conflicting evidence, and requests for verification history can still require another call.

## Measurement

Each pair compared the previous DDD installation with the revised installation using local `gpt-6.2-sol` and the same pinned Laya checkpoint. Each task ran in a fresh Codex session and Git worktree. Each four-task run started with its own store. The fixture set the required record IDs before scoring the trace.

The evaluator counted a repeat when Codex started a recall or inspection after it had received every required rule. A rule could arrive in the initial context, a recall result, or an inspection of an active record. Calls already in progress and tasks requiring no memory contributed no repeats. All task attempts contributed to token totals, including unsuccessful attempts.

The library and dispatch suites included domain changes, exact example references, corrected rules, and self-contained tasks. Each verifier checked the type and value on 213 inputs per task. The print suite included a task that required two different rules. Its verifier checked 211 inputs per task.

## Results

| Suite | Verified tasks before → after | Repeat searches before → after | Repeat inspections before → after | Uncached input before → after |
|---|---:|---:|---:|---:|
| Library | 8/8 → 8/8 | 1 → 0 | 3 → 0 | 170,743 → 130,623 |
| Dispatch | 7/8 → 8/8 | 9 → 0 | 11 → 0 | 252,489 → 218,077 |
| Print | 8/8 → 8/8 | 0 → 0 | 0 → 0 | 171,962 → 261,620 |
| **All** | **23/24 → 24/24** | **10 → 0** | **14 → 0** | **595,194 → 610,320** |

Across the library and dispatch tasks, uncached input fell from 423,232 to 348,700 tokens, a 17.6% reduction. Four trials involved a corrected rule. Codex made 21 repeat calls on those trials before the change and zero afterward. The revised mode received every required rule on all 18 trials that needed memory.

Neither version repeated a lookup on the print tasks. Print input increased 1.5%, and the number of cached input tokens fell from 859,776 to 785,408. The initial print run showed a large cache difference. A second pair reversed execution order. Both runs appear in the totals.

Across all suites, input fell from 3,685,242 to 3,376,912 tokens. Output fell from 11,141 to 10,509 tokens. Uncached input per verified success fell from 25,878 to 25,430 tokens. Each suite contained four distinct tasks and ran twice per version with opposite execution orders. These runs cannot establish a general reduction in uncached usage. [Per-trial usage and trace hashes](rule-reuse.json)

## Independent checks

Both installations retrieved exactly the required records on all eight museum scenarios. Both used local Laya throughout. All 36 automated tests passed.

The first readiness run exposed a verifier error. Codex submitted a correct settlement rule and a 35-to-34 boundary example. The verifier required the word “round” and rejected the claim's equivalent wording. The revised verifier also checks a submitted boundary example against the fixture's formula. It still verifies the implementation independently before admitting the canonical rule. With the corrected verifier, separate fresh sessions in both installations passed settlement, preview, and replacement checks.
