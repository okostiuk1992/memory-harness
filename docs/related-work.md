# Related work and open gaps

This page compares the harness with the published methods that it adapts or measures. It also lists the gaps that the recorded evaluations do not cover. Section references describe the code in `src/project_memory`.

## MemCon

Source: Jiang et al., "Memory as a Controlled Process: Learned Adaptive Memory Management for LLM Agents", [arXiv:2607.13591](https://arxiv.org/abs/2607.13591). Code: [MemCon](https://github.com/ericjiang18/MemCon).

MemCon models memory operations as a Markov decision process. A tabular contextual bandit with UCB exploration selects one memory action at each step. The controller learns from a binary verdict after each task and makes no extra model calls.

| Component | MemCon paper | This harness |
|---|---|---|
| Action selection | UCB with c = 1.4. Unvisited actions receive an infinite bonus. | Not used since 2026-12-13. Each lookup sends the best record and the records within a score margin, with no policy choice. Until then, follow-up searches used the same UCB rule. |
| State | Goal type, step phase, stuck flag, held objects, visited locations, memory size, plan availability, cold or warm phase. | Until 2026-12-13: task kind, search count (capped at 2), stuck flag, memory size, mode and multi-domain coverage. The store still records the state of each lookup. |
| Actions | Three retrieval depths, insight-only retrieval, plan injection, re-retrieval, consolidate, forget, no-op. | Each lookup: the records within the score margin, one record per domain, or a skip when the ranking finds nothing. A stuck search: a retry with up to two records. Until 2026-12-13, a follow-up search also chose one, two, or three records, procedure ranking, consolidate, or forget. |
| Reward | +1 on success, −0.5 on failure, plus 0.3 × max(0, 1 − T/30), where T counts environment steps. | Not used since 2026-12-13. Until then, the same formula, where T was the mean uncached input of the action and T_max the largest mean among the compared actions. |
| Credit | Each decision in the task receives the reward, discounted by 0.9 for each step back from the end. | Not used since 2026-12-13. Until then, each action of the task got the verdict once, without a discount. |
| Plan reuse | A successful trajectory becomes a template for its goal type. | Not used since 2026-12-13. Until then, verified `procedure` records could receive a ranking bonus. No benchmark exercised them. |

### Gaps

- **Learning horizon.** The paper reports convergence in about 30 episodes per state. In six recorded 100-task runs, the depth policy did not settle. Each run had two policy states, with 34 to 59 judged tasks each. Almost every task passed at each depth, so only the cost term separated the depths. `results/policy-learning-2026-11-27.md` gives the analysis.
- **Efficiency term.** With the same first deliveries, two simultaneous runs differed by 8.3% and 11.7% in uncached input (`results/finalist-screens.md`). In the six long runs, the value spread between depths was only 0.04 to 0.08. So the cost term measured noise more than depth.
- **State features.** The harness omits plan availability and the cold or warm phase. Both are cheap to compute from the store.
- **Maintenance actions.** Recall already skips superseded records, and ranking already removes duplicate evidence. Thus `forget` and `consolidate` rarely change the records that Codex receives. Since 2026-12-13, no lookup runs them.
- **Replication.** The paper runner has completed one task per cell. The pinned loader has 60 PDDL tasks, and the paper uses 100. The QA runner does not browse the web or load GAIA attachments. Thus GAIA and WebWalkerQA scores are not comparable with the paper.

## Laya

Source: [Laya](https://github.com/NandhaKishorM/laya) with the [typed-decisions checkpoint](https://huggingface.co/convaiinnovations/laya-typed-decisions).

Laya answers typed questions about text in one forward pass. The harness asks one `choice` question for the task kind. In `domain` mode, it also asks one `noul` question for each top-level domain and one `choice` question for the subdomain.

The Laya documentation states three points that affect the harness:

- The shipped checkpoints are over-confident. Users must fit temperatures and abstain thresholds on their own held-out data.
- A preloaded CPU call takes about 193 to 464 ms. The harness recorded 1.7 to 28 seconds in the local classifier run and about 120 to 415 ms in the later comparison.
- Laya accepts `device="mps"` on Apple silicon. Set `MEMORY_LAYA_DEVICE` to test it.

### Measured contribution

On the original eight prompts, the keyword rules alone label all eight kinds and seven of eight scopes correctly. Laya labeled seven of eight kinds correctly. For five of its seven correct scopes, Laya returned `unknown` and a catalog alias supplied the scope. Thus these prompts show no gain from the model.

The original prompts start with a kind verb and name a catalog domain. The `heldout` suite in `benchmarks/classification.py` removes these cues. The keyword rules label zero of ten kinds and two of ten scopes correctly on it. Run the suite with the worker to measure whether Laya adds value. If it does not, the `rules` classifier removes an 842 MB model and the worker process.

## G-Memory

Source: Zhang et al., "G-Memory: Tracing Hierarchical Memory for Multi-Agent Systems", NeurIPS 2025, [arXiv:2506.07398](https://arxiv.org/abs/2506.07398).

G-Memory keeps three linked graphs. An insight graph holds general lessons. A query graph links similar tasks. An interaction graph holds condensed trajectories. A new query retrieves both general insights and specific trajectories.

The harness uses G-Memory only as a baseline in the paper runner. It stores verified atomic claims and has no insight layer. Two parts of G-Memory transfer to the harness:

- **Insights from failures.** The coding traces show the same failure three times. Each time, the generated code called an unchanged settlement or refund helper in a fresh checkout. The `pitfall` kind can now record this cause after verification.
- **Links between tasks and records.** The `stats` command now counts the judged tasks that received each record. A ranking that uses these counts is not implemented.

## ReasoningBank and verified memory

Source: Ouyang et al., "ReasoningBank: Scaling Agent Self-Evolving with Reasoning Memory", ICLR 2026, [arXiv:2509.25140](https://arxiv.org/abs/2509.25140).

ReasoningBank distills strategies from successful and failed trajectories. A model judges each outcome. A later budget-constrained study of web agents found that over half of the success-labeled entries on Shopping tasks came from failed trajectories ([arXiv:2606.15017](https://arxiv.org/abs/2606.15017)). The harness admits a record only after a verifier or a user confirms it. This rule prevents that contamination. Automatic extraction of pitfalls from failed traces is not implemented. Any such extraction must keep the verification step.

## Typed decision models

Source: Azizi et al., "Labels Override Definitions in Jev-Style Typed Decision Models", [arXiv:2610.02586](https://arxiv.org/abs/2610.02586).

Jev is a closed typed decision model. Laya, Von, and several other open models follow the same approach. A model receives text and typed questions, and it scores each option in one forward pass. The paper reports that Laya follows option labels more than option definitions. For the Laya typed-decisions checkpoint, removing every definition left accuracy almost unchanged. Neutral labels such as A and B raised its accuracy by about 0.15. The authors trace the effect to how Laya renders each option as a label and a definition.

The harness asks Laya for the task class with the labels `fix`, `feature`, and others. Each definition is a short keyword list. The model screen therefore adds two in-process Laya arms. Both use sentence definitions. One arm keeps the task-class labels, and the other uses neutral labels A to F. The weights stay the same, so a difference comes from the labels.

## VibeMemBench and external systems

Source: Fan et al., "VibeMemBench: Evaluating Memory Systems for Coding Agents on Real Repository Coding Tasks", [arXiv:2609.23570](https://arxiv.org/abs/2609.23570).

VibeMemBench has 111 coding targets from 90 repositories and 3,634 earlier trajectories from the same repositories. It scores memory by the downstream coding result. It does not supply gold retrieval labels. The component screens therefore use the labeled synthetic fixture. VibeMemBench measures the frozen configuration against external systems.

The harness already runs Hindsight on three VibeMemBench cases. The planned external comparison adds Mem0, Letta, Zep, and three plain baselines: no memory, the full history in context, and a hand-written notes file. One study of conversational memory reports that memory agents often fail to surpass full-context baselines ([arXiv:2603.23160](https://arxiv.org/abs/2603.23160)). The full-history baseline tests that claim for coding work.

## Component screens

[Component screens](../results/screen.md) record the offline stage. On the labeled fixture, no lexical arm completes a paraphrase query, and no arm abstains on related tasks that need no memory. Module names as weak domain evidence raise shipped domain retrieval to the true-domain bound. At project scale, exact vector search costs milliseconds, so the index choice depends on operations. The embedder, fusion, qualifier, and abstention arms need local models and are pending.

## Open work

The items below need live Codex runs or a design decision. They are in order of expected value.

1. Closed. MemConstruct removed the adaptive policy on 2026-12-13. Almost every interactive verdict is a pass, so the policy had no signal.
2. Run each condition at least three times. Compare the reports with `benchmarks/stats.py`.
3. Run `benchmarks/classification.py --suite heldout --compare` with the worker. Keep Laya only if it fixes more cases than it breaks.
4. Freeze the retrieval heuristics. Then evaluate them on suites that another person writes.
5. Done. The reward uses uncached input.
6. Done. From 2026-11-28 to 2026-12-13, the UCB rule selected only follow-up actions. MemConstruct then removed it.
