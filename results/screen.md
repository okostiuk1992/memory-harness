# Component screens for project memory

This report covers the offline stage of the component search. No stage used Codex. The model screens ran on a Mac with Apple silicon. Each table identifies its evidence. The policy table contains simulated results.

## Method

The fixture is `benchmarks/memory_world.py`, version 1. It has three projects and 19 domains. It has 133 verified records: 95 business rules, 19 procedures, and 19 pitfalls. Topics recur across domains, so a topic alone is often ambiguous.

The retrieval fixture has 352 labeled queries. The 231 test queries cover eight types:

| Type | Test queries | What the query supplies |
|---|---:|---|
| `id` | 37 | The reference from a confirmed example |
| `named` | 41 | The topic and the domain name |
| `alias` | 35 | The topic and a catalog alias |
| `paraphrase` | 37 | Different words for both the topic and the domain. No informative word matches the target record. |
| `file` | 36 | A function name and a module that has the domain ID as its name |
| `multi` | 21 | Two rules from two domains |
| `none` | 12 | A task that needs no memory and uses unrelated words |
| `none_related` | 12 | A task that needs no memory but names a topic and a domain |

Each arm returns the records that it would deliver, up to three. Arms can tune thresholds on the 121 dev queries. The export for an external arm contains dev labels only. The headline scores use the test split. `complete` is the share of positive queries that received every expected record. `exact` also requires zero extra records, and it counts abstention on no-memory queries.

The qualifier fixture has 150 prompts, with 90 in the test split. Half of the prompts state the task kind with a keyword verb. The other half describe the task without one. The domain appears as a name, an alias, a paraphrase, a module name, two names, or not at all.

The fixture text is synthetic. Its module names match domain IDs, which favors filename evidence. Real repositories can name modules differently.

## Retrieval, test split

| Arm | Complete | Exact | Extra per query | Paraphrase complete | Shared-topic exact | Related none abstained | Bytes per query |
|---|---:|---:|---:|---:|---:|---:|---:|
| Keyword overlap, top 1 | 0.517 | 0.515 | 0.28 | 0.000 | 0.516 | 0.00 | 60.3 |
| SQLite FTS5 BM25, top 1 | 0.618 | 0.606 | 0.20 | 0.000 | 0.635 | 0.00 | 58.9 |
| SQLite FTS5 BM25, top 3 | 0.807 | 0.100 | 1.54 | 0.000 | 0.071 | 0.00 | 160.5 |
| TF-IDF with a dev-tuned cutoff | 0.604 | 0.593 | 0.17 | 0.000 | 0.643 | 0.00 | 56.5 |
| Shipped `fixed` mode | 0.734 | 0.303 | 0.72 | 0.000 | 0.214 | 0.00 | 101.3 |
| Shipped `rules` mode | 0.594 | 0.234 | 0.84 | 0.000 | 0.135 | 0.08 | 98.0 |
| Shipped `domain` mode | 0.720 | 0.697 | 0.18 | 0.000 | 0.675 | 0.00 | 64.8 |
| Shipped `domain` mode with true domains | 0.797 | 0.766 | 0.23 | 0.000 | 0.802 | 0.00 | 72.8 |
| Shipped `domain` mode with module names as weak evidence | 0.797 | 0.766 | 0.11 | 0.000 | 0.802 | 0.00 | 65.6 |

Every lexical arm, including the shipped modes, completes zero paraphrase queries. An embedder must close this gap.

The shipped `domain` mode is the best arm without a model. It completes every `id`, `named`, and `alias` query. It completes 56% of `file` queries, because its classifier ignores module names by design. With module names as weak evidence, `file` queries reach 100%, and the arm matches the true-domain bound with fewer extra records. This candidate needs a live check for false matches on real module names.

No arm abstains on `none_related` queries. Abstention is a second gap.

## Qualifiers, test split

| Arm | Task kind | Domain | Both | Implicit kind | Paraphrased domain | Module-name domain |
|---|---:|---:|---:|---:|---:|---:|
| None | 0.000 | 0.133 | 0.000 | 0.000 | 0.000 | 0.000 |
| Shipped keywords | 0.578 | 0.611 | 0.356 | 0.156 | 0.000 | 0.000 |
| Keywords with module names | 0.578 | 0.767 | 0.367 | 0.156 | 0.000 | 0.933 |

The keyword rules read explicit verbs and catalog names. They fail on implicit task descriptions and paraphrased domains. Laya, other typed decision models, a local language model, and an embedding classifier must beat these rows on the same prompts.

## Vector indexes

These measurements use seeded random 384-dimensional unit vectors on this Linux host, so they measure index behavior and not ranking quality. A query asks for three neighbors within one project. Agreement is the share of exact-search neighbors that the index returns.

