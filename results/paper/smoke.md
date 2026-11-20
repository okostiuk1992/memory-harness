# MemCon paper workloads with Codex Sol 6.2

The smoke phase used `gpt-6.2-sol` and MemCon commit `aa15afc9406aab8854b957ebfea08816997de882`.

| Workload | Tasks per condition | Empty | G-Memory | MemCon |
|---|---:|---:|---:|---:|
| alfworld | 1 | 1 | 1 | 1 |
| pddl | 1 | 1 | 1 | 1 |
| sciworld | 1 | 0 | 0 | 1 |
| triviaqa | 1 | 1 | 0 | 0 |
| webwalkerqa | 1 | 0.4783 | 0.4783 | 0.4348 |
| gaia | 1 | 0 | 0 | 0 |

Interactive scores show the share of tasks that succeeded. QA scores use the upstream answer scorer.
Each smoke cell starts with an empty store and runs one task. Scores from this phase cannot measure learning across tasks.
The pinned PDDL loader enumerates 60 tasks. The paper specifies 100. The full PDDL phase requires the published split.
The released QA runner uses the bundled prompts. Web browsing and attachment processing are outside this runner.

The 18 smoke tasks used 135 model requests and 3,147,560 input tokens, including cached tokens.
At the observed first-task rates, the full comparison would use approximately 376 million input tokens. Task lengths and memory growth can change that estimate.
The full comparison remains pending. [Run manifest and token counts](smoke.json) · [Runtime and data versions](environment.json)
