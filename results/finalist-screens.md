# Screens of possible finalist improvements

The frozen finalist is `harness-filenames+minilm-l6-guarded`. These screens test five possible improvements, in order. The user approved all five on 2026-11-24. A screen does not change the frozen configuration. A change needs a separate decision.

Each section names its runs, its evidence, and its result.

## 1. The `gte-small` embedder in the guarded arm

Question: does `gte-small` improve the guarded arm, which used `minilm-l6`?

The first model screen ran before the guard existed, so it had no guarded `gte-small` arm. This screen ran both guarded arms with the current code on the two fixture seeds. Each arm tuned its fallback cutoff on the dev split of its seed. The cutoff of `gte-small` is 0.825.

- Command: `benchmarks/screen_models.py --device mps --embedders minilm-l6 gte-small`, once with the default seed and once with `--seed 2027`.
- Models: from the local cache, with `HF_HUB_OFFLINE=1`.
- Ledger: `results/leaderboard.json`, board `retrieval`, entries last seen at 2026-11-24T08:31:19Z.
- Intervals: paired bootstrap over queries, 10,000 samples, seed 0.

| Fixture and split | Queries | `minilm-l6` exact | `gte-small` exact | Difference | 95% interval |
|---|---:|---:|---:|---:|---:|
| Seed 2026, dev | 121 | 79.3% | 78.5% | −0.8 pts | −4.1 to +1.7 |
| Seed 2026, test | 231 | 79.7% | 82.7% | +3.0 pts | +0.4 to +6.1 |
| Seed 2027, dev | 167 | 86.2% | 88.0% | +1.8 pts | −1.2 to +4.8 |
| Seed 2027, test | 191 | 79.6% | 79.6% | 0.0 pts | −3.1 to +3.1 |

On the seed 2026 test split, `gte-small` won 9 queries and lost 2. On the seed 2027 test split, it won 4 and lost 4.

The current `minilm-l6` guarded arm scores 79.7% on the seed 2026 test split, against 78.8% in the earlier ledger entry. The parent-domain fix of 2026-11-22 explains the change.

Result: no change. The project selects on dev and confirms on a fresh seed. `gte-small` loses on the seed 2026 dev split and gains nothing on the seed 2027 test split. Only one of the four splits shows a gain with an interval above zero.

## 2. More records per lookup on sde-bench

Question: does the finalist find more project decisions when it sends more or smaller records?

On sde-bench, the finalist sent one record per task. One conversation part fills most of the 2,048-byte budget. This screen changed the record size, the budget, and the depth of the first lookup. It ran offline on all 61 tasks, with one lookup that uses the bug report and no agent.

- Command: `benchmarks/sdebench_retrieval.py`, from the runner checkout. The README section "External sde-bench comparison" shows it.
- Settings: `SDEBENCH_RECORD_CHARS`, `SDEBENCH_RECALL_BYTES`, and `SDEBENCH_INITIAL` in `benchmarks/sdebench_store.py`. Each default keeps the frozen behavior.
- Worker: none, as in the sde-bench plan. `MEMORY_SOCKET` named an absent socket.
- Hit: the lookup delivers a record of the decision document.
- Decision delivered: the delivered text holds at least 0.8 of the informative words of the task's `policy`, relative to the whole decision document.

| Arm | Record size | Budget | First lookup | Records per task | Bytes per task | Hit | Decision delivered |
|---|---:|---:|---|---:|---:|---:|---:|
| Frozen | 2,000 | 2,048 | learned | 1.00 | 1,134 | 58 | 39 |
| Larger budget | 2,000 | 8,192 | learned | 1.00 | 1,134 | 58 | 39 |
| Smaller records | 1,000 | 2,048 | learned | 1.00 | 751 | 59 | 34 |
| Smaller records, larger budget | 1,000 | 8,192 | learned | 1.00 | 751 | 59 | 34 |
| Smallest records | 500 | 2,048 | learned | 1.00 | 392 | 60 | 17 |
| Three records | 2,000 | 2,048 | three | 1.77 | 1,729 | 58 | 42 |
| Three records, larger budget | 2,000 | 8,192 | three | 1.77 | 1,729 | 58 | 42 |
| BM25, the runner's baseline | | | top 10 | 10.00 | 19,625 | 60 | 59 |

