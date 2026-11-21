"""Compare vector indexes as derived indexes over verified project records.

The SQLite store stays the single source of truth. An index holds record IDs, project
names, and unit-length vectors, and returns cosine scores. Ranking quality depends on
the embedder, so this script measures what the index changes: build time, query time,
agreement with exact search, and disk size. It uses seeded random vectors by default.
``screen_models.py`` uses the same backends with real embeddings.

Backends load their optional packages on first use, so the harness itself never needs them.
"""

import argparse
import json
import os
import platform
import shutil
import statistics
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

Hits = list[tuple[float, int]]


def disk_size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


class Exact:
    """Brute-force cosine with NumPy. This is the reference for agreement."""

    name = "numpy-exact"
    exact = True

    def build(self, folder: Path, ids, projects, vectors) -> None:
        import numpy as np  # Optional dependency for screens only.

        self.np = np
        self.ids = np.asarray(ids)
        self.projects = np.asarray(projects)
        # Embedders that run in float16 return vectors whose norms differ from 1 by
        # about 5e-4. Normalize them so that a dot product is the cosine score.
        matrix = np.asarray(vectors, dtype=np.float32)
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        self.matrix = matrix / np.where(norms == 0, 1, norms)
        np.save(folder / "vectors.npy", self.matrix)

    def search(self, vector, project: str, k: int) -> Hits:
        mask = self.projects == project
        query = self.np.asarray(vector, dtype=self.np.float32)
        norm = float(self.np.linalg.norm(query))
        scores = self.matrix[mask] @ (query / norm if norm else query)
        order = self.np.argsort(-scores, kind="stable")[:k]
        ids = self.ids[mask]
        return [(float(scores[i]), int(ids[i])) for i in order]


class SqliteVec:
    """Store vectors in a vec0 table. The table can live in the store's SQLite file."""

    name = "sqlite-vec"
    exact = True

    def build(self, folder: Path, ids, projects, vectors) -> None:
        import sqlite3

        import sqlite_vec  # Optional dependency for screens only.

        self.db = sqlite3.connect(folder / "index.sqlite3")
        self.db.enable_load_extension(True)
        sqlite_vec.load(self.db)
        self.db.enable_load_extension(False)
        dim = len(vectors[0])
        self.db.execute(
            f"CREATE VIRTUAL TABLE vec USING vec0(project text partition key, embedding float[{dim}] distance_metric=cosine)"
        )
        with self.db:
            self.db.executemany(
                "INSERT INTO vec(rowid, project, embedding) VALUES (?, ?, ?)",
                [
                    (i, p, sqlite_vec.serialize_float32(list(map(float, v))))
                    for i, p, v in zip(ids, projects, vectors)
                ],
            )
        self.serialize = sqlite_vec.serialize_float32

    def search(self, vector, project: str, k: int) -> Hits:
        rows = self.db.execute(
            "SELECT rowid, distance FROM vec WHERE embedding MATCH ? AND k = ? AND project = ? ORDER BY distance",
            (self.serialize(list(map(float, vector))), k, project),
        )
        return [(1.0 - d, int(i)) for i, d in rows]


class Faiss:
    """One inner-product index per project. HNSW trades exactness for speed."""

    exact = True

    def __init__(self, hnsw: bool = False):
        self.hnsw = hnsw
        self.exact = not hnsw
        self.name = "faiss-hnsw" if hnsw else "faiss-flat"

    def build(self, folder: Path, ids, projects, vectors) -> None:
        import faiss  # Optional dependency for screens only.
        import numpy as np

        self.np = np
        self.faiss = faiss
        self.indexes: dict[str, Any] = {}
        dim = len(vectors[0])
        grouped: dict[str, list[int]] = {}
        for n, p in enumerate(projects):
            grouped.setdefault(p, []).append(n)
        for project, rows in grouped.items():
            base = (
                faiss.IndexHNSWFlat(dim, 32, faiss.METRIC_INNER_PRODUCT)
                if self.hnsw
                else faiss.IndexFlatIP(dim)
            )
            index = faiss.IndexIDMap(base)
            # Normalize so that the inner product is the cosine score, as in the other backends.
            matrix = np.asarray([vectors[n] for n in rows], dtype=np.float32)
            faiss.normalize_L2(matrix)
            index.add_with_ids(
                matrix, np.asarray([ids[n] for n in rows], dtype=np.int64)
            )
            self.indexes[project] = index
            faiss.write_index(index, str(folder / f"{project}.faiss"))

    def search(self, vector, project: str, k: int) -> Hits:
        query = self.np.asarray([vector], dtype=self.np.float32)
        self.faiss.normalize_L2(query)
        scores, ids = self.indexes[project].search(query, k)
        return [(float(s), int(i)) for s, i in zip(scores[0], ids[0]) if i != -1]


class Lance:
    """LanceDB table with a project filter. Without an ANN index, search is exact."""

    name = "lancedb"
    exact = True

    def build(self, folder: Path, ids, projects, vectors) -> None:
        import lancedb  # Optional dependency for screens only.

        db = lancedb.connect(str(folder / "lance"))
        self.table = db.create_table(
            "records",
            data=[
                {"id": int(i), "project": p, "vector": list(map(float, v))}
                for i, p, v in zip(ids, projects, vectors)
            ],
        )

    def search(self, vector, project: str, k: int) -> Hits:
        rows = (
            self.table.search(list(map(float, vector)))
            .metric("cosine")
            .where(f"project = '{project}'", prefilter=True)
            .limit(k)
            .to_list()
        )
        return [(1.0 - r["_distance"], int(r["id"])) for r in rows]