| Index | Exact | Median query, 133 records | Median query, 10,000 | Median query, 50,000 | Agreement at 50,000 | Disk at 50,000 |
|---|---|---:|---:|---:|---:|---:|
| NumPy brute force | Yes | 0.014 ms | 0.68 ms | 5.3 ms | 1.00 | 77 MB |
| sqlite-vec | Yes | 0.23 ms | 2.2 ms | 10.9 ms | 1.00 | 81 MB |
| FAISS flat | Yes | 0.012 ms | 0.30 ms | 0.79 ms | 1.00 | 77 MB |
| FAISS HNSW | No | 0.012 ms | 0.065 ms | 0.19 ms | 0.20 | 91 MB |
| LanceDB without an ANN index | Yes | 3.0 ms | 9.9 ms | 33.8 ms | 1.00 | 77 MB |
| Chroma | No | 1.0 ms | 9.4 ms | 42.8 ms | 0.41 | 106 MB |

Random vectors are the worst case for HNSW. Real embeddings cluster, so approximate indexes will agree more often. At project scale, exact search costs milliseconds. The index choice therefore depends on operations. sqlite-vec gives exact results and can live in the store's SQLite file. Then the index and the verification state change in one transaction. FAISS flat is faster but needs a separate file that the harness must keep in step.

## Policy, simulated

`benchmarks/longrun.py` sends 400 simulated tasks through one store for each of 10 seeds. The store, ranking, and policy are the shipped code. A model of the coding agent replaces Codex. The table shows the pass-rate change against fixed retrieval with a 95% interval over seeds. The assumption sets vary the chance that the agent notices a missing rule (`p_search`) and the chance that it applies a same-topic rule from another domain (`p_confuse`).

| Variant | Defaults | `p_confuse=0` | `p_search=1.0` | `p_search=0.3` |
|---|---:|---:|---:|---:|
| `domain`, greedy, one record first | +0.038 [+0.018, +0.058] | +0.052 [+0.035, +0.068] | +0.048 [+0.026, +0.068] | +0.025 [+0.007, +0.042] |
| `domain`, greedy, learned first lookup | +0.077 [+0.052, +0.103] | +0.059 [+0.041, +0.076] | +0.108 [+0.085, +0.129] | +0.064 [+0.043, +0.083] |
| `domain`, UCB, learned first lookup | +0.071 [+0.051, +0.091] | +0.058 [+0.040, +0.075] | +0.095 [+0.070, +0.118] | +0.056 [+0.035, +0.077] |
| `rules`, UCB | +0.033 [+0.013, +0.053] | +0.030 [+0.015, +0.046] | +0.078 [+0.057, +0.099] | +0.022 [+0.006, +0.037] |
| `laya` task kind, greedy | −0.027 [−0.036, −0.018] | +0.025 [+0.012, +0.036] | −0.014 [−0.029, −0.002] | −0.041 [−0.048, −0.034] |

Under every assumption set, a learned first lookup with domain ranking gives the best pass rate. Greedy and UCB selection do not differ measurably. Only greedy selection with a learned first lookup improves from the first 50 tasks to the last 50 under every assumption set. Uncached input stays within about 1,000 tokens of fixed retrieval. These results come from a model of the agent. Live runs must confirm them.

## Model screens

The model screens ran on a Mac with Apple silicon, Python 3.15.2, and the MPS device. Seven embedders were screened: `hash`, `minilm-l6`, `bge-small`, `e5-small`, `gte-small`, `bge-base`, and `qwen3-0.6b`. The reranker was `BAAI/bge-reranker-base`. The qualifiers were Laya through the worker, Laya in process, and `qwen2.5-7b-instruct` (Q4_K_M) through llama.cpp. `nomic-v1.5` did not run, because its remote code needs transformers 4.x.

The selection used the dev split. The test split and a fresh fixture with seed 2027 confirmed it. Each tuned arm tunes its thresholds again on the dev split of the seed-2027 fixture.

| Arm | Dev exact | Test exact | Seed-2027 test exact | Dev extra per query | Dev paraphrase complete |
|---|---:|---:|---:|---:|---:|
| Memory off | 0.107 | 0.104 | 0.131 | 0.00 | 0.00 |
| Shipped `domain` mode | 0.669 | 0.697 | 0.681 | 0.20 | 0.00 |
| Shipped `domain` mode with module names | 0.736 | 0.766 | 0.759 | 0.13 | 0.00 |
| Module names, then `minilm-l6` top 1 when empty | 0.777 | 0.792 | 0.801 | 0.18 | 0.25 |
| Module names, then `bge-small` top 1 when empty | 0.777 | 0.796 | 0.764 | 0.16 | 0.25 |
| Module names, then `qwen3-0.6b` top 1 when empty | 0.777 | 0.796 | 0.822 | 0.18 | 0.25 |
| Best RRF hybrid, `gte-small` | 0.678 | 0.654 | Not run | 0.24 | 0.20 |
| Best vector arm, `gte-small` with a cutoff | 0.653 | 0.645 | Not run | 0.27 | 0.35 |