Decision delivered, by source:

| Arm | History, 28 | Conversation, 27 | Amended conversation, 6 |
|---|---:|---:|---:|
| Frozen | 25 | 12 | 2 |
| Smaller records, 1,000 | 26 | 7 | 1 |
| Three records | 25 | 12 | 5 |
| BM25 | 27 | 26 | 6 |

Paired against the frozen arm, three records delivered the decision on 3 more tasks and on none fewer (95% interval 0 to +7 tasks). Records of 500 characters delivered it on 22 fewer tasks (−30 to −14).

Findings:

- The budget does not limit the finalist. With the learned first lookup, every arm sent exactly one record, also with 8,192 bytes.
- Smaller records find the decision document more often, but they cut the decision apart. The delivered text holds less of it.
- Three records gain only on amended conversations, where a later conversation changes the decision.
- On conversations, the finalist delivers the decision on 12 of 27 tasks, and BM25 with ten records on 26. On most conversation tasks, the decisive turns are not in the finalist's first records. This screen did not measure where the ranking puts them.

Result: no change to the frozen configuration. A larger budget alone does nothing. Three records give a small gain within the budget. Better conversation recall needs a change to the ranking, not to the budget.

## 3. The first-lookup skip rule, run at the same time

Question: does `MEMORY_INITIAL_SKIP=empty` cost more tokens than `learned`, the frozen rule?

With `learned`, the policy can skip the first lookup when the shipped ranking finds a record. With `empty`, it skips only when the ranking finds nothing. An earlier long run of `empty` passed 100 of 100 tasks and became the default on 2026-11-22. Its cost was 33% higher, but that run was a day later than the `learned` run, and the cache of the model provider changed. This screen ran both rules at the same time to measure the cost.

- Command: `benchmarks/live_longrun.py --tasks 100 --seed 0 --max-input-tokens 15000000`, once for each rule. The two runs started 20 seconds apart and ran in parallel.
- Settings: the guarded settings, with `MEMORY_INITIAL_SKIP` set to `learned` or `empty`. The worker ran, so the vector fallback could run.
- Codex: `codex-cli 0.171.0-alpha.13`, the frozen version.
- Outputs: `runs/screen3-skip-learned` and `runs/screen3-skip-empty`. Both runs used the same 100 prompts.
- Interval: bootstrap over tasks, 10,000 samples, seed 0.

| Rule | Passed | Uncached input per passed task | Skipped first lookups | Searches after the start | Cached share of input |
|---|---:|---:|---:|---:|---:|
| `learned`, frozen | 98 of 100 | 24,276 | 24 | 14 | 81.9% |
| `empty`, default | 100 of 100 | 24,192 | 15 | 4 | 80.2% |

The uncached input per passed task changed by −0.3% with `empty` (95% interval −10.1% to +10.3%).

- `learned` failed `t0031` after a skip, and `t0095` after a cover lookup.
- On 9 of the 24 tasks that `learned` skipped, `empty` sent a record.
- On the 47 tasks with the same first delivery, the uncached input differed by +8.3% between the two runs. That is the noise between two simultaneous runs.

Result: the earlier cost increase came from the provider cache, not from the rule. `empty` passed more tasks at the same cost. At the time of this screen, the frozen finalist used `learned`. The last section records the later decision.

## 4. Notes when no domain matches

Question: should the finalist send generated notes when the prompt hook finds no domain?

This screen ran no Codex task. Phase 7 sets the rule: check the deliveries offline, and stop an arm when its context equals the context of an existing arm.

