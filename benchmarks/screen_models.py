"""Run model-based screen arms on this machine and score them with the offline screens.

The script embeds the exported records and queries with each local embedder. It builds
vector, hybrid, fallback, and optional reranker arms, and it labels prompts with model
qualifiers. It writes one prediction file per arm, then runs ``screen_retrieval.py`` and
``screen_qualifier.py`` on all of them. Thresholds use dev labels only.

Models run locally. Download them before an offline run. The ``hash`` embedder needs no
model. It checks the pipeline and serves as a lexical control.
"""

import argparse
import hashlib
import json
import math
import multiprocessing
import os
import re
import statistics
import sys
import time
import urllib.request
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import memory_world
import screen_qualifier
import screen_retrieval
import vector_indexes

from project_memory.catalog import KINDS, classify, terms
from project_memory.store import informative_words

# Query and document prefixes follow each model card.
EMBEDDERS = {
    "minilm-l6": ("sentence-transformers/all-MiniLM-L6-v2", "", "", {}),
    "bge-small": (
        "BAAI/bge-small-en-v1.5",
        "Represent this sentence for searching relevant passages: ",
        "",
        {},
    ),
    "bge-base": (
        "BAAI/bge-base-en-v1.5",
        "Represent this sentence for searching relevant passages: ",
        "",
        {},
    ),
    "e5-small": ("intfloat/e5-small-v2", "query: ", "passage: ", {}),
    "gte-small": ("thenlper/gte-small", "", "", {}),
    "nomic-v1.5": (
        "nomic-ai/nomic-embed-text-v1.5",
        "search_query: ",
        "search_document: ",
        {"trust_remote_code": True},
    ),
    "qwen3-0.6b": (
        "Qwen/Qwen3-Embedding-0.6B",
        "Instruct: Given a coding task, retrieve the project rule that it needs\nQuery: ",
        "",
        {},
    ),
}
# Qualifiers whose domain labels feed the scoped fallback arms.
SCOPE_QUALIFIERS = ("laya", "llm")
DEFAULT_EMBEDDERS = (
    "hash",
    "minilm-l6",
    "bge-small",
    "e5-small",
    "gte-small",
    "nomic-v1.5",
    "bge-base",
)
KIND_TEXT = {
    "fix": "Repair a bug or wrong behavior.",
    "feature": "Add new behavior or a new capability.",
    "refactor": "Restructure code without changing behavior.",
    "test": "Add or change checks for existing behavior.",
    "documentation": "Write or update explanations for people.",
    "other": "Investigate or do work outside the other kinds.",
}


class HashEmbedder:
    """Hash informative words into a fixed vector. This is a lexical control, not a model."""

    dim = 512

    def encode(self, texts: list[str], query: bool) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * self.dim
            for word in memory_world.informative(text):
                vec[int(hashlib.sha256(word.encode()).hexdigest(), 16) % self.dim] += (
                    1.0
                )
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            out.append([v / norm for v in vec])
        return out


class SentenceEmbedder:
    def __init__(self, key: str, device: str):
        from sentence_transformers import (
            SentenceTransformer,
        )  # Optional dependency for screens only.

        name, self.query_prefix, self.doc_prefix, options = EMBEDDERS[key]
        self.model = SentenceTransformer(name, device=device, **options)
        self.name = name

    def encode(self, texts: list[str], query: bool) -> list[list[float]]:
        prefix = self.query_prefix if query else self.doc_prefix
        vectors = self.model.encode(
            [prefix + t for t in texts], normalize_embeddings=True, batch_size=32
        )
        return [list(map(float, v)) for v in vectors]


def load_embedder(key: str, device: str):
    if key == "hash":
        return HashEmbedder()
    if key not in EMBEDDERS:
        raise ValueError(
            f"Unknown embedder {key}. Choose from hash, {', '.join(EMBEDDERS)}."
        )
    return SentenceEmbedder(key, device)


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def write_prediction(
    folder: Path,
    name: str,
    fixture: dict,
    configuration: str,
    delivered: dict,
    latency: float | None,
    metrics: dict | None = None,
) -> str:
    path = folder / f"retrieval-{name}.json"
    path.write_text(
        json.dumps(
            {
                "fixture_sha256": fixture["fixture_sha256"],
                "configuration": configuration,
                "delivered": delivered,
                "median_lookup_ms": latency,
                "metrics": metrics or {},
            }
        )
        + "\n"
    )
    return f"{name}={path}"


