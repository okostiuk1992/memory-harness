# SDE-bench replay of the margin freeze

Date: 2026-11-29. This is an offline replay with no agent runs.
The data is in `results/sdebench-freeze-replay-2026-11-29.json`.

## Goal

Find the SDE-bench deliveries that the freeze `frozen/guarded-margin-2026-11-29` changes.
C1, C2, and G1 ran with one record on the first lookup. The new freeze adds the records within a score margin of 1.25.

## Method

- `runs/sdebench-freeze-replay-2026-11-29.py` copies each kept project-memory store of C1, C2, and G1.
- For each copy, it reruns the recorded first query of the target task through `Store.recall` with the installed freeze.
- It compares the delivered record IDs with the first recorded event of the target task.
- Harness `3d69464`, mem-construct `a75879f`. The mem-construct checkout had formatting changes in two test files.

## Results

| Run and arm | Stores | Changed deliveries |
|---|---|---|
| C1, project-memory | 122 | 0 |
| C2, project-memory | 123 | 0 |
| G1, gated | 15 | 0 |
| G1, ungated | 15 | 5 |
| All | 275 | 5 |

The 5 changed deliveries are the 5 attempts of `boltons-sched-history-001` in the ungated arm of G1:

- The recorded delivery is record 416. It is the wrong note of G1, which says that submission time breaks priority ties.
- The new delivery is record 416, then record 1. Record 1 is the commit decision of the task, which says that the shorter `est_runtime` wins a tie.
- The delivery grows from 588 to 1,169 bytes. Record 416 stays first.

## Findings

- C1, C2, and the gated arm of G1 deliver the same records with the new freeze. They describe the new freeze exactly.
- The only change is in the ungated arm of G1. That arm turns off the gate, which the shipped configuration keeps.
- In that arm, the margin adds the correct decision next to the wrong note.
- These are the 5 lookups that `results/sdebench-margin-2026-11-28.md` counted for margin 1.25.
- A live SDE-bench run of the new freeze is not necessary for the shipped configuration.