- On VibeMemBench, no domain matched in any of 280 lookups of the frozen or learned arms. These are the Phase 9 lookups of `learned-keywords`, the Phase 7 lookups of `frozen` and `frozen-notes`, and the Hindsight run. Each routing record has the scope `unknown`. The repositories have no domain catalog.
- So a notes fallback sends the notes on every case. Its context equals the `harness-notes` context of Phase 9.
- `harness-notes` already ran 84 live attempts. It verified 60 of 84, against 61 for `learned-keywords` and 58 for `off`. Its cost per fix was +13.5% against `learned-keywords` (95% −6.4% to +39.6%). It failed the Phase 9 gate.
- The proposal for this screen cited 60 of 84 for notes against 51 for frozen. Those Phase 7 notes used the pull requests that changed the files of the fix. A harness cannot know those files. The notes that a harness can build did not do better than `learned-keywords`.
- `frozen-notes` sent the frozen recall and then the notes. It verified 56 of 84, and it cost 19.1% more per fix than the notes alone (95% +0.4% to +46.3%).

Result: no change, and no live run. On a repository without a catalog, the fallback equals an arm that failed its gate. A repository with a catalog can test the fallback on its unlabeled tasks only. The current evidence has no such repository.

## 5. A relevance judge for weak matches only

Question: can the LLM relevance judge keep its gain with fewer calls?

The Phase 8 verifier asks a local model about every delivered record. It keeps a record when the model scores it at least 0.9 for the `needs` question. That added 3.0 pts on the seed 2026 test split, at about 400 ms per lookup. The gated verifier asks the judge only about a weak match. A weak match is a record that holds less than a share `g` of the task's informative words. The screen tuned `g` and the keep cutoff together on dev, and kept them fixed for seed 2027.

- Command: `benchmarks/screen_judges.py --questions needs --gate`. For seed 2027, add `--seed 2027 --gate-share 0.3 --gate-cutoff 0.9 --cutoff 0.9`.
- Judgments: the cached `qwen2.5-7b-instruct` answers of Phase 8, on the deliveries that they judged. The screen made no new model call.
- Tuned on seed 2026 dev: gate 0.30, cutoff 0.900.

| Fixture | Records judged on test | Test exact, guarded | Test exact, judge all | Test exact, gated | Median lookup, gated |
|---|---:|---:|---:|---:|---:|
| Seed 2026 | 156 of 233 | 78.8% | 81.8% | 81.8% | 384 ms |
| Seed 2027 | 142 of 203 | 79.6% | 81.2% | 81.2% | 402 ms |

The gated verifier delivered the same records as the judge of every record on both seeds and both splits. Against the guarded arm, the gain was +3.0 pts on the seed 2026 test split (95% interval +0.4 to +5.6). On seed 2027, it was 0.0 pts on dev (−3.0 to +3.0) and +1.6 pts on test (−1.6 to +4.7).

Findings:

- The gate saves 30% to 33% of the judge calls with no change in the deliveries.
- Most lookups still call the judge, so the median lookup stays at 384 to 402 ms.
- The judge's own gain does not hold on the fresh seed. Phase 8 found the same result.

Result: no change. The gate makes the judge cheaper, but the judge does not give a confirmed gain.

## Summary

| Screen | Change tested | Result |
|---|---|---|
| 1 | `gte-small` embedder in the guarded arm | No confirmed gain |
| 2 | Smaller records, a larger budget, three records on sde-bench | Budget has no effect. Three records: +3 of 61 tasks |
| 3 | `MEMORY_INITIAL_SKIP=empty` at the same time as `learned` | 100 against 98 of 100 passed, at the same cost |
| 4 | Notes when no domain matches | Equals `harness-notes`, which failed its gate |
| 5 | Relevance judge for weak matches only | Same deliveries with 30% fewer calls, but no confirmed gain |

## Refreeze: the first-lookup skip rule

Question: should the frozen finalist change `MEMORY_INITIAL_SKIP` from `learned` to `empty`?

Screen 3 was verified again from its two reports. Each number of its table and its interval agrees with the reports. Both runs have the same 100 prompts, fixture, source files, and `codex-cli 0.171.0-alpha.13`. Only `MEMORY_INITIAL_SKIP` differs.

- `t0031` failed because of the skip rule. `learned` skipped the first lookup. `empty` sent record 3, the expected record, for the same prompt.
- `t0095` did not fail because of the skip rule. Both runs made the same cover lookup. The follow-up search returned one record with `learned` and two with `empty`.