def dev_value(dev: list[dict], search: Callable[[dict], list[int]]) -> float:
    """Score dev queries as the other tuned arms do: complete or abstained, minus extras."""
    value = 0.0
    for q in dev:
        got, expected = set(search(q)), set(q["expected"])
        value += (expected <= got if expected else not got) - 0.25 * len(got - expected)
    return value


def retrieval_arms(
    fixture: dict,
    key: str,
    embedder,
    folder: Path,
    reranker: str | None,
    device: str,
    scope_labels: dict[str, dict] | None = None,
) -> list[str]:
    records = fixture["records"]
    queries = fixture["queries"]
    dev = [q for q in queries if q["split"] == "dev"]
    start = time.perf_counter()
    record_vectors = dict(
        zip(
            (r["id"] for r in records),
            embedder.encode(
                [screen_retrieval.record_text(r) for r in records], query=False
            ),
        )
    )
    encode_records = time.perf_counter() - start
    start = time.perf_counter()
    query_vectors = dict(
        zip(
            (q["id"] for q in queries),
            embedder.encode([q["text"] for q in queries], query=True),
        )
    )
    encode_ms = (time.perf_counter() - start) * 1000 / len(queries)
    grouped = screen_retrieval.project_records(fixture)

    ranked_cache: dict[str, list[tuple[float, int]]] = {}

    def vector_ranked(q: dict) -> list[tuple[float, int]]:
        # Threshold searches call this many times per query, so compute each ranking once.
        if q["id"] not in ranked_cache:
            vec = query_vectors[q["id"]]
            ranked_cache[q["id"]] = sorted(
                (
                    (cosine(vec, record_vectors[r["id"]]), r["id"])
                    for r in grouped[q["project"]]
                ),
                key=lambda x: (-x[0], x[1]),
            )
        return ranked_cache[q["id"]]

    specs = []
    base = {
        "query_encode_ms": round(encode_ms, 3),
        "record_encode_seconds": round(encode_records, 3),
    }
    for k in (1, 2, 3):
        delivered, latency = screen_retrieval.timed(
            fixture, lambda q, k=k: [i for _, i in vector_ranked(q)[:k]]
        )
        specs.append(
            write_prediction(
                folder,
                f"{key}-top{k}",
                fixture,
                f"{key} exact cosine, top {k}",
                delivered,
                latency,
                base,
            )
        )
    cutoff, depth, _ = screen_retrieval.tune_cutoff(vector_ranked, dev)
    delivered, latency = screen_retrieval.timed(
        fixture, screen_retrieval.thresholded(vector_ranked, cutoff, depth)
    )
    specs.append(
        write_prediction(
            folder,
            f"{key}-cutoff",
            fixture,
            f"{key} cosine, top {depth}, cutoff {cutoff:.3f} tuned on dev",
            delivered,
            latency,
            base,
        )
    )

    # Reciprocal rank fusion of BM25 and vector ranks. A vector-only hit needs the dev-tuned similarity.
    bm25 = screen_retrieval.fts5(fixture, 20)

    def fused(q: dict) -> list[tuple[float, int]]:
        sims = dict((i, s) for s, i in vector_ranked(q))
        lexical = bm25(q)
        scores: dict[int, float] = {}
        for rank, i in enumerate(lexical, 1):
            scores[i] = scores.get(i, 0.0) + 1 / (60 + rank)
        for rank, (s, i) in enumerate(vector_ranked(q)[:20], 1):
            scores[i] = scores.get(i, 0.0) + 1 / (60 + rank)
        lexical_set = set(lexical)
        # Return the vector similarity as the score, so one cutoff applies to both kinds of hit.
        return [
            (1.0 if i in lexical_set else sims[i], i)
            for i, _ in sorted(scores.items(), key=lambda x: (-x[1], x[0]))
        ]

    cutoff, depth, _ = screen_retrieval.tune_cutoff(fused, dev)
    delivered, latency = screen_retrieval.timed(
        fixture, screen_retrieval.thresholded(fused, cutoff, depth)
    )
    specs.append(
        write_prediction(
            folder,
            f"hybrid-rrf-{key}",
            fixture,
            f"BM25 and {key} fused by RRF, top {depth}, vector-only cutoff {cutoff:.3f}",
            delivered,
            latency,
            base,
        )
    )

    # Shipped domain retrieval first. Vector search fills in only when the harness delivers nothing.
    harness, harness_ms = screen_retrieval.with_scopes(
        fixture,
        {
            q["id"]: screen_qualifier.filename_labels(
                q["text"], fixture["catalogs"][q["project"]]
            )["scopes"]
            for q in queries
        },
    )
    best_value, best_cut = -math.inf, 1.0
    for step in range(41):
        cut = step / 40
        value = 0.0
        for q in dev:
            got = set(harness[q["id"]]) or {
                i for s, i in vector_ranked(q)[:1] if s >= cut
            }
            expected = set(q["expected"])
            value += (expected <= got if expected else not got) - 0.25 * len(
                got - expected
            )
        if value > best_value:
            best_value, best_cut = value, cut
    fallback = {
        q["id"]: harness[q["id"]]
        or [i for s, i in vector_ranked(q)[:1] if s >= best_cut]
        for q in queries
    }
    specs.append(
        write_prediction(
            folder,
            f"harness-filenames+{key}-fallback",
            fixture,
            f"Shipped domain mode with filename labels, then {key} top 1 above {best_cut:.3f} when empty",
            fallback,
            harness_ms + encode_ms,
            base,
        )
    )

    # Keep a harness record only when the embedder agrees with it. Otherwise use the vector top 1.
    sims = {q["id"]: dict((i, sc) for sc, i in vector_ranked(q)) for q in queries}

    def checked(q: dict, keep: float, take: float) -> list[int]:
        kept = [i for i in harness[q["id"]] if sims[q["id"]][i] >= keep]
        if kept:
            return kept
        return [i for sc, i in vector_ranked(q)[:1] if sc >= take]

    best_value, best = -math.inf, (1.0, 1.0)
    for keep in [c / 40 for c in range(41)]:
        for take in [c / 40 for c in range(41)]:
            value = 0.0
            for q in dev:
                got, expected = set(checked(q, keep, take)), set(q["expected"])
                value += (expected <= got if expected else not got) - 0.25 * len(
                    got - expected
                )
            if value > best_value:
                best_value, best = value, (keep, take)
    delivered = {q["id"]: checked(q, *best) for q in queries}
    specs.append(
        write_prediction(
            folder,
            f"harness-filenames+{key}-checked",
            fixture,
            f"Shipped domain mode with filename labels. Keep records with {key} similarity at least "
            f"{best[0]:.3f}, else {key} top 1 at least {best[1]:.3f}",
            delivered,
            harness_ms + encode_ms,
            base,
        )
    )

    # Need-memory guard: the fallback arm, but the vector search runs only when the query
    # shares no informative word with the project's records. A shared word that the
    # shipped ranking rejected marks a related task that needs no memory.
    vocabulary: dict[str, set[str]] = {}
    for r in records:
        vocabulary.setdefault(r["project"], set()).update(
            terms(screen_retrieval.record_text(r))
        )
    guarded = {
        q["id"]: harness[q["id"]]
        or (
            []
            if informative_words(q["text"]) & vocabulary[q["project"]]
            else fallback[q["id"]]
        )
        for q in queries
    }
    specs.append(
        write_prediction(
            folder,
            f"harness-filenames+{key}-guarded",
            fixture,
            f"Shipped domain mode with filename labels, then {key} top 1 above {best_cut:.3f} "
            "when empty and no informative query word occurs in a record",
            guarded,
            harness_ms + encode_ms,
            base,
        )
    )

    # Tuning attempt 1, vector fill depth: the fallback arm with up to three vector records.
    def fill(q: dict, cut: float, depth: int) -> list[int]:
        return harness[q["id"]] or [
            i for sc, i in vector_ranked(q)[:depth] if sc >= cut
        ]

    # Ties go to the smaller depth and then the higher cutoff, which deliver fewer records.
    depth, cut = max(
        ((d, c / 40) for d in (1, 2, 3) for c in range(41)),
        key=lambda p: (dev_value(dev, lambda q: fill(q, p[1], p[0])), -p[0], p[1]),
    )
    specs.append(
        write_prediction(
            folder,
            f"harness-filenames+{key}-fill",
            fixture,
            f"Shipped domain mode with filename labels, then {key} top {depth} above {cut:.3f} when empty",
            {q["id"]: fill(q, cut, depth) for q in queries},
            harness_ms + encode_ms,
            base,
        )
    )

    # Tuning attempt 2, vector supplement: the fallback arm, plus the vector top 1 next to
    # harness records when it is new and its similarity reaches a dev-tuned cutoff.
    def supplement(q: dict, extra: float) -> list[int]:
        delivered = fallback[q["id"]]
        top = vector_ranked(q)[:1]
        if harness[q["id"]] and top and top[0][0] >= extra:
            if top[0][1] not in delivered:
                return [*delivered, top[0][1]]
        return delivered

    extra = max(
        (c / 40 for c in range(41)),
        key=lambda c: (dev_value(dev, lambda q: supplement(q, c)), c),
    )
    specs.append(
        write_prediction(
            folder,
            f"harness-filenames+{key}-supplement",
            fixture,
            f"Shipped domain mode with filename labels, then {key} top 1 above {best_cut:.3f} when empty. "
            f"Add the {key} top 1 to harness records when its similarity is at least {extra:.3f}",
            {q["id"]: supplement(q, extra) for q in queries},
            harness_ms + encode_ms,
            base,
        )
    )

    # Scoped vector fallback: when the harness delivers nothing, rank only the records of
    # the domain that a qualifier names. An unknown domain keeps the whole project.
    def scoped(q: dict, cut: float, in_scope: dict[str, set[int]]) -> list[int]:
        if harness[q["id"]]:
            return harness[q["id"]]
        ranked = [(s, i) for s, i in vector_ranked(q) if i in in_scope[q["id"]]]
        return [i for s, i in ranked[:1] if s >= cut]

    for source, labels in (scope_labels or {}).items():
        in_scope = {}
        for q in queries:
            scopes = set(labels["query_labels"][q["id"]]["scopes"]) - {"unknown"}
            in_scope[q["id"]] = {
                r["id"] for r in grouped[q["project"]] if scopes & set(r["scopes"])
            } or {r["id"] for r in grouped[q["project"]]}
        scoped_cut = max(
            (c / 40 for c in range(41)),
            key=lambda c: (dev_value(dev, lambda q: scoped(q, c, in_scope)), c),
        )
        # The centroid arm keeps its first name, so its ledger entry stays the same.
        name = "centroid-" + key if source == "centroid" else source
        suffix = "" if source == "centroid" else f"-{source}"
        specs.append(
            write_prediction(
                folder,
                f"harness-filenames+{key}-scoped{suffix}",
                fixture,
                f"Shipped domain mode with filename labels, then {key} top 1 above {scoped_cut:.3f} "
                f"within the {name} domain when empty",
                {q["id"]: scoped(q, scoped_cut, in_scope) for q in queries},
                harness_ms + encode_ms + (labels.get("median_label_ms") or 0.0),
                base,
            )
        )

    if reranker:
        from sentence_transformers import (
            CrossEncoder,
        )  # Optional dependency for screens only.

        model = CrossEncoder(reranker, device=device)
        texts = {r["id"]: screen_retrieval.record_text(r) for r in records}

        def reranked(q: dict) -> list[tuple[float, int]]:
            pool = list(
                dict.fromkeys([i for _, i in vector_ranked(q)[:10]] + bm25(q)[:10])
            )
            if not pool:
                return []
            raw = model.predict([(q["text"], texts[i]) for i in pool])
            return sorted(
                ((1 / (1 + math.exp(-float(s))), i) for s, i in zip(raw, pool)),
                key=lambda x: (-x[0], x[1]),
            )

        cache = {q["id"]: reranked(q) for q in queries}
        cutoff, depth, _ = screen_retrieval.tune_cutoff(lambda q: cache[q["id"]], dev)
        delivered = {
            q["id"]: [i for s, i in cache[q["id"]][:depth] if s >= cutoff]
            for q in queries
        }
        specs.append(
            write_prediction(
                folder,
                f"rerank-{key}",
                fixture,
                f"{reranker} over {key} and BM25 top 10, top {depth}, cutoff {cutoff:.3f}",
                delivered,
                None,
                base,
            )
        )

        # Tuning attempt 3, abstention checker: the fallback arm, but the cross-encoder
        # must accept each harness record. Score the harness records once per query.
        scored, check_ms = {}, []
        for q in queries:
            ids = harness[q["id"]]
            start = time.perf_counter()
            raw = model.predict([(q["text"], texts[i]) for i in ids]) if ids else []
            check_ms.append((time.perf_counter() - start) * 1000)
            scored[q["id"]] = [
                (1 / (1 + math.exp(-float(s))), i) for s, i in zip(raw, ids)
            ]

        def accepted(q: dict, keep: float) -> list[int]:
            kept = [i for s, i in scored[q["id"]] if s >= keep]
            return kept or [i for s, i in vector_ranked(q)[:1] if s >= best_cut]

        keep = max(
            (c / 40 for c in range(41)),
            key=lambda c: (dev_value(dev, lambda q: accepted(q, c)), -c),
        )
        specs.append(
            write_prediction(
                folder,
                f"harness-filenames+{key}-rerank-check",
                fixture,
                f"Shipped domain mode with filename labels. Keep records that {reranker} scores at least "
                f"{keep:.3f}, else {key} top 1 above {best_cut:.3f}",
                {q["id"]: accepted(q, keep) for q in queries},
                harness_ms + encode_ms + statistics.median(check_ms),
                base,
            )
        )

    # Confirm that each index returns the exact-search neighbors for these real vectors.
    # On macOS, torch and faiss each bundle an OpenMP runtime. One process that loads
    # both can crash, so the check runs in a spawned process that never imports torch.
    ids = [r["id"] for r in records]
    with ProcessPoolExecutor(
        1, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        index_report = pool.submit(
            vector_indexes.measure_installed,
            ids,
            [r["project"] for r in records],
            [record_vectors[i] for i in ids],
            [(q["project"], query_vectors[q["id"]]) for q in queries],
            3,
        ).result()
    if not index_report:
        return specs
    (folder / f"indexes-{key}.json").write_text(
        json.dumps(index_report, indent=2) + "\n"
    )
    return specs


def centroid_qualifier(fixture: dict, embedder, key: str) -> dict:
    """Label by similarity to kind and domain descriptions. Tune abstention on dev prompts."""
    kinds = list(KIND_TEXT)
    kind_vecs = embedder.encode([KIND_TEXT[k] for k in kinds], query=False)
    domain_vecs = {}
    for project, cat in fixture["catalogs"].items():
        texts = [
            " ".join([d["name"], d.get("description", ""), *d.get("aliases", [])])
            for d in cat["domains"]
        ]
        domain_vecs[project] = list(
            zip([d["id"] for d in cat["domains"]], embedder.encode(texts, query=False))
        )
    rows = fixture["prompts"] + fixture["queries"]
    vectors = dict(
        zip(
            (r["id"] for r in rows),
            embedder.encode([r["text"] for r in rows], query=True),
        )
    )

    def label(row: dict, cut: float, margin: float) -> dict:
        vec = vectors[row["id"]]
        kind = max(zip((cosine(vec, k) for k in kind_vecs), kinds))[1]
        sims = sorted(
            ((cosine(vec, v), d) for d, v in domain_vecs[row["project"]]), reverse=True
        )
        scopes = [d for s, d in sims[:2] if s >= cut and s >= sims[0][0] - margin]
        return {"kind": kind, "scopes": sorted(scopes) or ["unknown"]}

    dev = [p for p in fixture["prompts"] if p["split"] == "dev"]
    best = (-1.0, 0.0, 0.0)
    for cut in [c / 40 for c in range(41)]:
        for margin in (0.0, 0.01, 0.02, 0.04):
            value = statistics.fmean(
                sorted(label(p, cut, margin)["scopes"]) == sorted(p["expected_scopes"])
                for p in dev
            )
            if value > best[0]:
                best = (value, cut, margin)
    _, cut, margin = best
    start = time.perf_counter()
    labels = {r["id"]: label(r, cut, margin) for r in rows}
    ms = (time.perf_counter() - start) * 1000 / len(rows)
    return finish_labels(
        fixture,
        labels,
        f"{key} nearest description, cutoff {cut:.3f}, margin {margin}",
        ms,
    )


def finish_labels(
    fixture: dict, labels: dict, configuration: str, ms: float | None
) -> dict:
    prompts = {p["id"] for p in fixture["prompts"]}
    return {
        "fixture_sha256": fixture["fixture_sha256"],
        "configuration": configuration,
        "median_label_ms": round(ms, 3) if ms is not None else None,
        "prompt_labels": {k: v for k, v in labels.items() if k in prompts},
        "query_labels": {k: v for k, v in labels.items() if k not in prompts},
    }


def laya_qualifier(fixture: dict, model_only: bool) -> dict:
    """Use the running Laya worker through the shipped classifier. Report fallbacks."""
    labels, times, fallbacks = {}, [], 0
    for row in fixture["prompts"] + fixture["queries"]:
        nodes = screen_qualifier.nodes(fixture["catalogs"][row["project"]])
        start = time.perf_counter()
        result = classify(row["text"], nodes, "domain")
        times.append((time.perf_counter() - start) * 1000)
        fallbacks += "fallback" in result
        scopes = result["scopes"]
        kind = (
            result["kind"]
            if result.get("kind_source") == "model" or not model_only
            else None
        )
        if model_only and result.get("scope_source") != "model":
            scopes = ["unknown"]
        labels[row["id"]] = {
            "kind": kind,
            "scopes": scopes,
            "fallback": "fallback" in result,
        }
    if fallbacks:
        print(
            f"Laya fell back to keywords on {fallbacks} labels. Start the worker before this arm.",
            file=sys.stderr,
        )
    name = (
        "Laya labels only"
        if model_only
        else "Shipped Laya classifier with keyword fallback"
    )
    return finish_labels(fixture, labels, name, statistics.median(times))


def laya_direct_qualifier(
    fixture: dict, model_dir: Path, device: str, neutral: bool
) -> dict:
    """Ask Laya in this process with sentence definitions. Optionally hide the labels.

    Azizi et al. (arXiv:2610.02586) report that Laya follows option labels over their
    definitions, and that neutral labels such as A and B raise accuracy. These two arms
    hold the weights fixed and change only the option labels.
    """
    import laya  # Optional dependency for screens only.

    agent = laya.load(str(model_dir.resolve(strict=True)), device=device, vegaml=False)
    kinds = list(KIND_TEXT)
    names = [chr(ord("A") + i) for i in range(len(kinds))] if neutral else kinds
    kind_question = {
        "type": "choice",
        "instructions": "Which kind of engineering work is requested?",
        "criteria": dict(zip(names, (KIND_TEXT[k] for k in kinds))),
    }
    labels, times = {}, []
    for row in fixture["prompts"] + fixture["queries"]:
        domains = fixture["catalogs"][row["project"]]["domains"]
        questions = {"kind": kind_question}
        for d in domains:
            if not d.get("parent"):
                text = " ".join(
                    [d["name"], d.get("description", ""), *d.get("aliases", [])]
                )
                questions["domain." + d["id"]] = {
                    "type": "noul",
                    "instructions": "Does the requested work concern this business domain? "
                    + text,
                }
        start = time.perf_counter()
        answers = agent.predict(row["text"], questions)["answers"]
        scopes = []
        for d in domains:
            answer = answers.get("domain." + d["id"], {})
            if d.get("parent") or answer.get("noul", 0) < 0.5 or answer.get("abstain"):
                continue
            children = [c for c in domains if c.get("parent") == d["id"]]
            if children:
                unknown = {
                    "id": "unknown",
                    "name": "None",
                    "description": "No specific subdomain is clear.",
                }
                options = [*children, unknown]
                keys = (
                    [chr(ord("A") + i) for i in range(len(options))]
                    if neutral
                    else [o["id"] for o in options]
                )
                criteria = {
                    k: " ".join([o["name"], o.get("description", "")])
                    for k, o in zip(keys, options)
                }
                question = {
                    "type": "choice",
                    "criteria": criteria,
                    "instructions": "Which subdomain best applies?",
                }
                sub = agent.predict(row["text"], {"sub": question})["answers"]["sub"]
                picked = dict(zip(keys, options)).get(sub.get("choice"))
                if not sub.get("abstain") and picked and picked["id"] != "unknown":
                    scopes.append(picked["id"])
                    continue
            scopes.append(d["id"])
        times.append((time.perf_counter() - start) * 1000)
        kind_answer = answers["kind"]
        kind = (
            None
            if kind_answer.get("abstain")
            else dict(zip(names, kinds)).get(kind_answer.get("choice"))
        )
        labels[row["id"]] = {"kind": kind, "scopes": sorted(scopes) or ["unknown"]}
    style = "neutral A-F labels" if neutral else "task-class labels"
    return finish_labels(
        fixture,
        labels,
        f"Laya in process, sentence definitions, {style}",
        statistics.median(times),
    )


def llm_qualifier(fixture: dict, url: str, model: str) -> dict:
    """Ask a local OpenAI-compatible model for one JSON label per text."""
    labels, times = {}, []
    for row in fixture["prompts"] + fixture["queries"]:
        cat = fixture["catalogs"][row["project"]]
        domains = "\n".join(
            f"- {d['id']}: {d['name']}. {d.get('description', '')}"
            for d in cat["domains"]
        )
        prompt = (
            "Classify the software task.\n"
            f"Kinds: {', '.join(KINDS)}.\nDomains:\n{domains}\n"
            'Return JSON with keys kind and scopes. Use the domain ids. Use ["unknown"] when no domain applies.\n'
            f"Task: {row['text']}"
        )
        body = json.dumps(
            {
                "model": model,
                "temperature": 0,
                "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"},
            }
        ).encode()
        start = time.perf_counter()
        request = urllib.request.Request(
            url.rstrip("/") + "/chat/completions",
            body,
            {"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            text = json.load(response)["choices"][0]["message"]["content"]
        times.append((time.perf_counter() - start) * 1000)
        try:
            value = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
        except (AttributeError, ValueError):
            value = {}
        ids = {d["id"] for d in cat["domains"]}
        kind = value.get("kind") if value.get("kind") in KINDS else None
        raw = value.get("scopes")
        scopes = sorted({s for s in raw if s in ids}) if isinstance(raw, list) else []
        labels[row["id"]] = {"kind": kind, "scopes": scopes or ["unknown"]}
    return finish_labels(
        fixture, labels, f"{model} zero-shot JSON labels", statistics.median(times)
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "output", type=Path, help="Directory for prediction files and reports."
    )
    parser.add_argument("--embedders", nargs="+", default=list(DEFAULT_EMBEDDERS))
    parser.add_argument("--device", default="cpu", help="Use mps on Apple silicon.")
    parser.add_argument(
        "--reranker", help="Cross-encoder name, for example BAAI/bge-reranker-base."
    )
    parser.add_argument(
        "--laya", action="store_true", help="Label with the running Laya worker."
    )
    parser.add_argument(
        "--laya-model",
        type=Path,
        help="Load Laya from this directory in process to compare option labels.",
    )
    parser.add_argument(
        "--llm-url",
        help="OpenAI-compatible base URL, for example http://127.0.0.1:8080/v1.",
    )
    parser.add_argument("--llm-model", default="qwen2.5-7b-instruct")
    parser.add_argument(
        "--labels",
        metavar="NAME=PATH",
        action="append",
        default=[],
        help="Add a qualifier label file from another typed decision model.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=memory_world.SEED,
        help="Fixture seed. Use another seed to confirm a selection on a fresh fixture.",
    )
    args = parser.parse_args()
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
    folder = args.output
    folder.mkdir(parents=True, exist_ok=True)
    fixture = memory_world.build(args.seed)

    retrieval_specs: list[str] = []
    qualifier_specs: list[str] = list(args.labels)
    extra: list[tuple[str, Callable[[], dict]]] = []
    if args.laya:
        extra += [
            ("laya", lambda: laya_qualifier(fixture, False)),
            ("laya-only", lambda: laya_qualifier(fixture, True)),
        ]
    if args.laya_model:
        extra += [
            (
                "laya-labels",
                lambda: laya_direct_qualifier(
                    fixture, args.laya_model, args.device, False
                ),
            ),
            (
                "laya-neutral",
                lambda: laya_direct_qualifier(
                    fixture, args.laya_model, args.device, True
                ),
            ),
        ]
    if args.llm_url:
        extra.append(
            ("llm", lambda: llm_qualifier(fixture, args.llm_url, args.llm_model))
        )
    # Label with the model qualifiers before the embedders. The scoped fallback arms read
    # the domain labels of these qualifiers and of every label file in --labels.
    scope_labels: dict[str, dict] = {}
    for name, make in extra:
        print(f"Labeling with {name}.", flush=True)
        labels = make()
        path = folder / f"labels-{name}.json"
        path.write_text(json.dumps(labels) + "\n")
        qualifier_specs.append(f"{name}={path}")
        if name in SCOPE_QUALIFIERS:
            scope_labels[name] = labels
    for spec in args.labels:
        name, separator, path = spec.partition("=")
        try:
            labels = json.loads(Path(path).read_text())
        except (OSError, ValueError) as exc:
            parser.error(f"Cannot read the label file for {name}: {exc}")
        if not separator or not isinstance(labels, dict):
            parser.error(f"Give --labels as NAME=PATH to a label file: {spec}")
        if labels.get("fixture_sha256") != fixture["fixture_sha256"]:
            parser.error(f"The fixture differs for {name}.")
        if not isinstance(labels.get("query_labels"), dict):
            parser.error(f"The label file for {name} has no query labels.")
        scope_labels[name] = labels

    for key in args.embedders:
        print(f"Embedding with {key}.", flush=True)
        embedder = load_embedder(key, args.device)
        centroid = centroid_qualifier(fixture, embedder, key)
        retrieval_specs += retrieval_arms(
            fixture,
            key,
            embedder,
            folder,
            args.reranker,
            args.device,
            {"centroid": centroid, **scope_labels},
        )
        path = folder / f"labels-centroid-{key}.json"
        path.write_text(json.dumps(centroid) + "\n")
        qualifier_specs.append(f"centroid-{key}={path}")

    retrieval = screen_retrieval.run(retrieval_specs, None, qualifier_specs, args.seed)
    (folder / "retrieval-screen.json").write_text(
        json.dumps(retrieval, indent=2) + "\n"
    )
    qualifiers = screen_qualifier.run(qualifier_specs, None, args.seed)
    (folder / "qualifier-screen.json").write_text(
        json.dumps(qualifiers, indent=2) + "\n"
    )
    for title, report in (("Retrieval", retrieval), ("Qualifier", qualifiers)):
        print(f"\n{title} screen, test split")
        for name, scores in report["scores"].items():
            print(" ", name, json.dumps(scores))


if __name__ == "__main__":
    main()
