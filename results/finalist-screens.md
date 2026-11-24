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