The Phase 4 gate needs no loss of accuracy and a 95% upper bound below +10% for the change in uncached input per verified success. Screen 3 alone did not decide it, so one more pair ran at the same time with `--seed 1`.

- Command: `benchmarks/live_longrun.py --tasks 100 --seed 1 --max-input-tokens 15000000`, once for each rule. The two runs started 20 seconds apart.
- Outputs: `runs/screen3b-skip-learned` and `runs/screen3b-skip-empty`. Source files, fixture, settings, and Codex version equal those of screen 3.
- Interval: `benchmarks/stats.py`, bootstrap over tasks, 10,000 samples, seed 0. The pooled comparison gives each seed its own suite name, so its 200 tasks stay distinct.

| Runs | `learned` passed | `empty` passed | `learned` uncached input per passed task | `empty` uncached input per passed task | Change | 95% interval |
|---|---:|---:|---:|---:|---:|---:|
| Seed 0 | 98 of 100 | 100 of 100 | 24,276 | 24,192 | −0.3% | −10.1% to +10.3% |
| Seed 1 | 100 of 100 | 100 of 100 | 20,489 | 22,482 | +9.7% | −1.9% to +21.6% |
| Pooled | 198 of 200 | 200 of 200 | 22,363 | 23,337 | +4.3% | −3.2% to +12.3% |

- In the seed 1 pair, `learned` skipped 23 first lookups and `empty` 15. `empty` sent a record on 8 of the 23. Searches after the start fell from 10 to 0.
- On the 45 seed 1 tasks with the same first delivery, the uncached input differed by +11.7% between the two runs. For seed 0, this difference was +8.3% on 47 tasks. The noise between two simultaneous runs is as large as the measured change.
- Two earlier runs agree on accuracy. `runs/longrun-guarded` passed 99 of 100 with `learned` and failed `t0038` after a skip. `runs/longrun-guarded-noskip` passed 100 of 100 with `empty`. Those two runs did not run at the same time, so they give no cost comparison.
- `make eval-retrieval` gives 11 of 11 exact deliveries in each mode with both rules, with no missing and no extra record. The result is the same with `MEMORY_CLASSIFIER=rules-modules`.
- In Stage A, the frozen recall skipped on 4 cases, with 0, 0, 0, and 2 candidates. An offline replay confirms these counts. The case with 2 candidates is `xgcm__xgcm-558`. There, `empty` sends one record of 132 bytes, about pull request 515, which names 3 of the 4 files of the fix. No new attempt ran.
- A later replay of all 28 Stage A cases found 4 more cases with different records. The policy chooses another depth there. With `empty`, `cs-si__eodag-1717` and `pyccel__pyccel-2019` get 1 record in place of 3. `elastic__curator-1437` and `hdmf-dev__hdmf-839` get 2 records in place of 1. A probable cause is the warm-up lookups, which cannot skip a candidate with `empty`. The other 23 cases get the same records.

Gate: not decided. `empty` did not lose accuracy in any run, and no interval excludes zero. But the pooled upper bound is +12.3%, which is not below +10%.

Decision: on 2026-11-24 the user ranked accuracy above the cost bound and approved `empty` for the frozen configuration. `empty` passed each of its 300 tasks in three long runs. `learned` failed 3 of 300, and 2 of these failures followed a skip that `empty` does not make.

- `results/frozen-config.json` now records `MEMORY_INITIAL_SKIP=empty`, the date 2026-11-24, and the tag `frozen/guarded-2026-11-24`.
- The tag `frozen/guarded-2026-11-21` stays. Reports that name it used `learned`.
- The `frozen`, `frozen-catalog`, and `frozen-notes` arms of VibeMemBench and the sde-bench helper read the frozen settings, so they now use `empty`. Do not pool a new attempt of these arms with attempts that name the earlier tag.
- The `learned-keywords` arm keeps `learned`, because Phase 10 pools it with the Phase 9 attempts.

## Refreeze: the source delivery and the amendment link