The embedder closes a quarter of the paraphrase gap on dev. The vector arms alone lose `id` and `alias` queries, so the embedder works best as a fallback after the shipped ranking.

Three tuning attempts on the leading arm gave no dev gain. They tested a vector fill depth of up to three records, a vector supplement next to the domain records, and a cross-encoder check on the domain records. Each attempt is in `results/leaderboard.json`.

A second family limited the vector fallback to one domain. The domain came from `centroid-minilm-l6` or from the local model. The centroid attempt lost 0.8 pts on dev, and the local model attempt changed no query. On the 20 dev paraphrase queries, the shipped ranking returns wrong records for 6, so the fallback does not run for them. The fallback runs for 14 and completes 5. The local model names the correct domain for all 20, but the right domain does not change the vector top 1.

## Decisions

These selections are proposals. They need approval before Phase 3. `results/decisions.json` holds the picks, the rules, and the measurements that no screen report holds.

| Component | Pick | Dev | Test | Seed 2027 | Result |
|---|---|---:|---:|---:|---|
| Retrieval configuration | Module names, then `minilm-l6` top 1 when empty | 0.777 | 0.792 | 0.801 | Better than the shipped mode on all three. Paired gains: +10.7, +9.5, and +12.0 pts. Each 95% interval is above zero. |
| Embedder | `minilm-l6` | 0.777 | 0.792 | 0.801 | Three embedders tie on dev exact and paraphrase. `minilm-l6` encodes one query in 7.4 ms on the CPU. |
| Fusion | Shipped ranking first, embedder as the fallback | 0.777 | 0.792 | 0.801 | The checked arm tunes its check to zero, so it equals the fallback. RRF fails the `id` and `alias` guardrails. |
| Reranker | None | 0.777 | 0.792 | Not run | As a check on the leading arm, the cross-encoder adds +0.0 pts on dev and costs 14 ms per query. |
| Qualifier | Keywords with module names | 0.736 | 0.766 | 0.759 | Laya and the local model give lower downstream exact and take 297 ms and 950 ms per label. |
| Vector index | sqlite-vec | | | | Agreement with exact search is 1.00 for six real embedders. The median query takes 10.7 ms at 50,000 records on this Mac. |
| Latency | Within budget | | | | Labels take 0.04 ms. One `minilm-l6` query takes 7.4 ms on the CPU. The budget is 1 second. |
| Abstention | No cutoff | 0/7 | 0/12 | | The dev-tuned cutoff is zero. A cutoff that abstains on 6 of 7 dev queries drops 41 correct records. |

The embedder step adds +4.1 pts on dev (95% +0.8 to +8.3) and +4.2 pts on seed 2027 (95% +0.5 to +7.9). On the main test split, its gain is +2.6 pts, and the interval includes zero (−0.4 to +5.6).

Laya option labels change the task kind. Task-class labels give 100% kind accuracy on dev prompts. Neutral A-F labels give 73.3%.

## Open items

| Item | Effect | Next step |
|---|---|---|
| Abstention on `none_related` queries | No arm abstains. A cutoff costs more than it saves. | Test a need-memory qualifier, or accept the gap |
| SQLite extensions in the project Python | The pyenv build cannot load sqlite-vec | Rebuild Python with loadable extensions, or use another interpreter, in Phase 3 |
| Module names on real repositories | The fixture names modules after domain IDs | Check false matches in the live runs |
| `nomic-v1.5` | Not screened | Patch its remote code, or pin an older embedding stack |

## Reproduce

Start the Laya worker and the local language model first.

```sh
make screen
make screen-indexes
make screen-models SCREEN_ARGS="--device mps --laya --laya-model .model --llm-url http://127.0.0.1:8080/v1 --reranker BAAI/bge-reranker-base --embedders hash minilm-l6 bge-small e5-small gte-small bge-base qwen3-0.6b"
make final-report
```

For the seed-2027 confirmation, run the finalists and add the reports to the ledger.

```sh
PYTHONPATH=src .venv-screen/bin/python benchmarks/screen_models.py runs/screen/models-seed2027 --device mps --seed 2027 --embedders bge-small minilm-l6 qwen3-0.6b
poetry run python benchmarks/leaderboard.py add --retrieval runs/screen/models-seed2027/retrieval-screen.json --qualifier runs/screen/models-seed2027/qualifier-screen.json
```