class Chroma:
    """Chroma persistent collection with cosine HNSW and a metadata filter."""

    name = "chroma"
    exact = False

    def build(self, folder: Path, ids, projects, vectors) -> None:
        import chromadb  # Optional dependency for screens only.

        client = chromadb.PersistentClient(path=str(folder / "chroma"))
        self.collection = client.create_collection(
            "records", metadata={"hnsw:space": "cosine"}
        )
        step = 5000
        for start in range(0, len(ids), step):
            self.collection.add(
                ids=[str(i) for i in ids[start : start + step]],
                embeddings=[list(map(float, v)) for v in vectors[start : start + step]],
                metadatas=[{"project": p} for p in projects[start : start + step]],
            )

    def search(self, vector, project: str, k: int) -> Hits:
        result = self.collection.query(
            query_embeddings=[list(map(float, vector))],
            n_results=k,
            where={"project": project},
        )
        return [
            (1.0 - d, int(i)) for i, d in zip(result["ids"][0], result["distances"][0])
        ]


BACKENDS: dict[str, Callable[[], Any]] = {
    "numpy-exact": Exact,
    "sqlite-vec": SqliteVec,
    "faiss-flat": Faiss,
    "faiss-hnsw": lambda: Faiss(hnsw=True),
    "lancedb": Lance,
    "chroma": Chroma,
}
BACKEND_MODULES = {
    "numpy-exact": "numpy",
    "sqlite-vec": "sqlite_vec",
    "faiss-flat": "faiss",
    "faiss-hnsw": "faiss",
    "lancedb": "lancedb",
    "chroma": "chromadb",
}


def available(backend: str) -> bool:
    """Return whether the optional package for a backend is installed."""
    try:
        __import__(BACKEND_MODULES[backend])
    except ImportError:
        return False
    return True


def installed() -> list[str]:
    """Return the backends whose optional packages are installed."""
    return [b for b in BACKENDS if available(b)]


def synthetic(count: int, queries: int, dim: int, projects: int, seed: int):
    import numpy as np

    rng = np.random.default_rng(seed)
    vectors = rng.standard_normal((count, dim)).astype(np.float32)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    names = [f"p{i % projects}" for i in range(count)]
    picks = rng.integers(0, count, queries)
    noisy = vectors[picks] + 0.35 * rng.standard_normal((queries, dim)).astype(
        np.float32
    )
    noisy /= np.linalg.norm(noisy, axis=1, keepdims=True)
    return (
        list(range(1, count + 1)),
        names,
        vectors,
        [(names[p], noisy[n]) for n, p in enumerate(picks)],
    )


def measure(backends: list[str], ids, projects, vectors, queries, k: int) -> dict:
    results, reference = {}, None
    for name in backends:
        folder = Path(tempfile.mkdtemp(prefix="vec-"))
        try:
            index = BACKENDS[name]()
            start = time.perf_counter()
            index.build(folder, ids, projects, vectors)
            build = time.perf_counter() - start
            for project, vector in queries[:5]:
                index.search(vector, project, k)
            times, hits = [], []
            for project, vector in queries:
                start = time.perf_counter_ns()
                found = index.search(vector, project, k)
                times.append(time.perf_counter_ns() - start)
                hits.append([i for _, i in found])
            if reference is None:
                reference = hits
            agreement = statistics.fmean(
                len(set(a) & set(b)) / max(1, len(b)) for a, b in zip(hits, reference)
            )
            results[name] = {
                "exact_search": index.exact,
                "build_seconds": round(build, 3),
                "median_query_ms": round(statistics.median(times) / 1e6, 4),
                "p95_query_ms": round(
                    sorted(times)[int(0.95 * (len(times) - 1))] / 1e6, 4
                ),
                f"agreement_at_{k}_with_exact": round(agreement, 4),
                "disk_bytes": disk_size(folder),
            }
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    return results


def measure_installed(ids, projects, vectors, queries, k: int) -> dict:
    """Measure every installed backend. Return an empty report without NumPy."""
    if not available("numpy-exact"):
        return {}
    return measure(installed(), ids, projects, vectors, queries, k)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--records", type=int, nargs="+", default=[133, 10000])
    parser.add_argument("--queries", type=int, default=300)
    parser.add_argument("--dim", type=int, default=384)
    parser.add_argument("--projects", type=int, default=3)
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument(
        "--backends",
        nargs="+",
        choices=list(BACKENDS),
        help="Backends to measure. The default is every installed backend.",
    )
    args = parser.parse_args()

    # An explicit backend list fails on a missing package. The default skips it.
    skipped = []
    if args.backends is None:
        args.backends = installed()
        skipped = [b for b in BACKENDS if b not in args.backends]
    if args.backends[0] != "numpy-exact":
        args.backends = [
            "numpy-exact",
            *[b for b in args.backends if b != "numpy-exact"],
        ]
    os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
    report = {
        "suite": "vector-index-screen",
        "protocol": {
            "dim": args.dim,
            "queries": args.queries,
            "projects": args.projects,
            "k": args.k,
            "vectors": "seeded random unit vectors; queries are noisy copies",
            "host": [platform.system(), platform.machine()],
            "python": platform.python_version(),
            "skipped_backends": skipped,
        },
        "sizes": {},
    }
    for count in args.records:
        ids, projects, vectors, queries = synthetic(
            count, args.queries, args.dim, args.projects, seed=count
        )
        report["sizes"][str(count)] = measure(
            args.backends, ids, projects, vectors, queries, args.k
        )
        for name, row in report["sizes"][str(count)].items():
            print(count, name, row, flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