Question: should the frozen finalist deliver the whole matched document and the document that amends it?

E1 and E2 tested two harness prototypes on all 61 sde-bench tasks, with 2 attempts per arm. `results/e1-2026-11-26.md` and `results/e2-2026-11-26.md` give the reports.

| Arm | Corrections per task | Uncached input per task | Source |
|---|---:|---:|---|
| One lookup, 2,048 bytes | 0.320 | 18,983 | E1 |
| Whole matched document, 8,192 bytes | 0.131 | 11,602 | E2 |
| Whole document and linked amendment | 0.049 | 10,633 | E2 |
| BM25, ten records | 0.066 | 21,052 | T2 |

- The linked arm needed 0.082 fewer corrections per task than the expanded arm (−0.164 to −0.016). It needed fewer on 5 tasks and more on none.
- Against BM25, the linked arm needed the same corrections on 60 of 61 tasks and used 49.5% less uncached input per solved task.

MemConstruct `3f00440` makes the two steps a product feature. A record can name a source document and its part. A lookup that delivers a part also delivers the other active parts, in part order. Then it adds the source that the first source links to with BM25, when the best score is at least 1.5 times the next score. A delivery with sources holds at most 8,192 serialized bytes. Records without a source keep the 2,048-byte delivery.

Checks of `3f00440`:

- A replay of all 61 sde-bench tasks through `benchmarks/sdebench_store.py` delivers the same sources as the E2 linked arm. It delivers the same 63 whole decision documents. On `boltons-listmerge-001`, it sends 465 fewer bytes, because the product counts serialized bytes.
- `make live-deliveries` delivers the same records in all four suites as before the change. Only the latency and the source hash differ.
- `make screen-built` gives the same report as before the change.
- `make eval-retrieval` gives the same deliveries as before the change.
- MemConstruct `make test` passes 268 tests. The harness `make test` passes 101 tests.

Decision: on 2026-11-27 the user approved the source delivery and the link for the frozen configuration.

- `src/mem_construct/frozen-config.json` in MemConstruct `61f3fe2` records the date 2026-11-27, the code commit `3f00440`, and the tag `frozen/guarded-sources-2026-11-27`. The settings do not change. A new `source_delivery` section holds the budget and the link margin.
- The sde-bench ingest names the corpus document of each record as its source. Harness commit `2ad44b0` removes the expanded and linked prototype arms. Commit `06655b6` keeps them.
- The tag `frozen/guarded-2026-11-24` stays. T1, T2, E1, and E2 used it. Do not pool a new attempt of the `project-memory` arm with those attempts.
- C1 confirmed the prototype result live on 2026-11-27. MemConstruct needed 0.041 corrections per task against 0.820 for memory-off. `results/c1-2026-11-27.md` gives the report.
- On 2026-11-27, a replay compared the first VibeMemBench lookups of the two freezes.
  - For each of the 28 T1 cases, the replay built a new store from the prepared pull-request history. Then it ran `learned_recall` with the problem statement and the frozen policy.
  - MemConstruct `3738cf6` and `7ae8ff6` came from extracts in `runs/external`. The two freezes have the same settings.
  - The two freezes delivered the same records and the same action on 28 of 28 cases. Both replays also matched the attempt-1 deliveries of the T1 run on 28 of 28 cases.
  - VibeMemBench records have no source, so the source delivery and the link do not start. The T1 results stay valid for the new freeze, and A3 needs no rerun for this change.

## Refreeze: one record on the first lookup

Question: should the first lookup send one record instead of a UCB choice of one, two, or three records?

The evidence is offline. No agent ran for this decision.

- `results/policy-learning-2026-11-27.md` read six recorded 100-task runs. The policy rotated through the three depths and did not settle. The pooled mean depth was 2.01 in the first and the last third (+0.00, −0.20 to +0.20).
- In those runs, pass rate, repeat searches, and uncached input did not differ between depths. The expected record was first in each of the 423 policy choices.
- `results/rank-depth-2026-11-28.md` forced a depth of 3 on the retrieval-screen splits. In 368 first lookups, ranks 2 and 3 added no needed record (95% upper bound 1.0%). Depth 3 added 1.80 to 1.95 unneeded records per lookup.
- Each recorded sde-bench store sent one record on its first lookup, 2,051 of 2,051 policy choices. Each task has a new store, so the policy always tried `recall1` first. C1, C2, and G1 thus measured this rule.

