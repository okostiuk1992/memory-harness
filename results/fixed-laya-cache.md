# Fixed retrieval, MemCon + Laya, and Codex cache usage

## Final coding comparison

| Mode | Verified tasks before → after | Uncached input before → after | Change | Cached share before → after | Repeat searches before → after | Repeat inspections before → after |
|---|---:|---:|---:|---:|---:|---:|
| Fixed retrieval | 24/24 → 24/24 | 534,063 → 445,758 | −16.5% | 81.8% → 83.6% | 0 → 0 | 0 → 0 |
| MemCon + Laya | 24/24 → 24/24 | 439,733 → 409,551 | −6.9% | 85.7% → 84.3% | 0 → 0 | 0 → 0 |
| Both modes | 48/48 → 48/48 | 973,796 → 855,309 | −12.2% | 83.8% → 84.0% | 0 → 0 | 0 → 0 |

| Mode | Round 1 uncached input before → after | Round 2 uncached input before → after | Required rules present at startup before → after | Full guidance copies in shell output before → after |
|---|---:|---:|---:|---:|
| Fixed retrieval | 235,776 → 249,599 | 298,287 → 196,159 | 12/18 → 16/18 | 24 → 6 |
| MemCon + Laya | 223,090 → 204,216 | 216,643 → 205,335 | 12/18 → 16/18 | 23 → 6 |

Total input fell from 5,995,364 to 5,339,533 tokens. Shell output fell from 1,057,208 to 528,581 bytes.
Follow-up searches fell from 12 to four. Each of the four supplied a missing rule. Codex received every required rule on all 36 revised trials that needed memory.

Fixed retrieval used less uncached input on 10 of 12 distinct tasks across both rounds. Its first round cost 5.9% more, and its second cost 34.2% less.
Laya used less uncached input in both rounds and on eight of 12 distinct tasks. Its total input fell 14.8%, which offset the lower cached share.

## Why the previous comparison showed fewer cached tokens

| Prior comparison | Total input removed | Cached input removed | Additional uncached input | Cached share before → after |
|---|---:|---:|---:|---:|
| Fixed retrieval | 269,518 | 270,208 | 690 | 87.1% → 84.8% |
| MemCon + Laya | 307,426 | 311,424 | 3,998 | 89.8% → 87.4% |

The prior revision removed tool calls and reduced total input. Cached input fell slightly more than total input, which accounts for the uncached increases.
Both modes still returned the full 15,308-byte base guidance through shell output in all 24 revised trials. Commands that read instruction files accounted for over 99% of shell output bytes. Some commands also read project files.
The CLI reports cached tokens per completed turn. The traces cannot identify the number of cache hits or establish a server-side cause. [Previous four-mode comparison](all-modes.md)

## Changes and controls

When a task names a small reference document, the harness checks for one unambiguous identifier. It adds that identifier to retrieval only when an active verified example matches it exactly.
The prompt hook and headless runner use the same lookup. The task prompt and stored query exclude the document contents.
When initial retrieval returns a verified rule, the headless runner checks whether the user's override explicitly requires the base guidance. If so, it supplies that file in the user message. Other tasks use normal instruction discovery.
The first candidate supplied the base guidance on every fixed and Laya task. Its two-round comparison passed all 48 revised trials with zero repeat searches or inspections.

| First candidate | Uncached input before → after | Change |
|---|---:|---:|
| Fixed retrieval | 450,528 → 438,773 | −2.6% |
| MemCon + Laya | 437,777 → 465,469 | +6.3% |

On the six self-contained trials per mode, unconditional guidance added 16,208 uncached tokens for fixed retrieval and 40,342 for Laya.
A separate read-only control repeated one verified question from the same directory. Each arm had four identical harness inputs. All eight responses were correct.
The control used 46,043 uncached tokens with normal discovery and 43,424 with guidance at startup. All four normal sessions read files through the shell. All four startup sessions answered without a shell command.
The control isolates the guidance change for one question. It does not predict costs for coding tasks.

## Verification and limits

Each version ran 12 distinct tasks twice per mode. Each trial used a fresh local Sol 6.2 session and worktree. The second round reversed the version order for each mode and suite.
Both versions used the same fixtures, commit timestamp, CLI, and model. All Laya tasks used the pinned local classifier. Individual cache routing was outside experimental control.
The baseline matched the shipped source fingerprints from the previous report. The evaluator verified trace hashes, usage, and independent code checks across 211 or 213 inputs per task.
All 48 automated tests passed. Both modes returned the exact records on all eight retrieval cases. Both passed fresh-session rule transfer and corrected-rule recall.
The coding totals exclude readiness checks and the read-only control. The evidence includes both candidate comparisons, per-task usage, execution order, source fingerprints, and trace hashes. [Benchmark evidence](fixed-laya-cache.json)