MemConstruct `68777c4` sends the best ranked record on the first lookup. Follow-up searches keep the UCB policy. `MEMORY_ADAPTIVE_INITIAL` changes from `learned` to `fixed`, the name that the code used for this rule before `afffd7e`.

Checks of `68777c4`:

- `make screen-built` delivers the same records on 352 of 352 queries. The scores do not change.
- `make eval-retrieval` gives the same output as before the change.
- `make live-deliveries` changes 3 of 16 first lookups. Each keeps its needed record. On `print/approval`, the lookup drops the unneeded banner stock rule.
- MemConstruct `make test` passes 429 tests.
- Before the checks, `make live-deliveries` failed, because the harness lock did not have `tomlkit`. Harness commit `e2c93fd` adds it.

A replay of the 28 T1 target lookups found a risk. `results/t1-depth-replay-2026-11-28.json` gives the numbers.

- T1 warmed up each store with 8 judged lookups. A warm-up passed when it delivered its record, so deeper lookups got more passes. The policy then chose 2 or 3 records on 15 of 28 target lookups.
- With `68777c4`, 12 cases get fewer records. The new delivery is always the first record of the T1 delivery.
- On those 12 cases, T1 verified 27 of 36 MemConstruct attempts and 23 of 36 memory-off attempts. On the other 16 cases, both arms verified 38 of 48. These counts use the wider T1 limits.
- The per-case difference on the 12 cases is +0.111 (95% 0.000 to +0.250). The interval includes zero, so the replay does not show a loss.
- In `bashtage__arch-752`, the dropped rank-2 record names the two files of the gold patch. The kept rank-1 record does not.

Decision: on 2026-11-28 the user approved one record for the first lookup.

- `src/mem_construct/frozen-config.json` in MemConstruct `14f33c8` records the date 2026-11-28, the code commit `68777c4`, and the tag `frozen/guarded-depth1-2026-11-28`.
- The tag `frozen/guarded-sources-2026-11-27` stays. C1, C2, and G1 used it. Their sde-bench deliveries do not change with the new freeze.
- T1 used `frozen/guarded-2026-11-24`. Its MemConstruct deliveries change on 12 of 28 cases, so T1 does not describe the new freeze. Do not pool a new T1 attempt of the `frozen` arm with the T1 attempts.
- A live T1 run of the new freeze has not run yet. It must show whether the 12 cases lose the gain over memory-off.

## Refreeze: the score margin on the first lookup

Question: should the first lookup add the records within a score margin of the best record?

The rule keeps record k after the first when it matches at least as many references as the first record. Its score times the margin must reach the first score.

Offline evidence:

- `results/margin-replay-2026-11-28.md` replayed the rule on the T1 lookups and the memory world. Margin 1.25 added a needed record only in `bashtage__arch-752`.
- `results/world-v2-replay-2026-11-28.md` added rank-two and split queries. Margin 1.25 completed 28 of 38 and 17 of 38 of them, against 0 of 38 for one record.
- `results/sdebench-margin-2026-11-28.md` replayed 223 sde-bench first lookups. Margin 1.25 added records in 5 of them, 13 bytes per lookup.
- `results/m2-candidates-2026-11-29.md` replayed 52 VibeMemBench cases. Margin 1.25 added a record in 14, and the extra record named a new gold file in 2.

Live evidence:

- M1, `results/m1-margin-2026-11-28.md`, ran 11 cases with 10 attempts per arm. Margin 1.25 verified 76 of 110, one record 72, and margin 1.5 64.
- M2, `results/m2-margin-2026-11-29.md`, ran the 8 other usable candidates. Both arms verified 57 of 80 (0.000, −0.062 to +0.050).
- On the 13 candidates of M1 and M2, margin 1.25 verified 85 of 130 against 80 of 130 (+0.038, −0.031 to +0.131).
- The gain is in `bashtage__arch-752`, 8 of 10 against 3 of 10. No case lost more than 2 of 10 attempts.
- Uncached input per verified fix on the 13 cases was 57,181 for margin 1.25 and 65,878 for one record.

MemConstruct `b7a3b15` applies margin 1.25 on the first lookup. `MEMORY_FIRST_LOOKUP_MARGIN` becomes a frozen setting with the value `1.25`. Follow-up searches keep the UCB policy.

Checks of `b7a3b15`:

- `make screen-built` keeps each needed record. 97 of 352 deliveries change, and each keeps the earlier delivery as its first records.
- On the screen, completeness stays at 0.845. Exact deliveries fall from 0.796 to 0.610, because unneeded records rise from 61 to 180.
- `make live-deliveries` changes 3 of 16 first lookups: `print/approval`, `dispatch/handoff`, and `library/handoff`. Each keeps its first record.
- `make eval-retrieval` delivers the same records. The first context of `handoff` grows from 1,110 to 1,318 bytes.
- MemConstruct `make test` passes 452 tests. The harness `make test` passes 112 tests.

Decision: on 2026-11-29 the user approved margin 1.25 for the first lookup.

- `src/mem_construct/frozen-config.json` in MemConstruct `a75879f` records the date 2026-11-29, the code commit `b7a3b15`, and the tag `frozen/guarded-margin-2026-11-29`.
- The tag `frozen/guarded-depth1-2026-11-28` stays. T1b and the `frozen` arm of M1 and M2 used it.
- The margin arms of the VibeMemBench runner go, because the store now refuses another margin. M1 and M2 keep their recorded arm names.
- `results/sdebench-freeze-replay-2026-11-29.md` replays the 275 kept sde-bench stores with the new freeze.
- C1, C2, and the gated arm of G1 deliver the same records, so they describe the new freeze.
- Only the 5 ungated G1 stores of `boltons-sched-history-001` change. The margin adds the correct decision next to the wrong note.

## Refreeze: the margin rule on follow-up searches

Question: should a follow-up search keep the UCB policy that learns from task verdicts?

Until this freeze, the policy chose one, two, or three records, procedure ranking, a retry, consolidation, forgetting, or a skip for each follow-up search.

Evidence, from `results/followup-fixed-2026-12-13.md`:

- Three interactive stores hold 91 pass verdicts and 1 fail verdict in 140 tasks. The policy had no signal and rotated through its actions.
- The stores hold no stuck lookup, and 8 tasks have an agent recall. The prompt hook made each other later lookup.
- On the sde-bench results, a solved reward gave the policy no preference. A zero-corrections reward took the better arm in 61% to 100% of 2,000 seeds.
- An interactive chat has no test oracle for corrections. On 100 labelled later turns, 2 to 7 of the 64 user turns were corrections, and a judge run on 10 transcripts counted corrections in 1.

MemConstruct `159e4de` uses the rule of the first lookup on each follow-up search. A stuck search retries with up to two records. `MEMORY_ADAPTIVE_POLICY` changes to `fixed`, and the retired value `ucb` still loads.

Checks of `159e4de`:

- `make live-deliveries`, `make screen-built`, and `make eval-retrieval` deliver the same records.
- The 1,068 kept sde-bench project-memory stores hold one lookup for each task, so T2, C1, C2, E1, E2, G1, and B2 describe the new freeze.
- MemConstruct `make test` passes 725 tests. The harness unit tests pass 145 tests.
- No live run measures follow-up searches with the margin rule.

Decision: on 2026-12-13 the user approved the margin rule for follow-up searches.

- `src/mem_construct/frozen-config.json` in MemConstruct `8a5542e` records the date 2026-12-13, the code commit `159e4de`, and the tag `frozen/guarded-fixed-followup-2026-12-13`.
- The tag `frozen/guarded-margin-2026-11-29` stays. Reports that name it used the UCB policy on follow-up searches.
